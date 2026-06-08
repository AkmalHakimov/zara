"""
Public service interfaces for multi-tenant memory operations.

These are the primary integration points for Agent 2 (Telegram product).
All methods require an explicit tenant_id.

Dependency injection:
  - Pass repository implementations at construction time.
  - No concrete storage class is imported here.
  - Tests inject SQLite adapters; production injects PostgreSQL adapters.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from zara.storage.base import GraphEdge, GraphNode, MemoryRecord
from zara.tenancy.models import validate_tenant_id


# ── MemoryService ─────────────────────────────────────────────────────────────

class MemoryService:
    """
    Tenant-scoped memory persistence and graph projection.

    Required by Agent 2's integration contract.
    """

    def __init__(
        self,
        memory_repo,   # MemoryRepository
        graph_repo,    # GraphRepository
        extractor=None,  # optional LLM extractor; skipped in tests
    ) -> None:
        self._mem = memory_repo
        self._graph = graph_repo
        self._extractor = extractor

    # ── Public contract ───────────────────────────────────────────────────────

    def learn_exchange(
        self,
        tenant_id: str,
        user_message: str,
        assistant_message: str,
        source: str,
    ) -> dict:
        """
        Extract and persist memories from one conversation exchange.

        Returns counts of what was saved:
        {"entities": int, "user_facts": int, "tasks": int, "events": int}
        """
        validate_tenant_id(tenant_id)
        saved = {"entities": 0, "user_facts": 0, "tasks": 0, "events": 0}

        combined = f"{user_message} {assistant_message}"
        if len(combined.strip()) < 20:
            return saved

        if self._extractor is not None:
            try:
                extracted = self._extractor.extract(
                    tenant_id=tenant_id,
                    user_message=user_message,
                    assistant_message=assistant_message,
                    source=source,
                )
                for item in extracted:
                    self._save_extracted_item(tenant_id, item, source)
                    cat = item.get("category", "entities")
                    if cat in saved:
                        saved[cat] += 1
                    else:
                        saved["entities"] += 1
                return saved
            except Exception:
                pass

        # Fallback: store the raw exchange as a single fact
        record = MemoryRecord(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            memory_type="fact",
            text=f"User: {user_message[:300]}\nAssistant: {assistant_message[:300]}",
            original_text=f"{user_message}\n{assistant_message}",
            source=source,
            confidence=0.7,
            status="pending",
        )
        self._mem.save(record)
        saved["user_facts"] += 1
        return saved

    def list_memories(
        self,
        tenant_id: str,
        *,
        memory_type: Optional[str] = None,
        limit: int = 100,
    ) -> list[dict]:
        """Return serialised memories for the tenant."""
        validate_tenant_id(tenant_id)
        records = self._mem.find_by_tenant(
            tenant_id,
            memory_type=memory_type,
            limit=limit,
        )
        return [self._record_to_dict(r) for r in records]

    def search_memories(
        self,
        tenant_id: str,
        query: str,
        *,
        limit: int = 20,
    ) -> list[dict]:
        """Return tenant-scoped memories relevant to a text query."""
        validate_tenant_id(tenant_id)
        try:
            records = self._mem.search(tenant_id, query, limit=limit)
        except Exception:
            records = self._mem.find_by_tenant(tenant_id, limit=limit)
        return [self._record_to_dict(r) for r in records]

    def update_memory_status(self, tenant_id: str, memory_id: str, status: str) -> bool:
        validate_tenant_id(tenant_id)
        if status not in {"approved", "pending", "rejected"}:
            raise ValueError("invalid memory status")
        return self._mem.update_status(tenant_id, memory_id, status)

    def delete_memory(self, tenant_id: str, memory_id: str) -> bool:
        validate_tenant_id(tenant_id)
        return self._mem.delete(tenant_id, memory_id)

    def graph(
        self,
        tenant_id: str,
        *,
        limit: int = 300,
    ) -> dict:
        """
        Return graph projection for the tenant.

        Shape:
        {
          "nodes": [{"id", "type", "label", "summary", "confidence", "updated_at"}],
          "edges": [{"id", "source", "target", "type"}]
        }
        """
        validate_tenant_id(tenant_id)
        nodes = self._graph.get_nodes(tenant_id, limit=limit)
        edges = self._graph.get_edges(tenant_id, limit=limit * 3)
        node_ids = {n.id for n in nodes}
        # Only return edges whose both endpoints are in the node set
        filtered_edges = [e for e in edges if e.source in node_ids and e.target in node_ids]
        return {
            "nodes": [n.to_dict() for n in nodes],
            "edges": [e.to_dict() for e in filtered_edges],
        }

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _save_extracted_item(
        self,
        tenant_id: str,
        item: dict,
        source: str,
    ) -> None:
        text = (item.get("text") or item.get("name") or "").strip()
        if not text:
            return

        category = item.get("category", "fact")
        confidence = float(item.get("confidence", 0.8))

        record = MemoryRecord(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            memory_type=category,
            text=text,
            original_text=item.get("original_text", text),
            source=source,
            confidence=confidence,
            status="approved",
            tags=item.get("tags", []),
            links=item.get("links", []),
        )
        self._mem.save(record)

        # Mirror as a graph node if the item represents a named entity
        node_types = {"person", "project", "preference", "task", "decision", "event", "fact"}
        if category in node_types:
            node = GraphNode(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{tenant_id}::{text}")),
                tenant_id=tenant_id,
                node_type=category,
                label=text[:100],
                summary=item.get("summary", text[:200]),
                confidence=confidence,
            )
            self._graph.upsert_node(node)
            for link in record.links:
                target_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{tenant_id}::{link}"))
                self._graph.upsert_node(GraphNode(
                    id=target_id,
                    tenant_id=tenant_id,
                    node_type="fact",
                    label=link[:100],
                    summary=link[:200],
                    confidence=confidence,
                ))
                self._graph.upsert_edge(GraphEdge(
                    id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{node.id}::{target_id}")),
                    tenant_id=tenant_id,
                    source=node.id,
                    target=target_id,
                    edge_type="related_to",
                ))

    @staticmethod
    def _record_to_dict(r: MemoryRecord) -> dict[str, Any]:
        return {
            "id": r.id,
            "tenant_id": r.tenant_id,
            "type": r.memory_type,
            "text": r.text,
            "source": r.source,
            "confidence": r.confidence,
            "status": r.status,
            "tags": r.tags,
            "links": r.links,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }


# ── UserContextService ────────────────────────────────────────────────────────

class UserContextService:
    """
    Builds compact, model-ready context packets for a tenant.

    Required by Agent 2's integration contract.
    """

    def __init__(
        self,
        memory_service: MemoryService,
        style_service,   # LanguageStyleService
        profile_repo=None,  # optional profile repository
    ) -> None:
        self._mem = memory_service
        self._style = style_service
        self._profile = profile_repo

    def build_context(
        self,
        tenant_id: str,
        message: str,
        recent_messages: list[dict],
        token_budget: int = 4000,
    ) -> dict:
        """
        Assemble a context packet for the given tenant and current message.

        Returns:
        {
          "profile": str,
          "style": str,
          "language": {message_language, preferred_language, script},
          "conversation_summary": str,
          "memories": list[dict],
          "context_text": str,
          "sources": list[str],
        }
        """
        validate_tenant_id(tenant_id)

        # Language detection for this message
        lang_info = self._style.analyze_message(tenant_id, message)
        guidance = self._style.get_response_guidance(tenant_id, message)

        # Compact profile
        profile_text = self._get_profile_text(tenant_id)

        # Style instruction
        style_text = self._build_style_instruction(guidance, lang_info)

        # Relevant memories (simple text search)
        memories = self._retrieve_relevant(tenant_id, message, token_budget)

        # Conversation summary (last N turns)
        conv_summary = self._summarise_recent(recent_messages, max_turns=6)

        # Assemble context_text
        parts = []
        if profile_text:
            parts.append(f"[Profile]\n{profile_text}")
        if conv_summary:
            parts.append(f"[Recent Conversation]\n{conv_summary}")
        if memories:
            mem_text = "\n".join(
                f"- [{m['type']}] {m['text'][:200]}" for m in memories[:10]
            )
            parts.append(f"[Relevant Memories]\n{mem_text}")
        context_text = "\n\n".join(parts)

        sources = list({m["source"] for m in memories if m.get("source")})

        return {
            "profile": profile_text,
            "style": style_text,
            "language": lang_info,
            "conversation_summary": conv_summary,
            "memories": memories[:20],
            "context_text": context_text,
            "sources": sources,
        }

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _get_profile_text(self, tenant_id: str) -> str:
        if self._profile is not None:
            try:
                return self._profile.get_text(tenant_id) or ""
            except Exception:
                pass
        # Fallback: summarise from memories
        preferences = self._mem.list_memories(
            tenant_id, memory_type="preference", limit=5
        )
        if not preferences:
            return ""
        prefs = "; ".join(item["text"][:80] for item in preferences)
        return f"Preferences: {prefs}"

    @staticmethod
    def _build_style_instruction(guidance: dict, lang_info: dict) -> str:
        lang = lang_info.get("message_language", "en")
        script = lang_info.get("script", "latin")
        formality = guidance.get("formality", "casual")
        length = guidance.get("length_hint", "medium")

        parts = [f"Respond in {lang}"]
        if script == "cyrillic":
            parts.append("using Cyrillic script")
        if formality == "formal":
            parts.append("formal register")
        else:
            parts.append("casual register")
        parts.append(f"{length} response length")
        if guidance.get("use_lists"):
            parts.append("bullet lists welcome")
        return "; ".join(parts) + "."

    def _retrieve_relevant(
        self,
        tenant_id: str,
        query: str,
        token_budget: int,
    ) -> list[dict]:
        return self._mem.search_memories(tenant_id, query, limit=20)

    @staticmethod
    def _summarise_recent(messages: list[dict], max_turns: int = 6) -> str:
        if not messages:
            return ""
        recent = messages[-max_turns:]
        lines = []
        for m in recent:
            role = m.get("role", "user")
            text = str(m.get("content", ""))[:200]
            lines.append(f"{role.upper()}: {text}")
        return "\n".join(lines)
