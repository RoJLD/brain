"""Contracts (brain.declared): what a tenant's brain tells the operator that mounts it."""

from ..contracts import schema_contract

CONTRACTS = (
    schema_contract("tenant-export", "format", "a tenant's export, the file a mount's tenant: {export: ...} names "
                    "(docs/tenant-export.md)"),
)
