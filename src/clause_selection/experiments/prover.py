"""Build and execute one iProver command with a wall-clock deadline."""

from __future__ import annotations

import os
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from clause_selection.experiments.runner_config import RunnerConfig


def build_command(
    config: RunnerConfig, problem: str, *, relative_to: Path | None = None
) -> list[str]:
    if config.mode == "multi":
        cmd = [
            str(config.multi_prover), "-l",
            "tptp",
            "-t", str(config.timeout),
            "-c", str(config.cores),
        ]
    else:
        cmd = [
            str(config.single_prover),
            "--time_out_real", str(config.timeout),
        ]
        if config.tptp_root is not None:
            cmd.extend(["--include_path", os.path.relpath(config.tptp_root, relative_to)])

    cmd.extend(config.prover_flags)
    if config.interactive:
        cmd.extend(
            [
                "--interactive_mode",
                "true",
                "--external_ip_address", config.external_ip,
                "--external_port", config.external_port,
            ]
        )
        cmd.extend(config.interactive_prover_flags)

    # iProver echoes the input name in proof records.
    cmd.append(os.path.relpath(problem, relative_to) if os.path.isabs(problem) else problem)
    return cmd


@dataclass(frozen=True)
class ProverExecution:
    exit_code: int
    runtime_seconds: float


def execute_prover(config: RunnerConfig, problem: str, log_path: Path) -> ProverExecution:
    """Run the prover, allowing a grace period for its final statistics."""
    env = None
    if config.knowledge_base is not None:
        # iProver pipes first-order input to the clausifier, losing its source directory.
        include_root = config.wrapper_include_root(Path(problem))
        env = {**os.environ, "TPTP": str(include_root.absolute())}
    started = time.perf_counter()
    with log_path.open("wb") as log_file:
        process = subprocess.Popen(
            build_command(config, problem),
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        hard_timeout = config.timeout + config.timeout_grace
        try:
            exit_code = process.wait(timeout=hard_timeout)
        except subprocess.TimeoutExpired:
            exit_code = 124
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            log_file.write(
                (
                    f"\nPython runner timeout after {hard_timeout:g}s "
                    f"({config.timeout}s iProver timeout + "
                    f"{config.timeout_grace:g}s shutdown grace)\n"
                ).encode("utf-8")
            )
    return ProverExecution(exit_code, time.perf_counter() - started)
