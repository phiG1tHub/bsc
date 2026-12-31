"""Load JSON experiment variants without importing the prover or guidance models."""

from __future__ import annotations

import json
import math
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import get_args, get_type_hints

from clause_selection.experiments.input_validation import validate_config_values
from clause_selection.experiments.runner_config import RunnerConfig


@dataclass(frozen=True)
class GuidanceConfig:
    script: Path | None = None
    startup_timeout: float = 300.0
    options: dict[str, str | int | float | bool] = field(default_factory=dict)


@dataclass(frozen=True)
class ExperimentConfig:
    runner: RunnerConfig
    agent: GuidanceConfig | None = None

    def to_json(self, *, relative_to: Path | None = None) -> str:
        """Expand defaults and optionally rebase file paths for a saved snapshot."""
        data = asdict(self)
        if relative_to is not None:
            agent = data["agent"]
            if agent:
                options = agent["options"]
                for key in AGENT_PATH_OPTIONS:
                    if options.get(key):
                        options[key] = os.path.relpath(options[key], relative_to)

        def encode_path(path: Path) -> str:
            return str(path) if relative_to is None else os.path.relpath(path, relative_to)

        return json.dumps(data, default=encode_path, indent=2, allow_nan=False) + "\n"


def _resolve_path(value: str, directory: Path) -> Path:
    path = Path(value).expanduser()
    return (directory / path).resolve() if not path.is_absolute() else path.resolve()


def _runner_settings(data: object, directory: Path) -> dict:
    if not isinstance(data, dict):
        raise ValueError("runner must be a JSON object")
    field_types = get_type_hints(RunnerConfig)
    settings = {}
    for name, value in data.items():
        if name not in field_types:
            raise ValueError(f"Unknown runner setting: {name}")
        expected = field_types[name]
        if expected is Path or Path in get_args(expected):
            if value is None and type(None) in get_args(expected):
                settings[name] = None
                continue
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"runner.{name} must be a non-empty path string")
            value = _resolve_path(value, directory)
        elif expected == tuple[str, ...]:
            if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
                raise ValueError(f"runner.{name} must be an array of argument strings")
            value = tuple(value)
        elif expected is float:
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError(f"runner.{name} must be a finite number")
            value = float(value)
        elif type(value) is not expected:
            raise ValueError(f"runner.{name} must be {expected.__name__}")
        settings[name] = value
    return settings


# These options denote local files; model IDs and embedding_model_file stay literal.
AGENT_PATH_OPTIONS = {
    "symbol_mapping_path", "numberbatch_path", "model2vec_model_path",
    "model2vec_vocabulary_path",
}


def _agent_settings(data: object, directory: Path) -> dict | None:
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ValueError("agent must be an object or null")
    unknown = data.keys() - {"script", "startup_timeout", "options"}
    if unknown:
        raise ValueError(f"Unknown agent settings: {', '.join(sorted(unknown))}")
    settings = dict(data)
    if settings.get("script") is not None:
        if not isinstance(settings["script"], str) or not settings["script"].strip():
            raise ValueError("agent.script must be a non-empty path string")
        settings["script"] = _resolve_path(settings["script"], directory)
    if "startup_timeout" in settings:
        timeout = settings["startup_timeout"]
        if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("agent.startup_timeout must be a finite positive number")
    options = settings.get("options", {})
    if not isinstance(options, dict):
        raise ValueError("agent.options must be an object")
    options = dict(options)
    for name, value in options.items():
        if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
            raise ValueError(f"agent.options.{name}: use snake_case keys without '--'")
        if name in {"host", "port", "metrics_file"}:
            raise ValueError(f"agent.options.{name} is supplied by the runner")
        if type(value) not in (str, int, float, bool):
            raise ValueError(f"agent.options.{name} must be a string, number, or boolean")
        if type(value) is float and not math.isfinite(value):
            raise ValueError(f"agent.options.{name} must be finite")
        if name in AGENT_PATH_OPTIONS and value:
            if not isinstance(value, str):
                raise ValueError(f"agent.options.{name} must be a path string")
            options[name] = str(_resolve_path(value, directory))
    settings["options"] = options
    return settings


def _read_variant(path: Path, ancestors: tuple[Path, ...] = ()) -> dict:
    path = path.resolve()
    if path in ancestors:
        chain = " -> ".join(str(item) for item in (*ancestors, path))
        raise ValueError(f"Config inheritance cycle: {chain}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read config {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"Config {path} must contain an object")
    unknown = data.keys() - {"extends", "runner", "agent"}
    if unknown:
        raise ValueError(f"Unknown config sections in {path}: {', '.join(sorted(unknown))}")

    merged = {"runner": {}, "agent": None}
    if "extends" in data:
        parent = data["extends"]
        if not isinstance(parent, str) or not parent.strip():
            raise ValueError(f"extends in {path} must be a non-empty filename")
        merged = _read_variant(_resolve_path(parent, path.parent), (*ancestors, path))
    merged["runner"].update(_runner_settings(data.get("runner", {}), path.parent))
    if "agent" in data:
        agent = _agent_settings(data["agent"], path.parent)
        if agent is not None and merged["agent"] is not None:
            base = merged["agent"]
            agent = {**base, **agent, "options": {**base["options"], **agent["options"]}}
        merged["agent"] = agent
    return merged


def load_config(path: Path) -> ExperimentConfig:
    """Apply defaults, then base JSON, then child JSON. Arrays replace arrays."""
    data = _read_variant(path)
    agent = GuidanceConfig(**data["agent"]) if data["agent"] is not None else None
    if agent is not None:
        if data["runner"].get("interactive") is False:
            raise ValueError("A managed agent requires runner.interactive=true (or omit it)")
        data["runner"]["interactive"] = True
    runner = RunnerConfig(**data["runner"])
    validate_config_values(runner)
    return ExperimentConfig(runner, agent)
