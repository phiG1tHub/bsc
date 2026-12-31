#!/usr/bin/env python3
"""Coordinate problem preparation, prover execution, parsing, and reporting."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

from clause_selection.experiments.experiment_results import (
    RESULT_COLUMNS,
    append_meta_end,
    append_rows,
    file_sha256,
    git_metadata,
    initialize_output,
    summarize_results,
    summarize_rows,
    write_meta_start,
    write_result_row,
    write_results_header,
)
from clause_selection.experiments.input_validation import validate_config
from clause_selection.experiments.problem_inputs import (
    discover_problems,
    prepare_problem_input,
    quote_tptp_path,
    read_problem_list,
    relative_problem_name,
    safe_log_name,
)
from clause_selection.experiments.prover import build_command, execute_prover
from clause_selection.experiments.prover_output import (
    IPROVER_STAT_KEYS,
    PROOF_CLAUSE_RE,
    SZS_RE,
    extract_iprover_statistics,
    extract_status,
    extract_status_from_text,
)
from clause_selection.experiments.runner_config import (
    RunnerConfig,
    default_out_dir,
    default_tptp_root,
    workspace_root,
)

__all__ = [
    "RunnerConfig", "run_experiment", "run_problem", "discover_problems", "prepare_problem_input",
    "validate_config", "relative_problem_name", "safe_log_name", "RESULT_COLUMNS",
    "file_sha256", "git_metadata", "summarize_rows", "quote_tptp_path", "read_problem_list",
    "build_command", "IPROVER_STAT_KEYS", "PROOF_CLAUSE_RE", "SZS_RE", "extract_status",
    "default_out_dir", "default_tptp_root", "workspace_root",
]


def run_problem(config: RunnerConfig, index: int, total: int, problem: str) -> Path:
    """Produce one log and one result row for a selected problem."""
    relative_name = relative_problem_name(problem, config.tptp_root, config.problem_root)
    log_path = config.out_dir / "logs" / f"{safe_log_name(relative_name)}.log"
    row_path = config.out_dir / "rows" / f"{index:06d}.csv"
    prover_input = prepare_problem_input(config, index, problem)

    print(f"[{index}/{total}] {relative_name}", flush=True)
    execution = execute_prover(config, prover_input, log_path)
    log_text = log_path.read_text(encoding="utf-8", errors="replace")
    write_result_row(row_path, {
        "problem": relative_name,
        "status": extract_status_from_text(log_text, execution.exit_code),
        "exit_code": str(execution.exit_code),
        "runtime_seconds": f"{execution.runtime_seconds:.6f}",
        "mode": config.mode,
        "timeout": str(config.timeout),
        "cores": str(config.cores),
        "log": str(log_path.relative_to(config.out_dir)),
        **extract_iprover_statistics(log_text),
    })
    return row_path


def run_experiment(config: RunnerConfig) -> Path:
    """Execute a configured problem set and return its results CSV."""
    validate_config(config)
    initialize_output(config)
    results_path = config.out_dir / "results.csv"

    started_epoch = time.time()
    started_perf = time.perf_counter()
    started_at = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    problems = discover_problems(config)
    write_meta_start(config, started_at, started_epoch, problems)
    write_results_header(results_path)

    print(f"Running {len(problems)} problems")
    print(f"Parallel jobs: {config.jobs}")
    if config.mode == "multi":
        print(f"Cores per problem: {config.cores}")
    print(f"Results: {results_path}")

    with ThreadPoolExecutor(max_workers=config.jobs) as executor:
        futures = [
            executor.submit(run_problem, config, index, len(problems), problem)
            for index, problem in enumerate(problems, start=1)
        ]
        for future in as_completed(futures):
            future.result()

    append_rows(results_path, config.out_dir / "rows")
    ended_at = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    append_meta_end(config, ended_at, time.time(), time.perf_counter() - started_perf)
    print(f"\nDone.\nCSV: {results_path}\n")
    print(summarize_results(results_path))
    return results_path
