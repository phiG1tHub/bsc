import unittest

from clause_selection.agent.state import AgentResources, build_state
from tests.unit.test_guidance import FakeEmbeddingProvider, agent_args, wire_clause


class TestSentenceTransformerSelection(unittest.TestCase):

    def test_sessions_share_embeddings_but_score_against_their_own_conjecture(self) -> None:
        provider = FakeEmbeddingProvider()
        resources = AgentResources(
            provider=provider,
            scorer_factory=None,
            embedding_cache={"seed(a)": (0.5, 0.5)},
        )
        args = agent_args(clause_heuristic="semantic")
        first = build_state(args, resources)
        try:
            first.register_clauses([
                wire_clause(1, "seed(a)", conj_dist=2),
                wire_clause(2, "goal(a)", conj_dist=0),
                wire_clause(3, "near(a)", conj_dist=1),
            ])
            first_score = first.score(3)
            self.assertEqual(first.guidance.metrics()["embedding_cache_hit_count"], 1)
            self.assertEqual(provider.calls, [["goal(a)", "near(a)"]])
        finally:
            first.close()

        second = build_state(args, resources)
        try:
            second.register_clauses([
                wire_clause(1, "seed(a)", conj_dist=2),
                wire_clause(2, "far(a)", conj_dist=0),
                wire_clause(3, "near(a)", conj_dist=1),
            ])
            self.assertLess(second.score(3), first_score)
            self.assertEqual(second.guidance.metrics()["embedding_cache_hit_count"], 2)
            self.assertEqual(provider.calls[1:], [["far(a)"]])
        finally:
            second.close()
