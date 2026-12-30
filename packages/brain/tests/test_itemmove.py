"""wi-brain-item-move: brain item move takes work nodes from one store of the registry to another project's, their
ids and keys kept. An edge whose source moves goes with it, an edge from a node that stays is left and names the other
store's node, a generated edge is left to brain sync. A plan first, everything refused before anything is written, a
cut run resumed. Run with the real research_graph engine, nothing faked."""

from __future__ import annotations

import json

import pytest
from research_graph.cli import main as research_graph

from brain import cli, graph, itemmove

HOME_NODES = ("- {id: wi-stay, type: WorkItem, status: todo, title: Stays}\n"
              "- {id: wi-shared, type: WorkItem, status: todo, title: Shared one, props: {module: M1}}\n"
              "- {id: sp-a, type: Spec, status: active, title: A spec}\n")
OWN_NODE = ("- {id: wi-own, type: WorkItem, status: done, title: Own one,\n"
            "   props: {pr: 'lab #1', module: M1}}\n")
OWN_EDGES = ("# 2026-01-02: wi-own (brain item add)\n"
             "- {from: wi-own, to: sp-a, type: specified_by}\n"
             "- {from: wi-own, to: wi-shared, type: depends_on}\n")
HOME_EDGES = ("# Work edges.\n"
              "\n"
              "# 2026-01-03: wi-stay (brain item link)\n"
              "- {from: wi-stay, to: wi-own, type: depends_on}\n"
              "\n"
              "# 2026-01-04: wi-shared (brain item add)\n"
              "- {from: wi-shared, to: sp-a, type: specified_by}\n"
              "- {from: wi-l, to: wi-shared, type: depends_on}\n")
LAB_NODES = "- {id: wi-l, type: WorkItem, status: todo, title: Lab one}\n"


def _store(tmp_path, name: str, nodes: str, edges: str = ""):
    root = tmp_path / name
    store = root / "notes" / "graph"
    assert research_graph(["--store", str(store), "--repo-root", str(root), "init", "--owner", "Ada"]) == 0
    (store / "nodes" / "work.yaml").write_text(nodes, encoding="utf-8")
    (store / "edges" / "work.yaml").write_text(edges, encoding="utf-8")
    return store


@pytest.fixture
def two(tmp_path, monkeypatch):
    """home (a node in its own file, one in the shared file, edges of each kind) and lab, one registry."""
    home = _store(tmp_path, "home", HOME_NODES, HOME_EDGES)
    (home / "nodes" / "wi-own.yaml").write_text(OWN_NODE, encoding="utf-8")
    (home / "edges" / "wi-own.yaml").write_text(OWN_EDGES, encoding="utf-8")
    lab = _store(tmp_path, "lab", LAB_NODES)
    reg = tmp_path / "brain" / "projects.yaml"
    reg.parent.mkdir()
    reg.write_text(f"home:\n  root: {home.parents[1].as_posix()}\nlab:\n  root: {lab.parents[1].as_posix()}\n",
                   encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    return home, lab


def _snapshot(*stores):
    return {f.as_posix(): f.read_bytes() for s in stores for f in sorted(s.rglob("*.yaml"))}


def _edges(store):
    return [(e["from"], e["to"], e["type"]) for f in sorted((store / "edges").glob("*.yaml"))
            for e in graph.load_yaml_list(f)]


def test_the_plan_writes_nothing_and_says_what_would_move(two, capsys):
    home, lab = two
    before = _snapshot(home, lab)
    assert cli.main(["--project", "home", "item", "move", "wi-own", "wi-shared", "--to", "lab"]) == 0
    out = capsys.readouterr().out
    assert "move: 2 node(s) from home:notes/graph to lab:notes/graph (plan: nothing written; --write moves them)" in out
    assert "edges: 4 go with them, 3 link the two stores from then on" in out
    assert _snapshot(home, lab) == before


def test_a_move_keeps_ids_keys_and_own_files_and_routes_each_edge(two, capsys):
    home, lab = two
    assert cli.main(["--project", "home", "item", "move", "wi-own", "wi-shared", "--to", "lab", "--write",
                     "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["nodes"] == ["wi-own", "wi-shared"] and doc["write"] is True
    assert doc["removed"] == ["home:notes/graph/nodes/wi-own.yaml", "home:notes/graph/edges/wi-own.yaml"]
    # the node of its own file: the files themselves, text kept
    assert (lab / "nodes" / "wi-own.yaml").read_text(encoding="utf-8") == OWN_NODE
    assert (lab / "edges" / "wi-own.yaml").read_text(encoding="utf-8") == OWN_EDGES
    assert not (home / "nodes" / "wi-own.yaml").exists() and not (home / "edges" / "wi-own.yaml").exists()
    # the node of the shared file: its block, in the other store's shared file
    assert (lab / "nodes" / "work.yaml").read_text(encoding="utf-8") == LAB_NODES + HOME_NODES.splitlines(True)[1]
    assert set(graph.node_index(home)) >= {"wi-stay", "sp-a"} and "wi-shared" not in graph.node_index(home)
    assert graph.node_index(lab)["wi-shared"][1]["props"] == {"module": "M1"}
    # an edge from a node that stays is left, its dated note too; a note left with no edge goes
    assert (home / "edges" / "work.yaml").read_text(encoding="utf-8") == (
        "# Work edges.\n\n# 2026-01-03: wi-stay (brain item link)\n- {from: wi-stay, to: wi-own, type: depends_on}\n")
    # an edge whose source moves, and one from another store's node to a moved node, go with it
    assert _edges(lab) == [("wi-own", "sp-a", "specified_by"), ("wi-own", "wi-shared", "depends_on"),
                           ("wi-shared", "sp-a", "specified_by"), ("wi-l", "wi-shared", "depends_on")]
    assert "moved from home:notes/graph (brain item move)" in (lab / "edges" / "work.yaml").read_text(encoding="utf-8")
    capsys.readouterr()
    assert cli.main(["check", "--all"]) == 0
    assert "cross-store edges: 3 (an edge's end held by another store of the registry)" in capsys.readouterr().out


def test_prop_selects_the_work_items_of_every_status(two, capsys):
    home, lab = two
    assert cli.main(["--project", "home", "item", "move", "--prop", "module=M1", "--to", "lab", "--json"]) == 0
    assert sorted(json.loads(capsys.readouterr().out)["nodes"]) == ["wi-own", "wi-shared"]   # a done one included
    assert cli.main(["--project", "home", "item", "move", "--prop", "module=M9", "--to", "lab"]) == 2
    assert "no node named" in capsys.readouterr().err


@pytest.mark.parametrize("change, ids, said", [
    (None, ["wi-ghost"], "wi-ghost: unknown node of home:notes/graph"),
    (("lab", "nodes/work.yaml", LAB_NODES + "- {id: wi-own, type: WorkItem, status: todo, title: Another}\n"),
     ["wi-own"], "lab:notes/graph holds another node of that id"),
    (("lab", "nodes/work.yaml", "- {id: wi-l, type: WorkItem, status: todo, title: Lab one, "
                                "props: {aliases: [wi_own]}}\n"),
     ["wi-own"], "wi-l of lab:notes/graph answers to this name already"),
    (("home", "nodes/_generated_x.yaml", "- {id: wi-gen, type: WorkItem, status: todo, title: Generated}\n"),
     ["wi-gen"], "wi-gen: a generated node"),
    (("lab", "edges/work.yaml", "- {from: wi-l, to: wi-shared, type: part_of}\n"),
     ["wi-shared"], "wi-l -> wi-shared: lab:notes/graph holds another edge of that pair"),
])
def test_a_refusal_writes_nothing(two, capsys, change, ids, said):
    home, lab = two
    if change:
        name, rel, text = change
        ({"home": home, "lab": lab}[name] / rel).write_text(text, encoding="utf-8")
    before = _snapshot(home, lab)
    assert cli.main(["--project", "home", "item", "move", *ids, "wi-shared", "--to", "lab", "--write"]) == 1
    assert said in capsys.readouterr().err
    assert _snapshot(home, lab) == before


def test_a_type_a_status_or_an_edge_the_other_schema_lacks_is_refused(two, capsys):
    home, lab = two
    schema = graph.load_schema(lab)
    for key, drop, ids, said in (("node_types", "Spec", ["sp-a"], "Spec is not a node type of lab:notes/graph"),
                                 ("edge_types", "specified_by", ["wi-shared"], "specified_by: not an edge type of")):
        cut = dict(schema, **{key: [v for v in schema[key] if v != drop]})
        (lab / "schema.yaml").write_text(json.dumps(cut), encoding="utf-8")
        before = _snapshot(home, lab)
        assert cli.main(["--project", "home", "item", "move", *ids, "--to", "lab", "--write"]) == 1
        assert said in capsys.readouterr().err
        assert _snapshot(home, lab) == before


def test_the_destination_is_a_registered_project_with_a_store_of_its_own(two, capsys):
    home, _ = two
    for to, said in (("nowhere", "nowhere: not a project of the registry"),
                     ("home", "home: the nodes are in that store already")):
        assert cli.main(["--project", "home", "item", "move", "wi-own", "--to", to]) == 1
        assert said in capsys.readouterr().err


def test_a_run_cut_between_the_two_stores_is_resumed(two, capsys):
    home, lab = two
    plan = itemmove.plan(None, home, lab, ["wi-own", "wi-shared"])
    for f in plan.order:   # cut after the other store's files: the nodes are in both
        if f.is_relative_to(lab):
            f.write_text(plan.writes[f][0], encoding="utf-8")
    assert cli.main(["check", "--all"]) == 1   # an id in two stores is refused
    capsys.readouterr()
    assert cli.main(["--project", "home", "item", "move", "wi-own", "wi-shared", "--to", "lab", "--write",
                     "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["resumed"] == ["wi-own", "wi-shared"] and doc["edges_resumed"] == 4
    assert "wi-own" not in graph.node_index(home) and "wi-shared" not in graph.node_index(home)
    assert _edges(lab).count(("wi-shared", "sp-a", "specified_by")) == 1
    assert cli.main(["check", "--all"]) == 0


def test_a_generated_edge_is_counted_and_left_to_sync(two, capsys):
    home, lab = two
    (home / "edges" / "_generated_x.yaml").write_text("- {from: wi-stay, to: wi-shared, type: depends_on}\n",
                                                      encoding="utf-8")
    assert cli.main(["--project", "home", "item", "move", "wi-shared", "--to", "lab", "--write"]) == 0
    assert "1 generated one(s) left to brain sync" in capsys.readouterr().out
    assert (home / "edges" / "_generated_x.yaml").exists()


def test_an_alias_names_its_node_and_a_node_given_twice_moves_once(two, capsys):
    home, lab = two
    assert cli.main(["--project", "home", "item", "alias", "add", "wi-shared", "wi-old-name"]) == 0
    capsys.readouterr()
    assert cli.main(["--project", "home", "item", "move", "wi-old-name", "wi-shared", "--to", "lab", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["nodes"] == ["wi-shared"]
