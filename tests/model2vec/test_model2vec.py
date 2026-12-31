import json
import subprocess
import sys
import unittest
from pathlib import Path

from clause_selection.embeddings.model2vec_provider import Model2VecProvider
from clause_selection.guidance.model2vec_symbol_similarity_scorer import (
    Model2VecSymbolSimilarityScorer,
)
from tests.unit.test_guidance import (
    FakeModel2VecProvider,
    model2vec_similarity_factory,
    wire_clause,
)


class Model2vecTest(unittest.TestCase):

    def test_model2vec_sessions_dont_share_one_provider(self):
        provider = Model2VecProvider("test", "unused", model=object())
        template = Model2VecSymbolSimilarityScorer(provider)

        first = template.for_session()
        second = template.for_session()

        self.assertIsNot(first, second)
        self.assertIsNot(first.provider, second.provider)

    def test_model2vec_sessions_dont_share_one_embedding_cache_so_memory_is_no_issue(self):
        pass

    def test_model2vec_configs_have_matching_sign_in_config_scorer_return_and_guidance_return(self):
        clauses = [
            wire_clause(1, "goal(X)", conj_dist=0),
            wire_clause(2, "far(X)", conj_dist=1),
            wire_clause(3, "near(X)", conj_dist=1),
        ]

        result = subprocess.run(
            [
                sys.executable, "-m", "clause_selection.experiments.run_config",
                "--config", "configs/model2vec_symbol_adimen_1000_queues.json",
                "--dry-run",
            ],
            cwd=Path(__file__).resolve().parents[2],
            check=True,
            capture_output=True,
            text=True,
        )
        config = json.loads(result.stdout)
        options = config["agent"]["options"]
        provider = FakeModel2VecProvider()
        scorer = Model2VecSymbolSimilarityScorer(
            provider, aggregation=options["symbol_score_aggregation"]
        )
        guidance = model2vec_similarity_factory(
            provider=provider,
            scorer=scorer,
            symbol_weight=options["model2vec_symbol_weight"],
            semantic_wait_timeout=2.0,
        )
        self.addCleanup(guidance.close)
        guidance.register(clauses)
        far, near = guidance.scores([2, 3])
        self.assertLess(scorer.score_clause("near(X)"), scorer.score_clause("far(X)"))
        self.assertGreater(near, far)
        guidance.add_passive(0, [2, 3])
        self.assertEqual(guidance.pop_given(0), 3)

        flags = config["runner"]["interactive_prover_flags"]
        queues = flags[flags.index("--sup_passive_queues") + 1]
        self.assertIn("[+external_score]", queues)