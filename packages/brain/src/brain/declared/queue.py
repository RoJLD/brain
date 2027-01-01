"""Contracts (brain.declared): what waits on the owner, and every open item in one order."""

from ..contracts import Contract, const_v, schema_contract


def _next_all_surface() -> dict:
    """What a reader of brain next --all --json keeps reading (brain.backlog): its keys by object, the states and the
    bands of what an item frees; the projects and the items are the stores' data."""
    from .. import backlog
    return {k: list(v) for k, v in backlog.KEYS.items()}


CONTRACTS = (
    schema_contract("queue", "output", "brain queue --json"),
    Contract("next-all", "output", "brain next --all --json and --scope REF --json: every project's row and the "
             "open items in one order (next-all/v<N>)", const_v("backlog", "FORMAT"), _next_all_surface),
)
