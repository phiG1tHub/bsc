from __future__ import annotations

import queue
import threading
import time
from typing import Optional

from clause_selection.clause_guidance import (
    ClauseFeatures,
    EmbeddingProvider,
    Vector,
)


class EmbeddingHandler:

    def __init__(self,
                 provider : EmbeddingProvider,
                 cache,
                 batch_size,
                 verbose,
                 batch_wait_seconds: float = 0.005,
                 ):
        self.provider = provider
        self.embedding_cache = cache if cache is not None else {}
        self.batch_size = batch_size
        self.verbose = verbose

        self.pending_texts: set[str] = set()

        self.worker = (
            EmbeddingWorker(
                provider,
                verbose,
                max_batch_size=batch_size,
                batch_wait_seconds=batch_wait_seconds,
            )
            if provider else None
        )

        self.stats = {
            "embedding_cache_hit_count": 0,
            "embedding_batch_count": 0,
            "embedding_text_count": 0,
            "embedding_error_count": 0,
        }

    def should_embed(self, clause: ClauseFeatures) -> bool:
        """Returns True if clause is not embedded or waiting for embedding"""
        if self.worker is None:
            return False
        if clause.embedding_text in self.embedding_cache:
            self.stats["embedding_cache_hit_count"] += 1
            return False
        if clause.embedding_text not in self.pending_texts:
            self.pending_texts.add(clause.embedding_text)
            return True
        return False


    def submit_batch(self, texts: list[str], priority_target: bool = False) -> None:
        if not texts or self.worker is None:
            return
        # if priority_target:
        #     # Put conjecture-related texts first
        #     texts = sorted(texts, key=lambda t: t not in self._get_target_texts())

        self.worker.submit(texts)
        self._trace(f"queued embedding texts={len(texts)}")

    def get_embedding(self, text: str) -> Vector | None:
        return self.embedding_cache.get(text)


    def drain(self, wait_timeout: float = 0.0) -> None:
        """ empties worker result queue, blocks at most 'timeout' seconds and then goes over to no wait """
        if self.worker is None:
            return

        # Phase 1: Optional blocking wait for the very first item i.e. the conjecture
        if wait_timeout > 0:
            try:
                # Block the main thread for up to wait_timeout seconds
                texts, vectors, error, elapsed = self.worker.results.get(timeout=wait_timeout)
                self._process_result(texts, vectors, error, elapsed)
            except queue.Empty:
                return

        # Phase 2: Consume everything else currently sitting in the queue without blocking
        while True:
            try:
                texts, vectors, error, elapsed = self.worker.results.get_nowait()
                self._process_result(texts, vectors, error, elapsed)
            except queue.Empty:
                break

    def _process_result(self, texts, vectors, error, elapsed) -> None:
        """Helper method makes code clean, the while try, expect control follow jump clear and avoid repeat logic."""
        self.pending_texts.difference_update(texts)
        self.stats["embedding_batch_count"] += 1
        self.stats["embedding_text_count"] += len(texts)

        if error is not None:
            self.stats["embedding_error_count"] += 1
            self._trace(f"Embedding batch failed; using structural fallback: {error}")
            return

        assert vectors is not None
        for text, vector in zip(texts, vectors):
            self.embedding_cache[text] = vector
        self._trace(f"embedded batch size={len(texts)} seconds={elapsed:.3f}")

    def close(self) -> None:
        if self.worker is not None:
            self.drain()
            self.worker.close()
            self.drain()

    def _trace(self, srt):
        if self.verbose:
            print(srt, flush=True)


class EmbeddingWorker:

    """
    An EmbeddingWorker represents a thread which takes strings from a stack
    and computes the embedding of those strings
    and puts then in a result queue.
    """

    def __init__(
            self,
            provider: EmbeddingProvider,
            verbose: bool,
            max_batch_size: int = 64,
            batch_wait_seconds: float = 0.005,
    ) -> None:
        if max_batch_size < 1:
            raise ValueError("max_batch_size must be positive")
        if batch_wait_seconds < 0:
            raise ValueError("batch_wait_seconds must be non-negative")
        # the provider is an abstraction of a model that can somehow encode the strings.
        self.provider = provider
        self.verbose = verbose
        self.max_batch_size = max_batch_size
        self.batch_wait_seconds = batch_wait_seconds
        # Queue texts individually so consecutive register_clauses messages can
        # share one model call without exceeding max_batch_size.
        self.requests: queue.Queue[Optional[str]] = queue.Queue()
        self.results: queue.Queue[tuple[list[str], Optional[list[Vector]], Optional[Exception], float]] = queue.Queue()
        self.thread = threading.Thread(target=self._run, daemon=True, name="clause-embedding-worker")
        self.thread.start()

    def submit(self, texts: list[str]) -> None:
        for text in texts:
            self.requests.put(text)

    def close(self) -> None:
        # Do not let a completed problem's backlog keep using the shared model
        # while the next connection is already searching. The worker may finish
        # its current batch, then it sees the stop marker immediately.
        while True:
            try:
                self.requests.get_nowait()
            except queue.Empty:
                break
        self.requests.put(None)
        self.thread.join(timeout=2.0)

    def _run(self) -> None:
        while True:
            first_text = self.requests.get()
            if first_text is None:
                return
            texts = [first_text]
            stop_after_batch = False
            deadline = time.monotonic() + self.batch_wait_seconds
            while len(texts) < self.max_batch_size:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                try:
                    text = self.requests.get(timeout=remaining)
                except queue.Empty:
                    break
                if text is None:
                    stop_after_batch = True
                    break
                texts.append(text)

            started = time.monotonic()
            try:
                start = time.perf_counter_ns()
                vectors = self.provider.encode(texts)
                end = time.perf_counter_ns()

                if self.verbose:
                    elapsed_seconds = (end - start) / 1_000_000_000
                    print(f"[embedding] encoded {len(texts)} texts in {elapsed_seconds:.3f} seconds", flush=True)

                if len(vectors) != len(texts):
                    raise ValueError("embedding provider returned the wrong vector count")
                self.results.put((texts, vectors, None, time.monotonic() - started))
            except Exception as exc:  # keep proof search on structural fallback
                self.results.put((texts, None, exc, time.monotonic() - started))
            if stop_after_batch:
                return
