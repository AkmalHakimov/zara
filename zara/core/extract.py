"""
Extract memories from a file (markdown, plain text, JSON export, etc.).
Used by `zara extract <file>`.
"""
from __future__ import annotations
from pathlib import Path
from typing import List, Optional
import json

import frontmatter

from zara.core.classify import classify
from zara.memory.models import ExtractedMemory, ClassificationResult


def _read_file(path: Path) -> tuple[str, str]:
    """
    Read a file and return (text_content, source_label).
    Handles: .md, .txt, .json (Telegram export format).
    """
    suffix = path.suffix.lower()

    if suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        # Telegram export format
        if isinstance(data, dict) and "messages" in data:
            messages = data["messages"]
            lines = []
            for m in messages:
                if isinstance(m, dict) and m.get("type") == "message":
                    text = m.get("text", "")
                    if isinstance(text, list):
                        text = "".join(
                            t if isinstance(t, str) else t.get("text", "")
                            for t in text
                        )
                    if text.strip():
                        lines.append(text.strip())
            return "\n".join(lines), f"telegram:{path.name}"
        # Generic JSON dump
        return json.dumps(data, indent=2), f"json:{path.name}"

    elif suffix == ".md":
        post = frontmatter.loads(path.read_text(encoding="utf-8"))
        return post.content, f"markdown:{path.name}"

    else:  # .txt and anything else
        return path.read_text(encoding="utf-8"), f"file:{path.name}"


def extract_from_file(
    path: Path,
    chunk_size: int = 1500,
    owner: Optional[str] = None,
) -> List[ExtractedMemory]:
    """
    Extract memories from a file by chunking and classifying.
    Returns all extracted memories across chunks.
    """
    text, source = _read_file(path)
    all_memories: List[ExtractedMemory] = []

    # Split into chunks to stay within LLM context limits
    paragraphs = text.split("\n\n")
    current_chunk = []
    current_len   = 0

    def flush(chunk_text: str) -> None:
        if not chunk_text.strip():
            return
        result = classify(chunk_text, source=source, owner=owner)
        for mem in result.memories:
            mem.source = source
            all_memories.append(mem)

    for para in paragraphs:
        current_len += len(para)
        current_chunk.append(para)
        if current_len >= chunk_size:
            flush("\n\n".join(current_chunk))
            current_chunk = []
            current_len   = 0

    if current_chunk:
        flush("\n\n".join(current_chunk))

    return all_memories
