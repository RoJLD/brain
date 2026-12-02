"""Project lineage (wi-brain-project-lineage, spec-brain-project-ids ID-2): a registry entry's ``lineage`` says where
a project went, event by event; a merged tombstone resolves to the project it was merged into; brain sync turns the
registry and the scope tree into Project nodes whose edges carry the lineage. Fictitious names only."""

import json
import shutil

import pytest

from brain import cli, config, projectids, projectnodes, projects, schema, scopes
from brain.commands import _stores

LAB = ("alpha: {root: .}\norchard: {root: ../orchard, title: The orchard, aliases: [grove]}\n"
       "old-lab: {title: a lab merged into orchard, status: merged, aliases: [lab], parent: orchard,\n"
       "  repos: [{path: ../lab-code, name: lab-code}],\n"
       "  lineage: [{merged_into: orchard, at: 2026-12-03, adr: adr-2026-10-30-x}]}\n")


@pytest.fixture
def brain(tmp_path, monkeypatch, store):
    """A brain at tmp_path/root (alpha, its own root; its store the conftest's), orchard beside it; config.json; a
    writer of the registry."""
    root = store.parent.parent
    shutil.copytree(store, tmp_path / "orchard" / "notes" / "graph")
    (root / config.FILE).write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(root / config.FILE))
    monkeypatch.setenv("BRAIN_PROJECTS", str(root / "projects.yaml"))
    for var in ("BRAIN_SCOPES", "BRAIN_STRICT", "CI"):
        monkeypatch.delenv(var, raising=False)

    def registry(text: str) -> None:
        (root / "projects.yaml").write_text(text, encoding="utf-8")

    registry(LAB)
    registry.root = root
    registry.store = store
    return registry


def _check(root):
    return projects.check(root) + scopes.check(root)[0], scopes.check(root)[1]


def _opt_in(store, edges=("spans", "merged_into", "split_from", "became")):
    """The store's schema declares the Project type, its statuses and the lineage's edge types."""
    f = store / "schema.yaml"
    text = f.read_text(encoding="utf-8")
    text = text.replace("node_types: [ADR,", "node_types: [Project, Repo, ADR,", 1)
    text = text.replace("edge_types: [decided_by,", f"edge_types: [{', '.join(edges)}, decided_by,", 1)
    text = text.replace("statuses: [active,", "statuses: [active, merged, split, became-process,", 1)
    f.write_text(text, encoding="utf-8")


# --- the key, read and checked ---

def test_the_lineage_key_is_documented_and_reads_its_events(brain, capsys):
    assert "lineage" in projects.KEYS
    assert cli.main(["projects", "--keys"]) == 0
    out = capsys.readouterr().out
    assert "merged_into" in out and "split_from" in out and "became" in out
    entry = projects.raw()["old-lab"]
    assert projectids.lineage(entry) == [{"merged_into": "orchard", "at": "2026-12-03", "adr": "adr-2026-10-30-x"}]
    assert projectids.fate(entry) == "merged into orchard on 2026-12-03 (adr-2026-10-30-x)"
    assert _check(brain.root) == ([], [])


def test_a_registry_without_lineage_reads_as_before(brain):
    """The registry as 0.8.0 wrote it: no lineage; a merged tombstone without one is a warning, never an error."""
    brain("alpha: {root: .}\norchard: {root: ../orchard}\nold-lab: {status: merged}\n")
    errors, warnings = _check(brain.root)
    assert errors == []
    assert any("old-lab: a tombstone merged with no lineage" in w for w in warnings), warnings
    with pytest.raises(SystemExit, match=r"'old-lab' is a tombstone \(status merged\)"):
        projects.get("old-lab")   # nothing to follow: refused as before


@pytest.mark.parametrize("lineage, needle", [
    ("[{merged_into: nowhere, at: 2026-12-03}]", "merged_into 'nowhere' is no project of the registry"),
    ("[{merged_into: grove, at: 2026-12-03}]", "merged_into 'grove' is no project of the registry"),   # an alias
    ("[{merged_into: old-lab, at: 2026-12-03}]", "merged_into 'old-lab' is its own id"),
    ("[{merged_into: orchard}]", "at is the event's date"),
    ("[{merged_into: orchard, at: tomorrow}]", "at is the event's date"),
    ("[{merged_into: orchard, split_from: alpha, at: 2026-12-03}]", "one kind per event"),
    ("[{became: orchard, at: 2026-12-03}]", "became on a project whose status is merged"),
    ("[{split_into: orchard, at: 2026-12-03}]", "split_into is a list"),
    ("[{merged_into: orchard, at: 2026-12-03, adr: 7}]", "adr is the id of the decision"),
    ("merged_into", "lineage is a list of events"),
])
def test_check_refuses_a_malformed_event(brain, lineage, needle):
    brain(f"alpha: {{root: .}}\norchard: {{root: ../orchard}}\nold-lab: {{status: merged, lineage: {lineage}}}\n")
    errors, _ = _check(brain.root)
    assert any(needle in e for e in errors), errors


def test_an_active_project_may_hold_its_split(brain):
    """The original of a split keeps its id and says split_into; the new project says split_from; one side alone is
    a warning."""
    brain("alpha: {root: .}\norchard: {root: ../orchard, lineage: [{split_into: [seeds], at: 2026-12-03}]}\n"
          "seeds: {root: ../seeds, lineage: [{split_from: orchard, at: 2026-12-03}]}\n")
    assert _check(brain.root) == ([], [])
    brain("alpha: {root: .}\norchard: {root: ../orchard, lineage: [{split_into: [seeds], at: 2026-12-03}]}\n"
          "seeds: {root: ../seeds}\n")
    errors, warnings = _check(brain.root)
    assert errors == [] and any("split into seeds, while seeds says no split_from orchard" in w for w in warnings)
    brain("alpha: {root: .}\norchard: {root: ../orchard, lineage: [{merged_into: alpha, at: 2026-12-03}]}\n")
    assert any("merged_into on a project whose status is active" in e for e in _check(brain.root)[0])


def test_a_newer_brains_lineage_is_a_note_in_read_mode_an_error_in_strict(brain, capsys, monkeypatch):
    brain("alpha: {root: .}\norchard: {root: ../orchard}\n"
          "old-lab: {status: merged, lineage: {merged_into: orchard, at: 2026-12-03, by: someone}}\n")
    assert _check(brain.root)[0] == []
    err = capsys.readouterr().err
    assert "lineage is a list of events, not one mapping" in err and "unknown key(s) by" in err
    assert projectids.merged_into(projects.raw()["old-lab"]) == "orchard"   # the mapping read as one event
    monkeypatch.setenv("BRAIN_STRICT", "1")
    assert schema.mode() == schema.STRICT
    errors = _check(brain.root)[0]
    assert any("not one mapping" in e for e in errors) and any("unknown key(s) by" in e for e in errors)


def test_a_merge_chain_that_loops_is_refused(brain):
    brain("alpha: {root: .}\na-one: {status: merged, lineage: [{merged_into: a-two, at: 2026-12-03}]}\n"
          "a-two: {status: merged, lineage: [{merged_into: a-one, at: 2026-12-03}]}\n")
    errors, _ = _check(brain.root)
    assert any("merged_into loops (a-one -> a-two -> a-one)" in e for e in errors), errors
    assert len([e for e in errors if "merged_into loops" in e]) == 1   # one loop, one error


def test_a_mount_or_a_notes_home_is_never_read_for_lineage(brain):
    brain("alpha: {root: .}\nnotes: {kind: knowledge, root: ../notes, lineage: [{merged_into: nowhere}]}\n")
    errors, _ = _check(brain.root)
    assert not [e for e in errors if "lineage event" in e], errors   # its unknown key is brain.projects' to refuse


# --- --project on a tombstone ---

def test_project_on_a_merged_tombstone_runs_as_its_target_with_a_notice(brain, capsys):
    assert cli.main(["projects", "--project", "old-lab", "--json"]) == 0
    got = capsys.readouterr()
    assert [d["name"] for d in json.loads(got.out)["projects"]] == ["orchard"]
    assert "'old-lab' was merged into 'orchard'" in got.err and "running as orchard" in got.err
    assert projects.get("lab").name == "orchard"   # its alias too: alias, then the merge
    assert "'lab' is an alias of 'old-lab'" in capsys.readouterr().err


def test_a_merge_chain_is_followed_and_other_fates_are_refused_naming_them(brain, capsys):
    brain("alpha: {root: .}\norchard: {root: ../orchard}\n"
          "old-lab: {status: merged, lineage: [{merged_into: mid-lab, at: 2026-12-01}]}\n"
          "mid-lab: {status: merged, lineage: [{merged_into: orchard, at: 2026-12-03}]}\n"
          "big-lab: {status: split, lineage: [{split_into: [orchard, alpha], at: 2026-12-03}]}\n"
          "ops-lab: {status: became-process, lineage: [{became: the weekly audit, at: 2026-12-03}]}\n")
    assert projects.get("old-lab").name == "orchard"
    assert "'old-lab' was merged into 'mid-lab' then 'orchard'" in capsys.readouterr().err
    with pytest.raises(SystemExit, match=r"status split: split into orchard, alpha on 2026-12-03"):
        projects.get("big-lab")
    with pytest.raises(SystemExit, match=r"status became-process: became the weekly audit"):
        projects.get("ops-lab")
    for d in projects.describe_tombstones():
        assert d["fate"]   # brain projects shows each one's fate
    assert cli.main(["projects"]) == 0
    assert "fate" in capsys.readouterr().out


# --- private stays private: a tombstone's repos ---

def test_a_retired_private_projects_repo_names_stay_denied_and_unguarded(brain, tmp_path):
    tree = ("v: 1\nscopes:\n  acme: {type: company, title: ACME SA, classes: {floor: private}}\n")
    (brain.root / scopes.FILE).write_text(tree, encoding="utf-8")
    brain(LAB.replace("parent: orchard", "parent: acme"))
    data = {"v": 1, "identity": {"owner": "Ada"},
            "public": {"deny": {"people": ["Ada"]}, "derive": ["projects"], "deny_from_tree": True}}
    (brain.root / config.FILE).write_text(json.dumps(data), encoding="utf-8")
    cfg = config.load(brain.root)
    brain(LAB.replace("parent: orchard", "parent: acme").replace("path: ../lab-code", "path: ../Lab-Folder"))
    assert {"lab-code", "Lab-Folder"} <= set(scopes.private_terms(cfg))   # its name and its folder, as repos_of
    from brain import denylist
    assert {"lab-code", "Lab-Folder"} <= set(denylist._projects(cfg))
    assert not any(p.name == "old-lab" for p in projects.guarded())   # names, never a path a guard protects
    assert projectids.tombstone_repo_names({"repos": ["../x/Other-Code/", {"path": "y", "name": "named"}, 3]}) == \
        ["Other-Code", "named"]


# --- the Project nodes ---

def test_no_project_nodes_without_the_type_in_the_schema(brain):
    p = projects.get("alpha")
    assert not projectnodes.applies(p, brain.store)


def test_brain_sync_writes_the_project_nodes_with_their_lineage(brain, capsys):
    _opt_in(brain.store)
    (brain.store / "nodes" / "code.yaml").write_text("- {id: repo-lab-code, type: Repo, status: active, title: lab}\n",
                                                     encoding="utf-8")
    (brain.root / scopes.FILE).write_text("v: 1\nscopes:\n  pro: {type: sphere, title: Professional}\n",
                                          encoding="utf-8")
    brain(LAB.replace("orchard: {root: ../orchard,", "orchard: {root: ../orchard, parent: pro,")
          + "seeds: {root: ../seeds, lineage: [{split_from: orchard, at: 2026-12-04}]}\n"
          + "ops-lab: {status: became-process, lineage: [{became: weekly-audit, at: 2026-12-05}]}\n")
    p = projects.get("alpha")
    assert projectnodes.applies(p, brain.store)
    nodes, edges = projectnodes.derive(brain.root, brain.store)
    by = {n["id"]: n for n in nodes}
    assert set(by) == {"project-alpha", "project-orchard", "project-old-lab", "project-seeds", "project-ops-lab",
                       "project-pro"}
    assert by["project-old-lab"]["status"] == "merged" and by["project-old-lab"]["props"]["kind"] == "tombstone"
    assert by["project-old-lab"]["props"]["fate"].startswith("merged into orchard")
    assert by["project-pro"]["props"] == {"kind": "container", "scope_type": "sphere"}
    assert by["project-ops-lab"]["props"]["became"] == "weekly-audit"   # no such node: a prop, never a dangling edge
    got = {(e["from"], e["to"], e["type"]) for e in edges}
    # old-lab's parent is the project it merged into: one edge per pair, the lineage's
    assert got == {("project-orchard", "project-pro", "part_of"),
                   ("project-old-lab", "project-orchard", "merged_into"),
                   ("project-old-lab", "repo-lab-code", "spans"),
                   ("project-old-lab", "adr-2026-10-30-x", "decided_by"),
                   ("project-seeds", "project-orchard", "split_from")}
    assert projectnodes.stale(brain.root, brain.store) == ["nodes/_generated_projects.yaml",
                                                            "edges/_generated_projects.yaml"]
    assert projectnodes.write(brain.root, brain.store) == (6, 5)
    assert projectnodes.stale(brain.root, brain.store) == []
    text = (brain.store / "nodes" / projectnodes.GENERATED).read_text(encoding="utf-8")
    assert text.startswith("# GENERATED by `brain sync` (brain.projectnodes)")
    from brain import graph
    assert graph.node_index(brain.store)["project-old-lab"][1]["status"] == "merged"   # the store reads them back
    for anchor in ("notes/decisions.md", "docs/x.md"):   # the fixture's own nodes' anchors
        (brain.root / anchor).parent.mkdir(parents=True, exist_ok=True)
        (brain.root / anchor).write_text("# x\n\n## 2026-10-30 — X\n", encoding="utf-8")
    capsys.readouterr()
    assert graph.research_graph(brain.root, brain.store, "check") == 0, capsys.readouterr()   # the graph's own check


def test_brain_sync_and_check_run_the_projects_graph(brain, capsys, monkeypatch):
    """brain sync writes the files (said in a line), brain check says they are stale once the registry moves."""
    from brain import graph
    _opt_in(brain.store)
    monkeypatch.setattr(graph, "research_graph", lambda root, store, *a: 0)
    assert _stores._graph_views(type("A", (), {"project": "alpha", "root": None, "store": None})(), brain.root,
                                brain.store) == 0
    assert "projects graph: 3 node(s)" in capsys.readouterr().out
    assert projectnodes.stale(brain.root, brain.store) == []
    brain(LAB + "seeds: {root: ../seeds}\n")
    assert projectnodes.stale(brain.root, brain.store) == ["nodes/_generated_projects.yaml"]


def test_a_newer_brains_status_is_an_archived_node(brain):
    """A tombstone status this engine does not know (a note) never writes a node status the schema refuses."""
    _opt_in(brain.store)
    brain(LAB + "later: {status: frozen-solid}\n")
    by = {n["id"]: n for n in projectnodes.derive(brain.root, brain.store)[0]}
    assert by["project-later"]["status"] == "archived"
    assert by["project-later"]["props"]["status_declared"] == "frozen-solid"


def test_only_the_declared_edge_types_are_written(brain):
    _opt_in(brain.store, edges=("spans",))
    _, edges = projectnodes.derive(brain.root, brain.store)
    assert {e["type"] for e in edges} <= {"spans", "part_of", "decided_by"}
    assert not [e for e in edges if e["type"] == "merged_into"]


