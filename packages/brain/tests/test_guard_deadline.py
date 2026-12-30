"""The guard's soft deadline per category (wi-brain-guard-soft-deadline, the owner's decision of 2026-11-29): main waits for the judging thread no longer than the call's deadline (config.json
guards.deadlines, else shell 17 s, edit 5 s, tool 6 s, shell:commit and shell:push 24 s); out of time, a commit or a
push and a session's security settings are refused (out of time, retry), archive_session asks the owner's card, any
other call goes through. guard.sh stops a Python that outlives its backstop (BRAIN_GUARD_KILL_S) and decides the same
way, under set -u too."""

import io
import json
import os
import subprocess
import threading
import time
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from test_capture import _bash
from test_guards import PLUGIN, payload

from brain import config, guards, hooktiming, selftime

SHORT = 2.0   # the tests' deadline: room for the worker to reach its check under a loaded runner


@pytest.fixture
def release(monkeypatch, brain_home):
    """An event the slow checks wait on (10 s at most), set at the test's end; the judging threads are then joined
    before monkeypatch restores anything (it is torn down after this fixture), so none writes outside the test."""
    ev = threading.Event()
    yield ev
    ev.set()
    for t in threading.enumerate():
        if t.name == "brain-guard":
            t.join(10)


@pytest.fixture
def short(monkeypatch, brain_home, tmp_path):
    """Every category's deadline SHORT seconds, counted from main's start (no BRAIN_HOOK_T0); the floor off; the
    guard's modules imported beforehand (one quick call), so a cold import does not eat the deadline."""
    monkeypatch.setattr(guards, "DEADLINES", {k: SHORT for k in guards.DEADLINES})
    monkeypatch.setattr(guards, "DEADLINE_MIN_S", 0.05)
    monkeypatch.setattr(guards, "_floor_state", lambda: "off")
    monkeypatch.delenv("BRAIN_HOOK_T0", raising=False)
    guards.main(io.StringIO(json.dumps(payload("Bash", tmp_path, command="git status"))), io.StringIO())
    return brain_home


def _slow(monkeypatch, release, name, result=None):
    """guards.<name> made to hang (until ``release``), then return ``result``."""
    def hang(*_a, **_k):
        release.wait(10)
        return result
    monkeypatch.setattr(guards, name, hang)


def _run(p) -> tuple[dict | None, float]:
    """main on payload ``p``: (its hookSpecificOutput or None, seconds taken)."""
    out = io.StringIO()
    t = time.perf_counter()
    assert guards.main(io.StringIO(json.dumps(p)), out) == 0
    took = time.perf_counter() - t
    return (json.loads(out.getvalue())["hookSpecificOutput"] if out.getvalue() else None), took


# --- the tables ------------------------------------------------------------------------------------------------------

def test_the_starting_values_and_their_fallbacks():
    assert {c: guards.deadline(c) for c in guards.CATEGORIES if c not in ("prefilter", "cannot-run", "out-of-time")} \
        == {"edit": 5, "read": 6, "tool": 6, "remote-control": 6, "archive": 6, "shell": 17, "shell:gh": 17,
            "shell:git": 17, "shell:commit": 24, "shell:push": 24}
    # the decision's three bounded reads fit under guard.sh's backstop (28 s), itself under hooks.json's timeout (30 s)
    assert guards.DEADLINE_MAX_S + 3 * guards.READ_WAIT_S < 28 < 30


def test_config_sets_a_category_or_its_family_within_bounds():
    conf = {"deadlines": {"shell": 10, "shell:push": 99, "edit": 0.2, "tool": "x", "archive": True}}
    assert guards.deadline("shell:git", conf) == 10 and guards.deadline("shell", conf) == 10
    assert guards.deadline("shell:commit", conf) == 24   # its own default before the family's setting
    assert guards.deadline("shell:push", conf) == guards.DEADLINE_MAX_S
    assert guards.deadline("edit", conf) == guards.DEADLINE_MIN_S
    assert guards.deadline("tool", conf) == 6 and guards.deadline("archive", conf) == 6   # not numbers: skipped
    assert guards.deadline("read", {"deadlines": {"tool": 8}}) == 8
    assert guards.deadline("edit", {"deadlines": None}) == 5 and guards.deadline("edit", None) == 5


def test_the_fail_modes_tighten_only(tmp_path):
    shell = payload("Bash", tmp_path, command="git commit -m x")
    edit = payload("Write", tmp_path, file_path="a", content="x")
    assert guards.fail_mode("shell:commit", shell) == guards.fail_mode("shell:push", shell) == "closed"
    assert guards.fail_mode("shell", shell) == guards.fail_mode("shell:git", shell) == "open"
    assert guards.fail_mode("edit", edit) == "open"
    assert guards.fail_mode("archive", payload("mcp__ccd_session_mgmt__archive_session", tmp_path)) == "ask"
    assert guards.fail_mode("remote-control", payload("mcp__ccd_session_mgmt__set_remote_control", tmp_path)) \
        == "closed"
    assert guards.fail_mode("tool", payload("mcp__ccd_session_mgmt__set_session_permission_mode", tmp_path,
                                            mode="bypassPermissions")) == "closed"
    assert guards.fail_mode(None, shell) == "closed"   # not parsed yet: it may be a commit
    assert guards.fail_mode(None, edit) == "open"
    assert guards.fail_mode(None, None) == "closed"    # not read yet
    loose = {"deadline_fail": {"shell:commit": "open", "shell:push": "ask", "archive": "open", "bogus": "closed"}}
    assert guards.fail_mode("shell:commit", shell, loose) == "closed" and guards.fail_mode("shell:push", shell, loose) \
        == "closed" and guards.fail_mode("archive", payload("x", tmp_path), loose) == "ask"
    tight = {"deadline_fail": {"shell": "closed", "edit": "ask", "tool": "nonsense"}}
    assert guards.fail_mode("shell:gh", shell, tight) == "closed" and guards.fail_mode("edit", edit, tight) == "ask"
    assert guards.fail_mode("tool", payload("mcp__x__create_scheduled_task", tmp_path), tight) == "open"
    odd = {"deadline_fail": {"shell": ["closed"], "edit": {"x": 1}, "tool": 2}}   # not strings: ignored, no error
    assert guards.fail_mode("shell", shell, odd) == "open" and guards.fail_mode("edit", edit, odd) == "open"
    for state in ("on", "unknown"):   # the locked floor on or unreadable: nothing passes unjudged
        assert guards.fail_mode("edit", edit, None, state) == guards.fail_mode("shell", shell, None, state) == "closed"
        assert guards.fail_mode("archive", payload("mcp__ccd_session_mgmt__archive_session", tmp_path), None,
                                state) == "closed"


def test_the_proposal_prints_what_the_guard_applies():
    assert hooktiming.FAIL_MODES == guards.DEADLINE_FAIL
    assert hooktiming.CEIL_S == guards.DEADLINE_MAX_S and hooktiming.FLOOR_S == guards.DEADLINE_MIN_S
    assert "out-of-time" in guards.CATEGORIES and "out-of-time" in hooktiming.BASH_RUNS


# --- main at the deadline, by category ------------------------------------------------------------------------------

CASES = [  # (id, tool, tool_input, the guards function made to hang, its decision out of time)
    ("commit", "Bash", {"command": "git commit -m x"}, "check_branches", "deny"),
    ("push", "Bash", {"command": "git push origin HEAD"}, "check_branches", "deny"),
    ("commit-powershell", "PowerShell", {"command": "git commit -m x"}, "check_branches", "deny"),
    ("shell", "Bash", {"command": "ls -la"}, "check_branches", None),
    ("shell-git", "Bash", {"command": "git checkout -b topic"}, "check_branches", None),
    ("edit", "Write", {"file_path": "a.md", "content": "x"}, "check_owner", None),
    # what the owner-only registry protects fails closed, as on an internal error (T29, wi-brain-guard-error-fail-closed)
    ("scheduled-task", "mcp__scheduled-tasks__create_scheduled_task", {"taskId": "t"}, "check_owner", "deny"),
    ("owner-gesture", "Bash", {"command": "brain usage allow --hours 2"}, "check_production", "deny"),
    ("decrypt", "Bash", {"command": "age -d -i key.txt secrets.age"}, "check_production", "deny"),
    ("strict-gesture-off", "Bash", {"command": "brain queue apply ddr-1"}, "check_production", None),
    ("permission-mode", "mcp__ccd_session_mgmt__set_session_permission_mode", {"mode": "bypassPermissions"},
     "check_owner", "deny"),
    ("remote-control", "mcp__ccd_session_mgmt__set_remote_control", {"enabled": True}, "remote_control", "deny"),
    ("archive", "mcp__ccd_session_mgmt__archive_session", {"session_id": "x"}, "archive", "ask"),
    ("unparsed-shell", "Bash", {"command": "ls -la"}, "calls", "deny"),   # not parsed in time: it may be a commit
]


@pytest.mark.parametrize("tool,inp,slow,decision", [c[1:] for c in CASES], ids=[c[0] for c in CASES])
def test_each_category_at_its_deadline(short, tmp_path, monkeypatch, release, tool, inp, slow, decision):
    _slow(monkeypatch, release, slow, ([], "") if slow == "calls" else (None, "") if slow in (
        "remote_control", "archive") else None)
    hso, took = _run(payload(tool, tmp_path, **inp))
    assert SHORT <= took < SHORT + 6, took   # the deadline, not the check's 10 s
    assert guards.OUT_OF_TIME
    if decision is None:
        assert hso is None   # it goes through, as a harness kill lets it
    else:
        assert hso["permissionDecision"] == decision and "out of time" in hso["permissionDecisionReason"]
        assert "\n" not in hso["permissionDecisionReason"]
    if decision == "deny":
        assert "out of time, retry" in hso["permissionDecisionReason"]


class _SteppedClock:
    """The time module with a wall clock that steps 1 s forward after its first read (an NTP correction; Windows'
    time.time() before Python 3.13 also moves by 15.6 ms steps): what main's deadline must not count on."""

    def __init__(self):
        self.reads = 0

    def time(self):
        self.reads += 1
        return time.time() + (1.0 if self.reads > 1 else 0.0)

    def __getattr__(self, name):
        return getattr(time, name)


def test_the_deadline_is_counted_on_a_monotonic_clock(short, tmp_path, monkeypatch, release):
    """A 1 s step of the wall clock does not cut the deadline short (wi-brain-windows-ci-flakes: a 2 s deadline was
    given up after 1.99991 s on Windows, its time.time() moving by 15.6 ms steps)."""
    monkeypatch.setattr(guards, "time", _SteppedClock())
    _slow(monkeypatch, release, "check_branches")
    hso, took = _run(payload("Bash", tmp_path, command="git commit -m x"))
    assert hso["permissionDecision"] == "deny" and SHORT <= took < SHORT + 6, took


def test_in_time_the_worker_decides(short, tmp_path, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(guards, "check_branches", lambda cmds: "a branch name refused")
        hso, took = _run(payload("Bash", tmp_path, command="git commit -m x"))
    assert hso["permissionDecision"] == "deny" and "a branch name refused" in hso["permissionDecisionReason"]
    assert not guards.OUT_OF_TIME and took < SHORT
    assert _run(payload("Bash", tmp_path, command="ls"))[0] is None and not guards.OUT_OF_TIME


def test_config_tightens_a_category_and_sets_its_deadline(short, tmp_path, monkeypatch, release):
    f = tmp_path / "cfg" / config.FILE
    f.parent.mkdir()
    f.write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"},
                             "guards": {"deadlines": {"shell": 0.5}, "deadline_fail": {"shell": "closed"}}}),
                 encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(f))
    _slow(monkeypatch, release, "check_branches")
    hso, took = _run(payload("Bash", tmp_path, command="ls -la"))
    assert hso["permissionDecision"] == "deny" and "0.5 s deadline" in hso["permissionDecisionReason"]
    assert took < SHORT


def test_the_clock_starts_at_guard_sh(brain_home, tmp_path, monkeypatch, release):
    """BRAIN_HOOK_T0 (guard.sh's first line): a commit whose start alone took 23.5 s has half a second left
    of the 24 s a saturated machine is given."""
    monkeypatch.setenv("BRAIN_HOOK_T0", f"{time.time() - 23.5:.6f}")
    _slow(monkeypatch, release, "check_branches")
    hso, took = _run(payload("Bash", tmp_path, command="git commit -m x"))
    assert hso["permissionDecision"] == "deny" and "24 s deadline" in hso["permissionDecisionReason"]
    assert took < 3


def test_out_of_time_is_recorded(short, tmp_path, monkeypatch, release):
    monkeypatch.delenv("BRAIN_CAPTURE", raising=False)
    monkeypatch.delenv("BRAIN_SELFTIME", raising=False)
    (short / "ledger").mkdir(parents=True)
    _slow(monkeypatch, release, "check_branches")
    selftime.hook("hook guard shell", guards.main,
                  io.StringIO(json.dumps(payload("Bash", tmp_path, command="git push origin HEAD"))), io.StringIO())
    rows = [json.loads(x) for f in (short / "ledger").glob("guards-*.jsonl")
            for x in f.read_text(encoding="utf-8").splitlines()]
    assert [(r["guard"], r["check"], r["decision"]) for r in rows] == [("deadline", "shell:push", "denied")]
    (ev,) = [json.loads(x) for f in (short / "ledger" / "engine").glob("exec-2*.jsonl")
             for x in f.read_text(encoding="utf-8").splitlines()]
    assert ev["category"] == "shell:push" and ev["steps"]["out-of-time"] == SHORT


def test_an_open_call_out_of_time_is_recorded_as_passed(short, tmp_path, monkeypatch, release):
    monkeypatch.delenv("BRAIN_CAPTURE", raising=False)
    (short / "ledger").mkdir(parents=True)
    _slow(monkeypatch, release, "check_owner")
    assert _run(payload("Write", tmp_path, file_path="a.md", content="x"))[0] is None
    rows = [json.loads(x) for f in (short / "ledger").glob("guards-*.jsonl")
            for x in f.read_text(encoding="utf-8").splitlines()]
    assert [(r["guard"], r["check"], r["decision"]) for r in rows] == [("deadline", "edit", "passed")]


@pytest.mark.parametrize("tool,inp", [("Bash", {"command": "ls -la"}), ("Bash", {"command": "git checkout -b x"})],
                         ids=["shell", "shell-git"])
def test_a_refusal_found_in_time_stands(short, tmp_path, monkeypatch, release, tool, inp):
    """The worker refused before the deadline, then waited on the guards ledger's lock past it: still refused, not
    let through as an open category's time-out would."""
    monkeypatch.setattr(guards, "RECORD_WAIT_S", 0.2)
    monkeypatch.setattr(guards, "check_branches", lambda cmds: "a branch name refused")
    _slow(monkeypatch, release, "_record", True)
    hso, took = _run(payload(tool, tmp_path, **inp))
    assert hso["permissionDecision"] == "deny" and "a branch name refused" in hso["permissionDecisionReason"]
    assert took < SHORT + 3


def test_an_answer_written_in_time_is_printed(short, tmp_path, monkeypatch, release):
    """A heredoc warning written, then the private-text note still running at the deadline: the answer so far."""
    monkeypatch.setattr(guards, "heredoc_note", lambda p: None)
    _slow(monkeypatch, release, "private_text_note")
    real = guards._judge

    def judge(stdin, out):
        out.write('{"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": "early"}}\n')
        return real(stdin, out)
    monkeypatch.setattr(guards, "_judge", judge)
    hso, _ = _run(payload("Bash", tmp_path, command="ls -la"))
    assert hso["additionalContext"] == "early"


@pytest.mark.parametrize("state", ["on", "unknown"])
def test_the_locked_floor_closes_every_category(short, tmp_path, monkeypatch, release, state):
    """Out of time while the floor is on or unreadable, an edit is refused too (the guard's errors do the same, and the
    locked copy's timer refuses at 18 s: an open fail at 5 s would get there first)."""
    monkeypatch.setattr(guards, "_floor_state", lambda: state)
    _slow(monkeypatch, release, "check_owner")
    hso, _ = _run(payload("Write", tmp_path, file_path="a.md", content="x"))
    assert hso["permissionDecision"] == "deny" and "locked floor" in hso["permissionDecisionReason"]


def test_a_floor_read_that_hangs_counts_as_unknown(short, tmp_path, monkeypatch, release):
    monkeypatch.setattr(guards, "READ_WAIT_S", 0.2)
    monkeypatch.setattr(guards, "_floor_state", lambda: release.wait(10) and "off")
    _slow(monkeypatch, release, "check_owner")
    hso, took = _run(payload("Write", tmp_path, file_path="a.md", content="x"))
    assert hso["permissionDecision"] == "deny" and took < SHORT + 3


def test_a_call_already_closed_does_not_wait_for_the_floor(short, tmp_path, monkeypatch, release):
    monkeypatch.setattr(guards, "READ_WAIT_S", 5.0)
    monkeypatch.setattr(guards, "_floor_state", lambda: release.wait(10) and "off")
    _slow(monkeypatch, release, "check_branches")
    hso, took = _run(payload("Bash", tmp_path, command="git commit -m x"))
    assert hso["permissionDecision"] == "deny" and "locked floor" not in hso["permissionDecisionReason"]
    assert took < SHORT + 4, took   # not the floor's 5 s


@pytest.mark.parametrize("name", ["fail_mode", "owner"])
def test_a_read_of_the_decision_that_hangs_is_bounded(short, tmp_path, monkeypatch, release, name):
    """The fail mode past its wait counts as closed; the owner's name past its own is left out of the card."""
    monkeypatch.setattr(guards, "READ_WAIT_S", 0.2)
    archive = name == "owner"
    if archive:
        monkeypatch.setattr(guards.config, "owner", lambda *_a: release.wait(10) and "Ada")
        _slow(monkeypatch, release, "archive", (None, ""))
        p = payload("mcp__ccd_session_mgmt__archive_session", tmp_path, session_id="x")
    else:
        _slow(monkeypatch, release, "fail_mode", "open")
        _slow(monkeypatch, release, "check_owner")
        p = payload("Write", tmp_path, file_path="a.md", content="x")
    hso, took = _run(p)
    assert hso["permissionDecision"] == ("ask" if archive else "deny") and took < SHORT + 3, took
    assert not archive or "left to the owner's approval" in hso["permissionDecisionReason"]


@pytest.mark.parametrize("value,decision", [("ask", "ask"), ("closed", "deny"), (["closed"], None)])
def test_deadline_fail_through_main(short, tmp_path, monkeypatch, release, value, decision):
    f = tmp_path / "cfg" / config.FILE
    f.parent.mkdir()
    f.write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"}, "guards": {"deadline_fail": {"shell:git": value}}}),
                 encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(f))
    monkeypatch.setenv("BRAIN_STRICT", "0")   # a list is refused by the schema: read anyway, as a lenient run does
    _slow(monkeypatch, release, "check_branches")
    hso, _ = _run(payload("Bash", tmp_path, command="git checkout -b topic"))
    assert (hso or {}).get("permissionDecision") == decision


def test_out_of_time_never_raises(short, tmp_path, monkeypatch, release):
    def boom(*_a, **_k):
        raise RuntimeError("x")
    monkeypatch.setattr(guards, "fail_mode", boom)
    _slow(monkeypatch, release, "check_owner")
    hso, _ = _run(payload("Write", tmp_path, file_path="a.md", content="x"))
    assert hso["permissionDecision"] == "deny" and "out of time" in hso["permissionDecisionReason"]


def test_main_without_config_or_thread_still_judges(short, tmp_path, monkeypatch):
    with monkeypatch.context() as m:   # config.json unreadable in main: the defaults; the worker judges it
        real = config.load
        calls = []

        def load(*a, **k):
            calls.append(1)
            if len(calls) == 1:
                raise OSError("x")
            return real(*a, **k)
        m.setattr(guards.config, "load", load)
        assert _run(payload("Bash", tmp_path, command="ls"))[0] is None
    with monkeypatch.context() as m:   # no thread to be had: judged in the caller's, as before
        def no_thread(*_a, **_k):
            raise RuntimeError("can't start new thread")
        m.setattr(guards, "threading", types.SimpleNamespace(Thread=no_thread, Condition=threading.Condition))
        m.setattr(guards, "check_branches", lambda cmds: "a branch name refused")
        hso, _ = _run(payload("Bash", tmp_path, command="git commit -m x"))
        assert "a branch name refused" in hso["permissionDecisionReason"] and not guards.OUT_OF_TIME


def test_guard_py_leaves_at_once_out_of_time(brain_home, tmp_path):
    """The hook's own entry, end to end: a commit whose time ran out before its Python started (past the
    24 s ceiling, what a start that slow is given) is refused at once."""
    import sys
    env = {k: v for k, v in os.environ.items() if k != "BRAIN_SELFTIME"}
    env.update(BRAIN_HOOK_T0=f"{time.time() - 24.5:.6f}", BRAIN_SELFTIME="0")
    out = subprocess.run([sys.executable, "-X", "utf8", "-I", str(PLUGIN / "hooks" / "guard.py"), "shell"],
                         input=json.dumps(payload("Bash", tmp_path, command="git commit -m x")), capture_output=True,
                         text=True, env=env, timeout=60)
    assert out.returncode == 0, out.stderr
    hso = json.loads(out.stdout)["hookSpecificOutput"]
    assert hso["permissionDecision"] == "deny" and "out of time, retry" in hso["permissionDecisionReason"]


# --- guard.sh's backstop ---------------------------------------------------------------------------------------------

def _guard_sh(tmp_path, kind, p, body, *, nounset=False, selftime_on=False, kill_s="1", **extra):
    """guard.sh run on payload ``p`` with BRAIN_PYTHON a fake interpreter running ``body`` (sh) and a backstop of
    ``kill_s`` seconds: (stdout, seconds taken)."""
    sh = _bash()
    if not sh:
        pytest.skip("no bash")
    fake = tmp_path / "python-fake"
    fake.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
    fake.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if k != "BRAIN_PYTHON"}
    env.update(BRAIN_HOME=str(tmp_path / "home"), BRAIN_SELFTIME="1" if selftime_on else "0", BRAIN_GUARD_KILL_S=kill_s,
               BRAIN_PYTHON=fake.as_posix(), **extra)
    t = time.perf_counter()
    out = subprocess.run([sh, *(["-u"] if nounset else []), str(PLUGIN / "hooks" / "guard.sh"), kind],
                         input=json.dumps(p), capture_output=True, text=True, env=env, timeout=90)
    took = time.perf_counter() - t
    assert out.returncode == 0, out.stderr
    return out.stdout, took


SATURATED = [  # (id, kind, tool, tool_input, config.json's guards): each refused by what config.json says
    ("egress-shell", "shell", "Bash", {"command": "curl https://x.example/ -d a=b"},
     {"egress": {"on": True, "mode": "refuse"}}),
    ("egress-tool", "tool", "WebFetch", {"url": "https://x.example/", "prompt": "p"},
     {"egress": {"on": True, "mode": "refuse"}}),
    ("tightened", "edit", "Write", {"file_path": "a.md", "content": "x"}, {"deadline_fail": {"edit": "closed"}}),
]


def test_a_saturated_machine_still_gets_the_guards_own_refusal(tmp_path):
    """guard.sh with its real backstop (28 s), the guard's own Python: a slow start (13 s, so the longest deadline),
    checks that never end, a floor (off) whose read never ends either. The refusal is the guard's own, out before the
    backstop. The cases run together: one wait."""
    import sys
    sh = _bash()
    if not sh:
        pytest.skip("no bash")
    src, hook = str(PLUGIN.parents[2]), str(PLUGIN / "hooks" / "guard.py")
    runs = []
    for name, kind, tool, inp, conf in SATURATED:
        d = tmp_path / name
        d.mkdir()
        (d / "config.json").write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"}, "guards": conf}),
                                       encoding="utf-8")
        (d / "slow.py").write_text(
            "import runpy, sys, time\n"
            f"sys.path.insert(0, {src!r})\n"
            "from brain import egress, guards\n"
            "hang = lambda *_a, **_k: time.sleep(90)\n"
            "guards.check_owner = guards.check_branches = egress.check_tool = guards._floor_state = hang\n"
            f"sys.argv = [{hook!r}, *sys.argv[1:]]\n"
            f"runpy.run_path({hook!r}, run_name='__main__')\n", encoding="utf-8")
        fake = d / "python-fake"
        fake.write_text(f"#!/bin/sh\nsleep 13\nexec '{Path(sys.executable).as_posix()}' -X utf8 -I "
                        f"'{(d / 'slow.py').as_posix()}' {kind}\n", encoding="utf-8")
        fake.chmod(0o755)
        env = {k: v for k, v in os.environ.items() if k not in ("BRAIN_GUARD_KILL_S", "BRAIN_HOOK_T0")}
        env.update(BRAIN_HOME=str(d / "home"), BRAIN_CONFIG=str(d / "config.json"), BRAIN_SELFTIME="0",
                   BRAIN_PYTHON=fake.as_posix())
        out = (d / "out").open("w+", encoding="utf-8")
        p = subprocess.Popen([sh, str(PLUGIN / "hooks" / "guard.sh"), kind], stdin=subprocess.PIPE, stdout=out,
                             stderr=subprocess.DEVNULL, text=True, env=env)
        p.stdin.write(json.dumps(payload(tool, tmp_path, **inp)))
        p.stdin.close()
        runs.append((name, p, out))
    for name, p, out in runs:
        assert p.wait(90) == 0, name
        out.seek(0)
        text = out.read()
        out.close()
        assert text, f"{name}: let through"
        hso = json.loads(text)["hookSpecificOutput"]
        assert hso["permissionDecision"] == "deny", name
        assert "24 s deadline" in hso["permissionDecisionReason"], (name, hso)   # the Python's own


# The fake Python's sleep past a 1 s backstop: what is left of a run stopped there is bash's start and, on a loaded
# Windows runner, the decision's reads beside it (prime_decision), a subshell and awk each, seconds apiece (23 s seen
# with the full suite running beside); the decision waits for them by DECIDE_BY (29 s) at most. That they are read
# once, beside the Python, and that the bound holds are test_the_backstop_reads_the_floor_once_beside_the_python's
# and test_the_backstop_decides_by_its_bound_when_the_floor_cannot_be_read's.
LONG = 60

BACKSTOP = [  # (id, kind, tool, tool_input, its decision)
    ("commit", "shell", "Bash", {"command": "git commit -m x"}, "deny"),
    ("push", "shell", "PowerShell", {"command": "git push origin HEAD"}, "deny"),
    ("shell", "shell", "Bash", {"command": "git checkout -b topic"}, None),
    ("edit", "edit", "Write", {"file_path": "a.md", "content": "x"}, None),
    ("archive", "tool", "mcp__ccd_session_mgmt__archive_session", {}, "ask"),
    ("remote-control", "tool", "mcp__ccd_session_mgmt__set_remote_control", {"enabled": True}, "deny"),
    ("permission-mode", "tool", "mcp__ccd_session_mgmt__set_session_permission_mode", {"mode": "auto"}, "deny"),
    ("set-setting", "tool", "mcp__ccd_settings__set_setting", {"key": "remoteControl", "value": True}, "deny"),
    ("scheduled-task", "tool", "mcp__scheduled-tasks__create_scheduled_task", {}, "deny"),   # T29
    ("owner-gesture", "shell", "Bash", {"command": "brain usage allow --hours 2"}, "deny"),
    ("decrypt", "shell", "PowerShell", {"command": "gpg --decrypt vault.gpg"}, "deny"),
    ("strict-gesture-off", "shell", "Bash", {"command": "brain queue apply ddr-1"}, None),
    ("proof", "shell", "Bash", {"command": "echo x > ~/.brain/public-check/a/b/c"}, "deny"),   # stampguard's
    ("proof-edit", "edit", "Write", {"file_path": "/x/.brain/reviews/stamps/a.json", "content": "x"}, "deny"),
    ("proof-read", "shell", "Bash", {"command": "rm -f out.txt; ls ~/.brain/handover"}, None),
]


@pytest.mark.parametrize("nounset", [False, True], ids=["plain", "set-u"])
@pytest.mark.parametrize("kind,tool,inp,decision", [b[1:] for b in BACKSTOP], ids=[b[0] for b in BACKSTOP])
def test_guard_sh_stops_a_python_past_its_backstop(tmp_path, kind, tool, inp, decision, nounset):
    out, took = _guard_sh(tmp_path, kind, payload(tool, tmp_path, **inp), f"sleep {LONG}", nounset=nounset)
    assert took < LONG - 25, took   # the backstop, not the Python's LONG s
    if decision is None:
        assert out == ""
    else:
        hso = json.loads(out)["hookSpecificOutput"]
        assert hso["permissionDecision"] == decision and "out of time" in hso["permissionDecisionReason"]


@pytest.mark.parametrize("nounset", [False, True], ids=["plain", "set-u"])
def test_guard_sh_keeps_the_line_the_python_wrote_in_time(tmp_path, nounset):
    line = '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"x"}}'
    p = payload("Bash", tmp_path, command="git checkout -b topic")
    kill = "10"   # what the fake Python writes "in time" needs it started: a loaded Windows runner took seconds
    out, took = _guard_sh(tmp_path, "shell", p, f"printf '%s\\n' '{line}'; sleep {LONG}", nounset=nounset, kill_s=kill)
    assert out == line + "\n" and took < LONG - 25   # its own decision stands, not bash's (which would pass this call)
    out, _ = _guard_sh(tmp_path, "shell", p, f"printf '%s\\n' '{line}'", nounset=nounset, kill_s=kill)
    assert out == line + "\n"   # in time: printed as before
    out, _ = _guard_sh(tmp_path, "shell", payload("Bash", tmp_path, command="git commit -m x"), "exit 0",
                       nounset=nounset, kill_s=kill)
    assert out == ""   # a Python that finished in time and said nothing: the call passes


@pytest.mark.parametrize("nounset", [False, True], ids=["plain", "set-u"])
def test_guard_sh_backstop_refuses_everything_under_the_floor(tmp_path, nounset):
    f = tmp_path / "cfg" / "config.json"
    f.parent.mkdir()
    f.write_text(json.dumps({"v": 1, "floor": {"refuse": True}}), encoding="utf-8")
    out, _ = _guard_sh(tmp_path, "edit", payload("Write", tmp_path, file_path="a.md", content="x"), "sleep 8",
                       nounset=nounset, BRAIN_CONFIG=str(f))
    hso = json.loads(out)["hookSpecificOutput"]
    assert hso["permissionDecision"] == "deny" and "locked floor" in hso["permissionDecisionReason"]


@pytest.mark.parametrize("kill_s", ["08", "99999999999999999999", "2.5", "x", "0", "99"])
def test_guard_sh_reads_its_backstop_safely(tmp_path, kill_s):
    """A leading zero is decimal (08: 8 s), anything else that is not 1-4 digits is the default 28 s: never an
    arithmetic error that would leave no backstop, nor an overflow that would time every run out at once."""
    line = '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"x"}}'
    out, took = _guard_sh(tmp_path, "shell", payload("Bash", tmp_path, command="git commit -m x"),
                          f"sleep 1; printf '%s\\n' '{line}'", nounset=True, kill_s=kill_s)
    assert out == line + "\n"   # the Python's own answer after 1 s: no backstop fired early


def _awk_shim(tmp_path, before: str):
    """guard.sh's awk made a bash function (BASH_ENV, which guard.sh's shell reads first and its subshells inherit;
    not PATH, which a Windows runner's Git Bash did not take) that logs each call, runs ``before``, then the real awk;
    a config whose locked floor is on: (the extra environment for _guard_sh, the calls' log)."""
    calls, env = tmp_path / "awk-calls", tmp_path / "awk-env.sh"
    env.write_text(f'awk() {{ echo call >> "{calls.as_posix()}"; {before}; command awk "$@"; }}\n', encoding="utf-8")
    f = tmp_path / "cfg" / "config.json"
    f.parent.mkdir()
    f.write_text(json.dumps({"v": 1, "floor": {"refuse": True}}), encoding="utf-8")
    return {"BRAIN_CONFIG": str(f), "BASH_ENV": env.as_posix()}, calls


def test_the_backstop_reads_the_floor_once_beside_the_python(tmp_path):
    """The backstop's decision reads the locked floor and guards.owner_strict (a subshell and awk each): made after the
    kill, those forks took it seconds past the backstop on a loaded Windows runner, past hooks.json's 30 s in real use
    (the harness then lets the call through unjudged; wi-brain-windows-ci-flakes). They run beside the Python
    (prime_decision), once each, and the decision takes their answer: no read of its own after the kill."""
    sh = _bash()
    if not sh:
        pytest.skip("no bash")
    extra, calls = _awk_shim(tmp_path, ":")
    out, _ = _guard_sh(tmp_path, "shell", payload("Bash", tmp_path, command="git commit -m x"), f"sleep {LONG}",
                       kill_s="8", **extra)
    hso = json.loads(out)["hookSpecificOutput"]
    why = hso["permissionDecisionReason"]
    assert hso["permissionDecision"] == "deny" and "locked floor" in why
    reads = len(calls.read_text(encoding="utf-8").split())
    if "could not be read in time" in why:   # a runner so loaded the reads outlived DECIDE_BY: refused, none after
        assert reads <= 3
    else:   # the floor's refuse and only, guards.owner_strict, once each
        assert "while the locked floor is on" in why and reads == 3


def test_the_backstop_decides_by_its_bound_when_the_floor_cannot_be_read(tmp_path):
    """Reads that never finish (an awk that hangs): the decision still leaves by DECIDE_BY (29 s after guard.sh's
    first line, under hooks.json's 30 s), refusing even an edit, as brain.guards.fail_mode does with a floor it
    cannot read."""
    sh = _bash()
    if not sh:
        pytest.skip("no bash")
    extra, _ = _awk_shim(tmp_path, "sleep 120")
    out, took = _guard_sh(tmp_path, "edit", payload("Write", tmp_path, file_path="a.md", content="x"),
                          f"sleep {LONG}", **extra)
    hso = json.loads(out)["hookSpecificOutput"]
    assert hso["permissionDecision"] == "deny" and "could not be read in time" in hso["permissionDecisionReason"]
    assert 28 < took < LONG + 15, took



def test_guard_sh_records_its_out_of_time_run(tmp_path):
    _guard_sh(tmp_path, "shell", payload("Bash", tmp_path, command="git commit -m x"), "sleep 8", selftime_on=True)
    evs = [json.loads(x) for f in (tmp_path / "home" / "ledger" / "engine").glob("exec-bash-*.jsonl")
           for x in f.read_text(encoding="utf-8").splitlines()]
    assert [(e["task"], e["category"]) for e in evs] == [("hook guard shell [out of time]", "out-of-time")]
    assert hooktiming.category_of(type("R", (), {"category": "", "task": evs[0]["task"]})()) == "out-of-time"


# --- the deadline follows the machine (wi-brain-guard-deadline-follows-load) -------------------------------------------

def _measure(deadlines, at=None, **more):
    f = guards.measured_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    at = at or datetime.now(timezone.utc)
    f.write_text(json.dumps({"v": 1, "at": at.isoformat(), "deadlines": deadlines, **more}), encoding="utf-8")
    return f


def _ledger(home, task, category, seconds, n, end=None):
    """``n`` runs of ``seconds`` of the hook ``task`` in the machine's engine ledger."""
    end = end or datetime.now(timezone.utc) - timedelta(hours=1)
    f = home / "ledger" / "engine" / f"exec-{end:%Y-%m-%d}.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    with f.open("a", encoding="utf-8") as fh:
        for _ in range(n):
            fh.write(json.dumps({"kind": "exec", "task": task, "category": category, "duration_s": seconds,
                                 "end": end.isoformat(), "exit": 0}) + "\n")


def test_the_machines_measure_only_lengthens(brain_home):
    own = {"tool": 13.0, "edit": 3.0, "shell:commit": 24.0}
    assert guards.deadline_now("tool", {}, own) == (13, "measured")
    assert guards.deadline_now("edit", {}, own) == (5, "config")                       # shorter: ignored
    assert guards.deadline_now("tool", {"deadlines": {"tool": 20}}, own) == (20, "config")
    assert guards.deadline_now("archive", {}, own) == (6, "config")                    # its own runs only
    assert guards.deadline_now("tool", {}, own, started=6.4) == (13, "measured")
    assert guards.deadline_now("tool", {}, own, started=6.6) == (24, "saturated")
    assert guards.deadline_now("tool", {}, {}, started=3.1) == (24, "saturated")
    assert guards.deadline_now("shell:commit", {}, own, started=20) == (24, "config")   # the ceiling already


def test_a_measure_not_to_trust_is_ignored(brain_home):
    now = datetime.now(timezone.utc)
    assert guards.measured_deadlines() == {}
    _measure({"tool": 13, "edit": 900, "shell": "x", "read": True, "archive": -1, "shell:git": float("nan")})
    assert guards.measured_deadlines() == {"tool": 13, "edit": guards.DEADLINE_MAX_S}
    for at in (now - timedelta(days=15), now + timedelta(days=1), now.replace(tzinfo=None)):
        _measure({"tool": 13}, at=at)
        assert guards.measured_deadlines() == {}
    _measure({"tool": 13}, v=2)
    assert guards.measured_deadlines() == {}
    f = _measure({"tool": 13}, pad="x" * guards.MEASURED_MAX_BYTES)
    assert guards.measured_deadlines() == {}
    for text in ("", "[]", "{", '{"v": 1, "deadlines": {"tool": 13}}', '{"v": 1, "at": 3, "deadlines": {}}'):
        f.write_text(text, encoding="utf-8")
        assert guards.measured_deadlines() == {}
    f.unlink()
    f.mkdir()   # not a plain file
    assert guards.measured_deadlines() == {}


def test_remeasure_writes_the_machines_own_once_a_day(brain_home):
    now = datetime.now(timezone.utc)
    assert not hooktiming.remeasure() and not guards.measured_file().exists()   # no run: no file
    _ledger(brain_home, "hook guard tool", "tool", 6.1, 40)
    _ledger(brain_home, "hook guard edit", "edit", 9.0, hooktiming.MIN_RUNS - 1)      # too few
    _ledger(brain_home, "hook guard shell", "shell", 11.0, 40, now - timedelta(days=9))   # too old
    _ledger(brain_home, "hook budget", "other", 9.0, 40)                               # not the guard
    _ledger(brain_home, "hook guard shell [out of time]", "out-of-time", 28.0, 40)     # guard.sh's own run
    assert hooktiming.remeasure()
    data = json.loads(guards.measured_file().read_text(encoding="utf-8"))
    assert data["deadlines"] == {"tool": 13} and data["runs"] == {"tool": 40} and data["since_days"] == 7
    assert guards.measured_deadlines() == {"tool": 13}
    _ledger(brain_home, "hook guard tool", "tool", 12.0, 40)
    assert not hooktiming.remeasure()                      # measured less than a day ago
    old = time.time() - 90000
    os.utime(guards.measured_file(), (old, old))
    assert hooktiming.remeasure() and guards.measured_deadlines() == {"tool": 24}


def test_sync_and_refresh_measure(monkeypatch):
    import argparse

    from brain.commands import refresh, sync
    seen = []

    class Stop(Exception):
        pass

    def measured():
        seen.append(1)
        raise Stop
    monkeypatch.setattr(hooktiming, "remeasure", measured)
    for mod, run in ((sync, sync.cmd_sync), (refresh, refresh.cmd_refresh)):
        monkeypatch.setattr(mod.skew, "refuse", lambda *_a: False)
        with pytest.raises(Stop):
            run(argparse.Namespace(force=False, all=False), None)
    assert len(seen) == 2


def test_a_run_takes_the_measured_deadline_and_says_so(short, monkeypatch, release, tmp_path):
    monkeypatch.setattr(guards, "DEADLINES", {k: 0.2 for k in guards.DEADLINES})
    _measure({"shell:commit": 1.5})
    _slow(monkeypatch, release, "check_secrets")
    out, took = _run(payload("Bash", tmp_path, command="git commit -m x"))
    assert out["permissionDecision"] == "deny" and took >= 1.4
    assert "1.5 s deadline (measured from this machine's own run times" in out["permissionDecisionReason"]


def test_a_saturated_start_gets_the_longest_deadline_and_still_refuses(short, monkeypatch, release, tmp_path):
    monkeypatch.setattr(guards, "DEADLINE_MAX_S", 4.0)
    monkeypatch.setenv("BRAIN_HOOK_T0", f"{time.time() - 1.5:.6f}")   # over half of the 2 s
    _slow(monkeypatch, release, "check_secrets")
    out, took = _run(payload("Bash", tmp_path, command="git commit -m x"))
    assert out["permissionDecision"] == "deny" and took >= 2.0
    assert "4 s deadline (the longest: the machine is saturated" in out["permissionDecisionReason"]


def test_perf_shows_the_deadlines_in_force(brain_home):
    now = datetime.now(timezone.utc)
    assert hooktiming.report([], 0, now, now)["measured"] == []
    _measure({"tool": 13, "edit": 5})
    rep = hooktiming.report([], 0, now, now)
    assert [(m["category"], m["deadline_s"], m["source"]) for m in rep["measured"]] == [("edit", 5, "config"),
                                                                                        ("tool", 13, "measured")]
    assert any("in force" in line for line in hooktiming.render(rep))
