"""Contracts (brain.declared): the brain's loops."""

from ..contracts import schema_contract

CONTRACTS = (
    schema_contract("loops", "format", "loops.yaml (brain.loops)"),
)
