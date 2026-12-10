"""The token ledger's scanner in steps (brain.usage, brain.usage_shell; wi-brain-engine-debt batch 10): the behaviour
each step carries, checked through the public readers (usage.commands, usage.phase_of, usage.scan), so these tests
pass on the code before the split as after it."""

import pytest
from brain import usage
from test_usage import _asst, _prompt, _result, _tool, _write

T = "2026-11-02T10:"


@pytest.fixture
def projects_dir(tmp_path, monkeypatch):
    d = tmp_path / "claude" / "projects"
    d.mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    return d


# --- a shell command's programs ---

@pytest.mark.parametrize("cmd, keys", [
    ("git -C ../brain push origin x", ["git push"]),
    ("sudo nohup gh pr merge 3 --squash", ["gh pr merge"]),
    ("'C:\\Tools\\Git.EXE' status", ["git status"]),
    ("python3 -m brain item close wi-x", ["python -m brain item close"]),
    ("py -m pytest -q", ["python -m pytest"]),
    ("python -m", ["python"]),   # -m with no module: the program alone
    ("# a comment; -x; $HOME/bin/tool; <in; >out", []),
    ("cd x && echo y && export Z=1 && sleep 1", []),
    ("( git fetch ) && { npm ci; }", ["git fetch", "npm ci"]),
    ("git 'Status'", ["git"]),   # a subcommand that is not a word: none
    ("brain item", ["brain item"]),
    ("if true; then docker compose up -d; fi", ["docker compose"]),
    ("A=1 B=2 kubectl get pods", ["kubectl get"]),
    ("''", []),
])
def test_each_part_is_one_program_and_its_subcommands(cmd, keys):
    assert usage.commands(cmd) == keys


def test_a_command_that_is_not_text_has_no_program():
    assert usage.commands(None) == [] and usage.commands(["git", "push"]) == []


def test_the_shell_readers_are_the_same_objects_in_usage():
    from brain import usage_shell  # the split's own module (not on the code before it)
    assert usage.commands is usage_shell.commands and usage.phase_of is usage_shell.phase_of
    assert usage.SHELL_TOOLS is usage_shell.SHELL_TOOLS


# --- a tool call's phase ---

@pytest.mark.parametrize("use, phase", [
    ({"name": "mcp__ccd_host__sync_with_base_branch"}, "merge"),
    ({"name": "ReportFindings"}, "review"),
    ({"name": "TodoWrite"}, "ship"),
    ({"name": "mcp__ccd_pr__bind_pr"}, "ship"),
    ({"name": "MultiEdit"}, "build"),
    ({"name": "NotebookEdit"}, "build"),
    ({"name": "AskUserQuestion"}, "wait"),
    ({"name": "Skill", "input": {"skill": "ada-core:close-item"}}, "ship"),
    ({"name": "Skill", "input": {"skill": "simplify"}}, "review"),
    ({"name": "Skill", "input": {"skill": "run"}}, "explore"),
    ({"name": "Task", "input": {"subagent_type": "general-purpose", "description": "verify the finding"}}, "review"),
    ({"name": "Agent", "input": {"subagent_type": "Explore"}}, "explore"),
    ({"name": "PowerShell", "input": {"command": "Get-ChildItem"}}, "explore"),
    ({"name": "PowerShell", "input": {"command": "Set-Content x.txt y"}}, "build"),
    ({"name": "Bash", "input": {"command": "git -C ../b diff"}}, "review"),
    ({"name": "Bash", "input": {}}, "explore"),
    ({"name": "Grep", "input": {"pattern": "x"}}, "explore"),
    ({}, "explore"),
])
def test_each_tool_call_has_its_phase(use, phase):
    assert usage.phase_of([use]) == phase


def test_a_shell_command_takes_the_first_phase_its_text_matches():
    # a merge and a test in one command: merge, the stronger one, whatever the order in the text
    assert usage.phase_of([{"name": "Bash", "input": {"command": "pytest -q && git pull"}}]) == "merge"
    assert usage.phase_of([{"name": "Bash", "input": {"command": "git push && ruff check"}}]) == "test"


# --- the scan's steps: a priced message, a reload, the start, the calls, the prompt, the brief ---

def _session(projects_dir, records):
    return usage.scan(_write(projects_dir / "proj" / "s1.jsonl", records))


def test_a_rewritten_context_is_a_reload_except_on_the_first_message(projects_dir):
    row = _session(projects_dir, [
        _prompt(f"{T}00:00Z", "go"),
        _asst(f"{T}00:01Z", "m1", [{"type": "text", "text": "a"}], write=50_000),   # first: not a reload
        _asst(f"{T}00:02Z", "m2", [{"type": "text", "text": "b"}], read=40_000, write=10_000),   # mostly read
        _asst(f"{T}00:03Z", "m3", [{"type": "text", "text": "c"}], read=1_000, write=30_000),    # rewritten
        _asst(f"{T}00:04Z", "m4", [{"type": "text", "text": "d"}], read=0, write=15_000),        # small context
    ])
    assert row["signals"]["reloads"] == 1 and row["signals"]["reload_tokens"] == 30_000
    assert row["phases"]["reload"]["cost"] == pytest.approx(30_000 * 8 / 1e6)   # m3's cache written again, at the 1 h write price
    assert row["phases"]["explore"]["messages"] == 4


def test_the_start_counts_the_first_messages_only(projects_dir):
    records = [_prompt(f"{T}00:00Z", "go")]
    for i in range(usage.START_MESSAGES + 3):
        records.append(_asst(f"{T}{i + 1:02d}:00Z", f"m{i}", [_tool(f"t{i}", "Read", file_path="x")], read=100))
        records.append(_result(f"{T}{i + 1:02d}:01Z", f"t{i}"))
    row = _session(projects_dir, records)
    assert row["start_cost"]["messages"] == usage.START_MESSAGES
    assert row["start_cost"]["tool_calls"] == usage.START_MESSAGES
    assert row["start_cost"]["cache_read"] == 100 * usage.START_MESSAGES
    assert row["signals"]["messages"] == usage.START_MESSAGES + 3


def test_the_calls_that_are_not_shell_say_what_they_say(projects_dir):
    row = _session(projects_dir, [
        _prompt(f"{T}00:00Z", "go"),
        _asst(f"{T}00:01Z", "m1", [_tool("t1", "mcp__ccd_turn__update_plan", items=[{}, {}, {}]),
                                   _tool("t2", "MultiEdit", file_path="a.py"),
                                   _tool("t3", "NotebookEdit", notebook_path="n.ipynb"),
                                   _tool("t4", "AskUserQuestion", questions=[]),
                                   _tool("t5", "mcp__ccd_turn__update_plan", items="not a list"),
                                   _tool("t6", "mcp__ccd_turn__wrap_up", recap="x", blocked=True),
                                   _tool("t7", "mcp__ccd_session__start_session", prompt="Task: do x"),
                                   _tool("t8", "ToolSearch", query="x")]),
    ])
    sig = row["signals"]
    assert (sig["plan_first"], sig["plan_last"], sig["plan_versions"]) == (3, 3, 1)
    assert sig["files_edited"] == 2 and sig["asks"] == 1 and sig["blocked"] == 1 and sig["tool_calls"] == 8
    assert row["spawned"] == [usage.brief_key("Task: do x")]
    # the plan tools and ToolSearch are bookkeeping, not steps: the 3-step runs of the others
    assert set(row["ngrams"]) == {"MultiEdit > NotebookEdit > AskUserQuestion",
                                  "NotebookEdit > AskUserQuestion > start_session"}


def test_a_shell_call_counts_its_programs_closes_merges_and_rebases(projects_dir):
    cmd = "git -C ../b rebase origin/main && brain item close wi-a --pr 'r #1'; brain item close wi-a"
    row = _session(projects_dir, [
        _prompt(f"{T}00:00Z", "go"),
        _asst(f"{T}00:01Z", "m1", [_tool("t1", "Bash", command=cmd)]),
    ])
    assert row["closed"] == ["wi-a"]
    assert row["signals"]["merges"] == 1 and row["signals"]["rebases"] == 1
    assert sorted(row["commands"]) == ["brain item close", "git rebase"]
    assert row["commands"]["brain item close"]["calls"] == 2


def test_a_meta_or_empty_prompt_is_not_a_prompt(projects_dir):
    meta = {**_prompt(f"{T}00:01Z", "<system-reminder>x</system-reminder>"), "isMeta": True}
    row = _session(projects_dir, [
        meta, _prompt(f"{T}00:02Z", "   "),
        _prompt(f"{T}00:03Z", "<command-name>/code-review</command-name> go"),
        _asst(f"{T}00:04Z", "m1", [{"type": "text", "text": "ok"}]),
    ])
    assert row["signals"]["prompts"] == 1
    assert row["skills"]["code-review"]["calls"] == 1
    assert row["brief"]["chars"] == len("<command-name>/code-review</command-name> go")


@pytest.mark.parametrize("prompt, cls, budget", [
    ("**Task class:** strategic. **Context budget:** 1M.", "strategic", 1_000_000),
    ("Task class: trivial, context budget: 0,5m", "trivial", 500_000),
    ("Context budget 600k", "", 600_000),
    ("no brief at all, wi-b and wi-b and ms-c", "", None),   # the transcript's: none
])
def test_the_brief_is_read_from_the_first_prompt(projects_dir, prompt, cls, budget):
    row = _session(projects_dir, [_prompt(f"{T}00:00Z", prompt), _prompt(f"{T}00:01Z", "Task class: standard")])
    b = row["brief"]
    assert (b["class"], b["budget"], b["side"], b["chars"]) == (cls, budget, False, len(prompt))
    assert b["key"] == usage.brief_key(prompt)
    if prompt.startswith("no brief"):
        assert b["items"] == ["wi-b", "ms-c"]
