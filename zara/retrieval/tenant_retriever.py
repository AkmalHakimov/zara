"""
Tenant-aware retrieval wrapper.

Wraps the existing HybridRetriever with a tenant_id guard so that legacy
retrieval paths cannot return cross-tenant results when operating on a
shared store.

For the SQLite adapter, tenant filtering is enforced in the SQL query itself
(see sqlite_adapter.py), so this wrapper is an additional defence-in-depth
layer.
"""
from __future__ import annotations

from typing import Optional

from zara.tenancy.models import validate_tenant_id


class TenantRetriever:
    """
    Wraps any object with a `.search(tenant_id, query, ...)` method and
    enforces that the caller provides a valid tenant_id before delegating.
    """

    def __init__(self, inner_repo) -> None:
        self._repo = inner_repo

    def search(
        self,
        tenant_id: str,
        query: str,
        *,
        limit: int = 20,
    ) -> list:
        validate_tenant_id(tenant_id)
        return self._repo.search(tenant_id, query, limit=limit)

    def find_by_tenant(
        self,
        tenant_id: str,
        *,
        memory_type: Optional[str] = None,
        limit: int = 100,
    ) -> list:
        validate_tenant_id(tenant_id)
        return self._repo.find_by_tenant(
            tenant_id,
            memory_type=memory_type,
            limit=limit,
        )
