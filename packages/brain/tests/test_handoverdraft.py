"""wi-brain-coordinator-auto-handover (brain.handoverdraft, brain.budget): a coordinator's hand-over threshold (the run
mode's handover_at once config.json sets one, else the owner's 60 % mandate), said once by the master's watch;
``brain handover draft``, the note drafted from the chain log, the children, their PRs and what waits on the owner;
``brain handover check`` on a host whose app runs on another machine, its children read from the ledger. Invented
sessions only."""

import json
import os
import time

import pytest
from test_sessions import CHILD, M_CLI, MASTER, _asst, _budget, _family, _prompt, _start, _transcript, app

from brain import budget, cli, config, handoverdraft, runmodes, sessions, succession

app = app   # test_sessions' fixture: invented sessions in the desktop app's files

ROOT = "local_aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"     # an old root of the chain
MID = "local_bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"      # the chain re-rooted: its note is the live log
PRED = "local_cccccccc-cccc-4ccc-8ccc-cccccccccccc"     # the predecessor
ME = "local_dddddddd-dddd-4ddd-8ddd-dddddddddddd"       # the coordinator handing over
LOT = "local_eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"      # a live lot, blocked on the owner
DONE = "local_ffffffff-ffff-4fff-8fff-ffffffffffff"     # a lot ended (its SessionEnd in the ledger)


def _tree():
    """The chain on a host whose app runs elsewhere: the ledger's SessionStart events and one SessionEnd."""
    starts = {f"s-{h[6:10]}": {"session": f"s-{h[6:10]}", "host_id": h, "started": "2026-12-14T10:00:00Z",
                               **({"parent": p} if p else {})}
              for h, p in ((ROOT, ""), (MID, ROOT), (PRED, MID), (ME, PRED), (LOT, ME), (DONE, ME))}
    return sessions.Tree(None, starts, None, {"s-ffff": "2026-12-14T11:00:00Z"})


def _note(home, name, host, body, age_h):
    d = home / "handover"
    d.mkdir(parents=True, exist_ok=True)
    f = d / name
    f.write_text(f"From {host} (x), 2026-12-14 10:00 UTC\n\n{body}", encoding="utf-8")
    t = time.time() - age_h * 3600
    os.utime(f, (t, t))
    return f


@pytest.fixture
def chain(brain_home):
    old = _note(brain_home, "coordinator-2026-12-08-root-aaaaaaaa.md", ROOT, "- UPDATE 2026-12-08 a: old\n", 100)
    log = _note(brain_home, "coordinator-2026-12-10-root-bbbbbbbb.md", MID,
                "".join(f"- UPDATE 2026-12-14 m: line {i}\n" for i in range(12)), 1)
    pred = _note(brain_home, "coordinator-2026-12-12-c.md", PRED, "## Mandate\n- hand over at 60 %\n", 30)
    sessions.write_report("s-eeee", {"v": 1, "session": "s-eeee", "turn": "idle", "blocked": True,
                                     "waits_on": "the owner's word on the ADR", "items": ["wi-x"],
                                     "prs": [{"repo": "RoJLD/brain", "number": 7}], "branch": "claude/x",
                                     "head": "0123456789"})
    return {"old": old, "log": log, "pred": pred, "tree": _tree()}


# --- the threshold ---

def test_the_threshold_is_the_owners_mandate_until_the_config_sets_one(tmp_path, brain_home):
    assert handoverdraft.threshold(config.Config(None, tmp_path, {})) == (0.6, handoverdraft.THRESHOLD_SOURCE, "auto")
    cfg = config.Config(None, tmp_path, {"run_modes": {"current": "objective", "objective": {"handover_at": 0.7}}})
    assert handoverdraft.threshold(cfg) == (0.7, "run_modes.objective.handover_at", "objective")
    night = config.Config(None, tmp_path, {"run_modes": {"current": "night"}, "night": {"restart_at": 0.5}})
    assert handoverdraft.threshold(night) == (0.5, "night.restart_at", "night")
    # the run modes' own default (80 %, the sub-session rule) is a lot's, not a coordinator's
    assert runmodes.handover_at(config.Config(None, tmp_path, {})) == runmodes.HANDOVER_AT


# --- the draft ---

def test_the_chain_log_is_the_last_written_ancestor_note_with_updates(chain, brain_home):
    notes = handoverdraft._first_ids(brain_home / "handover")
    assert handoverdraft.chain_log(chain["tree"], ME, notes) == chain["log"]   # not the older root above it
    assert handoverdraft.updates(chain["log"], 3) == [f"- UPDATE 2026-12-14 m: line {i}" for i in (9, 10, 11)]
    chain["log"].unlink()
    notes = handoverdraft._first_ids(brain_home / "handover")
    assert handoverdraft.chain_log(chain["tree"], ME, notes) == chain["old"]
    assert handoverdraft.chain_log(chain["tree"], ME, {}) is None


def test_the_draft_names_the_live_children_their_prs_and_waits(chain, tmp_path):
    d = handoverdraft.draft(ME, tree=chain["tree"], cfg=config.Config(None, tmp_path, {}), n=2)
    assert d["chain_log"] == str(chain["log"]) and d["predecessor"] == PRED and d["predecessor_note"] == str(
        chain["pred"])
    live = [c["id"] for c in d["children"] if c["live"]]
    assert live == [LOT, DONE] and len(d["children"]) == 2   # ended, but the app, elsewhere, may resume it
    assert d["prs"] == ["RoJLD/brain#7"] and d["waits"] == [f"{LOT}: the owner's word on the ADR"]
    text = handoverdraft.render(d)
    assert "hand-over at 60 % of the context (the owner's 60 % mandate" in text
    assert f"- -: app {LOT}, transcript s-eeee; unknown; items wi-x; PR RoJLD/brain#7; branch claude/x at 01234567" \
        in text and f"app {DONE}, transcript s-ffff; ended" in text
    assert "\n> - UPDATE 2026-12-14 m: line 11" in text and "line 9" not in text
    assert text.count("TODO(coordinator)") == 3 and "wi-brain-unattended-successor-start" in text


def test_brain_handover_draft_prints_it_and_its_json(chain, monkeypatch, capsys):
    monkeypatch.setattr(sessions, "load", lambda now=None, briefs=True, fresh=False: chain["tree"])
    assert cli.main(["handover", "draft", "--id", ME]) == 0
    assert capsys.readouterr().out.startswith(f"# {ME} hands over (draft: brain handover draft)")
    assert cli.main(["handover", "draft", "--id", ME, "--json", "--chain", str(chain["old"])]) == 0
    d = json.loads(capsys.readouterr().out)
    assert d["chain_log"] == str(chain["old"]) and d["updates"] == ["- UPDATE 2026-12-08 a: old"]
    assert cli.main(["handover", "draft", "--id", "local_00000000-0000-4000-8000-000000000000"]) == 2
    assert "in no session file nor ledger" in capsys.readouterr().err


# --- the check on a remote host ---

def test_check_reads_the_children_from_the_ledger_where_the_app_runs_elsewhere(chain, monkeypatch, capsys):
    monkeypatch.setattr(sessions, "app_index", lambda cached=True: None)
    monkeypatch.setattr(sessions, "load", lambda now=None, briefs=True, fresh=False: chain["tree"])
    assert cli.main(["handover", "check", "--id", ME]) == 2   # the guard's conditions cannot be read here
    out = capsys.readouterr().out
    assert "conditions   unknown here: the desktop app's session files are not on this machine" in out
    assert "children     2 of 2 blocking" in out and f"- {DONE} (no name): blocking (ended): its SessionEnd" in out
    assert f"- {LOT} (no name): blocking (unknown): it waits on" in out
    assert f"predecessor  {PRED}: 1 of its 1 children blocking" in out and f"- {ME} (no name, this session)" in out
    assert cli.main(["handover", "check", "--id", PRED, "--json"]) == 2
    r = json.loads(capsys.readouterr().out)
    assert r["remote"] is True and r["ok"] is False and r["blocking"] == [ME] and r["parent"] == MID


def test_a_remote_check_never_reads_an_ended_child_as_archived(chain, monkeypatch, capsys):
    """Review of #466: a SessionEnd in the ledger is no archive (the app resumes an ended session on a message), so
    the successor of a coordinator whose only child ended is never told to archive that coordinator: the child
    blocks, and its advice says whether it is archived is read where the app runs."""
    tree = chain["tree"]
    tree.children[ME] = [k for k in tree.children[ME] if tree.nodes[k].get("host_id") == DONE]  # LOT gone
    succ = "local_99999999-9999-4999-8999-999999999999"
    tree.nodes[succ] = {"session": "s-9999", "host_id": succ, "parent_key": ME, "source": "ledger"}
    tree.children[ME].append(succ)
    monkeypatch.setattr(sessions, "app_index", lambda cached=True: None)
    monkeypatch.setattr(sessions, "load", lambda now=None, briefs=True, fresh=False: tree)
    assert cli.main(["handover", "check", "--id", succ, "--json"]) == 2
    r = json.loads(capsys.readouterr().out)
    by = {c["id"]: c for c in r["parent_children"]}
    assert by[DONE]["verdict"] == "blocking" and by[DONE]["state"] == "ended", by
    assert "read only where the app runs" in by[DONE]["advice"]
    assert DONE in r["parent_blocking"]
    capsys.readouterr()
    assert cli.main(["handover", "check", "--id", succ]) == 2
    out = capsys.readouterr().out
    assert "an incoming coordinator archives it first" not in out and f"- {DONE} (no name): blocking (ended)" in out
    tree.nodes[next(k for k in tree.nodes if tree.nodes[k].get("host_id") == DONE)]["archived"] = True   # the flag
    assert cli.main(["handover", "check", "--id", succ, "--json"]) == 2
    assert {c["id"]: c["verdict"] for c in json.loads(capsys.readouterr().out)["parent_children"]}[DONE] == "archived"


# --- the master's watch says it once ---

def test_the_masters_watch_says_the_hand_over_once_at_its_threshold(app, tmp_path, brain_home, monkeypatch):
    _family(app)
    monkeypatch.setenv(sessions.HOST_ENV, MASTER)
    t = _transcript(tmp_path, M_CLI, _prompt("Coordinate the wave."), _asst("m1", 100_000, _start(1)))
    assert _budget(t) == ""
    state = json.loads((brain_home / "budget" / f"{M_CLI}.json").read_text(encoding="utf-8"))
    assert state["handover_pct"] == 60 and state["handover_mode"] == "auto"
    assert budget.steps_of(state, "context") == (60, 70, 80, 90, 100) and budget.steps_of(state, "cost") == (80, 100)
    _transcript(tmp_path, M_CLI, _asst("m2", 620_000))
    text = _budget(t)
    assert text.startswith("Master's watch (ST-3): this master's context is 620k tokens, 62 %")
    assert "Hand-over threshold (60 % of the context, run mode auto: the owner's 60 % mandate" in text
    assert "`brain handover draft > FILE`" in text and f"- f1-tree: app {CHILD}" in text
    _transcript(tmp_path, M_CLI, _asst("m3", 650_000))
    assert _budget(t) == ""                                     # once
    _transcript(tmp_path, M_CLI, _asst("m4", 720_000))
    text = _budget(t)
    assert "Hand-over threshold" not in text and "Room before 80 %" not in text   # review of #466: no more room
    assert "Past the hand-over threshold (60 %): start no new child" in text


def test_a_master_past_its_threshold_and_a_step_gets_both_at_once(app, tmp_path, brain_home, monkeypatch):
    _family(app)
    monkeypatch.setenv(sessions.HOST_ENV, MASTER)
    t = _transcript(tmp_path, M_CLI, _prompt("Coordinate."), _asst("m1", 750_000, _start(1)))
    text = _budget(t)
    assert "Hand-over threshold (60 %" in text and "Room before 80 %" not in text
    assert "Past the hand-over threshold (60 %): start no new child" in text


def test_the_70_step_still_counts_the_room_below_a_later_threshold(app, tmp_path, brain_home, monkeypatch):
    """A run mode whose handover_at is past 70 % (85 %): the 70 % step still counts the room before 80 %."""
    _family(app)
    monkeypatch.setenv(sessions.HOST_ENV, MASTER)
    monkeypatch.setattr(handoverdraft, "threshold", lambda cfg=None: (0.85, "run_modes.night.handover_at", "night"))
    t = _transcript(tmp_path, M_CLI, _prompt("Coordinate."), _asst("m1", 720_000, _start(1)))
    text = _budget(t)
    assert "Room before 80 %: about 3 more child(ren) at 22k each" in text
    assert "Past the hand-over threshold" not in text


# --- the chain of a detached coordinator, the log kept, the children's true state ---

def _app_tree(*rows, ends=None):
    """A tree of the app's own files: (host, its parent, its keys)."""
    return sessions.Tree({h: {"host_id": h, "session": f"s-{h[6:10]}", **({"parent": p} if p else {}), **more}
                          for h, p, more in rows}, {}, None, ends)


def test_a_coordinator_detached_at_its_hand_over_still_has_its_chain(chain, tmp_path):
    tree = _app_tree((MID, "", {}), (PRED, MID, {"detached": True}), (ME, PRED, {"detached": True}))
    assert handoverdraft.ancestors(tree, ME) == [PRED, MID]
    d = handoverdraft.draft(ME, tree=tree, cfg=config.Config(None, tmp_path, {}))
    assert d["predecessor"] == PRED and d["predecessor_note"] == str(chain["pred"])
    assert d["chain_log"] == str(chain["log"]) and len(d["updates"]) == handoverdraft.UPDATES


def test_a_predecessor_the_app_forgot_is_still_named_and_a_loop_is_cut():
    assert handoverdraft._who(_app_tree((ME, PRED, {"detached": True})), ME)[1] == PRED
    assert handoverdraft.ancestors(_app_tree((ME, PRED, {"detached": True})), ME) == []
    assert handoverdraft.ancestors(_app_tree((ME, PRED, {"detached": True}), (PRED, ME, {})), ME) == [PRED]


def test_a_draft_written_as_the_note_neither_replaces_the_log_nor_passes_for_it(brain_home, tmp_path):
    """The session's note of the day is the chain log: the draft that copies its last lines goes beside it."""
    now = time.time()
    lines = "".join(f"- UPDATE 2026-12-14 m: line {i}\n" for i in range(12))
    log = succession.write_note(lines, host=ME, name="coordinator-x", now=now - 60)
    tree = _app_tree((ME, "", {}))
    body = handoverdraft.render(handoverdraft.draft(ME, tree=tree, cfg=config.Config(None, tmp_path, {})))
    note = succession.write_note(body, host=ME, name="coordinator-x", now=now)
    assert note.name == f"{log.stem}-2.md" and log.read_text(encoding="utf-8").count("\n- UPDATE ") == 12
    assert "line 11" in note.read_text(encoding="utf-8") and handoverdraft.updates(note) == []
    notes = handoverdraft._first_ids(brain_home / "handover")
    assert notes[ME] == [note, log] and handoverdraft.chain_log(tree, ME, notes) == log
    assert succession.write_note(body, host=ME, name="coordinator-x", now=now) == note   # its own copy: replaced
    whole = succession.write_note(lines + "- UPDATE 2026-12-14 m: line 12\n", host=ME, name="coordinator-x", now=now)
    assert whole == log   # every line of the log is in it: the log, written on


def test_a_question_answered_since_the_report_no_longer_waits(chain, monkeypatch):
    monkeypatch.setattr(sessions, "state_of", lambda n, ends=None, now=None: "running")
    assert [c["waits"] for c in handoverdraft.child_rows(chain["tree"], ME)] == ["", ""]
    monkeypatch.setattr(sessions, "state_of", lambda n, ends=None, now=None: "idle")
    assert [c["waits"] for c in handoverdraft.child_rows(chain["tree"], ME)] == ["the owner's word on the ADR", ""]


def test_an_ended_childs_pr_and_question_are_in_the_draft_of_a_remote_host_only(chain, tmp_path):
    sessions.write_report("s-ffff", {"v": 1, "session": "s-ffff", "turn": "idle", "blocked": True, "waits_on": "a word",
                                     "prs": [{"repo": "RoJLD/brain", "number": 9}]})
    cfg = config.Config(None, tmp_path, {})
    d = handoverdraft.draft(ME, tree=chain["tree"], cfg=cfg)
    assert "RoJLD/brain#9" in d["prs"] and f"{DONE}: a word" in d["waits"]
    chain["tree"].app_seen = True   # the app is here and does not know it: its end closed it
    d = handoverdraft.draft(ME, tree=chain["tree"], cfg=cfg)
    assert d["prs"] == ["RoJLD/brain#7"] and [c["id"] for c in d["children"] if c["live"]] == [LOT]


def test_a_fresh_tree_scans_the_transcripts_again_only_where_the_app_is_elsewhere(monkeypatch):
    from brain import usage
    asked = []
    monkeypatch.setattr(usage, "fresh_rows", lambda since=0.0: asked.append(since) or {})
    monkeypatch.setattr(sessions, "app_index", lambda cached=True: None)
    sessions.load(1_000_000.0)
    assert asked == []
    sessions.load(1_000_000.0, fresh=True)
    assert asked == [1_000_000.0 - sessions.FRESH_S]
    monkeypatch.setattr(sessions, "app_index", lambda cached=True: {})
    sessions.load(1_000_000.0, fresh=True)
    assert len(asked) == 1


def test_a_lot_that_started_one_child_is_not_told_to_hand_over(app, tmp_path, brain_home, monkeypatch):
    """Started by another session and no coordinator by name: the master's steps, never the 60 % hand-over."""
    _family(app)
    app(LOT, "eeeeeeee-0000-4000-8000-000000000009", parent=CHILD, name="f1-sub", title="A piece")
    c_cli = sessions.app_meta(CHILD)["session"]
    monkeypatch.setenv(sessions.HOST_ENV, CHILD)
    t = _transcript(tmp_path, c_cli, _prompt("Do the lot."), _asst("m1", 620_000, _start(1)))
    assert "Hand-over threshold" not in _budget(t, c_cli)
    state = json.loads((brain_home / "budget" / f"{c_cli}.json").read_text(encoding="utf-8"))
    assert state["handover_pct"] is None and budget.steps_of(state, "context") == budget.MASTER_STEPS
    for me, lot in (({"parent": MASTER, "name": "coordinator-b2"}, False), ({"parent": MASTER, "name": "f1"}, True),
                    ({"name": "x"}, False), ({}, False)):   # the owner's own session; one with no app file here
        monkeypatch.setattr(sessions, "app_meta", lambda h, me=me: me)
        assert budget._lot({"host_id": CHILD}) is lot, me


def test_the_masters_watch_counts_an_ended_child_where_the_app_is_elsewhere(monkeypatch):
    monkeypatch.setattr(sessions, "app_index", lambda cached=True: None)
    monkeypatch.setattr(sessions, "ledger_events", lambda now=None: (
        {"s-m": {"session": "s-m", "host_id": ME}, "s-k": {"session": "s-k", "host_id": LOT, "parent": ME}},
        {"s-k": "2026-12-14T11:00:00Z"}))
    assert [k["live"] for k in budget.children({"host_id": ME})] == [True]
    monkeypatch.setattr(sessions, "app_index", lambda cached=True: {})
    assert [k["live"] for k in budget.children({"host_id": ME})] == [False]
