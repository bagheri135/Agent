# Installation & Running Guide (Windows, WSL, Linux)

## Prerequisites
- Python 3.12+
- `uv` package manager
- Optional: local Ollama server for offline LLM inference

## Windows (PowerShell)
```powershell
cd C:\Projects\Agent
uv sync
uv run alembic upgrade head
uv run uvicorn agent.main:app --host 127.0.0.1 --port 8000
```

## Linux / WSL (Ubuntu)
```bash
cd /path/to/Agent
uv sync
uv run alembic upgrade head
uv run uvicorn agent.main:app --host 127.0.0.1 --port 8000
```

## Verifying the Installation
- Health check: `GET /health`
- Dashboard UI: open `/dashboard` in your browser (Persian RTL / English LTR, Dark / Light theme)
- API metrics (requires Bearer token): `GET /api/v1/metrics`

## Running Checks
```powershell
uv run ruff check src tests
uv run pytest
```
