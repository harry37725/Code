# Generated Application

Generated application

## What this builds

build a heapth checkup application 


## Run locally

Backend, from the project root:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
uvicorn main:app --app-dir backend --reload --port 8000
```

In another terminal:

```bash
cd frontend
npm install
npm run dev
```

Open the URL printed by Vite. The frontend proxies `/api` requests to the FastAPI server.

## Tests

```bash
python -m pip install pytest httpx fastapi
cd backend && python -m pytest -q
```
