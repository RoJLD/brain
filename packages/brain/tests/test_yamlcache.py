"""brain.yamlcache (wi-brain-perf-budgets): the YAML memo goes to disk (<BRAIN_HOME>/cache/yaml) only for a file of
class private or below, its class read as brain.jsonld reads a store's (globs, machine paths, the projects' floors),
a worktree classed as its main checkout; anything that cannot be read keeps the file in memory (fail closed)."""

import json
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
    project under a confidential floor (health)."""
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
    lab, health = _git(tmp_path / "lab"), _git(tmp_path / "health")
    _store(lab, "plainword")
    _store(health, "healthword")
    (home / "vault").mkdir(parents=True)
    (home / "vault" / "v.yaml").write_text("x: sealed-vault-word\n", encoding="utf-8")
    reg = tmp_path / "reg" / "projects.yaml"
    reg.parent.mkdir()
    reg.write_text(f"lab: {{root: {lab.as_posix()}}}\n"
                   f"health: {{root: {health.as_posix()}, classes: {{floor: confidential}}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    yamlcache._REPOS.clear()
    return {"brain": brain, "wt": wt, "lab": lab, "health": health, "home": home, "tmp": tmp_path}


def test_only_a_private_file_may_go_to_disk(world):
    allow = yamlcache.gate(None)
    assert allow(str(world["lab"] / "notes" / "graph" / "nodes" / "work.yaml"))
    assert allow(str(world["brain"] / "projects.yaml"))                     # the repo's catch-all: private
    assert not allow(str(world["brain"] / "records" / "ddr" / "d.yaml"))    # confidential by its glob
    assert not allow(str(world["wt"] / "records" / "ddr" / "d.yaml"))       # its worktree: classed as the main
    assert not allow(str(world["health"] / "notes" / "graph" / "nodes" / "work.yaml"))   # its project's floor
    assert not allow(str(world["home"] / "vault" / "v.yaml"))               # a sealed machine path
    loose = world["tmp"] / "loose.yaml"
    loose.write_text("a: 1\n", encoding="utf-8")
    assert allow(str(loose))                                                # no store classes it: private


def test_the_floors_read_on_one_tree_are_brain_classes_floors(world):
    from brain import classes, config, scopes
    cfg = config.load(None)
    tree = scopes.load(cfg.root, cfg)
    for name in ("lab", "health", "nosuch"):
        assert yamlcache._floor(tree, name) == classes.floor(cfg, name)[0], name
    assert yamlcache.repo_floors(cfg, None) == {str(world["health"].resolve()): "confidential"}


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
    assert cli.main(["--root", str(world["health"]), "items"]) == 0
    assert cli.main(["--root", str(world["lab"]), "items"]) == 0
    data = _cache_bytes()
    assert b"healthword" not in data and b"plainword" in data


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
    """Its floor (health), or the stricter class its file declares (time): the repo's catch-all store is private."""
    folder = world["brain"] / "notes" / "owner" / "dossier"
    folder.mkdir(parents=True)
    for sid, more in (("home", ""), ("health", ""), ("time", "class: confidential\n")):
        (folder / f"{sid}.yaml").write_text(
            f"v: 1\nsection: {sid}\n{more}lines:\n  - {{text: an invented fact}}\n", encoding="utf-8")
    allow, declared = yamlcache.gate(None), jsonld.Declared(config.load(world["brain"]))
    for sid, cls in (("home", "private"), ("health", "confidential"), ("time", "confidential")):
        assert allow(str(folder / f"{sid}.yaml")) is (cls == "private")
        assert declared.store_of(folder / f"{sid}.yaml")[1].cls == cls
