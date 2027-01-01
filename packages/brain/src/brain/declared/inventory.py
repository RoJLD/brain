"""Contracts (brain.declared): the machines and the stacks the read projects declare."""

from ..contracts import schema_contract

CONTRACTS = (
    schema_contract("machines", "output", "brain machines --json: the machines the read projects declare, by a "
                    "closed list of fields (machines/v<N>)"),
    schema_contract("stack-health", "output", "brain health --json: the state of each stack read"),
)
