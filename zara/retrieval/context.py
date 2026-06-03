"""
Context packing: take ranked chunks, fit within token budget,
build a compact prompt context with citations.
"""
from __future__ import annotations
from typing import List, Optional

from zara import config
from zara.memory.models import RetrievedChunk, ContextPacket

try:
    import tiktoken
    _enc = tiktoken.get_encoding("cl100k_base")
    def _count_tokens(text: str) -> int:
        return len(_enc.encode(text))
except ImportError:
    def _count_tokens(text: str) -> int:  # type: ignore
        return len(text) // 4  # rough fallback


def pack_context(
    chunks: List[RetrievedChunk],
    query: str,
    token_budget: Optional[int] = None,
    min_score: float = 0.1,
) -> ContextPacket:
    """
    Select top chunks that fit within the token budget.
    Returns a ContextPacket with citations.
    """
    budget   = token_budget or config.CONTEXT_TOKEN_BUDGET
    used     = _count_tokens(query)
    selected: List[RetrievedChunk] = []
    citations: List[str] = []

    # Sort by score descending, filter low-quality
    ranked = sorted(
        [c for c in chunks if c.score >= min_score],
        key=lambda c: c.score,
        reverse=True,
    )

    seen_paths: set = set()

    for chunk in ranked:
        # Deduplicate by note_path + content prefix
        dedup_key = chunk.note_path + chunk.content[:30]
        if dedup_key in seen_paths:
            continue
        seen_paths.add(dedup_key)

        chunk_tokens = _count_tokens(chunk.content)
        if used + chunk_tokens > budget:
            continue

        used += chunk_tokens
        selected.append(chunk)

        citation = f"[{chunk.note_title}]({chunk.note_path})"
        if citation not in citations:
            citations.append(citation)

    return ContextPacket(
        chunks=selected,
        token_count=used,
        query=query,
        citations=citations,
    )
