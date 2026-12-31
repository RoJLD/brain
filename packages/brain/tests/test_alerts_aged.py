"""What an alerts pass does with an alert whose event is too old to be read, and with a line its history cannot keep."""

import json
from datetime import timedelta

import pytest
from brain import alerts, timing
from test_alerts_unread import (START, _closed, _event, _history, _open, _pass, _project, _write, clock,  # noqa: F401
                                machine, phone)   # the fixtures: a clock, the machine's probes empty, a fake phone

# --- an alert that aged out (wi-brain-alerts-ledger-ages-out) ---

def test_an_alert_no_file_holds_any_more_expires_it_is_not_said_resolved(tmp_path, monkeypatch, clock, phone):
    p = _project(tmp_path, monkeypatch)
    alerts.emit("demo", "freshness:prices", "error", "the last copy is 26 h old", at=START)
    _pass(p)
    clock.set(2026, 12, 31, 23, 59)
    assert _pass(p)[1] == ["demo: 1 open, 0 new, risen or retried, 0 resolved"]
    clock.set(2027, 1, 1)
    doc, lines = _pass(p)
    assert lines == ["demo: expired freshness:prices: delivered",
                     "demo: 0 open, 0 new, risen or retried, 0 resolved, 1 expired"] and doc["alerts"] == []
    assert phone.posts[-1][1]["title"] == "[demo info] expired, never resolved: the last copy is 26 h old"
    last = _history(tmp_path)[-1]
    assert last["state"] == "resolved" and last["message"].startswith("expired, never resolved: ")   # the schema's word
    assert _pass(p)[1] == ["demo: 0 open, 0 new, risen or retried, 0 resolved"]


def test_an_alert_resolved_then_raised_again_expires_whatever_the_older_line_says(tmp_path, monkeypatch, clock, phone):
    own = _write(tmp_path / "own" / "watch.jsonl")
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']")
    alerts.emit("demo", "k:x", "info", state="resolved", at=START)
    alerts.emit("demo", "k:x", "warn", "again", at=clock.set(2026, 11, 20))
    _pass(p)
    clock.set(2027, 1, 1)
    assert _pass(p)[1][0] == "demo: expired k:x: delivered"


def test_an_alert_resolved_in_a_month_no_longer_read_is_resolved(tmp_path, monkeypatch, clock, phone):
    """The first pass after two months without one."""
    p = _project(tmp_path, monkeypatch)
    alerts.emit("demo", "k:x", "error", "x", at=START)
    _pass(p)
    alerts.emit("demo", "k:x", "info", state="resolved", at=START + timedelta(days=2))
    clock.set(2027, 1, 2)
    assert _pass(p)[1][0] == "demo: resolved k:x: delivered"


def test_an_error_event_closes_by_its_day_as_before(tmp_path, monkeypatch, clock, phone):
    p = _project(tmp_path, monkeypatch)
    timing.write_event({"v": 1, "kind": "error", "at": "2026-11-03T07:00:00Z", "host": "pc", "project": "demo",
                        "task": "copy", "code": 7, "severity": "error"})
    _pass(p)
    clock.set(2026, 11, 5)
    _closed(p, phone, "error:copy:7")


def test_an_own_file_s_alert_resolved_in_the_ledger_stays_closed_when_that_line_ages_out(tmp_path, monkeypatch, clock,
                                                                                        phone):
    own = _write(tmp_path / "own" / "watch.jsonl", _event("2026-11-03T07:00:00Z"))
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']")
    _pass(p)
    alerts.emit("demo", "freshness:prices", "info", state="resolved", at=clock.set(2026, 11, 30, 12))
    alerts.emit("demo", "ledger:only", "warn", "x", task="resolved", at=clock.now)
    _pass(p)
    n = len(phone.posts)
    for at in ((2027, 1, 1), (2027, 6, 1)):
        clock.set(*at)
        assert alerts.of_project(p) == []   # nor does an older open line of the ledger come back
        _pass(p)
    assert [x[1]["title"] for x in phone.posts[n:]] == ["[demo info] expired, never resolved: x"]
    _write(own, _event("2026-11-03T07:00:00Z"), _event("2027-06-02T07:00:00Z"))   # raised again: open again
    clock.set(2027, 6, 2, 8)
    assert [a.key for a in alerts.of_project(p)] == ["freshness:prices"]


# --- a line the history cannot keep (wi-brain-alerts-pass-bad-line) ---

@pytest.mark.parametrize("bad", [{"task": "   "}, {"task": "caf\ud800"}, {"key": "k:\ud800"}, {"message": "x \udfff y"},
                                 {"task": "\ud800", "code": "\ud800"}])
def test_one_bad_line_of_an_own_file_never_stops_the_pass(tmp_path, monkeypatch, phone, capsys, bad):
    own = _write(tmp_path / "own" / "watch.jsonl", _event("2026-11-03T07:00:00Z", **bad),
                 _event("2026-11-03T07:00:00Z", key="good:one"))
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']")
    doc, lines = _pass(p)
    assert len(phone.posts) == 2 and len(_open(p)) == 2 and len(_history(tmp_path)) == 2
    assert _pass(p)[1] == ["demo: 2 open, 0 new, risen or retried, 0 resolved"] and len(phone.posts) == 2
    json.dumps(doc, ensure_ascii=False).encode("utf-8")   # what `brain alerts --json` prints


@pytest.mark.parametrize("exc", [ValueError("invalid event"), OSError("disk full")])
def test_a_history_that_refuses_an_alert_says_it_and_the_pass_is_recorded(tmp_path, monkeypatch, phone, exc):
    p = _project(tmp_path, monkeypatch)
    alerts.emit("demo", "a:x", "warn", "x", at=START)
    alerts.emit("demo", "b:x", "warn", "x", at=START)
    real = timing.write_event

    def write(ev, ledger=None):
        if ev["key"] == "a:x":
            raise exc
        return real(ev, ledger)
    monkeypatch.setattr(timing, "write_event", write)
    _, lines = _pass(p)
    assert f"demo: a:x: not in the history: {exc}" in lines
    assert [e["key"] for e in _history(tmp_path)] == ["b:x"] and _open(p) == {"a:x", "b:x"}
    assert _pass(p)[1] == ["demo: 2 open, 0 new, risen or retried, 0 resolved"] and len(phone.posts) == 2


