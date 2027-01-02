"""Contracts (brain.declared): the owner's focus, the messages' acks and the MCP server's calls."""

from ..contracts import schema_contract

CONTRACTS = (
    schema_contract("focus", "format", "<BRAIN_HOME>/ledger/focus/<yyyy-mm>.jsonl"),
    schema_contract("ack", "format", "<BRAIN_HOME>/ledger/acks-<yyyy-mm>.jsonl (brain.acks)"),
    schema_contract("mcp-call", "format", "<BRAIN_HOME>/ledger/mcp-calls-<yyyy-mm>.jsonl (brain.actor)"),
)
