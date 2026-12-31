"""Scoring policies contain no passive queues or active-clause state."""

from __future__ import annotations

from typing import Any, Protocol

import numpy as np

from clause_selection.clause_guidance import ClauseFeatures, _centroid

from .embeddings import Embeddings


class SymbolScorer(Protocol):
    def prepare_target(self, conjecture_text: str) -> bool: ...
    def score_clause(self, clause_text: str) -> float | None: ...
    def normalized_score_clause(self, clause_text: str) -> float | None: ...


class Scoring:
    """No scores means selection uses the shared structural/age fallback."""

    def register(self, records: list[ClauseFeatures], target_ids: set[int]) -> None:
        pass

    def freeze(self, targets: list[ClauseFeatures]) -> None:
        pass

    def scores(self, texts: set[str], wait_timeout: float = 0.0) -> dict[str, float]:
        return {}

    @property
    def pending(self) -> bool:
        return False

    def metrics(self) -> dict[str, Any]:
        return {}

    def close(self) -> None:
        pass


class SymbolScoring(Scoring):
    """Numberbatch or Model2Vec symbol scores, using a fresh scorer per proof."""

    def __init__(self, scorer: SymbolScorer) -> None:
        self.scorer = scorer
        self.ready = False
        self._attempted: set[str] = set()
        self._cached_scores: dict[str, float] = {}

    def freeze(self, targets: list[ClauseFeatures]) -> None:
        self.ready = self.scorer.prepare_target("\n".join(r.embedding_text for r in targets))

    def scores(self, texts: set[str], wait_timeout: float = 0.0) -> dict[str, float]:
        if not self.ready:
            return {}
        result = {text: self._cached_scores[text] for text in texts & self._cached_scores.keys()}
        for text in sorted(texts - self._attempted):
            self._attempted.add(text)
            score = self.scorer.score_clause(text)
            if score is not None:
                result[text] = score
        self._cached_scores.update(result)
        return result

    def metrics(self) -> dict[str, Any]:
        result = {
            name: getattr(self.scorer, name, "" if name == "target_fingerprint" else 0)
            for name in (
                "target_fingerprint", "target_symbol_count", "mapped_target_symbol_count",
                "embedded_target_symbol_count", "mapping_percentage", "embedded_mapping_percentage",
            )
        }
        result["target_fingerprint"] = result["target_fingerprint"] or ""
        extra_metrics = getattr(self.scorer, "metrics", None)
        if callable(extra_metrics):
            result.update(extra_metrics())
        return result


class SentenceScoring(Scoring):
    """Vectorized cosine distance, optionally fused with normalized symbol scores."""

    def __init__(self, embeddings: Embeddings, symbols: SymbolScoring | None = None,
                 symbol_weight: float = 0.0) -> None:
        self.embeddings = embeddings
        self.symbols = symbols
        self.symbol_weight = symbol_weight
        self._targets: list[ClauseFeatures] | None = None
        self.target = None
        self._cached_scores: dict[str, float] = {}
        self.hybrid_symbol_score_count = 0
        self.hybrid_sentence_only_score_count = 0

    def register(self, records: list[ClauseFeatures], target_ids: set[int]) -> None:
        self.embeddings.submit([(r.embedding_text, r.clause_id in target_ids) for r in records])

    def freeze(self, targets: list[ClauseFeatures]) -> None:
        self._targets = targets
        if self.symbols is not None:
            self.symbols.freeze(targets)

    @property
    def pending(self) -> bool:
        return bool(self.embeddings.pending)

    def scores(self, texts: set[str], wait_timeout: float = 0.0) -> dict[str, float]:
        self.embeddings.drain(wait_timeout)
        if self._targets is None:
            return {}

        result = {text: self._cached_scores[text] for text in texts & self._cached_scores.keys()}
        missing = texts - result.keys()
        # A pure-symbol hybrid can score before any sentence future completes.
        if self.symbols is not None and self.symbols.ready and self.symbol_weight == 1.0:
            for text in sorted(missing):
                score = self.symbols.scorer.normalized_score_clause(text)
                if score is not None:
                    result[text] = 2.0 * score
                    self.hybrid_symbol_score_count += 1
            missing = texts - result.keys()

        if self.target is None and self._targets:
            vectors = [self.embeddings.cache.get(r.embedding_text) for r in self._targets]
            if all(v is not None for v in vectors):
                self.target = _centroid(vectors)

        if self.target is not None:
            ready = sorted(text for text in missing if text in self.embeddings.cache)
            if ready:
                matrix = np.asarray([self.embeddings.cache[text] for text in ready], dtype=float)
                target = np.asarray(self.target, dtype=float)
                norms = np.linalg.norm(matrix, axis=1) * np.linalg.norm(target)
                if np.any(norms == 0.0):
                    raise ValueError("cosine distance is undefined for zero vectors")
                distances = 1.0 - (matrix @ target) / norms
                for text, sentence_score in zip(ready, distances.tolist()):
                    score = sentence_score
                    if self.symbols is not None:
                        symbol_score = (
                            self.symbols.scorer.normalized_score_clause(text)
                            if self.symbols.ready and self.symbol_weight > 0.0 else None
                        )
                        if symbol_score is None:
                            self.hybrid_sentence_only_score_count += 1
                        else:
                            score = (1.0 - self.symbol_weight) * sentence_score + 2.0 * self.symbol_weight * symbol_score
                            self.hybrid_symbol_score_count += 1
                    result[text] = score
        self._cached_scores.update(result)
        return result

    def metrics(self) -> dict[str, Any]:
        result = dict(self.embeddings.stats)
        if self.symbols is not None:
            result.update(self.symbols.metrics())
            result.update(
                hybrid_symbol_score_count=self.hybrid_symbol_score_count,
                hybrid_sentence_only_score_count=self.hybrid_sentence_only_score_count,
            )
        return result

    def close(self) -> None:
        self.embeddings.close()
