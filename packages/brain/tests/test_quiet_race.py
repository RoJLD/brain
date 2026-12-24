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
