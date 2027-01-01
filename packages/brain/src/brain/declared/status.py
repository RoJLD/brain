"""Contracts (brain.declared): a machine's inventory and a brick's lifecycle report."""

from ..contracts import Contract, const_v, schema_contract, schema_surface

CONTRACTS = (
    Contract("status", "output", "brain doctor --json (brain.status/v<N>)", const_v("probe", "SCHEMA"),
             schema_surface("status"), "schemas/status.schema.json"),
    schema_contract("lifecycle-report", "format", "a brick's lifecycle report (lifecycle.report/v<N>): the one "
                    "document a verb prints when asked for JSON; the engine's: brain release verify --json"),
)
