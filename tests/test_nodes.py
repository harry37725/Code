from app.generator import generate_project_files
from app.graph import (
    ArchitectureSpec,
    DevelopmentTask,
    RequirementsSpec,
    ReviewIssue,
    ReviewResponse,
    TaskPlanSpec,
    approval_node,
    architect_node,
    debugger_node,
    developer_node,
    documentation_node,
    planner_node,
    quality_gate_node,
    requirements_node,
    reviewer_node,
    route_approval,
    route_debug,
    route_review,
    route_tests,
    tester_node as run_tester_node,
)


class FakeStructuredModel:
    def __init__(self, response):
        self.response = response

    def with_structured_output(self, _schema):
        model = self

        class BoundModel:
            def invoke(self, _prompt):
                return model.response

        return BoundModel()


def base_state(project_id="node-test"):
    return {
        "project_id": project_id,
        "user_request": "Build a task list application",
        "requirements": {"project_name": "Task List"},
        "architecture": {"frontend": "React", "backend": "FastAPI"},
        "developer_results": [],
        "debug_results": [],
        "updates": [],
        "errors": [],
        "retry_count": 0,
    }


def seed_project(monkeypatch, tmp_path, project_id="node-test"):
    from app import workspace

    monkeypatch.setattr(workspace, "WORKSPACE_ROOT", tmp_path)
    files, _, _ = generate_project_files(
        "Build a task list application",
        "Task List",
        model=None,
    )
    for path, content in files.items():
        workspace.write_project_file(project_id, path, content)
    return list(files)


def test_requirements_node_uses_structured_output(monkeypatch):
    import app.graph as graph

    expected = RequirementsSpec(
        project_name="Task List",
        functional_requirements=["Create tasks"],
        non_functional_requirements=["Responsive UI"],
        acceptance_criteria=["Tasks can be created"],
        clarifications=[],
    )
    monkeypatch.setattr(graph, "get_chat_model", lambda: FakeStructuredModel(expected))

    result = graph.requirements_node(base_state())

    assert result["requirements"]["functional_requirements"] == ["Create tasks"]


def test_architect_node_uses_structured_output(monkeypatch):
    import app.graph as graph

    expected = ArchitectureSpec(
        frontend="React",
        backend="FastAPI",
        database="SQLite",
        auth="None",
        api_endpoints=["GET /api/tasks"],
        data_models=["Task"],
    )
    monkeypatch.setattr(graph, "get_chat_model", lambda: FakeStructuredModel(expected))

    result = graph.architect_node(base_state())

    assert result["architecture"]["api_endpoints"] == ["GET /api/tasks"]
    assert result["architecture"]["authentication"] == "None"


def test_planner_node_creates_ordered_dependency_statuses(monkeypatch):
    import app.graph as graph

    expected = TaskPlanSpec(tasks=[
        DevelopmentTask(id="A", title="Backend", description="API", files=["backend/**"]),
        DevelopmentTask(id="B", title="UI", description="Frontend", files=["frontend/**"], dependencies=["A"]),
    ])
    monkeypatch.setattr(graph, "get_chat_model", lambda: FakeStructuredModel(expected))

    result = graph.planner_node(base_state())

    assert [task["id"] for task in result["task_plan"]] == ["A", "B"]
    assert [task["status"] for task in result["task_plan"]] == ["ready", "blocked"]


def test_developer_runs_local_template_tasks_and_records_results(monkeypatch, tmp_path):
    import app.graph as graph
    from app import workspace

    monkeypatch.setattr(workspace, "WORKSPACE_ROOT", tmp_path)
    monkeypatch.setattr(graph, "get_chat_model", lambda: None)
    state = base_state()
    state["task_plan"] = graph.planner_node(state)["task_plan"]

    result = graph.developer_node(state)

    assert len(result["developer_results"]) == len(state["task_plan"])
    assert all(item["status"] == "complete" for item in result["developer_results"])
    assert all(task["status"] == "complete" for task in result["task_plan"])


def test_tester_node_uses_sandbox_runner(monkeypatch, tmp_path):
    import app.graph as graph

    monkeypatch.setattr(graph, "create_workspace", lambda _project_id: tmp_path)
    monkeypatch.setattr(graph, "run_tests", lambda _workspace: {
        "passed": True, "exit_code": 0, "output": "all good", "runner": "docker",
    })

    result = run_tester_node(base_state())

    assert result["test_results"]["passed"] is True
    assert result["current_stage"] == "review"


def test_debugger_records_no_model_skip_without_claiming_a_fix(monkeypatch):
    import app.graph as graph

    monkeypatch.setattr(graph, "get_chat_model", lambda: None)

    result = graph.debugger_node({
        **base_state(),
        "test_results": {"passed": False, "output": "AssertionError"},
    })

    assert result["debug_results"][0]["status"] == "skipped_no_model"
    assert result["debug_results"][0]["files_changed"] == []
    assert "no code was changed" in result["updates"][0]["detail"].lower()


def test_reviewer_reports_structured_high_severity_issue(monkeypatch, tmp_path):
    import app.graph as graph
    from app import workspace

    paths = seed_project(monkeypatch, tmp_path)
    issue = ReviewResponse(issues=[
        ReviewIssue(file="backend/main.py", severity="high", issue="Missing authorization"),
    ])
    monkeypatch.setattr(graph, "get_chat_model", lambda: FakeStructuredModel(issue))

    result = graph.reviewer_node({
        **base_state(),
        "developer_results": [{"files": paths}],
    })

    assert result["review_results"]["approved"] is False
    assert result["review_results"]["issues"][0]["severity"] == "high"


def test_documentation_node_writes_project_readme(monkeypatch, tmp_path):
    import app.graph as graph
    from app import workspace

    monkeypatch.setattr(workspace, "WORKSPACE_ROOT", tmp_path)
    result = graph.documentation_node({
        **base_state(),
        "architecture": {
            "frontend": "React",
            "backend": "FastAPI",
            "database": "SQLite",
            "auth": "None",
            "api_endpoints": ["GET /api/tasks"],
        },
    })

    readme = (tmp_path / "node-test/README.md").read_text()
    assert result["documentation"]["readme"] == "README.md"
    assert "GET /api/tasks" in readme
    assert "Run locally" in readme


def test_quality_gate_reports_each_missing_check(monkeypatch, tmp_path):
    from app import workspace
    import app.graph as graph

    monkeypatch.setattr(workspace, "WORKSPACE_ROOT", tmp_path)
    result = graph.quality_gate_node({
        **base_state(),
        "test_results": {"passed": False},
        "review_results": {"approved": False},
        "approval_status": "pending",
    })

    assert result["quality_gate"]["approved"] is False
    assert any("tests" in reason.lower() for reason in result["quality_gate"]["reasons"])
    assert any("review" in reason.lower() for reason in result["quality_gate"]["reasons"])
    assert any("missing" in reason.lower() for reason in result["quality_gate"]["reasons"])
    assert result["quality_gate"]["files_present"] is False


def test_approval_node_auto_approval_and_routing(monkeypatch):
    import app.graph as graph

    monkeypatch.setenv("AUTO_APPROVE", "true")
    result = graph.approval_node(base_state())
    approved_state = {**base_state(), **result}

    assert route_approval(approved_state) == "developer"
    assert route_tests({"test_results": {"passed": False}}) == "debugger"
    assert route_tests({"test_results": {"passed": True}}) == "reviewer"
    assert route_debug({"retry_count": 1, "debug_results": [{"status": "patched"}]}) == "tester"
    assert route_debug({"retry_count": 1, "debug_results": [{"status": "no_patch"}]}) == "quality_gate"
    assert route_debug({"retry_count": 3}) == "quality_gate"
    assert route_review({"review_results": {"approved": True}}) == "documentation"
    assert route_review({"review_results": {"approved": False}, "retry_count": 3}) == "quality_gate"
