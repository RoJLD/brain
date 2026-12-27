"""Contracts (brain.declared): brain serve's read API."""

from ..contracts import Contract, const_v, schema_surface

CONTRACTS = (
    Contract("brain-api", "interface", "brain serve's HTTP read API: its paths, envelope and error (brain-api/v<N>)",
             const_v("readapi", "API"), schema_surface("brain-api"), "schemas/brain-api.schema.json"),
)
