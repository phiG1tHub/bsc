from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Optional

import numpy as np

from clause_selection.clause_guidance import Vector, cosine_distance
from clause_selection.schon_method import DEFAULT_EMBEDDINGS_PATH, DEFAULT_MAPPING_PATH
from clause_selection.schon_method.helper import (
    SimpleVectors,
    load_embeddings,
    load_mapping,
)
from clause_selection.schon_method.helper import score_clause as mean_vector_similarity


class SymbolSimilarityScorer:
    _SYMBOL_RE = re.compile(r"[A-Za-z0-9_]+")

    def __init__(
        self,
        model_id: str,
        *,
        mapping_path: str | Path = DEFAULT_MAPPING_PATH,
        embeddings_path: str | Path = DEFAULT_EMBEDDINGS_PATH,
        top_n: int = 100,
        aggregation: str = "e_funweight",
        mapping: Optional[dict[str, list[str]]] = None,
        embeddings: Optional[SimpleVectors] = None,
    ) -> None:
        if aggregation not in {"e_funweight", "min", "mean", "sum", "mean_vector"}:
            raise ValueError("aggregation must be one of: e_funweight, min, mean, sum, mean_vector")
        if top_n < 0:
            raise ValueError("top_n must be non-negative (zero means all symbols)")
        self._model_id = model_id


        self._mapping = mapping if mapping is not None else load_mapping(mapping_path)
        self._embeddings = embeddings if embeddings is not None else load_embeddings(embeddings_path)
        # Heuristic parameters
        self._aggregation = aggregation
        self._top_n = top_n

        self._prepared_text: Optional[str] = None

        self.target_fingerprint: Optional[str] = None
        self.target_generation = 0
        self.target_symbol_count = 0
        self.mapped_target_symbol_count = 0
        self.embedded_target_symbol_count = 0

        self.mapping_percentage = 0.0
        self.embedded_mapping_percentage = 0.0
        self.conjecture_vector: Optional[Vector] = None
        # These mirror the original pipeline: raw cosine similarity is high-is-good.
        self.word_similarities: dict[str, float] = {}
        self.symbol_similarities: dict[str, float] = {}
        self.top_symbol_similarities: dict[str, float] = {}
        # iProver's heap is low-is-good, like E's default_weight * (1 - similarity).
        self.symbol_weights: dict[str, float] = {}
        self._clause_score_cache: dict[str, float | None] = {}

    @property
    def model_id(self) -> str:
        return self._model_id

    def for_session(self) -> "SymbolSimilarityScorer":
        """Create a scorer with shared read-only data and fresh target state."""
        return SymbolSimilarityScorer(
            model_id=self._model_id,
            top_n=self._top_n,
            aggregation=self._aggregation,
            mapping=self._mapping,
            embeddings=self._embeddings,
        )

    def prepare_target(self, conjecture_text: str) -> bool:
        if self._prepared_text == conjecture_text:
            if self._aggregation == "mean_vector":
                return self.conjecture_vector is not None
            return bool(self.symbol_weights)

        # A different target must never retain state from the preceding conjecture.
        self._prepared_text = conjecture_text
        self.target_fingerprint = hashlib.sha256(conjecture_text.encode("utf-8")).hexdigest()
        self.target_generation += 1

        self.target_symbol_count = 0
        self.mapped_target_symbol_count = 0
        self.embedded_target_symbol_count = 0
        self.mapping_percentage = 0.0
        self.embedded_mapping_percentage = 0.0

        self.conjecture_vector = None
        self.word_similarities = {}
        self.symbol_similarities = {}
        self.top_symbol_similarities = {}
        self.symbol_weights = {}
        self._clause_score_cache = {}

        mapped_vectors: list[np.ndarray] = []
        target_symbols = sorted(self._extract_symbols(conjecture_text))
        self.target_symbol_count = len(target_symbols)

        for symbol in target_symbols:
            mapped = self._mapping.get(symbol)
            if not mapped:
                continue
            self.mapped_target_symbol_count += 1
            word = mapped[0]
            if word in self._embeddings:
                self.embedded_target_symbol_count += 1
                vector = self._embeddings[word]
                mapped_vectors.append(vector)
        if self.target_symbol_count:
            self.mapping_percentage = 100.0 * self.mapped_target_symbol_count / self.target_symbol_count
            self.embedded_mapping_percentage = 100.0 * self.embedded_target_symbol_count / self.target_symbol_count
        if not mapped_vectors:
            return False

        target_mean = np.mean(mapped_vectors, axis=0)
        vec = np.asarray(target_mean, dtype=float)
        norm = np.linalg.norm(vec)

        if norm == 0:
            return False
        self.conjecture_vector = tuple(float(value) for value in vec / norm)
        if self._aggregation == "mean_vector":
            return True
        self.word_similarities = {
            word: 1.0 - cosine_distance(self.conjecture_vector, self._embeddings[word])
            for word in self._embeddings.index_to_key
        }
        # Match reformat_key_to_adimen_symbols() in the original exactly: it
        # walks Numberbatch vocabulary order first and JSON mapping order
        # second. Stable ordering matters when equal-score aliases straddle
        # the top-N boundary.
        symbols_by_word: dict[str, list[str]] = {}
        for symbol, mapped in self._mapping.items():
            if mapped:
                symbols_by_word.setdefault(mapped[0], []).append(symbol)
        for word in self._embeddings.index_to_key:
            similarity = self.word_similarities[word]
            for symbol in symbols_by_word.get(word, ()):
                self.symbol_similarities[symbol] = similarity

        ranked = sorted(
            self.symbol_similarities.items(),
            key=lambda item: -item[1],
        )
        if self._top_n > 0:
            ranked = ranked[: self._top_n]
        self.top_symbol_similarities = dict(ranked)
        self.symbol_weights = { symbol: 1.0 - similarity for symbol, similarity in ranked }
        return bool(self.symbol_weights)

    def score_clause(self, clause_text: str) -> float | None:
        if clause_text in self._clause_score_cache:
            return self._clause_score_cache[clause_text]
        if self._aggregation == "mean_vector":
            if self.conjecture_vector is None:
                return None
            similarity = mean_vector_similarity(
                clause_text, self._mapping, self._embeddings, self.conjecture_vector
            )
            distance = None if similarity is None else 1.0 - max(-1.0, min(1.0, similarity))
            self._clause_score_cache[clause_text] = distance
            return distance
        if not self.symbol_weights:
            return None
        if self._aggregation == "e_funweight":
            score = 0
            tokens = self._SYMBOL_RE.findall(clause_text)
            for token in tokens:
                if token[0].isupper():
                    contribution = 1
                else:
                    similarity = self.top_symbol_similarities.get(token)
                    contribution = (
                        int(1000.0 - 1000.0 * similarity)
                        if similarity is not None
                        else 1000
                    )
                score += contribution
            result = float(score)
            self._clause_score_cache[clause_text] = result
            return result
        symbols = sorted(self._extract_symbols(clause_text))
        matched = []
        for symbol in symbols:
            weight = self.symbol_weights.get(symbol)
            if weight is not None:
                matched.append(weight)
        if not matched:
            self._clause_score_cache[clause_text] = None
            return None
        if self._aggregation == "min":
            score = min(matched)
        elif self._aggregation == "mean":
            score = sum(matched) / len(matched)
        else:
            score = sum(matched)
        self._clause_score_cache[clause_text] = score
        return score

    def normalized_score_clause(self, clause_text: str) -> float | None:
        """Return the configured symbol weight on a stable 0..1 scale."""
        score = self.score_clause(clause_text)
        if score is None:
            return None

        if self._aggregation == "e_funweight":
            # Monotonic saturation keeps E FunWeight's clause ordering while
            # bringing its unbounded, length-sensitive score onto 0..1.
            return score / (score + 1000.0) if score > 0.0 else 0.0

        if self._aggregation == "mean_vector":
            return score / 2.0

        matched_count = sum(
            symbol in self.symbol_weights
            for symbol in self._extract_symbols(clause_text)
        )
        if self._aggregation == "sum":
            maximum = 2.0 * matched_count
        else:
            maximum = 2.0
        return min(max(score / maximum, 0.0), 1.0) if maximum else None

    def _extract_symbols(self, text: str) -> set[str]:
        return {
            token
            for token in self._SYMBOL_RE.findall(text)
            if token and not token[0].isupper()
        }
