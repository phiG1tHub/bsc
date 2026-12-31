from __future__ import annotations

import time
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError
from typing import Any, Optional, Sequence

from clause_selection.clause_guidance import (
    ClauseFeatures,
    EmbeddingProvider,
    PassiveQueue,
    Vector,
    _centroid,
    cosine_distance,
    normalize_clause_text,
)
from clause_selection.guidance.i_guidance import IGuidance


class GuidanceWithFutures(IGuidance):
    """Sentence-embedding guidance backed directly by concurrent futures."""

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
        if semantic_batch_size < 1:
            raise ValueError("semantic_batch_size must be positive")
        if semantic_batch_wait_seconds < 0 or semantic_wait_timeout < 0:
            raise ValueError("semantic wait settings must be non-negative")

        print("initializing GuidanceWithFutures")
        self.provider = provider
        self.semantic_picks = semantic_picks
        self.age_picks = age_picks
        self.semantic_batch_size = semantic_batch_size
        # Retained for CLI compatibility. Futures are submitted per register
        # message, so no additional worker-side batching delay is necessary.
        self.semantic_batch_wait_seconds = semantic_batch_wait_seconds
        self.semantic_wait_timeout = semantic_wait_timeout
        self.verbose = verbose

        self.passive_queues_by_component_id: dict[int, PassiveQueue] = {}
        self.active: dict[int, set[int]] = {}
        self.records: dict[int, ClauseFeatures] = {}

        self.target_ids: set[int] = set()
        self.target_ids_frozen = False
        self.target_is_set = False
        self.target: Optional[Vector] = None

        self.embeddings_by_text = embedding_cache if embedding_cache is not None else {}
        self.semantic_scores: dict[int, float] = {}
        self.pending_score_ids: set[int] = set()

        self._executor = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="semantic-embedding",
        )
        self._embedding_futures: deque[
            tuple[Future[Sequence[Sequence[float]]], list[str]]
        ] = deque()
        self.pending_texts: set[str] = set()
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
        target_texts: list[str] = []
        other_texts: list[str] = []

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
                (target_texts if is_target else other_texts).append(text)

        new_texts = target_texts + other_texts
        for offset in range(0, len(new_texts), self.semantic_batch_size):
            texts = new_texts[offset:offset + self.semantic_batch_size]
            future = self._executor.submit(self._encode_batch, texts)
            self._embedding_futures.append((future, texts))

    def add_passive(self, component_id: int, clause_ids: list[int]) -> None:
        queue = self._queue(component_id)
        for clause_id in clause_ids:
            record = self.records.get(clause_id)
            if record is None:
                raise KeyError(f"clause {clause_id} was not registered")
            score = self.semantic_scores.get(clause_id)
            if score is None:
                self.pending_score_ids.add(clause_id)
            queue.add(record, score)

    def move_to_passive(self, component_id: int, clause_ids: list[int]) -> None:
        active = self.active.setdefault(component_id, set())
        for clause_id in clause_ids:
            active.discard(clause_id)
        self.add_passive(component_id, clause_ids)

    def pop_given(self, component_id: int) -> Optional[int]:
        self._drain_embeddings()
        self._freeze_target()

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

        for future, _ in self._embedding_futures:
            future.cancel()
        self._executor.shutdown(wait=True, cancel_futures=True)
        self._drain_embeddings()
        self._freeze_target()

    def _encode_batch(self, texts: list[str]) -> Sequence[Sequence[float]]:
        started = time.perf_counter()
        vectors = self.provider.encode(texts)
        if self.verbose:
            elapsed = time.perf_counter() - started
            print(
                f"[embedding] encoded {len(texts)} texts in {elapsed:.3f} seconds",
                flush=True,
            )
        return vectors

    def _drain_embeddings(self, wait_timeout: float = 0.0) -> None:
        waited = False
        while self._embedding_futures:
            future, texts = self._embedding_futures[0]
            if not future.done():
                if waited or wait_timeout <= 0:
                    break
                try:
                    future.result(timeout=wait_timeout)
                except TimeoutError:
                    break
                except Exception:
                    # Consume and account for the failed future below.
                    pass
                waited = True

            if not future.done():
                break

            self._embedding_futures.popleft()
            self.pending_texts.difference_update(texts)

            if future.cancelled():
                continue

            self.embedding_stats["embedding_batch_count"] += 1
            self.embedding_stats["embedding_text_count"] += len(texts)
            try:
                vectors = list(future.result())
                if len(vectors) != len(texts):
                    raise ValueError(
                        "embedding provider returned "
                        f"{len(vectors)} vectors for {len(texts)} texts"
                    )
            except Exception:
                self.embedding_stats["embedding_error_count"] += 1
                continue

            for text, vector in zip(texts, vectors):
                self.embeddings_by_text[text] = vector

    def _wait_for_target(self) -> None:
        started = time.monotonic()
        deadline = started + self.semantic_wait_timeout
        self.semantic_wait_count += 1

        while self.target is None and self.pending_texts:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self.semantic_wait_timeout_count += 1
                break
            self._drain_embeddings(wait_timeout=remaining)
            self._try_set_target()

        self._score_available_records()
        self.semantic_wait_seconds += time.monotonic() - started

    def _freeze_target(self) -> None:
        self.target_ids_frozen = True
        self._try_set_target()
        self._score_available_records()

    def _try_set_target(self) -> None:
        if self.target_is_set or not self.target_ids_frozen or not self.target_ids:
            return

        vectors: list[Vector] = []
        for clause_id in sorted(self.target_ids):
            record = self.records.get(clause_id)
            if record is None:
                return
            embedding = self.embeddings_by_text.get(record.embedding_text)
            if embedding is None:
                return
            vectors.append(embedding)

        self.target = _centroid(vectors)
        self.target_is_set = True

    def _score_available_records(self) -> None:
        if self.target is None:
            return
        for clause_id in tuple(self.pending_score_ids):
            record = self.records.get(clause_id)
            if record is None:
                self.pending_score_ids.discard(clause_id)
                continue
            embedding = self.embeddings_by_text.get(record.embedding_text)
            if embedding is None:
                continue
            score = cosine_distance(self.target, embedding)
            self.semantic_scores[clause_id] = score
            self.pending_score_ids.discard(clause_id)
            for queue in self.passive_queues_by_component_id.values():
                queue.update_semantic(record, score)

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
