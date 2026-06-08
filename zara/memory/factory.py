"""Public local-development factory for the memory platform services."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from zara.intelligence import LanguageStyleService
from zara.memory.services import MemoryService, UserContextService
from zara.storage.sqlite_adapter import (
    SQLiteGraphRepository,
    SQLiteMemoryRepository,
    SQLiteStyleRepository,
    SQLiteTenantRepository,
    make_sqlite_connection,
)
from zara.tenancy import TenantService


@dataclass
class MemoryPlatform:
    connection: sqlite3.Connection
    tenants: TenantService
    memory: MemoryService
    context: UserContextService
    language_style: LanguageStyleService

    def close(self) -> None:
        self.connection.close()


def create_sqlite_memory_platform(
    path: str | Path = ":memory:",
) -> MemoryPlatform:
    """Create the complete local service graph without exposing repositories."""
    connection = make_sqlite_connection(path)
    memory = MemoryService(
        SQLiteMemoryRepository(connection),
        SQLiteGraphRepository(connection),
    )
    language_style = LanguageStyleService(SQLiteStyleRepository(connection))
    return MemoryPlatform(
        connection=connection,
        tenants=TenantService(SQLiteTenantRepository(connection)),
        memory=memory,
        context=UserContextService(memory, language_style),
        language_style=language_style,
    )
