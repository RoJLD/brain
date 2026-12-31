"""The commands a session moved to the background and the session-end reaper (wi-brain-orphan-process-watch, part 2):
the capture hook records the backgrounded call's process, the SessionEnd hook stops the session's own survivors (its
group, a child that left it, never another session's or a pid reused since) and lists them on its event."""

import io
import json
import os
import random
import signal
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


# --- what a session waits for (wi-brain-background-wait), read from its transcript ---

SID = "bbbbbbbb-0000-4000-8000-00000000000b"
NOW = 1_793_707_200.0   # 2026-11-03T12:00:00Z


def _at(minutes: float) -> str:
    """``minutes`` before NOW."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 60 * minutes))


def _use(i, tool, minutes, **inp):
    return {"type": "assistant", "timestamp": _at(minutes), "message": {"content": [
        {"type": "tool_use", "id": f"toolu_{i}", "name": tool, "input": inp}]}}


def _answer(i, minutes, text="ok", **res):
    return {"type": "user", "timestamp": _at(minutes), "toolUseResult": res, "message": {"content": [
        {"type": "tool_result", "tool_use_id": f"toolu_{i}", "content": text}]}}


def _shell(i, minutes, command, task):
    return [_use(i, "Bash", minutes, command=command), _answer(i, minutes, backgroundTaskId=task, stdout="")]


def _agent(i, minutes, task, kind="Explore", **inp):
    return [_use(i, "Agent", minutes, subagent_type=kind, description="Map the lab", **inp),
            _answer(i, minutes, status="async_launched", isAsync=True, agentId=task)]


def _note(task, minutes, status="completed", queued=True):
    text = (f"<task-notification>\n<task-id>{task}</task-id>\n<tool-use-id>x</tool-use-id>\n"
            + (f"<status>{status}</status>\n" if status else "<event>line</event>\n") + "</task-notification>")
    return {"type": "queue-operation", "operation": "enqueue", "timestamp": _at(minutes), "content": text} if queued \
        else {"type": "user", "timestamp": _at(minutes), "origin": {"kind": "task-notification"},
              "message": {"content": text}}


@pytest.fixture
def awaited(tmp_path, monkeypatch):
    """What the session of these records waits for at NOW."""
    monkeypatch.setattr(background, "_booted", lambda now: 0.0)   # a CI runner may have started a minute ago

    def read(*records):
        f = tmp_path / "claude-config" / "projects" / "E--lab" / f"{SID}.jsonl"
        f.parent.mkdir(parents=True, exist_ok=True)
        flat = list(records)
        while any(isinstance(x, list) for x in flat):
            flat = [r for x in flat for r in (x if isinstance(x, list) else [x])]
        f.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in flat), encoding="utf-8")
        return background.awaited(SID, NOW)
    return read


def test_a_session_waits_for_a_command_since_when_and_as_long_as_usual(awaited):
    """What it runs, its age, the median of the earlier runs of the same words, options and numbers aside; one that
    failed or was stopped says nothing of how long it takes, nor does another file's."""
    before = [_shell(1, 200, "cd /lab && pytest tests -q", "b1"), _note("b1", 185),
              _shell(2, 170, "cd /lab && pytest -x tests", "b2"), _note("b2", 159, queued=False),
              _shell(3, 150, "pytest tests", "b3"), _note("b3", 149, "failed"),
              _shell(5, 140, "pytest tests/test_x.py", "b5"), _note("b5", 139)]
    (w,) = awaited(before, _shell(4, 12, "cd /lab && pytest tests -n 4", "b4"))
    assert w == {"task": "b4", "kind": "command", "what": "pytest tests", "since": _at(12), "for_s": 720,
                 "usual_s": 780, "range_s": [660, 900], "runs": 2}
    assert background.wait_text(w) == "command `pytest tests`, since 11:48 UTC (12 min; usually 13 min, 2 runs)"


def test_no_usual_duration_is_said_when_none_is_known(awaited):
    (w,) = awaited(_shell(1, 60, "make docs", "b1"), _note("b1", 55), _shell(2, 3, "pytest tests", "b2"))
    assert "usual_s" not in w and "runs" not in w
    assert background.wait_text(w) == "command `pytest tests`, since 11:57 UTC (3 min)"
    (w,) = awaited(_shell(1, 60, "pytest tests", "b1"), _note("b1", 55), _shell(2, 3, "pytest tests -q", "b2"))
    assert background.wait_text(w).endswith("(3 min; 5 min the time before)")
    (w,) = awaited(_shell(1, 90, "pytest tests", "b1"), _note("b1", 85), _shell(2, 80, "pytest tests", "b2"),
                   _note("b2", 40), _shell(3, 3, "pytest tests", "b3"))
    assert background.wait_text(w).endswith("(3 min; 5 min to 40 min before, 2 runs)")   # no usual time in that


def test_the_runs_of_one_kind_share_their_words():
    for one, other, same in (("python train.py --n 4", "python -u train.py", True), ("python a.py", "python b.py", False),
                             ("uv run pytest", "uv run ruff check", False), ("npm run dev", "npm run test", False),
                             ("npx tsc", "npx eslint", False), ("timeout 60 pytest a", "timeout 90 pytest b", False),
                             ("timeout 60 pytest a", "timeout 90 pytest a", True),
                             ("cd /a && make", "cd /b && make", True), ("sleep 5", "sleep 5", True),
                             ("sleep 5", "sleep 3600", False), ("python - <<E\na\nE", "python - <<E\nb\nE", False),
                             ("make > a.log", "make > b.log 2>&1", True)):
        assert (background._like(one) == background._like(other)) is same, (one, other)


@pytest.mark.parametrize("end", [
    lambda: _note("b1", 5), lambda: _note("b1", 5, "failed", queued=False),
    lambda: [_use(9, "TaskStop", 5, task_id="b1"), _answer(9, 5, "Successfully stopped", task_id="b1")],
    lambda: {"type": "attachment", "timestamp": _at(5), "attachment": {
        "type": "hook_success", "hookEvent": "SessionStart", "hookName": "SessionStart:resume"}}])
def test_a_finished_task_is_not_awaited(awaited, brain_home, end):
    """Whatever ends it; the record's own line (a start, a null pid, no end: all this machine's lines) changes
    nothing."""
    f = background.file_for(SID)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"v": 1, "at": _at(20), "event": "started", "session_id": SID, "task": "b1", "tool": "Bash",
                             "pid": None, "pgid": None, "command": "pytest tests"}) + "\n", encoding="utf-8")
    launch = _shell(1, 20, "pytest tests", "b1")
    assert [w["task"] for w in awaited(launch)] == ["b1"]
    assert awaited(launch, end()) == []
    assert awaited() == []   # the record alone: a start the transcript does not hold is nobody's wait


def test_a_session_start_written_late_ends_only_what_was_launched_before_it(awaited):
    """An async hook's record comes with its own, older time: 7 real tasks were dropped while they ran."""
    late = {"type": "attachment", "timestamp": _at(15), "attachment": {
        "type": "hook_success", "hookEvent": "SessionStart", "hookName": "SessionStart:startup"}}
    assert [w["task"] for w in awaited(_shell(1, 20, "make a", "b1"), _shell(2, 10, "make b", "b2"), late)] == ["b2"]


def test_a_notification_written_before_its_launchs_record_ends_it(awaited):
    """A quick command: 2 of the 11 waits said on a real day were tasks done before their launch was written."""
    call, answer = _shell(1, 20, "git status", "b1")
    assert awaited(call, _note("b1", 20), answer) == []
    (w,) = awaited(call, _note("b1", 20), answer, _shell(2, 5, "git status", "b2"))
    assert "usual_s" not in w   # nor does it say how long the next one takes


def test_a_call_that_failed_changes_nothing(awaited):
    def failed(tool, **inp):
        said = _answer(9, 5, "refused")
        said["message"]["content"][0]["is_error"] = True
        said["toolUseResult"] = "Error: refused"
        return [_use(9, tool, 5, **inp), said]
    assert len(awaited(_shell(1, 20, "pytest tests", "b1"), failed("TaskStop", task_id="b1"))) == 1
    ended = [_agent(2, 30, "a1", name="mapper"), _note("a1", 25)]
    assert awaited(ended, failed("SendMessage", to="mapper", message="x")) == []
    unsent = [_use(9, "SendMessage", 5, to="a1", message="x"), _answer(9, 5, success=False)]
    assert awaited(ended, unsent) == []
    # a name two agents had is the last one's; a stop by name, with no result of its own, ends it
    running = [ended, _agent(3, 10, "a2", name="mapper")]
    (w,) = awaited(running, _use(4, "SendMessage", 5, to="mapper", message="x"), _answer(4, 5, success=True))
    assert w["task"] == "a2"
    stop = [_use(5, "TaskStop", 2, task_id="mapper"), _answer(5, 2)]
    stop[1]["toolUseResult"] = None
    assert awaited(running, stop) == []


def test_what_ends_nothing(awaited):
    """A monitor's event, a notification quoted in a tool's output, a compaction, the undated copies of what was sent."""
    quoted = _answer(8, 4, _note("b1", 4)["content"])
    copy = {"type": "api-request-blob", "message": {"content": [{"type": "tool_use", "id": "toolu_9", "name": "SendMessage",
                                                                 "input": {"to": "a1", "message": "more"}}]}}
    compact = {"type": "attachment", "timestamp": _at(3), "attachment": {
        "type": "hook_success", "hookEvent": "SessionStart", "hookName": "SessionStart:compact"}}
    told = _note("a1", 10)   # an agent's own report quotes another task's notification, whole
    told["content"] = told["content"].replace("</task-notification>", f"<result>{_note('b1', 11)['content']}{'x' * 70_000}"
                                              "</result></task-notification>")
    monitor = [_use(5, "Monitor", 9, description="CI of the lab", command="until x"), _answer(5, 9, taskId="m1")]
    found = awaited(_shell(1, 20, "pytest tests", "b1"), _agent(2, 15, "a1"), told, monitor,
                    _note("m1", 6, status=""), quoted, compact, copy)
    assert [(w["kind"], w["what"]) for w in found] == [("command", "pytest tests"), ("monitor", "CI of the lab")]


def test_a_monitor_is_over_once_its_own_time_has_passed(awaited):
    """Its last notice carries no status: 13 of 56 real monitors read as awaited for a day."""
    def monitor(minutes, **res):
        return [_use(5, "Monitor", minutes, description="CI of the lab", command="until x"), _answer(5, minutes, taskId="m1", **res)]
    limit = {"timeoutMs": 1_800_000, "persistent": False}
    assert awaited(monitor(31, **limit), _note("m1", 1, status="")) == []
    assert len(awaited(monitor(29, **limit))) == 1 == len(awaited(monitor(300, **{**limit, "persistent": True})))


def test_a_notification_that_a_text_quotes_ends_nothing(awaited):
    run = _shell(1, 20, "pytest tests", "b1")
    nested = _note("a1", 10)
    inner = _note("a9", 10)["content"].replace("</task-notification>", "<result>ok</result></task-notification>")
    nested["content"] = nested["content"].replace("</task-notification>", f"<result>{inner}{_note('b1', 9)['content']}</result>"
                                                  "</task-notification>")
    asked = {**_note("b1", 5), "content": "What does this mean? " + _note("b1", 5)["content"]}
    assert [w["task"] for w in awaited(run, _agent(2, 15, "a1"), nested, asked)] == ["b1"]


def test_an_agent_that_answered_the_message_at_once_is_not_awaited(awaited):
    ran = [_agent(1, 30, "a1"), _note("a1", 25), _use(2, "SendMessage", 5, to="a1", message="And the docs?")]
    assert awaited(ran, _answer(2, 3, success=True, inlineHandback={"agentId": "a1"})) == []


def test_agents_and_workflows_are_awaited_and_one_written_to_runs_again(awaited):
    flow = [_use(3, "Workflow", 30, script="x"), _answer(3, 30, status="async_launched", taskId="w1", runId="wf_1",
                                                         workflowName="review-lab")]
    first = [_agent(1, 50, "a1", name="mapper"), _note("a1", 44)]
    (w,) = awaited(first, flow)
    assert background.wait_text(w) == "workflow review-lab, since 11:30 UTC (30 min)"
    sent = _answer(4, 2, success=True)
    (w,) = awaited(first, flow, _note("w1", 20), _use(4, "SendMessage", 2, to="mapper", message="And the docs?"), sent)
    assert (w["kind"], w["what"], w["for_s"], w["usual_s"]) == ("agent", "Explore: Map the lab", 120, 360)
    assert awaited(first, flow, _note("w1", 20), _use(4, "SendMessage", 2, to="a1", message="More?"), sent,
                   _note("a1", 1)) == []


def test_an_agent_run_in_the_foreground_then_written_to_is_awaited(awaited):
    """Its first run ended with its call: nothing awaited, and no usual time from it; the message starts it again."""
    ran = [_use(1, "Agent", 30, subagent_type="Explore", description="Map the lab"),
           _answer(1, 20, status="completed", agentId="a1", content=[])]
    assert awaited(ran) == []
    (w,) = awaited(ran, _use(2, "SendMessage", 5, to="a1", message="And the docs?"), _answer(2, 5, success=True))
    assert (w["task"], w["for_s"], "usual_s" in w) == ("a1", 300, False)


def test_what_the_machine_or_the_reaper_ended_is_not_awaited(awaited, monkeypatch):
    launch = [_shell(1, 20, "make a", "b1"), _shell(2, 10, "make b", "b2"), _agent(3, 20, "a1")]
    f = background.file_for(SID)
    f.parent.mkdir(parents=True, exist_ok=True)

    def recorded(*recs):
        f.write_text("".join(json.dumps({"v": 1, "session_id": SID, **r}) + "\n" for r in recs), encoding="utf-8")

    def left():
        return [w["task"] for w in awaited(launch)]
    assert left() == ["b1", "a1", "b2"] or sorted(left()) == ["a1", "b1", "b2"]
    recorded({"event": "stopped", "task": "b1", "by": "session-end"})   # the reaper's own line
    assert sorted(left()) == ["a1", "b2"]
    recorded({"event": "started", "task": "b1", "pid": None}, {"event": "started", "task": "b2", "pid": 4242, "start": "1",
                                                               "boot": "another"})
    monkeypatch.setattr(background.sys, "platform", "linux")
    monkeypatch.setattr(background, "alive", lambda pid: True)
    monkeypatch.setattr(background, "start_of", lambda pid: "1")
    monkeypatch.setattr(background, "boot_id", lambda: "this one")
    assert sorted(left()) == ["a1", "b1"]   # recorded in another boot: gone; with no pid, nothing is known of it
    monkeypatch.setattr(background, "boot_id", lambda: "another")
    assert sorted(left()) == ["a1", "b1", "b2"]
    monkeypatch.setattr(background, "start_of", lambda pid: "2")   # its pid is another process's since
    assert sorted(left()) == ["a1", "b1"]
    monkeypatch.setattr(background, "start_of", lambda pid: "")   # ps did not answer: nothing is known
    assert sorted(left()) == ["a1", "b1", "b2"]
    monkeypatch.setattr(background, "alive", lambda pid: False)   # it crashed: no notification ever comes
    assert sorted(left()) == ["a1", "b1"]
    recorded({"event": "stopped", "task": ["b1"]}, {"event": "started", "task": {"x": 1}, "pid": 4242})   # odd lines
    assert sorted(left()) == ["a1", "b1", "b2"]
    recorded()
    monkeypatch.setattr(background, "_booted", lambda now: now - 15 * 60)   # the machine started again since
    assert left() == ["b2"]


def test_the_machines_start_is_read():
    now = time.time()
    assert 0 < background._booted(now) < now


def test_a_task_the_sessions_process_took_with_it_is_not_awaited(awaited, brain_home):
    launch = _shell(1, 20, "pytest tests", "b1")
    ledger = brain_home / "ledger" / "events-2026-11.jsonl"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    for event, minutes, left in (({"event": "session_end", "reason": "other"}, 30, 1),   # before the launch
                                 ({"event": "session_start", "source": "compact"}, 5, 1),
                                 ({"event": "session_end", "reason": "other"}, 5, 0),
                                 ({"event": "session_start", "source": "resume"}, 5, 0),
                                 ({"event": "session_start", "source": "fork"}, 5, 0)):
        ledger.write_text(json.dumps({"at": _at(minutes), "session_id": SID, **event}) + "\n", encoding="utf-8")
        assert len(awaited(launch)) == left, event
        ledger.write_text(json.dumps({"at": _at(minutes), "session_id": "another", **event}) + "\n", encoding="utf-8")
        assert len(awaited(launch)) == 1, "another session's event"


WORD, HEX = "correct4" + "horse", "9f8e7d6c5b4a" * 2   # an invented password, an invented token


@pytest.mark.parametrize("command, shown", [
    (f"PGPASSWORD={WORD} psql -h db lab", "psql"), (f"DB_PASSWORD='a {WORD} b' ./run.sh", "run.sh"),
    (f"RESTIC_PASSWORD={WORD} restic backup", "restic"), (f"tool --token {HEX}", "a command"), (f"./deploy.sh --api-key {HEX}", "deploy.sh"),
    (f"vault --client-secret {WORD}", "vault"), (f"curl -H 'Authorization: Basic {HEX}' https://lab.example", "curl"),
    (f"curl https://lab.example/?key={HEX}", "curl"), (f"redis-cli -a {WORD} ping", "redis-cli"), (f"./login.sh {WORD}", "login.sh"),
    ("curl -u ada:" + WORD + " lab", "curl"),   # gitleaks:allow (invented)
    ("git clone https://ada:" + WORD + "@lab.example/x", "git clone"), (f"echo {WORD} | docker login -u ada", "docker login"),
    (f"psql <<< {WORD}", "psql"), (f"# it is {WORD}\nmake docs", "make docs"), (f"python -c \"login('{WORD}')\"", "python"),
    (f"env TOKEN={HEX} python run.py", "python run.py"), (f"timeout 60 ./tool.sh {WORD}", "tool.sh"), (f"restic \\\n  --token {HEX}", "restic"),
    (f"$env:PGPASSWORD='{WORD} x'; psql lab", "psql"), (f"PW=a\\ {WORD} ./run.sh", "run.sh"), (f"restic '{WORD}", "restic"),
    (f"cd /lab && nice -n 10 ../.venv/bin/python -m pytest tests -q --pw {WORD} 2>&1 | tail -5", "python -m pytest tests"),
    ("cd C:/lab && uv run pytest tests/test_a.py", "uv run pytest test_a.py"), ("C:/x/python.exe C:/lab/train.py", "python train.py"),
    ("until grep -q done x.log; do sleep 5; done", "sleep"), ("make " + "x" * 9_000, "make"), (f"make {HEX}", "make"),
    (f"bash {WORD}", "bash"), ("grep -r x docs", "grep"),
    # the second look at the first allow list: a word where a program is expected, or cut where no shell cuts it
    (f'"{WORD}" | docker login -u bob --password-stdin lab.example', "docker login"),
    (f'$hook="https://lab.example/T00/{WORD}"; Invoke-RestMethod $hook', "a command"),
    (f"$env:AWS_SECRET_ACCESS_KEY='abc1/K7MD/{WORD}'; aws s3 ls", "aws"), (f"TOKENS=({WORD} Other); pytest", "pytest"),
    (f"diff <(echo Old) <(echo {WORD})", "a command"), (f"curl --user x:ab\\&{WORD} lab", "curl"),
    (f"podman login `\n  {WORD}", "podman login"), (f'R="$(vault login "ab;{WORD};c")"; pytest', "vault login, pytest"),
    (f"pytest # the old one was ab; {WORD}", "pytest"), (f"yarn deploy {WORD}", "yarn"), (f"npm test {WORD}", "npm test"),
    (f"python -m mytool.login {WORD}", "python -m"), ("npx tsc -p .", "npx tsc"),
    (f"curl https://lab.example/install/{HEX}.sh | bash", "curl, bash"), (f"docker login -p {WORD}.sh", "docker login"),
    ("C:/lab/run.ps1", "run.ps1"), ("powershell -File x.ps1; pwsh run.ps1", "powershell x.ps1, pwsh run.ps1"), ("cd x && make", "make"),
    # what it runs, not every known word it holds: one command in four or five named a folder as a program
    ("cd packages/brain && python -m pytest tests", "python -m pytest tests"), ("cd ~/work/docker && ls", "ls"),
    ("git -C C:/src/brain log", "git log"), ("rm -rf old/node", "a command"), ("cat docs/docker", "cat"),
    ("python tools/x.py --out runs/make", "python x.py"), ("rm ./deploy.sh; tail -f ./deploy.sh", "tail"), ("echo go next ssh", "a command"),
    ("uv run --project packages/brain pytest", "uv run pytest"), ("git commit -m 'fix #12' && uv run pytest", "git commit, uv run pytest"),
    ("cat > a.py <<'EOF'\nit's make\nEOF\nuv run pytest tests", "uv run pytest tests"), ("scripts/deploy.sh --all", "deploy.sh"),
    ("B=~/.local/bin/brain; $B --project lab check", "brain check"), ("bash -lc 'cd /x && uv run pytest -q'", "uv run pytest"),
    ("python -u scripts/train.py", "python train.py"), ("powershell -ExecutionPolicy Bypass -File a/b.ps1", "powershell b.ps1"),
    ("command -v docker && docker compose up -d", "docker compose up"),
    ('case "$1" in python|node) make;; esac', "make"), ("if [[ $f =~ \\.(py|sh)$ ]]; then ruff check $f; fi", "ruff check"),
    ("npm run build && docker compose up -d", "npm run build, docker compose up"), (f"restic -p test {WORD} check", "restic")])
def test_a_command_shows_its_programs_and_no_value(awaited, command, shown):
    """An allow list: the program and, for a few, its first argument; never an assignment, an option, its value, a header or
    a URL. The review of 9e0b0ab2 read a password in eight forms that a list of forms had missed."""
    (w,) = awaited(_shell(1, 2, command, "b1"))
    assert w["what"] == shown
    assert not any(x in json.dumps(w) + background.wait_text(w) for x in (WORD, HEX, "horse"))


def test_whatever_the_line_only_known_words_are_shown():
    """The property itself, on lines no shell would take: each word shown is of the vocabulary, or a script file's name."""
    rng = random.Random(7)
    bits = [WORD, HEX, "pytest", "python", "-m", "docker", "login", "./run.sh", "npm", "test", " ", " ", " ", "\n", ";", "|", "&&", "<<", "<(",
            ")", "$(", "'", '"', "\\", "`", "#", "=", "--pw", "-u", "://", "@", "/", "A=", "$'", "(", "é"]
    known = background.PROGRAMS | background.FILTERS | background.SUBCOMMANDS | {"-m"}
    assert not background.INTERPRETERS - background.PROGRAMS
    for _ in range(3_000):
        line = "".join(rng.choice(bits) for _ in range(rng.randint(1, 14)))
        shown = background._shown(line, powershell=rng.random() < 0.3)
        words = shown.removesuffix("…").replace(",", "").split()
        whole = words[:-1] if shown.endswith("…") else words   # the last one may be cut
        assert shown == background.A_COMMAND or all(w in known or w == "run.sh" for w in whole), line
        assert WORD not in shown and HEX not in shown, line


def test_a_description_keeps_its_words_without_its_secrets(awaited):
    token = "ghp_" + "a1B2" * 9
    flow = [_use(2, "Monitor", 3, command=f"until curl -H 'X: {HEX}' lab; do sleep 5; done"), _answer(2, 3, taskId="m1")]
    (a, m) = awaited([_use(1, "Agent", 4, subagent_type="Explore", description=f"Read with {token}"),
                      _answer(1, 4, status="async_launched", agentId="a1")], flow)
    assert a["kind"] == "agent" and token not in a["what"]
    for said in (f"Deploy with password:\n{WORD}", f"Try the token {HEX}", "Read https://ada:" + WORD + "@lab.example",
                 "The password is correcthorse", f"Le mot de passe {WORD}", f"mdp {WORD}", f"Look {HEX} up",
                 "Set DB_PASSWORD to correcthorse", "PGPASSWORD correcthorse", "The client_secret correcthorse",
                 "Try access_token correcthorse", "accessToken correcthorse", "The passwords correcthorse", "tokens: correcthorse",
                 "private_key correcthorse", "privateKey correcthorse", "migrate with DB_PASS=correcthorse", "pass: correcthorse",
                 "MYSQL_PW=correcthorse import", "motdepasse correcthorse", "signingKey correcthorse", "cred: correcthorse",
                 f"pass {WORD}", "Log in as ada:" + WORD, "DBPASS=correcthorse", "Log in as ada with pw correcthorse",
                 "Test login with creds ada/correcthorse", "The pass is correcthorse", "The OTP is 482913", "pin 482913"):
        (w,) = awaited([_use(1, "Agent", 4, subagent_type="Explore", description=said),
                        _answer(1, 4, status="async_launched", agentId="a1")])
        assert w["what"] == "Explore"   # the agent's type alone
    for said in ("Review pass 2", "Compass 3 review", "Tokens 2026-11 ledger", "Count the tokens of a day", "Compare two tokenizers",
                 "Keyboard and monkey tests", "Map wi-brain-session-item-links", "tests pass on main", "a second pass over the docs",
                 "Watch localhost:8080 at 12:30:15", "Refute:finding-3"):
        assert background._said(said, "x") == said
    (w,) = awaited(_agent(1, 4, "a1", kind="Reviewer"))
    assert w["what"] == "Reviewer: Map the lab"
    assert m["what"] == "curl, sleep"   # a monitor without a description: its command, as any


def test_an_odd_record_never_stops_the_reader(awaited):
    """brain sessions tree reads every idle session: one odd line must not stop it."""
    odd = [{"type": "user", "timestamp": _at(9), "toolUseResult": r, "message": {"content": c}}
           for r in ("text", ["x"], None, {"status": "async_launched"}) for c in (None, "x", [None, {"type": "tool_result"}])]
    bare = [_use(1, "Bash", 20, command="pytest tests"), _answer(1, 20, backgroundTaskId="b1")]
    for r in bare:
        r["timestamp"] = _at(20).rstrip("Z")   # no timezone: read as UTC
    undated = _note("b2", 1)
    del undated["timestamp"]
    (w,) = awaited(odd, {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "x", "name": "Bash",
                                                                         "input": "ls"}]}},
                   bare, _shell(2, 10, "make", "b2"), undated)
    assert (w["task"], w["for_s"]) == ("b1", 1200)


def test_the_session_tree_prints_the_wait_instead_of_idle(awaited, tmp_path, monkeypatch, capsys):
    """brain sessions tree, show and the list: « waiting », the command, since when, its usual duration; the JSON keeps
    the state idle, with the wait beside; a session silent for a day waits for nothing."""
    from brain import cli
    host = "local_22222222-2222-4222-8222-222222222222"
    d = tmp_path / "appdata" / "Claude-Data" / "c" / "claude-code-sessions" / "a" / "o"
    d.mkdir(parents=True)
    now = time.time()
    monkeypatch.setitem(globals(), "NOW", now)

    (d / f"{host}.json").write_text(json.dumps({"sessionId": host, "cliSessionId": SID, "title": "The suite",
                                                "lastActivityAt": int(now * 1000)}), encoding="utf-8")
    end = {"type": "system", "subtype": "stop_hook_summary", "timestamp": _at(12)}
    awaited(_shell(1, 60, "pytest tests", "b1"), _note("b1", 45), _shell(2, 12, "cd /lab && pytest tests", "b2"), end)
    said = f"waits for command `pytest tests`, since {_at(12)[11:16]} UTC (12 min; 15 min the time before)"
    assert cli.main(["sessions", "tree", host]) == 0
    out = capsys.readouterr().out
    assert " waiting " in out and " idle " not in out and said in out
    assert cli.main(["sessions", "show", host]) == 0
    out = capsys.readouterr().out
    assert "state     waiting: live, its turn ended to wait for a background task" in out and said in out
    assert cli.main(["sessions"]) == 0
    assert " waiting " in capsys.readouterr().out
    assert cli.main(["sessions", "show", host, "--json"]) == 0
    r = json.loads(capsys.readouterr().out)
    assert r["state"] == "idle" and [w["task"] for w in r["background"]] == ["b2"]
    t = tmp_path / "claude-config" / "projects" / "E--lab" / f"{SID}.jsonl"
    os.utime(t, (now - 30 * 3600, now - 30 * 3600))   # silent for more than a day
    assert cli.main(["sessions", "tree", host]) == 0
    assert " idle " in capsys.readouterr().out


def test_only_an_idle_session_waits(awaited, monkeypatch):
    """One that asks its owner, works, is archived or ended keeps its state, whatever it left in the background."""
    from brain import sessions
    awaited(_shell(1, 12, "pytest tests", "b1"))
    monkeypatch.setitem(globals(), "NOW", NOW)
    tree = sessions.Tree({"local_x": {"host_id": "local_x", "session": SID, "active": NOW * 1000}})
    for state, waits in (("idle", True), ("asking", False), ("running", False), ("stale", False), ("archived", False),
                         ("ended", False), ("unknown", False)):
        r = sessions.row(tree, "local_x", NOW, {"local_x": state})
        assert ("background" in r) is waits and r["state"] == state
        assert background.shown_state(r) == ("waiting" if waits else state)


@pytest.mark.parametrize("reason", ["clear", "resume"])
def test_a_clear_or_a_resume_leaves_the_background_commands_running(brain_home, tmp_path, monkeypatch, reason):
    """Claude Code goes on after them, and so does the dev server it started."""
    from brain import capture
    asked = []
    monkeypatch.setattr(background, "reap", lambda sid, now: asked.append(sid) or [])
    capture.session_end({"session_id": SID, "reason": reason})
    assert asked == [] and [e["reason"] for e in _ledger(brain_home, "events")] == [reason]
    for other in ("logout", "prompt_input_exit", "other", None):
        capture.session_end({"session_id": SID, "reason": other})
    assert asked == [SID] * 4


@pytest.mark.skipif(sys.platform != "linux", reason="reads /proc")
def test_past_its_budget_the_reaper_still_stops_the_recorded_processes(brain_home, tmp_path, procs):
    """A slow /proc: the walks give up, the recorded process and its group are stopped all the same."""
    out = tmp_path / "t.output"
    proc = _spawn(out)
    procs.append(proc)
    background.record(_payload(SID, out), "2026-12-26T10:00:00Z")
    tasks, groups, pids = background.plan(background.read(SID), budget=-1.0)
    assert [t["task"] for t in tasks] == ["b1"] and groups == [proc.pid] and pids == [proc.pid]
    assert background._children(0.0) == {} and background.proc_writers([str(out)], 0.0) == {}


@pytest.mark.skipif(sys.platform != "linux", reason="reads /proc")
def test_a_member_of_the_group_that_ignores_sigterm_is_killed_once_its_shell_is_gone(brain_home, tmp_path, monkeypatch):
    """The plan names the shell alone (its child came since): the group still gets its SIGKILL."""
    out = tmp_path / "t.output"
    ready = tmp_path / "ready"
    proc = _spawn(out, f"(trap '' TERM; touch '{ready}'; while :; do sleep 0.1; done) & wait")
    try:
        end = time.monotonic() + 5
        while not ready.exists() and time.monotonic() < end:
            time.sleep(0.02)
        background.record(_payload(SID, out), "2026-12-26T10:00:00Z")
        rec = background.read(SID)[0]
        monkeypatch.setattr(background, "plan", lambda records: ([rec], [proc.pid], [proc.pid]))
        background.reap(SID, "2026-12-26T10:01:00Z")
        proc.wait(timeout=5)
        end = time.monotonic() + 5
        while background._group_on(proc.pid) and time.monotonic() < end:
            time.sleep(0.02)
        assert not background._group_on(proc.pid)
        assert background.read(SID)[-1]["killed"] is True
    finally:
        background._signal([], [proc.pid], signal.SIGKILL)
