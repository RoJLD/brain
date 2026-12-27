"""Contracts (brain.declared): the records and the ledger's events."""

from ..contracts import schema_contract

CONTRACTS = (
    schema_contract("ddr", "format", "records/ddr/<id>.yaml"),
    schema_contract("sr", "format", "records/sr/<yyyy-mm>/<id>.yaml"),
    schema_contract("ar", "format", "records/ar/<yyyy-mm>.jsonl"),
    schema_contract("event", "format", "the ledger's event lines"),
)
