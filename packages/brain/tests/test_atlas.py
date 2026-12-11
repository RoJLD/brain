"""wi-brain-graph-atlas-registry: ``brain graphs --atlas`` says what each graph is (typology, role, specialities,
backend, freshness with its reason, writer and readers), the measured shape of each edge type and the relations
between graphs, as additive keys over ``brain graphs --json`` v 1 (brain.atlas; docs/graphs.md, « The atlas »)."""

import json
import re
from pathlib import Path

import pytest

from brain import atlas, cli

from conftest import run_git

SCHEMA = ("node_types: [ADR, WorkItem, Milestone, Spec, Lesson, Gadget]\n"
          "edge_types: [decided_by, part_of, depends_on, specified_by, learned_from, wires]\n"
          "statuses: [active, todo, done, pending, open]\n")
LAB_NODES = {
    "work.yaml": "- {id: wi-a, type: WorkItem, status: todo, title: A}\n"
                 "- {id: wi-b, type: WorkItem, status: done, title: B}\n"
                 "- {id: wi-c, type: WorkItem, status: todo, title: C}\n"
                 "- {id: ms-a, type: Milestone, status: pending, title: M}\n",
    "_generated_decisions.yaml": "- {id: adr-2026-01-01-x, type: ADR, status: active, title: X}\n",
    "local.yaml": "- {id: gadget-1, type: Gadget, status: active, title: G}\n",
}
LAB_EDGES = {"work.yaml": "- {from: wi-a, to: ms-a, type: part_of}\n"
                          "- {from: wi-b, to: ms-a, type: part_of}\n"
                          "- {from: wi-a, to: adr-2026-01-01-x, type: decided_by}\n"
                          "- {from: wi-c, to: wi-b, type: depends_on}\n"
                          "- {from: wi-b, to: wi-a, type: depends_on}\n"
                          "- {from: gadget-1, to: wi-a, type: wires}\n"
                          "- {from: wi-a, to: les-1, type: learned_from}\n"
                          "- {from: wi-c, to: nowhere-1, type: learned_from}\n"}
OTHER_NODES = {"lessons.yaml": "- {id: les-1, type: Lesson, status: open, title: L}\n"
                               "- {id: les-2, type: Lesson, status: open, title: L2}\n"}
# the hub's id grammar (atlas_version 1): <kind>:<namespace>/<local>, no whitespace
HUB_ID = re.compile(r"^graph:[^\s/]+/\S+$")
GRAPH_ENTRY = {"id", "name", "family", "backend", "browsable", "viewer_url", "freshness", "criticality", "role",
               "source"}


def _store(root: Path, nodes: dict, edges: dict | None = None) -> Path:
    s = root / "notes" / "graph"
    (s / "nodes").mkdir(parents=True)
    (s / "edges").mkdir()
    (s / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (s / "edges.yaml").write_text("", encoding="utf-8")
    for name, text in nodes.items():
        (s / "nodes" / name).write_text(text, encoding="utf-8")
    for name, text in (edges or {}).items():
        (s / "edges" / name).write_text(text, encoding="utf-8")
    return s


def _commit(root: Path) -> str:
    run_git(root, "init", "-q", "-b", "main")
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", "store")
    return run_git(root, "rev-parse", "--short", "HEAD").strip()


@pytest.fixture
def two(tmp_path, monkeypatch):
    """Two projects each with its own store in its own repo (the first's edges name the second's nodes), a project
    whose root is not on this machine, and a project the brain only reads."""
    lab, other = tmp_path / "lab", tmp_path / "other"
    _store(lab, LAB_NODES, LAB_EDGES)
    _store(other, OTHER_NODES)
    _commit(lab)
    _commit(other)
    reg = tmp_path / "reg" / "projects.yaml"
    reg.parent.mkdir()
    reg.write_text(f"lab: {{root: {lab.as_posix()}, title: The lab}}\n"
                   f"other: {{root: {other.as_posix()}}}\n"
                   f"gone: {{root: {(tmp_path / 'gone').as_posix()}}}\n"
                   "upstream: {title: a project the brain reads, access: read}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    return lab, other


def _json(capsys, argv) -> dict:
    capsys.readouterr()
    assert cli.main(argv) == 0
    return json.loads(capsys.readouterr().out)


def _graphs(doc: dict) -> dict:
    return {g["id"]: g for p in doc["projects"] for g in p["graphs"]}


def _keys(node) -> set[str]:
    if isinstance(node, dict):
        return set(node) | {k for v in node.values() for k in _keys(v)}
    if isinstance(node, list):
        return {k for v in node for k in _keys(v)}
    return set()


# --- the shape of an edge type ------------------------------------------------------------------------------------

def test_a_chain_a_forest_a_dag_and_a_cycle_are_told_apart():
    t = {"a": "X", "b": "X", "c": "X", "d": "X"}
    assert atlas.shape([("a", "b"), ("b", "c")], t)["shape"] == "chain"
    forest = atlas.shape([("b", "a"), ("c", "a"), ("d", "b")], t)
    assert (forest["shape"], forest["depth"]) == ("forest", 2)
    dag = atlas.shape([("a", "b"), ("a", "c"), ("b", "d"), ("c", "d")], t)
    assert (dag["shape"], dag["depth"], dag["acyclic"]) == ("dag", 2, True)
    cycle = atlas.shape([("a", "b"), ("b", "c"), ("c", "a")], t)
    assert (cycle["shape"], cycle["depth"], cycle["acyclic"]) == ("general", None, False)
    assert atlas.shape([("a", "a")], t)["shape"] == "general"


def test_bipartite_means_no_type_is_both_a_source_and_a_target():
    types = {"w1": "WorkItem", "w2": "WorkItem", "d": "Doc"}
    assert atlas.shape([("w1", "d"), ("w2", "d")], types)["bipartite"] is True
    assert atlas.shape([("w1", "w2"), ("w2", "d")], types)["bipartite"] is False
    # an end no store holds has the type '?': still a type of its own
    out = atlas.shape([("w1", "ghost")], types)
    assert out["bipartite"] is True and out["to"] == {"?": 1}


def test_a_pair_given_twice_is_one_parent_and_still_counted():
    out = atlas.shape([("a", "b"), ("a", "b")], {"a": "X", "b": "X"})
    assert (out["count"], out["shape"]) == (2, "chain")


def test_a_store_s_components_isolated_nodes_and_dangling_edges():
    types = {"a": "X", "b": "X", "c": "X", "d": "X"}
    t = atlas.topology(types, [("e", "a", "b"), ("e", "c", "elsewhere")], known=types)
    assert (t["components"], t["largest_component"], t["isolated"], t["dangling"]) == (3, 2, 1, 1)
    assert list(t["edge_types"]) == ["e"]


def test_an_end_another_store_holds_has_its_type_and_only_a_dangling_end_is_unknown():
    own = {"a": "X"}
    t = atlas.topology(own, [("e", "a", "theirs"), ("e", "a", "nowhere")], known={**own, "theirs": "Y"})
    assert t["edge_types"]["e"]["to"] == {"?": 1, "Y": 1} and t["dangling"] == 1


# --- the command ----------------------------------------------------------------------------------------------

def test_the_atlas_is_the_v1_document_plus_additive_keys(two, capsys):
    plain = _json(capsys, ["graphs", "--all", "--json"])
    doc = _json(capsys, ["graphs", "--all", "--atlas", "--json"])
    assert doc["atlas"] == atlas.ATLAS == 1 and doc["v"] == 1
    for p in doc["projects"]:
        p.pop("graphs")
    doc.pop("atlas")
    doc.pop("relations")
    assert doc == plain   # nothing of v 1 changed, nothing private left in it
    assert not {k for k in _keys(doc) if k.startswith("_")}


def test_each_entry_carries_the_graph_entry_fields_and_a_hub_id(two, capsys):
    doc = _json(capsys, ["graphs", "--all", "--atlas", "--json"])
    entries = [g for p in doc["projects"] for g in p["graphs"]]
    assert entries and len({g["id"] for g in entries}) == len(entries)
    for g in entries:
        assert GRAPH_ENTRY <= set(g) and HUB_ID.match(g["id"]), g["id"]
        assert g["freshness"]["state"] in atlas.STATES and g["freshness"]["reason"]
        for la in g["layers"]:
            assert la["id"].startswith(g["id"] + "#") and HUB_ID.match(la["id"])
    assert not {k for k in _keys(entries) if k.startswith("_")}


def test_a_store_entry_says_what_it_is_from_its_layers(two, capsys):
    lab, _ = two
    doc = _json(capsys, ["--project", "lab", "graphs", "--atlas", "--json"])
    g = _graphs(doc)["graph:lab/notes/graph"]
    assert (g["kind"], g["typology"], g["role"], g["backend"], g["tool"]) == (
        "store", "property-multigraph", "source", "yaml", "research_graph")
    assert g["speciality"] == ["development", "decisions"]   # the vocabulary's order
    assert (g["family"], g["criticality"], g["browsable"], g["viewer_url"]) == (None, None, False, None)
    assert g["regenerate"] == "brain sync" and "brain graphs" in g["readers"] and "brain next" in g["readers"]
    layers = {la["name"]: la for la in g["layers"]}
    assert (layers["work"]["role"], layers["work"]["speciality"]) == ("source", "development")
    assert (layers["decisions"]["role"], layers["decisions"]["speciality"]) == ("generated", "decisions")
    assert layers[None]["id"] == "graph:lab/notes/graph#(no-layer)"   # the Gadget no layer holds
    assert layers[None]["speciality"] is None
    head = run_git(lab, "rev-parse", "--short", "HEAD").strip()
    assert g["freshness"]["state"] == "current" and g["freshness"]["commit"] == head
    assert "source of truth" in g["freshness"]["reason"]


def test_the_measured_shapes_of_the_store_s_edge_types(two, capsys):
    doc = _json(capsys, ["--project", "lab", "graphs", "--atlas", "--json"])
    t = _graphs(doc)["graph:lab/notes/graph"]["topology"]
    e = t["edge_types"]
    assert (e["part_of"]["shape"], e["part_of"]["bipartite"], e["part_of"]["depth"]) == ("forest", True, 1)
    assert (e["depends_on"]["shape"], e["depends_on"]["depth"], e["depends_on"]["bipartite"]) == ("chain", 2, False)
    assert e["decided_by"]["from"] == {"WorkItem": 1} and e["decided_by"]["to"] == {"ADR": 1}
    assert list(e)[0] == "learned_from" or e[list(e)[0]]["count"] >= e[list(e)[-1]]["count"]
    # with --project, the other store's les-1 is no node the atlas read: dangling, like nowhere-1
    assert t["dangling"] == 2 and t["isolated"] == 0
    assert e["learned_from"]["to"] == {"?": 2}


def test_an_end_held_by_another_store_of_the_atlas_has_its_type(two, capsys):
    doc = _json(capsys, ["graphs", "--all", "--atlas", "--json"])
    t = _graphs(doc)["graph:lab/notes/graph"]["topology"]
    # les-1 is the other store's Lesson: typed; nowhere-1 no store holds: '?', the one dangling edge
    assert t["edge_types"]["learned_from"]["to"] == {"?": 1, "Lesson": 1} and t["dangling"] == 1


def test_uncommitted_changes_and_a_root_not_on_this_machine_are_said(two, capsys):
    lab, _ = two
    (lab / "notes" / "graph" / "nodes" / "work.yaml").write_text(LAB_NODES["work.yaml"] + "\n", encoding="utf-8")
    doc = _json(capsys, ["graphs", "--all", "--atlas", "--json"])
    by = _graphs(doc)
    assert "uncommitted changes" in by["graph:lab/notes/graph"]["freshness"]["reason"]
    gone = [g for g in by.values() if g["project"] == "gone"]
    assert gone and all(g["freshness"]["state"] == "missing" for g in gone)
    assert "not on this machine" in gone[0]["freshness"]["reason"]


def test_a_store_outside_git_is_unknown(tmp_path, monkeypatch, capsys):
    loose = tmp_path / "loose"
    _store(loose, OTHER_NODES)
    reg = tmp_path / "projects.yaml"
    reg.write_text(f"loose: {{root: {loose.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    doc = _json(capsys, ["--project", "loose", "graphs", "--atlas", "--json"])
    f = _graphs(doc)["graph:loose/notes/graph"]["freshness"]
    assert (f["state"], f["reason"]) == ("unknown", "not in a git checkout")


def test_edges_to_another_store_s_nodes_join_the_two(two, capsys):
    doc = _json(capsys, ["graphs", "--all", "--atlas", "--json"])
    joins = [r for r in doc["relations"] if r["via"] == "cross-store edges"]
    assert joins == [{"type": "joins", "from": "graph:lab/notes/graph", "to": "graph:other/notes/graph",
                      "via": "cross-store edges", "count": 1}]
    assert _graphs(doc)["graph:lab/notes/graph"]["topology"]["dangling"] == 1   # nowhere-1 alone


def test_an_overlay_is_an_import_joined_to_its_store_and_its_id_holds_no_machine_folder(two, tmp_path, capsys,
                                                                                        monkeypatch):
    lab, other = two
    reg = tmp_path / "reg" / "projects.yaml"
    reg.write_text(f"lab: {{root: {lab.as_posix()}, overlays: [{(other / 'notes' / 'graph').as_posix()}]}}\n",
                   encoding="utf-8")
    doc = _json(capsys, ["--project", "lab", "graphs", "--atlas", "--json"])
    overlay = next(g for g in _graphs(doc).values() if g["kind"] == "overlay")
    assert overlay["id"] == "graph:lab/overlay/1" and str(tmp_path) not in overlay["id"]
    assert (overlay["role"], overlay["writer"], overlay["regenerate"]) == (
        "import", ["its own repo (read only here)"], None)
    assert {la["role"] for la in overlay["layers"]} == {"import"}
    assert {"type": "joins", "from": "graph:lab/notes/graph", "to": overlay["id"],
            "via": "overlays: read with the store", "count": None} in doc["relations"]


def test_two_overlays_at_the_usual_place_get_two_ids_and_their_cross_store_edges_join_them(tmp_path, capsys,
                                                                                         monkeypatch):
    lab, a, b = tmp_path / "lab", tmp_path / "repoA", tmp_path / "repoB"
    _store(lab, OTHER_NODES)
    _store(a, {"work.yaml": "- {id: wi-x, type: WorkItem, status: todo, title: X}\n"},
           {"work.yaml": "- {from: wi-x, to: wi-y, type: depends_on}\n"})
    _store(b, {"work.yaml": "- {id: wi-y, type: WorkItem, status: todo, title: Y}\n"})
    reg = tmp_path / "projects.yaml"
    reg.write_text(f"lab: {{root: {lab.as_posix()}, overlays: [{(a / 'notes' / 'graph').as_posix()}, "
                   f"{(b / 'notes' / 'graph').as_posix()}]}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    doc = _json(capsys, ["--project", "lab", "graphs", "--atlas", "--json"])
    entries = [g for p in doc["projects"] for g in p["graphs"]]
    ids = [g["id"] for g in entries]
    assert ids == ["graph:lab/notes/graph", "graph:lab/overlay/1", "graph:lab/overlay/2"]
    layer_ids = [la["id"] for g in entries for la in g["layers"]]
    assert len(set(layer_ids)) == len(layer_ids)
    assert [g["source"] for g in entries[1:]] == [(a / "notes" / "graph").as_posix(), (b / "notes" / "graph").as_posix()]
    joins = [(r["from"], r["to"], r["via"]) for r in doc["relations"]]
    assert joins == [("graph:lab/notes/graph", "graph:lab/overlay/1", "overlays: read with the store"),
                     ("graph:lab/notes/graph", "graph:lab/overlay/2", "overlays: read with the store"),
                     ("graph:lab/overlay/1", "graph:lab/overlay/2", "cross-store edges")]


@pytest.mark.parametrize("path", ["/srv/someone/graph", "D:/people/someone/graph", "D:\\people\\someone\\graph",
                                  "/x"])
def test_a_store_outside_the_root_has_a_local_of_no_path_part(path):
    """A store two folders under an account's folder (or at the filesystem's root) keeps none of its path."""
    rows = [{"path": "notes/graph", "read_only": False}, {"path": path, "read_only": True},
            {"path": path, "read_only": False}, {"path": "/srv/b/notes/graph", "read_only": True}]
    assert atlas.store_locals(rows) == ["notes/graph", "overlay/1", "outside/1", "overlay/2"]


def test_the_text_says_each_graph_its_shapes_and_the_relations(two, capsys):
    capsys.readouterr()
    assert cli.main(["graphs", "--all", "--atlas"]) == 0
    out = capsys.readouterr().out
    assert "graph:lab/notes/graph  store, property-multigraph, source, development+decisions, yaml; current:" in out
    assert "-depends_on-> 2: chain, depth 2" in out and "-part_of-> 2: forest, bipartite, depth 1" in out
    assert "graph:lab/notes/graph joins graph:other/notes/graph (cross-store edges, 1)" in out
    assert "upstream (read only)" in out


# --- code indexes, documentation graphs and the relations they make -------------------------------------------

def test_a_code_index_row_becomes_an_analysis_entry():
    row = {"repo": "lab", "backend": "gitnexus", "kind": "federated", "state": "STALE", "why": "3 commits behind\n",
           "query": ["brain code-map"], "impact": [], "read_by": ["brain code-map", "brain health code-index"]}
    g = atlas.code_graph("lab", row)
    assert g["id"] == "graph:lab/code-index/lab/gitnexus"
    assert (g["typology"], g["role"], g["backend"], g["tool"]) == ("code-property-graph", "analysis", "kuzu",
                                                                   "gitnexus")
    assert g["freshness"]["state"] == "stale" and g["freshness"]["reason"] == "3 commits behind"
    unknown = atlas.code_graph("lab", {**row, "backend": "newtool", "state": "WEIRD"})
    assert (unknown["backend"], unknown["freshness"]["state"]) == ("newtool", "unknown")


def test_a_code_layer_joins_the_code_index_code_map_reads():
    store = atlas._entry("lab", "notes/graph", "store", layers=[{"id": "graph:lab/notes/graph#code", "name": "code"}])
    mapped = atlas._entry("lab", "code-index/lab/gitnexus", "code-index", readers=["brain code-map"])
    other = atlas._entry("lab", "code-index/lab/cbm", "code-index", readers=["brain impact --diff"])
    rel = atlas.relations([{"graphs": [store, mapped, other]}])
    assert rel == [{"type": "joins", "from": "graph:lab/notes/graph#code", "to": mapped["id"],
                    "via": "brain code-map", "count": None}]


def _doc_row(**kw) -> dict:
    row = {"name": "lab", "path": "docgraph/lab.json", "kind": "federated", "read_only": False, "ok": True,
           "error": "", "ref": None, "nodes": 2, "edges": 1, "read_by": ["brain docgraph join"]}
    row.update(kw)
    return row


def test_a_documentation_graph_against_the_head_it_describes(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.txt").write_text("a", encoding="utf-8")
    _commit(repo)
    first = run_git(repo, "rev-parse", "HEAD").strip()
    gen = {"at": "2026-01-02T03:04:05Z", "by": "a test"}
    current = atlas.docgraph_graph("lab", _doc_row(ref=first, _generated=dict(gen)), repo)
    assert current["freshness"]["state"] == "current" and current["writer"] == ["a test"]
    assert current["freshness"]["day"] == "2026-01-02"
    (repo / "a.txt").write_text("b", encoding="utf-8")
    run_git(repo, "commit", "-qam", "next")
    stale = atlas.docgraph_graph("lab", _doc_row(ref=first), repo)["freshness"]
    assert stale["state"] == "stale" and "1 commit(s) behind" in stale["reason"]
    for ref in ("0" * 40, "--all"):   # a commit this checkout lacks; an option never reaches git
        assert atlas.docgraph_graph("lab", _doc_row(ref=ref), repo)["freshness"]["state"] == "unknown"
    assert "names no commit" in atlas.docgraph_graph("lab", _doc_row(), repo)["freshness"]["reason"]
    short = atlas.docgraph_graph("lab", _doc_row(ref=run_git(repo, "rev-parse", "--short", "HEAD").strip()), repo)
    assert short["freshness"]["state"] == "current"


def test_a_documentation_graph_ahead_of_the_head_or_off_its_history_is_unknown(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.txt").write_text("a", encoding="utf-8")
    _commit(repo)
    first = run_git(repo, "rev-parse", "HEAD").strip()
    (repo / "a.txt").write_text("b", encoding="utf-8")
    run_git(repo, "commit", "-qam", "second")
    second = run_git(repo, "rev-parse", "HEAD").strip()
    run_git(repo, "checkout", "-q", "-b", "side", first)
    (repo / "a.txt").write_text("c", encoding="utf-8")
    run_git(repo, "commit", "-qam", "side")
    run_git(repo, "checkout", "-q", first)   # the checkout sits on the older commit
    ahead = atlas.docgraph_graph("lab", _doc_row(ref=second), repo)["freshness"]
    assert ahead["state"] == "unknown" and "not in the head's history" in ahead["reason"]
    run_git(repo, "checkout", "-q", "side")   # the document describes another branch's commit
    off = atlas.docgraph_graph("lab", _doc_row(ref=second), repo)["freshness"]
    assert off["state"] == "unknown" and "behind" not in off["reason"]


def test_a_pinned_documentation_graph_is_an_import_as_pinned():
    g = atlas.docgraph_graph("upstream", _doc_row(read_only=True, ref="abcdef1234567"), None)
    assert (g["role"], g["writer"], g["typology"]) == ("import", ["brain docgraph pin"], "link-graph")
    assert g["freshness"]["state"] == "unknown" and "pinned at abcdef123456" in g["freshness"]["reason"]
    bad = atlas.docgraph_graph("upstream", _doc_row(ok=False, error="not\nvalid"), None)
    assert bad["freshness"]["reason"] == "not read: not valid"


def test_the_built_keys_are_the_declared_ones(two, capsys):
    """The contract graphs-atlas (contracts.lock.json) digests atlas.KEYS: a key the build writes and KEYS does not
    say would change the contract without the lock showing it."""
    doc = _json(capsys, ["graphs", "--all", "--atlas", "--json"])
    k = atlas.KEYS
    assert set(k["document"]) <= set(doc) and all(set(k["project"]) <= set(p) for p in doc["projects"])
    entries = [g for p in doc["projects"] for g in p["graphs"]]
    assert {g["kind"] for g in entries} <= set(k["kinds"])
    for g in entries:
        _declared_entry(g, k)
    assert doc["relations"] and all(set(r) == set(k["relation"]) and r["type"] in k["relations"]
                                    for r in doc["relations"])


def _declared_entry(g: dict, k: dict) -> None:
    assert set(g) == set(k["entry"]) and set(g["freshness"]) == set(k["freshness"])
    assert all(set(la) == set(k["layer"]) and set(la["freshness"]) == set(k["freshness"]) for la in g["layers"])
    if g["topology"]:
        assert set(g["topology"]) == set(k["topology"])
        assert all(set(e) == set(k["edge_type"]) and e["shape"] in k["shapes"]
                   for e in g["topology"]["edge_types"].values())


@pytest.mark.parametrize("broken, said", [("nodes/work.yaml", "left out, not parsed: nodes/work.yaml"),
                                          ("schema.yaml", "schema.yaml does not parse")])
def test_a_store_that_does_not_parse_is_unreadable_never_current(two, capsys, broken, said):
    lab, _ = two
    (lab / "notes" / "graph" / broken).write_text("- {id: [unclosed\n", encoding="utf-8")
    run_git(lab, "commit", "-qam", "break it")   # committed: git alone would call it current
    doc = _json(capsys, ["--project", "lab", "graphs", "--atlas", "--json"])
    f = _graphs(doc)["graph:lab/notes/graph"]["freshness"]
    assert f["state"] == "unreadable" and said in f["reason"]
    assert "unreadable" in atlas.STATES


def test_a_folder_that_is_no_store_is_missing(tmp_path):
    row = {"path": "notes/graph", "kind": "intention", "read_only": False, "error": atlas.graphs.NOT_A_STORE,
           "nodes": 0, "edges": 0, "layers": [], "planned": []}
    f = atlas.store_graph("lab", tmp_path, row, {}, {})["freshness"]
    assert (f["state"], f["reason"]) == ("missing", atlas.graphs.NOT_A_STORE)


def test_an_edge_with_both_ends_in_another_store_counts_once():
    entry = {"id": "graph:lab/notes/graph"}
    owners = {"x": "graph:other/notes/graph", "y": "graph:other/notes/graph", "z": "graph:third/notes/graph",
              "a": "graph:lab/notes/graph"}
    atlas._cross(entry, [("e", "x", "y"), ("e", "a", "x"), ("e", "x", "z")], {"a"}, owners)
    assert entry["_cross"] == {"graph:other/notes/graph": 3, "graph:third/notes/graph": 1}


def test_a_code_index_whose_backend_is_not_on_this_machine_is_unknown():
    row = {"repo": "lab", "backend": "cbm", "kind": "federated", "state": "OK", "why": "at the head",
           "query": [], "impact": [], "read_by": [], "_absent": True}
    g = atlas.code_graph("lab", row)
    assert g["freshness"]["state"] == "unknown" and "_absent" not in row
    assert g["freshness"]["reason"] == "backend cbm is not on this machine; its last record says OK: at the head"
