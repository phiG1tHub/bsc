"""Configuration values and workspace defaults; no experiment execution."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from clause_selection.paths import adimen_knowledge_base, adimen_problem_root, workspace_root
from clause_selection.paths import default_tptp_root as default_tptp_root


def default_prover(name: str) -> Path:
    local = workspace_root() / "iprover" / name
    installed = Path("/opt/iprover") / name
    return installed if not local.is_file() and installed.is_file() else local


def default_out_dir() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    return workspace_root() / "experiments" / "results" / stamp


@dataclass(frozen=True)
class RunnerConfig:
    """Settings for a single run; use dataclasses.replace for Python variants."""

    tptp_root: Path | None = None
    timeout: int = 30
    limit: int = 20
    cores: int = 1
    jobs: int = 1
    domain: str = ""
    mode: str = "single"
    out_dir: Path = field(default_factory=default_out_dir)
    problem_list: Path | None = None
    multi_prover: Path = field(default_factory=lambda: default_prover("iproveropt-multi-core.sh"))
    single_prover: Path = field(default_factory=lambda: default_prover("iproveropt"))
    interactive: bool = False
    external_ip: str = "127.0.0.1"
    external_port: str = "12345"
    sockets_server: Path | None = None
    start_sockets_server: bool = False
    prover_flags: tuple[str, ...] = ()
    interactive_prover_flags: tuple[str, ...] = ()
    experiment_label: str = ""
    agent_heuristic: str = ""
    agent_command: str = ""
    problem_root: Path | None = None
    problem_glob: str = ""
    knowledge_base: Path | None = None
    timeout_grace: float = 5.0

    def __post_init__(self) -> None:
        # Apply dataset defaults together, after any explicit input source is known.
        use_adimen = (
            self.problem_root is None and self.problem_list is None and self.tptp_root is None
        )
        if use_adimen:
            object.__setattr__(self, "problem_root", adimen_problem_root())
            if self.knowledge_base is None:
                object.__setattr__(self, "knowledge_base", adimen_knowledge_base())
        if not self.problem_glob:
            object.__setattr__(self, "problem_glob", "*.tstp" if use_adimen else "*.p")

    def wrapper_include_root(self, wrapper: Path) -> Path:
        if self.mode == "single" and self.tptp_root is not None:
            return self.tptp_root
        return wrapper.parent

    @property
    def prover(self) -> Path:
        if self.mode == "multi":
            return self.multi_prover
        return self.single_prover
