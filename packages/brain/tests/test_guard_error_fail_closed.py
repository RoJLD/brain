"""A guard's internal error refuses what the floor and the owner-only registry protect (threat T29,
wi-brain-guard-error-fail-closed): a git commit, a git push, a gesture of brain.gestures' registry, a shell call the
guard cannot read, a session's security settings and the scheduled-tasks tool; any other call goes through, logged.
Each check is made to raise in turn, then the guard outside its checks, the ledger's write and every sibling path
through the door: the soft deadline (guards.fail_mode), guard.sh's backstop and guard.sh without a Python that
imports brain, and the MCP server. Each decides the same way for the same call."""

import io
import json
import os
import subprocess

import pytest
from test_capture import _bash
from test_guards import PLUGIN, payload

from brain import gestures, guards, mcpguards, tokenguard

# (id, tool, command, what the refusal names: '' for a call that goes through)
CALLS = [
    ("commit", "Bash", "git commit -m x", "a git commit"),
    ("commit-all", "Bash", "git add -A && git commit -am x", "a git commit"),
    ("push", "Bash", "git push origin HEAD", "a git push"),
    ("push-powershell", "PowerShell", "git push origin main", "a git push"),
    ("push-nested", "Bash", "bash -c 'git push origin HEAD'", "a git push"),
    ("commit-wrapped", "Bash", "sudo git commit -m x", "a git commit"),
    ("gesture", "Bash", "brain usage allow --hours 2", "an owner's gesture (brain usage allow)"),
    ("gesture-wrapped", "Bash", "bash -c 'brain schedule install --apply'",
     "an owner's gesture (brain schedule install --apply)"),
    ("decrypt", "Bash", "age -d -i key.txt secrets.age", "an owner's gesture (age -d)"),
    ("decrypt-powershell", "PowerShell", "Get-Secret -Name token -AsPlainText", "an owner's gesture (get-secret)"),
    ("strict-gesture-off", "Bash", "brain queue apply ddr-1", ""),   # guards.owner_strict off: not protected
    ("proof", "Bash", "echo x > ~/.brain/public-check/a/b/c", "a write into the proofs of the brain's home"),
    ("proof-powershell", "PowerShell", "Remove-Item ~/.brain/cache/never.json", "a write into the proofs of the brain's home"),
    ("read", "Bash", "ls -la", ""),
    ("git-read", "Bash", "git log --oneline -3", ""),
    ("branch", "Bash", "git checkout -b topic", ""),
]
# git SUB --continue commits what the index holds: whole, cut short as git allows, and git am's other names for it
# (apart from CALLS, so that not every check is made to raise on each of them)
CONTINUED = [
    ("merge-continue", "Bash", "git merge --continue", "a git commit"),
    ("merge-cont", "Bash", "git merge --cont", "a git commit"),
    ("rebase-con", "Bash", "git rebase --con", "a git commit"),
    ("cherry-pick-cont", "PowerShell", "git cherry-pick --cont", "a git commit"),
    ("revert-cont", "Bash", "git revert --cont", "a git commit"),
    ("am-cont", "Bash", "git am --cont", "a git commit"),
    ("am-r", "Bash", "git am -r", "a git commit"),
    ("am-resolved", "Bash", "git am --resolved", "a git commit"),
    ("merge-continue-nested", "Bash", "bash -c 'git merge --continue'", "a git commit"),
    ("merge-cont-nested", "Bash", "bash -c 'git merge --cont'", "a git commit"),
    ("am-r-wrapped", "Bash", "sudo git am -r", "a git commit"),
    ("merge-abort", "Bash", "git merge --abort", ""),
    ("rebase-skip", "Bash", "git rebase --skip", ""),
    ("am-patch", "Bash", "git am --3way fix.patch", ""),
]
# Each check of the shell path (guards.refusals), as the module attribute a test makes raise, and its guard
CHECKS = [("check_production", "production"), ("check_shell_writes", "production"), ("check_owner", "owner"),
          ("check_power", "power"), ("check_third_party", "third-party"), ("check_attribution", "attribution"),
          ("check_config", "public"), ("check_secrets", "secrets"), ("check_markers", "markers"),
          ("check_public", "public"), ("check_public_commit", "public"), ("check_public_text", "public"),
          ("check_boundary", "public"),
          ("check_branches", "branches"),
          ("check_merge_stale", "merges")]


@pytest.fixture
def work(tmp_path, monkeypatch, brain_home):
    """A working folder, the guards' override unset, no gitleaks, no agent marker (the owner's tests' state)."""
    monkeypatch.delenv(guards.ALLOW_ENV, raising=False)
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "no-projects.yaml"))
    monkeypatch.setattr(guards, "gitleaks", lambda repo: None)
    d = tmp_path / "work"
    d.mkdir()
    return d


def _boom(*_a, **_k):
    raise RuntimeError("a guard's bug")


def _decide(p) -> dict | None:
    out = io.StringIO()
    assert guards.main(stdin=io.StringIO(json.dumps(p) if isinstance(p, dict) else p), stdout=out) == 0
    return json.loads(out.getvalue())["hookSpecificOutput"] if out.getvalue() else None


def _ledger(brain_home) -> list[dict]:
    return [json.loads(line) for f in (brain_home / "ledger").glob("guards-*.jsonl")
            for line in f.read_text(encoding="utf-8").splitlines()]


def _errors(brain_home) -> str:
    f = brain_home / "ledger" / "errors.log"
    return f.read_text(encoding="utf-8") if f.exists() else ""


# --- what is protected ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("tool,command,what", [c[1:] for c in CALLS + CONTINUED], ids=[c[0] for c in CALLS + CONTINUED])
def test_protected_names_what_the_floor_and_the_registry_protect(work, tool, command, what):
    powershell = tool == "PowerShell"
    assert guards.protected(guards.calls(command, str(work), powershell), powershell, command) == what


def test_a_strict_gesture_is_protected_under_owner_strict(work, tmp_path, monkeypatch):
    cfg = tmp_path / "strict.json"
    cfg.write_text(json.dumps({"v": 1, "guards": {"owner_strict": True}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    command = "brain queue apply ddr-1"
    assert guards.protected(guards.calls(command, str(work)), False, command) == "an owner's gesture (brain queue apply)"


# --- each check made to raise ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("name,guard", CHECKS, ids=[c[0] for c in CHECKS])
@pytest.mark.parametrize("tool,command,what", [c[1:] for c in CALLS], ids=[c[0] for c in CALLS])
def test_each_check_that_raises_refuses_a_protected_call(work, brain_home, monkeypatch, name, guard, tool, command,
                                                         what):
    (brain_home / "ledger").mkdir(parents=True)
    monkeypatch.setattr(guards, name, _boom)
    hso = _decide(payload(tool, work, command=command))
    rows = [r for r in _ledger(brain_home) if r["check"] == "error"]
    if what and hso is not None and "failed on" not in hso["permissionDecisionReason"]:
        # an earlier check refused the call on its own (the owner guard on a gesture): still refused
        assert hso["permissionDecision"] == "deny" and rows == [], (name, command)
        return
    assert f"guard {guard}: RuntimeError: a guard's bug" in _errors(brain_home)
    if not what:   # the rest goes through, logged
        assert hso is None, (name, command)
        assert [(r["guard"], r["decision"]) for r in rows] == [(guard, "passed")], rows
        return
    reason = hso["permissionDecisionReason"]
    assert hso["permissionDecision"] == "deny"
    assert f"the {guard} guard failed on {what} (RuntimeError), so it refuses" in reason, reason
    assert f"BRAIN_GUARD_ALLOW={guard} (or {guard}:error)" in reason   # the guard's own override lifts it
    assert [(r["guard"], r["decision"]) for r in rows] == [(guard, "denied")], rows


@pytest.mark.parametrize("tool,command,what", [c[1:] for c in CONTINUED], ids=[c[0] for c in CONTINUED])
def test_the_secrets_check_that_raises_refuses_a_continue_however_short(work, monkeypatch, tool, command, what):
    monkeypatch.setattr(guards, "check_secrets", _boom)
    hso = _decide(payload(tool, work, command=command))
    if not what:
        assert hso is None, command
        return
    assert hso is not None and hso["permissionDecision"] == "deny", command
    assert f"the secrets guard failed on {what} (RuntimeError), so it refuses" in hso["permissionDecisionReason"]


def test_the_token_check_that_raises_refuses_a_commit(work, monkeypatch):
    monkeypatch.setattr(tokenguard, "check", _boom)
    assert "the owner guard failed on a git commit" in _decide(payload("Bash", work, command="git commit -m x"))[
        "permissionDecisionReason"]
    assert _decide(payload("Bash", work, command="ls -la")) is None


def test_the_guard_s_override_lifts_its_error_refusal(work, brain_home, monkeypatch):
    (brain_home / "ledger").mkdir(parents=True)
    monkeypatch.setattr(guards, "check_secrets", _boom)
    for allow in ("secrets", "secrets:error"):
        monkeypatch.setenv(guards.ALLOW_ENV, allow)
        assert _decide(payload("Bash", work, command="git commit -m x")) is None, allow
    assert [(r["guard"], r["check"], r["decision"]) for r in _ledger(brain_home)] == [
        ("secrets", "error", "overridden")] * 2
    monkeypatch.setenv(guards.ALLOW_ENV, "markers")   # another guard's override lifts nothing
    assert _decide(payload("Bash", work, command="git commit -m x"))["permissionDecision"] == "deny"


def test_the_mcp_server_refuses_on_any_check_error(work, monkeypatch):
    """brain.mcpguards judges with strict=True: a check that raises refuses whatever the call."""
    monkeypatch.setattr(guards, "check_branches", _boom)
    for command in ("ls -la", "git commit -m x"):
        hits = list(guards.refusals(payload("Bash", work, command=command), strict=True))
        assert hits and hits[0][0] == "branches" and "could not judge the call" in hits[0][2], command
    assert mcpguards.judge.__doc__ and "fail closed" in mcpguards.judge.__doc__


# --- the guard outside its checks ------------------------------------------------------------------------------------

OUTER = [  # (id, tool, tool_input, its decision when the guard itself fails)
    ("commit", "Bash", {"command": "git commit -m x"}, "deny"),
    ("push", "PowerShell", {"command": "git push"}, "deny"),
    ("gesture", "Bash", {"command": "brain handover root"}, "deny"),
    ("decrypt", "Bash", {"command": "gpg --decrypt vault.gpg"}, "deny"),
    ("terminal-push", "mcp__terminal__run_in_terminal", {"command": "git push", "cwd": "."}, "deny"),
    ("read", "Bash", {"command": "ls -la"}, None),
    ("edit", "Write", {"file_path": "a.md", "content": "x"}, None),
    ("scheduled-task", "mcp__scheduled-tasks__create_scheduled_task", {"taskId": "t"}, "deny"),
    ("permission-mode", "mcp__ccd_session_mgmt__set_session_permission_mode", {"mode": "auto"}, "deny"),
    ("archive", "mcp__ccd_session_mgmt__archive_session", {"session_id": "x"}, "ask"),
]


@pytest.mark.parametrize("tool,inp,decision", [c[1:] for c in OUTER], ids=[c[0] for c in OUTER])
def test_the_guard_that_fails_outside_its_checks(work, brain_home, monkeypatch, tool, inp, decision):
    (brain_home / "ledger").mkdir(parents=True)
    monkeypatch.setattr(guards, "refusals", _boom)
    p = payload(tool, work, **{k: v for k, v in inp.items() if k != "cwd"})
    p["tool_input"].update({k: v for k, v in inp.items() if k == "cwd"})   # run_in_terminal's own folder
    hso = _decide(p)
    assert "guard: RuntimeError: a guard's bug" in _errors(brain_home)
    assert (hso and hso["permissionDecision"]) == decision
    if decision == "deny" and tool.startswith(("Bash", "PowerShell", "mcp__terminal", "mcp__scheduled")):
        assert "the guard failed on" in hso["permissionDecisionReason"]
        assert "runs it in their own terminal" in hso["permissionDecisionReason"]
        assert [r["decision"] for r in _ledger(brain_home) if r["check"] == "error"] == ["denied"]
    if decision is None:
        assert [r["decision"] for r in _ledger(brain_home) if r["check"] == "error"] == ["passed"]


def test_a_shell_call_the_guard_cannot_read_is_refused(work, monkeypatch):
    """The parse raising: the call may be a commit, as one not parsed by its deadline (shell's fail mode)."""
    monkeypatch.setattr(guards, "calls", _boom)
    reason = _decide(payload("Bash", work, command="ls -la"))["permissionDecisionReason"]
    assert guards.UNREAD in reason
    assert _decide(payload("Write", work, file_path="a.md", content="x")) is None   # an edit is no shell call


def test_a_payload_the_guard_cannot_read_is_refused(work):
    assert _decide("not json")["permissionDecision"] == "deny"


def test_a_refusal_the_ledger_cannot_take_is_still_a_refusal(work, tmp_path, monkeypatch):
    """A production refusal whose ledger write raises (a lock that times out) stays a refusal, not a pass."""
    prod = tmp_path / "demo-lab"
    (prod / ".git").mkdir(parents=True)
    reg = tmp_path / "projects.yaml"
    reg.write_text(f"demo: {{root: {prod.as_posix()}, production: [.]}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    monkeypatch.setattr(guards, "_record", _boom)
    hso = _decide(payload("Bash", prod, command="git checkout main"))
    assert hso["permissionDecision"] == "deny" and "production" in hso["permissionDecisionReason"]


# --- every sibling path decides the same way -------------------------------------------------------------------------

def _bash_functions(lines: list[str], call: str) -> list[str]:
    """guard.sh sourced, ``call`` run on each payload line: its stdout per line."""
    sh = _bash()
    if not sh:
        pytest.skip("no bash")
    script = (f'source "{(PLUGIN / "hooks" / "guard.sh").as_posix()}"; '
              f'while IFS= read -r l; do {call}; echo "<end>"; done')
    out = subprocess.run([sh, "-c", script], input=("\n".join(lines) + "\n").encode(), capture_output=True,
                         timeout=60, env={**os.environ, "BRAIN_CONFIG": ""})
    assert out.returncode == 0, out.stderr
    return out.stdout.decode().split("<end>")[:-1]


@pytest.mark.parametrize("tool,command,what", [c[1:] for c in CALLS + CONTINUED], ids=[c[0] for c in CALLS + CONTINUED])
def test_the_error_the_deadline_and_the_backstop_agree(work, monkeypatch, tool, command, what):
    """One call, four doors: a check's error, the guard's own error, the soft deadline's fail mode (guards.fail_mode
    given what the worker found) and guard.sh's backstop (out_of_time) all refuse it, or all let it through."""
    p = payload(tool, work, command=command)
    with monkeypatch.context() as m:
        m.setattr(guards, "check_production", _boom)
        by_check = _decide(p)
    with monkeypatch.context() as m:
        m.setattr(guards, "refusals", _boom)
        by_guard = _decide(p)
    powershell = tool == "PowerShell"
    guarded = guards.protected(guards.calls(command, str(work), powershell), powershell, command)
    mode = guards.fail_mode(guards.category(p), p, {}, "off", guarded)
    [backstop] = _bash_functions([json.dumps(p)], 'out_of_time shell "$l" 28')
    refused = [by_check is not None, by_guard is not None, mode == "closed", bool(backstop.strip())]
    assert refused == [bool(what)] * 4, (command, refused)


def test_guard_sh_names_every_gesture_of_the_registry():
    """owner_gesture (guard.sh's backstop and its no-Python path) knows each gesture the registry refuses always,
    through the spellings tests/test_gestures.py uses; reads and mentions pass."""
    from test_gestures import spellings
    commands = [c for g in gestures.GESTURES if g.guard == "always" and g.program == "brain" for c in spellings(g)]
    commands += [".\\install.ps1 -Apply", *DECRYPTS]
    lines = [json.dumps(payload("Bash", "D:/w", command=c)) for c in commands]
    found = _bash_functions(lines, 'owner_gesture shell "$l" && echo 1 || echo 0')
    assert [c for c, f in zip(commands, found, strict=True) if f.strip() != "1"] == []
    reads = ["brain usage guard", "brain vault status", "brain vault canary", "age -e -r age1x f", "gpg --verify f.sig",
             "sops -e f.yaml", "secret-tool store --label x a b", "systemd-creds has-tpm2", "ls -la"]
    lines = [json.dumps(payload("Bash", "D:/w", command=c)) for c in reads]
    assert [f.strip() for f in _bash_functions(lines, 'owner_gesture shell "$l" && echo 1 || echo 0')] == ["0"] * len(
        reads)


DECRYPTS = ["age -d -i k f.age", "rage --decrypt f.age", "gpg -d vault.gpg", "gpg2 --decrypt-files a.gpg",
            "sops -d s.yaml", "sops decrypt s.yaml", "sops exec-env s.yaml env", "secret-tool lookup service brain",
            "systemd-creds --user decrypt --name=device f.cred -",
            "security find-generic-password -s brain -w", "Get-Secret -Name x", "Get-StoredCredential -Target x"]


def _guard_sh(tmp_path, p, kind):
    """guard.sh on payload ``p`` with a Python that cannot import brain: its stdout."""
    sh = _bash()
    if not sh:
        pytest.skip("no bash")
    fake = tmp_path / "python-without-brain"
    fake.write_text("#!/bin/sh\necho 'ModuleNotFoundError: No module named brain' >&2\nexit 1\n", encoding="utf-8")
    fake.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if k not in ("BRAIN_PYTHON", "BRAIN_CONFIG")}
    env.update(BRAIN_HOME=str(tmp_path / "home"), BRAIN_SELFTIME="0", BRAIN_PYTHON=fake.as_posix())
    out = subprocess.run([sh, str(PLUGIN / "hooks" / "guard.sh"), kind], input=json.dumps(p), capture_output=True,
                         text=True, env=env, timeout=60)
    assert out.returncode == 0, out.stderr
    return out.stdout


@pytest.mark.parametrize("tool,command,what", [c[1:] for c in CALLS], ids=[c[0] for c in CALLS])
def test_guard_sh_without_python_agrees(tmp_path, tool, command, what):
    out = _guard_sh(tmp_path, payload(tool, tmp_path, command=command), "shell")
    assert bool(out) == bool(what), (command, out)
    if out:
        assert json.loads(out)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_guard_sh_without_python_refuses_the_scheduled_tasks_tool(tmp_path):
    out = _guard_sh(tmp_path, payload("mcp__scheduled-tasks__create_scheduled_task", tmp_path, taskId="t"), "tool")
    assert json.loads(out)["hookSpecificOutput"]["permissionDecision"] == "deny"
