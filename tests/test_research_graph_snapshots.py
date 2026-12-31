"""research_graph.snapshots (wi-brain-perf-budgets, step 2): a store's loaded graph kept across processes, valid while
its files are unchanged, in the split layout (one node file per item) and the unsplit one alike."""

from __future__ import annotations

import os
import pickle
import random
import shutil
import subprocess
import time

import networkx as nx
import pytest

from research_graph import query, snapshots, yamlio
from research_graph.loader import load_store
from research_graph.model import LayeredGraph

SCHEMA = """\
owner: Ada
node_types: [WorkItem, Milestone, ADR]
edge_types: [depends_on, part_of, decided_by]
statuses: [todo, doing, blocked, done, dropped, pending, reached, active]
layers:
  work: [WorkItem, Milestone]
  decisions: [ADR]
"""
OLD = 1_700_000_000 * 10**9   # long before any read: not racy


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.delenv(yamlio.CACHE_ENV, raising=False)
    monkeypatch.delenv("RESEARCH_GRAPH_YAML_MEMO", raising=False)
    yamlio.clear()
    snapshots.stats.update(hits=0, misses=0, writes=0, refused=0)
    yield
    yamlio.clear()


def _age(root) -> None:
    """Every file under ``root`` dated long ago (and a second apart), so none is racy."""
    for i, (d, _dirs, files) in enumerate(os.walk(root)):
        for j, name in enumerate(sorted(files)):
            t = OLD + (i * 1000 + j) * 10**9
            os.utime(os.path.join(d, name), ns=(t, t))


def _store(tmp_path, split: bool = True, n: int = 30):
    """A store of ``n`` items: one node file per item (split) or one work.yaml (unsplit); edges likewise."""
    store = tmp_path / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (store / "edges.yaml").write_text("[]\n", encoding="utf-8")
    nodes = [f"- {{id: wi-{i}, type: WorkItem, status: todo, title: Item {i}, props: {{after: wi-{(i + 1) % n}}}}}\n"
             for i in range(n)]
    nodes.append("- {id: ms-a, type: Milestone, status: pending, title: A milestone}\n")
    nodes.append("- {id: adr-a, type: ADR, status: active, title: A decision}\n")
    edges = [f"- {{from: wi-{i}, to: ms-a, type: part_of}}\n" for i in range(n)]
    edges += [f"- {{from: wi-{i}, to: wi-{i - 1}, type: depends_on}}\n" for i in range(1, n)]
    edges.append("- {from: ms-a, to: adr-a, type: decided_by}\n")
    if split:
        for i, line in enumerate(nodes):
            (store / "nodes" / f"n{i:04d}.yaml").write_text(line, encoding="utf-8")
        for i, line in enumerate(edges):
            (store / "edges" / f"e{i:04d}.yaml").write_text(line, encoding="utf-8")
    else:
        (store / "nodes" / "work.yaml").write_text("".join(nodes), encoding="utf-8")
        (store / "edges" / "work.yaml").write_text("".join(edges), encoding="utf-8")
    _age(store)
    return store


def _same(a: nx.DiGraph, b: nx.DiGraph) -> None:
    assert dict(a.nodes(data=True)) == dict(b.nodes(data=True))
    assert sorted(a.edges(data=True)) == sorted(b.edges(data=True))
    assert a.graph == b.graph
    assert list(a.nodes) == list(b.nodes)   # the order a listing reads them in


def _load(store, folder, allow=lambda p: True):
    with snapshots.disk_index(folder, allow):
        return load_store(store)


@pytest.mark.parametrize("split", [True, False])
def test_a_store_is_read_from_its_snapshot_while_unchanged(tmp_path, split):
    store = _store(tmp_path, split)
    first = _load(store, tmp_path / "index")
    assert snapshots.stats["writes"] == 1 and len(os.listdir(tmp_path / "index")) == 1
    yamlio.clear()
    second = _load(store, tmp_path / "index")
    assert snapshots.stats["hits"] == 1
    assert yamlio.stats == {"hits": 0, "misses": 0}   # no store file was read
    _same(first, second)
    _same(second, load_store(store))
    assert second is not first


def test_a_snapshot_read_is_a_networkx_graph_like_the_loaded_one(tmp_path):
    store = _store(tmp_path)
    _load(store, tmp_path / "index")
    g = _load(store, tmp_path / "index")
    assert snapshots.stats["hits"] == 1
    g.edges["wi-1", "ms-a"]["props"] = {"changed": True}   # one attribute dict in both maps, as networkx keeps it
    assert g.pred["ms-a"]["wi-1"]["props"] == {"changed": True}
    g.add_edge("wi-2", "adr-a", type="decided_by")
    assert "adr-a" in g.succ["wi-2"] and "wi-2" in g.pred["adr-a"] and g.has_edge("wi-2", "adr-a")
    assert nx.descendants(g, "wi-3") >= {"wi-2", "ms-a"}
    again = _load(store, tmp_path / "index")
    assert not again.has_edge("wi-2", "adr-a")   # a caller's change never reaches the snapshot


def _edit(store, how: str) -> None:
    nodes = store / "nodes"
    if how == "edit":            # same file, another text and size
        (nodes / "n0003.yaml").write_text("- {id: wi-3, type: WorkItem, status: doing, title: Item 3 now}\n",
                                          encoding="utf-8")
    elif how == "same-size":     # the same size, a later time
        f = nodes / "n0003.yaml"
        text = f.read_text(encoding="utf-8").replace("todo", "done")
        f.write_text(text, encoding="utf-8")
    elif how == "add":
        (nodes / "n9999.yaml").write_text("- {id: wi-new, type: WorkItem, status: todo, title: New}\n",
                                          encoding="utf-8")
    elif how == "remove":
        (store / "edges" / "e0000.yaml").unlink()
    elif how == "rename":        # the same text under another name: the listing changes
        (nodes / "n0003.yaml").rename(nodes / "n0003b.yaml")
    elif how == "edges":
        (store / "edges" / "e0001.yaml").write_text("- {from: wi-1, to: adr-a, type: decided_by}\n",
                                                    encoding="utf-8")
    elif how == "schema":
        (store / "schema.yaml").write_text(SCHEMA.replace("owner: Ada", "owner: Bea"), encoding="utf-8")
    elif how == "edges-folder":
        shutil.rmtree(store / "edges")
    t = time.time_ns() - 10 * 10**9   # written and settled: not racy, so the new snapshot is written too
    for d, _dirs, files in os.walk(store):
        for name in files:
            f = os.path.join(d, name)
            if os.stat(f).st_mtime_ns > OLD + 10**15:
                os.utime(f, ns=(t, t))


@pytest.mark.parametrize("how", ["edit", "same-size", "add", "remove", "rename", "edges", "schema", "edges-folder"])
def test_a_changed_store_is_loaded_again(tmp_path, how):
    store = _store(tmp_path)
    _load(store, tmp_path / "index")
    _edit(store, how)
    yamlio.clear()
    g = _load(store, tmp_path / "index")
    assert snapshots.stats["misses"] == 2 and snapshots.stats["hits"] == 0
    _same(g, load_store(store))
    yamlio.clear()
    _same(_load(store, tmp_path / "index"), g)   # and the new snapshot is the changed store's
    assert snapshots.stats["hits"] == 1


@pytest.mark.skipif(shutil.which("git") is None, reason="no git")
def test_a_branch_switch_is_seen(tmp_path):
    store = _store(tmp_path)
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}

    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True, env=env)

    git("init", "-q", "-b", "main")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    git("switch", "-q", "-c", "other")
    (store / "nodes" / "n0005.yaml").write_text("- {id: wi-5, type: WorkItem, status: done, title: Item 5}\n",
                                                encoding="utf-8")
    git("commit", "-q", "-am", "done")
    git("switch", "-q", "main")
    _age(store)   # the worst case: the switch back left every file with an old time but one
    main_g = _load(store, tmp_path / "index")
    git("switch", "-q", "other")   # git rewrites the file it changes: a new time
    yamlio.clear()
    time.sleep(0.01)
    other = _load(store, tmp_path / "index")
    assert other.nodes["wi-5"]["status"] == "done" and main_g.nodes["wi-5"]["status"] == "todo"


def test_racy_sources_are_built_but_not_written(tmp_path):
    store = _store(tmp_path)
    (store / "nodes" / "n0001.yaml").write_text("- {id: wi-1, type: WorkItem, status: doing, title: Item 1}\n",
                                                encoding="utf-8")   # written just now
    g = _load(store, tmp_path / "index")
    assert g.nodes["wi-1"]["status"] == "doing"
    assert snapshots.stats["writes"] == 0 and not (tmp_path / "index").exists()


def test_a_refused_source_keeps_the_result_in_memory_and_removes_its_old_snapshot(tmp_path):
    store = _store(tmp_path)
    _load(store, tmp_path / "index")
    assert len(os.listdir(tmp_path / "index")) == 1
    refused = str(store / "nodes" / "n0002.yaml")
    g = _load(store, tmp_path / "index", allow=lambda p: os.path.normcase(p) != os.path.normcase(refused))
    _same(g, load_store(store))
    assert snapshots.stats["refused"] == 1 and os.listdir(tmp_path / "index") == []


def test_an_allow_that_raises_refuses(tmp_path):
    store = _store(tmp_path)

    def boom(path):
        raise RuntimeError("classes unknown")

    _load(store, tmp_path / "index", allow=boom)
    assert snapshots.stats["refused"] == 1 and not (tmp_path / "index").exists()


def test_outside_the_block_or_turned_off_nothing_is_written(tmp_path, monkeypatch):
    store = _store(tmp_path)
    load_store(store)
    assert not snapshots.active()
    monkeypatch.setenv(yamlio.CACHE_ENV, "0")
    _load(store, tmp_path / "index")
    assert not (tmp_path / "index").exists() and snapshots.stats["misses"] == 0


def test_a_snapshot_that_would_run_code_is_refused(tmp_path):
    """A planted file under a snapshot's name, whose pickle names a callable: a miss, the callable never called."""
    store = _store(tmp_path)
    _load(store, tmp_path / "index")
    (entry,) = os.listdir(tmp_path / "index")
    called = tmp_path / "called"

    class Evil:
        def __reduce__(self):
            return (os.mkdir, (str(called),))

    with open(tmp_path / "index" / entry, "wb") as fh:
        pickle.dump(Evil(), fh)
    g = _load(store, tmp_path / "index")
    _same(g, load_store(store))
    assert not called.exists() and snapshots.stats["misses"] == 2


@pytest.mark.parametrize("damage", ["torn", "garbage", "identity", "key"])
def test_a_damaged_or_foreign_snapshot_is_a_miss(tmp_path, damage, monkeypatch):
    store = _store(tmp_path)
    _load(store, tmp_path / "index")
    (entry,) = os.listdir(tmp_path / "index")
    path = tmp_path / "index" / entry
    if damage == "torn":
        path.write_bytes(path.read_bytes()[:100])
    elif damage == "garbage":
        path.write_bytes(b"not a pickle")
    elif damage == "identity":
        monkeypatch.setattr(snapshots, "IDENTITY", snapshots.IDENTITY + " another")
    else:   # the file of another key renamed over this one
        identity, kind, key, stamp, fp, blob = yamlio._unpickle(path.read_bytes())
        path.write_bytes(pickle.dumps((identity, kind, key + "x", stamp, fp, blob)))
    g = _load(store, tmp_path / "index")
    _same(g, load_store(store))
    assert snapshots.stats["hits"] == 0


def test_a_result_the_reader_would_refuse_is_never_written(tmp_path):
    class Opaque:
        pass

    src = tmp_path / "a.yaml"
    src.write_text("x\n", encoding="utf-8")
    _age(tmp_path)
    with snapshots.disk_index(tmp_path / "index", lambda p: True):
        out = snapshots.cached("t", "k", [(str(src), None)], Opaque)
    assert isinstance(out, Opaque) and not (tmp_path / "index").exists()


def test_none_is_a_result_too(tmp_path):
    src = tmp_path / "a.yaml"
    src.write_text("x\n", encoding="utf-8")
    _age(tmp_path)
    calls = []

    def build():
        calls.append(1)

    with snapshots.disk_index(tmp_path / "index", lambda p: True):
        assert snapshots.cached("t", "k", [(str(src), None)], build) is None
        assert snapshots.cached("t", "k", [(str(src), None)], build) is None
    assert calls == [1] and snapshots.stats["hits"] == 1


def test_a_foreign_mapping_is_part_of_the_key(tmp_path):
    store = _store(tmp_path)
    (store / "edges" / "x.yaml").write_text("- {from: wi-1, to: wi-far, type: depends_on}\n", encoding="utf-8")
    _age(store)
    with snapshots.disk_index(tmp_path / "index", lambda p: True):
        a = load_store(store, foreign={"wi-far": {"store": "far", "title": "Far", "status": "todo"}})
        b = load_store(store, foreign={"wi-far": {"store": "far", "title": "Far", "status": "done"}})
        c = load_store(store, foreign={"wi-far": "far", "wi-other": "other"})   # other ids: another snapshot
    assert a.nodes["wi-far"]["status"] == "todo" and b.nodes["wi-far"]["status"] == "done"
    assert c.nodes["wi-far"]["status"] is None and "wi-other" not in c
    assert snapshots.stats["writes"] == 2 and snapshots.stats["hits"] == 1


def test_a_store_that_does_not_load_is_never_written(tmp_path):
    store = _store(tmp_path)
    (store / "edges" / "x.yaml").write_text("- {from: wi-1, to: wi-nowhere, type: depends_on}\n", encoding="utf-8")
    _age(store)
    from research_graph.loader import ValidationError
    with pytest.raises(ValidationError):
        _load(store, tmp_path / "index")
    assert not (tmp_path / "index").exists()


def _random_graph(seed: int) -> nx.DiGraph:
    rnd = random.Random(seed)
    types = ["depends_on", "part_of", "decided_by", "delivers", "produces", "gated_by", "mentions", "documented_in"]
    g = nx.DiGraph()
    ids = [f"wi-{i}" for i in range(25)] + [f"adr-{i}" for i in range(5)]
    for nid in ids:
        props = {"after": " ".join(rnd.sample(ids, 2))} if rnd.random() < 0.4 else {}
        if rnd.random() < 0.1:
            props["note"] = f"about {nid}x and spec-{nid}"   # a substring that is not the token
        g.add_node(nid, type="ADR" if nid.startswith("adr") else "WorkItem", status=rnd.choice(["todo", "done"]),
                   title=f"T {rnd.choice(ids)}", layer="work", props=props)
    for _ in range(60):
        s, d = rnd.sample(ids, 2)
        g.add_edge(s, d, type=rnd.choice(types))
    return g


@pytest.mark.parametrize("seed", range(20))
def test_the_reliance_walks_are_networkx_s(seed):
    g = _random_graph(seed)
    lg = LayeredGraph(g)
    reliance = lg._reliance()
    for nid in g.nodes:
        assert lg._relied_on(nid) == nx.descendants(reliance, nid)
        assert lg._relying_on(nid) == nx.ancestors(reliance, nid)


@pytest.mark.parametrize("seed", range(20))
def test_mentioned_by_is_every_node_naming_it(seed):
    g = _random_graph(seed)
    for nid in g.nodes:
        detail = query.show_item(g, nid)
        linked = {e["id"] for e in detail["out"]} | {e["id"] for e in detail["in"]}
        want = sorted(n for n in g.nodes if n != nid and n not in linked and nid in query.named_ids(g, n))
        assert [b["id"] for b in detail["mentioned_by"]] == want


def test_the_builder_s_code_is_stamped_but_never_asked_about(tmp_path):
    """A module file of the builder (code=) is part of the stamp, so an engine edited in place rebuilds; it is not a
    data source, so the gate never classes it."""
    src = tmp_path / "data" / "a.yaml"
    src.parent.mkdir()
    src.write_text("x\n", encoding="utf-8")
    mod = tmp_path / "engine" / "builder.py"
    mod.parent.mkdir()
    mod.write_text("# v1\n", encoding="utf-8")
    _age(tmp_path)
    asked = []

    def allow(p):
        asked.append(os.path.normcase(p))
        return True

    calls = []
    for _ in range(2):
        with snapshots.disk_index(tmp_path / "index", allow):
            snapshots.cached("t", "k", [(str(src), None)], lambda: calls.append(1) or "built", code=[str(mod)])
    assert calls == [1] and snapshots.stats["hits"] == 1
    assert os.path.normcase(str(mod)) not in asked and os.path.normcase(str(src)) in asked
    mod.write_text("# v2, edited\n", encoding="utf-8")
    t = time.time_ns() - 10 * 10**9
    os.utime(mod, ns=(t, t))
    with snapshots.disk_index(tmp_path / "index", allow):
        snapshots.cached("t", "k", [(str(src), None)], lambda: calls.append(1) or "built", code=[str(mod)])
    assert calls == [1, 1]


def test_a_result_that_cannot_be_encoded_is_used_not_written(tmp_path):
    src = tmp_path / "a.yaml"
    src.write_text("x\n", encoding="utf-8")
    _age(tmp_path)

    def bad(_result):
        raise ValueError("cannot keep it")

    with snapshots.disk_index(tmp_path / "index", lambda p: True):
        assert snapshots.cached("t", "k", [(str(src), None)], lambda: "built", encode=bad) == "built"
    assert not (tmp_path / "index").exists()


class _Gate:
    """A gate with a fingerprint, as brain.yamlcache's: ``verdict`` per call, ``fp`` the fingerprint."""

    def __init__(self, fp="fp-1", verdict=True):
        self.fp, self.verdict, self.asked = fp, verdict, []

    def __call__(self, path):
        self.asked.append(path)
        return self.verdict

    def fingerprint(self, folders):
        return self.fp


def test_a_read_under_the_same_fingerprint_does_not_ask_about_each_file(tmp_path):
    store = _store(tmp_path)
    gate = _Gate()
    _load(store, tmp_path / "index", gate)
    assert len(gate.asked) > 30   # every source file, at the write
    gate.asked.clear()
    _load(store, tmp_path / "index", gate)
    assert gate.asked == [] and snapshots.stats["hits"] == 1


def test_another_fingerprint_asks_again_and_a_refusal_removes_the_snapshot(tmp_path):
    store = _store(tmp_path)
    gate = _Gate()
    _load(store, tmp_path / "index", gate)
    gate.fp, gate.verdict = "fp-2", False   # the classes changed: the store is sealed now
    gate.asked.clear()
    g = _load(store, tmp_path / "index", gate)
    _same(g, load_store(store))
    assert gate.asked and snapshots.stats["refused"] == 1 and os.listdir(tmp_path / "index") == []


def test_another_fingerprint_that_still_allows_is_read_and_takes_the_new_one(tmp_path):
    store = _store(tmp_path)
    gate = _Gate()
    _load(store, tmp_path / "index", gate)
    gate.fp = "fp-2"
    _load(store, tmp_path / "index", gate)
    assert snapshots.stats["hits"] == 1
    gate.asked.clear()
    _load(store, tmp_path / "index", gate)
    assert gate.asked == [] and snapshots.stats["hits"] == 2


def test_a_gate_without_a_fingerprint_is_asked_each_time(tmp_path):
    store = _store(tmp_path)
    asked = []
    _load(store, tmp_path / "index", lambda p: asked.append(p) or True)
    n = len(asked)
    _load(store, tmp_path / "index", lambda p: asked.append(p) or True)
    assert len(asked) == 2 * n and snapshots.stats["hits"] == 1


def test_a_name_turned_into_a_link_changes_the_stamp(tmp_path):
    a = tmp_path / "d" / "a.yaml"
    a.parent.mkdir()
    a.write_text("x\n", encoding="utf-8")
    target = tmp_path / "t.yaml"
    target.write_text("x\n", encoding="utf-8")
    _age(tmp_path)
    before, _ = snapshots.stamp([(str(a.parent), "*.yaml")])
    a.unlink()
    try:
        os.symlink(target, a)
    except (OSError, NotImplementedError):
        pytest.skip("no symbolic links here")
    after, _ = snapshots.stamp([(str(a.parent), "*.yaml")])
    assert before != after


def test_another_store_s_nodes_keep_their_id_alone_in_the_snapshot(tmp_path):
    """The store's sources do not say the other store's class: its node's title, status and type are never written,
    they are put back from ``foreign`` on each read."""
    store = _store(tmp_path)
    (store / "edges" / "x.yaml").write_text("- {from: wi-1, to: wi-far, type: depends_on}\n", encoding="utf-8")
    _age(store)
    far = {"wi-far": {"store": "far:graph", "type": "WorkItem", "title": "farword", "status": "todo"}}
    with snapshots.disk_index(tmp_path / "index", lambda p: True):
        a = load_store(store, foreign=far)
        far2 = {"wi-far": {"store": "far:graph", "type": "WorkItem", "title": "farword2", "status": "done"}}
        b = load_store(store, foreign=far2)   # the same ids: the same snapshot, the new attributes
    data = b"".join((tmp_path / "index" / e).read_bytes() for e in os.listdir(tmp_path / "index"))
    assert b"farword" not in data and b"far:graph" not in data
    assert a.nodes["wi-far"]["title"] == "farword" and b.nodes["wi-far"]["title"] == "farword2"
    assert b.nodes["wi-far"]["status"] == "done" and snapshots.stats["hits"] == 1
    _same(b, load_store(store, foreign=far2))


def test_a_folder_that_does_not_list_for_an_instant_is_not_kept(tmp_path, monkeypatch):
    """Between two listings that worked, one that failed: glob gave an empty folder, and the snapshot kept it."""
    store = _store(tmp_path)
    _age(store)
    want = set(load_store(store).nodes)
    real = os.listdir

    def locked(where="."):
        if os.fspath(where).endswith("nodes"):
            raise PermissionError(13, "locked", str(where))
        return real(where)
    with snapshots.disk_index(tmp_path / "index", lambda p: True):
        with monkeypatch.context() as m:
            m.setattr(os, "listdir", locked)
            assert snapshots.cached("t", "k", [(str(store / "nodes"), "*.yaml")],
                                    lambda: [str(f) for f in snapshots.listing(store / "nodes", "*.yaml")]) == []
        assert len(snapshots.cached("t", "k", [(str(store / "nodes"), "*.yaml")],
                                    lambda: [str(f) for f in snapshots.listing(store / "nodes", "*.yaml")])) > 1
        assert set(load_store(store).nodes) == want


def test_a_folder_that_is_not_there_lists_as_empty(tmp_path):
    before = len(snapshots.missed)
    (tmp_path / "file").write_text("x", encoding="utf-8")
    assert snapshots.listing(tmp_path / "none", "*") == [] == snapshots.listing(tmp_path / "file", "*")
    assert len(snapshots.missed) == before


def test_another_networkx_writes_over_the_snapshot_not_beside_it(tmp_path, monkeypatch):
    store = _store(tmp_path)
    _age(store)
    index = tmp_path / "index"
    with snapshots.disk_index(index, lambda p: True):
        want = set(load_store(store).nodes)
        monkeypatch.setattr(nx, "__version__", "0.0")
        snapshots.stats.update(hits=0, writes=0)
        assert set(load_store(store).nodes) == want and snapshots.stats["writes"] == 1
        assert len(list(index.glob("store-*.pkl"))) == 1
    with snapshots.disk_index(index, lambda p: False):   # sealed since
        assert set(load_store(store).nodes) == want
    assert not list(index.glob("store-*.pkl"))
