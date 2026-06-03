"""
Thin LLM wrapper supporting OpenAI and Anthropic.
Both return plain strings.
"""
from __future__ import annotations
from typing import Optional
from zara import config


def _openai_call(system: str, user: str, model: Optional[str] = None) -> str:
    from openai import OpenAI
    client = OpenAI(api_key=config.OPENAI_API_KEY)
    response = client.chat.completions.create(
        model=model or config.LLM_MODEL,
        messages=[
            {"role": "system", "content": system},
            {"role": "user",   "content": user},
        ],
        temperature=0.2,
    )
    return response.choices[0].message.content or ""


def _anthropic_call(system: str, user: str, model: Optional[str] = None) -> str:
    import anthropic
    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    msg = client.messages.create(
        model=model or config.LLM_MODEL,
        max_tokens=2048,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    block = msg.content[0]
    return block.text if hasattr(block, "text") else str(block)


def chat(system: str, user: str, model: Optional[str] = None) -> str:
    """Send a chat request to the configured LLM provider."""
    if config.LLM_PROVIDER == "anthropic":
        return _anthropic_call(system, user, model)
    return _openai_call(system, user, model)
