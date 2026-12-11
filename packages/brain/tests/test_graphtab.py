"""wi-brain-tui-graphs-tab: the cockpit's Graphs tab (brain.graphtab; its name and place by PREM-6). The fixture is a
real ``brain graphs --json --all`` run, a few projects kept and made neutral (names, roots, commits): a brain with its
layers, its code index and a documentation graph, a project not on this machine, one whose code index cannot be read
and that reads an overlay, a small one, and a project the brain only reads."""

import copy
import json
from pathlib import Path

from test_cockpit import _cockpit

from brain import cockpit, detail, graphtab

FIXTURE = Path(__file__).parent / "fixtures" / "graphs" / "all.json"


def _reg() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _rows(panel: dict) -> list[dict]:
    return cockpit.entries("graphs", panel)


def _row(panel: dict, project: str, graph: str) -> dict:
    return next(r for r in _rows(panel) if r["project"] == project and r["graph"] == graph)


def _tolerant() -> dict:
    """The fixture as a later registry may write it: a layer whose freshness carries its own state (the atlas's words,
    RoJLD/brain #430), a stale code index, a state and a kind this engine does not know, a key it does not know."""
    reg = copy.deepcopy(_reg())
    reg["v"], reg["atlas"] = 2, {"later": True}
    alpha = reg["projects"][0]
    alpha["stores"][0]["layers"][0]["freshness"] = {"state": "stale", "reason": "describes x, 3 commit(s) behind",
                                                    "commit": "1a2b3c4d", "day": "2026-12-01", "uncommitted": False}
    alpha["code_index"][0]["state"] = "STALE"
    alpha["code_index"][1]["state"] = "QUEUED"
    alpha["stores"][0]["layers"][1]["mode"] = "streamed"
    return reg


# --- the rows -------------------------------------------------------------------------------------------------------

def test_one_row_per_layer_or_external_graph_of_every_project():
    panel = graphtab.panel(_reg())
    assert panel["scope"] == "all" and [g["project"] for g in panel["projects"]] == [
        "alpha", "beta", "gamma", "delta", "epsilon"]
    by = {g["project"]: [(r["kind"], r["graph"]) for r in g["rows"]] for g in panel["projects"]}
    assert by["alpha"][:2] == [("layer", "notes/graph · code"), ("layer", "notes/graph · decisions")]
    assert ("code index", "alpha-notes · gitnexus") in by["alpha"] and ("docgraph", "design") in by["alpha"]
    assert len([k for k, _ in by["alpha"] if k == "layer"]) == 9
    assert by["beta"] == [("store", "notes/graph")]   # declared, not there: the store itself
    assert ("store", "../ops/graph") in by["gamma"] and [k for k, _ in by["gamma"]].count("code index") == 5
    assert by["epsilon"] == []   # read only, no pinned documentation graph: no row, the heading counts it
    assert graphtab.heading(panel) == "Graphs: 24 graph(s) in 5 project(s) (--all), 7 to look at"
    assert graphtab.heading(None) == "Graphs: not probed yet"


def test_each_state_in_the_atlas_words_or_as_the_registry_says_it():
    panel = graphtab.panel(_reg())
    code = _row(panel, "alpha", "notes/graph · code")
    assert code["state"] == "current" and code["why"].startswith("last written 2026-12-11 (")
    assert _row(panel, "alpha", "notes/graph · projects")["why"].startswith("last regenerated")
    assert _row(panel, "alpha", "alpha-notes · gitnexus")["state"] == "NOT INDEXED"
    assert _row(panel, "beta", "notes/graph")["state"] == "missing"   # the project's root is not on this machine
    assert _row(panel, "gamma", "gamma-lab · gitnexus")["state"] == "ERROR"
    assert _row(panel, "alpha", "design")["state"] == "ok"
    assert graphtab.layer_state({"freshness": None}) == ("unknown", "not in a git checkout")
    assert graphtab.layer_state({"freshness": {"commit": None, "uncommitted": True}}) == (
        "unknown", "never committed; uncommitted changes")
    assert graphtab.store_state({"error": "schema.yaml: bad"}, True) == ("unreadable", "schema.yaml: bad")
    assert graphtab.store_state({"error": graphtab.NOT_A_STORE + " (not a graph store)"}, True)[0] == "missing"


def test_a_later_registry_is_read_tolerantly_an_unknown_state_shown_as_it_is():
    panel = graphtab.panel(_tolerant())
    stale = _row(panel, "alpha", "notes/graph · code")
    assert (stale["state"], stale["why"]) == ("stale", "describes x, 3 commit(s) behind")
    assert graphtab.level("stale") == graphtab.level("STALE") == "warn"   # the warning colour
    assert _row(panel, "alpha", "alpha-notes · gitnexus")["state"] == "STALE"
    queued = _row(panel, "alpha", "alpha-engine · gitnexus")
    assert queued["state"] == "QUEUED" and graphtab.level("QUEUED") == ""   # as it is, the neutral colour
    assert _row(panel, "alpha", "notes/graph · decisions")["mode"] == "streamed"
    assert (graphtab.level("ERROR"), graphtab.level("unreadable"), graphtab.level("current")) == (
        "critical", "critical", "ok")
    assert graphtab.panel({"projects": [{"name": "x", "stores": "not a list", "code_index": [None, 3]}]})[
        "projects"][0]["rows"] == []   # a broken shape: no row, no crash


# --- the table: cells, filters, sorts, search ------------------------------------------------------------------------

def test_the_table_cells_filters_sorts_and_search():
    panel = graphtab.panel(_tolerant())
    rows = cockpit.table("graphs", panel)
    assert cockpit.columns("graphs") == graphtab.COLUMNS
    assert rows[0] == ("stale", "alpha", "layer", "notes/graph · code", "579", "616", "2026-12-01",
                       "brain code-map, brain impact --diff")
    decisions = next(r for r in rows if r[3] == "notes/graph · decisions")
    assert decisions[4] == "2 170" and decisions[7] == "brain adr show, brain adr revisit +1"
    look = cockpit.table("graphs", panel, {"state": "attention"})
    assert {r[0] for r in look} == {"stale", "STALE", "ERROR"}   # the unknown QUEUED is not alarmed
    assert {r[2] for r in cockpit.table("graphs", panel, {"kind": "code index"})} == {"code index"}
    first = cockpit.table("graphs", panel, {"sort": "state"})[0]
    assert first[0] == "ERROR"   # what needs a look first
    assert cockpit.table("graphs", panel, {"sort": "nodes"})[0][3] == "notes/graph · docs_tests"
    assert [r[1:4] for r in cockpit.table("graphs", panel, search="adr revisit")] == [
        ("alpha", "layer", "notes/graph · decisions"), ("delta", "layer", "notes/graph · decisions")]
    overlay = next(r for r in rows if r[3].startswith("../ops/graph"))
    assert overlay[3] == "../ops/graph (read only)"
    assert cockpit.cells("graphs", _rows(panel)[0], chosen={"shown": ["Graph", "Version", "Why"]}) == (
        "notes/graph · code", "v1", "describes x, 3 commit(s) behind")
    note = cockpit.note("graphs", panel, {"state": "attention"})
    assert note.startswith(f"{len(look)} of {len(rows)} shown") and "state attention" in note


def test_the_text_view_prints_the_tab(monkeypatch):
    panel = graphtab.panel(_reg())
    snap = {"scope": "all", "read_at": None, "panels": {"graphs": panel}}
    out = cockpit.render(snap, width=200, views={}, tab="graphs")
    assert out[2] == graphtab.heading(panel) and out[3].split() == ["State", "Project", "Kind", "Graph", "Nodes",
                                                                      "Edges", "Changed", "Read", "by"]
    assert any("alpha" in x and "notes/graph · work" in x and "1 600" in x for x in out)
    assert "not probed yet" in "\n".join(cockpit.render({"scope": "all", "panels": {}}, tab="graphs"))


# --- a row's detail ---------------------------------------------------------------------------------------------------

def test_a_row_opens_its_counts_freshness_writers_regenerators_and_readers():
    panel = graphtab.panel(_reg())
    d = detail.of("graphs", _row(panel, "alpha", "notes/graph · decisions"))
    sections = dict(d["sections"])
    assert d["title"] == "alpha · notes/graph · decisions" and d["panel"] == "graphs"
    assert sections["Counts"][0] == "2 170 node(s), 5 304 edge(s)" and "ADR 442" in sections["Counts"][1]
    assert sections["Freshness"][0].startswith("current: last written or regenerated 2026-12-11")
    assert "brain adr new|show" in sections["Written by"]
    assert sections["Regenerated by"][0].startswith("research_graph sync")
    assert sections["Read by"] == ["brain adr show", "brain adr revisit", "brain mcp (brain_adr_show)"]
    assert "concept" in sections["In the catalogue, not in this store"][0]
    assert any(x.startswith("decisions: notes/decisions.md") for x in sections["The project's sources beside the graph"])
    code = dict(detail.of("graphs", _row(panel, "gamma", "gamma-lab · gitnexus"))["sections"])
    assert code["Regenerated by"] == ["brain index gamma-lab"] and "brain health code-index" in code["Read by"]
    assert dict(detail.of("graphs", _row(panel, "alpha", "design"))["sections"])["Regenerated by"] == [
        "brain docgraph validate docgraph/design.json"]
    text = detail.lines(d)
    assert text[0] == "alpha · notes/graph · decisions" and "Read by" in text
    assert detail.find({"graphs": panel}, "notes/graph#work") == ("graphs", _row(panel, "alpha", "notes/graph · work"))


def test_the_query_line_is_a_named_extension_point(monkeypatch):
    """PREM-8: the tab's query line is brain graphs search (wi-brain-graphs-search), with the cockpit's scope; its
    hits are drawn by test_graphsearch's tests."""
    assert graphtab.QUERY_LINE["item"] == "wi-brain-graphs-search"
    assert graphtab.query_line("adr revisit") == ["brain", "graphs", "search", "adr", "revisit"]
    assert graphtab.query_line("adr", every=True)[-1] == "--all"
    assert graphtab.query_line("adr", project="alpha")[-2:] == ["--project", "alpha"]
    monkeypatch.setitem(graphtab.QUERY_LINE, "command", "brain graphs search --json")
    assert graphtab.query_line("adr revisit") == ["brain", "graphs", "search", "--json", "adr", "revisit"]
    assert graphtab.query_line("  ") is None


# --- the cockpit reads it -------------------------------------------------------------------------------------------

def test_the_cockpit_reads_the_graphs_after_a_new_scope_and_keeps_them_when_a_read_fails(tmp_path, monkeypatch, store):
    cp = _cockpit(tmp_path, monkeypatch, store)
    assert "graphs" not in cp.refresh()   # the first tick: no probe asked, the graphs wait for it
    assert cockpit.why_empty("graphs", cp.snapshot(), wait="probe in 5 min") == "probe in 5 min"
    cp.select("demo")
    assert cp.refresh() >= set(cockpit.PANELS) and "graphs" not in cp.snapshot()["panels"]  # the others drawn first
    assert cp.refresh() == {"graphs"}   # then the graphs, at a tick of their own, by the real brain graphs
    panel = cp.snapshot()["panels"]["graphs"]
    assert panel["scope"] == "project" and [g["project"] for g in panel["projects"]] == ["demo"]
    work = _row(panel, "demo", "notes/graph · work")
    assert work["kind"] == "layer" and work["nodes"] >= 1 and work["state"] in ("current", "unknown")
    assert "graphs" not in cp.refresh()   # not read again before the next probe

    def broken(root, projs, every):
        raise OSError("git gone")
    monkeypatch.setattr(graphtab, "read", broken)
    failed: set = set()
    assert cp._read_graphs(True, failed) == set() and failed == {"graphs"}
    snap = cp.snapshot()
    assert snap["panels"]["graphs"] is panel and snap["errors"]["graphs"]["error"] == "OSError: git gone"
    seen = []
    monkeypatch.setattr(graphtab, "read", lambda root, projs, every: seen.append(every) or graphtab.panel(_reg()))
    cp.select("all")
    assert "graphs" not in cp.refresh() and seen == []
    assert "graphs" in cp.refresh() and seen == [True]   # every project: brain graphs --all
    assert "graphs" not in cp.snapshot()["errors"]


def test_a_store_read_in_part_keeps_its_error_and_a_broken_field_spoils_no_row():
    """A store whose file is left out still lists its layers, and its error has a row of its own; a malformed field
    of one layer or source leaves the rest of the tab and the row's detail whole."""
    reg = copy.deepcopy(_reg())
    alpha = reg["projects"][0]
    alpha["stores"][0]["error"] = "left out, not parsed: nodes/x.yaml"
    alpha["stores"][0]["layers"][0]["types"] = ["not", "a", "mapping"]
    alpha["sources"][0]["paths"] = 5
    reg["projects"][4]["docgraph"] = [{"name": "epsilon", "path": "docgraph/epsilon.json", "ok": True,
                                      "read_only": True, "ref": "0f" * 20, "nodes": 3, "edges": 2}]
    panel = graphtab.panel(reg)
    store = _row(panel, "alpha", "notes/graph")
    assert (store["kind"], store["state"], store["why"]) == ("store", "unreadable", "left out, not parsed: nodes/x.yaml")
    assert _row(panel, "alpha", "notes/graph · work")["state"] == "current"   # its layers still listed
    assert _row(panel, "alpha", "notes/graph · code")["types"] == {}
    assert "1 to look at" not in graphtab.heading(panel) and "8 to look at" in graphtab.heading(panel)
    sources = dict(detail.of("graphs", _row(panel, "alpha", "notes/graph · decisions"))["sections"])
    assert "decisions: inline" in sources["The project's sources beside the graph"]
    pinned = dict(detail.of("graphs", _row(panel, "epsilon", "epsilon"))["sections"])
    assert pinned["From"] == ["brain graphs --all --json (docs/graphs.md)"]   # a read project has no --project
    assert pinned["Regenerated by"] == ["brain docgraph pin epsilon --from CLONE --ref REF --file PATH"]


def test_a_docgraph_behind_its_head_is_stale_in_the_warning_colour(tmp_path, monkeypatch):
    """review-pr round 1: a project's own documentation graph is read against its checkout's head, as the atlas does;
    a pinned copy keeps its pin; a freshness the registry gives itself wins."""
    import subprocess

    def git(*args):
        return subprocess.run(["git", "-C", str(tmp_path), *args], capture_output=True, text=True, check=True).stdout
    git("init", "-q")
    for n in (1, 2):
        (tmp_path / "f.txt").write_text(str(n), encoding="utf-8")
        git("add", "f.txt")
        git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", f"c{n}")
    old, head = git("rev-parse", "HEAD~1").strip(), git("rev-parse", "HEAD").strip()
    reg = {"v": 1, "scope": "project", "projects": [{"name": "alpha", "root": tmp_path.as_posix(), "found": True,
                                                     "docgraph": [
        {"name": "old", "path": "docgraph/old.json", "ok": True, "read_only": False, "ref": old},
        {"name": "now", "path": "docgraph/now.json", "ok": True, "read_only": False, "ref": head},
        {"name": "pinned", "path": "docgraph/pinned.json", "ok": True, "read_only": True, "ref": old}]}]}
    from brain import graphs
    monkeypatch.setattr(graphs, "registry", lambda root, projs, every: copy.deepcopy(reg))
    panel = graphtab.read(None, [], False)
    old_row, now_row, pinned = (_row(panel, "alpha", n) for n in ("old", "now", "pinned"))
    assert (old_row["state"], graphtab.level(old_row["state"])) == ("stale", "warn")
    assert old_row["why"] == f"describes {old[:12]}, 1 commit(s) behind the head"
    assert now_row["state"] == "current" and (pinned["state"], pinned["why"]) == ("ok", f"pinned at {old[:12]}")
    said = graphtab.panel({"projects": [{"name": "x", "docgraph": [{"name": "d", "ok": True, "freshness": {
        "state": "stale", "reason": "3 behind"}}]}]})
    assert (_rows(said)[0]["state"], _rows(said)[0]["why"]) == ("stale", "3 behind")


def test_a_project_and_its_id_name_one_row_when_two_projects_hold_the_same_store():
    """review-pr round 1: a graph's id is its store and layer, the same in two projects; ``<project>/<id>`` names
    one (brain tui --detail, detail.find), a bare id the first."""
    panel = graphtab.panel(_reg())
    alpha, delta = _row(panel, "alpha", "notes/graph · work"), _row(panel, "delta", "notes/graph · work")
    assert alpha["id"] == delta["id"] == "notes/graph#work"
    assert detail.find({"graphs": panel}, "delta/notes/graph#work") == ("graphs", delta)
    assert detail.find({"graphs": panel}, "alpha/notes/graph#work") == ("graphs", alpha)
    assert cockpit.row_key("graphs", alpha) != cockpit.row_key("graphs", delta)   # the table's keys apart too
