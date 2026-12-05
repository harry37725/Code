from pathlib import Path
import shutil
import tempfile


ROOT = Path(__file__).resolve().parent.parent
WORKSPACE_ROOT = ROOT / "projects"


def create_workspace(project_id: str) -> Path:
    workspace = WORKSPACE_ROOT / project_id
    workspace.mkdir(parents=True, exist_ok=True)
    return workspace


def read_project_file(project_id: str, file_path: str) -> str:
    workspace = (WORKSPACE_ROOT / project_id).resolve()
    target = (workspace / file_path).resolve()
    if workspace not in target.parents:
        raise PermissionError("File access is outside the project workspace")
    if not target.is_file():
        raise FileNotFoundError(file_path)
    return target.read_text(encoding="utf-8")


def write_project_file(project_id: str, file_path: str, content: str) -> str:
    workspace = (WORKSPACE_ROOT / project_id).resolve()
    target = (workspace / file_path).resolve()
    if workspace not in target.parents:
        raise PermissionError("File access is outside the project workspace")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return str(target.relative_to(workspace))


def make_archive(project_id: str) -> Path:
    workspace = WORKSPACE_ROOT / project_id
    archive = WORKSPACE_ROOT / f"{project_id}.zip"
    if archive.exists():
        archive.unlink()
    shutil.make_archive(str(archive.with_suffix("")), "zip", workspace)
    return archive
