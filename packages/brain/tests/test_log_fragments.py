"""wi-brain-log-fragments: a journal and a decision log kept as one file per entry once their folder exists
(research_graph.fragments, brain.notes): the writers write a fragment, every reader reads both forms, a version in
each fragment and a rule for an unknown key (docs/formats.md, « A log's fragments »)."""

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import networkx as nx
import pytest
from brain import actions, cli, digest, notes, pins, reads, revisit, targets
from brain.commands import _stores
from research_graph import fragments as frags
from research_graph import sync, validate

from conftest import run_git

JOURNAL = "# Journal\n\n## 2026-12-09 — Old day\n\n- old line\n"
LOG = "# Decisions\n\n## 2026-12-09 — A format\n\n**Context.** c\n\n**Decision.** d\n"


def _logs(tmp_path: Path, fragmented: bool = True) -> tuple[Path, Path]:
    notes_dir = tmp_path / "notes"
    notes_dir.mkdir(parents=True, exist_ok=True)
    j, d = notes_dir / "journal.md", notes_dir / "decisions.md"
    j.write_text(JOURNAL, encoding="utf-8")
    d.write_text(LOG, encoding="utf-8")
    if fragmented:
        (notes_dir / "journal").mkdir()
        (notes_dir / "decisions").mkdir()
    return j, d


# --- the format ---

def test_parse_front_matter_version_unknown_key_and_crlf():
    text = "---\r\nformat: 1\r\nkind: adr\r\nat: 2026-12-10T10:00:00Z\r\nowner: x\r\n---\r\n\r\n## 2026-12-10 — T\r\n"
    meta, body, problems = frags.parse(text)
    assert meta == {"format": "1", "kind": "adr", "at": "2026-12-10T10:00:00Z", "owner": "x"}
    assert body == "## 2026-12-10 — T\n"
    assert problems == ["unknown key 'owner' (kept)"] and all(frags.advisory(p) for p in problems)
    assert frags.parse("# A README\n") is None
    assert frags.parse("---\ntitle: no format\n---\n") is None   # not a fragment: no version
    _, _, newer = frags.parse("---\nformat: 2\nkind: adr\nat: x\n---\n## 2026-12-10 — T\n")
    assert newer and frags.advisory(newer[0]) and "upgrade the engine" in newer[0]
    _, _, bad = frags.parse("---\nformat: one\nkind: memo\n---\n")
    assert bad and not any(frags.advisory(p) for p in bad)


def test_render_round_trips_and_keeps_an_unknown_key():
    meta = {"owner": "x", "at": "2026-12-10T10:00:00Z", "kind": "journal", "format": "1"}
    text = frags.render(meta, "## 2026-12-10 — T\n\n- a")
    assert text.startswith("---\nformat: 1\nkind: journal\nat: 2026-12-10T10:00:00Z\nowner: x\n---\n\n")
    assert frags.parse(text)[0] == meta


def test_the_switch_is_the_folder(tmp_path):
    j, d = _logs(tmp_path, fragmented=False)
    assert not notes.fragmented(j)
    notes.journal_add(j, ["x"], day="2026-12-09")
    assert j.read_text(encoding="utf-8").endswith("- old line\n- x\n")   # the legacy log, as before
    (tmp_path / "notes" / "journal").mkdir()
    assert notes.fragmented(j)
    notes.journal_add(j, ["y"], day="2026-12-09")
    assert j.read_text(encoding="utf-8").endswith("- x\n")   # untouched once fragmented


# --- the journal ---

def test_journal_entry_and_continuations_read_in_order(tmp_path):
    j, _ = _logs(tmp_path)
    legacy = j.read_bytes()
    assert notes.journal_add(j, ["more on the old day"], day="2026-12-09") == "lines"
    what, f = notes.journal_fragment(j, ["a"], "New  day", "2026-12-10")
    assert (what, f.name) == ("entry", "journal-2026-12-10-new-day.md")
    assert notes.journal_add(j, ["b"], day="2026-12-10") == "lines"
    assert j.read_bytes() == legacy   # the legacy file is never written again
    text = notes.log_text(j)
    assert text == ("# Journal\n\n## 2026-12-09 — Old day\n\n- old line\n- more on the old day\n\n"
                    "## 2026-12-10 — New day\n\n- a\n- b\n")
    last = reads.journal_last(j, 0)
    assert [e["title"] for e in last] == ["Old day", "New day"] and last[-1]["text"].endswith("- a\n- b")
    assert notes.last_day_of(j) == "2026-12-10"
    meta = frags.read(f).meta
    assert meta["format"] == str(frags.FORMAT) and meta["kind"] == "journal" and meta["at"].endswith("Z")
    assert notes.fragment_problems(j, "journal") == []


def test_journal_fragment_refusals_write_nothing(tmp_path):
    j, _ = _logs(tmp_path)
    folder = tmp_path / "notes" / "journal"
    with pytest.raises(notes.NotesError, match="last entry is 2026-12-09"):
        notes.journal_add(j, ["x"], day="2026-12-10")
    with pytest.raises(notes.NotesError, match="secret"):
        notes.journal_add(j, ["token " + "ghp_" + "a" * 36], title="t", day="2026-12-10")
    with pytest.raises(notes.NotesError, match="nothing to add"):
        notes.journal_add(j, [], day="2026-12-09")
    assert list(folder.iterdir()) == []   # no fragment, no temporary file left


def test_same_title_twice_gets_the_next_id_and_a_taken_name_is_refused(tmp_path):
    j, _ = _logs(tmp_path)
    _, a = notes.journal_fragment(j, [], "Same", "2026-12-10")
    _, b = notes.journal_fragment(j, [], "Same", "2026-12-10")
    assert (a.stem, b.stem) == ("journal-2026-12-10-same", "journal-2026-12-10-same-1")
    with pytest.raises(notes.NotesError, match="already exists"):
        notes._create(a, "x")


def test_a_journal_with_only_fragments(tmp_path):
    folder = tmp_path / "notes" / "journal"
    folder.mkdir(parents=True)
    j = tmp_path / "notes" / "journal.md"
    (folder / "README.md").write_text("# The journal's fragments\n", encoding="utf-8")   # not a fragment
    assert notes.journal_add(j, ["a"], title="First", day="2026-12-10") == "entry"
    assert reads.journal_last(j)[0]["title"] == "First"
    assert notes.fragment_problems(j, "journal") == []


# --- the decision log ---

def test_adr_fragment_ids_reversal_and_both_forms(tmp_path):
    _, d = _logs(tmp_path)
    legacy = d.read_bytes()
    out = notes.adr_new(d, "A format", {"context": "again"}, day="2026-12-09")
    assert out["id"] == "adr-2026-12-09-a-format-1"   # the legacy log holds the first
    assert out["file"] == tmp_path / "notes" / "decisions" / "adr-2026-12-09-a-format-1.md"
    rev = notes.adr_new(d, "", {"trigger": "t"}, day="2026-12-10", reverses="adr-2026-12-09-a-format-1")
    assert rev["id"] == "adr-2026-12-10-reversal-a-format" and rev["supersedes"] == "adr-2026-12-09-a-format-1"
    assert d.read_bytes() == legacy
    secs = notes.log_sections(d)
    assert [s["id"] for s in secs] == ["adr-2026-12-09-a-format", "adr-2026-12-09-a-format-1",
                                       "adr-2026-12-10-reversal-a-format"]
    assert [s["id"] for s in notes.adr_entries(notes.log_text(d))] == [s["id"] for s in secs]   # text readers agree
    assert secs[2]["line"] == 7 and secs[2]["file"] == rev["file"]
    assert notes.find_in_log(d, "REVERSAL: A format")[2] == rev["id"]
    assert notes.fragment_problems(d, "adr") == []


def test_project_readers_see_fragment_adrs(tmp_path):
    _, d = _logs(tmp_path)
    out = notes.adr_new(d, "A one-way door", {"context": "c", "decision": "d", "scope": "s", "target": "- `x`: compatible",
                                              "why": "w", "revisit": "after 2026-12-01"}, day="2026-12-10")
    project = SimpleNamespace(root=tmp_path, decisions=d, decision_logs=[d], journals=[], journal=None)
    entries = reads.adr_entries(project)
    assert entries[-1]["id"] == out["id"] and entries[-1]["file"] == f"notes/decisions/{out['id']}.md"
    w = SimpleNamespace(has=lambda day: day >= "2026-12-10")
    assert [a["id"] for a in digest.adrs(d, w)] == [out["id"]]
    store = tmp_path / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text("node_types: [ADR]\nedge_types: [decided_by]\nstatuses: [active]\n",
                                       encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text("", encoding="utf-8")
    assert [x["id"] for x in targets.decisions(store, [d], tmp_path)] == [out["id"]]
    used, rows = revisit._entries([d], tmp_path)
    assert used == ["notes/decisions.md"] and rows[-1][0] == f"notes/decisions/{out['id']}.md"
    assert out["id"] in pins.decisions_of(project)


def test_fragment_problems_name_what_the_readers_would_misread(tmp_path):
    j, d = _logs(tmp_path)
    folder = tmp_path / "notes" / "decisions"
    head = "---\nformat: 1\nkind: adr\nat: 2026-12-10T10:00:00Z\n---\n\n"
    (folder / "adr-2026-12-10-wrong-name.md").write_text(head + "## 2026-12-10 — Right name\n", encoding="utf-8")
    (folder / "adr-2026-12-11-no-heading.md").write_text(head + "no heading\n", encoding="utf-8")
    (folder / "notes.md").write_text("# not a fragment\n", encoding="utf-8")
    (tmp_path / "notes" / "journal" / "journal-2026-12-10-x.cont-1-ab.md").write_text(
        "---\nformat: 1\nkind: journal\nat: 2026-12-10T10:00:00Z\ncontinues: journal-2026-12-10-gone\n---\n\n- a\n",
        encoding="utf-8")
    probs = notes.fragment_problems(d, "adr")
    assert any("adr-2026-12-10-wrong-name.md: its id is adr-2026-12-10-wrong-name, the log's text gives it "
               "adr-2026-12-10-right-name" in p for p in probs)
    assert any("no-heading.md: no '## YYYY-MM-DD" in p for p in probs)
    assert any("notes.md: no front matter" in p for p in probs)
    assert any("an entry the log does not hold" in p for p in notes.fragment_problems(j, "journal"))
    project = SimpleNamespace(journals=[j], journal=j, decision_logs=[d], decisions=d)
    assert _stores._fragment_checks(project) == 1


def test_an_unknown_key_is_a_warning_not_an_error(tmp_path, capsys):
    j, d = _logs(tmp_path)
    (tmp_path / "notes" / "decisions" / "adr-2026-12-10-later.md").write_text(
        "---\nformat: 1\nkind: adr\nat: 2026-12-10T10:00:00Z\nreviewed_by: x\n---\n\n## 2026-12-10 — Later\n",
        encoding="utf-8")
    project = SimpleNamespace(journals=[j], journal=j, decision_logs=[d], decisions=d)
    assert _stores._fragment_checks(project) == 0
    assert "warning: decisions/adr-2026-12-10-later.md: unknown key 'reviewed_by' (kept)" in capsys.readouterr().out
    assert notes.log_sections(d)[-1]["title"] == "Later"   # read all the same


# --- research_graph: the ADR nodes ---

def test_sync_derives_a_fragment_adr_node_anchored_at_its_file(tmp_path):
    _, d = _logs(tmp_path)
    out = notes.adr_new(d, "A format", {"context": "c"}, day="2026-12-09")
    g = nx.DiGraph()
    g.add_node("adr-2026-12-09-a-format", type="ADR", anchor="notes/decisions.md#2026-12-09-a-format")
    stubs = sync.decision_stubs(g, tmp_path)
    assert stubs == [{"id": out["id"], "type": "ADR", "title": "A format", "status": "active",
                      "anchor": f"notes/decisions/{out['id']}.md#2026-12-09-a-format"}]
    assert validate.missing_decision_nodes(g, tmp_path) == [
        f"notes/decisions/{out['id']}.md: 2026-12-09 has 1 heading(s) but 0 SDR/ADR node(s)"]
    g.add_node(stubs[0]["id"], **{k: v for k, v in stubs[0].items() if k != "id"})
    assert validate.missing_decision_nodes(g, tmp_path) == []
    assert validate.anchor_errors(g, tmp_path) == []   # the anchor resolves: an older engine reads it too


# --- through git: a head's logs, a commit's ADRs ---

def test_compose_reads_a_heads_fragments_as_the_checkout_does(tmp_path):
    _, d = _logs(tmp_path)
    notes.adr_new(d, "Two", {"context": "c"}, day="2026-12-10")
    fr = [frags.from_text(Path(p.name), p.read_text(encoding="utf-8")) for p in (tmp_path / "notes" / "decisions").iterdir()]
    assert notes.compose(LOG, frags.order(fr)) == notes.log_text(d)


def test_added_adrs_names_a_committed_fragment(git_repo):
    (git_repo / "notes" / "decisions").mkdir()
    out = notes.adr_new(git_repo / "notes" / "decisions.md", "Fragmented", {"context": "c"}, day="2026-12-10")
    run_git(git_repo, "add", "-A")
    run_git(git_repo, "commit", "-q", "-m", "an ADR")
    sha = run_git(git_repo, "rev-parse", "HEAD").strip()
    assert actions.added_adrs(git_repo, sha) == [{"id": out["id"], "title": "Fragmented",
                                                  "file": f"notes/decisions/{out['id']}.md"}]
    # the review's decision gate reads a head's log with its fragments (git ls-tree, then each file at the head)
    from brain import review
    assert [f.id for f in review._fragments_at(git_repo, sha, "notes/decisions.md")] == [out["id"]]
    assert review._fragments_at(git_repo, sha, "notes/journal.md") == []
    p = SimpleNamespace(decision_logs=[git_repo / "notes" / "decisions.md"], decisions=None)
    [(text, kind)] = review._logs_at(git_repo, sha, p, git_repo)
    assert kind == "adr" and text == notes.log_text(git_repo / "notes" / "decisions.md")


# --- the commands ---

def _project(tmp_path, monkeypatch):
    root = tmp_path / "lab"
    j, d = _logs(root)
    store = root / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text("node_types: [ADR, WorkItem]\nedge_types: [decided_by, supersedes]\n"
                                       "statuses: [active, todo]\n", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text("- {id: wi-a, type: WorkItem, status: todo, title: A}\n",
                                               encoding="utf-8")
    (store / "edges" / "work.yaml").write_text("", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    (tmp_path / "projects.yaml").write_text(f"lab: {{root: {root.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.chdir(root)
    return root


def test_brain_journal_and_adr_commands_write_fragments(tmp_path, monkeypatch, capsys):
    root = _project(tmp_path, monkeypatch)
    assert cli.main(["journal", "add", "a line", "--title", "Lot X", "--date", "2026-12-10"]) == 0
    assert "new entry in notes/journal/journal-2026-12-10-lot-x.md" in capsys.readouterr().out
    assert cli.main(["journal", "add", "another", "--date", "2026-12-10"]) == 0
    assert "lines added in notes/journal/journal-2026-12-10-lot-x.cont-" in capsys.readouterr().out
    assert cli.main(["journal", "last", "--json"]) == 0
    last = json.loads(capsys.readouterr().out)
    assert last[0]["title"] == "Lot X" and last[0]["text"].endswith("- a line\n- another")
    assert cli.main(["adr", "new", "Fragments", "--context", "c", "--decision", "d", "--why", "w", "--revisit", "r",
                     "--decides", "wi-a", "--date", "2026-12-10"]) == 0
    assert ("adr: adr-2026-12-10-fragments appended to decisions/adr-2026-12-10-fragments.md (a fragment of "
            "decisions.md)") in capsys.readouterr().out
    assert cli.main(["adr", "show", "adr-2026-12-10-fragments", "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["adrs"][0]["file"] == "notes/decisions/adr-2026-12-10-fragments.md"
    assert (root / "notes" / "decisions.md").read_text(encoding="utf-8") == LOG


def test_the_legacy_merge_driver_kind_is_left_to_the_legacy_files():
    from brain import mergedriver
    assert mergedriver.LOGS == ("journal.md", "decisions.md")   # a fragment is a new file: nothing to merge


def test_git_merges_two_branches_that_each_add_an_entry(git_repo):
    """The point of the format: two lots that each add a journal entry and an ADR merge without a conflict and without
    the merge driver (GitHub runs none)."""
    (git_repo / "notes" / "journal").mkdir()
    (git_repo / "notes" / "decisions").mkdir()
    (git_repo / "notes" / "journal" / "README.md").write_text("# fragments\n", encoding="utf-8")
    (git_repo / "notes" / "decisions" / "README.md").write_text("# fragments\n", encoding="utf-8")
    (git_repo / "notes" / "journal.md").write_text(JOURNAL, encoding="utf-8")
    run_git(git_repo, "add", "-A")
    run_git(git_repo, "commit", "-q", "-m", "fragments on")
    for branch in ("lot-a", "lot-b"):
        run_git(git_repo, "checkout", "-q", "-b", branch, "main")
        notes.journal_add(git_repo / "notes" / "journal.md", ["done"], title=f"Lot {branch}", day="2026-12-10")
        notes.adr_new(git_repo / "notes" / "decisions.md", f"Decided by {branch}", {"context": "c"}, day="2026-12-10")
        run_git(git_repo, "add", "-A")
        run_git(git_repo, "commit", "-q", "-m", branch)
    run_git(git_repo, "checkout", "-q", "main")
    run_git(git_repo, "merge", "-q", "--no-edit", "lot-a")
    r = subprocess.run(["git", "-C", str(git_repo), "-c", "merge.brain.driver=false", "merge", "-q", "--no-edit",
                        "lot-b"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    titles = [e["title"] for e in reads.journal_last(git_repo / "notes" / "journal.md", 0)]
    assert titles[-2:] == ["Lot lot-a", "Lot lot-b"] or titles[-2:] == ["Lot lot-b", "Lot lot-a"]
    assert {s["title"] for s in notes.log_sections(git_repo / "notes" / "decisions.md")} >= {
        "Decided by lot-a", "Decided by lot-b"}
