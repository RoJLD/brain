"""A message held by a quiet while a pass sends the sum-up is kept (wi-brain-quiet-held-race): the pass takes away what
it summed up, and no line it did not read."""

import os
import threading
from datetime import timedelta

import pytest
from brain import notify, projects, quiet, stateio, timing
from test_notify import ENV, LEVELS, NOW, _cfg, _msg, fake  # noqa: F401 (fake: the fixture)

LATER = NOW + timedelta(hours=3)


def _held_two(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch, LEVELS)
    quiet.start(timedelta(hours=2), NOW)
    for key in ("k1", "k2"):
        notify.send(cfg, _msg("error", key=key, body=f"alert {key}"), now=NOW)
    return cfg


def _during_the_send(monkeypatch, do):
    """``do()`` once, while the sum-up is being sent."""
    real, done = notify._post_json, []

    def post(*a):
        if not done:
            done.append(1)
            do()
        return real(*a)
    monkeypatch.setattr(notify, "_post_json", post)


def _release():
    return quiet.release(projects.load(), now=LATER, env=ENV)


def test_a_message_held_during_the_sum_up_waits_for_the_next_one(tmp_path, monkeypatch, fake):  # noqa: F811
    _held_two(tmp_path, monkeypatch)
    _during_the_send(monkeypatch, lambda: quiet.hold(_msg("error", key="k3", body="alert k3"), LATER))
    assert _release() == ["quiet: demo: summary of 2 held: delivered"]
    assert [r["key"] for r in quiet.held()] == ["k3"]
    assert _release() == ["quiet: demo: summary of 1 held: delivered"] and quiet.held() == []
    assert "alert k3" in fake.posts[-1][1]["message"]


def test_the_same_message_held_again_during_the_sum_up_is_one_more(tmp_path, monkeypatch, fake):  # noqa: F811
    _held_two(tmp_path, monkeypatch)
    _during_the_send(monkeypatch, lambda: quiet.hold(_msg("error", key="k1", body="alert k1"), NOW))   # equal, word for word
    _release()
    assert [r["key"] for r in quiet.held()] == ["k1"]


def test_a_message_that_holds_a_line_separator_is_held_whole(tmp_path, monkeypatch, fake):  # noqa: F811
    cfg = _held_two(tmp_path, monkeypatch)
    notify.send(cfg, _msg("error", key="k3", body="late\u2028again"), now=NOW)
    assert [r["key"] for r in quiet.held()] == ["k1", "k2", "k3"]


def test_two_ends_of_a_quiet_at_once_take_nothing_else_away(tmp_path, monkeypatch, fake):  # noqa: F811
    """`brain quiet --off` while the pass sends: the second to end finds its lines gone, and keeps the new one."""
    _held_two(tmp_path, monkeypatch)

    def other():
        _release()
        quiet.hold(_msg("error", key="k3"), LATER)
    _during_the_send(monkeypatch, other)
    _release()
    assert [r["key"] for r in quiet.held()] == ["k3"]


def test_a_writer_that_waits_for_the_lock_writes_to_the_file_that_took_its_place(tmp_path, monkeypatch, fake):  # noqa: F811
    """The file opened before the lock is the one the end of the quiet has just replaced, or removed."""
    _held_two(tmp_path, monkeypatch)
    writer = threading.Thread(target=lambda: quiet.hold(_msg("error", key="k3"), LATER))
    asked, real = threading.Event(), timing.locked

    def locked(folder, timeout=None):
        if threading.current_thread() is writer:
            asked.set()
        return real(folder, timeout)
    monkeypatch.setattr(timing, "locked", locked)
    unlink = stateio._unlink

    def gone(path, *a, **kw):   # under the lock, the writer already waiting for it
        writer.start()
        assert asked.wait(5)
        return unlink(path, *a, **kw)
    monkeypatch.setattr(stateio, "_unlink", gone)
    _release()
    writer.join(10)
    assert [r["key"] for r in quiet.held()] == ["k3"]


def test_what_is_not_summed_up_is_not_written_again(tmp_path, monkeypatch, fake):  # noqa: F811
    _held_two(tmp_path, monkeypatch)
    f = quiet.folder() / quiet.HELD
    before = os.stat(f)
    fake.fail = {"ntfy", "telegram", "email"}
    assert _release() == ["quiet: demo: summary of 2 held: failed"]
    assert os.stat(f).st_mtime_ns == before.st_mtime_ns and len(quiet.held()) == 2


@pytest.mark.parametrize("n", [12, 13, 20, 40])
def test_a_sum_up_names_what_is_still_open_first(tmp_path, monkeypatch, fake, n):  # noqa: F811
    """``n`` alerts opened and closed in the night, then one that stays open: it was in « and N more », and is not sent
    again. One that closed is never shown open: its lines are shown or left out together."""
    cfg = _cfg(tmp_path, monkeypatch, LEVELS)
    quiet.start(timedelta(hours=2), NOW)
    for i in range(n):
        for level, body, minutes in (("warn", f"night-{i} is down", 1), ("info", f"resolved: night-{i} is down", 30)):
            quiet.hold(_msg(level, key=f"n{i}", body=body, source="alerts"), NOW + timedelta(minutes=minutes))
    quiet.hold(_msg("error", key="open", body="the disk is full", source="alerts"), NOW + timedelta(minutes=60))
    assert cfg and _release() == [f"quiet: demo: summary of {2 * n + 1} held: delivered"]
    lines = fake.posts[0][1]["message"].splitlines()
    shown = [ln for ln in lines if ln.startswith("- ") and " more" not in ln]
    assert len(shown) <= quiet.MAX_LINES and shown[-1].endswith("error: the disk is full")   # in the order of time
    opened = {ln.split("warn: ")[1] for ln in shown if "warn: " in ln}
    assert opened == {ln.split("resolved: ")[1] for ln in shown if "resolved: " in ln}
    assert len(shown) == min(2 * n + 1, quiet.MAX_LINES)
    assert (f"- and {2 * n + 1 - len(shown)} more" in lines) == (2 * n + 1 > len(shown))


def test_a_sum_up_names_an_old_error_before_the_night_s_warnings(tmp_path, monkeypatch, fake):  # noqa: F811
    """Two still open, the first of the night one of them: the room left holds no closed alert whole, and shows none."""
    rows = [{"at": f"2026-11-02T0{h}:{m:02d}:00Z", "level": level, "key": key, "body": body} for h, m, level, key, body in
            [(1, 0, "error", "disk", "the disk is full"), (1, 1, "warn", "cpu", "the cpu is hot")]
            + [x for i in range(20) for x in ((2, i, "warn", f"n{i}", f"n{i} is down"),
                                              (3, i, "info", f"n{i}", f"resolved: n{i} is down"))]]
    level, body = quiet.summary_text(rows)
    lines = [ln for ln in body.splitlines() if ln.startswith("- ")]
    assert level == "error" and lines[0].endswith("the disk is full") and lines[1].endswith("the cpu is hot")
    assert lines[-1] == f"- and {42 - 24} more" and len(lines) == 25
    assert {ln.split("warn: ")[1] for ln in lines[2:-1] if "warn: " in ln} == \
        {ln.split("resolved: ")[1] for ln in lines if "resolved: " in ln}


@pytest.mark.parametrize("order, said", [
    ("hw ho sc", []), ("sc hw", ["w"]), ("hw sc ho", ["o"]), ("sc", []), ("hw sc hw", ["w"]), ("sc hw ho", ["w", "o"]),
    ("hw mc", ["w"]), ("hw sc hm", ["m"]), ("hm sc", ["m"]), ("hw kc", ["w"])])
@pytest.mark.parametrize("ahead", [0, 30, 60, 180, 14400])
def test_a_sum_up_says_what_was_held_after_the_last_message_that_left_whatever_the_clock_says(
        tmp_path, monkeypatch, fake, order, said, ahead):  # noqa: F811
    """h: held; s: sent by the pass; m: another program's under the same key; k: another key. The clock is ``ahead`` until
    the first message has gone, then set right: an order, not times, tells which is the newer."""
    cfg = _cfg(tmp_path, monkeypatch, "    levels: {info: [ntfy], warn: [ntfy], critical: [ntfy]}\n")
    at = NOW + timedelta(minutes=ahead)
    for what in order.split():
        quiet.start(timedelta(hours=8), at)
        source, key = ("monitor", "k") if "m" in what else ("alerts", "other" if "k" in what else "k")
        level = {"c": "critical", "o": "info"}.get(what[1], "warn")
        notify.send(cfg, _msg(level, key=key, body=f"body-{what[1]}", source=source), now=at, force=True)
        at = NOW + timedelta(minutes=5) if at >= NOW + timedelta(minutes=ahead) else at + timedelta(minutes=5)
    quiet.stop()
    n = len(fake.posts)
    quiet.release(projects.load(), now=NOW + timedelta(hours=9), env=ENV)
    text = " ".join(x[1]["message"] for x in fake.posts[n:])
    assert [c for c in "wom" if f"body-{c}" in text] == said and quiet.held() == []


def test_a_sum_up_is_told_in_the_order_things_were_held(tmp_path, monkeypatch, fake):  # noqa: F811
    """Closed while the clock was three hours ahead, open again once it was right: by the times, resolved came last."""
    cfg = _cfg(tmp_path, monkeypatch, LEVELS)
    ahead = NOW + timedelta(hours=3)
    quiet.start(timedelta(hours=8), ahead)
    quiet.hold(_msg("info", key="k", body="resolved: k is down", source="alerts"), ahead)
    quiet.hold(_msg("error", key="k", body="k is down", source="alerts"), NOW + timedelta(minutes=10))
    quiet.stop()
    assert cfg and _release() == ["quiet: demo: summary of 2 held: delivered"]
    lines = [ln for ln in fake.posts[0][1]["message"].splitlines() if ln.startswith("- ")]
    assert lines[0].endswith("info: resolved: k is down") and lines[1].endswith("error: k is down")


def test_only_a_message_that_left_after_it_replaces_what_is_held(monkeypatch):
    def line(outcome, minute, source="alerts", key="k"):
        return {"project": "demo", "key": key, "source": source, "outcome": outcome, "at": f"2026-11-02T08:0{minute}:00Z"}
    held = {k: v for k, v in line("held", 1).items() if k != "outcome"}

    def fresh(*lines):
        monkeypatch.setattr(notify, "history", lambda now: ["odd", *lines])
        return quiet._fresh([held, {**held, "source": "monitor"}], quiet._replaced(NOW))
    assert fresh(line("held", 1), line("sent", 5)) == [{**held, "source": "monitor"}]
    for others in ([line("failed", 5)], [line("throttled", 5)], [line("sent", 5, key="j")], [line("sent", 5, "monitor")],
                   [line("sent", 5), line("held", 1)]):   # the last: held again, the clock set back to that very time
        assert held in fresh(line("held", 1), *others), others


def test_a_dry_run_takes_nothing_off(tmp_path, monkeypatch, fake):  # noqa: F811
    cfg = _cfg(tmp_path, monkeypatch, LEVELS)
    quiet.start(timedelta(hours=2), NOW)
    for level, minutes in (("error", 0), ("critical", 5)):
        notify.send(cfg, _msg(level, key="k", source="alerts"), now=NOW + timedelta(minutes=minutes))
    lines = quiet.release(projects.load(), now=LATER, env=ENV, dry_run=True)
    assert "no summary" in lines[0] and len(quiet.held()) == 1


def test_an_open_alert_that_does_not_fit_whole_is_named_by_its_last_line():
    rows = [{"at": f"2026-11-02T01:{m:02d}:00Z", "level": level, "key": "x", "body": body} for m, level, body in
            [(0, "warn", "x is down"), (1, "info", "resolved: x is down"), (2, "warn", "x is down again")]]
    rows += [{"at": f"2026-11-02T02:{i:02d}:00Z", "level": "warn", "key": f"n{i}", "body": f"n{i} is down"} for i in range(24)]
    rows += [{"at": f"2026-11-02T03:{i:02d}:00Z", "level": "info", "key": f"c{i}", "body": f"resolved: c{i}"} for i in range(5)]
    body = quiet.summary_text(rows)[1]
    assert "x is down again" in body and "resolved" not in body and body.count("\n- ") == 26   # 25 lines, and « more »


def test_a_sum_up_is_never_longer_than_its_lines():
    rows = [{"at": f"2026-11-02T02:{i:02d}:00Z", "level": "warn", "key": f"n{i}", "body": f"n{i} is down"} for i in range(40)]
    lines = quiet.summary_text(rows)[1].splitlines()[1:]
    assert len(lines) == quiet.MAX_LINES + 1 and lines[-1] == "- and 15 more" and lines[-2].endswith("n39 is down")


def test_a_key_too_long_for_the_room_left_stops_no_other():
    rows = [{"at": f"2026-11-02T02:{i:02d}:00Z", "level": "warn", "key": f"n{i}", "body": f"n{i} is down"} for i in range(24)]
    rows += [{"at": f"2026-11-02T04:0{i}:00Z", "level": level, "key": "x", "body": f"x {level}"}
             for i, level in enumerate(("warn", "info"))]
    rows += [{"at": "2026-11-02T03:00:00Z", "level": "info", "key": "c", "body": "resolved: c"}]
    body = quiet.summary_text(rows)[1]
    assert "resolved: c" in body and "x warn" not in body and "x info" not in body


def test_an_audit_that_cannot_be_read_leaves_nothing_out(tmp_path, monkeypatch, fake):  # noqa: F811
    _held_two(tmp_path, monkeypatch)

    def refused(*a, **kw):
        raise PermissionError("in use")
    monkeypatch.setattr(notify, "history", refused)
    assert _release() == ["quiet: demo: summary of 2 held: delivered"]


def test_the_held_file_is_changed_under_the_lock_its_writers_take(tmp_path, monkeypatch, fake):  # noqa: F811
    _held_two(tmp_path, monkeypatch)
    seen, real = [], stateio._unlink

    def unlink(path, *a, **kw):
        fd = os.open(quiet.folder() / timing.LOCK_NAME, os.O_RDWR | os.O_CREAT)
        try:
            seen.append(timing._try_lock(fd))
        finally:
            os.close(fd)
        return real(path, *a, **kw)
    monkeypatch.setattr(stateio, "_unlink", unlink)   # it waits for a reader that has the file open (Windows)
    _release()
    assert seen == [False] and quiet.held() == []


@pytest.mark.parametrize("step", ["read", "write"])
def test_a_held_file_that_cannot_be_changed_is_said_and_stops_no_pass(tmp_path, monkeypatch, fake, step):  # noqa: F811
    cfg = _held_two(tmp_path, monkeypatch)
    # another project's, which stays: the file is written again, not removed
    notify.send(cfg, notify.Message("other", "error", "alert of the other", host="pc", key="k9"), now=NOW)

    def refused(*a, **kw):
        raise PermissionError("in use")
    with monkeypatch.context() as m:
        if step == "write":
            m.setattr(stateio, "write_atomic", refused)
        else:
            _during_the_send(m, lambda: m.setattr(quiet.Path, "read_text", refused))
        lines = quiet.release({"demo": projects.get("demo")}, now=LATER, env=ENV)
    assert any("PermissionError" in ln and "again" in ln for ln in lines)
    assert [r["key"] for r in quiet.held()] == ["k1", "k2", "k9"]   # as it was
