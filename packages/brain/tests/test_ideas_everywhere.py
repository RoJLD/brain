"""The ideas of several projects (brain ideas --all, --scope; brain.ideas.collect) and the cockpit's Ideas tab
(brain.ideastab), docs/ideas.md « Every project at once ». Invented names only."""

import json
from datetime import date
from pathlib import Path

import pytest

from brain import agenda, cli, cockpit, detail, graph, ideas, ideastab, projects, schema
from test_ideas import _store

NODES = {
    "lab": """\
- {id: idea-lab-cafes, type: Idea, status: open, title: "Quiet cafes", props: {idea: "a map?", by: Ada, open: "where?",
   created: "2030-01-02"}}
- {id: idea-lab-old, type: Idea, status: deferred, title: "An old one", props: {idea: "later", by: Ada,
   deferred: {since: "2030-01-01", why: "no time", review_by: "2026-12-01"}}}
- {id: idea-lab-gone, type: Idea, status: dropped, title: "Given up", props: {idea: "no", by: Ada,
   dropped: {at: "2030-01-01", why: "too dear"}}}
- {id: idea-shop-till, type: Idea, status: active, title: "A silent till", props: {idea: "no receipts", by: Bob,
   repo: shop}}
- {id: idea-diary-pen, type: Idea, status: open, title: "A private pen", props: {idea: "secret ink", by: Ada,
   repo: diary}}
- {id: idea-lab-roses, type: Idea, status: open, title: "Blue roses", props: {idea: "hush", by: Ada, scope: garden}}
""",
    "shelf": '- {id: idea-shelf-books, type: Idea, status: open, title: Shared books, props: {idea: swap, by: Bob}}\n',
    "garden": '- {id: idea-garden-pond, type: Idea, status: open, title: A hidden pond, props: {idea: dig, by: Ada}}\n',
}
PRIVATE = ("garden", "diary", "private", "secret", "roses", "hush", "pond")


@pytest.fixture
def world(tmp_path, monkeypatch, capsys):
    """lab, with the ideas of shop and diary (hosted in it) and one filed for garden; shelf; plain, whose store has no
    ideas layer; broken, whose nodes do not parse; away, not on this machine; garden and diary are personal."""
    for name, nodes in NODES.items():
        _store(tmp_path / name, nodes)
    for name in ("shop", "diary"):
        (tmp_path / name).mkdir()
    for name in ("plain", "broken"):
        store = tmp_path / name / "notes" / "graph"
        (store / "nodes").mkdir(parents=True)
        (store / "schema.yaml").write_bytes((tmp_path / "shelf/notes/graph/schema.yaml").read_bytes())
        (store / "edges.yaml").write_text("[]\n", encoding="utf-8")
        (store / "nodes" / "work.yaml").write_text("[]\n" if name == "plain" else "- {id: [\n", encoding="utf-8")
    (tmp_path / "plain/notes/graph/schema.yaml").write_text("node_types: [WorkItem]\nedge_types: [part_of]\n",
                                                            encoding="utf-8")
    lab = tmp_path / "lab"
    (lab / "config.json").write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"}}), encoding="utf-8")
    (lab / "projects.yaml").write_text(
        "lab: {root: ., parent: pro}\nshelf: {root: ../shelf, parent: pro}\n"
        "shop: {root: ../shop, parent: pro, backlog: {in: lab, where: {repo: shop}}}\n"
        "plain: {root: ../plain}\nbroken: {root: ../broken}\naway: {root: ../away}\n"
        "garden: {root: ../garden, parent: personal}\n"
        "diary: {root: ../diary, parent: personal, backlog: {in: lab, where: {repo: diary}}}\n", encoding="utf-8")
    (lab / "scopes.yaml").write_text("v: 1\nscopes:\n  pro: {type: sphere, title: Work}\n"
                                     "  personal: {type: sphere, title: Personal}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(lab / "config.json"))
    monkeypatch.setenv("BRAIN_PROJECTS", str(lab / "projects.yaml"))
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.chdir(lab)
    capsys.readouterr()
    return tmp_path


def _run(capsys, *argv) -> tuple[int, str, str]:
    capsys.readouterr()
    code = cli.main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


def _files(world: Path) -> dict[str, bytes]:
    return {str(f): f.read_bytes() for f in world.rglob("*")
            if f.is_file() and "brain-home" not in f.parts}   # its caches


def _by_project(doc: dict) -> dict[str, dict]:
    return {p["project"]: p for p in doc["projects"]}


def test_all_lists_every_projects_ideas_and_says_what_it_did_not_read(world, capsys):
    before = _files(world)
    code, out, _ = _run(capsys, "ideas", "--all")
    assert code == 0 and _files(world) == before   # read only
    for title in ("Quiet cafes", "Shared books", "A silent till", "A hidden pond", "A private pen", "Blue roses"):
        assert out.count(title) == 1, title   # the owner's own terminal: everything, once
    assert "Given up" not in out and "An old one  (to look at again)" in out
    last = out.split("ideas: ")[1].splitlines()
    assert last[0] == "5 open, 1 active, 1 deferred, 1 dropped"
    assert last[1:4] == ["not on this machine: away", "no ideas layer: plain", last[3]]
    assert last[3].startswith("not read: broken (") and len(last) == 4


def test_the_filters_and_the_document_hold_over_several_projects(world, capsys):
    doc = json.loads(_run(capsys, "ideas", "--all", "--json", "--status", "active")[1])
    assert schema.validate("ideas", doc, schema.STRICT) == ([], [])
    assert (doc["v"], doc["project"], [r["id"] for r in doc["ideas"]]) == (1, "global", ["idea-shop-till"])
    parts = _by_project(doc)
    assert parts["shop"]["counts"] == {"active": 1} and "active" not in parts["lab"]["counts"]
    assert doc["counts"]["open"] == 5 and parts["away"]["error"] and doc["left_out"] == 0
    found = json.loads(_run(capsys, "ideas", "--all", "--json", "--prop", "by=bob")[1])["ideas"]
    assert [r["id"] for r in found] == ["idea-shelf-books", "idea-shop-till"]


def test_a_scope_lists_its_subtree(world, capsys):
    code, out, _ = _run(capsys, "ideas", "--scope", "pro")
    assert code == 0 and "Shared books" in out and "A silent till" in out and "hidden pond" not in out
    assert "away" not in out
    doc = json.loads(_run(capsys, "ideas", "--scope", "shop", "--json")[1])
    assert doc["project"] == "shop" and [r["id"] for r in doc["ideas"]] == ["idea-shop-till"]


def test_an_agents_session_is_told_how_much_it_is_not_shown_never_which(world, capsys, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    for argv in (("ideas", "--all"), ("ideas", "--all", "--json", "--status", "all")):
        code, out, err = _run(capsys, *argv)
        assert code == 0 and "Quiet cafes" in out and "A silent till" in out
        assert not [w for w in PRIVATE if w in (out + err).lower()], argv
    doc = json.loads(out)
    assert doc["left_out"] == 2 and _by_project(doc)["lab"]["ideas_left_out"] == 2
    assert doc["counts"] == {"open": 2, "active": 1, "deferred": 1, "dropped": 1}
    out = _run(capsys, "ideas", "--all")[1]
    assert "2 project(s) of the personal sphere left out" in out and "2 idea(s) of the personal sphere left out" in out
    code, out, err = _run(capsys, "ideas", "--scope", "personal")
    assert code == 2 and not out and "pond" not in err


def test_a_store_of_the_personal_sphere_that_another_project_lists_is_left_out(world, capsys, monkeypatch):
    reg = world / "lab" / "projects.yaml"
    reg.write_text(reg.read_text(encoding="utf-8").replace(
        "shelf: {root: ../shelf,", "shelf: {root: ../shelf, stores: [notes/graph, ../garden/notes/graph],"),
        encoding="utf-8")
    out = _run(capsys, "ideas", "--scope", "pro")[1]
    assert "A hidden pond" in out
    assert _run(capsys, "ideas", "--all")[1].count("A hidden pond") == 1   # two projects list its store: once
    monkeypatch.setenv("CLAUDECODE", "1")
    out = _run(capsys, "ideas", "--scope", "pro")[1]
    assert "Shared books" in out and "pond" not in out and "1 store(s) of the personal sphere left out" in out


def test_a_backlog_that_cannot_be_resolved_shows_an_agents_session_nothing(world, capsys, monkeypatch):
    reg = world / "lab" / "projects.yaml"
    reg.write_text(reg.read_text(encoding="utf-8").replace("in: lab, where: {repo: diary}",
                                                         "in: nowhere, where: {repo: diary}"),
                   encoding="utf-8")
    monkeypatch.setenv("CLAUDECODE", "1")
    code, out, err = _run(capsys, "ideas", "--all")
    assert code == 0 and "Quiet cafes" not in out and "secret" not in (out + err).lower()


def test_what_is_one_roots_is_refused_over_several(world, capsys):
    assert _run(capsys, "ideas", "--all", "--write")[0] == 2
    assert _run(capsys, "--store", "notes/graph", "ideas", "--all")[0] == 2
    with pytest.raises(SystemExit):
        cli.main(["ideas", "--all", "--scope", "pro"])


# --- the cockpit's tab -----------------------------------------------------------------------------------------------

def _cockpit(world, scope=cockpit.ALL) -> cockpit.Cockpit:
    root = world / "lab"
    reg = projects.load(root)
    cp = cockpit.Cockpit(list(reg.values()), root=root, every=True)
    if scope != cockpit.ALL:
        cp.select(scope)
    return cp


def _ids(snap, **view) -> list[str]:
    return [r["id"] for r in cockpit.shown("ideas", snap["panels"]["ideas"], {**cockpit.view_of("ideas"), **view})]


def test_the_tab_opens_on_what_is_to_decide_and_counts_everything(world, monkeypatch):
    monkeypatch.setattr(agenda, "today", lambda: date(2030, 3, 1))
    cp = _cockpit(world)
    assert "ideas" in cp.refresh()
    snap = cp.snapshot()
    assert _ids(snap)[0] == "idea-lab-old" and "idea-lab-gone" not in _ids(snap) and len(_ids(snap)) == 7
    assert "idea-shop-till" not in _ids(snap, status="to triage") and len(_ids(snap, status="to triage")) == 6
    assert _ids(snap, status="dropped") == ["idea-lab-gone"]
    head = cockpit.heading("ideas", snap["panels"]["ideas"])
    assert head.startswith("Ideas (5 open, 1 active, 1 deferred, 1 dropped, 1 to look at again) "
                           "· not on this machine: away")
    assert cockpit.tab_count("ideas", snap) == "6"
    card = next(c for c in cockpit.cards(snap) if c["tab"] == "ideas")
    assert card["title"] == "5 Ideas · 6 to triage" and card["lines"][0] == "look again: An old one"
    assert card["lines"][-1] == "1 active" and card["filters"] == {"ideas": {"status": "to triage"}}
    row = dict(zip(cockpit.every_column("ideas"), ideastab.cells(cockpit.shown(
        "ideas", snap["panels"]["ideas"], None, "roses")[0])))
    assert (row["Project"], row["Said by"], row["Words"]) == ("garden", "Ada", "hush")   # the project it is for
    assert cp.refresh(probe=False) - {"graphs"} == set()   # nothing changed: nothing is read again


def test_the_tab_follows_the_files_and_keeps_its_content_when_a_read_fails(world, monkeypatch):
    cp = _cockpit(world, "shelf")
    cp.refresh()
    assert _ids(cp.snapshot()) == ["idea-shelf-books"]
    store = world / "shelf" / "notes" / "graph"
    graph._edit(store, "idea-shelf-books", lambda n: n.update(title="Shared shelves, told longer"))
    assert "ideas" in cp.refresh()
    before = cp.snapshot()["panels"]["ideas"]
    assert before["projects"][0]["rows"][0]["title"] == "Shared shelves, told longer"

    def fails(*a, **kw):
        raise OSError("gone")
    real = ideas.collect
    monkeypatch.setattr(ideas, "collect", fails)
    assert "ideas" in cp.refresh(probe=True)
    assert cp.snapshot()["panels"]["ideas"] == before and "gone" in cp.snapshot()["errors"]["ideas"]["error"]
    monkeypatch.setattr(ideas, "collect", real)
    cp.refresh()
    assert "ideas" not in cp.snapshot()["errors"]


def test_an_agents_cockpit_is_not_shown_the_personal_sphere(world, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    cp = _cockpit(world)
    cp.refresh()
    panel = cp.snapshot()["panels"]["ideas"]
    assert "pond" not in json.dumps(panel) and "secret" not in json.dumps(panel)
    assert "2 project(s) of the personal sphere left out" in cockpit.heading("ideas", panel)


def test_an_idea_in_full_says_its_words_and_how_to_decide(world):
    cp = _cockpit(world)
    cp.refresh()
    panels = cp.snapshot()["panels"]
    d = detail.of(*detail.find(panels, "idea-shop-till"), cp)
    said = dict(d["sections"])
    assert d["title"] == "A silent till" and said["In their words (Bob)"] == ["no receipts"]
    assert said["Decide"][0].startswith("brain --project shop idea promote idea-shop-till --new")
    gone = dict(detail.of(*detail.find(panels, "idea-lab-gone"), cp)["sections"])
    assert gone["Outcome"] == ["too dear"] and "Decide" not in gone


def test_a_long_list_of_projects_not_read_is_cut_and_counted():
    doc = {"left_out": 0, "projects": [{"project": f"p{i}", "error": ideas.NO_LAYER, "left_out": 0, "ideas_left_out": 0,
                                        "missing": []} for i in range(10)]}
    assert ideas.gaps(doc) == ["no ideas layer: p0, p1, p2, p3, p4, p5, p6, p7 and 2 more"]


def test_an_empty_tab_says_how_to_file_one(world):
    snap = {"scope": "plain", "panels": {"ideas": ideastab.panel(ideas.collect(
        [projects.load(world / "lab")["plain"]], world / "lab"))}, "projects": []}
    assert cockpit.why_empty("ideas", snap, cockpit.view_of("ideas")) == "no ideas layer: plain"
    assert ideastab.heading(None, "Ideas") == "Ideas: not read yet" and ideastab.card(None) == []
