"""Discover problem files and prepare inputs with an optional shared ontology."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable

from clause_selection.experiments.runner_config import RunnerConfig, workspace_root


def discover_problems(config: RunnerConfig) -> list[str]:
    list_file = config.out_dir / "problems.txt"
    if config.problem_list:
        if not config.problem_list.is_file():
            raise ValueError(f"PROBLEM_LIST does not exist: {config.problem_list}")
        problems = read_problem_list(config.problem_list)
    else:
        search_root = config.problem_root
        if search_root is None and config.tptp_root is not None:
            search_root = config.tptp_root / "Problems" / config.domain
        if search_root is None or not search_root.is_dir():
            raise ValueError(f"Problem directory does not exist: {search_root}")
        problems = sorted(str(path) for path in search_root.rglob(config.problem_glob))
        write_problem_list(config.out_dir / "problems.txt.all", problems)
    selected = problems if config.limit == 0 else problems[: config.limit]
    write_problem_list(list_file, selected)
    return selected


def write_problem_list(path: Path, problems: Iterable[str | Path]) -> None:
    """Keep the same problem list usable across runs in different directories."""
    root = workspace_root()
    with path.open("w", encoding="utf-8") as output:
        for problem in problems:
            output.write(os.path.relpath(problem, root) + "\n")


def read_problem_list(path: Path) -> list[str]:
    root = workspace_root()
    return [
        os.path.normpath(root / line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def relative_problem_name(
    problem: str, tptp_root: Path | None, problem_root: Path | None = None
) -> str:
    root = problem_root or (tptp_root / "Problems" if tptp_root else workspace_root())
    return os.path.relpath(problem, root)


def safe_log_name(relative_problem: str) -> str:
    return relative_problem.translate(str.maketrans({"/": "_", " ": "_", "+": "_"}))


def quote_tptp_path(path: Path) -> str:
    return str(path).replace("\\", "\\\\").replace("'", "\\'")


def prepare_problem_input(config: RunnerConfig, index: int, problem: str) -> str:
    if config.knowledge_base is None:
        return problem

    wrapper_path = config.out_dir / "inputs" / f"{index:06d}.p"
    include_root = config.wrapper_include_root(wrapper_path)
    ontology = Path(os.path.relpath(config.knowledge_base, include_root))
    conjecture = Path(problem).read_text(encoding="utf-8", errors="strict")
    wrapper_path.write_text(
        f"{conjecture.rstrip()}\ninclude('{quote_tptp_path(ontology)}').\n",
        encoding="utf-8",
    )
    return str(wrapper_path)

