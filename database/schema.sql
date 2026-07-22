-- ============================================================
-- INDUSTRY BRAIN — SCHEMA (execution-order corrected)
-- Order: extensions -> enums -> set_updated_at() -> tables ->
-- indexes -> triggers -> is_workspace_member() -> RLS enable ->
-- policies -> RPC function
-- ============================================================

-- ------------------------------------------------------------
-- 1. EXTENSIONS
-- ------------------------------------------------------------
create extension if not exists pgcrypto;
create extension if not exists vector;

-- ------------------------------------------------------------
-- 2. ENUMS
-- ------------------------------------------------------------
create type workspace_role_enum as enum ('owner', 'admin', 'engineer', 'viewer');
create type document_type_enum as enum ('OEM', 'SOP', 'PID', 'FACTORIES_ACT', 'MAINTENANCE');
create type document_status_enum as enum ('pending', 'processing', 'completed', 'failed');
create type job_type_enum as enum ('ocr', 'embedding', 'graph', 'cv');
create type job_status_enum as enum ('queued', 'running', 'completed', 'failed');
create type message_role_enum as enum ('user', 'assistant');
create type intent_enum as enum
    ('fault_diagnosis', 'maintenance', 'sop_lookup', 'regulation', 'navigation', 'general');

-- ------------------------------------------------------------
-- 3. set_updated_at()
-- ------------------------------------------------------------
create or replace function set_updated_at()
returns trigger as $$
begin
    new.updated_at = now();
    return new;
end;
$$ language plpgsql;

-- ------------------------------------------------------------
-- 4. TABLES
-- ------------------------------------------------------------

create table workspaces (
    id            uuid primary key default gen_random_uuid(),
    name          text not null,
    industry_type text,
    created_by    uuid references auth.users(id) not null,
    created_at    timestamptz default now(),
    updated_at    timestamptz default now()
);

create table workspace_members (
    id           uuid primary key default gen_random_uuid(),
    workspace_id uuid references workspaces(id) on delete cascade not null,
    user_id      uuid references auth.users(id) not null,
    role         workspace_role_enum default 'viewer' not null,
    created_at   timestamptz default now(),
    updated_at   timestamptz default now(),
    unique (workspace_id, user_id)
);

create table documents (
    id                  uuid primary key default gen_random_uuid(),
    workspace_id        uuid references workspaces(id) on delete cascade not null,
    file_name           text not null,
    document_type       document_type_enum not null,
    mime_type           text,
    storage_path        text not null,
    uploaded_by         uuid references auth.users(id),
    uploaded_at         timestamptz default now(),
    processing_status   document_status_enum default 'pending' not null,
    page_count          int,
    metadata            jsonb default '{}'::jsonb,
    ocr_completed       boolean default false not null,
    embedding_completed boolean default false not null,
    graph_completed     boolean default false not null,
    cv_completed        boolean default false not null,
    created_at          timestamptz default now(),
    updated_at          timestamptz default now()
);

create table document_chunks (
    id             uuid primary key default gen_random_uuid(),
    workspace_id   uuid references workspaces(id) on delete cascade not null,
    document_id    uuid references documents(id) on delete cascade not null,
    chunk_text     text not null,
    embedding      vector(3072),
    page_number    int,
    document_type  document_type_enum,          -- denormalized from parent document, for fast filtered retrieval
    source_file    text,
    chunk_index    int,
    created_at     timestamptz default now(),
    updated_at     timestamptz default now()
);

create table maintenance_logs (
    id              uuid primary key default gen_random_uuid(),
    workspace_id    uuid references workspaces(id) on delete cascade not null,
    document_id     uuid references documents(id) on delete cascade not null,
    asset_tag       text not null,
    event_date      date,
    description     text,
    resolution      text,
    raw_row         jsonb,
    synced_to_graph boolean default false not null,
    created_at      timestamptz default now(),
    updated_at      timestamptz default now()
);

create table assets_registry (
    id             uuid primary key default gen_random_uuid(),
    workspace_id   uuid references workspaces(id) on delete cascade not null,
    document_id    uuid references documents(id) on delete cascade not null,
    asset_tag      text not null,
    symbol_class   text,
    bbox_x         numeric,
    bbox_y         numeric,
    bbox_width     numeric,
    bbox_height    numeric,
    page_number    int,
    image_width    int,
    image_height   int,
    confidence     numeric,
    created_at     timestamptz default now(),
    updated_at     timestamptz default now(),
    unique (workspace_id, asset_tag, document_id, page_number)
);

create table processing_jobs (
    id             uuid primary key default gen_random_uuid(),
    workspace_id   uuid references workspaces(id) on delete cascade not null,
    document_id    uuid references documents(id) on delete cascade not null,
    job_type       job_type_enum not null,
    status         job_status_enum default 'queued' not null,
    started_at     timestamptz,
    completed_at   timestamptz,
    error_message  text,
    created_at     timestamptz default now(),
    updated_at     timestamptz default now()
);

create table chat_sessions (
    id           uuid primary key default gen_random_uuid(),
    workspace_id uuid references workspaces(id) on delete cascade not null,
    title        text,
    created_by   uuid references auth.users(id),
    created_at   timestamptz default now(),
    updated_at   timestamptz default now()
);

create table chat_messages (
    id                uuid primary key default gen_random_uuid(),
    session_id        uuid references chat_sessions(id) on delete cascade not null,
    role              message_role_enum not null,
    message           text not null,
    confidence_score  numeric,
    metadata          jsonb default '{}'::jsonb,
    created_at        timestamptz default now(),
    updated_at        timestamptz default now()
);

create table citations (
    id           uuid primary key default gen_random_uuid(),
    message_id   uuid references chat_messages(id) on delete cascade not null,
    document_id  uuid references documents(id) on delete cascade not null,
    chunk_id     uuid references document_chunks(id) on delete set null,
    page_number  int,
    created_at   timestamptz default now(),
    updated_at   timestamptz default now()
);

create table query_logs (
    id                    uuid primary key default gen_random_uuid(),
    workspace_id          uuid references workspaces(id) on delete cascade not null,
    user_id               uuid references auth.users(id),
    query_text            text not null,
    answer_text           text,
    citations             jsonb,
    flagged_claims        jsonb,
    asset_tag             text,
    asset_tags_referenced text[],
    intent                intent_enum,
    response_confidence   numeric,
    retrieval_time_ms     int,
    generation_time_ms    int,
    created_at            timestamptz default now(),
    updated_at            timestamptz default now()
);

-- ------------------------------------------------------------
-- 5. INDEXES
-- ------------------------------------------------------------
create index idx_workspace_members_workspace   on workspace_members (workspace_id);
create index idx_documents_workspace           on documents (workspace_id);
create index idx_documents_document_type       on documents (document_type);
create index idx_document_chunks_workspace     on document_chunks (workspace_id);
create index idx_document_chunks_document      on document_chunks (document_id);
create index idx_document_chunks_page_number   on document_chunks (page_number);
create index idx_maintenance_logs_workspace    on maintenance_logs (workspace_id);
create index idx_maintenance_logs_asset_tag    on maintenance_logs (asset_tag);
create index idx_assets_registry_workspace     on assets_registry (workspace_id);
create index idx_assets_registry_asset_tag     on assets_registry (asset_tag);
create index idx_processing_jobs_workspace     on processing_jobs (workspace_id);
create index idx_processing_jobs_document      on processing_jobs (document_id);
create index idx_chat_sessions_workspace       on chat_sessions (workspace_id);
create index idx_chat_messages_session         on chat_messages (session_id);
create index idx_citations_message             on citations (message_id);
create index idx_citations_page_number         on citations (page_number);
create index idx_query_logs_workspace          on query_logs (workspace_id);
create index idx_query_logs_asset_tag          on query_logs (asset_tag);

create index idx_document_chunks_embedding on document_chunks
    using hnsw (embedding vector_cosine_ops);

-- ------------------------------------------------------------
-- 6. TRIGGERS
-- ------------------------------------------------------------
create trigger trg_workspaces_updated_at
    before update on workspaces
    for each row execute function set_updated_at();

create trigger trg_workspace_members_updated_at
    before update on workspace_members
    for each row execute function set_updated_at();

create trigger trg_documents_updated_at
    before update on documents
    for each row execute function set_updated_at();

create trigger trg_document_chunks_updated_at
    before update on document_chunks
    for each row execute function set_updated_at();

create trigger trg_maintenance_logs_updated_at
    before update on maintenance_logs
    for each row execute function set_updated_at();

create trigger trg_assets_registry_updated_at
    before update on assets_registry
    for each row execute function set_updated_at();

create trigger trg_processing_jobs_updated_at
    before update on processing_jobs
    for each row execute function set_updated_at();

create trigger trg_chat_sessions_updated_at
    before update on chat_sessions
    for each row execute function set_updated_at();

create trigger trg_chat_messages_updated_at
    before update on chat_messages
    for each row execute function set_updated_at();

create trigger trg_citations_updated_at
    before update on citations
    for each row execute function set_updated_at();

create trigger trg_query_logs_updated_at
    before update on query_logs
    for each row execute function set_updated_at();

-- Auto-add workspace creator as 'owner' (workspace_members exists by now — safe)
create or replace function handle_new_workspace()
returns trigger as $$
begin
    insert into workspace_members (workspace_id, user_id, role)
    values (new.id, new.created_by, 'owner');
    return new;
end;
$$ language plpgsql security definer;

create trigger on_workspace_created
    after insert on workspaces
    for each row execute function handle_new_workspace();

-- ------------------------------------------------------------
-- 7. is_workspace_member()
-- Created here, after all tables exist, since this is a
-- LANGUAGE SQL function — Postgres resolves and validates its
-- referenced relations at CREATE FUNCTION time, not at call
-- time. Creating it before workspace_members existed is what
-- caused the original "relation does not exist" error.
-- ------------------------------------------------------------
create or replace function is_workspace_member(ws_id uuid)
returns boolean as $$
    select exists (
        select 1 from workspace_members
        where workspace_id = ws_id and user_id = auth.uid()
    );
$$ language sql security definer stable;

-- ------------------------------------------------------------
-- 8. ENABLE ROW LEVEL SECURITY
-- ------------------------------------------------------------
alter table workspaces        enable row level security;
alter table workspace_members enable row level security;
alter table documents         enable row level security;
alter table document_chunks   enable row level security;
alter table maintenance_logs  enable row level security;
alter table assets_registry   enable row level security;
alter table processing_jobs   enable row level security;
alter table chat_sessions     enable row level security;
alter table chat_messages     enable row level security;
alter table citations         enable row level security;
alter table query_logs        enable row level security;

-- ------------------------------------------------------------
-- 9. POLICIES
-- ------------------------------------------------------------
create policy "select own workspaces" on workspaces
    for select using (is_workspace_member(id));
create policy "insert own workspace" on workspaces
    for insert with check (created_by = auth.uid());

create policy "select workspace members" on workspace_members
    for select using (is_workspace_member(workspace_id));

create policy "select workspace documents" on documents
    for select using (is_workspace_member(workspace_id));
create policy "insert workspace documents" on documents
    for insert with check (is_workspace_member(workspace_id));

create policy "select workspace document_chunks" on document_chunks
    for select using (is_workspace_member(workspace_id));
create policy "insert workspace document_chunks" on document_chunks
    for insert with check (is_workspace_member(workspace_id));

create policy "select workspace maintenance_logs" on maintenance_logs
    for select using (is_workspace_member(workspace_id));
create policy "insert workspace maintenance_logs" on maintenance_logs
    for insert with check (is_workspace_member(workspace_id));

create policy "select workspace assets_registry" on assets_registry
    for select using (is_workspace_member(workspace_id));
create policy "insert workspace assets_registry" on assets_registry
    for insert with check (is_workspace_member(workspace_id));

create policy "select workspace processing_jobs" on processing_jobs
    for select using (is_workspace_member(workspace_id));
create policy "insert workspace processing_jobs" on processing_jobs
    for insert with check (is_workspace_member(workspace_id));

create policy "select workspace chat_sessions" on chat_sessions
    for select using (is_workspace_member(workspace_id));
create policy "insert workspace chat_sessions" on chat_sessions
    for insert with check (is_workspace_member(workspace_id));

create policy "select workspace chat_messages" on chat_messages
    for select using (
        exists (
            select 1 from chat_sessions cs
            where cs.id = chat_messages.session_id
              and is_workspace_member(cs.workspace_id)
        )
    );
create policy "insert workspace chat_messages" on chat_messages
    for insert with check (
        exists (
            select 1 from chat_sessions cs
            where cs.id = chat_messages.session_id
              and is_workspace_member(cs.workspace_id)
        )
    );

create policy "select workspace citations" on citations
    for select using (
        exists (
            select 1 from documents d
            where d.id = citations.document_id
              and is_workspace_member(d.workspace_id)
        )
    );
create policy "insert workspace citations" on citations
    for insert with check (
        exists (
            select 1 from documents d
            where d.id = citations.document_id
              and is_workspace_member(d.workspace_id)
        )
    );

create policy "select workspace query_logs" on query_logs
    for select using (is_workspace_member(workspace_id));
create policy "insert workspace query_logs" on query_logs
    for insert with check (is_workspace_member(workspace_id));

-- ------------------------------------------------------------
-- HYBRID RETRIEVAL RPC (not part of the numbered ordering
-- requirements, but required by the application layer — placed
-- last since it only depends on document_chunks, already created)
-- ------------------------------------------------------------
create or replace function match_document_chunks (
    query_embedding vector(3072),
    match_workspace_id uuid,
    match_count int default 5,
    similarity_floor float default 0.72,
    filter_document_type document_type_enum default null
)
returns table (
    id uuid,
    document_id uuid,
    chunk_text text,
    page_number int,
    document_type document_type_enum,
    source_file text,
    similarity float
)
language sql stable
as $$
    select
        document_chunks.id,
        document_chunks.document_id,
        document_chunks.chunk_text,
        document_chunks.page_number,
        document_chunks.document_type,
        document_chunks.source_file,
        1 - (document_chunks.embedding <=> query_embedding) as similarity
    from document_chunks
    where document_chunks.workspace_id = match_workspace_id
      and (filter_document_type is null or document_chunks.document_type = filter_document_type)
      and 1 - (document_chunks.embedding <=> query_embedding) >= similarity_floor
    order by document_chunks.embedding <=> query_embedding
    limit match_count;
$$;
