"""wi-brain-token-ledger and wi-brain-cost-estimation: the ledger joined to the backlog (brain.cost), brain usage,
brain cost estimate|review|audit, and the cost in brain status, brain digest and the cockpit."""

import json

import pytest

from brain import auditrecord, cli, cockpit, cost, digest, graph, projects, sizing, status, usage, usage_tables

ITEMS = """
- {id: wi-a, type: WorkItem, status: done, title: "Ledger A", props: {theme: "3.9", pr: "engine #7",
   done: "2026-11-01 ok"}}
- {id: wi-b, type: WorkItem, status: done, title: "Ledger B", props: {theme: "3.9", done: "2026-11-01 ok"}}
- {id: wi-c, type: WorkItem, status: done, title: "Ledger C", props: {theme: "3.9", done: "2026-11-01 ok"}}
- {id: wi-d, type: WorkItem, status: done, title: "Fix D", props: {theme: "3.9", done: "2026-11-02 ok"}}
- {id: wi-e, type: WorkItem, status: todo, title: "Ledger E", props: {theme: "3.9"}}
"""


@pytest.fixture
def project(store):
    with (store / "nodes" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write(ITEMS)
    with (store / "edges" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write("- {from: wi-a, to: ms-x, type: part_of}\n- {from: wi-e, to: ms-x, type: part_of}\n")
    root = store.parents[1]
    return projects.Project(name="demo", root=root, stores=[store])


def row(sid, day="2026-11-01", usd=10.0, cls="standard", folder=None, **kw):
    """A ledger row as brain.usage writes it, with what a test does not set at its default."""
    r = {"session_id": sid, "folder": folder or "", "start": f"{day}T10:00:00Z", "end": f"{day}T11:00:00Z",
         "title": "", "branch": "b", "kind": "build", "cost": usd, "active_s": 3600,
         "tokens": {"output": int(usd * 10_000)}, "sub_tokens": {}, "days": {day: {"cost": usd, "messages": 10,
                                                                                    "output": 1000}},
         "brief": {"side": True, "key": sid, "class": cls, "budget": 400_000, "items": [], "chars": 2000},
         "spawned": [], "closed": [], "title_items": [], "prs": [], "context": {"peak": 300_000},
         "phases": {"explore": {"cost": usd * 0.5}, "build": {"cost": usd * 0.5}},
         "signals": {"review_rounds": 1, "merges": 1, "conflicts": 0}, "ngrams": {}, "tools": {}, "commands": {},
         "skills": {}, "start_cost": {"cost": 1.0}}
    r.update(kw)
    return r


def ledger(project, rows):
    for r in rows:
        r["folder"] = r["folder"] or str(project.root)
    return cost.Ledger(rows, [project])


def test_sessions_serve_the_items_they_closed_merged_or_name(project):
    led = ledger(project, [
        row("s1", closed=["wi-b"]),
        row("s2", prs=["acme/engine#7"]),                       # wi-a's PR
        row("s3", title_items=["wi-c"], brief={"side": True, "items": ["wi-b"], "class": "standard"}),
        row("s4", brief={"side": True, "items": ["wi-zz", "wi-d", "wi-b"], "class": "standard"}),  # the first known
        row("s5", spawned=["k1", "k2"], closed=["wi-a"]),               # an orchestrator: coordination
        row("s6", closed=["wi-a", "wi-c"]),                             # shared equally
    ])
    served = {r["session_id"]: r["served"] for r in led.rows}
    assert served == {"s1": ["wi-b"], "s2": ["wi-a"], "s3": ["wi-c"], "s4": ["wi-d"], "s5": [], "s6": ["wi-a", "wi-c"]}
    a = cost.actual(led.items["wi-a"])
    assert a["cost"] == pytest.approx(15.0) and a["sessions"] == 2 and a["milestone"] == "ms-x"
    assert a["class"] == "standard" and a["budget"] == 400_000 and a["done_day"] == "2026-11-01"


def test_report_tables_and_distributions(project):
    seqs = {"git add > git commit > git push": [2, 0.5], "grep > head > sed": [9, 3.0]}
    rows = [row(f"s{i}", usd=float(i), closed=["wi-a"] if i % 2 else ["wi-b"], ngrams=seqs) for i in range(1, 5)]
    rows.append(row("p", spawned=["s1", "s2"], usd=20.0))
    for r in rows[:4]:
        r["brief"]["key"] = r["session_id"]
        r["brief"]["side"] = True
    led = ledger(project, rows)
    rep = cost.report(led, "2026-11-01", "2026-11-02", "summary")
    assert rep["sessions"] == 5 and rep["cost"] == pytest.approx(30.0) and rep["plans"] == ["Pro"]
    items = {r["key"]: r for r in rep["tables"]["item"]}
    assert items["wi-a"]["total"] == pytest.approx(4.0) and items["wi-b"]["total"] == pytest.approx(6.0)
    klass = {r["key"]: r for r in rep["tables"]["class"]}
    assert klass["standard"]["n"] == 5 and klass["standard"]["median"] == pytest.approx(3.0)
    phases = {r["key"]: r["total"] for r in rep["tables"]["phase"]}
    assert phases == {"explore": pytest.approx(15.0), "build": pytest.approx(15.0)}
    seq = rep["tables"]["sequences"]
    assert [s["key"] for s in seq] == ["git add > git commit > git push"]  # reading is not a script candidate
    fam = cost.report(led, "", "", "family")["tables"]["family"]
    assert fam[0]["key"] == "p" and fam[0]["total"] == pytest.approx(23.0)  # p with s1 and s2
    days = cost.report(led, "", "", "day")["tables"]["day"]
    assert days == [pytest.approx(days[0])] and days[0]["key"] == "2026-11-01" and days[0]["sessions"] == 5
    text = "\n".join(cost.render_report(rep))
    assert "By item" in text and "Script candidates" in text and "median" in text


def _run(usd, day, agents, labels, phases):
    return {"cost": usd, "agents": agents, "output": 1000, "tokens": 5000, "start": f"{day}T10:00:00Z",
            "end": f"{day}T11:00:00Z", "days": {day: usd}, "phases": phases, "labels": labels}


def _boss():
    return row("boss", usd=100.0, main_cost=20.0, title="Coordinator: wave", agents={
        "subagents": {"Review lens: tests": {"count": 2, "cost": 10.0}},
        "workflows": {"wf_a": _run(60.0, "2026-11-01", 3, {"impl:x": {"count": 1, "cost": 50.0},
                                                            "lens:x": {"count": 2, "cost": 10.0}},
                                   {"Implement": {"count": 1, "cost": 50.0}, "Review": {"count": 2, "cost": 10.0}}),
                      "wf_old": _run(10.0, "2026-10-20", 1, {"impl:x": {"count": 1, "cost": 10.0}},
                                     {"Implement": {"count": 1, "cost": 10.0}})}})


def test_usage_shows_the_workflow_runs_and_the_agents_apart(project):
    """wi-brain-usage-workflow-agents: whose the cost is, each workflow run, each agent's label."""
    old = row("old", usd=12.0, main_cost=7.0, subagents={"Explore": {"count": 1, "cost": 5.0}})  # scanned before agents
    led = ledger(project, [_boss(), old, row("plain", usd=8.0, main_cost=8.0)])
    rep = cost.report(led, "2026-11-01", "2026-11-02", "summary")
    a = rep["agents"]
    assert a["main"] == pytest.approx(35.0) and a["subagents"] == {"cost": pytest.approx(15.0), "count": 3}
    assert a["workflows"] == {"cost": pytest.approx(70.0), "runs": 1, "agents": 3}  # wf_old is not in the window
    assert [r["key"] for r in rep["tables"]["workflow"]] == ["wf_a"]
    wf = rep["tables"]["workflow"][0]
    assert wf["total"] == 60.0 and wf["agents"] == 3 and wf["session"] == "boss"
    assert wf["phases"] == [["Implement", 1, 50.0], ["Review", 2, 10.0]]
    agents = {r["key"]: r for r in cost.report(led, "2026-11-01", "2026-11-02", "agent")["tables"]["agent"]}
    assert agents["impl:x"]["total"] == pytest.approx(50.0) and agents["impl:x"]["runs"] == 1
    assert agents["Review lens: tests"]["kind"] == "subagent" and agents["lens:x"]["kind"] == "workflow"
    text = "\n".join(cost.render_report(rep))
    assert "whose: main threads $35.00 (29%), subagents $15.00 (12%, 3 agent(s)), workflows $70.00 (58%, 1 run(s), " \
           "3 agent(s))" in text
    assert "By workflow run" in text and "wf_a" in text and "Implement 1 $50.00" in text
    assert "By agent label" in "\n".join(cost.render_report(cost.report(led, "", "", "agent")))
    quiet = cost.report(ledger(project, [row("plain", usd=8.0, main_cost=8.0)]), "", "", "summary")
    assert "workflow" not in quiet["tables"] and "whose:" not in "\n".join(cost.render_report(quiet))


def test_cli_usage_by_workflow_and_agent(project, capsys):
    led = ledger(project, [_boss()])
    rows = {f"p/{r['session_id']}.jsonl": r for r in led.rows}
    for r in rows.values():
        r.pop("project"), r.pop("served")
    usage.save(rows)
    for by, want in (("workflow", "wf_a"), ("agent", "impl:x")):
        assert cli.main(["--root", str(project.root), "usage", "--since", "2026-10-01", "--by", by, "--no-scan"]) == 0
        assert want in capsys.readouterr().out


def _history(project):
    return ledger(project, [
        row("s1", "2026-10-30", usd=10.0, closed=["wi-a"]),
        row("s2", "2026-10-31", usd=20.0, closed=["wi-b"]),
        row("s3", "2026-11-01", usd=30.0, closed=["wi-c"]),
        row("s4", "2026-11-02", usd=90.0, closed=["wi-d"], signals={"review_rounds": 6, "merges": 1, "conflicts": 3},
            phases={"explore": {"cost": 20.0}, "merge": {"cost": 70.0}}),
        row("s5", "2026-11-02", usd=5.0, title_items=["wi-e"], start="2026-11-02T12:00:00Z"),
    ])


def test_estimate_from_the_most_alike_items_and_its_record(project):
    led = _history(project)
    target = cost.target_of(led, "wi-e")
    assert target["class"] == "standard" and target["theme"] == "3.9" and target["milestone"] == "ms-x"
    est = cost.estimate(led, target, "2026-11-02")
    assert est["basis"] == "class+theme" and est["n"] == 4
    assert est["calibration"]["n"] == 3  # wi-b, wi-c, wi-d have items before them
    raw = cost.raw_estimate(cost.history(led), target)
    assert est["cost"]["median"] == pytest.approx(raw["cost"]["median"] * est["calibration"]["factor"])
    text = cost.estimate_text(est)
    back = cost.parse_estimate(text)
    assert back["day"] == "2026-11-02" and back["class"] == "standard" and back["usd"] == pytest.approx(
        round(est["cost"]["median"], 2))
    cost.record(target["store"], "wi-e", "cost_estimate", text)
    node = next(n for n in graph._yaml().safe_load((project.stores[0] / "nodes" / "work.yaml").read_text(
        encoding="utf-8")) if n["id"] == "wi-e")
    assert node["props"]["cost_estimate"] == text
    brief = cost.target_of(led, "Fix the wi-a ledger. **Task class:** strategic. Context budget: 800k")
    assert brief["class"] == "strategic" and brief["budget"] == 800_000 and brief["kind"] == "fix"
    assert brief["theme"] == "3.9"  # from the first item it names
    assert "basis" in "\n".join(cost.render_estimate(cost.estimate(led, brief, "2026-11-02")))


def test_review_explains_the_gap(project):
    led = _history(project)
    rv = cost.review(led, "wi-d")
    assert rv["source"] == "backtest" and rv["estimate"] == pytest.approx(20.0)  # wi-a, wi-b, wi-c: median 20
    assert rv["ratio"] == pytest.approx(4.5) and cost.verdict(rv["ratio"]) == "over"
    assert rv["budget_use"] == pytest.approx(0.75)
    why = "\n".join(rv["why"])
    assert "+ merge" in why and "3 merge conflicts" in why and "6 review rounds" in why
    assert "- explore" in why
    cost.record(led.items["wi-d"].store, "wi-d", "cost_estimate", "2026-11-02 class=standard usd=60.00")
    led = _history(project)
    rv = cost.review(led, "wi-d")
    assert rv["source"] == "recorded" and rv["ratio"] == pytest.approx(1.5)
    assert cost.review_text(rv, "2026-11-02").startswith("2026-11-02 usd=90.00 est=60.00 x1.50 (recorded)")
    assert "against the recorded estimate" in "\n".join(cost.render_review(rv))


def test_audit_lists_the_estimates_off_and_the_calibration(project):
    led = _history(project)
    au = cost.audit(led, "2026-11-01", "2026-11-03")
    assert {rv["item"]["id"] for rv in au["reviews"]} == {"wi-a", "wi-b", "wi-c", "wi-d"}
    # each backtest only knows the items finished before it: wi-b (x2), wi-c (x2) and wi-d (x4.5) are off
    assert [rv["item"]["id"] for rv in au["off"]] == ["wi-b", "wi-c", "wi-d"]
    assert au["calibration"]["standard"]["n"] == 3
    text = cost.render_audit(au, "demo", "2026-11-02 12:00 UTC")
    assert "# Cost audit, demo" in text and "**wi-d** (over)" in text and "## Calibration" in text
    assert cost.audit_path("demo", "2026-11-01", "").name == "audit-2026-11-01_now.md"


def test_cli_usage_and_cost(project, capsys):
    rows = {f"p/{r['session_id']}.jsonl": r for r in _history(project).rows}
    for r in rows.values():
        r.pop("project"), r.pop("served")
    usage.save(rows)
    root = str(project.root)
    assert cli.main(["--root", root, "usage", "--since", "2026-10-01", "--json", "--by", "item", "--no-scan"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert {r["key"] for r in rep["tables"]["item"]} == {"wi-a", "wi-b", "wi-c", "wi-d", "wi-e"}
    assert cli.main(["--root", root, "usage", "--since", "2026-10-01", "--report", "daily"]) == 0
    assert "By day" in capsys.readouterr().out
    assert cli.main(["--root", root, "cost", "estimate", "wi-e", "--record"]) == 0
    out = capsys.readouterr().out
    assert "basis class+theme" in out and "recorded on wi-e" in out
    assert cli.main(["--root", root, "cost", "review", "wi-d", "--record"]) == 0
    assert "x4.50, over" in capsys.readouterr().out
    text = (project.stores[0] / "nodes" / "work.yaml").read_text(encoding="utf-8")
    assert "cost_estimate:" in text and "cost_review:" in text
    assert cli.main(["--root", root, "cost", "review", "wi-one", "--record"]) == 0   # in the backlog, no session
    assert "0 review(s) recorded" in (out := capsys.readouterr().out) and "not recorded: wi-one (no session" in out
    assert text == (project.stores[0] / "nodes" / "work.yaml").read_text(encoding="utf-8")   # nothing written
    assert cli.main(["--root", root, "cost", "audit", "--since", "2026-10-01", "--write"]) == 0
    assert "written to" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        cli.main(["--root", root, "cost", "estimate", "a brief", "--record"])


def test_cockpit_prices_a_session_and_sorts_by_cost():
    sr = {"model": "claude-opus-5-5", "tokens_by_model": {"claude-opus-5-5": {"output": 1_000_000}},
          "subagents": {"count": 1, "tokens": {"output": 500_000}}}
    assert cockpit.cost_of(sr) == pytest.approx(30.0) and cockpit.cost_of({}) is None
    rows = [{"state": "idle", "age_s": 5, "cost_usd": 1.0}, {"state": "running", "age_s": 9, "cost_usd": None},
            {"state": "asking", "age_s": 7, "cost_usd": 3.0}]
    panel = {"rows": rows}
    assert [r["age_s"] for r in cockpit.shown("sessions", panel, {"sort": "cost"})] == [7, 5, 9]
    assert cockpit.parse_view(["sessions:cost"])["sessions"]["sort"] == "cost"


def test_status_and_digest_show_the_cost(project):
    rows = {f"p/{r['session_id']}.jsonl": r for r in _history(project).rows}
    for r in rows.values():
        r.pop("project"), r.pop("served")
    usage.save(rows)
    s = cost.summary_of(cost.load([project]), "demo", "2026-11-02", "2026-11-03")
    assert s["sessions"] == 2 and s["cost"] == pytest.approx(95.0) and s["items"][0][0] == "wi-d"
    assert "costliest items wi-d" in cost.summary_line(s)
    data = status.collect(project, quick=True)
    assert "tokens" in data and data["tokens"]["days"] == cost.STATUS_DAYS
    part = digest._cost(s)
    assert part.key == "cost" and "costliest items" in part.levels[0][0]
    assert digest._cost({"sessions": 0}) is None


# --- the weekly audit's record (the estimates' error and the context counts, week by week) ---

def test_context_counts_the_sessions_past_their_budget_and_above_the_ceiling():
    rows = [row("s1", context={"peak": 330_000}),                                  # 82 % of 400k
            row("s2", usd=40.0, context={"peak": 450_000}),                        # past 100 %, above 400k
            row("s3", usd=5.0, context={"peak": 500_000},
                brief={"budget": 800_000}),                                        # 62 %, above 400k
            row("s4", context={"peak": 100_000}, brief={}),                        # no budget: counts nowhere
            row("s5", context=None, brief="garbage")]                              # a malformed row: nowhere
    c = auditrecord.context_of(rows)
    assert c == {"ceiling": 400_000, "briefed": 3, "past_80": 2, "past_100": 1, "over_ceiling": 2,
                 "over_ceiling_cost": 45.0}
    assert auditrecord.context_of([]) == {"ceiling": 400_000, "briefed": 0, "past_80": 0, "past_100": 0,
                                   "over_ceiling": 0, "over_ceiling_cost": 0}
    said = ("3 session(s) with a brief's context budget: 2 passed 80 % of it, 1 passed 100 %; 2 session(s) peaked "
            "above 400k")
    assert said in auditrecord.context_line(c)


def test_series_keeps_one_v1_line_per_window_the_last_winning(project):
    def rec(at, since, until="", v=1, usd=1.0):
        return {"v": v, "at": at, "project": "p", "since": since, "until": until, "cost": usd}
    lines = [rec("2026-11-09T07:00:00Z", "2026-11-02", usd=1.0),               # the Monday task
             rec("2026-11-09T15:00:00Z", "2026-11-02", usd=2.0),               # rerun the same day: replaces it
             rec("2026-11-10T07:00:00Z", "2026-11-03", usd=3.0),               # another day: another window
             rec("2026-11-11T07:00:00Z", "2026-11-01", "2026-11-08", 1, 4.0),
             rec("2026-11-12T07:00:00Z", "2026-11-01", "2026-11-08", 1, 5.0),  # a closed window rerun: replaces it
             rec("2026-11-12T08:00:00Z", "2026-11-01", "2026-11-08", 2, 6.0)]  # a newer engine's line: skipped
    for r in lines:
        auditrecord.append_record("p", r)
    assert [r["cost"] for r in auditrecord.series("p")] == [2.0, 3.0, 5.0]
    assert len(auditrecord.audit_records("p")) == 6 and auditrecord.latest_audit("p")["v"] == 2
    assert auditrecord.window_of(lines[0]) == ("p", "2026-11-02", "2026-11-09")
    assert auditrecord.window_of(lines[3]) == ("p", "2026-11-01", "2026-11-08")
    assert auditrecord.series("none") == []


def test_audit_write_appends_its_record_and_the_digest_names_the_latest(project, capsys):
    name = "root"   # what the CLI calls the project of the fixture's root
    assert auditrecord.latest_audit(name) is None and auditrecord.latest_audit_line(None) == ""
    rows = {f"p/{r['session_id']}.jsonl": r for r in _history(project).rows}
    for r in rows.values():
        r.pop("project"), r.pop("served")
    usage.save(rows)
    root = str(project.root)
    for _ in range(2):   # the same window twice: two lines, the last one wins
        assert cli.main(["--root", root, "cost", "audit", "--since", "2026-10-01", "--write"]) == 0
    out = capsys.readouterr().out
    assert "## Context against the budgets" in out and "record appended to" in out and "forecast snapshot:" in out
    recs = auditrecord.audit_records(name)
    assert len(recs) == 2 and recs[-1] == auditrecord.latest_audit(name)
    rec = recs[-1]
    assert (rec["v"], rec["project"], rec["since"], rec["until"]) == (1, name, "2026-10-01", "")
    assert rec["path"].endswith("audit-2026-10-01_now.md") and rec["sessions"] == 5
    assert rec["estimates"]["items"] == 4 and rec["estimates"]["backtests"] >= rec["estimates"]["within"]
    assert rec["context"]["briefed"] == 5 and rec["context"]["past_100"] == 0
    assert auditrecord.series(name) == [recs[-1]]   # one line per window: the last one
    # a torn or foreign line, or a byte that is not UTF-8, is skipped, never fatal
    with auditrecord.audits_path(name).open("ab") as f:
        f.write(b'{torn\n[1, 2]\n\xff\xfe\n{"v": 1, "note": "caf\xe9"}\n')
    assert auditrecord.audit_records(name) == recs and auditrecord.latest_audit(name) == recs[-1]
    assert auditrecord.series(name) == [recs[-1]]
    here = projects.Project(name=name, root=project.root, stores=project.stores)
    assert digest.tokens(here, digest.Window("2026-11-02", "2026-11-02"))["audit"].startswith("Latest cost audit (")
    line = auditrecord.latest_audit_line(rec)
    assert line.startswith("Latest cost audit (2026-10-01 to now, written ")
    assert "0 of 5 briefed session(s) past their budget, 0 above 400k" in line
    assert line.endswith("audit-2026-10-01_now.md).")
    s = cost.summary_of(cost.load([project]), project.name, "2026-11-02", "2026-11-03")
    part = digest._cost({**s, "audit": line})
    assert part.levels[0][-1] == line and part.levels[1] == [cost.summary_line(s), line]
    # an audit written before the records existed: its file alone is named
    auditrecord.audits_path(name).unlink()
    assert auditrecord.latest_audit(name)["path"].endswith("audit-2026-10-01_now.md")
    assert auditrecord.latest_audit_line(auditrecord.latest_audit(name)).startswith("Latest cost audit: ")
    assert auditrecord.latest_audit_line({"v": 2, "path": "a.md", "estimates": {}}) == "Latest cost audit: a.md."
    odd = {"v": 1, "estimates": {"share_within": "most", "typical_factor": 2}, "context": {"ceiling": "x"}}
    said = auditrecord.latest_audit_line(odd)   # a hand-edited record: said as far as it goes, never a crash
    assert "no backtest yet; 0 of 0 briefed session(s) past their budget, 0 above 400k" in said


# --- wi-brain-size-calibration: sizes checked against actuals ---

def test_the_scale_and_a_judged_size_against_the_active_time():
    assert [sizing.size_of(h) for h in (0.1, 0.3, 0.31, 0.8, 2.0, 2.01)] == ["S", "S", "M", "M", "L", "XL"]
    one_hour = {"size": "M", "active_s": 3600}
    assert sizing.size_check(one_hour) == {"judged": "M", "actual": "L", "hours": 1.0, "verdict": "under"}
    assert sizing.size_check(dict(one_hour, size="L"))["verdict"] == "hit"
    assert sizing.size_check(dict(one_hour, size="XL"))["verdict"] == "over"
    assert sizing.size_check({"active_s": 3600}) is None and sizing.size_check(dict(one_hour, size="")) is None


def test_review_and_audit_say_the_size_against_the_actual(project):
    led = _history(project)   # every session is 1 h active: L on the scale
    for i, s in (("wi-a", "S"), ("wi-b", "L"), ("wi-c", "M"), ("wi-d", "big")):   # "big": off the scale, no size
        led.items[i].props["size"] = s
    rv = cost.review(led, "wi-a")
    assert rv["size"] == {"judged": "S", "actual": "L", "hours": 1.0, "verdict": "under"}
    assert "  size S judged; 1.00 h active is L: under-sized" in cost.render_review(rv)
    assert " sessions=1 size=S/L" in cost.review_text(rv, "2026-11-02")
    assert cost.review(led, "wi-d")["size"] is None
    au = cost.audit(led, "2026-10-01", "2026-11-03")
    sz = au["sizes"]
    assert sz["misses"] == 2 and [r["id"] for r in sz["items"]] == ["wi-a", "wi-b", "wi-c"]
    assert [(r["size"], r["n"], r["hit"], r["under"]) for r in sz["table"]] == [("S", 1, 0, 1), ("M", 1, 0, 1),
                                                                                ("L", 1, 1, 0)]
    assert [t["proposed"] for t in sz["thresholds"]] == [None, None, None]   # one item per size: none proposed
    # three sized items: the key is measured; no size tier reaches three items before an item, so it changes nothing
    assert au["size_key"]["n"] == 3 and not au["size_key"]["kept"]
    assert au["size_key"]["with"] == au["size_key"]["without"] == au["backtests"]["median_factor"]
    text = cost.render_audit(au, "demo", "2026-11-02 12:00 UTC")
    assert "## Sizes against actuals" in text and "3 sized item(s), 2 miss(es)" in text
    assert "  - wi-a: S judged, 1.0 h is L" in text and "- S: now 0.3 h, proposed - (1 item(s), 3 needed)" in text


def _sized(project, n=8):
    """n finished items in turn S (10 dollars, 0.2 h) and L (100 dollars, 1.5 h), one a day: the size tells the
    cost apart, the class and theme do not."""
    nodes, rows = [], []
    for k in range(n):
        size, usd, active = ("S", 10.0, 720) if k % 2 == 0 else ("L", 100.0, 5400)
        nodes.append(f'- {{id: wi-s{k}, type: WorkItem, status: done, title: "Sized {k}", props: {{theme: "4.1", '
                     f'size: {size}, done: "2026-10-{10 + k} ok"}}}}\n')
        rows.append(row(f"z{k}", f"2026-10-{10 + k}", usd=usd, active_s=active, closed=[f"wi-s{k}"]))
    nodes.append('- {id: wi-new, type: WorkItem, status: todo, title: "New", props: {theme: "4.1", size: S}}\n')
    with (project.stores[0] / "nodes" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write("".join(nodes))
    return ledger(project, rows)


def test_the_size_is_the_first_key_only_while_it_lowers_the_backtests_error(project, monkeypatch):
    led = _sized(project)
    key = cost.size_key(led)
    assert key["kept"] and key["with"] < key["without"] and key["n"] == 8
    est = cost.estimate(led, cost.target_of(led, "wi-new"), "2026-10-30")
    assert est["basis"] == "size+class" and {i for i, _ in est["similar"]} == {"wi-s0", "wi-s2", "wi-s4", "wi-s6"}
    assert est["size_key"]["kept"] and "size key kept: backtests' error x" in "\n".join(cost.render_estimate(est))
    # a brief's text carries its size as « - size: L »
    assert cost.target_of(led, "Brief.\n- size: L\n**Task class:** standard")["size"] == "L"
    for text in ("a font-size: m rule", "Batch size: S.", "- size: Large", "- size: m"):   # not a size line
        assert cost.target_of(led, text)["size"] == ""
    # the two backtests cover the same items; the errors compared are the sized items'
    assert {t["id"] for t in cost.backtests(led)} == {t["id"] for t in cost.backtests(led, size_key=True)}
    # the estimate records the size judged at the start, and the backtests read it, not a size judged again later
    assert " size=S usd=" in cost.estimate_text(est)
    led.items["wi-s0"].props.update(size="L", cost_estimate="2026-10-09 class=standard size=S usd=10.00")
    assert cost.actual(led.items["wi-s0"])["size"] == "S"
    au = cost.audit(led, "2026-10-01", "2026-11-01")
    assert [(t["size"], t["proposed"]) for t in au["sizes"]["thresholds"]] == [("S", 0.2), ("M", None), ("L", 1.5)]
    # the key that does not lower the error is left out: the estimator falls back to class and theme
    monkeypatch.setattr(cost, "backtest_error", lambda tests: 2.0)
    key = cost.size_key(led)
    assert not key["kept"] and key["with"] == key["without"] == 2.0
    assert cost.estimate(led, cost.target_of(led, "wi-new"), "2026-10-30")["basis"] == "class+theme"


def test_usage_by_role_counts_the_models_and_those_off_the_map(project):
    """wi-brain-review-model-routing: the agents by role, each model's count, those off brief.agent_models."""
    labels = {"verify:a#0": {"count": 3, "cost": 3.0, "role": "verify", "models": {"claude-sonnet-5-5": 2,
                                                                                   "claude-opus-5-5": 1}},
              "review:tests": {"count": 2, "cost": 8.0, "role": "review", "models": {"claude-opus-5-5": 2}}}
    boss = row("boss", usd=40.0, main_cost=20.0, agents={
        "subagents": {"find x": {"count": 1, "cost": 1.0, "role": "Explore", "models": {"claude-haiku-5-5": 1}},
                      "old": {"count": 1, "cost": 1.0}},   # scanned before SCAN_V 6: role -
        "workflows": {"wf_a": _run(11.0, "2026-11-01", 5, labels, {"Verify": {"count": 3, "cost": 3.0}})}})
    led = ledger(project, [boss])
    roles = {r["key"]: r for r in cost.report(led, "", "", "role")["tables"]["role"]}
    assert set(roles) == {"verify", "review", "Explore", "-"}
    assert roles["verify"]["models"] == {"claude-sonnet-5-5": 2, "claude-opus-5-5": 1}
    assert (roles["verify"]["expected"], roles["verify"]["off"]) == ("sonnet", 1)
    assert "expected" not in roles["review"] and roles["review"]["n"] == 2
    text = "\n".join(cost.render_report(cost.report(led, "", "", "role")))
    assert "By agent role" in text and "sonnet-5-5 2" in text and "(map sonnet: 1 off)" in text
    led.agent_models = {"review": "sonnet"}
    roles = {r["key"]: r for r in cost.report(led, "", "", "role")["tables"]["role"]}
    assert roles["review"]["off"] == 2 and "expected" not in roles["verify"]


def test_usage_by_role_splits_a_label_s_roles_and_keeps_unknown_models_apart(project):
    """Agents of one label with different roles each count under their own (the label's ``roles``); an agent whose
    model is unknown (``?``: stopped before a reply) is not counted off the map, but apart."""
    labels = {"triage": {"count": 3, "cost": 6.0, "models": {"claude-sonnet-5-5": 1, "claude-opus-5-5": 1, "?": 1},
                         "roles": {"verify": {"count": 2, "cost": 2.0, "models": {"claude-sonnet-5-5": 1, "?": 1}},
                                   "fix": {"count": 1, "cost": 4.0, "models": {"claude-opus-5-5": 1}}}}}
    boss = row("boss", usd=20.0, main_cost=10.0, agents={
        "subagents": {"check tests": {"count": 2, "cost": 6.0, "models": {"claude-haiku-5-5": 1, "claude-opus-5-5": 1},
                                      "roles": {"Explore": {"count": 1, "cost": 1.0,
                                                            "models": {"claude-haiku-5-5": 1}},
                                                "general-purpose": {"count": 1, "cost": 5.0,
                                                                    "models": {"claude-opus-5-5": 1}}}}},
        "workflows": {"wf_a": _run(6.0, "2026-11-01", 3, labels, {"Verify": {"count": 2, "cost": 2.0}})}})
    led = ledger(project, [boss])
    roles = {r["key"]: r for r in cost.report(led, "", "", "role")["tables"]["role"]}
    assert set(roles) == {"verify", "fix", "Explore", "general-purpose"}
    assert (roles["Explore"]["n"], roles["Explore"]["total"], roles["Explore"]["models"]) == (
        1, 1.0, {"claude-haiku-5-5": 1})
    assert (roles["general-purpose"]["n"], roles["general-purpose"]["total"]) == (1, 5.0)
    assert (roles["verify"]["n"], roles["verify"]["off"], roles["verify"]["unknown"]) == (2, 0, 1)
    assert (roles["fix"]["n"], roles["fix"]["total"]) == (1, 4.0)
    text = "\n".join(cost.render_report(cost.report(led, "", "", "role")))
    assert "(map sonnet: 0 off, 1 unknown)" in text
    agents = {r["key"]: r for r in cost.report(led, "", "", "agent")["tables"]["agent"]}
    assert (agents["check tests"]["n"], agents["triage"]["n"]) == (2, 3)


def test_usage_by_time_and_family_keep_to_the_window_and_the_root(project):
    """wi-brain-engine-debt batch 7 (table_of split by dimension): --by day and week keep the days of [since, until)
    in time order, each with its costliest project; --by family groups a sub-session under the root of its parent
    chain, named even when the root is outside the window (in_window false), and a cycle stops the climb; a
    dimension the ledger does not know is an empty table."""
    led = ledger(project, [row("g", day="2026-11-01", usd=1.0, spawned=["p"]),
                           row("p", day="2026-11-02", usd=2.0, spawned=["c"]),
                           row("c", day="2026-11-09", usd=4.0),
                           row("x", usd=8.0, spawned=["y"]), row("y", usd=16.0, spawned=["x"])])
    weeks = cost.table_of(led, led.rows, "week", "", "")
    assert [(w["key"], w["total"], w["sessions"]) for w in weeks] == [
        ("2026-W44", 25.0, 3), ("2026-W45", 2.0, 1), ("2026-W46", 4.0, 1)]
    assert weeks[0]["top"] == "demo" and weeks[0]["share"] == pytest.approx(25 / 31)
    days = cost.table_of(led, led.rows, "day", "2026-11-02", "2026-11-09")
    assert [d["key"] for d in days] == ["2026-11-02"]   # the until day is out
    fam = {f["key"]: f for f in cost.table_of(led, led.rows, "family", "", "")}
    assert fam["g"]["total"] == pytest.approx(7.0) and fam["g"]["n"] == 3 and fam["g"]["in_window"]
    assert sum(f["total"] for f in fam.values()) == pytest.approx(31.0)   # the cycle x <-> y ends
    late = led.window("2026-11-09", "")
    assert [r["session_id"] for r in late] == ["c"]
    (only,) = cost.table_of(led, late, "family", "2026-11-09", "")
    assert (only["key"], only["total"], only["in_window"]) == ("g", 4.0, False)
    assert cost.table_of(led, led.rows, "nope", "", "") == []
    # the builders brain.usage_tables holds read the rows alone: the parent map and the window are their inputs
    assert usage_tables.root(led.parent, "c") == "g" and usage_tables.root({"x": "y", "y": "x"}, "x") == "x"
    assert usage_tables.week("2026-11-01") == "2026-W44" and usage_tables.week("2026-11-02") == "2026-W45"
    assert usage_tables.by_time(led.rows, "day", "", "", 31.0) == cost.table_of(led, led.rows, "day", "", "")


# --- --by tree, --by wave, --by version ---

def _spent(sid, own, agents=0.0, fails=0, **kw):
    """A row whose main thread and sub-agents cost ``own`` and ``agents``."""
    return row(sid, usd=own + agents, main_cost=own, sub_tokens={"output": int(agents * 10_000)},
               **{"tokens": {"output": int(own * 10_000)},
                  "tools": {"Bash": {"calls": 9, "fails": fails}, "Read": {"calls": 1}}, **kw})


def test_usage_by_tree_rolls_up_at_every_level_and_adds_up_to_the_ledger(project):
    """wi-brain-tui-family-view: each session's own cost, its sub-agents' and its children's, where --by family lumps
    them in the root; a parent outside the window keeps its place with nothing of its own; a cycle is cut."""
    led = ledger(project, [
        _spent("master", 10.0, 5.0, fails=2, spawned=["relay", "solo-kid"], title="Coordinator"),
        _spent("relay", 1.0, 2.0, fails=1, spawned=["leaf"]), _spent("leaf", 4.0, day="2026-11-03", fails=3),
        _spent("solo-kid", 20.0), _spent("x", 1.0, spawned=["y"]), _spent("y", 2.0, spawned=["x"]),
        _spent("alone", 0.5)])
    rows = cost.table_of(led, led.rows, "tree", "", "")
    assert [(r["key"], r["depth"], r["total"]) for r in rows] == [
        ("master", 0, 42.0), ("solo-kid", 1, 20.0), ("relay", 1, 7.0), ("leaf", 2, 4.0),
        ("x", 0, 3.0), ("y", 1, 2.0), ("alone", 0, 0.5)]
    by = {r["key"]: r for r in rows}
    assert by["master"]["cost"] == {"own": 10.0, "agents": 5.0, "children": 27.0}
    assert by["relay"]["cost"] == {"own": 1.0, "agents": 2.0, "children": 4.0}
    assert by["master"]["tokens"]["children"]["output"] == 270_000
    assert by["master"]["tokens"]["agents"]["output"] == 50_000 and by["master"]["tokens"]["own"]["output"] == 100_000
    assert (by["master"]["fails"], by["relay"]["fails"], by["leaf"]["fails"]) == (6, 4, 3)
    assert by["master"]["active_s"] == 4 * 3600 and by["master"]["sessions"] == 4
    total = sum(r["cost"] for r in led.rows)
    assert sum(r["total"] for r in rows if r["depth"] == 0) == pytest.approx(total)
    assert sum(r["cost"]["own"] + r["cost"]["agents"] for r in rows) == pytest.approx(total)
    for r in rows:   # at every level
        kids = [k["total"] for k in rows if k["parent"] == r["session"]]
        assert r["cost"]["children"] == pytest.approx(sum(kids)) and r["total"] == pytest.approx(sum(r["cost"].values()))
    late = cost.table_of(led, led.window("2026-11-03", ""), "tree", "2026-11-03", "")
    assert [(r["key"], r["in_window"], r["total"], r["sessions"]) for r in late] == [
        ("master", False, 4.0, 1), ("relay", False, 4.0, 1), ("leaf", True, 4.0, 1)]


def test_usage_by_tree_shows_the_costliest_at_each_level(project):
    led = ledger(project, [_spent("master", 1.0, 1.0, spawned=[f"k{i}" for i in range(5)], title="Coordinator"),
                           *(_spent(f"k{i}", float(i + 1)) for i in range(5)), _spent("small", 0.5)])
    rep = cost.report(led, "", "", "tree")
    text = "\n".join(cost.render_report(rep, top=2))
    assert "By tree (the 2 costliest under each)" in text and "small" in text
    lines = [x.split() for x in text.splitlines()]
    assert any(x[:1] == ["$6.00"] and x[-2:] == ["3", "more"] for x in lines)   # k0 to k2, summed
    assert "(own $1.00, sub-agents $1.00, children $15.00)" in text and "  k4" in text and "  k2" not in text
    whole = "\n".join(cost.render_report(rep, top=0))
    assert "By tree: a session with all it started" in whole and "  k0" in whole and "more" not in whole
    json.dumps(rep)   # a report is JSON as it is


WAVES = """
- {id: wave-s1, type: Milestone, status: reached, title: "Wave one", props: {kind: wave, seq: 1, release: 0.4.0,
   shipped_as: 0.5.0}}
- {id: wave-s2, type: Milestone, status: pending, title: "Wave two", props: {kind: wave, seq: 2}}
- {id: wi-f, type: WorkItem, status: done, title: "Ledger F", props: {carried_to: wave-s2}}
"""


@pytest.fixture
def planned(project):
    """The project with two waves: wi-a and wi-b in the first (planned 0.4.0, shipped 0.5.0), wi-c in the second, wi-f
    planned in the first and carried to the second, wi-e in none."""
    store = project.stores[0]
    with (store / "nodes" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write(WAVES)
    with (store / "edges" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write("".join(f"- {{from: wi-{i}, to: wave-s{w}, type: part_of}}\n" for i, w in ("a1", "b1", "c2", "f1")))
    return project


def _none(sid, usd, **kw):
    """A session that names no item: a coordinator, a review."""
    return row(sid, usd=usd, brief={"side": True, "key": sid, "items": []}, **kw)


def test_usage_by_wave_adds_the_items_and_the_sessions_without_one(planned):
    """wi-brain-cost-rollup-wave-version: the items' sessions, then the coordination and the reviews; a session on two
    waves is shared, never counted twice, and what nothing says is a row of its own: the total is the ledger's."""
    led = ledger(planned, [
        row("one", usd=8.0, closed=["wi-a"]), row("two", usd=6.0, closed=["wi-a", "wi-c"]),   # two waves: shared
        row("carried", usd=3.0, closed=["wi-f"]), row("loose", usd=5.0, closed=["wi-e"]),
        _none("boss", 10.0, spawned=["one", "carried", "review"]),        # its children's waves, by their cost: 8 and 3
        _none("review", 2.2),                                             # no item: as the session that started it
        _none("titled", 4.0, title="Coordinator (wave 2)"), _none("lost", 1.0),
        _none("bucket", 0.5, title="An s1 bucket, wave 9")])              # no such wave
    rows = {r["key"]: r for r in cost.table_of(led, led.rows, "wave", "", "")}
    first, second = 8.0 + 3.0 + 12.2 * 8 / 11, 3.0 + 3.0 + 4.0 + 12.2 * 3 / 11
    assert rows["wave-s1"]["total"] == pytest.approx(first) and rows["wave-s2"]["total"] == pytest.approx(second)
    assert rows["(no wave)"]["total"] == 5.0 and rows["(not attributed)"]["total"] == 1.5
    assert rows["wave-s1"]["on_items"] == 11.0 and rows["wave-s1"]["itemless"] == pytest.approx(12.2 * 8 / 11)
    assert (rows["wave-s1"]["items"], rows["wave-s2"]["items"]) == (1, 2) and rows["wave-s1"]["sessions"] == 4
    assert rows["wave-s1"]["release"] == "0.5.0" and rows["wave-s2"]["title"] == "Wave two"
    whole = sum(r["cost"] for r in led.rows)
    for dim in ("wave", "version"):
        table = cost.table_of(led, led.rows, dim, "", "")
        assert sum(r["total"] for r in table) == pytest.approx(whole)
        assert sum(r["share"] for r in table) == pytest.approx(1.0)
        assert all(r["total"] == pytest.approx(r["on_items"] + r["itemless"]) for r in table)
        assert sum(r["active_s"] for r in table) == pytest.approx(3600 * len(led.rows), abs=len(table))
    late = [r for r in led.rows if r["session_id"] == "review"]   # a window never changes a session's waves
    assert {r["key"]: round(r["total"], 6) for r in cost.table_of(led, late, "wave", "", "")} == {
        "wave-s1": 1.6, "wave-s2": 0.6}


def test_a_coordinators_waves_are_not_its_successors(planned):
    """Each coordinator starts the next one: the first one's cost goes to the wave of its own lots, not to those of
    every coordinator after it; one that started no lot takes the waves of the next that did."""
    led = ledger(planned, [
        _none("first", 10.0, spawned=["lot", "second"]), row("lot", usd=1.0, closed=["wi-a"]),
        _none("second", 50.0, spawned=["third"]), _none("third", 20.0, spawned=["late"]),
        row("late", usd=4.0, closed=["wi-c"])])
    rows = {r["key"]: r["total"] for r in cost.table_of(led, led.rows, "wave", "", "")}
    assert rows == {"wave-s1": 11.0, "wave-s2": 74.0}
    led = ledger(planned, [_none("first", 10.0, spawned=["lot", "second"]), row("lot", usd=1.0, closed=["wi-a"]),
                           _none("second", 50.0, title="Coordinator (wave 2)")])   # nor when its title says its wave
    rows = {r["key"]: r["total"] for r in cost.table_of(led, led.rows, "wave", "", "")}
    assert rows == {"wave-s1": 11.0, "wave-s2": 50.0}


def test_a_dropped_wave_is_no_release(planned):
    """Its computed number is the next live wave's: its cost is not that version's."""
    store = planned.stores[0]
    with (store / "nodes" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write('- {id: wave-s3, type: Milestone, status: dropped, title: "Gone", props: {kind: wave, seq: 3}}\n'
                '- {id: wave-s4, type: Milestone, status: pending, title: "Next", props: {kind: wave, seq: 4}}\n'
                '- {id: wi-g, type: WorkItem, status: dropped, title: "G", props: {}}\n'
                '- {id: wi-h, type: WorkItem, status: done, title: "H", props: {}}\n')
    with (store / "edges" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write("- {from: wi-g, to: wave-s3, type: part_of}\n- {from: wi-h, to: wave-s4, type: part_of}\n")
    led = ledger(planned, [row("g", usd=7.0, closed=["wi-g"]), row("h", usd=2.0, closed=["wi-h"])])
    assert {r["key"]: r["total"] for r in cost.table_of(led, led.rows, "version", "", "")} == {
        "0.5.2": 2.0, "(dropped waves)": 7.0}
    text = "\n".join(cost.render_report(cost.report(led, "", "", "wave")))
    assert next(x for x in text.splitlines() if "wave-s3" in x).split()[-2:] == ["dropped", "Gone"]


def test_two_rows_of_a_session_weigh_what_they_cost(planned):
    led = ledger(planned, [row("moved", usd=100.0, closed=["wi-a"]), row("moved", usd=1.0, closed=["wi-c"]),
                           row("half", usd=3.0, closed=["wi-a"]), _none("half", 4.0)])
    rows = {r["key"]: r for r in cost.table_of(led, led.rows, "wave", "", "")}
    assert (rows["wave-s1"]["total"], rows["wave-s2"]["total"]) == (pytest.approx(107.0), pytest.approx(1.0))
    assert rows["wave-s1"]["itemless"] == 0.0   # a session that served an item, though one of its rows names none


def test_usage_by_version_adds_the_waves_that_ship_as_it(planned, capsys):
    led = ledger(planned, [row("one", usd=8.0, closed=["wi-a"]), row("three", usd=2.0, closed=["wi-c"]),
                           _none("lost", 1.0)])
    rows = {r["key"]: r for r in cost.table_of(led, led.rows, "version", "", "")}
    assert rows["0.5.0"]["total"] == 8.0 and rows["0.5.0"]["waves"] == ["wave-s1"]   # what it shipped as, not 0.4.0
    assert rows["0.5.1"]["total"] == 2.0 and rows["(not attributed)"]["total"] == 1.0   # the next patch: computed
    text = "\n".join(cost.render_report(cost.report(led, "", "", "wave")))
    assert "By wave: its items' sessions, then those with no item (coordination, reviews)" in text
    assert "wave-s1" in text and "0.5.0" in text and "Wave one" in text
    json.dumps(cost.report(led, "", "", "version"))


def test_cli_usage_by_tree_wave_and_version(planned, capsys):
    rows = [row("one", usd=8.0, closed=["wi-a"], folder=str(planned.root)),
            _none("boss", 2.0, spawned=["one"], folder=str(planned.root))]
    usage.save({r["session_id"]: r for r in rows})
    for dim, said in (("tree", "boss"), ("wave", "wave-s1"), ("version", "0.5.0")):
        assert cli.main(["--root", str(planned.root), "usage", "--by", dim, "--since", "2026-10-01", "--no-scan"]) == 0
        out = capsys.readouterr().out
        assert f"By {dim}" in out and said in out and "$10.00" in out


def test_a_brain_without_waves_puts_its_items_in_the_row_of_no_wave(project):
    led = ledger(project, [row("one", usd=8.0, closed=["wi-a"]), _none("boss", 2.0, spawned=["one"])])
    assert {r["key"]: r["total"] for r in cost.table_of(led, led.rows, "wave", "", "")} == {
        "(no wave)": 10.0}


def test_a_session_with_two_rows_is_counted_whole(planned):
    """The ledger's key is a transcript: a session whose folder changed has two rows. --by tree lost the first one's
    cost ($64.86 of $2,475.76 on a real ledger)."""
    led = ledger(planned, [_spent("moved", 5.0, 1.0, fails=1, spawned=["kid"]), _spent("moved", 7.0, fails=2),
                           row("kid", usd=2.0, closed=["wi-a"])])
    rows = cost.table_of(led, led.rows, "tree", "", "")
    assert [(r["key"], r["total"], r["cost"]["own"], r["fails"], r["sessions"]) for r in rows] == [
        ("moved", 15.0, 12.0, 3, 2), ("kid", 2.0, 2.0, 0, 1)]
    (wave,) = cost.table_of(led, led.rows, "wave", "", "")
    assert (wave["key"], wave["total"], wave["sessions"]) == ("wave-s1", 15.0, 2)


def test_a_title_names_a_wave_by_its_id_or_its_number(planned):
    plans = ledger(planned, []).plans
    for title, wid in (("Coordinator (wave 2)", "wave-s2"), ("Vague s1: the train", "wave-s1"),
                       ("wave-s2, lot A", "wave-s2"), ("Closes wave 1.", "wave-s1"), ("Wave #2", "wave-s2"),
                       ("wave 1.2 notes", None), ("two waves", None), ("wave 7", None)):
        assert usage_tables.named_wave(title, plans) == (("demo", wid) if wid else None), title
    both = {**plans, "other": plans["demo"]}   # two projects hold it: its own, else nobody says which
    assert usage_tables.named_wave("wave 2", both) is None
    assert usage_tables.named_wave("wave 2", both, "other") == ("other", "wave-s2")
