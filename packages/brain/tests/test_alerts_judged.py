"""What may close an alert whose source was not read, and what one project's bad file may not stop. An event closes it when
it is newer than the alert's ``since``, whenever it could be read: a line a pass could not open, or that came late, counts
as soon as it is there; one older than the last time the alert was seen open never does."""

from datetime import timedelta

import pytest
from brain import alertgaps, alerts, cbm, cli, codeindex, projects, schedule, stacks, status, timing
from test_alerts import EVERY_15, NOTIFY
from test_alerts_unread import (PROBES, ROWS, START, _closed, _dead, _event, _kept, _keys, _open, _pass, _project,  # noqa: F401
                                _resolved, _stack, _write, clock, machine, phone)
from test_notify import ENV

MINUTE = timedelta(minutes=1)


# --- 1. an event is judged when it is read, not when a pass went by ---

def _locked(m, *names):
    real = alerts.Path.read_text

    def read_text(self, *a, **k):
        if self.name in names:
            raise PermissionError("in use")
        return real(self, *a, **k)
    m.setattr(alerts.Path, "read_text", read_text)


def test_a_resolved_line_a_pass_could_not_read_closes_as_soon_as_it_is_read(tmp_path, monkeypatch, clock, phone):
    """Another declared path is missing for good: the alert stayed open for good too, the line being « already judged »."""
    own = _write(tmp_path / "own" / "watch.jsonl", _event("2026-11-03T07:00:00Z"))
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}', 'never/here']")
    _pass(p)
    _write(own, _event("2026-11-03T07:00:00Z"), _event("2026-11-03T08:01:00Z", "resolved"))
    clock.now += 2 * MINUTE
    with monkeypatch.context() as m:
        _locked(m, "watch.jsonl")
        _kept(p, phone, "freshness:prices", "events", "watch.jsonl")
    clock.now += 2 * MINUTE
    assert _resolved(_pass(p)[1]) == {"freshness:prices"} and _open(p) == set()


def test_a_resolved_line_that_comes_late_with_an_older_time_closes_too(tmp_path, monkeypatch, clock, phone):
    p = _project(tmp_path, monkeypatch, "events: ['never/here']")
    alerts.emit("demo", "k:x", "warn", "x", at=START - 9 * MINUTE)
    _pass(p)
    clock.now += 5 * MINUTE
    _pass(p)
    alerts.emit("demo", "k:x", "info", state="resolved", at=START - MINUTE)   # another machine's, brought over since
    assert _resolved(_pass(p)[1]) == {"k:x"}


def test_a_resolve_typed_while_the_ledger_is_locked_closes_whatever_the_source(tmp_path, monkeypatch, clock, phone):
    p = _project(tmp_path, monkeypatch, "events: ['never/here']")
    _stack(monkeypatch, "DOWN", "refused")
    _pass(p)
    monkeypatch.setattr(status, "_probes", lambda root, quick: (stacks.StackError("x"), (None, {}, {}, None)))
    alerts.emit("demo", "stack:web", "info", state="resolved", at=START + MINUTE)
    clock.now += 2 * MINUTE
    with monkeypatch.context() as m:
        _locked(m, "alert-2026-11.jsonl")
        _kept(p, phone, "stack:web", "stack", "x")
    clock.now += 2 * MINUTE
    assert _resolved(_pass(p)[1]) == {"stack:web"}


def test_a_resolve_its_source_overruled_closes_nothing_later(tmp_path, monkeypatch, clock, phone):
    """Typed while the stack is down: the pass finds it down, so it is open again since that pass, which the state says."""
    p = _project(tmp_path, monkeypatch)
    _stack(monkeypatch, "DOWN", "refused")
    _pass(p)
    alerts.emit("demo", "stack:web", "info", state="resolved", at=START + MINUTE)
    clock.now += 2 * MINUTE
    _pass(p)
    since = alerts.state_load()["demo"]["open"]["stack:web"]["since"]
    assert since == alerts._iso(clock.now)
    clock.now += 60 * MINUTE
    _pass(p)
    assert alerts.state_load()["demo"]["open"]["stack:web"]["since"] == since   # once: not a new opening at each pass
    monkeypatch.setattr(status, "_probes", lambda root, quick: (stacks.StackError("x"), (None, {}, {}, None)))
    _kept(p, phone, "stack:web", "stack", "x")


def test_an_overruled_resolve_stays_so_for_an_alert_that_has_a_time_of_its_own(tmp_path, monkeypatch, clock, phone):
    """A missed pass is « since » the hour it was due, before the resolve: the state keeps the later one."""
    p = _project(tmp_path, monkeypatch, "scheduler: ['\\demo']")
    late = {"rows": [{"name": "snap", "folder": "\\demo\\", "state": "Ready", "last_result": 0, "triggers": EVERY_15,
                      "last_run": "2026-11-01T08:00:00Z"}]}
    monkeypatch.setattr(alerts, "read_scheduler", lambda cfgs: late)
    _pass(p)
    alerts.emit("demo", "task:snap:missed", "info", state="resolved", at=START + MINUTE)
    for _ in range(2):
        clock.now += 2 * MINUTE
        _pass(p)
    monkeypatch.setattr(alerts, "read_scheduler", lambda cfgs: {"error": "TimeoutExpired"})
    doc, lines = _pass(p)
    assert "task:snap:missed" in _keys(doc) and _resolved(lines) == set()


def test_a_resolve_typed_on_an_error_event_holds_nothing_past_its_day(tmp_path, monkeypatch, clock, phone):
    """Its own time stays the event's: another declared path missing for good, the day still closes it."""
    p = _project(tmp_path, monkeypatch, "events: ['never/here']")
    timing.write_event({"v": 1, "kind": "error", "at": alerts._iso(START - MINUTE), "host": "pc", "project": "demo",
                        "task": "copy", "code": 7, "severity": "error"})
    _pass(p)
    alerts.emit("demo", "error:copy:7", "info", state="resolved", at=START + MINUTE)
    clock.now += 2 * MINUTE
    assert _open(_pass(p) and p) == {"error:copy:7"}   # nothing resolves an error by name while its event counts
    clock.now += timedelta(days=1)
    assert _resolved(_pass(p)[1]) == {"error:copy:7"}


def test_an_alert_raised_again_since_a_resolved_line_is_open_since_then(tmp_path, monkeypatch, clock, phone):
    """Both between two passes: the state keeps the later opening, and the older line closes nothing once the file goes."""
    own = _write(tmp_path / "own" / "watch.jsonl", _event("2026-11-03T07:00:00Z"))
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']")
    _pass(p)
    alerts.emit("demo", "freshness:prices", "info", state="resolved", at=START + MINUTE)
    _write(own, _event("2026-11-03T07:00:00Z"), _event("2026-11-03T08:02:00Z"))
    clock.now += 5 * MINUTE
    _pass(p)
    assert alerts.state_load()["demo"]["open"]["freshness:prices"]["since"] == "2026-11-03T08:02:00Z"
    own.unlink()
    _kept(p, phone, "freshness:prices", "events", "watch.jsonl not found")


# --- 2. one project's bad file ---

@pytest.mark.parametrize("bad", [b"levels: [\n", b"levels: {error: [\xff\xfe]}\n", b"levels: !!bool x\n"],
                         ids=["not YAML", "not UTF-8", "a tag that does not hold"])
@pytest.mark.parametrize("key", ["alerts", "stacks", "notify", "schedules"])
def test_a_file_that_does_not_load_stops_no_other_project_s_alerts(tmp_path, monkeypatch, phone, key, bad):
    site = tmp_path / "site"
    site.mkdir()
    (site / "conf.yaml").write_bytes(bad)
    demo = _project(tmp_path, monkeypatch, more=f"site:\n  root: {site.as_posix()}\n  {key}: conf.yaml\n")
    reg = projects.load()
    was = {"level": "error", "message": "m", "source": "stack", "sent": "delivered"}
    alerts._state_save({"site": {"open": {"stack:old": was}}})
    monkeypatch.setattr(status, "_probes", PROBES)
    alerts.emit("demo", "k:x", "warn", "x", at=START)
    data = alerts.run(list(reg.values()))
    lines = alerts.notify_pass(data, reg, env=ENV)
    assert "demo: warn k:x: delivered" in lines and _open(demo) == {"k:x"}
    if key in ("alerts", "stacks"):   # its own state is as it was, and why is said
        doc = data["projects"][1]
        told = {"stacks:unreadable"} if key == "stacks" else set()   # brain.stackreads: the project's own alert
        assert _open(reg["site"]) == {"stack:old"} | told and "conf.yaml" in doc.get("error", "") + str(doc.get("unread"))


@pytest.mark.parametrize("bad", ["- a", "levels: [ntfy]", "channels: [ntfy]", "levels: {3: [ntfy]}", "level: {}",
                                 "channels: {x: {type: [ntfy]}}", "channels: {x: {type: pigeon}}", "a: !!bool x"])
def test_a_notify_file_that_says_nonsense_holds_its_own_project_s_sends_only(tmp_path, monkeypatch, phone, bad):
    site = tmp_path / "site"
    site.mkdir()
    (site / "conf.yaml").write_text(bad + "\n", encoding="utf-8")
    demo = _project(tmp_path, monkeypatch, more=f"site:\n  root: {site.as_posix()}\n  notify: conf.yaml\n")
    reg = projects.load()
    for name in reg:
        alerts.emit(name, "k:x", "warn", "x", at=START)
    lines = alerts.notify_pass(alerts.run(list(reg.values())), reg, env=ENV)
    assert "demo: warn k:x: delivered" in lines and _open(demo) == {"k:x"} == _open(reg["site"])
    assert any(ln.startswith("site: warn k:x: not sent: site: notify") for ln in lines)


@pytest.mark.parametrize("says_no", [False, True])
def test_a_notify_file_on_a_share_that_does_not_answer_holds_its_own_project_s_sends_only(tmp_path, monkeypatch, phone,
                                                                                         says_no):
    site = tmp_path / "site"
    site.mkdir()
    demo = _project(tmp_path, monkeypatch, more=f"site:\n  root: {site.as_posix()}\n  notify: conf.yaml\n")
    reg = projects.load()
    alerts.emit("demo", "k:x", "warn", "x", at=START)
    with monkeypatch.context() as m:
        _dead(m, site, says_no)
        lines = alerts.notify_pass(alerts.run([demo]), reg, env=ENV)
    assert "demo: warn k:x: delivered" in lines


def test_a_resolved_message_waits_for_a_notify_that_can_be_used(tmp_path, monkeypatch, phone):
    p = _project(tmp_path, monkeypatch)
    f = p.root / "notify.yaml"
    (tmp_path / "projects.yaml").write_text(f"demo:\n  root: {p.root.as_posix()}\n  notify: notify.yaml\n",
                                            encoding="utf-8")
    p = projects.load()["demo"]
    f.write_text(NOTIFY, encoding="utf-8")
    alerts.emit("demo", "k:x", "warn", "x", at=START)
    _pass(p)
    alerts.emit("demo", "k:x", "info", state="resolved", at=START + MINUTE)
    f.write_text("levels: [\n", encoding="utf-8")
    for _ in range(2):
        doc, lines = _pass(p)
        assert doc["alerts"] == [] and lines[0].startswith("demo: resolved k:x: not sent: demo: notify file")
        assert lines[1] == "demo: 0 open, 0 new, risen or retried, 0 resolved, 1 waiting"
    f.write_text(NOTIFY, encoding="utf-8")
    assert "demo: resolved k:x: delivered" in _pass(p)[1] and _open(p) == set()
    assert [x[1]["title"] for x in phone.posts][1:] == ["[demo info] resolved: x"]
    assert _pass(p)[1] == ["demo: 0 open, 0 new, risen or retried, 0 resolved"]


def test_an_index_that_cannot_be_reached_leaves_the_stacks_read(tmp_path, monkeypatch, phone):
    p = _project(tmp_path, monkeypatch)
    monkeypatch.setattr(status, "_probes", PROBES)
    monkeypatch.setattr(stacks, "load", lambda root=None: {"web": stacks.Stack("web", "demo", ["run"], watch=True)})
    monkeypatch.setattr(stacks, "state", lambda s, *a: ("DOWN", "refused"))

    def far(root=None, reg=None):
        raise OSError(1231, "unreachable")
    monkeypatch.setattr(codeindex, "load", far)
    doc, lines = _pass(p)
    assert "demo: error stack:web: delivered" in lines and "unreachable" in doc["unread"]["code-index"]


def test_a_repo_s_path_no_drive_can_relate_stops_no_run(tmp_path, monkeypatch):
    """``production:`` on another drive: ``os.path.relpath`` raises a plain ValueError on Windows."""
    p = _project(tmp_path, monkeypatch)
    for name, real in ROWS.items():
        monkeypatch.setattr(alerts, name, real)

    def other_drive(q, **k):
        raise ValueError("path is on mount 'E:', start on mount 'C:'")
    monkeypatch.setattr(projects, "repos_of", other_drive)
    assert "ValueError" in alerts.run([p])["projects"][0]["error"]


def test_settings_that_break_between_the_reading_and_the_pass_lose_no_state(tmp_path, monkeypatch, phone):
    p = _project(tmp_path, monkeypatch)
    alerts.emit("demo", "k:x", "warn", "x", at=START)
    _pass(p)
    alerts.emit("demo", "k:x", "info", state="resolved", at=START + MINUTE)
    data = alerts.run([p])

    def broken(p):
        raise alerts.AlertsError("demo: alerts: bad")
    monkeypatch.setattr(alerts, "config", broken)
    assert "demo: resolved k:x: delivered" in alerts.notify_pass(data, {"demo": p}, env=ENV) and _open(p) == set()


def test_an_alert_whose_notify_file_did_not_load_is_sent_once_it_does(tmp_path, monkeypatch, phone):
    p = _project(tmp_path, monkeypatch)
    f = p.root / "notify.yaml"
    (tmp_path / "projects.yaml").write_text(f"demo:\n  root: {p.root.as_posix()}\n  notify: notify.yaml\n", encoding="utf-8")
    p = projects.load()["demo"]
    f.write_text("levels: [\n", encoding="utf-8")
    alerts.emit("demo", "k:x", "warn", "x", at=START)
    _, lines = _pass(p)
    assert any(ln.startswith("demo: warn k:x: not sent: demo: notify file notify.yaml") for ln in lines)
    f.write_text(NOTIFY, encoding="utf-8")
    assert "demo: warn k:x: delivered" in _pass(p)[1] and len(phone.posts) == 1


def test_a_measure_that_breaks_in_any_way_is_one_project_s_error(tmp_path, monkeypatch, phone):
    p = _project(tmp_path, monkeypatch)
    alerts.emit("demo", "k:x", "warn", "x", at=START)
    _pass(p)
    monkeypatch.setattr(status, "audit_of", lambda p, **k: {}["counts"])
    doc, lines = _pass(p)
    assert "KeyError" in doc["error"] and _open(p) == {"k:x"} and _resolved(lines) == set()


@pytest.mark.parametrize("exc", [OSError(1231, "unreachable"), RuntimeError("odd")])
def test_probes_that_break_leave_the_stacks_and_the_index_unread(tmp_path, monkeypatch, phone, exc):
    p = _project(tmp_path, monkeypatch)
    _stack(monkeypatch, "DOWN", "refused")
    _pass(p)

    def broken(root, quick):
        raise exc
    monkeypatch.setattr(status, "_probes", broken)
    doc = _kept(p, phone, "stack:web", "stack", str(exc))
    assert str(exc) in doc["unread"]["code-index"]


# --- 3. the project that declares the index's stack ---

INDEXER = """gitnexus:
  start: [docker, compose, up, -d]
  health: {urls: ['http://127.0.0.1:1']}
  index: {api: 'http://127.0.0.1:1', container: gitnexus}
"""


@pytest.mark.parametrize("says_no", [False, True])
def test_the_index_s_stack_on_a_share_that_does_not_answer_keeps_the_index_s_alerts(tmp_path, monkeypatch, phone, says_no):
    far = tmp_path / "far"
    far.mkdir()
    (far / "stacks.yaml").write_text(INDEXER, encoding="utf-8")
    p = _project(tmp_path, monkeypatch, more=f"far:\n  root: {far.as_posix()}\n  stacks: stacks.yaml\n")
    was = {"level": "warn", "message": "code index of demo MISSING", "source": "code-index", "sent": "delivered"}
    alerts._state_save({"demo": {"open": {"code-index:demo": was}}})
    monkeypatch.setattr(status, "_probes", PROBES)
    monkeypatch.setattr(cbm, "installed", lambda *a: True)   # another backend: no index stack is no error
    with monkeypatch.context() as m:
        _dead(m, far, says_no)
        assert "gitnexus" not in stacks.load() and [w.split(":")[0] for w in stacks.unreached()] == ["far"]
        doc = _kept(p, phone, "code-index:demo", "code-index", "far: ")
        assert "stack" not in doc["unread"]   # every other stack was read
    assert stacks.unreached() == [] and "gitnexus" in stacks.load() and codeindex.load()[0] is not None
    far.rename(tmp_path / "elsewhere")
    assert stacks.unreached() == [] and stacks.uncloned() == ["far"]   # gone, and surely so


# --- 4. the sampler, the items free to start ---

def test_a_record_of_the_installed_tasks_cut_short_keeps_the_sampler_s_alert(tmp_path, monkeypatch, phone):
    p = _project(tmp_path, monkeypatch)
    (tmp_path / "projects.yaml").write_text((tmp_path / "projects.yaml").read_text(encoding="utf-8")
                                            + "  schedules: {machine-sampler: {command: sample --tick, every: 1m}}\n",
                                            encoding="utf-8")
    p = projects.load()["demo"]
    was = {"level": "warn", "message": "m", "source": "sampler", "sent": "delivered"}
    alerts._state_save({"demo": {"open": {"sampler:silent": was}}})
    f = schedule.record_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text('{"machine-sampler": {"where"', encoding="utf-8")
    _kept(p, phone, "sampler:silent", "sampler", "cannot be read")
    f.write_text("{}", encoding="utf-8")   # not installed: nothing is silent
    _closed(p, phone, "sampler:silent")


# --- 5. branches that decide ---

def test_an_absent_repo_is_said_by_each_project_that_has_it(tmp_path, monkeypatch):
    """No one can read it, so no one carries it: each keeps the alert it holds."""
    for name, real in ROWS.items():
        monkeypatch.setattr(alerts, name, real)
    gone = tmp_path / "gone"
    lab, demo = (projects.Project(name=n, root=tmp_path / n, repos=[gone.as_posix()]) for n in ("lab", "demo"))
    scope = alerts.Checkouts(owners={alerts._ckey(gone): "lab"})
    assert [[r["error"] for r in alerts.checkout_rows(p, scope)] for p in (demo, lab)] == [[alerts.ABSENT]] * 2


def test_an_alert_found_again_is_the_one_found_not_the_one_kept(tmp_path, monkeypatch, phone):
    """An unread source may still find a part: the level and the text are this run's."""
    gaps = alertgaps.Gaps()
    gaps.add("stack", "x")
    last = {k: {"level": "error", "message": "old", "source": "stack"} for k in ("stack:web", "stack:db")}
    assert [a.key for a in gaps.kept("demo", last, {"stack:web"})] == ["stack:db"]


def test_quick_judges_a_task_the_ledger_proves_and_keeps_one_the_scheduler_alone_knows(tmp_path, monkeypatch, clock, phone):
    p = _project(tmp_path, monkeypatch, "scheduler: ['\\demo']\ntasks:\n  copy: {every: 1h, ledger: copy*}\n"
                                        "  rec: {running: true}")
    monkeypatch.setattr(alerts, "read_scheduler", lambda cfgs: {"rows": [
        {"name": "snap", "folder": "\\demo\\", "state": "Ready", "last_result": 0, "triggers": EVERY_15,
         "last_run": "2026-11-03T07:59:00Z"}]})
    timing.write_event(timing.make_event("copy", START - 540 * MINUTE, START - 540 * MINUTE, 1, 0, project="demo",
                                         version="x"))
    _pass(p)
    assert _open(p) == {"task:copy:missed", "task:rec:stopped"}
    timing.write_event(timing.make_event("copy", START, START + MINUTE, 60, 0, project="demo", version="x"))
    clock.now += 2 * MINUTE
    _, lines = _pass(p, quick=True)
    assert _resolved(lines) == {"task:copy:missed"} and _open(p) == {"task:rec:stopped"}


def test_the_command_still_runs_a_pass(tmp_path, monkeypatch, phone, capsys):
    from brain import tidy
    p = _project(tmp_path, monkeypatch)
    monkeypatch.setattr(tidy, "hygiene_refresh", lambda scope: [])
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    alerts.emit("demo", "k:x", "warn", "x", at=START)
    assert cli.main(["alerts", "--project", "demo", "--notify"]) == 0
    assert "demo: warn k:x: delivered" in capsys.readouterr().out and _open(p) == {"k:x"}

