"""wi-brain-wave-plan-convergence and wi-brain-starvation-slot (spec-brain-lot-convergence, the owner's LC-3 and
LC-4): brain wave plan converges items that share a code file into one lot up to a ceiling of items and size points
(config.json wave_plan), gives each lot its brief's budget from its points, names the monolith candidates, fills a
surface no strong entry gives from the module's last merged PRs, carries a stale S item with a lot whose surface holds
its own, and keeps a starvation slot for the oldest startable items. Fixtures only: a store and a repo built here."""

import json
import os
import shutil
import subprocess
from datetime import date

import pytest
import yaml
from conftest import GIT_ENV, git_init, run_git

from brain import cli, closemerged, governor, lotpolicy, lots, quota

SCHEMA = (
    "node_types: [WorkItem, Milestone, Feature]\n"
    "edge_types: [part_of, depends_on, delivers, implemented_by]\n"
    "statuses: [todo, doing, blocked, done, dropped, pending, reached, have]\n")
TODAY = date(2026, 6, 30)
OLD = "2026-06-01"     # 29 days before TODAY: stale
YOUNG = "2026-06-25"   # 5 days before TODAY


def _store(tmp_path, items: list[dict], outside: list[dict] = (), edges: list[dict] = (), status: str = "pending",
           config: dict | None = None):
    """A store with one wave (1.1.0, ``status``) holding ``items`` ({id, title, props?, status?}), ``outside`` items in
    no wave; config.json written at the root when ``config`` is given."""
    root = tmp_path / "root"
    store = root / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (store / "edges.yaml").write_text("", encoding="utf-8")
    nodes = [{"id": "wave-1.1.0", "type": "Milestone", "status": status, "title": "Wave 1.1.0",
              "props": {"kind": "wave", "release": "1.1.0"}}]
    nodes += [{"type": "WorkItem", "status": "todo", **i} for i in [*items, *outside]]
    links = [{"from": i["id"], "to": "wave-1.1.0", "type": "part_of"} for i in items] + list(edges)
    (store / "nodes" / "work.yaml").write_text(yaml.safe_dump(nodes, sort_keys=False), encoding="utf-8")
    (store / "edges" / "work.yaml").write_text(yaml.safe_dump(links, sort_keys=False), encoding="utf-8")
    if config is not None:
        (root / "config.json").write_text(json.dumps(config), encoding="utf-8")
    return root


@pytest.fixture(autouse=True)
def _guards(monkeypatch):
    monkeypatch.setattr(governor, "memory_info", lambda: {"committed": 40.0, "available_gb": 30.0})
    monkeypatch.setattr(quota, "load_status", lambda: {})


def _plan(root, **kw):
    kw.setdefault("today", TODAY)
    return lots.plan(root / "notes" / "graph", root, wave="1.1.0", **kw)


def _lot_of(wp) -> dict:
    return {i: lot.n for lot in wp.lots for i in lot.items}


def _item(nid: str, title: str, size: str = "S", **props) -> dict:
    return {"id": nid, "title": title, "props": {"size": size, **props}}


# --- the ceiling --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("sizes, together, points, budget", [
    (["S", "S"], True, 2, "400k"),
    (["S", "S", "S"], True, 3, "600k"),
    (["M", "M"], True, 4, "600k"),
    (["", "M"], True, 4, "600k"),     # an unsized item counts as M
    (["L", "S"], False, None, None),   # 5 points: over the ceiling
    (["L", "L"], False, None, None),   # two L items never converge
    (["S", "S", "S", "S"], False, None, None),   # 4 items: over the ceiling of 3
])
def test_the_ceiling_of_items_and_points(tmp_path, sizes, together, points, budget):
    items = [_item(f"wi-{k}", f"core.py, part {k}", s) for k, s in enumerate(sizes)]
    wp = _plan(_store(tmp_path, items))
    of = _lot_of(wp)
    assert (len(set(of.values())) == 1) is together
    if together:
        assert wp.lots[0].points == points and wp.lots[0].budget == budget
    else:
        assert all(len(lot.items) <= 3 and (lot.points <= 4 or len(lot.items) == 1) for lot in wp.lots)
        assert [c["file"] for c in wp.cuts] == ["core.py"]


def _configured(monkeypatch, root):
    """The config.json the engine reads is the root's (the tests' environment pins BRAIN_CONFIG, read first)."""
    monkeypatch.setenv("BRAIN_CONFIG", str(root / "config.json"))
    return root


def test_the_ceiling_is_read_from_config_json_and_a_bad_value_is_said(tmp_path, monkeypatch):
    items = [_item(f"wi-{k}", "core.py") for k in range(4)]
    wide = _store(tmp_path / "wide", items, config={"wave_plan": {"max_items": 4, "max_points": 6}})
    wp = _plan(_configured(monkeypatch, wide))
    assert len(wp.lots) == 1 and wp.lots[0].points == 4
    assert wp.as_dict()["ceiling"] == {"items": 4, "points": 6}
    bad = _store(tmp_path / "bad", items, config={"wave_plan": {"max_items": 0, "max_points": "4",
                                                                "starvation_share": 0.9}})
    wp = _plan(_configured(monkeypatch, bad))
    assert wp.params.ceiling == lotpolicy.Ceiling(3, 4) and wp.params.starvation == lotpolicy.STARVATION_SHARE
    assert len(wp.params.errors) == 3 and len(wp.lots) == 4
    text = "\n".join(lots.render(wp))
    assert "config.json wave_plan.max_items 0: a whole number of 1 or more (default 3)" in text
    assert "config.json wave_plan.starvation_share 0.9: a number from 0 to 0.5 (default 0.1)" in text
    assert wp.as_dict()["config_errors"] == list(wp.params.errors)


@pytest.mark.parametrize("raw, ceiling, share", [
    (None, (3, 4), 0.1), ({}, (3, 4), 0.1), ({"wave_plan": "x"}, (3, 4), 0.1),
    ({"wave_plan": {"max_items": 2, "max_points": 3, "starvation_share": 0}}, (2, 3), 0.0),
    ({"wave_plan": {"max_items": True}}, (3, 4), 0.1),   # a bool is no whole number
    ({"wave_plan": {"starvation_share": -0.1}}, (3, 4), 0.1),
])
def test_params_over_the_defaults(raw, ceiling, share):
    p = lotpolicy.params(raw)
    assert (p.ceiling.items, p.ceiling.points) == ceiling and p.starvation == share


@pytest.mark.parametrize("raw, error, said", [
    ({"wave_plan": [3]}, "", "wave_plan list: an object"),
    ({"wave_plan": {"max_item": 4}}, "", "wave_plan.max_item: no such key"),
    ({}, "config.json: not readable JSON (...)",
     "not read cleanly (config.json: not readable JSON (...)): wave_plan at its defaults"),
])
def test_a_wave_plan_that_cannot_be_used_is_said(raw, error, said):
    p = lotpolicy.params(raw, error)
    assert p.ceiling == lotpolicy.Ceiling() and any(e.startswith(said) for e in p.errors)


def test_a_config_behind_its_migrations_is_read_as_it_stands_and_said():
    p = lotpolicy.params({"wave_plan": {"max_items": 2}}, "behind the engine's migrations")
    assert p.ceiling.items == 2
    assert p.errors == ("not read cleanly (behind the engine's migrations): wave_plan read as it stands",)


def test_an_unreadable_config_json_is_said_in_the_plan(tmp_path, monkeypatch):
    root = _store(tmp_path, [_item("wi-a", "a.py")])
    (root / "config.json").write_text("{not json", encoding="utf-8")
    text = "\n".join(lots.render(_plan(_configured(monkeypatch, root))))
    assert "config.json not read cleanly (config.json: not readable JSON" in text


def test_an_item_carried_with_a_lot_is_not_also_a_quick_win_candidate(tmp_path):
    items = [_item("wi-a", "core.py", "M")]   # an M item: the quick-win slot keeps its place free
    outside = [_item("wi-old", "core.py", created=OLD, value="high", value_reason="the test's"),
               _item("wi-qw", "elsewhere.py", value="high", value_reason="the test's")]
    root = _store(tmp_path, items, outside)
    before = lots.waves.quickwin_slot(lots.waves.load(root / "notes" / "graph", root), "wave-1.1.0")
    assert "wi-old" in before["candidates"]   # a quick win on its own
    wp = _plan(root)
    assert list(wp.carried) == ["wi-old"] and wp.slot["candidates"] == ["wi-qw"]


def test_size_points_and_budgets():
    assert [lotpolicy.points_of(s) for s in ("S", "M", "L", "XL", "", "huge")] == [1, 2, 4, 8, 2, 2]
    assert [lotpolicy.budget_of(p) for p in (1, 2, 3, 4, 5, 8, 9)] == ["400k", "400k", "600k", "600k", "800k", "800k",
                                                                  "1M"]


def test_only_a_code_file_converges_items(tmp_path):
    """A log, graph YAML, a generated file or a doc that two items name joins nothing: listed with the hot files."""
    named = "store/graph/edges/tasks.yml, docs/howto.md, log/journal.md and _generated_view.yaml"
    items = [_item("wi-a", named), _item("wi-b", named),
             _item("wi-c", "docs/howto.md and engine.py"), _item("wi-d", "engine.py")]
    wp = _plan(_store(tmp_path, items))
    of = _lot_of(wp)
    assert of["wi-a"] != of["wi-b"] and of["wi-c"] == of["wi-d"]
    assert wp.conflicts == [{"items": ["wi-c", "wi-d"], "files": ["engine.py"]}]
    assert set(wp.hot) == {"docs/howto.md", "store/graph/edges/tasks.yml", "log/journal.md", "_generated_view.yaml"}
    assert lotpolicy.is_code("brain:packages/brain/src/brain/lots.py") and not lotpolicy.is_code("docs/x.md")


def test_a_lot_line_says_its_points_and_budget(tmp_path):
    wp = _plan(_store(tmp_path, [_item("wi-a", "core.py", "M"), _item("wi-b", "core.py", "S")]))
    text = "\n".join(lots.render(wp))
    assert "  Lot 1 (2 item(s), 3 point(s), budget 600k): " in text
    assert "Convergence: items share a lot on a code file, at most 3 item(s) and 4 size point(s) a lot" in text
    assert wp.as_dict()["rounds"][0][0]["points"] == 3 and wp.as_dict()["rounds"][0][0]["budget"] == "600k"


def test_a_single_item_over_the_ceiling_is_said(tmp_path):
    wp = _plan(_store(tmp_path, [_item("wi-xl", "core.py", "XL")]))
    assert wp.lots[0].points == 8 and wp.lots[0].budget == "800k"
    assert "8 point(s), budget 800k, over the ceiling" in "\n".join(lots.render(wp))


# --- monolith candidates ------------------------------------------------------------------------------------------

def test_a_code_file_four_items_collide_on_is_a_monolith_candidate(tmp_path):
    items = [_item(f"wi-{k}", "hub.py") for k in range(4)] + [_item("wi-x", "x.py"), _item("wi-y", "x.py")]
    wp = _plan(_store(tmp_path, items), project="demo")
    assert wp.monoliths == [{"file": "hub.py", "items": ["wi-0", "wi-1", "wi-2", "wi-3"],
                             "split": 'brain item add wi-demo-split-hub --title "Split hub.py along its features" '
                                      '--size M --size-reason "a monolith candidate of brain wave plan"'}]
    text = "\n".join(lots.render(wp))
    assert "Monolith candidates (1), a code file 4+ items say they edit" in text
    assert "    propose: brain item add wi-demo-split-hub" in text
    three = _plan(_store(tmp_path / "three", items[:3]))
    assert three.monoliths == [] and len(three.lots) == 1


def test_a_monolith_counts_what_items_say_they_edit_not_what_stands_near_them(tmp_path):
    """Three items edit hub.py; two more only name it in a context prop (weak): no monolith candidate."""
    items = [_item(f"wi-{k}", "hub.py") for k in range(3)] + [
        _item(f"wi-near{k}", f"own{k}.py", context="see hub.py") for k in range(2)]
    wp = _plan(_store(tmp_path, items))
    assert wp.monoliths == []


def test_one_file_under_two_spellings_is_one_monolith_candidate(tmp_path):
    """cli.py and brain/cli.py are one file: one row, one split item, its items counted once."""
    items = [_item("wi-0", "cli.py"), _item("wi-1", "cli.py"), _item("wi-2", "brain/cli.py"),
             _item("wi-3", "brain/cli.py")]
    wp = _plan(_store(tmp_path, items))
    assert [(m["file"], m["items"]) for m in wp.monoliths] == [("brain/cli.py", ["wi-0", "wi-1", "wi-2", "wi-3"])]


def test_a_split_command_without_a_project_and_with_a_coderef():
    assert lotpolicy.split_command("", "engine:src/My Module.py").startswith(
        'brain item add wi-split-src-my-module --title "Split src/My Module.py along its features"')
    a, b = lotpolicy.split_command("p", "a/__init__.py"), lotpolicy.split_command("p", "b/__init__.py")
    assert a.split()[3] != b.split()[3]   # two files of one name in two folders: two ids


# --- carry-with -----------------------------------------------------------------------------------------------------

def test_a_stale_s_item_inside_a_lot_is_carried_with_it(tmp_path):
    items = [_item("wi-a", "core.py and api.py", "S")]
    outside = [_item("wi-old", "core.py", created=OLD),
               _item("wi-older", "api.py", created="2026-05-01"),
               _item("wi-young", "core.py", created=YOUNG),
               _item("wi-wide", "core.py and other.py", created=OLD),     # other.py lies outside the lot
               _item("wi-big", "core.py", "M", created=OLD),               # not S
               _item("wi-nofile", "Something", created=OLD),               # no strong entry
               _item("wi-blocked", "core.py", created=OLD, external_blocker="the owner's install")]
    wp = _plan(_store(tmp_path, items, outside))
    lot = wp.lots[0]
    assert lot.carried == ["wi-older", "wi-old"]   # the oldest first
    assert lot.points == 3 and lot.budget == "600k"
    assert wp.carried["wi-old"] == {"lot": 1, "age": 29, "move": "brain item link wi-old part_of wave-1.1.0"}
    text = "\n".join(lots.render(wp))
    assert ("    carried with (S, over 14 days, its surface inside the lot's): wi-older (60 d; brain item link "
            "wi-older part_of wave-1.1.0), wi-old (29 d; ") in text
    assert set(wp.as_dict()["carried"]) == {"wi-older", "wi-old"}
    assert wp.as_dict()["rounds"][0][0]["carried"] == ["wi-older", "wi-old"]


def test_carry_with_stays_within_the_ceiling(tmp_path):
    items = [_item(f"wi-{k}", "core.py") for k in range(3)]   # a full lot: 3 items
    outside = [_item("wi-old", "core.py", created=OLD)]
    wp = _plan(_store(tmp_path, items, outside))
    assert wp.carried == {} and wp.lots[0].carried == []
    two = _plan(_store(tmp_path / "pts", [_item("wi-l", "core.py", "L")], outside))   # 4 points: full
    assert two.carried == {}


def test_a_carried_item_is_not_a_starvation_candidate(tmp_path):
    items = [_item("wi-a", "core.py")]
    outside = [_item("wi-old", "core.py", created=OLD), _item("wi-other", "elsewhere.py", created="2026-05-20")]
    wp = _plan(_store(tmp_path, items, outside))
    assert list(wp.carried) == ["wi-old"]
    assert wp.starvation["candidates"] == ["wi-other"]


def test_a_weak_entry_of_the_lot_carries_nothing(tmp_path):
    """api.py only stands near the lot (a context prop): an item on api.py is not carried with it."""
    items = [_item("wi-a", "core.py", context="see api.py")]
    outside = [_item("wi-near", "api.py", created=OLD), _item("wi-lower", "core.py", "s", created=OLD)]
    wp = _plan(_store(tmp_path, items, outside))
    assert "api.py" in wp.lots[0].files and "api.py" not in wp.units["wi-a"].strong
    assert list(wp.carried) == ["wi-lower"]   # a size written lowercase is still S


def test_an_unchecked_or_broad_lot_carries_nothing(tmp_path):
    items = [_item("wi-blank", "Nothing named"), _item("wi-debt", "core.py", audit_repo="engine")]
    outside = [_item("wi-old", "core.py", created=OLD)]
    wp = _plan(_store(tmp_path, items, outside))
    assert wp.carried == {}


# --- the starvation slot ------------------------------------------------------------------------------------------

def test_the_starvation_slot_holds_a_tenth_of_the_places_for_the_oldest_items(tmp_path):
    items = [_item(f"wi-{k}", f"f{k}.py", created=YOUNG) for k in range(10)]
    outside = [_item("wi-old", "o.py", created=OLD), _item("wi-oldest", "p.py", created="2026-04-01"),
               _item("wi-new", "q.py", created=YOUNG), _item("wi-wait", "r.py", created=OLD, open="a question")]
    wp = _plan(_store(tmp_path, items, outside))
    s = wp.starvation
    assert (s["places"], s["slot"], s["filled"], s["free"]) == (10, 1, [], 1)
    assert s["candidates"] == ["wi-oldest"] and s["ages"]["wi-oldest"] == 90
    line = lotpolicy.starvation_line(s)
    assert line == ("Starvation slot: 1 of 10 place(s) (10%, the oldest startable items, over 14 days); filled by "
                    "none; 1 free: candidate(s) wi-oldest (90 d) (brain item link wi-oldest part_of wave-1.1.0)")
    assert line in lots.render(wp)


def test_a_stale_item_of_the_wave_fills_the_slot(tmp_path):
    items = [_item("wi-stale", "a.py", created=OLD)] + [_item(f"wi-{k}", f"f{k}.py", created=YOUNG) for k in range(4)]
    wp = _plan(_store(tmp_path, items, [_item("wi-old", "o.py", created=OLD)]))
    assert wp.starvation["filled"] == ["wi-stale"] and wp.starvation["free"] == 0
    assert wp.starvation["candidates"] == []
    assert lotpolicy.starvation_line(wp.starvation).endswith("filled by wi-stale (29 d)")


def test_the_starvation_share_comes_from_config_json(tmp_path, monkeypatch):
    items = [_item(f"wi-{k}", f"f{k}.py", created=YOUNG) for k in range(10)]
    outside = [_item("wi-o1", "o.py", created=OLD), _item("wi-o2", "p.py", created="2026-05-01")]
    root = _store(tmp_path, items, outside, config={"wave_plan": {"starvation_share": 0.2}})
    wp = _plan(_configured(monkeypatch, root))
    assert wp.starvation["slot"] == 2 and wp.starvation["candidates"] == ["wi-o2", "wi-o1"]
    off = _store(tmp_path / "off", items, outside, config={"wave_plan": {"starvation_share": 0}})
    off = _plan(_configured(monkeypatch, off))
    assert off.starvation["slot"] == 0 and lotpolicy.starvation_line(off.starvation) == ""


def test_a_closed_wave_has_no_free_starvation_place(tmp_path):
    items = [_item("wi-a", "a.py", created=YOUNG)]
    wp = lotpolicy.starvation_slot(lots.waves.load(_store(tmp_path, items, [_item("wi-old", "o.py", created=OLD)],
                                                       status="reached") / "notes" / "graph"),
                              "wave-1.1.0", 0.1, TODAY)
    assert wp["slot"] == 1 and wp["free"] == 0 and wp["candidates"] == []


def test_an_item_without_a_created_day_is_never_stale(tmp_path):
    items = [_item("wi-a", "a.py")]
    wp = _plan(_store(tmp_path, items, [_item("wi-undated", "o.py"), _item("wi-garbled", "p.py", created="soon")]))
    assert wp.starvation["candidates"] == [] and wp.carried == {}


# --- the surface by module history --------------------------------------------------------------------------------

def _commit(repo, files: dict, message: str) -> None:
    for path, text in files.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(text, encoding="utf-8")
    run_git(repo, "add", "-A")
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", message], check=True,
                   env=dict(os.environ, **GIT_ENV), timeout=60)


@pytest.fixture
def engine(tmp_path, monkeypatch):
    """A repo whose squash-merged PRs name done items of modules D1 and D2, then one PR merged by a merge commit."""
    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)
    repo = git_init(tmp_path / "engine")
    _commit(repo, {"src/early.py": "x\n"}, "Early D1 work (wi-done-0) (#1)")
    for k in range(1, 6):
        _commit(repo, {f"src/d1_{k}.py": "x\n", "notes/graph/nodes/work.yaml": f"- {k}\n", "README.md": f"{k}\n"},
                f"D1 work {k} (wi-done-{k}) (#{k + 1})")
    _commit(repo, {"notes/graph/nodes/work.yaml": "- records\n", "notes/journal.md": "x\n"},
            "Close wi-done-5: ticked (#7)")   # a records PR: no code file, it never counts for D1
    _commit(repo, {"src/other.py": "x\n"}, "D2 work (wi-done-d2) (#10)")
    run_git(repo, "checkout", "-q", "-b", "feature")
    _commit(repo, {"src/merged.py": "x\n"}, "on the branch")
    run_git(repo, "checkout", "-q", "main")
    subprocess.run(["git", "-C", str(repo), "merge", "-q", "--no-ff", "feature", "-m",
                    "Merge pull request #11 from org/feature\n\nThe merged one (wi-done-m)"], check=True,
                   env=dict(os.environ, **GIT_ENV), timeout=60)
    return repo


def _done(nid: str, module: str) -> dict:
    return {"id": nid, "title": nid, "status": "done", "props": {"module": module}}


@pytest.mark.skipif(not shutil.which("git"), reason="git not available")
def test_a_surface_no_strong_entry_gives_comes_from_its_modules_last_prs(tmp_path, engine):
    done = [_done(f"wi-done-{k}", "D1") for k in range(6)] + [_done("wi-done-d2", "D2"), _done("wi-done-m", "D3")]
    items = [_item("wi-new", "Something of D1", module="D1"), _item("wi-strong", "d1_5.py"),
             _item("wi-d2", "x.py", module="D2"), _item("wi-doc", "docs/d1-guide.md", module="D1")]
    root = _store(tmp_path, items, done)
    wp = _plan(root, repos=[("engine", engine)], read_merged=False)
    new = wp.units["wi-new"]
    assert new.history == [f"src/d1_{k}.py" for k in range(1, 6)]   # the last 5 PRs: not early.py, no graph or README
    assert wp.units["wi-d2"].history == []   # a strong entry already: nothing added
    assert wp.units["wi-doc"].history == []   # a strong entry, even a doc: its own surface, no guess
    # a guess from the module's history meets the strong d1_5.py: a possible conflict, never a lot
    assert _lot_of(wp)["wi-new"] != _lot_of(wp)["wi-strong"] and wp.conflicts == []
    assert {"items": ["wi-new", "wi-strong"], "files": ["src/d1_5.py"]} in wp.possible
    mods = wp.modules["modules"]
    assert mods["D1"]["prs"] == ["engine #6", "engine #5", "engine #4", "engine #3", "engine #2"]
    assert mods["D3"] == {"files": ["src/merged.py"], "touched": 1, "prs": ["engine #11"]}   # a merge's, its PR's
    text = "\n".join(lots.render(wp))
    assert "Surface from module history (1): no strong entry" in text
    assert "  wi-new (D1: engine #6, engine #5, engine #4, engine #3, engine #2)" in text
    assert "wi-new [surface from D1's last merged PRs]" in text
    assert wp.as_dict()["module_history"]["read"] == {"engine": 9}


@pytest.mark.skipif(not shutil.which("git"), reason="git not available")
def test_a_guessed_surface_keeps_the_most_touched_files_up_to_the_cap(engine, monkeypatch):
    """A module's guess stays small (lotpolicy.MODULE_FILES): the files the most of its PRs touched first."""
    _commit(engine, {"src/d1_5.py": "again\n", "src/d1_4.py": "again\n"}, "D1 again (wi-done-5) (#20)")
    monkeypatch.setattr(lotpolicy, "MODULE_FILES", 2)
    nodes = {f"wi-done-{k}": {"id": f"wi-done-{k}", "type": "WorkItem", "props": {"module": "D1"}} for k in range(6)}
    row = lotpolicy.module_history([("engine", engine)], nodes)["modules"]["D1"]
    assert row["prs"] == ["engine #20", "engine #6", "engine #5", "engine #4", "engine #3"]
    assert row["touched"] == 4 and row["files"] == ["src/d1_4.py", "src/d1_5.py"]   # each touched by two PRs


@pytest.mark.parametrize("fault", ["not a repo", "git missing", "git hangs"])
def test_a_module_history_that_cannot_be_read_is_said_and_adds_nothing(tmp_path, monkeypatch, fault):
    path = tmp_path / "plain"
    path.mkdir()
    if fault != "not a repo":
        exc = FileNotFoundError("git") if fault == "git missing" else subprocess.TimeoutExpired("git", 120)

        def boom(*a, **kw):
            raise exc
        monkeypatch.setattr(closemerged.subprocess, "run", boom)
    h = lotpolicy.module_history([("engine", path)], {})
    assert h["modules"] == {} and "engine" in h["skipped"]
    root = _store(tmp_path, [_item("wi-a", "Something", module="D1")])
    wp = _plan(root, repos=[("engine", path)], read_merged=False)
    assert wp.units["wi-a"].history == [] and not wp.units["wi-a"].known
    assert any(line.startswith("  module history not read in engine: ") for line in lots.render(wp))


# --- the command line ---------------------------------------------------------------------------------------------

def test_brain_wave_plan_json_carries_the_new_keys(tmp_path, capsys):
    root = _store(tmp_path, [_item("wi-a", "core.py"), _item("wi-b", "core.py")],
                  [_item("wi-old", "core.py", created="2020-01-01")])
    assert cli.main(["--root", str(root), "wave", "plan", "1.1.0", "--no-merged", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["ceiling"] == {"items": 3, "points": 4}
    assert set(data["starvation"]) >= {"share", "places", "slot", "filled", "free", "candidates", "ages", "moves"}
    assert list(data["carried"]) == ["wi-old"] and data["monoliths"] == [] and data["config_errors"] == []
    assert data["rounds"][0][0]["points"] == 3 and data["rounds"][0][0]["budget"] == "600k"


def test_brain_wave_propose_lots_carry_their_points_and_budget(tmp_path):
    from brain import propose, resume, waves
    root = _store(tmp_path, [_item("wi-a", "core.py", "M"), _item("wi-b", "core.py", "S"), _item("wi-c", "c.py", "L")])
    store = root / "notes" / "graph"
    rows, _ = propose._lots(waves.load(store, root), resume.Store.load(store), ["wi-a", "wi-b", "wi-c"], set(), 3)
    assert sorted((r["points"], r["budget"]) for r in rows) == [(3, "600k"), (4, "600k")]
