"""Contracts (brain.declared): a note's left sections."""

from ..contracts import Contract, const_v


def _leftovers_surface() -> dict:
    """What a note's writer and a check's reader keep (brain.leftovers): the sections read, the id prefixes an unknown
    id is an error with, the points' kinds and the report's keys."""
    from .. import leftovers
    return {"format": leftovers.FORMAT, "sections": list(leftovers.SECTIONS), "id_prefixes": list(leftovers.ID_PREFIXES),
            "kinds": list(leftovers.KINDS), "report": list(leftovers.REPORT_KEYS), "point": list(leftovers.POINT_KEYS)}


CONTRACTS = (
    Contract("leftovers", "format", "a note's left sections (## Left, Not done, Follow-up, For whoever continues) "
             "and brain leftovers check --json (leftovers/v<N>)", const_v("leftovers", "FORMAT"),
             _leftovers_surface),
)
