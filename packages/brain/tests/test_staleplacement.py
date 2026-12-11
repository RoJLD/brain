"""Stale wave placements (brain.staleplacement, wi-brain-wave-stale-placement): the open items a reached wave left
behind, by a wave prop that names it or by a part_of edge to it not carried on; brain check's warnings (exit 0) and
brain wave retro's lines. Fixtures only: the owner is the tests' Ada."""
from __future__ import annotations

import pytest
from brain import cli, staleplacement, waves
from test_waves import _write

# Two reached waves (s1 shipped as 1.0.0, s2 as 1.1.0), a pending one (s3), a dropped one (s4).
NODES = """\
- {id: ms-core, type: Milestone, status: pending, title: Core}
- {id: wave-s1, type: Milestone, status: reached, title: S1,
   props: {kind: wave, seq: 1, release: 1.0.0, shipped_as: 1.0.0}}
- {id: wave-s2, type: Milestone, status: reached, title: S2,
   props: {kind: wave, seq: 2, release: 1.1.0, shipped_as: 1.1.0}}
- {id: wave-s3, type: Milestone, status: pending, title: S3, props: {kind: wave, seq: 3}}
- {id: wave-s4, type: Milestone, status: dropped, title: S4, props: {kind: wave, seq: 4}}
- {id: wi-prop, type: WorkItem, status: todo, title: P, props: {wave_planned: "s1 (Ada, 2030-01-02)"}}
- {id: wi-release, type: WorkItem, status: todo, title: R, props: {wave: "the wave after 1.0.0 (Ada)"}}
- {id: wi-wave-id, type: WorkItem, status: doing, title: W, props: {planned_wave: "wave-s2"}}
- {id: wi-bound, type: WorkItem, status: todo, title: B, props: {wave_planned: "s2 or later, placed by the composer"}}
- {id: wi-paren, type: WorkItem, status: blocked, title: Pa,
   props: {wave_planned: "with the format wave (s1), if the composer places it"}}
- {id: wi-stage, type: WorkItem, status: todo, title: St, props: {wave_planned: "after 2.0 (was s1)"}}
- {id: wi-pinned-now, type: WorkItem, status: todo, title: Pn, props: {wave_planned: "s3", wave: "s1 (history)"}}
- {id: wi-composed, type: WorkItem, status: todo, title: Co, props: {wave_planned: "s1"}}
- {id: wi-carried, type: WorkItem, status: todo, title: Ca, props: {carried_to: wave-s3}}
- {id: wi-left, type: WorkItem, status: todo, title: L}
- {id: wi-carried-closed, type: WorkItem, status: todo, title: Cc, props: {carried_to: wave-s2}}
- {id: wi-dropped-wave, type: WorkItem, status: todo, title: Dw, props: {wave_planned: "s4"}}
- {id: wi-done, type: WorkItem, status: done, title: D, props: {wave_planned: "s1"}}
- {id: wi-plain, type: WorkItem, status: todo, title: Pl}
- {id: wi-place, type: WorkItem, status: todo, title: Pc, props: {place: "earliest s3", wave_planned: "s1"}}
- {id: wi-owner, type: WorkItem, status: todo, title: Ow, props: {track: owner, wave: "s1"}}
- {id: wi-future, type: WorkItem, status: todo, title: Fu, props: {wave_planned: "s1, moved to s9"}}
- {id: wi-unplaced, type: WorkItem, status: todo, title: Un, props: {wave_planned: "unplaced (was s1)"}}
- {id: wi-trigger, type: WorkItem, status: todo, title: Tr, props: {wave_planned: "once the schema lands (planned s1)"}}
- {id: wi-carried-label, type: WorkItem, status: todo, title: Cl, props: {carried_to: "1.1.0"}}
- {id: wi-carried-ahead, type: WorkItem, status: todo, title: Ch, props: {carried_to: "1.1.1"}}
- {id: wi-carried-noedge, type: WorkItem, status: todo, title: Cn, props: {carried_to: wave-s2, wave_planned: "s1"}}
- {id: wi-pin-trigger, type: WorkItem, status: todo, title: Pt, props: {wave_planned: "s1, after the schema"}}
- {id: wi-paren-beside, type: WorkItem, status: todo, title: Pb,
   props: {wave_planned: "with the format wave (s1), beside wi-plain"}}
- {id: wi-was-after, type: WorkItem, status: todo, title: Wa, props: {wave_planned: "after wi-plain (was s1)"}}
- {id: wi-was-lot, type: WorkItem, status: todo, title: Wl, props: {wave_planned: "its own lot (was s1)"}}
- {id: wi-was-round, type: WorkItem, status: todo, title: Wr, props: {wave_planned: "round 2 (was s1)"}}
- {id: wi-place-reached, type: WorkItem, status: todo, title: Pr, props: {place: "wave s1", wave_planned: "s1"}}
- {id: wi-place-items, type: WorkItem, status: todo, title: Pi, props: {place: "after wi-plain", wave_planned: "s1"}}
- {id: wi-place-later, type: WorkItem, status: todo, title: Pl, props: {place: "out later", wave_planned: "s1"}}
- {id: wi-place-ahead, type: WorkItem, status: todo, title: Pa, props: {place: "wave s1 or s3", wave: "s1"}}
"""
EDGES = """\
- {from: wave-s1, to: ms-core, type: part_of}
- {from: wave-s2, to: ms-core, type: part_of}
- {from: wave-s3, to: ms-core, type: part_of}
- {from: wave-s4, to: ms-core, type: part_of}
- {from: wi-composed, to: wave-s3, type: part_of}
- {from: wi-carried, to: wave-s1, type: part_of}
- {from: wi-left, to: wave-s2, type: part_of}
- {from: wi-carried-closed, to: wave-s1, type: part_of}
- {from: wi-carried-label, to: wave-s1, type: part_of}
- {from: wi-carried-ahead, to: wave-s1, type: part_of}
"""
STALE = {"wi-prop", "wi-release", "wi-wave-id", "wi-bound", "wi-paren", "wi-left", "wi-carried-closed",
         "wi-carried-label", "wi-carried-noedge", "wi-pin-trigger", "wi-place-reached"}


@pytest.fixture
def plan(tmp_path):
    return waves.load(_write(tmp_path / "graph", NODES, EDGES))


def _without(nodes: str, ids: set[str]) -> str:
    """``nodes`` without the nodes ``ids``, their continuation lines included."""
    out, drop = [], False
    for line in nodes.splitlines():
        if line.startswith("- "):
            drop = any(f"id: {i}," in line for i in ids)
        if not drop:
            out.append(line + "\n")
    return "".join(out)


def _by_item(found):
    return {(f.item, f.kind): f for f in found}


def test_a_wave_prop_that_names_a_reached_wave_is_stale_in_each_form(plan):
    got = _by_item(staleplacement.findings(plan))
    assert {k for k in got if k[1] == staleplacement.PROP} == {
        ("wi-prop", "prop"), ("wi-release", "prop"), ("wi-wave-id", "prop"), ("wi-bound", "prop"),
        ("wi-paren", "prop"), ("wi-pin-trigger", "prop"), ("wi-place-reached", "prop")}
    assert got[("wi-prop", "prop")].wave == "wave-s1" and got[("wi-prop", "prop")].key == "wave_planned"
    assert got[("wi-release", "prop")].wave == "wave-s2"   # the wave after 1.0.0: s2
    assert got[("wi-release", "prop")].key == "wave"
    assert got[("wi-wave-id", "prop")].key == "planned_wave"   # doing and blocked are open too
    assert got[("wi-bound", "prop")].wave == "wave-s2"         # an earliest bound on a reached wave is past
    assert got[("wi-paren", "prop")].wave == "wave-s1"         # read again with its parentheses opened


def test_what_is_not_stale(plan):
    items = {f.item for f in staleplacement.findings(plan)}
    # a stage beside a parenthesis, a pending wave named beside a reached one, an item in a pending wave, one carried
    # to a pending wave, a dropped wave (brain check's errors), a done item, an item with no wave at all
    assert not items & {"wi-stage", "wi-pinned-now", "wi-composed", "wi-carried", "wi-dropped-wave", "wi-done",
                        "wi-plain"}


def test_a_placement_settled_elsewhere_makes_the_prop_history(plan):
    items = {f.item for f in staleplacement.findings(plan)}
    # props.place is authoritative; an « out » (track owner); a pin on a wave not made yet (s9); « unplaced » and a
    # trigger are placements, so their parenthesis is an aside, not re-read
    assert not items & {"wi-place", "wi-owner", "wi-future", "wi-unplaced", "wi-trigger"}
    # but a trigger beside the reached wave settles nothing (brain.placement reads it once the stale pin is left out)
    assert "wi-pin-trigger" in items
    assert items == STALE


def test_a_parenthesis_is_opened_only_when_the_text_outside_holds_no_placement(plan):
    items = {f.item for f in staleplacement.findings(plan)}
    assert "wi-paren" in items   # « with the format wave (s1), if the composer places it »: nothing outside
    # a placement outside the parenthesis (items it comes with or after, its own lot, a round): the parenthesis is
    # history, not re-read
    assert not items & {"wi-paren-beside", "wi-was-after", "wi-was-lot", "wi-was-round"}


def test_props_place_is_read_too_and_settles_only_with_a_wave_still_ahead(plan):
    got = _by_item(staleplacement.findings(plan))
    reached = [f for f in staleplacement.findings(plan) if f.item == "wi-place-reached"]
    # a place that pins only a reached wave settles nothing: it is flagged, props.place first
    assert [(f.key, f.wave) for f in reached] == [("place", "wave-s1"), ("wave_planned", "wave-s1")]
    assert reached[0].fix() == ('brain item link wi-place-reached part_of wave-s3 (or brain item set wi-place-reached '
                                '"place=wave wave-s3"; for the backlog, clear props.place)')
    # a place naming no wave (items), « out later », or a wave still ahead beside a reached one settles it
    assert not {i for i, _ in got} & {"wi-place-items", "wi-place-later", "wi-place-ahead", "wi-place"}


def test_an_item_whose_wave_now_is_a_reached_one(plan):
    got = _by_item(staleplacement.findings(plan))
    left, closed = got[("wi-left", "part_of")], got[("wi-carried-closed", "part_of")]
    assert (left.wave, left.carried) == ("wave-s2", False)
    # carried out of s1 to s2, reached: s2 left it behind, not s1
    assert (closed.wave, closed.carried) == ("wave-s2", True)
    assert left.line() == ("wi-left: open, part_of wave-s2, reached, and not carried: brain item set wi-left "
                           "props.carried_to=wave-s3 (or drop it)")
    assert closed.line() == ("wi-carried-closed: open, carried to wave-s2, reached, and carried no further: "
                             "brain item set wi-carried-closed props.carried_to=wave-s3")
    # carried_to as a release: 1.1.0 is reached s2's; 1.1.1 is pending s3's computed label
    assert (got[("wi-carried-label", "part_of")].wave, got[("wi-carried-label", "part_of")].carried) == ("wave-s2",
                                                                                                         True)
    assert not any(f.item == "wi-carried-ahead" for f in got.values())
    # carried with no part_of edge: its carry is its wave, the fix moves the carry (a link would not take it out)
    noedge = got[("wi-carried-noedge", "part_of")]
    assert (noedge.wave, noedge.fix()) == ("wave-s2", "brain item set wi-carried-noedge props.carried_to=wave-s3")
    assert ("wi-carried-noedge", "prop") not in got


def test_each_line_names_the_item_the_wave_and_the_fix(plan):
    lines = staleplacement.lines(plan)
    assert ("stale placement: wi-prop: open, props.wave_planned 's1 (Ada, 2030-01-02)' names wave-s1, reached, and "
            "it is in no pending wave: brain item link wi-prop part_of wave-s3 (or brain item set wi-prop "
            "wave_planned=wave-s3; for the backlog, clear props.wave_planned)") in lines
    # the prop findings alone: a part_of one is brain.waves' « reached, and N open item(s) still in it » already
    assert len(lines) == 8
    assert not any("reached, and not carried" in line or "carried no further" in line for line in lines)
    row = _by_item(staleplacement.findings(plan))[("wi-prop", "prop")].as_dict()
    assert set(row) == {"item", "kind", "wave", "key", "text", "current", "carried", "fix"}
    assert row["current"] == "wave-s3"


def test_with_no_pending_wave_the_fix_says_so(tmp_path):
    nodes = NODES.replace("status: pending, title: S3", "status: reached, title: S3")
    found = _by_item(staleplacement.findings(waves.load(_write(tmp_path / "graph", nodes, EDGES))))
    assert found[("wi-prop", "prop")].current == ""
    assert found[("wi-prop", "prop")].fix() == "no pending wave to carry it to: add one (brain wave add), or drop it"


def test_up_to_keeps_the_waves_up_to_the_one_measured(plan):
    found = staleplacement.findings(plan)
    assert {f.item for f in staleplacement.up_to(plan, found, "wave-s1")} == {"wi-prop", "wi-paren",
                                                                                     "wi-pin-trigger",
                                                                                     "wi-place-reached"}
    assert {f.wave for f in staleplacement.up_to(plan, found, "wave-s3")} == {"wave-s1", "wave-s2"}
    assert staleplacement.up_to(plan, found, "wave-nope") == []


def test_brain_check_warns_and_never_fails_on_it(tmp_path, capsys):
    root = tmp_path / "root"
    _write(root / "notes" / "graph", NODES, EDGES)
    (root / "notes" / "decisions.md").write_text("# Decisions\n", encoding="utf-8")
    rc = cli.main(["--root", str(root), "check"])
    out = capsys.readouterr().out
    assert "warning: plan: stale placement: wi-prop: open, props.wave_planned" in out
    # the part_of kind is not repeated: brain.waves names the same items on its per-wave line, once each
    assert "stale placement: wi-left" not in out and "stale placement: wi-carried-closed" not in out
    reached = next(line for line in out.splitlines() if line.startswith("warning: plan: wave-s2: reached, and"))
    part_of = {f.item for f in staleplacement.findings(waves.load(root / "notes" / "graph")) if f.kind == "part_of"}
    assert all(i in reached for i in part_of) and out.count("wi-left") == 1
    assert "error: plan: stale placement" not in out
    lean = tmp_path / "lean"   # the same store without the stale items: the same exit code
    _write(lean / "notes" / "graph", _without(NODES, STALE),
           "".join(line + "\n" for line in EDGES.splitlines() if not any(f"from: {i}," in line for i in STALE)))
    (lean / "notes" / "decisions.md").write_text("# Decisions\n", encoding="utf-8")
    assert cli.main(["--root", str(lean), "check"]) == rc
    assert "stale placement" not in capsys.readouterr().out
