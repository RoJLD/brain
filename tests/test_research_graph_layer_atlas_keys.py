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


# --- wi-brain-graph-specialities: the catalogue grouped by speciality --------------------------------------------

def test_speciality_groups_put_ga_3_s_order_first_then_an_unknown_word_then_the_unsaid():
    pairs = [(None, "own"), ("knowledge", "tech"), ("logistics", "trucks"), ("development", "work"),
             ("", "blank"), ("aviation", "planes"), ("development", "code")]
    assert layers.speciality_groups(pairs) == [
        ("development", ["work", "code"]),          # the items keep their given order inside a group
        ("knowledge", ["tech"]),
        ("aviation", ["planes"]), ("logistics", ["trucks"]),   # a newer catalogue's word: shown, sorted, never refused
        (None, ["own", "blank"]),                   # no speciality (an empty word counts as none)
    ]
    assert layers.speciality_groups([]) == []


def test_layers_by_speciality_prints_each_group_and_its_layers(capsys):
    assert main(["layers", "--by-speciality"]) == 0
    out = capsys.readouterr().out.splitlines()
    heads = [line for line in out if not line.startswith(" ")]
    assert heads == ["development", "decisions", "operations", "research", "knowledge"]
    group, got = None, {}
    for line in out:
        if line.startswith("  "):
            got.setdefault(group, set()).add(line.split()[0])
        else:
            group = line
    assert got == SPECIALITIES


def test_layers_by_speciality_json_adds_by_speciality_and_keeps_the_rows(capsys):
    assert main(["layers", "--json"]) == 0
    plain = json.loads(capsys.readouterr().out)
    assert "by_speciality" not in plain                      # the plain document is unchanged
    assert main(["layers", "--by-speciality", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["layers"] == plain["layers"] and doc["store"] is None
    assert [g["speciality"] for g in doc["by_speciality"]] == ["development", "decisions", "operations", "research",
                                                               "knowledge"]
    assert {g["speciality"]: set(g["layers"]) for g in doc["by_speciality"]} == SPECIALITIES


def test_layers_by_speciality_marks_the_stores_layers(tmp_path, capsys):
    store = tmp_path / "graph"
    assert main(["--store", str(store), "--repo-root", str(tmp_path), "init", "--owner", "Someone", "--layers",
                 "work"]) == 0
    capsys.readouterr()
    assert main(["--store", str(store), "layers", "--by-speciality"]) == 0
    out = capsys.readouterr().out
    assert "development\n" in out and "\n  * work " in out and "\n    code " in out
    assert out.rstrip().splitlines()[-1].startswith(f"* in {store}")
