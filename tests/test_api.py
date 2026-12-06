from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_config_reports_provider_without_exposing_api_key(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-real-secret")
    monkeypatch.setenv("OPENAI_MODEL", "test-model")

    response = client.get("/api/config")

    assert response.status_code == 200
    assert response.json() == {
        "provider": "OpenAI",
        "model": "test-model",
        "configured": True,
    }
    assert "not-a-real-secret" not in response.text


def test_create_project(monkeypatch, tmp_path):
    from app import workspace

    monkeypatch.setattr(workspace, "WORKSPACE_ROOT", tmp_path)
    monkeypatch.setattr("app.graph.get_chat_model", lambda: None)
    monkeypatch.setenv("AUTO_APPROVE", "true")
    monkeypatch.setattr(
        "app.graph.run_tests",
        lambda _workspace: {
            "passed": True,
            "exit_code": 0,
            "output": "Generated tests passed in test fixture.",
            "runner": "test-double",
        },
    )
    response = client.post("/api/projects", json={
        "prompt": "Build a shopping app with a product catalog and checkout"
    })
    assert response.status_code == 202
    project_id = response.json()["project_id"]
    body = client.get(f"/api/projects/{project_id}").json()
    assert body["project_id"] == project_id
    assert body["developer_results"][0]["generation_mode"] == "shopping_template"
    generated_paths = {
        path for result in body["developer_results"] for path in result["files"]
    }
    assert len(generated_paths) >= 8
    assert body["test_results"]["passed"] is True
    assert body["quality_gate"]["approved"] is True
    project_dir = tmp_path / body["project_id"]
    assert (project_dir / "frontend/src/App.jsx").is_file()
    assert (project_dir / "backend/main.py").is_file()
    assert "/api/orders" in (project_dir / "backend/main.py").read_text()


def test_projects_and_activity_views_return_created_project(monkeypatch, tmp_path):
    from app import workspace

    monkeypatch.setattr(workspace, "WORKSPACE_ROOT", tmp_path)
    monkeypatch.setattr("app.graph.get_chat_model", lambda: None)
    monkeypatch.setattr(
        "app.graph.run_tests",
        lambda _workspace: {
            "passed": True,
            "exit_code": 0,
            "output": "Generated tests passed in test fixture.",
            "runner": "test-double",
        },
    )
    monkeypatch.setenv("AUTO_APPROVE", "true")
    response = client.post("/api/projects", json={
        "prompt": "Build a project tracker for a small team"
    })
    project_id = response.json()["project_id"]
    assert client.get(f"/api/projects/{project_id}").status_code == 200

    projects = client.get("/api/projects")
    activity = client.get("/api/activity")

    assert projects.status_code == 200
    assert any(item["project_id"] == project_id for item in projects.json())
    assert activity.status_code == 200
    assert activity.json()
    assert all("project_id" in item and "title" in item for item in activity.json())


def _create_pending_project(monkeypatch, tmp_path):
    from app import store, workspace

    monkeypatch.setenv("FORGE_DB_PATH", str(tmp_path / "forge.sqlite3"))
    monkeypatch.setenv("AUTO_APPROVE", "false")
    monkeypatch.setattr(workspace, "WORKSPACE_ROOT", tmp_path / "projects")
    monkeypatch.setattr("app.graph.get_chat_model", lambda: None)
    monkeypatch.setattr(
        "app.graph.run_tests",
        lambda _workspace: {
            "passed": True,
            "exit_code": 0,
            "output": "Generated tests passed in test fixture.",
            "runner": "test-double",
        },
    )
    store.initialize_store()
    response = client.post("/api/projects", json={"prompt": "Build an app with a few features"})
    assert response.status_code == 202
    project_id = response.json()["project_id"]
    assert client.get(f"/api/projects/{project_id}").json()["status"] == "awaiting_approval"
    return project_id


def test_approve_endpoint_resumes_paused_project(monkeypatch, tmp_path):
    project_id = _create_pending_project(monkeypatch, tmp_path)

    response = client.post(
        f"/api/projects/{project_id}/approve",
        json={"feedback": "Plan looks good."},
    )

    assert response.status_code == 202
    project = client.get(f"/api/projects/{project_id}").json()
    assert project["approval_status"] == "approved"
    assert project["current_stage"] == "complete"


def test_reject_endpoint_records_feedback_and_stops_generation(monkeypatch, tmp_path):
    project_id = _create_pending_project(monkeypatch, tmp_path)

    response = client.post(
        f"/api/projects/{project_id}/reject",
        json={"feedback": "Please remove authentication from scope."},
    )

    assert response.status_code == 202
    project = client.get(f"/api/projects/{project_id}").json()
    assert project["status"] == "rejected"
    assert project["approval_feedback"] == "Please remove authentication from scope."


def test_events_endpoint_honors_last_event_id(monkeypatch, tmp_path):
    from app import store

    monkeypatch.setenv("FORGE_DB_PATH", str(tmp_path / "events.sqlite3"))
    store.initialize_store()
    store.create_project("sse-test", "Build an app with a few features", {"updates": []})
    first = store.add_event("sse-test", {"agent": "planner", "title": "Plan", "timestamp": "2026-01-01"})
    store.add_event("sse-test", {"agent": "developer", "title": "Code", "timestamp": "2026-01-02"})
    store.set_status("sse-test", "completed")

    response = client.get(
        "/api/projects/sse-test/events",
        headers={"Last-Event-ID": str(first)},
    )

    assert response.status_code == 200
    assert "Code" in response.text
    assert "Plan" not in response.text


def test_startup_marks_running_projects_failed_but_preserves_approval_waits(
    monkeypatch, tmp_path
):
    from app import store

    monkeypatch.setenv("FORGE_DB_PATH", str(tmp_path / "restart.sqlite3"))
    store.initialize_store()
    store.create_project("interrupted", "Build an app", {"errors": []})
    store.create_project("paused", "Build another app", {"errors": []})
    store.set_status("paused", "awaiting_approval")

    assert store.fail_interrupted_projects() == ["interrupted"]
    interrupted = store.get_project("interrupted")
    paused = store.get_project("paused")

    assert interrupted["status"] == "failed"
    assert interrupted["state"]["current_stage"] == "failed"
    assert "Interrupted by server restart" in interrupted["state"]["errors"]
    assert paused["status"] == "awaiting_approval"


def test_project_is_marked_failed_when_saving_run_state_raises(monkeypatch, tmp_path):
    import sqlite3
    from app import store
    from app import main

    monkeypatch.setenv("FORGE_DB_PATH", str(tmp_path / "write-failure.sqlite3"))
    store.initialize_store()
    store.create_project("write-failure", "Build an app", {"errors": []})

    class BrokenGraph:
        def stream(self, *_args, **_kwargs):
            yield {"requirements": {"project_name": "Example"}}

    def fail_save(*_args, **_kwargs):
        raise sqlite3.OperationalError("state write failed")

    monkeypatch.setattr(main, "graph", BrokenGraph())
    monkeypatch.setattr(store, "save_project", fail_save)

    main._run_project("write-failure", {})

    assert store.get_project("write-failure")["status"] == "failed"
