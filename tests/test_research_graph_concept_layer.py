"""The concept layer (wi-brain-concept-layer): Concept and Mechanism nodes, their edges, and the rules on an edge's props
(schema.yaml ``edge_props``) that research_graph check applies: an analogous_to without its strength, with a strength
outside formal, functional and metaphor, or formal without its mapping, is refused. A schema without the key (an older
store) checks nothing; a rule key a later engine adds is read, never refused."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from research_graph import layers
from research_graph.cli import main
from research_graph.loader import load_store
from research_graph.schema import EdgeProps, parse_edge_props, parse_schema
from research_graph.validate import edge_prop_errors

ANALOGY = {"required": ["strength"], "values": {"strength": ["formal", "functional", "metaphor"]},
           "required_if": {"strength": {"formal": ["mapping"]}}}
NODES = [{"id": "concept-gating", "type": "Concept", "status": "active", "title": "Gating",
          "props": {"definition": "a signal scales what passes"}},
         {"id": "mech-a", "type": "Mechanism", "status": "active", "title": "A", "props": {"kind": "artificial"}},
         {"id": "mech-b", "type": "Mechanism", "status": "active", "title": "B", "props": {"kind": "biological"}},
         {"id": "mech-c", "type": "Mechanism", "status": "active", "title": "C", "props": {"kind": "mathematical"}}]


def _store(root: Path, edges, names=("work", "decisions", "concept"), nodes=NODES) -> Path:
    store = root / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "schema.yaml").write_text(layers.render(layers.compose(list(names))), encoding="utf-8")
    (store / "nodes" / "n.yaml").write_text(yaml.safe_dump(list(nodes)), encoding="utf-8")
    (store / "edges.yaml").write_text(yaml.safe_dump(list(edges)), encoding="utf-8")
    return store


def _check(store: Path, root: Path) -> int:
    return main(["--store", str(store), "--repo-root", str(root), "--no-decisions", "check"])


# --- the rules -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("props, said", [
    (None, ["needs prop strength"]),
    ({}, ["needs prop strength"]),
    ({"strength": ""}, ["needs prop strength"]),
    ({"strength": "vibes"}, ["prop strength is 'vibes', not one of formal, functional, metaphor"]),
    ({"strength": "formal"}, ["needs prop mapping when strength is formal"]),
    ({"strength": "formal", "mapping": ""}, ["needs prop mapping when strength is formal"]),
    ({"strength": "formal", "mapping": "h = v_m"}, []),
    ({"strength": "functional"}, []),
    ({"strength": "metaphor", "breaks_at": "everywhere"}, []),
    ("not a mapping", ["needs prop strength"]),
])
def test_an_analogy_s_props_against_its_rules(props, said):
    rules = parse_edge_props({"analogous_to": ANALOGY}, {"analogous_to"})["analogous_to"]
    assert rules.errors(props) == said


def test_the_rules_are_optional_and_checked_for_shape():
    base = {"node_types": ["A"], "edge_types": ["e"], "statuses": ["s"]}
    assert parse_schema(base).edge_props == {}   # a store before the key: nothing checked
    s = parse_schema({**base, "edge_props": {"e": {"required": ["x"], "values": {"x": ["1", "2"]}}}})
    assert s.edge_props == {"e": EdgeProps(("x",), {"x": ("1", "2")}, {})}
    assert s.edge_prop_errors("e", {"x": "3"}) == ["prop x is '3', not one of 1, 2"]
    assert s.edge_prop_errors("other", {}) == []
    for bad, says in (({"edge_props": {"z": {}}}, "unknown edge type 'z'"),
                      ({"edge_props": ["e"]}, "a mapping of names"),
                      ({"edge_props": {"e": {"required": "x"}}}, r"edge_props\[e\].required: a list of names"),
                      ({"edge_props": {"e": {"values": {"x": "1"}}}}, r"values\[x\]: a list of values"),
                      ({"edge_props": {"e": {"values": {"x": [{"a": 1}]}}}}, r"values\[x\]: a list of values"),
                      ({"edge_props": {"e": {"required_if": {"x": ["y"]}}}}, r"required_if\[x\]: a mapping")):
        with pytest.raises(ValueError, match=says):
            parse_schema({**base, **bad})


def test_a_rule_key_of_a_later_engine_is_read_never_refused():
    """An older engine reads the schema a newer one wrote: the entry's unknown key is left out of the check, the known
    ones still hold."""
    s = parse_schema({"node_types": ["A"], "edge_types": ["e"], "statuses": ["s"],
                      "edge_props": {"e": {"required": ["x"], "types": {"x": "number"}}}})
    assert s.edge_prop_errors("e", {"x": "not a number"}) == []
    assert s.edge_prop_errors("e", {}) == ["needs prop x"]
    # numbers in a value list (a later layer's year, a score) are read as text, never refused
    n = parse_schema({"node_types": ["A"], "edge_types": ["e"], "statuses": ["s"],
                      "edge_props": {"e": {"values": {"year": [2014, 2015]}}}})
    assert n.edge_prop_errors("e", {"year": 2014}) == [] and n.edge_prop_errors("e", {"year": "2014"}) == []
    assert n.edge_prop_errors("e", {"year": 1999}) == ["prop year is 1999, not one of 2014, 2015"]


def test_a_block_rendered_rule_keeps_its_odd_keys_as_text():
    """A value used as a key (yes, on, 1.0) reads back as written, not as a bool or a number."""
    data = {"node_types": ["A"], "edge_types": ["e"], "statuses": ["s"],
            "edge_props": {"e": {"required_if": {"answer_given_by_the_reviewer": {"yes": ["why_the_reviewer_said_so"],
                                                                                   "on": ["the_switch_position"],
                                                                                   "1.0": ["the_version_note"]}}}}}
    text = layers.render(data)
    assert yaml.safe_load(text) == data and max(map(len, text.splitlines())) <= layers.WIDTH


# --- research_graph check -----------------------------------------------------------------------------------------

def test_check_refuses_an_analogy_without_strength_and_a_formal_one_without_mapping(tmp_path, capsys):
    store = _store(tmp_path, [{"from": "mech-a", "to": "mech-b", "type": "analogous_to"},
                              {"from": "mech-a", "to": "mech-c", "type": "analogous_to",
                               "props": {"strength": "formal"}},
                              {"from": "mech-b", "to": "mech-c", "type": "analogous_to",
                               "props": {"strength": "close enough"}},
                              {"from": "mech-c", "to": "concept-gating", "type": "realizes",
                               "props": {"degree": "most"}}])
    assert _check(store, tmp_path) == 1
    err = capsys.readouterr().err
    assert "edge mech-a->mech-b: analogous_to needs prop strength (schema.yaml edge_props)" in err
    assert "edge mech-a->mech-c: analogous_to needs prop mapping when strength is formal" in err
    assert "edge mech-b->mech-c: analogous_to prop strength is 'close enough', not one of formal" in err
    assert "edge mech-c->concept-gating: realizes prop degree is 'most', not one of full, partial" in err


def test_check_passes_a_well_formed_concept_graph(tmp_path, capsys):
    store = _store(tmp_path, [{"from": "mech-a", "to": "mech-b", "type": "analogous_to",
                               "props": {"strength": "functional", "breaks_at": "no spikes"}},
                              {"from": "mech-a", "to": "mech-c", "type": "analogous_to",
                               "props": {"strength": "formal", "mapping": "h = x(t)"}},
                              {"from": "mech-a", "to": "concept-gating", "type": "realizes"}])
    assert _check(store, tmp_path) == 0, capsys.readouterr().err


def test_a_mechanism_analogous_to_a_concept_is_outside_the_endpoints(tmp_path, capsys):
    """The category error the two types exist to forbid (spec § 2.1)."""
    store = _store(tmp_path, [{"from": "mech-a", "to": "concept-gating", "type": "analogous_to",
                               "props": {"strength": "metaphor"}}])
    assert _check(store, tmp_path) == 1
    assert "analogous_to from Mechanism to Concept is outside its endpoints" in capsys.readouterr().err


def test_a_concept_without_definition_or_a_mechanism_without_kind_does_not_load(tmp_path):
    from research_graph.loader import ValidationError
    bare = [{"id": "concept-x", "type": "Concept", "status": "proposed", "title": "X"},
            {"id": "mech-x", "type": "Mechanism", "status": "proposed", "title": "X"}]
    with pytest.raises(ValidationError, match="Concept needs props definition"):
        load_store(_store(tmp_path, [], nodes=bare))


def test_an_overlay_s_edges_are_left_to_its_own_check():
    import networkx as nx
    g = nx.DiGraph()
    g.add_edge("mech-a", "mech-b", type="analogous_to", props={}, overlay="other")
    schema = parse_schema(layers.compose(["concept"]))
    assert edge_prop_errors(g, schema) == []
    g.add_edge("mech-b", "mech-a", type="analogous_to", props={})
    assert edge_prop_errors(g, schema) == ["edge mech-b->mech-a: analogous_to needs prop strength (schema.yaml "
                                           "edge_props)"]


# --- the layer in the catalogue ------------------------------------------------------------------------------------

def test_the_layer_s_names_are_its_build_adr_s():
    """The one-way door (spec § 9): the type names, the edge names and the strengths are those the ADR fixed."""
    la = layers.catalogue()["concept"]
    assert set(la.node_types) == {"Concept", "Mechanism"} and la.version == 1 and la.requires == ()
    assert set(la.edges) == {"realizes", "analogous_to", "special_case_of", "derived_from", "requires", "enables",
                             "implements", "uses", "instance_of", "tests", "defined_in"}
    assert la.edge_props["analogous_to"] == ANALOGY
    assert la.edge_props["realizes"] == {"values": {"degree": ["full", "partial"]}}
    assert not la.edges["uses"] and not la.edges["tests"]   # names other layers own: no pairs


def test_a_layer_s_rules_name_its_own_edges_and_two_layers_never_differ_on_one():
    base = {"name": "lab", "version": 1, "title": "t", "mode": "written", "node_types": {"Bench": "a bench"},
            "statuses": ["active"], "edge_types": {"sits_on": {"why": "w"}}}
    assert layers.parse_layer({**base, "edge_props": {"sits_on": {"required": ["how"]}}}).edge_props == \
        {"sits_on": {"required": ["how"]}}
    with pytest.raises(layers.LayerError, match="not one of its edges 'analogous_to'"):
        layers.parse_layer({**base, "edge_props": {"analogous_to": {"required": ["x"]}}})
    twin = layers.parse_layer({**base, "name": "twin", "node_types": {"Stool": "s"},
                               "edge_types": {"analogous_to": {"why": "w"}},
                               "edge_props": {"analogous_to": {"required": ["colour"]}}})
    with pytest.raises(layers.LayerError, match="edge analogous_to: prop rules in layers concept and twin differ"):
        layers.compose(["concept", "twin"], extra={"twin": twin})


def test_the_rules_render_as_a_block_that_reads_back_in_width():
    data = layers.compose(["concept"])
    text = layers.render(data)
    assert "edge_props:\n  analogous_to:\n    required: [strength]\n" in text
    assert yaml.safe_load(text) == data and max(map(len, text.splitlines())) <= layers.WIDTH


def test_adding_the_layer_writes_its_rules_and_the_store_s_own_edge_keeps_none(tmp_path, capsys):
    """A store that already has an edge named analogous_to (its own layer, no rules) keeps its edges as they were: the
    layer never starts refusing the props of old edges; a clean store gets the rules."""
    clean = tmp_path / "clean"
    assert main(["--store", str(clean / "graph"), "--repo-root", str(clean), "init"]) == 0
    assert main(["--store", str(clean / "graph"), "layers", "add", "concept", "--write"]) == 0
    data = yaml.safe_load((clean / "graph" / "schema.yaml").read_text(encoding="utf-8"))
    assert data["edge_props"]["analogous_to"] == ANALOGY
    assert {"layer": "concept", "version": 1} in data["templates"]

    own = tmp_path / "own"
    assert main(["--store", str(own / "graph"), "--repo-root", str(own), "init"]) == 0
    path = own / "graph" / "schema.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("edge_types: [", "edge_types: [analogous_to, ", 1),
                    encoding="utf-8")
    capsys.readouterr()
    assert main(["--store", str(own / "graph"), "layers", "add", "concept", "--write"]) == 0
    assert "analogous_to already in the store without prop rules: their props left unchecked" in capsys.readouterr().out
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert "analogous_to" not in data.get("edge_props", {}) and data["edge_props"]["realizes"]


def test_adding_the_layer_keeps_a_rule_the_store_states_for_one_of_its_edges(tmp_path, capsys):
    """A store that already rules analogous_to (its own layer) takes the concept layer: its rule is kept as written,
    the plan is not refused, and the layer's other rules are added."""
    root = tmp_path / "own"
    assert main(["--store", str(root / "graph"), "--repo-root", str(root), "init"]) == 0
    path = root / "graph" / "schema.yaml"
    text = path.read_text(encoding="utf-8").replace("edge_types: [", "edge_types: [analogous_to, ", 1)
    path.write_text(text + "edge_props:\n  analogous_to: {required: [strength, breaks_at]}\n", encoding="utf-8")
    capsys.readouterr()
    assert main(["--store", str(root / "graph"), "layers", "add", "concept", "--write"]) == 0, capsys.readouterr()
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert data["edge_props"]["analogous_to"] == {"required": ["strength", "breaks_at"]}
    assert data["edge_props"]["realizes"] == {"values": {"degree": ["full", "partial"]}}


def test_an_upgrade_keeps_the_store_s_own_rules(tmp_path):
    """An upgrade only adds: a rule the store holds for an edge (its own, or an earlier version's) is never replaced."""
    store = _store(tmp_path, [], names=("work", "decisions", "concept"))
    path = store / "schema.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["edge_props"]["analogous_to"] = {"required": ["strength", "breaks_at"]}
    data["templates"] = [t if t["layer"] != "concept" else {"layer": "concept", "version": 0}
                         for t in data["templates"]]
    path.write_text(layers.render(data), encoding="utf-8")
    plan = layers.upgrade_plan(store, ["concept"])
    assert not plan.problems, plan.problems
    assert yaml.safe_load(plan.after)["edge_props"]["analogous_to"] == {"required": ["strength", "breaks_at"]}
