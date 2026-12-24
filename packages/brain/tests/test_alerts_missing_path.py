"""A declared event path that is missing rings nothing that only it could close (wi-brain-alerts-missing-path-rings): an
alert the passes closed on a line of that path, a task proven only there. What is new since still rings, and a path
that is missing for good silences no task that stopped."""

from datetime import timedelta

import pytest
from brain import alerts, projects, timing
from test_alerts_unread import (FRESH, START, _event, _keys, _open, _pass, _project, _write, clock,  # noqa: F401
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


@pytest.mark.parametrize("opened", [(), (15, 30, 44)])
def test_an_alert_closed_on_a_line_of_the_missing_file_is_not_rung_again(tmp_path, monkeypatch, own, step, opened):
    p = _closed_there(tmp_path, monkeypatch, own, step, *opened)
    for minutes in (130, 145, 600):
        keys, sent, doc = step(p, minutes)
        assert (keys, sent) == (set(), 0) and "watch.jsonl not found" in doc["unread"]["events"]


def test_one_raised_again_since_rings_though_its_first_opening_was_closed(tmp_path, monkeypatch, own, step):
    """The fold starts it at its first line, the one closed: read alone, it would be silent for as long as the path is
    missing."""
    p = _closed_there(tmp_path, monkeypatch, own, step)
    assert step(p, 130)[0] == set()
    alerts.emit("demo", KEY, "warn", "30 h old", at=_mins(140))
    assert step(p, 145)[:2] == ({KEY}, 1)
    assert step(p, 160)[:2] == ({KEY}, 0)


def test_one_raised_while_the_pass_that_closed_it_was_reading_rings(tmp_path, monkeypatch, own, step):
    p = _closed_there(tmp_path, monkeypatch, own, step)
    alerts.emit("demo", KEY, "warn", "26 h old", at=_mins(59))   # its line came after that pass had read the ledger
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
    assert (keys, sent) == ({"task:bare:unproven"}, 0)
    assert "copy: no run of it" in doc["unread"]["ledger"] and "bare" not in doc["unread"]["ledger"]


def test_a_task_of_the_scheduler_proven_only_in_the_missing_file_does_not_ring_silent(tmp_path, monkeypatch, own, step):
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']\nscheduler: ['\\demo']\ntasks:\n"
                                        "  snap: {ledger: snap, every: 1d}")
    monkeypatch.setattr(alerts, "read_scheduler", lambda cfgs: {"rows": [FRESH]})
    _write(own, _run(_mins(0), task="snap"))
    assert step(p, 1)[0] == set()
    own.unlink()
    assert step(p, 70)[:2] == (set(), 0)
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


def test_a_view_says_the_same_as_the_pass(tmp_path, monkeypatch, own, step):
    p = _closed_there(tmp_path, monkeypatch, own, step)
    (doc,) = alerts.run([projects.load()["demo"]], quick=True)["projects"]
    assert doc["alerts"] == [] and p.name == "demo"
