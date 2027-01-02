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
from research_graph.schema import load_schema
from research_graph.validate import edge_prop_errors, endpoint_errors, stranded_prerequisites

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


def test_a_status_left_out_of_both_lists_stays_out(tmp_path):
    store = _store(tmp_path, statuses=[s for s in V1 if s != "validated"])
    f = store / "schema.yaml"
    data = yaml.safe_load(f.read_text(encoding="utf-8"))
    data["statuses"].remove("validated")
    f.write_text(layers.render(data), encoding="utf-8")
    after = _upgraded(store)
    assert "validated" not in after["statuses"] and "promoted" in after["statuses"]


def test_a_type_with_no_list_of_its_own_gets_none(tmp_path):
    store = _store(tmp_path)
    f = store / "schema.yaml"
    data = yaml.safe_load(f.read_text(encoding="utf-8"))
    del data["status_by_type"]["Idea"]
    data["statuses"].remove("validated")
    f.write_text(layers.render(data), encoding="utf-8")
    after = _upgraded(store)
    assert "Idea" not in after["status_by_type"]
    assert set(after["statuses"]) - set(data["statuses"]) == {"promoted"}


@pytest.mark.parametrize("narrow", [True, False])
def test_the_upgrade_keeps_every_comment_and_blank_line(tmp_path, narrow):
    store = _store(tmp_path)
    f = store / "schema.yaml"
    lines, i = f.read_text(encoding="utf-8").splitlines(), 0
    i = next(k for k, ln in enumerate(lines) if ln.startswith("  Idea: [open"))
    end = next(k for k in range(i, len(lines)) if "]" in lines[k])
    wide = "" if narrow else "  # " + "the words this lab uses, kept on purpose " * 2
    lines[end] += wide or "  # the lab's own"
    lines[end + 1:end + 1] = ["  # heads what follows", "", "# heads the next key", ""]
    f.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert _upgraded(store)["status_by_type"]["Idea"] == [*V1, "promoted"]
    after = f.read_text(encoding="utf-8").splitlines()
    was = [ln for ln in lines if "#" in ln]
    assert [ln[ln.index("#"):].rstrip() for ln in after if "#" in ln] == [ln[ln.index("#"):].rstrip() for ln in was]
    k = after.index("  # heads what follows")
    assert after[k:k + 4] == ["  # heads what follows", "", "# heads the next key", ""]


def test_an_entry_written_again_keeps_its_comment_and_one_that_holds_the_value_is_left_alone():
    lines = ["endpoints:", "  made_by: {from: [Bench], to: [Probe]}  # by hand", "  # the next", "  seen: [a]   # odd"]
    layers._grow_entry(lines, "endpoints", "seen", ["a"])
    assert lines[-1] == "  seen: [a]   # odd"
    layers._grow_entry(lines, "endpoints", "made_by",
                       [{"from": ["Bench"], "to": ["Probe"]}, {"from": "*", "to": ["X"]}])
    assert yaml.safe_load("\n".join(lines))["endpoints"]["made_by"][1] == {"from": "*", "to": ["X"]}
    assert "  # by hand" in lines and lines[-2:] == ["  # the next", "  seen: [a]   # odd"]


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


@pytest.mark.parametrize("bad, says", [
    ("{from: idea-lab-x, to: wi-a, type: overlaps}", "score"),
    ("{from: wi-a, to: idea-lab-x, type: overlaps, props: {score: 0.8}}", "outside its endpoints")])
def test_an_overlaps_beside_another_edge_is_checked_as_any(tmp_path, capsys, bad, says):
    src, dst = ("wi-a", "idea-lab-x") if "from: wi-a" in bad else ("idea-lab-x", "wi-a")
    other = "depends_on" if src == "wi-a" else "promoted_to"
    store = _store(tmp_path, edges={"b.yaml": f"- {bad}\n",
                                    "a.yaml": f"- {{from: {src}, to: {dst}, type: {other}}}\n"})
    _upgraded_without_edges(store)
    g, schema = load_store(store), load_schema(store / "schema.yaml")
    assert g.edges[src, dst]["type"] == other
    problems = endpoint_errors(g, schema) + edge_prop_errors(g, schema)
    assert len(problems) == 1 and says in problems[0]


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


@pytest.mark.parametrize("status, edge, says", [
    ("promoted", "promoted_to", "link it to wi-b instead"), ("superseded", "", "link it to what the idea became"),
    ("dropped", "", "unlink it"), ("deferred", "", ""), ("open", "", "")])
def test_an_item_left_waiting_on_a_decided_idea_is_named(tmp_path, status, edge, says):
    store = _store(tmp_path)
    _upgraded(store)
    done = "- {id: wi-b, type: WorkItem, status: done, title: b}\n"
    (store / "nodes" / "work.yaml").write_text(ITEMS % status + done, encoding="utf-8")
    (store / "edges" / "work.yaml").write_text(
        "- {from: wi-a, to: idea-lab-x, type: depends_on}\n"
        + (f"- {{from: idea-lab-x, to: wi-b, type: {edge}}}\n" if edge else ""), encoding="utf-8")
    said = stranded_prerequisites(load_store(store))
    assert len(said) == bool(says) and all(says in x and x.startswith("wi-a depends_on idea-lab-x") for x in said)


def _other(tmp_path: Path) -> Path:
    (tmp_path / "other").mkdir()
    store = _store(tmp_path / "other", edges={"work.yaml": "- {from: wi-a, to: idea-lab-x, type: depends_on}\n"})
    (store / "nodes" / "work.yaml").write_text("- {id: wi-a, type: WorkItem, status: todo, title: a}\n",
                                               encoding="utf-8")
    return store
