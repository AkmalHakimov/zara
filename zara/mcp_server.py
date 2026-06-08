"""
Expose Zara's memory system to OpenClaw over MCP.

Multi-tenant: each caller passes user_id (e.g. "telegram:12345678").
Data for each user lives in ~/.zara/users/<user_id>/ — completely isolated
vault, ChromaDB collection, and SQLite FTS5 index.

Callers that omit user_id (or pass "legacy") fall back to the original
single-user vault, preserving backward compatibility.
"""
from __future__ import annotations

import datetime
import logging
import re
import threading
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger(__name__)

# ── Tenant storage ────────────────────────────────────────────────────────────

_TENANT_LOCK = threading.Lock()
_TENANT_STORE: dict[str, "TenantStorage"] = {}

_SAFE_ID_RE = re.compile(r"[^a-zA-Z0-9_:\-]")


def _safe_id(user_id: str) -> str:
    return _SAFE_ID_RE.sub("_", user_id)[:80]


class TenantStorage:
    """
    Isolated memory storage for one user.

    Layout: ~/.zara/users/<safe_user_id>/
                vault/
                    memories/{facts,events,tasks,preferences,decisions}/
                .chroma/
                .index.db
    """

    _BASE = Path.home() / ".zara" / "users"

    def __init__(self, user_id: str) -> None:
        self.user_id = user_id
        self.root = self._BASE / _safe_id(user_id)
        self.vault_dir = self.root / "vault"
        self.memories_dir = self.vault_dir / "memories"
        self.chroma_path = self.root / ".chroma"
        self.sqlite_path = self.root / ".index.db"
        self._vs = None
        self._ki = None
        self._init_dirs()

    def _init_dirs(self) -> None:
        for sub in ["facts", "events", "tasks", "preferences", "decisions"]:
            (self.memories_dir / sub).mkdir(parents=True, exist_ok=True)

    # ── Retrieval components (lazy init) ──────────────────────────────────

    def _vector_store(self):
        if self._vs is None:
            from zara.retrieval.vector_store import VectorStore
            self._vs = VectorStore(path=self.chroma_path)
        return self._vs

    def _keyword_index(self):
        if self._ki is None:
            from zara.retrieval.keyword import KeywordIndex
            self._ki = KeywordIndex(db_path=self.sqlite_path)
        return self._ki

    # ── Public API ────────────────────────────────────────────────────────

    def remember(self, text: str, source: str = "openclaw") -> dict[str, Any]:
        """Classify text and save extracted memories into this user's vault."""
        from zara.core.classify import classify
        import frontmatter as fm_lib

        text = text.strip()
        if not text:
            return {"notes_saved": 0, "memory_candidates": 0}

        result = classify(text, source=source)
        saved_paths: list[str] = []
        candidates: list[dict] = []

        if not result.is_noise and result.should_extract_memory:
            ts = datetime.datetime.utcnow().strftime("%Y%m%d-%H%M%S")
            for idx, mem in enumerate(result.memories):
                slug = re.sub(r"[^a-z0-9-]", "-", mem.text[:40].lower()).strip("-")
                mem_type = mem.type.value if mem.type else "fact"
                type_dir = self.memories_dir / mem_type
                type_dir.mkdir(parents=True, exist_ok=True)
                note_path = type_dir / f"{ts}-{idx:02d}-{slug}.md"

                post = fm_lib.Post(
                    mem.text,
                    title=mem.text[:80],
                    type=mem_type,
                    confidence=mem.confidence,
                    tags=list(mem.links) if mem.links else [],
                    status="approved",
                    created=datetime.datetime.utcnow().isoformat(),
                    source=source,
                    user_id=self.user_id,
                )
                note_path.write_text(fm_lib.dumps(post), encoding="utf-8")
                saved_paths.append(str(note_path))
                candidates.append({"type": mem_type, "text": mem.text[:120], "confidence": mem.confidence})

                # Index immediately so future searches find it
                try:
                    from zara.memory.vault import read_note
                    note = read_note(note_path)
                    self._vector_store().upsert_note(note)
                    self._keyword_index().upsert_note(note)
                except Exception as e:
                    log.debug("index failed for %s: %s", note_path, e)

        return {
            "notes_saved": len(saved_paths),
            "memory_candidates": len(candidates),
            "candidates": candidates,
        }

    def search(self, query: str, top_k: int = 8) -> list[dict]:
        """Hybrid vector+keyword search over this user's memories."""
        try:
            from zara.retrieval.hybrid import HybridRetriever
            retriever = HybridRetriever(self._vector_store(), self._keyword_index())
            chunks = retriever.retrieve(query, top_k=top_k)
            return [c.model_dump() for c in chunks]
        except Exception as e:
            log.warning("tenant search failed for %s: %s", self.user_id, e)
            return []

    def get_context(self, query: str, token_budget: int = 3000) -> tuple[str, list]:
        """Build packed context string from this user's memories."""
        chunks_data = self.search(query, top_k=6)
        if not chunks_data:
            return "", []
        try:
            from zara.memory.models import RetrievedChunk
            from zara.retrieval.context import pack_context
            chunks = [RetrievedChunk(**c) for c in chunks_data]
            packet = pack_context(chunks, query, token_budget=token_budget)
            ctx = "\n\n---\n\n".join(
                f"[{c.note_title}] (score={c.score:.2f})\n{c.content}"
                for c in packet.chunks
            )
            sources = [
                {"title": c.note_title, "path": c.note_path, "score": round(c.score, 3)}
                for c in packet.chunks
            ]
            return ctx, sources
        except Exception as e:
            log.warning("get_context failed: %s", e)
            ctx = "\n\n".join(d.get("content", "")[:300] for d in chunks_data[:3])
            return ctx, []

    def list_recent(self, limit: int = 10) -> list[dict]:
        """List recently modified notes in this user's vault."""
        from zara.memory.vault import read_note
        all_paths = sorted(
            [p for p in self.vault_dir.rglob("*.md") if not p.name.startswith(".")],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )[:limit]
        results = []
        for path in all_paths:
            try:
                note = read_note(path)
                results.append({
                    "title": note.title,
                    "path": str(note.path),
                    "content": note.content[:500],
                    "tags": note.tags,
                    "modified": note.modified.isoformat() if note.modified else None,
                })
            except Exception:
                pass
        return results

    def read(self, title: str) -> dict[str, Any]:
        """Read one note by exact title (searches user's vault)."""
        title = title.strip()
        for path in self.vault_dir.rglob("*.md"):
            try:
                from zara.memory.vault import read_note
                note = read_note(path)
                if note.title.lower() == title.lower():
                    return {"found": True, **note.model_dump()}
            except Exception:
                pass
        return {"found": False, "title": title}


def _get_tenant(user_id: str) -> TenantStorage:
    with _TENANT_LOCK:
        if user_id not in _TENANT_STORE:
            _TENANT_STORE[user_id] = TenantStorage(user_id)
        return _TENANT_STORE[user_id]


def _is_tenant(user_id: str) -> bool:
    return bool(user_id) and user_id != "legacy"


# ── Legacy single-user helpers (unchanged) ────────────────────────────────────

def _legacy_pipeline():
    from zara.core.pipeline import get_pipeline
    return get_pipeline()


# ── MCP tool implementations ──────────────────────────────────────────────────

def search_memory(query: str, top_k: int = 8, user_id: str = "") -> dict[str, Any]:
    """
    Search Zara's hybrid vector + keyword memory indexes.

    Pass user_id="telegram:<numeric_id>" to search this user's private memories.
    Omit or pass user_id="legacy" for the owner's shared vault.
    """
    query = query.strip()
    if not query:
        return {"query": query, "results": []}
    limit = max(1, min(top_k, 20))

    if _is_tenant(user_id):
        results = _get_tenant(user_id).search(query, top_k=limit)
    else:
        results = _legacy_pipeline().retrieve(query, top_k=limit)

    return {"query": query, "user_id": user_id or "legacy", "results": results[:limit]}


def get_memory_context(
    query: str,
    token_budget: int = 3000,
    user_id: str = "",
) -> dict[str, Any]:
    """
    Return packed memory context suitable for an OpenClaw agent turn.

    Pass user_id="telegram:<numeric_id>" for per-user context.
    """
    query = query.strip()
    if not query:
        return {"query": query, "context": "", "sources": []}
    budget = max(500, min(token_budget, 12000))

    if _is_tenant(user_id):
        context, sources = _get_tenant(user_id).get_context(query, token_budget=budget)
    else:
        context, sources, _ = _legacy_pipeline()._build_context(
            query,
            top_k=8,
            token_budget=budget,
        )

    return {"query": query, "user_id": user_id or "legacy", "context": context, "sources": sources}


def get_owner_profile() -> dict[str, str]:
    """Return Zara's trusted owner profile and writing-style guidance."""
    pipeline = _legacy_pipeline()
    from zara import config
    return {
        "owner": config.OWNER_NAME,
        "profile": pipeline._get_profile_cached(),
        "writing_style": pipeline._get_style_cached(),
    }


def remember(text: str, source: str = "openclaw", user_id: str = "") -> dict[str, Any]:
    """
    Classify important information and save extracted memories.

    Pass user_id="telegram:<numeric_id>" to save to this user's private vault.
    Omit or pass user_id="legacy" to save to the owner's shared vault.
    """
    text = text.strip()
    if not text:
        return {"notes_saved": 0, "memory_candidates": 0}

    if _is_tenant(user_id):
        return _get_tenant(user_id).remember(text, source=source)
    else:
        return _legacy_pipeline().process_text(text, source=source)


def read_memory(title: str, user_id: str = "") -> dict[str, Any]:
    """
    Read one vault note by exact title or filename.

    Pass user_id="telegram:<numeric_id>" to search this user's vault.
    """
    title = title.strip()

    if _is_tenant(user_id):
        return _get_tenant(user_id).read(title)
    else:
        from zara.memory.vault import resolve_wikilink, read_note
        path = resolve_wikilink(title)
        if path is None:
            return {"found": False, "title": title}
        note = read_note(path)
        return {"found": True, **note.model_dump()}


def list_recent_memories(limit: int = 10, user_id: str = "") -> list[dict[str, Any]]:
    """
    List recently modified vault notes.

    Pass user_id="telegram:<numeric_id>" to list this user's memories only.
    """
    safe_limit = max(1, min(limit, 50))

    if _is_tenant(user_id):
        return _get_tenant(user_id).list_recent(safe_limit)
    else:
        from zara.memory.vault import list_note_paths, read_note
        paths = sorted(
            list_note_paths(),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )[:safe_limit]
        results = []
        for path in paths:
            try:
                note = read_note(Path(path))
                results.append({
                    "title": note.title,
                    "path": note.path,
                    "content": note.content[:500],
                    "tags": note.tags,
                    "modified": note.modified.isoformat() if note.modified else None,
                })
            except Exception:
                pass
        return results


# ── MCP server ────────────────────────────────────────────────────────────────

def create_server():
    """Build the FastMCP server lazily so Zara can run without MCP installed."""
    from mcp.server.fastmcp import FastMCP

    server = FastMCP("zara-memory")
    server.tool()(search_memory)
    server.tool()(get_memory_context)
    server.tool()(get_owner_profile)
    server.tool()(remember)
    server.tool()(read_memory)
    server.tool()(list_recent_memories)
    return server


def main() -> None:
    from zara.memory.vault import init_vault
    init_vault()
    create_server().run(transport="stdio")


if __name__ == "__main__":
    main()
