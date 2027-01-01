"""Contracts (brain.declared): the machine's counters and their history."""

from ..contracts import schema_contract

CONTRACTS = (
    schema_contract("sample", "format", "brain sample's lines (--out FILE) and the machine's history, "
                    "<BRAIN_HOME>/ledger/machine-<yyyy-mm-dd>.jsonl (brain.sampletick)"),
    schema_contract("sample-hour", "format", "<BRAIN_HOME>/ledger/machine-hours-<yyyy-mm>.jsonl "
                    "(brain.sampletick)"),
)
