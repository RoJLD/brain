"""brain idea and brain ideas (brain.ideas, docs/ideas.md, wi-brain-ideation-board): each command and each refusal, in
a project's own store, in a host's for a hosted project, and across two stores. Invented names only."""

import json
import shutil
from pathlib import Path

import pytest
from conftest import GIT_ENV, git_init, run_git

from brain import cli, graph, hosted, ideas, lessons, mergedriver, queue, sameitem, schema
from research_graph.cli import main as rg_main

DEFAULT = Path(cli.__file__).parent / "templates" / "schemas" / "default.yaml"
WORK = """\
- {id: ms-tea, type: Milestone, status: pending, title: "The tea room", props: {kind: milestone}}
- {id: wave-s1, type: Milestone, status: pending, title: "Wave 1.0.0", props: {kind: wave, release: 1.0.0}}
- {id: wi-cup, type: WorkItem, status: todo, title: "Cups that keep warm",
   props: {idea: "Ada, 2030-01-02: « a cup that stays warm? »", stage: idea, priority: P3, priority_reason: "later",
           size: S, theme: tea, created: "2030-01-02"}}
- {id: wi-base, type: WorkItem, status: todo, title: "The base"}
- {id: wi-wait, type: WorkItem, status: todo, title: "It waits"}
- {id: wi-doing, type: WorkItem, status: doing, title: "Under way", props: {idea: "Ada, 2030-01-02: now"}}
- {id: wi-waved, type: WorkItem, status: todo, title: "In the wave", props: {idea: "Ada, 2030-01-02: soon"}}
- {id: wi-pr, type: WorkItem, status: todo, title: "With a PR", props: {idea: "Ada, 2030-01-02: sent", pr: "lab #3"}}
- {id: wi-mute, type: WorkItem, status: todo, title: "No words"}
- {id: spec-tea, type: Spec, status: active, title: "The tea spec", anchor: "docs/tea.md"}
"""
EDGES = """\
- {from: wi-cup, to: ms-tea, type: part_of}
- {from: wi-cup, to: wi-base, type: depends_on}
- {from: wi-waved, to: wave-s1, type: part_of}
"""


def _store(root: Path, work: str = "", edges: str = "") -> Path:
    store = root / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(DEFAULT.read_text(encoding="utf-8").replace("{owner_line}", ""),
                                       encoding="utf-8")
    (store / "edges.yaml").write_text("", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(work, encoding="utf-8", newline="\n")
    (store / "edges" / "work.yaml").write_text(edges, encoding="utf-8", newline="\n")
    assert rg_main(["--store", str(store), "layers", "add", "ideas", "--write"]) == 0
    return store


@pytest.fixture
def lab(tmp_path, monkeypatch, capsys):
    """lab and shelf, a store each; shop, hosted in lab; attic, with no store at all."""
    store = _store(tmp_path / "lab", WORK, EDGES)
    _store(tmp_path / "shelf", "- {id: wi-shelf, type: WorkItem, status: todo, title: The shelf}\n")
    for name in ("shop", "attic"):
        (tmp_path / name).mkdir()
    (tmp_path / "projects.yaml").write_text(
        "lab: {root: lab}\nshelf: {root: shelf}\n"
        "shop: {root: shop, backlog: {in: lab, where: {any: [{repo: shop}, {module: M7}]}}}\nattic: {root: attic}\n",
        encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    monkeypatch.chdir(tmp_path / "lab")
    capsys.readouterr()
    return store


def brain(*argv) -> int:
    return cli.main(list(argv))


def node(store: Path, nid: str) -> dict:
    return graph.node_index(store)[nid][1]


def edges(store: Path) -> set[tuple[str, str, str]]:
    return {(e.src, e.type, e.dst) for e in ideas._edges(store)}


def files(store: Path) -> dict[str, bytes]:
    return {str(f.relative_to(store)): f.read_bytes() for f in store.rglob("*.yaml")}


def refused(capsys, store: Path, *argv) -> str:
    """The reason of a command refused, with every file of the store as it was."""
    capsys.readouterr()
    before = files(store)
    assert brain(*argv) != 0
    assert files(store) == before
    got = capsys.readouterr()
    return got.out + got.err


def _add(title="Cafes to read in", words="what if we listed them?", *more) -> str:
    assert brain("idea", "add", title, "--words", words, "--by", "Ada", *more) == 0
    return "idea-lab-" + title.lower().replace(" ", "-")


# --- add -----------------------------------------------------------------------------------------------------------

def test_an_idea_is_filed_with_its_words_and_listed(lab, capsys):
    nid = _add("Cafes to read in", "what if we listed them?", "--theme", "town", "--prop", "open=which town?")
    n = node(lab, nid)
    assert (n["type"], n["status"]) == ("Idea", "open")
    assert {k: n["props"][k] for k in ("idea", "by", "source", "theme")} == {
        "idea": "what if we listed them?", "by": "Ada", "source": "chat", "theme": "town"}
    assert "scope" not in n["props"]
    capsys.readouterr()
    assert brain("ideas") == 0
    out = capsys.readouterr().out
    assert "open (1)" in out and "what if we listed them?" in out and "question: which town?" in out
    assert brain("ideas", "--json") == 0
    doc = json.loads(capsys.readouterr().out)
    assert schema.validate("ideas", doc, schema.STRICT) == ([], [])
    assert doc["counts"] == {"open": 1} and doc["ideas"][0]["id"] == nid and doc["ideas"][0]["project"] == "lab"
    assert brain("ideas", "--prop", "theme=sea", "--json") == 0
    assert json.loads(capsys.readouterr().out)["ideas"] == []


def test_add_refuses_what_it_cannot_keep(lab, capsys):
    assert "--words" in refused(capsys, lab, "idea", "add", "T", "--by", "Ada")
    assert "--by" in refused(capsys, lab, "idea", "add", "T", "--words", "w")
    assert "gives no id" in refused(capsys, lab, "idea", "add", "???", "--words", "w", "--by", "Ada")
    assert "keeps its own backlog" in refused(capsys, lab, "idea", "add", "T", "--words", "w", "--by", "Ada", "--scope",
                                              "shelf")
    assert "no project of the registry" in refused(capsys, lab, "idea", "add", "T", "--words", "w", "--by", "Ada",
                                                   "--scope", "nowhere")
    _add("Twice")
    assert "already exists" in refused(capsys, lab, "idea", "add", "Twice", "--words", "w", "--by", "Ada")


def test_a_store_without_the_layer_gets_the_command_that_adds_it(lab, capsys):
    f = lab / "schema.yaml"
    f.write_text(DEFAULT.read_text(encoding="utf-8").replace("{owner_line}", ""), encoding="utf-8")
    for argv in (("idea", "add", "T", "--words", "w", "--by", "Ada"), ("ideas",)):
        assert "layers add ideas --write" in refused(capsys, lab, *argv)


def test_an_idea_for_a_project_with_no_store_says_so(lab, capsys):
    assert brain("idea", "add", "A dry attic", "--words", "it leaks", "--by", "Ada", "--scope", "attic") == 0
    assert node(lab, "idea-attic-a-dry-attic")["props"]["scope"] == "attic"
    capsys.readouterr()
    assert brain("ideas", "--prop", "scope=attic") == 0
    assert "A dry attic" in capsys.readouterr().out


def _floors(tmp_path: Path, monkeypatch, text: str) -> None:
    (tmp_path / "config.json").write_text(text, encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(tmp_path / "config.json"))


def test_an_idea_never_goes_in_a_looser_store(lab, tmp_path, monkeypatch, capsys):
    f = tmp_path / "projects.yaml"
    f.write_text(f.read_text("utf-8").replace("attic: {root: attic}", "attic: {root: attic, classes: {floor: sealed}}"),
                 encoding="utf-8")
    _floors(tmp_path, monkeypatch, "{}")
    argv = ("idea", "add", "A dry attic", "--words", "it leaks", "--by", "Ada", "--scope", "attic")
    assert "looser store" in refused(capsys, lab, *argv)
    f.write_text(f.read_text("utf-8").replace("lab: {root: lab}", "lab: {root: lab, classes: {floor: sealed}}"),
                 encoding="utf-8")
    assert brain(*argv) == 0


def test_the_class_is_checked_however_the_project_is_named(lab, tmp_path, monkeypatch, capsys):
    f = tmp_path / "projects.yaml"
    f.write_text(f.read_text("utf-8").replace("root: shop,", "root: shop, classes: {floor: sealed},")
                 .replace("shelf: {root: shelf}", "shelf: {root: shelf, classes: {floor: sealed}}"), encoding="utf-8")
    _floors(tmp_path, monkeypatch, "{}")
    said = ("idea", "add", "T", "--words", "w", "--by", "Ada")
    for key in ("scope=attic", "idea=other", "by=Bob", "was=x"):
        assert "written by the commands themselves" in refused(capsys, lab, *said, "--prop", key)
    assert "shop is sealed" in refused(capsys, lab, "--project", "shop", *said)
    assert "shelf is sealed" in refused(capsys, lab, "--project", "shelf", "--store", str(lab), *said)


@pytest.mark.skipif(not shutil.which("git"), reason="git not available")
def test_a_public_repository_takes_no_idea(lab, tmp_path, monkeypatch, capsys):
    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)
    git_init(tmp_path / "lab")
    run_git(tmp_path / "lab", "remote", "add", "origin", "https://github.com/ada/lab.git")
    _floors(tmp_path, monkeypatch, '{"public": {"repos": ["ada/lab"]}}')
    words = ("--words", "private words", "--by", "Ada")
    said = refused(capsys, lab, "idea", "add", "T", *words)
    assert "public repository" in said and "--scope lab" in said
    assert "public repository" in refused(capsys, lab, "idea", "add", "--from", "wi-mute", *words, "--write")
    assert "public repository" in refused(capsys, lab, "idea", "add", "--from", "wi-cup", "--write")
    assert "public repository" in refused(capsys, lab, "--project", "shelf", "--store", str(lab), "idea", "add", "T",
                                          *words)
    assert "--scope shop" in refused(capsys, lab, "--project", "shop", "idea", "add", "T", *words)


@pytest.mark.skipif(not shutil.which("git"), reason="git not available")
@pytest.mark.parametrize("project", ["lab", "shop"])
def test_the_command_a_public_repository_prints_files_the_idea(lab, tmp_path, monkeypatch, capsys, project):
    import shlex
    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)
    git_init(tmp_path / "lab")
    run_git(tmp_path / "lab", "remote", "add", "origin", "https://github.com/ada/lab.git")
    (tmp_path / "shelf" / "config.json").write_text('{"public": {"repos": ["ada/lab"]}}', encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(tmp_path / "shelf" / "config.json"))   # shelf is the brain
    said = refused(capsys, lab, "--project", project, "idea", "add", "T", "--words", "w", "--by", "Ada")
    argv = shlex.split(said[said.index("brain --project"):])[1:]
    assert argv[:2] == ["--project", "shelf"] and argv[-2:] == ["--scope", project]
    assert brain(*argv) == 0
    assert node(tmp_path / "shelf" / "notes" / "graph", f"idea-{project}-title")["props"]["scope"] == project


# --- a hosted project ----------------------------------------------------------------------------------------------

def test_a_hosted_projects_idea_is_in_its_slice_of_the_hosts_store(lab, capsys):
    assert brain("--project", "shop", "idea", "add", "No receipts", "--words", "no paper", "--by", "Ada") == 0
    assert node(lab, "idea-shop-no-receipts")["props"]["repo"] == "shop"
    _add("Lab only")
    capsys.readouterr()
    assert brain("--project", "shop", "ideas", "--json") == 0
    assert [r["id"] for r in json.loads(capsys.readouterr().out)["ideas"]] == ["idea-shop-no-receipts"]
    assert brain("--project", "shop", "idea", "add", "By module", "--words", "w", "--by", "Ada", "--module", "M7") == 0
    assert "repo" not in node(lab, "idea-shop-by-module")["props"]   # it is in the slice as given
    assert "not shop's" in refused(capsys, lab, "--project", "shop", "idea", "drop", "idea-lab-lab-only", "--why", "w")
    assert "no item of this project" in refused(capsys, lab, "--project", "shop", "idea", "add", "--from", "wi-cup")


@pytest.mark.parametrize("clause, props", [
    ({"repo": "shop"}, {"repo": "shop"}),
    ({"any": [{"module": ["M7", "M8"]}, {"repo": "shop"}]}, {"module": "M7"}),
    ({"all": [{"any": [{"repo": "shop"}, {"module": "M7"}]}, {"module": "M9"}]}, {"repo": "shop", "module": "M9"}),
    ({"all": [{"repo": "shop"}, {"all": [{"repo": "till"}, {"repo": "Shop"}]}]}, {"repo": "shop, till"}),
    (None, {}),
])
def test_the_stamp_satisfies_the_whole_clause(clause, props):
    assert ideas.stamp(clause) == props
    assert clause is None or hosted.matches({"props": props}, clause)


def test_an_idea_the_filter_would_not_keep_is_refused(lab, tmp_path, capsys):
    f = tmp_path / "projects.yaml"
    f.write_text(f.read_text("utf-8").replace("{any: [{repo: shop}, {module: M7}]}", "{module: M7}"), encoding="utf-8")
    assert "would not be among them" in refused(capsys, lab, "--project", "shop", "idea", "add", "T", "--words", "w",
                                                "--by", "Ada", "--module", "M1")


# --- an item that was an idea --------------------------------------------------------------------------------------

def test_an_item_becomes_an_idea_and_the_same_item_again(lab, capsys):
    before, was_edges = node(lab, "wi-cup"), edges(lab)
    assert brain("idea", "add", "--from", "wi-cup") == 0
    assert node(lab, "wi-cup") == before and "nothing written" in capsys.readouterr().out
    assert brain("idea", "add", "--from", "wi-cup", "--write") == 0
    n = node(lab, "wi-cup")
    assert (n["type"], n["status"], n["props"]["by"], n["props"]["source"]) == ("Idea", "open", "Ada", "item")
    assert n["props"]["idea"] == before["props"]["idea"] and n["props"]["theme"] == "tea"
    was = n["props"]["was"]
    assert was["status"] == "todo" and was["edges"] == [{"type": "part_of", "to": "ms-tea"},
                                                        {"type": "depends_on", "to": "wi-base"}]
    assert set(was["props"]) == {"stage", "priority", "priority_reason", "size"} and "size" not in n["props"]
    assert not [e for e in edges(lab) if e[0] == "wi-cup"]
    assert brain("idea", "promote", "wi-cup", "--back") == 0
    assert node(lab, "wi-cup") == before and edges(lab) == was_edges


def test_back_gives_each_edge_whole_and_none_twice(lab, capsys):
    graph.append_edges(lab, [{"from": "wi-cup", "to": "wi-mute", "type": "gated_by", "props": {"why": "the kiln"}}])
    assert brain("idea", "add", "--from", "wi-cup", "--write") == 0
    graph.link(lab, "wi-cup", "depends_on", "wi-base")
    graph.link(lab, "wi-doing", "spawns", "wi-cup")
    assert "unlink it first" in refused(capsys, lab, "idea", "promote", "wi-cup", "--back")
    graph.unlink(lab, "wi-doing", "wi-cup")
    assert brain("idea", "promote", "wi-cup", "--back") == 0
    mine = [(e.type, e.dst, e.props) for e in ideas._edges(lab) if e.src == "wi-cup"]
    assert sorted(mine) == [("depends_on", "wi-base", {}), ("gated_by", "wi-mute", {"why": "the kiln"}),
                            ("part_of", "ms-tea", {})]


def test_back_reads_what_was_written_by_hand_and_loses_no_wait(lab, capsys):
    was = {"type": "WorkItem", "status": "todo", "waits_on": ["wi-base"], "gated_by": ["wi-mute"],
           "milestone": "ms-tea"}
    graph.add_item(lab, "wi-hand", "By hand", node_type="Idea", status="open", props={"idea": "w", "was": was})
    graph.link(lab, "wi-hand", "supersedes", "wi-base")
    assert "would be lost" in refused(capsys, lab, "idea", "promote", "wi-hand", "--back")
    graph.unlink(lab, "wi-hand", "wi-base")
    assert brain("idea", "promote", "wi-hand", "--back") == 0
    assert {("wi-hand", "depends_on", "wi-base"), ("wi-hand", "gated_by", "wi-mute"),
            ("wi-hand", "part_of", "ms-tea")} <= edges(lab)


def test_changed_is_said_of_what_was_written_only(lab, capsys):
    said = refused(capsys, lab, "idea", "add", "--from", "wi-cup", "wi-doing", "--write")
    assert "would change wi-cup" in said and "\nchanged" not in said and not said.startswith("changed")
    assert brain("idea", "add", "--from", "wi-cup", "--write") == 0
    assert capsys.readouterr().out.startswith("changed wi-cup")


def test_from_refuses_work_under_way_and_writes_nothing_of_the_others(lab, capsys):
    graph.link(lab, "wi-wait", "depends_on", "wi-mute")
    graph.link(lab, "wi-cup", "specified_by", "spec-tea")
    for nid, why in (("wi-doing", "it is doing"), ("wi-waved", "in the wave"), ("wi-pr", "pull request"),
                     ("wi-mute", "no words"), ("wi-mute", "--by"), ("wi-mute", "wi-wait [todo] waits on it"),
                     ("spec-tea", "a Spec, not a work item"), ("wi-none", "no item of this project")):
        who = () if why == "--by" else ("--by", "Ada")
        assert why in refused(capsys, lab, "idea", "add", "--from", "wi-base", nid, *who, "--write")
    assert "one --from at a time" in refused(capsys, lab, "idea", "add", "--from", "wi-base", "wi-wait", "--words", "w")
    graph.unlink(lab, "wi-wait", "wi-mute")
    assert brain("idea", "add", "--from", "wi-mute", "--words", "said later", "--by", "Ada", "--write") == 0
    assert node(lab, "wi-mute")["props"]["idea"] == "said later"
    assert brain("idea", "promote", "wi-mute", "--back") == 0
    assert node(lab, "wi-mute") == {"id": "wi-mute", "type": "WorkItem", "status": "todo", "title": "No words"}


def test_a_claimed_item_stays_an_item(lab, capsys):
    got = ideas.plan_from(None, lab, ["wi-cup"], claimed={"wi-cup": "seat-a"})
    assert got[0].refused == ["claimed by seat-a"]
    with pytest.raises(ideas.IdeaError, match="claimed by seat-a"):
        ideas.apply_from(lab, got)


def test_an_idea_that_keeps_its_item_id_is_no_item_two_pull_requests_build(lab, tmp_path):
    assert "wi-cup" in sameitem.graph_ids(tmp_path / "lab")
    assert brain("idea", "add", "--from", "wi-cup", "--write") == 0
    assert "wi-cup" not in sameitem.graph_ids(tmp_path / "lab")


# --- promote, merge ------------------------------------------------------------------------------------------------

def test_promote_makes_the_item_and_what_waited_waits_on_it(lab, capsys):
    nid = _add("Cafes", "list them", "--module", "M1")
    graph.link(lab, "wi-wait", "depends_on", nid)
    assert brain("idea", "promote", nid, "--new", "wi-cafes") == 0
    assert node(lab, nid)["status"] == "promoted"
    made = node(lab, "wi-cafes")
    assert made["title"] == "Cafes" and made["props"]["idea"] == "list them" and made["props"]["module"] == "M1"
    assert {(nid, "promoted_to", "wi-cafes"), ("wi-wait", "depends_on", "wi-cafes")} <= edges(lab)
    assert ("wi-wait", "depends_on", nid) not in edges(lab)
    assert "already promoted" in refused(capsys, lab, "idea", "drop", nid, "--why", "w")
    capsys.readouterr()
    assert brain("ideas", "--status", "promoted") == 0
    assert "became wi-cafes" in capsys.readouterr().out


def test_a_lesson_sees_its_fix_once_the_idea_became_an_item(lab, capsys):
    nid = _add("A timer")
    lessons.add(lab, "les-lab-tea", "The tea boiled over", trigger="tea", anti_pattern="no timer", check="`ls`",
                propose=False)
    graph.link(lab, "les-lab-tea", "led_to", nid)
    assert brain("idea", "promote", nid, "--new", "wi-timer") == 0
    assert ("les-lab-tea", "led_to", "wi-timer") in edges(lab) and ("les-lab-tea", "led_to", nid) not in edges(lab)
    graph.set_item(lab, "wi-timer", ["status=done"])
    assert lessons.seen(lab, "les-lab-tea", frm=["wi-base"], propose=False)["node"]["status"] == "regressed"


def test_promote_to_a_spec_wants_the_item_that_builds_it(lab, capsys):
    nid = _add("Cafes")
    graph.link(lab, "wi-wait", "depends_on", nid)
    assert "--dependents ID" in refused(capsys, lab, "idea", "promote", nid, "--to", "spec-tea")
    assert "no work item" in refused(capsys, lab, "idea", "promote", nid, "--to", "spec-tea", "--dependents", "ms-tea")
    assert brain("idea", "promote", nid, "--to", "spec-tea", "--dependents", "wi-base") == 0
    assert {("wi-wait", "depends_on", "wi-base"), (nid, "promoted_to", "spec-tea")} <= edges(lab)


def test_promote_over_an_overlaps_a_link_already_there_and_what_it_cannot_take(lab, capsys):
    nid = _add("Cafes")
    graph.append_edges(lab, [{"from": nid, "to": "wi-base", "type": "overlaps", "props": {"score": 0.8}}],
                       "edges/_generated_overlaps.yaml")
    graph.link(lab, "wi-cup", "depends_on", nid)   # wi-cup depends on wi-base already
    for argv, why in ((("--to", nid), "does not become itself"), (("--to", "ms-tea"), "endpoints"),
                      (("--to", "wi-nowhere"), "unknown node"), (("--new", "spec-x"), "a work item"),
                      (("--new", "wi-base"), "already exists"), (("--back",), "it was no item"),
                      (("--back", "--to", "wi-base"), "with one of")):
        assert why in refused(capsys, lab, "idea", "promote", nid, *argv)
    assert brain("idea", "promote", nid, "--to", "wi-base") == 0
    got = edges(lab)
    assert {(nid, "overlaps", "wi-base"), (nid, "promoted_to", "wi-base"), ("wi-cup", "depends_on", "wi-base")} <= got
    assert ("wi-cup", "depends_on", nid) not in got


def test_what_waits_is_never_hidden_by_another_link_of_the_pair(lab, capsys):
    one, two = _add("Cafes"), _add("Tea rooms")
    graph.link(lab, "wi-wait", "depends_on", one)
    graph.link(lab, "wi-wait", "supersedes", "wi-base")
    said = refused(capsys, lab, "idea", "promote", one, "--to", "wi-base")
    assert "would be lost" in said and "brain item unlink wi-wait wi-base" in said
    graph.link(lab, "wi-wait", "spawns", two)
    assert "would be lost" in refused(capsys, lab, "idea", "merge", one, "--into", two)
    graph.unlink(lab, "wi-wait", "wi-base")
    assert brain("idea", "promote", one, "--to", "wi-base") == 0
    assert ("wi-wait", "depends_on", "wi-base") in edges(lab)


def test_merge_keeps_the_words_and_what_waited_keeps_waiting(lab, capsys):
    one, two = _add("Cafes", "list them"), _add("Places to read", "where is it quiet?")
    graph.link(lab, "wi-wait", "depends_on", one)
    assert "brain idea merge" in refused(capsys, lab, "idea", "promote", one, "--to", two)
    assert brain("idea", "merge", one, "--into", two) == 0
    assert node(lab, one)["status"] == "superseded"
    said = [v for k, v in node(lab, two)["props"].items() if k.startswith("extended_")]
    assert said == [f"Ada: list them ({one})"]
    assert {(one, "promoted_to", two), ("wi-wait", "depends_on", two)} <= edges(lab)
    three = _add("A third", "again")
    assert "already superseded" in refused(capsys, lab, "idea", "merge", three, "--into", one)
    assert brain("idea", "merge", three, "--into", two) == 0
    said = [v for k, v in node(lab, two)["props"].items() if k.startswith("extended_")]
    assert len(said) == 1 and said[0].endswith(f"; Ada: again ({three})")


def test_another_store_is_named_never_written(lab, tmp_path, capsys):
    shelf = tmp_path / "shelf" / "notes" / "graph"
    nid = _add("Cafes")
    graph.link(shelf, "wi-shelf", "depends_on", nid, foreign={nid})
    assert "wi-shelf [todo] in shelf" in refused(capsys, lab, "idea", "drop", nid, "--why", "w")
    assert "in another store" in refused(capsys, lab, "idea", "merge", nid, "--into", "wi-shelf")
    before = files(shelf)
    assert brain("idea", "promote", nid, "--to", "wi-base") == 0
    out = capsys.readouterr().out
    assert f"brain --project shelf item unlink wi-shelf {nid}" in out and "item link wi-shelf depends_on wi-base" in out
    assert files(shelf) == before
    two = _add("For the shelf")
    assert brain("idea", "promote", two, "--to", "wi-shelf") == 0
    assert (two, "promoted_to", "wi-shelf") in edges(lab)


def test_a_store_at_version_1_is_told_to_upgrade(lab, capsys):
    nid = _add("Cafes")
    f = lab / "schema.yaml"
    now = graph.load_yaml_file(f)
    now["edge_types"] = [t for t in now["edge_types"] if t != "promoted_to"]
    now["endpoints"].pop("promoted_to")
    f.write_text(json.dumps(now), encoding="utf-8")
    for argv in (("promote", nid, "--to", "wi-base"), ("merge", nid, "--into", "wi-base")):
        assert "layers upgrade ideas --write" in refused(capsys, lab, "idea", *argv)
    assert brain("idea", "defer", nid, "--why", "later") == 0


# --- defer, drop ---------------------------------------------------------------------------------------------------

def test_an_idea_is_put_away_or_given_up_with_its_reason(lab, capsys):
    nid, two = _add("Cafes"), _add("Tea by post")
    graph.link(lab, "wi-wait", "depends_on", nid)
    for cmd in ("defer", "drop"):
        assert "would wait for ever" in refused(capsys, lab, "idea", cmd, nid, "--why", "w")
    graph.unlink(lab, "wi-wait", nid)
    assert "the reason" in refused(capsys, lab, "idea", "defer", nid, "--why", " ")
    assert "YYYY-MM-DD" in refused(capsys, lab, "idea", "defer", nid, "--why", "w", "--until", "2030-02-31")
    assert "neither a day" in refused(capsys, lab, "idea", "defer", nid, "--why", "w", "--thaw-when", "wi-nowhere")
    assert brain("idea", "defer", nid, "--why", "no time", "--by", "Ada", "--since", "2030-01-02", "--thaw-when",
                 "wi-base", "--until", "2030-06-01") == 0
    assert node(lab, nid)["props"]["deferred"] == {"since": "2030-01-02", "by": "Ada", "why": "no time",
                                                   "thaw_when": "wi-base", "review_by": "2030-06-01"}
    row = next(r for r in ideas.rows(lab) if r["id"] == nid)
    assert not ideas.due(row, "2030-05-31") and ideas.due(row, "2030-06-01")
    graph.set_item(lab, "wi-base", ["status=done"])
    assert ideas.due(next(r for r in ideas.rows(lab) if r["id"] == nid), "2030-01-03")
    graph.set_item(lab, nid, ["status=open"])   # back to triage: its old reason is no longer its state
    assert next(r for r in ideas.rows(lab) if r["id"] == nid)["deferred"] == {}
    assert brain("idea", "drop", two, "--why", "too far") == 0
    assert node(lab, two)["props"]["dropped"]["why"] == "too far"
    assert "a WorkItem, not an idea: brain idea add --from wi-base" in refused(capsys, lab, "idea", "drop", "wi-base",
                                                                              "--why", "w")


def test_an_idea_that_waits_on_another_stores_node_comes_back(lab, tmp_path, capsys):
    nid, shelf = _add("Cafes"), tmp_path / "shelf" / "notes" / "graph"
    assert brain("idea", "defer", nid, "--why", "w", "--thaw-when", "wi-shelf") == 0
    capsys.readouterr()
    assert brain("ideas") == 0 and "look at again" not in capsys.readouterr().out
    graph.set_item(shelf, "wi-shelf", ["status=done"])
    assert brain("ideas") == 0 and "look at again" in capsys.readouterr().out


# --- the queue, the page, the check, the merge ---------------------------------------------------------------------

def test_only_an_idea_with_a_question_is_in_the_queue(lab, capsys):
    asked = _add("Cafes", "list them", "--prop", "open=which town?", "--prop", "needs=a question for Ada?")
    _add("Silent")
    away = _add("Away", "later", "--prop", "open=when?")
    assert brain("idea", "defer", away, "--why", "later") == 0
    from datetime import date
    rows = queue._prop_entries(queue.load_graph(lab), queue.KINDS, date(2030, 1, 2), queue.owner_patterns("Ada"))
    assert [r["item"] for r in rows] == [asked] and rows[0]["title"] == "which town?"
    assert rows[0]["since"] == node(lab, asked)["props"]["created"]


def test_the_page_covers_the_root_and_goes_stale(lab, tmp_path, capsys):
    root = tmp_path / "lab"
    page = root / "notes" / ideas.FILE
    _add("Cafes", "a | b <i>")
    assert ideas.stale(root) == page
    assert brain("ideas", "--write") == 0
    text = page.read_text("utf-8")
    assert "GENERATED by `brain sync`" in text and "a \\| b &lt;i&gt;" in text and "## Open (1)" in text
    assert ideas.stale(root) is None and ideas.write(root) is None
    assert brain("idea", "drop", "idea-lab-cafes", "--why", "no") == 0
    assert ideas.stale(root) == page
    other = tmp_path / "shelf"
    (other / "notes" / "graph" / "schema.yaml").write_text("node_types: [WorkItem]\n", encoding="utf-8")
    assert ideas.write(other) is None and not (other / "notes" / ideas.FILE).exists()


def test_the_page_never_holds_the_words_of_a_closer_project(tmp_path, monkeypatch, capsys):
    """Three projects at one root, a store each: the page is a committed file of the first."""
    root = tmp_path / "lab"
    _store(root)
    for name in ("diary", "safe", "till"):
        shutil.copytree(root / "notes", root / name)
    (tmp_path / "projects.yaml").write_text(
        "lab: {root: lab}\n" + "".join(
            f"{n}: {{root: lab, stores: [{n}/graph], journal: {n}/journal.md, decisions: [{n}/decisions.md]{more}}}\n"
            for n, more in (("diary", ", parent: personal"), ("safe", ", classes: {floor: sealed}"), ("till", ""))),
        encoding="utf-8")
    (tmp_path / "scopes.yaml").write_text("scopes: {personal: {type: sphere}}\n", encoding="utf-8")
    _floors(tmp_path, monkeypatch, "{}")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    monkeypatch.chdir(root)
    for name in ("lab", "diary", "safe", "till"):
        store = root / ("notes" if name == "lab" else name) / "graph"
        ideas.add(store, name, "Cafes", words=f"words of {name}", by="Ada")
    assert [p for p, _ in ideas.stores_at(root)] == ["lab", "till"]
    ideas.write(root)
    text = (root / "notes" / ideas.FILE).read_text("utf-8")
    assert "words of lab" in text and "words of till" in text
    assert "words of diary" not in text and "words of safe" not in text and "diary" not in text


def test_the_page_is_the_same_in_a_clone_of_another_name(tmp_path, monkeypatch):
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    (tmp_path / "projects.yaml").write_text("{}\n", encoding="utf-8")
    ideas.add(_store(tmp_path / "one"), "one", "Cafes", words="w", by="Ada")
    ideas.write(tmp_path / "one")
    shutil.copytree(tmp_path / "one", tmp_path / "two")
    assert ideas.stale(tmp_path / "two") is None


def test_sync_writes_the_page_and_check_warns_of_a_decision_without_its_reason(lab, tmp_path, capsys):
    (lab / "nodes" / "work.yaml").write_text("- {id: wi-base, type: WorkItem, status: todo, title: Base}\n", "utf-8")
    (lab / "edges" / "work.yaml").write_text("", "utf-8")
    nid = _add("Cafes")
    assert brain("sync") == 0
    page = tmp_path / "lab" / "notes" / ideas.FILE
    assert nid in page.read_text("utf-8")
    capsys.readouterr()
    assert brain("check") == 0
    assert "ideas_graph.md" not in capsys.readouterr().out
    graph.set_item(lab, nid, ["status=deferred"])
    assert brain("check") == 0   # an engine upgrade never newly refuses what passed
    out = capsys.readouterr().out
    assert f"warning: {nid}: deferred with no reason" in out and "ideas_graph.md" in out


def test_the_check_reads_the_reasons_the_older_commands_wrote(lab):
    def idea(nid, status, **props):
        graph.add_item(lab, nid, nid, node_type="Idea", status=status, props={"idea": "w", "by": "Ada", **props})
    idea("idea-closed", "open")
    graph.close_item(lab, "idea-closed", "", status="dropped", evidence=["too far"])
    assert isinstance(node(lab, "idea-closed")["props"]["dropped"], str)
    idea("idea-folded", "superseded")
    graph.link(lab, "wi-base", "supersedes", "idea-folded")
    assert ideas.problems(lab) == []
    idea("idea-bare", "dropped")
    idea("idea-lost", "promoted")
    graph.add_item(lab, "idea-mute", "Mute", node_type="Idea", status="open")
    said = ideas.problems(lab)
    assert [s.split(":")[0] for s in said[:2]] == ["idea-lost", "idea-bare"]
    assert said[2].startswith("1 idea(s) without") and len(said) == 3


@pytest.mark.parametrize("ours, theirs, wins", [("active", "promoted", "theirs"), ("dropped", "deferred", "ours"),
                                                ("active", "deferred", ""), ("promoted", "dropped", "")])
def test_a_status_moved_on_two_branches_merges_by_its_order(ours, theirs, wins):
    def won(kind: str) -> str:
        return mergedriver.status_winner(*({"type": kind, "status": s} for s in ("open", ours, theirs)))
    assert won("Idea") == wins
    assert won("Spec") == ""   # its words are an idea's too, their order is not


def test_an_error_midway_undoes_this_commands_writes_alone(lab, monkeypatch):
    nid = _add("Cafes")
    before = files(lab)
    graph_link = graph.link

    def another_session_then_an_error(store, *a, **k):
        with (store / "nodes" / "notes.yaml").open("w", encoding="utf-8") as f:
            f.write("- {id: wi-theirs, type: WorkItem, status: todo, title: Theirs}\n")
        raise OSError("the disk is full")
    monkeypatch.setattr(graph, "link", another_session_then_an_error)
    with pytest.raises(OSError):
        ideas.promote(None, lab, nid, new="wi-cafes")
    assert "wi-theirs" in graph.node_index(lab) and "wi-cafes" not in graph.node_index(lab)
    (lab / "nodes" / "notes.yaml").unlink()
    assert files(lab) == before

    def the_same_file(store, *a, **k):
        with (store / "nodes" / "work.yaml").open("a", encoding="utf-8") as f:
            f.write("- {id: wi-theirs, type: WorkItem, status: todo, title: Theirs}\n")
        raise OSError("the disk is full")
    monkeypatch.setattr(graph, "link", the_same_file)
    with pytest.raises(ideas.IdeaError, match="nodes/work.yaml"):
        ideas.promote(None, lab, nid, new="wi-cafes")
    assert "wi-theirs" in graph.node_index(lab)
    monkeypatch.setattr(graph, "link", graph_link)


def test_a_refused_command_writes_nothing_even_for_a_moment(lab, monkeypatch, capsys):
    nid = _add("Cafes")
    graph.link(lab, "wi-wait", "depends_on", nid)
    wrote = []
    real = graph._write_checked
    monkeypatch.setattr(graph, "_write_checked", lambda *a, **k: (wrote.append(a[0]), real(*a, **k)))
    assert brain("idea", "promote", nid, "--to", "spec-tea") == 1 and wrote == []


def test_a_write_cut_midway_leaves_every_file_as_it_was(lab, monkeypatch):
    nid = _add("Cafes")
    graph.link(lab, "wi-wait", "depends_on", nid)
    before = files(lab)

    def fails(*a, **k):
        raise OSError("the disk is full")
    monkeypatch.setattr(ideas, "_became", fails)
    with pytest.raises(OSError):
        ideas.promote(None, lab, nid, new="wi-cafes")
    assert files(lab) == before


FIXTURES = Path(__file__).parent / "fixtures" / "formats" / "ideas" / "v1"


@pytest.mark.parametrize("which", ["older", "newer"])
def test_both_sides_of_the_version_hold_to_the_contract(which):
    doc = json.loads((FIXTURES / f"{which}.json").read_text(encoding="utf-8"))
    assert schema.validate("ideas", doc, schema.STRICT) == ([], [])
