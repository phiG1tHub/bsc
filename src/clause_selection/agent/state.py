import argparse
import json
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

from clause_selection.embeddings.api_model_provider import ApiModelProvider
from clause_selection.embeddings.model2vec_provider import Model2VecProvider
from clause_selection.embeddings.sentence_transformer_provider import SentenceTransformerProvider
from clause_selection.guidance.client_state_manager import BatchingGuidance
from clause_selection.guidance.guidance_with_hybrid_similarity import GuidanceWithHybridSimilarity
from clause_selection.guidance.guidance_with_model2vec_symbol_similarity import (
    GuidanceWithModel2VecSymbolSimilarity,
)
from clause_selection.guidance.guidance_with_optimized_sentence_embeddings import (
    GuidanceWithOptimizedSentenceEmbeddings,
)
from clause_selection.guidance.guidance_with_symbol_similarity import GuidanceWithSymbolSimilarity
from clause_selection.guidance.i_guidance import IGuidance
from clause_selection.guidance.model2vec_symbol_similarity_scorer import (
    Model2VecSymbolSimilarityScorer,
)
from clause_selection.guidance.symbol_similarity_scorer import SymbolSimilarityScorer
from clause_selection.paths import workspace_root


# todo better factory and design and refactor and test
@dataclass(frozen=True)
class AgentConfig:
    heuristic: str
    embedding_model: str
    embedding_device: str
    embedding_batch_size: int
    semantic_picks: int
    age_picks: int
    semantic_submit_batch_size: int
    semantic_batch_wait_seconds: float
    semantic_wait_timeout: float
    verbose: bool
    trace_clause_pipeline: bool
    symbol_mapping_path: str
    numberbatch_path: str
    symbol_top_n: int
    symbol_score_aggregation: str
    metrics_file: str
    embedding_backend: str
    embedding_model_file: str
    hybrid_symbol_weight: float
    model2vec_symbol_weight: float
    model2vec_model_path: str
    model2vec_pca_dims: int
    model2vec_vocabulary_path: str

    # cls means “the class this method was called on.” It is the class-method equivalent of self.
    @classmethod
    def from_args(cls, args: argparse.Namespace) -> "AgentConfig":
        #cls(...) is effectively: return AgentConfig(heuristic=args.clause_heuristic, ...)
        return cls(
            heuristic=args.clause_heuristic,
            embedding_model=args.embedding_model,
            embedding_device=args.embedding_device,
            embedding_batch_size=args.embedding_batch_size,
            semantic_picks=args.semantic_picks,
            age_picks=args.age_picks,
            semantic_submit_batch_size=args.semantic_submit_batch_size,
            semantic_batch_wait_seconds=args.semantic_batch_wait_seconds,
            semantic_wait_timeout=args.semantic_wait_timeout,
            verbose=args.verbose,
            trace_clause_pipeline=args.trace_clause_pipeline,
            symbol_mapping_path=args.symbol_mapping_path,
            numberbatch_path=args.numberbatch_path,
            symbol_top_n=args.symbol_top_n,
            symbol_score_aggregation=args.symbol_score_aggregation,
            metrics_file=args.metrics_file,
            embedding_backend = args.embedding_backend,
            embedding_model_file=args.embedding_model_file,
            hybrid_symbol_weight=args.hybrid_symbol_weight,
            model2vec_symbol_weight=args.model2vec_symbol_weight,
            model2vec_model_path=args.model2vec_model_path,
            model2vec_pca_dims=args.model2vec_pca_dims,
            model2vec_vocabulary_path=args.model2vec_vocabulary_path,
        )


class LockedEmbeddingProvider:
    """Serialize access to one shared embedding model across connections."""

    def __init__(self, provider: Any) -> None:
        self._provider = provider
        self._lock = threading.Lock()

    @property
    def model_id(self) -> str:
        return self._provider.model_id

    def encode(self, texts: list[str]) -> Sequence[Sequence[float]]:
        with self._lock: #todo faster with queue?
            return self._provider.encode(texts)


@dataclass(frozen=True)
class AgentResources:
    """AgentResources owns the cache lifetime so sessions can share it"""
    provider: Optional[LockedEmbeddingProvider]
    scorer_factory: Optional[Callable[[], Any]]
    embedding_cache: Optional[dict[str, Sequence[float]]] = None


class AgentState:
    """Compatibility wrapper around the heap-backed guidance manager."""

    def __init__(
            self, guidance: Optional[IGuidance] = None, provider = None,
    ) -> None:
        self.provider = provider
        self.guidance = guidance if guidance is not None else BatchingGuidance()

    @property
    def clause_map(self) -> dict[int, str]:
        return {
            clause_id: record.raw_text
            for clause_id, record in self.guidance.records.items()
        }

    def register_clauses(self, clauses: list[dict[str, Any]]) -> None:
        self.guidance.register(clauses)

    def add_to_passive(self, component_id: int, clause_ids: list[int]) -> None:
        self.guidance.add_passive(component_id, clause_ids)

    def move_to_passive(self, component_id: int, clause_ids: list[int]) -> None:
        self.guidance.move_to_passive(component_id, clause_ids)

    def simplified_clauses(self, component_id: int, clause_ids: list[int]) -> None:
        self.guidance.simplified_clauses(component_id, clause_ids)

    def pop_given(self, component_id: int) -> Optional[int]:
        return self.guidance.pop_given(component_id)

    def score(self, clause_id: int) -> float:
        return self.scores([clause_id])[0]

    def scores(self, clause_ids: list[int]) -> list[float]:
        return self.guidance.scores(clause_ids)

    def close(self) -> None:
        try:
            self.guidance.close()
        finally:
            if self.provider is not None:
                self.provider.close()


def create_resources(config: AgentConfig) -> AgentResources:
    """Returns: cache, scorer_factory, embedding_cache"""
    provider = None
    scorer_factory = None
    embedding_cache = None

    if config.heuristic in {"semantic", "hybrid_similarity"} and config.embedding_backend != "api":
        provider = LockedEmbeddingProvider(
            SentenceTransformerProvider(
                model_name= config.embedding_model,
                device=config.embedding_device,
                batch_size= config.embedding_batch_size,
                backend=config.embedding_backend,
                model_file=config.embedding_model_file
            )
        )
        # Load embedding cache
        cache_path = workspace_root() / "artifacts" / "embeddings_cache.json"
        embedding_cache = {}
        if cache_path.is_file():
            payload = json.loads(cache_path.read_text(encoding="utf-8"))
            if payload["model_id"] == provider.model_id:
                embedding_cache = payload["embeddings"]
    elif config.heuristic == "model2vec_symbol":
        embedding_cache, provider, scorer_factory = create_model_2vec_resources(config)

    if config.heuristic in {"symbol_similarity", "hybrid_similarity"}:
        template = SymbolSimilarityScorer(
            model_id=f"numberbatch-top{config.symbol_top_n}-{config.symbol_score_aggregation}",
            mapping_path=config.symbol_mapping_path,
            embeddings_path=config.numberbatch_path,
            top_n=config.symbol_top_n,
            aggregation=config.symbol_score_aggregation,
        )
        scorer_factory = template.for_session
    return AgentResources(
        provider=provider,
        scorer_factory=scorer_factory,
        embedding_cache=embedding_cache,
    )


def create_model_2vec_resources(config: AgentConfig):
    safe_model_name = config.embedding_model.rsplit("/", 1)[-1]
    model_path = Path(config.model2vec_model_path) if config.model2vec_model_path else (
            workspace_root()
            / "artifacts"
            / "model2vec"
            / f"{safe_model_name}-pca{config.model2vec_pca_dims}"
    )
    vocabulary = None
    if config.model2vec_vocabulary_path:
        vocabulary = [
            line.strip()
            for line in Path(config.model2vec_vocabulary_path).read_text(
                encoding="utf-8"
            ).splitlines()
            if line.strip()
        ]
    provider = LockedEmbeddingProvider(
        Model2VecProvider(
            model_name=config.embedding_model,
            model_path=model_path,
            device=config.embedding_device,
            batch_size=config.embedding_batch_size,
            pca_dims=config.model2vec_pca_dims,
            vocabulary=vocabulary,
        )
    )
    embedding_cache = {}
    template = Model2VecSymbolSimilarityScorer(
        provider,
        aggregation=config.symbol_score_aggregation,
    )
    scorer_factory = template.for_session
    return embedding_cache, provider, scorer_factory


def build_state(
        args: argparse.Namespace | AgentConfig,
        resources: Optional[AgentResources] = None,
) -> AgentState:
    config = args if isinstance(args, AgentConfig) else AgentConfig.from_args(args)
    if resources is None:
        resources = create_resources(config)

    provider = resources.provider
    api_provider = None
    if (provider is None and config.embedding_backend == "api"
            and config.heuristic in {"semantic", "hybrid_similarity"}):
        api_provider = ApiModelProvider(batch_size=config.semantic_submit_batch_size)
        provider = api_provider

    if config.heuristic == "symbol_similarity":
        guidance = GuidanceWithSymbolSimilarity(
            scorer=resources.scorer_factory(),
            semantic_picks=config.semantic_picks,
            age_picks=config.age_picks,
            verbose=config.verbose,
            trace=config.trace_clause_pipeline,

        )
    elif config.heuristic == "semantic":
        guidance = GuidanceWithOptimizedSentenceEmbeddings(
            provider=provider,
            embedding_cache=resources.embedding_cache,
            semantic_picks=config.semantic_picks,
            age_picks=config.age_picks,
            semantic_batch_size=config.semantic_submit_batch_size,
            semantic_batch_wait_seconds=config.semantic_batch_wait_seconds,
            semantic_wait_timeout=config.semantic_wait_timeout,
            verbose=config.verbose,
        )

    elif config.heuristic == "hybrid_similarity":
        guidance = GuidanceWithHybridSimilarity(
            provider=provider,
            scorer=resources.scorer_factory(),
            embedding_cache=resources.embedding_cache,
            semantic_picks=config.semantic_picks,
            age_picks=config.age_picks,
            semantic_batch_size=config.semantic_submit_batch_size,
            semantic_batch_wait_seconds=config.semantic_batch_wait_seconds,
            semantic_wait_timeout=config.semantic_wait_timeout,
            symbol_weight=config.hybrid_symbol_weight,
            verbose=config.verbose,
        )

    elif config.heuristic == "model2vec_symbol":
        guidance = GuidanceWithModel2VecSymbolSimilarity(
            provider=provider,
            scorer=resources.scorer_factory(),
            embedding_cache=resources.embedding_cache,
            semantic_picks=config.semantic_picks,
            age_picks=config.age_picks,
            semantic_batch_size=config.semantic_submit_batch_size,
            semantic_batch_wait_seconds=config.semantic_batch_wait_seconds,
            semantic_wait_timeout=config.semantic_wait_timeout,
            symbol_weight=config.model2vec_symbol_weight,
            verbose=config.verbose,
        )

    else:
        guidance = BatchingGuidance(
            heuristic=config.heuristic,
            provider=provider,
            semantic_picks=config.semantic_picks,
            age_picks=config.age_picks,
            semantic_submit_batch_size=config.semantic_submit_batch_size,
            semantic_batch_wait_seconds=config.semantic_batch_wait_seconds,
            semantic_wait_timeout=config.semantic_wait_timeout,
            embedding_cache=resources.embedding_cache,
            verbose=config.verbose,
            trace=config.trace_clause_pipeline,
        )
    return AgentState(guidance, api_provider)
