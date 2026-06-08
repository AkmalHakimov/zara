"""LLM-backed multilingual memory extraction for tenant conversations."""
from __future__ import annotations

import json
import re

from zara.llm import client as llm


_SYSTEM = """You extract durable personal memories from a conversation.
The user may write in Uzbek Latin, Uzbek Cyrillic, Russian, English, or mix them.
Preserve names and original-language facts. Ignore small talk and assistant claims.
Return only a JSON array. Each item must contain:
category: person|project|preference|task|decision|event|fact
text: one concise durable fact
confidence: number from 0 to 1
links: related entity names
tags: short labels
summary: optional short display summary
"""


class LLMMemoryExtractor:
    def extract(
        self,
        *,
        tenant_id: str,
        user_message: str,
        assistant_message: str,
        source: str,
    ) -> list[dict]:
        prompt = (
            f"Source: {source}\n"
            f"USER: {user_message[:4000]}\n"
            f"ASSISTANT: {assistant_message[:2000]}"
        )
        raw = llm.chat(_SYSTEM, prompt)
        raw = re.sub(r"^```(?:json)?\s*", "", raw.strip())
        raw = re.sub(r"\s*```$", "", raw)
        data = json.loads(raw)
        if not isinstance(data, list):
            return []
        allowed = {"person", "project", "preference", "task", "decision", "event", "fact"}
        results = []
        for item in data:
            if not isinstance(item, dict):
                continue
            category = item.get("category", "fact")
            text = str(item.get("text", "")).strip()
            if category not in allowed or not text:
                continue
            results.append({
                "category": category,
                "text": text,
                "confidence": max(0.0, min(float(item.get("confidence", 0.8)), 1.0)),
                "links": [str(v).strip() for v in item.get("links", []) if str(v).strip()],
                "tags": [str(v).strip() for v in item.get("tags", []) if str(v).strip()],
                "summary": str(item.get("summary", text[:200])),
                "original_text": user_message,
            })
        return results
