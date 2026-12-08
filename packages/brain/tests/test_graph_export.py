"""wi-brain-graph-export-jsonld: ``brain graph export --format jsonld`` writes a store as one JSON-LD document
(brain.jsonld, docs/graph-export.md). The round trip finds every node, field, prop and edge back (the frozen store of
the last release's fixture included); text is escaped; a store above the class ceiling is refused; --select, --hops
and --store act on two stores of one registry. Run with the real research_graph engine, nothing faked."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from research_graph.cli import main as research_graph
from research_graph.loader import load_store

from brain import classes, cli, jsonld

FROZEN = Path(__file__).parent / "fixtures" / "stores" / "v0.8.1" / "brain"
ODD = "Line one\nline \"two\" & <three> 'four' 100% $HOME é"


def _export(capsys, *argv) -> tuple[int, dict | None, str]:
    """(exit code, the document printed or None, stderr) of ``brain ... graph export ...``."""
    capsys.readouterr()
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, (json.loads(out) if code == 0 and out.strip().startswith("{") else None), err


def _blank(v):
    return None if v in (None, "") else jsonld.plain(v)


def _assert_round_trip(store: Path, g, doc: dict) -> tuple[dict, list]:
    """Every own node (type, fields, props) and every edge of the store's files found back from the document."""
    head, nodes, edges = jsonld.read(json.loads(jsonld.dumps(doc)))
    own = jsonld.own_nodes(g)
    assert set(nodes) == {str(n) for n in own}
    for n in own:
        a, got = g.nodes[n], nodes[str(n)]
        assert got["type"] == a["type"], n
        assert {f: got[f] for f in jsonld.FIELDS} == {f: _blank(a.get(f)) for f in jsonld.FIELDS}, n
        assert got["props"] == jsonld.plain(dict(a.get("props") or {})), n
    want = {(e["from"], e["type"], e["to"]) for e in jsonld.raw_edges(store) if e["from"] in g and e["to"] in g}
    assert set(edges) == want and len(edges) == len(want)
    assert head["brain:nodes"] == len(nodes) and head["brain:edges"] == len(edges)
    return nodes, edges


def _store(tmp_path, nodes: str, edges: str, name: str = "root") -> Path:
    root = tmp_path / name
    store = root / "notes" / "graph"
    assert research_graph(["--store", str(store), "--repo-root", str(root), "init", "--owner", "Ada"]) == 0
    (store / "nodes" / "work.yaml").write_text(nodes, encoding="utf-8")
    (store / "edges" / "work.yaml").write_text(edges, encoding="utf-8")
    return store


# --- the round trip ------------------------------------------------------------------------------------------------

def test_the_last_releases_frozen_store_round_trips_through_the_cli(tmp_path, capsys):
    store = FROZEN / "notes" / "graph"
    out = tmp_path / "frozen.jsonld"
    capsys.readouterr()
    assert cli.main(["--root", str(FROZEN), "graph", "export", "--store", str(store), "--out", str(out)]) == 0
    assert "graph export: " in capsys.readouterr().out
    doc = json.loads(out.read_text(encoding="utf-8"))
    nodes, edges = _assert_round_trip(store, load_store(store), doc)
    assert len(nodes) > 5 and edges
    head = doc["@graph"][0]
    assert (head["brain:format"], head["brain:v"], head["brain:class"]) == ("brain-graph-jsonld", 1, "private")
    assert head["brain:store"] == "notes/graph" and head["brain:engine"]


def test_the_context_is_local_versioned_and_maps_the_known_vocabularies(store, capsys):
    (store / "nodes" / "work.yaml").write_text(
        (store / "nodes" / "work.yaml").read_text(encoding="utf-8")
        + "- {id: ses-1, type: Session, status: closed, title: A session}\n"
          "- {id: act-1, type: Action, status: recorded, title: A PR, props: {aliases: [the-pr, \"PR one\"]}}\n",
        encoding="utf-8")
    (store / "edges.yaml").write_text("- {from: act-1, to: ses-1, type: produced_by}\n", encoding="utf-8")
    code, doc, _ = _export(capsys, "--root", str(store.parents[1]), "graph", "export", "--store", str(store))
    assert code == 0
    ctx = doc["@context"]
    assert ctx["@version"] == 1.1
    assert ctx["brain"] == "urn:brain:" and ctx["node"] == "urn:brain:node:" and ctx["prop"] == "urn:brain:prop:"
    assert not any(isinstance(v, str) and v.startswith(("http://localhost", "file:")) for v in ctx.values())
    assert ctx["title"] == "schema:name" and ctx["aliases"] == {"@id": "skos:altLabel", "@container": "@set"}
    assert ctx["produced_by"] == {"@id": "prov:wasGeneratedBy", "@type": "@id"}
    assert ctx["specified_by"] == {"@id": "brain:specified_by", "@type": "@id"}
    by_id = {o["@id"]: o for o in doc["@graph"][1:]}
    assert by_id["node:act-1"]["@type"] == ["brain:Action", "prov:Activity"]
    assert by_id["node:act-1"]["aliases"] == ["the-pr", "PR one"]
    assert by_id["node:act-1"]["produced_by"] == ["node:ses-1"]
    assert by_id["node:adr-2026-10-30-x"]["@type"] == ["brain:ADR", "prov:Entity"]
    assert by_id["node:spec-x"]["@type"] == ["brain:Spec", "schema:CreativeWork"]
    assert by_id["node:wi-one"]["prop:priority"] == "P0" and by_id["node:wi-one"]["specified_by"] == ["node:spec-x"]
    assert by_id["node:wi-two"]["@type"] == ["brain:WorkItem"] and "props" not in by_id["node:wi-two"]


def test_every_edge_of_a_pair_is_kept_and_edge_props_are_counted_and_said(store, capsys):
    (store / "edges" / "work.yaml").write_text(
        "- {from: wi-one, to: spec-x, type: specified_by}\n"
        "- {from: wi-one, to: ms-x, type: part_of}\n"
        "- {from: wi-one, to: ms-x, type: depends_on, props: {why: the milestone first}}\n"
        "- {from: wi-one, to: ms-x, type: part_of}\n", encoding="utf-8")
    code, doc, err = _export(capsys, "--root", str(store.parents[1]), "--store", str(store), "graph", "export")   # the parent's --store too
    assert code == 0
    assert "1 edge(s) carry props a brain-graph-jsonld v 1 document leaves out" in err
    nodes, edges = _assert_round_trip(store, load_store(store), doc)
    assert ("wi-one", "part_of", "ms-x") in edges and ("wi-one", "depends_on", "ms-x") in edges
    head = doc["@graph"][0]
    assert head["brain:edge_props_left_out"] == 1 and head["brain:edges"] == 3


def test_text_is_escaped_and_an_odd_id_or_key_survives(store):
    (store / "nodes" / "work.yaml").write_text(
        f"- {{id: \"wi-odd id#1\", type: WorkItem, status: todo, title: {json.dumps(ODD)},\n"
        f"   props: {{note: {json.dumps(ODD)}, \"a key: with/odd%\": [1, two], when: 2026-12-08, empty: null,\n"
        f"           nested: {{k: [a, {{b: c}}]}}, aliases: [\"wi odd\"], n: 3, flag: true}}}}\n"
        f"- {{id: wi-two, type: WorkItem, status: done, title: \"&amp; <b>\", level: 2}}\n", encoding="utf-8")
    (store / "edges" / "work.yaml").write_text("- {from: \"wi-odd id#1\", to: wi-two, type: depends_on}\n",
                                               encoding="utf-8")
    g = load_store(store)
    doc, _ = jsonld.document(g, store)
    text = jsonld.dumps(doc)
    assert "Line one\\nline \\\"two\\\" & <three> 'four' 100% $HOME é" in text   # JSON's escapes, UTF-8 kept
    assert "\"node:wi-odd%20id%231\"" in text and "\"prop:a%20key%3A%20with%2Fodd%25\"" in text
    nodes, edges = _assert_round_trip(store, g, doc)
    odd = nodes["wi-odd id#1"]
    assert odd["title"] == ODD and odd["props"]["note"] == ODD and odd["props"]["when"] == "2026-12-08"
    assert odd["props"]["a key: with/odd%"] == [1, "two"] and odd["props"]["empty"] is None
    assert odd["props"]["nested"] == {"k": ["a", {"b": "c"}]} and odd["props"]["aliases"] == ["wi odd"]
    assert nodes["wi-two"]["level"] == 2 and nodes["wi-two"]["title"] == "&amp; <b>"
    assert edges == [("wi-odd id#1", "depends_on", "wi-two")]
    by_id = {o["@id"]: o for o in doc["@graph"][1:]}
    assert by_id["node:wi-odd%20id%231"]["prop:nested"] == {"@value": {"k": ["a", {"b": "c"}]}, "@type": "@json"}
    assert by_id["node:wi-odd%20id%231"]["prop:n"] == 3 and by_id["node:wi-odd%20id%231"]["prop:flag"] is True


def test_an_edge_type_that_names_a_field_is_written_apart_from_it():
    assert jsonld.edge_key("depends_on") == "depends_on"
    assert jsonld.edge_key("status") == "brain:edge:status" and jsonld.edge_key("my-edge") == "brain:edge:my-edge"
    assert jsonld.context({"status", "depends_on"}).get("status") == "brain:status"   # the field's, untouched
    doc = {"@context": {}, "@graph": [{"@id": "_:export", "@type": jsonld.HEADER, "brain:format": jsonld.FORMAT,
                                       "brain:v": 1},
                                      {"@id": "node:a", "@type": ["brain:X"], "status": "todo",
                                       "brain:edge:status": [{"@id": "node:b"}]}]}
    _, nodes, edges = jsonld.read(doc)
    assert nodes["a"]["status"] == "todo" and edges == [("a", "status", "b")]


def test_a_reader_refuses_another_format_or_a_newer_v():
    head = {"@id": "_:export", "@type": jsonld.HEADER, "brain:format": jsonld.FORMAT, "brain:v": jsonld.V + 1}
    with pytest.raises(jsonld.ExportError, match="this engine reads v 1"):
        jsonld.read({"@graph": [head]})
    with pytest.raises(jsonld.ExportError, match="not its header"):
        jsonld.read({"@graph": [{**head, "brain:format": "other"}]})
    with pytest.raises(jsonld.ExportError, match="no @graph"):
        jsonld.read({"@context": {}})


# --- the class ceiling ---------------------------------------------------------------------------------------------

def _classed(tmp_path, monkeypatch, cls: str) -> Path:
    """A brain whose config.json classes its graph store ``cls`` (the rest private)."""
    store = _store(tmp_path, "- {id: wi-a, type: WorkItem, status: todo, title: A}\n", "")
    root = store.parents[1]
    stores = {"repo": {"class": "private", "paths": ["**"]}}
    if cls != "private":
        stores = {"graph": {"class": cls, "paths": ["notes/graph/**"]}, **stores}
    (root / "config.json").write_text(json.dumps({"v": 1, "identity": {"owner": "Ada", "kind": "person"},
                                                  "classes": {"stores": stores}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(root / "config.json"))
    return store


@pytest.mark.parametrize("cls", ["confidential", "sealed", "secret", "resident", "tenant:acme"])
def test_a_store_above_the_ceiling_is_refused_and_nothing_written(tmp_path, monkeypatch, capsys, cls):
    store = _classed(tmp_path, monkeypatch, cls)
    out = tmp_path / "out.jsonld"
    for ceiling in ("private", "public"):
        code, doc, err = _export(capsys, "--root", str(store.parents[1]), "graph", "export", "--store", str(store),
                                 "--out", str(out), "--ceiling", ceiling)
        assert code == 2 and doc is None and not out.exists()
        assert f"refused: notes/graph: the store is {cls} (its file notes/graph/" in err
        assert f"above the export's ceiling {ceiling}: never exported" in err


def test_the_ceiling_is_private_by_default_and_public_on_demand(tmp_path, monkeypatch, capsys):
    store = _classed(tmp_path, monkeypatch, "private")
    root = str(store.parents[1])
    assert _export(capsys, "--root", root, "graph", "export", "--store", str(store))[0] == 0
    code, _, err = _export(capsys, "--root", root, "graph", "export", "--store", str(store), "--ceiling", "public")
    assert code == 2 and "the store is private" in err and "--ceiling private allows a private store" in err
    pub = _classed(tmp_path / "pub", monkeypatch, "public")
    code, doc, _ = _export(capsys, "--root", str(pub.parents[1]), "graph", "export", "--store", str(pub),
                           "--ceiling", "public")
    assert code == 0 and doc["@graph"][0]["brain:class"] == "public"
    with pytest.raises(SystemExit):   # never above private, whatever is asked
        cli.main(["graph", "export", "--ceiling", "confidential"])


def test_a_file_no_store_classes_counts_private_and_a_floor_raises_the_class(tmp_path, monkeypatch, capsys):
    store = _classed(tmp_path, monkeypatch, "public")
    cfg = classes.config.load(store.parents[1])
    (store / "edges" / "extra.yaml").write_text("", encoding="utf-8")
    assert jsonld.store_class(cfg, store, "")[0] == "public"
    data = json.loads(cfg.file.read_text(encoding="utf-8"))
    data["classes"]["stores"]["graph"]["paths"] = ["notes/graph/nodes/**"]
    data["classes"]["stores"].pop("repo")
    cfg.file.write_text(json.dumps(data), encoding="utf-8")
    cls, why = jsonld.store_class(classes.config.load(store.parents[1]), store, "")
    assert cls == "private" and "is in no declared store: private by default" in why
    monkeypatch.setattr(classes, "floor", lambda cfg, project: ("confidential", "scope-acme"))
    cls, why = jsonld.store_class(cfg, store, "acme")
    assert cls == "confidential" and "under the floor confidential that scope scope-acme sets" in why

    def broken(cfg, project):
        raise ValueError("scopes.yaml unreadable")
    monkeypatch.setattr(classes, "floor", broken)
    with pytest.raises(jsonld.Refused, match="cannot be read"):   # fails closed
        jsonld.store_class(cfg, store, "acme")


# --- two stores: --store, --select, --hops -------------------------------------------------------------------------

def _two(tmp_path, monkeypatch) -> tuple[Path, Path]:
    """home (wi-a depends on parent's wi-s) and parent (its milestone groups its wi-s, home's wi-a and ms-home)."""
    hstore = _store(tmp_path, "- {id: wi-a, type: WorkItem, status: todo, title: Home step}\n"
                              "- {id: ms-home, type: Milestone, status: pending, title: Home milestone}\n",
                    "- {from: wi-a, to: wi-s, type: depends_on}\n- {from: wi-a, to: ms-home, type: part_of}\n", "home")
    sstore = _store(tmp_path, "- {id: wi-s, type: WorkItem, status: todo, title: Parent step,"
                              " props: {aliases: [parent-step]}}\n"
                              "- {id: ms-parent, type: Milestone, status: pending, title: Parent milestone}\n",
                    "- {from: wi-s, to: ms-parent, type: part_of}\n- {from: wi-a, to: ms-parent, type: part_of}\n"
                    "- {from: ms-home, to: ms-parent, type: part_of}\n", "parent")
    reg = tmp_path / "brain" / "projects.yaml"
    reg.parent.mkdir(exist_ok=True)
    reg.write_text(f"home:\n  root: {hstore.parents[1].as_posix()}\nparent:\n  root: {sstore.parents[1].as_posix()}\n",
                   encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    return hstore, sstore


def _ids(doc: dict) -> tuple[list[str], list[str]]:
    """(the document's nodes, the objects without a type: another store's sources)."""
    objs = doc["@graph"][1:]
    return [jsonld.id_of(o["@id"]) for o in objs if "@type" in o], [jsonld.id_of(o["@id"]) for o in objs
                                                                    if "@type" not in o]


def test_store_and_select_on_two_stores(tmp_path, monkeypatch, capsys):
    hstore, sstore = _two(tmp_path, monkeypatch)
    code, doc, _ = _export(capsys, "--project", "home", "graph", "export")
    assert code == 0 and _ids(doc) == (["ms-home", "wi-a"], [])
    assert doc["@graph"][0]["brain:project"] == "home"
    _, _, edges = jsonld.read(doc)
    assert ("wi-a", "depends_on", "wi-s") in edges   # another store's node: a reference, not a node
    code, doc, _ = _export(capsys, "graph", "export", "--store", str(sstore), "--project", "parent")
    assert code == 0 and _ids(doc) == (["ms-parent", "wi-s"], ["ms-home", "wi-a"])
    assert len(jsonld.read(doc)[2]) == 3
    code, doc, _ = _export(capsys, "graph", "export", "--store", str(sstore), "--project", "parent",
                           "--select", "ms-parent")
    assert _ids(doc) == (["ms-parent"], ["ms-home", "wi-a"])   # an edge travels with its source
    assert doc["@graph"][0]["brain:select"] == {"@value": ["ms-parent"], "@type": "@json"}
    code, doc, _ = _export(capsys, "graph", "export", "--store", str(sstore), "--project", "parent",
                           "--select", "ms-parent", "--hops", "1")
    assert _ids(doc) == (["ms-parent", "wi-s"], ["ms-home", "wi-a"]) and doc["@graph"][0]["brain:hops"] == 1
    code, doc, err = _export(capsys, "graph", "export", "--store", str(sstore), "--project", "parent",
                             "--select", "parent-step")
    assert _ids(doc)[0] == ["wi-s"] and "'parent-step' is an alias of 'wi-s'" in err
    code, doc, _ = _export(capsys, "--project", "home", "graph", "export", "--select", "type:WorkItem,ms-home")
    assert _ids(doc)[0] == ["ms-home", "wi-a"]
    code, doc, _ = _export(capsys, "--project", "home", "graph", "export", "--select", "type:Milestone",
                           "--select", "wi-a")
    assert _ids(doc)[0] == ["ms-home", "wi-a"]
    for bad, said in (("nope", "--select nope: no node of the store has this id or alias"),
                      ("type:Spec", "the store holds no node of type 'Spec'")):
        code, doc, err = _export(capsys, "--project", "home", "graph", "export", "--select", bad)
        assert code == 1 and doc is None and said in err


def test_out_is_written_whole_or_not_at_all(store, tmp_path, monkeypatch, capsys):
    out = tmp_path / "out.jsonld"
    out.write_text("old", encoding="utf-8")
    monkeypatch.setenv("BRAIN_FAULT", "write:disk-full")
    code, _, err = _export(capsys, "--root", str(store.parents[1]), "--store", str(store), "graph", "export", "--out", str(out))
    assert code == 1 and "not written" in err and out.read_text(encoding="utf-8") == "old"
    monkeypatch.delenv("BRAIN_FAULT")
    code, _, _ = _export(capsys, "--root", str(store.parents[1]), "--store", str(store), "graph", "export", "--out", str(out))
    assert code == 0 and jsonld.read(json.loads(out.read_text(encoding="utf-8")))[1]["wi-one"]["status"] == "todo"


def test_a_folder_without_a_store_or_a_store_that_does_not_load_exits_1(store, tmp_path, capsys):
    code, _, err = _export(capsys, "--root", str(store.parents[1]), "graph", "export", "--store", str(tmp_path / "none"))
    assert code == 1 and "no graph store here" in err
    (store / "edges" / "work.yaml").write_text("- {from: wi-one, to: wi-gone, type: depends_on}\n", encoding="utf-8")
    code, _, err = _export(capsys, "--root", str(store.parents[1]), "graph", "export", "--store", str(store))
    assert code == 1 and "does not load" in err and "wi-gone" in err
    assert _export(capsys, "--root", str(store.parents[1]), "graph", "export", "--store", str(store), "--hops", "-1")[0] == 1


# --- the review's cases --------------------------------------------------------------------------------------------

def test_the_ids_of_another_stores_nodes_leave_only_under_its_class_too(tmp_path, monkeypatch, capsys):
    hstore, sstore = _two(tmp_path, monkeypatch)
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"v": 1, "identity": {"owner": "Ada", "kind": "person"}, "classes": {"stores": {
        "repo": {"class": "private", "paths": ["**"]}}}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    assert _export(capsys, "--project", "home", "graph", "export")[0] == 0
    monkeypatch.setattr(classes, "floor", lambda c, project: ("confidential", "s") if project == "parent" else ("", ""))
    code, doc, err = _export(capsys, "--project", "home", "graph", "export")
    assert code == 2 and doc is None and "its edges name nodes of parent" in err


def test_an_unlisted_store_outside_the_root_is_refused(tmp_path, store, capsys):
    other = _store(tmp_path, "- {id: wi-x, type: WorkItem, status: todo, title: X}\n", "", "elsewhere")
    code, _, err = _export(capsys, "--root", str(store.parents[1]), "graph", "export", "--store", str(other))
    assert code == 2 and "no registered project lists this store" in err


def test_hops_without_select_and_props_on_a_duplicate_edge(store, capsys):
    assert _export(capsys, "--root", str(store.parents[1]), "graph", "export", "--store", str(store),
                   "--hops", "1")[0] == 1
    (store / "edges" / "work.yaml").write_text(
        "- {from: wi-one, to: ms-x, type: part_of}\n- {from: wi-one, to: ms-x, type: part_of, props: {why: w}}\n",
        encoding="utf-8")
    doc, left_out = jsonld.document(load_store(store), store)
    assert left_out == 1 and doc["@graph"][0]["brain:edges"] == 1


def test_a_reader_takes_a_single_type_as_text():
    doc = {"@graph": [{"@id": "_:export", "@type": jsonld.HEADER, "brain:format": jsonld.FORMAT, "brain:v": 1},
                      {"@id": "node:a", "@type": "brain:WorkItem", "status": "todo"}]}
    assert jsonld.read(doc)[1]["a"]["type"] == "WorkItem"
