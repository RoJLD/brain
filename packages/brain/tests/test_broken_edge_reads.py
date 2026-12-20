"""wi-brain-reads-skip-broken-edge: a read of a store (brain item show, brain items, brain adr show, brain serve and
the research_graph listings behind its queue) leaves out an edge whose end is in no store, counts it and says so on
stderr; brain check and a written graph still refuse the store, and any other fault still stops the read."""

import json

import pytest
from research_graph import loader
from research_graph.cli import main as research_graph

from brain import cli, graph, ipcauth, readapi, reads

SCHEMA = ("owner: Ada\nnode_types: [ADR, WorkItem]\nedge_types: [decided_by, depends_on]\n"
          "statuses: [active, todo, done]\n")
NODES = ("- {id: wi-a, type: WorkItem, status: todo, title: Alpha}\n"
         "- {id: wi-b, type: WorkItem, status: todo, title: Beta}\n")
SOUND = "- {from: wi-a, to: wi-b, type: depends_on}\n"
BROKEN = ("- {from: wi-a, to: adr-gone, type: decided_by}\n- {from: wi-b, to: adr-gone, type: decided_by}\n"
          "- {from: wi-lost, to: adr-gone, type: decided_by}\n")   # the last one: both its ends are gone
SAID = "3 edge(s) left out, an end is in no store"


@pytest.fixture
def lab(tmp_path, monkeypatch):
    """One registered project whose store has three edges to an ADR a merge lost."""
    store = tmp_path / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (store / "edges.yaml").write_text("[]\n", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(NODES, encoding="utf-8")
    (store / "edges" / "work.yaml").write_text(SOUND + BROKEN, encoding="utf-8")
    (tmp_path / "config.json").write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"}}), encoding="utf-8")
    (tmp_path / "projects.yaml").write_text("lab: {root: .}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(tmp_path / "config.json"))
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    monkeypatch.chdir(tmp_path)
    return store


def _run(capsys, *argv) -> tuple[int, str, str]:
    capsys.readouterr()
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def test_item_show_and_items_answer_without_the_broken_edges_and_say_how_many(lab, capsys):
    code, out, err = _run(capsys, "item", "show", "wi-a", "--json")
    assert code == 0 and [(e["edge"], e["id"]) for e in json.loads(out)["out"]] == [("depends_on", "wi-b")]
    assert SAID in err and "wi-a -decided_by-> adr-gone: unknown target 'adr-gone'" in err and "notes/graph" in err
    code, out, err = _run(capsys, "items", "--json")
    assert code == 0 and [r["id"] for r in json.loads(out)] == ["wi-a", "wi-b"] and SAID in err
    assert "adr-gone" not in out


def test_a_written_graph_is_still_refused(lab, capsys):
    """Its document has no key to say what is missing, and who reads it never sees stderr."""
    code, out, err = _run(capsys, "graph", "export", "--format", "lens")
    assert code == 1 and not out and "does not load" in err and "adr-gone" in err


def test_the_check_still_refuses_the_store(lab, capsys):
    root = lab.parents[1]
    assert research_graph(["--store", str(lab), "--repo-root", str(root), "--no-decisions", "check"]) == 1
    assert "unknown target 'adr-gone'" in capsys.readouterr().err
    with pytest.raises(loader.ValidationError) as exc:
        loader.load_store(lab)
    assert len(exc.value.errors) == 4   # both ends of the last one
    # no file is written from a store with edges missing, nor a priority proposed from its dependencies
    for argv in (["kanban", "--write"], ["roadmap", "--write"], ["priorities", "proposal"]):
        assert research_graph(["--store", str(lab), "--repo-root", str(root), *argv]) == 1, argv
    assert not list(root.rglob("*_graph.md"))
    assert research_graph(["--store", str(lab), "--repo-root", str(root), "roadmap"]) == 0   # printed, it reads on


def test_any_other_fault_still_stops_the_read(lab):
    (lab / "edges" / "more.yaml").write_text("- {from: wi-a, to: adr-gone, type: no_such_type}\n", encoding="utf-8")
    with pytest.raises(reads.ReadError, match="unknown type 'no_such_type'"):
        reads.load(lab.parents[1], lab)


def test_a_sound_store_says_nothing_and_loads_once(lab, capsys, monkeypatch):
    (lab / "edges" / "work.yaml").write_text(SOUND, encoding="utf-8")
    calls = []
    real = loader._load_store
    monkeypatch.setattr(loader, "_load_store", lambda *a, **k: calls.append(a) or real(*a, **k))
    g = reads.load(lab.parents[1], lab)
    assert len(calls) == 1 and loader.left_out(g) == [] and capsys.readouterr().err == ""


def test_a_mended_store_is_whole_again_at_the_next_command(lab, capsys):
    """A read without the edges leaves no snapshot the next one would take for the store."""
    assert SAID in _run(capsys, "item", "show", "wi-a", "--json")[2]
    (lab / "nodes" / "adr.yaml").write_text("- {id: adr-gone, type: ADR, status: active, title: Found}\n"
                                            "- {id: wi-lost, type: WorkItem, status: done, title: Found too}\n",
                                            encoding="utf-8")
    code, out, err = _run(capsys, "item", "show", "wi-a", "--json")
    assert code == 0 and {e["id"] for e in json.loads(out)["out"]} == {"wi-b", "adr-gone"} and "left out" not in err


def test_brain_serve_answers_every_read_of_the_store_and_its_log_says_it_once_per_load(lab, capsys):
    ipcauth.init()
    reader = readapi.Reader(lab.parents[1])
    capsys.readouterr()
    for endpoint, nid in (("/v1/items", ""), ("/v1/items/{id}", "wi-a"), ("/v1/items/{id}", "wi-b")):
        status, body = reader.answer(endpoint, nid, {})
        assert status == 200 and b"adr-gone" not in body
    assert capsys.readouterr().err.count(SAID) == 1   # the graph is loaded once for the three
    for endpoint in ("/v1/queue", "/v1/decisions/pending"):
        assert reader.answer(endpoint, "", {})[0] == 200


def test_the_research_graph_listings_read_on_and_their_note_reaches_the_caller(lab, capsys):
    got = graph.research_graph_json(lab.parents[1], lab, "items")
    assert [r["id"] for r in got] == ["wi-a", "wi-b"] and SAID in capsys.readouterr().err
