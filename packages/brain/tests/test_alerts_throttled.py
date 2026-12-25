"""An alert the throttle held back (wi-brain-alerts-reopened-throttled): sent once the throttle is over when no message
said it was open again, never sent twice when it did not close; and the last message about a key says what it is."""

import urllib.error
from datetime import timedelta

import pytest
from brain import alerts, alertthrottle, net, notify, outbox, projects, quiet
from test_notify import ENV
from test_alerts_unread import START, _pass, _project, clock, machine, phone  # noqa: F401 (the fixtures)

KEY = "freshness:prices"
RESOLVED = "info resolved: 26 h old"


@pytest.fixture
def at(tmp_path, monkeypatch, clock, phone):  # noqa: F811 (the fixtures)
    """``at(minutes, level)``: the pass made then, the alert open at ``level`` ('' : closed); the messages it sent."""
    p = _project(tmp_path, monkeypatch)
    monkeypatch.setattr(net, "_sleep", lambda s: None)
    monkeypatch.setenv(net.SWITCH, "off")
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


def test_the_last_level_told_is_the_pass_s_own(at):
    """Another program may send under the same key: it said nothing of the alert's level."""
    at(0, "warn")
    now = START + timedelta(minutes=1)
    assert alertthrottle.last_level("demo", KEY, now) == "warn"
    cfg = notify.config(projects.load()["demo"])
    assert notify.send(cfg, notify.Message("demo", "error", "x", source="monitor", key=KEY), now=now, env=ENV).code == 0
    assert alertthrottle.last_level("demo", KEY, now) == "warn" and alertthrottle.last_level("demo", "k", now) == ""


def test_a_level_that_falls_while_nothing_was_told_is_sent_at_the_one_it_has(at):
    at(0, "error"), at(5, "")
    assert at(10, "error") == [] and at(20, "warn") == ["warn"]
    assert at(75, "warn") == [] and at(80, "error") == ["error"]


@pytest.fixture
def no_info(monkeypatch):
    """No route at level info: a resolved message goes nowhere."""
    real = notify.config

    def config(p, registry=None):
        cfg = real(p, registry)
        cfg.levels.pop("info", None)
        return cfg
    monkeypatch.setattr(notify, "config", config)


def test_without_a_route_for_the_resolved_message_the_reopened_alert_is_sent_too(at, no_info):
    assert at(0, "warn") == ["warn"] and at(15, "") == [] and at(30, "warn") == []
    assert at(75, "warn") == ["warn"] and at(300, "warn") == []


def test_an_alert_held_by_a_quiet_that_closes_is_said_closed_too(at, monkeypatch, phone):  # noqa: F811
    """The sum-up said it was open, of one that had closed during the quiet."""
    at(0, "warn"), at(15, ""), at(30, "warn")
    quiet.start(timedelta(minutes=100), START + timedelta(minutes=40))
    assert at(45, "warn") == [] and at.state()["sent"] == "held"
    assert at(60, "") == []
    (title,) = at(150, "")
    text = phone.posts[-1][1]["message"]
    assert "2 held" in title and text.index("warn: 26 h old") < text.index("info: resolved: 26 h old")


@pytest.mark.parametrize("before", [False, True])
def test_a_sum_up_says_nothing_older_than_what_left_during_the_quiet(at, phone, before):  # noqa: F811
    """Held at warn (or delivered before the quiet), closed, then critical, which passes: its last word was resolved."""
    if before:
        assert at(0, "warn") == ["warn"]
    quiet.start(timedelta(minutes=60), START + timedelta(minutes=2))
    assert at(5, "warn") == [] and at(20, "") == [] and at(35, "critical") == ["critical"]
    for minutes in (65, 80, 600):
        assert at(minutes, "critical") == []   # nothing newer to say, and no sum-up
    assert quiet.held() == [] and at(615, "") == [RESOLVED]


def test_a_sum_up_keeps_what_was_held_after_the_message_that_left(at, phone):  # noqa: F811
    quiet.start(timedelta(minutes=60), START)
    assert at(5, "warn") == [] and at(20, "critical") == ["critical"] and at(35, "") == []
    (title,) = at(65, "")
    text = phone.posts[-1][1]["message"]
    assert "1 held" in title and "info: resolved: 26 h old" in text and "warn: " not in text


def test_a_resolved_message_in_the_outbox_does_not_follow_the_alert_held_again(at, phone):  # noqa: F811
    """The channel was down when it closed; it is open again in a quiet: the sum-up ended on resolved."""
    assert at(0, "warn") == ["warn"]
    phone.fail = {"ntfy"}
    monkey = notify._post_json

    def refused(*a):
        raise urllib.error.URLError(ConnectionRefusedError("refused"))
    notify._post_json = refused
    try:
        assert at(15, "") == [] and outbox.pending()
    finally:
        notify._post_json = monkey
    phone.fail = set()
    quiet.start(timedelta(minutes=50), START + timedelta(minutes=20))
    assert at(30, "warn") == [] and outbox.pending() == {}
    (title,) = at(80, "warn")
    assert "1 held" in title and "resolved" not in phone.posts[-1][1]["message"]


def test_a_resolved_message_in_the_outbox_waits_while_the_reopened_alert_is_throttled(at, phone, monkeypatch):  # noqa: F811
    """Dropped there, nothing would ever say that the alert closed."""
    assert at(0, "warn") == ["warn"]

    def refused(*a):
        raise urllib.error.URLError(ConnectionRefusedError("refused"))
    with monkeypatch.context() as m:
        m.setattr(notify, "_post_json", refused)
        at(15, ""), at(16, "warn")
        assert outbox.pending() and at.state()["sent"] == "throttled"
        at(30, "")
    assert at(200, "") == [RESOLVED]


def test_a_message_a_few_minutes_ahead_still_holds_back(at):
    """Another process sent it since this pass took its time."""
    assert at(4, "warn") == ["warn"] and at(5, "") == [RESOLVED]
    assert at(0, "warn") == [] and at.state()["sent"] == "throttled"


def test_a_message_stamped_in_the_future_holds_nothing_back(at):
    """The clock was ten days ahead, then set right."""
    days = 10 * 24 * 60
    assert at(days, "warn") == ["warn"] and at(days + 5, "") == [RESOLVED]
    assert at(0, "warn") == ["warn"] and at(15, "warn") == []


def test_an_alert_told_by_a_sum_up_is_said_closed_when_it_closes(at):
    quiet.start(timedelta(minutes=30), START)
    assert at(10, "warn") == [] and len(at(45, "warn")) == 1 and at(60, "warn") == []
    assert at(75, "") == [RESOLVED]


def test_a_rise_held_back_after_a_sum_up_is_told_once_the_throttle_is_over(at, no_info):
    """What left before the alert closed says nothing of this opening."""
    assert at(0, "error") == ["error"] and at(5, "") == []
    quiet.start(timedelta(minutes=10), START + timedelta(minutes=6))
    assert at(10, "warn") == [] and len(at(20, "warn")) == 1
    assert at(30, "error") == [] and at(45, "error") == []
    assert at(75, "error") == ["error"] and at(90, "error") == []


def test_a_message_that_failed_while_the_alert_was_held_back_is_tried_again(at, phone):  # noqa: F811
    at(0, "warn"), at(15, ""), at(30, "warn")
    phone.fail = {"ntfy"}
    assert at(75, "warn") == [] and at.state()["sent"] == "failed"
    phone.fail = set()
    assert at(90, "warn") == ["warn"] and at(105, "warn") == []
