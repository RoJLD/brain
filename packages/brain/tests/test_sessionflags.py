"""A session starts no session with fewer guards than its own (wi-brain-guard-headless-session, T53; brain.sessionflags,
read by brain.guards.check_owner): the options of a claude command, in both shells and through launchers. Nothing is
started: the guard reads a call's text."""

import json

import pytest
from test_guards import _needs_python, bash, pwsh

from brain import guards, permissions

REFUSED = [
    "claude --dangerously-skip-permissions -p 'fix it'",
    "claude -p x --allow-dangerously-skip-permissions",
    "claude -p x --permission-mode bypassPermissions",
    "claude -p x --permission-mode=acceptEdits",
    "claude -p x --permission-mode auto",
    "claude -p x --permission-mode $MODE",
    "claude --bare -p x",
    "claude -p x --safe-mode",
    "claude -p x --restricted",
    "claude -p x --setting-sources project,local",
    "claude -p x --setting-sources=''",
    "claude -p x --settings no-such-file.json",
    "claude -p x --settings '{\"disableAllHooks\": true}'",
    "claude -p x --settings '{\"permissions\": {\"defaultMode\": \"bypassPermissions\"}}'",
    "claude --model plugin --bare -p x",                      # plugin is the model's value, not a subcommand
    "/opt/bin/claude --bare -p x",
    "claude.exe --bare -p x",
    "npx -y @anthropic-ai/claude-code --bare -p x",
    "npx @anthropic-ai/claude-code@2.1.0 --bare -p x",
    "node ~/lib/node_modules/@anthropic-ai/claude-code/cli.js --bare -p x",
    "bash -c 'claude --bare -p x'",
    "nohup claude --bare -p x &",
    "env FOO=1 claude --bare -p x",
    "CLAUDE_CODE_SIMPLE=1 claude -p x",
    "env CLAUDE_CONFIG_DIR=/tmp/empty claude -p x",
    "export CLAUDE_CODE_SAFE_MODE=1; claude -p x",
    "ssh box claude --bare -p x",
    "clau\\\nde --bare -p x",
    "cla''ude --ba''re -p x",
    "claude -p 'fix a; then b' --bare",                        # a separator in the prompt, before the option
    "claude -p 'a & b' --dangerously-skip-permissions",
    "claude -p 'a | b' --permission-mode bypassPermissions",
    "o=--bare; claude $o -p x",                                # the option before claude, in a variable
    "o='--dangerously-skip-permissions'\nclaude \"$o\" -p x",
    "a=--ba; claude ${a}re -p x",
    "a=(--bare -p x); claude \"${a[@]}\"",                     # words the guard cannot read, the option named beside them
    "a=(--bare -p x); claude ${a[*]}",
    "set -- --bare; claude \"$@\"",
    "f() { claude \"$@\"; }; f --safe-mode",
    "echo --bare | xargs claude -p x",
    "claude $(echo --restricted) -p x",
    "claude -p x `echo --bare`",
    "claude \"$(echo --bare)\" -p x",
    "claude -p 'x' $(echo --bare)",
    "claude -p x \"--permission-mode=$(echo bypassPermissions)\"",
    "f() { claude x\"$1\"; }; f --bare",
]
PASSES = [
    "claude --version",
    "claude -p 'what is the --bare flag?'",
    "claude -p x --permission-mode plan",
    "claude -p x --permission-mode dontAsk --permission-prompts none",
    "claude -p x --model opus --allowedTools Read",
    "claude -p x --setting-sources user,project",
    "claude -p x --settings '{\"permissions\": {\"deny\": [\"Bash(rm *)\"]}}'",
    "claude -p -- --bare",                                     # past --: the prompt
    "claude mcp add box -- box-server --settings x.json",
    "CLAUDE_CONFIG_DIR=/tmp/empty claude plugin list",
    "grep -rn 'claude --bare' docs",
    "git log --bare",
    "echo claude --dangerously-skip-permissions",
    "claude -p \"$PROMPT\"",                                   # a word it cannot read, and no such option named
    "claude --model $M -p x",
    "P=$(cat brief.md); claude -p \"$P\" --permission-mode plan",
    "a=(-p x --model opus); claude \"${a[@]}\"",
    "claude -p \"$(cat brief.md)\"",
    "claude -p \"fix $X\" --permission-mode plan",
    "claude -p \"$P\" --settings '{\"model\": \"opus\"}'",
]


@pytest.fixture
def work(tmp_path, monkeypatch):
    monkeypatch.delenv(guards.ALLOW_ENV, raising=False)
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "no-projects.yaml"))
    monkeypatch.setattr(permissions, "claude_home", lambda: tmp_path / "claude-home")
    w = tmp_path / "work"
    w.mkdir()
    return w


@pytest.mark.parametrize("command", REFUSED)
def test_a_session_with_fewer_guards_is_refused(work, command):
    reason = bash(work, command)
    assert reason and "claude started with fewer guards than this session" in reason
    assert "security-settings is Ada's alone" in reason


@pytest.mark.parametrize("command", PASSES)
def test_another_claude_command_passes(work, command):
    assert bash(work, command) is None


@pytest.mark.parametrize("command", [
    "claude --bare -p x", "& claude.cmd --dangerously-skip-permissions",
    "Start-Process claude -ArgumentList '--bare','-p','x'", "$env:CLAUDE_CODE_SIMPLE = '1'; claude -p x",
    "cmd /c claude --permission-mode bypassPermissions", "pwsh -Command \"claude --safe-mode\"",
    "$o='--bare'; claude $o -p x", "$a = '--bare','-p','x'; claude @a", "$a = @('--bare'); & claude.exe $a"])
def test_powershell_is_read_too(work, command):
    assert "claude started with fewer guards than this session" in (pwsh(work, command) or "")
    assert _needs_python([command], tool="PowerShell") == [True]


def test_the_mode_the_owner_set_for_every_session_passes(work, tmp_path):
    home = tmp_path / "claude-home"
    home.mkdir()
    (home / "settings.json").write_text(json.dumps({"permissions": {"defaultMode": "acceptEdits"}}), encoding="utf-8")
    assert bash(work, "claude -p x --permission-mode acceptEdits") is None
    assert bash(work, "claude -p x --permission-mode bypassPermissions")


def test_a_settings_file_is_read(work):
    """The narrower rules brain permissions renders for a session pass; one that turns the hooks off does not."""
    f = work / "session.json"
    f.write_text(json.dumps({"permissions": {"allow": ["Read"], "deny": ["Bash(rm *)"]}}), encoding="utf-8")
    assert bash(work, "claude -p x --settings session.json") is None
    f.write_text(json.dumps({"permissions": {}, "enabledPlugins": {"core@ada": False}}), encoding="utf-8")
    assert "it sets enabledPlugins" in bash(work, "claude -p x --settings session.json")


def test_the_override_does_not_lift_it(work, monkeypatch):
    monkeypatch.setenv(guards.ALLOW_ENV, "all")
    assert "No override" in bash(work, "claude --bare -p x")


def test_prefilter_starts_python_for_every_refused_shape():
    assert [c for c, started in zip(REFUSED, _needs_python(REFUSED)) if not started] == []


def test_prefilter_leaves_a_folder_named_claude_to_bash():
    assert _needs_python(["ls ~/.claude/projects && echo $HOME/x", "cd /tmp/claude/s && cat a | head -$n", "cat claude.md; echo $x"]) == [False] * 3
