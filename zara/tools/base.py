"""
Base class and registry for Zara tools.
All tools are read-only by default; write actions require explicit confirmation.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional
from dataclasses import dataclass, field
from enum import Enum


class AccessLevel(str, Enum):
    READ  = "read"
    WRITE = "write"


@dataclass
class ToolResult:
    success: bool
    data: Any = None
    error: Optional[str] = None
    requires_confirmation: bool = False
    confirmation_prompt: Optional[str] = None


class BaseTool(ABC):
    name: str = "base"
    description: str = ""
    access_level: AccessLevel = AccessLevel.READ

    @abstractmethod
    def run(self, **kwargs) -> ToolResult:
        """Execute the tool."""
        ...

    def describe(self) -> dict:
        return {
            "name":         self.name,
            "description":  self.description,
            "access_level": self.access_level.value,
        }


# ── Tool registry ──────────────────────────────────────────────────────────

_REGISTRY: Dict[str, BaseTool] = {}


def register_tool(tool: BaseTool) -> None:
    _REGISTRY[tool.name] = tool


def get_tool(name: str) -> Optional[BaseTool]:
    return _REGISTRY.get(name)


def list_tools() -> List[dict]:
    return [t.describe() for t in _REGISTRY.values()]
