"""Expose Zara's memory system to OpenClaw over MCP."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from zara import config
from zara.core.pipeline import get_pipeline
from zara.memory.vault import init_vault, list_note_paths, read_note, resolve_wikilink


def search_memory(query: str, top_k: int = 8) -> dict[str, Any]:
    """Search Zara's hybrid vector and keyword indexes."""
    query = query.strip()
    if not query:
        return {"query": query, "results": []}
    limit = max(1, min(top_k, 20))
    results = get_pipeline().retrieve(query, top_k=limit)
    return {"query": query, "results": results[:limit]}


def get_memory_context(query: str, token_budget: int = 3000) -> dict[str, Any]:
    """Return packed memory context suitable for an OpenClaw agent turn."""
    query = query.strip()
    if not query:
        return {"query": query, "context": "", "sources": []}
    budget = max(500, min(token_budget, 12000))
    context, sources, _ = get_pipeline()._build_context(
        query,
        top_k=config.RETRIEVAL_TOP_K,
        token_budget=budget,
    )
    return {"query": query, "context": context, "sources": sources}


def get_owner_profile() -> dict[str, str]:
    """Return Zara's trusted owner profile and writing-style guidance."""
    pipeline = get_pipeline()
    return {
        "owner": config.OWNER_NAME,
        "profile": pipeline._get_profile_cached(),
        "writing_style": pipeline._get_style_cached(),
    }


def remember(text: str, source: str = "openclaw") -> dict[str, Any]:
    """Classify important information and save extracted memories."""
    text = text.strip()
    if not text:
        return {"notes_saved": 0, "memory_candidates": []}
    return get_pipeline().process_text(text, source=source)


def read_memory(title: str) -> dict[str, Any]:
    """Read one vault note by exact title or filename."""
    title = title.strip()
    path = resolve_wikilink(title)
    if path is None:
        return {"found": False, "title": title}
    note = read_note(path)
    return {"found": True, **note.model_dump()}


def list_recent_memories(limit: int = 10) -> list[dict[str, Any]]:
    """List recently modified vault notes without exposing hidden files."""
    safe_limit = max(1, min(limit, 50))
    paths = sorted(
        list_note_paths(),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )[:safe_limit]
    results = []
    for path in paths:
        note = read_note(Path(path))
        results.append({
            "title": note.title,
            "path": note.path,
            "content": note.content[:500],
            "tags": note.tags,
            "modified": note.modified.isoformat() if note.modified else None,
        })
    return results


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
    init_vault()
    create_server().run(transport="stdio")


if __name__ == "__main__":
    main()
