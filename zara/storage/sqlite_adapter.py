"""
SQLite-backed repository implementations for local development and testing.

All tables include a tenant_id column with a NOT NULL constraint so tenant
isolation is enforced at the database level, not just in application logic.

Embeddings are stored as JSON-serialized float arrays. The PostgreSQL adapter
uses the same repository interface and stores embeddings as JSONB until a
dedicated vector retrieval path is introduced.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Generator, Optional

from zara.storage.base import (
    GraphEdge,
    GraphNode,
    MemoryRecord,
    StyleProfile,
)
from zara.tenancy.models import TenantRecord, validate_tenant_id


_DDL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS tenants (
    tenant_id          TEXT PRIMARY KEY,
    external_provider TEXT NOT NULL,
    external_id       TEXT NOT NULL,
    display_name      TEXT NOT NULL DEFAULT '',
    created_at        TEXT NOT NULL,
    metadata          TEXT NOT NULL DEFAULT '{}',
    UNIQUE (external_provider, external_id)
);

CREATE TABLE IF NOT EXISTS memories (
    id          TEXT    NOT NULL,
    tenant_id   TEXT    NOT NULL,
    memory_type TEXT    NOT NULL,
    text        TEXT    NOT NULL,
    original_text TEXT  NOT NULL DEFAULT '',
    source      TEXT    NOT NULL DEFAULT '',
    confidence  REAL    NOT NULL DEFAULT 1.0,
    status      TEXT    NOT NULL DEFAULT 'approved',
    tags        TEXT    NOT NULL DEFAULT '[]',
    links       TEXT    NOT NULL DEFAULT '[]',
    embedding   TEXT    NOT NULL DEFAULT '[]',
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL,
    PRIMARY KEY (tenant_id, id)
);

CREATE INDEX IF NOT EXISTS idx_memories_tenant
    ON memories (tenant_id);

CREATE INDEX IF NOT EXISTS idx_memories_tenant_type
    ON memories (tenant_id, memory_type);

CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts
    USING fts5(id UNINDEXED, tenant_id UNINDEXED, text, content=memories, content_rowid=rowid);

CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
    INSERT INTO memories_fts(rowid, id, tenant_id, text)
        VALUES (new.rowid, new.id, new.tenant_id, new.text);
END;

CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, id, tenant_id, text)
        VALUES ('delete', old.rowid, old.id, old.tenant_id, old.text);
END;

CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, id, tenant_id, text)
        VALUES ('delete', old.rowid, old.id, old.tenant_id, old.text);
    INSERT INTO memories_fts(rowid, id, tenant_id, text)
        VALUES (new.rowid, new.id, new.tenant_id, new.text);
END;

CREATE TABLE IF NOT EXISTS style_profiles (
    tenant_id           TEXT    PRIMARY KEY,
    preferred_language  TEXT    NOT NULL DEFAULT 'adaptive',
    script              TEXT    NOT NULL DEFAULT 'latin',
    formality           TEXT    NOT NULL DEFAULT 'casual',
    avg_message_length  REAL    NOT NULL DEFAULT 0.0,
    uses_lists          INTEGER NOT NULL DEFAULT 0,
    uses_markdown       INTEGER NOT NULL DEFAULT 0,
    code_switches       TEXT    NOT NULL DEFAULT '[]',
    sample_count        INTEGER NOT NULL DEFAULT 0,
    updated_at          TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS graph_nodes (
    id          TEXT    NOT NULL,
    tenant_id   TEXT    NOT NULL,
    node_type   TEXT    NOT NULL,
    label       TEXT    NOT NULL,
    summary     TEXT    NOT NULL DEFAULT '',
    confidence  REAL    NOT NULL DEFAULT 1.0,
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL,
    PRIMARY KEY (tenant_id, id)
);

CREATE INDEX IF NOT EXISTS idx_graph_nodes_tenant
    ON graph_nodes (tenant_id);

CREATE TABLE IF NOT EXISTS graph_edges (
    id          TEXT    NOT NULL,
    tenant_id   TEXT    NOT NULL,
    source      TEXT    NOT NULL,
    target      TEXT    NOT NULL,
    edge_type   TEXT    NOT NULL DEFAULT 'related_to',
    created_at  TEXT    NOT NULL,
    PRIMARY KEY (tenant_id, id)
);

CREATE INDEX IF NOT EXISTS idx_graph_edges_tenant
    ON graph_edges (tenant_id);
"""


def _now() -> str:
    return datetime.utcnow().isoformat()


def _parse_dt(s: str) -> datetime:
    try:
        return datetime.fromisoformat(s)
    except (ValueError, TypeError):
        return datetime.utcnow()


class SQLiteTenantRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def get(self, tenant_id: str) -> Optional[TenantRecord]:
        validate_tenant_id(tenant_id)
        row = self._conn.execute(
            "SELECT * FROM tenants WHERE tenant_id = ?", (tenant_id,)
        ).fetchone()
        return self._row_to_record(row) if row else None

    def find_by_external_identity(
        self,
        external_provider: str,
        external_id: str,
    ) -> Optional[TenantRecord]:
        if not external_provider or not external_id:
            raise ValueError("external_provider and external_id are required")
        row = self._conn.execute(
            """
            SELECT * FROM tenants
            WHERE external_provider = ? AND external_id = ?
            """,
            (external_provider, external_id),
        ).fetchone()
        return self._row_to_record(row) if row else None

    def save(self, tenant: TenantRecord) -> TenantRecord:
        validate_tenant_id(tenant.tenant_id)
        if not tenant.external_provider or not tenant.external_id:
            raise ValueError("external_provider and external_id are required")
        self._conn.execute(
            """
            INSERT INTO tenants
                (tenant_id, external_provider, external_id, display_name,
                 created_at, metadata)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(tenant_id) DO UPDATE SET
                display_name=excluded.display_name,
                metadata=excluded.metadata
            """,
            (
                tenant.tenant_id,
                tenant.external_provider,
                tenant.external_id,
                tenant.display_name,
                tenant.created_at.isoformat(),
                json.dumps(tenant.metadata),
            ),
        )
        self._conn.commit()
        return tenant

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> TenantRecord:
        data = dict(row)
        return TenantRecord(
            tenant_id=data["tenant_id"],
            external_provider=data["external_provider"],
            external_id=data["external_id"],
            display_name=data["display_name"],
            created_at=_parse_dt(data["created_at"]),
            metadata=json.loads(data.get("metadata") or "{}"),
        )


class SQLiteMemoryRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def save(self, record: MemoryRecord) -> MemoryRecord:
        validate_tenant_id(record.tenant_id)
        now = _now()
        record.updated_at = datetime.utcnow()
        if not record.id:
            record.id = str(uuid.uuid4())
        self._conn.execute(
            """
            INSERT INTO memories
                (id, tenant_id, memory_type, text, original_text, source,
                 confidence, status, tags, links, embedding, created_at, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(tenant_id, id) DO UPDATE SET
                text=excluded.text,
                original_text=excluded.original_text,
                confidence=excluded.confidence,
                status=excluded.status,
                tags=excluded.tags,
                links=excluded.links,
                embedding=excluded.embedding,
                updated_at=excluded.updated_at
            """,
            (
                record.id,
                record.tenant_id,
                record.memory_type,
                record.text,
                record.original_text,
                record.source,
                record.confidence,
                record.status,
                json.dumps(record.tags),
                json.dumps(record.links),
                json.dumps(record.embedding),
                record.created_at.isoformat() if record.created_at else now,
                now,
            ),
        )
        self._conn.commit()
        return record

    def find_by_tenant(
        self,
        tenant_id: str,
        *,
        memory_type: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 100,
    ) -> list[MemoryRecord]:
        validate_tenant_id(tenant_id)
        sql = "SELECT * FROM memories WHERE tenant_id = ?"
        params: list = [tenant_id]
        if memory_type:
            sql += " AND memory_type = ?"
            params.append(memory_type)
        if status:
            sql += " AND status = ?"
            params.append(status)
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        rows = self._conn.execute(sql, params).fetchall()
        return [self._row_to_record(r) for r in rows]

    def search(
        self,
        tenant_id: str,
        query: str,
        *,
        limit: int = 20,
    ) -> list[MemoryRecord]:
        validate_tenant_id(tenant_id)
        # FTS5 match — restrict to this tenant via the content column join
        sql = """
            SELECT m.* FROM memories m
            INNER JOIN memories_fts fts ON m.rowid = fts.rowid
            WHERE fts.memories_fts MATCH ?
              AND m.tenant_id = ?
            ORDER BY rank
            LIMIT ?
        """
        try:
            rows = self._conn.execute(sql, (query, tenant_id, limit)).fetchall()
            return [self._row_to_record(r) for r in rows]
        except sqlite3.OperationalError:
            # FTS table not populated yet; fall back to LIKE
            rows = self._conn.execute(
                "SELECT * FROM memories WHERE tenant_id=? AND text LIKE ? LIMIT ?",
                (tenant_id, f"%{query}%", limit),
            ).fetchall()
            return [self._row_to_record(r) for r in rows]

    def delete_by_tenant(self, tenant_id: str) -> int:
        validate_tenant_id(tenant_id)
        cur = self._conn.execute(
            "DELETE FROM memories WHERE tenant_id = ?", (tenant_id,)
        )
        self._conn.commit()
        return cur.rowcount

    def update_status(self, tenant_id: str, memory_id: str, status: str) -> bool:
        validate_tenant_id(tenant_id)
        cur = self._conn.execute(
            "UPDATE memories SET status=?, updated_at=? WHERE tenant_id=? AND id=?",
            (status, _now(), tenant_id, memory_id),
        )
        self._conn.commit()
        return cur.rowcount > 0

    def delete(self, tenant_id: str, memory_id: str) -> bool:
        validate_tenant_id(tenant_id)
        cur = self._conn.execute(
            "DELETE FROM memories WHERE tenant_id=? AND id=?",
            (tenant_id, memory_id),
        )
        self._conn.commit()
        return cur.rowcount > 0

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> MemoryRecord:
        d = dict(row)
        return MemoryRecord(
            id=d["id"],
            tenant_id=d["tenant_id"],
            memory_type=d["memory_type"],
            text=d["text"],
            original_text=d.get("original_text", ""),
            source=d.get("source", ""),
            confidence=d.get("confidence", 1.0),
            status=d.get("status", "approved"),
            tags=json.loads(d.get("tags") or "[]"),
            links=json.loads(d.get("links") or "[]"),
            embedding=json.loads(d.get("embedding") or "[]"),
            created_at=_parse_dt(d["created_at"]),
            updated_at=_parse_dt(d["updated_at"]),
        )


class SQLiteStyleRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def get(self, tenant_id: str) -> Optional[StyleProfile]:
        validate_tenant_id(tenant_id)
        row = self._conn.execute(
            "SELECT * FROM style_profiles WHERE tenant_id = ?", (tenant_id,)
        ).fetchone()
        if not row:
            return None
        d = dict(row)
        return StyleProfile(
            tenant_id=d["tenant_id"],
            preferred_language=d["preferred_language"],
            script=d["script"],
            formality=d["formality"],
            avg_message_length=d["avg_message_length"],
            uses_lists=bool(d["uses_lists"]),
            uses_markdown=bool(d["uses_markdown"]),
            code_switches=json.loads(d.get("code_switches") or "[]"),
            sample_count=d["sample_count"],
            updated_at=_parse_dt(d["updated_at"]),
        )

    def save(self, profile: StyleProfile) -> StyleProfile:
        validate_tenant_id(profile.tenant_id)
        profile.updated_at = datetime.utcnow()
        self._conn.execute(
            """
            INSERT INTO style_profiles
                (tenant_id, preferred_language, script, formality,
                 avg_message_length, uses_lists, uses_markdown,
                 code_switches, sample_count, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(tenant_id) DO UPDATE SET
                preferred_language=excluded.preferred_language,
                script=excluded.script,
                formality=excluded.formality,
                avg_message_length=excluded.avg_message_length,
                uses_lists=excluded.uses_lists,
                uses_markdown=excluded.uses_markdown,
                code_switches=excluded.code_switches,
                sample_count=excluded.sample_count,
                updated_at=excluded.updated_at
            """,
            (
                profile.tenant_id,
                profile.preferred_language,
                profile.script,
                profile.formality,
                profile.avg_message_length,
                int(profile.uses_lists),
                int(profile.uses_markdown),
                json.dumps(profile.code_switches),
                profile.sample_count,
                profile.updated_at.isoformat(),
            ),
        )
        self._conn.commit()
        return profile

    def delete(self, tenant_id: str) -> None:
        validate_tenant_id(tenant_id)
        self._conn.execute(
            "DELETE FROM style_profiles WHERE tenant_id = ?", (tenant_id,)
        )
        self._conn.commit()


class SQLiteGraphRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def upsert_node(self, node: GraphNode) -> GraphNode:
        validate_tenant_id(node.tenant_id)
        now = _now()
        node.updated_at = datetime.utcnow()
        self._conn.execute(
            """
            INSERT INTO graph_nodes
                (id, tenant_id, node_type, label, summary, confidence,
                 created_at, updated_at)
            VALUES (?,?,?,?,?,?,?,?)
            ON CONFLICT(tenant_id, id) DO UPDATE SET
                label=excluded.label,
                summary=excluded.summary,
                confidence=excluded.confidence,
                updated_at=excluded.updated_at
            """,
            (
                node.id,
                node.tenant_id,
                node.node_type,
                node.label,
                node.summary,
                node.confidence,
                node.created_at.isoformat() if node.created_at else now,
                now,
            ),
        )
        self._conn.commit()
        return node

    def upsert_edge(self, edge: GraphEdge) -> GraphEdge:
        validate_tenant_id(edge.tenant_id)
        now = _now()
        self._conn.execute(
            """
            INSERT INTO graph_edges
                (id, tenant_id, source, target, edge_type, created_at)
            VALUES (?,?,?,?,?,?)
            ON CONFLICT(tenant_id, id) DO NOTHING
            """,
            (
                edge.id,
                edge.tenant_id,
                edge.source,
                edge.target,
                edge.edge_type,
                edge.created_at.isoformat() if edge.created_at else now,
            ),
        )
        self._conn.commit()
        return edge

    def get_nodes(
        self,
        tenant_id: str,
        *,
        node_type: Optional[str] = None,
        limit: int = 300,
    ) -> list[GraphNode]:
        validate_tenant_id(tenant_id)
        sql = "SELECT * FROM graph_nodes WHERE tenant_id = ?"
        params: list = [tenant_id]
        if node_type:
            sql += " AND node_type = ?"
            params.append(node_type)
        sql += " ORDER BY updated_at DESC LIMIT ?"
        params.append(limit)
        rows = self._conn.execute(sql, params).fetchall()
        return [self._row_to_node(r) for r in rows]

    def get_edges(
        self,
        tenant_id: str,
        *,
        limit: int = 1000,
    ) -> list[GraphEdge]:
        validate_tenant_id(tenant_id)
        rows = self._conn.execute(
            "SELECT * FROM graph_edges WHERE tenant_id = ? LIMIT ?",
            (tenant_id, limit),
        ).fetchall()
        return [self._row_to_edge(r) for r in rows]

    def delete_by_tenant(self, tenant_id: str) -> int:
        validate_tenant_id(tenant_id)
        n = self._conn.execute(
            "DELETE FROM graph_nodes WHERE tenant_id = ?", (tenant_id,)
        ).rowcount
        self._conn.execute(
            "DELETE FROM graph_edges WHERE tenant_id = ?", (tenant_id,)
        )
        self._conn.commit()
        return n

    @staticmethod
    def _row_to_node(row: sqlite3.Row) -> GraphNode:
        d = dict(row)
        return GraphNode(
            id=d["id"],
            tenant_id=d["tenant_id"],
            node_type=d["node_type"],
            label=d["label"],
            summary=d.get("summary", ""),
            confidence=d.get("confidence", 1.0),
            created_at=_parse_dt(d["created_at"]),
            updated_at=_parse_dt(d["updated_at"]),
        )

    @staticmethod
    def _row_to_edge(row: sqlite3.Row) -> GraphEdge:
        d = dict(row)
        return GraphEdge(
            id=d["id"],
            tenant_id=d["tenant_id"],
            source=d["source"],
            target=d["target"],
            edge_type=d.get("edge_type", "related_to"),
            created_at=_parse_dt(d["created_at"]),
        )


# ── Factory ───────────────────────────────────────────────────────────────────

def make_sqlite_connection(path: str | Path = ":memory:") -> sqlite3.Connection:
    """
    Create and initialise a SQLite connection with all required tables.

    Pass ":memory:" for in-memory (test) use, or a file path for persistent
    local development.
    """
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(_DDL)
    return conn


@contextmanager
def sqlite_repos(
    path: str | Path = ":memory:",
) -> Generator[
    tuple[SQLiteMemoryRepository, SQLiteStyleRepository, SQLiteGraphRepository],
    None,
    None,
]:
    """Context manager yielding all three repositories sharing one connection."""
    conn = make_sqlite_connection(path)
    try:
        yield (
            SQLiteMemoryRepository(conn),
            SQLiteStyleRepository(conn),
            SQLiteGraphRepository(conn),
        )
    finally:
        conn.close()
