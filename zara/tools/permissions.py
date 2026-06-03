"""
Permission layer for tool access.
Stores enabled/disabled state per tool in the vault audit dir.
"""
from __future__ import annotations
import json
from pathlib import Path
from typing import Dict

from zara import config

_PERMS_FILE = config.AUDIT_DIR / "permissions.json"


def _load() -> Dict[str, bool]:
    _PERMS_FILE.parent.mkdir(parents=True, exist_ok=True)
    if _PERMS_FILE.exists():
        try:
            return json.loads(_PERMS_FILE.read_text())
        except Exception:
            pass
    return {}


def _save(perms: Dict[str, bool]) -> None:
    _PERMS_FILE.parent.mkdir(parents=True, exist_ok=True)
    _PERMS_FILE.write_text(json.dumps(perms, indent=2))


def is_enabled(tool_name: str, default: bool = True) -> bool:
    return _load().get(tool_name, default)


def enable_tool(tool_name: str) -> None:
    perms = _load()
    perms[tool_name] = True
    _save(perms)


def disable_tool(tool_name: str) -> None:
    perms = _load()
    perms[tool_name] = False
    _save(perms)


def list_permissions() -> Dict[str, bool]:
    return _load()
