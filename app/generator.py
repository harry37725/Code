import json
import re
from pathlib import Path, PurePosixPath
from typing import Any


TEMPLATE_ROOT = Path(__file__).resolve().parent / "templates"


def infer_project_name(prompt: str) -> str:
    title = re.sub(r"^\s*(?:please\s+)?", "", prompt.strip(), flags=re.IGNORECASE)
    title = re.sub(
        r"^(?:(?:i|we)\s+(?:want|need|would like)\s+to\s+)?"
        r"(?:help me\s+)?(?:build|create|make|develop|design|generate|implement|write)\b",
        "",
        title,
        flags=re.IGNORECASE,
    )
    title = re.sub(r"^\s*(?:me\s+)?(?:a|an|the)\s+", "", title, flags=re.IGNORECASE)
    title = re.split(
        r"\b(?:with|that|which|including|so that|where|using|for)\b",
        title,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    words = re.findall(r"[a-zA-Z0-9]+", title)
    if not words:
        return "Generated Application"
    project_name = " ".join(words[:5]).title()
    for acronym in ("Api", "Crud", "Jwt", "Ai", "Url", "Ui", "Ux"):
        project_name = re.sub(rf"\b{acronym}\b", acronym.upper(), project_name)
    return project_name


def _read_model_files(content: Any) -> dict[str, str]:
    if isinstance(content, list):
        content = "".join(
            block.get("text", "") if isinstance(block, dict) else str(block)
            for block in content
        )
    if not isinstance(content, str):
        content = str(content)
    start, end = content.find("{"), content.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("The model response did not contain a JSON object")
    data = json.loads(content[start:end + 1])
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, dict):
        raise ValueError("The model response must include a files object")
    if not all(isinstance(path, str) and isinstance(text, str) for path, text in files.items()):
        raise ValueError("Generated file paths and contents must be strings")
    return files


def validate_generated_files(files: dict[str, str]) -> dict[str, str]:
    if len(files) > 40:
        raise ValueError("The generated project exceeds the 40-file limit")
    validated = {}
    for file_path, content in files.items():
        path = PurePosixPath(file_path)
        if path.is_absolute() or not path.parts or any(part in {"", ".", ".."} for part in path.parts):
            raise ValueError(f"Unsafe generated file path: {file_path}")
        if (
            (path.parts[0].startswith(".") and path.as_posix() != ".gitignore")
            or path.suffix.lower() in {".pem", ".key"}
        ):
            raise ValueError(f"Disallowed generated file path: {file_path}")
        if len(content.encode("utf-8")) > 100_000:
            raise ValueError(f"Generated file is too large: {file_path}")
        validated[path.as_posix()] = content
    required = {"README.md", "backend/main.py", "backend/test_main.py", "frontend/package.json", "frontend/src/App.jsx", "frontend/src/main.jsx"}
    missing = required - validated.keys()
    if missing:
        raise ValueError(f"Generated project is missing required files: {', '.join(sorted(missing))}")
    return validated


def _readme(project_name: str, prompt: str) -> str:
    return f"""# {project_name}

Generated application

## What this builds

{prompt}

## Run locally

Run these commands from the generated project root. Create and activate a virtual environment, then install the backend dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
uvicorn main:app --app-dir backend --reload --port 8001
```

In another terminal, from the project root:

```bash
npm --prefix frontend install
npm --prefix frontend run dev
```

Open <http://localhost:5174>. The frontend proxies `/api` requests to FastAPI on port 8001.

## Tests

```bash
python -m pytest -q backend
```
"""


def _load_template_files(kind: str, project_name: str, prompt: str) -> dict[str, str]:
    template_dir = TEMPLATE_ROOT / kind
    project_slug = re.sub(r"[^a-z0-9]+", "-", project_name.lower()).strip("-")
    project_slug = project_slug or "generated-application"
    files = {}
    for path in template_dir.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(template_dir).as_posix()
        content = path.read_text(encoding="utf-8")
        content = content.replace("{{PROJECT_NAME_JSON}}", json.dumps(project_name))
        content = content.replace("{{PROJECT_NAME_SLUG}}", project_slug)
        content = content.replace("{{USER_REQUEST_JSON}}", json.dumps(prompt))
        content = content.replace("{{PROJECT_NAME}}", project_name)
        files[relative] = content
    return files


def generate_task_files(
    model,
    task: dict[str, Any],
    user_request: str,
    requirements: dict[str, Any],
    architecture: dict[str, Any],
    existing_files: dict[str, str],
) -> dict[str, str]:
    response = model.invoke(
        "Implement only this assigned task for the requested application. Return only a JSON object "
        "with a files object mapping relative paths to complete file contents. Respect the provided "
        "file ownership patterns and do not rewrite files already produced by another task. "
        "Do not include secrets or shell scripts.\n\n"
        f"User request: {user_request}\n"
        f"Requirements: {json.dumps(requirements)}\n"
        f"Architecture: {json.dumps(architecture)}\n"
        f"Task: {json.dumps(task)}\n"
        f"Previously generated file paths: {json.dumps(sorted(existing_files))}"
    )
    files = _read_model_files(response.content)
    if not files:
        raise ValueError(f"Developer task {task['id']} returned no files")
    if len(files) > 40 or any(len(content.encode("utf-8")) > 100_000 for content in files.values()):
        raise ValueError("Task output exceeds generated project size limits")
    for path in files:
        candidate = PurePosixPath(path)
        if candidate.is_absolute() or any(part in {"", ".", ".."} for part in candidate.parts):
            raise ValueError(f"Unsafe task-generated file path: {path}")
        patterns = task.get("files", [])
        if patterns and not any(
            path == pattern
            or (pattern.endswith("/**") and path.startswith(pattern[:-2]))
            for pattern in patterns
        ):
            raise ValueError(f"Task {task['id']} attempted to write an unassigned file: {path}")
        if path in existing_files:
            raise ValueError(f"Task {task['id']} attempted to overwrite a file owned by another task: {path}")
    return files


def generate_project_files(
    prompt: str,
    project_name: str,
    model=None,
    callbacks=None,
) -> tuple[dict[str, str], str, str | None]:
    if not project_name or project_name == "Generated Application":
        project_name = infer_project_name(prompt)
    warning = None
    if model is not None:
        try:
            code_prompt = (
                "You are a senior full-stack engineer. Build a complete, runnable React + Vite frontend "
                "and FastAPI backend for the user's app. Implement real app-specific behavior, not a "
                "placeholder or README-only scaffold. Include API, responsive polished UI, README, "
                "backend/requirements.txt, backend/test_main.py with meaningful behavior tests, "
                "frontend/package.json, frontend/index.html, frontend/vite.config.js, "
                "frontend/src/main.jsx, frontend/src/App.jsx, frontend/src/styles.css. "
                "Return only a JSON object shaped as {\"files\":{\"relative/path\":\"full file contents\"}}. "
                "Use only relative paths inside backend/ and frontend/ plus README.md. Do not include "
                "secrets, environment files, shell scripts, or deployment steps that execute arbitrary code. "
                "Keep each file under 100 KB and the project to at most 40 files. "
                f"Project name: {project_name}\\nUser request: {prompt}"
            )
            response = (
                model.invoke(code_prompt, config={"callbacks": callbacks})
                if callbacks
                else model.invoke(code_prompt)
            )
            generated = validate_generated_files(_read_model_files(response.content))
            return generated, "llm", None
        except Exception as exc:
            warning = f"LLM code generation failed; used a local functional starter instead ({type(exc).__name__}: {exc})"

    keywords = set(re.findall(r"[a-z]+", prompt.lower()))
    if keywords & {"shop", "shopping", "store", "ecommerce", "e-commerce", "marketplace", "cart"}:
        kind, mode = "shopping", "shopping_template"
    else:
        kind, mode = "generic", "generic_template"
    files = _load_template_files(kind, project_name, prompt)
    files["README.md"] = _readme(project_name, prompt)
    return validate_generated_files(files), mode, warning
