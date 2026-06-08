"""Tenant identity and validation for Zara's multi-tenant memory platform."""
from zara.tenancy.models import TenantRecord, validate_tenant_id

__all__ = ["TenantRecord", "validate_tenant_id"]
