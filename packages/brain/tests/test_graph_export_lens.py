"""wi-brain-graph-export-a1: ``brain graph export --format lens`` and ``--to ADAPTER`` write a store as one lens
document (brain.lensgraph, docs/graph-export.md « The lens document »): the shape a graph gateway serves, {lens,
nodes, relationships, meta}, meta.freshness the store's own declaration of its age. The round trip finds every own
node and every edge back (the frozen store of the last release included); the keys a gateway reads are there and no
relationship points at nothing; text is escaped; the freshness comes from git, never a file's mtime; --to follows
the declaration (format, ceiling, state folder) and refuses what it cannot follow. The real engine, nothing faked."""

from __future__ import annotations

import datetime as _dt
import json
import subprocess
from pathlib import Path

import pytest
from research_graph.cli import main as research_graph
from research_graph.loader import load_store

from brain import cli, graphadapters as ga, jsonld, lensgraph
from brain.commands import graph

FROZEN = Path(__file__).parent / "fixtures" / "stores" / "v0.8.1" / "brain"
ODD = "Line one\nline \"two\" & <three> 'four' 100% $HOME é"
NODE_KEYS = {"id", "label", "properties"}
REL_KEYS = {"id", "sourceId", "targetId", "type", "confidence", "reason"}
FRESHNESS_KEYS = {"source", "generated_at", "source_commit", "source_mtime", "uncommitted", "ttl_hours",
                  "age_hours", "stale", "reason"}


def _export(capsys, *argv) -> tuple[int, dict | None, str]:
    """(exit code, the document printed or None, stderr) of ``brain ... graph export ...``."""
    capsys.readouterr()
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, (json.loads(out) if code == 0 and out.strip().startswith("{") else None), err


def _store(tmp_path, nodes: str, edges: str, name: str = "root") -> Path:
    root = tmp_path / name
    store = root / "notes" / "graph"
    assert research_graph(["--store", str(store), "--repo-root", str(root), "init", "--owner", "Ada"]) == 0
    (store / "nodes" / "work.yaml").write_text(nodes, encoding="utf-8")
    (store / "edges" / "work.yaml").write_text(edges, encoding="utf-8")
    return store


def _assert_contract(doc: dict) -> None:
    """What a gateway reads: three keys at the top (and lens), each node {id, label, properties} with a name and a
    domainType, each relationship {id, sourceId, targetId, type, confidence, reason} whose ends are nodes of the
    document, no property an empty text, ids unique, meta's counts true and its freshness declared."""
    assert {"lens", "nodes", "relationships", "meta"} == set(doc)
    assert set(doc["lens"]) == {"name", "backend", "schema_type"}
    ids = [n["id"] for n in doc["nodes"]]
    assert len(ids) == len(set(ids))
    for n in doc["nodes"]:
        assert set(n) == NODE_KEYS and n["label"] == lensgraph.LABEL
        p = n["properties"]
        assert p["name"] and p["domainType"] and p["community"] == p["domainType"]
        assert all(v not in ("", None) for v in p.values()), n
        assert all(isinstance(v, (str, int, float, bool)) for v in p.values()), n
    rids = [r["id"] for r in doc["relationships"]]
    assert len(rids) == len(set(rids))
    have = set(ids)
    for r in doc["relationships"]:
        assert set(r) == REL_KEYS and r["confidence"] == 1.0
        assert r["sourceId"] in have and r["targetId"] in have, r
    m = doc["meta"]
    assert (m["format"], m["v"]) == (lensgraph.FORMAT, lensgraph.V) and m["truncated"] is False
    assert m["node_count"] == len(doc["nodes"]) and m["edge_count"] == len(doc["relationships"])
    assert set(m["freshness"]) == FRESHNESS_KEYS and m["freshness"]["source"] == "content"
    assert m["freshness"]["stale"] is None   # decided at read time, never a green frozen into a snapshot


# --- the round trip and the contract -------------------------------------------------------------------------------

def test_the_last_releases_frozen_store_round_trips_and_keeps_the_contract(tmp_path, capsys):
    store = FROZEN / "notes" / "graph"
    out = tmp_path / "frozen.json"
    capsys.readouterr()
    assert cli.main(["--root", str(FROZEN), "graph", "export", "--format", "lens", "--store", str(store),
                     "--out", str(out)]) == 0
    assert "brain-graph-lens v 1" in capsys.readouterr().out
    doc = json.loads(out.read_text(encoding="utf-8"))
    _assert_contract(doc)
    g = load_store(store)
    meta, nodes, edges = lensgraph.read(doc)
    own = jsonld.own_nodes(g)
    assert set(nodes) == {str(n) for n in own} and len(nodes) > 5
    for n in own:
        assert nodes[str(n)]["domainType"] == g.nodes[n]["type"]
        assert nodes[str(n)]["name"] == str(g.nodes[n].get("title") or n)
    want = [(e["from"], e["type"], e["to"]) for e in jsonld.raw_edges(store) if e["from"] in g and e["to"] in g]
    assert sorted(edges) == sorted(want) and edges
    assert (meta["class"], meta["store"], meta["edges_outside"]) == ("private", "notes/graph", 0)


def test_fields_props_and_text_are_escaped_and_typed(store, capsys):
    (store / "nodes" / "work.yaml").write_text(
        f"- {{id: \"wi-odd id#1\", type: WorkItem, status: todo, title: {json.dumps(ODD)}, level: 2,\n"
        f"   anchor: \"docs/x.md#top\",\n"
        f"   props: {{note: {json.dumps(ODD)}, name: shadowed, prop_x: 1, when: 2026-12-08, empty: null,\n"
        f"           links: [a, {{b: c}}], n: 3, flag: true, blank: \"\"}}}}\n"
        f"- {{id: wi-two, type: WorkItem, status: done}}\n", encoding="utf-8")
    (store / "edges" / "work.yaml").write_text("- {from: \"wi-odd id#1\", to: wi-two, type: depends_on}\n",
                                               encoding="utf-8")
    code, doc, _ = _export(capsys, "--root", str(store.parents[1]), "--store", str(store), "graph", "export",
                           "--format", "lens")
    assert code == 0
    text = lensgraph.dumps(doc)
    assert json.loads(text) == doc and text.endswith("\n")
    by = {n["id"]: n["properties"] for n in doc["nodes"]}
    p = by["wi-odd id#1"]
    assert p["name"] == ODD and p["note"] == ODD and p["filePath"] == "docs/x.md#top" and p["level"] == 2
    assert p["prop_name"] == "shadowed" and p["prop_prop_x"] == 1 and "empty" not in p
    assert p["when"] == "2026-12-08" and p["n"] == 3 and p["flag"] is True
    assert json.loads(p["links"]) == ["a", {"b": "c"}]
    assert by["wi-two"] == {"name": "wi-two", "domainType": "WorkItem", "community": "WorkItem", "status": "done"}
    assert doc["relationships"] == [{"id": "wi-odd id#1->wi-two:depends_on", "sourceId": "wi-odd id#1",
                                     "targetId": "wi-two", "type": "depends_on", "confidence": 1.0,
                                     "reason": "an edge of the store"}]
    assert "blank" not in p   # an empty text says nothing: left out, never a value a viewer would colour


def test_every_edge_of_a_pair_is_kept_and_edge_props_counted(store, capsys):
    (store / "edges" / "work.yaml").write_text(
        "- {from: wi-one, to: ms-x, type: part_of}\n"
        "- {from: wi-one, to: ms-x, type: depends_on, props: {why: the milestone first}}\n"
        "- {from: wi-one, to: ms-x, type: part_of}\n", encoding="utf-8")
    code, doc, err = _export(capsys, "--root", str(store.parents[1]), "--store", str(store), "graph", "export",
                             "--format", "lens")
    assert code == 0 and "1 edge(s) carry props a brain-graph-lens v 1 document leaves out" in err
    _assert_contract(doc)
    assert [r["id"] for r in doc["relationships"]] == ["wi-one->ms-x:part_of", "wi-one->ms-x:depends_on",
                                                       "wi-one->ms-x:part_of#2"]
    assert doc["meta"]["edge_props_left_out"] == 1


def test_select_leaves_an_edge_to_an_unselected_node_out_and_counts_it(store, capsys):
    (store / "edges" / "work.yaml").write_text("- {from: wi-one, to: spec-x, type: specified_by}\n"
                                               "- {from: wi-two, to: ms-x, type: part_of}\n", encoding="utf-8")
    code, doc, _ = _export(capsys, "--root", str(store.parents[1]), "--store", str(store), "graph", "export",
                           "--format", "lens", "--select", "wi-one")
    assert code == 0
    _assert_contract(doc)
    assert [n["id"] for n in doc["nodes"]] == ["wi-one"] and doc["relationships"] == []
    assert (doc["meta"]["edges_outside"], doc["meta"]["select"]) == (1, ["wi-one"])
    code, doc, _ = _export(capsys, "--root", str(store.parents[1]), "--store", str(store), "graph", "export",
                           "--format", "lens", "--select", "wi-one", "--hops", "1")
    assert code == 0 and [n["id"] for n in doc["nodes"]] == ["spec-x", "wi-one"]
    assert len(doc["relationships"]) == 1 and doc["meta"]["edges_outside"] == 0


def test_another_stores_node_is_a_foreign_node_so_nothing_dangles(tmp_path, monkeypatch, capsys):
    hstore = _store(tmp_path, "- {id: wi-a, type: WorkItem, status: todo, title: Home step}\n",
                    "- {from: wi-a, to: wi-s, type: depends_on}\n", "home")
    _store(tmp_path, "- {id: wi-s, type: WorkItem, status: doing, title: Parent step}\n", "", "parent")
    reg = tmp_path / "brain" / "projects.yaml"
    reg.parent.mkdir(exist_ok=True)
    reg.write_text(f"home:\n  root: {hstore.parents[1].as_posix()}\n"
                   f"parent:\n  root: {(tmp_path / 'parent').as_posix()}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    code, doc, _ = _export(capsys, "--project", "home", "graph", "export", "--format", "lens")
    assert code == 0
    _assert_contract(doc)
    by = {n["id"]: n["properties"] for n in doc["nodes"]}
    assert by["wi-s"]["foreign"] is True and by["wi-s"]["store"].startswith("parent")
    assert by["wi-s"]["domainType"] == "WorkItem" and by["wi-s"]["name"] == "Parent step"
    assert doc["meta"]["foreign_nodes"] == 1 and "foreign" not in by["wi-a"]
    assert set(lensgraph.read(doc)[1]) == {"wi-a"}   # the store's own nodes only


def test_a_reader_refuses_another_format_or_a_newer_v(store, capsys):
    code, doc, _ = _export(capsys, "--root", str(store.parents[1]), "--store", str(store), "graph", "export",
                           "--format", "lens")
    assert lensgraph.read(doc)[0]["v"] == 1
    for bad in ({**doc, "meta": {**doc["meta"], "v": 2}}, {**doc, "meta": {**doc["meta"], "format": "x"}},
                {"nodes": []}, {**doc, "meta": {**doc["meta"], "v": True}},
                {**doc, "nodes": [{"id": "x"}]}, {**doc, "relationships": [{"id": "r"}]}):
        with pytest.raises(jsonld.ExportError):
            lensgraph.read(bad)


def test_two_labels_never_share_a_file_name():
    names = {graph._slug("p", "notes/graph"), graph._slug("p", "notes_graph"), graph._slug("p", "notes graph")}
    assert len(names) == 3 and graph._slug("p", "notes_graph") == "p--notes_graph"


def test_a_commit_ahead_of_the_clock_is_age_zero(store, monkeypatch):
    from brain import graphs
    monkeypatch.setattr(graphs, "freshness", lambda folder, names: {"commit": "abc", "day": "x", "uncommitted": False})
    monkeypatch.setattr(graphs, "_git", lambda folder, *a: "1893456000\n")   # 2030-01-01T00:00:00Z
    f = lensgraph.freshness(store, _dt.datetime(2026, 1, 1, tzinfo=_dt.timezone.utc))
    assert f["age_hours"] == 0.0 and f["source_mtime"] == "2030-01-01T00:00:00Z"


# --- freshness: the store declares it, from git -------------------------------------------------------------------

def _git(cwd: Path, *argv: str) -> None:
    subprocess.run(["git", "-c", "user.name=Ada", "-c", "user.email=ada@example.invalid", "-c",
                    "commit.gpgsign=false", *argv], cwd=cwd, check=True, capture_output=True,
                   timeout=60)


def test_freshness_is_the_stores_last_commit_and_says_uncommitted_changes(store):
    root = store.parents[1]
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "the store")
    later = _dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(hours=3)
    f = lensgraph.freshness(store, later, ttl_hours=24)
    assert set(f) == FRESHNESS_KEYS and f["source"] == "content" and f["ttl_hours"] == 24
    assert f["source_commit"] and f["uncommitted"] is False, f
    assert f["source_mtime"] and f["source_mtime"].endswith("Z"), f
    assert 2.9 <= f["age_hours"] <= 3.1 and f["stale"] is None
    assert f["generated_at"] == later.isoformat(timespec="seconds").replace("+00:00", "Z")
    (store / "nodes" / "work.yaml").write_text("- {id: wi-one, type: WorkItem, status: done}\n", encoding="utf-8")
    f = lensgraph.freshness(store, later)
    assert f["uncommitted"] is True and "uncommitted" in f["reason"] and f["ttl_hours"] is None


def test_freshness_outside_git_is_unknown_never_a_files_mtime(store):
    f = lensgraph.freshness(store, _dt.datetime.now(_dt.timezone.utc))
    assert (f["source_commit"], f["source_mtime"], f["age_hours"], f["stale"]) == (None, None, None, None)
    assert "in no git checkout" in f["reason"]


def test_ttl_hours_reaches_meta_and_is_refused_where_it_means_nothing(store, capsys):
    base = ("--root", str(store.parents[1]), "--store", str(store), "graph", "export")
    code, doc, _ = _export(capsys, *base, "--format", "lens", "--ttl-hours", "12")
    assert code == 0 and doc["meta"]["freshness"]["ttl_hours"] == 12
    code, _, err = _export(capsys, *base, "--ttl-hours", "12")
    assert code == 1 and "only with the lens format" in err
    for bad in ("-1", "nan", "inf"):
        code, _, err = _export(capsys, *base, "--format", "lens", "--ttl-hours", bad)
        assert code == 1 and "finite number" in err, bad


# --- --to ADAPTER: the declaration decides --------------------------------------------------------------------------

def _decl(**over) -> dict:
    d = {"genre": "graph", "title": "a hub's lens", "direction": "export", "exit": "machine", "source": "graph",
         "key": "id", "owns": [], "select": {}, "class_ceiling": "private", "state": "adapters/hub",
         "format": {"id": "brain-graph-lens", "v": 1}, "class": "extra", "profile": "custom",
         "provides": ["a hub's lens"], "requires": [], "resources": {}, "fallback": "the store's YAML"}
    d.update(over)
    return {k: v for k, v in d.items() if v is not None}


@pytest.fixture
def owner(store, monkeypatch):
    """The store's root with a config.json declaring the owner's export adapters."""
    root = store.parents[1]

    def declare(**adapters):
        (root / "config.json").write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"},
                                                      "knowledge": {"adapters": adapters}}), encoding="utf-8")
        monkeypatch.setenv("BRAIN_CONFIG", str(root / "config.json"))
    return root, declare


def test_to_writes_the_lens_into_the_adapters_state_folder(owner, store, capsys):
    root, declare = owner
    declare(hub=_decl())
    capsys.readouterr()
    assert cli.main(["--root", str(root), "--store", str(store), "graph", "export", "--to", "hub",
                     "--ttl-hours", "6"]) == 0
    said = capsys.readouterr().out
    files = list((ga.state_dir("hub")).glob("*.json"))
    assert len(files) == 1 and str(files[0]) in said
    assert files[0].name == f"{graph._slug('root', 'notes/graph')}.json"
    assert files[0].name.startswith("root--notes_graph.") and files[0].name.endswith(".json")
    doc = json.loads(files[0].read_text(encoding="utf-8"))
    _assert_contract(doc)
    assert doc["meta"]["freshness"]["ttl_hours"] == 6
    out = root / "elsewhere.json"   # --out wins over the state folder
    assert cli.main(["--root", str(root), "--store", str(store), "graph", "export", "--to", "hub",
                     "--out", str(out)]) == 0
    assert lensgraph.read(json.loads(out.read_text(encoding="utf-8")))[0]["format"] == "brain-graph-lens"


def test_to_an_engine_adapter_writes_its_format(store, capsys):
    out = store.parents[1] / "x.jsonld"
    code, _, _ = _export(capsys, "--root", str(store.parents[1]), "--store", str(store), "graph", "export",
                         "--to", "jsonld", "--out", str(out))
    assert code == 0 and jsonld.read(json.loads(out.read_text(encoding="utf-8")))[0]["brain:v"] == 1


@pytest.mark.parametrize(("decl", "argv", "said"), [
    (None, ["--to", "nobody"], "no graph adapter of this id is declared"),
    (_decl(direction="import"), ["--to", "hub"], "direction import, not export"),
    (_decl(status="planned", item="wi-x"), ["--to", "hub"], "planned (wi-x), not built"),
    (_decl(format={"id": "brain-graph-lens", "v": 9}), ["--to", "hub"], "this engine writes"),
    (_decl(state="none"), ["--to", "hub"], "state none: --out names the file"),
    (_decl(), ["--to", "hub", "--format", "jsonld"], "writes lens, not --format jsonld"),
    (_decl(fallback=None), ["--to", "hub"], "its declaration is refused"),
])
def test_to_refuses_what_it_cannot_follow_and_writes_nothing(owner, store, capsys, decl, argv, said):
    root, declare = owner
    declare(**({"hub": decl} if decl else {}))
    code, _, err = _export(capsys, "--root", str(root), "--store", str(store), "graph", "export", *argv)
    assert code == 1 and said in err, err
    assert not ga.state_dir("hub").exists()


def test_to_takes_the_stricter_ceiling_of_the_declaration_and_the_command(owner, store, monkeypatch, capsys):
    root, declare = owner
    declare(hub=_decl(class_ceiling="public"))   # a private store: the declaration's ceiling refuses it
    code, _, err = _export(capsys, "--root", str(root), "--store", str(store), "graph", "export", "--to", "hub")
    assert code == 2 and "above the export's ceiling public" in err and not ga.state_dir("hub").exists()
    assert "adapter hub's class_ceiling" in err and "--ceiling private allows" not in err
    from brain.commands import graph   # never above private, whatever a declaration says
    assert graph._stricter("private", "confidential") == "private"
    assert graph._stricter("public", "private") == "public" and graph._stricter("private", None) == "private"


def test_the_written_file_is_whole_or_the_old_one(owner, store, monkeypatch, capsys):
    root, declare = owner
    declare(hub=_decl())
    target = ga.state_dir("hub") / f"{graph._slug('root', 'notes/graph')}.json"
    target.parent.mkdir(parents=True)
    target.write_text("old", encoding="utf-8")
    monkeypatch.setenv("BRAIN_FAULT", "write:disk-full")
    code, _, err = _export(capsys, "--root", str(root), "--store", str(store), "graph", "export", "--to", "hub")
    assert code == 1 and "not written" in err and target.read_text(encoding="utf-8") == "old"


# --- its declaration ------------------------------------------------------------------------------------------------

def test_the_lens_export_is_declared_and_matches_its_code():
    reg, errors = ga.engine()
    assert errors == []
    a = reg["lens"]
    assert a.get("direction") == "export" and a.get("exit") == "machine" and a.get("state") == "none"
    assert a.get("format") == {"id": lensgraph.FORMAT, "v": lensgraph.V}
    assert a.get("class_ceiling") == jsonld.DEFAULT_CEILING
    assert a.get("command").startswith("brain graph export --format lens")
    from brain.commands import graph
    assert {m.FORMAT for m in graph.WRITERS.values()} == {reg[i].get("format")["id"] for i in ("jsonld", "lens")}
