"""brain next shows the open items that look finished and closes none (brain.deaditems,
wi-brain-close-merged-precision). Invented repos: the engine is acme/motor, the project's other repo is shop."""

import dataclasses
import json

import pytest

from conftest import run_git
from test_hosted_projects import reg  # noqa: F401 - a store and the projects it hosts, a fixture

from brain import (agenda, cli, closemerged, config, deaditems, graph, lots, ownerwaits, releasedeps, scopes,
                   typologies, waves)

NAMES = frozenset({"acme/motor", "motor"})
GATE = releasedeps.Gate("read", "v0.2.0", "motor", NAMES, frozenset({4, 5}), 3, known=frozenset({1, 2, 3}),
                        cut="2026-12-11")
WAITS = "Ada: the release that carries motor #3, its pin, then the install on each machine"


def item(nid="wi-x", status="doing", title="The wheel", **props):
    return {"id": nid, "type": "WorkItem", "status": status, "title": title, "props": props}


def shown(node, gate=GATE, repos=tuple):
    return [(r["why"], r["prs"]) for r in deaditems.delivered({node["id"]: node}, gate, repos, owner="Ada",
                                                              names=["Ada", "Ada Love"])]


@pytest.mark.parametrize("props", [
    {"pr": "motor #3", "external_blocker": WAITS},
    {"pr": "acme/motor #3", "external_blocker": "the next tag, then its pin"},   # the blocker names no pull request
    {"pr": "motor #3", "external_blocker": "the engine release after 0.1.0, then its pin"},
    {"pr": "motor #3", "external_blocker": "once v0.2.0 is pinned, the install on every machine"},
    {"pr": "motor #3", "external_blocker": "Ada: the tag of the engine release after 0.1.0, which carries motor #2 and "
     "motor #3, then its pin and install.ps1 -Apply on each machine"},
    {"pr": "motor #3", "merged": "acme/motor #3 (d7dbfefd), 2026-12-08 09:10 UTC", "external_blocker": WAITS},
    {"pr": "motor #3", "external_blocker": "motor #3 merged on 2026-12-10: the release that carries it"},
    {"pr": "motor #3", "external_blocker": "motor #3 merged on 2026-12-11: the release that carries it"},
    {"pr": "motor #3", "external_blocker": "acme/motor#3 merged on 2026-12-08 (6f7bcc95): the engine release that "
     "carries it (Ada signs the tag), its pin PR, then install.ps1 -Apply by Ada on each machine"},
    {"pr": "https://github.com/acme/motor/pull/3",
     "external_blocker": "the release that carries https://github.com/acme/motor/pull/3"},
    {"merged": "motor #3 (d7dbfefd), 2026-12-08 09:10 UTC", "external_blocker": WAITS},
    {"merged_2026_12_08": "acme/motor#3 (6f7bcc95)", "external_blocker": WAITS}])
def test_an_awaited_release_that_is_pinned_says_its_item_delivered(props):
    assert shown(item(**props)) == [("released", ["motor #3"])]
    assert shown(item(status="done", **props)) == [] and shown(item(status="dropped", **props)) == []


@pytest.mark.parametrize("props", [
    {"pr": "motor #4", "external_blocker": "the release that carries motor #4"},          # merged after the pinned tag
    {"pr": "motor #3", "external_blocker": "the release that carries motor #3 and motor #5"},   # one of the two is not
    {"pr": "motor #3", "external_blocker": "Ada signs in on her laptop"},                 # it waits on something else
    {"external_blocker": "Ada: turn the key on once the release that holds motor #3 runs"},   # what it waits for
    {"merged_by": "motor #3's coordinator", "external_blocker": WAITS},
    {"merged_2": "motor #2 recombined", "external_blocker": WAITS},
    {"pr": "shop #3", "external_blocker": "the release of the shop"},                     # not the engine's
    {"pr": "motor #3", "external_blocker": WAITS, "left": "the docs"},
    {"pr": "motor #3", "external_blocker": WAITS, "open": "which colour?"},
    {"pr": "motor #3", "external_blocker": WAITS, "standing": "yes"},
    {"pr": "motor #3, shop #99", "external_blocker": "the next tag, then its pin"},       # shop's is not merged
    {"pr": "motor #3, then #5", "external_blocker": "the next tag, then its pin"},        # a repo nobody can tell
    {"pr": "motor #3", "external_blocker": "the release that carries shop #99"},
    {"pr": "motor #3", "external_blocker": "the release that carries #5"},
    {"pr": "motor #3", "external_blocker": "the release that carries motor #3 plus PR #5"},
    {"pr": "motor #3", "external_blocker": "install once the release v0.3.0 is pinned"},  # a later one
    {"pr": "motor #3", "external_blocker": "Ada approves the release notes"},
    {"pr": "motor #3", "external_blocker": "Ada types the card's PIN"},
    {"pr": "other/motor #3", "external_blocker": "the next tag, then its pin"},           # another owner's
    {"pr": "motor #3 (part 1 of 3)", "external_blocker": WAITS},
    {"merged": "motor #3, on Ada's word, its first half", "external_blocker": WAITS},
    {"pr": "motor #3", "external_blocker": WAITS, "typology": "life"}])                   # its owner's to close
def test_an_item_that_still_waits_or_holds_work_is_not_said_delivered(props):
    assert shown(item(**props)) == []


@pytest.mark.parametrize("blocker", [
    "Ada: once the 1.0 release is out, publish the shop", "the 1.0 release", "the release 1.0", "the release v1",
    "wait for the v0.3 release", "the release 0.3.x", "the release 0.x", "the next release after v0.2.0",
    "the release after v0.2.0", "the next release, v0.2.0 is out", "the release after the pinned release",
    "the release, then the next tag", "v0.2.0 is pinned, then the next release",
    "the release that carries motor #3, then Ada types the token of the shop",
    "Ada: the release, then her go to publish the repository", "Ada: pin the release, then arm the nightly task",
    "a week of use after the release", "Ada releases the money for the server", "the release, then Ada signs",
    "the release, then the install on each machine by 2027-01-15", "the release on each of the 3 machines",
    "motor #3 merged on 2026-12-30: the release that carries it",   # a day after the pinned tag's
    "the release, then a PR", "not the release", "the release?", "the install on each machine", "Ada: PIN",
    "released; waits for Ada", "the release is out, it waits on Ada", "v0.2.0 is pinned, waiting for Ada",
    "the release, then Ada", "the release is held by Ada", "Ada holds the release", "wait for the pin from Ada",
    "the release that carries 6f7bcc95", "v0.2.0 is out, wait for the release", "the release, then ...",
    "v0.2.0 is pinned; waiting for the release that carries it", "the release, and then", "the release...",
    "on each release, Ada installs it", "the release, the install on each machine by 20270115", "the release on 01/02"])
def test_a_blocker_that_says_more_than_the_way_to_the_pinned_release_still_waits(blocker):
    assert shown(item(pr="motor #3", external_blocker=blocker)) == []
    later = dataclasses.replace(GATE, pin="v4.0.0")   # a bare number is no version
    assert not blocker.endswith("machines") or shown(item(pr="motor #3", external_blocker=blocker), later) == []


def test_a_pin_that_is_no_version_is_compared_with_none():
    odd = dataclasses.replace(GATE, pin="main")
    assert shown(item(pr="motor #3", external_blocker="the 0.1.0 release"), odd) == []
    assert shown(item(pr="motor #3", external_blocker="the next release"), odd)


@pytest.mark.parametrize("props", [
    {"pr": "the second half, to open", "merged": "motor #3"}, {"pr": "none yet", "merged": "motor #3"},
    {"merged": "motor #3", "merged_2026_12_09": "step 2 not merged"},
    {"merged": "motor #3", "merged_2026_12_09": "motor #9"},
    {"pr": "motor #3", "merged": "motor #3, part 1 of 2"}, {"pr": "motor #3", "merged": "motor #3, then motor #9"},
    {"pr": "motor #3", "pr_2": "motor #9"}, {"pr": "motor #3", "prs": "motor #9"}, {"pr": "motor #3, ..."}])
def test_every_record_of_a_delivery_is_read(props):
    assert shown(item(**props)) == [] and shown(item(**props, external_blocker=WAITS)) == []


@pytest.mark.parametrize("log", [
    "(first lot); the second lot still to do", "; the docs remain to write", ", reverted the same day",
    ", waits for Bob", ", to be redone", ", but the tests fail", ", then the docs",
    ", waits on Ada's word", ", on Ada's word once the docs are in", ", not on Ada's word", ", on Bob's word",
    ", on Ada's words", ", on Ada's word-list", ", on Ada word", ", Ada's word",
    ", at noon, on Ada's word"])   # « noon » alone keeps it out: an hour in figures is allowed, the phrase too
def test_a_merge_log_beside_the_pull_request_is_read_as_strictly(log):
    for props in ({"pr": "motor #3", "merged": f"motor #3 {log}"}, {"pr": "motor #3", "merged_2026_12_08": log}):
        assert shown(item(**props)) == [] and shown(item(**props, external_blocker=WAITS)) == []


def test_a_merge_log_may_say_on_whose_word_it_merged():
    for log in ("motor #3 (d7dbfefd), at 12:00 UTC, on Ada's word", "motor #3, on Ada’s word.",
                "motor #3 on Ada Love's word, 2026-12-08"):
        assert shown(item(pr="motor #3", merged=log)) == [("merged", ["motor #3"])]
        assert shown(item(merged=log, external_blocker=WAITS)) == [("released", ["motor #3"])]
        assert shown(item(pr=log)) == []                                      # a log's phrase, not the record's
        one = {"wi-x": item(pr="motor #3", merged=log)}
        assert deaditems.delivered(one, GATE) == []                           # no name known: nobody's word


def test_a_wait_on_the_owner_said_in_prose_keeps_an_item_out():
    said = {"pr": "motor #3", "progress": "merged; waits on Ada's install of the binary"}
    nodes = {n["id"]: n for n in (item("wi-prose", **said), item("wi-free", pr="motor #3"),
                                  item("wi-seen", **said, owner_wait_checked="2026-12-10: installed since"))}
    assert deaditems.waiting(waves.build(nodes, [])) == {"wi-prose"}
    nodes["wi-odd"] = {**item("wi-odd"), "props": ["a list"]}   # its prose cannot be read: a doubt on all, no crash
    assert deaditems.waiting(waves.build(nodes, [])) == set(nodes)


@pytest.mark.parametrize("pr", [
    "motor #3 (1 of 3)", "motor #3 (1/3)", "motor #3 (lot 1)", "motor #3 (spec only)", "motor #3 (draft)",
    "motor #3 (WIP)", "motor #3, the rest to follow", "motor #3 (reverted)", "motor #3 (first half)",
    "motor #3; then the docs", "motor #3?", "not motor #3"])
def test_a_pull_request_said_with_any_other_word_may_be_a_part(pr):
    assert shown(item(pr=pr)) == [] and shown(item(pr=pr, external_blocker=WAITS)) == []


def test_a_pull_request_said_with_dates_and_commits_is_whole():
    for pr in ("motor #3", "motor #3, merged 2026-12-10 at f1bc482392dc047f6f1c3e16e7869dc5a964e9f2", "motor #3."):
        assert shown(item(pr=pr)) == [("merged", ["motor #3"])]
    assert shown(item(pr=["motor #2", "motor #3"])) == [("merged", ["motor #2", "motor #3"])]


@pytest.mark.parametrize("props", [
    {"needs": "a key"}, {"waiting_for": "Bob"}, {"gate": {"kind": "calendar", "days": 28}}, {"left": "the docs"},
    {"left_2026_12_20": "the docs"}, {"left_on_machines": "a folder"}, {"open": "which?"}, {"open_2": "which?"},
    {"after_external": "shop:wi-9"}, {"external_note": "Bob"}, {"every": "weekly"}, {"scheduled": "2027-01-15"},
    {"done": "2026-12-10 the wheel"}, {"dropped": "2026-12-10"}, {"audit_repo": "motor"}])
def test_an_item_that_says_it_waits_or_was_reopened_is_not_said_delivered(props):
    assert shown(item(pr="motor #3", **props)) == []
    assert shown(item(pr="motor #3", external_blocker=WAITS, **props)) == []
    assert shown(item(pr="motor #3", **{k: "" for k in props}))   # an empty prop says nothing


def test_the_shops_own_release_is_not_the_engines(make_repo):
    shop = make_repo("shop", {"a": "1\n"})
    make_repo.commit(shop, {"a": "2\n"}, msg="feat: the shelf (#3)")
    repos = lambda: [("shop", shop)]   # noqa: E731
    assert shown(item(pr="shop #3"), repos=repos)
    for blocker in ("the release of the shop", "the release that carries it", "the release that carries shop #3"):
        assert shown(item(pr="shop #3", external_blocker=blocker), repos=repos) == []


def test_what_the_plan_knows_waits():
    nodes = {n["id"]: n for n in (*(item(f"wi-{k}", pr="motor #3") for k in ("ask", "late", "whole", "held", "free")),
                                  item("wi-step", "todo"), item("wi-was", "done"))}
    plan = waves.build(nodes, [{"from": "wi-late", "to": "wi-step", "type": "depends_on"},
                               {"from": "wi-step", "to": "wi-whole", "type": "part_of"},
                               {"from": "wi-was", "to": "wi-free", "type": "part_of"},
                               {"from": "wi-free", "to": "wi-was", "type": "depends_on"}],
                       {"wi-ask": ["ddr-2026-12-20-colour"]})
    plan.claims = {"wi-held": {"kind": "held"}, "wi-free": {"kind": "mine"}}
    assert deaditems.waiting(plan) == {"wi-ask", "wi-late", "wi-whole", "wi-held"}
    assert [r["id"] for r in deaditems.delivered(nodes, GATE, skip=deaditems.waiting(plan))] == ["wi-free"]


def test_a_merged_pull_request_says_its_item_delivered_when_nothing_waits(make_repo):
    shop = make_repo("shop", {"a": "1\n"})
    make_repo.commit(shop, {"a": "2\n"}, msg="feat: the shelf (#7)")
    closemerged._git(shop, "remote", "add", "origin", "https://github.com/acme/shop.git")
    repos = lambda: [("shop", shop)]   # noqa: E731
    assert shown(item(pr="other/shop #7"), repos=repos) == []                 # another owner's repo of that name
    assert shown(item("wi-x", "blocked", pr="shop #7"), repos=repos) == []
    assert shown(item(pr="shop #7 (step 1)"), repos=repos) == []
    assert shown(item(pr="motor #3, shop #7", external_blocker="the next tag"), repos=repos) == [
        ("released", ["motor #3", "shop #7"])]
    assert shown(item(pr="motor #2")) == [("merged", ["motor #2"])]
    assert shown(item(pr="motor #4, #5")) == [("merged", ["motor #4", "motor #5"])]   # not released yet
    assert shown(item(pr="motor #9")) == []                                   # the clone knows no such merge
    assert shown(item(pr="shop #7, merged 2026-12-10"), repos=repos) == [("merged", ["shop #7"])]
    assert shown(item(pr="acme/shop #7"), repos=repos) == [("merged", ["shop #7"])]
    assert shown(item(pr="motor #2, shop #8"), repos=repos) == []             # one of them is still open
    assert shown(item(pr="#7"), repos=repos) == [] and shown(item(pr="attic #7"), repos=repos) == []
    assert shown(item(pr="shop #7", left="its docs"), repos=repos) == []
    assert shown(item(merged="motor #2")) == []                               # a step's merge, said in prose


def test_a_reverted_pull_request_delivers_nothing(make_repo):
    shop = make_repo("shop", {"a": "1\n"})
    make_repo.commit(shop, {"a": "2\n"}, msg="feat: the shelf (#3)")
    assert shown(item(pr="shop #3"), repos=lambda: [("shop", shop)])
    make_repo.commit(shop, {"a": "1\n"}, msg='Revert "feat: the shelf (#3)" (#4)')
    make_repo.commit(shop, {"a": "3\n"}, msg="feat: the door (#5)")
    assert shown(item(pr="shop #3"), repos=lambda: [("shop", shop)]) == []
    assert shown(item(pr="shop #5"), repos=lambda: [("shop", shop)])
    gate = releasedeps.Gate("read", "v0.2.0", "motor", NAMES, frozenset({4, 5}), 3, known=frozenset({1, 2, 3}),
                            clone=str(shop))   # the engine's own clone, read for its reverts
    assert shown(item(pr="motor #3"), gate) == [] and shown(item(pr="motor #2"), gate)
    assert shown(item(pr="motor #3", external_blocker=WAITS), gate) == []
    gate.clone = str(shop.parent / "gone")   # its reverts cannot be read: a doubt
    assert shown(item(pr="motor #2"), gate) == []


SHELF = "Merge pull request #3 from acme/shelf\n\nfeat: the shelf"


@pytest.mark.parametrize("merge, undo", [
    (SHELF, 'Merge pull request #4 from acme/back\n\nRevert "Merge pull request #3 from acme/shelf"'),
    (SHELF, 'Revert "Merge pull request #3 from acme/shelf" (#4)'),
    (SHELF, "This reverts commit {sha}, reversing\nchanges made to 0123456789."),
    (SHELF, "Merge pull request #4 from acme/revert-3-shelf\n\nfix: take the shelf out again"),
    ("feat: the shelf (#3)", 'Revert "feat: the shelf (#3)"'),
    ("feat: the shelf (#3)", "fix: take the shelf out again (#4)\n\nReverts acme/shop#3"),
    ("feat: the shelf (#3)", "revert: feat: the shelf (#3)"),
    ("feat: the shelf (#3)", "fix: revert the shelf (#3) (#4)"),
    ("feat: the shelf (#3)", "chore: back out #3 (#4)"),
    ("feat: the shelf (#3)", "Rolled back #3 (#4)"),
    ("feat: the shelf (#3)", "Undo #3 (#4)"),
    ("feat: the shelf (#3)", "Revert https://github.com/acme/shop/pull/3 (#4)"),
    ("feat: the shelf (#3)", "fix: x (#4)\n\nThis partially reverts commit {sha}."),
    ("feat: the shelf (#3)", "fix: take the shelf out again (#4)\n\n* fix: x\n\n  This PR reverts #3.")])
def test_every_way_to_take_a_pull_request_out_again_is_read(make_repo, merge, undo):
    shop = make_repo("shop", {"a": "1\n"})
    sha = make_repo.commit(shop, {"a": "2\n"}, msg=merge)
    make_repo.commit(shop, {"a": "3\n"}, msg="feat: revert to the older door (#5)")   # it takes nothing out
    repos = lambda: [("shop", shop)]   # noqa: E731
    assert shown(item(pr="shop #3"), repos=repos) and shown(item(pr="shop #5"), repos=repos)
    make_repo.commit(shop, {"a": "1\n"}, msg=undo.format(sha=sha))
    assert shown(item(pr="shop #3"), repos=repos) == [] and shown(item(pr="shop #5"), repos=repos)


def test_a_commit_of_a_merged_branch_taken_out_later_takes_out_its_pull_request(make_repo):
    shop, sha = make_repo("shop", {"a": "1\n"}), {}

    def branch(name, number, *commits):
        run_git(shop, "checkout", "-q", "-b", name)
        for k, msg in enumerate(commits):
            sha[name, k] = make_repo.commit(shop, {f"{name}{k}": "x\n"}, msg=msg.format(**{"sha": sha.get((name, 0))}))
        run_git(shop, "checkout", "-q", "main")
        run_git(shop, "merge", "-q", "--no-ff", "-m", f"Merge pull request #{number} from acme/{name}\n\nx", name)
    branch("shelf", 3, "feat: the shelf")
    branch("door", 4, "feat: the door", 'Revert "feat: the door"\n\nThis reverts commit {sha}.', "feat: a better door")
    repos = lambda: [("shop", shop)]   # noqa: E731
    assert shown(item(pr="shop #3"), repos=repos) and shown(item(pr="shop #4"), repos=repos)   # its own affair
    branch("tidy", 5, f'Revert "feat: the shelf"\n\nThis reverts commit {sha["shelf", 0]}.')
    assert shown(item(pr="shop #3"), repos=repos) == [] and shown(item(pr="shop #5"), repos=repos)


def test_a_parent_waits_for_its_lots():
    nodes = {n["id"]: n for n in (item(pr="motor #2", lots="wi-a, wi-b"), item("wi-a", "done"), item("wi-b", "todo"))}
    assert deaditems.delivered(nodes, GATE) == [] and deaditems.look_at(nodes) == []
    nodes["wi-b"]["status"] = "dropped"
    assert [r["id"] for r in deaditems.delivered(nodes, GATE)] == ["wi-x"]
    mine = {"wi-x": nodes["wi-x"], "wi-a": nodes["wi-a"]}   # a hosted slice, wi-b outside it
    assert deaditems.look_at(mine) == [] and len(deaditems.look_at(mine, every=nodes)) == 1
    nodes["wi-b"]["status"] = "todo"
    assert deaditems.look_at(mine, every=nodes) == []


def test_a_broken_catalog_shows_nothing(monkeypatch):
    def broken():
        raise typologies.CatalogError("unreadable")
    monkeypatch.setattr(typologies, "engine", broken)
    assert shown(item(pr="motor #2")) == [] and deaditems.look_at({"wi-e": item("wi-e", lots="wi-a"),
                                                                   "wi-a": item("wi-a", "done")}) == []


def test_nothing_is_read_nor_said_without_a_gate_or_a_repo(tmp_path):
    def never():
        raise AssertionError("no item names another repo: none is read")
    assert shown(item(pr="motor #2"), repos=never) and shown(item(title="no pr"), repos=never) == []
    off = releasedeps.Gate()
    assert shown(item(pr="motor #3", external_blocker=WAITS), off) == [] and shown(item(pr="motor #2"), off) == []
    assert shown(item(pr="shop #7"), repos=lambda: [("shop", tmp_path / "gone")]) == []


def test_what_may_be_finished_is_to_look_at():
    nodes = {n["id"]: n for n in (
        item("wi-a", title="Brainstorm: the shelf", decided_2026_12_11="Ada: oak"),
        item("wi-b", title="Brainstorm: the door", decided="Ada: blue", open="which blue?"),
        item("wi-c", title="Brainstorm: the roof"),                     # no answer yet
        item("wi-d", decided="Ada: yes"),                               # decided, then to build: no brainstorm
        item("wi-e", lots="wi-done, wi-gone"), item("wi-f", lots="wi-done, wi-a"),
        item("wi-g", lots="1 the frame; 2 the glass"), item("wi-h", lots="wi-done, wi-nowhere"),
        item("wi-j", lots="1 wi-done; 2 the glass, to do"),             # a lot said in words may be open
        item("wi-k", title="Brainstorm: my sleep", decided="Ada: yes", typology="life"),
        item("wi-done", "done"), item("wi-gone", "dropped"),
        item("wi-i", "done", title="Brainstorm: old", decided="Ada: no"))}
    assert {r["id"]: r["open"] for r in deaditems.look_at(nodes)} == {"wi-a": False, "wi-b": True, "wi-e": False}
    assert [r["id"] for r in deaditems.look_at(nodes, {"wi-a"})] == ["wi-b", "wi-e"]
    for left in ({"left": "write the spec"}, {"left_2026_12_20": "x"}, {"standing": "yes"}):   # its advice, followed
        assert deaditems.look_at({"wi-a": item("wi-a", title="Brainstorm: x", decided="Ada: oak", **left)}) == []
    text = deaditems.lines([], deaditems.look_at(nodes))
    assert text[0].startswith("To look at, maybe finished (3)")
    assert "  wi-b (a brainstorm, its answers recorded; props.open still asks)" in text
    assert "  wi-e (its 2 lot(s) closed)" in text


def test_a_long_group_is_cut_in_the_text():
    rows = [{"id": f"wi-{k}", "prs": ["motor #3"], "why": "released", "blocker": "the tag"}
            for k in range(deaditems.FIRST + 2)]
    text = deaditems.lines(rows, [], "v0.2.0")
    assert "(22)" in text[0] and "the pinned v0.2.0 holds it" in text[1] and text[-1] == "  ... 2 more (--json)"
    assert deaditems.lines([], []) == []


def test_brain_next_shows_both_groups_and_writes_nothing(store, capsys, monkeypatch, make_repo):
    motor = make_repo("motor", {"a": "1\n"})
    make_repo.commit(motor, {"a": "2\n"}, msg="feat: the wheel (#3)")
    closemerged._git(motor, "tag", "v0.2.0")
    conf = store.parents[1] / config.FILE
    engine = {"repo": "acme/motor", "pin": "v0.2.0", "clone": str(motor)}
    conf.write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"}, "engine": engine}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(conf))
    graph.set_item(store, "wi-two", ["pr=motor #3", f"external_blocker={WAITS}"])
    graph.set_item(store, "wi-one", ["title=Brainstorm: the shelf", "decided=Ada: oak"])
    before = (store / "nodes" / "work.yaml").read_bytes()
    assert cli.main(["--root", str(store.parents[1]), "next", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    start = WAITS[:77] + "..."
    assert out["delivered"] == [{"id": "wi-two", "prs": ["motor #3"], "why": "released", "blocker": start}]
    assert [r["id"] for r in out["look_at"]] == ["wi-one"]
    assert cli.main(["--root", str(store.parents[1]), "next"]) == 0
    text = capsys.readouterr().out
    assert "Delivered, to close (1)" in text and \
        f"  wi-two (motor #3: the pinned v0.2.0 holds it); its blocker: {start}" in text
    assert "To look at, maybe finished (1)" in text
    assert (store / "nodes" / "work.yaml").read_bytes() == before
    graph.set_item(store, "wi-two", ["external_blocker="])
    assert _next(store, capsys)["delivered"] == [{"id": "wi-two", "prs": ["motor #3"], "why": "merged", "blocker": ""}]
    names = []
    monkeypatch.setattr(ownerwaits, "names", lambda root=None: names.append(root) or ["Ada"])
    graph.set_item(store, "wi-two", ["progress=merged; waits on Ada's install"])
    assert _next(store, capsys)["delivered"] == [] and set(names) == {store.parents[1]}   # as brain check warns
    graph.set_item(store, "wi-two", ["progress=", "merged=motor #3, on Ada's word"])
    assert _next(store, capsys)["delivered"]
    monkeypatch.setattr(waves, "_pending_ddrs", lambda root: {"wi-two": ["ddr-2026-12-20-colour"]})
    assert _next(store, capsys)["delivered"] == []                            # the plan's own waits are read


def _next(store, capsys) -> dict:
    assert cli.main(["--root", str(store.parents[1]), "next", "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def test_a_reopened_item_is_not_said_delivered_again(store, capsys, make_repo, tmp_path, monkeypatch):
    shop = make_repo("shop", {"a": "1\n"})
    make_repo.commit(shop, {"a": "2\n"}, msg="feat: the shelf (#7)")
    (tmp_path / "projects.yaml").write_text("lab:\n  root: root\nshop:\n  root: shop\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    graph.set_item(store, "wi-two", ["pr=shop #7"])
    assert [r["id"] for r in _next(store, capsys)["delivered"]] == ["wi-two"]
    graph.close_item(store, "wi-two", pr="shop #7", outcome="the shelf")
    graph.set_item(store, "wi-two", ["status=todo"])
    assert _next(store, capsys)["delivered"] == []


def test_a_hosted_project_is_shown_its_own_slice_in_both_groups(reg, capsys, make_repo, monkeypatch):  # noqa: F811
    till = make_repo("till", {"a": "1\n"})
    make_repo.commit(till, {"a": "2\n"}, msg="feat: the till (#7)")
    f = reg / "brain" / "projects.yaml"
    f.write_text(f.read_text(encoding="utf-8") + "till: {root: ../till}\n", encoding="utf-8")
    store = reg / "acme" / "notes" / "graph"
    for nid in ("wi-shop-a", "wi-acme-core"):
        graph.set_item(store, nid, ["pr=till #7"])
    for nid in ("wi-shop-b", "wi-acme-ask"):
        graph.set_item(store, nid, ["title=Brainstorm: the shelf", "decided=Ada: oak"])

    def shown_to(project):
        assert cli.main(["--project", project, "next", "--json"]) == 0
        out = json.loads(capsys.readouterr().out)
        return [[r["id"] for r in out[k]] for k in ("delivered", "look_at")]
    assert shown_to("shop") == [["wi-shop-a"], ["wi-shop-b"]]
    assert shown_to("acme") == [["wi-acme-core", "wi-shop-a"], ["wi-acme-ask", "wi-shop-b"]]
    without = scopes.Sphere(frozenset({"shop"}))   # an agent's session in acme, shop of the personal sphere
    monkeypatch.setattr(agenda, "unseen", lambda root=None: without)
    assert shown_to("acme") == [["wi-acme-core"], ["wi-acme-ask"]]

    def broken(root=None):
        raise ValueError("cannot be told")
    monkeypatch.setattr(agenda, "unseen", broken)
    assert shown_to("acme") == [[], []]


def test_an_item_is_in_one_group_and_a_held_one_in_none(store, capsys, make_repo, tmp_path, monkeypatch):
    shop, twin = make_repo("shop", {"a": "1\n"}), make_repo("twin", {"a": "1\n"})
    make_repo.commit(shop, {"a": "2\n"}, msg="feat: the shelf (#7)")
    (tmp_path / "projects.yaml").write_text(
        "lab:\n  root: root\n  repos: [{path: ../shop, name: shop}]\nother:\n  root: twin\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    assert shown(item(pr="shop #7"), repos=lambda: [("shop", shop), ("shop", twin)])   # the first of a name stands
    graph.set_item(store, "wi-two", ["title=Brainstorm: the shelf", "decided=Ada: oak", "pr=shop #7"])
    out = _next(store, capsys)
    assert [r["id"] for r in out["delivered"]] == ["wi-two"] and out["look_at"] == []
    monkeypatch.setattr(waves.Plan, "held", lambda self, nid: {"kind": "held"})
    out = _next(store, capsys)
    assert out["delivered"] == [] and out["look_at"] == []


def test_brain_next_reads_every_registered_repo_and_names_an_item_once(store, capsys, monkeypatch, make_repo, tmp_path):
    shop = make_repo("shop", {"a": "1\n"})
    make_repo.commit(shop, {"a": "2\n"}, msg="feat: the shelf (#7)")
    (tmp_path / "projects.yaml").write_text("lab:\n  root: root\nshop:\n  root: shop\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    graph.set_item(store, "wi-two", ["pr=shop #7"])
    argv = ["--root", str(store.parents[1]), "next", "--json"]
    assert cli.main(argv) == 0
    assert json.loads(capsys.readouterr().out)["delivered"] == [
        {"id": "wi-two", "prs": ["shop #7"], "why": "merged", "blocker": ""}]
    monkeypatch.setattr("brain.commands.next._merged", lambda pl, repos, kinds: (
        {"release": "0.1.0", "items": {"wi-two": ["shop #7"]}}, {}))   # « merged, to close » says it already
    monkeypatch.setattr(lots, "plan", lambda *a, **k: None)
    assert cli.main(argv) == 0
    assert json.loads(capsys.readouterr().out)["delivered"] == []
