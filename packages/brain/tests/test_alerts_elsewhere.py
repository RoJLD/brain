"""A declared task is judged on the machines its schedule runs on (wi-brain-alerts-tasks-machines), and a code index far
behind its branch is a warn (wi-brain-code-index-refresh)."""

import json
from datetime import timedelta

import pytest
from brain import alerts, codeindex, schedule, schedview, timing
from test_alerts import EVERY_15, NOTIFY, NOW, _keys, _pass, _project, _row
from test_notify import Fake

CANARY = "tasks:\n  canary: {missed: 1}"
KEY = "task:canary:unproven"


@pytest.fixture(autouse=True)
def here(monkeypatch):
    monkeypatch.setattr(alerts, "_now", lambda: NOW)
    monkeypatch.setenv("BRAIN_MACHINE", "Desk")   # a schedule's machines are read in lowercase, as this name is


@pytest.fixture
def phone(monkeypatch):
    """The notifications, kept by a fake: none leaves."""
    f = Fake()
    monkeypatch.setattr(alerts.notify, "_post_json", f.post)
    monkeypatch.delenv("BRAIN_NOTIFY", raising=False)
    return f


def _scheduled(tmp_path, monkeypatch, entry, alerts_entry=CANARY, notify_entry=""):
    """demo, its task ``canary`` alerted on, and ``entry`` its ``schedules:`` (a mapping's text, or a file's name)."""
    p = _project(tmp_path, monkeypatch, alerts_entry, notify_entry)
    p.schedules = entry
    return p


def _canary(**kw):
    return {"canary": {"command": "vault canary", "at": "07:30", **kw}}


# --- the machines of a task's schedule ---

@pytest.mark.parametrize("schedules, judged", [
    (_canary(machines=["server"]), False),               # declared for another machine
    (_canary(machines="server"), False),                 # one name, as the schedules take it
    (_canary(machines=["server", "DESK"]), True),        # this one among them
    (_canary(), True),                                   # every machine
    (_canary(enabled=False), True),                      # off everywhere is not « elsewhere »: said as before
    (_canary(enabled=False, machines=["server"]), False),
    (None, True),                                        # no schedule
    ({"other": {"command": "x", "at": "07:30", "machines": ["server"]}}, True),   # another task's
])
def test_a_task_is_left_out_only_when_its_schedule_names_other_machines(tmp_path, monkeypatch, schedules, judged):
    p = _scheduled(tmp_path, monkeypatch, schedules)
    assert _keys(alerts.of_project(p)) == ({KEY: "warn"} if judged else {})


def test_a_machine_that_runs_no_schedule_still_judges_a_task_declared_for_it(tmp_path, monkeypatch):
    """``Schedule.here`` is no there too: nothing says the task runs elsewhere."""
    monkeypatch.setattr(schedule, "_off_of", lambda p: frozenset({"desk"}))
    p = _scheduled(tmp_path, monkeypatch, _canary(machines=["desk"]))
    assert not schedule.parse(p)[0].here("desk")
    assert _keys(alerts.of_project(p)) == {KEY: "warn"}


@pytest.mark.parametrize("broken", [
    {**_canary(machines=["server"]), "bad": {"command": "x"}},   # another entry says no time
    _canary(machines=["server"], evry="1h"),
    "schedules.yaml",                                            # a file that is not there
])
def test_schedules_that_cannot_be_read_leave_no_task_out(tmp_path, monkeypatch, broken):
    p = _scheduled(tmp_path, monkeypatch, broken)
    with pytest.raises(schedule.ScheduleError):
        schedule.parse(p)
    assert _keys(alerts.of_project(p)) == {KEY: "warn"}


def test_old_runs_of_a_task_moved_to_another_machine_do_not_ring_here(tmp_path, monkeypatch):
    entry = "tasks:\n  canary: {every: 1d, ledger: 'canary*'}"
    t0 = NOW - timedelta(days=9)
    timing.write_event(timing.make_event("canary", t0, t0, 0, 0, project="demo", version="abc"))
    assert _keys(alerts.of_project(_scheduled(tmp_path, monkeypatch, None, entry))) == {"task:canary:missed": "error"}
    assert alerts.of_project(_scheduled(tmp_path, monkeypatch, _canary(machines=["server"]), entry)) == []


def test_a_task_the_scheduler_of_this_machine_holds_is_judged(tmp_path, monkeypatch):
    """Installed here by hand, or left by an old declaration: its runs are this machine's to say."""
    entry = "scheduler: ['\\demo']\ntasks:\n  canary: {missed: 9}"   # its own settings, not a default task's
    p = _scheduled(tmp_path, monkeypatch, _canary(machines=["server"]), entry)
    late = {"rows": [_row("canary", NOW - timedelta(hours=1), triggers=EVERY_15)]}
    assert _keys(alerts.of_project(p, sched=late)) == {"task:canary:missed": "info"}
    assert alerts.of_project(p, sched={"rows": []}) == []
    elsewhere = {"rows": [_row("canary", NOW - timedelta(hours=1), folder="\\other\\")]}   # another project's folder
    assert alerts.of_project(p, sched=elsewhere) == []


def test_an_alert_open_before_closes_once(tmp_path, monkeypatch, phone):
    p = _scheduled(tmp_path, monkeypatch, None, CANARY, NOTIFY)
    _pass(p)
    assert KEY in alerts.state_load()["demo"]["open"]
    p.schedules = _canary(machines=["server"])
    _, lines = _pass(p)
    assert sum(f"resolved {KEY}" in ln for ln in lines) == 1 and alerts.state_load()["demo"]["open"] == {}
    assert not any(KEY in ln for ln in _pass(p)[1])


def test_a_scheduler_that_cannot_be_read_closes_nothing(tmp_path, monkeypatch):
    """Whether it holds the task here is not known then."""
    p = _scheduled(tmp_path, monkeypatch, _canary(machines=["server"]), "scheduler: ['\\demo']\n" + CANARY)
    was = {KEY: {"level": "warn", "message": "canary: no run proven yet", "source": "ledger", "subject": "canary"}}
    found = alerts.of_project(p, sched={"error": "access denied"}, last_open=was)
    assert _keys(found) == {"scheduler": "warn", KEY: "warn"}


def test_another_project_s_scheduler_error_rings_nothing_in_one_that_has_no_folder(tmp_path, monkeypatch):
    """The scheduler is read once for every project: its error is nothing to one it was not asked for."""
    p = _scheduled(tmp_path, monkeypatch, _canary(machines=["server"]))
    assert alerts.of_project(p, sched={"error": "access denied"}) == []


def test_a_host_name_written_as_it_is_names_this_machine(tmp_path, monkeypatch):
    """The schedule itself does not match it, and is installed nowhere: the alert is what says so."""
    monkeypatch.setenv("BRAIN_MACHINE", "My_PC.local")
    p = _scheduled(tmp_path, monkeypatch, _canary(machines=["My_PC.local"]))
    assert _keys(alerts.of_project(p)) == {KEY: "warn"}


def test_a_task_still_installed_here_after_it_moved_is_judged(tmp_path, monkeypatch):
    p = _scheduled(tmp_path, monkeypatch, _canary(machines=["server"]))
    schedule._record({"canary": {"system": "x"}})
    assert _keys(alerts.of_project(p)) == {KEY: "warn"}
    schedule._record({})
    assert alerts.of_project(p) == []
    schedule.record_file().write_text("{", encoding="utf-8")   # which tasks are here is not known
    assert _keys(alerts.of_project(p)) == {KEY: "warn"}


def _runs_of(host, tmp_path, *runs, task="canary"):
    """The project's own event file, one two machines share, with ``host``'s runs: (age, exit)."""
    lines = [json.dumps({"v": 1, "kind": "exec", "project": "demo", "task": task, "host": host, "exit": code,
                         "start": alerts._iso(NOW - age), "at": alerts._iso(NOW - age)}) for age, code in runs]
    (tmp_path / "shared.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


SHARED = "tasks:\n  canary: {every: 1d, ledger: 'canary*'}\nevents: [../shared.jsonl]"
HOUR, DAYS_9 = timedelta(hours=1), timedelta(days=9)


@pytest.mark.parametrize("run, rings", [((HOUR, 0), {}), ((DAYS_9, 0), {"task:canary:missed": "error"}),
                                        ((HOUR, 3), {"task:canary:result": "error"})])
def test_a_task_whose_runs_elsewhere_are_read_here_is_still_watched(tmp_path, monkeypatch, run, rings):
    """The other machine cannot say that it is dead: this one, which reads its runs, can."""
    p = _scheduled(tmp_path, monkeypatch, _canary(machines=["server"]), SHARED)
    _runs_of("server", tmp_path, run)
    assert _keys(alerts.of_project(p)) == rings
    _runs_of(timing.host(), tmp_path, run)   # this machine's own, from before the task moved
    assert alerts.of_project(p) == []
    _runs_of("server", tmp_path, run, task="other")   # another task's say nothing of this one
    assert alerts.of_project(p) == []


def test_a_task_no_run_proves_is_left_out_whatever_the_event_files(tmp_path, monkeypatch):
    p = _scheduled(tmp_path, monkeypatch, _canary(machines=["server"]), CANARY + "\nevents: [gone]")
    assert not any(k.startswith("task:") for k in _keys(alerts.of_project(p)))


def test_a_shared_folder_that_is_empty_leaves_an_alert_open(tmp_path, monkeypatch, phone):
    """A share that is not mounted: its folder is there, and holds nothing. The last word is not « resolved »."""
    share = tmp_path / "share"
    share.mkdir()
    p = _scheduled(tmp_path, monkeypatch, _canary(machines=["server"]), SHARED, NOTIFY)
    p.alerts["events"] = ["../share"]
    _runs_of("server", share, (DAYS_9, 0))
    _pass(p)
    assert "task:canary:missed" in alerts.state_load()["demo"]["open"]
    (share / "shared.jsonl").unlink()
    _pass(p)
    assert set(alerts.state_load()["demo"]["open"]) & {KEY, "task:canary:missed"}


def test_a_shared_path_away_for_a_pass_resolves_nothing(tmp_path, monkeypatch, phone):
    """Whether the other machine's runs are there is not known then: its dead task is not said to be well. (What else
    rings while a path is missing is another rule's.)"""
    p = _scheduled(tmp_path, monkeypatch, _canary(machines=["server"]), SHARED, NOTIFY)
    _runs_of("server", tmp_path, (DAYS_9, 0))
    _pass(p)
    assert "canary: 8 passes missed" in phone.posts[0][1]["message"]
    (tmp_path / "shared.jsonl").rename(tmp_path / "away.jsonl")
    _, lines = _pass(p)
    assert not any("resolved task:" in ln for ln in lines)
    assert "task:canary:missed" in alerts.state_load()["demo"]["open"]


def test_a_quick_pass_on_windows_judges_a_task_the_scheduler_was_not_asked_about(tmp_path, monkeypatch):
    """It may hold the task here: its open alert is not said resolved."""
    entry = "scheduler: ['\\demo']\ntasks:\n  canary: {every: 1d, ledger: 'canary*'}"
    p = _scheduled(tmp_path, monkeypatch, _canary(machines=["server"]), entry)
    t0 = NOW - HOUR
    timing.write_event(timing.make_event("canary", t0, t0, 0, 3, project="demo", version="abc"))
    held = {"rows": [_row("canary", t0, result=3, triggers=EVERY_15)]}
    monkeypatch.setattr(alerts, "_windows", lambda: True, raising=False)
    for sched in (held, {}):   # {}: --quick, it was not read
        assert _keys(alerts.of_project(p, sched=sched)) == {"task:canary:result": "error"}
    monkeypatch.setattr(alerts, "_windows", lambda: False)
    assert alerts.of_project(p, sched={}) == []   # no Task Scheduler there: nothing was left unread


@pytest.mark.parametrize("names, judged", [
    (["server"], False), (["srever"], True), (["all"], True), (["*"], True), (["srever", "server"], False),
    (["off"], True), (["off", "server"], False), (["off", "srever"], True),
    (["desk", "server"], True)])   # this machine runs none either, and it is named: its task is its own to judge
def test_a_name_that_runs_no_schedule_leaves_no_task_out(tmp_path, monkeypatch, names, judged):
    """config.json's ``hosts`` lists the machines, and those that run no schedule: with a typo, or one of these alone,
    the schedule is installed nowhere, and every machine would leave its task to another."""
    hosts = {"desk": {"schedules": False}, "SERVER": {}, "off": {"schedules": False}}
    (tmp_path / "config.json").write_text(json.dumps({"hosts": hosts}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(tmp_path / "config.json"))
    p = _scheduled(tmp_path, monkeypatch, _canary(machines=names))
    assert _keys(alerts.of_project(p)) == ({KEY: "warn"} if judged else {})


def test_the_list_of_schedules_says_the_machines_of_one_that_is_not_for_this_one(tmp_path, monkeypatch, capsys):
    p = _scheduled(tmp_path, monkeypatch, _canary(machines=["srever", "nas"]))
    assert schedview.list_main({"demo": p}) == 0
    assert "daily at 07:30: not for this machine (machines: srever, nas)\n" in capsys.readouterr().out
    p.schedules = _canary(enabled=False)   # it names none
    assert schedview.list_main({"demo": p}) == 0
    assert "daily at 07:30: not for this machine\n" in capsys.readouterr().out


# --- a code index far behind ---

def _index(p, state, why):
    [a] = alerts.of_project(p, index_rows=[{"repo": "lab", "state": state, "why": why}])
    return a.level


def _behind(n):
    return f"main is {n} commit{'' if n == 1 else 's'} past the index (abc1234)"


def test_a_code_index_far_behind_is_a_warn_and_a_little_behind_is_not(tmp_path, monkeypatch):
    p = _project(tmp_path, monkeypatch)
    far = codeindex.FAR_BEHIND
    assert [codeindex.behind(_behind(n)) for n in (1, 2, far)] == [1, 2, far] and codeindex.behind(None) == 0
    assert [_index(p, "STALE", _behind(n)) for n in (1, far - 1, far, far * 4)] == ["info", "info", "warn", "warn"]
    for why in ("main is moved off the index (abc1234)", "GitNexus's index is at abc1234", ""):   # no count: as before
        assert _index(p, "STALE", why) == "info"
    assert _index(p, "NOT INDEXED", "main@abc1234") == "info" and _index(p, "MISSING", "") == "warn"
    chosen = _project(tmp_path, monkeypatch, "levels: {code-index: error}")
    assert {_index(chosen, "STALE", _behind(n)) for n in (1, far)} == {"error"}
    quiet = _project(tmp_path, monkeypatch, "levels: {code-index: info}")
    assert _index(quiet, "STALE", _behind(far)) == "info"   # a project's own level, below the default too
