"""The three open items closest to a new one are shown where a double is born, and nothing is refused
(brain.neighbours, wi-brain-idea-triage)."""

import json

from test_lessons import lstore  # noqa: F401 - the lessons store, a fixture

from brain import agenda, cli, graph, hosted, neighbours, projects, scopes


def item(nid, title, status="todo", kind="WorkItem"):
    return {"id": nid, "type": kind, "status": status, "title": title}


SHELF = [item("wi-oak", "Paint the oak shelf of the kitchen"), item("wi-pine", "Paint the pine shelf of the attic"),
         item("wi-door", "Paint the front door"), item("wi-roof", "Mend the roof before winter"),
         item("wi-old", "Paint the oak shelf of the kitchen", "done"),
         item("feat-oak", "Paint the oak shelf of the kitchen", "have", "Feature")]


def _ids(title, nodes=SHELF, **kw):
    return [n["id"] for _, n in neighbours.closest(nodes, title, **kw)]


def test_the_rarest_shared_words_come_first():
    assert _ids("The kitchen's oak shelf to paint again") == ["wi-oak", "wi-pine"]   # the door shares « paint » alone
    assert _ids("Paint the oak shelf", skip={"wi-oak"}) == ["wi-pine"]
    assert _ids("Mend the bicycle") == [] and _ids("") == [] and _ids("Paint the shelf", []) == []


def test_three_at_most_and_a_stable_order_for_a_tie():
    twins = [item(f"wi-{k}", "Water the tall garden plants") for k in "dbca"]
    assert _ids("Water the garden", twins) == ["wi-a", "wi-b", "wi-c"]
    assert [s for s, _ in neighbours.closest(twins, "Water the tall garden plants")] == [1.0, 1.0, 1.0]


def test_brain_item_add_prints_them_and_writes_the_item(store, capsys):
    root = str(store.parents[1])
    assert cli.main(["--root", root, "item", "add", "wi-oak", "--title", SHELF[0]["title"]]) == 0
    assert "close to it" not in capsys.readouterr().out                       # no neighbour: nothing said
    assert cli.main(["--root", root, "item", "add", "wi-new", "--title", "Paint the kitchen's oak shelf"]) == 0
    out = capsys.readouterr().out
    assert "close to it, already open" in out and "  wi-oak [todo] Paint the oak shelf of the kitchen" in out
    assert "brain item close wi-new --status dropped" in out and "  wi-new [" not in out
    assert "wi-new" in graph.node_index(store)
    assert cli.main(["--root", root, "item", "add", "wi-was", "--status", "done", "--title", SHELF[0]["title"]]) == 0
    assert "close to it" not in capsys.readouterr().out                       # closed from the start


def test_a_neighbour_that_cannot_be_read_never_fails_the_command(store, capsys, monkeypatch):
    def broken(*a, **k):
        raise ValueError("no words")
    monkeypatch.setattr(neighbours, "closest", broken)
    assert cli.main(["--root", str(store.parents[1]), "item", "add", "wi-new", "--title", "Paint the shelf"]) == 0
    assert "close to it: not read (ValueError: no words)" in capsys.readouterr().out


def test_an_agents_session_is_shown_no_title_of_the_personal_sphere(store, tmp_path, capsys, monkeypatch):
    root = store.parents[1]
    (root / "projects.yaml").write_text(
        "lab:\n  root: .\n  parent: pro\n  stores: [notes/graph]\n"
        "diary:\n  root: ../diary\n  parent: personal\n  backlog: {in: lab, where: {repo: diary}}\n", encoding="utf-8")
    (tmp_path / "scopes.yaml").write_text("v: 1\nscopes:\n  pro: {type: sphere, title: Work}\n"
                                          "  personal: {type: sphere, title: Personal}\n", encoding="utf-8")
    monkeypatch.setenv(scopes.ENV, str(tmp_path / "scopes.yaml"))
    monkeypatch.chdir(root)
    graph.set_item(store, "wi-one", ["title=Doctor: paint the kitchen shelf", "repo=diary"])
    graph.set_item(store, "wi-two", ["title=Paint the kitchen shelf in oak brown"])

    def said(nid) -> str:   # each new item closed at once: the three places stay free for the two above
        capsys.readouterr()
        assert cli.main(["--root", str(root), "item", "add", nid, "--title", "Paint the kitchen shelf"]) == 0
        out = capsys.readouterr().out
        graph.set_item(store, nid, ["status=dropped"])
        return out
    out = said("wi-a")
    assert "wi-two" in out and "Doctor" in out                                # the owner's own terminal
    monkeypatch.setenv("CLAUDECODE", "1")
    out = said("wi-c")
    assert "wi-two" in out and "Doctor" not in out
    own = tmp_path / "own.yaml"   # the brain's registry hosts diary; the project acted on holds one that does not
    own.write_text((root / "projects.yaml").read_text(encoding="utf-8").replace("root: .\n", f"root: {root}\n"),
                   encoding="utf-8")
    (root / "projects.yaml").write_text("lab:\n  root: .\n  parent: pro\n", encoding="utf-8")
    monkeypatch.setattr(projects, "registry_file", lambda at=None: root / "projects.yaml" if at == root else own)
    out = said("wi-f")
    assert "wi-two" in out and "Doctor" not in out

    def broken(*a, **k):
        raise ValueError("diary cannot be told")
    with monkeypatch.context() as patch:   # a slice whose filter raises hides the item it was asked of
        patch.setattr(hosted, "matches", broken)
        assert neighbours.shown(store, root)({"id": "wi-x", "type": "WorkItem"}) is False
        assert "close to it" not in said("wi-g")
    monkeypatch.setattr(agenda, "slices", broken)
    out = said("wi-d")
    assert "close to it" not in out and "diary" not in out                    # in doubt, nothing, and no name
    monkeypatch.setattr(agenda, "unseen", lambda root=None: scopes.Sphere(stores=frozenset({projects._norm(store)})))
    assert "close to it" not in said("wi-e")                                  # a store that is not shown


def test_a_long_title_is_cut_and_a_number_is_a_title():
    rows = neighbours.rows([(1.0, item("wi-long", "word " * 60)), (0.5, item("wi-n", 2026))])
    assert rows[0].endswith("…") and len(rows[0]) < 140 and rows[1] == "  wi-n [todo] 2026"


def test_a_lesson_that_becomes_an_item_shows_them(lstore, capsys):  # noqa: F811
    root = str(lstore.parents[1])
    assert cli.main(["--root", root, "item", "add", "wi-oak", "--title",
                     "Stop the kitchen shelf from falling under the weight of heavy pans, bolts and brackets"]) == 0
    capsys.readouterr()
    assert cli.main(["--root", root, "lesson", "add", "les-shelf", "--title", "The kitchen shelf fell at night",
                     "--trigger", "a full shelf", "--anti-pattern", "no bracket", "--check", "`look`",
                     "--severity", "high"]) == 0
    out = capsys.readouterr().out
    assert "filed wi-shelf" in out and "  wi-oak [todo] Stop the kitchen shelf" in out
    assert cli.main(["--root", root, "lesson", "add", "les-lamp", "--title", "A kitchen shelf lamp burnt out",
                     "--trigger", "an old bulb", "--anti-pattern", "no spare", "--check", "`grep lamp log.txt`"]) == 0
    assert "close to it" not in capsys.readouterr().out                       # seen once, not severe: no item yet
    assert cli.main(["--root", root, "lint", "lessons", "--propose"]) == 0
    out = capsys.readouterr().out
    assert "filed wi-lamp" in out and "wi-oak [todo]" in out
    assert cli.main(["--root", root, "lint", "lessons", "--propose", "--json"]) == 0
    json.loads(capsys.readouterr().out)                                       # the document alone
