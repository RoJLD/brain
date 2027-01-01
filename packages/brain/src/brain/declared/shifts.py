"""Contracts (brain.declared): a shift's data."""

from ..contracts import schema_contract

CONTRACTS = (
    schema_contract("shift", "format", "a shift's data: its sheet's front matter, or a .yaml file beside a frozen "
                    "sheet (brain.shiftsheet)"),
)
