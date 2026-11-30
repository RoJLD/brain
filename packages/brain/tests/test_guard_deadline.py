"""The guard's soft deadline per category (wi-brain-guard-soft-deadline, the owner's decision of 2026-11-29): main waits for the judging thread no longer than the call's deadline (config.json
guards.deadlines, else shell 17 s, edit 5 s, tool 6 s, shell:commit and shell:push 25 s); out of time, a commit or a
push and a session's security settings are refused (out of time, retry), archive_session asks the owner's card, any
other call goes through. guard.sh stops a Python that outlives its backstop (BRAIN_GUARD_KILL_S) and decides the same
way, under set -u too."""

import io
import json
import os
import subprocess
import threading
import time

import pytest
from test_capture import _bash
from test_guards import PLUGIN, payload

from brain import config, guards, hooktiming, selftime

SHORT = 1.0   # the tests' deadline: room for the worker to reach its check under a loaded runner


@pytest.fixture
def release():
    """An event the slow checks wait on (10 s at most), set at the test's end: no judging thread outlives it long."""
    ev = threading.Event()
    yield ev
    ev.set()


@pytest.fixture
def short(monkeypatch, brain_home):
    """Every category's deadline SHORT seconds, counted from main's start (no BRAIN_HOOK_T0)."""
    monkeypatch.setattr(guards, "DEADLINES", {k: SHORT for k in guards.DEADLINES})
    monkeypatch.setattr(guards, "DEADLINE_MIN_S", 0.05)
    monkeypatch.delenv("BRAIN_HOOK_T0", raising=False)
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
            "shell:git": 17, "shell:commit": 25, "shell:push": 25}
    assert guards.DEADLINE_MAX_S < 28 < 30   # under guard.sh's backstop and hooks.json's timeout


def test_config_sets_a_category_or_its_family_within_bounds():
    conf = {"deadlines": {"shell": 10, "shell:push": 99, "edit": 0.2, "tool": "x", "archive": True}}
    assert guards.deadline("shell:git", conf) == 10 and guards.deadline("shell", conf) == 10
    assert guards.deadline("shell:commit", conf) == 25   # its own default before the family's setting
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


def test_the_proposal_prints_what_the_guard_applies():
    assert hooktiming.FAIL_MODES == guards.DEADLINE_FAIL
    assert hooktiming.CEIL_S == guards.DEADLINE_MAX_S
    assert "out-of-time" in guards.CATEGORIES and "out-of-time" in hooktiming.BASH_RUNS


# --- main at the deadline, by category ------------------------------------------------------------------------------

CASES = [  # (id, tool, tool_input, the guards function made to hang, its decision out of time)
    ("commit", "Bash", {"command": "git commit -m x"}, "check_branches", "deny"),
    ("push", "Bash", {"command": "git push origin HEAD"}, "check_branches", "deny"),
    ("commit-powershell", "PowerShell", {"command": "git commit -m x"}, "check_branches", "deny"),
    ("shell", "Bash", {"command": "ls -la"}, "check_branches", None),
    ("shell-git", "Bash", {"command": "git checkout -b topic"}, "check_branches", None),
    ("edit", "Write", {"file_path": "a.md", "content": "x"}, "check_owner", None),
    ("scheduled-task", "mcp__scheduled-tasks__create_scheduled_task", {"taskId": "t"}, "check_owner", None),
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
    assert SHORT <= took < SHORT + 3, took   # the deadline, not the check's 10 s
    assert guards.OUT_OF_TIME
    if decision is None:
        assert hso is None   # it goes through, as a harness kill lets it
    else:
        assert hso["permissionDecision"] == decision and "out of time" in hso["permissionDecisionReason"]
        assert "\n" not in hso["permissionDecisionReason"]
    if decision == "deny":
        assert "out of time, retry" in hso["permissionDecisionReason"]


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
    """BRAIN_HOOK_T0 (guard.sh's first line): a commit 24.5 s into its 25 s has half a second left."""
    monkeypatch.setenv("BRAIN_HOOK_T0", f"{time.time() - 24.5:.6f}")
    _slow(monkeypatch, release, "check_branches")
    hso, took = _run(payload("Bash", tmp_path, command="git commit -m x"))
    assert hso["permissionDecision"] == "deny" and "25 s deadline" in hso["permissionDecisionReason"]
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


# --- guard.sh's backstop ---------------------------------------------------------------------------------------------

def _guard_sh(tmp_path, kind, p, body, *, nounset=False, selftime_on=False):
    """guard.sh run on payload ``p`` with BRAIN_PYTHON a fake interpreter running ``body`` (sh) and a 1 s backstop:
    (stdout, seconds taken)."""
    sh = _bash()
    if not sh:
        pytest.skip("no bash")
    fake = tmp_path / "python-fake"
    fake.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
    fake.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if k != "BRAIN_PYTHON"}
    env.update(BRAIN_HOME=str(tmp_path / "home"), BRAIN_SELFTIME="1" if selftime_on else "0", BRAIN_GUARD_KILL_S="1",
               BRAIN_PYTHON=fake.as_posix())
    t = time.perf_counter()
    out = subprocess.run([sh, *(["-u"] if nounset else []), str(PLUGIN / "hooks" / "guard.sh"), kind],
                         input=json.dumps(p), capture_output=True, text=True, env=env, timeout=60)
    took = time.perf_counter() - t
    assert out.returncode == 0, out.stderr
    return out.stdout, took


BACKSTOP = [  # (id, kind, tool, tool_input, its decision)
    ("commit", "shell", "Bash", {"command": "git commit -m x"}, "deny"),
    ("push", "shell", "PowerShell", {"command": "git push origin HEAD"}, "deny"),
    ("shell", "shell", "Bash", {"command": "git checkout -b topic"}, None),
    ("edit", "edit", "Write", {"file_path": "a.md", "content": "x"}, None),
    ("archive", "tool", "mcp__ccd_session_mgmt__archive_session", {}, "ask"),
    ("remote-control", "tool", "mcp__ccd_session_mgmt__set_remote_control", {"enabled": True}, "deny"),
    ("scheduled-task", "tool", "mcp__scheduled-tasks__create_scheduled_task", {}, None),
]


@pytest.mark.parametrize("nounset", [False, True], ids=["plain", "set-u"])
@pytest.mark.parametrize("kind,tool,inp,decision", [b[1:] for b in BACKSTOP], ids=[b[0] for b in BACKSTOP])
def test_guard_sh_stops_a_python_past_its_backstop(tmp_path, kind, tool, inp, decision, nounset):
    out, took = _guard_sh(tmp_path, kind, payload(tool, tmp_path, **inp), "sleep 8", nounset=nounset)
    assert took < 6, took   # the backstop, not the Python's 8 s
    if decision is None:
        assert out == ""
    else:
        hso = json.loads(out)["hookSpecificOutput"]
        assert hso["permissionDecision"] == decision and "out of time" in hso["permissionDecisionReason"]


@pytest.mark.parametrize("nounset", [False, True], ids=["plain", "set-u"])
def test_guard_sh_keeps_the_line_the_python_wrote_in_time(tmp_path, nounset):
    line = '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"x"}}'
    p = payload("Bash", tmp_path, command="git checkout -b topic")
    out, took = _guard_sh(tmp_path, "shell", p, f"printf '%s\\n' '{line}'; sleep 8", nounset=nounset)
    assert out == line + "\n" and took < 6   # its own decision stands, not bash's (which would pass this call)
    out, _ = _guard_sh(tmp_path, "shell", p, f"printf '%s\\n' '{line}'", nounset=nounset)
    assert out == line + "\n"   # in time: printed as before
    out, _ = _guard_sh(tmp_path, "shell", payload("Bash", tmp_path, command="git commit -m x"), "exit 0",
                       nounset=nounset)
    assert out == ""   # a Python that finished in time and said nothing: the call passes


def test_guard_sh_records_its_out_of_time_run(tmp_path):
    _guard_sh(tmp_path, "shell", payload("Bash", tmp_path, command="git commit -m x"), "sleep 8", selftime_on=True)
    evs = [json.loads(x) for f in (tmp_path / "home" / "ledger" / "engine").glob("exec-bash-*.jsonl")
           for x in f.read_text(encoding="utf-8").splitlines()]
    assert [(e["task"], e["category"]) for e in evs] == [("hook guard shell [out of time]", "out-of-time")]
    assert hooktiming.category_of(type("R", (), {"category": "", "task": evs[0]["task"]})()) == "out-of-time"
