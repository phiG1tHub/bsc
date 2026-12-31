"""Shared lifecycle helpers for guidance-agent subprocesses."""

import json
import os
import signal
import socket
import subprocess
import time
from pathlib import Path


def ensure_port_is_free(host: str, port: int) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((host, port))
        except OSError as exc:
            raise ValueError(f"Agent port {host}:{port} is already in use") from exc


def _startup_error(message: str, log_path: Path) -> str:
    """Include recent subprocess output without loading an unbounded log."""
    header = f"{message}\nAgent log: {log_path}"
    try:
        with log_path.open("rb") as log:
            size = log.seek(0, os.SEEK_END)
            log.seek(max(0, size - 32 * 1024))
            lines = log.read().decode("utf-8", errors="replace").splitlines()
    except OSError as exc:
        return f"{header} (could not read log: {exc})"
    return "\n".join([header, *lines[-50:]])


def wait_for_agent(
    process: subprocess.Popen[bytes], host: str, port: int, timeout: float, log_path: Path
) -> None:
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        exit_code = process.poll()
        if exit_code is not None:
            message = f"Agent exited during startup with code {exit_code}"
            raise RuntimeError(_startup_error(message, log_path))
        try:
            with socket.create_connection((host, port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.1)
    message = f"Agent did not listen on {host}:{port} within {timeout:g}s"
    raise TimeoutError(_startup_error(message, log_path))


def completed_agent_metrics(path: Path) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    if not path.exists():
        return records
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            # The agent may be appending the final line while we poll.
            continue
        session_index = record.get("session_index")
        if session_index is not None:
            # Connection zero is the runner's readiness probe. Later
            # zero-message connections are legitimate problems that iProver
            # discharged before external given-clause selection began.
            if int(session_index) > 0:
                records.append(record)
        elif int(record.get("protocol_messages_received", 0)) > 0:
            # Backward compatibility for metrics written before session IDs.
            records.append(record)
    return records


def wait_for_agent_metrics(
    process: subprocess.Popen[bytes],
    metrics_path: Path,
    expected: int,
    timeout: float = 150.0,
) -> None:
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Agent exited before writing all {expected} metric sessions")
        if len(completed_agent_metrics(metrics_path)) >= expected:
            return
        time.sleep(0.05)
    completed = len(completed_agent_metrics(metrics_path))
    raise RuntimeError(
        f"Timed out waiting for agent metrics: {completed}/{expected} sessions completed"
    )


def stop_agent(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()


def check_agent_log(agent_log_path: Path, heuristic: str) -> None:
    agent_log_text = agent_log_path.read_text(encoding="utf-8", errors="replace")
    if "Exception in thread" in agent_log_text or "Traceback (most recent call last)" in agent_log_text:
        raise RuntimeError(f"{heuristic} agent failed; inspect {agent_log_path}")
