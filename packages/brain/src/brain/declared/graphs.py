"""Contracts (brain.declared): the graphs' layers, exports, atlas and search."""

from ..contracts import Contract, graph_layers, unversioned


def _jsonld_v() -> int:
    from .. import jsonld
    return jsonld.V


def _jsonld_surface() -> dict:
    """What a brain-graph-jsonld reader keeps reading (brain.jsonld): the format's name, its prefixes, fields, header
    type and the standard IRIs its types and edges take; a store's own types, edges and props are its data."""
    from .. import jsonld
    return {"format": jsonld.FORMAT, "prefixes": jsonld.PREFIXES, "fields": jsonld.FIELDS, "aliases": jsonld.ALIASES,
            "header": jsonld.HEADER, "type_classes": jsonld.TYPE_CLASSES, "edge_iris": jsonld.EDGE_IRIS}


def _atlas_v() -> int:
    from .. import atlas
    return atlas.ATLAS


def _atlas_surface() -> dict:
    """What a reader of brain graphs --atlas --json keeps reading (brain.atlas): its keys by object and its closed
    vocabularies, the layer files' included (research_graph.layers); a graph's own counts and names are its data."""
    from research_graph import layers

    from .. import atlas
    return {**{k: list(v) for k, v in atlas.KEYS.items()}, "prefix": atlas.PREFIX,
            "typologies": list(layers.TYPOLOGIES), "roles": list(layers.ROLES),
            "specialities": list(layers.SPECIALITIES)}


def _graphs_search_v() -> int:
    from .. import graphsearch
    return graphsearch.V


def _graphs_search_surface() -> dict:
    """What a reader of brain graphs search --json keeps reading (brain.graphsearch): its keys by object and its
    engines; the hits themselves are the stores' data."""
    from .. import graphsearch
    return {**{k: list(v) for k, v in graphsearch.KEYS.items()}, "engines": list(graphsearch.ENGINES)}


def _lens_v() -> int:
    from .. import lensgraph
    return lensgraph.V


def _lens_surface() -> dict:
    """What a brain-graph-lens reader keeps reading (brain.lensgraph): the format's name, the node label, the backend,
    the properties a node's fields become, the names a prop steps aside for, and the freshness' source; a store's own
    types, edges and props are its data."""
    from .. import lensgraph
    return {"format": lensgraph.FORMAT, "label": lensgraph.LABEL, "backend": lensgraph.BACKEND,
            "fields": lensgraph.FIELDS, "reserved": sorted(lensgraph.RESERVED),
            "freshness_source": lensgraph.FRESHNESS_SOURCE}


CONTRACTS = (
    Contract("graph-layers", "format", "research_graph's layer catalogue (templates/layers/<name>.yaml, each "
             "with its version)", unversioned, graph_layers),
    Contract("graph-jsonld", "format", "brain graph export --format jsonld's document (brain-graph-jsonld, its "
             "header's brain:v)", _jsonld_v, _jsonld_surface),
    Contract("graph-lens", "format", "brain graph export --format lens's document (brain-graph-lens, its meta.v)",
             _lens_v, _lens_surface),
    Contract("graphs-atlas", "output", "brain graphs --atlas --json: the atlas's keys beside brain graphs --json "
             "v 1's (its atlas key)", _atlas_v, _atlas_surface),
    Contract("graphs-search", "output", "brain graphs search --json: the hits, the stores searched and those left "
             "out (its v)", _graphs_search_v, _graphs_search_surface),
)
