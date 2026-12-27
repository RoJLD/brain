"""Contracts (brain.declared): the texts a person writes for a generated document, and the documentation graph."""

from ..contracts import Contract, id_v, schema_contract, schema_surface

CONTRACTS = (
    schema_contract("readme", "format", "readme.yaml"),
    schema_contract("reference", "format", "docs/reference.yaml"),
    schema_contract("notes", "format", "a note's front matter"),
    Contract("docgraph", "format", "a documentation graph (docgraph/v<N>)", id_v("docgraph"),
             schema_surface("docgraph"), "schemas/docgraph.schema.json"),
)
