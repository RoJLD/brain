"""The commands a session moved to the background and the session-end reaper (wi-brain-orphan-process-watch, part 2):
the capture hook records the backgrounded call's process, the SessionEnd hook stops the session's own survivors (its
group, a child that left it, never another session's or a pid reused since) and lists them on its event."""

import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from test_capture import PLUGIN, _bash, _ledger

from brain import background, capture

CLAUDE = Path(__file__).parent / "fixtures" / "claude" / "hooks"
linux = pytest.mark.skipif(not Path("/proc/self/stat").exists() or sys.platform == "win32",
                           reason="the pid is found through /proc")


def _payload(sid: str, output: Path, task: str = "b1", command: str = "sleep 60") -> dict:
    p = json.loads((CLAUDE / "post-tool-use-background.json").read_text(encoding="utf-8"))
    p["session_id"] = sid
    p["tool_input"]["command"] = command
    p["tool_response"].update(backgroundTaskId=task, backgroundOutputPath=str(output))
    return p


def _run(event, payload, *extra):
    return capture.main([event, *extra], stdin=io.StringIO(json.dumps(payload)))


def _spawn(output: Path, script: str = "sleep 60") -> subprocess.Popen:
    """A shell the way the harness starts a background call: its own session, its output in a file."""
    fh = open(output, "w", encoding="utf-8")   # noqa: SIM115 - the child keeps it
    proc = subprocess.Popen(["bash", "-c", script], stdout=fh, stderr=fh, stdin=subprocess.DEVNULL,
                            start_new_session=True)
    fh.close()
    return proc


def _gone(proc: subprocess.Popen, within: float = 3.0) -> bool:
    try:
        proc.wait(timeout=within)
        return True
    except subprocess.TimeoutExpired:
        return False


@pytest.fixture
def procs():
    started: list[subprocess.Popen] = []
    yield started
    for p in started:   # never leave one behind, whatever the test did
        if p.poll() is None:
            try:
                os.killpg(p.pid, 9)
            except OSError:
                p.kill()
            p.wait(timeout=5)


def test_the_payload_fixture_is_what_capture_reads():
    payload = json.loads((CLAUDE / "post-tool-use-background.json").read_text(encoding="utf-8"))
    assert capture.payload_contract("post-tool-use", payload) == []
    assert payload["tool_response"]["backgroundTaskId"] and payload["tool_response"]["backgroundOutputPath"]


def test_a_call_not_run_in_the_background_records_nothing(brain_home):
    fixture = json.loads((CLAUDE / "post-tool-use.json").read_text(encoding="utf-8"))
    assert _run("post-tool-use", fixture, "background") == 0
    assert not list((brain_home / "sessions").glob("*.background.jsonl")) if (brain_home / "sessions").exists() \
        else True
    assert background.started_line({**fixture, "tool_name": "Read"}, "t") is None


def test_a_call_already_done_is_recorded_without_a_pid(brain_home, tmp_path):
    out = tmp_path / "b0.output"
    out.write_text("done\n", encoding="utf-8")
    assert _run("post-tool-use", _payload("s-0", out, "b0"), "background") == 0
    (line,) = background.read("s-0")
    assert line["event"] == "started" and line["task"] == "b0" and line["pid"] is None and line["v"] == 1
    assert background.reap("s-0", "t") == []


def test_secrets_are_dropped_from_the_recorded_command(brain_home, tmp_path):
    key = "sk-ant-" + "api03-" + "Xy7Qa9Lm2Pz4" * 3
    out = tmp_path / "b9.output"
    out.write_text("", encoding="utf-8")
    _run("post-tool-use", _payload("s-9", out, "b9", f"ANTHROPIC_API_KEY={key} sleep 9"), "background")
    assert key not in (brain_home / "sessions" / "s-9.background.jsonl").read_text(encoding="utf-8")


def test_a_secret_across_the_cut_is_scanned_before_the_command_is_cut(brain_home, tmp_path):
    key = "sk-ant-" + "api03-" + "Xy7Qa9Lm2Pz4" * 3
    out = tmp_path / "b8.output"
    out.write_text("", encoding="utf-8")
    pad = "echo " + "x" * (background.COMMAND_MAX - 42) + " && "
    assert len(pad + "ANTHROPIC_API_KEY=") == background.COMMAND_MAX - 15   # the key starts 15 characters before the cut
    line = background.started_line(_payload("s-8", out, "b8", f"{pad}ANTHROPIC_API_KEY={key} sleep 9"), "t")
    assert len(line["command"]) <= background.COMMAND_MAX
    assert "sk-ant-" not in line["command"] and "Xy7Q" not in line["command"]


def test_a_long_command_is_scanned_up_to_its_bound_only(brain_home, tmp_path, monkeypatch):
    """The review of brain #467: the scan's cost grows faster than its text; a long unbroken token must not hold the
    capture hook past its deadline."""
    seen = []
    monkeypatch.setattr(background.secretscan, "clean_text", lambda t: (seen.append(len(t)), (t, 0))[1])
    out = tmp_path / "b7.output"
    out.write_text("", encoding="utf-8")
    line = background.started_line(_payload("s-7", out, "b7", "echo " + "y" * 200_000), "t")
    assert seen == [background.SCAN_MAX] and len(line["command"]) == background.COMMAND_MAX


def test_an_id_that_is_a_path_is_refused(brain_home):
    assert background.file_for("../x") is None and background.file_for("a/b") is None
    assert background.read("../../etc/passwd") == []


@linux
def test_session_end_stops_the_sessions_background_group_and_logs_it(brain_home, tmp_path, procs):
    out = tmp_path / "b1.output"
    shell = _spawn(out, "sleep 60 & sleep 61; wait")
    procs.append(shell)
    time.sleep(0.2)
    assert _run("post-tool-use", _payload("s-1", out), "background") == 0
    (line,) = background.read("s-1")
    assert line["pid"] == shell.pid and line["pgid"] == shell.pid and line["start"]
    kids = background.descendants(shell.pid)
    assert len(kids) == 2
    assert _run("session-end", {"session_id": "s-1", "reason": "other"}) == 0
    assert _gone(shell)
    time.sleep(0.2)
    assert not [k for k in kids if background.alive(k)]
    end = [e for e in _ledger(brain_home, "events") if e["event"] == "session_end"][-1]
    assert end["stopped"] == [{"task": "b1", "pid": shell.pid, "command": "sleep 60"}]
    assert background.read("s-1")[-1]["event"] == "stopped"
    assert _run("session-end", {"session_id": "s-1", "reason": "other"}) == 0   # twice: nothing more
    assert "stopped" not in [e for e in _ledger(brain_home, "events") if e["event"] == "session_end"][-1]


@linux
def test_a_child_that_left_the_group_but_writes_the_file_is_stopped(brain_home, tmp_path, procs):
    out = tmp_path / "b2.output"
    shell = _spawn(out, "setsid sleep 62 & sleep 63; wait")
    procs.append(shell)
    time.sleep(0.3)
    _run("post-tool-use", _payload("s-2", out, "b2"), "background")
    escaped = [p for p in background.writers([str(out)]) if os.getpgid(p) != shell.pid]
    assert escaped
    background.reap("s-2", "t")
    time.sleep(0.3)
    assert _gone(shell) and not [p for p in escaped if background.alive(p)]


@linux
def test_a_task_whose_shell_is_gone_is_listed_for_the_child_still_writing_its_file(brain_home, tmp_path, procs):
    out = tmp_path / "b7.output"
    shell = _spawn(out, "setsid sleep 64 & sleep 0.5")
    procs.append(shell)
    time.sleep(0.2)
    _run("post-tool-use", _payload("s-7", out, "b7"), "background")
    assert _gone(shell)
    (left,) = background.writers([str(out)])
    stopped = background.reap("s-7", "t")
    assert [s["task"] for s in stopped] == ["b7"]
    time.sleep(0.3)
    assert not background.alive(left)


def test_the_reaper_protects_its_whole_ancestry():
    keep = background._protected()
    p = os.getpid()
    while p and p > 1:
        assert p in keep
        p = background.ppid_of(p)


@linux
def test_another_sessions_process_is_never_stopped(brain_home, tmp_path, procs):
    mine, theirs = tmp_path / "b3.output", tmp_path / "b4.output"
    a, b = _spawn(mine), _spawn(theirs)
    procs += [a, b]
    time.sleep(0.2)
    _run("post-tool-use", _payload("s-3", mine, "b3"), "background")
    _run("post-tool-use", _payload("s-4", theirs, "b4"), "background")
    _run("session-end", {"session_id": "s-3", "reason": "other"})
    assert _gone(a) and b.poll() is None


@linux
def test_a_pid_reused_since_is_never_stopped(brain_home, tmp_path, procs):
    out = tmp_path / "b5.output"
    shell = _spawn(out)
    procs.append(shell)
    time.sleep(0.2)
    line = background.started_line(_payload("s-5", out, "b5"), "t")
    line["start"] = str(int(line["start"]) - 1)   # another process that had this pid
    f = background.file_for("s-5")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(line) + "\n", encoding="utf-8")
    out.unlink()   # and nothing writes the recorded file any more
    assert background.reap("s-5", "t") == []
    assert shell.poll() is None


@linux
def test_the_reaper_never_stops_itself_its_parent_or_its_group():
    keep = background._protected()
    assert {os.getpid(), os.getppid(), os.getpgid(0), 1} <= keep


@linux
def test_the_hook_script_records_a_background_call_end_to_end(brain_home, tmp_path, procs):
    bash = _bash()
    if not bash:
        pytest.skip("no bash")
    out = tmp_path / "b6.output"
    shell = _spawn(out)
    procs.append(shell)
    time.sleep(0.2)
    env = dict(os.environ, BRAIN_HOME=str(brain_home), BRAIN_PYTHON=sys.executable)
    for p in (json.loads((CLAUDE / "post-tool-use.json").read_text(encoding="utf-8")), _payload("s-6", out, "b6")):
        r = subprocess.run([bash, str(PLUGIN / "hooks" / "capture.sh"), "post-tool-use", "background"],
                           input=json.dumps(p), capture_output=True, text=True, env=env, timeout=60)
        assert r.returncode == 0 and r.stdout == ""
    assert [ln["task"] for ln in background.read("s-6")] == ["b6"]
    assert len(list((brain_home / "sessions").glob("*.background.jsonl"))) == 1


def test_hooks_json_runs_the_background_capture_on_every_shell_call():
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    found = [m for m in hooks["PostToolUse"] if any("post-tool-use background" in h["command"] for h in m["hooks"])]
    assert len(found) == 1 and found[0]["matcher"] == "^(Bash|PowerShell)$"
    (h,) = found[0]["hooks"]
    assert h["async"] is True and "if" not in h
