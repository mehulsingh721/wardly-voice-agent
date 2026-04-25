"""Forward-only Postgres migration runner.

Vendor-neutral — connects via DATABASE_URL, works against any Postgres
(Supabase, Neon, RDS, local, ...). Reads supabase/migrations/*.sql in
filename order, tracks applied ones in a public.schema_migrations table,
runs each in its own transaction.

Usage
-----
    uv run python scripts/migrate.py             # apply all unapplied
    uv run python scripts/migrate.py --status    # show applied/pending
    uv run python scripts/migrate.py --dry-run   # preview only

Conventions
-----------
- Forward-only. Never edit a migration that has been applied. Write a new
  file (`0002_<description>.sql`).
- One file = one logical change.
- Lexicographic filename order is the apply order. `0001_*.sql` works;
  timestamp prefixes (`20260425_*.sql`) work too.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
MIGRATIONS_DIR = ROOT / "supabase" / "migrations"

_CREATE_TRACKING = """
create table if not exists public.schema_migrations (
    name text primary key,
    applied_at timestamptz not null default now()
)
"""


def _get_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.stderr.write("DATABASE_URL not set. Add it to .env.\n")
        sys.exit(2)
    return url


def _discover() -> list[Path]:
    if not MIGRATIONS_DIR.is_dir():
        sys.stderr.write(f"Migrations directory not found: {MIGRATIONS_DIR}\n")
        sys.exit(2)
    files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not files:
        sys.stderr.write(f"No *.sql files in {MIGRATIONS_DIR}\n")
        sys.exit(2)
    return files


def _ensure_tracking(conn: psycopg.Connection) -> set[str]:
    with conn.cursor() as cur:
        cur.execute(_CREATE_TRACKING)
        cur.execute("select name from public.schema_migrations")
        applied = {row[0] for row in cur.fetchall()}
    conn.commit()
    return applied


def _apply_one(conn: psycopg.Connection, path: Path) -> None:
    sql = path.read_text(encoding="utf-8")
    with conn.cursor() as cur:
        cur.execute(sql)
        cur.execute(
            "insert into public.schema_migrations (name) values (%s)",
            (path.name,),
        )


def cmd_apply(*, dry_run: bool) -> int:
    files = _discover()
    with psycopg.connect(_get_url(), autocommit=False) as conn:
        applied = _ensure_tracking(conn)
        pending = [f for f in files if f.name not in applied]

        if not pending:
            print(f"Nothing to apply. ({len(applied)} migration(s) already applied.)")
            return 0

        print(f"{len(pending)} pending migration(s):")
        for path in pending:
            print(f"  - {path.name}")

        if dry_run:
            print("\nDry run — nothing applied.")
            return 0

        print()
        for path in pending:
            print(f"  applying {path.name} ...", end=" ", flush=True)
            try:
                _apply_one(conn, path)
                conn.commit()
                print("ok")
            except Exception as exc:
                conn.rollback()
                print(f"FAILED\n\n{type(exc).__name__}: {exc}")
                return 1

        print(f"\nDone. {len(pending)} migration(s) applied.")
    return 0


def cmd_status() -> int:
    files = _discover()
    with psycopg.connect(_get_url()) as conn:
        applied = _ensure_tracking(conn)

    width = max(len(f.name) for f in files)
    for path in files:
        marker = "[x]" if path.name in applied else "[ ]"
        print(f"  {marker} {path.name.ljust(width)}")

    pending = sum(1 for f in files if f.name not in applied)
    print(f"\n{len(applied)} applied, {pending} pending.")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--status", action="store_true", help="show migration status and exit")
    p.add_argument("--dry-run", action="store_true", help="preview pending migrations without applying")
    args = p.parse_args()

    if args.status:
        return cmd_status()
    return cmd_apply(dry_run=args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
