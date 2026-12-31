"""Bounded, conjecture-first embedding batches; only the caller updates state."""

from __future__ import annotations

import threading
import time
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError
from dataclasses import dataclass
from typing import Sequence

from clause_selection.clause_guidance import EmbeddingProvider, Vector


@dataclass(frozen=True)
class _Batch:
    texts: list[str]
    vectors: Sequence[Sequence[float]] | None
    error: Exception | None


class Embeddings:
    """At most one model call in flight; registrations coalesce into later batches.

    A cache belongs to one provider/model. Share it between proof sessions using
    the same model; serialize shared providers outside this class when needed.
    """

    def __init__(self, provider: EmbeddingProvider, cache: dict[str, Vector] | None,
                 batch_size: int, batch_wait_seconds: float) -> None:
        self.provider = provider
        self.cache = cache if cache is not None else {}
        self.batch_size = batch_size
        self.batch_wait_seconds = batch_wait_seconds
        self.pending: set[str] = set()
        self._targets: deque[str] = deque()
        self._others: deque[str] = deque()
        self._lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="guidance-embedding")
        self._future: Future[_Batch] | None = None
        self._closed = False
        self.stats = dict.fromkeys((
            "embedding_cache_hit_count", "embedding_batch_count",
            "embedding_text_count", "embedding_error_count",
        ), 0)

    def submit(self, texts: list[tuple[str, bool]]) -> None:
        if self._closed:
            raise RuntimeError("embedding scheduler is closed")
        with self._lock:
            for text, is_target in texts:
                if text in self.cache:
                    self.stats["embedding_cache_hit_count"] += 1
                elif text not in self.pending:
                    self.pending.add(text)
                    (self._targets if is_target else self._others).append(text)
                elif is_target and text in self._others:
                    # A repeated formula may acquire a conjecture role later.
                    self._others.remove(text)
                    self._targets.append(text)
        self._start()

    def _start(self) -> None:
        if self._closed or self._future is not None:
            return
        with self._lock:
            has_work = bool(self._targets or self._others)
        if has_work:
            self._future = self._executor.submit(self._encode)

    def _encode(self) -> _Batch:
        with self._lock:
            count = len(self._targets) + len(self._others)
        if count < self.batch_size and self.batch_wait_seconds:
            time.sleep(self.batch_wait_seconds)
        with self._lock:
            texts: list[str] = []
            for source in (self._targets, self._others):
                while source and len(texts) < self.batch_size:
                    texts.append(source.popleft())
        try:
            vectors = self.provider.encode(texts) if texts else []
            if len(vectors) != len(texts):
                raise ValueError("embedding provider returned the wrong vector count")
            return _Batch(texts, vectors, None)
        except Exception as exc:
            return _Batch(texts, None, exc)

    def drain(self, wait_timeout: float = 0.0) -> set[str]:
        completed: set[str] = set()
        deadline = time.monotonic() + wait_timeout
        while self._future is not None:
            future = self._future
            if not future.done():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                try:
                    future.result(timeout=remaining)
                except TimeoutError:
                    break
            self._future = None
            if future.cancelled():
                break
            batch = future.result()
            self.pending.difference_update(batch.texts)
            if batch.texts:
                self.stats["embedding_batch_count"] += 1
                self.stats["embedding_text_count"] += len(batch.texts)
            if batch.error is not None:
                self.stats["embedding_error_count"] += 1
            elif batch.vectors is not None:
                for text, vector in zip(batch.texts, batch.vectors):
                    self.cache[text] = vector
                    completed.add(text)
            self._start()
        return completed

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        with self._lock:
            self.pending.difference_update(self._targets)
            self.pending.difference_update(self._others)
            self._targets.clear()
            self._others.clear()
        if self._future is not None:
            # Waiting for the in-flight model call preserves its result and
            # avoids leaving its texts permanently pending after cancellation.
            self._executor.shutdown(wait=True, cancel_futures=False)
        else:
            self._executor.shutdown(wait=True)
        self.drain()
