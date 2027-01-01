"""Contracts (brain.declared): what a session of a project gets."""

from ..contracts import schema_contract

CONTRACTS = (
    schema_contract("workspace", "format", "<BRAIN_HOME>/cache/workspace/<project>[--<item>].json and brain "
                    "workspace explain --json"),
)
