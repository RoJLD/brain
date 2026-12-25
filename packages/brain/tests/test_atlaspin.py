"""spec-brain-graph-atlas, GA-4: a read project's graph and lens registries pinned at a commit with git show into
$BRAIN_HOME and read as atlas entries of that project, kinds registry and lens, with the relations projects and
derives; nothing of its graphs' content read, its clone never written (brain.atlaspin; docs/graphs.md, « A read
project's registries »)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from brain import atlas, atlaspin, cli, paths

FIXTURES = Path(__file__).parent / "fixtures" / "atlaspin"
GRAPHS = "data/governance/graph_registry.yaml"
LENSES = "data/governance/lens_registry.yaml"


def _git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True,
                          timeout=60).stdout.strip()


def _registry(tmp_path, monkeypatch, store) -> Path:
    root = store.parents[1]
    reg = tmp_path / "brain" / "projects.yaml"
    reg.parent.mkdir(exist_ok=True)
    reg.write_text(f"demo: {{root: {root.as_posix()}}}\nlab:\n  title: a project the brain reads\n"
                   "  access: read\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    return root


def _clone(tmp_path) -> tuple[Path, str]:
    """A repository holding the fixtures at their usual paths, committed: (its path, the commit)."""
    up = tmp_path / "lab-clone"
    (up / "data" / "governance").mkdir(parents=True)
    _git(up, "init", "-q", "-b", "main")
    _git(up, "config", "user.email", "t@example.org")
    _git(up, "config", "user.name", "t")
    shutil.copy(FIXTURES / "graph_registry.yaml", up / GRAPHS)
    shutil.copy(FIXTURES / "lens_registry.yaml", up / LENSES)
    _git(up, "add", "-A")
    _git(up, "commit", "-q", "-m", "registries")
    return up, _git(up, "rev-parse", "HEAD")


def _atlas(capsys, root) -> dict:
    capsys.readouterr()
    assert cli.main(["--root", str(root), "graphs", "--atlas", "--all", "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def _lab(doc) -> list[dict]:
    return next(p for p in doc["projects"] if p["name"] == "lab")["graphs"]


# --- pinning ----------------------------------------------------------------------------------------------------------

def test_pin_copies_both_registries_at_a_commit_and_never_touches_the_clone(tmp_path, monkeypatch, store):
    root = _registry(tmp_path, monkeypatch, store)
    up, sha = _clone(tmp_path)
    (up / GRAPHS).write_text("graphs: []\n", encoding="utf-8")   # a later edit, not committed
    out, errors = atlaspin.pin(root, "lab", up, "main", GRAPHS, LENSES)
    assert errors == [] and out == paths.brain_home() / "atlas" / "lab.json"
    copy = json.loads(out.read_text(encoding="utf-8"))
    assert copy["v"] == atlaspin.V and copy["project"] == "lab" and copy["pinned"]["ref"] == sha
    assert copy["graphs"]["file"] == GRAPHS and copy["lenses"]["file"] == LENSES
    assert [g["id"] for g in copy["graphs"]["doc"]["graphs"]][:2] == ["core_graph", "events_lattice"]   # committed
    assert copy["graphs"]["doc"]["generated_at"] == "2026-05-23T22:00:00Z"
    assert _git(up, "status", "--porcelain") == f"M {GRAPHS}"   # the clone as it was
    assert _git(up, "rev-parse", "HEAD") == sha
    assert not list(out.parent.glob("*.tmp*"))   # the atomic write left no temporary file


def test_one_registry_alone_may_be_pinned(tmp_path, monkeypatch, store):
    root = _registry(tmp_path, monkeypatch, store)
    up, _ = _clone(tmp_path)
    out, errors = atlaspin.pin(root, "lab", up, "main", lenses=LENSES)
    assert errors == [] and json.loads(out.read_text(encoding="utf-8"))["graphs"] is None


@pytest.mark.parametrize("project, ref, graphs, lenses, said", [
    ("demo", "main", GRAPHS, "", "'demo' is not an access: read project"),
    ("lab", "main", "", "", "give --graphs PATH, --lenses PATH or both"),
    ("lab", "nope", GRAPHS, "", "'nope' is not a commit of this clone"),
    ("lab", "--upload-pack=x", GRAPHS, "", "a commit or a tag"),
    ("lab", "main", "data/missing.yaml", "", "no data/missing.yaml at"),
    ("lab", "main", LENSES, "", "not a graphs registry (a mapping with a 'graphs' list)"),
    ("lab", "main", GRAPHS, GRAPHS, "not a lenses registry"),
])
def test_pin_refuses_and_writes_nothing(tmp_path, monkeypatch, store, project, ref, graphs, lenses, said):
    root = _registry(tmp_path, monkeypatch, store)
    up, _ = _clone(tmp_path)
    out, errors = atlaspin.pin(root, project, up, ref, graphs, lenses)
    assert out is None and said in errors[0], errors
    assert not (paths.brain_home() / "atlas").exists()


def test_pin_refuses_a_project_whose_name_makes_no_file_name(tmp_path, monkeypatch, store):
    """The copy is named after the project; brain machines, whose copy is named after its provider, has no such rule."""
    root = _registry(tmp_path, monkeypatch, store)
    reg = tmp_path / "brain" / "projects.yaml"
    reg.write_text(reg.read_text(encoding="utf-8") + "Lab.2: {title: another, access: read}\n", encoding="utf-8")
    out, errors = atlaspin.pin(root, "Lab.2", _clone(tmp_path)[0], "main", GRAPHS)
    assert out is None and "a pinned copy is named after its project" in errors[0]


def test_pin_refuses_a_clone_that_is_not_there_or_not_git(tmp_path, monkeypatch, store):
    root = _registry(tmp_path, monkeypatch, store)
    _, errors = atlaspin.pin(root, "lab", tmp_path / "absent", "main", GRAPHS)
    assert "no such folder" in errors[0]
    (tmp_path / "plain").mkdir()
    _, errors = atlaspin.pin(root, "lab", tmp_path / "plain", "main", GRAPHS)
    assert "is not a commit of this clone" in errors[0]


@pytest.mark.parametrize("text, said", [
    ("graphs: [{id: a}, {id: a}]\n", "id 'a' given twice"),
    ("graphs: [{name: no id}]\n", "graphs[1] has no 'id'"),
    ("graphs: [{id: 'a b'}]\n", "holds a space"),
    ("graphs: [unclosed\n", "not a YAML document"),
    ("- just a list\n", "not a graphs registry"),
])
def test_pin_refuses_a_registry_of_the_wrong_shape(tmp_path, monkeypatch, store, text, said):
    root = _registry(tmp_path, monkeypatch, store)
    up, _ = _clone(tmp_path)
    (up / GRAPHS).write_text(text, encoding="utf-8")
    _git(up, "commit", "-q", "-am", "broken")
    out, errors = atlaspin.pin(root, "lab", up, "main", GRAPHS)
    assert out is None and any(said in e for e in errors), errors


@pytest.mark.parametrize("text, said", [
    ("graphs: [{id: a, updated: 2024-13-45}]\n", "not a YAML document"),   # read as a date that is none
])
def test_a_scalar_yaml_cannot_build_is_a_refusal_not_a_crash(tmp_path, monkeypatch, store, text, said):
    root = _registry(tmp_path, monkeypatch, store)
    up, _ = _clone(tmp_path)
    (up / GRAPHS).write_text(text, encoding="utf-8")
    _git(up, "commit", "-q", "-am", "odd")
    out, errors = atlaspin.pin(root, "lab", up, "main", GRAPHS)
    assert out is None and said in errors[0], errors


def _bomb(levels: int = 9) -> str:
    """A registry of a few hundred bytes whose aliases stand for 10**levels values once copied."""
    rows = ["l0: &l0 [x, x, x, x, x, x, x, x, x, x]"]
    rows += [f"l{n}: &l{n} [{', '.join([f'*l{n - 1}'] * 10)}]" for n in range(1, levels + 1)]
    return "\n".join(rows) + f"\ngraphs: [{{id: a, tags: *l{levels}}}]\n"


def test_an_alias_bomb_is_refused_and_writes_nothing(tmp_path, monkeypatch, store):
    root = _registry(tmp_path, monkeypatch, store)
    up, _ = _clone(tmp_path)
    (up / GRAPHS).write_text(_bomb(), encoding="utf-8")
    _git(up, "commit", "-q", "-am", "bomb")
    assert len((up / GRAPHS).read_bytes()) < 1000
    out, errors = atlaspin.pin(root, "lab", up, "main", GRAPHS)
    assert out is None and f"more than {atlaspin.MAX_NODES} values" in errors[0], errors
    assert not atlaspin.pin_file("lab").exists()


def test_a_blob_past_the_size_cap_is_refused_before_it_is_read(tmp_path, monkeypatch, store):
    root = _registry(tmp_path, monkeypatch, store)
    up, _ = _clone(tmp_path)
    monkeypatch.setattr(atlaspin, "MAX_BYTES", 1000)
    shown = []
    real = atlaspin._git
    monkeypatch.setattr(atlaspin, "_git", lambda c, *a: shown.append(a[0]) or real(c, *a))
    out, errors = atlaspin.pin(root, "lab", up, "main", GRAPHS)   # the fixture: a few KB
    assert out is None and "past the 1000 a registry may hold" in errors[0], errors
    assert "show" not in shown and not atlaspin.pin_file("lab").exists()


def test_a_set_and_binary_value_are_kept_as_json_holds_them(tmp_path, monkeypatch, store):
    root = _registry(tmp_path, monkeypatch, store)
    up, _ = _clone(tmp_path)
    (up / GRAPHS).write_text("graphs: [{id: a, tags: !!set {b, a}, blob: !!binary aGk=}]\n", encoding="utf-8")
    _git(up, "commit", "-q", "-am", "tags")
    out, errors = atlaspin.pin(root, "lab", up, "main", GRAPHS)
    entry = json.loads(out.read_text(encoding="utf-8"))["graphs"]["doc"]["graphs"][0]
    assert errors == [] and entry["tags"] == ["a", "b"] and isinstance(entry["blob"], str)


def test_a_copy_edited_by_hand_gives_each_id_once(tmp_path, monkeypatch, store):
    _registry(tmp_path, monkeypatch, store)
    f = atlaspin.pin_file("lab")
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps({"v": 1, "pinned": {"ref": "a" * 40}, "lenses": None, "graphs": {"file": "g", "doc": {
        "graphs": [{"id": "a", "path": "./x/g.kuzu"}, {"id": " a"}, {"id": "b c"}, {"id": "d", "path": "x/g.kuzu"}]}}}),
        encoding="utf-8")
    found, _ = atlaspin.entries("lab")
    assert [g["id"] for g in found] == ["graph:lab/registry/a", "graph:lab/registry/d"]


def test_a_lens_finds_its_graph_whatever_the_path_s_spelling(tmp_path, monkeypatch, store):
    _registry(tmp_path, monkeypatch, store)
    f = atlaspin.pin_file("lab")
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps({"v": 1, "pinned": {"ref": "a" * 40}, "graphs": {"file": "g", "doc": {
        "graphs": [{"id": "g", "path": "data/g.json"}]}}, "lenses": {"file": "l", "doc": {
        "lenses": [{"name": "l1", "source_path": "./data/g.json"}, {"name": "l2", "source_path": "data\\g.json"}]}}}),
        encoding="utf-8")
    _, rels = atlaspin.entries("lab")
    assert [r["to"] for r in rels if r["type"] == "projects"] == ["graph:lab/lens/l1", "graph:lab/lens/l2"]


def test_a_failed_pin_keeps_the_copy_already_pinned(tmp_path, monkeypatch, store):
    root = _registry(tmp_path, monkeypatch, store)
    up, sha = _clone(tmp_path)
    out, _ = atlaspin.pin(root, "lab", up, "main", GRAPHS, LENSES)
    before = out.read_bytes()
    assert atlaspin.pin(root, "lab", up, "nope", GRAPHS)[0] is None
    assert out.read_bytes() == before


# --- the entries ------------------------------------------------------------------------------------------------------

def test_the_registries_are_atlas_entries_of_the_read_project(tmp_path, monkeypatch, store, capsys):
    root = _registry(tmp_path, monkeypatch, store)
    up, sha = _clone(tmp_path)
    atlaspin.pin(root, "lab", up, sha, GRAPHS, LENSES)
    entries = {g["id"]: g for g in _lab(_atlas(capsys, root))}
    core = entries["graph:lab/registry/core_graph"]
    assert core["kind"] == "registry" and core["role"] == "import" and core["backend"] == "kuzu"
    assert core["typology"] == "property-multigraph" and core["criticality"] == "critical"
    assert core["name"] == "Core graph (the main base)" and core["source"] == "data/core/core_graph"
    assert core["freshness"]["state"] == "unknown" and core["freshness"]["commit"] == sha
    assert f"pinned at {sha[:12]}" in core["freshness"]["reason"] and "append_only" in core["freshness"]["reason"]
    assert core["writer"] == [atlaspin.WRITER] and core["regenerate"] is None and core["lens"] is None
    assert core["nodes"] is None and core["topology"] is None   # nothing of the graph itself is read
    assert entries["graph:lab/registry/lessons_graph"]["name"] == "lessons_graph"   # an entry with no name
    assert entries["graph:lab/registry/backlog_auto"]["typology"] == "other"


def test_the_lenses_are_atlas_entries_with_their_meaning_and_colour(tmp_path, monkeypatch, store, capsys):
    root = _registry(tmp_path, monkeypatch, store)
    up, _ = _clone(tmp_path)
    atlaspin.pin(root, "lab", up, "main", GRAPHS, LENSES)
    entries = {g["id"]: g for g in _lab(_atlas(capsys, root))}
    lens = entries["graph:lab/lens/graph_of_graphs"]
    assert lens["kind"] == "lens" and lens["role"] == "view" and lens["typology"] == "graph-of-graphs"
    assert lens["family"] == "B. Health & Watch"
    assert lens["lens"]["colour_by"] == "degreeAmongGraphs" and lens["lens"]["scale"] == "heat"
    assert lens["lens"]["meaning"].startswith("The graph of graphs")
    assert entries["graph:lab/lens/health::layers"]["name"] == "Health of the layers map"
    assert entries["graph:lab/lens/code_central_files"]["typology"] == "code-property-graph"
    assert entries["graph:lab/lens/health::layers"]["lens"]["colour_by"] is None
    assert all(set(g) == set(atlas.KEYS["entry"]) and g["kind"] in atlas.KEYS["kinds"] for g in entries.values())
    assert {tuple(sorted(g["lens"])) for g in entries.values() if g["lens"]} == {tuple(sorted(atlas.KEYS["lens"]))}


def test_lenses_project_graphs_a_derived_graph_derives_and_families_agree(tmp_path, monkeypatch, store, capsys):
    root = _registry(tmp_path, monkeypatch, store)
    up, _ = _clone(tmp_path)
    atlaspin.pin(root, "lab", up, "main", GRAPHS, LENSES)
    doc = _atlas(capsys, root)
    rels = {(r["type"], r["from"], r["to"]) for r in doc["relations"]}
    assert ("projects", "graph:lab/registry/layers_graph", "graph:lab/lens/layers") in rels
    assert ("projects", "graph:lab/registry/layers_graph", "graph:lab/lens/health::layers") in rels
    assert ("derives", "graph:lab/registry/core_graph", "graph:lab/registry/events_lattice") in rels
    assert not [r for r in rels if r[2] == "graph:lab/lens/graph_of_graphs"]   # its source_path: no registered graph
    entries = {g["id"]: g for g in _lab(doc)}
    assert entries["graph:lab/registry/layers_graph"]["family"] is None   # its two lenses disagree
    assert entries["graph:lab/registry/core_graph"]["family"] is None     # no lens on it


def test_a_graph_takes_the_family_its_lenses_agree_on(tmp_path, monkeypatch, store):
    root = _registry(tmp_path, monkeypatch, store)
    up, _ = _clone(tmp_path)
    (up / LENSES).write_text((FIXTURES / "lens_registry.yaml").read_text(encoding="utf-8").replace(
        '"B. Health & Watch"\n    privacy_class: OPEN\n    capabilities: [2d-force]\n',
        '"C. Maps & Layers"\n    privacy_class: OPEN\n    capabilities: [2d-force]\n'), encoding="utf-8")
    _git(up, "commit", "-q", "-am", "one family")
    atlaspin.pin(root, "lab", up, "main", GRAPHS, LENSES)
    found, _ = atlaspin.entries("lab")
    assert {g["id"]: g for g in found}["graph:lab/registry/layers_graph"]["family"] == "C. Maps & Layers"


def test_no_copy_no_entry_and_an_unreadable_copy_is_said(tmp_path, monkeypatch, store, capsys):
    root = _registry(tmp_path, monkeypatch, store)
    assert atlaspin.entries("lab") == ([], [])
    assert _lab(_atlas(capsys, root)) == []
    f = atlaspin.pin_file("lab")
    f.parent.mkdir(parents=True)
    for text, said in (("{not json", "not readable"), ('{"v": 1}', "no pinned.ref"),
                       ('{"v": 9, "pinned": {"ref": "abc"}}', "this engine reads v 1")):
        f.write_text(text, encoding="utf-8")
        (only,) = _lab(_atlas(capsys, root))
        assert only["id"] == "graph:lab/registry" and only["freshness"]["state"] == "unreadable"
        assert said in only["freshness"]["reason"]


def test_a_write_project_s_scope_reads_no_copy(tmp_path, monkeypatch, store, capsys):
    root = _registry(tmp_path, monkeypatch, store)
    up, _ = _clone(tmp_path)
    atlaspin.pin(root, "lab", up, "main", GRAPHS, LENSES)
    capsys.readouterr()
    assert cli.main(["--root", str(root), "graphs", "--atlas", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert [p["name"] for p in doc["projects"]] == ["demo"] and not doc["relations"]


# --- the command ------------------------------------------------------------------------------------------------------

def test_brain_graphs_pin_then_the_atlas_text(tmp_path, monkeypatch, store, capsys):
    root = _registry(tmp_path, monkeypatch, store)
    up, sha = _clone(tmp_path)
    argv = ["--root", str(root), "graphs", "pin", "lab", "--from", str(up), "--ref", sha]
    assert cli.main([*argv, "--graphs", GRAPHS, "--lenses", LENSES]) == 0
    out = capsys.readouterr().out
    assert f"$BRAIN_HOME/atlas/lab.json: pinned at {sha[:12]}, 5 graph(s), 4 lens(es)" in out
    assert cli.main(["--root", str(root), "graphs", "--atlas", "--all"]) == 0
    text = capsys.readouterr().out
    assert "graph:lab/registry/core_graph  registry, property-multigraph, import, -, kuzu; unknown: pinned at" in text
    assert "criticality critical" in text and "colours by degreeAmongGraphs" in text
    assert "graph:lab/registry/core_graph derives graph:lab/registry/events_lattice" in text
    assert cli.main([*argv, "--graphs", GRAPHS]) == 0   # a pin replaces the copy: the lenses it drops are said
    assert "note: the lenses registry pinned before is dropped (give --lenses to keep it)" in capsys.readouterr().out
    assert cli.main([*argv]) == 1
    assert "give --graphs PATH, --lenses PATH or both" in capsys.readouterr().err
    with pytest.raises(SystemExit, match="a pin takes no --atlas"):
        cli.main(["--root", str(root), "graphs", "--atlas", "pin", "lab", "--from", str(up), "--ref", sha,
                  "--graphs", GRAPHS])
