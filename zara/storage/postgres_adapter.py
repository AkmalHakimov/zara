"""PostgreSQL repository implementations for production deployments."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from zara.storage.base import GraphEdge, GraphNode, MemoryRecord, StyleProfile
from zara.tenancy.models import TenantRecord, validate_tenant_id


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_json(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return default
    return value


def create_postgres_pool(database_url: str, *, min_size: int = 1, max_size: int = 10):
    """Create and open a psycopg connection pool without importing it locally."""
    if not database_url:
        raise ValueError("MEMORY_DATABASE_URL is required for PostgreSQL")
    try:
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool
    except ImportError as exc:
        raise RuntimeError(
            "PostgreSQL backend requires psycopg[binary] and psycopg_pool"
        ) from exc

    pool = ConnectionPool(
        conninfo=database_url,
        min_size=min_size,
        max_size=max_size,
        kwargs={"row_factory": dict_row},
        open=True,
    )
    pool.wait()
    return pool


def initialize_postgres_schema(pool, schema_path: Optional[Path] = None) -> None:
    path = schema_path or Path(__file__).with_name("postgres_schema.sql")
    ddl = path.read_text(encoding="utf-8")
    with pool.connection() as conn:
        conn.execute(ddl)


class PostgresTenantRepository:
    def __init__(self, pool) -> None:
        self._pool = pool

    def get(self, tenant_id: str) -> Optional[TenantRecord]:
        validate_tenant_id(tenant_id)
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT * FROM tenants WHERE tenant_id = %s", (tenant_id,)
            ).fetchone()
        return self._row_to_record(row) if row else None

    def find_by_external_identity(
        self, external_provider: str, external_id: str
    ) -> Optional[TenantRecord]:
        if not external_provider or not external_id:
            raise ValueError("external_provider and external_id are required")
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM tenants
                WHERE external_provider = %s AND external_id = %s
                """,
                (external_provider, external_id),
            ).fetchone()
        return self._row_to_record(row) if row else None

    def save(self, tenant: TenantRecord) -> TenantRecord:
        validate_tenant_id(tenant.tenant_id)
        with self._pool.connection() as conn:
            conn.execute(
                """
                INSERT INTO tenants
                    (tenant_id, external_provider, external_id, display_name,
                     created_at, metadata)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (tenant_id) DO UPDATE SET
                    display_name = EXCLUDED.display_name,
                    metadata = EXCLUDED.metadata
                """,
                (
                    tenant.tenant_id,
                    tenant.external_provider,
                    tenant.external_id,
                    tenant.display_name,
                    tenant.created_at,
                    json.dumps(tenant.metadata),
                ),
            )
        return tenant

    @staticmethod
    def _row_to_record(row: dict) -> TenantRecord:
        return TenantRecord(
            tenant_id=row["tenant_id"],
            external_provider=row["external_provider"],
            external_id=row["external_id"],
            display_name=row["display_name"],
            created_at=row["created_at"],
            metadata=_as_json(row.get("metadata"), {}),
        )


class PostgresMemoryRepository:
    def __init__(self, pool) -> None:
        self._pool = pool

    def save(self, record: MemoryRecord) -> MemoryRecord:
        validate_tenant_id(record.tenant_id)
        record.id = record.id or str(uuid.uuid4())
        record.updated_at = _utcnow()
        with self._pool.connection() as conn:
            conn.execute(
                """
                INSERT INTO memories
                    (id, tenant_id, memory_type, text, original_text, source,
                     confidence, status, tags, links, embedding, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (tenant_id, id) DO UPDATE SET
                    memory_type = EXCLUDED.memory_type,
                    text = EXCLUDED.text,
                    original_text = EXCLUDED.original_text,
                    source = EXCLUDED.source,
                    confidence = EXCLUDED.confidence,
                    status = EXCLUDED.status,
                    tags = EXCLUDED.tags,
                    links = EXCLUDED.links,
                    embedding = EXCLUDED.embedding,
                    updated_at = EXCLUDED.updated_at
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
                    record.tags,
                    record.links,
                    json.dumps(record.embedding),
                    record.created_at,
                    record.updated_at,
                ),
            )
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
        clauses = ["tenant_id = %s"]
        params: list[Any] = [tenant_id]
        if memory_type:
            clauses.append("memory_type = %s")
            params.append(memory_type)
        if status:
            clauses.append("status = %s")
            params.append(status)
        params.append(limit)
        sql = (
            "SELECT * FROM memories WHERE "
            + " AND ".join(clauses)
            + " ORDER BY created_at DESC LIMIT %s"
        )
        with self._pool.connection() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_record(row) for row in rows]

    def search(self, tenant_id: str, query: str, *, limit: int = 20) -> list[MemoryRecord]:
        validate_tenant_id(tenant_id)
        with self._pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT *, ts_rank(search_vector, plainto_tsquery('simple', %s)) AS rank
                FROM memories
                WHERE tenant_id = %s
                  AND search_vector @@ plainto_tsquery('simple', %s)
                ORDER BY rank DESC, created_at DESC
                LIMIT %s
                """,
                (query, tenant_id, query, limit),
            ).fetchall()
            if not rows:
                rows = conn.execute(
                    """
                    SELECT * FROM memories
                    WHERE tenant_id = %s AND text ILIKE %s
                    ORDER BY created_at DESC LIMIT %s
                    """,
                    (tenant_id, f"%{query}%", limit),
                ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def delete_by_tenant(self, tenant_id: str) -> int:
        validate_tenant_id(tenant_id)
        with self._pool.connection() as conn:
            return conn.execute(
                "DELETE FROM memories WHERE tenant_id = %s", (tenant_id,)
            ).rowcount

    def update_status(self, tenant_id: str, memory_id: str, status: str) -> bool:
        validate_tenant_id(tenant_id)
        with self._pool.connection() as conn:
            count = conn.execute(
                """
                UPDATE memories SET status = %s, updated_at = now()
                WHERE tenant_id = %s AND id = %s
                """,
                (status, tenant_id, memory_id),
            ).rowcount
        return count > 0

    def delete(self, tenant_id: str, memory_id: str) -> bool:
        validate_tenant_id(tenant_id)
        with self._pool.connection() as conn:
            count = conn.execute(
                "DELETE FROM memories WHERE tenant_id = %s AND id = %s",
                (tenant_id, memory_id),
            ).rowcount
        return count > 0

    @staticmethod
    def _row_to_record(row: dict) -> MemoryRecord:
        return MemoryRecord(
            id=str(row["id"]),
            tenant_id=row["tenant_id"],
            memory_type=row["memory_type"],
            text=row["text"],
            original_text=row.get("original_text", ""),
            source=row.get("source", ""),
            confidence=row.get("confidence", 1.0),
            status=row.get("status", "approved"),
            tags=list(row.get("tags") or []),
            links=list(row.get("links") or []),
            embedding=list(_as_json(row.get("embedding"), [])),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


class PostgresStyleRepository:
    def __init__(self, pool) -> None:
        self._pool = pool

    def get(self, tenant_id: str) -> Optional[StyleProfile]:
        validate_tenant_id(tenant_id)
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT * FROM style_profiles WHERE tenant_id = %s", (tenant_id,)
            ).fetchone()
        if not row:
            return None
        return StyleProfile(
            tenant_id=row["tenant_id"],
            preferred_language=row["preferred_language"],
            script=row["script"],
            formality=row["formality"],
            avg_message_length=row["avg_message_length"],
            uses_lists=row["uses_lists"],
            uses_markdown=row["uses_markdown"],
            code_switches=list(row.get("code_switches") or []),
            sample_count=row["sample_count"],
            updated_at=row["updated_at"],
        )

    def save(self, profile: StyleProfile) -> StyleProfile:
        validate_tenant_id(profile.tenant_id)
        profile.updated_at = _utcnow()
        with self._pool.connection() as conn:
            conn.execute(
                """
                INSERT INTO style_profiles
                    (tenant_id, preferred_language, script, formality,
                     avg_message_length, uses_lists, uses_markdown,
                     code_switches, sample_count, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (tenant_id) DO UPDATE SET
                    preferred_language = EXCLUDED.preferred_language,
                    script = EXCLUDED.script,
                    formality = EXCLUDED.formality,
                    avg_message_length = EXCLUDED.avg_message_length,
                    uses_lists = EXCLUDED.uses_lists,
                    uses_markdown = EXCLUDED.uses_markdown,
                    code_switches = EXCLUDED.code_switches,
                    sample_count = EXCLUDED.sample_count,
                    updated_at = EXCLUDED.updated_at
                """,
                (
                    profile.tenant_id,
                    profile.preferred_language,
                    profile.script,
                    profile.formality,
                    profile.avg_message_length,
                    profile.uses_lists,
                    profile.uses_markdown,
                    profile.code_switches,
                    profile.sample_count,
                    profile.updated_at,
                ),
            )
        return profile

    def delete(self, tenant_id: str) -> None:
        validate_tenant_id(tenant_id)
        with self._pool.connection() as conn:
            conn.execute("DELETE FROM style_profiles WHERE tenant_id = %s", (tenant_id,))


class PostgresGraphRepository:
    def __init__(self, pool) -> None:
        self._pool = pool

    def upsert_node(self, node: GraphNode) -> GraphNode:
        validate_tenant_id(node.tenant_id)
        node.updated_at = _utcnow()
        with self._pool.connection() as conn:
            conn.execute(
                """
                INSERT INTO graph_nodes
                    (id, tenant_id, node_type, label, summary, confidence,
                     created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (tenant_id, id) DO UPDATE SET
                    node_type = EXCLUDED.node_type,
                    label = EXCLUDED.label,
                    summary = EXCLUDED.summary,
                    confidence = EXCLUDED.confidence,
                    updated_at = EXCLUDED.updated_at
                """,
                (
                    node.id,
                    node.tenant_id,
                    node.node_type,
                    node.label,
                    node.summary,
                    node.confidence,
                    node.created_at,
                    node.updated_at,
                ),
            )
        return node

    def upsert_edge(self, edge: GraphEdge) -> GraphEdge:
        validate_tenant_id(edge.tenant_id)
        with self._pool.connection() as conn:
            conn.execute(
                """
                INSERT INTO graph_edges
                    (id, tenant_id, source, target, edge_type, created_at)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (tenant_id, id) DO UPDATE SET
                    source = EXCLUDED.source,
                    target = EXCLUDED.target,
                    edge_type = EXCLUDED.edge_type
                """,
                (
                    edge.id,
                    edge.tenant_id,
                    edge.source,
                    edge.target,
                    edge.edge_type,
                    edge.created_at,
                ),
            )
        return edge

    def get_nodes(
        self, tenant_id: str, *, node_type: Optional[str] = None, limit: int = 300
    ) -> list[GraphNode]:
        validate_tenant_id(tenant_id)
        params: list[Any] = [tenant_id]
        sql = "SELECT * FROM graph_nodes WHERE tenant_id = %s"
        if node_type:
            sql += " AND node_type = %s"
            params.append(node_type)
        sql += " ORDER BY updated_at DESC LIMIT %s"
        params.append(limit)
        with self._pool.connection() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_node(row) for row in rows]

    def get_edges(self, tenant_id: str, *, limit: int = 1000) -> list[GraphEdge]:
        validate_tenant_id(tenant_id)
        with self._pool.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM graph_edges WHERE tenant_id = %s LIMIT %s",
                (tenant_id, limit),
            ).fetchall()
        return [self._row_to_edge(row) for row in rows]

    def delete_by_tenant(self, tenant_id: str) -> int:
        validate_tenant_id(tenant_id)
        with self._pool.connection() as conn:
            conn.execute("DELETE FROM graph_edges WHERE tenant_id = %s", (tenant_id,))
            return conn.execute(
                "DELETE FROM graph_nodes WHERE tenant_id = %s", (tenant_id,)
            ).rowcount

    @staticmethod
    def _row_to_node(row: dict) -> GraphNode:
        return GraphNode(
            id=str(row["id"]),
            tenant_id=row["tenant_id"],
            node_type=row["node_type"],
            label=row["label"],
            summary=row.get("summary", ""),
            confidence=row.get("confidence", 1.0),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _row_to_edge(row: dict) -> GraphEdge:
        return GraphEdge(
            id=str(row["id"]),
            tenant_id=row["tenant_id"],
            source=str(row["source"]),
            target=str(row["target"]),
            edge_type=row.get("edge_type", "related_to"),
            created_at=row["created_at"],
        )
