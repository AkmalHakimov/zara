"""
Base class and registry for Zara tools.
All tools are read-only by default; write actions require explicit confirmation.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class AccessLevel(str, Enum):
    READ  = "read"
    WRITE = "write"


@dataclass
class ToolResult:
    success: bool
    data: Any = None
    # Pre-formatted natural-language answer. If set, returned directly without LLM call.
    formatted: Optional[str] = None
    # Raw data string to inject into LLM context (for blending with memory).
    context_for_llm: Optional[str] = None
    error: Optional[str] = None
    # Write confirmation flow
    requires_confirmation: bool = False
    confirmation_prompt: Optional[str] = None
    action_id: Optional[str] = None   # ID of pending action in the confirmation store
    action_payload: Any = None        # Stored payload to execute on confirm
    action_summary: Optional[str] = None
    # Which tool produced this
    tool_name: Optional[str] = None


class BaseTool(ABC):
    name: str = "base"
    description: str = ""
    access_level: AccessLevel = AccessLevel.READ
    # Human-readable setup instructions shown when tool is not configured
    setup_hint: str = ""

    @abstractmethod
    def run(self, **kwargs) -> ToolResult:
        """Execute the tool."""
        ...

    def is_configured(self) -> bool:
        """Return True if the tool has the credentials/config it needs."""
        return True

    def describe(self) -> dict:
        return {
            "name":         self.name,
            "description":  self.description,
            "access_level": self.access_level.value,
            "configured":   self.is_configured(),
            "setup_hint":   self.setup_hint,
        }


# ── Tool registry ──────────────────────────────────────────────────────────

_REGISTRY: Dict[str, BaseTool] = {}


def register_tool(tool: BaseTool) -> None:
    _REGISTRY[tool.name] = tool


def get_tool(name: str) -> Optional[BaseTool]:
    return _REGISTRY.get(name)


def list_tools() -> List[dict]:
    return [t.describe() for t in _REGISTRY.values()]
