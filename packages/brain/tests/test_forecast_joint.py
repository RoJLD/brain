"""wi-brain-forecast-joint, first batch: brain.forecast_joint simulates the projects of a scope-tree node together
(spec-brain-psychohistory §4.1: dates do not sum; one capacity, one order, the links between stores resolved).
Fictitious names only."""

import json
import shutil

import pytest

from brain import cli, cost, forecast, forecast_joint, forecast_sim
from brain.commands import forecast as forecast_command

import test_forecast
import test_scopes
from test_forecast import model

_tree = test_scopes._tree
brain = test_scopes.brain   # the fixture, shared with test_scopes
project = test_forecast.project   # the forecast's store and ledger fixture


def test_cli_forecast_scope_runs_the_node_together_and_all_stays_each_alone(brain, monkeypatch, capsys):
    brain("alpha: {root: ., parent: pro}\nbeta: {root: ../beta, parent: acme}\ngamma: {root: ../gamma}\n")
    _tree(brain.root)
    seen = {}

    def gather(node, projs, led, now):
        seen.update(node=node, projects=[p.name for p in projs])
        return _two()[0]
    monkeypatch.setattr(forecast_joint, "gather", gather)
    root = str(brain.root)
    assert cli.main(["--root", root, "forecast", "--scope", "pro", "--runs", "30", "--no-scan", "--json"]) == 0
    res = json.loads(capsys.readouterr().out)
    assert seen["node"] == "pro" and sorted(seen["projects"]) == ["alpha", "beta"]
    assert res["project"] == "scope:pro" and res["runs"] == 30 and len(res["joint"]["ranges"]) == 2
    kept = forecast_joint.paths.brain_home() / "forecast" / "@scope" / "pro" / "latest.json"
    assert json.loads(kept.read_text(encoding="utf-8"))["joint"]["node"] == "pro"
    assert cli.main(["--root", root, "forecast", "--scope", "pro", "--runs", "30", "--no-scan"]) == 0
    out = capsys.readouterr().out
    assert "Simulated together under pro" in out and "UNCALIBRATED" in out
    assert "this machine's ledger only" in out   # the limits are said with the ranges, never a date alone
    seen.clear()
    cli.main(["--root", root, "forecast", "--all", "--runs", "30", "--no-scan"])   # each alone: no joint model
    assert not seen


def _shared(m):
    return {k: m[k] for k in ("capacity", "ratios", "usd_ratios", "history")}


def _two(n=3, **b):
    """Two projects that hold the same ids, merged under node ``pro`` on one capacity."""
    alpha, beta = model(n=n, project="alpha"), model(n=n, project="beta", **b)
    return forecast_joint.merge("pro", [alpha, beta], _shared(alpha)), alpha, beta


def test_the_same_id_in_two_stores_stays_two_items_named_by_their_project():
    m, alpha, _ = _two()
    ids = [i["id"] for i in m["items"]]
    assert ids == [f"{p}:wi-{k}" for p in ("alpha", "beta") for k in range(3)]
    assert {i["milestone"] for i in m["items"]} == {"alpha:ms-a", "beta:ms-a"}
    assert [x["members"] for x in m["milestones"]] == [ids[:3], ids[3:]]
    assert m["project"] == "scope:pro" and m["joint"]["projects"] == ["alpha", "beta"]
    assert m["capacity"] == alpha["capacity"]   # the scope's capacity, counted once: never the projects' added up
    assert set(m["inputs"]["projects"]) == {"alpha", "beta"}


def test_one_capacity_is_shared_so_the_scope_ends_later_than_either_project_alone():
    m, alpha, beta = _two(n=12)
    res = forecast_joint.run(m, 200, seed=3)
    alone = max(forecast.run(x, 200, seed=3)["backlog"]["days"]["p50"] for x in (alpha, beta))
    assert res["backlog"]["days"]["p50"] > alone   # dates do not sum, and two alone do not share the hours
    assert res["backlog"]["open"] == 24 and res["runs"] == 200
    ranges = {r["project"]: r for r in res["joint"]["ranges"]}
    assert set(ranges) == {"alpha", "beta"} and all(r["open"] == 12 and r["undated"] == 0 for r in ranges.values())
    # each project's range is its latest dated item in the same futures: never past the scope's own
    assert all(r["days"]["p90"] <= res["backlog"]["frozen"]["days"]["p90"] for r in ranges.values())
    assert max(r["days"]["p50"] for r in ranges.values()) > alone


def test_an_item_that_waits_on_another_projects_open_item_is_dated_after_it():
    m, _, beta = _two()
    assert forecast_joint.run(m, 50)["joint"]["linked"] == []
    beta["items"][0]["why"] = "after another project: alpha:wi-2"
    assert "wi-0" in forecast.run(beta, 50)["gates"]["undated"][0]["id"]   # alone, it cannot be dated
    m = forecast_joint.merge("pro", [model(project="alpha"), beta], _shared(beta))
    row = next(i for i in m["items"] if i["id"] == "beta:wi-0")
    assert row["why"] == "" and row["deps"] == ["alpha:wi-2"]
    assert m["joint"]["linked"] == [{"item": "beta:wi-0", "after": "alpha:wi-2"}]
    sim = forecast_sim.simulate(m, 100, 5)
    assert not sim["plan"]["undated"]
    assert all(s >= f for s, f in zip(sim["start"]["beta:wi-0"], sim["finish"]["alpha:wi-2"], strict=True))
    res = forecast_joint.run(m, 100, 5)
    assert next(r for r in res["joint"]["ranges"] if r["project"] == "beta")["undated"] == 0


def test_an_external_gate_the_scope_resolves_becomes_the_dependency():
    alpha, beta = model(project="alpha"), model(project="beta")
    why = "after another project: alpha:wi-1 (todo)"
    beta["items"][1].update(why=why, gates=[{"label": "external alpha:wi-1", "kind": "external", "undated": why},
                                            {"label": "hardware gpu", "kind": "hardware", "lo": 1, "hi": 2}])
    m = forecast_joint.merge("pro", [alpha, beta], _shared(alpha))
    row = next(i for i in m["items"] if i["id"] == "beta:wi-1")
    assert row["deps"] == ["alpha:wi-1"] and [g["kind"] for g in row["gates"]] == ["hardware"]
    assert not forecast_sim.simulate(m, 20, 1)["plan"]["undated"]


def test_an_item_that_waits_outside_the_scope_stays_undated():
    alpha, beta = model(project="alpha"), model(project="beta")
    beta["items"][0]["why"] = "after another project: gamma:wi-9"
    alpha["items"][1]["why"] = "blocked: a licence"
    res = forecast_joint.run(forecast_joint.merge("pro", [alpha, beta], _shared(alpha)), 50)
    undated = {u["id"]: u["why"] for u in res["gates"]["undated"]}
    assert undated == {"alpha:wi-1": "blocked: a licence", "beta:wi-0": "after another project: gamma:wi-9"}
    assert res["joint"]["linked"] == []
    ranges = {r["project"]: r for r in res["joint"]["ranges"]}
    assert ranges["beta"]["undated"] == 1 and ranges["beta"]["shown"] == "undated" and ranges["beta"]["part"]["days"]


def test_the_keep_rate_the_delays_and_the_inflow_are_the_scopes():
    alpha = model(project="alpha", keep={"kept": 3, "dropped": 1, "rate": 0.6667}, delays_h=[2.0, 30.0],
                  flow={"days": 10, "since": "2026-10-24", "created": 8, "closed": 2, "start": "2026-09-01"})
    beta = model(project="beta", keep={"kept": 1, "dropped": 3, "rate": 0.3333}, delays_h=[2.0, 30.0],
                 flow={"days": 4, "since": "2026-10-30", "created": 1, "closed": 5, "start": "2026-10-30"})
    m = forecast_joint.merge("pro", [alpha, beta], _shared(alpha), roots=["/r", "/r"])
    assert m["keep"] == {"kept": 4, "dropped": 4, "rate": 0.5}
    assert m["delays_h"] == [2.0, 30.0]   # two projects of one root read the same decisions: counted once
    assert forecast_joint.merge("pro", [alpha, beta], _shared(alpha))["delays_h"] == [2.0, 2.0, 30.0, 30.0]
    assert m["flow"]["created"] == 9 and m["flow"]["closed"] == 7 and m["flow"]["growing"] and m["flow"]["days"] == 10
    assert m["flow"]["since"] == "2026-10-24" and m["flow"]["start"] == "2026-09-01"
    assert forecast_joint.run(m, 20)["backlog"]["shown"] == "growing"   # the honesty bar holds at the scope too


def test_the_same_seed_gives_the_same_joint_forecast_and_its_text_says_what_is_left_out():
    a = forecast_joint.run(_two()[0], 80, seed=11)
    assert forecast.as_json(a) == forecast.as_json(forecast_joint.run(_two()[0], 80, seed=11))
    assert forecast.as_json(a) != forecast.as_json(forecast_joint.run(_two()[0], 80, seed=12))
    text = "\n".join(forecast.render(a) + forecast_joint.lines(a))
    assert "brain forecast scope:pro" in text and "UNCALIBRATED" in text
    assert "Simulated together under pro: 2 project(s), one capacity, one order" in text
    assert "links between projects resolved: 0" in text and "limits of this batch:" in text
    assert a["joint"]["left_out"] == list(forecast_joint.LEFT_OUT)


def _second_store(project, name="twin"):
    """A project at the same root with a store of its own: a copy of ``project``'s."""
    store = project.root / name / "graph"
    shutil.copytree(project.stores[0], store)
    return test_forecast.projects.Project(name=name, root=project.root, stores=[store])


def test_gather_reads_each_store_and_measures_the_capacity_once(project):
    twin = _second_store(project)
    led = test_forecast.ledger(project)
    alone = forecast.gather(project, led, test_forecast.NOW)
    m = forecast_joint.gather("pro", [project, twin], led, test_forecast.NOW)
    assert m["joint"]["projects"] == ["demo", "twin"] and len(m["items"]) == 2 * len(alone["items"])
    assert m["capacity"] == alone["capacity"] and m["ratios"] == alone["ratios"]   # the ledger's, once
    assert m["delays_h"] == alone["delays_h"]   # one root: its decisions once
    assert {i["id"].split(":")[0] for i in m["items"]} == {"demo", "twin"}
    res = forecast_joint.run(m, 60)
    assert res["runs"] == 60 and res["joint"]["ranges"][0]["dated"] == forecast.run(alone, 60)["backlog"]["dated"]
    assert res["joint"]["left_out"] == list(forecast_joint.LEFT_OUT)   # every project simulated: the limits alone
    assert "not simulated" not in "\n".join(forecast_joint.lines(res))


def test_a_store_two_projects_list_is_simulated_once_and_the_second_is_named(project):
    """As the backlog counts it (brain.backlog): its items are the first project's."""
    twin = test_forecast.projects.Project(name="twin", root=project.root, stores=project.stores)
    led = test_forecast.ledger(project)
    alone = forecast.gather(project, led, test_forecast.NOW)
    m = forecast_joint.gather("pro", [project, twin], led, test_forecast.NOW)
    assert m["joint"]["projects"] == ["demo"] and len(m["items"]) == len(alone["items"])
    res = forecast_joint.run(m, 30)
    assert res["joint"]["left_out"][0] == "twin: its store notes/graph is demo's, its items are counted there"
    assert "Simulated together under pro: 1 project(s)" in "\n".join(forecast_joint.lines(res))


def test_a_project_whose_first_store_is_shared_gives_its_next_one(project):
    """[S1] and [S1, S2]: S1 once under the first, S2 under the second, its sessions in the capacity; a link that names
    the second project finds its item in either. In the other order, S2 is not simulated, and that is said."""
    P = test_forecast.projects.Project
    own = _second_store(project, "second").stores[0]
    work = own / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8").replace("wi-", "wi-s2-"), encoding="utf-8")
    edges = own / "edges" / "work.yaml"
    edges.write_text(edges.read_text(encoding="utf-8").replace("wi-", "wi-s2-"), encoding="utf-8")
    both = P(name="both", root=project.root, stores=[*project.stores, own])
    other = _second_store(project, "other")
    nodes = other.stores[0] / "nodes" / "work.yaml"
    text = nodes.read_text(encoding="utf-8").replace("acme wi-z", "both:wi-p1")
    nodes.write_text(text + '- {id: wi-far, type: WorkItem, status: todo, title: "Far", props: {theme: "3.9", '
                     'after_external: "both:wi-s2-p1"}}\n', encoding="utf-8")
    rows = [*test_forecast.rows(), test_forecast.row("s5", "2026-11-02", ["wi-s2-h1"], 5.0)]
    for r in rows:
        r["folder"] = str(project.root)
    projs = [project, both, other]
    m = forecast_joint.gather("pro", projs, test_forecast.cost.Ledger(rows, projs), test_forecast.NOW)
    ids = {i["id"] for i in m["items"]}
    assert m["joint"]["projects"] == ["demo", "both", "other"] and {"demo:wi-p1", "both:wi-s2-p1"} <= ids
    assert "both:wi-p1" not in ids
    assert {(x["item"], x["after"]) for x in m["joint"]["linked"]} == {
        ("other:wi-ext", "demo:wi-p1"), ("other:wi-far", "both:wi-s2-p1")}
    assert m["joint"]["left_out"] == ["both: its store notes/graph is demo's, its items are counted there"]
    day = next(d for d in m["capacity"]["days"] if d["day"] == "2026-11-02")
    assert day["hours"] == 9.0   # s4's 4 h and s5's 5 h, which served an item of the second store
    m = forecast_joint.gather("pro", [both, project], test_forecast.ledger(project), test_forecast.NOW)
    assert m["joint"]["left_out"] == [
        "both: its store second/graph is not simulated: a forecast reads one store of a project",
        "demo: its store notes/graph is both's, its items are counted there"]


def test_the_command_says_what_a_chain_leaves_out_and_a_folder_that_is_missing(brain, monkeypatch, capsys):
    brain("alpha: {root: ., parent: pro}\nbeta: {root: ../beta, parent: acme}\ngamma: {root: ../gamma}\n")
    _tree(brain.root)
    m = _two()[0]
    m["joint"]["left_out"] = ["twin: its store notes/graph is alpha's, its items are counted there"]
    monkeypatch.setattr(forecast_joint, "gather", lambda *_: m)
    said = ["--root", str(brain.root), "forecast", "--scope", "pro", "--runs", "20", "--no-scan", "--critical"]
    for more, code in (([], 0), (["twin:ms-a"], 2)):   # the refusal of a milestone says where its items are
        assert cli.main([*said, *more]) == code
        assert "twin: its store notes/graph is alpha's" in capsys.readouterr().err
    away = test_forecast.projects.Project(name="away", root=brain.root / "nowhere", stores=[])
    monkeypatch.setattr(forecast_command, "_scope", lambda *_: [away])
    assert cli.main(["--root", str(brain.root), "forecast", "--no-scan"]) == 1
    assert "brain forecast away: its folder is not on this machine" in capsys.readouterr().err


def test_a_link_that_names_the_second_project_of_a_store_is_resolved_under_the_first(project):
    P = test_forecast.projects.Project
    other = _second_store(project, "other")
    work = other.stores[0] / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8").replace("acme wi-z", "twin:wi-p1"), encoding="utf-8")
    twin = P(name="twin", root=project.root, stores=project.stores)
    m = forecast_joint.gather("pro", [project, twin, other], test_forecast.ledger(project), test_forecast.NOW)
    assert m["joint"]["linked"] == [{"item": "other:wi-ext", "after": "demo:wi-p1"}]


def test_a_project_the_joint_forecast_cannot_read_is_said(project, tmp_path):
    P = test_forecast.projects.Project
    (tmp_path / "bare").mkdir()
    away = P(name="away", root=tmp_path / "nowhere", stores=[])
    bare = P(name="bare", root=tmp_path / "bare", stores=[])
    shop = P(name="shop", root=tmp_path / "bare", stores=[],
             backlog={"in": "acme:notes/graph", "where": {"repo": "shop"}})
    led = test_forecast.ledger(project)
    res = forecast_joint.run(forecast_joint.gather("pro", [away, project, bare, shop], led, test_forecast.NOW), 30)
    said = ["away: its folder is not on this machine", "bare: no graph store",
            "shop: a hosted project, its items are read only as acme's"]
    assert res["joint"]["left_out"] == [*said, *forecast_joint.LEFT_OUT]
    text = "\n".join(forecast_joint.lines(res))
    assert "not simulated under its own name:" in text and all(f"\n    {x}" in text for x in said)
    assert "limits of this batch: " + forecast_joint.LEFT_OUT[0] in text   # apart from the projects
    with pytest.raises(forecast.ForecastError, match="no project with a graph store.*away.*bare: no graph store"):
        forecast_joint.gather("pro", [away, bare], led, test_forecast.NOW)


def test_critical_takes_a_milestone_s_short_name_in_a_scope_unless_two_projects_have_it():
    beta = model(project="beta")
    beta["milestones"][0]["id"] = "ms-beta-b"
    for i in beta["items"]:
        i["milestone"] = "ms-beta-b"
    alpha = model(project="alpha")
    res = forecast_joint.run(forecast_joint.merge("pro", [alpha, beta], _shared(alpha)), 50)
    assert forecast.group_of(res, "alpha:ms-a")[0] == "alpha:ms-a"
    assert forecast.group_of(res, "ms-a")[0] == forecast.group_of(res, "a")[0] == "alpha:ms-a"
    assert forecast.group_of(res, "b")[0] == "beta:ms-beta-b" and forecast.group_of(res, "nope") is None
    assert "alpha:ms-a:" in "\n".join(forecast.critical_lines(res, "ms-a"))
    both = forecast_joint.run(_two()[0], 50)
    with pytest.raises(forecast.ForecastError, match="several milestones: alpha:ms-a, beta:ms-a"):
        forecast.critical_lines(both, "ms-a")


@pytest.mark.parametrize("told", ["", " (the schema it reads, once the review is done)", " the schema it reads"])
def test_a_link_longer_than_80_characters_still_dates_its_item(project, told):
    other = _second_store(project, "other")
    long = "wi-" + "a-long-name-" * 7 + "end"
    nodes = [s / "nodes" / "work.yaml" for s in (project.stores[0], other.stores[0])]
    nodes[0].write_text(nodes[0].read_text(encoding="utf-8").replace("wi-p1,", f"{long},"), encoding="utf-8")
    nodes[1].write_text(nodes[1].read_text(encoding="utf-8").replace("acme wi-z", f"demo:{long}{told}"),
                        encoding="utf-8")
    m = forecast_joint.gather("pro", [project, other], test_forecast.ledger(project), test_forecast.NOW)
    assert m["joint"]["linked"] == [{"item": "other:wi-ext", "after": f"demo:{long}"}]


def test_a_project_without_history_takes_the_scopes_estimates(project, tmp_path):
    root = tmp_path / "young"
    (root / "notes" / "graph" / "nodes").mkdir(parents=True)
    (root / "notes" / "graph" / "edges").mkdir()
    (root / "notes" / "graph" / "nodes" / "work.yaml").write_text(
        "- {id: wi-young-one, type: WorkItem, status: todo, title: \"Build one\", props: {priority: P1}}\n"
        "- {id: wi-young-two, type: WorkItem, status: deferred, title: \"Build two\"}\n", encoding="utf-8")
    shutil.copy(project.stores[0] / "schema.yaml", root / "notes" / "graph" / "schema.yaml")
    young = test_forecast.projects.Project(name="young", root=root, stores=[root / "notes" / "graph"])
    rows = test_forecast.ledger(project).rows
    led = cost.Ledger(rows, [project, young])
    pool = cost.history(led)
    assert len(pool) >= cost.MIN_SIMILAR
    alone = forecast.gather(young, cost.Ledger(rows, [young]), test_forecast.NOW)
    assert alone["items"][0]["hours"] is None   # alone: no finished item to estimate from
    m = forecast_joint.gather("pro", [project, young], led, test_forecast.NOW)
    row = next(i for i in m["items"] if i["id"] == "young:wi-young-one")
    assert row["basis"].startswith("scope:") and row["n"] >= cost.MIN_SIMILAR
    assert row["score"] == round(alone["items"][0]["score"] / max(row["hours"]["median"], 0.25), 4)
    assert next(i for i in m["deferred"] if i["id"] == "young:wi-young-two")["hours"] == row["hours"]
    assert "young:wi-young-one" not in {u["id"] for u in forecast_joint.run(m, 20)["gates"]["undated"]}
    # the project with a history keeps its own estimates, as alone
    kept = forecast.gather(project, led, test_forecast.NOW)["items"]
    own = {f"demo:{i['id']}": (i["hours"], i["basis"]) for i in kept}
    assert {i["id"]: (i["hours"], i["basis"]) for i in m["items"] if i["id"] in own} == own


def test_without_enough_history_in_the_scope_nothing_is_borrowed():
    young = model(project="young", history=0)
    assert forecast_joint._from_scope(young, "young", None, []) is young


def test_a_change_of_plan_on_a_node_of_several_projects_is_refused(brain, capsys):
    from brain import paths
    brain("alpha: {root: ., parent: pro}\nbeta: {root: ../beta, parent: acme}\n")
    _tree(brain.root)
    args = ["--root", str(brain.root), "forecast", "--scope", "pro", "--runs", "30", "--no-scan"]
    assert cli.main([*args, "--what-if", "nonsense that is refused"]) == 2
    assert "take one project" in capsys.readouterr().err
    assert not list((paths.brain_home() / "forecast").glob("@scope/**/latest.json"))
