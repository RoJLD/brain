"""wi-brain-post-merge-review-queue: a PR merged without its review round stays marked on its item, and in brain next,
until a review run after the merge is recorded (brain.reviewowed)."""

import json

import pytest

from brain import cli, graph, reviewowed


def _cli(store, *args):
    return cli.main(["--root", str(store.parents[1]), *args])


def _props(store, nid):
    return graph.node_index(store)[nid][1].get("props") or {}


def test_a_mark_stays_in_brain_next_until_settled(store, capsys):
    graph.close_item(store, "wi-two", "lab #12", today="2026-12-14")   # closed by the PR: it still owes its review
    assert _cli(store, "review-owed", "add", "wi-two", "--pr", "lab#12", "--why", "the guard refused the review") == 0
    capsys.readouterr()
    assert _cli(store, "next") == 0
    out = capsys.readouterr().out
    assert "Merged without their review round (1)" in out and "lab #12  wi-two: the guard refused the review" in out
    assert _cli(store, "next", "--json") == 0
    assert [r["pr"] for r in json.loads(capsys.readouterr().out)["review_owed"]] == ["lab #12"]
    assert _cli(store, "review-owed", "settle", "wi-two", "--pr", "lab #12", "--evidence", "run 7: 0 high") == 0
    capsys.readouterr()
    assert _cli(store, "next") == 0
    assert "review round" not in capsys.readouterr().out
    props = _props(store, "wi-two")
    assert reviewowed.OWED not in props and reviewowed.WHY not in props
    assert props[reviewowed.SETTLED].startswith("lab #12 20") and props[reviewowed.SETTLED].endswith("run 7: 0 high")
    assert props["pr"] == "lab #12"


def test_several_prs_on_one_item_settle_one_by_one(store, capsys):
    for pr in ("lab #12", "lab #1", "lab #12"):   # the second mark of #12 writes nothing
        reviewowed.add(store, "wi-one", pr, "on the owner's word")
    assert _cli(store, "review-owed", "--json") == 0
    assert [r["pr"] for r in json.loads(capsys.readouterr().out)] == ["lab #12", "lab #1"]
    reviewowed.settle(store, "wi-one", "lab #1", "run 8", today="2026-12-15")
    props = _props(store, "wi-one")
    assert props[reviewowed.OWED] == "lab #12" and props[reviewowed.WHY] == "on the owner's word"
    assert props[reviewowed.SETTLED] == "lab #1 2026-12-15 run 8" and props["priority"] == "P0"
    with pytest.raises(reviewowed.OwedError, match="reviewed after its merge already"):
        reviewowed.add(store, "wi-one", "lab #1", "again")


@pytest.mark.parametrize("args, why", [
    (("settle", "wi-one", "--pr", "lab #9", "--evidence", "run"), "owes no review of lab #9"),
    (("add", "wi-nope", "--pr", "lab #9", "--why", "w"), "no such item"),
    (("add", "wi-one", "--pr", "#9", "--why", "w"), "a PR is named"),
    (("add", "wi-one", "--pr", "lab #9", "--why", " "), "--why: say it"),
    (("add", "wi-one", "--pr", "lab #9", "--why", "a | b"), "separates the PRs")])
def test_a_wrong_mark_is_refused_and_nothing_is_written(store, capsys, args, why):
    before = (store / "nodes" / "work.yaml").read_bytes()
    assert _cli(store, "review-owed", *args) == 1
    assert why in capsys.readouterr().err and (store / "nodes" / "work.yaml").read_bytes() == before


def test_nothing_owed_says_so(store, capsys):
    assert _cli(store, "review-owed") == 0
    assert "no PR merged without its review round" in capsys.readouterr().out
