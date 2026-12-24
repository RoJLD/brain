"""A filling filesystem, said to the session at zero token (wi-brain-temp-full-alert): brain.tempsweep.notice, at the
session's start (brain.stacks.hook_main) and after a tool call (brain.budget.hook_main)."""

import io
import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from brain import budget, midsession, stacks, tempsweep


@pytest.fixture
def disk(tmp_path, monkeypatch, brain_home):
    """A filesystem whose use a test sets, the hooks' only root."""
    fs = SimpleNamespace(f_blocks=100, f_bfree=90, f_files=1000, f_ffree=900)
    monkeypatch.setattr(os, "statvfs", lambda p: fs, raising=False)
    monkeypatch.setattr(tempsweep, "HOOK_ROOTS", (str(tmp_path),))
    return fs


def test_a_session_hears_it_once_and_again_when_its_level_rises(tmp_path, disk):
    assert tempsweep.notice("s-1") == ""
    disk.f_ffree = 280   # 72 % of its inodes, its space free: the outage of 2026-12-23
    said = tempsweep.notice("s-1")
    assert f"{tmp_path.as_posix()}'s filesystem uses 72 % of its inodes" in said and "brain tidy" in said
    assert "of its space" not in said
    assert tempsweep.notice("s-1") == "" and tempsweep.notice("s-2") == said   # once per session
    disk.f_ffree = 200
    assert tempsweep.notice("s-1") == ""   # 80 %: the same level
    disk.f_ffree = 140
    assert "86 % of its inodes" in tempsweep.notice("s-1")
    disk.f_bfree = 4
    assert "96 % of its space and 86 % of its inodes" in tempsweep.notice("s-1")
    assert tempsweep.notice("s-1") == ""


def test_a_level_left_is_forgotten_only_once_well_below_it(disk):
    disk.f_bfree = 29
    assert tempsweep.notice("s-1")
    for free in (31, 29, 34, 28):   # around the threshold: said once
        disk.f_bfree = free
        assert tempsweep.notice("s-1") == ""
    disk.f_bfree = 60   # emptied
    assert tempsweep.notice("s-1") == ""
    disk.f_bfree = 20
    assert "80 % of its space" in tempsweep.notice("s-1")   # it fills again: said again


def test_the_notice_never_raises_and_a_tool_call_never_repeats_what_it_cannot_remember(tmp_path, disk, brain_home,
                                                                                       monkeypatch):
    disk.f_bfree = 10
    assert tempsweep.notice("") == "" and tempsweep.notice("../x") == ""   # no session to remember it for
    assert "90 % of its space" in tempsweep.notice("", start=True)   # a start is one moment: said
    brain_home.mkdir(exist_ok=True)
    midsession.state_dir().write_text("a file, not a folder", encoding="utf-8")
    assert tempsweep.notice("s-1") == "" and "90 %" in tempsweep.notice("s-1", start=True)

    def gone(p):
        raise OSError("gone")
    monkeypatch.setattr(os, "statvfs", gone, raising=False)
    assert tempsweep.notice("s-3", start=True) == ""


def test_the_hooks_look_at_tmp_and_the_home_disk(monkeypatch):
    monkeypatch.setattr(tempsweep, "HOOK_ROOTS", None)
    assert tempsweep.hook_roots() == []   # under pytest: the machine's own disks never reach a test
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    got = tempsweep.hook_roots()
    assert Path.home() in got and (os.name == "nt" or Path("/tmp") in got)


def _context(out: str) -> str:
    return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""


def test_the_start_says_it_then_the_tool_calls_stay_quiet_until_the_level_changes(tmp_path, disk, capsys):
    disk.f_ffree = 280
    t = tmp_path / "s-1.jsonl"
    t.write_text("", encoding="utf-8")
    payload = json.dumps({"session_id": "s-1", "transcript_path": str(t), "cwd": str(tmp_path)})
    assert stacks.hook_main(["SessionStart"], io.StringIO(payload)) == 0
    assert "72 % of its inodes" in _context(capsys.readouterr().out)

    def tool(**more) -> str:
        assert budget.hook_main(["PostToolUse"], io.StringIO(json.dumps({**json.loads(payload), **more}))) == 0
        return _context(capsys.readouterr().out)
    assert tool() == ""
    disk.f_ffree = 100
    assert tool(agent_id="a-1") == ""   # a subagent's call leaves it to the main thread's
    assert "90 % of its inodes" in tool() and tool() == ""


def test_the_tool_hook_looks_again_within_ten_minutes_even_with_nothing_left_to_watch(tmp_path, disk):
    """budget.sh starts no Python until the mark's time: a session whose watch was over never looked again."""
    t = tmp_path / "s-1.jsonl"
    t.write_text("", encoding="utf-8")
    state = budget._new("s-1", str(t))
    state["texts"] = budget.BRIEF_TEXTS
    assert budget.next_check(state) == budget.DONE_S
    budget.check({"session_id": "s-1", "transcript_path": str(t), "cwd": str(tmp_path)})
    due = (budget.state_dir() / "s-1.mark").stat().st_mtime - time.time()
    assert 0 < due <= tempsweep.LOOK_S <= 600


def test_an_old_sessions_level_is_pruned(disk, brain_home):
    disk.f_bfree = 10
    assert tempsweep.notice("s-1")
    (f,) = midsession.state_dir().glob("s-1.*")
    old = time.time() - (midsession.KEEP_DAYS + 1) * 86400
    os.utime(f, (old, old))
    midsession._prune()
    assert not f.exists()
