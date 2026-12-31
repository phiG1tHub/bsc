import json
import subprocess
import sys
import unittest
from pathlib import Path

from tests.unit.test_guidance import scorer as make_scorer
from tests.unit.test_guidance import symbol_similarity_factory, wire_clause


class Model2vecTest(unittest.TestCase):

    def test_symbol_similarity_dont_share_one_provider(self):
        pass

    def test_symbol_similarity_dont_share_one_embedding_cache_so_memory_is_no_issue(self):
        pass

    def test_symbol_similarity_configs_have_matching_sign_in_config_scorer_return_and_guidance_return(self):
        clauses = [
            wire_clause(1, "goal(X)", conj_dist=0),
            wire_clause(2, "far(X)", conj_dist=1),
            wire_clause(3, "near(X)", conj_dist=1),
        ]

        result = subprocess.run(
            [
                sys.executable, "-m", "clause_selection.experiments.run_config",
                "--config", "configs/symbol_similarity_adimen_1000_queues.json",
                "--dry-run",
            ],
            cwd=Path(__file__).resolve().parents[2],
            check=True,
            capture_output=True,
            text=True,
        )
        config = json.loads(result.stdout)
        options = config["agent"]["options"]
        self.assertEqual(options["clause_heuristic"], "symbol_similarity")
        scorer = make_scorer(
            aggregation=options["symbol_score_aggregation"],
            top_n=options["symbol_top_n"],
        )
        guidance = symbol_similarity_factory(scorer=scorer)
        self.addCleanup(guidance.close)

        guidance.register(clauses)
        far, near = guidance.scores([2, 3])
        near_weight = scorer.score_clause("near(X)")
        far_weight = scorer.score_clause("far(X)")
        self.assertLess(near_weight, far_weight)
        self.assertEqual((far, near), (-far_weight, -near_weight))
        self.assertGreater(near, far)
        guidance.add_passive(0, [2, 3])
        self.assertEqual(guidance.pop_given(0), 3)

        flags = config["runner"]["interactive_prover_flags"]
        queues = flags[flags.index("--sup_passive_queues") + 1]
        self.assertIn("[+external_score]", queues)
