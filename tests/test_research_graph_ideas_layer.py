"""The ideas layer, version 2 (wi-brain-ideation-board): a layer version made of a status is delivered by ``layers
upgrade`` (``status_since:``), an overlaps never hides the pair's other edge, and an idea still debated is no
prerequisite met."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from research_graph import layers
from research_graph.loader import BESIDE, load_store
from research_graph.model import LayeredGraph

GOOD = {"name": "lab", "version": 3, "title": "t", "mode": "written", "node_types": {"Bench": "a", "Probe": "b"},
        "statuses": ["active", "parked", "sold"], "status_by_type": {"Bench": ["active", "parked", "sold"]},
        "status_since": {"Bench": {"parked": 2, "sold": 3}}}
V1 = ["open", "active", "deferred", "validated", "superseded", "dropped"]
ITEMS = """\
- {id: wi-a, type: WorkItem, status: todo, title: a}
- {id: idea-lab-x, type: Idea, status: %s, title: x}
"""


def _store(tmp_path: Path, idea: str = "open", statuses=V1, templates: bool = True, edges: dict | None = None) -> Path:
    """A store holding work and the ideas layer as its version 1 was composed."""
    store = tmp_path / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    data = layers.compose_layers(layers.resolve(["ideas"]), "ada")
    for edge in ("promoted_to", "overlaps", "led_to"):
        data["edge_types"].remove(edge)
        data["endpoints"].pop(edge, None)
        data["edge_props"].pop(edge, None) if "edge_props" in data else None
    data.pop("edge_props", None)
    data["statuses"].remove("promoted")
    data["status_by_type"]["Idea"] = list(statuses)
    data["templates"] = [{"layer": "work", "version": 1}, {"layer": "ideas", "version": 1}]
    if not templates:
        del data["templates"]
    (store / "schema.yaml").write_text(layers.render(data), encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(ITEMS % idea, encoding="utf-8")
    (store / "edges.yaml").write_text("[]\n", encoding="utf-8")
    for name, text in (edges or {}).items():
        (store / "edges" / name).write_text(text, encoding="utf-8")
    return store


def _upgraded(store: Path) -> dict:
    plan = layers.upgrade_plan(store, ["ideas"])
    assert plan.problems == [] and plan.added == ["ideas"], plan.problems
    (store / "schema.yaml").write_text(plan.after, encoding="utf-8")
    return yaml.safe_load(plan.after)


# --- the format ----------------------------------------------------------------------------------------------------

def test_status_since_says_the_version_each_status_joined_at():
    la = layers.parse_layer(GOOD)
    assert la.joined(1) == {"Bench": ["parked", "sold"]} and la.joined(2) == {"Bench": ["sold"]}
    assert la.joined(3) == {} and la.joined(1, 2) == {"Bench": ["parked"]}
    types = {"Bench", "Probe"}
    held = [la.version_held(types, {"Bench": s}) for s in (["active"], ["active", "parked"], ["active", "sold"],
                                                           ["active", "parked", "sold"])]
    assert held == [1, 2, 1, 3] and la.version_held(types) == 3


@pytest.mark.parametrize("said, says", [
    ({"Lamp": {"parked": 2}}, "not one of its types"), ({"Bench": {"lost": 2}}, "not one of its statuses"),
    ({"Bench": {"parked": 4}}, "from 1 to its version"), ({"Bench": {"parked": True}}, "from 1 to its version"),
    ({"Bench": ["parked"]}, "a mapping"), (["Bench"], "a mapping")])
def test_a_status_since_that_does_not_hold_is_refused(said, says):
    with pytest.raises(layers.LayerError, match=says):
        layers.parse_layer({**GOOD, "status_since": said}, "lab.yaml")


# --- the upgrade ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("templates", [True, False])
def test_the_upgrade_delivers_the_status_that_joined(tmp_path, templates):
    store = _store(tmp_path, templates=templates)
    data = _upgraded(store)
    assert data["status_by_type"]["Idea"] == [*V1, "promoted"] and "promoted" in data["statuses"]
    assert {"promoted_to", "overlaps", "led_to"} <= set(data["edge_types"])
    assert ("templates" in data) is templates
    assert not templates or {"layer": "ideas", "version": 2} in data["templates"]
    (store / "nodes" / "work.yaml").write_text(ITEMS % "promoted", encoding="utf-8")
    assert load_store(store).nodes["idea-lab-x"]["status"] == "promoted"
    again = layers.upgrade_plan(store, ["ideas"])
    assert again.added == [] and again.lines == ["layer ideas: up to date (v2)"]


def test_a_status_the_store_left_out_stays_out(tmp_path):
    own = [s for s in V1 if s != "validated"]
    assert _upgraded(_store(tmp_path, statuses=own))["status_by_type"]["Idea"] == [*own, "promoted"]


def test_a_version_made_of_one_status_alone_is_told_and_delivered(tmp_path, monkeypatch):
    """The next one of its kind: work v2, a deferred status and nothing else, in a store with no ``templates:``."""
    store = _store(tmp_path, templates=False)
    work = dict(layers.catalogue()["work"].data)
    work.update(version=2, statuses=[*work["statuses"], "deferred"],
                status_by_type={**work["status_by_type"],
                                "WorkItem": [*work["status_by_type"]["WorkItem"], "deferred"]},
                status_since={"WorkItem": {"deferred": 2}})
    cat = {**layers.catalogue(), "work": layers.parse_layer(work)}
    monkeypatch.setattr(layers, "catalogue", lambda: cat)
    data = yaml.safe_load((store / "schema.yaml").read_text(encoding="utf-8"))
    assert layers.store_layers(data)["versions"]["work"] == 1
    plan = layers.upgrade_plan(store, ["work"])
    assert plan.problems == [] and plan.lines[0].endswith("-> v2: status WorkItem deferred")
    after = yaml.safe_load(plan.after)
    assert after["status_by_type"]["WorkItem"][-1] == "deferred"
    assert layers.store_layers(after)["versions"]["work"] == 2


# --- one pair, two edges -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("first, second", [("a.yaml", "b.yaml"), ("b.yaml", "a.yaml")])
def test_an_overlaps_never_hides_the_pair_s_edge(tmp_path, first, second):
    store = _store(tmp_path, edges={
        first: "- {from: idea-lab-x, to: wi-a, type: overlaps, props: {score: 0.8}}\n",
        second: "- {from: idea-lab-x, to: wi-a, type: promoted_to}\n"}, idea="open")
    _upgraded_without_edges(store)
    g = load_store(store)
    assert g.edges["idea-lab-x", "wi-a"]["type"] == "promoted_to" and "collapsed_edges" not in g.graph
    assert [e["props"]["score"] for e in g.graph[BESIDE]] == [0.8]


def _upgraded_without_edges(store: Path) -> None:
    kept = {f: f.read_text(encoding="utf-8") for f in (store / "edges").glob("*.yaml")}
    for f in kept:
        f.unlink()
    _upgraded(store)
    for f, text in kept.items():
        f.write_text(text, encoding="utf-8")


# --- a prerequisite that is an idea --------------------------------------------------------------------------------

@pytest.mark.parametrize("status, starts", [("open", False), ("active", False), ("deferred", False),
                                            ("dropped", False), ("validated", True)])
def test_an_item_waits_until_its_idea_is_decided(tmp_path, status, starts):
    store = _store(tmp_path, idea=status, edges={"work.yaml": "- {from: wi-a, to: idea-lab-x, type: depends_on}\n"})
    lg = LayeredGraph(load_store(store))
    assert lg.work_frontier() == (["wi-a"] if starts else [])
    foreign = LayeredGraph(load_store(_other(tmp_path), foreign={
        "idea-lab-x": {"store": "lab", "type": "Idea", "title": "x", "status": status}}))
    assert foreign.work_frontier() == (["wi-a"] if starts else [])


def _other(tmp_path: Path) -> Path:
    (tmp_path / "other").mkdir()
    store = _store(tmp_path / "other", edges={"work.yaml": "- {from: wi-a, to: idea-lab-x, type: depends_on}\n"})
    (store / "nodes" / "work.yaml").write_text("- {id: wi-a, type: WorkItem, status: todo, title: a}\n",
                                               encoding="utf-8")
    return store
