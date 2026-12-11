"""The keys a layer file says of itself for the graph atlas (wi-brain-graph-atlas-registry; GA-3): ``typology``,
``role`` and ``speciality``, each from a vocabulary closed with ``other``; a value the engine does not know is read,
never refused; ``research_graph layers`` shows them."""

from __future__ import annotations

import json

import pytest

from research_graph import layers
from research_graph.cli import main

# The five specialities (decided 2026-12-10) and the layers each groups.
SPECIALITIES = {
    "development": {"work", "features", "code", "docs_tests", "delivery"},
    "decisions": {"decisions", "records", "rules", "lessons", "settings"},
    "operations": {"operations", "fleet"},
    "research": {"research", "data"},
    "knowledge": {"concept", "tech", "ideas"},
}

BASE = {"name": "gadgets", "version": 1, "title": "Gadgets", "mode": "written",
        "node_types": {"Gadget": "a gadget"}, "statuses": ["active"]}


def test_every_catalogue_layer_says_its_typology_role_and_speciality_from_the_vocabularies():
    for la in layers.catalogue().values():
        said = la.atlas()
        assert said["typology"] in layers.TYPOLOGIES, la.name
        assert said["role"] in layers.ROLES, la.name
        assert said["speciality"] in layers.SPECIALITIES, la.name
        # a generated layer's role is generated, a written one a source of truth
        assert said["role"] == ("generated" if la.mode == "generated" else "source"), la.name


def test_the_specialities_are_ga_3_s_five_groups():
    got: dict[str, set[str]] = {}
    for la in layers.catalogue().values():
        got.setdefault(la.atlas()["speciality"], set()).add(la.name)
    assert got == SPECIALITIES


def test_each_vocabulary_is_closed_with_other():
    for vocabulary in (layers.TYPOLOGIES, layers.ROLES, layers.SPECIALITIES):
        assert vocabulary[-1] == "other" and len(set(vocabulary)) == len(vocabulary)


def test_the_keys_are_optional_and_an_unknown_value_is_read_never_refused():
    assert layers.parse_layer(dict(BASE)).atlas() == {"typology": None, "role": None, "speciality": None}
    newer = layers.parse_layer({**BASE, "typology": "hypergraph", "role": "mirror", "speciality": "logistics"})
    assert newer.atlas() == {"typology": "hypergraph", "role": "mirror", "speciality": "logistics"}


@pytest.mark.parametrize("value", ["Two words", "", 3, ["source"], "-lead", "a_b"])
def test_a_value_that_is_not_one_word_is_refused(value):
    with pytest.raises(layers.LayerError, match="role is one word"):
        layers.parse_layer({**BASE, "role": value})


def test_layers_shows_the_keys(capsys):
    assert main(["layers", "--json"]) == 0
    rows = {r["layer"]: r for r in json.loads(capsys.readouterr().out)["layers"]}
    assert rows["work"]["speciality"] == "development" and rows["records"]["role"] == "generated"
    assert rows["docs_tests"]["typology"] == "link-graph"
    assert main(["layers", "show", "settings"]) == 0
    assert "atlas: typology property-multigraph, role generated, speciality decisions" in capsys.readouterr().out
