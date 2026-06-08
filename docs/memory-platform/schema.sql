-- PostgreSQL + pgvector production schema for Zara multi-tenant memory.
-- Equivalent SQLite DDL lives in zara/storage/sqlite_adapter.py.

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;  -- for fuzzy text search

-- ── Tenants ──────────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS tenants (
    tenant_id          TEXT        PRIMARY KEY,
    external_provider TEXT        NOT NULL,
    external_id       TEXT        NOT NULL,
    display_name      TEXT        NOT NULL DEFAULT '',
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    metadata          JSONB       NOT NULL DEFAULT '{}',
    UNIQUE (external_provider, external_id)
);

-- ── Memories ──────────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS memories (
    id             UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id      TEXT        NOT NULL REFERENCES tenants(tenant_id) ON DELETE CASCADE,
    memory_type    TEXT        NOT NULL,
    text           TEXT        NOT NULL,
    original_text  TEXT        NOT NULL DEFAULT '',
    source         TEXT        NOT NULL DEFAULT '',
    confidence     REAL        NOT NULL DEFAULT 1.0,
    status         TEXT        NOT NULL DEFAULT 'approved',
    tags           TEXT[]      NOT NULL DEFAULT '{}',
    links          TEXT[]      NOT NULL DEFAULT '{}',
    embedding      vector(1536),    -- pgvector; NULL until embedded
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_memories_tenant_id
    ON memories (tenant_id);

CREATE INDEX IF NOT EXISTS idx_memories_tenant_type
    ON memories (tenant_id, memory_type);

-- Vector similarity index (IVFFlat, cosine)
CREATE INDEX IF NOT EXISTS idx_memories_embedding
    ON memories USING ivfflat (embedding vector_cosine_ops)
    WITH (lists = 100);

-- Full-text search
ALTER TABLE memories
    ADD COLUMN IF NOT EXISTS fts tsvector
    GENERATED ALWAYS AS (to_tsvector('english', coalesce(text, ''))) STORED;

CREATE INDEX IF NOT EXISTS idx_memories_fts
    ON memories USING gin (fts);

-- ── Style profiles ────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS style_profiles (
    tenant_id           TEXT        PRIMARY KEY REFERENCES tenants(tenant_id) ON DELETE CASCADE,
    preferred_language  TEXT        NOT NULL DEFAULT 'adaptive',
    script              TEXT        NOT NULL DEFAULT 'latin',
    formality           TEXT        NOT NULL DEFAULT 'casual',
    avg_message_length  REAL        NOT NULL DEFAULT 0.0,
    uses_lists          BOOLEAN     NOT NULL DEFAULT FALSE,
    uses_markdown       BOOLEAN     NOT NULL DEFAULT FALSE,
    code_switches       TEXT[]      NOT NULL DEFAULT '{}',
    sample_count        INTEGER     NOT NULL DEFAULT 0,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ── Graph ─────────────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS graph_nodes (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   TEXT        NOT NULL REFERENCES tenants(tenant_id) ON DELETE CASCADE,
    node_type   TEXT        NOT NULL,
    label       TEXT        NOT NULL,
    summary     TEXT        NOT NULL DEFAULT '',
    confidence  REAL        NOT NULL DEFAULT 1.0,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_graph_nodes_tenant
    ON graph_nodes (tenant_id);

CREATE TABLE IF NOT EXISTS graph_edges (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   TEXT        NOT NULL REFERENCES tenants(tenant_id) ON DELETE CASCADE,
    source      UUID        NOT NULL REFERENCES graph_nodes(id) ON DELETE CASCADE,
    target      UUID        NOT NULL REFERENCES graph_nodes(id) ON DELETE CASCADE,
    edge_type   TEXT        NOT NULL DEFAULT 'related_to',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_graph_edges_tenant
    ON graph_edges (tenant_id);
