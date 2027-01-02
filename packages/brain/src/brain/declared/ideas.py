"""Contracts (brain.declared): the ideas that come before the backlog."""

from ..contracts import schema_contract

CONTRACTS = (
    schema_contract("ideas", "output", "brain ideas --json"),
)
