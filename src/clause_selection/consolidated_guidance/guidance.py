"""Shared registration, conjecture freezing, queue lifecycle, and metrics."""

from __future__ import annotations

import math
import time
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Literal

from clause_selection.clause_guidance import (
    ClauseFeatures,
    EmbeddingProvider,
    PassiveQueue,
    Vector,
    normalize_clause_text,
)

from .embeddings import Embeddings
from .scoring import Scoring, SentenceScoring, SymbolScorer, SymbolScoring


@dataclass(frozen=True)
class GuidanceConfig:
    heuristic: Literal[
        "fifo", "structural", "semantic", "symbol_similarity",
        "hybrid_similarity", "model2vec_symbol",
    ] = "structural"
    semantic_picks: int = 5
    age_picks: int = 1
    semantic_batch_size: int = 16
    semantic_batch_wait_seconds: float = 0.0
    semantic_wait_timeout: float = 0.0
    # None chooses the existing hybrid defaults: 0.5 or 0.75 for Model2Vec.
    symbol_weight: float | None = None

    def __post_init__(self) -> None:
        if self.heuristic not in {
            "fifo", "structural", "semantic", "symbol_similarity",
            "hybrid_similarity", "model2vec_symbol",
        }:
            raise ValueError(f"unknown guidance heuristic: {self.heuristic}")
        if self.semantic_picks < 0 or self.age_picks < 0 or self.semantic_picks + self.age_picks == 0:
            raise ValueError("at least one positive selection frequency is required")
        if self.semantic_batch_size < 1:
            raise ValueError("semantic_batch_size must be positive")
        for value in (self.semantic_batch_wait_seconds, self.semantic_wait_timeout):
            if not math.isfinite(value) or value < 0:
                raise ValueError("semantic wait settings must be finite and non-negative")
        if self.symbol_weight is not None and not 0.0 <= self.symbol_weight <= 1.0:
            raise ValueError("symbol_weight must be between zero and one")


class Guidance:
    """An IGuidance-compatible, opt-in implementation for one proof session.

    The protocol thread owns records, queues, scoring, and metrics. The only
    background activity is provider.encode; it returns results through a future.
    """

    def __init__(self, config: GuidanceConfig | None = None, *,
                 provider: EmbeddingProvider | None = None,
                 scorer: SymbolScorer | None = None,
                 embedding_cache: dict[str, Vector] | None = None) -> None:
        self.config = config if config is not None else GuidanceConfig()
        mode = self.config.heuristic
        needs_sentences = mode in {"semantic", "hybrid_similarity", "model2vec_symbol"}
        needs_symbols = mode in {"symbol_similarity", "hybrid_similarity", "model2vec_symbol"}
        if needs_sentences and provider is None:
            raise ValueError(f"{mode} requires an embedding provider")
        if needs_symbols and scorer is None:
            raise ValueError(f"{mode} requires a symbol scorer")

        symbols = None
        if needs_symbols:
            # Existing Numberbatch/Model2Vec scorers share resource data while
            # for_session() gives each conjecture its own mutable target state.
            factory = getattr(scorer, "for_session", None)
            symbols = SymbolScoring(factory() if callable(factory) else scorer)
        if needs_sentences:
            embeddings = Embeddings(
                provider, embedding_cache, self.config.semantic_batch_size,
                self.config.semantic_batch_wait_seconds,
            )
            weight = self.config.symbol_weight
            if weight is None:
                weight = 0.75 if mode == "model2vec_symbol" else 0.5
            self.scoring: Scoring = SentenceScoring(embeddings, symbols, weight)
        else:
            self.scoring = symbols if symbols is not None else Scoring()

        self.records: dict[int, ClauseFeatures] = {}
        self.passive_queues_by_component_id: dict[int, PassiveQueue] = {}
        self.active: dict[int, set[int]] = {}
        self.target_ids: set[int] = set()
        self.target_ids_frozen = False
        self.semantic_scores: dict[int, float] = {}
        self._waiting_ids_by_text: dict[str, set[int]] = defaultdict(set)
        self.selection_counts = dict.fromkeys(("semantic", "structural_fallback", "age", "age_fallback"), 0)
        self.semantic_wait_count = 0
        self.semantic_wait_timeout_count = 0
        self.semantic_wait_seconds = 0.0
        self._closed = False

    def register(self, clauses: list[dict[str, Any]]) -> None:
        self._check_open()
        records = [self._record(clause) for clause in clauses]
        seen: dict[int, ClauseFeatures] = {}
        for record in records:
            previous = seen.get(record.clause_id, self.records.get(record.clause_id))
            if previous is not None and previous != record:
                raise ValueError(f"clause {record.clause_id} was registered with different features or text")
            seen[record.clause_id] = record
        for record in records:
            self.records[record.clause_id] = record
            if not self.target_ids_frozen and record.conj_dist == 0:
                self.target_ids.add(record.clause_id)
        self.scoring.register(records, self.target_ids if not self.target_ids_frozen else set())

    def add_passive(self, component_id: int, clause_ids: list[int]) -> None:
        self._check_open()
        records = self._registered(clause_ids)
        queue = self._queue(component_id)
        for record in records:
            score = self.semantic_scores.get(record.clause_id)
            if score is None:
                self._waiting_ids_by_text[record.embedding_text].add(record.clause_id)
            queue.add(record, score)

    def move_to_passive(self, component_id: int, clause_ids: list[int]) -> None:
        self._check_open()
        self._registered(clause_ids)
        self.active.setdefault(component_id, set()).difference_update(clause_ids)
        self.add_passive(component_id, clause_ids)

    def pop_given(self, component_id: int) -> int | None:
        self._check_open()
        queue = self._queue(component_id)
        if not len(queue):
            # An empty protocol query must not freeze an as-yet absent target.
            return None
        self._freeze_target()
        self._install_scores()
        if (not queue.next_uses_age() and not queue.has_live_semantic()
                and self.scoring.pending and self.config.semantic_wait_timeout > 0):
            self._wait_for_score(queue)
        clause_id = queue.pop_best()
        if clause_id is not None:
            self.active.setdefault(component_id, set()).add(clause_id)
            source = queue.last_selection_source
            if source is not None:
                self.selection_counts[source] += 1
        return clause_id

    def simplified_clauses(self, component_id: int, clause_ids: list[int]) -> None:
        self._check_open()
        queue = self.passive_queues_by_component_id.get(component_id)
        active = self.active.get(component_id)
        for clause_id in clause_ids:
            if queue is not None:
                queue.discard(clause_id)
            if active is not None:
                active.discard(clause_id)

    def metrics(self) -> dict[str, Any]:
        counts = self.selection_counts
        guided = counts["semantic"] + counts["structural_fallback"]
        return {
            "given_clause_selections": sum(counts.values()),
            "semantic_selections": counts["semantic"],
            "structural_fallback_selections": counts["structural_fallback"],
            "age_selections": counts["age"],
            "age_fallback_selections": counts["age_fallback"],
            "structural_fallback_percentage": 100.0 * counts["structural_fallback"] / guided if guided else 0.0,
            "semantic_wait_count": self.semantic_wait_count,
            "semantic_wait_timeout_count": self.semantic_wait_timeout_count,
            "semantic_wait_seconds": self.semantic_wait_seconds,
            "embedding_batch_count": 0,
            "embedding_text_count": 0,
            "embedding_error_count": 0,
            "embedding_cache_hit_count": 0,
            **self.scoring.metrics(),
        }

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self.scoring.close()

    def _check_open(self) -> None:
        if self._closed:
            raise RuntimeError("guidance is closed")

    def _registered(self, clause_ids: list[int]) -> list[ClauseFeatures]:
        for clause_id in clause_ids:
            if clause_id not in self.records:
                raise KeyError(f"clause {clause_id} was not registered")
        return [self.records[clause_id] for clause_id in clause_ids]

    @staticmethod
    def _record(clause: dict[str, Any]) -> ClauseFeatures:
        features = clause["clause_features"]
        text, _ = normalize_clause_text(clause["clause"])
        return ClauseFeatures(
            clause_id=clause["clause_id"],
            basic_clause_id=features.get("basic_clause_id", clause["clause_id"]),
            raw_text=clause["clause"], embedding_text=text,
            conj_dist=features.get("conj_dist", -1), born=features.get("born", 0),
            horn=features.get("horn", False), epr=features.get("epr", False),
        )

    def _queue(self, component_id: int) -> PassiveQueue:
        if component_id not in self.passive_queues_by_component_id:
            fifo = self.config.heuristic == "fifo"
            self.passive_queues_by_component_id[component_id] = PassiveQueue(
                0 if fifo else self.config.semantic_picks,
                1 if fifo else self.config.age_picks,
            )
        return self.passive_queues_by_component_id[component_id]

    def _freeze_target(self) -> None:
        if not self.target_ids_frozen:
            self.target_ids_frozen = True
            targets = sorted((self.records[i] for i in self.target_ids), key=lambda r: (r.born, r.clause_id))
            self.scoring.freeze(targets)

    def _install_scores(self, wait_timeout: float = 0.0) -> None:
        scores = self.scoring.scores(set(self._waiting_ids_by_text), wait_timeout)
        for text, score in scores.items():
            for clause_id in self._waiting_ids_by_text.pop(text, ()):
                self.semantic_scores[clause_id] = score
                record = self.records[clause_id]
                for queue in self.passive_queues_by_component_id.values():
                    queue.update_semantic(record, score)

    def _wait_for_score(self, queue: PassiveQueue) -> None:
        started = time.monotonic()
        deadline = started + self.config.semantic_wait_timeout
        self.semantic_wait_count += 1
        while self.scoring.pending and not queue.has_live_semantic():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self.semantic_wait_timeout_count += 1
                break
            self._install_scores(remaining)
        self.semantic_wait_seconds += time.monotonic() - started
