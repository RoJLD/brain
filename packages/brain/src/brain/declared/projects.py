"""Contracts (brain.declared): the registry of projects, their stacks, stores and templates."""

from ..contracts import PKG, Contract, keys, unversioned


def _store_schema():
    """The store schema brain init writes, read as the schema diff reads it (its placeholders left out)."""
    from .. import schemadiff
    path = PKG / "templates" / "schemas" / "default.yaml"
    return schemadiff._load(path.name, path.read_text(encoding="utf-8"))


CONTRACTS = (
    Contract("store-schema", "format", "a graph store's schema.yaml (as brain init writes it)", unversioned,
             _store_schema, "templates/schemas/default.yaml"),
    Contract("projects", "format", "projects.yaml", unversioned,
             keys("projects", "KEYS", "REPO_KEYS", "PERIMETERS", "DISTRIBUTIONS")),
    Contract("stacks", "format", "projects.yaml's stacks: (or a project's stacks file): a stack's keys", unversioned,
             keys("stacks", "KEYS", "TIER_KEYS")),
    Contract("template", "format", "a template's template.yaml", unversioned, keys("init", "TEMPLATE_KEYS")),
)
