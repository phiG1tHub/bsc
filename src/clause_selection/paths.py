"""Locate data and run outputs outside the installed Python package."""

import os
from pathlib import Path

from dotenv import load_dotenv


def workspace_root() -> Path:
    """Use the editable checkout, or the working directory for wheel installs."""
    if root := os.getenv("CLAUSE_SELECTION_ROOT"):
        return Path(root).expanduser().resolve()
    package = Path(__file__).resolve().parent
    if package.parent.name == "src" and (package.parents[1] / "pyproject.toml").is_file():
        return package.parents[1]
    return Path.cwd()


def adimen_root() -> Path:
    return workspace_root() / "symbol_meaning_proof_guidance"


def adimen_problem_root() -> Path:
    return workspace_root() / "data" /"testcases_random_whiteBoxTruthTests_20250116"


def adimen_knowledge_base() -> Path:
    return workspace_root() / "data" / "adimen.sumo.tstp"


def default_tptp_root() -> Path:
    return workspace_root() / "data" / "TPTP-v9.2.1"


def load_environment() -> None:
    """Load workspace defaults before importing libraries that read them at startup."""
    load_dotenv(workspace_root() / ".env", override=False)
