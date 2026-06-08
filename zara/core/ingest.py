"""
Ingest a file into the vault: copy raw, extract, index.
`zara ingest <file>` entry point.
"""
from __future__ import annotations
from pathlib import Path
from typing import Optional
import shutil

from zara import config
from zara.core.extract import extract_from_file
from zara.memory.notes import memory_to_note, save_raw_log
from zara.memory.vault import init_vault


def ingest_file(path: Path, owner: Optional[str] = None) -> dict:
    """
    Full ingest pipeline for a single file:
      1. Init vault
      2. Copy raw file to raw/imports/
      3. Extract memories
      4. Save as markdown notes
      5. Return summary

    Indexing (embeddings + FTS) is done separately via `zara index`.
    """
    init_vault()
    path = Path(path).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    # 1. Copy raw
    raw_dest = config.RAW_DIR / "imports" / path.name
    if not raw_dest.exists():
        shutil.copy2(path, raw_dest)

    # 2. Extract
    memories = extract_from_file(path, owner=owner)

    # 3. Save notes
    saved_paths = []
    for mem in memories:
        note_path = memory_to_note(mem)
        if note_path:
            saved_paths.append(str(note_path))

    return {
        "source": str(path),
        "memories_extracted": len(memories),
        "notes_saved": len(saved_paths),
        "note_paths": saved_paths,
    }


def ingest_text(
    text: str,
    source: str = "chat",
    owner: Optional[str] = None,
    save_raw: bool = True,
    memory_status: str = "approved",
) -> dict:
    """
    Ingest a raw text string (e.g. a chat message).
    Called by the pipeline for live chat inputs.
    Pass memory_status="pending" to hold memories for review.
    """
    init_vault()
    from zara.core.classify import classify
    from zara.memory.notes import memory_to_note

    if save_raw:
        save_raw_log(text, source=source, subdir="imports")

    result = classify(text, source=source, owner=owner)
    saved_paths = []
    candidates = []

    if not result.is_noise and result.should_extract_memory:
        for mem in result.memories:
            note_path = memory_to_note(mem, status=memory_status)
            if note_path:
                saved_paths.append(str(note_path))
            candidates.append({
                "type": mem.type.value,
                "text": mem.text[:120],
                "confidence": mem.confidence,
                "links": mem.links,
            })

    return {
        "is_noise": result.is_noise,
        "importance_score": result.importance_score,
        "memories_extracted": len(result.memories),
        "notes_saved": len(saved_paths),
        "note_paths": saved_paths,
        "trusted_profile_update": result.trusted_profile_update,
        "style_evidence": result.style_evidence,
        "memory_candidates": candidates,
    }
