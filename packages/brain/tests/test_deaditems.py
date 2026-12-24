"""brain next shows the open items that look finished and closes none (brain.deaditems,
wi-brain-close-merged-precision). Invented repos: the engine is acme/motor, the project's other repo is shop."""

import json

import pytest

from brain import cli, closemerged, config, deaditems, graph, lots, releasedeps, typologies

NAMES = frozenset({"acme/motor", "motor"})
GATE = releasedeps.Gate("read", "v0.2.0", "motor", NAMES, frozenset({4, 5}), 3, known=frozenset({1, 2, 3}))
WAITS = "Ada: the release that carries motor #3, its pin, then the install on each machine"


def item(nid="wi-x", status="doing", title="The wheel", **props):
    return {"id": nid, "type": "WorkItem", "status": status, "title": title, "props": props}


def shown(node, gate=GATE, repos=tuple):
    return [(r["why"], r["prs"]) for r in deaditems.delivered({node["id"]: node}, gate, repos)]


@pytest.mark.parametrize("props", [
    {"pr": "motor #3", "external_blocker": WAITS},
    {"pr": "acme/motor #3", "external_blocker": "the next tag, then its pin"},   # the blocker names no pull request
    {"pr": "motor #3", "external_blocker": "the engine release after 0.1.0, or v0.2.0, then its pin"},
    {"merged": "motor #3 (d7dbfefd), on Ada's word", "external_blocker": WAITS},
    {"merged_2026_12_08": "acme/motor#3 (6f7bcc95) after two rounds", "external_blocker": WAITS}])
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
    {"pr": "motor #3", "external_blocker": WAITS, "typology": "life"}])                   # its owner's to close
def test_an_item_that_still_waits_or_holds_work_is_not_said_delivered(props):
    assert shown(item(**props)) == []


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
    text = deaditems.lines([], deaditems.look_at(nodes))
    assert text[0].startswith("To look at, maybe finished (3)")
    assert "  wi-b (a brainstorm, its answers recorded; props.open still asks)" in text
    assert "  wi-e (its 2 lot(s) closed)" in text


def test_a_long_group_is_cut_in_the_text():
    rows = [{"id": f"wi-{k}", "prs": ["motor #3"], "why": "released"} for k in range(deaditems.FIRST + 2)]
    text = deaditems.lines(rows, [], "v0.2.0")
    assert "(22)" in text[0] and "the pinned v0.2.0 holds it" in text[1] and text[-1] == "  ... 2 more (--json)"
    assert deaditems.lines([], []) == []


def test_brain_next_shows_both_groups_and_writes_nothing(store, capsys, monkeypatch, make_repo):
    motor = make_repo("motor", {"a": "1\n"})
    make_repo.commit(motor, {"a": "2\n"}, msg="feat: the wheel (#3)")
    closemerged._git(motor, "tag", "v0.2.0")
    conf = store.parents[1] / config.FILE
    conf.write_text(json.dumps({"v": 1, "engine": {"repo": "acme/motor", "pin": "v0.2.0", "clone": str(motor)}}),
                    encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(conf))
    graph.set_item(store, "wi-two", ["pr=motor #3", f"external_blocker={WAITS}"])
    graph.set_item(store, "wi-one", ["title=Brainstorm: the shelf", "decided=Ada: oak"])
    before = (store / "nodes" / "work.yaml").read_bytes()
    assert cli.main(["--root", str(store.parents[1]), "next", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["delivered"] == [{"id": "wi-two", "prs": ["motor #3"], "why": "released"}]
    assert [r["id"] for r in out["look_at"]] == ["wi-one"]
    assert cli.main(["--root", str(store.parents[1]), "next"]) == 0
    text = capsys.readouterr().out
    assert "Delivered, to close (1)" in text and "  wi-two (motor #3: the pinned v0.2.0 holds it)" in text
    assert "To look at, maybe finished (1)" in text
    assert (store / "nodes" / "work.yaml").read_bytes() == before


def test_brain_next_reads_every_registered_repo_and_names_an_item_once(store, capsys, monkeypatch, make_repo, tmp_path):
    shop = make_repo("shop", {"a": "1\n"})
    make_repo.commit(shop, {"a": "2\n"}, msg="feat: the shelf (#7)")
    (tmp_path / "projects.yaml").write_text("lab:\n  root: root\nshop:\n  root: shop\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    graph.set_item(store, "wi-two", ["pr=shop #7"])
    argv = ["--root", str(store.parents[1]), "next", "--json"]
    assert cli.main(argv) == 0
    assert json.loads(capsys.readouterr().out)["delivered"] == [{"id": "wi-two", "prs": ["shop #7"], "why": "merged"}]
    monkeypatch.setattr("brain.commands.next._merged", lambda pl, repos, kinds: (
        {"release": "0.1.0", "items": {"wi-two": ["shop #7"]}}, {}))   # « merged, to close » says it already
    monkeypatch.setattr(lots, "plan", lambda *a, **k: None)
    assert cli.main(argv) == 0
    assert json.loads(capsys.readouterr().out)["delivered"] == []
