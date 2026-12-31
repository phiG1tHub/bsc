import csv
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from clause_selection.paths import adimen_knowledge_base, adimen_problem_root

ROOT = Path(__file__).resolve().parents[2]
IPROVEROPT = os.environ.get("IPROVEROPT") or shutil.which("/usr/local/bin/iproveropt")


@unittest.skipUnless(IPROVEROPT, "set IPROVEROPT to run the baseline smoke test")
class BaselineSmokeTest(unittest.TestCase):
    def test_baseline_runs_one_problem(self) -> None:
        self.run_baseline("cnf")

    def test_first_order_ontology_include(self) -> None:
        clausifier = Path(IPROVEROPT).resolve().parent / "VClausifier"
        if not (clausifier / "vclausify_rel").is_file():
            self.skipTest("first-order problems require the iProver VClausifier bundle")
        self.run_baseline("fof", clausifier)

    def run_baseline(self, language: str, clausifier: Path | None = None) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            with patch.dict(os.environ, CLAUSE_SELECTION_ROOT=temp_dir):
                problems = adimen_problem_root()
                ontology = adimen_knowledge_base()
            problems.mkdir(parents=True)
            ontology.parent.mkdir(parents=True, exist_ok=True)
            ontology.write_text(f"{language}(positive,axiom,p(a)).\n", encoding="utf-8")
            for name in ("first.tstp", "second.tstp"):
                (problems / name).write_text(
                    f"{language}(negative,axiom,~p(a)).\n", encoding="utf-8"
                )
            prover = root / "iprover" / "iproveropt"
            prover.parent.mkdir()
            shutil.copy2(IPROVEROPT, prover)
            if clausifier is not None:
                (prover.parent / "VClausifier").symlink_to(clausifier, target_is_directory=True)
            out_dir = root / "results"
            result = subprocess.run(
                [
                    sys.executable, "-m", "clause_selection.experiments.run_config",
                    "--config", str(ROOT / "configs" / "baseline.json"),
                    "--limit", "1", "--out-dir", str(out_dir),
                ],
                cwd=ROOT,
                env={**os.environ, "CLAUSE_SELECTION_ROOT": str(root)},
                text=True,
                capture_output=True,
                timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            with (out_dir / "results.csv").open(newline="", encoding="utf-8") as source:
                rows = list(csv.DictReader(source))
            self.assertEqual(len(rows), 1, result.stdout + result.stderr)
            log = (out_dir / rows[0]["log"]).read_text(encoding="utf-8")
            self.assertEqual(rows[0]["problem"], "first.tstp")
            self.assertEqual(rows[0]["status"], "Unsatisfiable", log)
            if language == "fof":
                self.assertIn("Clausification by vclausify_rel", log)
