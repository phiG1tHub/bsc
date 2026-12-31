import json
import socket
import sys

import pytest

from clause_selection.experiments import run_config, run_experiments


@pytest.fixture
def agent_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_experiment_reports_startup_traceback(tmp_path, agent_port, capsys):
    script = tmp_path / "agent.py"
    script.write_text(
        'print("old output\\n" * 60)\nraise RuntimeError("model failed to load")\n',
        encoding="utf-8",
    )
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "runner": {
                    "single_prover": sys.executable,
                    "problem_root": str(tmp_path),
                    "external_port": str(agent_port),
                    "out_dir": str(tmp_path),
                },
                "agent": {"script": str(script), "startup_timeout": 5},
            }
        ),
        encoding="utf-8",
    )

    assert run_config.main(["--config", str(config)]) == 1
    error = capsys.readouterr().err
    log = tmp_path / "agent.log"
    assert "Agent exited during startup with code 1" in error
    assert str(log) in error
    assert "Traceback (most recent call last)" in error
    assert "RuntimeError: model failed to load" in error
    assert error.count("old output") < 50
    assert log.read_text(encoding="utf-8").count("old output") == 60


def test_comparison_reports_agent_stderr(tmp_path, agent_port, monkeypatch):
    args = run_experiments.build_parser().parse_args(["--port", str(agent_port)])
    monkeypatch.setattr(
        run_experiments,
        "build_agent_command",
        lambda *_: [sys.executable, "-c", "raise ValueError('bad model')"],
    )
    with pytest.raises(RuntimeError, match="ValueError: bad model"):
        with run_experiments.running_agent(args, "semantic", tmp_path):
            pytest.fail("the agent should not start")
