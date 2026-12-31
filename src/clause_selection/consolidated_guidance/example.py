"""Run with: uv run python -m clause_selection.consolidated_guidance.example"""

import numpy as np

from clause_selection.consolidated_guidance.guidance import Guidance, GuidanceConfig
from clause_selection.guidance.model2vec_symbol_similarity_scorer import Model2VecSymbolSimilarityScorer
from clause_selection.guidance.symbol_similarity_scorer import SymbolSimilarityScorer
from clause_selection.schon_method.helper import SimpleVectors


class DemoProvider:
    model_id = "consolidated-demo"

    def encode(self, texts: list[str]) -> list[tuple[float, float]]:
        return [(1.0, 0.0) if "goal" in text or "near" in text else (0.0, 1.0) for text in texts]


def main() -> None:
    clauses = [
        {"clause_id": 1, "clause": "cnf(goal,negated_conjecture,goal(a),unknown).", "clause_features": {"conj_dist": 0}},
        {"clause_id": 2, "clause": "cnf(near,plain,near(a),unknown).", "clause_features": {"conj_dist": 1}},
        {"clause_id": 3, "clause": "cnf(far,plain,far(a),unknown).", "clause_features": {"conj_dist": 1}},
    ]
    provider = DemoProvider()
    symbols = ["goal", "near", "far"]
    vectors = {name: np.asarray(vec) for name, vec in zip(symbols, provider.encode(symbols))}
    symbol_scorer = SymbolSimilarityScorer(
        model_id=provider.model_id,
        mapping={name: [name] for name in symbols},
        embeddings=SimpleVectors(vectors=vectors, index_to_key=symbols),
    )
    texts = [f"{name}(a)" for name in symbols]
    cache = dict(zip(texts, provider.encode(texts)))
    for mode, sentence_provider, scorer in (
        # ("fifo", None, None),
        # ("structural", None, None),
        # ("semantic", provider, None),
        ("symbol_similarity", None, symbol_scorer),
        ("hybrid_similarity", provider, symbol_scorer),
        ("model2vec_symbol", provider, Model2VecSymbolSimilarityScorer(provider)),
    ):
        guidance = Guidance(
            GuidanceConfig(heuristic=mode),
            provider=sentence_provider,
            scorer=scorer,
            embedding_cache=dict(cache),
        )
        try:
            guidance.register(clauses)
            guidance.add_passive(0, [3, 2])
            selections = [guidance.pop_given(0), guidance.pop_given(0)]
            print(f"{mode}: selected clause IDs {selections}")
        finally:
            guidance.close()


if __name__ == "__main__":
    main()
