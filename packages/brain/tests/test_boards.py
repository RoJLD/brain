"""The cockpit's boards (brain.boards; docs/cockpit-boards.md): panels declared as data, read only while shown, in the
text view, the JSON and the Textual app; and each board's own document."""

import json
import os
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from brain import (board_access, board_learn, board_machine, board_plan, board_projects, board_sessions, boards, cli, cockpit,
                   detail, perfmachine, pert, projects, resume, workflowruns)
from test_cockpit import _cockpit
from test_usage import _launcher, projects_dir  # noqa: F401 - a fixture


@pytest.fixture(autouse=True)
def _glyphs(monkeypatch):
    monkeypatch.setenv("TERM", "xterm-256color")


def _st(nodes, edges=()):
    return resume.Store({n["id"]: n for n in nodes}, [dict(zip(("from", "type", "to"), e)) for e in edges])


def _wi(i, status="todo", **props):
    return {"id": i, "type": "WorkItem", "status": status, "title": f"Title of {i}", "props": props}


def _ms(i, status="pending", **props):
    return {"id": i, "type": "Milestone", "status": status, "title": f"Title of {i}", "props": props}


# --- the framework ---

def test_every_board_is_declared_whole():
    for name, b in cockpit.BOARDS.items():
        assert b.group in boards.GROUPS and set(b.help) == {"what", "from", "read", "detail"} and set(b.title) == {"en", "fr"}
        assert cockpit.panel_tab(name) != "overview" and name in cockpit.HELP
        if isinstance(b, boards.Table):
            assert b.wide in b.columns and set(b.sort_columns.values()) <= set(b.sorts)
            assert set(b.keep) <= set(b.filters) and all(v[0] == boards.ALL for v in b.filters.values())


def test_a_tree_filters_by_tag_and_words_and_keeps_what_holds_them():
    kids = [boards.node("b", "x", "one apple", tags=["hot"]), boards.node("c", "x", "two  pears", fold=True,
                                                                          children=[boards.node("d", "x", "deep apple")])]
    tree = [boards.node("a", "x", "root", kids)]
    assert [n["key"] for n, _ in boards.walk(boards.only(tree, "hot"))] == ["a", "b"]
    found = boards.only(tree, words="deep")
    assert [(n["key"], n.get("fold")) for n, _ in boards.walk(found)] == [("a", False), ("c", False), ("d", None)]
    assert [n["key"] for n, _ in boards.walk(boards.only(tree, words="two  pears"))] == ["a", "c", "d"]   # named: all it holds
    doc = {"projects": [{"project": "demo", "trees": {"t": tree}}]}
    assert boards.lines(doc, "t", 80) == ["  └─ root", "     ├─ one apple", "     └─ two  pears  (1 folded)"]


def test_a_tree_is_drawn_in_words_on_a_console_without_glyphs(monkeypatch):
    monkeypatch.setenv("TERM", "linux")
    doc = {"projects": [{"project": "demo", "trees": {"t": [boards.node("a", "x", "root", [boards.node("b", "x", "k")])]}}]}
    assert boards.lines(doc, "t", 80) == ["  `- root", "     `- k"] and boards.spark([0, 4, 8]) == ".+@"


def test_a_board_is_read_only_while_it_is_shown(tmp_path, monkeypatch, store):
    cp = _cockpit(tmp_path, monkeypatch, store)
    assert not set(cp.refresh()) & set(cockpit.BOARDS)   # none wanted, none read
    assert cp.want(("qtree",)) is True
    assert cp.refresh() == {"qtree"} and cp.refresh() == set()
    assert cp.want(("qtree",)) is False                  # already there
    with (store / "nodes" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write("- {id: wi-six, type: WorkItem, status: todo, title: \"Sixth\"}\n")
    cp.refresh()
    assert cp.want(("lessons",)) is True and "lessons" in cp.refresh() and "lessons" in cp.snapshot()["panels"]


def test_the_text_view_reads_the_boards_of_its_tab(tmp_path, monkeypatch, store):
    import io
    cp, out = _cockpit(tmp_path, monkeypatch, store), io.StringIO()
    monkeypatch.setattr(cp, "probe", lambda now=None: None)
    for tab, view in (("lessons", None), ("queue", "tree"), ("projects", "portfolio"), ("resources", None)):
        cockpit.watch(cp, 0, 300, out=out, ticks=2, tab=tab, view=view)
        assert cockpit.printed(tab, view)[0] in cp.snapshot()["panels"]
    assert "not read yet" not in out.getvalue()


def test_a_board_that_changes_with_time_does_not_hold_the_others(tmp_path, monkeypatch, store):
    cp, n = _cockpit(tmp_path, monkeypatch, store), iter(range(99))
    cp.refresh()
    monkeypatch.setitem(cockpit.BOARDS, "families", boards.Tree(
        "families", {"en": "F", "fr": "F"}, lambda cp: {"projects": [], "n": next(n)}, "tick", cockpit.HELP["families"], "-"))
    cp.want(("families",))
    cp.graphs_due = cp.due_owed = True
    for _ in range(4):
        assert "families" in cp.refresh()
    assert not cp.graphs_due and not cp.due_owed


def test_an_idle_session_s_tasks_are_asked_again_and_a_few_at_a_time(tmp_path, monkeypatch):
    from brain import background
    said, asked, clock = {"b": [{"task": "t"}]}, [], [0.0]
    monkeypatch.setattr(background, "awaited", lambda sid: asked.append(sid) or said.get(sid, []))
    monkeypatch.setattr(cockpit.time, "monotonic", lambda: clock[0])
    s = cockpit.Sessions(lambda folder: "demo")
    f = tmp_path / "x.jsonl"

    def tick(left):
        s._left = left
        return [bool(s._awaited({"session_id": x, "state": "idle"}, f)) for x in "abc"]
    assert tick(0) == [False] * 3 and asked == []
    assert tick(2) == [False, True, False] and asked == ["a", "b"]
    assert tick(2) == [False, True, False] and asked == ["a", "b", "c"]
    said.clear()                # it passed its limit: the transcript does not change
    assert tick(None) == [False, True, False] and len(asked) == 3
    clock[0] += cockpit.AWAITED_S
    assert tick(2) == [False] * 3 and asked[3:] == ["b"]


def test_a_board_that_cannot_be_read_says_it_and_keeps_its_last_content(tmp_path, monkeypatch, store):
    cp = _cockpit(tmp_path, monkeypatch, store)
    cp.want(("qtree",))
    cp.refresh()
    kept = cp.snapshot()["panels"]["qtree"]

    def broken(_):
        raise ValueError("no such thing")
    monkeypatch.setitem(cockpit.BOARDS, "qtree", boards.Tree("qtree", {"en": "Queue", "fr": "File"}, broken, "graph",
                                                             cockpit.HELP["qtree"], "nothing"))
    cp.owed = {"qtree"}
    assert "qtree" in cp.refresh()
    snap = cp.snapshot()
    assert snap["panels"]["qtree"] == kept and "no such thing" in snap["errors"]["qtree"]["error"]
    assert any("read failed" in x for x in cockpit.render(snap, tab="queue", view="tree"))


@pytest.mark.parametrize("tab,view", [(t, v) for t in cockpit.TABS for v, ps in cockpit.TABS[t]["views"].items()
                                      if set(ps) & set(cockpit.BOARDS)])
def test_each_view_prints_in_text_and_in_json(tmp_path, monkeypatch, store, capsys, tab, view):
    _cockpit(tmp_path, monkeypatch, store)
    name = cockpit.TABS[tab]["views"][view][0]
    args = ["tui", "--project", "demo", "--once", "--quick", "--tab", tab, "--view", view]
    assert cli.main(args) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[2].startswith(cockpit.title(name)) and len(out) > 3   # its title, then its rows or why it has none
    assert cli.main([*args, "--json"]) == 0
    panels = json.loads(capsys.readouterr().out)["panels"]
    assert name in panels and not {*cockpit.BOARDS} & {*panels} - {name}


def test_an_axis_is_its_own_tab_s(tmp_path, monkeypatch, store, capsys):
    _cockpit(tmp_path, monkeypatch, store)
    assert cli.main(["tui", "--project", "demo", "--once", "--quick", "--tab", "queue", "--axis", "project"]) == 0
    assert "demo (1)" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="one of band, project"):
        cli.main(["tui", "--project", "demo", "--once", "--tab", "queue", "--axis", "waves"])


def test_the_saved_axis_of_a_tab_is_read_back(brain_home):
    cockpit.save_state({"tabs": {"queue": {"view": "tree", "axis": "project"}, "sessions": {"view": "tree", "axis": "band"}}})
    assert cockpit.load_state()["tabs"] == {"queue": {"view": "tree", "axis": "project"}, "sessions": {"view": "tree"}}


# --- the plan's trees ---

def test_the_queue_tree_puts_what_waits_under_each_entry():
    held = [{"id": "wi-a", "type": "WorkItem", "title": "A", "priority": "P1", "slack_days": 2, "slip": None, "p50": ""},
            {"id": "ms-x", "type": "Milestone", "title": "X", "priority": "", "slip": 0.5, "p50": "2026-12-01"}]
    groups = [{"project": "demo", "entries": [
        {"id": "ddr-a", "kind": "decision", "title": "Pick", "band": "now", "score": 2.5, "unblocks": 2, "held": held,
         "blocking": True, "recommended": "A"},
        {"id": "ddr-b", "kind": "action", "title": "Do", "band": "later", "score": None, "unblocks": 0, "held": []}]}]
    trees = board_plan.queue_trees(groups)
    (now, later), (demo,) = trees["band"], trees["project"]
    assert now["label"] == "now (1)" and later["children"][0]["label"] == "-  action  Do"
    (entry,) = now["children"]
    assert entry["label"] == "2.5  decision  Pick  -> A  (2 held up)" and entry["tags"] == ["blocking"]
    assert [c["label"] for c in entry["children"]] == ["P1 wi-a  A  slack 2 d",
                                                       "◆ ms-x  p50 2026-12-01  slips 0.5 d per day of waiting"]
    assert entry["children"][1]["open"]["panel"] == "milestones" and len(demo["children"]) == 2


def test_the_frontier_tree_goes_three_steps_and_names_a_repeat_once():
    st = _st([_wi("wi-a", priority="P0"), _wi("wi-b"), _wi("wi-c"), _wi("wi-d"), _wi("wi-e"), _wi("wi-z"), _wi("wi-done", "done"),
              _ms("ms-x")],
             [("wi-b", "depends_on", "wi-a"), ("wi-c", "depends_on", "wi-b"), ("wi-c", "depends_on", "wi-z"),
              ("wi-d", "depends_on", "wi-c"), ("wi-e", "depends_on", "wi-d"), ("wi-done", "depends_on", "wi-a"),
              ("wi-a", "part_of", "ms-x"), ("wi-z", "part_of", "ms-x")])
    fc = {"milestones": [{"id": "ms-x", "chain": {"items": ["wi-b"]}}]}
    a, z = board_plan.frontier_tree(st, [{"id": "wi-a"}, {"id": "wi-z"}], "demo", fc)
    rows = [(n["id"], d) for n, d in boards.walk([a])]
    assert rows == [("wi-a", 0), ("wi-b", 1), ("wi-c", 2), ("wi-d", 3), ("ms-x", 1)]
    by = {n["id"]: n for n, _ in boards.walk([a])}
    assert by["wi-b"]["tags"] == ["critical"] and "waits on 1 more" in by["wi-c"]["label"]
    assert "1 more behind it" in by["wi-d"]["label"]
    assert all("(see above)" in n["label"] and not n["children"] for n in z["children"])


def test_the_network_has_ranks_floats_and_the_critical_chain():
    st = _st([_ms("ms-demo-x"), *(_wi(f"wi-{k}") for k in "abcd"), _wi("wi-gone", "done")],
             [(f"wi-{k}", "part_of", "ms-demo-x") for k in ("a", "b", "c", "d", "gone")]
             + [("wi-b", "depends_on", "wi-a"), ("wi-c", "depends_on", "wi-a"), ("wi-d", "depends_on", "wi-b"),
                ("wi-d", "depends_on", "wi-c"), ("wi-a", "depends_on", "wi-gone")])
    fc = {"items": [{"id": f"wi-{k}", "hours": {"p50": h}} for k, h in zip("abcd", (1, 4, 2, 1))],
          "milestones": [{"id": "ms-demo-x", "chain": {"items": ["wi-a", "wi-b"]}}]}
    net = pert.network(st, fc, "ms-demo-x")
    got = {n["id"]: (n["rank"], n["early"], n["late"], n["float"], n["network_critical"], n["critical"]) for n in net["nodes"]}
    assert got == {"wi-a": (1, 0, 0, 0, True, True), "wi-b": (2, 1, 1, 0, True, True), "wi-c": (2, 1, 3, 2, False, False),
                   "wi-d": (3, 5, 5, 0, True, False)}
    assert net["hours"] == 6
    wide, narrow = pert.lines(net, 130, "demo"), pert.lines(net, 80, "demo")
    assert wide[1].split() == ["rank", "1", "rank", "2", "rank", "3"] and "float 2 h" in "\n".join(wide)
    assert narrow[1].strip().startswith("◆ a  1 h") and any("◇ d (above)" in x for x in narrow)
    assert '"wi-a" -> "wi-b";' in pert.dot(net) and "style=bold" in pert.dot(net)
    assert pert.find(st, "x", "demo") == pert.find(st, "ms-demo-x") == "ms-demo-x" and pert.find(st, "nope", "demo") is None


def test_a_network_without_every_hour_has_no_float_and_a_cycle_is_cut():
    st = _st([_ms("ms-x"), _wi("wi-a"), _wi("wi-b")], [("wi-a", "part_of", "ms-x"), ("wi-b", "part_of", "ms-x"),
                                                       ("wi-a", "depends_on", "wi-b"), ("wi-b", "depends_on", "wi-a")])
    net = pert.network(st, {"items": [{"id": "wi-a", "hours": {"p50": 1}}]}, "ms-x")
    assert net["cycle"] and net["hours"] is None and all(n["float"] is None for n in net["nodes"])
    assert "a cycle of depends_on left out" in pert.heading(net)
    assert pert.network(st, None, "ms-none")["nodes"] == [] and pert.lines(pert.network(st, None, "ms-none"))


def test_the_command_lines_of_the_trees(tmp_path, monkeypatch, store, capsys):
    _cockpit(tmp_path, monkeypatch, store)
    assert cli.main(["--project", "demo", "milestone", "pert"]) == 0
    assert cli.main(["--project", "demo", "milestone", "pert", "ms-x", "--json"]) == 0
    assert json.loads(capsys.readouterr().out.split("\n", 1)[1])["networks"][0]["id"] == "ms-x"
    assert cli.main(["--project", "demo", "milestone", "pert", "ms-x", "--dot"]) == 0
    assert capsys.readouterr().out.startswith('digraph "ms-x"')
    assert cli.main(["--project", "demo", "milestone", "pert", "ms-none"]) == 1
    capsys.readouterr()
    assert cli.main(["queue", "--project", "demo", "--no-transcripts", "--tree"]) == 0
    assert cli.main(["queue", "--project", "demo", "--no-transcripts", "--tree", "--axis", "project", "--json"]) == 0
    assert '"trees"' in capsys.readouterr().out


# --- the sessions' families and their workflows ---

def _row(sid, key, state="running", parent="", cost=1.0, **more):
    return {"session_id": sid, "host_id": "", "name": sid, "key": key, "parent_key": parent, "state": state, "project": "demo",
            "role": "solo", "title": f"T {sid}", "branch": "", "step": "", "age_s": 5, "cost_usd": cost, "ctx_pct": None, **more}


def _families(rows, seen=()):
    return board_sessions.read(SimpleNamespace(panels={"sessions": {"rows": rows}}, kept={}, scope="demo",
                                               sessions=SimpleNamespace(seen=dict.fromkeys(seen))))


def test_a_family_adds_up_its_children_and_a_cycle_ends():
    rows = [_row("boss", "k1", cost=2), _row("kid", "k2", "asking", "k1"), _row("grandkid", "k3", "idle", "k2",
                                                                                 background=[{"task": "t"}]),
            _row("alone", "", "ended"), _row("x", "k8", parent="k9"), _row("y", "k9", parent="k8")]
    doc = _families(rows)
    master = doc["projects"][0]["trees"]["master"]
    assert [n["id"] for n in master] == ["boss", "alone", "x"]
    boss = master[0]
    assert "$4.00" in boss["label"] and "children 1 asking, 1 waiting" in boss["label"]
    assert [c["id"] for c in boss["children"]] == ["kid"] and boss["children"][0]["children"][0]["id"] == "grandkid"
    assert doc["projects"][0]["trees"]["project"][0]["label"] == "demo  3 families"
    assert [n["id"] for n in boards.only(master, "open")] == ["boss", "x"]


def test_a_workflow_is_under_the_session_that_launched_it(projects_dir):
    main = _launcher(projects_dir)
    run = main.with_suffix("") / "subagents" / "workflows" / "wf_run1"
    push = {"type": "assistant", "timestamp": "2026-11-09T11:30:00Z", "message": {
        "id": "y9", "role": "assistant", "model": "m", "usage": {"input_tokens": 1, "output_tokens": 1}, "content": [
            {"type": "tool_use", "id": "t", "name": "Bash", "input": {"command": "git push && gh pr create -t x"}}]}}
    with (run / "agent-w02.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(push) + "\n")
    doc = _families([_row("boss", "k1")], seen=[str(main)])
    (boss,) = doc["projects"][0]["trees"]["master"]
    (flow,) = boss["children"]
    assert doc["workflows"] == 1 and "workflow wf_run1" in flow["label"] and "1/3 agents done" in flow["label"]
    assert "wrote 1 PR, 1 push" in flow["label"] and len(flow["children"]) == 3 and flow["fold"]
    assert "Implement: 0 of 1 agents done" in flow["detail"][0][1]
    assert flow["action"]["steps"][0][:5] == ["brain", "msg", "send", "--to", "session:boss"]


def test_a_transcript_is_read_from_where_it_was_and_a_silent_agent_is_stale(projects_dir):
    main = _launcher(projects_dir)
    run = main.with_suffix("") / "subagents" / "workflows" / "wf_run1"
    reader, now = workflowruns.Reader(), time.time()
    (first,) = reader.runs(main, now)
    at = reader.files[str(run / "agent-w01.jsonl")]["at"]
    assert at == (run / "agent-w01.jsonl").stat().st_size and first["tokens"] > 0
    assert reader.runs(main, now)[0] == first                       # the same files: the same answer, nothing counted twice
    for f in run.glob("agent-*.jsonl"):
        os.utime(f, (now - 3600, now - 3600))
    (late,) = reader.runs(main, now)
    assert late["state"] == "stale" and {m["state"] for m in late["members"]} == {"stale", "done"}
    (run / "agent-w01.jsonl").write_text("not json\n", encoding="utf-8")   # written again, shorter
    assert reader.runs(main, now)[0]["tokens"] < first["tokens"]
    assert workflowruns.wrote_text({"wrote": {"push": 2, "PR": 2, "merge": 1}}) == "2 pushes, 2 PRs, 1 merge"


# --- lessons and tests ---

def _lesson(i, status="open", seen=1, severity="high", recurred=False, **more):
    return {"id": i, "project": "demo", "status": status, "title": f"L {i}", "seen": seen, "caught": 0, "last_caught": "",
            "severity": severity, "signal": "ci-red", "check": "a check", "trigger": "t", "anti_pattern": "", "rule": "", "prs": "",
            "learned": "2026-11-01", "last_seen": "2026-11-20", "learned_from": ["wi-one"], "enforced_by": [], "led_to": [],
            "fixed_on": "", "recurred_since_fix": recurred, "why_not_script": "", "source": "", **more}


def test_the_lessons_put_a_recurrence_first_and_say_the_friction(monkeypatch, tmp_path):
    led = [{"id": "wi-fix", "status": "done", "pr": "#9", "done": "2026-11-05"}]
    rows = [_lesson("les-a", seen=9), _lesson("les-b", "regressed", recurred=True, led_to=led, fixed_on="2026-11-05")]
    for r in rows:
        r.pop("project")
    monkeypatch.setattr(board_learn.lessons, "store_of", lambda p: tmp_path)
    monkeypatch.setattr(board_learn.lessons, "rows", lambda s: [dict(r) for r in rows])
    monkeypatch.setattr(board_learn.lessons, "friction", lambda s: [{"week": "2026-W45", "items": 2, "points": 8, "mean": 4},
                                                                    {"week": "2026-W46", "items": 2, "points": 4, "mean": 2}])
    st = _st([_wi("wi-one", retro="2026-11-02: 4 points")])
    cp = SimpleNamespace(found=[SimpleNamespace(name="demo")], stores={"demo": st})
    doc = board_learn.read_lessons(cp)
    assert [r["id"] for r in cockpit.shown("lessons", doc, {})] == ["les-b", "les-a"]
    assert [r["id"] for r in cockpit.shown("lessons", doc, {"recurred": "yes"})] == ["les-b"]
    assert cockpit.heading("lessons", doc) == "Lessons (2, 1 open, 1 regressed, 1 recurred since the fix, friction 2.0 per retro █▅)"
    d = detail.of("lessons", cockpit.entries("lessons", doc)[1])
    said = dict(d["sections"])
    assert said["Led to"] == ["wi-fix [done] #9, done 2026-11-05"] and said["Learned from"] == ["wi-one: 2026-11-02: 4 points"]
    (b, a) = board_learn.read_lineage(cp)["projects"][0]["trees"]["lineage"]
    assert [n["kind"] for n, _ in boards.walk([b])] == ["lesson", "item", "proof", "recurrence"] and a["children"] == []


def test_the_tests_say_what_they_cover_and_what_has_none(tmp_path):
    (tmp_path / "coverage").mkdir()
    (tmp_path / "coverage" / "demo.json").write_text(json.dumps({
        "percent": 80.5, "commit": "abc", "measured": "2026-11-20", "test_modules": ["tests/test_a.py"]}), encoding="utf-8")
    st = _st([{"id": f"test:demo:{p}", "type": "Test", "status": "active", "title": p, "props": {"framework": "pytest", "cases": n}}
              for p, n in (("tests/test_a.py", 3), ("tests/integration/test_b.py", 2))]
             + [{"id": "test:demo:tests", "type": "Test", "title": "tests/", "props": {"modules": 2, "cases": 5}}]
             + [{"id": f"feat-{k}", "type": "Feature", "status": "have", "title": k, "props": {}} for k in "ab"],
             [("feat-a", "tested_by", "test:demo:tests/test_a.py")])
    doc = board_learn.tests_of(st, tmp_path)
    assert [(r["category"], r["features"], r["measured"]) for r in sorted(doc["rows"], key=lambda r: -r["cases"])] == [("unit", ["feat-a"], True),
                                                                                    ("integration", [], False)]
    assert [f["id"] for f in doc["untested"]] == ["feat-b"] and doc["repos"]["demo"]["percent"] == 80.5
    panel = {"projects": [{"project": "demo", "last_run": None, **doc}]}
    assert cockpit.heading("tests", panel) == ("Tests (2 modules, 5 cases, demo 80.5 % covered on 2026-11-20, 1 features "
                                               "without a test)")
    assert [r["path"] for r in cockpit.shown("tests", panel, {"measured": "no"})] == ["tests/integration/test_b.py"]
    assert board_learn.tests_of(st, None)["repos"] == {}


# --- the projects ---

def _project(tmp_path, name, nodes, edges="", generated="", **kw):
    s = tmp_path / name / "notes" / "graph"
    (s / "nodes").mkdir(parents=True)
    (s / "edges").mkdir()
    (s / "nodes" / "work.yaml").write_text(nodes, encoding="utf-8")
    (s / "edges" / "work.yaml").write_text(edges, encoding="utf-8")
    (s / "edges" / "_generated_links.yaml").write_text(generated, encoding="utf-8")
    return projects.Project(name, tmp_path / name, stores=[s], **kw)


def test_the_links_between_two_projects_keep_their_tier_and_their_evidence(tmp_path):
    a = _project(tmp_path, "a", "- {id: wi-a, type: WorkItem, status: todo, title: A}\n",
                 "- {from: wi-a, to: wi-b, type: depends_on}\n- {from: wi-a, to: wi-nowhere, type: depends_on}\n",
                 "- {from: wi-a, to: wi-b, type: about}\n")
    b = _project(tmp_path, "b", "- {id: wi-b, type: WorkItem, status: todo, title: B}\n")
    c = _project(tmp_path, "c", "- {id: wi-c, type: WorkItem, status: todo, title: C}\n")
    reg = {"a": a, "b": b, "c": c}
    (row, went) = board_projects.links(reg, {"a", "b", "c"}, {"c": {"lineage": [{"split_from": "b", "at": "2026-11-01"}]}})
    assert (row["a"], row["b"], row["declared"], row["derived"]) == ("a", "b", 1, 1)
    assert row["evidence"] == ["wi-a depends_on wi-b [declared]", "wi-a about wi-b [derived]"]
    assert (went["a"], went["b"], went["evidence"]) == ("b", "c", ["c split from b (2026-11-01) [declared]"])
    assert board_projects.links(reg, {"c"}) == []   # neither end in the scope


def test_a_personal_project_is_not_named_to_an_agent(tmp_path, monkeypatch, store):
    cp = _cockpit(tmp_path, monkeypatch, store)
    cp.refresh()
    monkeypatch.setattr(board_projects.agenda, "unseen", lambda root=None, cwd=None: board_projects.scopes.Sphere(frozenset({"demo"})))
    for read in (board_projects.read_tree, board_projects.read_links, board_projects.read_portfolio):
        doc = read(cp)
        rows = [x for g in doc["projects"] for x in (g.get("rows") or (g.get("trees") or {}).get("tree") or [])]
        assert rows == []


def test_a_store_a_visible_project_shares_names_nothing_hidden(tmp_path, monkeypatch, store):
    cp = _cockpit(tmp_path, monkeypatch, store)
    hid = _project(tmp_path, "hid", "- {id: wi-secret, type: WorkItem, status: todo, title: S}\n")
    both = _project(tmp_path, "both", "- {id: wi-b, type: WorkItem, status: todo, title: B}\n")
    both.stores.append(hid.stores[0])
    other = _project(tmp_path, "other", "- {id: wi-o, type: WorkItem, status: todo, title: O}\n",
                     "- {from: wi-o, to: wi-secret, type: depends_on}\n- {from: wi-o, to: wi-b, type: depends_on}\n")
    cp.choices = {p.name: p for p in (hid, both, other)}
    cp.projs = [hid, both, other]
    cp.refresh()
    tree = board_projects.scopes.Tree()
    for n, parent in (("box", board_projects.scopes.GLOBAL), ("hid", "box"), ("both", "box"), ("other", "box")):
        tree.nodes[n] = board_projects.scopes.Node(n, "", "container" if n == "box" else "project", parent)
    monkeypatch.setattr(board_projects.scopes, "load", lambda root=None: tree)
    monkeypatch.setattr(board_projects.agenda, "unseen", lambda root=None, cwd=None: board_projects.scopes.Sphere(
        frozenset({"hid"}), frozenset({projects._norm(hid.stores[0].resolve())})))
    doc = board_projects.read_tree(cp)
    text = json.dumps([doc, board_projects.read_links(cp), board_projects.read_portfolio(cp)])
    assert "2 projects" in text and "wi-secret" not in text and "hid" not in text.replace(str(tmp_path), "")
    assert "both  1 open" in text.replace("  project", "") and "wi-o depends_on wi-b" in text


def test_the_links_follow_every_file_they_come_from(tmp_path, monkeypatch, store):
    cp = _cockpit(tmp_path, monkeypatch, store)
    a = _project(tmp_path, "a", "- {id: wi-a, type: WorkItem, status: todo, title: A}\n")
    b = _project(tmp_path, "b", "- {id: wi-b, type: WorkItem, status: todo, title: B}\n")
    cp.choices, cp.projs = {"a": a, "b": b}, [a, b]
    seen = board_projects._seen(cp)
    assert board_projects._links(cp, seen) == []
    (a.stores[0] / "edges.yaml").write_text("- {from: wi-a, to: wi-b, type: depends_on}\n", encoding="utf-8")
    assert [r["id"] for r in board_projects._links(cp, seen)] == ["a~b"]


def test_the_projects_tab_writes_no_workspace(tmp_path, monkeypatch, store, brain_home):
    cp = _cockpit(tmp_path, monkeypatch, store)
    cp.refresh()
    board_projects.read_tree(cp)
    board_projects.read_portfolio(cp)
    assert not list(brain_home.glob("cache/workspace/*"))


def test_the_portfolio_says_the_stage_the_gates_and_the_records(tmp_path, monkeypatch, store):
    cp = _cockpit(tmp_path, monkeypatch, store)
    cp.refresh()
    st = cp.stores["demo"]
    st.nodes["ddr-open"] = {"id": "ddr-open", "type": "DDR", "status": "pending", "title": "q"}
    st.nodes["req-1"] = {"id": "req-1", "type": "Requirement", "status": "open", "title": "r"}
    st.edges.append({"from": "wi-one", "type": "gated_by", "to": "ddr-open"})
    row = board_projects.portfolio_row(cp, cp.found[0])
    assert row["gates"] == ["ddr-open: holds 1 open item"] and row["records"] == {"Requirement": 1}
    assert row["open"] >= 2 and row["banner"].startswith("workspace: demo")
    said = dict(detail.of("portfolio", row)["sections"])
    assert said["Records beyond the common types"] == ["1 Requirement"]


# --- the machine's day ---

def test_the_day_s_curves_weigh_each_sample_by_its_time_and_leave_a_gap_blank():
    since = datetime(2026, 11, 20, tzinfo=timezone.utc)
    lo = since.timestamp()
    pts = [perfmachine.Point(at=lo + 60, start=lo, cpu=10.0, memory=50.0), perfmachine.Point(at=lo + 240, start=lo + 60, cpu=90.0)]
    got = board_machine.curves(pts, since, since + timedelta(hours=1), bins=4)
    assert got == {"cpu": [70.0, None, None, None], "memory": [50.0, None, None, None]}
    (line,) = board_machine._curve("CPU", got["cpu"], 60)
    assert "max 70 %" in line
    assert board_machine.lines({"report": None, "why": "no sample"}, 80) == ["no sample"]


def test_the_ledger_of_the_machine_is_joined_at_most_once_a_minute(monkeypatch, brain_home):
    cp, calls = SimpleNamespace(kept={}), []
    monkeypatch.setattr(perfmachine, "read_samples", lambda *a: calls.append(a) or ({}, {}, None))
    monkeypatch.setattr(perfmachine, "_pick_host", lambda asked, hosts: "here")
    assert board_machine.read(cp)["why"].startswith("no sample") and board_machine.read(cp) and len(calls) == 1


# --- the permissions ---

def test_the_rules_and_requests_are_the_commands_own(monkeypatch):
    shown = {"machine": "here", "errors": ["a broken line"], "files": [{"file": "settings.json", "missing": {"allow": ["x"]}}],
             "rules": [{"rule": "Bash(x)", "verdict": "deny", "shadowed_by": [], "sources": [
                 {"level": "project", "scope": "demo", "where": "permissions.yaml", "why": "w", "duration": "indefinite"}],
                 "overridden": [{"verdict": "allow", "level": "global", "scope": "-", "where": "base"}]}]}
    monkeypatch.setattr(board_access.permissions, "load", lambda root: object())
    monkeypatch.setattr(board_access.permissions, "context", lambda m, name: name)
    monkeypatch.setattr(board_access.permissions, "show", lambda m, c: shown)
    cp = SimpleNamespace(found=[SimpleNamespace(name="demo")], root=None, scanned=None)
    doc = board_access.read_rules(cp)
    assert doc["notes"] == ["settings.json: 1 rule(s) not written there (brain permissions sync)", "a broken line"]
    assert cockpit.heading("rules", doc) == "Permission rules (1, 1 deny)"
    assert cockpit.choices("rules", "level", doc) == ("all", "project")
    (row,) = cockpit.entries("rules", doc)
    assert dict(detail.of("rules", row)["sections"])["Overrides"] == ["allow by global - (base)"]
