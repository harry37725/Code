from pathlib import Path
from types import SimpleNamespace

from app import sandbox


def test_docker_commands_install_with_network_then_test_without_it(monkeypatch, tmp_path):
    dependencies = tmp_path / "dependencies"
    dependencies.mkdir()
    monkeypatch.setattr(sandbox.os, "getuid", lambda: 1234)
    monkeypatch.setattr(sandbox.os, "getgid", lambda: 5678)
    install = sandbox.docker_install_command(tmp_path, dependencies)
    tests = sandbox.docker_test_command(tmp_path, dependencies)

    assert "python:3.12-slim" in install
    assert "python:3.12-slim" in tests
    assert install[install.index("--network") + 1] == "bridge"
    assert tests[tests.index("--network") + 1] == "none"
    for command in (install, tests):
        assert command[command.index("--memory") + 1] == "512m"
        assert command[command.index("--cpus") + 1] == "1"
        assert str(Path(tmp_path).resolve()) in command[command.index("--mount") + 1]
        assert str(dependencies.resolve()) in command[command.index("--mount", command.index("--mount") + 1) + 1]
    assert install[-2:] == ["-r", "requirements.txt"]
    assert tests[-2:] == ["pytest", "-q"]
    assert "readonly" in tests[tests.index("--mount", tests.index("--mount") + 1) + 1]
    assert install[install.index("--user") + 1] == "1234:5678"
    assert tests[tests.index("--user") + 1] == "1234:5678"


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


def test_temporary_dependency_cleanup_falls_back_to_ignore_errors(monkeypatch, tmp_path):
    class TemporaryDirectory:
        name = str(tmp_path / ".forge-test-deps-test")

        def cleanup(self):
            raise PermissionError("cleanup blocked")

    calls = []
    monkeypatch.setattr(sandbox.shutil, "which", lambda _name: "/usr/bin/docker")
    monkeypatch.setattr(
        sandbox,
        "tempfile",
        SimpleNamespace(TemporaryDirectory=lambda **_kwargs: TemporaryDirectory()),
    )
    monkeypatch.setattr(sandbox.subprocess, "run", lambda *_args, **_kwargs: SimpleNamespace(
        returncode=0, stdout="ok", stderr=""
    ))
    monkeypatch.setattr(
        sandbox.shutil,
        "rmtree",
        lambda path, ignore_errors: calls.append((path, ignore_errors)),
    )

    result = sandbox.run_tests(tmp_path)

    assert result["passed"] is True
    assert calls == [(TemporaryDirectory.name, True)]


def test_host_execution_is_disabled_unless_explicitly_enabled(monkeypatch, tmp_path):
    monkeypatch.setattr(sandbox.shutil, "which", lambda _name: None)
    monkeypatch.delenv("ALLOW_UNSAFE_LOCAL_EXEC", raising=False)
    monkeypatch.setattr(
        sandbox,
        "_run_local_tests",
        lambda _workspace: (_ for _ in ()).throw(AssertionError("host tests must not run")),
    )

    blocked = sandbox.run_tests(tmp_path)

    assert blocked["passed"] is False
    assert blocked["runner"] == "docker-unavailable"
    assert "not run on the host" in blocked["output"]

    monkeypatch.setenv("ALLOW_UNSAFE_LOCAL_EXEC", "true")
    monkeypatch.setattr(sandbox, "_run_local_tests", lambda _workspace: {
        "passed": True, "exit_code": 0, "output": "opted in", "runner": "unsafe-local",
    })
    allowed = sandbox.run_tests(tmp_path)
    assert allowed["passed"] is True
    assert allowed["runner"] == "unsafe-local"
