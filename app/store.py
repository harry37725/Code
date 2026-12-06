import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_DB_PATH = Path(__file__).with_name("forge.sqlite3")


def database_path() -> Path:
    return Path(os.getenv("FORGE_DB_PATH", str(DEFAULT_DB_PATH))).expanduser().resolve()


def _connect() -> sqlite3.Connection:
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_store() -> None:
    with _connect() as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                request TEXT NOT NULL,
                state TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT NOT NULL REFERENCES projects(id),
                payload TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS events_project_id_id ON events(project_id, id)"
        )


def create_project(project_id: str, request: str, state: dict[str, Any]) -> dict[str, Any]:
    created_at = datetime.now(timezone.utc).isoformat()
    with _connect() as connection:
        connection.execute(
            "INSERT INTO projects(id, request, state, status, created_at) VALUES (?, ?, ?, ?, ?)",
            (project_id, request, json.dumps(state), "running", created_at),
        )
    return {
        "id": project_id,
        "request": request,
        "state": state,
        "status": "running",
        "created_at": created_at,
    }


def get_project(project_id: str) -> dict[str, Any] | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT id, request, state, status, created_at FROM projects WHERE id = ?",
            (project_id,),
        ).fetchone()
    if row is None:
        return None
    return {
        "id": row["id"],
        "request": row["request"],
        "state": json.loads(row["state"]),
        "status": row["status"],
        "created_at": row["created_at"],
    }


def list_projects() -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            "SELECT id, request, state, status, created_at FROM projects ORDER BY created_at DESC"
        ).fetchall()
    return [
        {
            "id": row["id"],
            "request": row["request"],
            "state": json.loads(row["state"]),
            "status": row["status"],
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def save_project(
    project_id: str,
    state: dict[str, Any],
    status: str | None = None,
) -> None:
    with _connect() as connection:
        if status is None:
            connection.execute(
                "UPDATE projects SET state = ? WHERE id = ?",
                (json.dumps(state), project_id),
            )
        else:
            connection.execute(
                "UPDATE projects SET state = ?, status = ? WHERE id = ?",
                (json.dumps(state), status, project_id),
            )


def set_status(project_id: str, status: str) -> None:
    with _connect() as connection:
        connection.execute(
            "UPDATE projects SET status = ? WHERE id = ?",
            (status, project_id),
        )


def fail_interrupted_projects() -> list[str]:
    interrupted = []
    for record in list_projects():
        if record["status"] != "running":
            continue
        state = record["state"]
        errors = state.setdefault("errors", [])
        if "Interrupted by server restart" not in errors:
            errors.append("Interrupted by server restart")
        state["current_stage"] = "failed"
        save_project(record["id"], state, "failed")
        interrupted.append(record["id"])
    return interrupted


def add_event(project_id: str, payload: dict[str, Any]) -> int:
    created_at = payload.get("timestamp") or datetime.now(timezone.utc).isoformat()
    with _connect() as connection:
        cursor = connection.execute(
            "INSERT INTO events(project_id, payload, created_at) VALUES (?, ?, ?)",
            (project_id, json.dumps(payload), created_at),
        )
        return int(cursor.lastrowid)


def list_events(project_id: str, after_id: int = 0) -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT id, payload, created_at FROM events
            WHERE project_id = ? AND id > ? ORDER BY id
            """,
            (project_id, after_id),
        ).fetchall()
    return [
        {"id": row["id"], **json.loads(row["payload"]), "created_at": row["created_at"]}
        for row in rows
    ]


def list_all_events() -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT events.id, events.project_id, events.payload, events.created_at,
                   projects.request, projects.state
            FROM events JOIN projects ON projects.id = events.project_id
            ORDER BY events.id DESC
            """
        ).fetchall()
    activity = []
    for row in rows:
        payload = json.loads(row["payload"])
        state = json.loads(row["state"])
        activity.append({
            "id": row["id"],
            "project_id": row["project_id"],
            "project_name": state.get("requirements", {}).get("project_name", "Generated application"),
            **payload,
            "created_at": row["created_at"],
        })
    return activity
