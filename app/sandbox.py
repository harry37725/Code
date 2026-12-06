import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


IMAGE = "python:3.12-slim"
TIMEOUT_SECONDS = 120


def _docker_user_args() -> list[str]:
    get_uid = getattr(os, "getuid", None)
    get_gid = getattr(os, "getgid", None)
    if get_uid is None or get_gid is None:
        return []
    return ["--user", f"{get_uid()}:{get_gid()}"]


def docker_install_command(
    workspace: Path,
    dependencies: Path,
    docker: str = "docker",
) -> list[str]:
    return [
        docker,
        "run",
        "--rm",
        "--network",
        "bridge",
        "--memory",
        "512m",
        "--cpus",
        "1",
        *_docker_user_args(),
        "--mount",
        f"type=bind,source={workspace.resolve()},target=/app",
        "--mount",
        f"type=bind,source={dependencies.resolve()},target=/deps",
        "--workdir",
        "/app/backend",
        IMAGE,
        "python",
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "--target",
        "/deps",
        "-r",
        "requirements.txt",
    ]


def docker_test_command(
    workspace: Path,
    dependencies: Path,
    docker: str = "docker",
) -> list[str]:
    return [
        docker,
        "run",
        "--rm",
        "--network",
        "none",
        "--memory",
        "512m",
        "--cpus",
        "1",
        *_docker_user_args(),
        "--mount",
        f"type=bind,source={workspace.resolve()},target=/app",
        "--mount",
        f"type=bind,source={dependencies.resolve()},target=/deps,readonly",
        "--env",
        "PYTHONPATH=/deps",
        "--workdir",
        "/app/backend",
        IMAGE,
        "python",
        "-m",
        "pytest",
        "-q",
    ]


def _result(passed: bool, exit_code: int, output: str, runner: str) -> dict:
    return {
        "passed": passed,
        "exit_code": exit_code,
        "output": output[-4000:],
        "runner": runner,
    }


def _run_local_tests(workspace: Path) -> dict:
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q"],
            cwd=workspace / "backend",
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        output = (exc.stdout or "") + (exc.stderr or "")
        return _result(False, -1, f"Local test timeout after {TIMEOUT_SECONDS}s.\n{output}", "unsafe-local")
    except OSError as exc:
        return _result(False, -1, f"Unable to run local tests: {exc}", "unsafe-local")
    return _result(
        result.returncode == 0,
        result.returncode,
        result.stdout + result.stderr,
        "unsafe-local",
    )


def run_tests(workspace: Path) -> dict:
    workspace = Path(workspace).resolve()
    docker = shutil.which("docker")
    if docker is None:
        unavailable = "Docker CLI is not installed."
    else:
        try:
            availability = subprocess.run(
                [docker, "info", "--format", "{{.ServerVersion}}"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            unavailable = (
                ""
                if availability.returncode == 0
                else f"Docker daemon is unavailable: {(availability.stderr or availability.stdout).strip()}"
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            unavailable = f"Docker availability check failed: {exc}"

    if unavailable:
        if os.getenv("ALLOW_UNSAFE_LOCAL_EXEC", "").lower() == "true":
            result = _run_local_tests(workspace)
            result["output"] = f"{unavailable}\nUnsafe local execution explicitly enabled.\n{result['output']}"
            return result
        return _result(
            False,
            -1,
            f"{unavailable} Generated tests were not run on the host. Set ALLOW_UNSAFE_LOCAL_EXEC=true only to explicitly allow unsafe local execution.",
            "docker-unavailable",
        )

    dependency_dir = tempfile.TemporaryDirectory(
        prefix=".forge-test-deps-",
        dir=workspace,
    )
    try:
        dependencies = Path(dependency_dir.name)
        try:
            install = subprocess.run(
                docker_install_command(workspace, dependencies, docker),
                capture_output=True,
                text=True,
                timeout=TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired as exc:
            output = (exc.stdout or "") + (exc.stderr or "")
            return _result(False, -1, f"Dependency installation timed out after {TIMEOUT_SECONDS}s.\n{output}", "docker")
        except OSError as exc:
            return _result(False, -1, f"Unable to install generated dependencies in Docker: {exc}", "docker")

        if install.returncode:
            return _result(
                False,
                install.returncode,
                f"Generated dependency installation failed.\n{install.stdout}{install.stderr}",
                "docker",
            )

        try:
            tests = subprocess.run(
                docker_test_command(workspace, dependencies, docker),
                capture_output=True,
                text=True,
                timeout=TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired as exc:
            output = (exc.stdout or "") + (exc.stderr or "")
            return _result(False, -1, f"Generated tests timed out after {TIMEOUT_SECONDS}s.\n{output}", "docker")
        except OSError as exc:
            return _result(False, -1, f"Unable to run generated tests in Docker: {exc}", "docker")
    finally:
        try:
            dependency_dir.cleanup()
        except OSError:
            shutil.rmtree(dependency_dir.name, ignore_errors=True)
    return _result(
        tests.returncode == 0,
        tests.returncode,
        tests.stdout + tests.stderr,
        "docker",
    )
