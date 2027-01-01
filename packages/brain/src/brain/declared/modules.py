"""Contracts (brain.declared): the module registry, its presets, its catalogue and its pages."""

from ..contracts import Contract, id_v, schema_contract, schema_surface


def _entries_v() -> int:
    from .. import hubentries
    return hubentries.V


def _entries_surface() -> dict:
    """What a reader of brain modules --entries --json keeps reading (brain.hubentries): the document's and an
    entry's keys; the addresses are the registry's data."""
    from .. import hubentries
    return {k: list(v) for k, v in hubentries.KEYS.items()}


CONTRACTS = (
    schema_contract("modules", "format", "modules.yaml"),
    schema_contract("personas", "format", "personas.yaml"),
    Contract("catalogue", "format", "a module catalogue (catalogue/v<N>)", id_v("catalogue"),
             schema_surface("catalogue"), "schemas/catalogue.schema.json"),
    Contract("modules-entries", "output", "brain modules --entries --json: the pages of the registry's "
             "realisations (its v)", _entries_v, _entries_surface),
)
