import time
from typing import Any, Optional

from clause_selection.clause_guidance import (
    ClauseFeatures,
    EmbeddingProvider,
    PassiveQueue,
    Vector,
    _centroid,
    cosine_distance,
    normalize_clause_text,
)
from clause_selection.embeddings.embedding_handler import EmbeddingHandler
from clause_selection.guidance.i_guidance import IGuidance


class GuidanceWithSentenceEmbeddings(IGuidance):
    """Select clauses semantically without blocking clause registration."""

    def __init__(
            self,
            provider: EmbeddingProvider,
            embedding_cache: dict[str, Vector] | None = None,
            semantic_picks: int = 5,
            age_picks: int = 1,
            semantic_batch_size: int = 64,
            semantic_batch_wait_seconds: float = 0.005,
            semantic_wait_timeout: float = 0.0,
            verbose: bool = False,
    ) -> None:
        print("initializing GuidanceWithSentenceEmbeddings")
        self.provider = provider
        self.semantic_picks = semantic_picks
        self.age_picks = age_picks
        self.semantic_wait_timeout = semantic_wait_timeout

        self.passive_queues_by_component_id: dict[int, PassiveQueue] = {}
        self.active: dict[int, set[int]] = {}
        self.records: dict[int, ClauseFeatures] = {}

        self.target_ids: set[int] = set()
        self.target_ids_frozen = False
        self.target_is_set = False
        self.target: Optional[Vector] = None

        self.embedding_handler = EmbeddingHandler(
            provider=provider,
            cache=embedding_cache,
            batch_size=semantic_batch_size,
            batch_wait_seconds=semantic_batch_wait_seconds,
            verbose=verbose,
        )
        # Preserve the public cache attribute used by existing callers/tests.
        self.embeddings_by_text = self.embedding_handler.embedding_cache

        self.semantic_scores: dict[int, float] = {}
        self.pending_score_ids: set[int] = set()
        self.selection_counts = {
            "semantic": 0,
            "structural_fallback": 0,
            "age": 0,
            "age_fallback": 0,
        }
        self.semantic_wait_count = 0
        self.semantic_wait_timeout_count = 0
        self.semantic_wait_seconds = 0.0

    def register(self, clauses: list[dict[str, Any]]) -> None:
        new_texts: list[str] = []
        new_target_texts: set[str] = set()

        for clause in clauses:
            record, _ = self._create_record(clause)
            self.records[record.clause_id] = record

            if record.conj_dist == 0 and not self.target_ids_frozen:
                self.target_ids.add(record.clause_id)
                new_target_texts.add(record.embedding_text)

            if self.embedding_handler.should_embed(record):
                new_texts.append(record.embedding_text)

        if new_texts:
            # Ensure a missing conjecture embedding is in the first model batch.
            new_texts.sort(key=lambda text: text not in new_target_texts)
            self.embedding_handler.submit_batch(new_texts)

    def add_passive(self, component_id: int, clause_ids: list[int]) -> None:
        self._drain_embeddings()

        records_and_scores: list[tuple[ClauseFeatures, Optional[float]]] = []
        for clause_id in clause_ids:
            record = self.records.get(clause_id)
            if record is None:
                raise KeyError(f"clause {clause_id} was not registered")

            score = self.semantic_scores.get(clause_id)
            if score is None:
                score = self._score_if_ready(record)
            if score is None:
                self.pending_score_ids.add(clause_id)
            records_and_scores.append((record, score))

        queue = self._queue(component_id)
        for record, score in records_and_scores:
            queue.add(record, score)

    def move_to_passive(self, component_id: int, clause_ids: list[int]) -> None:
        active = self.active.setdefault(component_id, set())
        for clause_id in clause_ids:
            active.discard(clause_id)
        self.add_passive(component_id, clause_ids)

    def pop_given(self, component_id: int) -> Optional[int]:
        self._drain_embeddings()
        self._freeze_target()

        if (
                self.target is None
                and self.embedding_handler.pending_texts
                and self.semantic_wait_timeout > 0
        ):
            self._wait_for_target()

        queue = self._queue(component_id)
        best = queue.pop_best()
        if best is not None:
            self.active.setdefault(component_id, set()).add(best)
            source = queue.last_selection_source
            if source is not None:
                self.selection_counts[source] += 1
        return best

    def simplified_clauses(self, component_id: int, clause_ids: list[int]) -> None:
        queue = self.passive_queues_by_component_id.get(component_id)
        active = self.active.get(component_id)
        for clause_id in clause_ids:
            if queue is not None:
                queue.discard(clause_id)
            if active is not None:
                active.discard(clause_id)

    def metrics(self) -> dict[str, Any]:
        guided = (
            self.selection_counts["semantic"]
            + self.selection_counts["structural_fallback"]
        )
        fallback_percentage = (
            100.0 * self.selection_counts["structural_fallback"] / guided
            if guided
            else 0.0
        )
        return {
            "given_clause_selections": sum(self.selection_counts.values()),
            "semantic_selections": self.selection_counts["semantic"],
            "structural_fallback_selections": self.selection_counts["structural_fallback"],
            "age_selections": self.selection_counts["age"],
            "age_fallback_selections": self.selection_counts["age_fallback"],
            "structural_fallback_percentage": fallback_percentage,
            "semantic_wait_count": self.semantic_wait_count,
            "semantic_wait_timeout_count": self.semantic_wait_timeout_count,
            "semantic_wait_seconds": self.semantic_wait_seconds,
            **self.embedding_handler.stats,
        }

    def close(self) -> None:
        self.embedding_handler.close()
        self._try_set_target()
        self._score_available_records()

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
            epr=features.get("epr", False),
        ), extracted

    def _queue(self, component_id: int) -> PassiveQueue:
        queue = self.passive_queues_by_component_id.get(component_id)
        if queue is None:
            queue = PassiveQueue(self.semantic_picks, self.age_picks)
            self.passive_queues_by_component_id[component_id] = queue
        return queue

    def _freeze_target(self) -> None:
        self.target_ids_frozen = True
        self._try_set_target()
        self._score_available_records()

    def _try_set_target(self) -> None:
        if self.target_is_set or not self.target_ids_frozen or not self.target_ids:
            return

        target_vectors: list[Vector] = []
        for clause_id in sorted(self.target_ids):
            record = self.records.get(clause_id)
            if record is None:
                return
            embedding = self.embeddings_by_text.get(record.embedding_text)
            if embedding is None:
                return
            target_vectors.append(embedding)

        self.target = _centroid(target_vectors)
        self.target_is_set = True

    def _score_if_ready(self, record: ClauseFeatures) -> Optional[float]:
        if self.target is None:
            return None
        embedding = self.embeddings_by_text.get(record.embedding_text)
        if embedding is None:
            return None
        score = cosine_distance(self.target, embedding)
        self.semantic_scores[record.clause_id] = score
        return score

    def _score_available_records(self) -> None:
        if self.target is None:
            return
        for clause_id in tuple(self.pending_score_ids):
            record = self.records.get(clause_id)
            if record is None:
                self.pending_score_ids.discard(clause_id)
                continue
            score = self._score_if_ready(record)
            if score is None:
                continue
            self.pending_score_ids.discard(clause_id)
            for queue in self.passive_queues_by_component_id.values():
                queue.update_semantic(record, score)

    def _drain_embeddings(self, wait_timeout: float = 0.0) -> None:
        self.embedding_handler.drain(wait_timeout)
        self._try_set_target()
        self._score_available_records()

    def _wait_for_target(self) -> None:
        started = time.monotonic()
        deadline = started + self.semantic_wait_timeout
        self.semantic_wait_count += 1

        while self.target is None and self.embedding_handler.pending_texts:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self.semantic_wait_timeout_count += 1
                break
            self._drain_embeddings(wait_timeout=remaining)

        self.semantic_wait_seconds += time.monotonic() - started
