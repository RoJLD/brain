"""wi-brain-engine-debt, batch 9: brain.cost's and brain.links' hotspots in steps, and brain usage's text in
brain.usage_text. The behaviour tests pass on the code before the split too: an item's actual shared among the items
a session served, a brief's budget and size as written, the report's tables each under its title, the command's
three subcommands, a Hook's scripts, a test module's cases and pytest's testpaths."""

import json

import pytest

from brain import cli, cost, links, usage

import test_cost
from test_cost import ledger, row
from test_inventory import mem

project = test_cost.project   # the fixture: a project whose backlog holds wi-a to wi-e


def test_an_actual_shares_each_session_among_the_items_it_served(project):
    led = ledger(project, [
        row("s1", usd=10.0, closed=["wi-a", "wi-b"], active_s=1000, tokens={"output": 400},
            sub_tokens={"output": 100}, context={"peak": 200_000}, phases={"build": {"cost": 10.0}},
            signals={"merges": 2, "plan_first": 5, "plan_last": 3}),
        row("s2", usd=4.0, closed=["wi-a"], active_s=200, tokens={"output": 10}, context={"peak": 350_000},
            phases={"build": {"cost": 1.0}, "review": {"cost": 3.0}}, brief={"side": True, "budget": 600_000,
                                                                             "chars": 9000, "class": "strategic"},
            signals={"merges": 1, "plan_first": 2, "plan_last": 6}),
    ])
    a = cost.actual(led.items["wi-a"])
    assert a["cost"] == pytest.approx(9.0) and a["output"] == 260 and a["active_s"] == 700   # 10/2 + 4
    assert a["peak"] == 350_000 and a["budget"] == 600_000 and a["chars"] == 9000
    assert a["phases"] == {"build": pytest.approx(6.0), "review": pytest.approx(3.0)}
    # the signals summed; a plan that shrank adds no growth; plan_first and plan_last themselves are not summed
    assert a["signals"] == {"merges": 3, "plan_growth": 4, "sessions": 2}
    assert a["sessions"] == 2 and a["session_ids"] == ["s1", "s2"]
    b = cost.actual(led.items["wi-b"])
    assert b["cost"] == pytest.approx(5.0) and b["sessions"] == 1 and b["class"] == "standard"


def test_a_brief_s_budget_size_and_class_are_read_as_written(project):
    led = ledger(project, [row("s1", closed=["wi-a"])])
    t = cost.target_of(led, "Build wi-a again.\n- **size:** XL\n**Task class:** strategic, context budget 1,5M")
    assert (t["id"], t["size"], t["class"], t["budget"], t["theme"]) == ("wi-a", "XL", "strategic", 1_500_000, "3.9")
    t = cost.target_of(led, "Nothing known, context budget: 400k", "trivial")
    assert (t["id"], t["size"], t["class"], t["budget"], t["store"]) == ("", "", "trivial", 400_000, None)
    t = cost.target_of(led, "size: Q, no budget")
    assert t["size"] == "" and t["budget"] is None and t["class"] == "standard"
    it = cost.target_of(led, "wi-a ", "trivial")   # an item id: its props and sessions
    assert it["id"] == "wi-a" and it["class"] == "trivial" and it["budget"] == 400_000 and it["chars"] == 2000


def test_an_item_s_backtest_and_its_class_pool(project):
    led = ledger(project, [
        row("s1", "2026-10-30", usd=10.0, closed=["wi-a"]),
        row("s2", "2026-10-31", usd=20.0, closed=["wi-b"], cls="trivial"),
        row("s3", "2026-11-01", usd=30.0, closed=["wi-c"]),
        row("s4", "2026-11-02", usd=40.0, closed=["wi-d"]),
    ])
    rv = cost.review(led, "wi-a")   # nothing finished before it: no backtest
    assert rv["backtest"] == {"usd": None, "basis": "all", "n": 0} and rv["estimate"] is None and rv["source"] == ""
    rv = cost.review(led, "wi-d")
    assert rv["backtest"]["n"] == 3 and rv["source"] == "backtest" and rv["pool"] == 2   # wi-a and wi-c: standard
    assert cost.review(led, "wi-b")["pool"] == 3   # alone in its class: every other finished item


def _rep(tables: dict) -> dict:
    return {"since": "", "until": "", "sessions": 0, "cost": 0.0, "tokens": {}, "plans": [], "unpriced": 0,
            "start": {"n": 0}, "agents": None, "tables": tables}


def test_each_table_under_its_title_and_an_empty_one_says_none():
    dims = ("sequences", "workflow", "agent", "role", "session", "day", "item", "phase", "family", "project")
    text = cost.render_report(_rep({d: [] for d in dims}))
    titles = [x for x in text if x.startswith(("By", "Script"))]
    assert titles == [f"Script candidates: 3-step sequences in {cost.SEQ_SESSIONS}+ sessions",
                      "By workflow run: its agents, the session that launched it",
                      "By agent label: the subagents and the workflow agents",
                      "By agent role: the subagents and the workflow agents", "By session", "By day",
                      "By item: per session", "By phase: per session using it", "By family: per session",
                      "By project: per session"]
    assert text.count("  none") == 4   # sequences, workflow, agent, role


def test_a_group_table_s_rows_their_extra_and_the_top():
    item = {"key": "wi-a", "total": 3.0, "share": 0.75, "n": 2, "median": 1.5, "p25": 1.0, "p75": 2.0, "p90": 2.0,
            "cls": "", "status": "done", "sessions": 2, "peak": 300_000, "budget": 400_000, "unit": "item"}
    part = {"key": "Bash", "total": 1.0, "share": 0.25, "n": 1, "calls": 7}
    agent = {"key": "verify", "total": 2.0, "share": 0.5, "n": 3, "kind": "workflow", "runs": 2,
             "models": {"claude-sonnet-x": 3}, "expected": "sonnet", "off": 1, "unknown": 1}
    text = "\n".join(cost.render_report(_rep({"item": [item, {**item, "key": "wi-b"}], "tool": [part],
                                              "role": [agent]}), top=1))
    assert "By item (top 1 of 2): per item" in text and "wi-b" not in text
    assert "- done 2 sess peak 300k/400k" in text and "median $1.50 (p25-p75 $1.00-$2.00, p90 $2.00)" in text
    assert "7 call(s)" in text
    assert "workflow, 2 run(s)  sonnet-x 3  (map sonnet: 1 off, 1 unknown)" in text


def test_a_session_row_and_a_day_row():
    sess = {"key": "abcd1234", "total": 2.0, "share": 0.5, "project": "demo-project-long", "cls": "standard-ish",
            "peak": 300_000, "budget": 400_000, "active_s": 5400, "parent": "p1", "items": ["wi-a", "wi-b", "wi-c"],
            "title": "T"}
    day = {"key": "2026-11-01", "total": 2.0, "share": 1.0, "sessions": 3, "messages": 40, "output": 12_000,
           "top": "demo"}
    lines = cost.render_report(_rep({"session": [sess, {**sess, "key": "efgh5678", "parent": "", "items": [],
                                                       "budget": None}], "day": [day]}))
    rows = [x for x in lines if x.startswith(("  abcd", "  efgh", "  2026"))]
    assert rows == ["  abcd1234     $2.00  50%  demo-project standard-  300k/400k   1.5 h  <p1 wi-a,wi-b T",
                    "  efgh5678     $2.00  50%  demo-project standard-  300k        1.5 h  T",
                    "  2026-11-01     $2.00 100%    3 sess     40 msg  out   12k  top demo"]


def test_brain_cost_keeps_the_names_it_moved():
    from brain import usage_tables, usage_text

    assert cost.render_report is usage_text.render_report and cost.sources_line is usage_text.sources_line
    for name in ("TOP", "SEQ_SESSIONS", "SOURCE_DIMS", "PART_DIMS", "TIME_DIMS"):
        assert getattr(cost, name) is getattr(usage_tables, name)


def test_cli_cost_review_and_audit_on_an_empty_window(project, capsys):
    rows = {f"p/{r['session_id']}.jsonl": r for r in ledger(project, [row("s1", closed=["wi-a"])]).rows}
    for r in rows.values():
        r.pop("project"), r.pop("served")
    usage.save(rows)
    root = str(project.root)
    assert cli.main(["--root", root, "cost", "review", "--since", "2030-01-01"]) == 0
    assert "no finished item since 2030-01-01" in capsys.readouterr().out
    assert cli.main(["--root", root, "cost", "review", "--since", "2030-01-01", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == []
    assert cli.main(["--root", root, "cost", "audit", "--since", "2030-01-01", "--json"]) == 0
    au = json.loads(capsys.readouterr().out)
    assert au["sessions"] == 0 and au["reviews"] == [] and au["costliest"] == []
    assert cli.main(["--root", root, "cost", "audit", "--since", "2030-01-01"]) == 0
    out = capsys.readouterr().out
    assert "No item finished in the window." in out and "written to" not in out


def _hooks_tree(hooks) -> object:
    return mem({"p/hooks/hooks.json": hooks if isinstance(hooks, str) else json.dumps(hooks),
                "p/hooks/a.sh": "", "p/hooks/b.sh": "", "p/hooks/c.sh": ""})


def test_a_hook_s_scripts_from_its_event_any_case():
    hooks = {"hooks": {"Stop": [{"hooks": [{"command": "bash hooks/a.sh"}, "not an object"]}, "not a group"],
                       "SessionStart": [{"hooks": [{"command": "bash hooks/b.sh; bash hooks/c.sh"}]}],
                       "Odd": "not a list"}}
    node = {"id": "hook-x", "title": "t", "anchor": "p/hooks/hooks.json#stop"}
    assert links.hook_scripts(_hooks_tree(hooks), node) == {"p/hooks/a.sh"}   # its event's one script
    node = {**node, "anchor": "p/hooks/hooks.json#sessionstart"}
    assert links.hook_scripts(_hooks_tree(hooks), node) == set()   # two scripts, none named
    assert links.hook_scripts(_hooks_tree(hooks), {**node, "title": "says hi (c.sh)"}) == {"p/hooks/c.sh"}
    assert links.hook_scripts(_hooks_tree(hooks), {**node, "id": "hook-b"}) == {"p/hooks/b.sh"}
    assert links.hook_scripts(_hooks_tree(hooks), {**node, "anchor": "p/hooks/hooks.json#odd"}) == set()
    assert links.hook_scripts(_hooks_tree("{not json"), node) == set()
    assert links.hook_scripts(_hooks_tree("[]"), node) == set()   # not an object
    assert links.hook_scripts(_hooks_tree(hooks), {**node, "anchor": "p/hooks/other.json#stop"}) == set()


def test_a_test_module_s_cases_and_pytest_s_testpaths():
    t = mem({"tests/test_m.py": '"""First line.\n\nMore."""\n\n\ndef test_a():\n    pass\n\n\n'
                                "async def test_b():\n    pass\n\n\ndef helper():\n    pass\n\n\n"
                                "class TestC:\n    def test_c(self):\n        pass\n\n    async def test_d(self):\n"
                                "        pass\n\n\nclass TestInit:\n    def __init__(self):\n        pass\n\n"
                                "    def test_no(self):\n        pass\n\n\nclass Other:\n    def test_no(self):\n"
                                "        pass\n",
             "tests/test_bad.py": "def (:\n", "pyproject.toml": "[tool.pytest.ini_options\n",
             "pytest.ini": "[pytest]\ntestpaths = tests ./more\n"})
    assert links.cases(t, "tests/test_m.py") == ("pytest", 4, "First line.")
    assert links.cases(t, "tests/test_bad.py") == ("pytest", 0, "")
    assert links.testpaths(t) == ["tests", "more"]   # a pyproject.toml that does not parse: pytest.ini
    assert links.testpaths(mem({"pyproject.toml": '[tool.pytest.ini_options]\ntestpaths = "src/t"\n'})) == ["src/t"]
    assert links.testpaths(mem({"setup.cfg": "[metadata]\n"})) == []
