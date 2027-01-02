"""Contracts (brain.declared): the brain's own settings: config.json, its people, its permissions, its scope tree."""

from ..contracts import schema_contract

CONTRACTS = (
    schema_contract("config", "format", "config.json"),
    schema_contract("members", "format", "members.yaml"),
    schema_contract("permissions", "format", "permissions.yaml"),
    schema_contract("scopes", "format", "scopes.yaml"),
)
