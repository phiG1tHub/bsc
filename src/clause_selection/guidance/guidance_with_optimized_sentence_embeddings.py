from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError
from dataclasses import dataclass
from typing import Any, Optional, Sequence

import numpy as np

from clause_selection.clause_guidance import (
    ClauseFeatures,
    EmbeddingProvider,
    PassiveQueue,
    Vector,
    _centroid,
    normalize_clause_text,
)
from clause_selection.guidance.i_guidance import IGuidance
from clause_selection.guidance.passive_scoring import structural_score


@dataclass(frozen=True)
class _EmbeddingBatch:
    texts: list[str]
    vectors: Optional[Sequence[Sequence[float]]]
    error: Optional[Exception]
    elapsed_seconds: float


class GuidanceWithOptimizedSentenceEmbeddings(IGuidance):
    """Concurrent semantic guidance optimized for the protocol hot path.

    There is at most one model call in flight. Texts received while that call
    runs are coalesced into the next batch, and completed embeddings only wake
    clauses indexed under those texts.
    """

    def __init__(
            self,
            provider: EmbeddingProvider,
            embedding_cache: dict[str, Vector] | None = None,
            semantic_picks: int = 5,
            age_picks: int = 1,
            semantic_batch_size: int = 16,
            semantic_batch_wait_seconds: float = 0.0,
            semantic_wait_timeout: float = 0.0,
            verbose: bool = False,
    ) -> None:
        if semantic_batch_size < 1:
            raise ValueError("semantic_batch_size must be positive")
        if semantic_batch_wait_seconds < 0 or semantic_wait_timeout < 0:
            raise ValueError("semantic wait settings must be non-negative")

        print("initializing GuidanceWithOptimizedSentenceEmbeddings")
        self.provider = provider
        self.semantic_picks = semantic_picks
        self.age_picks = age_picks
        self.semantic_batch_size = semantic_batch_size
        self.semantic_batch_wait_seconds = semantic_batch_wait_seconds
        self.semantic_wait_timeout = semantic_wait_timeout
        self.verbose = verbose

        self.records: dict[int, ClauseFeatures] = {}
        self.passive_queues_by_component_id: dict[int, PassiveQueue] = {}
        self.active: dict[int, set[int]] = {}

        self.target_ids: set[int] = set()
        self.target_ids_frozen = False
        self.target: Optional[Vector] = None

        self.embeddings_by_text = embedding_cache if embedding_cache is not None else {}
        self.semantic_scores: dict[int, float] = {}
        self._waiting_clause_ids_by_text: dict[str, set[int]] = defaultdict(set)

        self._target_texts: deque[str] = deque()
        self._other_texts: deque[str] = deque()
        self.pending_texts: set[str] = set()
        self._queue_lock = threading.Lock()
        self._executor = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="semantic-embedding",
        )
        self._embedding_future: Optional[Future[_EmbeddingBatch]] = None
        self._closed = False

        self.selection_counts = {
            "semantic": 0,
            "structural_fallback": 0,
            "age": 0,
            "age_fallback": 0,
        }
        self.semantic_wait_count = 0
        self.semantic_wait_timeout_count = 0
        self.semantic_wait_seconds = 0.0
        self.embedding_stats = {
            "embedding_cache_hit_count": 0,
            "embedding_batch_count": 0,
            "embedding_text_count": 0,
            "embedding_error_count": 0,
        }

    def register(self, clauses: list[dict[str, Any]]) -> None:
        if self._closed:
            raise RuntimeError("cannot register clauses after guidance is closed")

        with self._queue_lock:
            for clause in clauses:
                record, _ = self._create_record(clause)
                self.records[record.clause_id] = record

                is_target = record.conj_dist == 0 and not self.target_ids_frozen
                if is_target:
                    self.target_ids.add(record.clause_id)

                text = record.embedding_text
                if text in self.embeddings_by_text:
                    self.embedding_stats["embedding_cache_hit_count"] += 1
                elif text not in self.pending_texts:
                    self.pending_texts.add(text)
                    (self._target_texts if is_target else self._other_texts).append(text)

        self._start_embedding_future()

    def add_passive(self, component_id: int, clause_ids: list[int]) -> None:
        queue = self._queue(component_id)
        records_and_scores: list[tuple[ClauseFeatures, Optional[float]]] = []
        ready_records: list[ClauseFeatures] = []
        ready_texts: list[str] = []
        ready_embeddings: list[Sequence[float]] = []

        for clause_id in clause_ids:
            record = self.records.get(clause_id)
            if record is None:
                raise KeyError(f"clause {clause_id} was not registered")

            score = self.semantic_scores.get(clause_id)
            embedding_is_ready = False
            if score is None and self.target is not None:
                embedding = self.embeddings_by_text.get(record.embedding_text)
                # if there was an embedding cache hit
                if embedding is not None:
                    embedding_is_ready = True
                    ready_records.append(record)
                    ready_texts.append(record.embedding_text)
                    ready_embeddings.append(embedding)
            if score is None and not embedding_is_ready:
                self._waiting_clause_ids_by_text[record.embedding_text].add(clause_id)
            records_and_scores.append((record, score))

        if ready_records: # embedding cache hit + target exists = ready
            for record, score in zip(
                    ready_records,
                    self._scores_for_texts(ready_texts, ready_embeddings),
            ):
                self.semantic_scores[record.clause_id] = score

        for record, score in records_and_scores:
            queue.add(record, self.semantic_scores.get(record.clause_id, score))

    def move_to_passive(self, component_id: int, clause_ids: list[int]) -> None:
        active = self.active.setdefault(component_id, set())
        for clause_id in clause_ids:
            active.discard(clause_id)
        self.add_passive(component_id, clause_ids)

    def pop_given(self, component_id: int) -> Optional[int]:
        completed_texts = self._drain_embeddings()
        target_created = self._freeze_target()
        if target_created:
            self._score_all_ready_clauses()
        elif completed_texts and self.target is not None:
            self._score_ready_texts(completed_texts)

        if self.target is None and self.pending_texts and self.semantic_wait_timeout > 0:
            self._wait_for_target()

        queue = self._queue(component_id)
        best = queue.pop_best()
        if best is not None:
            self.active.setdefault(component_id, set()).add(best)
            source = queue.last_selection_source
            if source is not None:
                self.selection_counts[source] += 1
        return best

    def scores(self, clause_ids: list[int]) -> list[float]:
        """Score a batch without selecting clauses or changing active sets.

        Internal costs are lower-is-better. Negate them for +external_score.
        One timeout bounds the whole batch, including target construction.
        """
        if not clause_ids:
            return []
        records = [self.records[clause_id] for clause_id in clause_ids]
        for record in records:
            if record.clause_id not in self.semantic_scores:
                self._waiting_clause_ids_by_text[record.embedding_text].add(record.clause_id)

        deadline = time.monotonic() + self.semantic_wait_timeout
        wait_started = None
        while True:
            self._drain_embeddings()
            self._freeze_target()
            self._score_all_ready_clauses()
            missing = [record for record in records
                       if record.clause_id not in self.semantic_scores]
            # A failed embedding or missing conjecture cannot become ready.
            can_progress = bool(self.target_ids) and any(
                self.records[target_id].embedding_text in self.pending_texts
                for target_id in self.target_ids
            ) if self.target is None else any(
                record.embedding_text in self.pending_texts for record in missing
            )
            if not missing or not can_progress or self.semantic_wait_timeout <= 0:
                break
            if wait_started is None:
                wait_started = time.monotonic()
                self.semantic_wait_count += 1
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self.semantic_wait_timeout_count += 1
                break
            self._drain_embeddings(wait_timeout=remaining)

        if wait_started is not None:
            self.semantic_wait_seconds += time.monotonic() - wait_started
        return [
            -self.semantic_scores[record.clause_id]
            if record.clause_id in self.semantic_scores
            else structural_score(record)
            for record in records
        ]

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
            **self.embedding_stats,
        }

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True

        with self._queue_lock:
            abandoned = list(self._target_texts) + list(self._other_texts)
            self._target_texts.clear()
            self._other_texts.clear()
            self.pending_texts.difference_update(abandoned)

        if self._embedding_future is not None:
            self._embedding_future.cancel()
        self._executor.shutdown(wait=True, cancel_futures=True)

        completed_texts = self._drain_embeddings()
        target_created = self._freeze_target()
        if target_created:
            self._score_all_ready_clauses()
        elif completed_texts and self.target is not None:
            self._score_ready_texts(completed_texts)

    def _start_embedding_future(self) -> None:
        if self._closed or self._embedding_future is not None:
            return
        with self._queue_lock:
            has_work = bool(self._target_texts or self._other_texts)
        if has_work:
            self._embedding_future = self._executor.submit(self._encode_next_batch)

    def _encode_next_batch(self) -> _EmbeddingBatch:
        with self._queue_lock:
            queued_count = len(self._target_texts) + len(self._other_texts)
        if queued_count < self.semantic_batch_size and self.semantic_batch_wait_seconds:
            time.sleep(self.semantic_batch_wait_seconds)

        with self._queue_lock:
            texts: list[str] = []
            while self._target_texts and len(texts) < self.semantic_batch_size:
                texts.append(self._target_texts.popleft())
            while self._other_texts and len(texts) < self.semantic_batch_size:
                texts.append(self._other_texts.popleft())

        if not texts:
            return _EmbeddingBatch([], [], None, 0.0)

        started = time.monotonic()
        try:
            vectors = self.provider.encode(texts)
            if len(vectors) != len(texts):
                raise ValueError(
                    "embedding provider returned "
                    f"{len(vectors)} vectors for {len(texts)} texts"
                )
            error = None
        except Exception as exc:
            vectors = None
            error = exc

        elapsed = time.monotonic() - started
        if self.verbose:
            if error is None:
                print(
                    f"[embedding] encoded {len(texts)} texts in {elapsed:.3f} seconds",
                    flush=True,
                )
            else:
                print(f"[embedding] batch failed: {error}", flush=True)
        return _EmbeddingBatch(texts, vectors, error, elapsed)

    def _drain_embeddings(self, wait_timeout: float = 0.0) -> set[str]:
        completed_texts: set[str] = set()
        deadline = time.monotonic() + wait_timeout

        while self._embedding_future is not None:
            future = self._embedding_future
            if not future.done():
                remaining = deadline - time.monotonic()
                if wait_timeout <= 0 or remaining <= 0:
                    break
                try:
                    future.result(timeout=remaining)
                except TimeoutError:
                    break

            if future.cancelled():
                self._embedding_future = None
                break

            batch = future.result()
            self._embedding_future = None
            self.pending_texts.difference_update(batch.texts)

            if batch.texts:
                self.embedding_stats["embedding_batch_count"] += 1
                self.embedding_stats["embedding_text_count"] += len(batch.texts)
            if batch.error is not None:
                self.embedding_stats["embedding_error_count"] += 1
            elif batch.vectors is not None:
                for text, vector in zip(batch.texts, batch.vectors):
                    self.embeddings_by_text[text] = vector
                    completed_texts.add(text)

            self._start_embedding_future()

        return completed_texts

    def _wait_for_target(self) -> None:
        started = time.monotonic()
        deadline = started + self.semantic_wait_timeout
        self.semantic_wait_count += 1

        while self.target is None and self.pending_texts:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self.semantic_wait_timeout_count += 1
                break
            completed_texts = self._drain_embeddings(wait_timeout=remaining)
            target_created = self._freeze_target()
            if target_created:
                self._score_all_ready_clauses()
            elif completed_texts and self.target is not None:
                self._score_ready_texts(completed_texts)

        self.semantic_wait_seconds += time.monotonic() - started

    def _freeze_target(self) -> bool:
        self.target_ids_frozen = True
        if self.target is not None or not self.target_ids:
            return False

        vectors: list[Vector] = []
        for clause_id in sorted(self.target_ids):
            record = self.records.get(clause_id)
            if record is None:
                return False
            embedding = self.embeddings_by_text.get(record.embedding_text)
            if embedding is None:
                return False
            vectors.append(embedding)

        self.target = _centroid(vectors)
        return True

    def _score_all_ready_clauses(self) -> None:
        ready_texts = [
            text
            for text in self._waiting_clause_ids_by_text
            if text in self.embeddings_by_text
        ]
        self._score_ready_texts(ready_texts)

    def _score_ready_texts(self, texts: Sequence[str]) -> None:
        if self.target is None:
            return

        ready_texts = [
            text
            for text in dict.fromkeys(texts)
            if text in self._waiting_clause_ids_by_text
            and text in self.embeddings_by_text
        ]
        if not ready_texts:
            return

        embeddings = [self.embeddings_by_text[text] for text in ready_texts]
        distances = self._scores_for_texts(ready_texts, embeddings)
        for text, score in zip(ready_texts, distances):
            clause_ids = self._waiting_clause_ids_by_text.pop(text)
            for clause_id in clause_ids:
                record = self.records.get(clause_id)
                if record is None:
                    continue
                self.semantic_scores[clause_id] = score
                for queue in self.passive_queues_by_component_id.values():
                    queue.update_semantic(record, score)

    def _cosine_distances(self, embeddings: Sequence[Sequence[float]]) -> list[float]:
        assert self.target is not None
        matrix = np.asarray(embeddings, dtype=float)
        target = np.asarray(self.target, dtype=float)
        norms = np.linalg.norm(matrix, axis=1)
        target_norm = np.linalg.norm(target)
        if target_norm == 0.0 or np.any(norms == 0.0):
            raise ValueError("cosine distance is undefined for zero vectors")
        return (1.0 - (matrix @ target) / (norms * target_norm)).tolist()

    def _scores_for_texts(
            self,
            texts: Sequence[str],
            embeddings: Sequence[Sequence[float]],
    ) -> list[float]:
        return self._cosine_distances(embeddings)

    def _queue(self, component_id: int) -> PassiveQueue:
        queue = self.passive_queues_by_component_id.get(component_id)
        if queue is None:
            queue = PassiveQueue(self.semantic_picks, self.age_picks)
            self.passive_queues_by_component_id[component_id] = queue
        return queue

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
