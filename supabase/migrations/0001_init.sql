-- Wardly intake — initial schema.
-- Sessions, transcripts, briefs, failed_extractions. RLS enabled with no policies
-- so the service role bypasses it; adding a frontend later is purely additive.

create extension if not exists "uuid-ossp";

-- Sessions: one row per intake call
create table public.sessions (
    id uuid primary key default uuid_generate_v4(),
    room_name text not null unique,
    mode text not null check (mode in ('voice', 'cli')),
    status text not null default 'active' check (
        status in ('active', 'completed', 'failed', 'urgent_escalation')
    ),
    final_stage text,
    started_at timestamptz not null default now(),
    completed_at timestamptz,
    duration_seconds integer generated always as (
        case when completed_at is not null
             then extract(epoch from (completed_at - started_at))::integer
             else null
        end
    ) stored,
    metadata jsonb not null default '{}'::jsonb
);

create index sessions_status_idx on public.sessions(status);
create index sessions_started_at_idx on public.sessions(started_at desc);

-- Transcripts: full conversation log per session
create table public.transcripts (
    id uuid primary key default uuid_generate_v4(),
    session_id uuid not null references public.sessions(id) on delete cascade,
    turns jsonb not null,
    turn_count integer generated always as (jsonb_array_length(turns)) stored,
    created_at timestamptz not null default now(),
    unique(session_id)
);

create index transcripts_session_idx on public.transcripts(session_id);

-- Briefs: extracted ClinicalBrief per session
create table public.briefs (
    id uuid primary key default uuid_generate_v4(),
    session_id uuid not null references public.sessions(id) on delete cascade,
    brief jsonb not null,
    rendered_markdown text not null,
    extraction_model text not null,
    extraction_retries integer not null default 0,
    grounding_failures integer not null default 0,
    created_at timestamptz not null default now(),
    unique(session_id)
);

create index briefs_session_idx on public.briefs(session_id);

-- Failed extractions: keep transcripts even when extraction fails
create table public.failed_extractions (
    id uuid primary key default uuid_generate_v4(),
    session_id uuid not null references public.sessions(id) on delete cascade,
    error_class text not null,
    error_message text not null,
    raw_response jsonb,
    created_at timestamptz not null default now()
);

create index failed_extractions_session_idx on public.failed_extractions(session_id);

-- RLS on, no policies. Service role bypasses.
alter table public.sessions enable row level security;
alter table public.transcripts enable row level security;
alter table public.briefs enable row level security;
alter table public.failed_extractions enable row level security;
