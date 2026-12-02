"""wi-brain-node-aliases: a node's id is frozen once written, its other names go to props.aliases (research_graph's
aliases: one fold, per-store uniqueness). brain item alias add|rm writes them; every brain item command, brain adr
show and brain spec show read an alias as its node's id with a notice; brain item set ID id=... is refused; an alias
is removed only when nothing names it any more (the owner's removal clause)."""

from __future__ import annotations

from brain import decisions, graph
from test_reads import _brain, _run

AT = "2026-11-01T10:00:00Z"


def _root(store):
    return store.parents[1]


def _work(store) -> str:
    return (store / "nodes" / "work.yaml").read_text(encoding="utf-8")


def test_alias_add_writes_a_list_and_every_item_command_reads_it(store, capsys):
    root = _root(store)
    rc, out, _ = _run(capsys, root, "item", "alias", "add", "wi-one", "wi-first", "First item")
    assert rc == 0 and "alias add: wi-one answers to wi-first, First item" in out
    assert 'aliases: [wi-first, "First item"]' in _work(store)
    assert graph.node_index(store)["wi-one"][1]["props"]["aliases"] == ["wi-first", "First item"]
    rc, out, err = _run(capsys, root, "item", "set", "WI_FIRST", "status=doing")
    assert rc == 0 and out.startswith("set: wi-one [doing]")
    assert "brain: note: 'WI_FIRST' is an alias of 'wi-one', the node's id (frozen): written to wi-one" in err
    rc, out, err = _run(capsys, root, "item", "link", "wi-two", "specified_by", "first-item")
    assert rc == 0 and "link: wi-two -specified_by-> wi-one" in out
    rc, out, _ = _run(capsys, root, "item", "unlink", "wi-two", "wi-first")
    assert rc == 0 and "wi-two -specified_by-> wi-one removed" in out
    rc, out, _ = _run(capsys, root, "item", "close", "wi-first", "--evidence", "a render", "--status", "dropped")
    assert rc == 0 and out.startswith("close: wi-one [dropped]")


def test_add_refuses_a_name_another_node_answers_to(store, capsys):
    root = _root(store)
    assert _run(capsys, root, "item", "alias", "add", "wi-one", "wi-first")[0] == 0
    for argv, why in [(("wi-two", "WI_ONE"), "wi-one answers to this name already"),
                      (("wi-two", "wi first"), "wi-one answers to this name already"),
                      (("wi-one", "Wi_One"), "is its own id"),
                      (("wi-one", "WI-FIRST"), "is its alias already"),
                      (("wi-one", " padded"), "no surrounding space")]:
        rc, _, err = _run(capsys, root, "item", "alias", "add", *argv)
        assert rc == 1 and why in err, (argv, err)
    rc, _, err = _run(capsys, root, "item", "add", "wi-first", "--title", "x", "--priority", "P2")
    assert rc == 1 and "wi-one answers to this name already" in err


def test_an_id_is_frozen_and_aliases_are_written_by_their_command(store, capsys):
    root = _root(store)
    rc, _, err = _run(capsys, root, "item", "set", "wi-one", "id=wi-uno")
    assert rc == 1 and "an id is frozen once written" in err and "brain item alias add wi-one NAME" in err
    rc, _, err = _run(capsys, root, "item", "set", "wi-one", "props.aliases=x")
    assert rc == 1 and "written by brain item alias add|rm" in err
    assert "wi-uno" not in _work(store) and "aliases" not in _work(store)


def test_rm_is_refused_while_a_node_an_edge_or_a_ddr_names_the_alias(store, capsys):
    root = _root(store)
    assert _run(capsys, root, "item", "alias", "add", "wi-one", "wi-first", "wi-uno")[0] == 0
    assert _run(capsys, root, "item", "set", "wi-two", "related=WI_First, ms-x")[0] == 0   # another spelling resolves
    rc, _, err = _run(capsys, root, "item", "alias", "rm", "wi-one", "wi-first")
    assert rc == 1 and "wi-first: still names wi-one in 1 place(s) (wi-two props.related)" in err
    assert _run(capsys, root, "item", "set", "wi-two", "related=wi-one, ms-x")[0] == 0
    with (store / "edges" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write("- {from: wi-two, to: wi-first, type: depends_on}\n")
    rc, _, err = _run(capsys, root, "item", "alias", "rm", "wi-one", "WI_FIRST")
    assert rc == 1 and "work.yaml: wi-two -> wi-first" in err
    decisions.ask(root, title="Which name", question="Which name?", options=["A: a", "B: b"], why="a", at=AT,
                  items=["wi-uno"])
    rc, _, err = _run(capsys, root, "item", "alias", "rm", "wi-one", "WI_UNO")   # the DDR names it as the node does
    assert rc == 1 and "ddr-" in err and "(its links)" in err
    assert graph.node_index(store)["wi-one"][1]["props"]["aliases"] == ["wi-first", "wi-uno"]


def test_rm_takes_the_alias_away_once_nothing_names_it(store, capsys):
    root = _root(store)
    assert _run(capsys, root, "item", "alias", "add", "wi-two", "wi-second")[0] == 0
    rc, out, _ = _run(capsys, root, "item", "alias", "rm", "wi-two", "wi-second")
    assert rc == 0 and "alias rm: wi-two answers to its id only" in out
    assert "props" not in graph.node_index(store)["wi-two"][1]   # its only prop gone, the props mapping with it
    rc, _, err = _run(capsys, root, "item", "alias", "rm", "wi-two", "wi-second")
    assert rc == 1 and "wi-second: not an alias of wi-two" in err


def test_the_readers_resolve_an_alias_with_a_notice(store, capsys):
    root = _brain(store)
    assert _run(capsys, root, "item", "alias", "add", "wi-one", "wi-first")[0] == 0
    assert _run(capsys, root, "item", "alias", "add", "spec-x", "spec-ex")[0] == 0
    rc, out, err = _run(capsys, root, "item", "show", "WI-FIRST")
    assert rc == 0 and out.startswith("wi-one  [WorkItem todo]")
    assert err.count("note: 'WI-FIRST' is an alias of 'wi-one', the node's id (frozen): read as wi-one") == 1
    rc, out, err = _run(capsys, root, "adr", "show", "wi-first")
    assert rc == 0 and out.startswith("wi-one [WorkItem]: decided by 1 ADR(s)") and "is an alias of 'wi-one'" in err
    rc, out, err = _run(capsys, root, "spec", "show", "spec-ex", "--section", "2")
    assert rc == 0 and "two" in out and "is an alias of 'spec-x'" in err
    rc, _, err = _run(capsys, root, "item", "show", "wi-nobody")
    assert rc == 1 and "wi-nobody: no such node" in err
