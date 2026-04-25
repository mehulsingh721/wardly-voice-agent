"""Postgres persistence layer.

Direct psycopg connection via DATABASE_URL — vendor-neutral. Works against
any Postgres host (Supabase, Neon, RDS, local). One lazy connection serves
the worker for its lifetime; each operation is a single autocommit
statement, which is fine for the once-per-call write volume of an intake.
"""

from __future__ import annotations

import os
from typing import Literal, Optional

import psycopg
from psycopg.types.json import Jsonb

from src.schemas import ClinicalBrief

_conn: Optional[psycopg.Connection] = None


def get_conn() -> psycopg.Connection:
    """Lazy singleton Postgres connection."""
    global _conn
    if _conn is None or _conn.closed:
        url = os.environ["DATABASE_URL"]
        _conn = psycopg.connect(url, autocommit=True)
    return _conn


def create_session(*, room_name: str, mode: Literal["voice", "cli"]) -> str:
    """Insert a new session row. Returns session_id."""
    with get_conn().cursor() as cur:
        cur.execute(
            "INSERT INTO public.sessions (room_name, mode) VALUES (%s, %s) RETURNING id",
            (room_name, mode),
        )
        row = cur.fetchone()
    assert row is not None
    return str(row[0])


def complete_session(
    session_id: str,
    *,
    final_stage: str,
    status: Literal["completed", "failed", "urgent_escalation"] = "completed",
) -> None:
    with get_conn().cursor() as cur:
        cur.execute(
            """
            UPDATE public.sessions
               SET status = %s,
                   final_stage = %s,
                   completed_at = now()
             WHERE id = %s
            """,
            (status, final_stage, session_id),
        )


def save_transcript(session_id: str, turns: list[dict]) -> None:
    """Upsert transcript for a session. Idempotent."""
    with get_conn().cursor() as cur:
        cur.execute(
            """
            INSERT INTO public.transcripts (session_id, turns)
            VALUES (%s, %s)
            ON CONFLICT (session_id) DO UPDATE SET turns = EXCLUDED.turns
            """,
            (session_id, Jsonb(turns)),
        )


def save_brief(
    session_id: str,
    brief: ClinicalBrief,
    rendered_markdown: str,
    *,
    extraction_model: str = "claude-sonnet-4-5",
    extraction_retries: int = 0,
    grounding_failures: int = 0,
) -> None:
    with get_conn().cursor() as cur:
        cur.execute(
            """
            INSERT INTO public.briefs (
                session_id, brief, rendered_markdown,
                extraction_model, extraction_retries, grounding_failures
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (session_id) DO UPDATE SET
                brief = EXCLUDED.brief,
                rendered_markdown = EXCLUDED.rendered_markdown,
                extraction_model = EXCLUDED.extraction_model,
                extraction_retries = EXCLUDED.extraction_retries,
                grounding_failures = EXCLUDED.grounding_failures
            """,
            (
                session_id,
                Jsonb(brief.model_dump(mode="json")),
                rendered_markdown,
                extraction_model,
                extraction_retries,
                grounding_failures,
            ),
        )


def record_extraction_failure(
    session_id: str,
    *,
    error_class: str,
    error_message: str,
    raw_response: Optional[dict] = None,
) -> None:
    with get_conn().cursor() as cur:
        cur.execute(
            """
            INSERT INTO public.failed_extractions
                (session_id, error_class, error_message, raw_response)
            VALUES (%s, %s, %s, %s)
            """,
            (
                session_id,
                error_class,
                error_message,
                Jsonb(raw_response) if raw_response is not None else None,
            ),
        )
