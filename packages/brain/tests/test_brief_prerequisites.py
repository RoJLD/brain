"""wi-brain-prerequisites-read-alike: brain brief and the cockpit's plan views take a prerequisite as brain next does
(brain.ready.link): read in the store that holds it, an engine change met only once the pinned release holds it, so
that none calls an item free that brain next holds. Invented projects: alpha (the brain's own root), beta beside it."""

import json
from datetime import datetime, timezone

import pytest

from brain import brief, cli, collisions, config, faults, lots, planviews, projects, ready, releasedeps, resume

SCHEMA = ("node_types: [WorkItem, Milestone]\nedge_types: [part_of, depends_on, gated_by]\n"
          "statuses: [todo, doing, blocked, done, dropped, pending, reached]\n")
GATE = releasedeps.Gate("read", "v1", "motor", frozenset({"motor"}), frozenset({7}), 6)
RELEASED = releasedeps.Gate("read", "v2", "motor", frozenset({"motor"}), frozenset(), 7)
UNREADABLE = releasedeps.Gate("unreadable", "v1", "motor", error="git failed")
LATE = "wi-part (merged in motor #7, not in the pinned release)"


def node(nid, status="todo", **props):
    return {"id": nid, "type": "WorkItem", "status": status, "title": f"Item {nid}",
            "props": {"priority": "P1", **props}}


def edge(a, b, kind="depends_on"):
    return {"from": a, "to": b, "type": kind}


def write(root, nodes, edges=()):
    s = root / "notes" / "graph"
    (s / "nodes").mkdir(parents=True, exist_ok=True)
    (s / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (s / "nodes" / "work.yaml").write_text(json.dumps(list(nodes)), encoding="utf-8")   # JSON is YAML
    (s / "edges.yaml").write_text(json.dumps(list(edges)), encoding="utf-8")
    return s


WAVE = {"id": "wave-s1", "type": "Milestone", "status": "pending", "title": "Wave s1",
        "props": {"kind": "wave", "seq": 1, "release": "0.1.0"}}
# wi-use waits for a release of the engine, wi-far for alpha's wi-root, wi-own is worked in the engine itself
BETA = [WAVE, node("wi-part", "done", pr="motor #7", done="2026-11-09"), node("wi-use"), node("wi-far"),
        node("wi-own", repo="motor"), node("wi-free")]
BETA_EDGES = [edge("wi-use", "wi-part"), edge("wi-far", "wi-root"), edge("wi-own", "wi-part"),
              *(edge(i, "wave-s1", "part_of") for i in ("wi-use", "wi-far", "wi-own", "wi-free"))]


def alpha(root, status):
    write(root, [node("wi-root", status, done="2026-11-08")])


@pytest.fixture
def brain(tmp_path, monkeypatch):
    root = tmp_path / "alpha"
    alpha(root, "todo")
    write(tmp_path / "beta", BETA, BETA_EDGES)
    (root / config.FILE).write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"}}), encoding="utf-8")
    (root / "projects.yaml").write_text("alpha: {root: .}\nbeta: {root: ../beta}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(root / config.FILE))
    monkeypatch.setenv("BRAIN_PROJECTS", str(root / "projects.yaml"))
    monkeypatch.setattr(faults, "now", lambda: datetime(2026, 11, 10, 9, tzinfo=timezone.utc))
    monkeypatch.setattr(lots, "merged_of", lambda *a: ({}, {}))
    monkeypatch.setattr(releasedeps, "read", lambda root=None, cfg=None: GATE)
    return root


def the_brief(nid):
    return brief.build(projects.get("beta"), nid, coordinator="local_x", collisions_report=collisions.Report(["beta"], ""))


def said(nid):
    """What the brief's « Check » says of the item's prerequisites."""
    return [w for w in the_brief(nid).warnings if w.startswith(("it depends on", "it waits for")) or "releases" in w]


def rows(project="beta", at_once=planviews.AT_ONCE):
    """{item: its row in the plan views}, the same on both axes for what holds it."""
    p = projects.get("beta")
    trees = planviews.collect(resume.Store.load(p.stores[0]), None, project, at_once)["trees"]
    out = {}

    def walk(nodes, axis):
        for n in nodes:
            if n["kind"] == "item":
                out.setdefault(n["id"], {})[axis] = n
            walk(n["children"], axis)
    for axis in planviews.AXES:
        walk(trees[axis], axis)
    return out


def test_one_unreleased_engine_prerequisite_is_not_free_in_next_the_brief_and_the_plan_views(brain, capsys):
    assert cli.main(["--project", "beta", "next", "--json"]) == 0
    nxt = json.loads(capsys.readouterr().out)
    free = {r["id"] for r in nxt["current"]["startable"]}
    assert free == {"wi-own", "wi-free"}   # brain next's answer, the one the others must give
    seen = rows()
    for nid in ("wi-use", "wi-far", "wi-own", "wi-free"):
        assert (not said(nid)) == (nid in free), nid
        for axis in planviews.AXES:
            assert (not seen[nid][axis]["after"]) == (nid in free), (nid, axis)


def test_the_brief_names_the_pull_request_the_pinned_release_lacks(brain):
    assert said("wi-use") == [f"it waits for a release of the engine: {LATE}"]
    assert LATE in brief.render(the_brief("wi-use"))


def test_the_brief_reads_another_store_s_prerequisite_there(brain):
    assert said("wi-far") == ["it depends on open item(s): wi-root"]
    assert "- depends_on -> wi-root (WorkItem, todo; in another store): Item wi-root" in the_brief("wi-far").subgraph
    alpha(brain, "done")
    assert said("wi-far") == []   # before: another project's done item read as open for ever
    assert "- depends_on -> wi-root (WorkItem, done; in another store): Item wi-root" in the_brief("wi-far").subgraph


def test_once_the_release_is_pinned_the_item_is_free_everywhere(brain, monkeypatch):
    monkeypatch.setattr(releasedeps, "read", lambda root=None, cfg=None: RELEASED)
    assert said("wi-use") == [] and not rows()["wi-use"]["waves"]["after"]


def test_a_gate_that_cannot_be_read_is_said_never_silent(brain, monkeypatch):
    """The answer is degraded, as brain next says it: a dependency counts as met at its merge, and one is told."""
    monkeypatch.setattr(releasedeps, "read", lambda root=None, cfg=None: UNREADABLE)
    assert said("wi-use") == [UNREADABLE.lines()[0]] and said("wi-free") == []   # no prerequisite: no noise
    p = projects.get("beta")
    panel = {"projects": [planviews.collect(resume.Store.load(p.stores[0]), None, "beta")]}
    assert any("git failed" in line for line in planviews.lines(panel, "waves", 200, plain=True))


def test_prerequisites_that_cannot_be_linked_leave_the_brief_standing(brain, monkeypatch):
    def boom(*a, **k):
        raise ValueError("bad registry")
    monkeypatch.setattr(ready, "link", boom)
    assert said("wi-far")[0] == "it depends on open item(s): wi-root"
    assert any("bad registry" in w for w in the_brief("wi-far").warnings)
    assert not rows()["wi-use"]["waves"]["after"] and rows()["wi-far"]["waves"]["after"]   # today's reading


def test_a_name_the_registry_does_not_hold_keeps_the_store_s_own_reading(brain):
    seen = rows("nobody")
    assert not seen["wi-use"]["waves"]["after"] and seen["wi-far"]["waves"]["after"] == "wi-root"


def test_the_plan_views_say_what_holds_an_item(brain):
    seen = rows()
    assert seen["wi-use"]["waves"]["after"] == LATE and seen["wi-far"]["milestones"]["after"] == "wi-root"
    assert f"after {LATE}" in planviews.label(seen["wi-use"]["waves"], 3, plain=True)
    assert "after" not in planviews.label(seen["wi-free"]["waves"], 3, plain=True)
    alpha(brain, "done")
    assert not rows()["wi-far"]["waves"]["after"]
