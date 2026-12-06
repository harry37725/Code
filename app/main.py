import atexit
import asyncio
import json
import logging
import os
import sqlite3
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from app.graph import build_graph
from app.llm import llm_configured
from app.models import ApprovalRequest, CreateProjectRequest
from app import store
from app.workspace import make_archive


store.initialize_store()
logger = logging.getLogger(__name__)
store.fail_interrupted_projects()
_llm_config = llm_configured()
if not _llm_config["configured"]:
    logger.warning(
        "No API key configured for %s (%s); Forge will use local template mode.",
        _llm_config["provider"],
        _llm_config["model"],
    )
_checkpointer_context = SqliteSaver.from_conn_string(str(store.database_path()))
checkpointer = _checkpointer_context.__enter__()
checkpointer.setup()
atexit.register(_checkpointer_context.__exit__, None, None, None)
graph = build_graph(checkpointer=checkpointer)


def _origins() -> list[str]:
    configured = os.getenv("CORS_ORIGINS")
    if configured is None:
        return ["http://127.0.0.1:5173", "http://localhost:5173"]
    return [origin.strip() for origin in configured.split(",") if origin.strip()]


app = FastAPI(title="Autonomous AI Engineering Team", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins(),
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Last-Event-ID"],
)


def _merge_update(state: dict[str, Any], delta: dict[str, Any]) -> dict[str, Any]:
    for key, value in delta.items():
        if key in {"updates", "developer_results", "debug_results", "errors"}:
            state.setdefault(key, []).extend(value)
        else:
            state[key] = value
    return state


def _record_node_update(
    project_id: str,
    state: dict[str, Any],
    node_name: str,
    delta: dict[str, Any],
) -> dict[str, Any]:
    _merge_update(state, delta)
    store.save_project(project_id, state, "running")
    for update in delta.get("updates", []):
        store.add_event(project_id, update)
    return state


def _run_project(project_id: str, initial: dict[str, Any] | Command) -> None:
    config = {"configurable": {"thread_id": project_id}}
    record = store.get_project(project_id)
    if record is None:
        return
    state = record["state"]
    try:
        for chunk in graph.stream(initial, config=config, stream_mode="updates"):
            if "__interrupt__" in chunk:
                state["current_stage"] = "awaiting_approval"
                state["approval_status"] = "pending"
                store.save_project(project_id, state, "awaiting_approval")
                store.add_event(project_id, {
                    "agent": "approval",
                    "status": "awaiting_approval",
                    "title": "Plan ready for approval",
                    "detail": "Review the requirements, architecture, and task plan before development.",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                })
                return
            for node_name, delta in chunk.items():
                if isinstance(delta, dict):
                    state = _record_node_update(project_id, state, node_name, delta)
        gate = state.get("quality_gate", {})
        if state.get("approval_status") == "rejected":
            final_status = "rejected"
        else:
            final_status = "completed" if gate.get("approved") else "failed"
        store.save_project(project_id, state, final_status)
    except Exception as exc:
        state["current_stage"] = "failed"
        state.setdefault("errors", []).append(f"{type(exc).__name__}: {exc}")
        try:
            store.set_status(project_id, "failed")
        except sqlite3.Error:
            logger.exception("Failed to persist failure status for project %s", project_id)
        try:
            store.save_project(project_id, state, "failed")
        except (sqlite3.Error, TypeError, ValueError, OSError):
            logger.exception("Failed to persist failure details for project %s", project_id)
        try:
            store.add_event(project_id, {
                "agent": "supervisor",
                "status": "failed",
                "title": "Project run failed",
                "detail": f"{type(exc).__name__}: {exc}",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })
        except sqlite3.Error:
            logger.exception("Failed to record failure event for project %s", project_id)


def _project_response(record: dict[str, Any]) -> dict[str, Any]:
    return {
        **record["state"],
        "project_id": record["id"],
        "user_request": record["request"],
        "status": record["status"],
        "created_at": record["created_at"],
    }


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/config")
def get_config():
    return llm_configured()


@app.get("/api/projects")
def list_projects():
    return [
        {
            "project_id": record["id"],
            "user_request": record["request"],
            "requirements": record["state"].get("requirements", {}),
            "current_stage": record["state"].get("current_stage", "unknown"),
            "approval_status": record["state"].get("approval_status", "pending"),
            "status": record["status"],
            "quality_gate": record["state"].get("quality_gate", {}),
            "test_results": record["state"].get("test_results", {}),
            "debug_attempts_applied": record["state"].get("debug_attempts_applied", 0),
            "generation_mode": record["state"].get("generation_mode"),
            "llm_status": record["state"].get("llm_status"),
            "errors": record["state"].get("errors", []),
        }
        for record in store.list_projects()
    ]


@app.get("/api/activity")
def list_activity():
    return store.list_all_events()


@app.post("/api/projects", status_code=202)
def create_project(payload: CreateProjectRequest, background_tasks: BackgroundTasks):
    project_id = str(uuid4())[:8]
    initial = {
        "project_id": project_id,
        "user_request": payload.prompt,
        "developer_results": [],
        "debug_results": [],
        "updates": [],
        "errors": [],
        "retry_count": 0,
        "debug_attempts_applied": 0,
        "generation_mode": "unknown",
        "llm_status": "unknown",
        "approval_status": "pending",
        "current_stage": "requirements",
    }
    store.create_project(project_id, payload.prompt, initial)
    background_tasks.add_task(_run_project, project_id, initial)
    return {"project_id": project_id, "status": "running"}


@app.get("/api/projects/{project_id}")
def get_project(project_id: str):
    record = store.get_project(project_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return _project_response(record)


@app.get("/api/projects/{project_id}/events")
async def project_events(
    project_id: str,
    request: Request,
    after: int = Query(default=0, ge=0),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
):
    if store.get_project(project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    try:
        cursor = max(after, int(last_event_id or 0))
    except ValueError:
        cursor = after

    async def stream_events():
        nonlocal cursor
        while True:
            if await request.is_disconnected():
                break
            records = store.list_events(project_id, cursor)
            for event in records:
                cursor = event["id"]
                yield f"id: {cursor}\ndata: {json.dumps(event)}\n\n"
            record = store.get_project(project_id)
            if record is None or record["status"] in {"completed", "failed", "rejected"}:
                yield f"event: done\ndata: {json.dumps({'status': record['status'] if record else 'missing'})}\n\n"
                break
            await asyncio.sleep(0.5)

    return StreamingResponse(
        stream_events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/projects/{project_id}/approve", status_code=202)
def approve_project(
    project_id: str,
    payload: ApprovalRequest,
    background_tasks: BackgroundTasks,
):
    record = store.get_project(project_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if record["status"] != "awaiting_approval":
        raise HTTPException(status_code=409, detail="Project is not awaiting approval")
    store.set_status(project_id, "running")
    background_tasks.add_task(
        _run_project,
        project_id,
        Command(resume={"approved": True, "feedback": payload.feedback}),
    )
    return {"project_id": project_id, "status": "running"}


@app.post("/api/projects/{project_id}/reject", status_code=202)
def reject_project(
    project_id: str,
    payload: ApprovalRequest,
    background_tasks: BackgroundTasks,
):
    record = store.get_project(project_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if record["status"] != "awaiting_approval":
        raise HTTPException(status_code=409, detail="Project is not awaiting approval")
    store.set_status(project_id, "running")
    background_tasks.add_task(
        _run_project,
        project_id,
        Command(resume={"approved": False, "feedback": payload.feedback}),
    )
    return {"project_id": project_id, "status": "running"}


@app.get("/api/projects/{project_id}/archive")
def download_archive(project_id: str):
    if store.get_project(project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    archive = make_archive(project_id)
    return FileResponse(
        archive,
        media_type="application/zip",
        filename=archive.name,
    )
