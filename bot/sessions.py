"""
Durable per-tenant conversation session storage.

SQLite is used locally. PostgreSQL is used in production and provides a
cross-process advisory lock for each tenant turn.

Sequential turn enforcement:
  acquire_turn(tenant_id) returns a context manager that holds an asyncio.Lock
  per tenant.  Different tenants run concurrently; the same tenant is serialised.
"""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional, Protocol

_DEFAULT_DB = Path("./zara-sessions.db")
_HISTORY_MAX = 20  # max messages kept per tenant (10 exchanges)


_DDL = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS sessions (
    tenant_id   TEXT    PRIMARY KEY,
    history     TEXT    NOT NULL DEFAULT '[]',
    updated_at  TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS pending_actions (
    action_id   TEXT PRIMARY KEY,
    tenant_id  TEXT NOT NULL,
    payload    TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_pending_actions_tenant
    ON pending_actions (tenant_id);
"""


class SessionStore:
    """SQLite-backed conversation history per tenant."""

    def __init__(self, db_path: str | Path = _DEFAULT_DB) -> None:
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_DDL)
        self._cache: dict[str, list] = {}

    def get_history(self, tenant_id: str) -> list[dict]:
        if tenant_id in self._cache:
            return list(self._cache[tenant_id])
        row = self._conn.execute(
            "SELECT history FROM sessions WHERE tenant_id = ?", (tenant_id,)
        ).fetchone()
        if row:
            history = json.loads(row["history"])
        else:
            history = []
        self._cache[tenant_id] = history
        return list(history)

    def append_turn(
        self,
        tenant_id: str,
        user_message: str,
        assistant_message: str,
    ) -> None:
        history = self._cache.get(tenant_id) or self.get_history(tenant_id)
        history.append({"role": "user", "content": user_message})
        history.append({"role": "assistant", "content": assistant_message})
        if len(history) > _HISTORY_MAX:
            history = history[-_HISTORY_MAX:]
        self._cache[tenant_id] = history
        self._conn.execute(
            """
            INSERT INTO sessions (tenant_id, history, updated_at)
            VALUES (?, ?, datetime('now'))
            ON CONFLICT(tenant_id) DO UPDATE SET
                history=excluded.history,
                updated_at=excluded.updated_at
            """,
            (tenant_id, json.dumps(history)),
        )
        self._conn.commit()

    def clear(self, tenant_id: str) -> None:
        self._cache.pop(tenant_id, None)
        self._conn.execute(
            "DELETE FROM sessions WHERE tenant_id = ?", (tenant_id,)
        )
        self._conn.commit()

    def store_pending(self, tenant_id: str, payload: dict) -> str:
        action_id = uuid.uuid4().hex[:20]
        self._conn.execute(
            """
            INSERT INTO pending_actions (action_id, tenant_id, payload)
            VALUES (?, ?, ?)
            """,
            (action_id, tenant_id, json.dumps(payload)),
        )
        self._conn.commit()
        return action_id

    def pop_pending(self, tenant_id: str, action_id: str) -> Optional[dict]:
        row = self._conn.execute(
            """
            SELECT payload FROM pending_actions
            WHERE action_id = ? AND tenant_id = ?
            """,
            (action_id, tenant_id),
        ).fetchone()
        if not row:
            return None
        self._conn.execute(
            "DELETE FROM pending_actions WHERE action_id = ? AND tenant_id = ?",
            (action_id, tenant_id),
        )
        self._conn.commit()
        return json.loads(row["payload"])

    def close(self) -> None:
        self._conn.close()


class PostgresSessionStore:
    """PostgreSQL-backed history shared by API and bot processes."""

    def __init__(self, database_url: str) -> None:
        from zara.storage.postgres_adapter import (
            create_postgres_pool,
            initialize_postgres_schema,
        )

        self._pool = create_postgres_pool(
            database_url,
            min_size=int(os.getenv("POSTGRES_POOL_MIN_SIZE", "1")),
            max_size=int(os.getenv("POSTGRES_POOL_MAX_SIZE", "10")),
        )
        if os.getenv("MEMORY_AUTO_MIGRATE", "true").lower() == "true":
            initialize_postgres_schema(self._pool)

    def get_history(self, tenant_id: str) -> list[dict]:
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT history FROM sessions WHERE tenant_id = %s", (tenant_id,)
            ).fetchone()
        if not row:
            return []
        history = row["history"]
        if isinstance(history, str):
            history = json.loads(history)
        return list(history)

    def append_turn(
        self,
        tenant_id: str,
        user_message: str,
        assistant_message: str,
    ) -> None:
        history = self.get_history(tenant_id)
        history.extend([
            {"role": "user", "content": user_message},
            {"role": "assistant", "content": assistant_message},
        ])
        history = history[-_HISTORY_MAX:]
        with self._pool.connection() as conn:
            conn.execute(
                """
                INSERT INTO sessions (tenant_id, history, updated_at)
                VALUES (%s, %s, now())
                ON CONFLICT (tenant_id) DO UPDATE SET
                    history = EXCLUDED.history,
                    updated_at = EXCLUDED.updated_at
                """,
                (tenant_id, json.dumps(history)),
            )

    def clear(self, tenant_id: str) -> None:
        with self._pool.connection() as conn:
            conn.execute("DELETE FROM sessions WHERE tenant_id = %s", (tenant_id,))

    def store_pending(self, tenant_id: str, payload: dict) -> str:
        action_id = uuid.uuid4().hex[:20]
        with self._pool.connection() as conn:
            conn.execute(
                """
                INSERT INTO pending_actions (action_id, tenant_id, payload)
                VALUES (%s, %s, %s)
                """,
                (action_id, tenant_id, json.dumps(payload)),
            )
        return action_id

    def pop_pending(self, tenant_id: str, action_id: str) -> Optional[dict]:
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                DELETE FROM pending_actions
                WHERE action_id = %s AND tenant_id = %s
                RETURNING payload
                """,
                (action_id, tenant_id),
            ).fetchone()
        if not row:
            return None
        payload = row["payload"]
        return json.loads(payload) if isinstance(payload, str) else dict(payload)

    def acquire_connection(self):
        return self._pool.getconn()

    def release_connection(self, conn) -> None:
        self._pool.putconn(conn)

    def close(self) -> None:
        self._pool.close()


# ── In-memory test adapter ────────────────────────────────────────────────────

class InMemorySessionStore:
    """Pure in-memory session store — for tests only."""

    def __init__(self) -> None:
        self._store: dict[str, list] = {}

    def get_history(self, tenant_id: str) -> list[dict]:
        return list(self._store.get(tenant_id, []))

    def append_turn(self, tenant_id: str, user_message: str, assistant_message: str) -> None:
        history = self._store.get(tenant_id, [])
        history = history + [
            {"role": "user", "content": user_message},
            {"role": "assistant", "content": assistant_message},
        ]
        if len(history) > _HISTORY_MAX:
            history = history[-_HISTORY_MAX:]
        self._store[tenant_id] = history

    def clear(self, tenant_id: str) -> None:
        self._store.pop(tenant_id, None)

    def store_pending(self, tenant_id: str, payload: dict) -> str:
        if not hasattr(self, "_pending"):
            self._pending = {}
        action_id = uuid.uuid4().hex[:20]
        self._pending[(tenant_id, action_id)] = payload
        return action_id

    def pop_pending(self, tenant_id: str, action_id: str) -> Optional[dict]:
        if not hasattr(self, "_pending"):
            return None
        return self._pending.pop((tenant_id, action_id), None)

    def close(self) -> None:
        pass


# ── Per-tenant sequential turn locking ───────────────────────────────────────

class SessionStoreProtocol(Protocol):
    def get_history(self, tenant_id: str) -> list[dict]: ...
    def append_turn(
        self, tenant_id: str, user_message: str, assistant_message: str
    ) -> None: ...
    def clear(self, tenant_id: str) -> None: ...
    def store_pending(self, tenant_id: str, payload: dict) -> str: ...
    def pop_pending(self, tenant_id: str, action_id: str) -> Optional[dict]: ...
    def close(self) -> None: ...


_tenant_locks: dict[str, asyncio.Lock] = {}
_locks_guard = asyncio.Lock()


async def _get_tenant_lock(tenant_id: str) -> asyncio.Lock:
    """Return (creating if necessary) the per-tenant asyncio.Lock."""
    if tenant_id not in _tenant_locks:
        async with _locks_guard:
            if tenant_id not in _tenant_locks:
                _tenant_locks[tenant_id] = asyncio.Lock()
    return _tenant_locks[tenant_id]


@asynccontextmanager
async def acquire_turn(tenant_id: str):
    """
    Async context manager that ensures at most one active turn per tenant.
    Different tenants run concurrently; the same tenant is serialised.
    """
    lock = await _get_tenant_lock(tenant_id)
    async with lock:
        store = get_session_store()
        if not isinstance(store, PostgresSessionStore):
            yield
            return

        conn = await asyncio.to_thread(store.acquire_connection)
        try:
            await asyncio.to_thread(
                conn.execute,
                "SELECT pg_advisory_lock(hashtextextended(%s, 0))",
                (tenant_id,),
            )
            yield
        finally:
            try:
                await asyncio.to_thread(
                    conn.execute,
                    "SELECT pg_advisory_unlock(hashtextextended(%s, 0))",
                    (tenant_id,),
                )
            finally:
                await asyncio.to_thread(store.release_connection, conn)


# ── Singleton for production use ──────────────────────────────────────────────

_store: Optional[SessionStoreProtocol] = None
_store_key: Optional[tuple[str, str]] = None


def get_session_store(
    db_path: str | Path | None = None,
) -> SessionStoreProtocol:
    global _store, _store_key
    backend = os.getenv("SESSION_BACKEND", os.getenv("MEMORY_BACKEND", "sqlite")).lower()
    if backend == "postgres":
        location = os.getenv("SESSION_DATABASE_URL") or os.getenv("MEMORY_DATABASE_URL", "")
        if not location:
            raise ValueError("SESSION_DATABASE_URL or MEMORY_DATABASE_URL is required")
    else:
        backend = "sqlite"
        location = str(db_path or os.getenv("SESSION_SQLITE_PATH", _DEFAULT_DB))

    key = (backend, location)
    if _store is None or _store_key != key:
        if _store is not None:
            _store.close()
        _store = (
            PostgresSessionStore(location)
            if backend == "postgres"
            else SessionStore(location)
        )
        _store_key = key
    return _store


def close_session_store() -> None:
    global _store, _store_key
    if _store is not None:
        _store.close()
    _store = None
    _store_key = None
