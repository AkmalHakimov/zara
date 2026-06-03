"""
Append-only audit log for all tool actions.
Stored as markdown in audit/audit-log.md.
Secrets are NEVER logged.
"""
from __future__ import annotations
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from zara import config

_AUDIT_FILE = config.AUDIT_DIR / "audit-log.md"

# Fields that must never appear in the log
_REDACT_KEYS = {"api_key", "token", "password", "secret", "credential"}


def _redact(data: Any, depth: int = 0) -> Any:
    if depth > 5:
        return data
    if isinstance(data, dict):
        return {
            k: "[REDACTED]" if any(r in k.lower() for r in _REDACT_KEYS) else _redact(v, depth + 1)
            for k, v in data.items()
        }
    if isinstance(data, list):
        return [_redact(i, depth + 1) for i in data]
    return data


def log_action(
    tool: str,
    action: str,
    params: Optional[Any] = None,
    result: Optional[str] = None,
    confirmed: bool = False,
    error: Optional[str] = None,
) -> None:
    """Append an audit entry to audit-log.md."""
    _AUDIT_FILE.parent.mkdir(parents=True, exist_ok=True)

    ts     = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")
    status = "✓ success" if not error else f"✗ error: {error}"
    conf   = " [confirmed]" if confirmed else " [read-only]"
    safe_p = _redact(params) if params else ""

    entry = (
        f"\n## [{ts}] {tool} → {action}{conf}\n"
        f"- **status**: {status}\n"
    )
    if safe_p:
        entry += f"- **params**: `{safe_p}`\n"
    if result:
        entry += f"- **result**: {result[:200]}\n"

    if not _AUDIT_FILE.exists():
        _AUDIT_FILE.write_text("# Zara Audit Log\n", encoding="utf-8")

    with _AUDIT_FILE.open("a", encoding="utf-8") as f:
        f.write(entry)


def read_log(lines: int = 50) -> str:
    """Return the last N lines of the audit log."""
    if not _AUDIT_FILE.exists():
        return "(audit log is empty)"
    all_lines = _AUDIT_FILE.read_text(encoding="utf-8").splitlines()
    return "\n".join(all_lines[-lines:])
