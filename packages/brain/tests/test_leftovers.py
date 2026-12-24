"""A lot's leftovers (wi-brain-lot-leftovers-harvest, brain.leftovers): every point of a note's Left, Not done,
Follow-up and For whoever continues sections names an existing node, is now (ticked once handled) or none; brain
leftovers check, line and sweep; the archive gate (config.json guards.archive_leftovers: refuse or ask, off by
default) refuses or asks while a note the target wrote leaves a point to no item. Invented lab, owner Ada."""

import json
import shutil
import time

import pytest
import test_guards_remote_control as rclab
from brain import guards, leftovers
from brain.cli import main
from conftest import BRAIN
from test_guards_archive import arc, hook, passed, work
from test_guards_remote_control import CLI, K, rows

lab = rclab.lab   # its fixture, the same invented sessions

NODES = """\
- id: wi-lab-export-csv
  type: WorkItem
  title: The CSV export
  status: todo
- id: wi-lab-ui-page
  type: WorkItem
  title: The UI page
  status: doing
  props:
    external_blocker: Ada's install of the page
- {id: les-lab-merge-renumber, type: Lesson, title: The ADR number taken twice at merge}
- {id: ddr-2026-12-08-lab-colour, type: DDR, title: "The page's colour", status: pending}
- id: wi-lab-title-only
  type: WorkItem
  title: "set open: later"
  note: external_blocker: none yet
- {id: wi-lab-flow, type: WorkItem, title: F, props: {open: which colour?}}
"""


@pytest.fixture
def store(tmp_path):
    s = tmp_path / "proj" / "notes" / "graph"
    (s / "nodes").mkdir(parents=True)
    (s / "nodes" / "work.yaml").write_text(NODES, encoding="utf-8")
    return s


@pytest.fixture
def known(store):
    return leftovers.known_ids([store])


def note(text, known):
    return leftovers.parse(text, known, "lot.md")


def kinds(n):
    return [(p.line, p.kind) for p in n.points]


# --- what exists ------------------------------------------------------------------------------------------------

def test_known_reads_block_and_flow_nodes_from_the_bytes(known):
    assert {"wi-lab-export-csv", "wi-lab-ui-page", "les-lab-merge-renumber", "ddr-2026-12-08-lab-colour"} <= known.ids
    assert known.has_prop("wi-lab-ui-page", "external_blocker")
    assert not known.has_prop("wi-lab-export-csv", "external_blocker")   # the next node's prop is not its own
    assert known.has_prop("wi-lab-flow", "open")
    # a value's words, or a key outside props, set no prop
    assert not known.has_prop("wi-lab-title-only", "open") and not known.has_prop("wi-lab-title-only",
                                                                                  "external_blocker")


def test_a_node_in_a_file_of_its_own_is_known_by_its_name_and_read_for_its_props(store):
    """brain graph split's layout, nodes/<id>.yaml: known without reading it; its props read when asked."""
    (store / "nodes" / "wi-lab-split.yaml").write_text(
        "- id: wi-lab-split\n  type: WorkItem\n  props:\n    open: which colour?\n", encoding="utf-8")
    k = leftovers.known_ids([store])
    assert "wi-lab-split" in k and k._own["wi-lab-split"].name == "wi-lab-split.yaml"
    assert k.has_prop("wi-lab-split", "open") and not k.has_prop("wi-lab-split", "external_blocker")


def test_known_ids_reads_the_registered_projects_stores(tmp_path, store, monkeypatch):
    reg = tmp_path / "projects.yaml"
    reg.write_text(f"proj: {{root: {(tmp_path / 'proj').as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    assert "wi-lab-export-csv" in leftovers.known_ids()


# --- the note -----------------------------------------------------------------------------------------------------

def test_the_v1_left_section_resolves_ids_props_now_and_ticked_now(known):
    n = note("# Lot\n\n## Delivered\n- wi-nothing-checked here\n\n## Left\n"
             "- wi-lab-export-csv: the CSV export, not started\n"
             "- wi-lab-ui-page props.external_blocker: waits on Ada's install\n"
             "- les-lab-merge-renumber: renumber at merge\n"
             "- now: tell the coordinator the staging folder moved\n"
             "- [x] now: done by the coordinator\n", known)
    assert n.sections == ["Left"]
    assert kinds(n) == [(7, "resolved"), (8, "resolved"), (9, "resolved"), (10, "now"), (11, "done")]
    assert n.points[1].props == ["wi-lab-ui-page props.external_blocker"]
    assert all(not p.shape for p in n.points)


def test_none_alone_leaves_nothing(known):
    n = note("## Left\nnone\n", known)
    assert kinds(n) == [(2, "none")]
    assert leftovers.report([n], now_open=True)["ok"]


def test_a_point_naming_no_node_an_unknown_id_or_an_unset_prop_is_unresolved(known):
    n = note("## Not done\n- the map's republish, not done\n- see wi-lab-typo for it\n"
             "- wi-lab-export-csv props.external_blocker: waits on Ada\n- read-only and one-way words alone\n"
             "- wi-lab-export-csv: a spec-driven, wave-based rewrite\n", known)
    assert n.points.pop().kind == "resolved"   # spec-driven and wave-based are prose, not unknown ids
    assert [p.kind for p in n.points] == ["unresolved"] * 4
    assert n.points[0].why.startswith("names no item")
    assert n.points[1].unknown == ["wi-lab-typo"] and "names no existing node: wi-lab-typo" in n.points[1].why
    assert n.points[2].why == "props.external_blocker is not set on wi-lab-export-csv"
    assert n.points[3].why.startswith("names no item")   # hyphenated prose is no id


def test_legacy_sections_any_heading_level_and_free_points_are_read(known):
    n = note("## Findings for whoever continues\n- **A trap**: the guard refused sed (`les-lab-merge-renumber`).\n"
             "  - nested detail, the same point\n\n- A tip with no item\n\n### Follow-ups done the same evening\n"
             "A paragraph naming wi-lab-ui-page,\nwrapped on two lines.\n\nAnother paragraph.\n"
             "## Left / how to resume (historical)\n1. wi-lab-export-csv\n## What it is\n- not a left section\n",
             known)
    assert n.sections == ["Findings for whoever continues", "Left / how to resume (historical)"]
    assert [(p.line, p.kind, p.ids) for p in n.points] == [
        (2, "resolved", ["les-lab-merge-renumber"]), (5, "unresolved", []), (8, "resolved", ["wi-lab-ui-page"]),
        (11, "unresolved", []), (13, "resolved", ["wi-lab-export-csv"])]
    assert n.points[0].text.endswith("nested detail, the same point")


def test_fenced_blocks_and_paths_are_not_points_nor_ids(known):
    n = note("## Left\n```\n- wi-lab-typo in a fence\n```\n- wi-lab-export-csv, see C:\\x\\wi-lab-typo and "
             "kit/wi-lab-typo.md\n", known)
    assert kinds(n) == [(5, "resolved")]


def test_a_left_point_not_led_by_its_id_gets_shape_advice_only(known):
    n = note("## Left\n- The export, filed as wi-lab-export-csv\n", known)
    assert n.points[0].kind == "resolved" and n.points[0].shape


def test_line_lists_the_left_ids_props_and_now_count(known):
    n = note("## Left\n- wi-lab-export-csv: x\n- wi-lab-ui-page props.external_blocker: y\n- now: z\n"
             "- the map\n", known)
    assert leftovers.line(n) == "Left: wi-lab-export-csv, wi-lab-ui-page props.external_blocker, now (1) " \
                                "[1 unresolved]"
    assert leftovers.line(note("## Left\nnone\n", known)) == "Left: none"


def test_draft_proposes_an_item_per_unresolved_point_never_for_an_unknown_id(known):
    n = note("## Not done\n- The \"map\" republish after the kit bump\n- wi-lab-typo\n", known)
    [d] = leftovers.draft(n)
    assert d.startswith('brain item add wi-lot-map-republish-kit-bump --title "The \'map\' republish')
    assert d.endswith("# lot.md:2")


def test_report_counts_now_only_for_the_archive(known):
    n = note("## Left\n- now: relay it\n", known)
    assert leftovers.report([n])["ok"] and not leftovers.report([n], now_open=True)["ok"]
    rep = leftovers.report([n], now_open=True)
    assert (rep["v"], rep["format"], rep["now"]) == (1, "leftovers/v1", 1)


# --- the command --------------------------------------------------------------------------------------------------

def test_cli_check_line_and_exit_codes(tmp_path, store, capsys):
    good = tmp_path / "notes" / "good.md"
    good.parent.mkdir()
    good.write_text("## Left\n- wi-lab-export-csv: x\n- now: y\n", encoding="utf-8")
    bad = tmp_path / "notes" / "bad.md"
    bad.write_text("## Follow-up\n- the map\n", encoding="utf-8")
    s = ["--store", str(store)]
    assert main(["leftovers", "check", str(good), *s]) == 0
    assert main(["leftovers", "check", str(good), "--archive", *s]) == 1
    capsys.readouterr()
    assert main(["leftovers", "check", str(good.parent), "--json", "--draft", *s]) == 1
    rep = json.loads(capsys.readouterr().out)
    assert rep["unresolved"] == 1 and len(rep["notes"]) == 2
    assert main(["leftovers", "check", str(bad), "--draft", *s]) == 1
    assert "brain item add wi-bad-map" in capsys.readouterr().out
    assert main(["leftovers", "line", str(good), *s]) == 0
    assert capsys.readouterr().out.strip() == "Left: wi-lab-export-csv, now (1)"
    assert main(["leftovers", "check", str(tmp_path / "missing.md"), *s]) == 2
    assert main(["leftovers", "check", *s]) == 2


def test_cli_sweep_reads_the_coordinators_folder(tmp_path, store, monkeypatch, capsys):
    folder = tmp_path / "Claude-Data" / "claude_t" / "side-session-notes" / "local_c0"
    folder.mkdir(parents=True)
    (folder / "a.md").write_text("## Left\n- now: relay\n", encoding="utf-8")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("CLAUDE_CODE_HOST_SESSION_ID", "local_c0")
    assert main(["leftovers", "sweep", "--store", str(store)]) == 1   # a now point counts in a sweep
    assert "1 now to handle" in capsys.readouterr().out
    assert main(["leftovers", "sweep", "--coordinator", "local_other", "--store", str(store)]) == 0


# --- a session's notes and the archive gate ---------------------------------------------------------------------

def written(lab, host, *paths, tool="Write"):
    """``host``'s transcript: a Write call per path, then a final message (the session idle)."""
    recs = [{"type": "user", "turnOrigin": "human", "timestamp": "2026-12-08T10:00:00Z",
             "message": {"content": "build it"}}]
    recs += [{"type": "assistant", "timestamp": "2026-12-08T10:30:00Z", "message": {"id": f"m{i}", "content": [
        {"type": "tool_use", "id": f"w{i}", "name": tool, "input": {"file_path": str(p), "content": "x"}}]}}
        for i, p in enumerate(paths)]
    recs.append({"type": "assistant", "timestamp": "2026-12-08T11:05:00Z",
                 "message": {"id": "m9", "stop_reason": "end_turn", "content": [{"type": "text", "text": "Done."}]}})
    f = lab.cwd / "claude-config" / "projects" / "E--lab" / f"{CLI[host]}.jsonl"
    f.write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")


@pytest.fixture
def notes(lab, store, monkeypatch):
    """The lab's projects registry with the store, and a shared notes folder."""
    reg = lab.cwd / "projects.yaml"
    reg.write_text(f"proj: {{root: {(store.parent.parent).as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    d = lab.cwd / "Claude-Data" / "claude_t" / "side-session-notes" / "local_f"
    d.mkdir(parents=True)
    return d


@pytest.fixture
def gate(tmp_path, monkeypatch):
    """Ada's brain with config.json guards.archive_leftovers set by the test (refuse by default)."""
    folder = tmp_path / "gate-brain"
    folder.mkdir()
    shutil.copy(BRAIN.parent / "rules.md", folder / "rules.md")
    cfg = folder / "config.json"

    def set_mode(mode):
        data = json.loads(BRAIN.read_text(encoding="utf-8"))
        data.setdefault("guards", {})[guards.LEFTOVERS_KEY] = mode
        cfg.write_text(json.dumps(data), encoding="utf-8")
        monkeypatch.setenv("BRAIN_CONFIG", str(cfg))

    set_mode("refuse")
    return set_mode


def test_the_config_schema_declares_both_archive_gates():
    """guards.archive_leftovers validates in strict mode beside guards.archive_waits (main's key,
    wi-brain-archive-waits-schema); an unknown mode is refused by the schema (and read as off by the guard)."""
    from brain import schema
    data = json.loads(BRAIN.read_text(encoding="utf-8"))
    data.setdefault("guards", {}).update({"archive_waits": True, "archive_leftovers": "refuse"})
    assert schema.schema_errors("config", data) == []
    data["guards"]["archive_leftovers"] = "warn"
    assert schema.schema_errors("config", data)


def test_notes_of_a_session_are_the_notes_its_write_calls_created(lab, notes, brain_home):
    mine = notes / "lot.md"
    mine.write_text("## Left\nnone\n", encoding="utf-8")
    other = lab.cwd / "elsewhere.md"
    other.write_text("x", encoding="utf-8")
    (brain_home / "handover").mkdir(parents=True, exist_ok=True)
    ho = brain_home / "handover" / "coordinator-2026-12-08-f.md"
    ho.write_text("x", encoding="utf-8")
    written(lab, K, mine, other, ho, notes / "gone.md", mine)
    assert leftovers.notes_of_session(K) == [mine, ho]
    written(lab, K, mine, tool="Edit")   # an Edit changes another's note: not its own
    assert leftovers.notes_of_session(K) == []


def test_off_by_default_a_note_with_unresolved_points_does_not_stop_the_archive(lab, notes):
    (notes / "lot.md").write_text("## Not done\n- the map\n", encoding="utf-8")
    written(lab, K, notes / "lot.md")
    work(lab, K, prs=["MERGED"])
    assert guards.archive_leftovers_mode() == ""
    assert passed(arc(lab, K))


def test_refuse_names_the_points_and_logs_it(lab, notes, gate):
    (notes / "lot.md").write_text("## Not done\n- the map's republish\n## Left\n- now: relay it\n"
                                  "- wi-lab-export-csv: x\n", encoding="utf-8")
    written(lab, K, notes / "lot.md")
    work(lab, K, prs=["MERGED"])
    decision, reason = hook(arc(lab, K))
    assert decision == "deny", reason
    assert "archive_session refused" in reason and "leave 2 point(s) to no item" in reason, reason
    assert "lot.md:2 « the map's republish » (names no item" in reason, reason
    assert "lot.md:4 « now: relay it » (a now point not ticked [x])" in reason, reason
    assert "BRAIN_GUARD_ALLOW=owner:archive-leftovers" in reason and "Ada archives it in the app" in reason
    [row] = rows(lab)
    assert (row["check"], row["decision"], row["case"]) == ("archive-leftovers", "denied", "leftovers")


def test_ask_puts_it_to_the_owners_card(lab, notes, gate):
    gate("ask")
    (notes / "lot.md").write_text("## Follow-up\n- the map\n", encoding="utf-8")
    written(lab, K, notes / "lot.md")
    work(lab, K, prs=["MERGED"])
    decision, reason = hook(arc(lab, K))
    assert decision == "ask" and "archive_session left to the owner's card" in reason, reason
    assert ("asked", "archive-leftovers") in {(r["decision"], r["check"]) for r in rows(lab)}


def test_a_resolved_note_or_no_note_passes_as_before(lab, notes, gate):
    (notes / "lot.md").write_text("## Left\n- wi-lab-ui-page props.external_blocker: x\n- [x] now: relayed\n",
                                  encoding="utf-8")
    written(lab, K, notes / "lot.md")
    work(lab, K, prs=["MERGED"])
    assert passed(arc(lab, K))
    written(lab, K)
    assert passed(arc(lab, K))


def test_the_owners_override_lifts_it_and_is_logged(lab, notes, gate, monkeypatch):
    (notes / "lot.md").write_text("## Not done\n- the map\n", encoding="utf-8")
    written(lab, K, notes / "lot.md")
    work(lab, K, prs=["MERGED"])
    monkeypatch.setenv(guards.ALLOW_ENV, "owner:archive-leftovers")
    assert passed(arc(lab, K))
    assert ("overridden", "archive-leftovers") in {(r["decision"], r["check"]) for r in rows(lab)}


def test_an_unknown_mode_is_off_and_an_error_refuses_nothing(lab, notes, gate, monkeypatch):
    gate(True)
    assert guards.archive_leftovers_mode() == ""
    gate("refuse")
    (notes / "lot.md").write_text("## Not done\n- the map\n", encoding="utf-8")
    written(lab, K, notes / "lot.md")
    work(lab, K, prs=["MERGED"])
    monkeypatch.setattr(leftovers, "check", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    assert passed(arc(lab, K))


def test_the_gate_stays_fast_on_a_long_transcript_and_a_large_store(lab, notes, gate, store):
    """The hook's tool deadline is 6 s: 40 MB of transcript and 5000 nodes are read well inside it."""
    big = "".join(f"- id: wi-lab-n{i}\n  type: WorkItem\n  title: N {i}\n  status: todo\n" for i in range(5000))
    (store / "nodes" / "big.yaml").write_text(big, encoding="utf-8")
    (notes / "lot.md").write_text("## Left\n- wi-lab-n4999: x\n", encoding="utf-8")
    written(lab, K, notes / "lot.md")
    f = lab.cwd / "claude-config" / "projects" / "E--lab" / f"{CLI[K]}.jsonl"
    pad = json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "y" * 4000}]}}) + "\n"
    with f.open("a", encoding="utf-8") as fh:
        fh.write(pad * 10_000)
    work(lab, K, prs=["MERGED"])
    t = time.perf_counter()
    assert guards.archive_leftovers(arc(lab, K)) == ""
    assert time.perf_counter() - t < 5.0   # under the 6 s deadline, with room for a loaded runner


def test_a_coordinators_handover_note_written_by_the_command_is_read(lab, notes, gate, brain_home):
    """brain handover write writes the note itself: no Write call of the session names it."""
    from test_guards_remote_control import F, G
    d = brain_home / "handover"
    d.mkdir(parents=True, exist_ok=True)
    (d / "coordinator-2026-12-08-f.md").write_text(f"From {F} (coordinator-f), 2026-12-08 10:00 UTC\n\n## Left\n"
                                                   "- the wave's retro\n", encoding="utf-8")
    written(lab, F)
    left = guards.archive_leftovers(arc(lab, F, caller=G))
    assert "coordinator-2026-12-08-f.md:4 « the wave's retro »" in left, left


def test_a_transcript_it_cannot_read_hides_no_hand_over_note(lab, notes, gate, brain_home, monkeypatch):
    def locked(*a, **kw):
        raise PermissionError("in use")
    work(lab, K, prs=["MERGED"])
    lab.note(host=K, text=f"From {K}\n## Left\n- the map's republish\n")
    monkeypatch.setattr(leftovers.mmap, "mmap", locked)
    decision, reason = hook(arc(lab, K))
    assert decision == "deny" and "the map's republish" in reason, reason


def test_ask_mode_names_what_the_archive_case_would_ask_too(lab, notes, gate):
    gate("ask")
    (notes / "lot.md").write_text("## Follow-up\n- the map\n", encoding="utf-8")
    written(lab, K, notes / "lot.md")
    work(lab, K, prs=["OPEN"])
    decision, reason = hook(arc(lab, K))
    assert decision == "ask" and "The archive case asks too:" in reason and "neither merged nor closed" in reason


def test_a_note_it_cannot_read_refuses_nothing(lab, notes, gate, monkeypatch):
    (notes / "lot.md").write_text("## Not done\n- the map\n", encoding="utf-8")
    written(lab, K, notes / "lot.md")
    work(lab, K, prs=["MERGED"])
    monkeypatch.setattr(leftovers, "MAX_NOTE_BYTES", 4)
    assert guards.archive_leftovers(arc(lab, K)) == ""


# --- a point that names a pull request, merged or closed (wi-brain-archivable-after-merge) ---

def test_the_pull_requests_a_point_names_are_read_from_its_raw_text(known):
    n = note("## Left\n- acme/x#12: the review\n- [the page](https://github.com/acme/y/pull/7/files) and acme/x#12\n"
             "- #9, brain #480, v1/x#y, issues https://github.com/acme/x/issues/3\n", known)
    assert [p.prs for p in n.points] == [(("acme/x", "12"),), (("acme/x", "12"), ("acme/y", "7")), ()]
    assert [p.kind for p in n.points] == ["unresolved"] * 3   # the check itself asks nobody: only the gate reads their state
    assert "prs" not in leftovers.report([n])["notes"][0]["points"][0]   # leftovers/v1 as it was


@pytest.fixture
def states(monkeypatch):
    """GitHub as the gate asks it: {(repo, number): state}, an unknown one answers nothing."""
    seen = {}
    monkeypatch.setattr(guards, "gh_exe", lambda: "fake-gh")
    monkeypatch.setattr(guards, "gh_pr_state", lambda exe, repo, number, deadline: seen.get((repo, number), ""))
    return seen


@pytest.mark.parametrize("state,decision", [("MERGED", None), ("CLOSED", None), ("OPEN", "deny"), ("", "deny")])
def test_a_point_that_names_only_a_pull_request_is_settled_once_it_is_done(lab, notes, gate, states, state, decision):
    (notes / "lot.md").write_text("## Left\n- acme/x#12: waits for its merge\n", encoding="utf-8")
    written(lab, K, notes / "lot.md")
    work(lab, K, prs=["MERGED"])
    states[("acme/x", "12")] = state
    got, reason = hook(arc(lab, K))
    assert (got == "deny") is (decision == "deny"), reason
    if decision:
        assert "leave 1 point(s) to no item" in reason and "lot.md:2" in reason, reason


@pytest.mark.parametrize("point", [
    "acme/x#12 and acme/x#13",                        # one of them is open
    "acme/x#12, then wi-lab-no-such-item",            # an unknown id is an error, whatever it names beside
    "wi-lab-ui-page props.nowhere, see acme/x#12",    # a prop it claims and that is not set
    "now: merge acme/x#12",                           # a now point is ticked, never settled
    "acme/x#12 merged; the map's republish by hand is still to do",
    "acme/x#12: revoke the token it leaked",
    "acme/x#12 merged, #13 still open",               # a bare number names no repo: nobody can ask for it
    "acme/x#12 merged; https://github.com/acme/x/issues/77 to fix",
    "[the page](https://github.com/acme/x/pull/12)",
    "acme/x#12/revoke-the-token",                     # nothing glued to it is dropped unread
    "https://github.com/acme/x/pull/12#then-the-docs",
    "the map's republish",
    "acme/x#12, still to be reviewed", "acme/x#12: à relire", "acme/x#12 waits for its review",   # a merge reads nothing
    "acme/x#12, ready for a last relecture",
    "acme/x#12 is closed, not merged: open a pull request for it", "acme/x#12 closed, a PR is still to open",
    "acme/x#12 est fermée, la pull request est encore à fusionner", "acme/x#12 merged, and a draft PR is still open",
    "acme/x#12 merged, CI not green yet", "acme/x#12 closed, to open", "acme/x#12 merged, draft PR still open",
])
def test_a_merged_pull_request_settles_nothing_else(lab, notes, gate, states, point):
    (notes / "lot.md").write_text(f"## Left\n- {point}\n", encoding="utf-8")
    written(lab, K, notes / "lot.md")
    work(lab, K, prs=["MERGED"])
    states.update({("acme/x", "12"): "MERGED", ("acme/x", "13"): "OPEN"})
    assert hook(arc(lab, K))[0] == "deny"


@pytest.mark.parametrize("point", [
    "acme/x#12", "acme/x#12: open, waits for its merge", "PR acme/x#12 to merge", "acme/x#12, à fusionner",
    "https://github.com/acme/x/pull/12/files, not merged yet", "https://github.com/acme/x/pull/12#issuecomment-7", "[acme/x#12](https://github.com/acme/x/pull/12)",
])
def test_a_point_may_say_where_its_pull_request_stands(lab, notes, gate, states, point):
    (notes / "lot.md").write_text(f"## Left\n- {point}\n", encoding="utf-8")
    written(lab, K, notes / "lot.md")
    work(lab, K, prs=["MERGED"])
    states[("acme/x", "12")] = "MERGED"
    assert passed(arc(lab, K))


def test_a_points_pull_request_is_asked_within_the_gates_one_deadline(lab, notes, gate, monkeypatch):
    """One answer per pull request and guard run, and the four seconds of the pull requests' check."""
    asked_, ends = [], set()
    monkeypatch.setattr(guards, "gh_exe", lambda: "fake-gh")
    monkeypatch.setattr(guards, "gh_pr_state", lambda exe, repo, number, deadline: (
        asked_.append((repo, number)), ends.add(deadline), "MERGED")[-1])
    (notes / "lot.md").write_text("## Left\n- acme/x#10\n- acme/x#12\n- acme/x#12: merged\n", encoding="utf-8")
    written(lab, K, notes / "lot.md")
    work(lab, K, prs=["OPEN"])   # acme/x#10, which the archive case asks too
    assert hook(arc(lab, K))[0] == "ask"
    assert sorted(asked_) == [("acme/x", "10"), ("acme/x", "12")] and len(ends) == 1


@pytest.mark.parametrize("text,settled", [
    ("## Left\n### Republish the map once merged\n- acme/x#12\n", False),
    ("## Left\n- acme/x#12\n### Then republish the map\n", False),
    ("## Left\n- acme/x#12\n\n```bash\nbrain migrate --apply\n```\n", False),
    ("## Left\n- acme/x#12\n  ~~~\n  revoke the token\n  ~~~\n", False),
    ("## Left\n```\nrevoke the token\n```\n- acme/x#12\n", False),
    ("## Left: the map to republish\n- acme/x#12\n", False),
    ("## Left\n- acme/x#12\n\n```brain migrate --apply```\n", False),
    ("## Left\n- acme/x#12\n~~~ revoke the token\n~~~\n", False),
    ("## Left\n- acme/x#12\n```bash title=\"revoke the token\"\n```\n", False),
    ("## Left\n- acme/x#12\n\n````md\n```bash\n# revoke the token\ngh secret delete T\n```\n````\n", False),
    ("## Left\n- acme/x#12\n\n## Not done\n```bash\nbrain migrate --apply\n```\n", False),
    ("## Left\n- acme/x#12\n```\n``` revoke the token\n", False),
    ("## Left\n### Pull requests to open\n- acme/x#12\n", False),
    ("## Left\n### Pull requests\n- PR acme/x#12, not merged yet\n", True),
    ("## Left\n```bash\n```\n- acme/x#12\n", True),
    ("## Left\n```\n```\n- acme/x#12\n", True),
    ("## Left\n- acme/x#12\n## How it works\n```\nbrain migrate --apply\n```\n", True),
    ("## How it works\n```\nbrain migrate --apply\n```\n## Left\n- acme/x#12\n", True),
])
def test_what_stands_beside_a_pull_request_in_its_section_is_left_too(lab, notes, gate, states, text, settled):
    """A sub-heading, a fenced block and the heading's own words are no point: a pull request merged settles its point
    only when the section says nothing else."""
    (notes / "lot.md").write_text(text, encoding="utf-8")
    written(lab, K, notes / "lot.md")
    work(lab, K, prs=["MERGED"])
    states[("acme/x", "12")] = "MERGED"
    decision, reason = hook(arc(lab, K))
    assert (decision == "deny") is not settled, reason


@pytest.mark.parametrize("text", [
    "## Left\n### acme/x#14, not merged yet\n- waits for acme/x#12\n",
    "## Left: acme/x#14 waits for\n- acme/x#12\n",
    "## Left\n- acme/x#12 to merge\n```\nhttps://github.com/acme/x/pull/14\n```\n",
])
def test_a_pull_request_named_beside_the_point_is_asked_too(lab, notes, gate, states, text):
    (notes / "lot.md").write_text(text, encoding="utf-8")
    written(lab, K, notes / "lot.md")
    work(lab, K, prs=["MERGED"])
    states.update({("acme/x", "12"): "MERGED", ("acme/x", "14"): "OPEN"})
    assert hook(arc(lab, K))[0] == "deny"
    states[("acme/x", "14")] = "MERGED"
    assert passed(arc(lab, K))
