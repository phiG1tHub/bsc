#!/usr/bin/env python3
"""Compare baseline and guided clause-selection heuristics on Adimen-SUMO."""

from __future__ import annotations

import argparse
import csv
import shlex
import subprocess
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional, Sequence

from clause_selection.experiments.agent_process import (
    check_agent_log,
    completed_agent_metrics,
    ensure_port_is_free,
    stop_agent,
    wait_for_agent,
    wait_for_agent_metrics,
)
from clause_selection.experiments.problem_inputs import write_problem_list
from clause_selection.experiments.runner_config import RunnerConfig, workspace_root
from clause_selection.experiments.tptp_runner import run_experiment
from clause_selection.paths import adimen_knowledge_base, adimen_problem_root, adimen_root


def default_comparison_dir() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    return workspace_root() / "experiments" / "results" / f"adimen_comparison_{stamp}"


def build_parser() -> argparse.ArgumentParser:
    guidance = adimen_root()
    parser = argparse.ArgumentParser(
        description="Run baseline, FIFO, semantic, and symbol-similarity methods on the same Adimen-SUMO problems."
    )
    parser.add_argument(
        "--problem-root",
        type=Path,
        default=adimen_problem_root(),
    )
    parser.add_argument(
        "--knowledge-base",
        type=Path,
        default=adimen_knowledge_base(),
    )
    parser.add_argument("--out-dir", type=Path, default=default_comparison_dir())
    parser.add_argument("--timeout", type=int, default=60)
    parser.add_argument(
        "--timeout-grace",
        type=float,
        default=5.0,
        help="seconds allowed for iProver to print statistics after its timeout",
    )
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1337)
    parser.add_argument("--agent-start-timeout", type=float, default=300.0)
    parser.add_argument("--embedding-model", default="sentence-transformers/all-MiniLM-L6-v2")
    parser.add_argument("--embedding-device", default="cpu")
    parser.add_argument("--embedding-batch-size", type=int, default=64)
    parser.add_argument("--semantic-picks", type=int, default=5)
    parser.add_argument("--age-picks", type=int, default=1)
    parser.add_argument("--semantic-submit-batch-size", type=int, default=16)
    parser.add_argument("--semantic-batch-wait-seconds", type=float, default=0.0)
    parser.add_argument("--semantic-wait-timeout", type=float, default=5.0)
    parser.add_argument("--hybrid-symbol-weight", type=float, default=0.5)
    parser.add_argument("--model2vec-symbol-weight", type=float, default=0.75)
    parser.add_argument("--model2vec-model-path", type=Path, default=None)
    parser.add_argument("--model2vec-pca-dims", type=int, default=256)
    parser.add_argument("--model2vec-vocabulary-path", type=Path, default=None)
    parser.add_argument("--symbol-mapping-path", type=Path, default=guidance / "as_cn_mapping_test.json")
    parser.add_argument(
        "--numberbatch-path",
        type=Path,
        default=guidance / "embeddings" / "numberbatch_adimen.txt",
    )
    parser.add_argument(
        "--symbol-top-n",
        type=int,
        default=100,
        help="Top-N mapped symbols; 100 is one of the original E experiment settings.",
    )
    parser.add_argument(
        "--symbol-score-aggregation",
        choices=("e_funweight", "min", "mean", "sum", "mean_vector"),
        default="e_funweight",
        help="e_funweight reproduces the original E FunWeight clause aggregation.",
    )
    parser.add_argument(
        "--interactive-prover-flags",
        default=(
            "--schedule none --preprocessing_flag false --resolution_flag false "
            "--instantiation_flag false --superposition_flag true --sup_iter_deepening 0 "
            "--comb_sup_deep_mult 0 --sup_passive_queue_type external_agent"
        ),
    )
    parser.add_argument(
        "--baseline-prover-flags",
        default=(
            "--schedule none --preprocessing_flag false --resolution_flag false "
            "--instantiation_flag false --superposition_flag true --sup_iter_deepening 0 "
            "--comb_sup_deep_mult 0"
        ),
        help="Non-interactive prover flags; matches guided calculus without external_agent.",
    )
    parser.add_argument(
        "--embedding-backend",
        choices=("torch", "onnx", "openvino"),
        default="torch",
    )
    parser.add_argument("--embedding-model-file", default="")
    return parser


def validate_args(args: argparse.Namespace) -> None:
    if not args.problem_root.is_dir():
        raise ValueError(f"Problem root does not exist: {args.problem_root}")
    for path, label in (
        (args.knowledge_base, "Knowledge base"),
        (args.symbol_mapping_path, "Symbol mapping"),
        (args.numberbatch_path, "Numberbatch embeddings"),
    ):
        if not path.is_file():
            raise ValueError(f"{label} does not exist: {path}")
    if args.timeout < 1 or args.jobs < 1 or args.limit < 0 or args.timeout_grace < 0:
        raise ValueError(
            "timeout/jobs must be positive and limit/timeout-grace must be non-negative"
        )
    if args.jobs != 1:
        raise ValueError("the paired comparison currently requires jobs=1 to align per-session agent metrics")
    if args.symbol_top_n < 0:
        raise ValueError("symbol-top-n must be non-negative (zero means all symbols)")
    if args.agent_start_timeout <= 0 or not 1 <= args.port <= 65535:
        raise ValueError("agent-start-timeout must be positive and port must be between 1 and 65535")
    if (
        args.semantic_submit_batch_size < 1
        or args.semantic_batch_wait_seconds < 0
        or args.semantic_wait_timeout < 0
    ):
        raise ValueError("semantic batch size must be positive and wait timeouts non-negative")
    if not 0.0 <= args.hybrid_symbol_weight <= 1.0:
        raise ValueError("hybrid-symbol-weight must be between zero and one")
    if not 0.0 <= args.model2vec_symbol_weight <= 1.0:
        raise ValueError("model2vec-symbol-weight must be between zero and one")
    if args.model2vec_pca_dims < 1:
        raise ValueError("model2vec-pca-dims must be positive")
    if args.model2vec_vocabulary_path is not None and not args.model2vec_vocabulary_path.is_file():
        raise ValueError("model2vec-vocabulary-path does not exist")


def select_problems(problem_root: Path, limit: int) -> list[Path]:
    problems = sorted(problem_root.rglob("*.tstp"))
    return problems if limit == 0 else problems[:limit]


def build_agent_command(
    args: argparse.Namespace,
    heuristic: str,
    metrics_path: Path | None = None,
) -> list[str]:
    command = [
        sys.executable,
        "-u",
        "-m", "clause_selection.agent.server",
        "--host", args.host,
        "--port", str(args.port),
        "--clause-heuristic", heuristic,
        "--semantic-picks", str(args.semantic_picks),
        "--age-picks", str(args.age_picks),
    ]
    if metrics_path is not None:
        command.extend(["--metrics-file", str(metrics_path.resolve())])
    if heuristic in {"semantic", "hybrid_similarity", "model2vec_symbol"}:
        command.extend(
            [
                "--embedding-model", args.embedding_model,
                "--embedding-backend", args.embedding_backend,
                "--embedding-model-file", args.embedding_model_file,
                "--embedding-device", args.embedding_device,
                "--embedding-batch-size", str(args.embedding_batch_size),
                "--semantic-submit-batch-size", str(args.semantic_submit_batch_size),
                "--semantic-batch-wait-seconds", str(args.semantic_batch_wait_seconds),
                "--semantic-wait-timeout", str(args.semantic_wait_timeout),
            ]
        )
        if heuristic == "hybrid_similarity":
            command.extend(["--hybrid-symbol-weight", str(args.hybrid_symbol_weight)])
        if heuristic == "model2vec_symbol":
            command.extend(["--model2vec-symbol-weight", str(args.model2vec_symbol_weight)])
            command.extend(["--model2vec-pca-dims", str(args.model2vec_pca_dims)])
            if args.model2vec_model_path is not None:
                command.extend(["--model2vec-model-path", str(args.model2vec_model_path.resolve())])
            if args.model2vec_vocabulary_path is not None:
                command.extend(
                    ["--model2vec-vocabulary-path", str(args.model2vec_vocabulary_path.resolve())]
                )
    if heuristic in {"symbol_similarity", "hybrid_similarity"}:
        command.extend(
            [
                "--symbol-mapping-path", str(args.symbol_mapping_path.resolve()),
                "--numberbatch-path", str(args.numberbatch_path.resolve()),
                "--symbol-top-n", str(args.symbol_top_n),
                "--symbol-score-aggregation", args.symbol_score_aggregation,
            ]
        )
    elif heuristic == "model2vec_symbol":
        command.extend(
            ["--symbol-score-aggregation", args.symbol_score_aggregation]
        )
    return command


def build_runner_config(
    args: argparse.Namespace,
    heuristic: str,
    problem_list: Path,
    run_dir: Path,
    *,
    interactive: bool,
    agent_command: Sequence[str] = (),
) -> RunnerConfig:
    return RunnerConfig(
        timeout=args.timeout,
        timeout_grace=args.timeout_grace,
        limit=args.limit,
        cores=1,
        jobs=args.jobs,
        domain="",
        mode="single",
        out_dir=run_dir,
        problem_list=problem_list,
        interactive=interactive,
        external_ip=args.host,
        external_port=str(args.port),
        prover_flags=(
            ()
            if interactive
            else tuple(shlex.split(args.baseline_prover_flags))
        ),
        interactive_prover_flags=(
            tuple(shlex.split(args.interactive_prover_flags))
            if interactive
            else ()
        ),
        experiment_label=f"adimen-sumo-whitebox-{heuristic}",
        agent_heuristic=heuristic,
        agent_command=shlex.join(agent_command),
        problem_root=args.problem_root,
        problem_glob="*.tstp",
        knowledge_base=args.knowledge_base,
    )


def count_problems(problem_list):
    with open(problem_list, "r") as file:
        return sum(1 for line in file if line.strip())

def run_guided_experiment(
    args: argparse.Namespace,
    heuristic: str,
    problem_list: Path,
    interactive: Optional[bool] = True,
) -> Path:
    run_dir = args.out_dir / heuristic
    run_dir.mkdir(parents=True, exist_ok=True)

    print(f"\nStarting {heuristic} agent", flush=True)
    if not interactive:
        config = build_runner_config(
            args,
            heuristic,
            problem_list,
            run_dir,
            interactive=False,
        )
        return run_experiment(config)


    with running_agent(args, heuristic, run_dir) as (
            process,
            agent_command,
            metrics_path,
    ):
        config = build_runner_config(
            args,
            heuristic=heuristic,
            problem_list=problem_list,
            run_dir=run_dir,
            interactive=True,
            agent_command=agent_command,
        )
        results_path = run_experiment(config)
        wait_for_agent_metrics(process, metrics_path, count_problems(config.problem_list))
        align_agent_metrics(results_path,metrics_path,run_dir/ "agent_metrics.csv")
    return results_path


@contextmanager
def running_agent(
    args: argparse.Namespace,
    heuristic: str,
    run_dir: Path,
) -> Iterator[tuple[subprocess.Popen[bytes], list[str], Path]]:
    ensure_port_is_free(args.host, args.port)

    metrics_path = run_dir / "agent_metrics.jsonl"
    metrics_path.write_text("", encoding="utf-8")

    agent_command = build_agent_command(args, heuristic, metrics_path)
    log_path = run_dir / "agent.log"

    with log_path.open("wb") as log:
        process = subprocess.Popen(
            agent_command,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )

        try:
            wait_for_agent(
                process,
                args.host,
                args.port,
                args.agent_start_timeout,
                log_path,
            )
            yield process, agent_command, metrics_path
        finally:
            stop_agent(process)

    check_agent_log(log_path, heuristic)


def read_results(path: Path) -> tuple[list[str], dict[str, dict[str, str]]]:
    with path.open(newline="", encoding="utf-8") as source:
        rows = list(csv.DictReader(source))
    return [row["problem"] for row in rows], {row["problem"]: row for row in rows}


def align_agent_metrics(
    results_path: Path,
    metrics_jsonl_path: Path,
    output_path: Path,
) -> dict[str, dict[str, str]]:
    AGENT_METRIC_COLUMNS = (
        "session_index",
        "protocol_messages_received",
        "given_clause_selections",
        "semantic_selections",
        "structural_fallback_selections",
        "age_selections",
        "age_fallback_selections",
        "structural_fallback_percentage",
        "semantic_wait_count",
        "semantic_wait_timeout_count",
        "semantic_wait_seconds",
        "embedding_batch_count",
        "embedding_text_count",
        "embedding_error_count",
        "embedding_cache_hit_count",
        "target_fingerprint",
        "target_symbol_count",
        "mapped_target_symbol_count",
        "embedded_target_symbol_count",
        "mapping_percentage",
        "embedded_mapping_percentage",
        "hybrid_symbol_score_count",
        "hybrid_sentence_only_score_count",
        "symbol_embedding_cache_hit_count",
        "symbol_embedding_text_count",
    )

    order, _ = read_results(results_path)
    records = completed_agent_metrics(metrics_jsonl_path)
    if records and all(record.get("session_index") is not None for record in records):
        records.sort(key=lambda record: int(record["session_index"]))
    if len(records) != len(order):
        raise RuntimeError(
            f"Agent metrics/results mismatch: {len(records)} sessions for {len(order)} problems in {results_path.parent}"
        )

    aligned: dict[str, dict[str, str]] = {}
    with output_path.open("w", newline="", encoding="utf-8") as destination:
        writer = csv.DictWriter(destination, fieldnames=["problem", "heuristic", *AGENT_METRIC_COLUMNS])
        writer.writeheader()
        for problem, record in zip(order, records):
            row = {
                "problem": problem,
                "heuristic": str(record.get("heuristic", "")),
                **{column: str(record.get(column, "")) for column in AGENT_METRIC_COLUMNS},
            }
            writer.writerow(row)
            aligned[problem] = row
    return aligned


def numeric_delta(left: str, right: str) -> str:
    try:
        return f"{float(right) - float(left):.6f}"
    except (TypeError, ValueError):
        return ""


def read_aligned_agent_metrics(path: Path) -> dict[str, dict[str, str]]:
    if not path.is_file():
        return {}
    with path.open(newline="", encoding="utf-8") as source:
        return {row["problem"]: row for row in csv.DictReader(source)}


def build_comparison_row(
    problem: str,
    comparison_metrics: Sequence[str],
    baseline_row: dict[str, str],
    fifo_row: dict[str, str],
    semantic_row: dict[str, str],
    symbol_row: dict[str, str],
) -> dict[str, str]:
    row = {"problem": problem}
    for metric in comparison_metrics:
        row[f"baseline_{metric}"] = baseline_row.get(metric, "")
        row[f"fifo_{metric}"] = fifo_row.get(metric, "")
        row[f"semantic_{metric}"] = semantic_row.get(metric, "")
        row[f"symbol_similarity_{metric}"] = symbol_row.get(metric, "")
    row["fifo_minus_baseline_runtime_seconds"] = numeric_delta(
        baseline_row.get("runtime_seconds", ""), fifo_row.get("runtime_seconds", "")
    )
    row["semantic_minus_baseline_runtime_seconds"] = numeric_delta(
        baseline_row.get("runtime_seconds", ""), semantic_row.get("runtime_seconds", "")
    )
    row["symbol_minus_baseline_runtime_seconds"] = numeric_delta(
        baseline_row.get("runtime_seconds", ""), symbol_row.get("runtime_seconds", "")
    )
    row["symbol_minus_semantic_runtime_seconds"] = numeric_delta(
        semantic_row.get("runtime_seconds", ""), symbol_row.get("runtime_seconds", "")
    )
    return row

def add_agent_metrics(
    row: dict[str, str],
    semantic_metric_row: dict[str, str],
    symbol_metric_row: dict[str, str],
) -> dict[str, str]:
    return {
        **row,
        "semantic_structural_fallback_percentage": semantic_metric_row.get(
            "structural_fallback_percentage", ""
        ),
        "semantic_structural_fallback_selections": semantic_metric_row.get(
            "structural_fallback_selections", ""
        ),
        "semantic_semantic_selections": semantic_metric_row.get(
            "semantic_selections", ""
        ),
        "semantic_age_selections": semantic_metric_row.get(
            "age_selections", ""
        ),
        "symbol_similarity_mapping_percentage": symbol_metric_row.get(
            "mapping_percentage", ""
        ),
        "symbol_similarity_embedded_mapping_percentage": symbol_metric_row.get(
            "embedded_mapping_percentage", ""
        ),
        "symbol_similarity_target_symbol_count": symbol_metric_row.get(
            "target_symbol_count", ""
        ),
        "symbol_similarity_mapped_target_symbol_count": symbol_metric_row.get(
            "mapped_target_symbol_count", ""
        ),
    }

def comparison_fieldnames(comparison_metrics: Sequence[str]) -> list[str]:
    fieldnames = ["problem"]

    for metric in comparison_metrics:
        fieldnames.extend(
            (
                f"baseline_{metric}",
                f"fifo_{metric}",
                f"semantic_{metric}",
                f"symbol_similarity_{metric}",
            )
        )

    fieldnames.extend(
        (
            "semantic_structural_fallback_percentage",
            "semantic_structural_fallback_selections",
            "semantic_semantic_selections",
            "semantic_age_selections",
            "symbol_similarity_mapping_percentage",
            "symbol_similarity_embedded_mapping_percentage",
            "symbol_similarity_target_symbol_count",
            "symbol_similarity_mapped_target_symbol_count",
            "fifo_minus_baseline_runtime_seconds",
            "semantic_minus_baseline_runtime_seconds",
            "symbol_minus_baseline_runtime_seconds",
            "symbol_minus_semantic_runtime_seconds",
        )
    )
    return fieldnames


def write_comparison(
    baseline_path: Path,
    fifo_path: Path,
    semantic_path: Path,
    symbol_path: Path,
    output_path: Path,
) -> dict[str, int | float]:
    COMPARISON_METRICS = (
        "status",
        "runtime_seconds",
        "iprover_total_time_seconds",
        "proof_clause_count",
        "inst_num_of_loops",
        "res_num_of_loops",
        "sup_num_of_loops",
        "sup_num_of_clauses",
        "sup_fw_superposition",
        "sup_bw_superposition",
        "sup_eq_factoring",
        "sup_eq_resolution",
    )

    SOLVED_STATUSES = {
        "Theorem",
        "Unsatisfiable",
        "Satisfiable",
        "CounterSatisfiable",
        "ContradictoryAxioms",
        "TautologousConclusion",
    }

    baseline_order, baseline = read_results(baseline_path)
    semantic_order, semantic = read_results(semantic_path)
    symbol_order, symbol = read_results(symbol_path)
    fifo_order, fifo = read_results(fifo_path)

    semantic_metrics = read_aligned_agent_metrics(semantic_path.parent / "agent_metrics.csv")
    symbol_metrics = read_aligned_agent_metrics(symbol_path.parent / "agent_metrics.csv")

    order = list(dict.fromkeys([*baseline_order, *fifo_order, *semantic_order, *symbol_order]))


    fieldnames = comparison_fieldnames(COMPARISON_METRICS)

    summary = initial_comparison_summary(len(order))


    with output_path.open("w", newline="", encoding="utf-8") as destination:
        writer = csv.DictWriter(destination, fieldnames=fieldnames)
        writer.writeheader()
        for problem in order:
            baseline_row = baseline.get(problem, {})
            fifo_row = fifo.get(problem, {})
            semantic_row = semantic.get(problem, {})
            symbol_row = symbol.get(problem, {})
            semantic_metric_row = semantic_metrics.get(problem, {})
            symbol_metric_row = symbol_metrics.get(problem, {})
            row = build_comparison_row(
                problem,
                COMPARISON_METRICS,
                baseline_row,
                fifo_row,
                semantic_row,
                symbol_row,
            )
            row = add_agent_metrics(
                row,
                semantic_metric_row,
                symbol_metric_row,
            )
            writer.writerow(row)

            update_solved_summary(SOLVED_STATUSES, baseline_row, fifo_row, semantic_row, summary, symbol_row)

    agent_summary = calculate_agent_metric_summary(
        order,
        semantic_metrics,
        symbol_metrics,
    )
    return {**summary, **agent_summary}


def initial_comparison_summary(problem_count:int) -> dict[str, int]:
    summary = {
        "problems": problem_count,
        "baseline_solved": 0,
        "fifo_solved": 0,
        "semantic_solved": 0,
        "symbol_similarity_solved": 0,
        "baseline_only_solved": 0,
        "fifo_only_solved": 0,
        "semantic_only_solved": 0,
        "symbol_similarity_only_solved": 0,
    }
    return summary

def calculate_agent_metric_summary(
    order: Sequence[str],
    semantic_metrics: dict[str, dict[str, str]],
    symbol_metrics: dict[str, dict[str, str]],
) -> dict[str, int | float]:
    semantic_guided = 0
    semantic_fallback = 0
    symbol_targets = 0
    symbol_mapped = 0

    for problem in order:
        guided, fallback, targets, mapped = agent_metric_count(
            semantic_metrics.get(problem, {}),
            symbol_metrics.get(problem, {}),
        )
        semantic_guided += guided
        semantic_fallback += fallback
        symbol_targets += targets
        symbol_mapped += mapped

    return {
        "semantic_structural_fallback_percentage": (
            100.0 * semantic_fallback / semantic_guided
            if semantic_guided
            else 0.0
        ),
        "symbol_similarity_mapping_percentage": (
            100.0 * symbol_mapped / symbol_targets
            if symbol_targets
            else 0.0
        ),
    }


def agent_metric_count(semantic_metric_row: dict[str, str] | dict[Any, Any],
                       symbol_metric_row: dict[str, str] | dict[Any, Any]) -> tuple[
    int, int, int, int]:
    try:
        semantic_count = int(semantic_metric_row.get("semantic_selections", "0") or 0)
        fallback_count = int(semantic_metric_row.get("structural_fallback_selections", "0") or 0)
        symbol_targets = int(symbol_metric_row.get("target_symbol_count", "0") or 0)
        symbol_mapped = int(
            symbol_metric_row.get("mapped_target_symbol_count", "0") or 0
        )
    except ValueError:
        return 0, 0, 0, 0
    return (
            semantic_count + fallback_count,
            fallback_count,
            symbol_targets,
            symbol_mapped,
            )


def update_solved_summary(SOLVED_STATUSES: set[str], baseline_row: dict[str, str] | dict[Any, Any],
                          fifo_row: dict[str, str] | dict[Any, Any], semantic_row: dict[str, str] | dict[Any, Any],
                          summary: dict[str, int], symbol_row: dict[str, str] | dict[Any, Any]):
    baseline_solved = baseline_row.get("status") in SOLVED_STATUSES
    fifo_solved = fifo_row.get("status") in SOLVED_STATUSES
    semantic_solved = semantic_row.get("status") in SOLVED_STATUSES
    symbol_solved = symbol_row.get("status") in SOLVED_STATUSES
    summary["baseline_solved"] += int(baseline_solved)
    summary["fifo_solved"] += int(fifo_solved)
    summary["semantic_solved"] += int(semantic_solved)
    summary["symbol_similarity_solved"] += int(symbol_solved)
    summary["baseline_only_solved"] += int(
        baseline_solved and not fifo_solved and not semantic_solved and not symbol_solved
    )
    summary["fifo_only_solved"] += int(
        fifo_solved and not baseline_solved and not semantic_solved and not symbol_solved
    )
    summary["semantic_only_solved"] += int(
        semantic_solved and not baseline_solved and not fifo_solved and not symbol_solved
    )
    summary["symbol_similarity_only_solved"] += int(
        symbol_solved and not baseline_solved and not fifo_solved and not semantic_solved
    )


def write_summary(path: Path, summary: dict[str, int | float]) -> None:
    with path.open("w", newline="", encoding="utf-8") as destination:
        csv.writer(destination).writerows([("metric", "value"), *summary.items()])


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        validate_args(args)
        args.out_dir.mkdir(parents=True, exist_ok=True)
        problems = select_problems(args.problem_root, args.limit)
        if not problems:
            raise ValueError(f"No .tstp problems found under {args.problem_root}")

        problem_list = args.out_dir / "comparison_problems.txt"
        write_problem_list(problem_list, problems)
        print(f"Frozen comparison set: {problem_list} ({len(problems)} problems)", flush=True)

        baseline_results = run_guided_experiment(args, "baseline",problem_list,False)
        semantic_results = run_guided_experiment(args, "semantic", problem_list)
        symbol_results = run_guided_experiment(args, "symbol_similarity", problem_list)
        fifo_results = run_guided_experiment(args, "fifo", problem_list)

        comparison_path = args.out_dir / "comparison.csv"
        summary = write_comparison(baseline_results, fifo_results, semantic_results, symbol_results, comparison_path)
        summary_path = args.out_dir / "comparison_summary.csv"
        write_summary(summary_path, summary)

    except (ValueError, RuntimeError, TimeoutError, subprocess.CalledProcessError, OSError) as exc:
        print(f"Comparison failed: {exc}", file=sys.stderr)
        return 1

    print(f"\nComparison: {comparison_path}")
    print(f"Summary: {summary_path}")
    for key, value in summary.items():
        print(f"{key},{value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
