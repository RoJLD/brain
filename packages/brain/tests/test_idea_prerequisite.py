"""An item that depends on an Idea waits until the idea is decided (brain.chain.met, wi-brain-ideation-board): every
reader of the prerequisites says the same, in one store and across two. Fixtures only."""

import pytest

from brain import agenda, chain, graph, lessons, placement, propose, resume, status, waves
from research_graph import model

# an Idea's status -> whether the item that depends on it can start
IDEA = {"open": False, "active": False, "promoted": False, "deferred": False, "superseded": False, "dropped": False,
        "validated": True}
TYPES = ("Idea", "WorkItem", "Milestone", "Spec", "Feature", "ADR", "", None)
EDGES = [{"from": "wi-a", "to": "idea-lab-x", "type": "depends_on"}]


def _nodes(idea_status):
    return ({"wi-a": {"id": "wi-a", "type": "WorkItem", "status": "todo", "title": "a"}},
            {"idea-lab-x": {"id": "idea-lab-x", "type": "Idea", "status": idea_status, "title": "x"}})


def test_the_two_helpers_say_the_same():
    words = set(chain.SATISFIED) | set(IDEA) | {"todo", "doing", "", None}
    assert chain.SATISFIED == model.SATISFIED
    assert all(chain.met(t, s) == model.met(t, s) for t in TYPES for s in words)
    assert chain.met("Spec", "active") and not chain.met("Idea", "active")


@pytest.mark.parametrize("idea_status, starts", IDEA.items())
def test_every_reader_of_one_store_waits_on_an_idea_not_decided(idea_status, starts):
    item, idea = _nodes(idea_status)
    st = resume.Store({**item, **idea}, EDGES)
    plan = waves.build({**item, **idea}, EDGES)
    assert [n["id"] for n in status.frontier(st)] == (["wi-a"] if starts else [])
    assert st.blockers("wi-a") == plan.blockers("wi-a") == ([] if starts else ["idea-lab-x"])
    assert plan.startable("wi-a") is starts
    assert propose._prereqs(plan, {}, "wi-a") == ([] if starts else [("idea-lab-x", False)])
    after = {"wi-a": placement.Placement("wi-a", "todo", after=("idea-lab-x",))}
    plan.deps.clear()
    assert propose._prereqs(plan, after, "wi-a") == ([] if starts else [("idea-lab-x", True)])


@pytest.mark.parametrize("idea_status, starts", IDEA.items())
def test_the_idea_of_another_store_is_read_with_its_type(idea_status, starts):
    item, idea = _nodes(idea_status)
    plan = waves.build(item, EDGES)
    plan.foreign.update(idea)
    assert plan.startable("wi-a") is starts
    held = agenda._held(list(item.values()), resume.Store(item, EDGES), lambda: idea)
    assert held == (set() if starts else {"wi-a"})


def test_an_overlaps_is_never_written_by_hand_and_never_takes_the_pair(tmp_path):
    store = tmp_path / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(
        "node_types: [WorkItem, Idea]\nedge_types: [depends_on, promoted_to, overlaps]\n"
        "statuses: [todo, open]\n", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(
        "- {id: wi-a, type: WorkItem, status: todo, title: a}\n"
        "- {id: idea-lab-x, type: Idea, status: open, title: x}\n", encoding="utf-8")
    (store / "edges.yaml").write_text("[]\n", encoding="utf-8")
    (store / "edges" / "_generated_overlaps.yaml").write_text(
        "- {from: idea-lab-x, to: wi-a, type: overlaps, props: {score: 0.8}}\n", encoding="utf-8")
    with pytest.raises(graph.GraphError, match="never written by hand"):
        graph.link(store, "idea-lab-x", "overlaps", "wi-a")
    graph.link(store, "idea-lab-x", "promoted_to", "wi-a")
    with pytest.raises(graph.GraphError, match="already linked"):
        graph.link(store, "idea-lab-x", "depends_on", "wi-a")


@pytest.mark.parametrize("idea, became, files", [
    ("open", "", False), ("active", "", False), ("deferred", "", True), ("dropped", "", True), ("validated", "", True),
    ("superseded", "", True), ("promoted", "todo", False), ("promoted", "done", False), ("promoted", "dropped", True)])
def test_a_recurring_lesson_reads_the_idea_of_its_fix_through_what_it_became(tmp_path, idea, became, files):
    """A fix on its way files nothing; an idea put away or given up is no fix; one that became a done item is fixed."""
    store = tmp_path / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(
        "node_types: [WorkItem, Idea, Lesson]\nedge_types: [promoted_to, led_to]\n"
        "statuses: [todo, done, dropped, open, "
        "active, deferred, validated, superseded, promoted]\n", encoding="utf-8")
    (store / "edges.yaml").write_text("[]\n", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(
        f"- {{id: idea-lab-x, type: Idea, status: {idea}, title: A guard}}\n"
        + (f"- {{id: wi-a, type: WorkItem, status: {became}, title: The guard}}\n" if became else "")
        + "- {id: les-lab-x, type: Lesson, status: open, title: Kettles drift,\n"
          "   props: {seen: 9, check: '`git diff`'}}\n",
        encoding="utf-8")
    (store / "edges" / "work.yaml").write_text(
        "- {from: les-lab-x, to: idea-lab-x, type: led_to}\n"
        + ("- {from: idea-lab-x, to: wi-a, type: promoted_to}\n" if became else ""), encoding="utf-8")
    reg = lessons.Registry.load(store)
    assert lessons._fixed(reg, reg.nodes["les-lab-x"]) is (became == "done")
    pending = {"open": ["idea-lab-x"], "active": ["idea-lab-x"]}.get(idea, ["wi-a"] if became == "todo" else [])
    assert lessons.lint_lessons(store)[0]["fix"] == pending
    got = lessons._maybe_propose(store, "les-lab-x", "2030-01-02")
    assert (got is not None and got[1]) is files
