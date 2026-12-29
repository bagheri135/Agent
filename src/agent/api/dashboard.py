"""Dashboard UI serving endpoint (Phase 12)."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter(tags=["dashboard"])

_DASHBOARD_INDEX = Path(__file__).resolve().parent.parent / "dashboard" / "index.html"


@router.get("/dashboard", response_class=HTMLResponse)
@router.get("/dashboard/", response_class=HTMLResponse)
async def serve_dashboard() -> HTMLResponse:
    """Serve the self-contained Agent Control Center dashboard HTML."""
    html = _DASHBOARD_INDEX.read_text(encoding="utf-8")
    return HTMLResponse(content=html)
