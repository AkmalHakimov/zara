"""
GET /api/graph         — legacy single-user vault graph (unchanged behaviour)
GET /api/graph/mini    — Telegram Mini App tenant-scoped graph

The Mini App endpoint derives the tenant_id exclusively from the validated
X-Telegram-InitData header.  The caller never supplies tenant_id directly.

Graph shape matches Agent 1's contract:
{
  "nodes": [{"id", "type", "label", "summary", "confidence", "updated_at"}],
  "edges": [{"id", "source", "target", "type"}]
}
"""
from __future__ import annotations
import base64
import math
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import networkx as nx
from fastapi import APIRouter, Depends, HTTPException, Query

from zara import config
from zara.memory.vault import iter_notes, read_note
from api.deps import get_memory_service, require_telegram_tenant
from api.services.memory_protocol import MemoryServiceProtocol

router = APIRouter()

_TYPE_COLORS = {
    "person":     "#3b82f6",
    "project":    "#22c55e",
    "decision":   "#f97316",
    "fact":       "#6b7280",
    "task":       "#a855f7",
    "event":      "#ec4899",
    "preference": "#eab308",
    "goal":       "#14b8a6",
    "style":      "#64748b",
    "note":       "#94a3b8",
}


def _encode_id(path: Path) -> str:
    return base64.urlsafe_b64encode(str(path).encode()).decode()


def _dagre_layout(G: nx.DiGraph) -> Dict[str, Dict[str, float]]:
    if len(G.nodes) == 0:
        return {}
    try:
        pos = nx.spring_layout(G, k=200, iterations=50, seed=42)
        return {n: {"x": float(x) * 600, "y": float(y) * 400} for n, (x, y) in pos.items()}
    except Exception:
        return {n: {"x": i * 150, "y": 0} for i, n in enumerate(G.nodes)}


# ── Legacy vault graph (unchanged) ────────────────────────────────────────────

@router.get("/graph")
async def get_graph():
    if os.getenv("LEGACY_API_ENABLED", "false").lower() != "true":
        raise HTTPException(status_code=404, detail="Legacy graph disabled")
    G = nx.DiGraph()
    node_meta: Dict[str, dict] = {}

    for note in iter_notes():
        p = Path(note.path)
        node_id = note.title
        fm = note.frontmatter
        node_meta[node_id] = {
            "label":   note.title,
            "type":    fm.get("type", "note"),
            "path":    note.path,
            "path_id": _encode_id(p),
            "tags":    note.tags,
            "color":   _TYPE_COLORS.get(fm.get("type", "note"), "#94a3b8"),
        }
        G.add_node(node_id)
        for link in note.links:
            G.add_edge(node_id, link)
            if link not in node_meta:
                node_meta[link] = {
                    "label": link, "type": "note", "path": "",
                    "path_id": "", "tags": [], "color": "#94a3b8",
                }

    pos = _dagre_layout(G)
    nodes = [
        {"id": nid, "data": meta, "position": pos.get(nid, {"x": 0, "y": 0})}
        for nid, meta in node_meta.items()
    ]
    edges = [
        {"id": f"e-{src}-{tgt}", "source": src, "target": tgt}
        for src, tgt in G.edges()
    ]
    return {"nodes": nodes, "edges": edges}


# ── Mini App tenant-scoped graph ──────────────────────────────────────────────

@router.get("/graph/mini")
async def get_mini_app_graph(
    node_type: Optional[str] = Query(default=None, description="Filter by node type"),
    search: Optional[str]    = Query(default=None, description="Label substring filter"),
    limit: int               = Query(default=300, le=300, ge=1),
    tenant_id: str           = Depends(require_telegram_tenant),
    memory_svc: MemoryServiceProtocol = Depends(get_memory_service),
):
    """
    Return the authenticated tenant's memory graph.

    Authentication: X-Telegram-InitData header (validated server-side).
    The tenant_id is NEVER accepted from query params or request body.

    Filters:
    - node_type: restrict to a specific node type
    - search: substring match on node label
    - limit: max nodes (capped at 300 for mobile)
    """
    graph = memory_svc.graph(tenant_id, limit=limit)

    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])

    # Apply optional filters
    if node_type:
        nodes = [n for n in nodes if n.get("type") == node_type]
    if search:
        search_lower = search.lower()
        nodes = [n for n in nodes if search_lower in n.get("label", "").lower()]

    # Keep only edges whose both endpoints are in the filtered node set
    node_ids = {n["id"] for n in nodes}
    edges = [e for e in edges if e["source"] in node_ids and e["target"] in node_ids]

    return {
        "tenant_id": tenant_id,
        "nodes":     nodes[:limit],
        "edges":     edges,
    }


@router.get("/notes/{id}")
async def get_note(id: str):
    if os.getenv("LEGACY_API_ENABLED", "false").lower() != "true":
        raise HTTPException(status_code=404, detail="Legacy notes disabled")
    try:
        path = Path(base64.urlsafe_b64decode(id.encode()).decode())
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid note id")

    if not path.exists():
        raise HTTPException(status_code=404, detail="Note not found")

    try:
        note = read_note(path)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    return {
        "id":          id,
        "title":       note.title,
        "content":     note.content,
        "frontmatter": note.frontmatter,
        "links":       note.links,
        "tags":        note.tags,
        "path":        note.path,
    }
