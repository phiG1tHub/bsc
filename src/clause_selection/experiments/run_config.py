"""CLI for one JSON-configured experiment, optionally managing a guidance agent."""

from __future__ import annotations

import argparse
import csv
import shlex
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Iterator, Sequence

from clause_selection.experiments.agent_process import (
    check_agent_log,
    ensure_port_is_free,
    stop_agent,
    wait_for_agent,
    wait_for_agent_metrics,
)
from clause_selection.experiments.config_loader import ExperimentConfig, load_config
from clause_selection.experiments.input_validation import validate_config, validate_config_values
from clause_selection.experiments.runner_config import RunnerConfig, workspace_root
from clause_selection.experiments.tptp_runner import run_experiment


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--out-dir", type=Path, help="override the JSON output directory")
    parser.add_argument("--timeout", type=int, help="override the JSON timeout")
    parser.add_argument("--limit", type=int, help="override the JSON problem limit")
    parser.add_argument("--jobs", type=int, help="override the JSON parallel job count")
    parser.add_argument("--dry-run", action="store_true", help="print resolved config without starting processes")
    return parser


def config_from_args(args: argparse.Namespace) -> ExperimentConfig:
    config = load_config(args.config)
    overrides = {
        name: getattr(args, name)
        for name in ("out_dir", "timeout", "limit", "jobs")
        if getattr(args, name) is not None
    }
    if "out_dir" in overrides:
        overrides["out_dir"] = overrides["out_dir"].expanduser().resolve()
    runner = replace(config.runner, **overrides)
    validate_config_values(runner)
    return replace(config, runner=runner)


def build_agent_command(config: ExperimentConfig) -> list[str]:
    if config.agent is None:
        return []
    runner = config.runner
    script = config.agent.script
    entrypoint = [str(script)] if script else ["-m", "clause_selection.agent.server"]
    command = [
        sys.executable, "-u", *entrypoint,
        "--host", runner.external_ip,
        "--port", runner.external_port,
        "--metrics-file", str(runner.out_dir / "agent_metrics.jsonl"),
    ]
    for name, value in config.agent.options.items():
        flag = "--" + name.replace("_", "-")
        if isinstance(value, bool):
            if value:
                command.append(flag)
        else:
            command.extend([flag, str(value)])
    return command


@contextmanager
def running_agent(config: ExperimentConfig) -> Iterator[RunnerConfig]:
    """
    Contextmanager controls external agent startup/shutdown

    the "TPTP runner" module only receives prover settings and dispatches iProver instances.

    """

    # experiments without the agent process
    if config.agent is None:
        yield config.runner
        return
    runner = config.runner
    port = int(runner.external_port)
    ensure_port_is_free(runner.external_ip, port)
    command = build_agent_command(config)
    log_path = runner.out_dir / "agent.log"
    (runner.out_dir / "agent_metrics.jsonl").write_text("", encoding="utf-8")
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            command, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=True, cwd=workspace_root(),
        )
        try:
            wait_for_agent(process, runner.external_ip, port, config.agent.startup_timeout, log_path)
            yield replace(
                runner,
                agent_command=shlex.join(command),
                agent_heuristic=str(config.agent.options.get("clause_heuristic", "")),
            )
            # Prover exit can precede the agent's final embedding cleanup and
            # metrics write. Count actual results, since limit may exceed the
            # available problems (or be zero to select all problems).
            with (runner.out_dir / "results.csv").open(newline="", encoding="utf-8") as source:
                expected = sum(1 for _ in csv.DictReader(source))
            wait_for_agent_metrics(process, runner.out_dir / "agent_metrics.jsonl", expected)
        finally:
            stop_agent(process)
    check_agent_log(log_path, runner.agent_heuristic or "guidance")


def run_config(config: ExperimentConfig) -> Path:
    """Save the resolved settings and run one experiment with its optional agent."""
    validate_config(config.runner)
    if config.agent is not None:
        if config.agent.script is not None and not config.agent.script.is_file():
            raise ValueError(f"Agent script does not exist: {config.agent.script}")
        if not 1 <= int(config.runner.external_port) <= 65535:
            raise ValueError("external_port must be between 1 and 65535")

    config.runner.out_dir.mkdir(parents=True, exist_ok=True)
    snapshot = config.runner.out_dir / "resolved_config.json"
    snapshot.write_text(config.to_json(relative_to=snapshot.parent), encoding="utf-8")
    with running_agent(config) as runner:
        return run_experiment(runner)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        config = config_from_args(args)
        if args.dry_run:
            print(config.to_json(), end="")
            return 0
        run_config(config)
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(f"Experiment failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
