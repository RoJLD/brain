"""The changelog fragments checked against the records' ADR titles (wi-brain-fragment-adr-title-lint,
brain.fragmenttitles): installer/changelog.py check and brain check --public refuse a fragment line that repeats an
ADR's title, of the store or of an open records worktree, with brain.privateids' own matcher."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest
from brain import cli, config, fragmenttitles, guards, notes, privateids, public
from conftest import run_git

PACKAGE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("changelog", PACKAGE / "installer" / "changelog.py")
changelog = importlib.util.module_from_spec(spec)
sys.modules["changelog"] = changelog
spec.loader.exec_module(changelog)

STORE_ADR = "adr-2026-03-04-les-choix-souverains-du-moteur-public"
DRAFT_ADR = "adr-2026-12-11-fragments-are-checked-against-the-records-titles"
NODES = f"""\
- {{id: wi-mine-task, type: WorkItem, status: todo, title: "A task of the engine"}}
- {{id: {STORE_ADR}, type: ADR, status: active, title: "Les choix souverains du moteur public"}}
"""
LOG = "# Decisions\n\n## 2026-03-04 — Les choix souverains du moteur public\n\nWhy.\n"
DRAFT = "\n## 2026-12-11 — Fragments are checked against the records' titles\n\nWhy not.\n"


@pytest.fixture
def ada(tmp_path, monkeypatch, make_repo):
    """Ada's brain, a git checkout (its project mine: the brain and the public engine acme/engine), a records worktree
    of it where an ADR not merged yet is written, and a checkout of the engine with its fragments' folder."""
    brain = make_repo("ada-brain", {
        "notes/graph/schema.yaml": "owner: Ada\nnode_types: [WorkItem, ADR]\n",
        "notes/graph/nodes/work.yaml": NODES,
        "notes/decisions.md": LOG,
        "projects.yaml": "mine: {root: ., repos: [., ../engine]}\n",
        config.FILE: json.dumps({"v": 1, "identity": {"owner": "Ada"},
                                 "public": {"repos": ["acme/engine"], "derive": []}}),
    })
    records = tmp_path / "records"
    run_git(brain, "worktree", "add", "-q", "-b", "records", str(records))
    (records / "notes" / "decisions.md").write_text(LOG + DRAFT, encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(brain / config.FILE))
    monkeypatch.setenv("BRAIN_PROJECTS", str(brain / "projects.yaml"))
    monkeypatch.delenv(guards.ALLOW_ENV, raising=False)
    monkeypatch.setattr(guards, "gitleaks", lambda repo: None)
    engine = make_repo("engine", {"README.md": "# engine\n", "packages/brain/changes/README.md": "How to.\n",
                                  "changes/README.md": "How to.\n"})
    run_git(engine, "remote", "add", "origin", "https://github.com/acme/engine.git")
    return engine


def _frag(engine, text, name="wi-mine-task"):
    f = engine / "packages" / "brain" / "changes" / f"{name}.md"
    f.write_text(f"section: Changes\n\n{text}\n", encoding="utf-8")
    run_git(engine, "add", "-A")   # the public check reads the tracked files
    return f


def test_a_fragment_repeating_a_private_adr_title_is_refused_and_named(ada):
    _frag(ada, "- Les choix souverains du moteur public, at last (`wi-mine-task`).")
    assert changelog.check(ada) == [
        f"packages/brain/changes/wi-mine-task.md:3: the title of the private ADR {STORE_ADR}: reword the line "
        "(brain check --public refuses it in the public repo)"]


def test_a_reworded_fragment_passes(ada):
    _frag(ada, "- The engine's own choices are recorded (`wi-mine-task`).")
    notes_: list[str] = []
    assert changelog.check(ada, notes_) == [] and notes_ == []


def test_an_adr_of_an_open_records_worktree_is_refused_by_both_checks(ada, capsys):
    """The case of 2026-12-11: the ADR is written in a records worktree whose PR merges after the engine's; the
    fragment is refused before the records merge, by the changelog check and by brain check --public."""
    _frag(ada, "- Fragments are checked against the records' titles (`wi-mine-task`).")
    records = (ada.parent / "records").resolve()
    (problem,) = changelog.check(ada)
    assert problem.startswith(f"packages/brain/changes/wi-mine-task.md:3: the title of the private ADR {DRAFT_ADR} "
                              f"(not in the store yet: written in ")
    assert str(records) in problem or records.as_posix() in problem
    assert cli.main(["check", "--public", "--repo", str(ada)]) == 1
    assert f"wi-mine-task.md:3: graph: the title of the private ADR {DRAFT_ADR}" in capsys.readouterr().out
    _frag(ada, "- A fragment's lines meet the decision log first (`wi-mine-task`).")
    assert changelog.check(ada) == []
    assert cli.main(["check", "--public", "--repo", str(ada)]) == 0


def test_the_public_check_reads_the_drafts_in_fragments_only(ada, capsys):
    """Only a fragment is checked against the worktrees' drafts: another file of the engine is the graph check's,
    against the store alone."""
    (ada / "docs").mkdir()
    (ada / "docs" / "x.md").write_text("Fragments are checked against the records' titles.\n", encoding="utf-8")
    run_git(ada, "add", "-A")
    assert cli.main(["check", "--public", "--repo", str(ada)]) == 0
    assert "graph 0" in capsys.readouterr().out


def test_a_fragmented_records_log_is_read_too(ada):
    """A decision log kept as one file per entry (notes/decisions/, research_graph.fragments) in the worktree."""
    folder = ada.parent / "records" / "notes" / "decisions"
    folder.mkdir()
    (folder / "adr-2026-12-12-the-folder-entries-are-read-as-well.md").write_text(
        "---\nformat: 1\nkind: adr\nat: 2026-12-12T09:00:00Z\n---\n\n## 2026-12-12 — The folder entries are read as "
        "well\n\nWhy.\n", encoding="utf-8")
    _frag(ada, "- The folder entries are read as well.")
    (problem,) = changelog.check(ada)
    assert "the title of the private ADR adr-2026-12-12-the-folder-entries-are-read-as-well (not in the store" in problem


def test_a_scientific_decision_is_not_refused(ada):
    """The public check refuses no SDR (brain.privateids indexes the ADR nodes' titles alone): neither does this."""
    brain = ada.parent / "ada-brain"
    (brain / "notes" / "scientific_decisions.md").write_text(
        "# SDR\n\n## 2026-01-02 — Every run uses a frozen seed\n\nWhy.\n", encoding="utf-8")
    (brain / "projects.yaml").write_text("mine: {root: ., repos: [., ../engine], decisions: [notes/decisions.md, "
                                         "notes/scientific_decisions.md]}\n", encoding="utf-8")
    _frag(ada, "- Every run uses a frozen seed now.")
    assert changelog.check(ada) == []


def test_no_fragment_reads_no_records(ada, monkeypatch):
    monkeypatch.setattr(fragmenttitles, "_reach", lambda *a: pytest.fail("the records read with no fragment"))
    assert fragmenttitles.scan(ada) == fragmenttitles.Report()
    assert fragmenttitles.scan(ada, ["docs/x.md"]) == fragmenttitles.Report()


def test_an_adr_id_of_an_open_worktree_is_refused_too(ada):
    _frag(ada, f"- As {DRAFT_ADR} says.")
    problems = changelog.check(ada)   # its id, and its title inside the id's words, as privateids finds them
    assert any(f": the private ADR {DRAFT_ADR} (not in the store yet" in p for p in problems)


def test_no_store_reachable_skips_with_a_note(ada, tmp_path, monkeypatch, capsys):
    """A stranger's clone: no config.json, so no records store; and CI's release-check job, where the brain package
    is not installed. Nothing is refused, a note says why."""
    _frag(ada, "- Les choix souverains du moteur public.")
    monkeypatch.setenv("BRAIN_CONFIG", str(tmp_path / "nowhere" / config.FILE))
    notes_: list[str] = []
    assert changelog.check(ada, notes_) == []
    assert notes_ == [fragmenttitles.SKIPPED + "no config.json found, so no records store is reachable"]
    assert changelog.main(["--repo", str(ada), "check"]) == 0
    assert "changelog: note: the changelog fragments are not checked" in capsys.readouterr().err
    import brain
    monkeypatch.setitem(sys.modules, "brain.fragmenttitles", None)   # an engine older than the check: no module
    monkeypatch.delattr(brain, "fragmenttitles")
    notes_ = []
    assert changelog.check(ada, notes_) == []
    assert notes_ == ["the changelog fragments are not checked against the records' ADR titles: the installed engine "
                      f"predates the check (brain {brain.__version__}), so it is off here until the engine this "
                      "checkout holds is installed"]
    monkeypatch.setitem(sys.modules, "brain", None)   # no brain package at all (CI's release-check job)
    notes_ = []
    assert changelog.check(ada, notes_) == []
    assert notes_ == ["the changelog fragments are not checked against the records' ADR titles: the brain package "
                      "is not installed, so no records store is reachable"]


def test_a_fragment_under_public_allow_passes_both_checks(ada, capsys):
    """public.allow excepts a fragment from both checks alike: the changelog check reads it no more than brain check
    --public (one rule, so the two never disagree about a file)."""
    _frag(ada, "- Les choix souverains du moteur public, and fragments are checked against the records' titles.")
    assert len(changelog.check(ada)) == 2   # the store's ADR and the draft
    f = ada.parent / "ada-brain" / config.FILE
    data = json.loads(f.read_text(encoding="utf-8"))
    data["public"]["allow"] = {"packages/brain/changes/*.md": "quoted on purpose"}
    f.write_text(json.dumps(data), encoding="utf-8")
    assert changelog.check(ada) == []
    assert cli.main(["check", "--public", "--repo", str(ada)]) == 0


def test_history_checks_the_commits_fragment_lines_against_the_drafts(ada, make_repo, capsys):
    """A fragment committed, then reworded in a later commit before the push: the tree is clean, but the commit to
    push still adds the draft's title; --history refuses it, as it refuses the store's ADRs."""
    make_repo.commit(ada, {"packages/brain/changes/wi-mine-task.md":
                           "section: Changes\n\n- Fragments are checked against the records' titles.\n"})
    make_repo.commit(ada, {"packages/brain/changes/wi-mine-task.md": "section: Changes\n\n- Reworded.\n"})
    assert cli.main(["check", "--public", "--repo", str(ada)]) == 0
    capsys.readouterr()
    assert cli.main(["check", "--public", "--repo", str(ada), "--history"]) == 1
    out = capsys.readouterr().out
    assert f"packages/brain/changes/wi-mine-task.md:3: graph: the title of the private ADR {DRAFT_ADR}" in out


def test_a_registry_that_cannot_be_read_skips_with_its_note(ada, monkeypatch):
    _frag(ada, "- Les choix souverains du moteur public.")
    unreadable = privateids.Index(errors=["the personal graph's ids are not checked: the registry cannot be read (x)"])
    monkeypatch.setattr(privateids, "index", lambda root, slug: unreadable)
    rep = fragmenttitles.scan(ada)
    assert not rep.checked and rep.findings == []
    assert rep.notes == [fragmenttitles.SKIPPED + unreadable.errors[0]]


def test_a_brain_without_a_public_repo_skips_with_a_note(ada):
    _frag(ada, "- Les choix souverains du moteur public.")
    cfg = config.load()
    cfg.data["public"]["repos"] = []
    rep = fragmenttitles.scan(ada, cfg=cfg)
    assert not rep.checked and rep.findings == []
    assert rep.notes == [fragmenttitles.SKIPPED + "config.json public.repos names no public repo"]


@pytest.mark.parametrize("line", [
    "LES CHOIX — souverains du moteur public!", "les choix souverains du moteur public", "x les-choix souverains, du "
    "moteur: public", "Les choix souverains du moteur", f"see {STORE_ADR}.md", "wi-mine-task"])
def test_the_matcher_is_the_public_checks_own(ada, line):
    """The fragments' check finds in a line what the public check's graph check finds, for the store's ADRs: the
    same function, brain.privateids.find, on the same index."""
    idx = privateids.index(config.load().root, "acme/engine")
    r = public.Rules([], [], [], [], [], graph=idx)
    graph = [f.what for f in public.scan_lines("packages/brain/changes/x.md", [(1, line)], r) if f.check == "graph"]
    assert fragmenttitles.find(line, idx, fragmenttitles.Drafts()) == privateids.find(line, idx) == graph


def test_the_scan_calls_privateids_find(ada, monkeypatch):
    _frag(ada, "- anything")
    monkeypatch.setattr(privateids, "find", lambda line, idx: ["SPY"] if line == "- anything" and idx else [])
    assert ("packages/brain/changes/wi-mine-task.md", 3, fragmenttitles.reword("SPY")) in \
        fragmenttitles.scan(ada).findings


def test_the_entries_ids_are_research_graph_syncs():
    """entries() numbers a log's ADRs as brain.notes.adr_entries does (a repeat on one day: -1, -2), in linear time."""
    log = ("## 2026-01-01 — Same title\n\nA.\n\n## 2026-01-02 — Same title\n\nB.\n\n## 2026-01-01 — Same title\n\n"
           "C.\n\n## 2026-01-01 — Same, title!\n\nD.\n\n## 2026-01-03 —\n\nE.\n")
    assert fragmenttitles.entries(log) == [(e["id"], e["title"]) for e in notes.adr_entries(log)]
    assert [i for i, _ in fragmenttitles.entries(log)][2:4] == ["adr-2026-01-01-same-title-1",
                                                                 "adr-2026-01-01-same-title-2"]


@pytest.mark.parametrize("path, ok", [("packages/brain/changes/wi-x.md", True), ("changes/wi-x.md", True),
                                      ("packages/brain/changes/README.md", False), ("changes/sub/wi-x.md", False),
                                      ("packages/brain/changes/wi-x.txt", False), ("docs/wi-x.md", False)])
def test_what_is_a_fragment(path, ok):
    assert fragmenttitles.is_fragment(path) is ok
