"""The first import adapter's format (brain.mdrecords, ``md-records`` v 1; docs/graph-import.md): ``brain graph import
ADAPTER`` reads a folder of Markdown decision records (their front matter's ids and typed links) into a generated
research_graph store of its own. The source is only read (its files are byte for byte the same after); what is left
out is said; the store loads; a run cut midway leaves the previous store; a declaration that is not an import of a
format this engine reads is refused. Run with the real research_graph engine, nothing faked."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path

import pytest
from research_graph.loader import ValidationError, load_store

from brain import cli, graphadapters as ga, mdrecords as m

ODD = "Line one: \"two\" & <three> 'four' 100% $HOME é"
SELECT = {"from": "lab", "dirs": ["docs/Q", "docs/DR", "docs/REF"], "links": ["motivates", "tests", "adopt_for"],
          "resolve": {"gate": "Q"}, "names": {"pattern": r"^(\d{3})_", "id": "DR-{:03d}", "type": "DR"}}


def _rec(path: Path, front: str | None, body: str = "Body.\n") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text((f"---\n{front}---\n" if front is not None else "") + body, encoding="utf-8", newline="\n")


@pytest.fixture
def lab(tmp_path) -> Path:
    """A lab's records: two questions (Q), decision records (DR) with links, a reference (REF), a record without
    front matter named NNN_, a duplicate id, a link to an absent record, a front matter that does not parse, a README."""
    root = tmp_path / "root" / "lab"
    _rec(root / "docs/Q/G1.md", "id: Q-G1\ntype: Q\ntitle: Does it generalise\nstatus: open\ngate: G1\n"
                                "motivates: [DR-010, DR-ABSENT]\n")
    _rec(root / "docs/Q/G2.md", "id: Q-G2\ntype: Q\ntitle: Does it compose\nstatus: open\ngate: G2\n")
    _rec(root / "docs/DR/010_first.md", f"id: DR-010\ntype: DR\ntitle: {json.dumps(ODD)}\nstatus: validated\n"
                                        "gate: G1\ntests: [Q-G1]\ndate: 2026-07-01\nverdict: NEUTRAL\n")
    _rec(root / "docs/DR/011_second.md", "id: DR-011\ntype: DR\ntitle: Second\nstatus: accepted\ngate: G2\n"
                                         "date: 2026-07-02\n")
    _rec(root / "docs/DR/011_twin.md", "id: DR-011\ntype: DR\ntitle: A twin\n")
    _rec(root / "docs/DR/012_Legacy_Prose_Only.md", None, "# 012 Legacy\n\nProse only.\n")
    _rec(root / "docs/DR/013_broken.md", "id: DR-013\ntitle: a: b: c\n")
    _rec(root / "docs/DR/README.md", None, "# The records\n")
    _rec(root / "docs/REF/paper.md", "id: REF-PAPER\ntype: REF\ntitle: A paper\nadopt_for: [DR-010, DR-012]\n"
                                     "url: https://example.org/p\n")
    return root


def _digest(folder: Path) -> dict[str, str]:
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


def _decl(**over) -> dict:
    d = {"genre": "graph", "title": "a lab's decision records", "direction": "import", "exit": "machine",
         "source": "graph", "key": "id", "owns": [], "select": SELECT, "class_ceiling": "private",
         "format": {"id": m.FORMAT, "v": m.V}, "command": "brain graph import lab", "state": "adapters/lab",
         "class": "extra", "profile": "custom", "provides": ["records graph"], "requires": [], "resources": {},
         "fallback": "the records themselves, read in their repository"}
    d.update(over)
    return {k: v for k, v in d.items() if v is not None}


@pytest.fixture
def brain(tmp_path, monkeypatch, lab):
    """A brain root beside the lab, its config.json declaring the import adapter ``lab``."""
    root = tmp_path / "root"
    (root / "projects.yaml").write_text("{}\n", encoding="utf-8")
    _config(root, {"lab": _decl()})
    monkeypatch.setenv("BRAIN_PROJECTS", str(root / "projects.yaml"))
    monkeypatch.setenv("BRAIN_CONFIG", str(root / "config.json"))
    monkeypatch.setenv("BRAIN_STRICT", "0")
    return root


def _config(root: Path, adapters: dict) -> None:
    (root / "config.json").write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"},
                                                  "knowledge": {"adapters": adapters}}), encoding="utf-8")


def _run(capsys, root: Path, *argv) -> tuple[int, str, str]:
    capsys.readouterr()
    code = cli.main(["--root", str(root), "graph", "import", *argv])
    out, err = capsys.readouterr()
    return code, out, err


# --- reading -------------------------------------------------------------------------------------------------------

def test_the_records_become_nodes_and_their_links_edges(lab):
    res = m.read(m.select(SELECT, lab.parent))
    nodes = {n["id"]: n for n in res.nodes}
    assert set(nodes) == {"Q-G1", "Q-G2", "DR-010", "DR-011", "DR-012", "DR-013", "REF-PAPER"}
    first = nodes["DR-010"]
    assert (first["type"], first["status"], first["title"]) == ("DR", "validated", ODD)
    assert first["props"] == {"gate": "G1", "date": "2026-07-01", "verdict": "NEUTRAL",
                              "file": "docs/DR/010_first.md"}
    assert nodes["REF-PAPER"]["status"] == m.UNKNOWN and nodes["REF-PAPER"]["props"]["url"] == "https://example.org/p"
    legacy = nodes["DR-012"]   # no front matter: its id and title from its name (names)
    assert (legacy["type"], legacy["title"], legacy["props"]["named"]) == ("DR", "Legacy Prose Only", True)
    edges = {(e["from"], e["type"], e["to"]) for e in res.edges}
    assert edges == {("Q-G1", "motivates", "DR-010"), ("DR-010", "tests", "Q-G1"), ("DR-011", "gate", "Q-G2"),
                     ("REF-PAPER", "adopt_for", "DR-010"), ("REF-PAPER", "adopt_for", "DR-012")}
    assert res.edge_types == ["adopt_for", "gate", "motivates", "tests"]


def test_what_is_left_out_is_said_never_fixed(lab):
    res = m.read(m.select(SELECT, lab.parent))
    assert res.dropped == [{"from": "Q-G1", "key": "motivates", "to": "DR-ABSENT"}]
    assert res.duplicates == [{"id": "DR-011", "kept": "docs/DR/011_second.md", "left_out": ["docs/DR/011_twin.md"]}]
    assert res.unreadable == ["docs/DR/013_broken.md: ScannerError"]   # reported, and named from its file
    assert {n["id"]: n for n in res.nodes}["DR-013"]["props"]["named"] is True
    assert res.no_id == ["docs/DR/README.md"]
    # DR-010 tests Q-G1 and is gated G1 (Q-G1): one edge per pair, the link first, the gate said
    assert res.collapsed == [{"from": "DR-010", "to": "Q-G1", "key": "gate", "kept": "tests"}]
    assert res.counts()["files"] == 9 and res.counts()["records"] == 7


def test_a_resolve_with_several_owners_names_none(lab):
    _rec(lab / "docs/Q/G2bis.md", "id: Q-G2B\ntype: Q\ntitle: Twin gate\nstatus: open\ngate: G2\n")
    res = m.read(m.select(SELECT, lab.parent))
    assert ("DR-011", "gate", "Q-G2") not in {(e["from"], e["type"], e["to"]) for e in res.edges}
    assert {"from": "DR-011", "key": "gate", "value": "G2", "candidates": ["Q-G2", "Q-G2B"]} in res.unresolved


def test_without_names_a_file_with_no_id_is_left_out(lab):
    res = m.read(m.select({k: v for k, v in SELECT.items() if k != "names"}, lab.parent))
    assert "DR-012" not in {n["id"] for n in res.nodes} and "docs/DR/012_Legacy_Prose_Only.md" in res.no_id
    assert {"from": "REF-PAPER", "key": "adopt_for", "to": "DR-012"} in res.dropped


def test_front_matter_reads_crlf_and_a_bom_and_refuses_a_list():
    assert m.front_matter("﻿---\r\nid: X\r\n---\r\nbody") == {"id": "X"}
    assert m.front_matter("no front matter") is None and m.front_matter("---\nid: X\nno end") is None
    with pytest.raises(m.RecordsError):
        m.front_matter("---\n- a\n- b\n---\n")


@pytest.mark.parametrize("sel, why", [
    ({**SELECT, "extra": 1}, "unknown key"),
    ({**SELECT, "dirs": []}, "dirs is a non-empty list"),
    ({**SELECT, "dirs": ["../elsewhere"]}, "never outside"),
    ({**SELECT, "links": ["no spaces allowed"]}, "list of front-matter keys"),
    ({**SELECT, "resolve": {"tests": "Q"}}, "both a link and a resolve"),
    ({**SELECT, "names": {"pattern": "(", "id": "X-{}", "type": "X"}}, "does not compile"),
    ({**SELECT, "names": {"pattern": "^x", "id": "X-{}", "type": "X"}}, "a pattern with a group"),
    ({k: v for k, v in SELECT.items() if k != "from"}, "no source"),
])
def test_a_select_it_does_not_understand_is_refused(tmp_path, sel, why):
    with pytest.raises(m.RecordsError, match=why):
        m.select(sel, tmp_path)


# --- the command ---------------------------------------------------------------------------------------------------

def test_brain_graph_import_writes_a_store_that_loads_and_reads_the_source_only(brain, lab, capsys):
    before = _digest(lab)
    code, out, err = _run(capsys, brain, "lab")
    assert code == 0, err
    store = ga.state_dir("lab") / "graph"
    assert f"graph import lab: 7 record(s), 5 edge(s) from {lab.resolve().as_posix()}" in out
    assert "left out:" in out and "1 duplicate id(s)" in out and "1 link(s) to an id no record has" in out
    g = load_store(store)
    assert set(g.nodes) == {"Q-G1", "Q-G2", "DR-010", "DR-011", "DR-012", "DR-013", "REF-PAPER"}
    assert g.nodes["DR-010"]["title"] == ODD and g.edges["Q-G1", "DR-010"]["type"] == "motivates"
    meta = json.loads((store / m.META).read_text(encoding="utf-8"))
    assert (meta["format"], meta["v"], meta["adapter"], meta["commit"]) == (m.FORMAT, m.V, "lab", None)
    assert meta["counts"]["records"] == 7 and meta["dropped_links"][0]["to"] == "DR-ABSENT"
    assert _digest(lab) == before   # the records are read, never written
    assert not (lab / ".git").exists() and not list(store.parent.glob("graph.*"))


def test_a_second_run_replaces_the_store_whole(brain, lab, capsys):
    assert _run(capsys, brain, "lab")[0] == 0
    (lab / "docs/REF/paper.md").unlink()
    assert _run(capsys, brain, "lab")[0] == 0
    g = load_store(ga.state_dir("lab") / "graph")
    assert "REF-PAPER" not in g and len(g.nodes) == 6


def test_the_commit_read_is_recorded(brain, lab, capsys):
    from conftest import git_init, run_git
    git_init(lab)
    run_git(lab, "add", "-A")
    run_git(lab, "commit", "-q", "-m", "records")
    code, out, _ = _run(capsys, brain, "lab", "--json")
    assert code == 0
    doc = json.loads(out)
    assert len(doc["commit"]) == 40 and doc["dirty"] is False and doc["written"] is True
    _rec(lab / "docs/DR/014_new.md", "id: DR-014\ntitle: New\n")
    assert "(uncommitted changes)" in _run(capsys, brain, "lab", "--dry-run")[1]


def test_dry_run_writes_nothing_and_from_and_out_override(brain, lab, tmp_path, capsys):
    code, out, _ = _run(capsys, brain, "lab", "--dry-run")
    assert code == 0 and "-> " not in out and not ga.state_dir("lab").exists()
    other = tmp_path / "copy"
    shutil.copytree(lab, other)
    (other / "docs/REF/paper.md").unlink()
    code, out, _ = _run(capsys, brain, "lab", "--from", str(other), "--out", str(tmp_path / "mine"))
    assert code == 0 and "6 record(s)" in out and load_store(tmp_path / "mine")
    assert not ga.state_dir("lab").exists()


def test_the_store_never_lands_in_the_source_nor_on_a_folder_it_did_not_write(brain, lab, tmp_path, capsys):
    before = _digest(lab)
    code, _, err = _run(capsys, brain, "lab", "--out", str(lab / "graph"))
    assert code == 1 and "the source is only read" in err
    hand = tmp_path / "hand"
    (hand / "nodes").mkdir(parents=True)
    (hand / "schema.yaml").write_text("node_types: []\n", encoding="utf-8")
    code, _, err = _run(capsys, brain, "lab", "--out", str(hand))
    assert code == 1 and "not a store this importer wrote" in err
    assert (hand / "schema.yaml").read_text(encoding="utf-8") == "node_types: []\n" and _digest(lab) == before


@pytest.mark.parametrize("over, why", [
    ({"direction": "export"}, "direction export, not import"),
    ({"format": {"id": "md-records", "v": 2}}, "this engine imports md-records v 1"),
    ({"format": {"id": "csv-records", "v": 1}}, "this engine imports"),
    ({"status": "planned", "item": "wi-later"}, "planned (wi-later), not built"),
    ({"fallback": None}, "its declaration is refused"),
    ({"state": "none"}, "--out names the store"),
])
def test_a_declaration_it_cannot_run_is_refused(brain, capsys, over, why):
    _config(brain, {"lab": _decl(**over)})
    code, _, err = _run(capsys, brain, "lab")
    assert code == 1 and why in err and not ga.state_dir("lab").exists()


def test_an_unknown_adapter_and_a_missing_source_are_refused(brain, lab, tmp_path, capsys):
    code, _, err = _run(capsys, brain, "nope")
    assert code == 1 and "no graph adapter 'nope'" in err
    code, _, err = _run(capsys, brain, "lab", "--from", str(tmp_path / "absent"))
    assert code == 1 and "not a folder here" in err
    empty = tmp_path / "empty"
    empty.mkdir()
    code, _, err = _run(capsys, brain, "lab", "--from", str(empty))
    assert code == 1 and "no record under" in err


def test_the_cli_parses_the_parents_flags_after_the_subcommand(brain, capsys):
    code, out, _ = _run(capsys, brain, "lab", "--dry-run", "--json")
    assert code == 0 and json.loads(out)["format"] == m.FORMAT


# --- a write cut midway --------------------------------------------------------------------------------------------

def test_a_store_that_does_not_load_leaves_the_previous_one(brain, lab, monkeypatch, capsys):
    assert _run(capsys, brain, "lab")[0] == 0
    store = ga.state_dir("lab") / "graph"
    before = _digest(store)

    def broken(path, *a, **k):
        raise ValidationError(["node X: unknown type"])

    monkeypatch.setattr("research_graph.loader.load_store", broken)
    code, _, err = _run(capsys, brain, "lab")
    assert code == 1 and "does not load" in err
    assert _digest(store) == before and not (store.parent / "graph.new").exists()


def test_a_move_that_fails_puts_the_previous_store_back(brain, lab, monkeypatch, capsys):
    assert _run(capsys, brain, "lab")[0] == 0
    store = ga.state_dir("lab") / "graph"
    before = _digest(store)
    real = os.replace

    def second_fails(src, dst):
        if str(src).endswith("graph.new"):
            raise OSError(28, "No space left on device")
        return real(src, dst)

    monkeypatch.setattr(m.os, "replace", second_fails)
    code, _, err = _run(capsys, brain, "lab")
    assert code == 1 and "not written" in err
    assert _digest(store) == before and not (store.parent / "graph.old").exists()


def test_a_run_killed_between_its_moves_is_resumed(brain, lab, capsys):
    assert _run(capsys, brain, "lab")[0] == 0
    store = ga.state_dir("lab") / "graph"
    os.replace(store, store.with_name("graph.old"))   # killed after the first move, before the second
    (store.with_name("graph.new")).mkdir()
    assert _run(capsys, brain, "lab")[0] == 0
    assert load_store(store) and not store.with_name("graph.old").exists()
    assert not store.with_name("graph.new").exists()


def test_the_declaration_passes_the_contract():
    assert ga.shape("lab", _decl(), "lab") == []
    assert ga.shape("lab", _decl(owns=["status"]), "lab")   # an import owns nothing: the store is generated


def test_a_sibling_folder_it_did_not_write_is_never_removed(brain, lab, tmp_path, capsys):
    mine = tmp_path / "keep"
    backup = tmp_path / "keep.old"
    backup.mkdir()
    (backup / "notes.txt").write_text("mine", encoding="utf-8")
    code, _, err = _run(capsys, brain, "lab", "--out", str(mine))
    assert code == 1 and "keep.old: not a store this importer wrote" in err
    assert (backup / "notes.txt").read_text(encoding="utf-8") == "mine" and not mine.exists()


def test_a_first_move_that_fails_leaves_no_new_folder(brain, lab, monkeypatch, capsys):
    assert _run(capsys, brain, "lab")[0] == 0
    store = ga.state_dir("lab") / "graph"
    before = _digest(store)

    def held(src, dst):
        raise PermissionError(13, "The file is in use")

    monkeypatch.setattr(m.os, "replace", held)
    code, _, err = _run(capsys, brain, "lab")
    assert code == 1 and "not written" in err
    assert _digest(store) == before and not store.with_name("graph.new").exists()


def test_the_front_matter_closes_on_a_line_that_is_three_dashes_alone():
    text = "---\nid: X\nnote: |\n  ----\n  ---more\n---\nbody"
    assert m.front_matter(text) == {"id": "X", "note": "----\n---more\n"}
