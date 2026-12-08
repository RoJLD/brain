"""wi-brain-concept-layer: the concept layer added to a brain-made store and to the store of every older release, its
nodes and edges written by brain item add|link, and the writers' door on an edge's props (graph.check_edge_props, the
rules research_graph check applies: schema.yaml edge_props), refused whole before anything is written; brain schema
diff reads a new rule as a narrowing."""

import shutil
from pathlib import Path

import pytest
from brain import cli, graph, schemadiff

from research_graph.cli import main as rg_main

DEFAULT = Path(cli.__file__).parent / "templates" / "schemas" / "default.yaml"
FIXTURES = Path(__file__).parent / "fixtures" / "stores"


@pytest.fixture
def lab(tmp_path, monkeypatch):
    """A brain-made store (brain init's default schema) with the concept layer added by research_graph layers add."""
    root = tmp_path / "lab"
    store = root / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(DEFAULT.read_text(encoding="utf-8").replace("{owner_line}", ""),
                                       encoding="utf-8")
    (store / "edges.yaml").write_text("", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    (tmp_path / "projects.yaml").write_text(f"lab: {{root: {root.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.chdir(root)
    assert rg_main(["--store", str(store), "layers", "add", "concept", "--write"]) == 0
    return root, store


def brain(*argv) -> int:
    return cli.main(list(argv))


def _seed(capsys) -> None:
    for nid, kind in (("mech-lstm-gate", "artificial"), ("mech-neuromodulation", "biological"),
                      ("mech-euler-step", "mathematical")):
        assert brain("item", "add", nid, "--type", "Mechanism", "--status", "active", "--title", nid, "--prop",
                     f"kind={kind}", "--file", "nodes/concepts.yaml") == 0
    assert brain("item", "add", "concept-gating", "--type", "Concept", "--status", "active", "--title", "Gating",
                 "--prop", "definition=a signal scales what passes", "--file", "nodes/concepts.yaml") == 0
    capsys.readouterr()


def _edges_text(store: Path) -> str:
    f = store / "edges" / "concepts.yaml"
    return f.read_text(encoding="utf-8") if f.exists() else ""


def _link(*argv) -> int:
    return brain("item", "link", *argv, "--edges-file", "edges/concepts.yaml")


@pytest.mark.parametrize("props, said", [
    ((), "needs prop strength"),
    (("strength=",), "needs prop strength"),
    (("strength=close",), "prop strength is 'close', not one of formal, functional, metaphor"),
    (("strength=formal",), "needs prop mapping when strength is formal"),
    (("strength=formal", "mapping="), "needs prop mapping when strength is formal"),
])
def test_link_refuses_an_analogy_that_breaks_its_rules_and_writes_nothing(lab, capsys, props, said):
    _, store = lab
    _seed(capsys)
    before = _edges_text(store)
    argv = [x for p in props for x in ("--prop", p)]
    assert _link("mech-lstm-gate", "analogous_to", "mech-euler-step", *argv) == 1
    err = capsys.readouterr().err
    assert f"mech-lstm-gate -> mech-euler-step: analogous_to {said}" in err and "(schema.yaml edge_props)" in err
    assert _edges_text(store) == before


def test_link_writes_a_well_formed_analogy_and_check_passes(lab, capsys):
    root, store = lab
    _seed(capsys)
    assert _link("mech-lstm-gate", "analogous_to", "mech-neuromodulation", "--prop", "strength=functional",
                 "--prop", "breaks_at=no spikes") == 0
    assert _link("mech-euler-step", "analogous_to", "mech-lstm-gate", "--prop", "strength=formal", "--prop",
                 "mapping=h = x(t); the step = dt") == 0
    assert _link("mech-lstm-gate", "realizes", "concept-gating", "--prop", "degree=full") == 0
    assert _link("mech-neuromodulation", "realizes", "concept-gating", "--prop", "degree=some") == 1
    assert "realizes prop degree is 'some', not one of full, partial" in capsys.readouterr().err
    assert rg_main(["--store", str(store), "--repo-root", str(root), "--no-decisions", "check"]) == 0, \
        capsys.readouterr().err


def test_add_refuses_an_edge_that_breaks_a_rule_before_its_node_is_written(lab, capsys):
    """Every writer passes the same door: brain item add's edges are checked before the node is written, so a refused
    edge leaves no node behind (a store's own rule on part_of here)."""
    _, store = lab
    path = store / "schema.yaml"
    path.write_text(path.read_text(encoding="utf-8") + "  part_of: {required: [why]}\n", encoding="utf-8")
    assert brain("item", "add", "ms-a", "--type", "Milestone", "--status", "pending", "--title", "A") == 0
    nodes = (store / "nodes" / "work.yaml").read_text(encoding="utf-8")
    assert brain("item", "add", "wi-a", "--title", "A", "--milestone", "ms-a") == 1
    assert "wi-a -> ms-a: part_of needs prop why" in capsys.readouterr().err
    assert (store / "nodes" / "work.yaml").read_text(encoding="utf-8") == nodes


def test_append_edges_refuses_the_whole_batch(lab, capsys):
    _, store = lab
    _seed(capsys)
    good = {"from": "mech-lstm-gate", "to": "concept-gating", "type": "realizes"}
    bad = {"from": "mech-lstm-gate", "to": "mech-neuromodulation", "type": "analogous_to"}
    with pytest.raises(graph.GraphError, match="analogous_to needs prop strength"):
        graph.append_edges(store, [good, bad], "edges/concepts.yaml")
    assert _edges_text(store) == ""


def test_a_schema_without_rules_checks_nothing(tmp_path):
    store = tmp_path / "graph"
    store.mkdir()
    (store / "schema.yaml").write_text(DEFAULT.read_text(encoding="utf-8").replace("{owner_line}", ""),
                                       encoding="utf-8")
    graph.check_edge_props(store, [{"from": "a", "to": "b", "type": "depends_on", "props": {"anything": 1}}])


@pytest.mark.parametrize("version", sorted(p.name for p in FIXTURES.iterdir()
                                           if (p / "brain" / "notes" / "graph" / "schema.yaml").is_file()))
def test_a_store_an_older_release_wrote_takes_the_layer_and_checks_its_analogies(tmp_path, version, capsys):
    """Each release's store, as it wrote it: no edge rule before the layer (an older store checks nothing), then the
    layer added by its plan, a concept graph written and an analogy without its strength refused."""
    store = tmp_path / "graph"
    shutil.copytree(FIXTURES / version / "brain" / "notes" / "graph", store)
    assert not graph.load_schema(store).get("edge_props")
    assert rg_main(["--store", str(store), "layers", "add", "concept", "--write"]) == 0
    graph.add_item(store, "mech-a", "A", node_type="Mechanism", status="active", props={"kind": "artificial"},
                   file="nodes/concepts.yaml")
    graph.add_item(store, "mech-b", "B", node_type="Mechanism", status="active", props={"kind": "biological"},
                   file="nodes/concepts.yaml")
    with pytest.raises(graph.GraphError, match="needs prop strength"):
        graph.link(store, "mech-a", "analogous_to", "mech-b", "edges/concepts.yaml")
    graph.link(store, "mech-a", "analogous_to", "mech-b", "edges/concepts.yaml", props={"strength": "metaphor"})
    assert "strength: metaphor" in (store / "edges" / "concepts.yaml").read_text(encoding="utf-8")


# --- brain schema diff ---------------------------------------------------------------------------------------------

BASE = {"node_types": ["A"], "edge_types": ["e", "f"], "statuses": ["s"]}


@pytest.mark.parametrize("old_rules, new_rules, expected", [
    ({}, {"e": {"required": ["x"]}}, ["edge_props.e: x newly required"]),
    ({"e": {"values": {"x": ["1", "2"]}}}, {"e": {"values": {"x": ["1"]}}}, ["edge_props.e.values.x: 2 removed"]),
    ({}, {"e": {"values": {"x": ["1"]}}}, ["edge_props.e.values.x: restricted to 1"]),
    ({}, {"e": {"required_if": {"x": {"1": ["y"]}}}}, ["edge_props.e.required_if.x.1: y newly required"]),
    ({"e": {"required": ["x"], "values": {"x": ["1"]}}}, {"e": {"values": {"x": ["1", "2"]}}}, []),   # widened
    ({}, {"g": {"required": ["x"]}}, []),   # an edge type the old schema lacked: nothing of it was accepted
])
def test_a_new_edge_rule_is_a_narrowing(old_rules, new_rules, expected):
    old = {**BASE, **({"edge_props": old_rules} if old_rules else {})}
    new = {**BASE, "edge_types": BASE["edge_types"] + ["g"], "edge_props": new_rules}
    assert schemadiff.store_narrowed(old, new) == expected
