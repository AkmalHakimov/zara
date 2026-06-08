"""Tenant domain models and validation."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


_TENANT_RE = re.compile(r"^[a-zA-Z0-9_\-\.@:]{1,256}$")


def validate_tenant_id(tenant_id: str | None) -> str:
    """
    Validate and return a clean tenant_id.

    Raises ValueError for None, empty string, or invalid characters so that
    no operation can proceed without an explicit tenant.
    """
    if not tenant_id:
        raise ValueError("tenant_id is required and must not be empty")
    if not _TENANT_RE.match(tenant_id):
        raise ValueError(
            f"tenant_id {tenant_id!r} contains invalid characters. "
            "Allowed: a-z A-Z 0-9 _ - . @ :"
        )
    return tenant_id


@dataclass
class TenantRecord:
    """Minimal representation of a registered tenant."""

    tenant_id: str
    display_name: str = ""
    created_at: datetime = field(default_factory=datetime.utcnow)
    metadata: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        validate_tenant_id(self.tenant_id)
