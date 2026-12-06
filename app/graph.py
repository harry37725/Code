from datetime import datetime, timezone
import json
import os
from pathlib import Path, PurePosixPath
from typing import Any, Literal

from langgraph.graph import END, StateGraph
from langgraph.types import interrupt
from pydantic import BaseModel, Field

from app.generator import (
    _readme,
    generate_project_files,
    generate_task_files,
    infer_project_name,
    validate_generated_files,
)
from app.llm import get_chat_model
from app.sandbox import run_tests
from app.state import ProjectState
from app.workspace import create_workspace, read_project_file, write_project_file


class FilePatch(BaseModel):
    path: str
    content: str
    explanation: str


class DebuggerResponse(BaseModel):
    patches: list[FilePatch] = Field(default_factory=list)


class RequirementsSpec(BaseModel):
    project_name: str
    functional_requirements: list[str] = Field(default_factory=list)
    non_functional_requirements: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    clarifications: list[str] = Field(default_factory=list)


class ArchitectureSpec(BaseModel):
    frontend: str
    backend: str
    database: str
    auth: str
    api_endpoints: list[str] = Field(default_factory=list)
    data_models: list[str] = Field(default_factory=list)
    api_style: str = "REST"
    testing: str = "pytest"


class DevelopmentTask(BaseModel):
    id: str
    title: str
    description: str
    dependencies: list[str] = Field(default_factory=list)
    files: list[str] = Field(default_factory=list)
    status: str = "pending"


class TaskPlanSpec(BaseModel):
    tasks: list[DevelopmentTask]


class ReviewIssue(BaseModel):
    file: str
    severity: Literal["critical", "high", "medium", "low", "info"]
    issue: str


class ReviewResponse(BaseModel):
    issues: list[ReviewIssue] = Field(default_factory=list)


def _structured_result(model, schema: type[BaseModel], prompt: str) -> BaseModel:
    result = model.with_structured_output(schema).invoke(prompt)
    return result if isinstance(result, schema) else schema.model_validate(result)


def _order_tasks(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    remaining = {task["id"]: dict(task) for task in tasks}
    ordered = []
    completed = set()
    while remaining:
        ready = [
            task for task in remaining.values()
            if set(task.get("dependencies", [])) <= completed
        ]
        if not ready:
            raise ValueError("Task plan contains a missing dependency or cycle")
        for task in ready:
            ordered.append(task)
            completed.add(task["id"])
            del remaining[task["id"]]
    return ordered


def _validate_task_plan(tasks: list[DevelopmentTask]) -> None:
    if not tasks:
        raise ValueError("Task plan must contain at least one task")
    task_ids = [task.id for task in tasks]
    if len(task_ids) != len(set(task_ids)):
        raise ValueError("Task IDs must be unique")
    known_ids = set(task_ids)
    if any(not task.files for task in tasks):
        raise ValueError("Every task must have explicit file ownership")
    if any(dependency not in known_ids for task in tasks for dependency in task.dependencies):
        raise ValueError("Task plan references an unknown dependency")
    _order_tasks([task.model_dump() for task in tasks])


def max_debug_retries() -> int:
    try:
        return max(1, int(os.getenv("MAX_DEBUG_RETRIES", "3")))
    except ValueError as exc:
        raise ValueError("MAX_DEBUG_RETRIES must be a positive integer") from exc


def update(state: dict[str, Any], agent: str, status: str, title: str, detail: str):
    return {
        "updates": [{
            "agent": agent,
            "status": status,
            "title": title,
            "detail": detail,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }]
    }


def _generation_mode_fields(
    state: ProjectState,
    model,
    fallback_reason: str | None = None,
) -> dict[str, Any]:
    if fallback_reason:
        llm_status = "template_no_key" if model is None else "llm_failed_fallback"
        message = fallback_reason
    elif model is None:
        llm_status = "template_no_key"
        message = "No API key configured for the selected provider; local templates are in use."
    else:
        llm_status = "llm"
        message = None

    previous_status = state.get("llm_status")
    if previous_status == "llm_failed_fallback" and llm_status == "llm":
        llm_status = previous_status
    elif previous_status == "llm_failed_fallback" and llm_status == "template_no_key":
        llm_status = previous_status
    existing_errors = state.get("errors", [])
    additions = [message] if message and message not in existing_errors else []
    return {
        "generation_mode": "llm" if llm_status == "llm" else "template",
        "llm_status": llm_status,
        **({"errors": additions} if additions else {}),
    }


def requirements_node(state: ProjectState):
    prompt = state["user_request"]
    model = get_chat_model()
    fallback = RequirementsSpec(
        project_name=infer_project_name(prompt),
        functional_requirements=[prompt],
        non_functional_requirements=[
            "Responsive interface",
            "Input validation",
            "Persistent application state",
        ],
        acceptance_criteria=["Application builds", "Core tests pass"],
        clarifications=[],
    )
    fallback_reason = None
    if model:
        try:
            fallback = _structured_result(
                model,
                RequirementsSpec,
                "Analyze this application request. Identify functional and non-functional requirements, "
                "acceptance criteria, and important ambiguities. "
                f"Request: {prompt}",
            )
        except Exception as exc:
            fallback_reason = f"Requirements analysis failed; using local fallback: {type(exc).__name__}: {exc}"
    else:
        fallback.clarifications.append("No LLM API key configured; using local planning mode.")

    return {
        "requirements": fallback.model_dump(),
        "current_stage": "architecture",
        **_generation_mode_fields(state, model, fallback_reason),
        **update(state, "requirements", "complete", "Requirements analyzed", "Functional and non-functional requirements captured."),
    }


def architect_node(state: ProjectState):
    model = get_chat_model()
    fallback = {
        "frontend": "React + Vite",
        "backend": "FastAPI",
        "database": "SQLite for local, PostgreSQL for production",
        "auth": "JWT",
        "authentication": "JWT",
        "api_endpoints": ["GET /api/health", "GET /api/items", "POST /api/items"],
        "data_models": ["Item(id, title, done)"],
        "testing": "pytest",
        "api_style": "REST",
    }
    if model:
        try:
            architecture = _structured_result(
                model,
                ArchitectureSpec,
                "Design a practical full-stack application architecture for these requirements. "
                "Name the frontend, backend, database, authentication approach, API endpoints, "
                "and data models.\n"
                f"Requirements: {state.get('requirements', {})}",
            ).model_dump()
            architecture["authentication"] = architecture["auth"]
        except Exception as exc:
            architecture = fallback
            fallback_reason = f"Architecture design failed; using local fallback: {type(exc).__name__}: {exc}"
        else:
            fallback_reason = None
    else:
        architecture = fallback
        fallback_reason = None
    return {
        "architecture": architecture,
        "current_stage": "planning",
        **_generation_mode_fields(state, model, fallback_reason),
        **update(state, "architect", "complete", "Architecture designed", "React, FastAPI, REST and JWT architecture selected."),
    }


def planner_node(state: ProjectState):
    fallback = TaskPlanSpec(tasks=[
        DevelopmentTask(
            id="T1", title="Implement backend API",
            description="Create the API and runtime dependencies.",
            files=["backend/main.py", "backend/requirements.txt"],
        ),
        DevelopmentTask(
            id="T2", title="Implement frontend",
            description="Create the responsive application UI.",
            dependencies=["T1"], files=["frontend/**"],
        ),
        DevelopmentTask(
            id="T3", title="Add backend tests",
            description="Add tests for the core application behavior.",
            dependencies=["T1"], files=["backend/test_main.py"],
        ),
        DevelopmentTask(
            id="T4", title="Document setup",
            description="Document installation, run, and test commands.",
            dependencies=["T2", "T3"], files=["README.md"],
        ),
    ])
    model = get_chat_model()
    fallback_reason = None
    if model:
        try:
            fallback = _structured_result(
                model,
                TaskPlanSpec,
                "Create a dependency-aware implementation plan. Give each task a unique ID, "
                "description, dependency IDs, and explicit owned file paths or directory patterns "
                "such as frontend/**. Include tasks that cover backend/main.py, backend/test_main.py, "
                "frontend/src/App.jsx, frontend/src/main.jsx, frontend/package.json, and README.md. "
                f"Requirements: {state.get('requirements', {})}\n"
                f"Architecture: {state.get('architecture', {})}",
            )
            _validate_task_plan(fallback.tasks)
        except Exception as exc:
            fallback_reason = f"Planning failed; using local task plan: {type(exc).__name__}: {exc}"
            fallback = TaskPlanSpec(tasks=fallback.tasks)
    ordered = _order_tasks([task.model_dump() for task in fallback.tasks])
    for task in ordered:
        task["status"] = "ready" if not task["dependencies"] else "blocked"
    return {
        "task_plan": ordered,
        "current_stage": "development",
        **_generation_mode_fields(state, model, fallback_reason),
        **update(
            state,
            "planner",
            "complete",
            "Implementation plan created",
            f"{len(ordered)} dependency-linked implementation tasks defined.",
        ),
    }


def approval_node(state: ProjectState):
    if os.getenv("AUTO_APPROVE", "").lower() == "true":
        decision = {"approved": True, "feedback": "Automatically approved by configuration."}
    else:
        decision = interrupt({
            "type": "human_approval",
            "project_id": state["project_id"],
            "requirements": state.get("requirements", {}),
            "architecture": state.get("architecture", {}),
            "task_plan": state.get("task_plan", []),
        })
    approved = bool(decision.get("approved")) if isinstance(decision, dict) else bool(decision)
    feedback = str(decision.get("feedback", "")) if isinstance(decision, dict) else ""
    return {
        "approval_status": "approved" if approved else "rejected",
        "approval_feedback": feedback,
        "current_stage": "development" if approved else "rejected",
        **update(
            state,
            "approval",
            "approved" if approved else "rejected",
            "Plan approval",
            feedback or ("Implementation approved." if approved else "Implementation rejected."),
        ),
    }


def route_approval(state: ProjectState):
    return "developer" if state.get("approval_status") == "approved" else "quality_gate"


def _task_owns_file(task: dict[str, Any], path: str) -> bool:
    return any(
        path == pattern
        or (pattern.endswith("/**") and path.startswith(pattern[:-2]))
        for pattern in task.get("files", [])
    )


def _assign_template_files(
    tasks: list[dict[str, Any]],
    files: dict[str, str],
) -> dict[str, dict[str, str]]:
    task_files = {task["id"]: {} for task in tasks}
    remaining = dict(files)
    for task in tasks:
        owned = {
            path: content for path, content in remaining.items()
            if _task_owns_file(task, path)
        }
        task_files[task["id"]].update(owned)
        for path in owned:
            del remaining[path]
    if ".gitignore" in remaining:
        task_files[tasks[-1]["id"]][".gitignore"] = remaining.pop(".gitignore")
    if remaining:
        raise ValueError(f"No development task owns generated files: {', '.join(sorted(remaining))}")
    return task_files


def developer_node(state: ProjectState):
    project_id = state["project_id"]
    workspace = create_workspace(project_id)
    project_name = state["requirements"].get("project_name", "Generated Application")
    model = get_chat_model()
    tasks = _order_tasks(state.get("task_plan", []))
    task_files: dict[str, dict[str, str]] = {}
    task_results = []
    warning = None
    fallback_reason = None
    template_used = model is None

    if model is None:
        files, template_name, warning = generate_project_files(
            state["user_request"], project_name, model=None
        )
        generation_mode = template_name
        task_files = _assign_template_files(tasks, files)
    else:
        generation_mode = "llm_tasks"
        for task in tasks:
            if task["status"] == "blocked":
                task["status"] = "ready"
            task["status"] = "in_progress"
            try:
                generated = generate_task_files(
                    model,
                    task,
                    state["user_request"],
                    state.get("requirements", {}),
                    state.get("architecture", {}),
                    {path: content for files in task_files.values() for path, content in files.items()},
                )
            except Exception as exc:
                fallback_reason = (
                    f"Developer task {task['id']} failed: {type(exc).__name__}: {exc}"
                )
                task["status"] = "failed"
                failed_result = {
                    "task_id": task["id"],
                    "files": [],
                    "generation_mode": "llm_tasks",
                    "status": "failed_fallback",
                    "error": fallback_reason,
                }
                task_results.append(failed_result)
                if os.getenv("ALLOW_TEMPLATE_FALLBACK", "true").lower() != "true":
                    failed_result["status"] = "failed"
                    mode_fields = _generation_mode_fields(state, model, fallback_reason)
                    mode_fields["generation_mode"] = "llm"
                    return {
                        "task_plan": tasks,
                        "developer_results": [
                            {**result, "workspace": str(workspace)}
                            for result in task_results
                        ],
                        "current_stage": "failed",
                        **mode_fields,
                        **update(
                            state,
                            "developer",
                            "failed",
                            "Application generation failed",
                            fallback_reason + " Template fallback is disabled.",
                        ),
                    }

                template_used = True
                warning = fallback_reason
                files, template_name, _ = generate_project_files(
                    state["user_request"], project_name, model=None
                )
                generation_mode = template_name
                task_files = _assign_template_files(tasks, files)
                break
            task_files[task["id"]] = generated
            task["status"] = "complete"
            task_results.append({
                "task_id": task["id"],
                "files": list(generated),
                "generation_mode": generation_mode,
                "status": "complete",
            })

    if "README.md" not in {path for files in task_files.values() for path in files}:
        last_task_id = tasks[-1]["id"]
        task_files[last_task_id]["README.md"] = _readme(project_name, state["user_request"])
    all_files = {path: content for files in task_files.values() for path, content in files.items()}
    all_files = validate_generated_files(all_files)

    written_files = []
    for task in tasks:
        task["status"] = "in_progress"
        written = [
            write_project_file(project_id, path, content)
            for path, content in task_files[task["id"]].items()
        ]
        written_files.extend(written)
        task["status"] = "complete"
        if template_used:
            task_results.append({
                "task_id": task["id"],
                "files": written,
                "generation_mode": generation_mode,
                **({"warning": warning} if warning else {}),
                "status": "complete",
            })
    detail = f"Completed {len(task_results)} planned development tasks and generated {len(written_files)} files using {generation_mode}."
    if warning:
        detail = f"{detail} {warning}"
    return {
        "task_plan": tasks,
        "developer_results": [
            {**result, "workspace": str(workspace)}
            for result in task_results
        ],
        "current_stage": "testing",
        **_generation_mode_fields(state, model, fallback_reason),
        **update(state, "developer", "complete", "Application generated", detail),
    }


def route_developer(state: ProjectState):
    failed = any(
        result.get("status") == "failed"
        for result in state.get("developer_results", [])
    )
    return "quality_gate" if failed else "tester"


def tester_node(state: ProjectState):
    workspace = create_workspace(state["project_id"])
    test_results = run_tests(workspace)
    passed = test_results["passed"]
    return {
        "test_results": test_results,
        "current_stage": "debugging" if not passed else "review",
        **update(state, "tester", "complete" if passed else "failed",
               "Tests executed", test_results["output"][:500]),
    }


def debugger_node(state: ProjectState):
    count = state.get("retry_count", 0) + 1
    applied_count = sum(
        result.get("status") == "patched"
        for result in state.get("debug_results", [])
    )
    test_output = state.get("test_results", {}).get("output", "No test output was recorded.")
    review_issues = state.get("review_results", {}).get("issues", [])
    review_failed = state.get("test_results", {}).get("passed", False)
    if review_failed and review_issues:
        test_output = f"Independent review findings:\n{review_issues}"
    model = get_chat_model()
    if model is None:
        return {
            "retry_count": count,
            "debug_attempts_applied": applied_count,
            "debug_results": [{
                "attempt": count,
                "status": "skipped_no_model",
                "files_changed": [],
                "explanation": "No LLM is configured; no files were patched and tests will not be rerun.",
            }],
            "current_stage": "quality_gate",
            **update(
                state,
                "debugger",
                "skipped",
                "Debugging skipped",
                "No LLM is configured. No code was changed; the project will fail the quality gate.",
            ),
        }

    project_id = state["project_id"]
    generated = state.get("developer_results", [])
    generated_paths = {
        path for result in generated for path in result.get("files", [])
    }
    if review_failed:
        implicated = {issue.get("file") for issue in review_issues}
        allowed_paths = generated_paths & implicated
    else:
        allowed_paths = {
            path for path in generated_paths
            if path.startswith("backend/")
            and path.endswith(".py")
            and not PurePosixPath(path).name.startswith("test_")
        }
    existing_files = {}
    for path in generated_paths:
        try:
            existing_files[path] = read_project_file(project_id, path)
        except FileNotFoundError:
            continue

    prompt = (
        "Diagnose this generated project's test or review findings and make the smallest targeted fixes. "
        "Only modify relevant implementation paths listed below; tests, documentation and dependencies "
        "are read-only. Return at most "
        "five patches. Each patch must contain path, complete file content, and a concise explanation. "
        "Do not change tests merely to hide a defect. If the failure cannot be fixed from the supplied "
        "files, return an empty patches list.\n\n"
        f"Pytest output:\n{test_output}\n\n"
        f"Generated files:\n{existing_files}"
    )
    try:
        response = model.with_structured_output(DebuggerResponse).invoke(prompt)
        if isinstance(response, dict):
            response = DebuggerResponse.model_validate(response)
        if not isinstance(response, DebuggerResponse):
            raise TypeError("Structured debugger response has an unexpected type")
        patches = response.patches
        if len(patches) > 5:
            raise ValueError("Debugger returned more than five file patches")
        changes = {}
        explanations = []
        for patch in patches:
            if patch.path not in allowed_paths:
                raise ValueError(f"Debugger attempted to patch an unapproved project file: {patch.path}")
            if patch.path not in existing_files:
                raise ValueError(f"Debugger attempted to patch a missing project file: {patch.path}")
            changes[patch.path] = patch.content
            explanations.append({"path": patch.path, "explanation": patch.explanation})
        validate_generated_files({**existing_files, **changes})
        written = [
            write_project_file(project_id, path, content)
            for path, content in changes.items()
        ]
        result = {
            "attempt": count,
            "status": "patched" if written else "no_patch",
            "files_changed": written,
            "explanations": explanations,
        }
        detail = (
            f"Applied {len(written)} targeted file patch(es)."
            if written
            else "The debugger found no safe targeted patch; no files were changed."
        )
        current_stage = "testing" if count < max_debug_retries() else "quality_gate"
    except Exception as exc:
        result = {
            "attempt": count,
            "status": "failed",
            "files_changed": [],
            "explanation": f"Debugger could not safely apply a patch: {type(exc).__name__}: {exc}",
        }
        detail = result["explanation"]
        current_stage = "testing" if count < max_debug_retries() else "quality_gate"
        return {
            "retry_count": count,
            "debug_attempts_applied": applied_count,
            "debug_results": [result],
            "errors": [detail],
            "current_stage": current_stage,
            **update(state, "debugger", "failed", "Debug patch failed", detail),
        }
    return {
        "retry_count": count,
        "debug_attempts_applied": applied_count + (result["status"] == "patched"),
        "debug_results": [result],
        "current_stage": current_stage,
        **update(state, "debugger", "complete" if written else "failed", "Debugging attempt finished", detail),
    }


def _review_path(raw_path: str, workspace: Path) -> str | None:
    path = Path(raw_path)
    if not path.is_absolute():
        path = workspace / path
    try:
        relative = path.resolve().relative_to(workspace.resolve()).as_posix()
    except ValueError:
        return None
    return relative if relative.startswith("backend/") else None


def _compileall_paths(output: str, workspace: Path) -> list[str]:
    import re

    candidates = re.findall(r"(?:Error compiling|File) ['\"]([^'\"]+\.py)", output)
    return list(dict.fromkeys(
        path for candidate in candidates
        if (path := _review_path(candidate, workspace)) is not None
    ))


def _ruff_issues(output: str, workspace: Path) -> list[dict[str, str]]:
    try:
        findings = json.loads(output)
    except (TypeError, json.JSONDecodeError):
        return []
    issues = []
    for finding in findings if isinstance(findings, list) else []:
        file_path = _review_path(str(finding.get("filename", "")), workspace)
        if not file_path:
            continue
        code = str(finding.get("code") or "")
        severity = "medium" if code.startswith("F") else "low"
        location = finding.get("location") or {}
        issues.append({
            "file": file_path,
            "severity": severity,
            "issue": f"{code} at line {location.get('row', '?')}: {finding.get('message', 'Ruff finding')}",
        })
    return issues


def _bandit_issues(output: str, workspace: Path) -> list[dict[str, str]]:
    try:
        findings = json.loads(output).get("results", [])
    except (AttributeError, TypeError, json.JSONDecodeError):
        return []
    issues = []
    for finding in findings:
        file_path = _review_path(str(finding.get("filename", "")), workspace)
        if not file_path:
            continue
        bandit_severity = str(finding.get("issue_severity", "LOW")).upper()
        severity = {
            "HIGH": "high",
            "MEDIUM": "medium",
            "LOW": "low",
        }.get(bandit_severity, "low")
        issues.append({
            "file": file_path,
            "severity": severity,
            "issue": f"{finding.get('test_id', 'Bandit')}: {finding.get('issue_text', 'Bandit finding')}",
        })
    return issues


def reviewer_node(state: ProjectState):
    import shutil
    import subprocess
    import sys

    project_id = state["project_id"]
    workspace = create_workspace(project_id)
    generated = state.get("developer_results", [])
    paths = sorted({path for result in generated for path in result.get("files", [])})
    source_files = {}
    issues: list[dict[str, str]] = []
    for path in paths:
        try:
            content = read_project_file(project_id, path)
        except FileNotFoundError:
            issues.append({"file": path, "severity": "high", "issue": "Generated file is missing."})
            continue
        if len(content.encode("utf-8")) > 100_000:
            issues.append({"file": path, "severity": "high", "issue": "File exceeds the review size limit."})
            continue
        source_files[path] = content

    backend = workspace / "backend"
    compile_result = subprocess.run(
        [sys.executable, "-m", "compileall", "-q", str(backend)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if compile_result.returncode:
        output = compile_result.stdout + compile_result.stderr
        files = _compileall_paths(output, workspace) or ["backend"]
        issues.extend({
            "file": file_path,
            "severity": "high",
            "issue": output[-2000:],
        } for file_path in files)

    static_output = []
    ruff = shutil.which("ruff")
    if ruff:
        result = subprocess.run(
            [ruff, "check", "--output-format", "json", str(backend)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        static_output.append(result.stdout + result.stderr)
        if result.returncode:
            ruff_issues = _ruff_issues(result.stdout, workspace)
            issues.extend(ruff_issues or [{
                "file": "backend",
                "severity": "low",
                "issue": static_output[-1][-2000:],
            }])
    bandit = shutil.which("bandit")
    if bandit:
        result = subprocess.run(
            [bandit, "-r", str(backend), "-x", "**/test_*.py", "-f", "json"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        static_output.append(result.stdout + result.stderr)
        if result.returncode:
            bandit_issues = _bandit_issues(result.stdout, workspace)
            issues.extend(bandit_issues or [{
                "file": "backend",
                "severity": "low",
                "issue": static_output[-1][-2000:],
            }])

    model = get_chat_model()
    errors = []
    if model:
        try:
            response = _structured_result(
                model,
                ReviewResponse,
                "Independently review these generated application files for correctness, security, "
                "and maintainability. Return only concrete issues with the exact relative file path, "
                "severity, and a concise explanation. Do not invent issues.\n"
                f"Files: {source_files}\n"
                f"Static check output: {static_output}",
            )
            issues.extend(issue.model_dump() for issue in response.issues)
        except Exception as exc:
            errors.append(f"LLM code review failed: {type(exc).__name__}: {exc}")

    high_severity = any(issue["severity"] in {"critical", "high"} for issue in issues)
    static_passed = compile_result.returncode == 0
    approved = static_passed and not high_severity and not errors
    review = {
        "approved": approved,
        "issues": issues,
        "static_checks": {
            "compileall": compile_result.returncode == 0,
            "ruff": ruff is not None,
            "bandit": bandit is not None,
        },
        "summary": "Static checks and review passed." if approved else "Review found unresolved issues.",
    }
    return {
        "review_results": review,
        "current_stage": "documentation" if approved else "debugging",
        **({"errors": errors} if errors else {}),
        **update(
            state,
            "reviewer",
            "complete" if approved else "failed",
            "Code review completed",
            review["summary"],
        ),
    }


def documentation_node(state: ProjectState):
    project_id = state["project_id"]
    requirements = state.get("requirements", {})
    architecture = state.get("architecture", {})
    readme = _readme(
        requirements.get("project_name", "Generated Application"),
        state.get("user_request", ""),
    )
    endpoints = architecture.get("api_endpoints", [])
    readme += "\n## Architecture\n\n"
    readme += f"- Frontend: {architecture.get('frontend', 'React + Vite')}\n"
    readme += f"- Backend: {architecture.get('backend', 'FastAPI')}\n"
    readme += f"- Database: {architecture.get('database', 'SQLite')}\n"
    readme += f"- Authentication: {architecture.get('auth', architecture.get('authentication', 'Not specified'))}\n"
    readme += "\n## API endpoints\n\n"
    readme += "\n".join(f"- `{endpoint}`" for endpoint in endpoints) or "- See the generated backend API."
    readme += "\n"
    readme_path = write_project_file(project_id, "README.md", readme)
    return {
        "documentation": {"readme": readme_path, "status": "complete"},
        "current_stage": "quality_gate",
        **update(state, "documentation", "complete", "Documentation generated", f"Updated {readme_path} with setup, run, test, and API instructions."),
    }


def quality_gate_node(state: ProjectState):
    tests_passed = state.get("test_results", {}).get("passed", False)
    review_approved = state.get("review_results", {}).get("approved", False)
    required_paths = {
        "README.md",
        "backend/main.py",
        "backend/test_main.py",
        "frontend/package.json",
        "frontend/index.html",
        "frontend/src/main.jsx",
        "frontend/src/App.jsx",
    }
    project_id = state.get("project_id", "")
    missing = []
    for path in required_paths:
        try:
            read_project_file(project_id, path)
        except (FileNotFoundError, PermissionError):
            missing.append(path)
    files_present = not missing
    reasons = []
    approval_status = state.get("approval_status")
    if approval_status == "rejected":
        reasons.append(f"Implementation plan was rejected: {state.get('approval_feedback', 'No feedback provided')}")
    elif approval_status != "approved":
        reasons.append("Human approval is missing.")
    if not tests_passed:
        reasons.append("Generated tests did not pass.")
    if not review_approved:
        reasons.append("Code review was not approved.")
    if missing:
        reasons.append(f"Required files are missing: {', '.join(sorted(missing))}.")
    generation_errors = state.get("errors", [])
    if generation_errors:
        reasons.append(f"Generation reported errors: {'; '.join(generation_errors)}")
    gate = {
        "approved": tests_passed and review_approved and files_present and approval_status == "approved",
        "tests": tests_passed,
        "review": review_approved,
        "files_present": files_present,
        "reasons": reasons,
    }
    return {
        "quality_gate": gate,
        "approval_status": "rejected" if approval_status == "rejected" else ("approved" if gate["approved"] else "blocked"),
        "current_stage": "complete" if gate["approved"] else "failed",
        **update(
            state,
            "quality_gate",
            "complete" if gate["approved"] else "failed",
            "Final quality gate",
            "Generated files, tests and review checks passed."
            if gate["approved"]
            else " ".join(reasons),
        ),
    }


def route_tests(state: ProjectState):
    if state["test_results"].get("passed"):
        return "reviewer"
    return "debugger"


def route_review(state: ProjectState):
    if state.get("review_results", {}).get("approved"):
        return "documentation"
    if state.get("retry_count", 0) < max_debug_retries():
        return "debugger"
    return "quality_gate"


def route_debug(state: ProjectState):
    debug_results = state.get("debug_results", [])
    if (
        state.get("retry_count", 0) < max_debug_retries()
        and debug_results
        and debug_results[-1].get("status") == "patched"
    ):
        return "tester"
    return "quality_gate"


def build_graph(checkpointer=None):
    graph = StateGraph(ProjectState)
    graph.add_node("requirements", requirements_node)
    graph.add_node("architect", architect_node)
    graph.add_node("planner", planner_node)
    graph.add_node("approval", approval_node)
    graph.add_node("developer", developer_node)
    graph.add_node("tester", tester_node)
    graph.add_node("debugger", debugger_node)
    graph.add_node("reviewer", reviewer_node)
    graph.add_node("documentation", documentation_node)
    graph.add_node("quality_gate", quality_gate_node)

    graph.set_entry_point("requirements")
    graph.add_edge("requirements", "architect")
    graph.add_edge("architect", "planner")
    graph.add_edge("planner", "approval")
    graph.add_conditional_edges(
        "approval",
        route_approval,
        {"developer": "developer", "quality_gate": "quality_gate"},
    )
    graph.add_conditional_edges(
        "developer",
        route_developer,
        {"tester": "tester", "quality_gate": "quality_gate"},
    )
    graph.add_conditional_edges("tester", route_tests, {"reviewer": "reviewer", "debugger": "debugger"})
    graph.add_conditional_edges("debugger", route_debug, {"tester": "tester", "quality_gate": "quality_gate"})
    graph.add_conditional_edges(
        "reviewer",
        route_review,
        {"documentation": "documentation", "debugger": "debugger", "quality_gate": "quality_gate"},
    )
    graph.add_edge("documentation", "quality_gate")
    graph.add_edge("quality_gate", END)
    return graph.compile(checkpointer=checkpointer)
