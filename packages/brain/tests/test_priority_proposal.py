"""wi-brain-priority-proposal: an item written without a priority gets one proposed at zero token (brain.ranking's
score: the value brain next ranks by, the wave it is placed in, a deadline, the owner's words, its size; a validated
priority waiting on it is inherited), then the owner validates it (brain item priority); brain sync recomputes the
score's proposals when their signals move and never touches a validated priority."""

from datetime import date

import pytest

from brain import cli, config, forecast, graph, priorities, queue, ranking, waves
from brain.commands import _stores

TODAY = date(2026, 11, 29)


def _node(nid, typ="WorkItem", status="todo", **props):
    return {"id": nid, "type": typ, "status": status, "title": nid, **({"props": props} if props else {})}


NODES = {n["id"]: n for n in [
    _node("feat-hi", "Feature", "have", value="high"),
    _node("ms-road", "Milestone", "pending"),
    _node("ms-soon", "Milestone", "pending", deadline="2026-12-05"),
    _node("ms-old", "Milestone", "reached", deadline="2026-10-01"),
    _node("wi-under-old"),
    _node("wave-1.0.0", "Milestone", "pending", kind="wave", release="1.0.0"),
    _node("wave-1.1.0", "Milestone", "pending", kind="wave", release="1.1.0"),
    _node("wi-plain"),
    _node("wi-current", size="S", size_reason="x"),
    _node("wi-next"),
    _node("wi-valuable"),
    _node("wi-urgent", idea="Ada, 2026-11-28: « the pilot is blocked, c'est urgent »"),
    _node("wi-calm", idea="Ada, 2026-11-28: « pas urgent, plus tard »"),
    _node("wi-due", due="2026-12-10"),
    _node("wi-under-soon"),
    _node("wi-blocker"),
    _node("wi-p0", priority="P0"),
    _node("wi-big", size="XL", size_reason="x"),
]}
EDGES = [
    {"from": "wi-current", "to": "wave-1.0.0", "type": "part_of"},
    {"from": "wi-next", "to": "wave-1.1.0", "type": "part_of"},
    {"from": "wi-valuable", "to": "feat-hi", "type": "delivers"},
    {"from": "wi-valuable", "to": "ms-road", "type": "part_of"},
    {"from": "wi-under-soon", "to": "ms-soon", "type": "part_of"},
    {"from": "wi-p0", "to": "wi-blocker", "type": "depends_on"},
    {"from": "wi-under-old", "to": "ms-old", "type": "part_of"},
]


def _propose(nid):
    plan = waves.build(NODES, EDGES)
    cur, nxt = waves.pending_waves(plan)[:2]
    return ranking.propose(plan, nid, TODAY, cur, nxt)


def test_the_proposal_adds_the_plan_signals_to_the_value_brain_next_ranks_by():
    plain = _propose("wi-plain")
    assert (plain.priority, plain.total) == ("P3", 1.0)
    assert plain.reason() == "score 1 = value 1 (base 1) -> P3"
    cur = _propose("wi-current")   # 1 + the current wave 1.5 + size S 0.5
    assert (cur.priority, cur.total) == ("P2", 3.0)
    assert cur.reason() == "score 3 = value 1 (base 1) + wave 1.5 (wave-1.0.0, current) + size 0.5 (S) -> P2"
    assert _propose("wi-next").parts["wave"] == 0.5
    valuable = _propose("wi-valuable")   # a high feature and a milestone moved: value 5
    assert (valuable.priority, valuable.parts["value"]) == ("P1", 5.0)
    assert _propose("wi-big").total == 0.5   # an XL item a little lower


def test_the_owners_words_and_a_deadline_count():
    urgent = _propose("wi-urgent")
    assert (urgent.priority, urgent.parts["words"], urgent.facts["words"]) == ("P2", 2.0, "« urgent »")
    calm = _propose("wi-calm")   # « pas urgent » is read first: not « urgent »
    assert (calm.priority, calm.parts["words"]) == ("P3", -0.5)
    due = _propose("wi-due")     # 11 days left
    assert (due.priority, due.parts["deadline"], due.facts["deadline"]) == ("P2", 2.0, "due 2026-12-10")
    soon = _propose("wi-under-soon")   # its milestone's deadline, 6 days left
    assert soon.facts["deadline"] == "due 2026-12-05, ms-soon's"
    assert _propose("wi-under-old").parts["deadline"] == 0.0   # a reached milestone's past deadline counts no more


def test_a_validated_priority_waiting_on_it_is_inherited():
    blocker = _propose("wi-blocker")
    assert (blocker.priority, blocker.inherited) == ("P0", ("P0", "wi-p0"))
    assert blocker.reason().endswith("-> P3; wi-p0 (P0) waits on it -> P0")


def test_owner_words_reads_the_quotes_and_both_kinds_cancel():
    assert ranking.owner_words({"idea": "Ada: « important » but the session thinks it is later"}) == \
        ("high", ["important"])
    assert ranking.owner_words({"idea_2026_11_02": "urgent, maybe"}) == ("", ["urgent", "maybe"])
    assert ranking.owner_words({"idea": "unimportant"}) == ("", [])   # matched whole
    assert ranking.owner_words({"theme": "urgent"}) == ("", [])        # only the idea is the owner's words
    assert ranking.owner_words({"idea": 'c\'est urgent, see "brain next"'}) == ("high", ["urgent"])   # ASCII quotes:
    # a session's command, not the owner's words


def test_proposed_only_lists_open_items_without_a_validated_priority():
    nodes = {"a": _node("a", priority_proposed="P2"), "b": _node("b", priority="P1", priority_proposed="P2"),
             "c": _node("c", status="done", priority_proposed="P1"), "d": _node("d", priority_proposed="P1?")}
    assert ranking.proposed_only(nodes) == ["a", "d"]


def _cli(root, *argv):
    return cli.main(["--root", str(root), *argv])


def _props(store, nid):
    return graph.node_index(store)[nid][1].get("props") or {}


def test_item_add_proposes_and_the_owner_validates(store, capsys):
    root = store.parents[1]
    assert _cli(root, "item", "add", "wi-new", "--title", "New", "--milestone", "ms-x") == 0
    out = capsys.readouterr().out
    p = _props(store, "wi-new")
    assert (p["priority_proposed"], p["priority_proposed_by"]) == ("P2", "score")
    assert p["priority_proposed_reason"] == "score 2 = value 2 (base 1 + milestone 1) -> P2"
    assert "priority" not in p
    assert "priority: none given; proposed P2? (score 2 = value 2 (base 1 + milestone 1) -> P2); not validated" in out
    assert _cli(root, "item", "add", "wi-given", "--title", "Given", "--priority", "P3") == 0
    assert "priority_proposed" not in _props(store, "wi-given")   # a priority given: nothing proposed
    capsys.readouterr()
    assert _cli(root, "item", "priority") == 0
    out = capsys.readouterr().out
    assert "1 priority proposed, to validate by" in out and "P2? wi-new [todo] New" in out
    assert _cli(root, "item", "priority", "wi-new", "--accept") == 0
    p = _props(store, "wi-new")
    assert p["priority"] == "P2" and p["priority_validated"].endswith(": P2 as proposed")
    assert p["priority_validated"].startswith(f"{config.owner_of()}, ")
    assert p["priority_proposed"] == "P2"   # kept beside it: how often the owner changes it is countable
    capsys.readouterr()
    assert _cli(root, "item", "priority", "wi-new", "--accept") == 1
    assert "validated already" in capsys.readouterr().err
    assert _cli(root, "item", "priority", "wi-new", "--set", "p1", "--by", "someone") == 0
    p = _props(store, "wi-new")
    assert (p["priority"], p["priority_validated"].split(": ")[1]) == ("P1", "P1 (proposed P2)")
    assert _cli(root, "item", "priority", "wi-two", "--accept") == 1   # nothing proposed
    assert "nothing proposed" in capsys.readouterr().err


def test_accept_all_checks_every_item_before_writing(store, capsys):
    root = store.parents[1]
    for nid in ("wi-a", "wi-b"):
        assert _cli(root, "item", "add", nid, "--title", nid) == 0
    assert _cli(root, "item", "priority", "wi-a", "wi-nope", "--accept") == 1
    assert "priority" not in _props(store, "wi-a")   # refused as a whole
    assert _cli(root, "item", "priority", "--all", "--accept") == 0
    assert "2 validated" in capsys.readouterr().out
    assert _props(store, "wi-b")["priority"] == "P3"
    assert _cli(root, "item", "priority", "--all", "--accept") == 0   # nothing left: said, not an error
    assert "nothing to validate" in capsys.readouterr().out
    assert _cli(root, "item", "priority", "--write") == 2
    assert "--write needs --recompute" in capsys.readouterr().err
    assert _cli(root, "item", "priority", "wi-a") == 2   # an id alone validates nothing
    assert _cli(root, "item", "add", "wi-closed", "--title", "C", "--status", "done") == 0
    assert "priority_proposed" not in _props(store, "wi-closed")   # a closed item gets no proposal


def test_recompute_follows_the_signals_and_never_touches_a_validated_priority(store, capsys):
    root = store.parents[1]
    for nid in ("wi-moves", "wi-kept"):
        assert _cli(root, "item", "add", nid, "--title", nid) == 0
    graph.set_item(store, "wi-two", ["priority_proposed=P1"])   # another module's proposal (no _by): left alone
    assert _cli(root, "item", "priority", "wi-kept", "--accept") == 0
    assert priorities.recompute(store, write=False) == []
    for nid in ("wi-moves", "wi-kept"):   # a milestone moved now: P3 -> P2
        graph.link(store, nid, "part_of", "ms-x")
    moved = priorities.recompute(store, write=False)
    assert [(nid, was, pr.priority) for nid, was, pr in moved] == [("wi-moves", "P3", "P2")]
    assert _props(store, "wi-moves")["priority_proposed"] == "P3"   # not written without write
    capsys.readouterr()
    _stores._recompute_priorities(store)   # brain sync's step
    assert "priorities: 1 proposal(s) recomputed, their signals moved: wi-moves P3?->P2?" in capsys.readouterr().out
    assert _props(store, "wi-moves")["priority_proposed"] == "P2"
    kept = _props(store, "wi-kept")
    assert (kept["priority"], kept["priority_proposed"]) == ("P3", "P3")   # validated: never recomputed
    assert _props(store, "wi-two")["priority_proposed"] == "P1"
    assert priorities.recompute(store, write=True) == []   # nothing moves twice


def test_backfill_reports_and_writes_nothing(store, capsys):
    root = store.parents[1]
    graph.set_item(store, "wi-two", ["priority=P2"])                    # a hand judgement, no stamp
    graph.set_item(store, "wi-one", ["validated=Ada, 2026-10-30: P0"])  # validated before this feature
    before = (store / "nodes" / "work.yaml").read_text(encoding="utf-8")
    assert _cli(root, "item", "priority", "--backfill") == 0
    out = capsys.readouterr().out
    assert "backfill (nothing written): 1 open item(s) whose priority carries no validation; the score agrees on 0; " \
           "it would propose P3 1" in out and "  P2->P3: 1" in out
    assert (store / "nodes" / "work.yaml").read_text(encoding="utf-8") == before


def test_backfill_write_proposes_beside_the_priority_held_and_never_changes_it(store, capsys):
    root = store.parents[1]
    graph.set_item(store, "wi-two", ["priority=P2"])                      # a hand judgement the score disagrees with
    graph.set_item(store, "wi-one", ["validated=Ada, 2026-10-30: P0"])    # validated: out of the backfill
    assert _cli(root, "item", "add", "wi-agrees", "--title", "A", "--priority", "P3") == 0   # the score agrees: P3
    assert _cli(root, "item", "add", "wi-audit", "--title", "B", "--priority", "P1") == 0
    graph.set_item(store, "wi-audit", ["priority_proposed=P1"])           # another module's proposal: left alone
    capsys.readouterr()
    assert _cli(root, "item", "priority", "--backfill") == 0
    assert "proposals beside the priority held: 1 would be written, 0 would be taken away" in capsys.readouterr().out
    assert "priority_proposed" not in _props(store, "wi-two")             # without --write: nothing written
    assert _cli(root, "item", "priority", "--backfill", "--write") == 0
    assert "1 written, 0 taken away" in capsys.readouterr().out
    p = _props(store, "wi-two")
    assert (p["priority"], p["priority_proposed"], p["priority_proposed_by"]) == ("P2", "P3", "backfill")
    assert "priority_proposed" not in _props(store, "wi-agrees")
    assert _props(store, "wi-audit")["priority_proposed"] == "P1" and "priority_proposed_by" not in _props(
        store, "wi-audit")
    assert priorities.backfill(store, write=True)["written"] == []        # nothing moves twice
    rows = priorities.lane(store)                                          # the lane lists it, the held level shown
    assert [(r["id"], priorities.mark(r)) for r in rows] == [("wi-two", "P2->P3?")]
    assert "wi-two P2->P3?" in priorities.lane_line(rows, "Ada")
    assert priorities.recompute(store, write=True) == []                  # sync does not redo a backfill's proposal
    assert _cli(root, "item", "priority", "wi-two", "--accept") == 0
    p = _props(store, "wi-two")
    assert p["priority"] == "P3" and p["priority_validated"].endswith(": P3 as proposed, was P2")
    assert priorities.lane(store) == []                                    # validated: out of the lane and the backfill
    assert priorities.backfill(store)["items"] == 2                        # wi-agrees and wi-audit, not wi-two


def test_a_backfill_proposal_taken_away_once_the_score_agrees_and_kept_by_set(store, capsys):
    root = store.parents[1]
    for nid in ("wi-two", "wi-one"):
        graph.set_item(store, nid, ["priority=P1"])
    priorities.backfill(store, write=True)
    assert _props(store, "wi-one")["priority_proposed_by"] == "backfill"
    graph.link(store, "wi-two", "depends_on", "wi-one")                    # a P1 waits on wi-one: P1 inherited
    rep = priorities.backfill(store, write=True)
    assert rep["removed"] == ["wi-one"]
    assert "priority_proposed" not in _props(store, "wi-one")
    assert _cli(root, "item", "priority", "wi-two", "--set", "P1") == 0  # the owner keeps the hand priority
    assert _props(store, "wi-two")["priority_validated"].endswith(": P1 (proposed P3), kept against the proposal")


def test_the_queue_and_next_show_the_lane():
    rows = [{"id": "wi-a", "proposed": "P1"}, {"id": "wi-b", "proposed": "P2"}, {"id": "wi-c", "proposed": "P2"}]
    line = priorities.lane_line(rows, "Ada", first=2)
    assert line == ("3 priorities proposed, to validate by Ada (P1 1, P2 2): wi-a P1?, wi-b P2?, ...; brain item "
                    "priority lists them, ID... --accept or --all --accept validates")
    assert priorities.lane_line([], "Ada") == ""
    data = {"project": "p", "counts": {"decision": 0, "action": 0, "permission": 0}, "entries": [], "days": 7,
            "proposals": rows, "name": "Ada"}
    assert f"  {line.replace('wi-b P2?, ...', 'wi-b P2?, wi-c P2?')}" in queue.render(data)


@pytest.mark.parametrize("props, kept", [({"priority_validated": "Ada, 2026-11-29: P1 as proposed"}, 1),
                                         ({"validated": "Ada: P1"}, 1), ({}, 0)])
def test_the_keep_rate_counts_the_validation_stamp(props, kept):
    assert forecast.keep_rate([{"status": "todo", "props": props}])["kept"] == kept
