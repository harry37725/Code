# Forge — Autonomous AI Engineering Team

An incrementally implemented multi-agent software engineering platform built with LangGraph, FastAPI, and React.

## Features

- LangGraph-controlled requirements, architecture, planning, development, testing, review, documentation and quality-gate stages
- OpenAI or Google Gemini provider integration
- Restricted project workspace file tools
- Multi-file app generation with a functional local template when no LLM key is configured
- Live agent pipeline updates
- React/Vite monitoring interface
- Generated-project archives
- Test and quality evidence captured in workflow state

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
npm install
cp .env.example .env
```

Configure `OPENAI_API_KEY` or `GOOGLE_API_KEY` in `.env` to have the selected model generate app-specific source files. Without a key, the developer stage uses runnable local templates: shopping requests get a product catalog, search/filter UI, cart and checkout API; other requests get a working CRUD application starter.

Generated source is written to `projects/<project-id>/`, including a React frontend, FastAPI backend, tests, and a project-specific README. The test agent runs the generated backend tests before the quality gate can approve the project.

To run a generated app, follow its README. In general, install `backend/requirements.txt` and start the API with `uvicorn main:app --app-dir backend --reload --port 8000`; then run `npm install && npm run dev` from its `frontend/` directory.

## Run

Start the API:

```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Start the interface in another terminal:

```bash
npm run dev
```

Open `http://127.0.0.1:5173`.

## Test

```bash
pytest -q
npm run build



```
