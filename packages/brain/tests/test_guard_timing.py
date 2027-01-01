"""The guard's run times by category (wi-brain-guard-timing-by-category): each guard run's exec event names the path
the call took (its category) and the seconds of its parts (its steps); brain perf --categories reads them back per
category, with the slow runs and why, the timeout kills from the transcripts, and a soft deadline per category."""

import io
import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from test_selftime import HOOKS, _bash, _hook, _lines, _valid

from brain import guards, hooktiming, perf, schema, selftime
from brain.commands import perf as perf_cmd


@pytest.fixture
def on(monkeypatch, brain_home):
    monkeypatch.delenv("BRAIN_SELFTIME", raising=False)
    monkeypatch.delenv("BRAIN_HOOK_T0", raising=False)
    monkeypatch.setenv("BRAIN_CAPTURE", "0")   # no guards ledger: the events alone
    return brain_home / "ledger" / "engine"


def _payload(tool: str, cwd: Path, **inp) -> dict:
    return {"tool_name": tool, "tool_input": inp, "cwd": str(cwd)}


def _guard_event(on: Path, payload: dict, kind: str = "shell") -> dict:
    """guard.py's run of ``payload``, as the hook runs it (brain.selftime.hook around brain.guards.main); its event."""
    for f in on.glob("exec-2*.jsonl"):
        f.unlink()
    selftime.hook(f"hook guard {kind}", guards.main, io.StringIO(json.dumps(payload)), io.StringIO())
    (ev,) = _lines(on, "exec-2*.jsonl")
    return _valid(ev)


# --- the category reaches the ledger ---

def test_the_category_and_the_steps_reach_the_exec_event(on, tmp_path, monkeypatch):
    monkeypatch.setattr(selftime, "STEP_MIN_S", 0.0)   # every step kept, however quick
    ev = _guard_event(on, _payload("Bash", tmp_path, command="git push origin HEAD"))
    assert ev["task"] == "hook guard shell" and ev["category"] == "shell:push"
    assert {"config", "parse", "public:public", "merges:stale"} <= set(ev["steps"])
    assert all(isinstance(v, (int, float)) and v >= 0 for v in ev["steps"].values())


def test_a_quick_step_is_left_out(on, tmp_path):
    ev = _guard_event(on, _payload("Bash", tmp_path, command="ls"))
    assert ev["category"] == "shell"
    assert all(v >= selftime.STEP_MIN_S for v in ev.get("steps", {}).values())


@pytest.mark.parametrize(("kind", "payload", "category"), [
    ("edit", {"tool_name": "Edit", "tool_input": {"file_path": "a.txt", "old_string": "a", "new_string": "b"}},
     "edit"),
    ("shell", {"tool_name": "Bash", "tool_input": {"command": "cat a.txt | wc -l"}}, "shell"),
    ("shell", {"tool_name": "Bash", "tool_input": {"command": ""}}, "shell"),
    ("shell", {"tool_name": "Bash", "tool_input": {"command": "git status && git log -1"}}, "shell"),
    ("shell", {"tool_name": "Bash", "tool_input": {"command": "gh pr view 3"}}, "shell:gh"),
    ("shell", {"tool_name": "Bash", "tool_input": {"command": "git checkout -b claude/x"}}, "shell:git"),
    ("shell", {"tool_name": "Bash", "tool_input": {"command": "git add -A && git commit -m x"}}, "shell:commit"),
    ("shell", {"tool_name": "Bash", "tool_input": {"command": "git rebase --continue"}}, "shell:commit"),
    ("shell", {"tool_name": "Bash", "tool_input": {"command": "git commit -m x && git -C sub push"}}, "shell:push"),
    ("shell", {"tool_name": "PowerShell", "tool_input": {"command": "git push; gh pr create"}}, "shell:push"),
    ("shell", {"tool_name": "mcp__terminal__run_in_terminal", "tool_input": {"command": "git commit -m y"}},
     "shell:commit"),
    ("tool", {"tool_name": "mcp__scheduled-tasks__create_scheduled_task", "tool_input": {}}, "tool"),
    ("tool", {"tool_name": "mcp__ccd_session_mgmt__set_remote_control", "tool_input": {"enabled": False}},
     "remote-control"),
    ("tool", {"tool_name": "mcp__ccd_session_mgmt__archive_session", "tool_input": {"session_id": "x"}}, "archive"),
])
def test_the_category_of_a_payload_is_the_runs(on, tmp_path, kind, payload, category):
    """guards.category (what a killed run is filed under, from its transcript) says what the run's event says."""
    payload = {**payload, "cwd": str(tmp_path)}
    assert guards.category(payload) == category
    assert _guard_event(on, payload, kind)["category"] == category


@pytest.mark.parametrize("command", ["git merge --continue", "git merge --cont", "git rebase --con",
                                     "git cherry-pick --cont", "git revert --cont", "git am --cont", "git am -r",
                                     "git am -3r", "git am -r3", "git am -rq", "git am --resolved"])
def test_a_continue_however_short_has_a_commits_category_and_deadline(tmp_path, command):
    """The short forms of --continue, and git am's other names for it, wait as long as the full form and are refused
    out of time as it is."""
    cat = guards.shell_category(guards.calls(command, str(tmp_path)))
    assert cat == "shell:commit"
    assert guards.deadline(cat) == 24 and guards.fail_mode(cat, _payload("Bash", tmp_path, command=command)) == "closed"


@pytest.mark.parametrize(("command", "category"), [
    ("git merge main", "shell:git"), ("git merge --abort", "shell:git"), ("git merge --commit main", "shell:git"),
    ("git rebase --skip", "shell:git"), ("git rebase --edit-todo", "shell:git"), ("git rebase -r main", "shell:git"),
    ("git cherry-pick --quit", "shell:git"), ("git revert HEAD", "shell:git"), ("git am --abort", "shell:git"),
    ("git am --reject fix.patch", "shell:git"), ("git checkout --conflict=diff3 a.txt", "shell:git"),
    ("git log -r --cont", "shell"), ("git push --cont", "shell:push")])
def test_what_continues_nothing_keeps_its_category(tmp_path, command, category):
    assert guards.shell_category(guards.calls(command, str(tmp_path))) == category


def test_every_category_is_listed():
    assert set(guards.SHELL_CATEGORIES) <= set(guards.CATEGORIES)
    assert len(set(guards.CATEGORIES)) == len(guards.CATEGORIES)


def test_the_bash_fast_path_names_its_category(on, tmp_path):
    out = _hook("guard.sh", _payload("Bash", tmp_path, command="ls -la"), "shell",
                BRAIN_PYTHON=str(tmp_path / "no-python"))
    assert out.returncode == 0
    (ev,) = _lines(on, "exec-bash-*.jsonl")
    assert _valid(ev)["category"] == "prefilter" and ev["task"] == "hook guard shell [bash]"


def test_a_guard_that_cannot_run_names_its_category(on, tmp_path):
    on.mkdir(parents=True)   # with no PATH, bash's mkdir is not found
    out = _hook("guard.sh", _payload("Bash", tmp_path, command="git commit -m x"), "shell",
                BRAIN_PYTHON=str(tmp_path / "python.exe"), PATH=str(tmp_path))   # no Python at all
    assert out.returncode == 0 and "cannot run" in out.stdout
    (ev,) = _lines(on, "exec-bash-*.jsonl")
    assert _valid(ev)["category"] == "cannot-run" and ev["exit"] == 1


def test_another_bash_hook_names_none(on):
    assert _hook("budget.sh", {"tool_name": "Read"}).returncode == 0
    (ev,) = _lines(on, "exec-bash-*.jsonl")
    assert "category" not in _valid(ev)


def test_a_caller_under_set_u_passes_no_category(on):
    # inject-rules.sh runs under set -u and calls selftime_bash with two arguments: an unset $3 must not fail it
    bash = _bash()
    if not bash:
        pytest.skip("no bash")
    env = {k: v for k, v in os.environ.items() if k != "BRAIN_SELFTIME"}
    script = f'set -u; . "{(HOOKS / "common.sh").as_posix()}"; selftime_bash "hook rules" 0'
    out = subprocess.run([bash, "-c", script], capture_output=True, text=True, env=env, timeout=60)
    assert out.returncode == 0 and "unbound" not in out.stderr, out.stderr
    (ev,) = _lines(on, "exec-bash-*.jsonl")
    assert _valid(ev)["task"] == "hook rules" and "category" not in ev


# --- brain.selftime's tag and step ---

def test_the_first_tag_wins_and_steps_add_up(on):
    with selftime.run("hook guard shell", hook=True, from_import=False) as r:
        selftime.tag("archive")
        selftime.tag("shell")
        selftime.step("git", 0.25)
        selftime.step("git", 0.5)
        selftime.step("quick", 0.001)
    assert r.event["category"] == "archive" and r.event["steps"] == {"git": 0.75}
    assert _valid(r.event)


def test_tag_and_step_outside_a_run_do_nothing(on):
    selftime.tag("shell")
    selftime.step("x", 1.0)
    with selftime.run("brain status", from_import=False) as r:
        pass
    assert "category" not in r.event and "steps" not in r.event


def test_a_commands_run_gets_neither(on, tmp_path):
    """brain mcp serve judges every tool call of its life through brain.guards inside one command run: the guard's
    tags and steps stay off that event (review finding)."""
    with selftime.run("brain mcp serve", from_import=False) as r:
        list(guards.refusals(_payload("Bash", tmp_path, command="git commit -m x"), strict=True))
        selftime.tag("shell")
        selftime.step("x", 1.0)
    assert "category" not in r.event and "steps" not in r.event


def test_an_early_refusal_still_names_its_category(on, tmp_path, monkeypatch):
    """refusals returns before its own tag when the floor is not locked (or config.json unreadable): the run is
    still filed under its payload's category, as its kills are (review finding)."""
    monkeypatch.setattr(guards.floor, "unlocked", lambda *a: "C:/somewhere")
    ev = _guard_event(on, _payload("Bash", tmp_path, command="git commit -m x"))
    assert ev["category"] == "shell:commit"
    monkeypatch.setattr(guards.config, "load", lambda *a, **k: (_ for _ in ()).throw(OSError("no")))
    ev = _guard_event(on, _payload("Edit", tmp_path, file_path="a.txt"), "edit")
    assert ev["category"] == "edit"


def test_a_warnings_ledger_write_is_counted_once(on, tmp_path, monkeypatch):
    """The step notes holds the notes' own time; the warning's ledger write is the step record alone (review
    finding: it was in both, and why()'s unaccounted part came out too small)."""
    import time as clock
    monkeypatch.delenv("BRAIN_CAPTURE")
    (on.parent).mkdir(parents=True, exist_ok=True)   # the ledger folder: _record writes
    monkeypatch.setattr(guards, "heredoc_note", lambda payload: "a note")
    append = guards.timing.append

    def slow(f, rec, *a, **k):   # the guards ledger slow, the exec event written as it is
        if Path(f).name.startswith("guards-"):
            clock.sleep(0.2)
        return append(f, rec, *a, **k)

    monkeypatch.setattr(guards.timing, "append", slow)
    ev = _guard_event(on, _payload("Bash", tmp_path, command="ls"))
    assert ev["steps"]["record"] >= 0.2 and ev["steps"].get("notes", 0) < 0.2


def test_a_hook_run_counts_its_start_as_a_step(on, monkeypatch):
    import time
    monkeypatch.setenv("BRAIN_HOOK_T0", f"{time.time() - 0.4:.6f}")
    with selftime.run("hook guard edit", hook=True) as r:
        pass
    assert 0.35 <= r.event["steps"]["start"] <= r.event["duration_s"]


def test_the_schema_takes_the_fields_and_refuses_bad_ones():
    ev = {"v": 1, "kind": "exec", "at": "2026-11-29T10:00:00Z", "host": "box", "task": "hook guard shell",
          "start": "2026-11-29T10:00:00Z", "end": "2026-11-29T10:00:01Z", "duration_s": 1.0, "exit": 0,
          "category": "shell:push", "steps": {"start": 0.5, "public:public": 0.4}}
    assert schema.check("event", ev)[0] == []
    assert schema.check("event", {**ev, "steps": {"start": -1}})[0]
    assert schema.check("event", {**ev, "category": ""})[0]


# --- brain perf --categories ---

NOW = datetime(2026, 11, 29, 12, tzinfo=timezone.utc)


def _ev(task: str, d: float, category: str | None = None, steps: dict | None = None, minutes: int = 60) -> dict:
    end = NOW - timedelta(minutes=minutes)
    ev = {"v": 1, "kind": "exec", "at": end.isoformat(), "host": "box", "project": "brain", "task": task,
          "version": "0.7.2", "start": (end - timedelta(seconds=d)).isoformat(), "end": end.isoformat(),
          "duration_s": d, "exit": 0}
    if category:
        ev["category"] = category
    if steps:
        ev["steps"] = steps
    return ev


def _ledger(home: Path, events: list[dict]) -> None:
    d = home / "ledger" / "engine"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"exec-{NOW:%Y-%m-%d}.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")


def test_percentiles_per_hook_and_category(brain_home):
    events = [_ev("hook guard shell", i / 10, "shell") for i in range(1, 101)]   # 0.1 .. 10.0 s
    events += [_ev("hook guard shell [bash]", 0.01), _ev("hook guard shell [cannot run]", 31.0),
               _ev("hook guard edit", 0.5), _ev("hook guard ", 0.4), _ev("brain status", 99.0)]
    _ledger(brain_home, events)
    out = io.StringIO()
    assert hooktiming.main(since="7d", as_json=True, out=out, now=NOW) == 0
    rep = json.loads(out.getvalue())
    rows = {(r["hook"], r["category"]): r for r in rep["categories"]}
    shell = rows[("hook guard shell", "shell")]
    assert (shell["runs"], shell["p50_s"], shell["p95_s"], shell["p99_s"], shell["max_s"], shell["slow"]) == \
        (100, 5.0, 9.5, 9.9, 10.0, 1)
    assert shell["mean_s"] == 5.05
    assert ("hook guard shell", "prefilter") in rows and ("hook guard shell", "cannot-run") in rows
    assert ("hook guard edit", hooktiming.UNTAGGED) in rows and ("hook guard", hooktiming.UNTAGGED) in rows
    assert not any(r["hook"] == "brain status" for r in rep["categories"])   # the hooks only


def test_a_slow_run_says_why(brain_home):
    _ledger(brain_home, [_ev("hook guard shell", 12.0, "shell:push",
                             {"start": 1.0, "public:public": 6.0, "merges:stale": 3.0, "parse": 0.5}),
                         _ev("hook guard shell", 0.5, "shell")])
    out = io.StringIO()
    hooktiming.main(since="7d", as_json=True, out=out, now=NOW)
    (slow,) = json.loads(out.getvalue())["slow"]
    assert slow["category"] == "shell:push" and slow["duration_s"] == 12.0
    assert slow["steps"] == [["public:public", 6.0], ["merges:stale", 3.0], ["start", 1.0]]
    assert slow["unaccounted_s"] == 1.5
    text = io.StringIO()
    hooktiming.main(since="7d", out=text, now=NOW)
    assert "public:public 6.0 s" in text.getvalue() and "shell:push" in text.getvalue()


def test_the_proposal_is_bounded_and_fails_by_category(brain_home):
    events = [_ev("hook guard shell", 0.2, "shell") for _ in range(40)]           # p99 0.2 s: the floor, 5 s
    events += [_ev("hook guard shell", 9.0 if i == 39 else 1.0, "shell:push") for i in range(40)]   # p99 9 s: 18 s
    events += [_ev("hook guard shell", 20.0, "shell:commit") for _ in range(40)]  # p99 20 s: the ceiling, 24 s
    events += [_ev("hook guard edit", 0.1, "edit") for _ in range(3)]             # too few
    events += [_ev("hook guard shell [bash]", 0.01, None) for _ in range(40)]     # prefilter: no deadline
    _ledger(brain_home, events)
    out = io.StringIO()
    hooktiming.main(since="7d", as_json=True, with_proposal=True, out=out, now=NOW)
    prop = json.loads(out.getvalue())["proposal"]
    got = {d["category"]: d for d in prop["deadlines"]}
    assert got["shell"]["deadline_s"] == hooktiming.FLOOR_S and got["shell"]["fail"] == "open"
    assert got["shell:push"]["deadline_s"] == 18 and got["shell:push"]["fail"] == "closed"
    assert got["shell:push"]["cut"] == 0
    assert got["shell:commit"]["deadline_s"] == hooktiming.CEIL_S and got["shell:commit"]["fail"] == "closed"
    assert got["edit"]["deadline_s"] is None and "prefilter" not in got
    assert prop["config"] == {"guards": {"deadlines": {"shell": 5, "shell:push": 18, "shell:commit": 24},
                                         "deadline_fail": {"shell:push": "closed", "shell:commit": "closed"}}}


def test_the_kills_are_filed_from_the_transcripts(brain_home, tmp_path, monkeypatch):
    """A killed run writes no event: its transcript's hook_cancelled entry, and the tool call of its toolUseID."""
    projects = tmp_path / "projects"
    (projects / "p").mkdir(parents=True)
    when = (NOW - timedelta(minutes=5)).isoformat().replace("+00:00", "Z")

    def call(tid, name, inp):
        return {"type": "assistant", "timestamp": when, "message": {"content": [
            {"type": "tool_use", "id": tid, "name": name, "input": inp}]}}

    def kill(tid, script, arg, timed_out=True):
        return {"type": "attachment", "timestamp": when, "cwd": str(tmp_path), "attachment": {
            "type": "hook_cancelled", "toolUseID": tid, "command": f'bash "${{CLAUDE_PLUGIN_ROOT}}/hooks/{script}.sh"'
            f"{' ' + arg if arg else ''}", "durationMs": 30500, "timedOut": timed_out, "timeoutMs": 30000}}

    lines = [call("toolu_1", "Bash", {"command": "git push"}), kill("toolu_1", "guard", "shell"),
             call("toolu_2", "Edit", {"file_path": "a"}), kill("toolu_2", "guard", "edit"),
             kill("toolu_gone", "guard", "shell"), kill("toolu_3", "readhint", ""),
             kill("toolu_4", "guard", "shell", timed_out=False), kill("toolu_5", "other-plugin", "")]
    (projects / "p" / "s.jsonl").write_text("".join(json.dumps(x, separators=(",", ":")) + "\n" for x in lines),
                                            encoding="utf-8")   # compact, as Claude Code writes them
    monkeypatch.setattr(hooktiming.paths, "projects_dir", lambda: projects)
    got = hooktiming.kills(NOW - timedelta(days=1), NOW)
    assert got == {("hook guard shell", "shell:push"): 1, ("hook guard edit", "edit"): 1,
                   ("hook guard shell", hooktiming.UNTAGGED): 1, ("hook readhint", "-"): 1}
    _ledger(brain_home, [_ev("hook guard shell", 1.0, "shell:push")])
    out = io.StringIO()
    hooktiming.main(since="1d", as_json=True, with_kills=True, out=out, now=NOW)
    rows = {(r["hook"], r["category"]): r for r in json.loads(out.getvalue())["categories"]}
    assert rows[("hook guard shell", "shell:push")]["killed"] == 1 and rows[("hook guard edit", "edit")]["runs"] == 0
    assert ("hook readhint", "-") in rows
    out = io.StringIO()
    hooktiming.main(since="1d", task="guard shell", as_json=True, with_kills=True, out=out, now=NOW)
    assert {r["hook"] for r in json.loads(out.getvalue())["categories"]} == {"hook guard shell"}   # --task: the kills too


def test_an_old_event_still_reads(brain_home):
    """An event before 0.7.2 (no category, no steps) and an unknown field read: the format stays v1."""
    old = _ev("hook guard shell", 2.0)
    _ledger(brain_home, [{**old, "cpu_s": 0.4}, {**old, "steps": "not a map", "category": 7}])
    runs, skipped = perf.load(since=NOW - timedelta(days=1), until=NOW, engine=True)
    assert skipped == 0 and [r.category for r in runs] == ["", ""] and [r.steps for r in runs] == [(), ()]


@pytest.mark.parametrize("argv", [["perf", "--kills"], ["perf", "--propose"], ["perf", "--categories", "--usage"],
                                  ["perf", "--categories", "--from", "x"]])
def test_the_flags_go_together(brain_home, argv, capsys):
    from brain import cli
    assert cli.main(argv) == 2


def test_the_command_runs(brain_home, capsys):
    from brain import cli
    # the command reads the real clock: an event a minute before it, in that day's file (never NOW, a fixed date that
    # falls out of --since 1d a day later)
    now = datetime.now(timezone.utc)
    ev = _ev("hook guard shell", 1.0, "shell", minutes=-(now - NOW).total_seconds() / 60 + 1)
    d = brain_home / "ledger" / "engine"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"exec-{now:%Y-%m-%d}.jsonl").write_text(json.dumps(ev) + "\n", encoding="utf-8")
    assert cli.main(["perf", "--categories", "--propose", "--since", "1d"]) == 0
    out = capsys.readouterr().out
    assert "per category" in out and "proposed soft deadlines" in out
    assert perf_cmd.USAGE.count("--categories") == 1
