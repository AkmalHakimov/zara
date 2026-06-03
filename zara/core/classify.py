"""
Classify incoming text: noise vs memory-worthy, extract candidate memories.
Uses the LLM with a structured JSON prompt.
"""
from __future__ import annotations
import json
import re
from typing import Optional

from zara import config
from zara.llm import client as llm
from zara.llm import prompts
from zara.memory.models import ClassificationResult, ExtractedMemory


def _strip_json(text: str) -> str:
    """Remove markdown code fences if present."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def classify(
    text: str,
    source: str = "chat",
    owner: Optional[str] = None,
) -> ClassificationResult:
    """
    Send text to the LLM classifier and return a ClassificationResult.
    Falls back to a safe default on parse errors.
    """
    owner = owner or config.OWNER_NAME
    system = prompts.CLASSIFY_SYSTEM.format(owner=owner)
    user   = prompts.CLASSIFY_USER.format(owner=owner, source=source, text=text)

    try:
        raw = llm.chat(system, user)
        data = json.loads(_strip_json(raw))

        memories = [
            ExtractedMemory(
                type=m.get("type", "note"),
                text=m.get("text", ""),
                confidence=float(m.get("confidence", 0.5)),
                links=m.get("links", []),
                tags=m.get("tags", []),
                context_snippet=m.get("context_snippet", ""),
                source=source,
            )
            for m in data.get("memories", [])
            if m.get("text")
        ]

        return ClassificationResult(
            should_store_raw=data.get("should_store_raw", True),
            should_extract_memory=data.get("should_extract_memory", True),
            trusted_profile_update=data.get("trusted_profile_update", False),
            is_noise=data.get("is_noise", False),
            importance_score=float(data.get("importance_score", 0.5)),
            memories=memories,
            style_evidence=data.get("style_evidence", []),
        )

    except Exception as e:
        # Safe fallback: store raw, no extraction
        return ClassificationResult(
            should_store_raw=True,
            should_extract_memory=False,
            is_noise=False,
            importance_score=0.3,
            memories=[],
        )
