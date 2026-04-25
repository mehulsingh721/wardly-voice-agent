# Wardly Clinical Intake Agent

Voice-first pre-visit intake. The agent calls a patient ~24 hours before their primary care appointment, conducts a structured conversation (CC, HPI, ROS, meds), and produces a clinical brief the physician reads in the 60 seconds before walking into the room.

Full design rationale, data model, and architectural decisions: [project.md](project.md).

## Quickstart

```bash
uv sync
cp .env.example .env             # fill in keys (incl. DATABASE_URL)
uv run python scripts/migrate.py # apply DB migrations against $DATABASE_URL

# voice agent worker (LiveKit Playground connects to this)
uv run python src/agent.py dev

# clinic-portal UI (browse intakes, briefs, transcripts)
uv run uvicorn src.ui.app:app --reload --port 8000
```

Migrations live in [supabase/migrations/](supabase/migrations/) and are applied by [scripts/migrate.py](scripts/migrate.py) against any Postgres connection string — Supabase, Neon, RDS, local. State is tracked in a `public.schema_migrations` table; re-runs are idempotent. See `--status` and `--dry-run` flags.

A simulated patient persona for manual testing lives in [PATIENT_SCENARIO.md](PATIENT_SCENARIO.md).

## Layout

- [src/schemas.py](src/schemas.py) — Pydantic models (`ClinicalBrief` and friends)
- [src/conversation.py](src/conversation.py) — `IntakeAgent` + stage machine
- [src/extraction.py](src/extraction.py) — post-call brief generation (Claude Sonnet 4.5 + Instructor)
- [src/rendering.py](src/rendering.py) — `ClinicalBrief` → physician-facing markdown
- [src/db.py](src/db.py) — Postgres persistence (psycopg, vendor-neutral)
- [scripts/migrate.py](scripts/migrate.py) — vendor-neutral SQL migration runner
- [src/agent.py](src/agent.py) — LiveKit voice entrypoint
- [src/ui/](src/ui/) — clinic-portal dashboard (FastAPI + Jinja + Tailwind)
- [src/prompts/](src/prompts/) — system prompts for intake and extraction
- [supabase/migrations/0001_init.sql](supabase/migrations/0001_init.sql) — DB schema
