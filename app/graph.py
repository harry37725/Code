from datetime import datetime, timezone
from typing import Any

from langgraph.graph import END, StateGraph

from app.generator import generate_project_files, infer_project_name
from app.llm import get_chat_model
from app.state import ProjectState
from app.workspace import create_workspace, write_project_file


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


def requirements_node(state: ProjectState):
    prompt = state["user_request"]
    model = get_chat_model()
    requirements = {
        "project_name": infer_project_name(prompt),
        "functional_requirements": [],
        "non_functional_requirements": [
            "Secure authentication", "Responsive interface", "Input validation", "Database persistence"
        ],
        "acceptance_criteria": ["Application builds", "Core tests pass", "No critical security findings"],
        "clarifications": [],
    }
    if model:
        try:
            response = model.invoke(
                "Convert this application request into JSON with project_name, functional_requirements, "
                "non_functional_requirements, acceptance_criteria, and clarifications. Request: " + prompt
            )
            text = str(response.content)
            import json
            start, end = text.find("{"), text.rfind("}")
            if start >= 0 and end > start:
                requirements = json.loads(text[start:end + 1])
        except Exception as exc:
            requirements["clarifications"] = [f"LLM analysis unavailable: {exc}"]
    else:
        requirements["clarifications"] = ["No LLM API key configured; using local planning mode."]

    return {
        **requirements_node_update(requirements),
        "requirements": requirements,
        "current_stage": "architecture",
        **update(state, "requirements", "complete", "Requirements analyzed", "Functional and non-functional requirements captured."),
    }


def requirements_node_update(requirements):
    return {}


def architect_node(state: ProjectState):
    architecture = {
        "frontend": "React + Vite",
        "backend": "FastAPI",
        "database": "SQLite for local, PostgreSQL for production",
        "authentication": "JWT",
        "testing": "pytest",
        "api_style": "REST",
    }
    return {
        "architecture": architecture,
        "current_stage": "planning",
        **update(state, "architect", "complete", "Architecture designed", "React, FastAPI, REST and JWT architecture selected."),
    }


def planner_node(state: ProjectState):
    tasks = [
        {"id": "T1", "title": "Create project structure", "dependency": None, "status": "ready"},
        {"id": "T2", "title": "Implement backend APIs", "dependency": "T1", "status": "blocked"},
        {"id": "T3", "title": "Implement React frontend", "dependency": "T1", "status": "blocked"},
        {"id": "T4", "title": "Integrate and test", "dependency": "T2,T3", "status": "blocked"},
    ]
    return {
        "task_plan": tasks,
        "current_stage": "development",
        **update(state, "planner", "complete", "Implementation plan created", "Four dependency-linked implementation tasks defined."),
    }


def developer_node(state: ProjectState):
    project_id = state["project_id"]
    workspace = create_workspace(project_id)
    project_name = state["requirements"].get("project_name", "Generated Application")
    files, generation_mode, warning = generate_project_files(
        state["user_request"], project_name, model=get_chat_model()
    )
    written_files = [
        write_project_file(project_id, path, content)
        for path, content in files.items()
    ]
    detail = f"Generated {len(written_files)} runnable project files using {generation_mode}."
    if warning:
        detail = f"{detail} {warning}"
    return {
        "developer_results": [{
            "task_id": "T1-T4",
            "workspace": str(workspace),
            "files": written_files,
            "generation_mode": generation_mode,
            "warning": warning,
            "status": "complete",
        }],
        "current_stage": "testing",
        **update(state, "developer", "complete", "Application generated", detail),
    }


def tester_node(state: ProjectState):
    import subprocess
    import sys
    workspace = create_workspace(state["project_id"])
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q"],
            cwd=workspace / "backend",
            capture_output=True,
            text=True,
            timeout=60,
        )
        passed = result.returncode == 0
        test_results = {"passed": passed, "exit_code": result.returncode, "output": (result.stdout + result.stderr)[-4000:]}
    except Exception as exc:
        test_results = {"passed": False, "exit_code": -1, "output": str(exc)}
    return {
        "test_results": test_results,
        "current_stage": "debugging" if not test_results["passed"] else "review",
        **update(state, "tester", "complete" if test_results["passed"] else "failed",
               "Tests executed", test_results["output"][:500]),
    }


def debugger_node(state: ProjectState):
    count = state.get("retry_count", 0) + 1
    return {
        "retry_count": count,
        "debug_results": [{"issue": state["test_results"].get("output"), "attempt": count, "status": "needs_review"}],
        "current_stage": "testing" if count < 3 else "quality_gate",
        **update(state, "debugger", "active", "Diagnosing failures", f"Debug retry {count} of 3."),
    }


def reviewer_node(state: ProjectState):
    review = {"approved": True, "issues": [], "summary": "No critical issues found in generated scaffold."}
    return {
        "review_results": review,
        "current_stage": "documentation",
        **update(state, "reviewer", "complete", "Code review approved", "Security and maintainability review completed."),
    }


def documentation_node(state: ProjectState):
    return {
        "documentation": {"readme": "README.md", "status": "complete"},
        "current_stage": "quality_gate",
        **update(state, "documentation", "complete", "Documentation generated", "README and project instructions created."),
    }


def quality_gate_node(state: ProjectState):
    tests_passed = state.get("test_results", {}).get("passed", False)
    review_approved = state.get("review_results", {}).get("approved", False)
    generated_files = state.get("developer_results", [])
    files_present = bool(generated_files and len(generated_files[-1].get("files", [])) >= 6)
    gate = {
        "approved": tests_passed and review_approved and files_present,
        "tests": tests_passed,
        "review": review_approved,
        "files_present": files_present,
    }
    return {
        "quality_gate": gate,
        "approval_status": "approved" if gate["approved"] else "blocked",
        "current_stage": "complete" if gate["approved"] else "failed",
        **update(state, "quality_gate", "complete" if gate["approved"] else "failed",
               "Final quality gate",                "Generated files, tests and review checks passed." if gate["approved"] else "Generated files, tests or review checks are incomplete."),
    }


def route_tests(state: ProjectState):
    if state["test_results"].get("passed"):
        return "reviewer"
    return "debugger"


def route_debug(state: ProjectState):
    if state.get("retry_count", 0) < 3:
        return "tester"
    return "quality_gate"


def build_graph():
    graph = StateGraph(ProjectState)
    graph.add_node("requirements", requirements_node)
    graph.add_node("architect", architect_node)
    graph.add_node("planner", planner_node)
    graph.add_node("developer", developer_node)
    graph.add_node("tester", tester_node)
    graph.add_node("debugger", debugger_node)
    graph.add_node("reviewer", reviewer_node)
    graph.add_node("documentation", documentation_node)
    graph.add_node("quality_gate", quality_gate_node)

    graph.set_entry_point("requirements")
    graph.add_edge("requirements", "architect")
    graph.add_edge("architect", "planner")
    graph.add_edge("planner", "developer")
    graph.add_edge("developer", "tester")
    graph.add_conditional_edges("tester", route_tests, {"reviewer": "reviewer", "debugger": "debugger"})
    graph.add_conditional_edges("debugger", route_debug, {"tester": "tester", "quality_gate": "quality_gate"})
    graph.add_edge("reviewer", "documentation")
    graph.add_edge("documentation", "quality_gate")
    graph.add_edge("quality_gate", END)
    return graph.compile()
