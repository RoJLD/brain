"""A command run in a linked worktree of a registered checkout reads the stores of that checkout's projects in the
worktree, at its commit (brain.projects.seen_from, wi-brain-worktree-crossstore-read): the stores an edge names
(brain.crossstore), the registry of modules another store keeps (brain.modules, brain.modulemap) and the class of a
file there (brain.jsonld). The one writer of the views runs in such a worktree at origin's tip while the main checkout
lags: an edge to an id only the worktree's own stores hold no longer keeps a store from loading, and a status changed
on the tip is the one the board shows. Run with the real research_graph engine and real git worktrees."""

from __future__ import annotations

import json

import pytest
from conftest import BRAIN, git_init, run_git
from test_shared_root_projects import PROG, _root

from brain import cli, crossstore, jsonld, modulemap, modules, partial, paths, projects

OLD = "- {id: wi-lab-old, type: WorkItem, status: todo, title: Open on the main checkout}\n"
NEW = "- {id: wi-lab-new, type: WorkItem, status: todo, title: Landed after the main checkout was pulled}\n"
TO_OLD = "- {from: wi-prog-first, to: wi-lab-old, type: depends_on}\n"
TO_NEW = "- {from: wi-prog-first, to: wi-lab-new, type: depends_on}\n"
TO_ABSENT = "- {from: wi-prog-first, to: wi-other-step, type: depends_on}\n"
EXT = "- {id: wi-ext-step, type: WorkItem, status: todo, title: Kept in a store the worktree lacks}\n"
TO_EXT = "- {from: wi-prog-first, to: wi-ext-step, type: depends_on}\n"


def _registry(tmp_path, monkeypatch, root, *, absent: bool = False, extra: str = ""):
    """The registry outside the repo, as the owner's brain is found ($BRAIN_PROJECTS, $BRAIN_PERSONAL): lab and prog
    at the main checkout's absolute root, other (with ``absent``) at a root not on this machine."""
    reg = tmp_path / "brain" / "projects.yaml"
    reg.parent.mkdir(exist_ok=True)
    reg.write_text(f"lab:\n  root: {root.as_posix()}\n  title: the lab\nprog:\n  root: {root.as_posix()}\n{PROG}"
                   + (f"other:\n  root: {(tmp_path / 'other').as_posix()}\n" if absent else "") + extra,
                   encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    return reg


def _ahead(tmp_path, monkeypatch, make_repo, files: dict, *, absent: bool = False):
    """lab and prog at one root, committed on main (the main checkout, where wi-lab-old is open and prog's first step
    depends on it), then a worktree on a branch one commit ahead with ``files``: the main checkout lags behind it, as
    it does when the writer runs at origin's tip."""
    root = _root(tmp_path)
    (root / "notes" / "graph" / "nodes" / "wi-lab-old.yaml").write_text(OLD, encoding="utf-8")
    (root / "prog" / "graph" / "edges" / "old.yaml").write_text(TO_OLD, encoding="utf-8")
    git_init(root)
    make_repo.commit(root, msg="init")
    _registry(tmp_path, monkeypatch, root, absent=absent)
    wt = tmp_path / "wt"
    run_git(root, "worktree", "add", "-q", "-b", "chore/views", str(wt))
    make_repo.commit(wt, files, msg="ahead")
    return root, wt


def test_on_a_partial_machine_an_id_only_the_worktree_holds_is_no_failure(tmp_path, monkeypatch, make_repo, capsys):
    root, wt = _ahead(tmp_path, monkeypatch, make_repo,
                      {"notes/graph/nodes/wi-lab-new.yaml": NEW, "prog/graph/edges/new.yaml": TO_NEW + TO_ABSENT},
                      absent=True)
    store = wt / "prog" / "graph"
    rep = partial.load(wt, store)
    assert rep.unknown == ["wi-other-step"] and rep.only_absent   # wi-lab-new is read in the worktree's lab store
    assert cli.main(["--root", str(wt), "sync", "--offline"]) == 0
    out = capsys.readouterr().out
    assert ("prog/graph: its graph does not load here: 1 edge(s) name 1 id(s) of the project(s) not on this machine "
            "(other: wi-other-step): its views are left as they are, not a failure") in out
    assert "wi-lab-new" not in out
    assert cli.main(["--root", str(wt), "check"]) == 0
    out = capsys.readouterr().out
    assert "not on this machine: 1 edge(s) name 1 id(s) of the project(s) not on this machine (other: " in out
    assert "unknown target 'wi-lab-new'" not in out
    # the one writer, whose check is the default branch's (strict): it passes there too
    assert cli.main(["--root", str(wt), "views", "--write", "--offline", "--no-audit"]) == 0
    cap = capsys.readouterr()
    assert "views: 0 project(s) failed" in cap.out and "unknown target 'wi-lab-new'" not in cap.out + cap.err


def test_the_worktree_reads_the_other_stores_of_its_checkout_at_its_commit(tmp_path, monkeypatch, make_repo, capsys):
    done = OLD.replace("status: todo", "status: done")
    root, wt = _ahead(tmp_path, monkeypatch, make_repo,
                      {"notes/graph/nodes/wi-lab-new.yaml": NEW, "notes/graph/nodes/wi-lab-old.yaml": done,
                       "prog/graph/edges/new.yaml": TO_NEW})
    store = wt / "prog" / "graph"
    want = ["--foreign-store", f"lab:notes/graph={wt / 'notes' / 'graph'}"]
    for at in (wt, root, None):   # keyed on the store's checkout: the root a command passes may be another
        assert crossstore.engine_args(at, store) == want
    assert all(s.is_relative_to(wt) for _, s in crossstore._others(wt, store))   # none of the main checkout's
    ids = crossstore.registry_ids(wt, store)
    assert ids["wi-lab-new"] == "lab:notes/graph" and "wi-prog-first" not in ids   # never its own main copy's ids
    assert crossstore.foreign_nodes(wt, store)["wi-lab-old"]["status"] == "done"   # the tip's status, not main's
    assert cli.main(["--root", str(wt), "sync", "--offline"]) == 0
    board = (wt / "prog" / "kanban_graph.md").read_text(encoding="utf-8")
    assert "blocked by wi-lab-new (lab:notes/graph) [todo]" in board
    assert "wi-lab-old" not in board   # done on the tip: no blocker any more
    assert "wi-lab-new" not in (root / "prog" / "kanban_graph.md").read_text(encoding="utf-8")   # main untouched
    # the main checkout still reads its own stores, as it always did
    assert crossstore.engine_args(root, root / "prog" / "graph") == [
        "--foreign-store", f"lab:notes/graph={root / 'notes' / 'graph'}"]


def test_seen_from_is_load_outside_a_linked_worktree(tmp_path, monkeypatch, make_repo):
    root, wt = _ahead(tmp_path, monkeypatch, make_repo, {"notes/graph/nodes/wi-lab-new.yaml": NEW}, absent=True)

    def layout(reg):
        return {n: (p.root, list(p.stores), p.journal, p.decisions) for n, p in reg.items()}

    assert paths.worktree_top(wt / "prog" / "graph") == wt.resolve() and paths.worktree_top(root) is None
    assert paths.worktree_top(tmp_path / "nowhere") is None
    for where in (root, root / "prog" / "graph", None, tmp_path / "nowhere"):
        assert layout(projects.seen_from(root, where)) == layout(projects.load(root))
    assert layout(projects.seen_from(None)) == layout(projects.load(None))
    seen = projects.seen_from(root, wt / "prog" / "graph")   # keyed on the store's checkout: root may be main's
    assert list(seen) == ["lab", "prog", "other"]   # the registry's order, every project kept
    assert seen["lab"].root == wt and projects.stores_of(seen["lab"]) == [wt / "notes" / "graph"]
    assert seen["prog"].stores == [wt / "prog" / "graph"] and seen["prog"].journal == wt / "prog" / "journal.md"
    loaded = projects.load(root)
    assert seen["prog"].shares_root_with == "lab" and seen["prog"].registry_dir == loaded["prog"].registry_dir
    assert seen["other"].root == loaded["other"].root   # not a project of this checkout
    assert layout(projects.seen_from(wt)) == layout(seen)


def test_seen_from_moves_a_project_registered_in_a_folder_of_the_checkout(tmp_path, monkeypatch, make_repo):
    root, wt = _ahead(tmp_path, monkeypatch, make_repo, {})
    make_repo.commit(root, {"cell/notes/journal.md": "# Journal\n"}, msg="cell")
    run_git(wt, "merge", "-q", "main")
    nested = make_repo("lab/vendored", {"README.md": "a repo of its own inside the checkout\n"})
    (root / "kept").mkdir()   # untracked: the main checkout's alone
    make_repo.commit(wt, {"fresh/notes/journal.md": "# Journal\n"}, msg="fresh")   # on the tip alone
    _registry(tmp_path, monkeypatch, root, extra="".join(f"{n}:\n  root: {(root / n).as_posix()}\n"
                                                         for n in ("cell", "vendored", "kept", "fresh")))
    seen = projects.seen_from(wt)
    assert seen["cell"].root == wt / "cell" and seen["lab"].root == wt
    assert seen["fresh"].root == wt / "fresh"   # a folder the main checkout lacks yet
    assert seen["vendored"].root == nested.resolve()   # its own repo: never moved into the worktree
    assert seen["kept"].root == (root / "kept").resolve()   # a folder the worktree lacks: left where it is


def test_a_worktree_of_another_repo_moves_nothing(tmp_path, monkeypatch, make_repo):
    root, _ = _ahead(tmp_path, monkeypatch, make_repo, {})
    eng = make_repo("eng", {"README.md": "engine\n"})
    other_wt = tmp_path / "eng-wt"
    run_git(eng, "worktree", "add", "-q", "-b", "x", str(other_wt))
    assert {n: p.root for n, p in projects.seen_from(other_wt).items()} == {
        n: p.root for n, p in projects.load(other_wt).items()}


def test_the_registry_of_modules_another_store_keeps_is_read_in_the_worktree(tmp_path, monkeypatch, make_repo):
    root, wt = _ahead(tmp_path, monkeypatch, make_repo, {})
    (root / "prog" / "graph" / "modules.yaml").write_text("modules: []\n", encoding="utf-8")
    data = json.loads(BRAIN.read_text(encoding="utf-8"))
    data["modules"] = {"store": "prog"}
    (root / "config.json").write_text(json.dumps(data), encoding="utf-8")
    (root / "rules.md").write_text((BRAIN.parent / "rules.md").read_text(encoding="utf-8"), encoding="utf-8")
    make_repo.commit(root, msg="modules")
    monkeypatch.setenv("BRAIN_CONFIG", str(root / "config.json"))   # found in the main checkout, as the pointer does
    run_git(wt, "merge", "-q", "main")
    lab_store, prog_store = wt / "notes" / "graph", wt / "prog" / "graph"
    assert modules.registry_file(lab_store, wt) == prog_store / "modules.yaml"
    assert lab_store in modulemap.readers(prog_store, wt)
    assert modules.registry_file(root / "notes" / "graph", root) == root / "prog" / "graph" / "modules.yaml"


def _config(root, monkeypatch, **extra):
    """config.json in the main checkout, found there from a worktree ($BRAIN_CONFIG, as the machine's pointer)."""
    data = {**json.loads(BRAIN.read_text(encoding="utf-8")), **extra}
    (root / "config.json").write_text(json.dumps(data), encoding="utf-8")
    (root / "rules.md").write_text((BRAIN.parent / "rules.md").read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(root / "config.json"))


@pytest.mark.parametrize("inside", [False, True], ids=["beside", "inside"])
def test_a_file_of_a_worktree_is_classed_as_in_its_main_checkout(tmp_path, monkeypatch, make_repo, inside):
    from brain import config
    root, wt = _ahead(tmp_path, monkeypatch, make_repo, {})
    if inside:   # <repo>/.claude/worktrees/<name>: under config.json's folder, its path there is not the store's
        wt = root / ".claude" / "worktrees" / "x"
        run_git(root, "worktree", "add", "-q", "-b", "inside", str(wt))
    _config(root, monkeypatch, classes={"stores": {"programme": {"class": "confidential", "paths": ["prog/graph/**"]}}})
    cfg = config.load(wt)
    assert jsonld.store_class(cfg, root / "prog" / "graph", "prog")[0] == "confidential"
    cls, why = jsonld.store_class(cfg, wt / "prog" / "graph", "prog")
    assert cls == "confidential", why   # never « in no declared store: private by default »
    # an export from the worktree refuses a store its edges name that is confidential in the main checkout
    (root / "notes" / "graph" / "edges" / "back.yaml").write_text(
        "- {from: wi-lab-old, to: wi-prog-first, type: depends_on}\n", encoding="utf-8")
    make_repo.commit(root, msg="back")
    run_git(wt, "merge", "-q", "main")
    code = cli.main(["--root", str(wt), "--project", "lab", "graph", "export", "--format", "lens",
                     "--out", str(tmp_path / "lab.json")])
    assert code == 2 and not (tmp_path / "lab.json").exists()


@pytest.mark.parametrize("inside", [False, True], ids=["beside", "inside"])
def test_a_worktree_file_never_falls_below_private_by_its_main_checkouts_class(tmp_path, monkeypatch, make_repo,
                                                                                inside):
    from brain import config
    root, wt = _ahead(tmp_path, monkeypatch, make_repo, {})
    if inside:
        wt = root / ".claude" / "worktrees" / "x"
        run_git(root, "worktree", "add", "-q", "-b", "inside", str(wt))
    _config(root, monkeypatch, classes={"stores": {"open": {"class": "public", "paths": ["prog/graph/**"]}}})
    cfg = config.load(wt)
    assert jsonld.store_class(cfg, root / "prog" / "graph", "prog")[0] == "public"
    cls, why = jsonld.store_class(cfg, wt / "prog" / "graph", "prog")
    assert cls == "private" and "in no declared store" in why   # its own place is undeclared, and said
    assert (wt / "prog").as_posix() in why or ".claude/worktrees/x/prog" in why   # the place that decides


def test_a_worktree_that_reads_its_own_config_classes_its_files_there(tmp_path, monkeypatch, make_repo):
    from brain import config
    root, wt = _ahead(tmp_path, monkeypatch, make_repo, {})
    monkeypatch.delenv("BRAIN_CONFIG")   # the normal case: config.json found in the repo acted on
    data = {**json.loads(BRAIN.read_text(encoding="utf-8")),
            "classes": {"stores": {"open": {"class": "public", "paths": ["prog/graph/**"]}}}}
    (wt / "config.json").write_text(json.dumps(data), encoding="utf-8")
    (wt / "rules.md").write_text((BRAIN.parent / "rules.md").read_text(encoding="utf-8"), encoding="utf-8")
    cfg = config.load(wt)
    assert cfg.root.resolve() == wt.resolve()
    cls, why = jsonld.store_class(cfg, wt / "prog" / "graph", "prog")
    assert cls == "public", why   # the main checkout's copy, outside its config's folder, is not a place of it


@pytest.mark.parametrize("inside", [False, True], ids=["beside", "inside"])
def test_a_file_of_another_worktree_is_classed_by_this_worktrees_config(tmp_path, monkeypatch, make_repo, inside):
    from brain import config
    root, wt = _ahead(tmp_path, monkeypatch, make_repo, {})
    other = root / ".claude" / "worktrees" / "b" if inside else tmp_path / "wt-b"
    run_git(root, "worktree", "add", "-q", "-b", "b", str(other))
    monkeypatch.delenv("BRAIN_CONFIG")
    _config(wt, monkeypatch, classes={"stores": {"programme": {"class": "confidential", "paths": ["prog/graph/**"]}}})
    monkeypatch.delenv("BRAIN_CONFIG")   # config.json read in worktree a, the store in worktree b
    cls, why = jsonld.store_class(config.load(wt), other / "prog" / "graph", "prog")
    assert cls == "confidential", why


def _lacking(tmp_path, monkeypatch, make_repo, files: dict | None = None):
    """:func:`_ahead` with a second store of lab, ext/graph, made in the main checkout and left untracked there: the
    worktree lacks it."""
    from research_graph.cli import main as research_graph
    root, wt = _ahead(tmp_path, monkeypatch, make_repo, files or {})
    reg = _registry(tmp_path, monkeypatch, root)
    reg.write_text(reg.read_text(encoding="utf-8").replace("  title: the lab\n",
                                                          "  title: the lab\n  stores: [notes/graph, ext/graph]\n"),
                   encoding="utf-8")
    assert research_graph(["--store", str(root / "ext" / "graph"), "--repo-root", str(root), "init", "--owner",
                           "Ada"]) == 0
    return root, wt


def test_a_store_the_worktree_lacks_is_read_where_it_is(tmp_path, monkeypatch, make_repo):
    root, wt = _lacking(tmp_path, monkeypatch, make_repo)   # untracked: the main checkout's alone
    lab = projects.seen_from(wt)["lab"]
    assert lab.root == wt and lab.stores == [wt / "notes" / "graph", (root / "ext" / "graph").resolve()]
    # the worktree's own config.json classes that store by its twin path there: never below its glob's class
    from brain import config
    monkeypatch.delenv("BRAIN_CONFIG")
    _config(wt, monkeypatch, classes={"stores": {"ext": {"class": "confidential", "paths": ["ext/graph/**"]}}})
    monkeypatch.delenv("BRAIN_CONFIG")
    cls, why = jsonld.store_class(config.load(wt), root / "ext" / "graph", "lab")
    assert cls == "confidential", why


def test_a_store_read_in_the_main_checkout_keeps_the_label_it_has_there(tmp_path, monkeypatch, make_repo):
    root, wt = _lacking(tmp_path, monkeypatch, make_repo, {"prog/graph/edges/ext.yaml": TO_EXT})
    (root / "ext" / "graph" / "nodes" / "wi-ext-step.yaml").write_text(EXT, encoding="utf-8")
    ext = (root / "ext" / "graph").resolve()
    lab = projects.seen_from(wt)["lab"]
    assert crossstore.stores([lab]) == [("lab:notes/graph", wt / "notes" / "graph"), ("lab:ext/graph", ext)]
    assert f"lab:ext/graph={ext}" in crossstore.engine_args(wt, wt / "prog" / "graph")
    assert cli.main(["--root", str(wt), "sync", "--offline"]) == 0
    board = (wt / "prog" / "kanban_graph.md").read_text(encoding="utf-8")
    assert "blocked by wi-ext-step (lab:ext/graph) [todo]" in board   # never the main checkout's absolute path
    assert ext.as_posix() not in board and str(ext) not in board


def test_a_store_the_tip_deleted_is_not_read_from_the_main_checkout(tmp_path, monkeypatch, make_repo):
    root, wt = _lacking(tmp_path, monkeypatch, make_repo)
    make_repo.commit(root, msg="ext")   # tracked in the main checkout
    run_git(wt, "merge", "-q", "main")
    run_git(wt, "rm", "-rq", "ext")
    make_repo.commit(wt, msg="drop ext")   # deleted on the tip, which the main checkout lags behind
    lab = projects.seen_from(wt)["lab"]
    assert lab.stores == [wt / "notes" / "graph", wt / "ext" / "graph"]   # as the tip says: no ext store
    assert [label for label, _ in crossstore.stores([lab])] == ["lab:notes/graph"]


def test_linked_main_names_a_linked_worktrees_checkout_alone(tmp_path, make_repo):
    sup = make_repo("super", {"README.md": "a superproject\n"})
    sub = sup / "x"   # a submodule's layout: a .git file naming a folder under the superproject's .git/modules
    (sup / ".git" / "modules").mkdir()
    run_git(tmp_path, "init", "-q", "--separate-git-dir", str(sup / ".git" / "modules" / "x"), str(sub))
    plain = tmp_path / "plain"
    run_git(tmp_path, "init", "-q", "--separate-git-dir", str(tmp_path / "plain.git"), str(plain))
    for top in (sub, plain):
        assert paths.worktree_top(top) == top.resolve()
        assert paths.main_checkout(top) is not None   # git names a folder; it holds no main checkout's .git folder
        assert paths.linked_main(paths.worktree_top(top)) is None
    wt = tmp_path / "wt"
    run_git(sup, "worktree", "add", "-q", "-b", "w", str(wt))
    assert paths.linked_main(paths.worktree_top(wt)) == sup.resolve()


@pytest.mark.parametrize("where", ["main", "worktree", "elsewhere"])
def test_a_machine_path_classes_a_worktree_of_the_checkout_it_holds(tmp_path, monkeypatch, make_repo, where):
    from brain import config
    root, wt = _ahead(tmp_path, monkeypatch, make_repo, {})
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    sealed = {"classes": {"stores": {"lab-repo": {"class": "sealed", "paths": ["~/lab"]}}}}
    if where == "main":
        _config(root, monkeypatch, **sealed)
    else:   # config.json read in the worktree itself, or in a repo of its own ($BRAIN_CONFIG)
        home = wt if where == "worktree" else make_repo("cfg", {"README.md": "the config's repo\n"})
        _config(home, monkeypatch, **sealed)
        if where == "worktree":
            monkeypatch.delenv("BRAIN_CONFIG")
    cfg = config.load(wt)
    assert jsonld.store_class(cfg, root / "prog" / "graph", "prog")[0] == "sealed"
    cls, why = jsonld.store_class(cfg, wt / "prog" / "graph", "prog")
    assert cls == "sealed", why


def test_an_export_from_a_worktree_leaves_out_a_personal_id_the_tip_alone_holds(tmp_path, monkeypatch, make_repo,
                                                                                 capsys):
    root, wt = _ahead(tmp_path, monkeypatch, make_repo,
                      {"notes/graph/nodes/wi-lab-new.yaml": NEW, "prog/graph/edges/new.yaml": TO_NEW})
    reg = _registry(tmp_path, monkeypatch, root)
    reg.write_text(reg.read_text(encoding="utf-8").replace("  title: the lab\n", "  title: the lab\n  parent: family\n"),
                   encoding="utf-8")
    _config(root, monkeypatch)
    (root / "scopes.yaml").write_text("v: 1\nscopes:\n  personal: {type: sphere, title: Personal}\n"
                                      "  family: {type: folder, title: Family, parent: personal}\n", encoding="utf-8")
    monkeypatch.delenv("BRAIN_SCOPES", raising=False)
    out = tmp_path / "prog.json"
    assert cli.main(["--root", str(wt), "--project", "prog", "graph", "export", "--format", "lens",
                     "--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert "wi-prog-first" in text and "wi-lab-new" not in text and "wi-lab-old" not in text
