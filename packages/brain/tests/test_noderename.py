"""brain item rename (wi-brain-project-ops): a node given another id; its edges and the props that name it follow, its
old id stays as an alias that resolves and that no other node may take. Fictitious names only."""

from __future__ import annotations

import json

import pytest

from brain import claims, decisions, graph, links, noderename, records
from test_reads import _brain, _run

AT = "2026-11-01T10:00:00Z"


def _ends(store) -> list[tuple[str, str]]:
    return [(e["from"], e["to"]) for f in sorted((store / "edges").glob("*.yaml")) for e in graph.load_yaml_list(f)]


def _bytes(store) -> dict:
    return {f: f.read_bytes() for f in store.rglob("*.yaml")}


def test_the_plan_writes_nothing_then_write_renames_and_keeps_the_old_id(store, capsys):
    root = _brain(store)
    before = _bytes(store)
    rc, out, _ = _run(capsys, root, "item", "rename", "wi-one", "wi-first")
    assert rc == 0 and "rename: wi-one -> wi-first" in out and "plan only" in out
    assert _bytes(store) == before
    rc, out, _ = _run(capsys, root, "item", "rename", "wi-one", "wi-first", "--write")
    assert rc == 0 and "written; then brain sync" in out
    index = graph.node_index(store)
    assert "wi-one" not in index and index["wi-first"][1]["props"]["aliases"] == ["wi-one"]
    assert ("wi-two", "wi-first") in _ends(store) and not [e for e in _ends(store) if "wi-one" in e]
    rc, out, err = _run(capsys, root, "item", "show", "wi-one")   # the old name still leads to the node
    assert rc == 0 and out.startswith("wi-first ") and "'wi-one' is an alias of 'wi-first'" in err


def test_the_old_id_is_never_reused_and_may_be_taken_back(store, capsys):
    root = _brain(store)
    assert _run(capsys, root, "item", "rename", "wi-one", "wi-first", "--write")[0] == 0
    rc, _, err = _run(capsys, root, "item", "add", "wi-one", "--title", "Another")
    assert rc == 1 and "wi-first answers to this name already" in err
    rc, _, err = _run(capsys, root, "item", "rename", "wi-two", "wi-one", "--write")
    assert rc == 1 and "wi-first answers to this name already" in err and "never reused" in err
    assert _run(capsys, root, "item", "rename", "wi-one", "wi-one", "--write")[0] == 0   # named by its alias
    node = graph.node_index(store)["wi-one"][1]
    assert node["props"]["aliases"] == ["wi-first"]


def test_props_of_ids_follow_and_sentences_do_not(store):
    root = _brain(store)
    graph.set_item(store, "wi-two", ["related=wi-one, wi-three", "idea=see wi-one, said Ada", "parent=wi-one",
                                     "near=wi-one-more"])
    noderename.write(noderename.plan(root, store, "wi-one", "wi-first"))
    props = graph.node_index(store)["wi-two"][1]["props"]
    assert props["related"] == "wi-first, wi-three" and props["parent"] == "wi-first"
    assert props["idea"] == "see wi-one, said Ada" and props["near"] == "wi-one-more"


def test_a_node_in_its_own_files_moves_with_its_id(store):
    root = _brain(store)
    (store / "nodes" / "wi-own.yaml").write_text("- {id: wi-own, type: WorkItem, status: todo, title: Own}\n",
                                                 encoding="utf-8")
    (store / "edges" / "wi-own.yaml").write_text("- {from: wi-own, to: wi-one, type: depends_on}\n", encoding="utf-8")
    noderename.write(noderename.plan(root, store, "wi-own", "wi-mine"))
    assert not (store / "nodes" / "wi-own.yaml").exists() and not (store / "edges" / "wi-own.yaml").exists()
    assert graph.is_own_file(store / "nodes" / "wi-mine.yaml", "wi-mine")
    assert graph.is_own_file(store / "edges" / "wi-mine.yaml", "wi-mine")


def test_a_record_and_a_doc_that_name_the_old_id_still_lead_to_the_node(store):
    """Neither is rewritten: brain sync's edges read the old id as the node's."""
    root = _brain(store)
    decisions.ask(root, title="Which colour", question="Which?", options=["Blue: calm", "Red: loud"], why="calm",
                  at=AT, items=["wi-one"])
    about = {(e["from"], e["to"]) for e in records.graph_view(root, store)[1] if e["type"] == "about"}
    noderename.write(noderename.plan(root, store, "wi-one", "wi-first"))
    after = {(e["from"], e["to"]) for e in records.graph_view(root, store)[1] if e["type"] == "about"}
    assert about and after == {(a, "wi-first" if b == "wi-one" else b) for a, b in about}
    code = links.Code(names={"wi-one"})
    assert links._names_code("wi-first", code, "docs/x.md", "", {"wi-one"}, set(), {"wi-first"})


@pytest.mark.parametrize("ref, new, why", [
    ("wi-none", "wi-new", "unknown node"),
    ("wi-one", "wi-one", "its id already"),
    ("wi-one", "wi-two", "wi-two answers to this name already"),
    ("wi-one", "Wi One", "lower-case letters"),
    ("wi-one", "spec-one", "keeps the prefix"),
    ("wave-0.9.0", "wave-s9", "brain wave rename"),
    ("adr-2026-10-30-x", "adr-new", "a generated node"),
])
def test_what_is_refused_writes_nothing(store, ref, new, why):
    root = _brain(store)
    before = _bytes(store)
    with pytest.raises(noderename.RenameError, match=why):
        noderename.plan(root, store, ref, new)
    assert _bytes(store) == before


def test_a_claimed_item_is_refused(store):
    root = _brain(store)
    claims.held_file().parent.mkdir(parents=True, exist_ok=True)
    claims.held_file().write_text(json.dumps({"v": claims.HELD_V, "claims": {"k r": {"item": "wi-one"}}}),
                                  encoding="utf-8")
    with pytest.raises(noderename.RenameError, match="claimed on this machine"):
        noderename.plan(root, store, "wi-one", "wi-first")
