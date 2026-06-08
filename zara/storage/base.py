"""
Repository protocols and shared domain types for multi-tenant storage.

All methods require an explicit tenant_id.  Implementations that omit the
parameter entirely (e.g. old single-user vault) must be wrapped in a
LegacyAdapter that supplies a fixed "legacy" tenant_id.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional, Protocol, runtime_checkable

from zara.tenancy.models import TenantRecord


# ── Domain types ─────────────────────────────────────────────────────────────

@dataclass
class MemoryRecord:
    tenant_id: str
    memory_type: str           # matches MemoryType enum values
    text: str
    source: str = ""
    confidence: float = 1.0
    status: str = "approved"   # approved | pending | rejected | noise
    original_text: str = ""    # multilingual original before any normalization
    tags: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    embedding: list[float] = field(default_factory=list)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)


@dataclass
class StyleProfile:
    tenant_id: str
    preferred_language: str = "adaptive"   # uz|ru|en|adaptive
    script: str = "latin"                  # latin|cyrillic|mixed
    formality: str = "casual"              # formal|casual|mixed
    avg_message_length: float = 0.0
    uses_lists: bool = False
    uses_markdown: bool = False
    code_switches: list[str] = field(default_factory=list)
    sample_count: int = 0
    updated_at: datetime = field(default_factory=datetime.utcnow)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tenant_id": self.tenant_id,
            "preferred_language": self.preferred_language,
            "script": self.script,
            "formality": self.formality,
            "avg_message_length": self.avg_message_length,
            "uses_lists": self.uses_lists,
            "uses_markdown": self.uses_markdown,
            "code_switches": self.code_switches,
            "sample_count": self.sample_count,
            "updated_at": self.updated_at.isoformat(),
        }


@dataclass
class GraphNode:
    id: str
    tenant_id: str
    node_type: str    # person|project|preference|task|decision|event|fact
    label: str
    summary: str = ""
    confidence: float = 1.0
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.node_type,
            "label": self.label,
            "summary": self.summary,
            "confidence": self.confidence,
            "updated_at": self.updated_at.isoformat(),
        }


@dataclass
class GraphEdge:
    id: str
    tenant_id: str
    source: str
    target: str
    edge_type: str = "related_to"
    created_at: datetime = field(default_factory=datetime.utcnow)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "source": self.source,
            "target": self.target,
            "type": self.edge_type,
        }


# ── Repository protocols ─────────────────────────────────────────────────────

@runtime_checkable
class TenantRepository(Protocol):
    def get(self, tenant_id: str) -> Optional[TenantRecord]: ...

    def find_by_external_identity(
        self,
        external_provider: str,
        external_id: str,
    ) -> Optional[TenantRecord]: ...

    def save(self, tenant: TenantRecord) -> TenantRecord: ...


@runtime_checkable
class MemoryRepository(Protocol):
    def save(self, record: MemoryRecord) -> MemoryRecord: ...

    def find_by_tenant(
        self,
        tenant_id: str,
        *,
        memory_type: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 100,
    ) -> list[MemoryRecord]: ...

    def search(
        self,
        tenant_id: str,
        query: str,
        *,
        limit: int = 20,
    ) -> list[MemoryRecord]: ...

    def delete_by_tenant(self, tenant_id: str) -> int: ...
    def update_status(self, tenant_id: str, memory_id: str, status: str) -> bool: ...
    def delete(self, tenant_id: str, memory_id: str) -> bool: ...


@runtime_checkable
class StyleRepository(Protocol):
    def get(self, tenant_id: str) -> Optional[StyleProfile]: ...
    def save(self, profile: StyleProfile) -> StyleProfile: ...
    def delete(self, tenant_id: str) -> None: ...


@runtime_checkable
class GraphRepository(Protocol):
    def upsert_node(self, node: GraphNode) -> GraphNode: ...
    def upsert_edge(self, edge: GraphEdge) -> GraphEdge: ...

    def get_nodes(
        self,
        tenant_id: str,
        *,
        node_type: Optional[str] = None,
        limit: int = 300,
    ) -> list[GraphNode]: ...

    def get_edges(
        self,
        tenant_id: str,
        *,
        limit: int = 1000,
    ) -> list[GraphEdge]: ...

    def delete_by_tenant(self, tenant_id: str) -> int: ...
