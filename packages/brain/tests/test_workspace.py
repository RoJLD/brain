"""The workspace resolver and brain workspace explain (wi-brain-workspace-explain, spec-brain-workspaces 4.2, WS-1,
WS-2): every part with its provenance, the node's own axes only (the first cut), the item narrowing the node, an
undeclared project resolved to today's session, the cache keyed by its inputs' hash, and the workspace/v1 document a
public contract (schemas/workspace.schema.json, its fixtures). Fictitious names only."""

import json
from pathlib import Path

import pytest
from brain import cli, projects, schema, workspace

FIXTURES = Path(__file__).parent / "fixtures" / "formats" / "workspace" / "v1"

PACKS = """\
packs:
  core:
    core: true
    rules: [rules/global.md]
    procedures: [close-item]
  software:
    from: engine
    projects: [demo]
    rules: [rules/packs/software.md]
  writing:
    projects: [other]
    typologies: [creation]
  tools:
    mcp: [notebook]
  lab:
    projects: [demo]
    procedures: [bench]
  studies:
    projects: [other]
    typologies: [research]
"""


@pytest.fixture
def brain(store, monkeypatch):
    """The store fixture's root: a brain with a neutral source (a core with rules, the engine's software pack taken for
    demo, a creation pack for other, a pack for every project, a scope pack for demo) and a registry of demo (a cli at
    explore, with a data class floor) and other."""
    root = store.parents[1]
    monkeypatch.setenv("BRAIN_PROJECTS", str(root / "projects.yaml"))
    monkeypatch.delenv("BRAIN_CONFIG", raising=False)
    monkeypatch.delenv("BRAIN_MACHINE", raising=False)
    (root / "projects.yaml").write_text(
        "demo:\n  root: .\n  classes: {floor: private}\n"
        "  lifecycle: {typologies: [cli], stage: launch, profile: maker}\n"
        "  standards: {profiles: [software]}\n"
        "other:\n  root: ../other\n  lifecycle: {typologies: [creation]}\n", encoding="utf-8")
    (root.parent / "other").mkdir(exist_ok=True)
    (root / "source" / "rules" / "packs").mkdir(parents=True)
    (root / "source" / "packs.yaml").write_text(PACKS, encoding="utf-8")
    (root / "source" / "rules" / "global.md").write_text("# Rules\n\n- one rule\n", encoding="utf-8")
    (root / "source" / "rules" / "packs" / "software.md").write_text("- a software rule\n", encoding="utf-8")
    return root


def _ids(rows) -> list[str]:
    return [r.get("id", r.get("text")) for r in rows]


def _from(rows) -> dict:
    return {r.get("id", r.get("text")): r["from"] for r in rows}


def test_a_declared_node_resolves_each_part_with_its_provenance(brain):
    doc = workspace.resolve(brain, projects.get("demo", brain), machine="box-1")
    assert schema.validate("workspace", doc, schema.STRICT) == ([], [])
    assert doc["v"] == 1 and doc["cut"] == "node" and doc["project"] == "demo" and doc["registered"] is True
    assert doc["typologies"] == {"value": ["cli"], "from": "projects.yaml lifecycle.typologies"}
    assert doc["stage"] == {"value": "launch", "from": "projects.yaml lifecycle.stage"}
    assert doc["profile"]["value"] == "maker"
    # the core, the pack for every project, the typology pack whose kinds the node meets, the scope pack naming it;
    # never the creation pack of another project
    assert _ids(doc["packs"]) == ["core", "software", "tools", "lab"]
    assert _from(doc["packs"])["software"] == "packs.yaml projects [demo], typologies software"
    assert _from(doc["packs"])["tools"] == "packs.yaml: no projects (every project)"
    rules = {r["id"]: r for r in doc["rules"]}
    assert rules["rules/global.md"]["core"] is True and rules["rules/packs/software.md"]["core"] is False
    assert rules["rules/packs/software.md"]["path"].endswith("source/rules/packs/software.md")
    assert _from(doc["guards"]) == {"branches": "pack software"}          # the engine's software pack's parts
    assert _ids(doc["procedures"]) == ["close-item", "bench"] and _ids(doc["mcp"]) == ["notebook"]
    assert _ids(doc["gates"]) == ["a release tagged from a green CI"]    # the gates at launch only
    assert _from(doc["standards"]) == {"profile:software": "projects.yaml standards.profiles",
                                       "catalog:software": "pack software"}
    assert _ids(doc["done"])[-6:] == ["pr", "test", "same-pr-docs", "scout", "drawing", "worktree"]
    assert _from(doc["done"])["pr"] == "pack software"
    assert doc["data_class"]["value"] == "private" and doc["class_floor"]["value"] is None
    assert doc["machine"] == {"value": "box-1", "from": "--machine"}
    assert doc["agent"]["value"] == "claude" and "SessionStart" in doc["agent"]["from"]
    assert doc["inputs_hash"].startswith("sha256:")


def test_the_item_narrows_the_node(brain, store):
    with open(store / "nodes" / "work.yaml", "a", encoding="utf-8") as fh:
        fh.write("- {id: wi-study, type: WorkItem, status: todo, title: \"S\", props: {typology: research, "
                 "aliases: [wi-old-study]}}\n")
    doc = workspace.resolve(brain, projects.get("demo", brain), item="wi-study")
    assert doc["item"] == "wi-study"
    assert doc["typologies"] == {"value": ["research"],
                                 "from": "props.typology of wi-study (the item narrows the node, WS-2)"}
    assert "software" not in _ids(doc["packs"]) and "lab" in _ids(doc["packs"])   # a scope pack stays
    assert any("pack software is taken for demo but its typologies" in n for n in doc["notes"])
    assert any("typology pack research meets research but is not taken for demo" in n for n in doc["notes"])
    assert any("pack studies meets research but is not taken for demo" in n for n in doc["notes"])
    assert "studies" not in _ids(doc["packs"])
    # the other project's own typology pack is active there
    other = workspace.resolve(brain, projects.get("other", brain))
    assert _from(other["packs"])["writing"] == "packs.yaml projects [other], typologies creation"
    assert "preregistered" in _ids(doc["done"]) and "pr" not in _ids(doc["done"])
    # an alias names its item; an item no store holds is refused
    assert workspace.resolve(brain, projects.get("demo", brain), item="wi-old-study")["typologies"]["value"] == [
        "research"]
    with pytest.raises(workspace.WorkspaceError, match="wi-ghost: no store of demo holds it"):
        workspace.resolve(brain, projects.get("demo", brain), item="wi-ghost")


def test_no_stage_reads_as_build_and_no_typology_is_the_core_with_the_rule_before_the_catalog(brain):
    (brain / "projects.yaml").write_text("demo:\n  root: .\n", encoding="utf-8")
    doc = workspace.resolve(brain, projects.get("demo", brain))
    assert doc["stage"] == {"value": "build",
                            "from": "no lifecycle.stage declared: reads as build (today's behaviour)"}
    assert doc["typologies"]["value"] == [] and doc["profile"]["value"] is None
    assert _ids(doc["packs"]) == ["core", "tools", "lab"]       # no typology pack without a typology
    assert "no typology declared: the rule before the catalog" in _from(doc["done"])["pr"]
    assert doc["data_class"]["value"] is None


def test_an_unknown_typology_turns_on_no_pack_but_keeps_the_rule_before_the_catalog(brain):
    (brain / "projects.yaml").write_text("demo:\n  root: .\n  lifecycle: {typologies: [strategy-x]}\n",
                                         encoding="utf-8")
    doc = workspace.resolve(brain, projects.get("demo", brain))
    assert _ids(doc["packs"]) == ["core", "tools", "lab"] and doc["guards"] == []   # software is not turned on
    assert any("strategy-x not in the typology catalog: no pack follows it" in n for n in doc["notes"])
    assert not any("is taken for demo" in n for n in doc["notes"])   # a workspace of no known kind: no noise
    assert "pr" in _ids(doc["done"])                                 # the definition of done keeps DONE-1


def test_a_moved_source_resolves_again_and_a_failed_write_leaves_no_temp_file(brain, monkeypatch):
    p = projects.get("demo", brain)
    assert workspace.cached(brain, p)[1] == "resolved"
    moved = brain / "neutral"
    (brain / "source").rename(moved)
    (brain / "config.json").write_text('{"v": 1, "source": "neutral"}', encoding="utf-8")
    doc, how = workspace.cached(brain, p)
    assert how == "resolved" and all("/neutral/rules/" in r["path"] for r in doc["rules"])

    def refused(src, dst):
        raise PermissionError("held by a reader")
    monkeypatch.setattr(workspace.os, "replace", refused)
    assert workspace.cached(brain, p, refresh=True)[1] == "resolved, not cached"
    assert [f.name for f in workspace.cache_dir().iterdir()] == ["demo.json"]


def test_a_broken_catalog_is_one_line_never_a_traceback(brain, monkeypatch, capsys):
    from brain import typologies

    def broken(cfg=None):
        raise typologies.CatalogError("typologies.yaml: not readable")
    monkeypatch.setattr(typologies, "load", broken)
    assert cli.main(["--root", str(brain), "workspace", "explain", "--project", "demo", "--refresh", "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["error"] == "typologies.yaml: not readable (reinstall the engine)"


def test_an_undeclared_project_resolves_to_today_s_session(brain, tmp_path):
    elsewhere = tmp_path / "loose"
    elsewhere.mkdir()
    p = projects.for_root(elsewhere)
    assert not p.registered
    doc = workspace.resolve(brain, p)
    assert schema.validate("workspace", doc, schema.STRICT) == ([], [])
    assert doc["registered"] is False and doc["stage"]["value"] == "build" and doc["typologies"]["value"] == []
    assert _ids(doc["packs"]) == ["core", "tools"]               # the core and the packs for every project
    assert any("not in the registry: today's session" in n for n in doc["notes"])
    assert doc["folder"]["from"] == "the session's folder"


def test_an_unknown_agent_is_a_parity_gap_never_other_content(brain):
    p = projects.get("demo", brain)
    claude, cursor = workspace.resolve(brain, p), workspace.resolve(brain, p, agent="vim-bot")
    assert "parity gap" in cursor["agent"]["from"] and cursor["agent"]["value"] == "vim-bot"
    assert cursor["packs"] == claude["packs"] and cursor["rules"] == claude["rules"]
    assert cursor["inputs_hash"] != claude["inputs_hash"]


def test_the_cache_is_reused_while_its_inputs_hold_and_rebuilt_when_one_changes(brain):
    p = projects.get("demo", brain)
    doc, how = workspace.cached(brain, p)
    f = workspace.cache_file("demo")
    assert how == "resolved" and f.is_file() and json.loads(f.read_text(encoding="utf-8")) == doc
    assert f.parent == workspace.cache_dir() and f.name == "demo.json"
    assert workspace.cached(brain, p)[1] == "cache"
    assert workspace.cached(brain, p, refresh=True)[1] == "resolved"
    # a changed input (the packs file, the registry entry) resolves again
    (brain / "source" / "packs.yaml").write_text(PACKS.replace("[notebook]", "[notebook, chart]"), encoding="utf-8")
    doc2, how = workspace.cached(brain, p)
    assert how == "resolved" and _ids(doc2["mcp"]) == ["notebook", "chart"]
    (brain / "projects.yaml").write_text("demo:\n  root: .\n", encoding="utf-8")
    doc3, how = workspace.cached(brain, projects.get("demo", brain))
    assert how == "resolved" and doc3["stage"]["value"] == "build"
    # a cache of another v, or unreadable, is never read
    f.write_text(json.dumps({**doc3, "v": 2}), encoding="utf-8")
    assert workspace.read_cache(f) is None and workspace.cached(brain, projects.get("demo", brain))[1] == "resolved"
    f.write_text("{not json", encoding="utf-8")
    assert workspace.read_cache(f) is None
    assert workspace.cache_file("Demo X", "wi-a/b").name == "demo-x--wi-a-b.json"


def test_brain_workspace_explain_text_and_json(brain, capsys, monkeypatch):
    monkeypatch.chdir(brain)
    assert cli.main(["--root", str(brain), "workspace", "explain", "--project", "demo"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0] == "workspace: demo · cli · launch · packs core, software, tools, lab"
    assert "stage: launch  <- projects.yaml lifecycle.stage" in out
    assert "  branches  <- pack software" in out and "(resolved: " in out
    assert cli.main(["--root", str(brain), "--project", "demo", "workspace", "explain", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert schema.validate("workspace", doc, schema.STRICT) == ([], []) and doc["project"] == "demo"
    assert cli.main(["--root", str(brain), "workspace", "explain", "--project", "demo", "--item", "wi-ghost",
                     "--json"]) == 2
    assert "wi-ghost: no store of demo holds it" in json.loads(capsys.readouterr().out)["error"]
    assert cli.main(["--root", str(brain), "workspace", "explain", "--project", "demo", "--item", "wi-ghost"]) == 2
    assert capsys.readouterr().out.startswith("brain workspace explain: wi-ghost")


def test_the_banner_names_the_class_floor_and_review_when_given():
    doc = json.loads((FIXTURES / "newer.json").read_text(encoding="utf-8"))
    assert workspace.banner(doc) == ("workspace: lab (wi-study) · research · build · packs core, research · "
                                     "class floor strategic · review one skeptic")


# --- the contract ---------------------------------------------------------------------------------------------------

def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _closed(s, where="workspace") -> list[str]:
    out = [where] if isinstance(s, dict) and s.get("additionalProperties") is False else []
    if isinstance(s, dict):
        for k, v in s.items():
            if isinstance(v, dict):
                out += _closed(v, f"{where}.{k}")
    return out


def test_the_schema_declares_the_contract_and_stays_open():
    s = schema.load("workspace")
    assert schema.known_v("workspace") == workspace.V == 1
    assert schema.unsupported(s) == []
    assert set(s["required"]) == {"v", "cut", "project", "registered", "item", "engine", "inputs_hash", "notes",
                                  *workspace.SCALAR_PARTS, *workspace.LIST_PARTS}
    assert _closed(s) == []          # a reader's tolerance: an unknown key is allowed everywhere


@pytest.mark.parametrize("name", ["older.json", "newer.json"])
def test_the_fixtures_follow_the_schema_strict(name):
    assert schema.validate("workspace", _load(name), schema.STRICT) == ([], [])


def test_a_higher_v_is_refused_and_a_reader_ignores_an_unknown_key():
    errors, _ = schema.validate("workspace", {**_load("older.json"), "v": 2})
    assert len(errors) == 1 and "v2 is written by brain >" in errors[0]
    newer = {**_load("newer.json"), "ancestors": [{"id": "lab-group", "from": "parent:"}]}
    assert schema.validate("workspace", newer, schema.STRICT) == ([], [])   # an open schema: allowed, ignored
    assert workspace.banner(newer).startswith("workspace: lab (wi-study)")
