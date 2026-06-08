"""
Legacy adapter: exposes the existing single-user vault/Chroma system as a
read-only MemoryRepository under the fixed tenant_id "legacy".

This adapter preserves backwards compatibility without modifying the original
implementation.  New tenants should use SQLiteMemoryRepository directly.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from zara.storage.base import MemoryRecord
from zara.tenancy.models import validate_tenant_id

LEGACY_TENANT_ID = "legacy"


class LegacyVaultAdapter:
    """
    Read-only MemoryRepository backed by the existing Markdown vault.

    Only accepts tenant_id == "legacy".  Writes are no-ops (the vault has its
    own write path through zara/memory/vault.py).
    """

    def save(self, record: MemoryRecord) -> MemoryRecord:
        validate_tenant_id(record.tenant_id)
        if record.tenant_id != LEGACY_TENANT_ID:
            raise ValueError(
                f"LegacyVaultAdapter only supports tenant_id='{LEGACY_TENANT_ID}', "
                f"got {record.tenant_id!r}"
            )
        # Writes are a no-op; the vault manages its own files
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
        if tenant_id != LEGACY_TENANT_ID:
            return []
        try:
            return self._load_vault_memories(
                memory_type=memory_type, limit=limit
            )
        except Exception:
            return []

    def search(
        self,
        tenant_id: str,
        query: str,
        *,
        limit: int = 20,
    ) -> list[MemoryRecord]:
        validate_tenant_id(tenant_id)
        if tenant_id != LEGACY_TENANT_ID:
            return []
        try:
            from zara.retrieval.keyword import KeywordIndex
            ki = KeywordIndex()
            chunks = ki.search(query, top_k=limit)
            return [
                MemoryRecord(
                    id=str(uuid.uuid4()),
                    tenant_id=LEGACY_TENANT_ID,
                    memory_type="note",
                    text=c.content[:500],
                    source=c.note_path,
                    confidence=c.score,
                )
                for c in chunks
            ]
        except Exception:
            return []

    def delete_by_tenant(self, tenant_id: str) -> int:
        validate_tenant_id(tenant_id)
        return 0  # vault files managed externally

    def _load_vault_memories(
        self,
        memory_type: Optional[str],
        limit: int,
    ) -> list[MemoryRecord]:
        from zara.memory.vault import iter_notes

        records = []
        for note in iter_notes():
            if len(records) >= limit:
                break
            fm = note.frontmatter
            note_type = fm.get("type", "note")
            if memory_type and note_type != memory_type:
                continue
            ts = fm.get("created")
            try:
                created_at = datetime.fromisoformat(ts) if ts else datetime.utcnow()
            except (ValueError, TypeError):
                created_at = datetime.utcnow()
            records.append(
                MemoryRecord(
                    id=str(uuid.uuid5(uuid.NAMESPACE_URL, note.path)),
                    tenant_id=LEGACY_TENANT_ID,
                    memory_type=note_type,
                    text=note.content[:1000],
                    original_text=note.content[:1000],
                    source=note.path,
                    confidence=1.0,
                    status=fm.get("status", "approved"),
                    tags=note.tags,
                    links=note.links,
                    created_at=created_at,
                )
            )
        return records
