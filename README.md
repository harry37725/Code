# Forge

Forge is a multi-agent software-engineering workflow that turns an application request into a generated project. A FastAPI service runs a LangGraph pipeline, stores project state and progress in SQLite, and streams updates to a React/Vite dashboard. Projects are written to `projects/<project-id>/` and can be downloaded as ZIP archives.

## Workflow

```mermaid
flowchart TD
    START([Start]) --> Requirements --> Architect --> Planner --> Approval{Human approval}
    Approval -. interrupt / resume .-> Approval
    Approval -- rejected --> Gate[Quality gate]
    Approval -- approved --> Developer --> Tester{Tests pass?}
    Tester -- no --> Debugger{Can patch?}
    Debugger -- patched and retries remain --> Tester
    Debugger -- no model, no safe patch, or retry limit --> Gate
    Tester -- yes --> Reviewer{Review approved?}
    Reviewer -- yes --> Documentation --> Gate
    Reviewer -- no, retries remain --> Debugger
    Reviewer -- no, retry limit --> Gate
    Gate --> END([End])
```

By default, the graph pauses after planning until a person approves or rejects the plan in the dashboard. The debugger only retries tests after it has applied a validated patch; it does not pretend unchanged code was fixed. The final gate approves only when tests pass, review is approved, and required project files exist.

## Requirements and setup

- Python 3.11 or newer
- Node.js and npm
- Docker Engine/Desktop for generated-project tests (Docker image: `python:3.12-slim`)
- An OpenAI or Google Gemini API key for model-driven planning and generation; optional for local template mode

Install the application:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
npm install
cp .env.example .env
```

Set the provider and corresponding key in `.env` to enable LLM mode. For example:

```dotenv
LLM_PROVIDER=openai
OPENAI_API_KEY=your-key
```

Or select Gemini with `LLM_PROVIDER=gemini` and set `GOOGLE_API_KEY`. Do not commit `.env` or API keys.

### Template mode and LLM mode

Without a key for the selected provider, Forge uses its local requirements, architecture, and task-plan fallbacks and generates a project from checked-in templates. Shopping requests use the shopping template; other requests use the generic starter. This mode does not produce request-specific LLM planning or debugging. With a configured provider, the workflow uses structured model outputs for requirements, architecture, tasks, code generation, review, and eligible debug patches. Model/API failures are recorded and may trigger documented local fallbacks; they do not imply that generated tests passed. The dashboard header displays the selected provider/model or "Template mode (no API key)"; project cards show a warning and the first recorded error for fallback runs.

## Run Forge

Start the API from the repository root:

```bash
source .venv/bin/activate
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

In another terminal, start the dashboard:

```bash
npm run dev
```

Open <http://127.0.0.1:5173>. Create a project, inspect its live activity, and approve or reject its plan. Completed project files are placed under `projects/<project-id>/`; the project view provides an archive download.

### API routes

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Health check |
| `GET` | `/api/config` | Report selected provider/model and whether a key is configured; never returns the key |
| `GET` | `/api/projects` | List projects |
| `POST` | `/api/projects` | Start a project run |
| `GET` | `/api/projects/{id}` | Get project state |
| `GET` | `/api/projects/{id}/events` | Receive project updates using Server-Sent Events |
| `POST` | `/api/projects/{id}/approve` | Approve a pending plan and resume the graph |
| `POST` | `/api/projects/{id}/reject` | Reject a pending plan with optional feedback |
| `GET` | `/api/projects/{id}/archive` | Download the project ZIP |
| `GET` | `/api/activity` | List recorded activity |

### Run a generated project

Follow the generated project's own `README.md`. The default generated app uses ports 8001 (FastAPI) and 5174 (Vite), leaving Forge on 8000 and 5173. Run these commands from the generated project root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
uvicorn main:app --app-dir backend --reload --port 8001
```

In another terminal, still from the project root:

```bash
npm --prefix frontend install
npm --prefix frontend run dev
```

Open <http://localhost:5174>.

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `LLM_PROVIDER` | `openai` | Select `openai` or `gemini`/`google`. |
| `OPENAI_API_KEY` | unset | Enables OpenAI model use when OpenAI is selected. |
| `OPENAI_MODEL` | `gpt-4o-mini` | OpenAI model name. |
| `GOOGLE_API_KEY` | unset | Enables Gemini model use when Google is selected. |
| `GOOGLE_MODEL` | `gemini-2.0-flash` | Gemini model name. |
| `MAX_DEBUG_RETRIES` | `3` | Maximum debug/review repair attempts. |
| `ALLOW_TEMPLATE_FALLBACK` | `true` | When a developer model task fails, use the local template. Set to `false` to fail generation instead. |
| `AUTO_APPROVE` | unset/false | Set to `true` to bypass the human plan-approval interrupt; intended for automation and tests. |
| `ALLOW_UNSAFE_LOCAL_EXEC` | unset/false | Set to `true` to allow generated tests to run on the host if Docker is unavailable. This is unsafe and disabled by default. |
| `FORGE_DB_PATH` | `app/forge.sqlite3` | SQLite file used for project state, events, and graph checkpoints. |
| `CORS_ORIGINS` | `http://127.0.0.1:5173,http://localhost:5173` | Comma-separated allowed browser origins. |

The Docker test runner installs `backend/requirements.txt` in a temporary dependency directory with network access, then runs `pytest` in a separate `python:3.12-slim` container with network disabled, a 512 MiB memory limit, a one-CPU limit, and a 120-second timeout. If Docker is unavailable, tests are marked failed unless unsafe local execution is explicitly enabled.

## Troubleshooting

### Address already in use

Forge uses API port `8000` and dashboard port `5173`; generated apps use API port `8001` and frontend port `5174`. Stop the other process using the occupied port. Generated Vite servers use `strictPort`, so they exit with an error rather than silently switching ports. If you choose another port, update the corresponding `server.port` and `/api` proxy in `frontend/vite.config.js` along with the FastAPI `--port` argument. For a custom Forge dashboard port, also include its origin in `CORS_ORIGINS`.

### Docker daemon unavailable

Start Docker Desktop or the Docker Engine and verify it with `docker info`, then retry the project. By default, Forge marks generated tests as failed and does not run generated code on the host. `ALLOW_UNSAFE_LOCAL_EXEC=true` opts into unsafe host execution and should only be used when you explicitly accept that risk.

## Test

Run the backend tests and frontend production build:

```bash
pytest -q
npm run build
```

## Benchmark

The ten prompts and runner are in [`benchmark/tasks.json`](benchmark/tasks.json) and [`benchmark/run_benchmark.py`](benchmark/run_benchmark.py). Run the agent workflow and its single-call baseline with:

```bash
python -m benchmark.run_benchmark --baseline
```

Baseline runs require a configured LLM. The runner also records selected provider/model and Docker availability, labels template-mode rows, and summarizes completion, test, debug-patch, time, and token metrics. Results are written to `benchmark/results.json` and `benchmark/results.md` only when you run it; result files are intentionally not committed until a benchmark has used both a real LLM and Docker.

To exercise the harness without an LLM, explicitly allow template mode and write results outside the repository:

```bash
python -m benchmark.run_benchmark --baseline --allow-template --output-dir /tmp/forge-benchmark
```

For a meaningful comparison, configure a provider key and Docker, then run the default command. Do not treat template-mode or Docker-unavailable output as generation-quality results.
