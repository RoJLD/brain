"""A filling filesystem, said to the session at zero token (wi-brain-temp-full-alert): brain.tempfull.notice, at the
session's start (brain.stacks.hook_main) and after a tool call (brain.budget.hook_main)."""

import io
import json
import os
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path

import pytest
from test_capture import PLUGIN, _bash

from brain import budget, midsession, stacks, tempfull, tempsweep


class Disk:
    """A filesystem's statvfs, whose free blocks a test sets; ``root``: the blocks kept for root."""
    f_blocks, f_bfree, f_files, f_ffree, root = 100, 90, 1000, 900, 0

    @property
    def f_bavail(self):
        return max(0, self.f_bfree - self.root)


def told(sid: str, *, start: bool = False) -> str:
    """The notice as a hook gives it: printed, then remembered."""
    text, printed = tempfull.notice(sid, start=start)
    printed()
    return text


@pytest.fixture
def disk(tmp_path, monkeypatch, brain_home):
    """A filesystem whose use a test sets, the hooks' only root."""
    fs = Disk()
    monkeypatch.setattr(os, "statvfs", lambda p: fs, raising=False)
    monkeypatch.setattr(tempfull, "HOOK_ROOTS", (str(tmp_path),))
    return fs


def test_a_session_hears_it_once_and_again_when_its_level_rises(tmp_path, disk):
    assert told("s-1") == ""
    disk.f_ffree = 280   # 72 % of its inodes, its space free: the outage of 2026-12-23
    said = told("s-1")
    assert f"{tmp_path.as_posix()}'s filesystem uses 72 % of its inodes" in said and "brain tidy" in said
    assert "of its space" not in said
    assert told("s-1") == "" and told("s-2") == said   # once per session
    disk.f_ffree = 200
    assert told("s-1") == ""   # 80 %: the same level
    disk.f_ffree = 140
    assert "86 % of its inodes" in told("s-1")
    disk.f_bfree = 4
    assert "96 % of its space and 86 % of its inodes" in told("s-1")
    assert told("s-1") == ""


def test_a_level_left_is_forgotten_only_once_well_below_it(disk):
    disk.f_bfree = 29
    assert told("s-1")
    for free in (31, 29, 34, 28):   # around the threshold: said once
        disk.f_bfree = free
        assert told("s-1") == ""
    disk.f_bfree = 60   # emptied
    assert told("s-1") == ""
    disk.f_bfree = 20
    assert "80 % of its space" in told("s-1")   # it fills again: said again


def test_the_notice_never_raises_and_a_tool_call_never_repeats_what_it_cannot_remember(tmp_path, disk, brain_home,
                                                                                       monkeypatch):
    disk.f_bfree = 10
    assert told("") == "" and told("../x") == ""   # no session to remember it for
    assert "90 % of its space" in told("", start=True)   # a start is one moment: said
    brain_home.mkdir(exist_ok=True)
    midsession.state_dir().write_text("a file, not a folder", encoding="utf-8")
    assert told("s-1") == "" and "90 %" in told("s-1", start=True)

    def gone(p):
        raise OSError("gone")
    monkeypatch.setattr(os, "statvfs", gone, raising=False)
    assert told("s-3", start=True) == ""


def test_the_hooks_look_at_tmp_and_the_home_disk(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfull, "HOOK_ROOTS", None)
    assert tempfull.hook_roots() == []   # under pytest: the machine's own disks never reach a test
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    got = tempfull.hook_roots()
    assert tmp_path in got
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
    assert 0 < due <= tempfull.LOOK_S <= 600


def test_an_old_sessions_level_is_pruned(disk, brain_home):
    disk.f_bfree = 10
    assert told("s-1")
    (f,) = midsession.state_dir().glob("s-1.*")
    old = time.time() - (midsession.KEEP_DAYS + 1) * 86400
    os.utime(f, (old, old))
    midsession._prune()
    assert not f.exists()


def test_a_full_disk_reads_full_though_blocks_are_kept_for_root(tmp_path, disk):
    """ext4 keeps 5 % for root: a user's writes fail while those are free, and df says 100 %."""
    disk.root, disk.f_bfree = 5, 5
    assert tempfull.used(tmp_path)[0] == 100
    assert "100 % of its space" in told("s-1")


def test_a_line_due_at_a_subagents_call_is_said_at_the_main_threads_first_one(tmp_path, disk, brain_home, capsys):
    """Calls in any order, through budget.sh itself: Python starts once for the subagents, whatever their number, then
    for the main thread's first call, which is told; and never while nothing is due."""
    bash = _bash()
    if not bash:
        pytest.skip("no bash")
    t = tmp_path / "s-1.jsonl"
    t.write_text("", encoding="utf-8")
    ran, fake = tmp_path / "ran", tmp_path / "fake-python"
    fake.write_text(f"#!/usr/bin/env bash\necho ran >> '{ran.as_posix()}'\n", encoding="utf-8", newline="\n")
    fake.chmod(0o755)
    env = dict(os.environ, BRAIN_HOME=str(brain_home), BRAIN_PYTHON=fake.as_posix(), CLAUDE_PLUGIN_ROOT=str(PLUGIN))

    def call(agent: str = "") -> str:
        """'-' when bash starts no Python, else what the hook says."""
        payload = json.dumps({"session_id": "s-1", "transcript_path": str(t), "cwd": str(tmp_path),
                              **({"agent_id": agent} if agent else {}), "tool_input": {"command": "ls"}})
        ran.unlink(missing_ok=True)
        out = subprocess.run([bash, str(PLUGIN / "hooks" / "budget.sh")], input=payload, capture_output=True, text=True,
                             env=env, timeout=60)
        assert out.returncode == 0 and out.stdout == ""
        if not ran.exists():
            return "-"
        assert budget.hook_main(["PostToolUse"], io.StringIO(payload)) == 0
        return _context(capsys.readouterr().out)
    assert [call(), call("a-1"), call(), call("a-2")] == ["", "-", "-", "-"]   # nothing due
    disk.f_bfree = 2
    os.utime(budget.state_dir() / "s-1.mark", (0, 0))   # the next look's time came
    assert [call("a-1"), call("a-1"), call("a-2"), call("a-1")] == ["", "-", "-", "-"]
    assert "98 % of its space" in call()
    assert [call("a-1"), call(), call("a-2"), call()] == ["-"] * 4   # said once
    os.utime(budget.state_dir() / "s-1.mark", (0, 0))
    assert [call("a-1"), call()] == ["", "-"]   # nothing owed any more: a subagent's call looks as before


def test_a_disk_too_full_to_note_what_is_owed_still_leaves_it_to_the_main_threads_next_call(tmp_path, disk, monkeypatch,
                                                                                            capsys):
    t = tmp_path / "s-1.jsonl"
    t.write_text("", encoding="utf-8")
    payload = json.dumps({"session_id": "s-1", "transcript_path": str(t), "cwd": str(tmp_path), "agent_id": "a-1"})

    def full(*a, **kw):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(Path, "touch", full)
    disk.f_bfree = 2
    assert budget.hook_main(["PostToolUse"], io.StringIO(payload)) == 0 and capsys.readouterr().out == ""
    assert (budget.state_dir() / "s-1.mark").stat().st_mtime < t.stat().st_mtime   # past: Python starts


def test_the_watch_off_says_nothing_of_the_disks_after_a_tool_call(tmp_path, disk, monkeypatch, capsys):
    disk.f_bfree = 2
    monkeypatch.setenv("BRAIN_BUDGET_WATCH", "0")
    payload = json.dumps({"session_id": "s-1", "transcript_path": str(tmp_path / "t"), "cwd": str(tmp_path)})
    assert budget.hook_main(["PostToolUse"], io.StringIO(payload)) == 0 and capsys.readouterr().out == ""


def test_the_disk_that_holds_the_memory_is_full_said_anyway_and_what_was_said_kept(disk, brain_home, monkeypatch):
    disk.f_bfree = 25
    assert told("s-1")

    def full(*a, **kw):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(Path, "write_text", full)
    disk.f_bfree = 10
    assert told("s-1") == ""   # 90 %: not at each look
    disk.f_bfree = 1
    assert "99 % of its space" in told("s-1")
    assert list(json.loads((midsession.state_dir() / "s-1.temp").read_text(encoding="utf-8")).values()) == [70]


def test_a_start_says_it_even_when_it_cannot_be_remembered(tmp_path, disk, capsys):
    disk.f_bfree = 20
    assert stacks.hook_main(["SessionStart"], io.StringIO(json.dumps({"cwd": str(tmp_path)}))) == 0   # no session id
    assert "80 % of its space" in _context(capsys.readouterr().out)


def test_doctor_warns_of_the_home_disk_too(tmp_path, disk):
    assert tempsweep.warnings(meminfo=str(tmp_path / "none")) == []
    disk.f_bfree = 20
    assert any("80 % of its space" in w for w in tempsweep.warnings(meminfo=str(tmp_path / "none")))


@pytest.mark.skipif(os.name == "nt", reason="Windows has no /tmp to fall back on")
def test_a_disk_so_full_that_no_temp_folder_takes_a_file_is_still_looked_at(monkeypatch):
    """/tmp, /var/tmp and home on one full disk: gettempdir writes a probe, and raises."""
    import tempfile

    def none():
        raise FileNotFoundError("No usable temporary directory found")
    monkeypatch.setattr(tempfile, "gettempdir", none)
    monkeypatch.setattr(tempfull, "HOOK_ROOTS", None)
    for v in ("PYTEST_CURRENT_TEST", "TMPDIR", "TEMP", "TMP", "CLAUDE_CODE_TMPDIR"):
        monkeypatch.delenv(v, raising=False)
    assert tempfull.hook_roots() == [Path("/tmp"), Path("/tmp"), Path.home()]
    assert isinstance(tempsweep.temp_roots(), list) and isinstance(tempsweep.warnings(), list)


def test_a_hook_killed_before_it_prints_says_it_at_its_next_look(tmp_path, disk, monkeypatch, capsys):
    disk.f_bfree = 20
    t = tmp_path / "s-1.jsonl"
    t.write_text("", encoding="utf-8")
    payload = json.dumps({"session_id": "s-1", "transcript_path": str(t), "cwd": str(tmp_path)})

    def killed(*a, **kw):
        raise KeyboardInterrupt
    for mod, name, event in ((stacks, "load", "SessionStart"), (budget, "print", "PostToolUse")):
        with monkeypatch.context() as m:
            m.setattr(mod, name, killed, raising=False)
            assert mod.hook_main([event], io.StringIO(payload)) == 0
        assert capsys.readouterr().out == ""
    assert stacks.hook_main(["SessionStart"], io.StringIO(payload)) == 0
    assert "80 % of its space" in _context(capsys.readouterr().out) and told("s-1") == ""


def test_a_filesystem_without_inodes_is_judged_by_its_space(tmp_path, disk):
    """btrfs reports none."""
    disk.f_files = disk.f_ffree = 0
    disk.f_bfree = 20
    assert tempfull.used(tmp_path) == (80, 0.0) and "80 % of its space:" in told("s-1")


def test_two_folders_of_one_filesystem_are_said_once(tmp_path, disk, monkeypatch):
    (tmp_path / "b").mkdir()
    monkeypatch.setattr(tempfull, "HOOK_ROOTS", (str(tmp_path), str(tmp_path / "b"), str(tmp_path / "none")))
    disk.f_bfree = 20
    assert told("s-1").count("filesystem uses") == 1


def test_a_look_that_fails_never_drops_what_else_a_hook_says(tmp_path, disk, monkeypatch, capsys, brain_home):
    def broken(sid):
        raise RuntimeError("no look")
    monkeypatch.setattr(tempfull, "_judge", broken)
    monkeypatch.setattr(budget, "check", lambda data: "the budget's notice")
    monkeypatch.setattr(stacks, "hook_contract_notes", lambda: ["a contract's note"])
    payload = json.dumps({"session_id": "s-1", "transcript_path": "t", "cwd": str(tmp_path)})
    assert budget.hook_main(["PostToolUse"], io.StringIO(payload)) == 0
    assert _context(capsys.readouterr().out) == "the budget's notice"
    assert stacks.hook_main(["SessionStart"], io.StringIO(payload)) == 0
    assert "a contract's note" in _context(capsys.readouterr().out)
    assert "temp-full: RuntimeError" in (brain_home / "ledger" / "errors.log").read_text(encoding="utf-8")


def test_a_look_that_hangs_never_keeps_the_budgets_notice(tmp_path, disk, monkeypatch, capsys):
    """A network disk that is away: the hook was killed at its timeout, the notice marked given and never said."""
    free = threading.Event()
    monkeypatch.setattr(tempfull, "notice", lambda sid: free.wait(20) and ("late", lambda: None))
    monkeypatch.setattr(budget, "check", lambda data: "the budget's notice")
    monkeypatch.setattr(budget, "LOOK_WAIT_S", 0.2, raising=False)
    payload = json.dumps({"session_id": "s-1", "transcript_path": "t", "cwd": str(tmp_path)})
    began = time.monotonic()
    try:
        assert budget.hook_main(["PostToolUse"], io.StringIO(payload)) == 0
        assert _context(capsys.readouterr().out) == "the budget's notice" and time.monotonic() - began < 10
    finally:
        free.set()


def test_a_quiet_tool_call_starts_no_process_and_reads_the_sessions_level_alone(tmp_path, disk, monkeypatch, capsys):
    """The hook runs after the tool calls of every session: what the disks add to one that has nothing to say."""
    t = tmp_path / "s-1.jsonl"
    t.write_text("", encoding="utf-8")
    payload = json.dumps({"session_id": "s-1", "transcript_path": str(t), "cwd": str(tmp_path)})
    seen, on = [], []
    sys.addaudithook(lambda event, args: seen.append((event, str(args[0])))
                     if on and event in ("open", "subprocess.Popen", "os.posix_spawn", "os.fork") else None)

    def call() -> Counter:
        seen.clear()
        on.append(1)
        try:
            assert budget.hook_main(["PostToolUse"], io.StringIO(payload)) == 0
        finally:
            on.clear()
        assert capsys.readouterr().out == ""
        return Counter(seen)
    call()   # its modules loaded, its state written
    with monkeypatch.context() as m:
        m.setattr(budget, "_disks", lambda sid, agent: ("", None))
        without = call()
    more = {(event, Path(name).name) for event, name in call() - without if ".tmp" not in name}
    assert more <= {("open", "s-1.temp")}


@pytest.mark.skipif(os.name == "nt", reason="two folders' devices, by os.stat")
def test_one_btrfs_disk_seen_through_two_subvolumes_is_said_once(tmp_path, disk, monkeypatch):
    """Each subvolume has a device of its own, and no inodes; the blocks are the one disk's."""
    for name in ("root", "home"):
        (tmp_path / name).mkdir()
    real = os.stat
    monkeypatch.setattr(os, "stat", lambda p, *a, **kw: os.stat_result(
        [*real(p, *a, **kw)[:2], 77 if str(p).endswith("home") else 76, *real(p, *a, **kw)[3:]]))
    monkeypatch.setattr(tempfull, "HOOK_ROOTS", (str(tmp_path / "root"), str(tmp_path / "home")))
    disk.f_bfree = 20
    assert told("s-1").count("filesystem uses") == 2   # they have inodes: two disks that happen to be alike
    disk.f_files = disk.f_ffree = 0
    assert told("s-2").count("filesystem uses") == 1
