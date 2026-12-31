"""Persist result rows, experiment provenance, and summary statistics."""

from __future__ import annotations

import csv
import hashlib
import os
import platform
import shlex
import subprocess
import sys
import time
from pathlib import Path
from typing import Iterable, Sequence

from clause_selection.experiments.prover import build_command
from clause_selection.experiments.runner_config import RunnerConfig, workspace_root

RESULT_COLUMNS = [
    "problem",
    "status",
    "exit_code",
    "runtime_seconds",
    "mode",
    "timeout",
    "cores",
    "log",
    "iprover_total_time_seconds",
    "inst_num_of_loops",
    "res_num_of_loops",
    "sup_num_of_loops",
    "sup_num_of_clauses",
    "sup_fw_superposition",
    "sup_bw_superposition",
    "sup_eq_factoring",
    "sup_eq_resolution",
    "proof_clause_count",
]


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_metadata(path: Path, prefix: str) -> list[tuple[str, str]]:
    try:
        commit = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        dirty = bool(
            subprocess.run(
                ["git", "-C", str(path), "status", "--porcelain", "--untracked-files=no"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
        )
    except (OSError, subprocess.CalledProcessError):
        return [(f"{prefix}_git_commit", ""), (f"{prefix}_git_dirty", "unknown")]
    return [(f"{prefix}_git_commit", commit), (f"{prefix}_git_dirty", str(dirty).lower())]


def write_meta_start(
    config: RunnerConfig,
    started_at: str,
    started_epoch: float,
    problems: Sequence[str],
) -> None:
    problem_list_path = config.out_dir / "problems.txt"
    runner_path = Path(__file__).resolve().with_name("tptp_runner.py")
    root = workspace_root()

    def saved_path(path: Path | None) -> str:
        return os.path.relpath(path, root) if path is not None else ""

    def saved_command(args: Sequence[str]) -> str:
        return shlex.join(os.path.relpath(arg, root) if os.path.isabs(arg) else arg for arg in args)

    placeholder = "<GENERATED_INPUT>" if config.knowledge_base else "<PROBLEM>"
    rows = [
        ("key", "value"),
        ("started_at", started_at),
        ("started_epoch", f"{started_epoch:.9f}"),
        ("timeout", config.timeout),
        ("timeout_grace", config.timeout_grace),
        ("hard_timeout", config.timeout + config.timeout_grace),
        ("limit", config.limit),
        ("cores", config.cores),
        ("jobs", config.jobs),
        ("mode", config.mode),
        ("domain", config.domain),
        ("tptp_root", saved_path(config.tptp_root)),
        ("problem_root", saved_path(config.problem_root)),
        ("problem_glob", config.problem_glob),
        ("knowledge_base", saved_path(config.knowledge_base)),
        ("knowledge_base_sha256", file_sha256(config.knowledge_base) if config.knowledge_base else ""),
        ("interactive", str(config.interactive).lower()),
        ("experiment_label", config.experiment_label),
        ("agent_heuristic", config.agent_heuristic),
        ("agent_command", saved_command(shlex.split(config.agent_command))),
        ("selected_problem_count", len(problems)),
        ("problem_list_sha256", file_sha256(problem_list_path)),
        ("prover", saved_path(config.prover)),
        ("prover_sha256", file_sha256(config.prover)),
        (
            "prover_command_template",
            saved_command(build_command(config, placeholder, relative_to=root)),
        ),
        ("interactive_prover_flags", saved_command(config.interactive_prover_flags)),
        ("prover_flags", saved_command(config.prover_flags)),
        ("runner_argv", saved_command(sys.argv)),
        ("runner_sha256", file_sha256(runner_path)),
        ("runtime_clock", "time.perf_counter"),
        ("runtime_clock_resolution_seconds", f"{time.get_clock_info('perf_counter').resolution:.12g}"),
        ("python_version", platform.python_version()),
        ("platform", platform.platform()),
    ]
    rows.extend(git_metadata(root, "workspace"))
    rows.extend(git_metadata(root / "iprover", "iprover"))
    if config.interactive:
        rows.extend(
            [
                ("external_ip", config.external_ip),
                ("external_port", config.external_port),
            ]
        )
    with (config.out_dir / "experiment_meta.csv").open("w", newline="", encoding="utf-8") as meta_file:
        csv.writer(meta_file).writerows(rows)


def append_meta_end(config: RunnerConfig, ended_at: str, ended_epoch: float, wallclock_seconds: float) -> None:
    with (config.out_dir / "experiment_meta.csv").open("a", newline="", encoding="utf-8") as meta_file:
        writer = csv.writer(meta_file)
        writer.writerow(["ended_at", ended_at])
        writer.writerow(["ended_epoch", f"{ended_epoch:.9f}"])
        writer.writerow(["wallclock_seconds", f"{wallclock_seconds:.6f}"])


def initialize_output(config: RunnerConfig) -> None:
    (config.out_dir / "logs").mkdir(parents=True, exist_ok=True)
    (config.out_dir / "rows").mkdir(parents=True, exist_ok=True)
    if config.knowledge_base is not None:
        (config.out_dir / "inputs").mkdir(parents=True, exist_ok=True)


def write_results_header(results_path: Path) -> None:
    with results_path.open("w", newline="", encoding="utf-8") as results_file:
        csv.writer(results_file).writerow(RESULT_COLUMNS)


def append_rows(results_path: Path, rows_dir: Path) -> None:
    with results_path.open("a", encoding="utf-8") as results_file:
        for row_path in sorted(rows_dir.glob("*.csv")):
            results_file.write(row_path.read_text(encoding="utf-8"))


def write_result_row(path: Path, row: dict[str, str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as destination:
        writer = csv.DictWriter(destination, fieldnames=RESULT_COLUMNS, quoting=csv.QUOTE_ALL)
        writer.writerow(row)


def summarize_rows(rows: Iterable[dict[str, str]]) -> tuple[int, dict[str, int], float]:
    counts: dict[str, int] = {}
    total = 0
    time_sum = 0.0
    for row in rows:
        status = row.get("status", "")
        counts[status] = counts.get(status, 0) + 1
        total += 1
        try:
            time_sum += float(row.get("runtime_seconds", "0") or 0)
        except ValueError:
            pass
    avg = time_sum / total if total else 0.0
    return total, counts, avg


def summarize_results(results_path: Path) -> str:
    with results_path.open(newline="", encoding="utf-8") as results_file:
        reader = csv.DictReader(results_file)
        total, counts, avg = summarize_rows(reader)

    lines = ["Summary", "-------", f"total,{total}"]
    for status, count in counts.items():
        lines.append(f"{status},{count}")
    if total > 0:
        lines.append(f"avg_runtime_seconds,{avg:.2f}")
    return "\n".join(lines)
