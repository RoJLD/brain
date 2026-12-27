"""Contracts (brain.declared): the owner's focus and the messages' acks."""

from ..contracts import schema_contract

CONTRACTS = (
    schema_contract("focus", "format", "<BRAIN_HOME>/ledger/focus/<yyyy-mm>.jsonl"),
    schema_contract("ack", "format", "<BRAIN_HOME>/ledger/acks-<yyyy-mm>.jsonl (brain.acks)"),
)
