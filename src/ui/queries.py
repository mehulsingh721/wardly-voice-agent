"""Read-only queries for the clinic-portal UI.

All queries return dicts (via psycopg's `dict_row` factory) so templates can
access fields by name. Reuses the lazy connection from src.db.
"""

from __future__ import annotations

from typing import Any, Optional

from psycopg.rows import dict_row

from src.db import get_conn


def recent_intakes(limit: int = 50) -> list[dict[str, Any]]:
    """Inbox-style list. One row per session, joined with the brief if present."""
    sql = """
        SELECT
            s.id              AS session_id,
            s.room_name,
            s.mode,
            s.status,
            s.final_stage,
            s.started_at,
            s.completed_at,
            s.duration_seconds,
            b.brief -> 'chief_complaint' ->> 'statement' AS chief_complaint,
            b.grounding_failures,
            b.extraction_retries
        FROM public.sessions s
        LEFT JOIN public.briefs b ON b.session_id = s.id
        ORDER BY s.started_at DESC
        LIMIT %s
    """
    with get_conn().cursor(row_factory=dict_row) as cur:
        cur.execute(sql, (limit,))
        return cur.fetchall()


def get_intake(session_id: str) -> Optional[dict[str, Any]]:
    """Full session + brief + transcript for the detail page."""
    sql = """
        SELECT
            s.id              AS session_id,
            s.room_name,
            s.mode,
            s.status,
            s.final_stage,
            s.started_at,
            s.completed_at,
            s.duration_seconds,
            s.metadata,
            b.brief,
            b.rendered_markdown,
            b.extraction_model,
            b.extraction_retries,
            b.grounding_failures,
            t.turns,
            t.turn_count
        FROM public.sessions s
        LEFT JOIN public.briefs b      ON b.session_id = s.id
        LEFT JOIN public.transcripts t ON t.session_id = s.id
        WHERE s.id = %s
    """
    with get_conn().cursor(row_factory=dict_row) as cur:
        cur.execute(sql, (session_id,))
        return cur.fetchone()


def dashboard_stats() -> dict[str, Any]:
    """Aggregate counters for the dashboard cards."""
    sql = """
        SELECT
            count(*) FILTER (
                WHERE started_at >= date_trunc('day', now())
            ) AS today_count,
            count(*) FILTER (
                WHERE started_at >= date_trunc('week', now())
            ) AS week_count,
            count(*) FILTER (
                WHERE status = 'urgent_escalation'
            ) AS urgent_total,
            avg(duration_seconds) FILTER (
                WHERE duration_seconds IS NOT NULL AND status = 'completed'
            ) AS avg_duration_seconds,
            count(*) AS total_intakes
        FROM public.sessions
    """
    with get_conn().cursor(row_factory=dict_row) as cur:
        cur.execute(sql)
        row = cur.fetchone() or {}

    avg = row.get("avg_duration_seconds")
    return {
        "today_count": row.get("today_count") or 0,
        "week_count": row.get("week_count") or 0,
        "urgent_total": row.get("urgent_total") or 0,
        "total_intakes": row.get("total_intakes") or 0,
        "avg_duration_seconds": int(avg) if avg is not None else None,
    }
