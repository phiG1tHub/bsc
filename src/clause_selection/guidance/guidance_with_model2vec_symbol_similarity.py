
from __future__ import annotations

from typing import Any

from clause_selection.clause_guidance import EmbeddingProvider, Vector
from clause_selection.guidance.guidance_with_hybrid_similarity import GuidanceWithHybridSimilarity
from clause_selection.guidance.model2vec_symbol_similarity_scorer import (
    Model2VecSymbolSimilarityScorer,
)


class GuidanceWithModel2VecSymbolSimilarity(GuidanceWithHybridSimilarity):
    """Sentence-and-symbol fusion using one distilled Model2Vec model."""

    def __init__(
        self,
        provider: EmbeddingProvider,
        scorer: Model2VecSymbolSimilarityScorer,
        embedding_cache: dict[str, Vector] | None = None,
        semantic_picks: int = 5,
        age_picks: int = 1,
        semantic_batch_size: int = 64,
        semantic_batch_wait_seconds: float = 0.0,
        semantic_wait_timeout: float = 0.0,
        symbol_weight: float = 0.75,
        verbose: bool = False,
    ) -> None:
        super().__init__(
            provider=provider,
            scorer=scorer,
            embedding_cache=embedding_cache,
            semantic_picks=semantic_picks,
            age_picks=age_picks,
            semantic_batch_size=semantic_batch_size,
            semantic_batch_wait_seconds=semantic_batch_wait_seconds,
            semantic_wait_timeout=semantic_wait_timeout,
            symbol_weight=symbol_weight,
            verbose=verbose,
        )

    def metrics(self) -> dict[str, Any]:
        return {**super().metrics(), **self.scorer.metrics()}
