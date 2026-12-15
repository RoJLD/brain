"""The read index (wi-brain-perf-budgets, step 2): a command's run keeps what a read builds (a store's graph, the other
stores' nodes its edges name, a repo's records) in <BRAIN_HOME>/cache/index (research_graph.snapshots), behind the
YAML cache's class gate (brain.yamlcache: private or below); and the gate's class check, cheaper, answers as before."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from brain import cli, crossstore, decisions, paths, records, yamlcache

snapshots = pytest.importorskip("research_graph.snapshots",
                                reason="a research_graph older than this engine (the pinned one): no read index")
from research_graph import yamlio  # noqa: E402

OLD = 1_700_000_000 * 10**9


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.delenv(yamlio.CACHE_ENV, raising=False)
    yamlio.clear()
    snapshots.stats.update(hits=0, misses=0, writes=0, refused=0)
    yamlcache._REPOS.clear()
    yamlcache._DIRS.clear()
    yield
    yamlio.clear()


def _age(*roots: Path) -> None:
    """Every file and folder under ``roots`` dated long ago (a second apart): none is racy."""
    for root in roots:
        for i, (d, dirs, files) in enumerate(os.walk(root)):
            for j, name in enumerate(sorted(files) + sorted(dirs)):
                t = OLD + (i * 1000 + j) * 10**9
                os.utime(os.path.join(d, name), ns=(t, t))


# --- the class check, cheaper: the same answers ---

def _file_class_before(f: Path, declared, cfg_root, machines, floors) -> str:
    """brain.yamlcache.file_class as #447 wrote it: the oracle."""
    from brain import classes
    p = f.resolve()
    top, main = yamlcache.repo_of(p.parent)
    rels = {p.relative_to(base).as_posix() for base in (cfg_root, top) if base is not None and p.is_relative_to(base)}
    found = [s.cls for rel in rels if (s := classes.store_of(declared, rel) if declared else None) is not None]
    holders = [(len(base.parts), cls) for base, cls in machines if base == p or base in p.parents]
    if holders:
        found.append(max(holders)[1])
    if main is not None and str(main) in floors:
        found.append(floors[str(main)])
    return max(found, key=yamlcache._rank, default="private")


def _world(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    brain = tmp_path / "brain"
    (brain / ".git").mkdir(parents=True)
    for rel in ("records/ddr/d.yaml", "records/ar/a.jsonl", "notes/graph/nodes/n.yaml", "memo.yaml"):
        (brain / rel).parent.mkdir(parents=True, exist_ok=True)
        (brain / rel).write_text("x: 1\n", encoding="utf-8")
    for rel in ("vault/v.yaml", "vault/deep/w.yaml", "tui.json", "other/o.yaml"):
        (home / rel).parent.mkdir(parents=True, exist_ok=True)
        (home / rel).write_text("x: 1\n", encoding="utf-8")
    cfg = brain / "config.json"
    cfg.write_text(json.dumps({"v": 1, "identity": {"owner": "Ada", "kind": "person"}, "classes": {"stores": {
        "ddr": {"class": "confidential", "paths": ["records/ddr/**"]},
        "vault": {"class": "sealed", "paths": ["~/vault"]},
        "deep": {"class": "resident", "paths": ["~/vault/deep"]},
        "tui": {"class": "sealed", "paths": ["~/tui.json"]},
        "repo": {"class": "private", "paths": ["**"]}}}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    reg = tmp_path / "reg" / "projects.yaml"
    reg.parent.mkdir()
    reg.write_text("{}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    return brain, home


def test_the_class_check_answers_as_before(tmp_path, monkeypatch):
    from brain import classes, config
    brain, home = _world(tmp_path, monkeypatch)
    cfg = config.load(None)
    declared, problems = classes.stores(cfg)
    assert not problems
    machines = yamlcache.machine_bases(declared)
    cfg_root = Path(cfg.root).resolve()
    memo: dict = {}
    files = [p for root in (brain, home) for p in root.rglob("*") if p.is_file()]
    if os.name == "nt":   # Windows folds case, as pathlib compares
        files.append(Path(str(home / "VAULT" / "v.yaml")))
        files.append(Path(str(brain / "RECORDS" / "ddr" / "d.yaml")))
    got = {str(f): yamlcache.file_class(f, declared, cfg_root, machines, {}, memo) for f in files}
    want = {str(f): _file_class_before(f, declared, cfg_root, machines, {}) for f in files}
    assert got == want
    assert got[str(home / "vault" / "deep" / "w.yaml")] == "resident"   # the deepest machine path
    assert got[str(home / "tui.json")] == "sealed"                     # a machine path that is the file itself
    assert got[str(brain / "records" / "ddr" / "d.yaml")] == "confidential"


def test_rel_is_relative_to(tmp_path):
    base = tmp_path / "a" / "b"
    assert yamlcache._rel(base / "c" / "d.yaml", base) == "c/d.yaml"
    assert yamlcache._rel(base, base) == "."
    assert yamlcache._rel(tmp_path / "a" / "bc" / "d.yaml", base) is None   # a name that only starts alike
    assert yamlcache._rel(tmp_path, base) is None


# --- the snapshots a read keeps ---

def _project(tmp_path, name: str, nodes: str, edges: str) -> tuple[Path, Path]:
    from research_graph.cli import main as research_graph
    root = tmp_path / name
    (root / ".git").mkdir(parents=True)
    store = root / "notes" / "graph"
    assert research_graph(["--store", str(store), "--repo-root", str(root), "init", "--owner", "Ada"]) == 0
    (store / "nodes" / "work.yaml").write_text(nodes, encoding="utf-8")
    (store / "edges" / "work.yaml").write_text(edges, encoding="utf-8")
    return root, store


@pytest.fixture
def two(tmp_path, monkeypatch):
    """home (wi-a depends on parent's wi-s, homeword in a title) and parent (parentword); a floored third project,
    secret (secretword, its floor ``floor``: sealed unless the test says). All their files old: none is racy."""
    home, hstore = _project(tmp_path, "home", "- {id: wi-a, type: WorkItem, status: todo, title: homeword}\n",
                            "- {from: wi-a, to: wi-s, type: depends_on}\n")
    parent, pstore = _project(tmp_path, "parent", "- {id: wi-s, type: WorkItem, status: todo, title: parentword}\n",
                              "")
    secret, sstore = _project(tmp_path, "secret", "- {id: wi-z, type: WorkItem, status: todo, title: secretword}\n",
                              "")
    reg = tmp_path / "reg" / "projects.yaml"
    reg.parent.mkdir()
    reg.write_text(f"home: {{root: {home.as_posix()}}}\nparent: {{root: {parent.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    _age(home, parent, secret)

    def with_secret(floor: str = "sealed"):   # the floored project registered too
        reg.write_text(reg.read_text(encoding="utf-8")
                       + f"secret: {{root: {secret.as_posix()}, classes: {{floor: {floor}}}}}\n", encoding="utf-8")
        _age(reg.parent)
    return {"home": home, "hstore": hstore, "parent": parent, "pstore": pstore, "secret": secret,
            "with_secret": with_secret}


def _index_bytes() -> bytes:
    folder = paths.brain_home() / "cache" / "index"
    return b"".join(e.read_bytes() for e in folder.iterdir() if e.is_file()) if folder.is_dir() else b""


def test_a_command_keeps_a_private_store_s_snapshots_and_reads_them_back(two, capsys):
    assert cli.main(["--root", str(two["home"]), "item", "show", "wi-a", "--json"]) == 0
    first = json.loads(capsys.readouterr().out)
    assert snapshots.stats["writes"] == 2   # the store's graph and the other stores' nodes its edges name
    data = _index_bytes()
    assert b"homeword" in data and b"parentword" in data
    yamlio.clear()
    assert cli.main(["--root", str(two["home"]), "item", "show", "wi-a", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == first
    assert snapshots.stats["hits"] == 2
    assert any(e["id"] == "wi-s" for e in first["out"])


@pytest.mark.parametrize("floor", ["sealed", "resident", "secret"])
def test_a_store_floored_past_confidential_leaves_no_snapshot(two, capsys, floor):
    two["with_secret"](floor)
    assert cli.main(["--root", str(two["secret"]), "items"]) == 0
    assert cli.main(["--root", str(two["secret"]), "items"]) == 0
    assert "wi-z" in capsys.readouterr().out
    assert b"secretword" not in _index_bytes() and snapshots.stats["hits"] == 0


def test_a_confidential_store_is_indexed_in_the_sealed_cache(two, capsys):
    """The owner's answer of 2026-12-15: the read index may hold a confidential store's results, as graphs search does; the YAML
    cache still keeps its files in memory."""
    two["with_secret"]("confidential")
    assert cli.main(["--root", str(two["secret"]), "items"]) == 0
    yamlio.clear()
    assert cli.main(["--root", str(two["secret"]), "items"]) == 0
    assert "wi-z" in capsys.readouterr().out
    assert b"secretword" in _index_bytes() and snapshots.stats["hits"] >= 1
    yaml_folder = paths.brain_home() / "cache" / "yaml"
    yaml_bytes = b"".join(e.read_bytes() for e in yaml_folder.iterdir() if e.is_file()) if yaml_folder.is_dir() else b""
    assert b"secretword" not in yaml_bytes


def test_a_floored_store_in_the_registry_keeps_the_foreign_nodes_in_memory(two, capsys):
    """Which stores hold an id is read from every store of the registry: one of them floored, the result is too."""
    two["with_secret"]()
    for _ in range(2):
        assert cli.main(["--root", str(two["home"]), "item", "show", "wi-a"]) == 0
    assert "parentword" in capsys.readouterr().out
    assert snapshots.stats["refused"] == 2 and snapshots.stats["hits"] == 1   # the home store's own graph: read back
    assert b"secretword" not in _index_bytes()


def test_another_store_s_change_is_seen_through_the_foreign_snapshot(two):
    with snapshots.disk_index(paths.brain_home() / "cache" / "index", yamlcache.gate(two["home"])):
        first = crossstore.foreign_nodes(two["home"], two["hstore"])
        assert first == crossstore._foreign_nodes(two["home"], two["hstore"])
        assert first["wi-s"]["title"] == "parentword"
        f = two["pstore"] / "nodes" / "work.yaml"
        f.write_text("- {id: wi-s, type: WorkItem, status: done, title: parentword}\n", encoding="utf-8")
        t = OLD + 10**15
        os.utime(f, ns=(t, t))
        again = crossstore.foreign_nodes(two["home"], two["hstore"])
    assert again["wi-s"]["status"] == "done" and snapshots.stats["hits"] == 0


def test_a_store_dropped_from_the_registry_changes_the_foreign_key(two, monkeypatch, tmp_path):
    with snapshots.disk_index(paths.brain_home() / "cache" / "index", lambda p: True):
        assert crossstore.foreign_nodes(two["home"], two["hstore"]) is not None
        reg = tmp_path / "reg2.yaml"
        reg.write_text(f"home: {{root: {two['home'].as_posix()}}}\n", encoding="utf-8")
        monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
        assert crossstore.foreign_nodes(two["home"], two["hstore"]) is None
    assert snapshots.stats["hits"] == 0


def _records(root: Path) -> None:
    base = root / records.RECORDS_DIR
    (base / "ddr").mkdir(parents=True, exist_ok=True)
    (base / "sr" / "s1").mkdir(parents=True, exist_ok=True)
    (base / "ar").mkdir(parents=True, exist_ok=True)
    (base / "ddr" / "ddr-a.yaml").write_text("id: ddr-a\nquestion: ddrword\nstatus: pending\n", encoding="utf-8")
    (base / "ddr" / "broken.yaml").write_text("id: [unclosed\n", encoding="utf-8")
    (base / "sr" / "s1" / "sr-a.yaml").write_text("id: sr-a\nsummary: srword\n", encoding="utf-8")
    (base / "ar" / "2026.jsonl").write_text('not json\n{"v": 99, "id": "ar-new"}\n', encoding="utf-8")


def test_records_read_through_their_snapshots_are_the_same(two, tmp_path):
    root = two["home"]
    _records(root)
    _age(root / records.RECORDS_DIR)
    bad0: list = []
    want = records.load(root, bad0)
    for _ in range(2):
        yamlio.clear()
        bad: list = []
        with snapshots.disk_index(tmp_path / "index", lambda p: True):
            got = records.load(root, bad)
        assert got == want and bad == bad0
    assert snapshots.stats["hits"] == 3   # ddr, sr and ar, the second time
    assert all(isinstance(f, Path) for kind in got.values() for f, _ in kind)
    assert all(isinstance(b.where, Path) for b in bad)


def test_the_confidential_ddrs_go_to_the_index_and_not_to_the_yaml_cache(tmp_path, monkeypatch):
    brain, _home = _world(tmp_path, monkeypatch)
    (brain / "records" / "ddr" / "d.yaml").unlink()
    _records(brain)
    _age(brain)
    allow, allow_index = yamlcache.gates(brain, tmp_path / "index")
    for _ in range(2):
        yamlio.clear()
        with yamlio.disk_cache(tmp_path / "yaml", allow), snapshots.disk_index(tmp_path / "index", allow_index):
            got = records.load(brain)
    assert [d["id"] for _, d in got["ddr"]] == ["ddr-a"]
    index = b"".join(e.read_bytes() for e in (tmp_path / "index").iterdir())
    assert b"srword" in index and b"ddrword" in index
    assert snapshots.stats["refused"] == 0 and snapshots.stats["hits"] == 3
    cache = b"".join(e.read_bytes() for e in (tmp_path / "yaml").iterdir() if e.is_file())
    assert b"ddrword" not in cache


def _classes_world(tmp_path, monkeypatch, cache_class: str | None = None):
    """A config whose stores span every class: a file of each, and (``cache_class``) the index folder declared."""
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("BRAIN_HOME", str(home / ".brain"))
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    stores = {}
    files = {}
    for cls in ("public", "private", "confidential", "sealed", "resident", "secret", "tenant:acme"):
        name = cls.replace(":", "-")
        stores[name] = {"class": cls, "paths": [f"{name}/**"]}
        f = repo / name / "x.yaml"
        f.parent.mkdir(parents=True)
        f.write_text(f"word: {name}-word\n", encoding="utf-8")
        files[cls] = f
    if cache_class:
        stores = {"cache": {"class": cache_class, "paths": ["$BRAIN_HOME/cache"]}, **stores}
    stores["repo"] = {"class": "private", "paths": ["**"]}
    cfg = repo / "config.json"
    cfg.write_text(json.dumps({"v": 1, "identity": {"owner": "Ada", "kind": "person"},
                               "classes": {"stores": stores}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    reg = tmp_path / "reg" / "projects.yaml"
    reg.parent.mkdir()
    reg.write_text("{}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    return repo, files, home / ".brain" / "cache" / "index"


def test_the_index_gate_admits_up_to_confidential_and_refuses_each_stricter_class(tmp_path, monkeypatch):
    from brain import classes
    repo, files, index = _classes_world(tmp_path, monkeypatch)
    allow, allow_index = yamlcache.gates(repo, index)
    got = {cls: (allow(str(f)), allow_index(str(f))) for cls, f in files.items()}
    assert got == {"public": (True, True), "private": (True, True), "confidential": (False, True),
                   "sealed": (False, False), "resident": (False, False), "secret": (False, False),
                   "tenant:acme": (False, False)}
    assert not yamlcache._fits("a-class-of-tomorrow", yamlcache.INDEX_CEILING)   # unknown: past the strictest
    assert not yamlcache._fits(None, yamlcache.INDEX_CEILING)                    # a class that cannot be read
    assert yamlcache.folder_class(index, []) == classes.FLOOR == "sealed"   # undeclared: the engine stores' floor


@pytest.mark.parametrize("cache_class, confidential", [("private", False), ("confidential", False),
                                                        ("sealed", True), ("resident", True)])
def test_the_index_holds_confidential_only_in_a_folder_classed_sealed_or_stricter(tmp_path, monkeypatch,
                                                                                    cache_class, confidential):
    repo, files, index = _classes_world(tmp_path, monkeypatch, cache_class)
    _allow, allow_index = yamlcache.gates(repo, index)
    assert allow_index(str(files["confidential"])) is confidential
    assert allow_index(str(files["private"])) and not allow_index(str(files["sealed"]))


def test_the_index_gate_fails_closed(tmp_path, monkeypatch):
    repo, files, index = _classes_world(tmp_path, monkeypatch)
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(bad))
    _allow, allow_index = yamlcache.gates(repo, index)
    assert not allow_index(str(files["private"])) and not allow_index(str(files["confidential"]))


def test_a_refused_ddr_snapshot_reads_only_the_files_holding_the_id(tmp_path, monkeypatch):
    """When the index may not keep the DDRs (here: a sealed DDR store), item show parses the files that hold the id
    alone, never every DDR."""
    from brain import graph, reads
    brain, _home = _world(tmp_path, monkeypatch)
    cfg = brain / "config.json"
    data = json.loads(cfg.read_text(encoding="utf-8"))
    data["classes"]["stores"]["ddr"]["class"] = "sealed"
    cfg.write_text(json.dumps(data), encoding="utf-8")
    (brain / "records" / "ddr" / "d.yaml").unlink()
    _records(brain)
    (brain / "records" / "ddr" / "ddr-b.yaml").write_text("id: ddr-b\nlinks: {items: [wi-a]}\n", encoding="utf-8")
    _age(brain)
    parsed = []
    real = graph.load_yaml_file
    monkeypatch.setattr(graph, "load_yaml_file", lambda f: (parsed.append(Path(f).name), real(f))[1])
    _allow, allow_index = yamlcache.gates(brain, tmp_path / "index")
    with snapshots.disk_index(tmp_path / "index", allow_index):
        rows = reads.ddrs_naming(brain, "wi-a")
    assert [r["id"] for r in rows] == ["ddr-b"] and parsed == ["ddr-b.yaml"]
    assert snapshots.stats["refused"] == 1 and not (tmp_path / "index").exists()


def test_a_new_record_is_seen(two, tmp_path):
    root = two["home"]
    _records(root)
    _age(root / records.RECORDS_DIR)
    with snapshots.disk_index(tmp_path / "index", lambda p: True):
        records.load(root)
        (root / records.RECORDS_DIR / "sr" / "s2").mkdir()
        (root / records.RECORDS_DIR / "sr" / "s2" / "sr-b.yaml").write_text("id: sr-b\n", encoding="utf-8")
        got = records.load(root)
    assert sorted(r["id"] for _, r in got["sr"]) == ["sr-a", "sr-b"]


def test_decisions_load_reads_the_ddrs_alone(two, monkeypatch):
    root = two["home"]
    _records(root)
    seen = []
    real = records._kind_cached
    monkeypatch.setattr(records, "_kind_cached", lambda base, kind: (seen.append(kind), real(base, kind))[1])
    assert [d["id"] for _, d in decisions.load(root)] == ["ddr-a"]
    assert seen == ["ddr"]


def test_ddrs_naming_parses_only_the_files_holding_the_id_and_finds_the_same(two, monkeypatch):
    from brain import graph, reads
    root = two["home"]
    _records(root)
    ddr = root / records.RECORDS_DIR / "ddr"
    (ddr / "ddr-b.yaml").write_text("id: ddr-b\nstatus: answered\nlinks: {items: [wi-a, wi-s]}\n", encoding="utf-8")
    (ddr / "ddr-c.yaml").write_text("id: ddr-c\nstatus: pending\napplied: {in: [wi-a]}\n", encoding="utf-8")
    (ddr / "ddr-d.yaml").write_text("id: ddr-d\nstatus: pending\nquestion: about wi-ab, not wi-a's own\n"
                                    "links: {items: [wi-ab]}\n", encoding="utf-8")
    (ddr / "ddr-e.yaml").write_text("id: ddr-e\nstatus: pending\nlinks: {items: [wi-s]}\n", encoding="utf-8")
    parsed = []
    real = graph.load_yaml_file
    monkeypatch.setattr(graph, "load_yaml_file", lambda f: (parsed.append(Path(f).name), real(f))[1])
    got = reads.ddrs_naming(root, "wi-a")
    want = sorted((reads._ddr_row(d) for _, d in decisions.load(root) if "wi-a" in reads._named(d)),
                  key=lambda r: r["id"])
    assert got == want and [r["id"] for r in got] == ["ddr-b", "ddr-c"]
    parsed.clear()
    reads.ddrs_naming(root, "wi-a")
    assert sorted(parsed) == ["ddr-b.yaml", "ddr-c.yaml", "ddr-d.yaml"]   # ddr-d holds "wi-a" as a substring only


def test_the_gate_s_fingerprint_follows_the_classes_and_the_folders(tmp_path, monkeypatch):
    repo, files, index = _classes_world(tmp_path, monkeypatch)
    folders = [str(files["confidential"].parent)]
    fp1 = yamlcache.gates(repo, index)[1].fingerprint(folders)
    assert fp1 and fp1 == yamlcache.gates(repo, index)[1].fingerprint(folders)          # stable
    assert fp1 != yamlcache.gates(repo, index)[1].fingerprint([str(files["sealed"].parent)])   # another folder
    cfg = Path(os.environ["BRAIN_CONFIG"])
    data = json.loads(cfg.read_text(encoding="utf-8"))
    data["classes"]["stores"]["confidential"]["class"] = "sealed"
    cfg.write_text(json.dumps(data), encoding="utf-8")
    yamlio.clear()
    _allow, allow_index = yamlcache.gates(repo, index)
    assert allow_index.fingerprint(folders) != fp1 and not allow_index(str(files["confidential"]))


def test_a_reclassed_store_s_snapshot_is_refused_and_removed_through_a_command(two, capsys):
    """A confidential floor indexes the store; the floor raised to sealed, the next command refuses it, removes the
    snapshot and reads the files."""
    two["with_secret"]("confidential")
    assert cli.main(["--root", str(two["secret"]), "items"]) == 0
    assert b"secretword" in _index_bytes()
    reg = Path(os.environ["BRAIN_PROJECTS"])
    reg.write_text(reg.read_text(encoding="utf-8").replace("floor: confidential", "floor: sealed"), encoding="utf-8")
    yamlio.clear()
    yamlcache._REPOS.clear()
    assert cli.main(["--root", str(two["secret"]), "items"]) == 0
    assert "wi-z" in capsys.readouterr().out and b"secretword" not in _index_bytes()


def test_a_tenant_class_wins_a_tie_with_a_confidential_one(tmp_path, monkeypatch):
    """A file a confidential glob classes, in a repo whose floor is a tenant's: the tenant's (they rank alike, but a
    tenant's store is sealed to its own recipients), so never on disk."""
    from brain import classes, config
    repo, files, _index = _classes_world(tmp_path, monkeypatch)
    cfg = config.load(None)
    declared, _ = classes.stores(cfg)
    f = files["confidential"]
    main = str(yamlcache.repo_of(f.resolve().parent)[1])
    cls = yamlcache.file_class(f, declared, Path(cfg.root).resolve(), [], {main: "tenant:acme"})
    assert cls == "tenant:acme" and not yamlcache._fits(cls, yamlcache.INDEX_CEILING)
    assert yamlcache.file_class(f, declared, Path(cfg.root).resolve(), [], {}) == "confidential"
