"""Setting nodes (wi-brain-config-key-nodes; spec-brain-decision-premises 5 (d) 3, 7.3 and 11): brain sync writes one
node per key of config.json and permissions.yaml, decided_by the ADRs of the change that last set it; the id follows
the key, a renamed key keeps its edges; brain impact --diff lists the settings a change sets. Fictitious names."""

import json

import pytest

from brain import cli, graph, migrations, projects, settingnodes
from brain.commands import _stores
from conftest import git_init, run_git

SETTING_SCHEMA = ("node_types: [ADR, Setting, WorkItem]\nedge_types: [decided_by, rests_on, revisit_when, affects]\n"
                  "statuses: [active, todo]\nstatus_by_type:\n  ADR: [active]\n  Setting: [active]\n")


def _adr(date: str, title: str, body: str) -> str:
    return f"\n## {date} — {title}\n\n{body}\n"


def _adr_node(date: str, title: str) -> str:
    slug = settingnodes._SLUG.sub("-", title.lower()).strip("-")
    return (f"- {{id: adr-{date}-{slug}, type: ADR, status: active, title: \"{title}\", "
            f"anchor: \"notes/decisions.md#{date}-{slug}\"}}\n")


@pytest.fixture
def lab(tmp_path, monkeypatch):
    """A brain repo (project alpha) whose store declares Setting: config.json and its ADR on main."""
    root = git_init(tmp_path / "alpha")
    store = root / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(SETTING_SCHEMA, encoding="utf-8")
    (store / "edges.yaml").write_text("", encoding="utf-8")
    (store / "nodes" / "_generated_decisions.yaml").write_text(
        _adr_node("2026-10-30", "Pin the engine") + _adr_node("2026-11-01", "Strict views")
        + _adr_node("2026-11-01", "Something else"), encoding="utf-8")
    (root / "config.json").write_text(json.dumps({"v": 1, "engine": {"pin": "v1.0.0"}}), encoding="utf-8")
    (root / "notes" / "decisions.md").write_text(
        "# Decisions\n" + _adr("2026-10-30", "Pin the engine", "The config's engine.pin moves to v1.0.0."),
        encoding="utf-8")
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", "pin")
    reg = tmp_path / "projects.yaml"
    reg.write_text(f"alpha:\n  root: {root.as_posix()}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    lab = type("Lab", (), {})()
    lab.root, lab.store = root, store
    return lab


def _by(nodes):
    return {n["id"]: n for n in nodes}


def _edges(edges):
    return {(e["from"], e["to"]) for e in edges}


# --- ids ---

@pytest.mark.parametrize("parts", [("engine", "pin"), ("never", "web.fetch", "why"), ("map", "a:b c", "x"),
                                   ("m", "é%", "z"), ("profiles", "lab-1_x")])
def test_an_id_reads_back_to_its_key_path(parts):
    nid = settingnodes.node_id("alpha", "config", parts)
    assert nid.startswith("cfg:alpha:config:") and nid.count(":") == 3
    assert settingnodes.parse_id(nid) == ("alpha", "config", parts)


def test_a_part_with_another_character_is_percent_encoded():
    assert settingnodes.part("web.fetch") == "web%2Efetch"
    assert settingnodes.part("a:b") == "a%3Ab" and settingnodes.part("é") == "%C3%A9"
    assert settingnodes.parse_id("adr-2026-10-30-x") is None and settingnodes.parse_id("cfg:alpha:config") is None


# --- the keys ---

def test_every_schema_key_is_a_setting_set_or_default():
    keys = {k.dotted: k for k in settingnodes.keys_of("config", {"v": 1, "engine": {"pin": "v1.0.0"}})}
    assert keys["engine.pin"].value == "v1.0.0"
    assert keys["views.strict"].value is settingnodes.MISSING   # a default: a node all the same
    assert keys["registry"].default == "projects.yaml"           # brain.config's DEFAULTS
    held = {k.dotted for k in settingnodes.keys_of("config", {"v": 1, "engine": {"pin": "v1"}}, defaults=False)}
    assert held == {"v", "engine", "engine.pin"}


def test_a_masked_key_shows_masked_and_lists_no_entry():
    data = {"v": 1, "identity": {"owner": "Ada"}, "secrets": {"api-token": {"env": "TOKEN"}},
            "public": {"repos": ["acme/x"]}}
    keys = {k.dotted: k for k in settingnodes.keys_of("config", data)}
    assert settingnodes.shown("config", keys["identity.owner"]) == {"value": "<masked>"}
    assert settingnodes.shown("config", keys["public.repos"]) == {"value": "<masked>"}
    assert "secrets" in keys and not [k for k in keys if k.startswith("secrets.")]


def test_map_entries_and_values_as_the_nodes_show_them():
    data = {"v": 1, "never": {"web.fetch": {"why": "a \"quoted\" line\nwith 100% and $HOME", "find": ["x"] * 30}}}
    keys = {k.dotted: k for k in settingnodes.keys_of("permissions", data)}
    assert settingnodes.shown("permissions", keys["never.web.fetch.why"])["value"].startswith("a \"quoted\"")
    assert settingnodes.shown("permissions", keys["never.web.fetch.find"]) == {"items": 30}
    assert settingnodes.shown("permissions", keys["never.web.fetch"]) == {}   # an object: its keys are nodes
    assert "profiles" in keys and settingnodes.shown("permissions", keys["profiles"]) == {}


# --- the nodes and their decided_by ---

def test_a_store_without_the_type_holds_no_setting(lab):
    (lab.store / "schema.yaml").write_text(SETTING_SCHEMA.replace("Setting, ", ""), encoding="utf-8")
    assert not settingnodes.applies(projects.get("alpha"), lab.store)


def test_the_nodes_carry_key_file_source_and_value(lab):
    assert settingnodes.applies(projects.get("alpha"), lab.store)
    nodes, edges, moved = settingnodes.derive(lab.root, lab.store, "alpha")
    by = _by(nodes)
    pin = by["cfg:alpha:config:engine.pin"]
    assert (pin["type"], pin["status"], pin["title"]) == ("Setting", "active", "config.json engine.pin")
    assert pin["props"] == {"key": "engine.pin", "file": "config.json", "source": "config.json", "value": "v1.0.0"}
    assert by["cfg:alpha:config:views.strict"]["props"]["source"] == "default"
    assert not [n for n in nodes if ":permissions:" in n["id"]]   # no permissions.yaml: no node of it
    assert ("cfg:alpha:config:engine.pin", "adr-2026-10-30-pin-the-engine") in _edges(edges) and moved == {}


def test_decided_by_is_the_same_on_a_branch_and_after_its_merge(lab):
    run_git(lab.root, "checkout", "-q", "-b", "strict")
    (lab.root / "config.json").write_text(json.dumps({"v": 1, "engine": {"pin": "v1.0.0"}, "views": {"strict": True}}),
                                          encoding="utf-8")
    run_git(lab.root, "commit", "-qam", "strict views, no ADR yet")
    log = lab.root / "notes" / "decisions.md"
    log.write_text(log.read_text(encoding="utf-8") + _adr("2026-11-01", "Strict views", "`views.strict` is on.")
                   + _adr("2026-11-01", "Something else", "Not about a setting."), encoding="utf-8")
    run_git(lab.root, "commit", "-qam", "the ADRs")
    on_branch = settingnodes.render(*settingnodes.derive(lab.root, lab.store, "alpha")[:2])
    edges = _edges(settingnodes.derive(lab.root, lab.store, "alpha")[1])
    # the branch is one change from its merge base: its ADR that names the key, not the other one
    assert ("cfg:alpha:config:views.strict", "adr-2026-11-01-strict-views") in edges
    assert ("cfg:alpha:config:views.strict", "adr-2026-11-01-something-else") not in edges
    assert ("cfg:alpha:config:views", "adr-2026-11-01-strict-views") in edges   # the parent changed with it
    assert ("cfg:alpha:config:engine.pin", "adr-2026-10-30-pin-the-engine") in edges
    run_git(lab.root, "checkout", "-q", "main")
    run_git(lab.root, "merge", "-q", "--no-ff", "-m", "Merge pull request #1 from strict", "strict")
    assert settingnodes.render(*settingnodes.derive(lab.root, lab.store, "alpha")[:2]) == on_branch


def test_a_change_with_no_adr_decides_nothing_and_the_working_tree_counts(lab):
    (lab.root / "config.json").write_text(json.dumps({"v": 1, "engine": {"pin": "v2.0.0"}}), encoding="utf-8")
    nodes, edges, _ = settingnodes.derive(lab.root, lab.store, "alpha")
    assert _by(nodes)["cfg:alpha:config:engine.pin"]["props"]["value"] == "v2.0.0"
    assert not [e for e in edges if e["from"] == "cfg:alpha:config:engine.pin"]


def test_outside_git_the_nodes_have_no_edge(tmp_path, lab):
    import shutil
    plain = tmp_path / "plain"
    shutil.copytree(lab.root, plain, ignore=shutil.ignore_patterns(".git"))
    nodes, edges, _ = settingnodes.derive(plain, plain / "notes" / "graph", "alpha")
    assert nodes and edges == []


def test_an_unreadable_file_stops_the_write_and_keeps_the_old_one(lab):
    assert settingnodes.write(lab.root, lab.store, "alpha")[0] > 0
    before = (lab.store / "nodes" / settingnodes.GENERATED).read_text(encoding="utf-8")
    (lab.root / "config.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="not readable JSON"):
        settingnodes.write(lab.root, lab.store, "alpha")
    assert (lab.store / "nodes" / settingnodes.GENERATED).read_text(encoding="utf-8") == before


def test_write_then_stale_and_the_store_loads_them(lab, capsys):
    assert settingnodes.stale(lab.root, lab.store, "alpha") == ["nodes/_generated_settings.yaml",
                                                                "edges/_generated_settings.yaml"]
    n, e, moved = settingnodes.write(lab.root, lab.store, "alpha")
    assert n > 100 and e >= 1 and moved == 0
    assert settingnodes.stale(lab.root, lab.store, "alpha") == []
    text = (lab.store / "nodes" / settingnodes.GENERATED).read_text(encoding="utf-8")
    assert text.startswith("# GENERATED by `brain sync` (brain.settingnodes)")
    assert graph.node_index(lab.store)["cfg:alpha:config:engine.pin"][1]["props"]["value"] == "v1.0.0"
    (lab.store / "edges" / "decisions.yaml").write_text(
        "- {from: adr-2026-10-30-pin-the-engine, to: \"cfg:alpha:config:engine.pin\", type: rests_on, "
        "props: {kind: config, holds: v1.0.0}}\n", encoding="utf-8")
    log = lab.root / "notes" / "decisions.md"   # the fixture's other ADR nodes get their headings
    log.write_text(log.read_text(encoding="utf-8") + _adr("2026-11-01", "Strict views", "x")
                   + _adr("2026-11-01", "Something else", "y"), encoding="utf-8")
    capsys.readouterr()
    assert graph.research_graph(lab.root, lab.store, "check") == 0, capsys.readouterr()
    (lab.root / "config.json").write_text(json.dumps({"v": 1, "engine": {"pin": "v1.1.0"}}), encoding="utf-8")
    assert settingnodes.stale(lab.root, lab.store, "alpha") == ["nodes/_generated_settings.yaml",
                                                                "edges/_generated_settings.yaml"]


def test_brain_sync_writes_the_settings_graph(lab, capsys, monkeypatch):
    monkeypatch.setattr(graph, "research_graph", lambda root, store, *a: 0)
    args = type("A", (), {"project": "alpha", "root": None, "store": None})()
    assert _stores._graph_views(args, lab.root, lab.store) == 0
    assert "settings graph: " in capsys.readouterr().out
    assert settingnodes.stale(lab.root, lab.store, "alpha") == []


def test_brain_sync_says_an_unreadable_settings_file(lab, capsys, monkeypatch):
    monkeypatch.setattr(graph, "research_graph", lambda root, store, *a: 0)
    (lab.root / "config.json").write_text("[]", encoding="utf-8")
    args = type("A", (), {"project": "alpha", "root": None, "store": None})()
    assert _stores._graph_views(args, lab.root, lab.store) == 1
    assert "settings graph not written" in capsys.readouterr().err


# --- the rename table ---

def test_the_rename_table_composes_the_chain(monkeypatch):
    monkeypatch.setattr(migrations, "STEPS", {})
    migrations.register(migrations.Step("config", 1, 2, lambda d: d, "x", (("views.old", "views.mid"),)))
    migrations.register(migrations.Step("config", 2, 3, lambda d: d, "y", (("views.mid", "views.strict"),
                                                                           ("a", "b"))))
    migrations.register(migrations.Step("config", 3, 4, lambda d: d, "z", (("b", "a"),)))
    # a key renamed back drops out; the name it had in between maps to it
    assert migrations.renamed("config") == {"views.old": "views.strict", "views.mid": "views.strict", "b": "a"}
    assert migrations.renamed("cockpit") == {}


def test_a_rename_step_moves_the_value_and_its_subtree():
    data = {"views": {"old": {"x": 1}}, "keep": 2}
    migrations.move(data, "views.old", "display.new")
    assert data == {"display": {"new": {"x": 1}}, "keep": 2}
    migrations.move(data, "absent.key", "other")
    assert data == {"display": {"new": {"x": 1}}, "keep": 2}
    with pytest.raises(ValueError, match="holds a value"):
        migrations.move(data, "display.new", "keep.inner")


def test_a_renamed_key_keeps_its_edges(lab, monkeypatch):
    monkeypatch.setattr(settingnodes, "_renames", lambda token: {"engine.old_pin": "engine.pin"} if token == "config"
                        else {})
    old = "cfg:alpha:config:engine.old_pin"
    hand = lab.store / "edges" / "decisions.yaml"
    hand.write_text(f"- {{from: adr-2026-10-30-pin-the-engine, to: \"{old}\", type: rests_on, props: {{kind: config}}}}\n"
                    f"- {{from: wi-x, to: \"{old}x\", type: rests_on}}\n", encoding="utf-8")
    nodes, _, moved = settingnodes.derive(lab.root, lab.store, "alpha")
    assert _by(nodes)["cfg:alpha:config:engine.pin"]["props"]["aliases"] == [old]
    assert moved == {old: "cfg:alpha:config:engine.pin"}
    assert settingnodes.write(lab.root, lab.store, "alpha")[2] == 1
    text = hand.read_text(encoding="utf-8")
    assert "to: \"cfg:alpha:config:engine.pin\"" in text and f"{old}x" in text   # a longer id is not touched


# --- brain impact --diff: the settings entry adapter ---

def test_changes_compare_key_by_key_with_values_as_shown():
    before = {"config": {"v": 1, "engine": {"pin": "v1"}, "identity": {"owner": "Ada"}}, "permissions": None}
    after = {"config": {"v": 1, "engine": {"pin": "v2"}, "identity": {"owner": "Bo"}, "views": {"strict": True}},
             "permissions": settingnodes.MISSING}
    rows = {r["id"]: r for r in settingnodes.changes("alpha", before, after)}
    assert rows["cfg:alpha:config:engine.pin"]["from"] == "v1" and rows["cfg:alpha:config:engine.pin"]["to"] == "v2"
    assert rows["cfg:alpha:config:identity.owner"]["to"] == "<masked>"   # changed, shown masked
    assert rows["cfg:alpha:config:views.strict"]["from"] is None
    assert "cfg:alpha:config:v" not in rows


def test_brain_impact_lists_the_settings_a_change_sets(lab, capsys):
    settingnodes.write(lab.root, lab.store, "alpha")
    (lab.store / "edges" / "decisions.yaml").write_text(
        "- {from: adr-2026-11-01-strict-views, to: \"cfg:alpha:config:engine.pin\", type: rests_on, "
        "props: {kind: config, holds: v1.0.0}}\n", encoding="utf-8")
    run_git(lab.root, "add", "-A")
    run_git(lab.root, "commit", "-qm", "the settings graph")
    run_git(lab.root, "checkout", "-q", "-b", "bump")
    (lab.root / "config.json").write_text(json.dumps({"v": 1, "engine": {"pin": "v2.0.0"}}), encoding="utf-8")
    rc = cli.main(["impact", "--diff", "main", "--repo-dir", str(lab.root), "--json"])
    d = json.loads(capsys.readouterr().out)
    assert rc == 0, d
    rows = {r["id"]: r for r in d["settings"]}
    pin = rows["cfg:alpha:config:engine.pin"]
    assert (pin["from"], pin["to"], pin["decided_by"]) == ("v1.0.0", "v2.0.0", ["adr-2026-10-30-pin-the-engine"])
    assert pin["resting"] == [{"id": "adr-2026-11-01-strict-views", "type": "rests_on", "holds": "v1.0.0"}]
    # the parent object changed only through its key: the key says it; the ADR to re-read, via the setting
    assert list(rows) == ["cfg:alpha:config:engine.pin"]
    assert [(x["id"], x["via"]) for x in d["decisions"]] == [("adr-2026-10-30-pin-the-engine",
                                                              "cfg:alpha:config:engine.pin")]
    assert cli.main(["impact", "--diff", "main", "--repo-dir", str(lab.root)]) == 0
    out = capsys.readouterr().out
    assert "[ ] settings changed (1)" in out and 'cfg:alpha:config:engine.pin: "v1.0.0" -> "v2.0.0"' in out
    assert "rests_on by adr-2026-11-01-strict-views (holds v1.0.0)" in out


def test_the_settings_layer_is_its_own_and_brain_init_declares_it(tmp_path):
    """A layer of its own on top of decisions v2, so a store at decisions v2 takes it with layers add, never an
    upgrade of decisions."""
    from pathlib import Path

    import brain
    from research_graph import layers
    cat = layers.catalogue()
    assert (cat["settings"].version, cat["settings"].requires, list(cat["settings"].node_types)) == \
        (1, ("decisions",), ["Setting"])
    assert cat["decisions"].version == 2 and "Setting" not in cat["decisions"].node_types
    text = (Path(brain.__file__).parent / "templates" / "schemas" / "default.yaml").read_text(encoding="utf-8")
    assert "  settings: [Setting]\n" in text
    store = tmp_path / "graph"   # a store at decisions v2, as the releases before wrote it
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "edges.yaml").write_text("", encoding="utf-8")
    (store / "schema.yaml").write_text(
        "node_types: [ADR, Assumption]\nedge_types: [decided_by, supersedes, rests_on, revisit_when, affects]\n"
        "statuses: [active, superseded, unknown, holds, weakened, broken]\n"
        "layers:\n  decisions: [ADR, Assumption]\n", encoding="utf-8")
    plan = layers.add_plan(store, ["settings"])
    assert not plan.problems, plan.problems
    layers.write(plan)
    assert settingnodes.declares(store)


def test_a_bom_is_read_from_git_or_a_file():
    """Windows PowerShell 5.1 writes config.json with a BOM; brain.config reads it, so do the settings."""
    assert settingnodes.parse("config", "\ufeff" + json.dumps({"v": 1, "engine": {"pin": "v1"}}))["engine"] == \
        {"pin": "v1"}
    assert settingnodes.parse("permissions", "\ufeffv: 1\n") == {"v": 1}


def test_decided_by_when_the_brain_is_a_folder_of_its_repository(tmp_path):
    repo = git_init(tmp_path / "repo")
    root = repo / "brain"
    store = root / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(SETTING_SCHEMA, encoding="utf-8")
    (store / "nodes" / "_generated_decisions.yaml").write_text(_adr_node("2026-10-30", "Pin the engine"),
                                                               encoding="utf-8")
    (root / "config.json").write_text(json.dumps({"v": 1, "engine": {"pin": "v1.0.0"}}), encoding="utf-8")
    (root / "notes" / "decisions.md").write_text("# D\n" + _adr("2026-10-30", "Pin the engine", "engine.pin"),
                                                 encoding="utf-8")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", "pin")
    edges = _edges(settingnodes.derive(root, store, "alpha")[1])
    assert ("cfg:alpha:config:engine.pin", "adr-2026-10-30-pin-the-engine") in edges
