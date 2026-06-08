"""
Enhanced tool registry with metadata (last used, enabled, configured status).
Import this module to force-register all tools.
"""
from __future__ import annotations
import json
import time
from pathlib import Path
from typing import Dict, List, Optional

from zara import config
from zara.tools.base import list_tools, get_tool
from zara.tools.permissions import is_enabled

_META_FILE = config.AUDIT_DIR / "tool_meta.json"


def _load_meta() -> Dict[str, dict]:
    if _META_FILE.exists():
        try:
            return json.loads(_META_FILE.read_text())
        except Exception:
            pass
    return {}


def _save_meta(meta: Dict[str, dict]) -> None:
    _META_FILE.parent.mkdir(parents=True, exist_ok=True)
    _META_FILE.write_text(json.dumps(meta, indent=2))


def record_usage(tool_name: str) -> None:
    meta = _load_meta()
    meta.setdefault(tool_name, {})["last_used"] = time.time()
    _save_meta(meta)


def get_all_tools_info() -> List[dict]:
    """Return full info for every registered tool, with enabled + last_used."""
    # Ensure all tools are registered
    _register_all()

    meta = _load_meta()
    results = []
    for t in list_tools():
        name = t["name"]
        m = meta.get(name, {})
        last_used = m.get("last_used")
        results.append({
            **t,
            "enabled": is_enabled(name),
            "last_used": last_used,
            "last_used_ago": _fmt_ago(last_used) if last_used else None,
        })
    return results


def _fmt_ago(ts: float) -> str:
    diff = time.time() - ts
    if diff < 60:
        return "just now"
    if diff < 3600:
        return f"{int(diff/60)}m ago"
    if diff < 86400:
        return f"{int(diff/3600)}h ago"
    return f"{int(diff/86400)}d ago"


def _register_all() -> None:
    """Import all tool modules to trigger register_tool() calls."""
    import zara.tools.weather    # noqa: F401
    import zara.tools.web_search  # noqa: F401
    import zara.tools.github     # noqa: F401
    import zara.tools.maps       # noqa: F401
    if config.LEGACY_INTEGRATIONS_ENABLED:
        import zara.tools.calendar   # noqa: F401
        import zara.tools.gmail      # noqa: F401
        import zara.tools.contacts   # noqa: F401
        import zara.tools.drive      # noqa: F401
