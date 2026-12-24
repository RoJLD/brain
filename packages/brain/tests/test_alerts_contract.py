"""docs/alerts.md, what another alerting tool reads and leaves: its examples are the documents this engine writes and
reads (the alert events, the open alerts, the state and the history of a pass), and what it tells a replacement to do
is what the engine does (the error events, the messages that wait, the schedules)."""

import inspect
import json
import re
import textwrap
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from brain import alerts, outbox, projects, schedule, schema

DOC = Path(__file__).resolve().parents[1] / "docs" / "alerts.md"
NOW = datetime(2026, 12, 20, 8, 30, tzinfo=timezone.utc)
LAB = alerts.Config(project="lab")


def _examples() -> list[str]:
    return re.findall(r"```json\n(.+?)```", DOC.read_text(encoding="utf-8"), re.S)


def _events() -> list[dict]:
    return [json.loads(line) for line in _examples()[0].splitlines()]


def _said(text: str) -> None:
    """The page says it, whatever its line breaks."""
    assert " ".join(text.split()) in " ".join(DOC.read_text(encoding="utf-8").split())


def _write(path: Path, *events: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    monkeypatch.setenv("BRAIN_HOME", str(tmp_path / "home"))
    return tmp_path / "home"


# --- section 1: the events ---

def test_the_events_of_the_page_follow_the_schema_and_fold_as_it_says():
    events = _events()
    assert [schema.validate("event", ev, schema.STRICT) for ev in events] == [([], [])] * 2
    (found,) = alerts.event_alerts(LAB, events[:1], NOW)
    assert found.to_json() == json.loads(_examples()[1])["projects"][0]["alerts"][0]
    assert alerts.event_alerts(LAB, events, NOW) == []


@pytest.mark.parametrize("key", ["v", "kind", "at", "host", "task", "key", "severity", "state"])
def test_the_keys_the_page_says_required_are(key):
    ev = _events()[0]
    del ev[key]
    assert schema.validate("event", ev, schema.STRICT)[0]


def test_one_list_of_keys_for_the_three_kinds():
    ev = _events()[0]
    assert schema.validate("event", {**ev, "exit": 0, "log": "x.log"}, schema.STRICT) == ([], [])   # another kind's keys
    assert schema.validate("event", {**ev, "colour": "red"}, schema.STRICT) != ([], [])             # in no list


def test_the_latest_at_decides_whatever_the_file(home, tmp_path):
    opened, resolved = _events()
    _write(home / "ledger" / "alert-2026-12.jsonl", resolved)      # read first, though it is the newer one
    _write(tmp_path / "own" / "watch.jsonl", opened)
    now = NOW + timedelta(hours=1)
    read = alerts.read_events("lab", [tmp_path / "own"], now)
    assert [e["state"] for e in read] == ["open", "resolved"] and alerts.event_alerts(LAB, read, now) == []


def test_at_the_same_at_the_project_s_own_files_decide(home, tmp_path):
    opened, resolved = _events()
    _write(home / "ledger" / "alert-2026-12.jsonl", opened)
    _write(tmp_path / "own" / "watch.jsonl", {**resolved, "at": opened["at"]})
    assert alerts.event_alerts(LAB, alerts.read_events("lab", [tmp_path / "own"], NOW), NOW) == []


def test_which_files_are_read(home, tmp_path):
    """The ledger: two months. A folder: its subfolders, `*.jsonl` alone, whatever the month. A file: whatever its name."""
    ev, own = _events()[0], tmp_path / "own"
    at = {"nov": "2026-11-02T08:00:00Z", "oct": "2026-10-02T08:00:00Z"}
    _write(home / "ledger" / "alert-2026-11.jsonl", {**ev, "key": "ledger-nov", "at": at["nov"]})
    _write(home / "ledger" / "alert-2026-10.jsonl", {**ev, "key": "ledger-oct", "at": at["oct"]})
    _write(own / "deep" / "old.jsonl", {**ev, "key": "own-oct", "at": at["oct"]})
    _write(own / "notes.txt", {**ev, "key": "own-txt"})
    _write(tmp_path / "named.txt", {**ev, "key": "named"})
    read = alerts.read_events("lab", [own, tmp_path / "named.txt", tmp_path / "missing"], NOW)
    assert {e["key"] for e in read} == {"ledger-nov", "own-oct", "named"}


def test_a_reader_keeps_a_line_with_a_key_it_does_not_know_and_skips_what_it_cannot_read(home):
    ev = _events()[0]
    _write(home / "ledger" / "alert-2026-12.jsonl", {**ev, "colour": "red"}, {**ev, "key": "no-at", "at": "soon"})
    with (home / "ledger" / "alert-2026-12.jsonl").open("a", encoding="utf-8") as f:
        f.write("not json\n")
    assert [a.key for a in alerts.event_alerts(LAB, alerts.read_events("lab", [], NOW), NOW)] == ["freshness:prices"]


def test_levels_events_replaces_the_severity_and_the_event_s_own_source_is_no_source():
    cfg = alerts.Config(project="lab", levels={"events": "critical"})
    assert alerts.event_alerts(cfg, _events()[:1], NOW)[0].level == "critical"
    assert "events" in alerts.SOURCES and _events()[0]["source"] not in alerts.SOURCES


def test_an_event_without_its_project_is_shown_nowhere(home):
    ev = _events()[0]
    del ev["project"]
    assert schema.validate("event", ev, schema.STRICT) == ([], [])   # optional in the schema
    _write(home / "ledger" / "alert-2026-12.jsonl", ev)
    assert alerts.read_events("lab", [], NOW) == []


def test_an_error_event_opens_an_alert_until_a_day_or_a_good_run(home):
    error = {"v": 1, "kind": "error", "at": "2026-12-20T08:00:00Z", "host": "workstation", "project": "lab",
             "task": "nightly-copy", "code": 7, "severity": "error"}
    run = {"v": 1, "kind": "exec", "at": "2026-12-20T08:10:00Z", "host": "workstation", "project": "lab",
           "task": "nightly-copy", "start": "2026-12-20T08:09:00Z", "end": "2026-12-20T08:10:00Z", "duration_s": 60}

    def found(now=NOW):
        return [(a.key, a.level) for a in alerts.event_alerts(LAB, alerts.read_events("lab", [], now), now)]

    _write(home / "ledger" / "error-2026-12.jsonl", error)
    assert found() == [("error:nightly-copy:7", "error")]
    day = datetime(2026, 12, 21, 8, 0, tzinfo=timezone.utc)
    assert found(day) and not found(day + timedelta(seconds=1))
    _write(home / "ledger" / "exec-2026-12.jsonl", {**run, "exit": 1})
    assert found()
    _write(home / "ledger" / "exec-2026-12.jsonl", {**run, "exit": 0})
    assert not found()


def test_a_task_with_a_space_gives_a_key_the_history_takes_and_a_second_pass_sends_nothing(home, tmp_path, monkeypatch):
    """The key kept the space, the schema refused the history's event, and each pass sent the alert again."""
    sent = []
    monkeypatch.setattr(alerts, "_send", lambda *a, **k: sent.append(a) or "delivered")
    error = {"v": 1, "kind": "error", "at": "2026-12-20T08:00:00Z", "host": "workstation", "project": "lab",
             "task": "cycle  L4", "code": 7, "severity": "error", "details": "no data"}
    (a,) = alerts.event_alerts(LAB, [error], NOW)
    assert (a.key, a.message) == ("error:cycle-L4:7", "cycle  L4: error 7: no data")
    data = {"projects": [{"project": "lab", "found": True, "alerts": [a.to_json()]}], "quick": False}
    for _ in range(2):
        alerts.notify_pass(data, {"lab": projects.Project(name="lab", root=tmp_path)}, now=NOW)
    assert len(sent) == 1 and list(alerts.state_load()["lab"]["open"]) == ["error:cycle-L4:7"]


def test_an_event_s_key_is_folded_as_it_is_kept_and_a_blank_one_is_skipped():
    """A project's own file is not validated when it is read: a key with spaces there would stop the pass too."""
    opened, resolved = _events()
    assert alerts.event_alerts(LAB, [{**opened, "key": "two  words"}, {**resolved, "key": "two words"}], NOW) == []
    assert [a.key for a in alerts.event_alerts(LAB, [{**opened, "key": " two words"}], NOW)] == ["two-words"]
    assert alerts.event_alerts(LAB, [{**opened, "key": "  "}, {**opened, "key": ""}], NOW) == []


def test_a_key_is_never_longer_than_the_schema_takes():
    a = alerts.Alert("lab", "error:" + "x" * 300, "error", "events", "x", "x")
    assert len(a.key) == schema.load("event")["properties"]["key"]["maxLength"]


# --- section 4: the pass ---

def _pass(tmp_path) -> None:
    """A pass over the page's open alert."""
    row = json.loads(_examples()[1])["projects"][0]
    root = tmp_path / "lab"
    root.mkdir()
    alerts.notify_pass({"projects": [row], "quick": False}, {"lab": projects.Project(name="lab", root=root)}, now=NOW)


def test_the_state_and_the_history_a_pass_leaves_are_the_pages(home, tmp_path, monkeypatch):
    want = json.loads(_examples()[2])
    monkeypatch.setattr(alerts, "_send", lambda *a, **k: "delivered")
    monkeypatch.setattr(alerts.socket, "gethostname", lambda: "workstation")
    monkeypatch.setattr(schedule, "clock", lambda: want["_pass"]["clock"])
    _pass(tmp_path)
    assert json.loads((home / "alerts" / "state.json").read_text(encoding="utf-8")) == want
    (history,) = (home / "alerts").glob("alert-*.jsonl")
    assert history.name == "alert-2026-12.jsonl"
    (change,) = [json.loads(x) for x in history.read_text(encoding="utf-8").splitlines()]
    assert schema.validate("event", change, schema.STRICT) == ([], [])
    assert {k: change[k] for k in ("key", "severity", "state", "project", "task")} == {
        "key": "freshness:prices", "severity": "warn", "state": "open", "project": "lab", "task": "nightly-copy"}


def test_the_clock_of_a_pass_is_in_seconds():
    c = schedule.clock()
    now = datetime.now(timezone.utc).timestamp()
    if c:   # {} where it cannot be read, as the page says
        assert set(c) == {"boot", "awake"} and 1.6e9 < c["boot"] <= now + 5 and 0 <= c["awake"] <= now - c["boot"] + 5


def test_a_pass_sends_what_waits_the_quiet_first_and_the_outbox_last(home, tmp_path, monkeypatch):
    order = []
    monkeypatch.setattr(alerts.quiet, "release", lambda *a, **k: order.append("quiet") or [])
    monkeypatch.setattr(alerts, "_send", lambda *a, **k: order.append("alert") or "delivered")
    monkeypatch.setattr(alerts.notify, "replay", lambda *a, **k: order.append("outbox") or [])
    _pass(tmp_path)
    assert order == ["quiet", "alert", "outbox"]


def test_the_outbox_s_limits_are_the_pages():
    _said(f"the wait doubles up to {outbox.CAP_S / 3600:g} hours, and after {outbox.MAX_TRIES} tries or "
          f"{outbox.MAX_AGE.days} days the pass gives the message up")


def test_a_state_left_by_another_tool_is_read(home):
    (home / "alerts").mkdir(parents=True)
    (home / "alerts" / "state.json").write_text(_examples()[2], encoding="utf-8")
    assert schedule.last_pass() == json.loads(_examples()[2])["_pass"]
    assert alerts.state_load()["lab"]["last_pass"] == "2026-12-20T08:30:00Z"


def test_a_state_whose_keys_hold_spaces_is_read_with_clean_ones(home, tmp_path, monkeypatch):
    """Another tool's, or an engine's before the keys were cleaned: the alert is the same one, and closing it is written."""
    was = {"level": "error", "since": "2026-12-20T08:00:00Z", "message": "cycle L4: error 7", "source": "events",
           "subject": "cycle L4", "sent": "delivered"}
    (home / "alerts").mkdir(parents=True)
    (home / "alerts" / "state.json").write_text(json.dumps({"lab": {"open": {"error:cycle L4:7": was, "  ": was}}}),
                                                encoding="utf-8")
    sent = []
    monkeypatch.setattr(alerts, "_send", lambda *a, **k: sent.append(a[4]) or "delivered")
    a = alerts.Alert("lab", "error:cycle L4:7", "error", "events", "cycle L4", "cycle L4: error 7").to_json()
    reg = {"lab": projects.Project(name="lab", root=tmp_path)}
    alerts.notify_pass({"projects": [{"project": "lab", "found": True, "alerts": [a]}], "quick": False}, reg, now=NOW)
    assert sent == [] and list(alerts.state_load()["lab"]["open"]) == ["error:cycle-L4:7"]
    alerts.notify_pass({"projects": [{"project": "lab", "found": True, "alerts": []}], "quick": False}, reg, now=NOW)
    assert sent == ["resolved: cycle L4: error 7"] and alerts.state_load()["lab"]["open"] == {}


def test_a_checkout_that_cannot_be_read_keeps_its_alert_when_its_name_holds_a_space():
    was = {"checkout:My-Repo": {"level": "warn", "message": "2 modified files", "since": "2026-12-20T08:00:00Z"}}
    (a,) = alerts.checkout_alerts(LAB, [{"repo": "My Repo", "path": "x", "error": "slow"}], {}, was)
    assert (a.key, a.level, a.message) == ("checkout:My-Repo", "warn", "2 modified files")


# --- section 6: the replacement ---

def _schedule(tmp_path, command: str) -> schedule.Schedule:
    p = projects.Project(name="lab", root=tmp_path, schedules={"mine": {"command": command, "every": "15m"}})
    (s,) = schedule.parse(p)
    return s


def test_a_schedule_runs_a_command_of_brain_and_timed_runs_another_tool(tmp_path):
    _said("`my-alerter --all` would be installed as `brain my-alerter --all`")
    wrong = _schedule(tmp_path, "my-alerter --all")
    assert schedule._argv(wrong, Path("python"))[1:] == ["-I", "-m", "brain", "my-alerter", "--all"]
    _said("declare `timed --project P --task my-alerter -- my-alerter --all`")
    right = _schedule(tmp_path, "timed --project P --task my-alerter -- my-alerter --all")
    assert schedule._argv(right, Path("python"))[4:] == ["timed", "--project", "P", "--task", "my-alerter", "--",
                                                         "my-alerter", "--all"]


def test_the_dead_man_knows_the_pass_by_its_command_alone(tmp_path):
    assert schedule.is_alerts_pass(_schedule(tmp_path, "alerts --all --notify"))
    assert not schedule.is_alerts_pass(_schedule(tmp_path, "alerts --all"))
    assert not schedule.is_alerts_pass(_schedule(tmp_path, "timed --project P --task my-alerter -- my-alerter --all"))


def test_the_page_s_call_for_the_outbox_runs_as_written(home, monkeypatch, capsys):
    (call,) = re.findall(r"```python\n(.+?)```", DOC.read_text(encoding="utf-8"), re.S)
    with monkeypatch.context() as m:
        m.setattr(projects, "load", lambda root=None: {})
        m.setattr(alerts.notify, "replay", lambda registry: [f"outbox: {len(registry)} project(s)"])
        exec(textwrap.dedent(call), {})
    assert capsys.readouterr().out == "outbox: 0 project(s)\n"
    inspect.signature(alerts.notify.replay).bind({})   # the real one takes the registry alone
