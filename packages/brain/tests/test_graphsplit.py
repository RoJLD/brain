"""The file-per-item store (wi-brain-graph-file-per-item, docs/formats.md « A node's own files »): brain graph split
moves the work nodes and their edges to their own files, the writers route to them once a type has its own files, and
every reader sees the same graph."""

import json

import pytest
import yaml
from brain import cli, graph, graphsplit, stateio

from research_graph.loader import ValidationError, load_store


def _graph(store):
    g = load_store(store)
    return ({n: {k: v for k, v in d.items()} for n, d in g.nodes(data=True)},
            sorted((s, t, d["type"]) for s, t, d in g.edges(data=True)))


def _text(f):
    return f.read_text(encoding="utf-8")


@pytest.fixture
def busy(store):
    """The work store with more edges: two writers' dated notes, a hand-written edge, a note over an edge that moves
    and one that stays (its source a generated node), and a dated comment over the node file's items."""
    graph.add_item(store, "wi-three", "Third", after=["wi-one"], milestone="ms-x", today="2026-11-01")
    graph.link(store, "wi-two", "depends_on", "wi-one", today="2026-11-02")
    (store / "edges" / "work.yaml").write_text(_text(store / "edges" / "work.yaml")
                                              + "\n# by hand\n- {from: ms-x, to: spec-x, type: specified_by}\n"
                                              + "\n# 2026-11-03: mixed\n- {from: wi-two, to: spec-x, type: about}\n"
                                              + "- {from: adr-2026-10-30-x, to: wi-one, type: about}\n",
                                              encoding="utf-8")
    nodes = store / "nodes" / "work.yaml"
    nodes.write_text(_text(nodes).replace("# --- items ---", "# 2026-10-29: the first items\n# --- items ---"),
                     encoding="utf-8")
    return store


def test_split_moves_each_work_node_and_its_edges_and_the_graph_is_the_same(busy):
    before = _graph(busy)
    p = graphsplit.plan(busy)
    assert p.nodes == 5 and p.edges == 6 and not p.kept
    assert not (busy / "nodes" / "wi-one.yaml").exists()   # a plan writes nothing
    graphsplit.write(p)
    assert _graph(busy) == before
    assert _text(busy / "nodes" / "wi-one.yaml") == ("- {id: wi-one, type: WorkItem, status: todo,\n"
                                                     "   title: \"First: with a colon, and a comma\",\n"
                                                     "   props: {priority: P0, theme: \"3.1\", idea: \"Ada, 2026-10-30\"}}\n")
    assert yaml.safe_load(_text(busy / "nodes" / "work.yaml")) is None   # only the comments are left
    assert "# 2026-10-29: the first items\n# --- items ---" in _text(busy / "nodes" / "work.yaml")   # kept
    assert _text(busy / "edges" / "wi-three.yaml") == ("# 2026-11-01: wi-three (brain item add)\n"
                                                       "- {from: wi-three, to: wi-one, type: depends_on}\n"
                                                       "- {from: wi-three, to: ms-x, type: part_of}\n")
    assert _text(busy / "edges" / "wi-one.yaml") == "- {from: wi-one, to: spec-x, type: specified_by}\n"
    assert _text(busy / "edges" / "work.yaml") == ("# Work edges\n\n# by hand\n\n# 2026-11-03: mixed\n"
                                                   "- {from: adr-2026-10-30-x, to: wi-one, type: about}\n")
    # the notes left with no edge went; one over an edge that stays stays, and goes with the one that moved
    assert _text(busy / "edges" / "wi-two.yaml") == ("# 2026-11-02: wi-two (brain item link)\n"
                                                     "- {from: wi-two, to: wi-one, type: depends_on}\n\n"
                                                     "# 2026-11-03: mixed\n- {from: wi-two, to: spec-x, type: about}\n")
    assert _text(busy / "nodes" / "_generated_decisions.yaml").startswith("- {id: adr-2026-10-30-x")   # untouched
    assert graphsplit.plan(busy).writes == {}   # a second run has nothing to do


def test_after_the_split_the_writers_route_to_the_own_files(busy):
    graphsplit.write(graphsplit.plan(busy))
    work = _text(busy / "nodes" / "work.yaml"), _text(busy / "edges" / "work.yaml")
    graph.add_item(busy, "wi-four", "Fourth", after=["wi-one"], today="2026-12-08")
    assert yaml.safe_load(_text(busy / "nodes" / "wi-four.yaml")) == [
        {"id": "wi-four", "type": "WorkItem", "status": "todo", "title": "Fourth"}]
    assert _text(busy / "edges" / "wi-four.yaml") == ("# 2026-12-08: wi-four (brain item add)\n"
                                                      "- {from: wi-four, to: wi-one, type: depends_on}\n")
    graph.set_item(busy, "wi-four", ["status=doing"])
    graph.link(busy, "wi-four", "part_of", "ms-x", today="2026-12-08")
    graph.link(busy, "wi-four", "specified_by", "spec-x", today="2026-12-09")
    assert yaml.safe_load(_text(busy / "edges" / "wi-four.yaml"))[-2:] == [
        {"from": "wi-four", "to": "ms-x", "type": "part_of"}, {"from": "wi-four", "to": "spec-x", "type": "specified_by"}]
    graph.unlink(busy, "wi-four", "ms-x")
    assert graph.node_index(busy)["wi-four"][1]["status"] == "doing"
    assert (_text(busy / "nodes" / "work.yaml"), _text(busy / "edges" / "work.yaml")) == work   # no shared write
    load_store(busy)


def test_before_the_split_and_for_other_files_the_writers_keep_the_shared_files(store):
    graph.add_item(store, "wi-four", "Fourth", after=["wi-one"])
    assert not (store / "nodes" / "wi-four.yaml").exists() and "wi-four" in _text(store / "nodes" / "work.yaml")
    graphsplit.write(graphsplit.plan(store))
    graph.add_item(store, "wi-five", "Fifth", file="nodes/other.yaml", edges_file="edges/other.yaml",
                   after=["wi-one"])   # a file given: kept
    assert "wi-five" in _text(store / "nodes" / "other.yaml") and "wi-five" in _text(store / "edges" / "other.yaml")
    graph.add_item(store, "ADR-like", "an ADR in the work file", node_type="ADR", status="active")
    assert "ADR-like" in _text(store / "nodes" / "work.yaml")   # not a work type: shared


def test_a_work_type_the_split_found_none_of_goes_to_its_own_files_too(store):
    """A store split with WorkItems alone: its first Milestone after the split goes to its own file as well."""
    text = _text(store / "nodes" / "work.yaml")
    (store / "nodes" / "work.yaml").write_text(text.replace("- {id: ms-x, type: Milestone, status: pending, title: "
                                                            "\"Milestone X\",\n   props: {trigger: \"x: y, z\"}}\n",
                                                            ""), encoding="utf-8")
    assert not any(n["type"] == "Milestone" for _, n in graph.node_index(store).values())
    graphsplit.write(graphsplit.plan(store))
    graph.add_item(store, "ms-y", "Y", node_type="Milestone", status="pending")
    assert (store / "nodes" / "ms-y.yaml").is_file()


def test_alike_notes_of_two_groups_stay_two(store):
    edges = store / "edges" / "work.yaml"
    edges.write_text(_text(edges) + "\n# 2026-11-02: wi-two (brain item link)\n- {from: wi-two, to: wi-one, "
                     "type: depends_on}\n- {from: adr-2026-10-30-x, to: wi-one, type: about}\n"
                     "\n# 2026-11-02: wi-two (brain item link)\n- {from: wi-two, to: spec-x, type: specified_by}\n",
                     encoding="utf-8")
    graphsplit.write(graphsplit.plan(store))
    assert _text(store / "edges" / "wi-two.yaml").count("# 2026-11-02: wi-two (brain item link)") == 2


def test_an_id_that_cannot_name_a_file_stays_shared(store, tmp_path):
    graphsplit.write(graphsplit.plan(store))
    (store / "nodes" / "rules.yaml").write_text("- {id: rule-a, type: Spec, status: active, title: A}\n"
                                                "- {id: rule-b, type: Spec, status: active, title: B}\n",
                                                encoding="utf-8")
    for nid in ("rules", "wi.odd.", "con", "x" * 121, "_hidden"):
        assert graph.own_name_problem(store, nid), nid
    assert graph.own_name_problem(store, "wi-fine") == ""
    graph.add_item(store, "rules", "named like a layer file")
    assert "id: rules," in _text(store / "nodes" / "work.yaml")
    assert yaml.safe_load(_text(store / "nodes" / "rules.yaml"))[0]["id"] == "rule-a"   # never written into
    p = graphsplit.plan(store)
    assert ("rules", "nodes/rules.yaml is another file (a layer's)") in p.kept
    assert sorted(p.moved["nodes/rules.yaml"]) == ["rule-a", "rule-b"]


def test_a_cut_run_is_refused_by_the_loader_and_resumed_by_running_again(busy):
    before = _graph(busy)
    p = graphsplit.plan(busy)
    for f in p.own:   # the own files written, then the run stops before the shared ones
        stateio.write_atomic(f, p.writes[f][0])
    with pytest.raises(ValidationError, match="duplicate node id"):
        load_store(busy)   # a half state no command trusts
    again = graphsplit.plan(busy)
    assert sorted(again.resumed) == sorted(i for ids in p.moved.values() for i in ids)
    assert again.edges_resumed == p.edges and again.edges == 0 and again.own == []
    graphsplit.write(again)
    assert _graph(busy) == before


def test_two_different_copies_are_refused_and_nothing_written(busy):
    (busy / "nodes" / "wi-two.yaml").write_text("- {id: wi-two, type: WorkItem, status: done, title: \"Second\"}\n",
                                               encoding="utf-8")
    work = _text(busy / "nodes" / "work.yaml")
    with pytest.raises(graphsplit.SplitError, match="two different copies"):
        graphsplit.plan(busy)
    assert _text(busy / "nodes" / "work.yaml") == work and not (busy / "nodes" / "wi-one.yaml").exists()


def test_a_crlf_store_keeps_its_line_endings(store):
    for f in (store / "nodes" / "work.yaml", store / "edges" / "work.yaml"):
        f.write_bytes(f.read_bytes().replace(b"\n", b"\r\n"))
    graphsplit.write(graphsplit.plan(store))
    assert (store / "nodes" / "wi-one.yaml").read_bytes().count(b"\r\n") == 3
    assert b"\n" not in (store / "nodes" / "wi-two.yaml").read_bytes().replace(b"\r\n", b"")
    graph.add_item(store, "wi-four", "Fourth")
    assert (store / "nodes" / "wi-four.yaml").read_bytes().endswith(b"\r\n")


def test_the_memo_holds_a_split_store():
    from research_graph import yamlio
    assert yamlio.MAX_ENTRIES >= 4096   # 1,246 node files of a real store thrashed 1,024


def test_the_command_plans_then_writes(busy, capsys):
    root = busy.parent.parent
    assert cli.main(["--root", str(root), "graph", "split", "--store", str(busy)]) == 0
    out = capsys.readouterr().out
    assert "5 node(s) to their own files" in out and "plan only" in out
    assert not (busy / "nodes" / "wi-one.yaml").exists()
    assert cli.main(["--root", str(root), "graph", "split", "--store", str(busy), "--write", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["nodes"] == 5 and data["edges"] == 6 and data["written"] is True
    assert data["shared"] == ["nodes/work.yaml", "edges/work.yaml"]
    assert (busy / "nodes" / "wi-one.yaml").exists()
    assert cli.main(["--root", str(root), "graph", "split", "--store", str(busy)]) == 0
    assert "0 node(s)" in capsys.readouterr().out
    (busy / "nodes" / "wi-x.yaml").write_text("- {id: wi-one, type: WorkItem, status: done, title: x}\n",
                                             encoding="utf-8")
    (busy / "nodes" / "work.yaml").write_text("- {id: wi-x, type: WorkItem, status: todo, title: x}\n",
                                             encoding="utf-8")
    assert cli.main(["--root", str(root), "graph", "split", "--store", str(busy), "--write"]) == 1
    assert "brain graph split:" in capsys.readouterr().err
