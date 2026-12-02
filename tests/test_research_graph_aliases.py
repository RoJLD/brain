"""Node aliases (research_graph.aliases, wi-brain-node-aliases): the fold, the check, the resolution, the loader's
hint and the node queries' notice."""

from __future__ import annotations

import textwrap

import pytest

from research_graph import aliases
from research_graph.cli import main
from research_graph.loader import ValidationError, load_store

SCHEMA = textwrap.dedent("""
    node_types: [WorkItem, Milestone]
    edge_types: [depends_on, part_of]
    statuses: [todo, done, pending]
    """)


def _store(tmp_path, nodes: str, edges: str = "[]"):
    store = tmp_path / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(textwrap.dedent(nodes), encoding="utf-8")
    (store / "edges.yaml").write_text(edges, encoding="utf-8")
    return store


NODES = """\
    - {id: wi-export-graph, type: WorkItem, status: todo, title: export, props: {aliases: [wi-graph-export, Exporter]}}
    - {id: wi-other, type: WorkItem, status: todo, title: other}
    - {id: wave-s5, type: Milestone, status: pending, title: Wave s5, props: {aliases: [wave-0.3.4]}}
    """


@pytest.mark.parametrize("a, b", [("Wave_0.3.4", "wave-0-3-4"), ("wi graph  export", "WI-GRAPH-EXPORT"),
                                  ("-x-", "x"), ("a__b..c", "a-b-c")])
def test_the_fold_makes_case_and_separators_one(a, b):
    assert aliases.fold(a) == aliases.fold(b)


def test_it_imports_with_the_standard_library_only():
    """brain.waves reads props.aliases where only the standard library and PyYAML are (installer/release_check.py):
    the module imports neither networkx nor research_graph.model, whose FOREIGN it mirrors."""
    import subprocess
    import sys
    from pathlib import Path

    from research_graph.model import FOREIGN
    assert aliases.FOREIGN == FOREIGN
    src = Path(aliases.__file__).parents[1]
    code = (f"import sys; sys.path.insert(0, {str(src)!r})\nfrom research_graph import aliases\n"
            "assert 'networkx' not in sys.modules and 'research_graph.model' not in sys.modules\n"
            "print(aliases.of({'aliases': ['a', 3]}))")
    r = subprocess.run([sys.executable, "-I", "-S", "-c", code], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and r.stdout.strip() == "['a']", r.stderr


def test_the_fold_keeps_colons_and_slashes():
    assert aliases.fold("doc:brain:a/b.md") == "doc:brain:a/b-md"
    assert aliases.fold("a:b") != aliases.fold("a-b")


def test_a_store_without_aliases_loads_and_checks_as_before(tmp_path):
    g = load_store(_store(tmp_path, "- {id: wi-a, type: WorkItem, status: todo, title: a}\n"))
    assert aliases.problems(g) == []
    assert aliases.resolve(g, "wi-a") == "wi-a"
    assert aliases.resolve(g, "wi-b") is None


def test_an_alias_resolves_to_its_node_case_and_separators_folded(tmp_path):
    g = load_store(_store(tmp_path, NODES))
    assert aliases.problems(g) == []
    assert aliases.resolve(g, "wi-export-graph") == "wi-export-graph"   # an id names itself
    assert aliases.resolve(g, "wi-graph-export") == "wi-export-graph"
    assert aliases.resolve(g, "EXPORTER") == "wi-export-graph"
    assert aliases.resolve(g, "wave_0.3.4") == "wave-s5"
    assert aliases.resolve(g, "WI_OTHER") == "wi-other"   # a folded id too
    assert aliases.resolve(g, "nothing") is None


@pytest.mark.parametrize("node, why", [
    ("{id: wi-b, type: WorkItem, status: todo, title: b, props: {aliases: [WI_B]}}", "is its own id"),
    ("{id: wi-b, type: WorkItem, status: todo, title: b, props: {aliases: [wi-a]}}", "is the id of wi-a"),
    ("{id: wi-b, type: WorkItem, status: todo, title: b, props: {aliases: [old-a]}}", "is an alias of wi-a already"),
    ("{id: wi-b, type: WorkItem, status: todo, title: b, props: {aliases: [x, X]}}", "listed twice"),
    ("{id: wi-b, type: WorkItem, status: todo, title: b, props: {aliases: old-b}}", "a list of names"),
    ("{id: wi-b, type: WorkItem, status: todo, title: b, props: {aliases: [3]}}", "a list of names"),
    ("{id: wi-b, type: WorkItem, status: todo, title: b, props: {aliases: [' x']}}", "no surrounding space"),
    ("{id: wi-b, type: WorkItem, status: todo, title: b, props: {aliases: ['--']}}", "a letter or a digit"),
    ("{id: wi-b, type: WorkItem, status: todo, title: b, props: {aliases: [" + "y" * 121 + "]}}", "at most 120"),
])
def test_the_check_refuses_a_colliding_or_malformed_alias(tmp_path, node, why):
    g = load_store(_store(tmp_path, f"- {{id: wi-a, type: WorkItem, status: todo, title: a, "
                                    f"props: {{aliases: [Old_A]}}}}\n- {node}\n"))
    found = aliases.problems(g)
    assert len(found) == 1 and found[0].startswith("node wi-b: ") and why in found[0], found


def test_two_nodes_answering_to_one_name_resolve_to_neither(tmp_path):
    g = load_store(_store(tmp_path, """\
        - {id: wi-a, type: WorkItem, status: todo, title: a, props: {aliases: [shared]}}
        - {id: wi-b, type: WorkItem, status: todo, title: b, props: {aliases: [Shared]}}
        """))
    assert aliases.resolve(g, "shared") is None
    assert aliases.problems(g) == ["node wi-b: alias 'Shared' is an alias of wi-a already (case and separators "
                                   "folded): an id or an alias names one node"]


def test_an_edge_naming_an_alias_is_refused_with_the_id_to_write(tmp_path):
    store = _store(tmp_path, NODES, "- {from: wi-other, to: wi-graph-export, type: depends_on}\n")
    with pytest.raises(ValidationError) as exc:
        load_store(store)
    assert exc.value.errors == ["edge wi-other->wi-graph-export: unknown target 'wi-graph-export' (an alias of "
                                "'wi-export-graph': an edge names the id)"]


def test_the_node_queries_read_an_alias_as_its_id_with_a_notice(tmp_path, capsys):
    store = _store(tmp_path, NODES, "- {from: wi-other, to: wi-export-graph, type: depends_on}\n")
    assert main(["--store", str(store), "item", "wi-graph-export", "--no-git"]) == 0
    out, err = capsys.readouterr()
    assert "wi-export-graph" in out
    assert "note: 'wi-graph-export' is an alias of 'wi-export-graph', the node's id (frozen): read as " \
           "wi-export-graph" in err
    assert main(["--store", str(store), "impact", "Exporter"]) == 0
    out, err = capsys.readouterr()
    assert "wi-other" in out and "is an alias of 'wi-export-graph'" in err
    assert main(["--store", str(store), "decisions", "nothing-here"]) == 1
    assert "unknown node: nothing-here" in capsys.readouterr().err


def test_check_fails_on_a_colliding_alias(tmp_path, capsys):
    store = _store(tmp_path, NODES.replace("[wave-0.3.4]", "[wi-other]"))
    assert main(["--store", str(store), "--repo-root", str(tmp_path), "--no-decisions", "check"]) == 1
    assert "node wave-s5: alias 'wi-other' is the id of wi-other" in capsys.readouterr().err
