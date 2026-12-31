from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Optional

from clause_selection.clause_guidance import (
    ClauseFeatures,
    EmbeddingProvider,
    PassiveQueue,
    Vector,
    _centroid,
    cosine_distance,
    emit_clause_trace,
    normalize_clause_text,
)
from clause_selection.embeddings.embedding_handler import EmbeddingHandler
from clause_selection.guidance.passive_scoring import structural_score


@dataclass
class GuidanceConfig:
    heuristic: str = "structural"
    semantic_picks: int = 5
    age_picks: int = 1
    semantic_submit_batch_size: int = 64
    semantic_batch_wait_seconds: float = 0.005
    semantic_wait_timeout: float = 5.0
    verbose: bool = False


class BatchingGuidance:
    def __init__(
            self,
            heuristic: str = "structural",
            provider: Optional[EmbeddingProvider] = None,
            semantic_picks: int = 5,
            age_picks: int = 1,
            semantic_submit_batch_size: int = 64,
            semantic_batch_wait_seconds: float = 0.005,
            semantic_wait_timeout: float = 5.0,
            embedding_cache= None,
            verbose: bool = False,
            trace: bool = False,
    ) -> None:

        self.trace = trace

        self.heuristic = heuristic  # command line parameter for the heuristic
        self.verbose = verbose      # command line parameter for prints


        self.provider = provider    # Sentence Embedding provider
        # symbol Similarity scorer
        # todo maybe replace the shared embedding cache
        shared_embedding_cache = embedding_cache if embedding_cache is not None else {}
        self.embedding_handler = EmbeddingHandler(
            provider=provider,
            cache=shared_embedding_cache,
            batch_size=semantic_submit_batch_size,
            verbose=verbose,
            batch_wait_seconds=semantic_batch_wait_seconds,
        )

        self.semantic_picks = semantic_picks
        self.age_picks = age_picks
        self.semantic_wait_timeout = semantic_wait_timeout

        self.records: dict[int, ClauseFeatures] = {}
        self.queues: dict[int, PassiveQueue] = {}
        self.active: dict[int, set[int]] = {}

        self.semantic_scores: dict[int, float] = {}
        self.pending_score_ids: set[int] = set()


        self.target_ids: set[int] = set()
        self._target_ids_frozen = False
        self.target_text: Optional[str] = None
        self.target: Optional[Vector] = None


        self.selection_counts = {
            "semantic": 0,
            "structural_fallback": 0,
            "age": 0,
            "age_fallback": 0,
        }
        self.semantic_wait_count = 0
        self.semantic_wait_timeout_count = 0
        self.semantic_wait_seconds = 0.0

        self.worker = self.embedding_handler.worker if heuristic == "semantic" else None

    @property
    def model_id(self) -> str:
        if self.provider is not None:
            return self.provider.model_id
        return "none"

# ------------------------------------------------------------------ #
# Public API
# ------------------------------------------------------------------ #
    def close(self) -> None:
        self.embedding_handler.close()

    def register(self, clauses: list[dict[str, Any]]) -> None:
        new_texts: list[str] = []
        new_target_registered = False
        for clause in clauses:
            record, extracted = self._create_record(clause)
            self._trace(f"[guidance] clause {record.clause_id}: {record.raw_text} extracted = {extracted} {record.embedding_text if extracted else ""}")
            self.records[record.clause_id] = record
            # when a new target id got added i.e. record with conj_dist == 0
            if record.conj_dist == 0 and not self._target_ids_frozen and record.clause_id not in self.target_ids:
                self.target_ids.add(record.clause_id)
                new_target_registered = True


            if self.verbose and not extracted:
                self._trace(f"[guidance] clause {record.clause_id}: using raw-text embedding fallback")

            # key = (self.model_id, embedding_text)
            if self.embedding_handler.should_embed(record):
                new_texts.append(record.embedding_text)

        if new_texts:
            if new_target_registered:
                goal_texts = {
                    self.records[clause_id].embedding_text
                    for clause_id in self.target_ids
                }
                # todo can be done faster
                # score goal texts first
                new_texts.sort(key=lambda text: text not in goal_texts)
            self.embedding_handler.submit_batch(new_texts)



    def add_passive(self, component_id: int, clause_ids: list[int]) -> None:
        queue_for_component = self._queue(component_id)
        for clause_id in clause_ids:
            record = self.records.get(clause_id)
            if record is None:
                #     self._trace(f"component={component_id} unknown clause id={clause_id}")
                continue
            if clause_id not in self.semantic_scores:
                self.pending_score_ids.add(clause_id)
            score = self.semantic_scores.get(clause_id)
            queue_for_component.add(record, score)

    def move_to_passive(self, component_id: int, clause_ids: list[int]) -> None:
        active = self.active.setdefault(component_id, set())
        for clause_id in clause_ids:
            active.discard(clause_id)
        self.add_passive(component_id, clause_ids)

    def pop_given(self, component_id: int) -> Optional[int]:
        self.drain_embeddings()
        self.freeze_target()
        queue_for_component = self._queue(component_id)
        if (self.worker is not None
            and not queue_for_component.next_uses_age()
            and not queue_for_component.has_live_semantic()
            and self.embedding_handler.pending_texts
            and self.semantic_wait_timeout > 0
        ):
            self._wait_for_semantic_score(queue_for_component)
        clause_id = queue_for_component.pop_best()
        if clause_id is not None:
            self.active.setdefault(component_id, set()).add(clause_id)
            selection_source = queue_for_component.last_selection_source
            if selection_source is not None:
                self.selection_counts[selection_source] += 1
            source = "semantic" if clause_id in self.semantic_scores else "structural"
            self._trace(f"component={component_id} selected={clause_id} source={source}")
            if self.worker is not None:
                self._trace(
                    f"[guidance] given clause {clause_id}: "
                    f"chosen_by_sentence_transformer_embedding={selection_source == 'semantic'} "
                    f"selection_source={selection_source} "
                    f"cosine_distance={self.semantic_scores.get(clause_id)}",
                )
        return clause_id


    def simplified_clauses(self, component_id: int, clause_ids: list[int]) -> None:
        queue = self.queues.get(component_id)
        active = self.active.get(component_id)
        for clause_id in clause_ids:
            if queue is not None:
                queue.discard(clause_id)
            if active is not None:
                active.discard(clause_id)

    def metrics(self) -> dict[str, Any]:
        guided_opportunities = self.selection_counts["semantic"] + self.selection_counts["structural_fallback"]
        fallback_percentage = (
            100.0 * self.selection_counts["structural_fallback"] / guided_opportunities
            if guided_opportunities
            else 0.0
        )
        result: dict[str, Any] = {
            "given_clause_selections": sum(self.selection_counts.values()),
            "semantic_selections": self.selection_counts["semantic"],
            "structural_fallback_selections": self.selection_counts["structural_fallback"],
            "age_selections": self.selection_counts["age"],
            "age_fallback_selections": self.selection_counts["age_fallback"],
            "structural_fallback_percentage": fallback_percentage,
            "semantic_wait_count": self.semantic_wait_count,
            "semantic_wait_timeout_count": self.semantic_wait_timeout_count,
            "semantic_wait_seconds": self.semantic_wait_seconds,
            "embedding_batch_count": self.embedding_handler.stats["embedding_batch_count"],
            "embedding_text_count": self.embedding_handler.stats["embedding_text_count"],
            "embedding_error_count": self.embedding_handler.stats["embedding_error_count"],
            "embedding_cache_hit_count": self.embedding_handler.stats["embedding_cache_hit_count"],
        }
        return result

    def score(self, clause_id: int) -> float:
        return self.scores([clause_id])[0]

    def scores(self, clause_ids: list[int]) -> list[float]:
        records = [self.records[clause_id] for clause_id in clause_ids]
        if self.heuristic == "fifo":
            return [-float(record.born) for record in records]
        if self.heuristic != "structural":
            raise NotImplementedError(f"passive scoring for {self.heuristic}")
        return [structural_score(record) for record in records]

    def freeze_target(self) -> None:
        if not self._target_ids_frozen:
            self._target_ids_frozen = True
            self._trace(f"[guidance] froze conjecture target (embedding_text, clause_id)={[(self.records[i].embedding_text, i) for i in self.target_ids]})")
        self._try_build_target()




    def drain_embeddings(self, wait_timeout: float = 0.0) -> None:
        self.embedding_handler.drain(wait_timeout)
        self._try_build_target()
        if self.target is not None:
            self._score_available_records()

    # ------------------------------------------------------------------ #
    # Private helper methods
    # ------------------------------------------------------------------ #
    def _create_record(self, clause: dict[str, Any]):
        features = clause["clause_features"]
        raw_text = clause["clause"]
        embedding_text, extracted = normalize_clause_text(raw_text)

        return ClauseFeatures(
            clause_id=clause["clause_id"],
            basic_clause_id=features.get("basic_clause_id", clause["clause_id"]),
            raw_text=raw_text,
            embedding_text=embedding_text,
            conj_dist=features.get("conj_dist", -1),
            born=features.get("born", 0),
            horn=features.get("horn", False),
            epr=features.get("epr", False)
        ), extracted

    def _wait_for_semantic_score(self, queue_for_component: PassiveQueue) -> None:
        started = time.monotonic()
        deadline = started + self.semantic_wait_timeout
        self.semantic_wait_count += 1
        while self.embedding_handler.pending_texts and not queue_for_component.has_live_semantic():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self.semantic_wait_timeout_count += 1
                break
            self.drain_embeddings(wait_timeout=remaining)
            self.freeze_target()
        self.semantic_wait_seconds += time.monotonic() - started

    def _try_build_target(self) -> None:
        if self.target is not None or not self.target_ids:
            return

        vectors: list[Vector] = []
        for clause_id in self.target_ids:
            record = self.records.get(clause_id)
            if record is None:
                return
            vector = self.embedding_handler.get_embedding(record.embedding_text)
            if vector is None:
                return
            vectors.append(vector)
        self.target = _centroid(vectors)
        self._trace(f"[rebuild] created conjecture centroid from {len(vectors)} clauses")
        self._score_available_records()

    def _score_available_records(self) -> None:
        if not self.pending_score_ids:
            return
        if self.target is None:
            return
        for clause_id in tuple(self.pending_score_ids): #!
            record = self.records.get(clause_id)
            if record is None:
                self.pending_score_ids.discard(clause_id)
                continue

            vector = self.embedding_handler.get_embedding(record.embedding_text)
            if vector is None:
                # Keep it pending until its embedding arrives.
                continue

            score = cosine_distance(vector, self.target)
            self.pending_score_ids.discard(clause_id)
            self._assign_semantic_score(record, score)

    def _queue(self, component_id: int) -> PassiveQueue:
        queue_for_component = self.queues.get(component_id)
        if queue_for_component is None:
            if self.heuristic == "fifo":
                queue_for_component = PassiveQueue(semantic_picks=0, age_picks=1)
            else:
                queue_for_component = PassiveQueue(self.semantic_picks, self.age_picks)
            self.queues[component_id] = queue_for_component
        return queue_for_component

    def _assign_semantic_score(
            self,
            record: ClauseFeatures,
            score: float,
    ) -> None:
        self.semantic_scores[record.clause_id] = score
        for passive_queue in self.queues.values():
            passive_queue.update_semantic(record, score)

    def _trace(self, message: str) -> None:
        if self.verbose and self.trace:
            print(f"[guidance] {message}", flush=True)

    def _clause_trace(self, event: str, **details: Any) -> None:
        emit_clause_trace(self.trace, event, **details)
