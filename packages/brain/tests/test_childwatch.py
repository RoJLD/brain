"""Children stalled mid-lot (brain.childwatch, wi-brain-child-stalled-alert): a child whose process stopped with its
work unfinished is reported to its coordinator through ``brain alerts`` and its ``brain resume``."""

import json
import os
import shutil
import time
from datetime import datetime, timezone

import pytest
from brain import alerts, childwatch, sessions
from conftest import GIT_ENV, git_init, run_git

PARENT = "local_aaaaaaaa-0000-4000-8000-000000000001"
P_CLI = "aaaaaaaa-1111-4000-8000-000000000001"
CHILD = "local_bbbbbbbb-0000-4000-8000-000000000002"
C_CLI = "bbbbbbbb-1111-4000-8000-000000000002"
HOUR = 3600.0


@pytest.fixture(autouse=True)
def _git_env(monkeypatch):
    if not shutil.which("git"):
        pytest.skip("git not available")
    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ledger(brain_home, *events):
    d = brain_home / "ledger"
    d.mkdir(parents=True, exist_ok=True)
    with open(d / f"events-{datetime.now(timezone.utc):%Y-%m}.jsonl", "a", encoding="utf-8") as fh:
        fh.writelines(json.dumps(e) + "\n" for e in events)


def _start(sid, at, **keys):
    return {"event": "session_start", "session_id": sid, "at": _iso(at), **keys}


def _transcript(tmp_path, sid, records, hours_ago):
    f = tmp_path / "claude-config" / "projects" / "E--lab" / f"{sid}.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    t = time.time() - hours_ago * HOUR
    os.utime(f, (t, t))
    return f


def _asst(*blocks, stop="tool_use", model="claude-x"):
    return {"type": "assistant", "message": {"model": model, "stop_reason": stop, "content": list(blocks)}}


MID_TURN = [_asst({"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "pytest"}})]
REFUSED = [_asst({"type": "text", "text": "You've hit your usage limit."}, stop="end_turn", model="<synthetic>")]
DONE = [_asst({"type": "text", "text": "Done."}, stop="end_turn"),
        {"type": "system", "subtype": "stop_hook_summary"}]
ASKING = [_asst({"type": "tool_use", "id": "t2", "name": "AskUserQuestion", "input": {}})]


def _worktree(tmp_path, *, pushed=False, dirty=False, remote=True):
    """A child's worktree (``wt``, of the main checkout ``main``) with one commit of its own on its branch: pushed to
    a remote or not, a file left modified or not; ``remote=False``: a repo with no remote at all."""
    main = git_init(tmp_path / "main")
    (main / "a.txt").write_text("a\n", encoding="utf-8")
    run_git(main, "add", "-A")
    run_git(main, "commit", "-qm", "base")
    if remote:
        run_git(main, "remote", "add", "origin", str(git_init(tmp_path / "remote.git", bare=True)))
        run_git(main, "push", "-q", "origin", "main")
    wt = tmp_path / "wt"
    run_git(main, "worktree", "add", "-q", "-b", "claude/lot", str(wt))
    (wt / "b.txt").write_text("b\n", encoding="utf-8")
    run_git(wt, "add", "-A")
    run_git(wt, "commit", "-qm", "the child's work")
    if pushed:
        run_git(wt, "push", "-q", "origin", "claude/lot")
    if dirty:
        (wt / "a.txt").write_text("changed\n", encoding="utf-8")
    return wt


def _ledger_child(tmp_path, brain_home, records, hours_ago, folder=None, **wt):
    """A family the app does not know (a remote host: the ledger alone), the child silent ``hours_ago``."""
    folder = folder or _worktree(tmp_path, **wt)
    t0 = time.time() - (hours_ago + 1) * HOUR
    _ledger(brain_home, _start(P_CLI, t0 - 60, host_id=PARENT),
            _start(C_CLI, t0, host_id=CHILD, parent=PARENT, name="lot-x", cwd=str(folder)))
    _transcript(tmp_path, C_CLI, records, hours_ago)
    _transcript(tmp_path, P_CLI, DONE, 0.1)
    return folder


def test_a_child_stopped_mid_turn_with_commits_pushed_nowhere_is_stalled(tmp_path, brain_home):
    """The process stopped mid-turn hours ago, its commit never pushed: a warn to its parent."""
    folder = _ledger_child(tmp_path, brain_home, MID_TURN, 5)
    (row,) = childwatch.stalled()
    assert (row["key"], row["parent_key"], row["how"], row["unpushed"], row["dirty"]) == (CHILD, PARENT, "stale", 1, 0)
    assert row["folder"] == str(folder) and row["name"] == "lot-x" and row["silent_h"] >= 5
    assert childwatch.level(row) == "warn"
    text = childwatch.describe(row)
    assert "lot-x" in text and "1 commit(s) pushed nowhere" in text and "stopped mid-turn" in text
    assert f"a message to {CHILD}" in text


def test_a_turn_ended_on_a_usage_refusal_is_an_error_not_idle(tmp_path, brain_home):
    """The cockpit reads a ``<synthetic>`` end_turn as idle: here it is how the child stopped, at warn."""
    _ledger_child(tmp_path, brain_home, REFUSED, 4, dirty=True)
    (row,) = childwatch.stalled()
    assert (row["how"], row["dirty"], childwatch.level(row)) == ("error", 1, "warn")


def test_a_clean_end_is_info_and_finished_work_raises_nothing(tmp_path, brain_home):
    _ledger_child(tmp_path, brain_home, DONE, 4)
    (row,) = childwatch.stalled()
    assert (row["how"], childwatch.level(row)) == ("idle", "info")
    shutil.rmtree(tmp_path / "wt")   # its worktree removed: nothing left unfinished
    assert childwatch.stalled() == []


def test_a_refusal_that_does_not_end_the_turn_is_still_an_error(tmp_path, brain_home):
    """A real ``<synthetic>`` record may stop on ``stop_sequence``: the cockpit reads the turn as active, not stale."""
    rec = _asst({"type": "text", "text": "API Error"}, stop="stop_sequence", model="<synthetic>")
    _ledger_child(tmp_path, brain_home, [rec], 4)
    assert [r["how"] for r in childwatch.stalled()] == ["error"]


def test_pushed_work_is_not_unfinished(tmp_path, brain_home):
    _ledger_child(tmp_path, brain_home, MID_TURN, 5, pushed=True)
    assert childwatch.stalled() == []


def test_a_main_checkouts_files_are_not_the_childs(tmp_path, brain_home):
    """A main checkout's files are the checkout alert's (a child works in a worktree)."""
    _worktree(tmp_path, dirty=True)
    (tmp_path / "main" / "stray.txt").write_text("x\n", encoding="utf-8")
    _ledger_child(tmp_path, brain_home, MID_TURN, 5, folder=tmp_path / "main")
    assert childwatch.stalled() == []
    assert childwatch.git_work(str(tmp_path / "wt")) == {"dirty": 1, "unpushed": 1}


def test_a_repo_without_remote_counts_no_unpushed_commit(tmp_path):
    wt = _worktree(tmp_path, remote=False)
    assert childwatch.git_work(str(wt)) == {"dirty": 0, "unpushed": 0}


def test_a_failing_probe_never_takes_its_readers_down(tmp_path, brain_home, monkeypatch):
    def boom(**kwargs):
        raise ValueError("a path holding a NUL")
    monkeypatch.setattr(childwatch, "stalled", boom)
    assert childwatch.safe_stalled("status") == []
    assert childwatch.resume_line({"host_id": PARENT}) == ""


@pytest.mark.parametrize("hours", [1, 24 * 8])
def test_only_a_silence_between_the_hours_and_the_days_counts(tmp_path, brain_home, hours):
    _ledger_child(tmp_path, brain_home, MID_TURN, hours)
    assert childwatch.stalled() == []


def test_a_child_waiting_on_the_owner_is_left_to_the_queue(tmp_path, brain_home):
    _ledger_child(tmp_path, brain_home, ASKING, 5)
    assert childwatch.stalled() == []
    _transcript(tmp_path, C_CLI, DONE, 5)
    d = brain_home / "sessions"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{C_CLI}.report.json").write_text(json.dumps({"v": 1, "session": C_CLI, "blocked": True}), encoding="utf-8")
    assert childwatch.stalled() == []


def test_a_child_whose_session_ended_is_taken_as_archived(tmp_path, brain_home):
    """On a remote host the app's files are elsewhere: the archive's SessionEnd is all the ledger says of it (the
    false alarms of a first run: archived children with a worktree left); a later start reopens it."""
    _ledger_child(tmp_path, brain_home, MID_TURN, 5)
    _ledger(brain_home, {"event": "session_end", "session_id": C_CLI, "at": _iso(time.time() - 5 * HOUR)})
    assert childwatch.stalled() == []
    _ledger(brain_home, _start(C_CLI, time.time() - 4.5 * HOUR, host_id=CHILD, parent=PARENT))
    assert [r["key"] for r in childwatch.stalled()] == [CHILD]


def test_a_session_without_a_parent_is_not_a_child(tmp_path, brain_home):
    folder = _worktree(tmp_path)
    _ledger(brain_home, _start(C_CLI, time.time() - 9 * HOUR, host_id=CHILD, cwd=str(folder)))
    _transcript(tmp_path, C_CLI, MID_TURN, 5)
    assert childwatch.stalled() == []


def test_an_app_child_with_an_open_pr_is_stalled_and_an_archived_one_is_not(tmp_path, brain_home, monkeypatch):
    """The app's own file: its PR seen OPEN, its worktree path; archived, it is never reported."""
    d = tmp_path / "appdata" / "Claude-Data" / "claude_t" / "claude-code-sessions" / "acct" / "org"
    d.mkdir(parents=True)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    act = int((time.time() - 6 * HOUR) * 1000)

    def put(host, cli, archived=False, **extra):
        (d / f"{host}.json").write_text(json.dumps({
            "sessionId": host, "cliSessionId": cli, "title": "t", "createdAt": act - 1000, "lastActivityAt": act,
            "isArchived": archived, **extra}), encoding="utf-8")
    put(PARENT, P_CLI)
    put(CHILD, C_CLI, spawnedFrom={"sessionId": PARENT, "name": "lot-y"},
        prs=[{"repo": "o/r", "prNumber": 12, "state": "open"}, {"repo": "o/r", "prNumber": 9, "state": "MERGED"}],
        worktreePath=str(tmp_path / "gone"))
    _transcript(tmp_path, C_CLI, REFUSED, 6)
    (row,) = childwatch.stalled()
    assert (row["prs"], row["name"], row["how"], row["folder"]) == (["o/r#12"], "lot-y", "error", str(tmp_path / "gone"))
    assert "PR o/r#12 open" in childwatch.describe(row)
    put(CHILD, C_CLI, archived=True, spawnedFrom={"sessionId": PARENT, "name": "lot-y"},
        prs=[{"repo": "o/r", "prNumber": 12, "state": "OPEN"}])
    assert childwatch.stalled() == []


def test_the_alert_and_the_coordinators_resume_line(tmp_path, brain_home):
    _ledger_child(tmp_path, brain_home, MID_TURN, 5)
    rows = childwatch.stalled()
    (a,) = alerts.child_alerts(alerts.Config("brain"), rows)
    assert (a.key, a.level, a.source, a.subject) == (f"child:{CHILD}", "warn", "child", "lot-x")
    (b,) = alerts.child_alerts(alerts.Config("brain", levels={"child": "error"}), rows)
    assert b.level == "error"
    assert alerts.child_alerts(alerts.Config("brain"), None) == []
    assert "child" in alerts.SOURCES
    line = childwatch.resume_line({"host_id": PARENT, "session": P_CLI})
    assert line.startswith("Stalled children (1): child lot-x")
    assert childwatch.resume_line({"host_id": CHILD, "session": C_CLI}) == ""
    assert childwatch.resume_line({}) == ""


def test_of_project_carries_the_child_rows_for_the_brains_own_project(tmp_path, brain_home, monkeypatch):
    _ledger_child(tmp_path, brain_home, MID_TURN, 5)
    rows = childwatch.stalled()
    monkeypatch.setattr(alerts, "carries_engine", lambda p: p.name == "brain")
    monkeypatch.setattr(alerts, "probe_alerts", lambda cfg, rows: [])
    from brain import projects
    brain = projects.Project("brain", tmp_path / "b")
    other = projects.Project("acme", tmp_path / "a")
    got = alerts.of_project(brain, child_rows=rows, probe_rows=[])
    assert [a.key for a in got if a.source == "child"] == [f"child:{CHILD}"]
    assert not [a for a in alerts.of_project(other, child_rows=rows, probe_rows=[]) if a.source == "child"]
    assert sessions.short(CHILD) in childwatch.describe(rows[0])
