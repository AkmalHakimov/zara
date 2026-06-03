"""GET /api/graph and GET /api/notes/{id}"""
from __future__ import annotations
import base64
import math
from pathlib import Path
from typing import Any, Dict, List

import networkx as nx
from fastapi import APIRouter, HTTPException

from zara import config
from zara.memory.vault import iter_notes, read_note

router = APIRouter()

# Color map by note type
_TYPE_COLORS = {
    "person": "#3b82f6",
    "project": "#22c55e",
    "decision": "#f97316",
    "fact": "#6b7280",
    "task": "#a855f7",
    "event": "#ec4899",
    "preference": "#eab308",
    "goal": "#14b8a6",
    "style": "#64748b",
    "note": "#94a3b8",
}


def _encode_id(path: Path) -> str:
    return base64.urlsafe_b64encode(str(path).encode()).decode()


def _dagre_layout(G: nx.DiGraph) -> Dict[str, Dict[str, float]]:
    """Simple layered layout using networkx spring as fallback."""
    if len(G.nodes) == 0:
        return {}
    try:
        pos = nx.spring_layout(G, k=200, iterations=50, seed=42)
        # Scale to reasonable pixel values
        scaled = {}
        for node, (x, y) in pos.items():
            scaled[node] = {"x": float(x) * 600, "y": float(y) * 400}
        return scaled
    except Exception:
        return {n: {"x": i * 150, "y": 0} for i, n in enumerate(G.nodes)}


@router.get("/graph")
async def get_graph():
    G = nx.DiGraph()
    node_meta: Dict[str, dict] = {}

    for note in iter_notes():
        p = Path(note.path)
        node_id = note.title
        fm = note.frontmatter
        node_meta[node_id] = {
            "label": note.title,
            "type": fm.get("type", "note"),
            "path": note.path,
            "path_id": _encode_id(p),
            "tags": note.tags,
            "color": _TYPE_COLORS.get(fm.get("type", "note"), "#94a3b8"),
        }
        G.add_node(node_id)
        for link in note.links:
            G.add_edge(node_id, link)
            if link not in node_meta:
                node_meta[link] = {
                    "label": link,
                    "type": "note",
                    "path": "",
                    "path_id": "",
                    "tags": [],
                    "color": "#94a3b8",
                }

    pos = _dagre_layout(G)

    nodes = []
    for node_id, meta in node_meta.items():
        xy = pos.get(node_id, {"x": 0, "y": 0})
        nodes.append({
            "id": node_id,
            "data": meta,
            "position": xy,
        })

    edges = []
    for src, tgt in G.edges():
        edges.append({
            "id": f"e-{src}-{tgt}",
            "source": src,
            "target": tgt,
        })

    return {"nodes": nodes, "edges": edges}


@router.get("/notes/{id}")
async def get_note(id: str):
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
        "id": id,
        "title": note.title,
        "content": note.content,
        "frontmatter": note.frontmatter,
        "links": note.links,
        "tags": note.tags,
        "path": note.path,
    }
