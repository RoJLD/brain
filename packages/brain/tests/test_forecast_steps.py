"""wi-brain-engine-debt, batch 8: brain.forecast split by its steps (brain.forecast_settings, forecast_inputs,
forecast_sim, forecast_summary, forecast_text), the behaviour unchanged. brain.forecast keeps every name as the same
object; the steps' catch-up tests check what the method promises (spec-brain-psychohistory §4.1: the gates' own
stream, an open row's fields, the capacity shared by messages, the inflow of a store written another way)."""

from datetime import date, datetime

import test_forecast
from brain import cost, forecast, forecast_inputs, forecast_settings, forecast_sim, forecast_summary, forecast_text
from test_forecast import NOW, ledger, model, row, rows

project = test_forecast.project   # the forecast's store and ledger fixture


def test_brain_forecast_keeps_every_name_as_the_same_object():
    for name in forecast.__all__:
        assert hasattr(forecast, name), name
    assert forecast.gather is forecast_inputs.gather and forecast.flow is forecast_inputs.flow
    assert forecast.simulate is forecast_sim.simulate and forecast._schedule is forecast_sim._schedule
    assert forecast.summarize is forecast_summary.summarize and forecast.quota_pace is forecast_summary.quota_pace
    assert forecast.render is forecast_text.render and forecast.critical_lines is forecast_text.critical_lines
    assert forecast.ForecastError is forecast_settings.ForecastError and forecast.RUNS == forecast_settings.RUNS
    assert forecast.settings() == forecast_settings.settings()


def test_a_gate_on_one_item_leaves_every_items_hours_as_drawn():
    # the gates draw from their own stream: a gate or an action added leaves the other draws as they were
    m = model(n=3)
    before = {i["id"]: i["hours"] for i in forecast.run(m, 120)["items"]}
    m["items"][2]["gates"] = [{"label": "hardware gpu", "kind": "hardware", "lo": 3, "hi": 9}]
    m["items"][1]["action"] = ["ddr-arm"]
    m["action_delays_h"] = [24.0, 72.0]
    after = forecast.run(m, 120)
    assert {i["id"]: i["hours"] for i in after["items"]} == before
    days = {i["id"]: i["days"] for i in after["items"]}
    assert days["wi-2"]["p10"] >= 3 and days["wi-1"]["p10"] >= 1


DOING = """
- {id: wi-doing, type: WorkItem, status: doing, title: "Build doing", props: {priority: P1, theme: "3.9",
   order: soon, due: "next week", gate: [{kind: calendar, days: 4, from: wi-p1}, {kind: hardware, machine: gpu}]}}
- {id: wi-due, type: WorkItem, status: todo, title: "Build due", props: {priority: P2, theme: "3.9", order: 2,
   due: "2027-01-15"}}
"""


def test_gather_completes_an_open_row_and_leaves_a_deferred_one_bare(project):
    with (project.stores[0] / "nodes" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write(DOING)
    led = ledger(project)
    it = cost.Item("wi-doing", "demo", "Build doing", "doing", "", "", "build", {})
    it.sessions = [(rows()[1], 0.5)]   # half of a 2 h session
    led.items["wi-doing"] = it
    m = forecast.gather(project, led, NOW)
    rows_ = {i["id"]: i for i in m["items"]}
    doing, due = rows_["wi-doing"], rows_["wi-due"]
    assert doing["spent_h"] == 1.0 and doing["order"] is None and doing["due"] == ""
    assert "wi-p1" in doing["deps"]   # a calendar counted from an item's end is a dependency
    assert doing["why"] and doing["why"] == next(g["undated"] for g in doing["gates"] if g.get("undated"))
    assert due["spent_h"] == 0.0 and due["order"] == 2 and due["due"] == "2027-01-15" and due["why"] == ""
    assert due["score"] > 0
    ice = next(i for i in m["deferred"] if i["id"] == "wi-ice")
    assert set(ice) == {"id", "title", "status", "priority", "proposed", "milestone", "wave", "parents", "class",
                        "basis", "n", "hours", "usd"}


def test_capacity_shares_a_sessions_hours_evenly_without_messages_and_lanes_need_an_open_span():
    r = dict(row("s", "2026-11-01", ["wi-h1"], 4.0), served=["wi-h1"])
    r["days"] = {"2026-11-01": {"messages": 0}, "2026-11-02": {"messages": 0}}
    cap = forecast.capacity([r], date(2026, 11, 1), date(2026, 11, 2))
    by = {d["day"]: d for d in cap["days"]}
    assert by["2026-11-01"] == {"day": "2026-11-01", "hours": 2.0, "lanes": 1}
    assert by["2026-11-02"] == {"day": "2026-11-02", "hours": 2.0, "lanes": 0}   # open only on the first day


def test_the_inflow_of_a_store_written_another_way_comes_from_the_timeline(make_repo):
    nodes = "notes/graph/nodes/work.yaml"
    repo = make_repo("r", {nodes: "- id: wi-a\n  type: WorkItem\n  status: todo\n  title: A\n"},
                     date="2026-10-31T12:00:00Z")
    make_repo.commit(repo, {nodes: "- id: wi-a\n  type: WorkItem\n  status: done\n  title: A\n"
                                   "- id: wi-b\n  type: WorkItem\n  status: todo\n  title: B\n"},
                     date="2026-11-01T12:00:00Z")
    fl = forecast.flow(repo / "notes" / "graph", datetime(2026, 11, 2).date())
    assert fl["days"] == 3 and fl["created"] == 2 and fl["closed"] == 1 and fl["growing"] is True
