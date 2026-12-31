"""Quiet mode (wi-brain-quiet-mode): held, summed up, critical through, nothing paused."""
import json
import pytest
from datetime import datetime, timedelta, timezone

from brain import alerts, notify, projects, quiet
from test_notify import ENV, Fake, LEVELS, NOW, _cfg, _msg, fake  # noqa: F401 (fake: the fixture)


def _local_window(now, inside=True):
    t = now.astimezone()
    h = t.hour
    a, b = (h, (h + 2) % 24) if inside else ((h + 5) % 24, (h + 7) % 24)
    return f"{a:02d}:00-{b:02d}:00"


def test_manual_quiet_holds_below_critical_and_critical_goes_through(tmp_path, monkeypatch, fake):
    cfg = _cfg(tmp_path, monkeypatch, LEVELS)
    quiet.start(timedelta(hours=2), NOW)
    res = notify.send(cfg, _msg("error", key="k1"), now=NOW)
    assert res.status == "held" and res.code == 0 and fake.posts == []
    assert [r["key"] for r in quiet.held()] == ["k1"]
    res = notify.send(cfg, _msg("critical"), now=NOW)
    assert res.status == "delivered" and len(fake.posts) == 2   # ntfy and telegram, e-mail: all three channels
    assert len(quiet.held()) == 1


def test_the_end_sums_up_once_per_project_and_clears(tmp_path, monkeypatch, fake):
    cfg = _cfg(tmp_path, monkeypatch, LEVELS)
    reg = projects.load()
    quiet.start(timedelta(hours=2), NOW)
    for i in range(3):
        notify.send(cfg, _msg("error", key=f"k{i}", body=f"alert {i}"), now=NOW)
    notify.send(cfg, _msg("error", key="k0", body="alert 0 again"), now=NOW)   # the latest of a key only
    assert quiet.release(reg, now=NOW + timedelta(hours=1), env=ENV) == []     # still quiet: nothing sent
    assert fake.posts == []
    later = NOW + timedelta(hours=3)
    out = quiet.release(reg, now=later, env=ENV)
    assert out == ["quiet: demo: summary of 4 held: delivered"]
    assert len(fake.posts) == 1
    text = fake.posts[0][1]["message"]
    assert "4 held during the quiet" in text and "alert 1" in text and "alert 0 again" in text
    assert text.count("alert 0") == 1 and fake.posts[0][1]["title"].startswith("[demo error]")
    assert quiet.held() == [] and quiet.release(reg, now=later, env=ENV) == []


def test_a_failed_summary_stays_held(tmp_path, monkeypatch, fake):
    cfg = _cfg(tmp_path, monkeypatch, LEVELS)
    quiet.start(timedelta(minutes=30), NOW)
    notify.send(cfg, _msg("error", key="k"), now=NOW)
    fake.fail = {"ntfy", "telegram", "email"}
    out = quiet.release(projects.load(), now=NOW + timedelta(hours=1), env=ENV)
    assert out == ["quiet: demo: summary of 1 held: failed"] and len(quiet.held()) == 1


def test_a_pointer_leaves_an_ended_quiet_in_a_sum_up_of_its_own(tmp_path, monkeypatch, fake):
    """wi-brain-pointer-message-never-sent: a blocking question about a rule or a note names no project, and no sum-up
    took it. Its own names none either: told among the project's, it would say whose it is."""
    cfg = _cfg(tmp_path, monkeypatch, LEVELS)
    reg = projects.load()
    ddr = {"id": "ddr-2026-01-02-demo-diary", "kind": "action", "title": "Read the diary", "question": "page 12",
           "links": {"notes": ["note-diary"]}}
    quiet.start(timedelta(hours=2))
    assert "held until the quiet ends" in notify.queued(projects.get("demo"), ddr)[0]
    notify.send(cfg, _msg("error", key="k1", body="alert 1"))
    later = datetime.now(timezone.utc) + timedelta(hours=3)
    quiet.release({"other": reg["other"]}, now=later, env=ENV)
    assert fake.posts == [] and len(quiet.held()) == 2   # another project's pass leaves both
    out = quiet.release(reg, now=later, env=ENV)
    assert len(out) == 2 and all(ln.endswith(": summary of 1 held: delivered") for ln in out) and quiet.held() == []
    pointer, own = [json.dumps(x[1]) for x in fake.posts]
    assert "waits for you" in pointer and "brain queue" in pointer
    assert not any(x in pointer.lower() for x in ("diary", "page 12", "demo"))
    assert "—" not in fake.posts[0][1]["message"] and "—" in fake.posts[1][1]["message"]   # nor the host, nor a source
    assert "alert 1" in own and "[demo error]" in own and "waits for you" not in own


def test_a_pointer_held_before_its_project_was_kept_leaves_the_quiet_too(tmp_path, monkeypatch, fake):
    _cfg(tmp_path, monkeypatch, LEVELS)
    quiet.hold(notify.Message("", "error", notify.POINTER[1], notify.POINTER[0], "", "ddr-1", host=""), NOW)
    (line,) = quiet.release(projects.load(), now=NOW, env=ENV)
    assert line.endswith(": summary of 1 held: delivered") and quiet.held() == []
    assert fake.posts[0][1]["title"] == "[error] 1 held during the quiet"


def test_a_pointer_waits_for_the_end_of_the_asking_project_s_quiet_hours(tmp_path, monkeypatch, fake):
    """Another project of the pass has a route and no quiet: it does not send it during demo's."""
    window = _local_window(datetime.now(timezone.utc))
    _cfg(tmp_path, monkeypatch, LEVELS, f'    quiet_hours: "{window}"\n', "  notify: {levels: {error: [telegram]}}\n")
    reg = projects.load()
    notify.decision(reg["demo"], {"id": "ddr-1", "title": "t", "question": "q", "links": {"rules": ["r"]}})
    assert len(quiet.held()) == 1
    assert quiet.release({"other": reg["other"], "demo": reg["demo"]}, env=ENV) == []
    assert fake.posts == [] and len(quiet.held()) == 1


@pytest.mark.parametrize("switch", ["off", "dry-run"])
def test_a_sum_up_switched_off_stays_held(tmp_path, monkeypatch, fake, switch):
    """As the outbox's entries do: a pass run with $BRAIN_NOTIFY off dropped what was held, a blocking question too."""
    _cfg(tmp_path, monkeypatch, LEVELS)
    quiet.hold(_msg("error", key="k", body="alert 1"), NOW)
    assert quiet.release(projects.load(), now=NOW, env={**ENV, "BRAIN_NOTIFY": switch}) == [
        f"quiet: demo: summary of 1 held: {switch}"]
    assert fake.posts == [] and len(quiet.held()) == 1


def test_a_pass_of_one_project_sends_its_sum_up_through_another_s_channel(tmp_path, monkeypatch, fake):
    """The channels are global: `brain alerts --project other --notify` kept the sum-up, its channel being demo's."""
    _cfg(tmp_path, monkeypatch, LEVELS, other="  notify: {levels: {error: [ntfy]}}\n")
    other = projects.get("other")
    quiet.hold(notify.Message("other", "error", "alert 1", key="k"), NOW)
    assert quiet.release({"other": other}, now=NOW, env=ENV) == ["quiet: other: summary of 1 held: delivered"]
    assert quiet.held() == [] and len(fake.posts) == 1


def test_off_ends_the_manual_quiet(tmp_path, monkeypatch, fake):
    cfg = _cfg(tmp_path, monkeypatch, LEVELS)
    quiet.start(timedelta(hours=2), NOW)
    assert quiet.manual_until(NOW) is not None and quiet.stop() and quiet.manual_until(NOW) is None
    assert notify.send(cfg, _msg("error"), now=NOW).status == "delivered"
    assert not quiet.stop()


def test_declared_hours(tmp_path, monkeypatch, fake):
    cfg = _cfg(tmp_path, monkeypatch, LEVELS, '    quiet_hours: "%s"\n' % _local_window(NOW))
    assert notify.send(cfg, _msg("error"), now=NOW).status == "held"
    cfg = _cfg(tmp_path, monkeypatch, LEVELS, '    quiet_hours: "%s"\n' % _local_window(NOW, inside=False))
    assert notify.send(cfg, _msg("error"), now=NOW).status == "delivered"
    assert quiet.in_hours("22:00-07:00", datetime(2026, 11, 2, 23, 30).astimezone())
    assert not quiet.in_hours("22:00-07:00", datetime(2026, 11, 2, 12, 0).astimezone())


@pytest.mark.parametrize("bad", ["25:00-07:00", "22:00", "08:00-08:00", "x"])
def test_bad_hours_are_a_configuration_error(tmp_path, monkeypatch, bad):
    with pytest.raises(notify.NotifyError, match="quiet_hours"):
        _cfg(tmp_path, monkeypatch, LEVELS, f'    quiet_hours: "{bad}"\n')


@pytest.mark.parametrize("bad", ["0h", "8d", "soon"])
def test_bad_durations(bad):
    with pytest.raises(quiet.QuietError):
        quiet.duration(bad)


def test_dry_run_is_not_held_and_does_not_write(tmp_path, monkeypatch, fake):
    cfg = _cfg(tmp_path, monkeypatch, LEVELS)
    quiet.start(timedelta(hours=2), NOW)
    assert notify.send(cfg, _msg("error"), dry_run=True, now=NOW).status == "dry-run" and quiet.held() == []


def test_the_alerts_pass_keeps_recording_while_quiet(tmp_path, monkeypatch, fake):
    """Quiet silences the notification only: the pass still opens the alert in its state (a collector's missed run
    is not forgotten), and the module touches neither the scheduler nor the alerts."""
    import inspect
    import re
    imports = " ".join(re.findall(r"^\s*from \. import (.*)$", inspect.getsource(quiet), re.M))
    assert not {"schedule", "alerts"} & set(re.findall(r"\w+", imports))
    _cfg(tmp_path, monkeypatch, LEVELS)
    p = projects.get("demo")
    quiet.start(timedelta(hours=2))
    data = {"projects": [{"project": "demo", "found": True, "alerts": [
        {"key": "task:collector", "level": "error", "message": "collector missed", "source": "task"}]}]}
    out = alerts.notify_pass(data, {"demo": p}, env=ENV)
    assert out[0] == "demo: error task:collector: held" and fake.posts == []
    assert "task:collector" in alerts.state_load()["demo"]["open"]
    assert len(quiet.held()) == 1


def test_status_line(tmp_path, monkeypatch):
    assert quiet.line({"until": "", "hours": {}, "active": False, "held": 0}) == ""
    s = {"until": _iso_in(2), "hours": {"demo": "22:00-07:00"}, "active": True, "held": 3}
    text = quiet.line(s)
    assert "quiet until" in text and "demo 22:00-07:00" in text and "3 held" in text and "no task paused" in text


def _iso_in(h):
    return (datetime.now(timezone.utc) + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- the command (brain quiet: --for, the state, --off, a bad duration, no registry) ---

def test_the_command_starts_says_and_ends_the_quiet(monkeypatch, capsys):
    from brain import cli
    monkeypatch.setattr(projects, "load", lambda *a, **k: {})   # no project: nothing to sum up through
    assert cli.main(["quiet", "--for", "2h"]) == 0
    assert "notifications below critical are held" in capsys.readouterr().out
    assert cli.main(["quiet"]) == 0
    assert "quiet until" in capsys.readouterr().out
    assert cli.main(["quiet", "--off", "--dry-run"]) == 0   # the quiet ends; only the sum-up is not sent
    assert "quiet ended" in capsys.readouterr().out
    assert cli.main(["quiet", "--off"]) == 0
    assert "no manual quiet was running" in capsys.readouterr().out
    assert cli.main(["quiet"]) == 0
    assert "not quiet" in capsys.readouterr().out


def test_the_command_refuses_a_bad_duration_and_survives_no_registry(monkeypatch, capsys):
    from brain import cli

    def broken(*a, **k):
        raise OSError("no registry here")
    monkeypatch.setattr(projects, "load", broken)
    assert cli.main(["quiet", "--for", "9d"]) == 2
    assert capsys.readouterr().err.startswith("brain: ")
    assert cli.main(["quiet", "--off"]) == 0   # no registry: nothing to send the sum-up through, no failure


def test_the_command_leaves_the_quiet_as_it_was_when_its_state_cannot_be_written(monkeypatch, capsys):
    from brain import cli, stateio
    monkeypatch.setattr(projects, "load", lambda *a, **k: {})

    def full(*a, **k):
        raise OSError("No space left on device")
    with monkeypatch.context() as m:
        m.setattr(stateio, "write_atomic", full)
        assert cli.main(["quiet", "--for", "2h"]) == 1
    assert capsys.readouterr().err == "brain: quiet: No space left on device; nothing changed\n"
    assert cli.main(["quiet"]) == 0
    assert "not quiet" in capsys.readouterr().out   # never started


def test_the_command_prints_each_line_of_the_sum_up(monkeypatch, capsys):
    from brain import cli
    reg = {"demo": object()}
    monkeypatch.setattr(projects, "load", lambda *a, **k: reg)
    seen = []

    def release(registry, *, now=None, dry_run=False):
        seen.append((registry, dry_run))
        return ["demo: 3 held, summed up", "acme: 1 held, summed up"]
    monkeypatch.setattr(quiet, "release", release)
    assert cli.main(["quiet", "--off", "--dry-run"]) == 0
    assert capsys.readouterr().out.splitlines()[1:] == ["demo: 3 held, summed up", "acme: 1 held, summed up"]
    assert seen == [(reg, True)]   # the registry passed through, the dry run too


def test_a_held_file_that_cannot_be_written_stops_no_other_message(tmp_path, monkeypatch, fake):
    """The alerts pass goes on: the message is said not kept, a critical one of the next project still leaves."""
    cfg = _cfg(tmp_path, monkeypatch, LEVELS)
    quiet.start(timedelta(hours=2), NOW)

    write = quiet.timing.append_text

    def refused(f, *a, **k):
        if f.name == quiet.HELD:
            raise PermissionError(13, "Permission denied")
        return write(f, *a, **k)
    monkeypatch.setattr(quiet.timing, "append_text", refused)
    with pytest.raises(notify.NotifyError, match="cannot be kept for the sum-up: PermissionError: Permission denied"):
        notify.send(cfg, _msg("error"), now=NOW)
    assert notify.send(cfg, _msg("critical"), now=NOW).status == "delivered"
