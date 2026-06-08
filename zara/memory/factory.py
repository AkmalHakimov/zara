"""Memory platform composition for local and production storage backends."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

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
    connection: Any
    tenants: TenantService
    memory: MemoryService
    context: UserContextService
    language_style: LanguageStyleService

    def close(self) -> None:
        self.connection.close()

    def ping(self) -> None:
        if hasattr(self.connection, "connection"):
            with self.connection.connection() as conn:
                conn.execute("SELECT 1")
            return
        self.connection.execute("SELECT 1")


def _build_services(connection, tenant_repo, memory_repo, graph_repo, style_repo):
    extractor = None
    if os.getenv("OPENAI_API_KEY") or os.getenv("ANTHROPIC_API_KEY"):
        from zara.memory.extractor import LLMMemoryExtractor
        extractor = LLMMemoryExtractor()
    memory = MemoryService(memory_repo, graph_repo, extractor=extractor)
    language_style = LanguageStyleService(style_repo)
    return MemoryPlatform(
        connection=connection,
        tenants=TenantService(tenant_repo),
        memory=memory,
        context=UserContextService(memory, language_style),
        language_style=language_style,
    )


def create_sqlite_memory_platform(
    path: str | Path = ":memory:",
) -> MemoryPlatform:
    """Create the complete local service graph without exposing repositories."""
    connection = make_sqlite_connection(path)
    return _build_services(
        connection,
        SQLiteTenantRepository(connection),
        SQLiteMemoryRepository(connection),
        SQLiteGraphRepository(connection),
        SQLiteStyleRepository(connection),
    )


def create_postgres_memory_platform(database_url: str) -> MemoryPlatform:
    """Create the production service graph backed by a PostgreSQL pool."""
    from zara.storage.postgres_adapter import (
        PostgresGraphRepository,
        PostgresMemoryRepository,
        PostgresStyleRepository,
        PostgresTenantRepository,
        create_postgres_pool,
        initialize_postgres_schema,
    )

    pool = create_postgres_pool(
        database_url,
        min_size=int(os.getenv("POSTGRES_POOL_MIN_SIZE", "1")),
        max_size=int(os.getenv("POSTGRES_POOL_MAX_SIZE", "10")),
    )
    if os.getenv("MEMORY_AUTO_MIGRATE", "true").lower() == "true":
        initialize_postgres_schema(pool)
    return _build_services(
        pool,
        PostgresTenantRepository(pool),
        PostgresMemoryRepository(pool),
        PostgresGraphRepository(pool),
        PostgresStyleRepository(pool),
    )


def create_memory_platform() -> MemoryPlatform:
    """Create the configured memory platform."""
    backend = os.getenv("MEMORY_BACKEND", "sqlite").lower()
    if backend == "postgres":
        return create_postgres_memory_platform(os.getenv("MEMORY_DATABASE_URL", ""))
    if backend != "sqlite":
        raise ValueError(f"unsupported persistent MEMORY_BACKEND: {backend}")
    return create_sqlite_memory_platform(
        os.getenv("MEMORY_SQLITE_PATH", "./zara-memory.db")
    )
