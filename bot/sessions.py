"""
Durable per-tenant conversation session storage backed by SQLite.

Stores and retrieves the recent conversation history so restarts or crashes
do not lose context.  An in-memory dictionary is used as a fast read-through
cache; writes go to SQLite immediately.

Sequential turn enforcement:
  acquire_turn(tenant_id) returns a context manager that holds an asyncio.Lock
  per tenant.  Different tenants run concurrently; the same tenant is serialised.
"""
from __future__ import annotations

import asyncio
import json
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

_DEFAULT_DB = Path("./zara-sessions.db")
_HISTORY_MAX = 20  # max messages kept per tenant (10 exchanges)


_DDL = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS sessions (
    tenant_id   TEXT    PRIMARY KEY,
    history     TEXT    NOT NULL DEFAULT '[]',
    updated_at  TEXT    NOT NULL DEFAULT (datetime('now'))
);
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

    def close(self) -> None:
        self._conn.close()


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

    def close(self) -> None:
        pass


# ── Per-tenant sequential turn locking ───────────────────────────────────────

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
        yield


# ── Singleton for production use ──────────────────────────────────────────────

_store: Optional[SessionStore] = None


def get_session_store(db_path: str | Path = _DEFAULT_DB) -> SessionStore:
    global _store
    if _store is None:
        _store = SessionStore(db_path)
    return _store
