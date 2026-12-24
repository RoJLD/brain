"""An alert the throttle held back (wi-brain-alerts-reopened-throttled): sent once the throttle is over when no message
said it was open again, never sent twice when it did not close; and the last message about a key says what it is."""

from datetime import timedelta

import pytest
from brain import alerts, notify
from test_alerts_unread import START, _pass, _project, clock, machine, phone  # noqa: F401 (the fixtures)

KEY = "freshness:prices"
RESOLVED = "info resolved: 26 h old"


@pytest.fixture
def at(tmp_path, monkeypatch, clock, phone):  # noqa: F811 (the fixtures)
    """``at(minutes, level)``: the pass made then, the alert open at ``level`` ('' : closed); the messages it sent."""
    p = _project(tmp_path, monkeypatch)
    found: list = []
    monkeypatch.setattr(alerts, "event_alerts", lambda *a: list(found))

    def one(minutes, level):
        clock.now = START + timedelta(minutes=minutes)
        found[:] = [alerts.Alert("demo", KEY, level, "stack", "prices", "26 h old")] if level else []
        n = len(phone.posts)
        _pass(p)
        out = []
        for _, payload, _ in phone.posts[n:]:
            head, text = payload["title"].split("] ", 1)
            out.append(" ".join([head.split()[-1], *([text] if text != "26 h old" else [])]))
        return out
    one.state = lambda: alerts.state_load()["demo"]["open"].get(KEY)
    return one


def test_an_alert_reopened_within_the_throttle_is_sent_once_it_is_over(at):
    assert at(0, "warn") == ["warn"] and at(15, "") == [RESOLVED]
    assert at(30, "warn") == [] and at.state()["sent"] == "throttled"
    assert at(45, "warn") == []
    assert at(75, "warn") == ["warn"] and at.state()["sent"] == "delivered"
    for minutes in (90, 150, 600):   # sent: it is not sent again
        assert at(minutes, "warn") == []
    assert at(615, "") == [RESOLVED]


def test_one_that_closes_again_before_the_throttle_is_over_says_nothing_more(at):
    at(0, "warn"), at(15, ""), at(30, "warn")
    assert at(45, "") == [] and at(90, "") == []   # the last message said resolved, and it is


def test_a_resolved_message_goes_whatever_went_less_than_an_hour_before(at):
    """The last word was « open » for an alert that had closed: its resolved came within the throttle of the one
    before, or, at level info, of its own opening."""
    at(0, "warn"), at(55, ""), at(57, "warn")
    assert at(61, "warn") == ["warn"]
    assert at(70, "") == [RESOLVED]
    assert at(200, "info") == ["info"] and at(215, "") == [RESOLVED]
    assert at(220, "info") == [] and at(276, "info") == ["info"]   # held back by that resolved message too


def test_a_level_that_falls_and_rises_again_within_the_throttle_is_not_told_twice(at):
    assert at(0, "warn") == ["warn"] and at(15, "error") == ["error"]
    assert at(30, "warn") == [] and at(45, "error") == []
    assert at.state()["sent"] == "delivered"
    for minutes in (75, 90, 300):   # it never closed, and the last message said error
        assert at(minutes, "error") == []
    assert at(315, "") == [RESOLVED]


def test_a_rise_told_before_the_alert_closed_is_told_again(at):
    """error, closed, open at warn, then error within the throttle: the last message says warn."""
    assert at(0, "error") == ["error"] and at(5, "") == [RESOLVED] and at(10, "warn") == ["warn"]
    assert at(20, "error") == [] and at(40, "error") == []
    assert at(75, "error") == ["error"]
    assert at(90, "error") == [] and at.state()["level"] == "error"


def test_a_rise_held_back_that_falls_or_closes_first_is_not_sent(at):
    at(0, "error"), at(5, ""), at(10, "warn"), at(20, "error")
    assert at(30, "warn") == [] and at(75, "warn") == [] and at(80, "") == [RESOLVED]
    assert at(100, "error") == ["error"] and at(105, "") == [RESOLVED] and at(145, "warn") == ["warn"]
    assert at(150, "error") == [] and at(155, "") == [RESOLVED]   # its warn had left


def test_a_state_another_tool_left_without_a_level_stops_no_pass(at):
    at(0, "error"), at(5, ""), at(10, "warn")
    st = alerts.state_load()
    del st["demo"]["open"][KEY]["level"]
    alerts._state_save(st)
    assert at(20, "error") == [] and at(75, "error") == ["error"]


def test_a_level_that_falls_while_nothing_was_told_is_sent_at_the_one_it_has(at):
    at(0, "error"), at(5, "")
    assert at(10, "error") == [] and at(20, "warn") == ["warn"]
    assert at(75, "warn") == [] and at(80, "error") == ["error"]


def test_without_a_route_for_the_resolved_message_the_reopened_alert_is_sent_too(at, monkeypatch):
    real = notify.config

    def no_info(p, registry=None):
        cfg = real(p, registry)
        cfg.levels.pop("info")
        return cfg
    monkeypatch.setattr(notify, "config", no_info)
    assert at(0, "warn") == ["warn"] and at(15, "") == [] and at(30, "warn") == []
    assert at(75, "warn") == ["warn"] and at(300, "warn") == []


def test_a_message_that_failed_while_the_alert_was_held_back_is_tried_again(at, phone):  # noqa: F811
    at(0, "warn"), at(15, ""), at(30, "warn")
    phone.fail = {"ntfy"}
    assert at(75, "warn") == [] and at.state()["sent"] == "failed"
    phone.fail = set()
    assert at(90, "warn") == ["warn"] and at(105, "warn") == []
