"""
Memory service protocol (structural interface) and fake adapter.

Agent 2 depends ONLY on this module — never on Agent 1's concrete storage
classes.  At runtime the real MemoryService / UserContextService from
zara.memory.services is injected via api/deps.py.  In tests the
FakeMemoryService and FakeContextService below are used instead.
"""
from __future__ import annotations

from typing import Optional, Protocol, runtime_checkable


# ── Protocols matching Agent 1's contracts ────────────────────────────────────

@runtime_checkable
class MemoryServiceProtocol(Protocol):
    def learn_exchange(
        self,
        tenant_id: str,
        user_message: str,
        assistant_message: str,
        source: str,
    ) -> dict: ...

    def list_memories(
        self,
        tenant_id: str,
        *,
        memory_type: Optional[str] = None,
        limit: int = 100,
    ) -> list[dict]: ...

    def graph(
        self,
        tenant_id: str,
        *,
        limit: int = 300,
    ) -> dict: ...

    def search_memories(self, tenant_id: str, query: str, *, limit: int = 20) -> list[dict]: ...
    def update_memory_status(self, tenant_id: str, memory_id: str, status: str) -> bool: ...
    def delete_memory(self, tenant_id: str, memory_id: str) -> bool: ...


@runtime_checkable
class ContextServiceProtocol(Protocol):
    def build_context(
        self,
        tenant_id: str,
        message: str,
        recent_messages: list[dict],
        token_budget: int = 4000,
    ) -> dict: ...


# ── In-memory fakes for tests ─────────────────────────────────────────────────

class FakeMemoryService:
    """Test double for MemoryServiceProtocol.  Never touches a real database."""

    def __init__(self) -> None:
        self._store: dict[str, list[dict]] = {}
        self._graphs: dict[str, dict] = {}

    def learn_exchange(
        self,
        tenant_id: str,
        user_message: str,
        assistant_message: str,
        source: str,
    ) -> dict:
        self._require(tenant_id)
        if len(f"{user_message} {assistant_message}".strip()) < 20:
            return {"entities": 0, "user_facts": 0, "tasks": 0, "events": 0}
        bucket = self._store.setdefault(tenant_id, [])
        bucket.append({
            "id": f"fake-{len(bucket)}",
            "tenant_id": tenant_id,
            "type": "fact",
            "text": user_message[:200],
            "source": source,
            "confidence": 0.8,
            "status": "approved",
            "tags": [],
            "links": [],
            "created_at": None,
        })
        return {"entities": 0, "user_facts": 1, "tasks": 0, "events": 0}

    def list_memories(
        self,
        tenant_id: str,
        *,
        memory_type: Optional[str] = None,
        limit: int = 100,
    ) -> list[dict]:
        self._require(tenant_id)
        items = self._store.get(tenant_id, [])
        if memory_type:
            items = [m for m in items if m["type"] == memory_type]
        return items[:limit]

    def graph(self, tenant_id: str, *, limit: int = 300) -> dict:
        self._require(tenant_id)
        return self._graphs.get(tenant_id, {"nodes": [], "edges": []})

    def search_memories(self, tenant_id: str, query: str, *, limit: int = 20) -> list[dict]:
        self._require(tenant_id)
        query_lower = query.lower()
        return [
            item for item in self._store.get(tenant_id, [])
            if query_lower in item.get("text", "").lower()
        ][:limit]

    def update_memory_status(self, tenant_id: str, memory_id: str, status: str) -> bool:
        self._require(tenant_id)
        for item in self._store.get(tenant_id, []):
            if item["id"] == memory_id:
                item["status"] = status
                return True
        return False

    def delete_memory(self, tenant_id: str, memory_id: str) -> bool:
        self._require(tenant_id)
        items = self._store.get(tenant_id, [])
        remaining = [item for item in items if item["id"] != memory_id]
        self._store[tenant_id] = remaining
        return len(remaining) != len(items)

    def _add_graph_node(self, tenant_id: str, node: dict) -> None:
        g = self._graphs.setdefault(tenant_id, {"nodes": [], "edges": []})
        g["nodes"].append(node)

    @staticmethod
    def _require(tenant_id: str) -> None:
        if not tenant_id:
            raise ValueError("tenant_id is required")


class FakeContextService:
    """Test double for ContextServiceProtocol."""

    def build_context(
        self,
        tenant_id: str,
        message: str,
        recent_messages: list[dict],
        token_budget: int = 4000,
    ) -> dict:
        if not tenant_id:
            raise ValueError("tenant_id is required")
        return {
            "profile": f"profile for {tenant_id}",
            "style": "casual; short response length.",
            "language": {
                "message_language": "en",
                "preferred_language": "en",
                "script": "latin",
            },
            "conversation_summary": " ".join(
                f"{m['role'].upper()}: {m.get('content','')[:80]}"
                for m in recent_messages[-4:]
            ),
            "memories": [],
            "context_text": f"[Profile]\nprofile for {tenant_id}",
            "sources": [],
        }
