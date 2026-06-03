"""GET/PATCH/DELETE /api/memories"""
from __future__ import annotations
import base64
from pathlib import Path
from typing import List, Optional

import frontmatter
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from zara import config
from zara.memory.vault import read_note, write_note, list_note_paths

router = APIRouter()


def _encode_id(path: Path) -> str:
    return base64.urlsafe_b64encode(str(path).encode()).decode()


def _decode_id(id_: str) -> Path:
    return Path(base64.urlsafe_b64decode(id_.encode()).decode())


def _note_to_dict(path: Path) -> dict:
    try:
        note = read_note(path)
        fm = note.frontmatter
        return {
            "id": _encode_id(path),
            "title": fm.get("title", path.stem),
            "type": fm.get("type", "note"),
            "confidence": fm.get("confidence", 1.0),
            "status": fm.get("status", "approved"),
            "content": note.content,
            "links": note.links,
            "tags": note.tags,
            "path": str(path),
            "created": str(fm.get("created", "")),
        }
    except Exception:
        return {}


@router.get("/memories")
async def list_memories(
    status: Optional[str] = Query(None, description="pending|approved|rejected|all"),
    type: Optional[str] = Query(None),
    limit: int = Query(50, le=200),
):
    paths = list_note_paths(config.MEMORIES_DIR)
    # Most recent first
    paths = sorted(paths, key=lambda p: p.stat().st_mtime, reverse=True)

    results = []
    for p in paths:
        d = _note_to_dict(p)
        if not d:
            continue
        if status and status != "all" and d.get("status") != status:
            continue
        if type and d.get("type") != type:
            continue
        results.append(d)
        if len(results) >= limit:
            break

    return results


class PatchMemory(BaseModel):
    status: str  # approved | rejected


@router.patch("/memories/{id}")
async def patch_memory(id: str, body: PatchMemory):
    try:
        path = _decode_id(id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid memory id")

    if not path.exists():
        raise HTTPException(status_code=404, detail="Memory not found")

    if body.status not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="status must be approved or rejected")

    raw = path.read_text(encoding="utf-8")
    post = frontmatter.loads(raw)
    post.metadata["status"] = body.status
    path.write_text(frontmatter.dumps(post), encoding="utf-8")
    return {"ok": True}


@router.delete("/memories/{id}")
async def delete_memory(id: str):
    try:
        path = _decode_id(id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid memory id")

    if not path.exists():
        raise HTTPException(status_code=404, detail="Memory not found")

    path.unlink()
    return {"ok": True}
