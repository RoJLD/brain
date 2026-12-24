"""A declared event path that is missing rings nothing that only it could close (wi-brain-alerts-missing-path-rings): an
alert the passes closed on a line of that path, a task proven only there. What is new since still rings, and a path
that is missing for good silences no task that stopped."""

import json
from datetime import timedelta

import pytest
from brain import alertdoubt, alerts, projects, timing
from test_alerts_unread import (FRESH, START, _event, _history, _keys, _open, _pass, _project, _write, clock,  # noqa: F401
                                machine, phone)

KEY = "freshness:prices"


def _run(at, exit_=0, task="copy"):
    return timing.make_event(task, at, at, 1, exit_, project="demo", version="x")


def _mins(n):
    return START + timedelta(minutes=n)


@pytest.fixture
def own(tmp_path):
    return tmp_path / "own" / "watch.jsonl"


@pytest.fixture
def step(clock, phone):  # noqa: F811 (the fixtures)
    """``step(p, minutes)``: the pass made then: (the keys open, how many messages left, the document)."""
    def one(p, minutes):
        clock.now = _mins(minutes)
        n = len(phone.posts)
        doc, _ = _pass(p)
        return _keys(doc), len(phone.posts) - n, doc
    return one


def _closed_there(tmp_path, monkeypatch, own, step, *opened):
    """An alert raised in the ledger (at ``opened``, minutes), closed on a line of the project's own file, which is
    then gone: the project, the passes at 1 and 60 made."""
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']")
    _write(own, _event("2026-11-03T07:00:00Z", key="other:one", state="resolved"))
    alerts.emit("demo", KEY, "warn", "26 h old", at=_mins(0))
    assert step(p, 1)[:2] == ({KEY}, 1)
    for minutes in opened:   # its writer says it at each check
        alerts.emit("demo", KEY, "warn", "26 h old", at=_mins(minutes))
    _write(own, _event(timing.iso(_mins(45)), state="resolved"))
    assert step(p, 60)[:2] == (set(), 1)
    own.unlink()
    return p


def test_an_alert_closed_on_a_line_of_the_missing_file_is_not_rung_again(tmp_path, monkeypatch, own, step):
    p = _closed_there(tmp_path, monkeypatch, own, step)
    for minutes in (130, 145, 600):
        keys, sent, doc = step(p, minutes)
        assert (keys, sent) == (set(), 0) and "watch.jsonl not found" in doc["unread"]["events"]
        assert f"{KEY}: open in what was read, closed by an earlier pass" in doc["unread"]["events"]   # never in silence


def test_one_its_writer_said_again_after_the_pass_that_sent_it_rings(tmp_path, monkeypatch, own, step):
    """No record says that the pass which closed it had read that line: rung once more, rather than lost."""
    p = _closed_there(tmp_path, monkeypatch, own, step, 15, 30)
    assert step(p, 130)[:2] == ({KEY}, 1) and step(p, 145)[:2] == ({KEY}, 0)


def test_an_opening_the_closing_pass_could_not_read_rings_once_it_is_read(tmp_path, monkeypatch, own, step):
    """Its share was away: resolved by hand meanwhile, raised again there since, another path missing for good."""
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}', 'never/here']")
    _write(own, _event(timing.iso(_mins(0))))
    assert step(p, 1)[:2] == ({KEY}, 1)
    own.rename(tmp_path / "away")
    alerts.emit("demo", KEY, "info", state="resolved", at=_mins(20))
    assert step(p, 45)[0] == set()
    _write(own, _event(timing.iso(_mins(0))), _event(timing.iso(_mins(30))))
    assert step(p, 130)[:2] == ({KEY}, 1)


def test_a_run_that_was_going_when_the_alert_closed_rings_when_it_fails(tmp_path, monkeypatch, step):
    """The steps of a chain under one pattern: it started before the pass that closed the first one's failure."""
    p = _project(tmp_path, monkeypatch, "events: ['never/here']\ntasks:\n  cycle: {every: 1d, ledger: 'cycle L*'}")

    def ran(name, start, end, code):
        timing.write_event(timing.make_event(name, _mins(start), _mins(end), 60, code, project="demo", version="x"))
    ran("cycle L1", 0, 1, 3)
    assert step(p, 2)[:2] == ({"task:cycle:result"}, 1)
    ran("cycle L2", 1, 5, 0)
    assert step(p, 17)[0] == set()
    ran("cycle L3", 2, 125, 3)
    assert step(p, 137)[:2] == ({"task:cycle:result"}, 1)


def test_an_event_that_bears_a_task_alert_s_key_rings(tmp_path, monkeypatch, step):
    p = _project(tmp_path, monkeypatch, "events: ['never/here']\ntasks:\n  copy: {every: 1d, ledger: copy}")
    alerts.emit("demo", "task:copy:silent", "warn", "said by its own monitor", at=_mins(0), task="copy")
    assert "task:copy:silent" in step(p, 1)[0]


def test_a_line_that_holds_a_line_separator_is_read_whole(tmp_path, monkeypatch, own, step):
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']")
    own.parent.mkdir()
    own.write_text(json.dumps(_event(timing.iso(_mins(0)), message="late\u2028again"), ensure_ascii=False) + "\n",
                   encoding="utf-8")
    assert step(p, 1)[:2] == ({KEY}, 1)


def test_one_raised_again_since_rings_though_its_first_opening_was_closed(tmp_path, monkeypatch, own, step):
    """The fold starts it at its first line, the one closed: read alone, it would be silent for as long as the path is
    missing."""
    p = _closed_there(tmp_path, monkeypatch, own, step)
    assert step(p, 130)[0] == set()
    alerts.emit("demo", KEY, "warn", "30 h old", at=_mins(140))
    assert step(p, 145)[:2] == ({KEY}, 1)
    assert step(p, 160)[:2] == ({KEY}, 0)


def test_one_raised_shortly_before_the_pass_that_closed_it_rings(tmp_path, monkeypatch, own, step):
    p = _closed_there(tmp_path, monkeypatch, own, step)
    alerts.emit("demo", KEY, "warn", "26 h old", at=_mins(59))   # written while that pass was reading, say
    assert step(p, 130)[:2] == ({KEY}, 1)


def test_an_alert_closed_a_few_minutes_after_it_opened_is_not_rung_again(tmp_path, monkeypatch, own, step):
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']")
    alerts.emit("demo", KEY, "warn", "26 h old", at=_mins(0))
    _write(own)
    assert step(p, 1)[0] == {KEY}
    _write(own, _event(timing.iso(_mins(4)), state="resolved"))
    assert step(p, 6)[0] == set()
    own.unlink()
    assert step(p, 130)[:2] == (set(), 0)


def test_another_project_s_history_closes_nothing(tmp_path, monkeypatch, own, step):
    _closed_there(tmp_path, monkeypatch, own, step)
    p = _project(tmp_path, monkeypatch, "events: ['never/here']", name="lab")
    alerts.emit("lab", KEY, "warn", "26 h old", at=_mins(0))
    assert step(p, 130)[:2] == ({KEY}, 1)


def test_an_alert_no_pass_saw_closed_rings(tmp_path, monkeypatch, own, step):
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']")
    alerts.emit("demo", KEY, "warn", "26 h old", at=_mins(0))
    assert step(p, 1)[:2] == ({KEY}, 1)


def test_an_alert_that_expired_was_not_resolved_and_rings(tmp_path, monkeypatch, own, step):
    """Its file was taken out of the settings, then put back beside another that is missing."""
    _write(own, _event(timing.iso(_mins(-60))))
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']")
    assert step(p, 0)[:2] == ({KEY}, 1)
    assert step(_project(tmp_path, monkeypatch, "events: []"), 90)[0] == set()
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}', 'never/here']")
    assert step(p, 180)[:2] == ({KEY}, 1)


def test_an_error_closed_by_a_good_run_of_the_missing_file_is_not_rung_again(tmp_path, monkeypatch, own, step):
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']")
    _write(own)
    timing.write_event({"v": 1, "kind": "error", "at": timing.iso(_mins(0)), "host": "pc", "project": "demo",
                        "task": "copy", "code": 7, "severity": "error"})
    assert step(p, 1)[:2] == ({"error:copy:7"}, 1)
    _write(own, _run(_mins(30)))
    assert step(p, 60)[0] == set()
    own.unlink()
    assert step(p, 130)[:2] == (set(), 0)


def test_a_failed_run_followed_by_a_good_one_of_the_missing_file_is_not_rung_again(tmp_path, monkeypatch, own, step):
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']\ntasks:\n  copy: {{ledger: copy, every: 1d}}")
    _write(own)
    timing.write_event(_run(_mins(0), 3))
    assert step(p, 1)[:2] == ({"task:copy:result"}, 1)
    _write(own, _run(_mins(30)))
    assert step(p, 60)[0] == set()
    own.unlink()
    assert step(p, 130)[:2] == (set(), 0)
    timing.write_event(_run(_mins(140), 3))   # another failure
    assert step(p, 145)[:2] == ({"task:copy:result"}, 1)


def test_a_task_proven_only_in_the_missing_file_does_not_ring_unproven(tmp_path, monkeypatch, own, step):
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']\ntasks:\n  copy: {{ledger: copy, every: 1d}}\n"
                                        "  bare: {every: 1d}")
    _write(own, _run(_mins(0)))
    assert step(p, 1)[0] == {"task:bare:unproven"}   # it names no proof: nothing that was not read holds one
    own.unlink()
    keys, sent, doc = step(p, 70)
    assert {k for k in keys if not k.startswith(GONE)} == {"task:bare:unproven"}
    assert "copy: no run of it" in doc["unread"]["ledger"] and "bare" not in doc["unread"]["ledger"]


GONE = "events:unreadable:"


def _day(step, p, day):
    keys, sent, doc = step(p, day * 24 * 60)
    return {k if not k.startswith(GONE) else GONE for k in keys}, sent, doc


def test_a_file_that_goes_for_good_with_its_task_rings_once_a_day_later(tmp_path, monkeypatch, own, step):
    """Left out and nothing more, the task was silent for good: main rang it unproven."""
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']\ntasks:\n  copy: {{ledger: copy, every: 1d}}")
    for day in range(3):
        _write(own, *(_run(START + timedelta(days=d)) for d in range(day + 1)))
        assert _day(step, p, day)[:2] == (set(), 0)
    own.unlink()
    keys, sent, doc = _day(step, p, 3)
    (a,) = doc["alerts"]
    assert (keys, sent, a["level"]) == ({GONE}, 1, "info")   # sent because info is routed here
    assert "copy" in a["message"] and "watch.jsonl not found" in a["message"] and a["key"].endswith("own/watch.jsonl")
    keys, sent, doc = _day(step, p, 4)
    assert (keys, sent, doc["alerts"][0]["level"]) == ({GONE}, 1, "warn")
    for day in (5, 30, 120):
        assert _day(step, p, day)[:2] == ({GONE}, 0)
    _write(own, _run(START + timedelta(days=120)))
    assert _day(step, p, 120.1)[:2] == (set(), 1)   # said resolved, not expired
    last = [ln for ln in _history(tmp_path) if ln["state"] == "resolved"][-1]
    assert not last["message"].startswith(alerts.EXPIRED)


def test_a_file_away_for_a_while_never_rings_at_warn(tmp_path, monkeypatch, own, step):
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']\ntasks:\n  copy: {{ledger: copy, every: 1d}}")
    for night in range(4):
        for hour, there in ((0, True), (8, False), (9, False), (18, True)):
            _write(own, _run(START + timedelta(days=night))) if there else own.unlink(missing_ok=True)
            _, _, doc = step(p, (night * 24 + hour) * 60 + 1)
            assert [a["level"] for a in doc["alerts"]] == ([] if there else ["info"])


def test_a_second_path_that_goes_has_an_alert_of_its_own(tmp_path, monkeypatch, own, step):
    """The first is missing for good, known and left so."""
    p = _project(tmp_path, monkeypatch, f"events: ['never/here', '{own.as_posix()}']\ntasks:\n"
                                        "  copy: {ledger: copy, every: 30d}\n  other: {ledger: other, every: 30d}")
    _write(own, _run(_mins(0)))
    assert len(_day(step, p, 0)[2]["alerts"]) == 1   # other was never proven
    assert _day(step, p, 1.1)[1] == 1
    own.unlink()
    assert len(_day(step, p, 1.2)[2]["alerts"]) == 2
    _, sent, doc = _day(step, p, 2.3)
    assert sent == 1 and [a["level"] for a in doc["alerts"]] == ["warn", "warn"]


def test_the_level_of_the_ledger_is_the_one_of_this_alert_too(tmp_path, monkeypatch, step):
    p = _project(tmp_path, monkeypatch, "events: ['never/here']\nlevels: {ledger: error}\ntasks:\n"
                                        "  copy: {ledger: copy, every: 1d}")
    assert [a["level"] for d in (0, 1) for a in _day(step, p, d)[2]["alerts"]] == ["info", "error"]


def test_a_missing_path_that_leaves_no_task_out_has_no_alert(tmp_path, monkeypatch, step):
    """A path of another machine: `unread` says it, as before."""
    p = _project(tmp_path, monkeypatch, "events: ['never/here']\ntasks:\n  copy: {ledger: copy, every: 1d}")
    timing.write_event(_run(_mins(0)))
    assert _day(step, p, 0.5)[:2] == (set(), 0)


def test_the_alert_closes_once_no_task_is_left_out_though_the_path_is_missing(tmp_path, monkeypatch, step):
    p = _project(tmp_path, monkeypatch, "events: ['never/here']\ntasks:\n  copy: {ledger: copy, every: 1d}")
    assert _day(step, p, 0)[0] == {GONE}
    timing.write_event(_run(START + timedelta(hours=1)))
    assert _day(step, p, 0.1)[0] == set()


def test_a_task_the_scheduler_says_never_ran_rings_though_a_path_is_missing(tmp_path, monkeypatch, step):
    p = _project(tmp_path, monkeypatch, "events: ['never/here']\nscheduler: ['\\demo']\ntasks:\n"
                                        "  snap: {ledger: snap, every: 1d}")
    monkeypatch.setattr(alerts, "read_scheduler", lambda cfgs: {"rows": [{**FRESH, "last_run": None}]})
    assert step(p, 1)[:2] == ({"task:snap:unproven"}, 1)


def test_a_task_of_the_scheduler_proven_only_in_the_missing_file_does_not_ring_silent(tmp_path, monkeypatch, own, step):
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']\nscheduler: ['\\demo']\ntasks:\n"
                                        "  snap: {ledger: snap, every: 1d}")
    monkeypatch.setattr(alerts, "read_scheduler", lambda cfgs: {"rows": [FRESH]})
    _write(own, _run(_mins(0), task="snap"))
    assert step(p, 1)[0] == set()
    own.unlink()
    assert {k for k in step(p, 70)[0] if not k.startswith(GONE)} == set()
    timing.write_event(_run(START - timedelta(days=2), task="snap"))   # its proofs are in the ledger too: judged on them
    assert step(p, 85)[0] == {"task:snap:silent"}


def test_a_silent_task_stays_so_when_the_path_goes(tmp_path, monkeypatch, own, step):
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']\nscheduler: ['\\demo']\ntasks:\n"
                                        "  snap: {ledger: snap, every: 1d}")
    monkeypatch.setattr(alerts, "read_scheduler", lambda cfgs: {"rows": [FRESH]})
    _write(own)
    assert step(p, 1)[:2] == ({"task:snap:silent"}, 1)
    own.unlink()
    assert step(p, 70)[:2] == ({"task:snap:silent"}, 0)


def test_a_task_that_names_no_proof_rings_unproven_though_a_path_is_missing(tmp_path, monkeypatch, step):
    p = _project(tmp_path, monkeypatch, "events: ['never/here']\ntasks:\n  bare: {every: 1d}")
    assert step(p, 1)[:2] == ({"task:bare:unproven"}, 1)


def test_a_task_whose_last_run_read_is_too_old_rings_whatever_the_missing_file_held(tmp_path, monkeypatch, own, step):
    """Its later run was in the file: said again once, rather than a task that stopped silenced for good."""
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']\ntasks:\n  copy: {{ledger: copy, every: 1h}}")
    _write(own)
    timing.write_event(_run(_mins(-180)))
    assert step(p, 0)[0] == {"task:copy:missed"}
    _write(own, _run(_mins(10)))
    assert step(p, 15)[0] == set()
    own.unlink()
    assert step(p, 130)[:2] == ({"task:copy:missed"}, 1)


def test_an_unproven_task_stays_so_when_the_path_goes(tmp_path, monkeypatch, own, step):
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']\ntasks:\n  copy: {{ledger: copy, every: 1d}}")
    _write(own)
    assert step(p, 0)[:2] == ({"task:copy:unproven"}, 1)
    own.unlink()
    assert step(p, 70)[:2] == ({"task:copy:unproven"}, 0)


def test_a_task_that_stopped_rings_though_a_path_is_missing_for_good(tmp_path, monkeypatch, step):
    p = _project(tmp_path, monkeypatch, "events: ['never/here']\ntasks:\n  copy: {ledger: copy, every: 1h}")
    timing.write_event(_run(_mins(0)))
    assert step(p, 30)[:2] == (set(), 0)
    assert step(p, 180)[:2] == ({"task:copy:missed"}, 1)


@pytest.mark.parametrize("before, late", [(None, -30), (-119, -62)])
def test_a_run_read_late_disproves_a_task_s_alert_though_another_path_is_missing_for_good(tmp_path, monkeypatch, own, step,
                                                                                            before, late):
    """The run is older than the alert's ``since``, and shows it was wrong: unproven, or a pass missed."""
    entry = "events: [%s]\ntasks:\n  copy: {ledger: copy, every: 1h}"
    p = _project(tmp_path, monkeypatch, entry % f"'{own.as_posix()}'")
    runs = [_run(_mins(before))] if before else []
    _write(own, *runs)
    (key,), _, _ = step(p, 0)
    assert key == ("task:copy:missed" if before else "task:copy:unproven")
    _write(own, *runs, _run(_mins(late)))
    p = _project(tmp_path, monkeypatch, entry % f"'{own.as_posix()}', 'never/here'")
    assert step(p, 2)[0] == set() and _open(p) == set()


def test_the_history_is_read_whatever_it_holds(tmp_path):
    f = alerts.state_dir() / "alert-2026-10.jsonl"
    lines = [_event("2026-10-01T08:00:00Z"), _event("2026-10-01T09:00:00Z", state="resolved"), 3, "x",
             _event("2026-10-02T08:00:00Z", state="resolved", key="never:opened"),
             _event("not a day", state="resolved", key="other"),
             _event("2026-10-01T08:00:00Z", key="aged"),
             _event("2026-10-03T08:00:00Z", key="aged", state="resolved", message=alerts.EXPIRED + "x")]
    _write(f, *lines)
    with open(f, "a", encoding="utf-8") as fh:
        fh.write("{cut sho")
    _write(alerts.state_dir() / "alert-2026-11.jsonl", _event("2026-11-01T08:00:00Z"))   # open again, not closed yet
    assert alertdoubt.closed_until("demo") == {KEY: alerts._ts("2026-10-01T08:00:00Z")}
    assert alertdoubt.closed_until("lab") == {}


def test_a_view_says_the_same_as_the_pass(tmp_path, monkeypatch, own, step):
    p = _closed_there(tmp_path, monkeypatch, own, step)
    (doc,) = alerts.run([projects.load()["demo"]], quick=True)["projects"]
    assert doc["alerts"] == [] and p.name == "demo"
