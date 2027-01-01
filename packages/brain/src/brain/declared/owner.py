"""Contracts (brain.declared): the owner's card and dossier."""

from ..contracts import Contract, schema_contract


def _owner_v() -> int:
    from .. import owner
    return owner.V


def _owner_surface() -> dict:
    """What a reader of brain owner sections --json, and of the owner's files, keeps reading (brain.owner): the keys,
    the reaches, each field's class and reach, the dossier's reach, each section's floor and Anthropos extension. The
    values are the vocabulary itself, frozen: a floor lowered, a reach widened or a section renamed shows here. A title
    is prose, left out."""
    from .. import owner
    return {**{f"keys.{k}": list(v) for k, v in owner.KEYS.items()}, "reaches": list(owner.REACHES),
            "fields": {k: list(v) for k, v in owner.FIELDS.items()},
            "dossier": {"reach": owner.DOSSIER_REACH},
            "sections": {s.id: [s.floor, s.anthropos or None] for s in owner.SECTIONS}}


CONTRACTS = (
    schema_contract("owner-card", "format", "notes/owner/card.yaml, the owner's card (brain.owner)"),
    schema_contract("owner-dossier", "format", "notes/owner/dossier/<section>.yaml, a section of the owner's "
                    "dossier (brain.owner)"),
    Contract("owner-sections", "output", "brain owner sections --json: the dossier's frozen section ids with their "
             "floor and their Anthropos extension, the card's fields with their class and reach, the dossier's "
             "reach (its v)",
             _owner_v, _owner_surface),
)
