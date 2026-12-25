"""wi-brain-graphs-search-class-cost: a store's class (brain.jsonld.store_class) resolves each declared machine path
once per call, never once per file, and still reads the same class; ``brain graphs search`` and ``brain graph export``
(the lens too) resolve the declared stores once per run."""

import json
from pathlib import Path

import pytest

from brain import classes, cli, config, jsonld

SCHEMA = "node_types: [WorkItem]\nedge_types: [depends_on]\nstatuses: [todo, done]\n"
MACHINE = 3   # the machine paths the brain below declares


def _brain(root: Path, monkeypatch, files: int = 1, **machine) -> Path:
    """A brain at ``root`` whose graph store (``files`` node files beside work.yaml) is public, the rest of its repo
    private, with :data:`MACHINE` machine paths elsewhere and ``machine`` ({name: (class, path)}); its store."""
    store = root / "notes" / "graph"
    (store / "nodes").mkdir(parents=True, exist_ok=True)
    (store / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (store / "edges.yaml").write_text("[]\n", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text("- {id: wi-a, type: WorkItem, status: todo, title: Alpha}\n",
                                               encoding="utf-8")
    for i in range(files):
        (store / "nodes" / f"wi-{i}.yaml").write_text("[]\n", encoding="utf-8")
    stores = {"graph": {"class": "public", "paths": ["notes/graph/**"]}, "repo": {"class": "private", "paths": ["**"]}}
    stores |= {f"m{n}": {"class": "private", "paths": [f"~/nowhere-{n}"]} for n in range(MACHINE)}
    stores |= {name: {"class": cls, "paths": [path]} for name, (cls, path) in machine.items()}
    (root / "config.json").write_text(json.dumps({"v": 1, "identity": {"owner": "Ada", "kind": "person"},
                                                  "classes": {"stores": stores}}), encoding="utf-8")
    (root / "projects.yaml").write_text("lab: {root: .}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(root / "config.json"))
    monkeypatch.setenv("BRAIN_PROJECTS", str(root / "projects.yaml"))
    return store


def _count(monkeypatch, run) -> dict:
    """The calls of classes.expand and Path.resolve while ``run()`` runs."""
    seen = {"expand": 0, "resolve": 0}

    def counted(name, real):
        def call(*args, **kwargs):
            seen[name] += 1
            return real(*args, **kwargs)
        return call
    with monkeypatch.context() as m:
        m.setattr(classes, "expand", counted("expand", classes.expand))
        m.setattr(Path, "resolve", counted("resolve", Path.resolve))
        run()
    return seen


def test_a_stores_class_costs_the_same_path_lookups_whatever_its_number_of_files(tmp_path, monkeypatch):
    def cost(files: int) -> dict:
        store = _brain(tmp_path / str(files), monkeypatch, files)
        cfg = config.load(store.parents[1])
        return _count(monkeypatch, lambda: jsonld.store_class(cfg, store, ""))
    few, many = cost(2), cost(80)
    assert few == many and many["expand"] == MACHINE


@pytest.mark.parametrize("argv", [["graphs", "search", "alpha", "--json"], ["graph", "export", "--format", "lens"],
                                  ["graph", "export", "--format", "jsonld"]])
def test_the_search_and_the_written_graphs_look_the_declared_paths_up_once(tmp_path, monkeypatch, capsys, argv):
    def cost(files: int) -> int:
        store = _brain(tmp_path / str(files), monkeypatch, files)
        monkeypatch.chdir(store.parents[1])
        monkeypatch.setenv("BRAIN_HOME", str(tmp_path / f"home-{files}"))   # an index that holds no other store
        monkeypatch.setenv("RESEARCH_GRAPH_YAML_CACHE", "0")   # the read index classes its own files: not this test's
        seen = _count(monkeypatch, lambda: cli.main(["--root", str(store.parents[1]), *argv]))
        assert "wi-a" in capsys.readouterr().out
        return seen["expand"]
    few, many = cost(2), cost(80)
    assert few == many and 0 < many <= 2 * MACHINE   # a search reads the class for the project and for its owner


def test_the_deepest_machine_path_still_classes_a_file_the_stricter_of_it_and_the_glob_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("BRAIN_HOME", str(tmp_path))

    def cls(**machine) -> tuple[str, str]:
        store = _brain(tmp_path, monkeypatch, 1, **machine)
        return jsonld.store_class(config.load(tmp_path), store, "")
    wide = ("sealed", "$BRAIN_HOME")
    assert cls()[0] == "public"
    assert cls(wide=wide)[0] == "sealed"
    assert cls(wide=wide, deep=("private", "$BRAIN_HOME/notes/graph"))[0] == "private"   # the deepest path wins
    got, why = cls(wide=("private", "$BRAIN_HOME"), one=("secret", "$BRAIN_HOME/notes/graph/nodes/work.yaml"))
    assert got == "secret" and "notes/graph/nodes/work.yaml is in the store one (secret)" in why   # a path that is
    # one file; two stores of one path: the first declared, as before
    assert cls(one=("sealed", "$BRAIN_HOME"), two=("secret", "$BRAIN_HOME"))[0] == "sealed"


def test_a_store_reached_by_a_link_is_classed_where_its_files_are(tmp_path, monkeypatch):
    monkeypatch.setenv("BRAIN_HOME", str(tmp_path / "home"))
    real = _brain(tmp_path / "brain", monkeypatch, 1)
    kept = tmp_path / "home" / "kept.yaml"
    kept.parent.mkdir()
    kept.write_text("[]\n", encoding="utf-8")
    try:
        (real / "nodes" / "linked.yaml").symlink_to(kept)
    except OSError:
        pytest.skip("this machine makes no symbolic link")
    _brain(tmp_path / "brain", monkeypatch, 1, sealed_home=("sealed", "$BRAIN_HOME"))
    assert jsonld.store_class(config.load(tmp_path / "brain"), real, "")[0] == "sealed"
