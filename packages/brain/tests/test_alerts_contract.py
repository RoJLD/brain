"""docs/alerts.md, what another alerting tool reads and leaves: its examples are the documents this engine writes and
reads (the alert events, the open alerts, the state and the history of a pass)."""

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from brain import alerts, projects, schedule, schema

DOC = Path(__file__).resolve().parents[1] / "docs" / "alerts.md"
NOW = datetime(2026, 12, 20, 8, 30, tzinfo=timezone.utc)


def _examples() -> list[str]:
    return re.findall(r"```json\n(.+?)```", DOC.read_text(encoding="utf-8"), re.S)


def test_the_events_of_the_page_follow_the_schema_and_fold_as_it_says():
    events = [json.loads(line) for line in _examples()[0].splitlines()]
    assert [schema.validate("event", ev, schema.STRICT) for ev in events] == [([], [])] * 2
    cfg = alerts.Config(project="lab")
    (found,) = alerts.event_alerts(cfg, events[:1], NOW)
    assert found.to_json() == json.loads(_examples()[1])["projects"][0]["alerts"][0]
    assert alerts.event_alerts(cfg, events, NOW) == []


def test_the_state_a_pass_leaves_is_the_pages(tmp_path, monkeypatch):
    monkeypatch.setenv("BRAIN_HOME", str(tmp_path / "home"))
    want = json.loads(_examples()[2])
    row = json.loads(_examples()[1])["projects"][0]
    root = tmp_path / "lab"
    root.mkdir()
    alerts.notify_pass({"projects": [row], "quick": False}, {"lab": projects.Project(name="lab", root=root)}, now=NOW)
    left = json.loads((tmp_path / "home" / "alerts" / "state.json").read_text(encoding="utf-8"))
    assert set(left) == set(want) and set(left["_pass"]) == set(want["_pass"])
    assert set(left["lab"]) == set(want["lab"])
    (key, was), = want["lab"]["open"].items()
    assert set(left["lab"]["open"][key]) == set(was) and left["lab"]["open"][key]["since"] == was["since"]
    (history,) = (tmp_path / "home" / "alerts").glob("alert-*.jsonl")
    assert [schema.validate("event", json.loads(x), schema.STRICT) for x in history.read_text(encoding="utf-8")
            .splitlines()] == [([], [])]


def test_a_state_left_by_another_tool_is_read(tmp_path, monkeypatch):
    monkeypatch.setenv("BRAIN_HOME", str(tmp_path))
    (tmp_path / "alerts").mkdir()
    (tmp_path / "alerts" / "state.json").write_text(_examples()[2], encoding="utf-8")
    assert schedule.last_pass() == json.loads(_examples()[2])["_pass"]
    assert alerts.state_load()["lab"]["last_pass"] == "2026-12-20T08:30:00Z"
