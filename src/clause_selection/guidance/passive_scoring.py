"""Score convention shared by the agent's passive scoring implementations."""

from clause_selection.clause_guidance import ClauseFeatures


def structural_score(record: ClauseFeatures) -> float:
    """Finite fallback below normal semantic priorities; higher is better.

    Prefer related clauses, then smaller conjecture distance and formula size.
    This scalar approximates the structural queue's lexicographic ordering.
    """
    unrelated = 1.0e9 if record.conj_dist < 0 else 0.0
    return -(1.0e12 + unrelated + max(record.conj_dist, 0) * 1.0e6
             + len(record.embedding_text))
