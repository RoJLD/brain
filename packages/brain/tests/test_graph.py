import ast
import time
from pathlib import Path

import pytest
import yaml

from brain import features, graph, ideas, lessons, milestones, premises, techgraph, waveimport
from brain.commands import adr


def _nodes(store):
    return {n["id"]: n for n in yaml.safe_load((store / "nodes" / "work.yaml").read_text(encoding="utf-8"))}


def test_render_round_trips_awkward_strings():
    node = {"id": "wi-x", "type": "WorkItem", "status": "todo",
            "title": 'Quotes "x", colons: y, #hash, été, [brackets] {braces}',
            "props": {"priority": "P0", "theme": "3.1", "yes": "no", "date": "2026-10-31", "n": "12",
                      "long": "word " * 40}}
    assert yaml.safe_load(graph.render_node(node)) == [node]
    assert yaml.safe_load(graph.render_edge({"from": "a", "to": "b", "type": "depends_on"})) == \
        [{"from": "a", "to": "b", "type": "depends_on"}]


def test_add_appends_node_and_edges(store):
    before = (store / "nodes" / "work.yaml").read_text(encoding="utf-8")
    graph.add_item(store, "wi-three", "Third: new", props={"priority": "P1"}, spec="spec-x", after=["wi-one"],
                   milestone="ms-x", adr="adr-2026-10-30-x", today="2026-10-31")
    after = (store / "nodes" / "work.yaml").read_text(encoding="utf-8")
    assert after.startswith(before)  # nothing above moved
    assert _nodes(store)["wi-three"] == {"id": "wi-three", "type": "WorkItem", "status": "todo",
                                         "title": "Third: new", "props": {"priority": "P1"}}
    edges = yaml.safe_load((store / "edges" / "work.yaml").read_text(encoding="utf-8"))
    assert edges[-4:] == [{"from": "wi-three", "to": "spec-x", "type": "specified_by"},
                          {"from": "wi-three", "to": "wi-one", "type": "depends_on"},
                          {"from": "wi-three", "to": "ms-x", "type": "part_of"},
                          {"from": "wi-three", "to": "adr-2026-10-30-x", "type": "decided_by"}]
    assert "# 2026-10-31: wi-three (brain item add)" in (store / "edges" / "work.yaml").read_text(encoding="utf-8")


def test_add_refuses_duplicates_unknown_targets_and_bad_status(store):
    with pytest.raises(graph.GraphError, match="already exists"):
        graph.add_item(store, "wi-one", "x")
    with pytest.raises(graph.GraphError, match="unknown node"):
        graph.add_item(store, "wi-new", "x", after=["wi-nope"])
    with pytest.raises(graph.GraphError, match="not allowed"):
        graph.add_item(store, "wi-new", "x", status="reached")


def test_set_and_close_change_only_the_target(store):
    text = (store / "nodes" / "work.yaml").read_text(encoding="utf-8")
    graph.set_item(store, "wi-one", ["status=doing", "priority=P1", "props.owner=ada", "idea="])
    nodes = _nodes(store)
    assert nodes["wi-one"]["status"] == "doing"
    assert nodes["wi-one"]["props"] == {"priority": "P1", "theme": "3.1", "owner": "ada"}
    new = (store / "nodes" / "work.yaml").read_text(encoding="utf-8")
    assert new.split("- {id: wi-one")[0] == text.split("- {id: wi-one")[0]
    assert new.split("- {id: wi-two")[1] == text.split("- {id: wi-two")[1]
    graph.close_item(store, "wi-two", "engine #13", "records and capture", today="2026-10-31")
    assert _nodes(store)["wi-two"] == {"id": "wi-two", "type": "WorkItem", "status": "done", "title": "Second",
                                       "props": {"pr": "engine #13", "done": "2026-10-31 records and capture"}}
    with pytest.raises(graph.GraphError, match="not allowed"):
        graph.set_item(store, "wi-two", ["status=reached"])
    with pytest.raises(graph.GraphError, match="unknown node"):
        graph.set_item(store, "wi-nope", ["status=done"])


def test_link_appends_one_edge_per_pair(store):
    graph.link(store, "wi-two", "depends_on", "wi-one", today="2026-10-31")
    edges = yaml.safe_load((store / "edges" / "work.yaml").read_text(encoding="utf-8"))
    assert edges[-1] == {"from": "wi-two", "to": "wi-one", "type": "depends_on"}
    with pytest.raises(graph.GraphError, match="already linked"):
        graph.link(store, "wi-two", "part_of", "wi-one")
    with pytest.raises(graph.GraphError, match="not an edge type"):
        graph.link(store, "wi-one", "blocks", "wi-two")


# --- the research_graph engine: in this process, else python -m research_graph in another Python ---

def test_engine_runs_in_process(store, monkeypatch, capsys):
    pytest.importorskip("research_graph")
    monkeypatch.delenv("BRAIN_GRAPH_PYTHON", raising=False)
    monkeypatch.setattr(graph.subprocess, "run", lambda *a, **k: pytest.fail("no subprocess when installed"))
    root = store.parents[1]
    (root / "notes" / "decisions.md").write_text("# Decisions\n\n## 2026-10-30 — X\n\nContext: c.\n", encoding="utf-8")
    (root / "docs").mkdir()
    (root / "docs" / "x.md").write_text("# X\n", encoding="utf-8")
    assert graph.research_graph(root, store, "kanban", "--write") == 0
    assert (root / "notes" / "kanban_graph.md").read_text(encoding="utf-8").startswith("<!-- GENERATED by")
    assert graph.research_graph(root, store, "check") == 0
    assert "graph-check OK" in capsys.readouterr().out
    data = graph.research_graph_json(root, store, "items")
    assert [r["id"] for r in data] == ["wi-two", "wi-one"]


def test_engine_failure_is_an_exit_code(store, monkeypatch, capsys):
    class Crash:
        @staticmethod
        def main(argv):
            raise RuntimeError("boom")

    class Usage:
        @staticmethod
        def main(argv):
            raise SystemExit(2)

    root = store.parents[1]
    monkeypatch.setattr(graph, "engine", lambda: Crash)
    assert graph.research_graph(root, store, "check") == 1
    assert "RuntimeError: boom" in capsys.readouterr().err
    assert graph.research_graph_json(root, store, "pending") is None
    assert "failed" in capsys.readouterr().err
    monkeypatch.setattr(graph, "engine", lambda: Usage)
    assert graph.research_graph(root, store, "nope") == 2


def test_engine_runs_in_the_named_python(store, monkeypatch, capsys):
    calls = []

    class Done:
        returncode, stdout, stderr = 0, '{"open_questions": []}', ""

    def run(cmd, **kw):
        calls.append((cmd, kw.get("cwd")))
        return Done

    root = store.parents[1]
    monkeypatch.setenv("BRAIN_GRAPH_PYTHON", "py-with-the-engine")
    assert graph.engine() is None  # an explicit interpreter wins over the installed package
    monkeypatch.setattr(graph.subprocess, "run", run)
    assert graph.research_graph(root, store, "check") == 0
    assert graph.research_graph_json(root, store, "pending") == {"open_questions": []}
    assert [c[0][:3] for c in calls] == [["py-with-the-engine", "-m", "research_graph"]] * 2
    assert calls[1][0][-2:] == ["pending", "--json"] and calls[0][1] == root
    assert "brain update" not in capsys.readouterr().err  # named on purpose: no hint


def test_engine_missing_runs_this_python_once_hinted(store, monkeypatch, capsys):
    """No other copy of the engine is looked for (the legacy package of a registered project is gone): the package
    missing, this Python runs ``-m research_graph`` and the hint names brain update, once."""
    import sys
    calls = []

    class Done:
        returncode, stdout, stderr = 0, "", ""

    monkeypatch.delenv("BRAIN_GRAPH_PYTHON", raising=False)
    monkeypatch.setattr(graph, "engine", lambda: None)
    monkeypatch.setattr(graph, "_hinted", False)
    monkeypatch.setattr(graph.subprocess, "run", lambda cmd, **kw: calls.append(cmd) or Done)
    root = store.parents[1]
    graph.research_graph(root, store, "check")
    graph.research_graph(root, store, "check")
    assert [c[:3] for c in calls] == [[sys.executable, "-m", "research_graph"]] * 2
    assert capsys.readouterr().err.count("brain update (or install.ps1 -Apply) installs it") == 1
    assert not hasattr(graph, "LEGACY") and not hasattr(graph, "graph_python")


def test_adr_ids_match_the_engine(tmp_path):
    """brain writes ADR ids before sync generates them (brain adr new, decision ack): the same slugs and repeats."""
    sync = pytest.importorskip("research_graph.sync")
    import networkx as nx
    from brain import notes

    text = ("# Decisions\n\n## 2026-10-01 — Store format: YAML flow nodes\n\n## 2026-10-02 — Accents é & (x)\n\n"
            "## 2026-10-02 — Accents é & (x)\n\n## 2026-10-03: REVERSAL: Store format: YAML flow nodes\n\n"
            "## 2026-10-04 —\n\n## 2026-10-05 — " + "A very long title " * 6 + "\n")
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "decisions.md").write_text(text, encoding="utf-8")
    seen, ours = [], []
    for day, title in notes.headings(text):
        ours.append(notes.adr_id(day, title, seen))
        seen.append((day, title))
    theirs = yaml.safe_load(sync.render_stubs(sync.decision_stubs(nx.DiGraph(), tmp_path)))
    assert ours == [n["id"] for n in theirs]


def test_unlink_removes_a_curated_edge_and_its_note(store):
    edges = store / "edges" / "work.yaml"
    graph.link(store, "wi-two", "depends_on", "wi-one", today="2026-11-02")
    assert "# 2026-11-02: wi-two (brain item link)" in edges.read_text(encoding="utf-8")
    edge, f = graph.unlink(store, "wi-two", "wi-one")
    assert edge == {"from": "wi-two", "to": "wi-one", "type": "depends_on"} and f == edges
    text = edges.read_text(encoding="utf-8")
    assert "wi-two" not in text and "wi-one, to: spec-x" in text  # the other edge stays
    with pytest.raises(graph.GraphError):
        graph.unlink(store, "wi-two", "wi-one")


# --- the writers' one door ---

def _all_writers_store(tmp_path):
    """A store whose schema holds every type an edge writer of the engine writes."""
    from importlib import resources

    from research_graph.cli import main as rg_main
    s = tmp_path / "lab" / "notes" / "graph"
    (s / "nodes").mkdir(parents=True)
    (s / "edges").mkdir()
    default = resources.files("brain").joinpath("templates/schemas/default.yaml").read_text(encoding="utf-8")
    (s / "schema.yaml").write_text(default.replace("{owner_line}", "").replace(
        "node_types: [", "node_types: [Feature, CodeRef, Repo, ").replace(
        "edge_types: [", "edge_types: [delivers, implemented_by, tested_by, documented_in, ").replace(
        "statuses: [", 'statuses: [have, partial, planned, "no", '), encoding="utf-8")
    (s / "edges.yaml").write_text("", encoding="utf-8")
    (s / "nodes" / "work.yaml").write_text(
        "- {id: ms-a, type: Milestone, status: pending, title: A}\n"
        "- {id: wi-one, type: WorkItem, status: todo, title: One, props: {wave: 0.9.0}}\n"
        "- {id: wi-two, type: WorkItem, status: todo, title: Two}\n", encoding="utf-8")
    (s / "edges" / "work.yaml").write_text("# Work edges\n", encoding="utf-8")
    assert rg_main(["--store", str(s), "layers", "add", "tech", "--write"]) == 0
    assert rg_main(["--store", str(s), "layers", "add", "ideas", "--write"]) == 0
    graph.add_item(s, "idea-lab-old", "Old", node_type="Idea", status="open", props={"idea": "a cup", "by": "Ada"})
    graph.link(s, "wi-two", "depends_on", "idea-lab-old")
    (s.parent / "decisions.md").write_text("# Decisions\n", encoding="utf-8")
    lessons.add(s, "les-lab-old", "Cups left on the kettle", trigger="tea", anti_pattern="a cup fell", check="`ls`",
                propose=False)
    features.add(s, "feat-lab-old", "Old", "tools", "lab")
    techgraph.add(s, "tech-yaml", "YAML", ring="adopt", kind="format")
    return s


WRITERS = {   # module: the calls of it that append an edge, each to nodes no other call links
    "graph": [lambda s: graph.link(s, "wi-one", "depends_on", "wi-two"),
              lambda s: graph.add_item(s, "wi-new", "New", after=["wi-one"])],
    "lessons": [lambda s: lessons.add(s, "les-lab-new", "Dogs bark at night", trigger="night", anti_pattern="woken",
                                      check="`date`", frm=["wi-one"], propose=False),
                lambda s: lessons.seen(s, "les-lab-old", frm=["wi-one"], propose=False)],
    "milestones": [lambda s: milestones.apply(s, overrides={"wi-two": "ms-a"}, write=True)],
    "premises": [lambda s: premises.add(s, "wi-one", "rests_on", "wi-two", {"kind": "item", "holds": "it is open"})],
    "techgraph": [lambda s: techgraph.add(s, "tech-db", "A database", ring="assess", kind="library",
                                          depends_on=["tech-yaml"]),
                  lambda s: techgraph.limit(s, "lab", "tech-yaml", "It stays fast", metric="ms", threshold="250",
                                            measured_by="ledger:walk_ms")],
    "ideas": [lambda s: ideas.promote(None, s, "idea-lab-old", to="wi-one")],
    "features": [lambda s: features.link(s, "feat-lab-old", items=["wi-one"])],
    "waveimport": [lambda s: waveimport.do_import(s, write=True)],
    "commands/adr": [lambda s: adr._append(s, [{"from": "wi-one", "to": "wi-two", "type": "decided_by"}],
                                           graph.WORK_EDGES, "a note", {}, time.monotonic())],
}


def _calls_append_edges(path):
    return any(isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", "")) == "append_edges"
               for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))))


def test_every_edge_writer_is_refused_by_the_shared_door(tmp_path, monkeypatch):
    """An invariant enforced in one path and not in its sibling (lesson les-brain-invariant-one-path): when
    graph.check_edges refuses, so does each writer, with nothing written; a module that starts to append edges joins
    WRITERS, or this test fails."""
    src = Path(graph.__file__).parent
    assert {f.relative_to(src).with_suffix("").as_posix() for f in src.rglob("*.py") if _calls_append_edges(f)} == \
        set(WRITERS)
    s = _all_writers_store(tmp_path)

    def files():
        return {f.relative_to(s).as_posix(): f.read_bytes() for f in s.rglob("*") if f.is_file()}

    def refuse(*args, **kw):
        raise graph.GraphError("the door refuses")
    before = files()
    for name, calls in WRITERS.items():
        for i, call in enumerate(calls):
            with monkeypatch.context() as m:
                m.setattr(graph, "check_edges", refuse)
                with pytest.raises(Exception, match="the door refuses"):
                    call(s)
            assert files() == before, f"{name}, call {i}: refused, yet it wrote"
    for calls in WRITERS.values():   # the door open, each call writes: the refusals above are the door's
        for call in calls:
            was = files()
            call(s)
            assert files() != was


@pytest.mark.parametrize("written", ['"code:demo:src/a.py"', "'code:demo:src/a.py'"])
def test_a_node_whose_id_is_quoted_is_edited_as_any_other(store, written):
    schema = store / "schema.yaml"
    schema.write_text(schema.read_text(encoding="utf-8").replace("node_types: [", "node_types: [CodeRef, ", 1),
                      encoding="utf-8")
    f = store / "nodes" / "code.yaml"
    f.write_text(f"- {{id: {written}, type: CodeRef, status: active, title: A}}\n"
                 '- {id: "code:demo:src/b.py", type: CodeRef, status: active, title: B}\n', encoding="utf-8")
    graph.set_item(store, "code:demo:src/a.py", ["title=Moved"])
    assert [n["title"] for n in graph.load_yaml_list(f)] == ["Moved", "B"]
