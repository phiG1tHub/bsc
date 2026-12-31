from __future__ import annotations

from typing import Any, Sequence

from clause_selection.clause_guidance import EmbeddingProvider, Vector
from clause_selection.guidance.guidance_with_optimized_sentence_embeddings import (
    GuidanceWithOptimizedSentenceEmbeddings,
)
from clause_selection.guidance.symbol_similarity_scorer import SymbolSimilarityScorer


class GuidanceWithHybridSimilarity(GuidanceWithOptimizedSentenceEmbeddings):
    """Fuse sentence cosine distance with normalized symbol weights."""

    def __init__(
            self,
            provider: EmbeddingProvider,
            scorer: SymbolSimilarityScorer,
            embedding_cache: dict[str, Vector] | None = None,
            semantic_picks: int = 5,
            age_picks: int = 1,
            semantic_batch_size: int = 16,
            semantic_batch_wait_seconds: float = 0.0,
            semantic_wait_timeout: float = 0.0,
            symbol_weight: float = 0.5,
            verbose: bool = False,
    ) -> None:
        if not 0.0 <= symbol_weight <= 1.0:
            raise ValueError("symbol_weight must be between zero and one")
        super().__init__(
            provider=provider,
            embedding_cache=embedding_cache,
            semantic_picks=semantic_picks,
            age_picks=age_picks,
            semantic_batch_size=semantic_batch_size,
            semantic_batch_wait_seconds=semantic_batch_wait_seconds,
            semantic_wait_timeout=semantic_wait_timeout,
            verbose=verbose,
        )
        print("initializing GuidanceWithHybridSimilarity")
        self.scorer = scorer
        self.symbol_weight = symbol_weight
        self._symbol_target_attempted = False
        self._symbol_target_ready = False
        self.hybrid_symbol_score_count = 0
        self.hybrid_sentence_only_score_count = 0

    def metrics(self) -> dict[str, Any]:
        return {
            **super().metrics(),
            "target_fingerprint": self.scorer.target_fingerprint or "",
            "target_symbol_count": self.scorer.target_symbol_count,
            "mapped_target_symbol_count": self.scorer.mapped_target_symbol_count,
            "embedded_target_symbol_count": self.scorer.embedded_target_symbol_count,
            "mapping_percentage": self.scorer.mapping_percentage,
            "embedded_mapping_percentage": self.scorer.embedded_mapping_percentage,
            "hybrid_symbol_score_count": self.hybrid_symbol_score_count,
            "hybrid_sentence_only_score_count": self.hybrid_sentence_only_score_count,
        }

    def _freeze_target(self) -> bool:
        sentence_target_created = super()._freeze_target()
        if self.target_ids_frozen and not self._symbol_target_attempted:
            self._symbol_target_attempted = True
            target_records = sorted(
                (
                    self.records[clause_id]
                    for clause_id in self.target_ids
                    if clause_id in self.records
                ),
                key=lambda record: (record.born, record.clause_id),
            )
            target_text = "\n".join(record.embedding_text for record in target_records)
            self._symbol_target_ready = self.scorer.prepare_target(target_text)
        if self._symbol_target_ready:
            self._install_symbol_scores_for_pending_clauses()
        return sentence_target_created

    def _install_symbol_scores_for_pending_clauses(self) -> None:
        if self.symbol_weight != 1.0:
            return
        for text, clause_ids in tuple(self._waiting_clause_ids_by_text.items()):
            normalized_symbol_score = self.scorer.normalized_score_clause(text)
            if normalized_symbol_score is None:
                continue
            for clause_id in tuple(clause_ids):
                record = self.records.get(clause_id)
                if record is None:
                    continue

                score = 2.0 * normalized_symbol_score
                self.semantic_scores[clause_id] = score
                clause_ids.discard(clause_id)
                self.hybrid_symbol_score_count += 1

                for queue in self.passive_queues_by_component_id.values():
                    queue.update_semantic(record, score)
            if not clause_ids:
                self._waiting_clause_ids_by_text.pop(text, None)

    def _scores_for_texts(
            self,
            texts: Sequence[str],
            embeddings: Sequence[Sequence[float]],
    ) -> list[float]:
        sentence_scores = self._cosine_distances(embeddings)
        if not self._symbol_target_ready or self.symbol_weight == 0.0:
            self.hybrid_sentence_only_score_count += len(texts)
            return sentence_scores

        result: list[float] = []
        sentence_weight = 1.0 - self.symbol_weight
        for text, sentence_score in zip(texts, sentence_scores):
            normalized_symbol_score = self.scorer.normalized_score_clause(text)
            if normalized_symbol_score is None:
                self.hybrid_sentence_only_score_count += 1
                result.append(sentence_score)
                continue
            self.hybrid_symbol_score_count += 1
            result.append(
                sentence_weight * sentence_score
                + self.symbol_weight * (2.0 * normalized_symbol_score)
            )
        return result
