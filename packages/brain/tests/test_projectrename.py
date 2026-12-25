"""brain project rename (wi-brain-project-ops): a project given another registry key; every reference the brain owns
follows, its old key stays as an alias that resolves, that no other project may take, and that stays denied when the
project is private. Fictitious names only."""

from __future__ import annotations

import json

import pytest

from brain import answers, claims, cli, config, graph, paths, projectids, projectrename, projects, scopes

REGISTRY = """\
# the registry
alpha: {root: .}
orchard:  # the fruit
  access: read
  title: "The orchard: apples"   # its line
  parent: green
  classes: {floor: private}
cellar: {access: read, title: The cellar, parent: orchard}
old-lab: {title: a lab, status: merged, lineage: [{merged_into: orchard, at: 2026-12-03}]}
"""
SCOPES = "v: 1\nscopes:\n  green: {type: folder, title: Green}\n  jars: {type: folder, title: Jars, parent: orchard}\n"


@pytest.fixture
def root(tmp_path, monkeypatch, store):
    top = store.parent.parent
    (top / "projects.yaml").write_text(REGISTRY, encoding="utf-8")
    (top / "scopes.yaml").write_text(SCOPES, encoding="utf-8")
    (top / config.FILE).write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"}, "modules": {"store": "orchard"}}),
                                   encoding="utf-8")
    with (store / "edges" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write("- {from: wi-one, to: project-orchard, type: depends_on}\n"
                "- {from: wi-two, to: \"cfg:orchard:config:a.b\", type: depends_on}\n")
    monkeypatch.setenv("BRAIN_PROJECTS", str(top / "projects.yaml"))
    monkeypatch.setenv("BRAIN_CONFIG", str(top / config.FILE))
    for var in ("BRAIN_SCOPES", "BRAIN_STRICT", "CI"):
        monkeypatch.delenv(var, raising=False)
    return top


def _rename(root, *argv) -> int:
    return cli.main(["--root", str(root), "project", "rename", *argv])


def _texts(root) -> dict:
    return {f: f.read_bytes() for f in root.rglob("*.yaml")}


def test_the_plan_writes_nothing_and_names_what_a_person_changes(root, capsys):
    before = _texts(root)
    pack = paths.brain_home() / "resume" / "orchard.md"
    pack.parent.mkdir(parents=True, exist_ok=True)
    pack.write_text("x", encoding="utf-8")
    assert _rename(root, "orchard", "grove") == 0
    out = capsys.readouterr().out
    assert "project orchard -> grove" in out and "plan only" in out
    assert "config.json: modules.store" in out and "resume/orchard.md" in out
    assert _texts(root) == before


def test_apply_rewrites_the_key_and_every_reference_and_keeps_the_old_one(root, capsys):
    assert _rename(root, "orchard", "grove", "--apply") == 0
    text = (root / "projects.yaml").read_text(encoding="utf-8")
    assert "# the registry" in text and "grove:  # the fruit\n  aliases: [orchard]\n" in text and "# its line" in text
    reg = projects.raw(root)
    assert list(reg) == ["alpha", "grove", "cellar", "old-lab"]   # its place kept
    assert reg["cellar"]["parent"] == "grove" and reg["old-lab"]["lineage"][0]["merged_into"] == "grove"
    assert scopes.nodes_of(config.load(root))["jars"]["parent"] == "grove"
    ends = [e["to"] for e in graph.load_yaml_list(root / "notes" / "graph" / "edges" / "work.yaml")]
    assert "project-grove" in ends and "cfg:grove:config:a.b" in ends
    assert projects.check(root) + scopes.check(root)[0] == []
    capsys.readouterr()
    assert projectids.canonical("orchard", root) == "grove"   # the old key still leads to it, and so does the merge
    assert projectids.canonical("old-lab", root, quiet=True) == "grove"
    assert "'orchard' is an alias of 'grove'" in capsys.readouterr().err
    assert {"orchard", "grove"} <= set(scopes.private_terms(config.load(root)))   # a private name stays denied


def test_a_key_is_never_reused_and_may_be_taken_back(root, capsys):
    assert _rename(root, "orchard", "grove", "--apply") == 0
    assert _rename(root, "cellar", "orchard", "--apply") == 2
    assert "an alias of project grove already: an id or an alias is never reused" in capsys.readouterr().out
    assert _rename(root, "orchard", "wood") == 2 and "rename grove" in capsys.readouterr().out
    assert _rename(root, "grove", "orchard", "--apply") == 0
    assert projects.raw(root)["orchard"]["aliases"] == ["grove"]


def test_aliases_already_there_are_kept_in_a_block_and_in_a_flow_entry(root):
    f = root / "projects.yaml"
    f.write_text(REGISTRY.replace("  access: read\n", "  access: read\n  aliases: [fruit]\n")
                 .replace("cellar: {access: read,", "cellar: {access: read, aliases: [cave],"), encoding="utf-8")
    assert _rename(root, "orchard", "grove", "--apply") == 0 and _rename(root, "cellar", "vault", "--apply") == 0
    reg = projects.raw(root)
    assert reg["grove"]["aliases"] == ["fruit", "orchard"] and reg["vault"]["aliases"] == ["cave", "cellar"]


def test_an_answer_captured_before_the_rename_is_still_the_projects(root):
    answers._append(answers.CAPTURED, [{"at": answers._now(), "id": "a1", "ddr": "ddr-x", "project": "orchard",
                                        "session": "s", "answer": "Blue"}])
    assert _rename(root, "orchard", "grove", "--apply") == 0
    assert [r["id"] for r in answers.unrecorded(project="grove")] == ["a1"]
    assert answers.unrecorded(project="cellar") == []


@pytest.mark.parametrize("old, new, why", [
    ("nobody", "grove", "no project of"), ("orchard", "orchard", "its key already"),
    ("orchard", "The Grove", "kebab-case"), ("orchard", "global", "kebab-case"),
    ("orchard", "cellar", "is project cellar already"), ("orchard", "green", "is scope green already")])
def test_what_is_refused_writes_nothing(root, capsys, old, new, why):
    before = _texts(root)
    assert _rename(root, old, new, "--apply") == 2
    assert why in capsys.readouterr().out and _texts(root) == before


def test_a_shape_it_cannot_rewrite_exactly_is_refused(root, capsys):
    f = root / "projects.yaml"
    f.write_text(REGISTRY.replace("  access: read\n", "  access: read\n  aliases:\n  - fruit\n"), encoding="utf-8")
    before = _texts(root)
    assert _rename(root, "orchard", "grove", "--apply") == 2
    assert "cannot" in capsys.readouterr().out and _texts(root) == before


def test_a_project_with_held_claims_is_refused(root, capsys):
    claims.held_file().parent.mkdir(parents=True, exist_ok=True)
    claims.held_file().write_text(json.dumps({"v": claims.HELD_V, "claims": {"k r": {"project": "orchard"}}}),
                                  encoding="utf-8")
    assert _rename(root, "orchard", "grove", "--apply") == 2 and "holds claims" in capsys.readouterr().out


def test_a_reference_is_a_whole_name():
    keys = projectrename.REGISTRY_KEYS
    text = "a: {parent: orchard}\nb: {parent: orchard-two}\nc: {backlog: {in: 'orchard:notes/graph'}}\n"
    assert projectrename._refs_text(text, keys, "orchard", "grove") == (
        "a: {parent: grove}\nb: {parent: orchard-two}\nc: {backlog: {in: 'grove:notes/graph'}}\n")
