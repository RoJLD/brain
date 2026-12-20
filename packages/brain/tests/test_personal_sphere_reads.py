"""wi-brain-commands-personal-sphere: ``brain graphs --all``, its atlas, its search and ``brain graph export`` leave out
or refuse a project of the personal sphere by the rule of ``brain serve`` (brain.scopes.personal, FE-3); --personal
lets it through in the owner's own terminal, never in an agent's session. And a relative --store is the named
project's (wi-brain-graph-reads-small-gaps)."""

import json
from pathlib import Path

import pytest

from brain import cli, gestures, readapi, scopes

SCHEMA = ("node_types: [WorkItem]\nedge_types: [depends_on]\nstatuses: [todo, done]\n")


def _store(root: Path, nodes: str, edges: str = "[]\n") -> Path:
    s = root / "notes" / "graph"
    (s / "nodes").mkdir(parents=True)
    (s / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (s / "edges.yaml").write_text(edges, encoding="utf-8")
    (s / "nodes" / "work.yaml").write_text(nodes, encoding="utf-8")
    return s


@pytest.fixture
def brain(tmp_path, monkeypatch):
    """Five projects: lab (the working folder; an edge and a prop of it name the personal project's node), club (it
    overlays the personal project's store), life (under the sphere personal, through a folder), vault (a floor of
    confidential) and diary (personal, only read)."""
    for var in gestures.MARKER_NAMES:
        monkeypatch.delenv(var, raising=False)
    _store(tmp_path / "lab", "- {id: wi-lab, type: WorkItem, status: todo, title: Atlas of the lab,"
                             " props: {related: [wi-life, wi-lab-2], spouse: wi-life, size: S}}\n"
                             "- {id: wi-lab-2, type: WorkItem, status: todo, title: Second}\n",
           "- {from: wi-lab, to: wi-life, type: depends_on}\n- {from: wi-lab, to: wi-lab-2, type: depends_on}\n")
    _store(tmp_path / "club", "- {id: wi-club, type: WorkItem, status: todo, title: Atlas of the club}\n")
    _store(tmp_path / "life", "- {id: wi-life, type: WorkItem, status: todo, title: Atlas of the private trip}\n")
    _store(tmp_path / "vault", "- {id: wi-vault, type: WorkItem, status: todo, title: Atlas of the keys}\n")
    lab = tmp_path / "lab"
    (lab / "config.json").write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"}}), encoding="utf-8")
    (lab / "projects.yaml").write_text(
        "lab: {root: ., title: The lab}\nclub: {root: ../club, overlays: [../life/notes/graph]}\n"
        "life: {root: ../life, title: My private life, parent: family}\n"
        "vault: {root: ../vault, title: The vault, classes: {floor: confidential}}\n"
        "diary: {title: My diary, access: read, parent: personal}\n", encoding="utf-8")
    (lab / "scopes.yaml").write_text("v: 1\nscopes:\n  personal: {type: sphere, title: Personal}\n"
                                     "  family: {type: folder, title: Family, parent: personal}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(lab / "config.json"))
    monkeypatch.setenv("BRAIN_PROJECTS", str(lab / "projects.yaml"))
    monkeypatch.delenv("BRAIN_SCOPES", raising=False)
    monkeypatch.chdir(lab)
    return tmp_path


def _run(capsys, *argv) -> tuple[int, str, str]:
    capsys.readouterr()
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def test_one_rule_for_the_server_and_the_commands(brain):
    sphere = scopes.personal_sphere(brain / "lab")
    assert sphere.names == {"life", "vault", "diary"}
    assert sphere.holds(brain / "life" / "notes" / "graph") and not sphere.holds(brain / "club" / "notes" / "graph")


@pytest.mark.parametrize("atlas", [[], ["--atlas"]])
def test_the_list_of_every_graph_leaves_the_sphere_out_and_says_so(brain, capsys, atlas):
    code, out, err = _run(capsys, "graphs", "--all", "--json", *atlas)
    doc = json.loads(out)
    assert code == 0 and [p["name"] for p in doc["projects"]] == ["lab", "club"]
    assert "3 project(s) of the personal sphere left out: diary, life, vault" in err
    assert "private life" not in out and "life/notes/graph" not in out   # nor through the club's overlay
    _, text, _ = _run(capsys, "graphs", "--all", *atlas)
    assert "life" not in text and "vault" not in text
    code, out, err = _run(capsys, "graphs", "--all", "--personal", "--json", *atlas)
    assert {p["name"] for p in json.loads(out)["projects"]} == {"lab", "club", "life", "vault", "diary"}
    assert "left out" not in err and "life/notes/graph" in out


def test_the_search_across_projects_leaves_its_stores_out_and_names_them_skipped(brain, capsys):
    for extra in ([], ["--confidential"]):
        code, out, _ = _run(capsys, "graphs", "search", "atlas", "--all", "--json", *extra)
        doc = json.loads(out)
        assert code == 0 and {h["id"] for h in doc["hits"]} == {"wi-lab", "wi-club"}
        hidden = {(s["project"], s["class"]) for s in doc["skipped"] if "personal sphere" in s["why"]}
        assert hidden == {("life", None), ("vault", None), ("club", None)}   # the club's is its overlay
        assert "private trip" not in out
        assert all(not Path(s["store"]).is_absolute() and "life" not in s["store"] for s in doc["skipped"])
    code, out, _ = _run(capsys, "graphs", "search", "atlas", "--all", "--personal", "--json")
    assert {h["id"] for h in json.loads(out)["hits"]} == {"wi-lab", "wi-club", "wi-life"}   # the vault: --confidential
    assert "private trip" not in _run(capsys, "graphs", "search", "atlas", "--all", "--json")[1]   # indexed, not shown


def test_one_project_the_caller_names_is_listed_and_searched_as_before(brain, capsys):
    """The sphere is masked where a read crosses projects: a session at work in the project still reads it."""
    code, out, _ = _run(capsys, "--project", "life", "graphs", "--json")
    assert code == 0 and [p["name"] for p in json.loads(out)["projects"]] == ["life"]
    code, out, _ = _run(capsys, "--project", "life", "graphs", "search", "atlas", "--json")
    assert code == 0 and [h["id"] for h in json.loads(out)["hits"]] == ["wi-life"]


@pytest.mark.parametrize("fmt", ["lens", "jsonld"])
def test_a_store_of_the_sphere_is_not_written_out(brain, capsys, fmt):
    out_file = brain / "life.json"
    life = str(brain / "life" / "notes" / "graph")
    for argv in (["--project", "life"], ["--store", life], ["--project", "lab", "--store", life]):
        code, out, err = _run(capsys, *argv, "graph", "export", "--format", fmt, "--out", str(out_file))
        assert code == 2 and not out and not out_file.exists(), argv
        assert "a store of the personal sphere is not written out" in err
    code, out, _ = _run(capsys, "--project", "life", "graph", "export", "--format", fmt, "--personal")
    assert code == 0 and "wi-life" in out


@pytest.mark.parametrize("fmt", ["lens", "jsonld"])
def test_a_written_graph_holds_no_node_of_the_sphere_its_edges_or_props_name(brain, capsys, fmt):
    code, out, err = _run(capsys, "graph", "export", "--format", fmt)
    assert code == 0 and "wi-life" not in out and "private trip" not in out and "wi-lab-2" in out
    assert "1 node(s) of the personal sphere left out" in err and "is in no store" not in err
    code, out, err = _run(capsys, "graph", "export", "--format", fmt, "--personal")
    assert code == 0 and "wi-life" in out and "left out" not in err


def test_the_flag_is_refused_in_an_agents_session_and_nothing_is_read(brain, capsys, monkeypatch):
    monkeypatch.setenv("BRAIN_AGENT_SESSION", "1")
    for argv in (["graphs", "--all", "--personal"], ["graphs", "search", "atlas", "--all", "--personal"],
                 ["--project", "life", "graph", "export", "--personal"]):
        code, out, err = _run(capsys, *argv)
        assert code == 2 and not out and "in their own terminal: refused in an agent's session" in err, argv


def test_a_sphere_that_cannot_be_read_refuses_the_export(brain, capsys, monkeypatch):
    def broken(*_):
        raise ValueError("scopes.yaml unreadable")
    monkeypatch.setattr(scopes, "personal_sphere", broken)
    code, out, err = _run(capsys, "graph", "export")
    assert code == 2 and not out and "the personal sphere cannot be read" in err


def test_a_relative_store_is_the_named_projects_not_the_working_folders(brain, capsys):
    """From lab's folder, --project club --store notes/graph wrote lab's graph under club's name, class and floor."""
    code, out, _ = _run(capsys, "--project", "club", "--store", "notes/graph", "graph", "export", "--format", "lens")
    doc = json.loads(out)
    assert code == 0 and doc["meta"]["project"] == "club"
    assert [n["id"] for n in doc["nodes"]] == ["wi-club"]
    code, out, _ = _run(capsys, "--project", "club", "--store", "notes/graph", "item", "show", "wi-club", "--json")
    assert code == 0 and json.loads(out)["id"] == "wi-club"
    code, out, _ = _run(capsys, "--store", "notes/graph", "graph", "export", "--format", "lens")   # none named: here
    assert "wi-lab" in out and json.loads(out)["meta"]["project"] == "lab"


@pytest.mark.parametrize("text", ["v: 1\nscopes: [unclosed\n", None, "v: 1\nscopes: {}\n",
                                  "v: 1\nscopes:\n  family: {type: folder, parent: kin}\n"
                                  "  kin: {type: folder, parent: family}\n"])
def test_a_project_whose_place_is_unknown_counts_as_personal_everywhere(brain, capsys, text):
    """Life is personal through a folder only scopes.yaml declares: unreadable, missing, without it or in a cycle, its
    place is unknown (fail closed), for the list, the search, the written graph and the server."""
    file = brain / "lab" / "scopes.yaml"
    file.unlink()
    if text is not None:
        file.write_text(text, encoding="utf-8")
    tree = scopes.load(brain / "lab")
    assert scopes.personal(tree, "life") and not scopes.personal(tree, "lab")
    _, out, _ = _run(capsys, "graphs", "--all", "--json")
    assert [p["name"] for p in json.loads(out)["projects"]] == ["lab", "club"]
    assert "private trip" not in _run(capsys, "graphs", "search", "atlas", "--all", "--json")[1]
    assert _run(capsys, "--project", "life", "graph", "export")[0] == 2
    assert "wi-life" not in _run(capsys, "graph", "export")[1]
    with pytest.raises(readapi.ApiError) as exc:
        readapi.Reader(brain / "lab").answer("/v1/items", "", {"project": ["life"]})
    assert exc.value.status == 403


def test_a_project_under_another_project_or_a_known_folder_is_not_personal(brain):
    file = brain / "lab" / "projects.yaml"
    file.write_text(file.read_text(encoding="utf-8") + "cellar: {root: ../club, parent: lab}\n"
                    "desk: {root: ../club, parent: pro}\n", encoding="utf-8")
    with (brain / "lab" / "scopes.yaml").open("a", encoding="utf-8") as f:
        f.write("  pro: {type: sphere, title: Pro}\n")
    assert scopes.personal_sphere(brain / "lab").names == {"life", "vault", "diary"}
