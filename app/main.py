from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.graph import build_graph
from app.models import CreateProjectRequest
from app.workspace import make_archive

app = FastAPI(title="Autonomous AI Engineering Team", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

projects: dict[str, dict] = {}
graph = build_graph()


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/projects")
def list_projects():
    return [
        {
            "project_id": project_id,
            "user_request": project.get("user_request", ""),
            "requirements": project.get("requirements", {}),
            "current_stage": project.get("current_stage", "unknown"),
            "approval_status": project.get("approval_status", "pending"),
            "quality_gate": project.get("quality_gate", {}),
            "test_results": project.get("test_results", {}),
        }
        for project_id, project in projects.items()
    ]


@app.get("/api/activity")
def list_activity():
    activity = [
        {**update, "project_id": project_id,
         "project_name": project.get("requirements", {}).get("project_name", "Generated application")}
        for project_id, project in projects.items()
        for update in project.get("updates", [])
    ]
    return sorted(activity, key=lambda item: item["timestamp"], reverse=True)


@app.post("/api/projects")
def create_project(payload: CreateProjectRequest):
    project_id = str(uuid4())[:8]
    initial = {
        "project_id": project_id,
        "user_request": payload.prompt,
        "developer_results": [],
        "debug_results": [],
        "updates": [],
        "errors": [],
        "retry_count": 0,
        "approval_status": "pending",
        "current_stage": "requirements",
    }
    try:
        result = graph.invoke(initial)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    projects[project_id] = result
    return {"project_id": project_id, **result}


@app.get("/api/projects/{project_id}")
def get_project(project_id: str):
    if project_id not in projects:
        raise HTTPException(status_code=404, detail="Project not found")
    return projects[project_id]


@app.get("/api/projects/{project_id}/archive")
def download_archive(project_id: str):
    if project_id not in projects:
        raise HTTPException(status_code=404, detail="Project not found")
    archive = make_archive(project_id)
    return {"download_url": f"/downloads/{archive.name}", "project_id": project_id}
