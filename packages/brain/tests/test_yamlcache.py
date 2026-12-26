"""brain.yamlcache (wi-brain-perf-budgets): the YAML memo goes to disk (<BRAIN_HOME>/cache/yaml) only for a file of
class private or below, its class read as brain.jsonld reads a store's (globs, machine paths, the projects' floors),
a worktree classed as its main checkout; anything that cannot be read keeps the file in memory (fail closed)."""

import json
import os
from pathlib import Path

import pytest

from brain import cli, config, jsonld, paths, yamlcache

SCHEMA = ("node_types: [WorkItem]\nedge_types: [depends_on]\nstatuses: [todo, doing, done]\n")


def _store(repo: Path, word: str) -> Path:
    s = repo / "notes" / "graph"
    (s / "nodes").mkdir(parents=True)
    (s / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (s / "edges.yaml").write_text("", encoding="utf-8")
    (s / "nodes" / "work.yaml").write_text(f"- {{id: wi-{word}, type: WorkItem, status: todo, title: {word}}}\n",
                                           encoding="utf-8")
    return s


def _git(repo: Path) -> Path:
    (repo / ".git").mkdir(parents=True)
    return repo


@pytest.fixture
def world(tmp_path, monkeypatch):
    """The config's repo (records/ddr confidential, a sealed ~/vault), its worktree, a plain project (lab) and a
    project under a confidential floor (clinic)."""
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    brain = _git(tmp_path / "brain")
    (brain / "records" / "ddr").mkdir(parents=True)
    (brain / "records" / "ddr" / "d.yaml").write_text("why: confidential-main-word\n", encoding="utf-8")
    cfg = brain / "config.json"
    cfg.write_text(json.dumps({"v": 1, "identity": {"owner": "Ada", "kind": "person"}, "classes": {"stores": {
        "ddr": {"class": "confidential", "paths": ["records/ddr/**"]},
        "vault": {"class": "sealed", "paths": ["~/vault"]},
        "repo": {"class": "private", "paths": ["**"]}}}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    wt = tmp_path / "wt"
    (wt / "records" / "ddr").mkdir(parents=True)
    (brain / ".git" / "worktrees" / "wt").mkdir(parents=True)
    (wt / ".git").write_text(f"gitdir: {(brain / '.git' / 'worktrees' / 'wt').as_posix()}\n", encoding="utf-8")
    (wt / "records" / "ddr" / "d.yaml").write_text("why: confidential-worktree-word\n", encoding="utf-8")
    lab, clinic = _git(tmp_path / "lab"), _git(tmp_path / "clinic")
    _store(lab, "plainword")
    _store(clinic, "clinicword")
    (home / "vault").mkdir(parents=True)
    (home / "vault" / "v.yaml").write_text("x: sealed-vault-word\n", encoding="utf-8")
    reg = tmp_path / "reg" / "projects.yaml"
    reg.parent.mkdir()
    reg.write_text(f"lab: {{root: {lab.as_posix()}}}\n"
                   f"clinic: {{root: {clinic.as_posix()}, classes: {{floor: confidential}}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    yamlcache._REPOS.clear()
    return {"brain": brain, "wt": wt, "lab": lab, "clinic": clinic, "home": home, "tmp": tmp_path}


def test_only_a_private_file_may_go_to_disk(world):
    allow = yamlcache.gate(None)
    assert allow(str(world["lab"] / "notes" / "graph" / "nodes" / "work.yaml"))
    assert allow(str(world["brain"] / "projects.yaml"))                     # the repo's catch-all: private
    assert not allow(str(world["brain"] / "records" / "ddr" / "d.yaml"))    # confidential by its glob
    assert not allow(str(world["wt"] / "records" / "ddr" / "d.yaml"))       # its worktree: classed as the main
    assert not allow(str(world["clinic"] / "notes" / "graph" / "nodes" / "work.yaml"))   # its project's floor
    assert not allow(str(world["home"] / "vault" / "v.yaml"))               # a sealed machine path
    loose = world["tmp"] / "loose.yaml"
    loose.write_text("a: 1\n", encoding="utf-8")
    assert allow(str(loose))                                                # no store classes it: private


def test_the_floors_read_on_one_tree_are_brain_classes_floors(world):
    from brain import classes, config, scopes
    cfg = config.load(None)
    tree = scopes.load(cfg.root, cfg)
    for name in ("lab", "clinic", "nosuch"):
        assert yamlcache._floor(tree, name) == classes.floor(cfg, name)[0], name
    assert yamlcache.repo_floors(cfg, None) == {str(world["clinic"].resolve()): "confidential"}


def test_building_the_gate_writes_nothing_while_it_reads(world, tmp_path):
    """The gate reads the registry and the scope tree through the memo: those reads never reach the disk before the
    classes are known (no recursion either)."""
    from research_graph import yamlio
    if "allow" not in yamlio.disk_cache.__wrapped__.__code__.co_varnames:
        pytest.skip("a research_graph older than this engine (the pinned one): no gated disk cache")
    yamlio.clear()
    calls = []
    gate = yamlcache.gate(None)

    def counted(path):
        calls.append(path)
        return gate(path)
    with yamlio.disk_cache(tmp_path / "cache", counted):
        yamlio.load(world["lab"] / "notes" / "graph" / "nodes" / "work.yaml")
    assert len([c for c in calls if c.endswith("projects.yaml")]) <= 1 and len(calls) <= 5


def test_it_fails_closed(world, monkeypatch, tmp_path):
    lab = str(world["lab"] / "notes" / "graph" / "nodes" / "work.yaml")
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(bad))
    assert not yamlcache.gate(None)(lab)                                    # config.json unreadable
    monkeypatch.setenv("BRAIN_CONFIG", str(world["brain"] / "config.json"))
    reg = tmp_path / "broken.yaml"
    reg.write_text("lab: [unclosed\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    assert not yamlcache.gate(None)(lab)                                    # the registry unreadable
    assert yamlcache._rank("tenant:acme") == yamlcache._rank("confidential")
    assert yamlcache._rank("a-class-of-tomorrow") > yamlcache._rank("secret")   # unknown: past the strictest


def _cache_bytes() -> bytes:
    folder = paths.brain_home() / "cache" / "yaml"
    return b"".join(e.read_bytes() for e in folder.iterdir() if e.is_file()) if folder.is_dir() else b""


def test_a_command_leaves_a_floored_store_out_of_the_cache_and_keeps_a_private_one(world, monkeypatch):
    from research_graph import yamlio
    if "allow" not in yamlio.disk_cache.__wrapped__.__code__.co_varnames:
        pytest.skip("a research_graph older than this engine (the pinned one): no gated disk cache")
    monkeypatch.delenv(yamlio.CACHE_ENV, raising=False)
    yamlio.clear()
    assert cli.main(["--root", str(world["clinic"]), "items"]) == 0
    assert cli.main(["--root", str(world["lab"]), "items"]) == 0
    data = _cache_bytes()
    assert b"clinicword" not in data and b"plainword" in data


def test_a_disk_block_with_the_gate_writes_no_confidential_word(world, tmp_path):
    from research_graph import yamlio
    if "allow" not in yamlio.disk_cache.__wrapped__.__code__.co_varnames:
        pytest.skip("a research_graph older than this engine (the pinned one): no gated disk cache")
    yamlio.clear()
    cache = tmp_path / "cache"
    files = [world["brain"] / "records" / "ddr" / "d.yaml", world["wt"] / "records" / "ddr" / "d.yaml",
             world["home"] / "vault" / "v.yaml", world["lab"] / "notes" / "graph" / "nodes" / "work.yaml"]
    with yamlio.disk_cache(cache, yamlcache.gate(None)):
        for f in files:
            yamlio.load(f)
    data = b"".join(e.read_bytes() for e in cache.iterdir() if e.is_file())
    assert len(list(cache.glob("*.pkl"))) == 1 and b"plainword" in data
    for word in (b"confidential-main-word", b"confidential-worktree-word", b"sealed-vault-word"):
        assert word not in data


def test_a_section_of_the_owners_dossier_has_its_own_class_in_the_cache_and_in_a_view(world):
    """Its floor (clinic), or the stricter class its file declares (time): the repo's catch-all store is private."""
    folder = world["brain"] / "notes" / "owner" / "dossier"
    folder.mkdir(parents=True)
    for sid, more in (("home", ""), ("clinic", ""), ("time", "class: confidential\n")):
        (folder / f"{sid}.yaml").write_text(
            f"v: 1\nsection: {sid}\n{more}lines:\n  - {{text: an invented fact}}\n", encoding="utf-8")
    allow, declared = yamlcache.gate(None), jsonld.Declared(config.load(world["brain"]))
    for sid, cls in (("home", "private"), ("clinic", "confidential"), ("time", "confidential")):
        assert allow(str(folder / f"{sid}.yaml")) is (cls == "private")
        assert declared.store_of(folder / f"{sid}.yaml")[1].cls == cls


# --- a registered project whose root is no git checkout (wi-brain-sealed-caches-without-git) ---

@pytest.fixture
def bare(world):
    """A sealed project in no git checkout (journal), with a store outside its root and a checkout inside it, a worktree
    of that checkout elsewhere, and a project with no floor in a folder whose name only starts alike (journal-notes)."""
    root, away, linked, beside = (world["tmp"] / n for n in ("journal", "away", "linked", "journal-notes"))
    stores = {"own": _store(root, "sealedroot"), "away": _store(away, "sealedaway"),
              "nested": _store(_git(root / "nested"), "sealednested"), "linked": _store(linked, "sealedlinked"),
              "beside": _store(beside, "besideword")}
    gitdir = root / "nested" / ".git" / "worktrees" / "linked"
    gitdir.mkdir(parents=True)
    (linked / ".git").write_text(f"gitdir: {gitdir.as_posix()}\n", encoding="utf-8")
    reg = world["tmp"] / "reg" / "projects.yaml"
    reg.write_text(reg.read_text(encoding="utf-8")
                   + f"journal: {{root: {root.as_posix()}, stores: [notes/graph, {stores['away'].as_posix()}], "
                     "classes: {floor: sealed}}\n"
                   + f"beside: {{root: {beside.as_posix()}}}\n", encoding="utf-8")
    return {**world, "root": root, "beside": beside, "files": {k: s / "nodes" / "work.yaml"
                                                               for k, s in stores.items()}}


def test_the_floor_of_a_project_in_no_git_checkout_holds_its_files(bare):
    allow, allow_index = yamlcache.gates(None, bare["tmp"] / "index")
    got = {k: (allow(str(f)), allow_index(str(f))) for k, f in bare["files"].items()}
    assert got == {**dict.fromkeys(("own", "away", "nested", "linked"), (False, False)), "beside": (True, True)}
    assert allow(str(bare["lab"] / "notes" / "graph" / "nodes" / "work.yaml"))   # another project's checkout


def test_a_glob_reads_a_project_in_no_git_checkout_from_its_root(bare):
    """records/ddr/** is confidential in the config's repo and in any checkout: in a project's plain folder too."""
    ddr = bare["beside"] / "records" / "ddr" / "d.yaml"
    ddr.parent.mkdir(parents=True)
    ddr.write_text("why: confidential-beside-word\n", encoding="utf-8")
    allow, allow_index = yamlcache.gates(None, bare["tmp"] / "index")
    assert not allow(str(ddr)) and allow_index(str(ddr))
    # what the verdict depends on is in the fingerprint: the same folder in no registered project is classed otherwise
    reg = bare["tmp"] / "reg" / "projects.yaml"
    reg.write_text("".join(line for line in reg.read_text(encoding="utf-8").splitlines(keepends=True)
                           if not line.startswith("beside:")), encoding="utf-8")
    allow, after = yamlcache.gates(None, bare["tmp"] / "index")
    assert allow(str(ddr)) and after.fingerprint([str(ddr.parent)]) != allow_index.fingerprint([str(ddr.parent)])


def test_the_plain_roots_are_read_for_a_file_in_no_checkout_only(bare):
    """A checkout inside a plain root is read from its own top, and a command whose files are all in checkouts never
    resolves the registry's roots."""
    asked = []

    def plain(folder):
        asked.append(folder)
        return []
    for name in ("nested", "linked", "beside"):
        yamlcache.file_class(bare["files"][name], [], bare["brain"].resolve(), [], {}, {}, plain)
    assert asked == [bare["files"]["beside"].resolve().parent]
    around = bare["tmp"] / "lab" / ".." / "journal-notes"   # a root spelled another way
    assert yamlcache._plain_roots([around])(asked[0]) == [bare["beside"].resolve()]


def test_a_worktree_of_a_repo_under_a_sealed_machine_path_is_sealed_with_it(world):
    """wi-brain-cache-worktree-of-sealed-path: a machine path that holds the main checkout, or names one file of it,
    classes the same file in a worktree elsewhere, as brain.jsonld reads it; the deepest path decides in each place.
    A worktree that is itself under the sealed path is sealed, its main checkout elsewhere is not."""
    cfg = world["brain"] / "config.json"
    data = json.loads(cfg.read_text(encoding="utf-8"))
    data["classes"]["stores"] = {"open": {"class": "private", "paths": ["~/vault/repo/open"]},
                                 "tui": {"class": "sealed", "paths": ["~/plain/tui.yaml"]},
                                 **data["classes"]["stores"]}
    cfg.write_text(json.dumps(data), encoding="utf-8")
    got = {}
    for name, main, wt in (("sealed", world["home"] / "vault" / "repo", world["tmp"] / "wt-sealed"),
                           ("plain", world["home"] / "plain", world["tmp"] / "wt-plain"),
                           ("inside", world["tmp"] / "main", world["home"] / "vault" / "wt")):
        gitdir = main / ".git" / "worktrees" / name
        gitdir.mkdir(parents=True)
        for top in (main, wt):
            for rel in ("notes/x.yaml", "open/x.yaml", "tui.yaml"):
                (top / rel).parent.mkdir(parents=True, exist_ok=True)
                (top / rel).write_text("a: 1\n", encoding="utf-8")
        (wt / ".git").write_text(f"gitdir: {gitdir.as_posix()}\n", encoding="utf-8")
        allow = yamlcache.gate(None)
        for rel in ("notes/x.yaml", "open/x.yaml", "tui.yaml"):
            got[name, rel] = allow(str(main / rel)), allow(str(wt / rel))
    assert got == {("sealed", "notes/x.yaml"): (False, False), ("sealed", "open/x.yaml"): (True, True),
                   ("sealed", "tui.yaml"): (False, False), ("plain", "notes/x.yaml"): (True, True),
                   ("plain", "open/x.yaml"): (True, True), ("plain", "tui.yaml"): (False, False),
                   **{("inside", rel): (True, False) for rel in ("notes/x.yaml", "open/x.yaml", "tui.yaml")}}


def _worktree(gitdir: Path, wt: Path) -> Path:
    gitdir.mkdir(parents=True)
    wt.mkdir(parents=True)
    (wt / ".git").write_text(f"gitdir: {gitdir.as_posix()}\n", encoding="utf-8")
    return wt


def test_a_worktree_of_a_repo_nested_in_the_configs_is_classed_by_the_configs_globs(world):
    """records/ddr/** of the config names a repository nested there; its worktree elsewhere holds the same files."""
    nested = _git(world["brain"] / "records" / "ddr" / "nested")
    wt = _worktree(nested / ".git" / "worktrees" / "far", world["tmp"] / "far")
    for top in (nested, wt):
        (top / "x.yaml").write_text("a: 1\n", encoding="utf-8")
    beside = _git(world["brain"] / "open" / "nested")
    wt2 = _worktree(beside / ".git" / "worktrees" / "near", world["tmp"] / "near")
    (wt2 / "x.yaml").write_text("a: 1\n", encoding="utf-8")
    allow = yamlcache.gate(None)
    assert [allow(str(f / "x.yaml")) for f in (nested, wt, wt2)] == [False, False, True]


def test_a_bare_repositorys_floor_holds_its_worktrees_and_no_other_folder_beside_it(world):
    """Its worktrees were keyed on the folder that holds it: a sealed project there took both caches from each project
    under the same folder."""
    code = world["tmp"] / "code"
    one, two = (_worktree(code / "sealed.git" / "worktrees" / n, code / n) for n in ("one", "two"))
    other = _git(code / "other")
    reg = world["tmp"] / "reg" / "projects.yaml"
    reg.write_text(reg.read_text(encoding="utf-8") + f"one: {{root: {one.as_posix()}, classes: {{floor: sealed}}}}\n"
                   f"other: {{root: {other.as_posix()}}}\n", encoding="utf-8")
    for top in (one, two, other):
        (top / "x.yaml").write_text("a: 1\n", encoding="utf-8")
    allow = yamlcache.gate(None)
    assert [allow(str(top / "x.yaml")) for top in (one, two, other)] == [False, False, True]


@pytest.mark.parametrize("order", [("confidential", "sealed"), ("sealed", "confidential")])
def test_the_strictest_of_several_floors_over_one_place_wins(world, order):
    """Two projects of one repo, and a floor around another: whatever their order in the registry."""
    shared = _git(world["tmp"] / "shared")
    inner = _git(shared / "inner")
    reg = world["tmp"] / "reg" / "projects.yaml"
    reg.write_text("".join(f"p{i}: {{root: {(shared / f'p{i}').as_posix()}, classes: {{floor: {c}}}}}\n"
                           for i, c in enumerate(order))
                   + f"in: {{root: {inner.as_posix()}, classes: {{floor: private}}}}\n", encoding="utf-8")
    for i in (0, 1):
        (shared / f"p{i}").mkdir()
    _, allow_index = yamlcache.gates(None, world["tmp"] / "index")
    assert not allow_index(str(shared / "p0" / "x.yaml")) and not allow_index(str(inner / "x.yaml"))


def test_a_glob_reads_nested_plain_roots_from_each(world):
    """Two projects in no checkout, one inside the other: a glob is read from either root, whatever their order."""
    outer, inner = world["tmp"] / "plain", world["tmp"] / "plain" / "in"
    ddr = {top: top / "records" / "ddr" / "d.yaml" for top in (outer, inner)}
    for f in ddr.values():
        f.parent.mkdir(parents=True)
        f.write_text("a: 1\n", encoding="utf-8")
    reg = world["tmp"] / "reg" / "projects.yaml"
    for order in ((outer, inner), (inner, outer)):
        reg.write_text("".join(f"p{i}: {{root: {r.as_posix()}}}\n" for i, r in enumerate(order)), encoding="utf-8")
        allow = yamlcache.gate(None)
        assert [allow(str(f)) for f in ddr.values()] == [False, False] and allow(str(inner / "x.yaml"))


def _cached(folder: str) -> bytes:
    return b"".join(e.read_bytes() for e in (paths.brain_home() / "cache" / folder).iterdir() if e.is_file())


def test_a_command_leaves_no_sealed_title_of_a_project_in_no_git_checkout(bare, monkeypatch, capsys):
    """Neither cache holds it, and what an engine that missed the floor wrote goes when the store is read again."""
    from research_graph import yamlio
    if "allow" not in yamlio.disk_cache.__wrapped__.__code__.co_varnames:
        pytest.skip("a research_graph older than this engine (the pinned one): no gated disk cache")
    monkeypatch.delenv(yamlio.CACHE_ENV, raising=False)
    for f in (bare["root"], *bare["root"].rglob("*")):
        os.utime(f, (1_700_000_000, 1_700_000_000))   # old: a source written just now is never snapshotted
    with monkeypatch.context() as before:
        before.setattr(yamlcache, "file_class", lambda *a, **k: "private")
        before.setattr(yamlcache, "RULES", 1, raising=False)
        yamlio.clear()
        assert cli.main(["--root", str(bare["root"]), "items"]) == 0
    assert b"sealedroot" in _cached("yaml") and b"sealedroot" in _cached("index")
    yamlio.clear()
    assert cli.main(["--root", str(bare["root"]), "items"]) == 0
    assert "sealedroot" in capsys.readouterr().out
    assert b"sealedroot" not in _cached("yaml") and b"sealedroot" not in _cached("index")
