"""Contracts (brain.declared): a journal's or a decision log's fragment."""

from ..contracts import Contract


def _log_fragment_v() -> int:
    from research_graph import fragments
    return fragments.FORMAT


def _log_fragment_surface() -> dict:
    """What a log fragment's reader keeps reading (research_graph.fragments): its front matter's keys, its kinds, the
    rule for an unknown key or a newer format, and its id's form."""
    from research_graph import fragments
    return {"keys": list(fragments.KEYS), "kinds": list(fragments.KINDS), "advisory": list(fragments.ADVISORY),
            "name": fragments.NAME_RE.pattern}


CONTRACTS = (
    Contract("log-fragment", "format", "a journal's or a decision log's fragment, notes/<log>/<id>.md (its front "
             "matter's format)", _log_fragment_v, _log_fragment_surface),
)
