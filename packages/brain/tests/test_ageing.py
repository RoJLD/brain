"""wi-brain-next-ageing (LC-4): brain next's rank lifts an open P2 or P3 item by 0.25 of a band per full week beyond 14
days of age, at most one band: a P3 reaches its P2s, a P2 the P1s' band where it still ranks after every P1; its age
runs from props.created, else the first commit that added its node (brain.ageing)."""

import json
import subprocess
from datetime import date

from brain import ageing, cli, ranking, waves

TODAY = date(2026, 12, 11)


def _node(nid, typ="WorkItem", status="todo", **props):
    return {"id": nid, "type": typ, "status": status, "title": nid, **({"props": props} if props else {})}


def test_the_bonus_counts_full_weeks_beyond_the_grace_and_stops_at_one_band():
    def days(n):
        return ageing.bonus(date.fromordinal(TODAY.toordinal() - n), TODAY)
    assert [days(n) for n in (0, 14, 20, 21, 27, 28, 35, 42, 400)] == [0, 0, 0, 0.25, 0.25, 0.5, 0.75, 1.0, 1.0]
    assert ageing.bonus(None, TODAY) == 0.0
    assert ageing.bonus(date(2027, 1, 1), TODAY) == 0.0   # born after today (a clock skew): not aged


NODES = {n["id"]: n for n in [
    _node("wi-p1-fresh", priority="P1", created="2026-12-10"),
    _node("wi-p1-proposed", priority_proposed="P1", created="2026-12-10"),
    _node("wi-p1-old", priority="P1", created="2026-09-01"),         # a P1 never ages (it would reach P0's band)
    _node("wi-p0-old", priority="P0", created="2026-09-01"),
    _node("wi-p2-fresh", priority="P2", created="2026-12-10", size="XL", size_reason="x"),   # low score: 1/4 h
    _node("wi-p2-old", priority="P2", created="2026-09-01", size="XL", size_reason="x"),     # +1: P1's band, behind
    _node("wi-p2-mid", priority="P2", created="2026-11-13"),         # 28 d: +0.5, band 1.5
    _node("wi-p3-old", priority="P3", created="2026-09-01", size="S", size_reason="x"),      # +1: band 2, score 3.3
    _node("wi-p3-old-proposed", priority_proposed="P3", created="2026-09-01"),
    _node("wi-p3-fresh", priority="P3", created="2026-12-10"),
    _node("wi-none-old", created="2026-09-01"),                      # no priority: never aged
    _node("wi-p3-git", priority="P3"),                               # its birth from git (below)
    _node("wi-p3-unknown", priority="P3"),                           # no birth day at all: not aged
    _node("wi-p3-done", status="done", priority="P3", created="2026-09-01"),
]}


def _git(repo, *args, check=True):
    return subprocess.run(["git", "-C", str(repo), *args], check=check, capture_output=True, text=True, timeout=60)


def _ages(**born):
    return ageing.Ages(TODAY, {k: (date.fromisoformat(v), "git") for k, v in born.items()})


def test_an_aged_item_climbs_one_band_at_most_and_never_past_a_fresh_p1():
    r = ranking.Ranker(NODES, [], _ages(**{"wi-p3-git": "2026-11-06"}))
    items = [n for n, v in NODES.items() if v["status"] == "todo"]
    assert r.ranked(items) == [
        "wi-p0-old",
        "wi-p1-fresh", "wi-p1-old", "wi-p1-proposed",   # every P1 first, the proposed one too
        "wi-p2-old",                                    # aged to P1's band: after them all
        "wi-p2-mid",                                    # band 1.5
        "wi-p3-old",                                    # band 2, beside the fresh P2s, by its score (S)
        "wi-p2-fresh",                                  # band 2, score 0.25
        "wi-p3-old-proposed",                           # band 2, proposed: after the confirmed ones
        "wi-p3-git",                                    # 35 d from git: +0.75, band 2.25
        "wi-p3-fresh", "wi-p3-unknown",                 # band 3
        "wi-none-old"]
    assert r.score("wi-p2-old").aged == 1.0 and r.score("wi-p3-old").aged == 1.0
    assert r.score("wi-p2-mid").aged == 0.5 and r.score("wi-p3-git").aged == 0.75
    for nid in ("wi-p1-old", "wi-p0-old", "wi-none-old", "wi-p3-unknown", "wi-p3-done", "wi-p2-fresh"):
        assert r.score(nid).aged == 0.0 and r.score(nid).age == {}, nid


def test_without_ages_the_rank_is_untouched():
    items = [n for n, v in NODES.items() if v["status"] == "todo"]
    plain = ranking.Ranker(NODES, [])
    assert all(plain.score(n).aged == 0.0 for n in items)
    assert plain.ranked(items) == ["wi-p0-old", "wi-p1-fresh", "wi-p1-old", "wi-p1-proposed", "wi-p2-mid",
                                   "wi-p2-fresh", "wi-p2-old", "wi-p3-old", "wi-p3-fresh", "wi-p3-git",
                                   "wi-p3-unknown", "wi-p3-old-proposed", "wi-none-old"]
    assert plain.key("wi-p3-old")[:2] == (3, False)


def test_explain_and_the_json_say_the_ageing():
    r = ranking.Ranker(NODES, [], _ages(**{"wi-p3-git": "2026-11-06"}))
    assert r.score("wi-p3-old").explain() == ("score 3.33 = value 1 (base 1) / 0.3 h (S); aged 101 d (created "
                                              "2026-09-01): P3 -> band 2")
    assert r.score("wi-p3-git").explain().endswith("; aged 35 d (git 2026-11-06): P3 -> band 2.25")
    d = r.score("wi-p2-mid").as_dict()
    assert d["aged"] == 0.5 and d["age"] == {"days": 28, "born": "2026-11-13", "source": "created", "priority": "P2",
                                             "band": 1.5}
    assert r.score("wi-p3-fresh").as_dict()["age"] is None
    assert "aged" not in r.score("wi-p3-fresh").explain()


def test_props_created_wins_over_git_and_a_bad_day_falls_back():
    a = _ages(**{"wi-x": "2026-10-01"})
    assert a.of("wi-x", {"created": "2026-11-20"}) == (date(2026, 11, 20), "created")
    assert a.of("wi-x", {"created": date(2026, 11, 20)}) == (date(2026, 11, 20), "created")   # YAML's date
    assert a.of("wi-x", {"created": "soon"}) == (date(2026, 10, 1), "git")
    assert a.of("wi-y", {}) == (None, "")


def test_first_seen_reads_each_nodes_first_commit_and_extends_its_cache(make_repo):
    flow = "- {id: wi-a, type: WorkItem, status: todo, title: \"A\"}\n"
    repo = make_repo("r", {"notes/graph/nodes/work.yaml": flow, "other/nodes.yaml": "- {id: wi-elsewhere}\n"},
                     date="2026-10-01T12:00:00Z")
    make_repo.commit(repo, {"notes/graph/nodes/work.yaml": flow + "- id: wi-b\n  type: WorkItem\n"
                            "- {id: \"wi-c\", type: WorkItem}\n"}, date="2026-10-20T12:00:00Z")
    make_repo.commit(repo, {"notes/graph/nodes/work.yaml": flow.replace("todo", "doing")},   # wi-a edited
                     date="2026-11-01T12:00:00Z")
    store = repo / "notes" / "graph"
    seen, why = ageing.first_seen(store)
    assert why == "" and seen == {"wi-a": "2026-10-01", "wi-b": "2026-10-20", "wi-c": "2026-10-20"}
    # a node moved to another file of the store keeps its first day; a new one is read from the new commits only
    make_repo.commit(repo, {"notes/graph/nodes/work.yaml": "- {id: wi-d, type: WorkItem}\n",
                            "notes/graph/nodes/more.yaml": flow}, date="2026-11-15T12:00:00Z")
    seen, why = ageing.first_seen(store)
    assert seen["wi-a"] == "2026-10-01" and seen["wi-d"] == "2026-11-15"
    cache = json.loads(next((ageing.paths.brain_home() / "cache" / ageing.CACHE).glob("*.json"))
                       .read_text(encoding="utf-8"))
    assert cache["v"] == ageing.CACHE_V and cache["seen"] == seen and cache["store"].endswith("::notes/graph")


def test_the_cache_is_shared_by_worktrees_and_reads_a_branch_apart(make_repo, tmp_path):
    repo = make_repo("r", {"notes/graph/nodes/work.yaml": "- {id: wi-a}\n"}, date="2026-10-01T12:00:00Z")
    assert ageing.first_seen(repo / "notes" / "graph")[0] == {"wi-a": "2026-10-01"}
    wt = tmp_path / "wt"
    _git(repo, "worktree", "add", "-q", "-b", "side", str(wt))
    make_repo.commit(wt, {"notes/graph/nodes/work.yaml": "- {id: wi-a}\n- {id: wi-side}\n"},
                     date="2026-10-05T12:00:00Z")
    make_repo.commit(repo, {"notes/graph/nodes/work.yaml": "- {id: wi-a}\n- {id: wi-main}\n"},
                     date="2026-10-07T12:00:00Z")
    assert ageing.first_seen(wt / "notes" / "graph")[0] == {"wi-a": "2026-10-01", "wi-side": "2026-10-05"}
    # main's head is not a descendant of the side branch's: only main's own commits are read, the side kept
    assert ageing.first_seen(repo / "notes" / "graph")[0] == {"wi-a": "2026-10-01", "wi-side": "2026-10-05",
                                                              "wi-main": "2026-10-07"}
    assert len(list((ageing.paths.brain_home() / "cache" / ageing.CACHE).glob("*.json"))) == 1


def test_a_node_a_merge_resolution_wrote_is_born_in_the_merge(make_repo):
    repo = make_repo("r", {"notes/graph/nodes/work.yaml": "- {id: wi-a}\n"}, date="2026-10-01T12:00:00Z")
    _git(repo, "checkout", "-q", "-b", "side")
    make_repo.commit(repo, {"notes/graph/nodes/work.yaml": "- {id: wi-a}\n- {id: wi-side}\n"},
                     date="2026-10-03T12:00:00Z")
    _git(repo, "checkout", "-q", "main")
    make_repo.commit(repo, {"notes/graph/nodes/work.yaml": "- {id: wi-a}\n- {id: wi-main}\n"},
                     date="2026-10-04T12:00:00Z")
    assert _git(repo, "merge", "-q", "side", "-m", "merge", check=False).returncode != 0   # a conflict
    make_repo.commit(repo, {"notes/graph/nodes/work.yaml": "- {id: wi-a}\n- {id: wi-main}\n- {id: wi-side}\n"
                            "- {id: wi-resolved}\n"}, date="2026-10-06T12:00:00Z", msg="merge side")
    assert len(_git(repo, "rev-list", "--parents", "-n1", "HEAD").stdout.split()) == 3   # a merge commit
    assert ageing.first_seen(repo / "notes" / "graph")[0] == {"wi-a": "2026-10-01", "wi-side": "2026-10-03",
                                                              "wi-main": "2026-10-04", "wi-resolved": "2026-10-06"}


def _cache_files():
    return list((ageing.paths.brain_home() / "cache" / ageing.CACHE).glob("*.json"))


def test_a_shallow_clone_dates_nothing_from_git_and_caches_nothing(make_repo, tmp_path):
    repo = make_repo("r", {"notes/graph/nodes/work.yaml": "- {id: wi-a}\n"}, date="2026-09-01T12:00:00Z")
    make_repo.commit(repo, {"notes/graph/nodes/work.yaml": "- {id: wi-a}\n- {id: wi-b}\n"},
                     date="2026-11-01T12:00:00Z")
    shallow = tmp_path / "shallow"
    _git(tmp_path, "clone", "-q", "--depth", "1", repo.as_uri(), str(shallow))
    seen, why = ageing.first_seen(shallow / "notes" / "graph")
    assert seen == {} and "shallow clone" in why and _cache_files() == []   # never wi-a at the graft's day
    _git(shallow, "fetch", "-q", "--unshallow")
    assert ageing.first_seen(shallow / "notes" / "graph") == ({"wi-a": "2026-09-01", "wi-b": "2026-11-01"}, "")


def test_a_cache_of_a_wrong_shape_or_version_is_read_again(make_repo):
    repo = make_repo("r", {"notes/graph/nodes/work.yaml": "- {id: wi-a}\n"}, date="2026-10-01T12:00:00Z")
    store = repo / "notes" / "graph"
    assert ageing.first_seen(store)[0] == {"wi-a": "2026-10-01"}
    f = _cache_files()[0]
    good = json.loads(f.read_text(encoding="utf-8"))
    for bad in ({**good, "seen": {"wi-a": 3}}, {**good, "seen": {"wi-a": "soon"}}, {**good, "seen": []},
                {**good, "head": None}, {**good, "head": "HEAD"}, {**good, "v": 1}, [good]):
        f.write_text(json.dumps(bad), encoding="utf-8")
        assert ageing.first_seen(store) == ({"wi-a": "2026-10-01"}, ""), bad
        assert json.loads(f.read_text(encoding="utf-8")) == good


def test_a_git_log_that_times_out_is_said_and_caches_nothing(make_repo, monkeypatch):
    repo = make_repo("r", {"notes/graph/nodes/work.yaml": "- {id: wi-a}\n"}, date="2026-10-01T12:00:00Z")
    real = ageing.subprocess.run

    def slow(argv, **kw):
        if "log" in argv:
            raise ageing.subprocess.TimeoutExpired(argv, kw.get("timeout"))
        return real(argv, **kw)
    monkeypatch.setattr(ageing.subprocess, "run", slow)
    seen, why = ageing.first_seen(repo / "notes" / "graph")
    assert seen == {} and why == f"git log on the store's history timed out after {ageing.LOG_TIMEOUT} s"
    assert _cache_files() == []


def test_explain_says_when_git_gave_no_birth_day(store, capsys, monkeypatch):
    monkeypatch.setattr(ageing, "today", lambda: TODAY)
    (store / "nodes" / "plan.yaml").write_text(STORE, encoding="utf-8")
    (store / "edges" / "plan.yaml").write_text(EDGES_YAML, encoding="utf-8")
    assert cli.main(["--root", str(store.parents[1]), "next", "--explain"]) == 0
    assert ("ageing: no birth day from git (the store is not in a git checkout git can read); the items without "
            "props.created do not age") in capsys.readouterr().out
    assert cli.main(["--root", str(store.parents[1]), "next"]) == 0
    assert "ageing:" not in capsys.readouterr().out


def test_the_proposals_lane_is_never_aged(store, monkeypatch):
    """brain next's lane of the priorities proposed keeps the unaged rank whether or not an item was counted done."""
    from brain.commands import next as nxt
    seen = []
    monkeypatch.setattr(nxt.priorities, "rows", lambda nodes, ranker: seen.append(ranker.ages) or [])
    monkeypatch.setattr(ageing, "today", lambda: TODAY)
    (store / "nodes" / "plan.yaml").write_text(STORE, encoding="utf-8")
    (store / "edges" / "plan.yaml").write_text(EDGES_YAML, encoding="utf-8")
    assert cli.main(["--root", str(store.parents[1]), "next", "--json"]) == 0
    assert seen == [None]


def test_a_store_outside_git_is_said_and_not_aged_from_git(store):
    a = ageing.read(store, waves.load(store).nodes, TODAY)
    assert a.born == {} and a.skipped == "the store is not in a git checkout git can read"
    assert a.as_dict()["from_git"] == 0 and a.as_dict()["skipped"] == a.skipped


def test_read_asks_git_only_for_items_without_a_day(store, monkeypatch):
    calls = []
    monkeypatch.setattr(ageing, "first_seen", lambda s: calls.append(s) or ({"wi-two": "2026-10-01"}, ""))
    nodes = {"wi-one": _node("wi-one", created="2026-11-01"), "wi-two": _node("wi-two", status="doing"),
             "wi-closed": _node("wi-closed", status="done")}
    a = ageing.read(store, nodes, TODAY)
    assert a.born == {"wi-two": (date(2026, 10, 1), "git")} and len(calls) == 1
    calls.clear()
    assert ageing.read(store, {"wi-one": nodes["wi-one"]}, TODAY).born == {} and calls == []


STORE = """\
- {id: wave-1.0.0, type: Milestone, status: pending, title: "Wave 1.0.0", props: {kind: wave, release: 1.0.0}}
- {id: wi-p2-new, type: WorkItem, status: todo, title: "New", props: {priority: P2, created: 2026-12-10, size: S, size_reason: x}}
- {id: wi-p3-old, type: WorkItem, status: todo, title: "Old", props: {priority: P3, created: 2026-10-01, size: XL, size_reason: x}}
- {id: wi-p3-new, type: WorkItem, status: todo, title: "Newer", props: {priority: P3, created: 2026-12-10, size: S, size_reason: x}}
"""
EDGES_YAML = """\
- {from: wi-p2-new, to: wave-1.0.0, type: part_of}
- {from: wi-p3-old, to: wave-1.0.0, type: part_of}
- {from: wi-p3-new, to: wave-1.0.0, type: part_of}
"""


def test_brain_next_ranks_by_age_and_explains_it(store, capsys, monkeypatch):
    monkeypatch.setattr(ageing, "today", lambda: TODAY)
    root = store.parents[1]
    (store / "nodes" / "plan.yaml").write_text(STORE, encoding="utf-8")
    (store / "edges" / "plan.yaml").write_text(EDGES_YAML, encoding="utf-8")
    assert cli.main(["--root", str(root), "next", "--explain"]) == 0
    out = capsys.readouterr().out
    # the old P3 reaches the P2s' band and ties the fresh P2, which wins on its score; the fresh P3 stays behind
    assert out.index("wi-p2-new [todo]") < out.index("wi-p3-old [todo]") < out.index("wi-p3-new [todo]")
    assert "score 0.25 = value 1 (base 1) / 4 h (XL); aged 71 d (created 2026-10-01): P3 -> band 2" in out
    assert cli.main(["--root", str(root), "next", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["ageing"]["today"] == "2026-12-11" and doc["ageing"]["cap"] == ageing.CAP
    rows = {r["id"]: r for r in doc["current"]["startable"]}
    assert rows["wi-p3-old"]["rank"]["aged"] == 1.0 and rows["wi-p3-new"]["rank"]["age"] is None


def test_the_planner_rank_stays_unaged(store):
    """brain wave plan and the cockpit rank without ages: the starvation slot is the planner's own lever."""
    (store / "nodes" / "plan.yaml").write_text(STORE, encoding="utf-8")
    pl = waves.load(store)
    assert pl.ages is None and pl.ranker.score("wi-p3-old").aged == 0.0
    assert pl.aged(ageing.Ages(TODAY)).ranker.score("wi-p3-old").aged == 1.0   # its rank taken again
    assert pl.aged(None).ranker.score("wi-p3-old").aged == 0.0


def test_the_checkout_is_read_by_one_git_run_with_the_same_answers(make_repo, tmp_path, monkeypatch):
    repo = make_repo("r", {"notes/graph/nodes/work.yaml": "- {id: wi-a}\n"}, date="2026-10-01T12:00:00Z")
    store = repo / "notes" / "graph"
    runs = []
    real = ageing.subprocess.run

    def spy(argv, **kw):
        runs.append(argv)
        return real(argv, **kw)
    monkeypatch.setattr(ageing.subprocess, "run", spy)
    top, head, rel, where = ageing._checkout(store)
    assert len(runs) == 1   # its folder, its head, the common dir and the shallow flag: one rev-parse
    assert top == _git(repo, "rev-parse", "--show-toplevel").stdout.strip()
    assert head == _git(repo, "rev-parse", "HEAD").stdout.strip() and rel == "notes/graph"
    common = _git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip()
    assert where == str(ageing.Path(common).resolve()) + "::notes/graph"
    plain = tmp_path / "plain"
    plain.mkdir()
    assert ageing._checkout(plain) == "the store is not in a git checkout git can read"
    unborn = tmp_path / "unborn"
    _git(tmp_path, "init", "-q", str(unborn))
    assert ageing._checkout(unborn) == "the store is not in a git checkout git can read"   # no HEAD yet
