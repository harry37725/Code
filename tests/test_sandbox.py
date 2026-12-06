from pathlib import Path
from types import SimpleNamespace

from app import sandbox


def test_docker_commands_install_with_network_then_test_without_it(tmp_path):
    install = sandbox.docker_install_command(tmp_path)
    tests = sandbox.docker_test_command(tmp_path)

    assert "python:3.12-slim" in install
    assert "python:3.12-slim" in tests
    assert install[install.index("--network") + 1] == "bridge"
    assert tests[tests.index("--network") + 1] == "none"
    for command in (install, tests):
        assert command[command.index("--memory") + 1] == "512m"
        assert command[command.index("--cpus") + 1] == "1"
        assert str(Path(tmp_path).resolve()) in command[command.index("--mount") + 1]
    assert install[-2:] == ["-r", "requirements.txt"]
    assert tests[-2:] == ["pytest", "-q"]


def test_run_tests_installs_then_runs_with_network_disabled(monkeypatch, tmp_path):
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr(sandbox.shutil, "which", lambda _name: "/usr/bin/docker")
    monkeypatch.setattr(sandbox.subprocess, "run", fake_run)

    result = sandbox.run_tests(tmp_path)

    assert result["passed"] is True
    assert result["runner"] == "docker"
    assert calls[0][0][1:3] == ["info", "--format"]
    assert calls[1][0][calls[1][0].index("--network") + 1] == "bridge"
    assert calls[2][0][calls[2][0].index("--network") + 1] == "none"
    assert calls[1][1]["timeout"] == 120
    assert calls[2][1]["timeout"] == 120


def test_failed_dependency_install_prevents_test_execution(monkeypatch, tmp_path):
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        if len(calls) == 2:
            return SimpleNamespace(returncode=1, stdout="", stderr="install failed")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(sandbox.shutil, "which", lambda _name: "/usr/bin/docker")
    monkeypatch.setattr(sandbox.subprocess, "run", fake_run)

    result = sandbox.run_tests(tmp_path)

    assert result["passed"] is False
    assert "dependency installation failed" in result["output"].lower()
    assert len(calls) == 2
