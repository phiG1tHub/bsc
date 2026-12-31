from __future__ import annotations

import hashlib
import re
import threading
from collections import Counter
from dataclasses import dataclass, field
from typing import Sequence

import numpy as np

from clause_selection.clause_guidance import EmbeddingProvider

_TPTP_SYMBOL_RE = re.compile(
    r"'(?P<quoted>(?:\\.|[^'])*)'|(?P<plain>\$?[A-Za-z_][A-Za-z0-9_$]*)"
)
_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Za-z])(?=[0-9])")
_NON_WORD = re.compile(r"[^A-Za-z0-9]+")
_IGNORED_TPTP_SYMBOLS = {
    "$false", "$i", "$int", "$o", "$rat", "$real", "$tType", "$true",
}


def extract_tptp_symbols(text: str) -> list[str]:
    """Extract predicate/function/constant names from a normalized TPTP formula."""
    symbols: list[str] = []
    for match in _TPTP_SYMBOL_RE.finditer(text):
        quoted = match.group("quoted")
        symbol = quoted if quoted is not None else match.group("plain")
        if quoted is None and (symbol[0].isupper() or symbol.startswith("_")):
            continue
        if symbol in _IGNORED_TPTP_SYMBOLS:
            continue
        symbols.append(symbol)
    return symbols


def symbol_to_embedding_text(symbol: str) -> str:
    """Expose identifier structure to an English subword tokenizer."""
    original = symbol.lstrip("$")
    separated = _NON_WORD.sub(" ", original)
    separated = _CAMEL_BOUNDARY.sub(" ", separated)
    useful_parts = [part for part in separated.split() if len(part) > 1]
    return " ".join(useful_parts) or original


@dataclass
class _SharedSymbolCache:
    vectors: dict[str, np.ndarray] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)


class Model2VecSymbolSimilarityScorer:
    """Generic symbol weights for TPTP, backed by the same Model2Vec model."""

    def __init__(
        self,
        provider: EmbeddingProvider,
        *,
        aggregation: str = "mean",
        shared_cache: _SharedSymbolCache | None = None,
    ) -> None:
        if aggregation not in {"e_funweight", "min", "mean", "sum"}:
            raise ValueError("aggregation must be one of: e_funweight, min, mean, sum")
        self.provider = provider
        self._aggregation = aggregation
        self._shared_cache = shared_cache or _SharedSymbolCache()
        self._prepared_text: str | None = None
        self._target_vector: np.ndarray | None = None
        self._clause_score_cache: dict[str, float | None] = {}

        self.target_fingerprint: str | None = None
        self.target_generation = 0
        self.target_symbol_count = 0
        self.mapped_target_symbol_count = 0
        self.embedded_target_symbol_count = 0
        self.mapping_percentage = 0.0
        self.embedded_mapping_percentage = 0.0
        self.symbol_embedding_cache_hit_count = 0
        self.symbol_embedding_text_count = 0

    @property
    def model_id(self) -> str:
        return f"{self.provider.model_id}:tptp-symbols:{self._aggregation}"

    def for_session(self) -> "Model2VecSymbolSimilarityScorer":
        return Model2VecSymbolSimilarityScorer(
            self.provider,
            aggregation=self._aggregation,
            shared_cache=self._shared_cache,
        )

    def prepare_target(self, conjecture_text: str) -> bool:
        if self._prepared_text == conjecture_text:
            return self._target_vector is not None

        self._prepared_text = conjecture_text
        self.target_fingerprint = hashlib.sha256(conjecture_text.encode("utf-8")).hexdigest()
        self.target_generation += 1
        self._clause_score_cache.clear()

        symbols = list(dict.fromkeys(extract_tptp_symbols(conjecture_text)))
        self.target_symbol_count = len(symbols)
        self.mapped_target_symbol_count = len(symbols)
        vectors = self._vectors_for_symbols(symbols)
        self.embedded_target_symbol_count = len(vectors)
        self.mapping_percentage = 100.0 if symbols else 0.0
        self.embedded_mapping_percentage = (
            100.0 * len(vectors) / len(symbols) if symbols else 0.0
        )
        self._target_vector = self._centroid(vectors)
        return self._target_vector is not None

    def score_clause(self, clause_text: str) -> float | None:
        cached = self._clause_score_cache.get(clause_text)
        if cached is not None or clause_text in self._clause_score_cache:
            return cached
        if self._target_vector is None:
            return None

        occurrences = extract_tptp_symbols(clause_text)
        unique_symbols = list(dict.fromkeys(occurrences))
        vectors_by_symbol = dict(zip(unique_symbols, self._vectors_for_symbols(unique_symbols)))
        weighted_distances = [
            (symbol, self._distance(vector, self._target_vector))
            for symbol, vector in vectors_by_symbol.items()
        ]
        if not weighted_distances:
            self._clause_score_cache[clause_text] = None
            return None

        if self._aggregation == "e_funweight":
            counts = Counter(occurrences)
            score = sum(
                counts[symbol] * int(500.0 * distance)
                for symbol, distance in weighted_distances
            )
        else:
            distances = [distance for _, distance in weighted_distances]
            if self._aggregation == "min":
                score = min(distances)
            elif self._aggregation == "mean":
                score = sum(distances) / len(distances)
            else:
                score = sum(distances)
        result = float(score)
        self._clause_score_cache[clause_text] = result
        return result

    def normalized_score_clause(self, clause_text: str) -> float | None:
        score = self.score_clause(clause_text)
        if score is None:
            return None
        if self._aggregation == "e_funweight":
            return score / (score + 1000.0) if score > 0.0 else 0.0
        symbol_count = len(set(extract_tptp_symbols(clause_text)))
        maximum = 2.0 * symbol_count if self._aggregation == "sum" else 2.0
        return min(max(score / maximum, 0.0), 1.0) if maximum else None

    def metrics(self) -> dict[str, int]:
        return {
            "symbol_embedding_cache_hit_count": self.symbol_embedding_cache_hit_count,
            "symbol_embedding_text_count": self.symbol_embedding_text_count,
        }

    def _vectors_for_symbols(self, symbols: Sequence[str]) -> list[np.ndarray]:
        if not symbols:
            return []
        texts = [symbol_to_embedding_text(symbol) for symbol in symbols]
        with self._shared_cache.lock:
            missing = list(dict.fromkeys(
                text for text in texts if text not in self._shared_cache.vectors
            ))
            self.symbol_embedding_cache_hit_count += len(texts) - len(missing)
            if missing:
                encoded = self.provider.encode(missing)
                self.symbol_embedding_text_count += len(missing)
                for text, vector in zip(missing, encoded):
                    array = np.asarray(vector, dtype=np.float32)
                    if array.ndim == 1 and np.linalg.norm(array) > 0.0:
                        self._shared_cache.vectors[text] = array
            return [
                self._shared_cache.vectors[text]
                for text in texts
                if text in self._shared_cache.vectors
            ]

    @staticmethod
    def _centroid(vectors: Sequence[np.ndarray]) -> np.ndarray | None:
        if not vectors:
            return None
        centroid = np.mean(np.asarray(vectors, dtype=np.float32), axis=0)
        norm = np.linalg.norm(centroid)
        return centroid / norm if norm > 0.0 else None

    @staticmethod
    def _distance(left: np.ndarray, right: np.ndarray) -> float:
        denominator = np.linalg.norm(left) * np.linalg.norm(right)
        if denominator == 0.0:
            return 2.0
        return 1.0 - float(np.dot(left, right) / denominator)
