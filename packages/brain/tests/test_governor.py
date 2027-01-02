"""The governor's usage-enforce hook (wi-brain-usage-enforce, brain.governor): ask at WARN, refuse at CRITICAL, the
stale reading, the memory, parallel sessions and brainstorms caps, the owner's override, on invented state: owner Ada,
her projects lab and notes, sessions of the desktop app written under a temporary LOCALAPPDATA."""

import io
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

import pytest

from brain import cli, filelock, governor, paths, projects, transcript

NOW = datetime(2026, 11, 4, 9, 0, tzinfo=timezone.utc)
RESETS = "2026-11-09T12:00:00Z"
START = "mcp__ccd_session__start_session"


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def ms(dt):
    return int(dt.timestamp() * 1000)


@pytest.fixture
def ada(tmp_path, monkeypatch, brain_home):
    """Ada's config.json (with the usage.guard she gives), her registry (lab, notes), an empty app folder, a machine
    at 50 % of committed memory; returns a helper to rewrite her config."""
    app = tmp_path / "local"
    (app / "Claude-Data" / "claude_t" / "claude-code-sessions" / "acct" / "org").mkdir(parents=True)
    monkeypatch.setenv("LOCALAPPDATA", str(app))
    monkeypatch.delenv("BRAIN_GUARD_ALLOW", raising=False)
    monkeypatch.setattr(governor, "memory_info", lambda: {"committed": 50.0, "available_gb": 24.0})
    lab, notes = tmp_path / "lab", tmp_path / "notes"
    lab.mkdir()
    notes.mkdir()
    reg = tmp_path / "projects.yaml"
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    cfg = tmp_path / "config.json"
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))

    def setup(guard=None, lab_usage=None):
        data = {"v": 1, "identity": {"owner": "Ada", "kind": "person"}}
        if guard is not None:
            data["usage"] = {"guard": guard}
        cfg.write_text(json.dumps(data), encoding="utf-8")
        entry = f"lab: {{root: {lab.as_posix()}" + (f", usage: {json.dumps(lab_usage)}" if lab_usage else "") + "}"
        reg.write_text(entry + f"\nnotes: {{root: {notes.as_posix()}}}\n", encoding="utf-8")
        st = os.stat(cfg)   # a rewrite within the same tick must still change the cache's key
        os.utime(cfg, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))

    setup()
    (brain_home / "ledger").mkdir(parents=True)
    setup.lab, setup.notes, setup.app = lab, notes, app / "Claude-Data" / "claude_t" / "claude-code-sessions"
    return setup


def reading(brain_home, pct, at=NOW - timedelta(minutes=5), window="week", resets=None):
    if resets is None:   # a reading at the real time needs a reset after it, whatever the day the suite runs
        resets = RESETS if iso(at) < RESETS else iso(at + timedelta(days=7))
    f = brain_home / "usage" / "quota.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(f, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"v": 1, "at": iso(at), "window": window, "pct": pct, "resets": resets}) + "\n")


def forecast(brain_home, pct, at=NOW - timedelta(minutes=2), pct_h=0.0, usd_per_pct=30.0):
    (brain_home / "usage" / "quota.json").write_text(json.dumps({
        "v": 1, "window": "week", "now": iso(at), "pct_now": pct, "resets": RESETS, "pace": {"pct_h": pct_h},
        "conversion": {"usd_per_pct": usd_per_pct}}), encoding="utf-8")


def app_session(ada, sid, title, active=NOW - timedelta(minutes=1), archived=False, cli="", created=None):
    f = ada.app / "acct" / "org" / f"local_{sid}.json"
    f.write_text(json.dumps({"sessionId": f"local_{sid}", "cliSessionId": cli or f"cli-{sid}", "title": title,
                             "isArchived": archived, "lastActivityAt": ms(active),
                             "createdAt": ms(created or active - timedelta(minutes=30))}), encoding="utf-8")
    os.utime(f, (active.timestamp(), active.timestamp()))   # the app writes the file at its last activity
    return f


def hook(tool, folder, now=NOW, **inp):
    p = {"session_id": "s-ada", "cwd": str(folder), "hook_event_name": "PreToolUse", "tool_name": tool,
         "tool_input": inp, "tool_use_id": "toolu_01"}
    out = governor.decide(p, now)
    return out and (out["hookSpecificOutput"]["permissionDecision"], out["hookSpecificOutput"][
        "permissionDecisionReason"])


def ledger(brain_home):
    return [json.loads(line) for f in (brain_home / "ledger").glob("guards-*.jsonl")
            for line in f.read_text(encoding="utf-8").splitlines()]


def test_the_tools_it_checks():
    assert [governor.kind(t) for t in (START, "mcp__other__start_session", "Agent", "Task", "Workflow", "Bash",
                                       "TaskCreate", "mcp__ccd_session__start_session_x")] == [
        "session", "session", "agent", "agent", "workflow", "", "", ""]


def test_nothing_noted_lets_everything_through(ada, brain_home):
    for tool in (START, "Agent", "Workflow"):
        assert hook(tool, ada.lab, title="x") is None


def test_critical_refuses_every_tool_with_the_reason_and_the_override(ada, brain_home):
    reading(brain_home, 96)
    for tool in (START, "Agent", "Workflow"):
        decision, reason = hook(tool, ada.lab, title="x", initiation="user_asked")
        assert decision == "deny" and "the week quota is at 96 % (CRITICAL from 95 %" in reason
        assert "Override (Ada only): brain usage allow --check critical --hours 2 in their own terminal" in reason
        assert "BRAIN_GUARD_ALLOW=usage:critical" in reason and reason.startswith("brain-core usage guard: ")
    assert {(r["guard"], r["check"], r["decision"]) for r in ledger(brain_home)} == {("usage", "critical", "denied")}


def test_warn_asks_the_owner(ada, brain_home):
    reading(brain_home, 85)
    decision, reason = hook("Agent", ada.lab)
    assert decision == "ask" and "WARN from 80 %" in reason and "start it anyway?" in reason
    assert ledger(brain_home)[-1]["decision"] == "asked"
    ada({"warn": 90, "critical": 99})
    assert hook("Agent", ada.lab) is None


def test_the_five_hour_window_counts_too(ada, brain_home):
    reading(brain_home, 40)
    reading(brain_home, 97, window="5h", resets=iso(NOW + timedelta(hours=2)))
    decision, reason = hook("Workflow", ada.lab)
    assert decision == "deny" and "the 5h quota is at 97 %" in reason
    reading(brain_home, 99, at=NOW - timedelta(hours=6), window="5h", resets=iso(NOW - timedelta(hours=1)))
    rows = (brain_home / "usage" / "quota.jsonl").read_text(encoding="utf-8").splitlines()
    (brain_home / "usage" / "quota.jsonl").write_text("\n".join([rows[0], rows[2]]) + "\n", encoding="utf-8")
    assert hook("Workflow", ada.lab) is None   # a window that reset is not in force


def test_the_forecast_and_the_pace_move_the_reading(ada, brain_home):
    reading(brain_home, 70, at=NOW - timedelta(minutes=40))
    forecast(brain_home, 78, at=NOW - timedelta(minutes=30), pct_h=6.0)   # +3 % in the 30 min since
    s = governor.state({"tool_name": "Agent", "cwd": str(ada.lab)}, NOW)
    assert s["quota"]["windows"]["week"]["pct"] == 81.0 and s["quota"]["windows"]["week"]["how"].startswith("forecast")
    assert hook("Agent", ada.lab)[0] == "ask"


def test_a_stale_reading_refuses_a_start_until_both_windows_are_read(ada, brain_home):
    reading(brain_home, 40, at=NOW - timedelta(hours=2))
    decision, reason = hook(START, ada.lab, title="x")
    assert decision == "deny" and "the newest reading is 120 min old" in reason
    assert "call get_usage" in reason and "--window 5h" in reason
    assert hook("Workflow", ada.lab)[1].startswith("brain-core usage guard: a workflow refused until")
    assert hook("Agent", ada.lab) is None   # a subagent reads the cached state only
    ada({"fresh_minutes": 0})
    assert hook(START, ada.lab, title="x") is None
    ada()
    assert hook(START, ada.lab, now=NOW + timedelta(days=8), title="x") is None   # no reading in 7 days: not checked


def mem(monkeypatch, committed, available_gb):
    monkeypatch.setattr(governor, "memory_info", lambda: {"committed": committed, "available_gb": available_gb})


def test_the_machine_memory_reads_two_measures(ada, brain_home, monkeypatch):
    """wi-brain-memory-guard-two-measures: committed memory at 93-96 % with 24 GB of RAM free refused every start;
    the guard refuses only past 97 % committed or under the RAM floor the owner sets, and names both measures and the
    one."""
    mem(monkeypatch, 60.0, 1.0)    # no floor by default: low RAM alone refuses nothing (a patch never newly refuses)
    assert hook(START, ada.lab, title="x") is None
    ada({"memory_available_gb": 4})
    mem(monkeypatch, 96.0, 24.0)
    assert hook(START, ada.lab, title="x") is None and hook("Workflow", ada.lab) is None
    mem(monkeypatch, 97.0, 24.0)
    decision, reason = hook(START, ada.lab, title="x")
    assert decision == "deny" and "refused by the committed memory" in reason
    assert "97.0 % committed (refused from 97 %), 24.0 GB of RAM available (refused under 4 GB)" in reason
    assert hook("Workflow", ada.lab)[0] == "deny" and hook("Agent", ada.lab) is None
    mem(monkeypatch, 60.0, 3.5)
    decision, reason = hook("Workflow", ada.lab)
    assert decision == "deny" and "refused by the available RAM" in reason and "60.0 % committed" in reason
    mem(monkeypatch, 98.0, 1.0)
    assert "refused by both memory measures" in hook(START, ada.lab, title="x")[1]
    mem(monkeypatch, None, None)   # neither measure readable: no refusal on memory
    assert hook(START, ada.lab, title="x") is None
    mem(monkeypatch, None, 3.0)    # one measure unreadable never hides the other
    assert "refused by the available RAM" in hook(START, ada.lab, title="x")[1]
    mem(monkeypatch, 98.0, None)
    assert "refused by the committed memory" in hook(START, ada.lab, title="x")[1]
    mem(monkeypatch, 96.9, 4.0)    # the thresholds: from 97 % committed, under 4 GB
    assert hook(START, ada.lab, title="x") is None
    mem(monkeypatch, 96.9, 3.9)
    assert hook(START, ada.lab, title="x")[0] == "deny"
    mem(monkeypatch, 98.0, 3.0)
    ada({"memory": 99, "memory_available_gb": 2})
    assert hook(START, ada.lab, title="x") is None


def test_the_memory_measures_are_read_from_the_machine():
    m = governor.memory_info()
    assert set(m) == {"committed", "available_gb", "commit_free_gb"}
    if m["committed"] is not None:
        assert 0 <= m["committed"] <= 100 and m["available_gb"] is not None and m["available_gb"] >= 0
        assert m["commit_free_gb"] is not None and m["commit_free_gb"] >= 0


def test_meminfo_gives_the_percent_in_use_and_the_gb_available():
    text = "MemTotal:       16777216 kB\nMemFree:         1048576 kB\nMemAvailable:    4194304 kB\n"
    assert governor.meminfo(text) == {"committed": 75.0, "available_gb": 4.0, "commit_free_gb": 4.0}
    assert governor.meminfo(text + "SwapFree:        2097152 kB\n")["commit_free_gb"] == 6.0
    assert governor.meminfo("MemTotal:       16777216 kB\n") == {"committed": None, "available_gb": None,
                                                                 "commit_free_gb": None}


# GetPerformanceInfo on the machine of the incident (2026-11-03, wi-brain-governor-memory-headroom): a page file fixed
# at 2+9 GB, 69 GB promised of a 75 GB commit limit, 25 GB of RAM free; the numbers as performance_info returns them
INCIDENT = {"commit_total": 69 * 2 ** 30, "commit_limit": 75 * 2 ** 30, "physical_total": 64 * 2 ** 30,
            "physical_available": 25 * 2 ** 30, "kernel_nonpaged": 2 ** 30, "processes": 400}


def test_the_commit_left_in_gb():
    m = governor.performance_memory(INCIDENT)
    assert m == {"committed": 92.0, "available_gb": 25.0, "commit_free_gb": 6.0}
    assert governor.performance_memory(None) == {"committed": None, "available_gb": None, "commit_free_gb": None}
    # what an odd reading gives: nothing that refuses
    for odd in ({}, {"commit_total": 1, "commit_limit": 0, "physical_available": 1},
                {"commit_total": "x", "commit_limit": None, "physical_available": None}):
        assert governor.performance_memory(odd)["commit_free_gb"] is None
    assert governor.performance_memory(dict(INCIDENT, commit_total=80 * 2 ** 30))["commit_free_gb"] == 0.0


def mem3(monkeypatch, committed, available_gb, free_gb):
    monkeypatch.setattr(governor, "memory_info", lambda: {"committed": committed, "available_gb": available_gb,
                                                          "commit_free_gb": free_gb})


def test_the_memory_cap_in_gb_of_commit_left(ada, brain_home, monkeypatch):
    """With memory_free_gb set, the percent is not read: 92 % committed with 6.5 GB left passes, 5 GB left is refused
    whatever the percent; without it (the default) the percent decides as before."""
    mem3(monkeypatch, 98.0, 25.0, 6.5)
    assert hook(START, ada.lab, title="x")[0] == "deny"    # the default: 98 % >= 97 %
    ada({"memory_free_gb": 6})
    assert hook(START, ada.lab, title="x") is None   # 6.5 GB left: through, whatever the percent
    mem3(monkeypatch, 80.0, 25.0, 5.0)
    decision, reason = hook(START, ada.lab, title="x")
    assert decision == "deny" and "refused by the committed memory" in reason
    assert "5.00 GB of commit left (refused under 6 GB)" in reason
    assert hook("Workflow", ada.lab)[0] == "deny" and hook("Agent", ada.lab) is None   # as the percent
    mem3(monkeypatch, 80.0, 25.0, None)   # not readable: no refusal on it
    assert hook(START, ada.lab, title="x") is None
    ada({"memory_free_gb": 6, "memory_available_gb": 30})
    mem3(monkeypatch, 80.0, 25.0, 5.0)
    assert "refused by both memory measures" in hook(START, ada.lab, title="x")[1]


def test_the_guard_and_status_show_the_commit_left(ada, brain_home, monkeypatch, capsys):
    from brain import status
    mem3(monkeypatch, 92.0, 25.0, 6.0)
    ada({"memory_free_gb": 6})
    monkeypatch.chdir(ada.lab)
    assert cli.main(["usage", "guard"]) == 0
    out = capsys.readouterr().out
    assert "memory under 6 GB of commit left" in out
    assert "  memory    92.0 % committed, 6.00 GB of commit left (refused under 6 GB), 25.0 GB of RAM available" in out
    m = status.memory_of(ada.lab)
    assert m["commit_free_gb"] == 6.0 and m["refused"] == ""


def test_a_cache_of_other_defaults_is_not_read(ada, brain_home, monkeypatch):
    """The settings cache keys on the defaults: a cache an engine with the old memory cap (90) wrote is rebuilt."""
    s = governor.settings(str(ada.lab))
    assert s["limits"]["memory"] == 97.0 and s["limits"]["memory_available_gb"] == 0.0
    cache = brain_home / "cache" / "governor.json"
    kept = json.loads(cache.read_text(encoding="utf-8"))
    mine = json.dumps(governor.DEFAULTS, sort_keys=True)
    assert mine in kept["key"]
    kept["key"][kept["key"].index(mine)] = json.dumps(dict(governor.DEFAULTS, memory=90.0), sort_keys=True)
    kept["settings"]["limits"]["memory"] = 90.0
    cache.write_text(json.dumps(kept), encoding="utf-8")
    assert governor.settings(str(ada.lab))["limits"]["memory"] == 97.0


def test_brain_usage_guard_and_status_show_both_measures(ada, brain_home, monkeypatch, capsys):
    from brain import status
    mem(monkeypatch, 95.0, 3.0)
    monkeypatch.chdir(ada.lab)
    assert "3.0 GB of RAM available (no floor)" in status.memory_of(ada.lab)["line"]
    ada({"memory_available_gb": 4})
    assert cli.main(["usage", "guard"]) == 0
    out = capsys.readouterr().out
    assert "memory 97 % committed or under 4 GB of RAM" in out
    assert "  memory    95.0 % committed (refused from 97 %), 3.0 GB of RAM available (refused under 4 GB)" in out
    m = status.memory_of(ada.lab)
    assert m["refused"] == "available" and m["line"].endswith("a new session or workflow is refused (available)")
    lines = status.render({"status": 1, "projects": [], "memory": m})
    assert any(x.lstrip().startswith("memory") and "3.0 GB of RAM available" in x for x in lines)
    monkeypatch.setattr(governor, "settings", lambda cwd: 1 / 0)   # a config that does not load: the defaults
    assert status.memory_of(ada.lab)["line"].startswith("95.0 % committed (refused from 97 %)")


def test_the_parallel_sessions_cap(ada, brain_home):
    ada({"sessions": 3})
    app_session(ada, "a", "Lab: fit the model")
    app_session(ada, "b", "Notes: tidy")
    assert hook(START, ada.lab, title="x") is None
    app_session(ada, "c", "Lab: plots")
    app_session(ada, "d", "Old work", archived=True)
    app_session(ada, "e", "Idle", active=NOW - timedelta(hours=2))
    decision, reason = hook(START, ada.lab, title="x")
    assert decision == "deny" and "3 session(s) running in parallel, the cap is 3 (usage.guard.sessions 3)" in reason
    assert hook("Agent", ada.lab) is None   # a subagent is not a session


def session(brain_home, sid, entrypoint="sdk-cli", wrote=NOW - timedelta(minutes=1), ended=False, turns=0, pad=""):
    """A Claude Code session as this machine sees it: its start in the ledger, its transcript, last written at
    ``wrote``, the record its last turn left (``turns``: how many ended), and its end once it ``ended``."""
    f = paths.projects_dir() / "C--lab" / f"{sid}.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"type": "summary", "pad": pad}) + "\n" + json.dumps(
        {"type": "user", "entrypoint": entrypoint, "message": {"content": 'say "entrypoint":"sdk-cli"'}}) + "\n",
        encoding="utf-8")
    os.utime(f, (wrote.timestamp(), wrote.timestamp()))
    events = [{"at": iso(wrote - timedelta(minutes=5)), "event": "session_start", "session_id": sid,
               "transcript": f"C--lab/{sid}.jsonl"}]
    if ended:
        events.append({"at": iso(wrote), "event": "session_end", "session_id": sid})
    if ended or turns:
        r = brain_home / "sessions" / f"{sid}.json"
        r.parent.mkdir(exist_ok=True)
        r.write_text(json.dumps({"v": 1, "id": sid, "surface": entrypoint}), encoding="utf-8")
        os.utime(r, (wrote.timestamp(), wrote.timestamp()))
    with open(brain_home / "ledger" / "events-2026-11.jsonl", "a", encoding="utf-8") as fh:
        fh.writelines(json.dumps(e) + "\n" for e in events)


def test_the_headless_sessions_running_now_are_said_and_take_no_place_under_the_cap(ada, brain_home):
    """The app shows none of them, and the cap counts the app's sessions as it did: a start that passed still passes."""
    ada({"sessions": 3})
    app_session(ada, "a", "Lab: fit the model")
    session(brain_home, "cli-a", "claude-desktop")             # the app's own: counted once
    session(brain_home, "ide", "claude-vscode")                # an editor's: a person's, as before
    session(brain_home, "killed", wrote=NOW - timedelta(hours=2))   # it left no end, and has written nothing since
    for i in range(8):
        session(brain_home, f"short-{i}", ended=True)
    assert count() == (1, 0)
    session(brain_home, "p-1")
    session(brain_home, "p-2", "sdk-py", pad="x" * 70_000)      # a long text before its first message
    assert count() == (1, 2) and hook(START, ada.lab, title="x") is None
    ada({"sessions": 1})
    reason = hook(START, ada.lab, title="x")[1]
    assert "1 session(s) running in parallel, the cap is 1" in reason
    assert "2 headless one(s) run beside them, not counted in the cap" in reason
    shown = "\n".join(governor.render(governor.report(str(ada.lab), NOW)))
    assert "1 running, 0 brainstorm(s) open (from app); 2 headless beside, not counted in the cap" in shown


def count(now=NOW):
    """(the sessions under the cap, the headless ones beside them)."""
    s = governor.sessions_now(now, governor.DEFAULTS)
    return s["running"], s["headless"]


def test_the_lot_a_night_runs_is_one_headless_session(ada, brain_home):
    """The night's lock says it runs, and its digest which sessions are its own."""
    app_session(ada, "a", "Lab: fit the model")
    (brain_home / "night").mkdir()
    digest = brain_home / "night" / "digest-2026-11-03T010000Z.json"
    digest.write_text(json.dumps({"v": 1, "lots": [{"id": "wi-a", "state": "done", "sessions": ["n-1"]},
                                                   {"id": "wi-b", "state": "running", "sessions": ["n-2"]}]}),
                      encoding="utf-8")
    assert count() == (1, 0)   # that night is over: no lock
    with filelock.Lock("night", ttl=60):
        assert count() == (1, 1)
        for sid in ("n-1", "n-2"):
            session(brain_home, sid)
        assert count() == (1, 1)
        digest.write_text("{", encoding="utf-8")   # unreadable: never fewer
        assert count()[1] >= 1


def test_without_the_app_the_records_count_as_before(ada, brain_home, monkeypatch):
    monkeypatch.delenv("LOCALAPPDATA")
    session(brain_home, "ide", "claude-vscode", turns=1)   # its record: what this mode counts
    session(brain_home, "done", "claude-vscode", turns=1, ended=True)
    session(brain_home, "p-1")
    assert governor.sessions_now(NOW, governor.DEFAULTS)["source"] == "records"
    assert count() == (2, 1)
    session(brain_home, "p-2", turns=1)   # its first turn ended: its record is counted, as before, and not twice
    assert count() == (3, 1)
    with filelock.Lock("night", ttl=60):
        assert count() == (3, 2)
        (brain_home / "night").mkdir()
        lots = [{"id": "wi-a", "state": "running", "sessions": ["p-1", "p-2"]}]
        (brain_home / "night" / "digest-2026-11-03T010000Z.json").write_text(json.dumps({"v": 1, "lots": lots}),
                                                                             encoding="utf-8")
        assert count() == (2, 1)   # its lot's turns wrote a record: the night is beside, not in the count too


def test_the_cap_follows_the_weeks_room(ada, brain_home):
    ada({"warn": 99, "critical": 99.5})
    reading(brain_home, 90)
    forecast(brain_home, 90, usd_per_pct=30.0)   # 10 % left = $300; / (4 h x $14) = 5, minus the master: 4
    for sid in "abcd":
        app_session(ada, sid, f"Lab {sid}")
    decision, reason = hook(START, ada.lab, title="x")
    assert "the cap is 4 (what the week's room pays for: 10 % left, 4 h at $14 per session-hour" in reason
    ada({"warn": 99, "critical": 99.5, "wave_hours": 2})
    assert hook(START, ada.lab, title="x") is None   # $300 / $28 = 10, minus 1: 9, then the cap of 8


def test_a_measured_session_hour_above_the_configured_one_lowers_the_cap(ada, brain_home):
    """wi-brain-usage-workflow-agents: with usage.guard.session_hour_measured true, brain usage quota's session-hour
    (its workflow agents' cost included) counts when it is above usage.guard.session_hour_usd, never below it."""
    ada({"warn": 99, "critical": 99.5, "session_hour_measured": True})
    reading(brain_home, 90)
    forecast(brain_home, 90, usd_per_pct=30.0)
    status = json.loads((brain_home / "usage" / "quota.json").read_text(encoding="utf-8"))
    for sid in "ab":
        app_session(ada, sid, f"Lab {sid}")
    for usd, cap in ((37.5, 1), (5.0, 4)):   # $300 / (4 h x $37.5) = 2, minus the master: 1; $5 < $14: the config's
        status["session_hour"] = {"usd": usd, "hours": 30, "total_usd": usd * 30, "days": 7}
        (brain_home / "usage" / "quota.json").write_text(json.dumps(status), encoding="utf-8")
        s = governor.state({"tool_name": START, "tool_input": {"title": "x"}, "cwd": str(ada.lab)}, NOW)
        assert s["quota_cap"] == cap and s["session_hour_usd"] == max(usd, 14.0)
    status["session_hour"] = {"usd": 37.5}
    (brain_home / "usage" / "quota.json").write_text(json.dumps(status), encoding="utf-8")
    decision, reason = hook(START, ada.lab, title="x")
    assert decision == "deny" and "the cap is 1 (what the week's room pays for: 10 % left, 4 h at $37.5 per " \
                                  "session-hour measured" in reason
    out = "\n".join(governor.render(governor.report(str(ada.lab), NOW)))
    assert "the week's room pays for 1 at $37.5 per session-hour measured" in out
    assert "  session-h $14 configured; measured $37.5, applied" in out


def test_by_default_the_measured_session_hour_does_not_lower_the_cap(ada, brain_home):
    """The owner's decision (2026-11-10): a release never newly refuses what passed by default, so the measured
    session-hour is shown (brain usage guard) but the cap keeps usage.guard.session_hour_usd unless
    session_hour_measured is true."""
    assert governor.DEFAULTS["session_hour_measured"] is False
    ada({"warn": 99, "critical": 99.5})
    reading(brain_home, 90)
    forecast(brain_home, 90, usd_per_pct=30.0)
    status = json.loads((brain_home / "usage" / "quota.json").read_text(encoding="utf-8"))
    status["session_hour"] = {"usd": 37.5, "hours": 30, "total_usd": 1125.0, "days": 7}
    (brain_home / "usage" / "quota.json").write_text(json.dumps(status), encoding="utf-8")
    for sid in "ab":
        app_session(ada, sid, f"Lab {sid}")
    s = governor.state({"tool_name": START, "tool_input": {"title": "x"}, "cwd": str(ada.lab)}, NOW)
    assert s["quota_cap"] == 4 and s["session_hour_usd"] == 14.0 and s["session_hour_applied"] is False
    assert hook(START, ada.lab, title="x") is None   # 2 running, the cap of 4 at the configured $14
    out = "\n".join(governor.render(governor.report(str(ada.lab), NOW)))
    assert "the week's room pays for 4 at $14 per session-hour" in out and "per session-hour measured" not in out
    assert "  session-h $14 configured; measured $37.5, not applied (usage.guard.session_hour_measured false)" in out
    for sid in "cd":
        app_session(ada, sid, f"Lab {sid}")
    decision, reason = hook(START, ada.lab, title="x")
    assert decision == "deny" and "4 h at $14 per session-hour, the master's share kept" in reason


@pytest.mark.parametrize("mistyped", ["true", 1])
def test_a_mistyped_session_hour_measured_stays_false(ada, brain_home, mistyped):
    """usage.guard.session_hour_measured of the wrong type is reported and left at its default false: the measured
    session-hour is not applied."""
    lim, errors = governor.limits_of({"session_hour_measured": mistyped})
    assert lim["session_hour_measured"] is False
    assert errors == ["usage.guard.session_hour_measured: true or false"]
    ada({"warn": 99, "critical": 99.5, "session_hour_measured": mistyped})
    reading(brain_home, 90)
    forecast(brain_home, 90, usd_per_pct=30.0)
    status = json.loads((brain_home / "usage" / "quota.json").read_text(encoding="utf-8"))
    status["session_hour"] = {"usd": 37.5, "hours": 30, "total_usd": 1125.0, "days": 7}
    (brain_home / "usage" / "quota.json").write_text(json.dumps(status), encoding="utf-8")
    s = governor.state({"tool_name": START, "tool_input": {"title": "x"}, "cwd": str(ada.lab)}, NOW)
    assert "usage.guard.session_hour_measured: true or false" in s["errors"]
    assert s["caps"]["session_hour_measured"] is False
    assert s["quota_cap"] == 4 and s["session_hour_usd"] == 14.0 and s["session_hour_applied"] is False
    out = "\n".join(governor.render(governor.report(str(ada.lab), NOW)))
    assert "  session-h $14 configured; measured $37.5, not applied (usage.guard.session_hour_measured false)" in out


@pytest.mark.parametrize("usd", [14.0, 5.0])
def test_a_measured_session_hour_not_above_the_configured_one_is_not_applied(ada, brain_home, usd):
    """With session_hour_measured true, a measured session-hour at or below usage.guard.session_hour_usd leaves the
    cap at the configured value, and brain usage guard says why."""
    ada({"warn": 99, "critical": 99.5, "session_hour_measured": True})
    reading(brain_home, 90)
    forecast(brain_home, 90, usd_per_pct=30.0)
    status = json.loads((brain_home / "usage" / "quota.json").read_text(encoding="utf-8"))
    status["session_hour"] = {"usd": usd, "hours": 30, "total_usd": usd * 30, "days": 7}
    (brain_home / "usage" / "quota.json").write_text(json.dumps(status), encoding="utf-8")
    s = governor.state({"tool_name": START, "tool_input": {"title": "x"}, "cwd": str(ada.lab)}, NOW)
    assert s["quota_cap"] == 4 and s["session_hour_usd"] == 14.0 and s["session_hour_applied"] is False
    out = "\n".join(governor.render(governor.report(str(ada.lab), NOW)))
    assert "the week's room pays for 4 at $14 per session-hour" in out and "per session-hour measured" not in out
    assert f"  session-h $14 configured; measured ${usd:g}, not applied (not above the configured)" in out


@pytest.mark.parametrize("inp,expected", [
    ({"title": "Brainstorm: the cockpit, round 3"}, True),
    ({"title": "Ideas", "prompt": "**Task class:** brainstorm. **Context budget:** 400k."}, True),
    ({"title": "Ideas #brainstorm"}, True),
    ({"title": "Record the brainstorm's answers", "prompt": "**Task class:** standard"}, False),
    ({"title": "Fix the parser", "prompt": "Task class: strategic"}, False),
])
def test_how_a_brainstorm_is_known(inp, expected):
    assert governor.is_brainstorm(inp, governor.DEFAULTS) is expected


def test_the_brainstorms_cap_counts_the_whole_machine(ada, brain_home):
    app_session(ada, "a", "Brainstorm: lab methods")   # in lab
    app_session(ada, "b", "Ideas for notes", cli="cli-b")   # its brief's class, in the session record
    (brain_home / "sessions").mkdir()
    (brain_home / "sessions" / "cli-b.json").write_text(json.dumps({"task_class": "brainstorm"}), encoding="utf-8")
    app_session(ada, "c", "Brainstorm: archived", archived=True)
    app_session(ada, "d", "Brainstorm: last week", active=NOW - timedelta(days=2))
    decision, reason = hook(START, ada.notes, title="Brainstorm: notes, round 2")
    assert decision == "deny" and "2 brainstorm(s) open on this machine" in reason and "the cap is 2" in reason
    assert hook(START, ada.notes, title="Fix the notes index") is None   # not a brainstorm
    ada({"brainstorms": 3})   # the owner's own setting
    assert hook(START, ada.notes, title="Brainstorm: notes, round 2") is None


def test_a_project_lowers_the_cap_never_raises_it(ada, brain_home):
    app_session(ada, "a", "Brainstorm: notes")
    ada({"brainstorms": 3}, lab_usage={"brainstorms": 1})
    decision, reason = hook(START, ada.lab, title="Brainstorm: lab")
    assert decision == "deny" and "the cap is 1 for lab" in reason
    assert hook(START, ada.notes, title="Brainstorm: notes 2") is None   # notes keeps 3
    app_session(ada, "b", "Brainstorm: notes 2")
    ada({"brainstorms": 2}, lab_usage={"brainstorms": 5})
    assert "the cap is 2 for lab" in hook(START, ada.lab, title="Brainstorm: lab")[1]
    start_cwd = hook(START, ada.notes, title="Brainstorm: lab", cwd=str(ada.lab / "sub"))   # the start's own folder
    assert "for lab" in start_cwd[1]


def test_a_brainstorm_start_counts_before_its_session_shows(ada, brain_home):
    assert hook(START, ada.lab, title="Brainstorm: one", initiation="user_asked") is None
    assert hook(START, ada.lab, title="Brainstorm: two", initiation="user_asked",
                now=NOW + timedelta(minutes=1)) is None
    decision, reason = hook(START, ada.lab, title="Brainstorm: three", initiation="user_asked",
                            now=NOW + timedelta(minutes=2))
    assert decision == "deny" and "Brainstorm: one, Brainstorm: two" in reason
    app_session(ada, "a", "Brainstorm: one", created=NOW + timedelta(seconds=10))   # shown: counted once
    assert "2 brainstorm(s)" in hook(START, ada.lab, title="Brainstorm: three", now=NOW + timedelta(minutes=3))[1]
    s = governor.sessions_now(NOW + timedelta(minutes=12), governor.DEFAULTS)
    assert s["brainstorms"] == 1   # the start not shown is forgotten after 10 minutes; the shown one stays


def test_the_owners_override(ada, brain_home, monkeypatch):
    reading(brain_home, 97, at=datetime.now(timezone.utc) - timedelta(minutes=1))
    now = datetime.now(timezone.utc)
    assert hook("Agent", ada.lab, now=now)[0] == "deny"
    rec = governor.allow(2, "the pilot demo")   # the memory and session caps only: not the critical quota
    assert rec["checks"] == ["memory", "sessions", "brainstorms"] and hook("Agent", ada.lab, now=now)[0] == "deny"
    rec = governor.allow(2, "the pilot demo", checks=["critical"])
    assert rec["reason"] == "the pilot demo" and hook("Agent", ada.lab, now=now) is None   # warn with it
    assert ledger(brain_home)[-1]["decision"] == "overridden" and ledger(brain_home)[-1]["by"] == "allow"
    governor.allow(0)
    assert hook("Agent", ada.lab, now=now)[0] == "deny"
    monkeypatch.setenv("BRAIN_GUARD_ALLOW", "usage")
    assert hook("Agent", ada.lab, now=now) is None


def test_the_decision_takes_under_50_ms_with_a_cached_reading(ada, brain_home):
    reading(brain_home, 60)
    forecast(brain_home, 61)
    for sid in "abcdef":
        app_session(ada, sid, f"Session {sid}")
    for month in ("2026-10", "2026-11"):   # two full months of session events, one session in ten never ended
        with open(brain_home / "ledger" / f"events-{month}.jsonl", "w", encoding="utf-8") as fh:
            for i in range(700):
                ev = {"at": f"{month}-{1 + i // 200:02}T08:00:00Z", "session_id": f"{month}-{i:032}",
                      "transcript": f"C--lab/{month}-{i:032}.jsonl", "cwd": "C:/lab"}
                fh.write(json.dumps({**ev, "event": "session_start"}) + "\n")
                if i % 10:
                    fh.write(json.dumps({**ev, "event": "session_end"}) + "\n")
    payload = {"tool_name": START, "cwd": str(ada.lab), "tool_input": {"title": "Brainstorm: x"}}
    governor.decide(payload, NOW)   # builds the settings and the app sessions' caches
    best = min(_timed(lambda: governor.decide(payload, NOW)) for _ in range(5))
    assert best < 0.050, f"{best * 1000:.1f} ms"


def _timed(fn):
    t = time.perf_counter()
    fn()
    return time.perf_counter() - t


def test_config_errors_are_reported_and_leave_the_defaults(ada, brain_home, tmp_path):
    lim, errors = governor.limits_of({"warn": "high", "sessions": -1, "brainstorm_title": "(", "x": 1})
    assert lim["warn"] == 80 and lim["sessions"] == 8 and lim["brainstorm_title"] == governor.DEFAULTS[
        "brainstorm_title"]
    assert errors == ["usage.guard.warn: a number of 0 or more", "usage.guard.sessions: a number of 0 or more",
                      "usage.guard.x: unknown (known: " + ", ".join(governor.DEFAULTS) + ")",
                      "usage.guard.brainstorm_title: not a regular expression (missing ), unterminated subpattern "
                      "at position 0)"]
    ada(lab_usage={"brainstorms": "two", "cpus": 2})
    assert projects.check() == ["project lab: usage.brainstorms: a whole number of 0 or more",
                                "project lab: usage.cpus: unknown (known: sessions, brainstorms, warn, critical)"]
    assert "usage" in projects.KEYS


def test_an_error_lets_the_call_through(ada, brain_home, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("bad state")

    monkeypatch.setattr(governor, "state", boom)
    out = io.StringIO()
    assert governor.main(stdin=io.StringIO(json.dumps({"tool_name": "Agent"})), stdout=out) == 0
    assert out.getvalue() == "" and "governor: RuntimeError: bad state" in (
        brain_home / "ledger" / "errors.log").read_text(encoding="utf-8")


def test_the_hook_script_end_to_end(ada, brain_home):
    from test_capture import _bash
    from test_guards import PLUGIN
    sh = _bash()
    if not sh:
        pytest.skip("no bash")
    reading(brain_home, 99, at=datetime.now(timezone.utc) - timedelta(minutes=1))
    env = dict(os.environ, BRAIN_PYTHON=sys.executable)
    p = {"tool_name": "Workflow", "cwd": str(ada.lab), "tool_input": {}, "session_id": "s-ada"}
    out = subprocess.run([sh, str(PLUGIN / "hooks" / "governor.sh")], input=json.dumps(p), capture_output=True,
                         text=True, env=env, timeout=60)
    assert out.returncode == 0
    hso = json.loads(out.stdout)["hookSpecificOutput"]
    assert hso["permissionDecision"] == "deny" and "CRITICAL" in hso["permissionDecisionReason"]
    p["tool_name"] = "Bash"
    assert subprocess.run([sh, str(PLUGIN / "hooks" / "governor.sh")], input=json.dumps(p), capture_output=True,
                          text=True, env=env, timeout=60).stdout == ""


def test_brain_usage_guard_and_allow(ada, brain_home, capsys, monkeypatch):
    monkeypatch.chdir(ada.lab)
    reading(brain_home, 85, at=datetime.now(timezone.utc) - timedelta(minutes=1))
    assert cli.main(["usage", "guard"]) == 0
    out = capsys.readouterr().out
    assert "usage guard (on; project lab): warn 80 %" in out and "agent      ask (warn)" in out
    assert cli.main(["usage", "guard", "--json"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["workflow"]["decision"] == "ask" and rep["state"]["owner"] == "Ada"
    assert cli.main(["usage", "allow", "--hours", "1.5", "--reason", "demo"]) == 0
    assert "usage guard lifted for memory, sessions, brainstorms until" in capsys.readouterr().out
    assert json.loads(governor.allow_file().read_text(encoding="utf-8"))["reason"] == "demo"
    assert cli.main(["usage", "allow", "--hours", "0"]) == 0 and not governor.allow_file().exists()


def test_the_session_record_has_ultracode_and_the_task_class(tmp_path):
    f = tmp_path / "s.jsonl"
    rows = [{"type": "user", "timestamp": "2026-11-03T10:00:00Z", "sessionId": "ada00001-0000",
             "message": {"content": "**Task class:** brainstorm. **Context budget:** 400k. Ideas for the lab."}},
            {"type": "attachment", "timestamp": "2026-11-03T10:01:00Z", "sessionId": "ada00001-0000",
             "attachment": {"type": "ultra_effort_enter", "reminderType": "full"}}]
    f.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    st = transcript.SessionStats()
    st.feed_file(f)
    sr = st.record(f)
    assert sr["task_class"] == "brainstorm" and sr["ultracode"] is True and sr["context"]["budget"] == 400_000
    st = transcript.SessionStats.from_state(json.loads(json.dumps(st.to_state())))
    assert st.ultracode and st.task_class == "brainstorm"
    plain = transcript.SessionStats()
    plain.feed(rows[0] | {"message": {"content": "Fix it."}})
    assert plain.record()["ultracode"] is False and "task_class" not in plain.record()
    from brain import schema
    assert schema.check("sr", sr)[0] == []


def test_the_starts_and_readings_of_last_month_are_read_after_the_rotation(ada, brain_home):
    """wi-brain-logs-unclassified: starts.jsonl and quota.jsonl rotate monthly (brain.stateio); the governor reads
    the live file and the newest monthly one, so a start or a reading just before the month turned still counts."""
    turn = datetime(2026, 12, 1, 0, 2, tzinfo=timezone.utc)
    usage_dir = brain_home / "usage"
    usage_dir.mkdir(parents=True, exist_ok=True)
    (usage_dir / "starts-2026-11.jsonl").write_text(json.dumps(
        {"at": iso(turn - timedelta(minutes=5)), "brainstorm": True, "title": "Brainstorm: late"}) + "\n",
        encoding="utf-8")
    (usage_dir / "starts-2026-10.jsonl").write_text(json.dumps(        # an older month: not read
        {"at": iso(turn - timedelta(minutes=3)), "brainstorm": True, "title": "Brainstorm: old file"}) + "\n",
        encoding="utf-8")
    (usage_dir / "starts.jsonl").write_text(json.dumps(
        {"at": iso(turn - timedelta(minutes=1)), "brainstorm": True, "title": "Brainstorm: live"}) + "\n",
        encoding="utf-8")
    assert [s["title"] for s in governor._starts(turn)] == ["Brainstorm: late", "Brainstorm: live"]
    reading(brain_home, 42, at=turn - timedelta(minutes=10), resets="2026-12-07T12:00:00Z")
    os.replace(usage_dir / "quota.jsonl", usage_dir / "quota-2026-11.jsonl")
    q = governor.quota_now(turn, governor.DEFAULTS)
    assert q["newest"] == iso(turn - timedelta(minutes=10)) and q["windows"]["week"]["pct"] == 42


def test_a_brainstorm_start_rotates_its_log(ada, brain_home):
    f = brain_home / "usage" / "starts.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text('{"at": "2020-01-01T00:00:00Z"}\n', encoding="utf-8")
    old = datetime(2020, 1, 15, tzinfo=timezone.utc).timestamp()
    os.utime(f, (old, old))
    last_month = f.parent / "starts-2020-02.jsonl"
    last_month.write_text("{}\n", encoding="utf-8")
    assert hook(START, ada.lab, title="Brainstorm: one", initiation="user_asked") is None
    assert '"Brainstorm: one"' in f.read_text(encoding="utf-8") and "2020-01-01" not in f.read_text(encoding="utf-8")
    assert not (f.parent / "starts-2020-01.jsonl").exists() and not last_month.exists()   # rotated, then pruned


# --- the override by check, logged (wi-brain-governor-override-scope, RETRO-8) ----------------------------------------

def allows(brain_home):
    return [(r["decision"], r.get("why", ""), tuple(r.get("checks", ()))) for r in ledger(brain_home)
            if r["check"] == "allow"]


def test_an_allow_lifts_the_memory_and_session_caps_never_a_stale_reading(ada, brain_home, monkeypatch):
    monkeypatch.setattr(governor, "memory_info", lambda: {"committed": 99.0, "available_gb": 24.0})
    reading(brain_home, 40, at=NOW - timedelta(minutes=5))
    assert hook(START, ada.lab, title="x")[0] == "deny"
    governor.allow(2, now=NOW - timedelta(minutes=1))
    assert hook(START, ada.lab, title="x") is None
    reading(brain_home, 40, at=NOW - timedelta(minutes=90))   # a fresh machine reading 90 min old is stale
    (brain_home / "usage" / "quota.jsonl").write_text("", encoding="utf-8")
    reading(brain_home, 40, at=NOW - timedelta(minutes=90))
    decision, reason = hook(START, ada.lab, title="x")
    assert decision == "deny" and "the newest reading is 90 min old" in reason
    assert "No allow lifts a stale reading: reading the quota is one call" in reason
    with pytest.raises(ValueError, match="stale: not a check brain usage allow lifts"):
        governor.allow(2, checks=["stale"])


def test_a_lifted_check_lets_the_next_one_decide(ada, brain_home, monkeypatch):
    """Memory lifted, the parallel sessions cap still refuses: each check is its own."""
    monkeypatch.setattr(governor, "memory_info", lambda: {"committed": 99.0, "available_gb": 24.0})
    ada(guard={"sessions": 1})
    reading(brain_home, 40)
    app_session(ada, "a", "Session a")
    governor.allow(2, checks=["memory"], now=NOW - timedelta(minutes=1))
    decision, reason = hook(START, ada.lab, title="x")
    assert decision == "deny" and "session(s) running in parallel" in reason
    assert "brain usage allow --hours 2" in reason   # sessions is in the default set: no --check named
    rows = [(r["check"], r["decision"]) for r in ledger(brain_home) if r["check"] != "allow"]
    assert rows[-2:] == [("memory", "overridden"), ("sessions", "denied")]


def test_each_allow_and_its_end_are_written_to_the_guards_ledger(ada, brain_home):
    governor.allow(2, "demo", now=NOW - timedelta(hours=3))
    rec = governor.allow(1, checks=["warn", "warn", "critical"], now=NOW - timedelta(hours=2))   # adds to the first
    assert rec["checks"] == ["warn", "critical", "memory", "sessions", "brainstorms"]
    assert rec["until"] == iso(NOW - timedelta(hours=1))   # the later end kept
    assert governor.override_until(NOW) is None and not governor.allow_file().exists()   # its hour has passed
    assert governor.override_until(NOW) is None                                          # its end written once
    governor.allow(2, now=NOW)
    governor.allow(0, now=NOW)
    every = ("critical", "memory", "sessions", "brainstorms", "warn")
    assert allows(brain_home) == [
        ("allowed", "", ("memory", "sessions", "brainstorms")),
        ("allowed", "", ("warn", "critical", "memory", "sessions", "brainstorms")), ("ended", "expired", every),
        ("allowed", "", ("memory", "sessions", "brainstorms")), ("ended", "ended", ("memory", "sessions", "brainstorms"))]
    governor.allow(0)   # nothing in force: nothing written
    assert len(allows(brain_home)) == 5


def test_an_allow_past_its_time_is_ended_as_expired_by_the_next_allow(ada, brain_home):
    governor.allow(1, now=NOW - timedelta(hours=2))
    governor.allow(1, checks=["critical"], now=NOW)
    assert [a[:2] for a in allows(brain_home)] == [("allowed", ""), ("ended", "expired"), ("allowed", "")]
    assert governor.lifted_checks(governor.override_until(NOW)) == ("critical", "warn")   # nothing kept from it


def test_a_new_allow_written_while_a_hook_ends_the_old_one_stays(ada, brain_home, monkeypatch):
    """Review of the PR: the hook reads an expired allow, the owner writes a new one, then the hook ends: the new one
    is put back, never deleted, and the old one's end is not written twice."""
    governor.allow(1, now=NOW - timedelta(hours=2))
    read = governor._read_json

    def racing(f):
        data = read(f)
        if f == governor.allow_file() and not getattr(racing, "done", False):
            racing.done = True
            governor.allow(1, checks=["critical"], now=NOW)   # the owner, in their terminal, meanwhile
        return data
    monkeypatch.setattr(governor, "_read_json", racing)
    held = governor.override_until(NOW)
    assert governor.lifted_checks(held) == ("critical", "warn") and governor.allow_file().exists()
    assert [a[:2] for a in allows(brain_home)].count(("ended", "expired")) == 1


@pytest.mark.parametrize("content", ["{}", "[]", "{not json", json.dumps({"until": 12345, "checks": ["memory"]})])
def test_hours_0_removes_any_file_and_logs_only_an_override(ada, brain_home, content):
    f = governor.allow_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(content, encoding="utf-8")
    assert governor.override_until(NOW) is None
    governor.allow(0, now=NOW)
    assert not f.exists() and allows(brain_home) == []


def test_checks_of_another_type_lift_nothing_and_hours_0_takes_no_check(ada, brain_home):
    assert governor.lifted_checks({"until": iso(NOW), "checks": "memory"}) == ()
    assert governor.lifted_checks({"until": iso(NOW), "checks": ["stale", "memory"]}) == ("memory",)
    with pytest.raises(ValueError, match="give no --check"):
        governor.allow(0, checks=["memory"])


def test_brain_usage_guard_shows_what_the_hook_decides_under_an_override(ada, brain_home, capsys, monkeypatch):
    monkeypatch.chdir(ada.lab)
    reading(brain_home, 97, at=datetime.now(timezone.utc) - timedelta(minutes=1))
    governor.allow(1, checks=["critical"])
    rep = governor.report(str(ada.lab))
    assert rep["agent"]["decision"] == "allow"


def test_an_allow_written_before_the_scope_lifts_every_check_but_stale(ada, brain_home):
    """0.5.0 wrote no checks: such a file still in force lifts what it lifted then (critical included)."""
    f = governor.allow_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"v": 1, "at": iso(NOW), "until": iso(NOW + timedelta(hours=1)), "reason": ""}),
                 encoding="utf-8")
    assert governor.lifted_checks(governor.override_until(NOW)) == governor.LIFTABLE
    reading(brain_home, 97)
    assert hook("Agent", ada.lab) is None
    reading(brain_home, 97, at=NOW - timedelta(minutes=90))   # stale stays refused, as it did then
    (brain_home / "usage" / "quota.jsonl").write_text("", encoding="utf-8")
    reading(brain_home, 40, at=NOW - timedelta(minutes=90))
    assert hook(START, ada.lab, title="x")[0] == "deny"


def test_brain_guard_allow_aims_one_check(ada, brain_home, monkeypatch):
    reading(brain_home, 97)
    monkeypatch.setenv("BRAIN_GUARD_ALLOW", "usage:memory")
    assert hook("Agent", ada.lab)[0] == "deny"
    monkeypatch.setenv("BRAIN_GUARD_ALLOW", "owner,usage:critical")
    assert hook("Agent", ada.lab) is None
    assert ledger(brain_home)[-1]["by"] == "BRAIN_GUARD_ALLOW"


def test_brain_usage_allow_check(ada, brain_home, capsys):
    assert cli.main(["usage", "allow", "--check", "critical", "--check", "warn", "--hours", "1"]) == 0
    assert "usage guard lifted for critical, warn until" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        cli.main(["usage", "allow", "--check", "stale"])
    assert cli.main(["usage", "guard"]) == 0
    assert "override  critical, warn until" in capsys.readouterr().out


def test_the_commit_left_is_read_to_the_hundredth(ada, brain_home, monkeypatch):
    """The review (2026-11-17): 5.95 GB left is under a 6 GB cap (a tenth's rounding let it through)."""
    m = governor.performance_memory(dict(INCIDENT, commit_total=INCIDENT["commit_limit"] - int(5.95 * 2 ** 30)))
    assert m["commit_free_gb"] == 5.95
    assert governor.memory_refusal(80.0, 25.0, dict(governor.DEFAULTS, memory_free_gb=6), m["commit_free_gb"]) == \
        "committed"


def test_brain_lots_shows_the_commit_left(ada, brain_home, monkeypatch):
    from brain import lots
    mem3(monkeypatch, 92.0, 25.0, 5.0)
    ada({"memory_free_gb": 6})
    c = lots.caps_in_force(ada.lab, "")
    assert c["memory_refuses"] and "5.00 GB of commit left (refused under 6 GB)" in c["memory"]


def test_the_message_reads_as_the_check(ada, brain_home, monkeypatch):
    """The review's round 2: 5.96 GB left is refused and says 5.96, never 6.0, under a 6 GB cap."""
    assert "5.96 GB of commit left (refused under 6 GB)" in governor.memory_text(
        80.0, 25.0, dict(governor.DEFAULTS, memory_free_gb=6), 5.96)
