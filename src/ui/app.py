"""Clinic-portal UI for the Wardly intake agent.

FastAPI + Jinja2 + Tailwind (via CDN). Server-rendered HTML. Reads from the
same Postgres the agent writes to. Run with:

    uv run uvicorn src.ui.app:app --reload --port 8000
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any

import markdown as md
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from src.conversation import demo_patient_context
from src.ui import queries

load_dotenv()

logger = logging.getLogger("wardly.ui")
logging.basicConfig(level=logging.INFO)

_TEMPLATES_DIR = Path(__file__).parent / "templates"
templates = Jinja2Templates(directory=str(_TEMPLATES_DIR))


# --- Jinja filters ----------------------------------------------------------

def _format_duration(seconds: Any) -> str:
    if seconds is None:
        return "—"
    try:
        seconds = int(seconds)
    except (TypeError, ValueError):
        return "—"
    if seconds < 60:
        return f"{seconds}s"
    m, s = divmod(seconds, 60)
    return f"{m}m {s:02d}s"


def _format_status(status: str) -> dict[str, str]:
    """Return a {label, classes} pair for a status pill."""
    palette = {
        "completed": ("Completed", "bg-emerald-50 text-emerald-700 ring-emerald-600/20"),
        "active": ("Active", "bg-sky-50 text-sky-700 ring-sky-600/20"),
        "urgent_escalation": ("Urgent", "bg-rose-50 text-rose-700 ring-rose-600/20"),
        "failed": ("Failed", "bg-amber-50 text-amber-700 ring-amber-600/20"),
    }
    label, classes = palette.get(status, (status, "bg-slate-50 text-slate-700 ring-slate-600/20"))
    return {"label": label, "classes": classes}


def _markdown_to_html(text: str) -> str:
    if not text:
        return ""
    return md.markdown(text, extensions=["extra", "sane_lists"])


# Strftime with %-I/%-d isn't portable across platforms (no %- on Windows).
# Replace with platform-safe variants if needed.
def _safe_strftime(value: datetime, fmt: str) -> str:
    try:
        return value.strftime(fmt)
    except (ValueError, TypeError):
        # Windows: replace %-d / %-I with leading zero variants and strip the zero.
        cleaned = fmt.replace("%-d", "%d").replace("%-I", "%I").replace("%-m", "%m")
        out = value.strftime(cleaned)
        return out.lstrip("0").replace(" 0", " ")


def _format_datetime_safe(value: Any) -> str:
    if not isinstance(value, datetime):
        return str(value) if value else "—"
    today = datetime.now(tz=value.tzinfo).date()
    if value.date() == today:
        return f"Today, {_safe_strftime(value, '%-I:%M %p')}"
    return _safe_strftime(value, "%b %-d, %Y · %-I:%M %p")


templates.env.filters["duration"] = _format_duration
templates.env.filters["dt"] = _format_datetime_safe
templates.env.filters["status_pill"] = _format_status
templates.env.filters["md"] = _markdown_to_html


# --- App --------------------------------------------------------------------

app = FastAPI(title="Wardly Clinic Portal")


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def intakes_list(request: Request) -> HTMLResponse:
    intakes = queries.recent_intakes(limit=50)
    stats = queries.dashboard_stats()
    persona = demo_patient_context()  # for the demo, all intakes are this patient

    return templates.TemplateResponse(
        request,
        "intakes_list.html",
        {
            "intakes": intakes,
            "stats": stats,
            "persona": persona,
            "active_nav": "inbox",
        },
    )


@app.get("/intakes/{session_id}", response_class=HTMLResponse)
def intake_detail(session_id: str, request: Request) -> HTMLResponse:
    row = queries.get_intake(session_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Intake not found")

    persona = demo_patient_context()
    return templates.TemplateResponse(
        request,
        "intake_detail.html",
        {
            "intake": row,
            "persona": persona,
            "active_nav": "inbox",
        },
    )
