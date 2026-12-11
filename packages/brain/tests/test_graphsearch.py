"""wi-brain-graphs-search: ``brain graphs search`` searches inside every graph layer of the scope's stores, through one
local SQLite FTS5 index rebuilt only when a store changed, a plain scan where FTS5 is missing, the store classes kept
(brain.graphsearch; spec decision premises §8.4, PREM-8; docs/graphs.md « Searching the graphs »), and the Graphs tab's
query line runs it (brain.graphtab, brain.tui_graphsearch)."""

import json
import os
import sqlite3
from pathlib import Path

import pytest

from brain import cli, contracts, graphsearch, graphtab, jsonld, projects

SCHEMA = ("node_types: [ADR, WorkItem, Milestone, Spec, Lesson, Gadget]\n"
          "edge_types: [decided_by, part_of, depends_on]\nstatuses: [active, todo, done, pending, open]\n")
LAB = {
    "work.yaml": "- {id: wi-graph-atlas, type: WorkItem, status: todo, title: The graph atlas registry}\n"
                 "- id: wi-cockpit-band\n  type: WorkItem\n  status: todo\n  title: The cockpit's band\n"
                 "  props: {why: 'the band shows quotas; an atlas of graphs is another item', size: S}\n"
                 "- {id: ms-ship, type: Milestone, status: pending, title: Ship it}\n",
    "decisions.yaml": "- id: adr-2026-01-01-zebra\n  type: ADR\n  status: active\n  title: Zebra stripes in tables\n"
                      "  props: {context: [rows read better, 'quokka'], weight: 3, flag: true}\n",
    "local.yaml": "- {id: gadget-1, type: Gadget, status: active, title: A gadget about atlas lines}\n",
}
OTHER = {"lessons.yaml": "- {id: les-maps, type: Lesson, status: open, title: Atlas lessons learned}\n"
                         "- {id: les-other, type: Lesson, status: open, title: Something else}\n"}


def _store(root: Path, nodes: dict) -> Path:
    s = root / "notes" / "graph"
    (s / "nodes").mkdir(parents=True)
    (s / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    for name, text in nodes.items():
        (s / "nodes" / name).write_text(text, encoding="utf-8")
    return s


@pytest.fixture
def two(tmp_path, monkeypatch):
    """Two projects, each with its store, and a project the brain only reads (no store: nothing to search)."""
    lab, other = tmp_path / "lab", tmp_path / "other"
    _store(lab, LAB)
    _store(other, OTHER)
    reg = tmp_path / "reg" / "projects.yaml"
    reg.parent.mkdir()
    reg.write_text(f"lab: {{root: {lab.as_posix()}}}\nother: {{root: {other.as_posix()}}}\n"
                   "upstream: {title: read only, access: read}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    return lab, other


def _search(capsys, *argv) -> dict:
    capsys.readouterr()
    assert cli.main(["graphs", "search", *argv, "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def _scope(root: Path) -> list:
    return list(projects.load(root).values())


# --- the index ------------------------------------------------------------------------------------------------------

def test_one_index_over_two_stores_each_hit_with_its_store_project_layer_and_open_command(two, capsys):
    lab, other = two
    doc = _search(capsys, "atlas", "--all")
    assert doc["v"] == 1 and doc["scope"] == "all" and doc["engine"] == "fts5" and doc["notice"] == ""
    assert {(s["project"], s["store"], s["nodes"], s["rebuilt"]) for s in doc["stores"]} == {
        ("lab", "notes/graph", 5, True), ("other", "notes/graph", 2, True)}
    found = {h["id"]: h for h in doc["hits"]}
    assert set(found) == {"wi-graph-atlas", "wi-cockpit-band", "gadget-1", "les-maps"}
    assert found["les-maps"]["project"] == "other" and found["les-maps"]["layer"] == "lessons"
    assert found["wi-graph-atlas"]["layer"] == "work" and found["gadget-1"]["layer"] is None   # no layer holds Gadget
    store = (lab / "notes" / "graph").resolve().as_posix()
    assert found["wi-graph-atlas"]["open"] == f"research_graph --store {store} item wi-graph-atlas"
    assert graphsearch.index_path("fts5").is_file()
    assert graphsearch.index_path("fts5").is_relative_to(Path(os.environ["BRAIN_HOME"]) / "cache")
    one = _search(capsys, "atlas", "--project", "other")   # a project's own stores only
    assert [h["id"] for h in one["hits"]] == ["les-maps"] and one["scope"] == "project"


def test_a_query_is_ranked_by_bm25_the_id_and_title_before_a_props_mention(two, capsys):
    hits = _search(capsys, "atlas", "--project", "lab")["hits"]
    ids = [h["id"] for h in hits]
    assert ids[0] == "wi-graph-atlas"   # in its id and its title
    assert ids.index("gadget-1") < ids.index("wi-cockpit-band")   # its title, before a word in a prop
    assert all(a["score"] >= b["score"] for a, b in zip(hits, hits[1:], strict=False))
    band = next(h for h in hits if h["id"] == "wi-cockpit-band")
    assert "[atlas]" in band["snippet"]
    # every word must match, each a prefix; a prop's list and a nested string are searched, never a number or a flag
    assert [h["id"] for h in _search(capsys, "graph", "regis", "--project", "lab")["hits"]] == ["wi-graph-atlas"]
    assert [h["id"] for h in _search(capsys, "quokka", "--project", "lab")["hits"]] == ["adr-2026-01-01-zebra"]
    assert _search(capsys, "true", "--project", "lab")["hits"] == []
    assert [h["id"] for h in _search(capsys, "atlas", "--layer", "work", "--project", "lab")["hits"]] == [
        "wi-graph-atlas", "wi-cockpit-band"]
    assert [h["id"] for h in _search(capsys, "atlas", "--layer", "-", "--project", "lab")["hits"]] == ["gadget-1"]
    assert [h["id"] for h in _search(capsys, "adr", "--project", "lab", "--limit", "1")["hits"]] == [
        "adr-2026-01-01-zebra"]   # the type is searched too


def test_the_index_is_rebuilt_only_for_the_store_that_changed(two, capsys, monkeypatch):
    lab, other = two
    _search(capsys, "atlas", "--all")
    read = []
    real = graphsearch.rows
    monkeypatch.setattr(graphsearch, "rows", lambda store: read.append(store) or real(store))
    again = _search(capsys, "atlas", "--all")
    assert read == [] and not any(s["rebuilt"] for s in again["stores"])   # nothing changed: nothing read again
    nodes = other / "notes" / "graph" / "nodes" / "lessons.yaml"
    nodes.write_text(OTHER["lessons.yaml"] + "- {id: les-new, type: Lesson, status: open, title: Atlas anew}\n",
                     encoding="utf-8")
    after = _search(capsys, "atlas", "--all")
    assert read == [other / "notes" / "graph"]
    assert {s["project"]: s["rebuilt"] for s in after["stores"]} == {"lab": False, "other": True}
    assert "les-new" in {h["id"] for h in after["hits"]}
    con = sqlite3.connect(graphsearch.index_path("fts5"))
    assert con.execute("SELECT count(*) FROM nodes").fetchone() == (8,)   # the changed store's rows replaced
    con.close()


def test_a_store_gone_or_an_unreadable_index_is_handled(two, capsys):
    lab, other = two
    _search(capsys, "atlas", "--all")
    path = graphsearch.index_path("fts5")
    path.write_bytes(b"not a database at all")   # a broken cache: made again, never trusted
    assert {h["id"] for h in _search(capsys, "atlas", "--all")["hits"]} >= {"les-maps", "wi-graph-atlas"}
    import shutil
    shutil.rmtree(other / "notes" / "graph")
    doc = _search(capsys, "atlas", "--project", "lab")
    con = sqlite3.connect(path)
    assert con.execute("SELECT count(*) FROM stores").fetchone() == (1,)   # the gone store's rows dropped
    con.close()
    assert doc["skipped"] == []
    gone = _search(capsys, "atlas", "--project", "other")
    assert gone["hits"] == [] and gone["skipped"][0]["why"].startswith("no schema.yaml or no nodes/")


def test_without_fts5_a_plain_scan_said_once(two, capsys, monkeypatch):
    monkeypatch.setattr(graphsearch, "fts5_available", lambda: False)
    capsys.readouterr()
    assert cli.main(["graphs", "search", "atlas", "--all", "--json"]) == 0
    out, err = capsys.readouterr()
    doc = json.loads(out)
    assert doc["engine"] == "scan" and doc["notice"] == graphsearch.NOTICE
    assert err.count("FTS5 is missing") == 1   # once per call, not once per store or hit
    ids = [h["id"] for h in doc["hits"]]
    assert set(ids) == {"wi-graph-atlas", "wi-cockpit-band", "gadget-1", "les-maps"}
    assert ids[0] == "wi-graph-atlas" and ids[-1] == "wi-cockpit-band"   # the id, then the title, then the rest
    assert "[atlas]" in next(h for h in doc["hits"] if h["id"] == "wi-cockpit-band")["snippet"]
    assert graphsearch.index_path("scan").is_file()   # its own file: never one an FTS5 build wrote
    assert not graphsearch.index_path("fts5").exists()
    assert cli.main(["graphs", "search", "atlas", "--all"]) == 0
    out, err = capsys.readouterr()
    assert err.count("FTS5 is missing") == 1 and "(a plain scan)" in out.splitlines()[0]
    # an underscore separates words as FTS5 splits them; a word is matched within one field, case folded as Unicode
    assert [h["id"] for h in _search(capsys, "graph_regis", "--all")["hits"]] == ["wi-graph-atlas"]
    assert _search(capsys, "atlasregistry", "--all")["hits"] == []
    (two[1] / "notes" / "graph" / "nodes" / "season.yaml").write_text(
        "- {id: les-summer, type: Lesson, status: open, title: Leçons de l'été}\n", encoding="utf-8")
    assert [h["id"] for h in _search(capsys, "ÉTÉ", "LEÇONS", "--all")["hits"]] == ["les-summer"]


def test_a_query_of_signs_alone_is_refused_not_sent_to_fts5(two, capsys):
    for words in ("_", "__ -- **", '"'):
        with pytest.raises(SystemExit) as no_word:
            cli.main(["graphs", "search", "--project", "lab", "--", words])
        assert "no word to search" in str(no_word.value.code)
    assert [h["id"] for h in _search(capsys, '"zebra"', "--project", "lab")["hits"]] == ["adr-2026-01-01-zebra"]


def test_a_sealed_store_is_never_indexed_and_a_confidential_one_needs_the_flag(two, capsys, monkeypatch):
    lab, other = two
    classes = {"lab": ("private", "x"), "other": ("confidential", "its project's floor")}
    monkeypatch.setattr(jsonld, "store_class", lambda cfg, store, project: classes[project])
    doc = _search(capsys, "atlas", "--all")
    assert {h["project"] for h in doc["hits"]} == {"lab"}
    assert doc["skipped"] == [{"project": "other", "store": "notes/graph", "class": "confidential",
                               "why": "confidential: indexed on this machine, searched only with --confidential "
                                      "(its project's floor)"}]
    assert "les-maps" in {h["id"] for h in _search(capsys, "atlas", "--all", "--confidential")["hits"]}
    classes["other"] = ("sealed", "the store vault")
    sealed = _search(capsys, "atlas", "--all", "--confidential")
    assert {h["project"] for h in sealed["hits"]} == {"lab"} and sealed["skipped"][0]["class"] == "sealed"
    con = sqlite3.connect(graphsearch.index_path("fts5"))
    assert con.execute("SELECT DISTINCT project FROM stores").fetchall() == [("lab",)]   # its rows dropped
    assert con.execute("SELECT count(*) FROM nodes WHERE id = 'les-maps'").fetchone() == (0,)
    con.close()

    # a store that becomes sealed while it is outside the scope searched loses its rows all the same
    classes["other"] = ("private", "x")
    _search(capsys, "atlas", "--all")
    classes["other"] = ("sealed", "raised since")
    _search(capsys, "atlas", "--project", "lab")
    con = sqlite3.connect(graphsearch.index_path("fts5"))
    assert con.execute("SELECT DISTINCT project FROM stores").fetchall() == [("lab",)]
    con.close()

    def broken(cfg, store, project):
        raise jsonld.Refused("the floor cannot be read")
    monkeypatch.setattr(jsonld, "store_class", broken)   # fails closed: no store indexed, each one said
    closed = _search(capsys, "atlas", "--all", "--confidential")
    assert closed["hits"] == [] and {s["class"] for s in closed["skipped"]} == {"sealed"}
    assert "cannot be read" in closed["skipped"][0]["why"]


def test_a_store_two_projects_share_takes_the_strictest_of_their_classes(two, tmp_path):
    lab, _ = two
    pair = [projects.Project("a", lab), projects.Project("b", lab)]
    floors = {"a": ("private", "a's"), "b": ("sealed", "b's floor")}
    got = graphsearch.scope_stores(tmp_path, pair, lambda store, project: floors[project])
    assert [(s.project, s.cls, s.why) for s in got] == [("a", "sealed", "b's floor")]   # named by the first


def _registry(tmp_path: Path, text: str, monkeypatch) -> None:
    reg = tmp_path / "reg" / "projects.yaml"
    reg.write_text(text, encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))


def _index_bytes() -> bytes:
    """The index as it lies on the disk: its file and its WAL, if one is left."""
    path = graphsearch.index_path("fts5")
    return b"".join(p.read_bytes() for p in (path, path.with_name(path.name + "-wal")) if p.is_file())


def test_an_overlay_is_classed_by_its_own_project_too(two, tmp_path, capsys, monkeypatch):
    """A store sealed in its own project, read by another project as an overlay, is never indexed nor returned."""
    lab, other = two
    _registry(tmp_path, f"lab: {{root: {lab.as_posix()}}}\n"
                        f"other: {{root: {other.as_posix()}, overlays: [{(lab / 'notes' / 'graph').as_posix()}]}}\n",
              monkeypatch)
    monkeypatch.setattr(jsonld, "store_class", lambda cfg, store, project: (
        ("sealed", "lab's floor") if project == "lab" else ("private", "x")))
    for argv in (["--project", "other"], ["--all"], ["--project", "other", "--confidential"]):
        doc = _search(capsys, "atlas", *argv)
        assert {h["project"] for h in doc["hits"]} <= {"other"} and "wi-graph-atlas" not in {h["id"] for h in doc["hits"]}
        lab_rows = [s for s in doc["skipped"] if s["class"] == "sealed"]
        assert lab_rows and "its own project lab's class" in lab_rows[0]["why"] or argv == ["--all"]
    con = sqlite3.connect(graphsearch.index_path("fts5"))
    assert con.execute("SELECT count(*) FROM nodes WHERE id = 'wi-graph-atlas'").fetchone() == (0,)
    con.close()
    assert b"cockpit's band" not in _index_bytes()


def test_a_store_turned_sealed_leaves_no_word_in_the_index_file(two, capsys, monkeypatch):
    lab, other = two
    (other / "notes" / "graph" / "nodes" / "secret.yaml").write_text(
        "- {id: les-secret, type: Lesson, status: open, title: Xylophonistic quarrel}\n", encoding="utf-8")
    classes = {"lab": ("private", "x"), "other": ("private", "x")}
    monkeypatch.setattr(jsonld, "store_class", lambda cfg, store, project: classes[project])
    assert [h["id"] for h in _search(capsys, "xylophonistic", "--all")["hits"]] == ["les-secret"]
    assert b"Xylophonistic" in _index_bytes()   # its title, in FTS5's content table
    classes["other"] = ("sealed", "raised")
    _search(capsys, "atlas", "--project", "lab")   # outside the scope searched: dropped all the same
    raw = _index_bytes()
    assert b"Xylophonistic" not in raw and b"xylophonistic" not in raw and b"Atlas lessons" not in raw


def test_an_overlay_whose_owner_cannot_be_read_is_never_indexed(two, tmp_path, monkeypatch):
    lab, other = two
    _registry(tmp_path, f"lab: {{root: {lab.as_posix()}}}\n"
                        f"other: {{root: {other.as_posix()}, overlays: [{(lab / 'notes' / 'graph').as_posix()}]}}\n",
              monkeypatch)
    scope = [projects.load(tmp_path)["other"]]

    def unreadable(*args, **kwargs):
        raise OSError("projects.yaml: permission denied")
    monkeypatch.setattr(projects, "load", unreadable)   # the registry out of reach once the scope is known
    doc = graphsearch.search(tmp_path, scope, "atlas")
    assert [h["id"] for h in doc["hits"]] == ["les-maps"]   # its own store, never the overlay
    assert [(s["store"], s["class"]) for s in doc["skipped"]] == [((lab / "notes" / "graph").as_posix(), "sealed")]
    assert "owner unknown" in doc["skipped"][0]["why"]
    con = sqlite3.connect(graphsearch.index_path("fts5"))
    assert con.execute("SELECT count(*) FROM nodes WHERE id = 'wi-graph-atlas'").fetchone() == (0,)
    con.close()


def test_a_store_declared_sealed_by_a_machine_path_is_sealed(two, tmp_path, capsys, monkeypatch):
    home = tmp_path / "home"
    vault = home / "vault"
    store = _store(vault, {"v.yaml": "- {id: les-vault, type: Lesson, status: open, title: Atlas in the vault}\n"})
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"v": 1, "identity": {"owner": "Ada", "kind": "person"}, "classes": {"stores": {
        "vault": {"class": "sealed", "paths": ["~/vault"]}, "repo": {"class": "private", "paths": ["**"]}}}}),
        encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    from brain import config
    cls, why = jsonld.store_class(config.load(tmp_path), store, "")
    assert cls == "sealed" and "the store vault (sealed)" in why
    lab, other = two
    _registry(tmp_path, f"lab: {{root: {lab.as_posix()}}}\nvault: {{root: {vault.as_posix()}}}\n", monkeypatch)
    doc = _search(capsys, "atlas", "--all", "--confidential")
    assert "les-vault" not in {h["id"] for h in doc["hits"]}
    assert [(s["project"], s["class"]) for s in doc["skipped"]] == [("vault", "sealed")]
    assert b"Atlas in the vault" not in _index_bytes()


def test_a_scrub_cut_short_runs_again_at_the_next_open(two, capsys, monkeypatch):
    lab, other = two
    classes = {"lab": ("private", "x"), "other": ("private", "x")}
    monkeypatch.setattr(jsonld, "store_class", lambda cfg, store, project: classes[project])
    _search(capsys, "atlas", "--all")
    real = graphsearch.scrub
    monkeypatch.setattr(graphsearch, "scrub", lambda con: None)   # the process killed before its scrub
    classes["other"] = ("sealed", "raised")
    _search(capsys, "atlas", "--all")
    con = sqlite3.connect(graphsearch.index_path("fts5"))
    assert graphsearch.scrub_pending(con)   # the mark left in the index, beside the deleted rows
    con.close()
    ran = []
    monkeypatch.setattr(graphsearch, "scrub", lambda con: ran.append(1) or real(con))
    _search(capsys, "atlas", "--project", "lab")   # nothing dropped by this call: the pending scrub runs all the same
    assert ran == [1]
    assert b"Atlas lessons learned" not in _index_bytes() and b"lessons" not in _index_bytes()
    _search(capsys, "atlas", "--project", "lab")
    assert ran == [1]   # done: not again
    con = sqlite3.connect(graphsearch.index_path("fts5"))
    assert not graphsearch.scrub_pending(con)
    con.close()


def test_the_cockpit_waits_a_few_seconds_for_the_index_then_says_busy(two, tmp_path, monkeypatch):
    from brain import filelock
    monkeypatch.setattr(graphtab, "COCKPIT_WAIT", 0.3)
    held = filelock.Lock("graphs-search-fts5", ttl=60).acquire()
    try:
        import time
        start = time.monotonic()
        with pytest.raises(graphsearch.Busy, match="busy"):
            graphtab.hits(tmp_path, _scope(two[0]), True, "atlas")
        assert time.monotonic() - start < 5   # never the command line's two minutes
    finally:
        held.release()
    assert graphtab.hits(tmp_path, _scope(two[0]), True, "atlas")["hits"]


def test_only_the_stores_searched_are_listed_in_stores(two, capsys, monkeypatch):
    monkeypatch.setattr(jsonld, "store_class", lambda cfg, store, project: (
        ("confidential", "x") if project == "other" else ("private", "x")))
    doc = _search(capsys, "atlas", "--all")
    assert [s["project"] for s in doc["stores"]] == ["lab"] and doc["skipped"][0]["project"] == "other"
    assert {s["project"] for s in _search(capsys, "atlas", "--all", "--confidential")["stores"]} == {"lab", "other"}
    capsys.readouterr()
    assert cli.main(["graphs", "search", "atlas", "--all"]) == 0
    assert "in 1 store(s)" in capsys.readouterr().out.splitlines()[0]


def test_an_engine_update_a_deleted_node_file_or_a_moved_store_rebuild_their_rows(two, tmp_path, capsys,
                                                                                    monkeypatch):
    lab, other = two
    _search(capsys, "atlas", "--all")
    monkeypatch.setattr(graphsearch, "__version__", "99.0.0")   # another engine: its layers may differ
    assert all(s["rebuilt"] for s in _search(capsys, "atlas", "--all")["stores"])
    (lab / "notes" / "graph" / "nodes" / "local.yaml").unlink()
    after = _search(capsys, "atlas", "--all")
    assert "gadget-1" not in {h["id"] for h in after["hits"]}
    assert {s["project"]: s["rebuilt"] for s in after["stores"]} == {"lab": True, "other": False}
    (other / "notes" / "graph").rename(other / "notes" / "moved")
    _registry(tmp_path, f"lab: {{root: {lab.as_posix()}}}\nother: {{root: {other.as_posix()}, "
                        "stores: [notes/moved]}\n", monkeypatch)
    moved = _search(capsys, "atlas", "--all")
    assert {(s["project"], s["store"]) for s in moved["stores"]} == {("lab", "notes/graph"), ("other", "notes/moved")}
    con = sqlite3.connect(graphsearch.index_path("fts5"))
    assert con.execute("SELECT count(*) FROM stores").fetchone() == (2,)   # the old path's rows dropped
    assert con.execute("SELECT count(*) FROM nodes WHERE id = 'les-maps'").fetchone() == (1,)
    con.close()


def test_four_processes_and_two_threads_share_one_index_without_a_broken_write(two, tmp_path):
    import subprocess
    import sys
    import threading
    argv = [sys.executable, "-m", "brain", "graphs", "search", "atlas", "--all", "--json"]
    procs = [subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(4)]
    outs = [p.communicate(timeout=300) for p in procs]
    assert [p.returncode for p in procs] == [0] * 4, [err for _, err in outs]
    ids = [sorted(h["id"] for h in json.loads(out)["hits"]) for out, _ in outs]
    assert all(i == ids[0] for i in ids) and "les-maps" in ids[0]
    for side in ("", "-wal", "-shm"):   # a fresh index for the threads
        path = graphsearch.index_path("fts5")
        path.with_name(path.name + side).unlink(missing_ok=True)
    scope, got, errors = _scope(two[0]), [], []

    def one():
        try:
            got.append(sorted(h["id"] for h in graphsearch.search(tmp_path, scope, "atlas", every=True)["hits"]))
        except Exception as exc:   # collected: the assertion below says it
            errors.append(exc)
    threads = [threading.Thread(target=one) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(120)
    assert errors == [] and got == [ids[0], ids[0]]
    assert not list(graphsearch.index_path("fts5").parent.glob("*.tmp"))


# --- the command line -----------------------------------------------------------------------------------------------

def test_the_command_line_takes_the_parents_flags_either_side_and_refuses_no_word(two, capsys):
    capsys.readouterr()
    assert cli.main(["--project", "lab", "graphs", "--json", "search", "atlas"]) == 0   # flags before the subcommand
    assert json.loads(capsys.readouterr().out)["hits"][0]["id"] == "wi-graph-atlas"
    assert cli.main(["graphs", "--project", "lab", "--json"]) == 0   # the list itself, --project after it
    assert json.loads(capsys.readouterr().out)["projects"][0]["name"] == "lab"
    with pytest.raises(SystemExit) as no_word:
        cli.main(["graphs", "search", "--project", "lab", "--", "%%"])
    assert "no word to search" in str(no_word.value.code)
    with pytest.raises(SystemExit) as atlas:
        cli.main(["graphs", "--atlas", "search", "x", "--project", "lab"])
    assert "--atlas" in str(atlas.value.code)


def test_the_text_groups_hits_by_layer_each_on_its_lines_with_its_open_command(two, capsys, tmp_path):
    lab, _ = two
    (lab / "notes" / "graph" / "nodes" / "odd.yaml").write_text(
        "- id: wi-odd\n  type: WorkItem\n  status: todo\n  title: \"Atlas\\nwith a newline, quotes ' \\\" % $ &amp;\"\n",
        encoding="utf-8")
    capsys.readouterr()
    assert cli.main(["graphs", "search", "atlas", "--project", "lab"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "4 hit(s) for « atlas » in 1 store(s) (bm25)"
    assert "work: 3" in out and "(no layer): 1" in out
    odd = next(line for line in out if "wi-odd" in line and "WorkItem" in line)
    assert "Atlas with a newline, quotes ' \" % $ &amp;" in odd   # one line, the text as it is
    assert any(line.strip().startswith("research_graph --store ") for line in out)


# --- the contract ---------------------------------------------------------------------------------------------------

def test_the_json_keys_are_the_registered_contract(two, capsys, monkeypatch):
    doc = _search(capsys, "atlas", "--all")
    monkeypatch.setattr(jsonld, "store_class", lambda cfg, store, project: (
        "confidential" if project == "other" else "private", "x"))
    skipped = _search(capsys, "atlas", "--all")
    k = graphsearch.KEYS
    assert tuple(sorted(doc)) == tuple(sorted(k["document"]))
    assert all(set(h) == set(k["hit"]) for h in doc["hits"]) and doc["hits"]
    assert all(set(s) == set(k["store"]) for s in doc["stores"])
    assert skipped["skipped"] and all(set(s) == set(k["skipped"]) for s in skipped["skipped"])
    entry = contracts.by_id()["graphs-search"]
    assert entry.kind == "output" and entry.version() == graphsearch.V == doc["v"] == 1
    assert entry.surface() == {**{name: list(keys) for name, keys in k.items()}, "engines": list(graphsearch.ENGINES)}


# --- the Graphs tab's query line ------------------------------------------------------------------------------------

def test_the_tabs_query_line_reads_the_hits_for_the_cockpits_scope(two, tmp_path):
    lab, _ = two
    doc = graphtab.hits(tmp_path, _scope(lab), True, "atlas")
    assert doc["v"] == 1 and {h["id"] for h in doc["hits"]} >= {"les-maps", "wi-graph-atlas"}
    top = doc["hits"][0]
    cells = graphtab.hit_cells(top)
    assert len(cells) == len(graphtab.HIT_COLUMNS) and cells[4] == top["id"] and cells[2] == top["layer"]
    assert graphtab.hit_cells({"id": "x"}) == ("-", "-", "(no layer)", "-", "x", "")   # a v 1 key missing: -
    assert graphtab.hits_heading(doc).startswith(f"{len(doc['hits'])} hit(s) for « atlas » in 2 store(s) (bm25)")
    assert graphtab.hit_detail(top)[-1] == top["open"]
    with pytest.raises(ValueError):
        graphtab.hits(tmp_path, _scope(lab), True, "  ")


def test_n_on_the_graphs_tab_opens_the_query_line_and_its_hits_fill_a_table(two, tmp_path):
    pytest.importorskip("textual")
    from test_tui import _run
    from test_tui_side import _rest
    from textual.widgets import DataTable, Input, Static

    from brain.tui_graphsearch import GraphSearchScreen
    lab, _ = two

    async def check(app, pilot, fake):
        fake.root, fake.projs, fake.every = tmp_path, _scope(lab), True
        await pilot.press("n")   # not on the Graphs tab: nothing
        await pilot.pause(0.1)
        assert not isinstance(app.screen, GraphSearchScreen)
        await pilot.press("G")
        await _rest(pilot, app)
        await pilot.press("n")
        await pilot.pause(0.1)
        assert isinstance(app.screen, GraphSearchScreen)
        assert app.screen.focused is app.screen.query_one("#gs-query", Input)
        await pilot.press(*"atlas", "enter")
        await _rest(pilot, app)
        table = app.screen.query_one("#gs-hits", DataTable)
        assert [str(c.label) for c in table.ordered_columns] == list(graphtab.HIT_COLUMNS)
        ids = [str(table.get_row_at(i)[4]) for i in range(table.row_count)]
        assert ids[0] == "wi-graph-atlas" and "les-maps" in ids
        line = str(app.screen.query_one("#gs-line", Static).render())
        assert "research_graph --store" in line and "wi-graph-atlas" in line
        app.screen.show({"hits": [], "query": "old", "engine": "fts5"}, "", app.screen.seq - 1)   # an older answer
        assert table.row_count == len(ids)   # dropped: the last query's hits stay
        from brain import filelock
        held = filelock.Lock("graphs-search-fts5", ttl=60).acquire()   # another search holds the index
        try:
            graphtab.COCKPIT_WAIT, wait = 0.3, graphtab.COCKPIT_WAIT
            await pilot.press("enter")
            await _rest(pilot, app)
            await pilot.pause(0.5)
            await app.workers.wait_for_complete()
            await pilot.pause(0.1)
        finally:
            graphtab.COCKPIT_WAIT = wait
            held.release()
        assert table.row_count == 1 and str(table.get_row_at(0)[5]) == graphtab.BUSY_ROW
        assert "try again" in str(app.screen.query_one("#gs-line", Static).render())
        await pilot.press("escape")
        await pilot.pause(0.1)
        assert not isinstance(app.screen, GraphSearchScreen) and app.tab == "graphs"
        await pilot.press("slash", *"lessons", "enter")   # Enter in the bar's search: the words run at once
        await _rest(pilot, app)
        assert isinstance(app.screen, GraphSearchScreen)
        table = app.screen.query_one("#gs-hits", DataTable)
        assert [str(table.get_row_at(i)[4]) for i in range(table.row_count)] == ["les-maps"]
    _run(check)
