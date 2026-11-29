"""wi-brain-wave-plan-app-caps (spec-brain-parallel-lots G8, the owner's PL-3): brain wave plan sizes a round by the
smaller of the app's working sessions (usage.guard.app_working) and the guard's sessions cap, less the master's; by the
machine's test-worker pool over the workers a lot uses; by the starts of one owner message; it names the cap that binds
and each lot that waits. Fixtures only: the wave of test_wave_plan."""

import json
import os

import pytest
from brain import cli, filelock, governor, lots, quota, testpool
from test_wave_plan import EDGES, NODES, SCHEMA


@pytest.fixture
def root(tmp_path, monkeypatch):
    store = tmp_path / "root" / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (store / "edges.yaml").write_text("", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(NODES, encoding="utf-8", newline="\n")
    (store / "edges" / "work.yaml").write_text(EDGES, encoding="utf-8", newline="\n")
    # the machine's memory and the quota forecast are this test's, not the machine's running it
    monkeypatch.setattr(governor, "memory_info", lambda: {"committed": 40.0, "available_gb": 30.0})
    monkeypatch.setattr(quota, "load_status", lambda: {})
    return tmp_path / "root"


def _plan(root, **kw):
    return lots.plan(root / "notes" / "graph", root, **kw)


def _limits(monkeypatch, **kw):
    monkeypatch.setattr(governor, "settings", lambda cwd: {"limits": dict(governor.DEFAULTS, **kw), "projects": {}})


def _hold(workers: int) -> None:
    d = testpool.folder()
    d.mkdir(parents=True, exist_ok=True)
    (d / "h.json").write_text(json.dumps({"pid": os.getpid(), "pstart": filelock.proc_start(os.getpid()),
                                          "workers": workers, "session": "local_x"}), encoding="utf-8")


def test_a_round_is_the_apps_working_sessions_less_the_master_and_the_pool_over_a_lots_workers(root, monkeypatch):
    _limits(monkeypatch, test_workers=16)
    c = _plan(root, wave="1.1.0").caps
    assert (c["sessions"], c["verify"], c["at_once"], c["now"]) == (4, 4, 4, 4)   # min(5, 8) - 1; 16 / 4
    assert (c["app_working"], c["guard_sessions"], c["test_workers"], c["lot_workers"], c["starts"]) == \
        (5, 8, 16, 4, 10)
    assert c["by"] == "the app's 5 working sessions less the master's"
    _limits(monkeypatch, test_workers=16, sessions=3)
    c = _plan(root, wave="1.1.0").caps
    assert c["at_once"] == 2 and c["by"] == "the guard's 3 working sessions less the master's"


def test_the_test_pool_binds_and_the_lots_past_it_wait(root, monkeypatch):
    _limits(monkeypatch, test_workers=8)
    wp = _plan(root, wave="1.1.0")
    assert wp.caps["at_once"] == 2 and wp.caps["by"] == "the test-worker pool, 8 workers at 4 a lot"
    assert all(len(r) <= 2 for r in wp.rounds)
    by = {i: lot for lot in wp.lots for i in lot.items}
    assert by["wi-after"].waits == f"after lot {by['wi-lots'].n}"   # its prerequisite's lot
    later = [lot for lot in wp.lots if lot.round > 1 and not lot.waits.startswith("after")]
    assert later and all(lot.waits == "2 lot(s) a round: the test-worker pool, 8 workers at 4 a lot" for lot in later)
    assert all(not wp.lots[n - 1].waits for n in wp.rounds[0])
    text = "\n".join(lots.render(wp))
    assert "At most 2 lot(s) a round, by the test-worker pool, 8 workers at 4 a lot: " in text
    assert "the test-worker pool (8 workers, usage.guard.test_workers, at 4 a lot: 2)" in text
    assert f"Lots that wait ({sum(1 for lot in wp.lots if lot.waits)})" in text and "  Lot 3: " in text
    assert _plan(root, wave="1.1.0", workers=2).caps["at_once"] == 4   # 8 / 2, then the app's 4


def test_the_workers_held_now_let_fewer_lots_start_and_the_first_round_says_which_wait(root, monkeypatch):
    _limits(monkeypatch, test_workers=16)
    _hold(12)
    wp = _plan(root, wave="1.1.0")
    assert wp.caps["at_once"] == 4 and wp.caps["now"] == 1
    assert wp.caps["why_now"] == "the test-worker pool has 4 of 16 workers free now"
    first = [wp.lots[n - 1] for n in wp.rounds[0]]
    assert not first[0].waits and all(lot.waits == "not now: the test-worker pool has 4 of 16 workers free now"
                                      for lot in first[1:] if not lot.waits.startswith("after"))
    assert "; 1 lot(s) can start now" in "\n".join(lots.render(wp))
    assert any("(waits, not now: " in line for line in lots.summary(wp))
    assert _plan(root, wave="1.1.0", at_once=3).caps["now"] == 3   # --at-once: the PRs verified, the pool not read


def test_the_starts_of_one_message_and_a_pool_of_zero(root, monkeypatch):
    _limits(monkeypatch, test_workers=16, app_starts_per_message=2)
    c = _plan(root, wave="1.1.0").caps
    assert c["at_once"] == 2 and c["by"] == "the 2 sessions one owner message starts"
    _limits(monkeypatch, test_workers=0)
    c = _plan(root, wave="1.1.0").caps
    assert c["by_pool"] is None and c["verify"] == lots.AT_ONCE and c["at_once"] == 3
    assert "no test-worker pool" in "\n".join(lots.render(_plan(root, wave="1.1.0")))
    _limits(monkeypatch, test_workers=16, app_working=1)
    c = _plan(root, wave="1.1.0").caps
    assert c["sessions_left"] == 0 and c["now"] == 0 and c["why_now"] == "no session beside the master's"


def test_a_pool_smaller_than_a_lots_workers_still_starts_a_lot(root, monkeypatch):
    _limits(monkeypatch, test_workers=3)   # a small runner: a lot is capped to the pool, as brain test caps it
    c = _plan(root, wave="1.1.0").caps
    assert (c["by_pool"], c["at_once"], c["now"], c["why_now"]) == (1, 1, 1, "")
    _limits(monkeypatch, test_workers=16)
    _hold(14)   # 2 free: half of a lot's 4, enough for one to start shrunk
    assert _plan(root, wave="1.1.0").caps["now"] == 1
    _hold(15)
    c = _plan(root, wave="1.1.0").caps
    assert c["now"] == 0 and c["why_now"] == "the test-worker pool has 1 of 16 workers free now"


def test_a_broad_lot_waits_as_broad_not_for_a_cap():
    units = {"wi-a": lots.Unit("wi-a", "", "todo", "P1", ["a.py"]),
             "wi-big": lots.Unit("wi-big", "", "todo", "P2", ["b.py"], broad=True)}
    found = [lots.Lot(1, ["wi-a"], ["a.py"], [], 0, True, round=1),
             lots.Lot(2, ["wi-big"], ["b.py"], [], 0, True, round=2, broad=True)]
    lots.waiting(found, units, {"at_once": 4, "now": 4, "by": "x"})
    assert (found[0].waits, found[1].waits) == ("", "a broad lot: alone and last")


def test_the_default_pool_is_the_logical_processors(root, monkeypatch):
    _limits(monkeypatch)
    c = _plan(root, wave="1.1.0").caps
    assert c["test_workers"] == testpool.logical() and c["verify"] == max(testpool.logical() // lots.LOT_WORKERS, 1)


def test_the_cli_takes_the_workers_a_lot_uses(root, monkeypatch, capsys):
    _limits(monkeypatch, test_workers=16)
    assert cli.main(["--root", str(root), "wave", "plan", "1.1.0", "--workers", "8", "--no-merged", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["caps"]["lot_workers"] == 8 and data["caps"]["at_once"] == 2
    assert all("waits" in lot for r in data["rounds"] for lot in r)
