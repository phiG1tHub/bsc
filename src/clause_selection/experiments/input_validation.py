"""Validate runner settings before creating outputs or launching processes."""

import math
import os

from clause_selection.experiments.runner_config import RunnerConfig


def _parse_non_negative_int(name: str, value: str) -> int:
    if not value.isdigit():
        raise ValueError(f"{name} must be a non-negative integer, got: {value}")
    return int(value)


def _parse_positive_int(name: str, value: str) -> int:
    parsed = _parse_non_negative_int(name, value)
    if parsed < 1:
        raise ValueError(f"{name} must be a positive integer, got: {value}")
    return parsed


def _parse_non_negative_float(name: str, value: str) -> float:
    try:
        parsed = float(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a non-negative number, got: {value}") from exc
    if parsed < 0:
        raise ValueError(f"{name} must be a non-negative number, got: {value}")
    return parsed


def _parse_bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


def validate_config_values(config: RunnerConfig) -> None:
    """Check values without requiring the dataset or binaries to be installed."""
    for name in ("timeout", "cores", "jobs"):
        if getattr(config, name) < 1:
            raise ValueError(f"{name} must be positive")
    if config.limit < 0:
        raise ValueError("limit must be non-negative")
    if config.mode not in {"single", "multi"}:
        raise ValueError("mode must be 'single' or 'multi'")
    if not math.isfinite(config.timeout_grace) or config.timeout_grace < 0:
        raise ValueError(f"TIMEOUT_GRACE must be non-negative, got: {config.timeout_grace}")


def validate_config(config: RunnerConfig) -> None:
    validate_config_values(config)
    if config.tptp_root is not None and not config.tptp_root.is_dir():
        raise ValueError(f"TPTP_ROOT does not exist: {config.tptp_root}")
    if not config.prover.is_file() or not os.access(config.prover, os.X_OK):
        raise ValueError(f"Prover is not executable: {config.prover}")
    if config.problem_root is not None and not config.problem_root.is_dir():
        raise ValueError(f"PROBLEM_ROOT does not exist: {config.problem_root}")
    if config.knowledge_base is not None and not config.knowledge_base.is_file():
        raise ValueError(f"KNOWLEDGE_BASE does not exist: {config.knowledge_base}")
    if config.problem_list is not None and not config.problem_list.is_file():
        raise ValueError(f"PROBLEM_LIST does not exist: {config.problem_list}")
