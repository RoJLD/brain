"""research_graph.yamlio (wi-brain-yaml-fast-load): libyaml, a per-process memo keyed by (path, size, mtime_ns), a
fresh copy on each read, and a racy mtime checked against the text."""

import os
from datetime import date

import pytest
import yaml

from research_graph import yamlio


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.delenv("RESEARCH_GRAPH_YAML_MEMO", raising=False)
    yamlio.clear()
    yield
    yamlio.clear()


def _write(path, text, mtime_ns=None):
    path.write_text(text, encoding="utf-8")
    if mtime_ns is not None:
        os.utime(path, ns=(mtime_ns, mtime_ns))


OLD = 1_700_000_000 * 10**9   # long before any read: not racy


def test_a_date_that_does_not_exist_is_its_text_when_asked_only():
    text = "- {a: 2026-02-30, b: 2026-12-24, c: 2026-01-01 25:00:00}\n"
    assert yamlio.loads(text, bad_dates_as_text=True) == [{"a": "2026-02-30", "b": date(2026, 12, 24),
                                                           "c": "2026-01-01 25:00:00"}]
    with pytest.raises(ValueError):   # every other reader still refuses it
        yamlio.loads(text)
    with pytest.raises(ValueError):
        yamlio.loads("- {a: !!int x}\n", bad_dates_as_text=True)


def test_loads_uses_libyaml_when_present():
    assert yamlio.LOADER is getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    assert yamlio.loads("- {id: a, n: 1}\n- é « x »\n") == [{"id": "a", "n": 1}, "é « x »"]


def test_a_file_is_parsed_once_and_each_read_is_a_copy(tmp_path):
    f = tmp_path / "work.yaml"
    _write(f, "- {id: wi-a, status: todo}\n", OLD)
    first = yamlio.load(f)
    first[0]["status"] = "changed by a caller"
    second = yamlio.load(f)
    assert second == [{"id": "wi-a", "status": "todo"}] and second is not first
    assert yamlio.stats == {"hits": 1, "misses": 1}


def test_a_changed_file_is_parsed_again(tmp_path):
    f = tmp_path / "work.yaml"
    _write(f, "- {id: wi-a, status: todo}\n", OLD)
    yamlio.load(f)
    _write(f, "- {id: wi-a, status: doing}\n", OLD + 10**9)      # another size and time
    assert yamlio.load(f)[0]["status"] == "doing"


def test_a_same_size_write_in_the_same_clock_tick_is_seen(tmp_path):
    """todo -> done keeps the size; within one tick the mtime may not move either: the text's digest decides."""
    f = tmp_path / "work.yaml"
    _write(f, "- {id: wi-a, status: todo}\n")
    tick = f.stat().st_mtime_ns
    assert yamlio.load(f)[0]["status"] == "todo"
    _write(f, "- {id: wi-a, status: done}\n", tick)
    assert yamlio.load(f)[0]["status"] == "done"
    assert yamlio.load(f)[0]["status"] == "done"   # same text: a hit after the check
    assert yamlio.stats["hits"] == 1


def test_errors_are_not_kept(tmp_path):
    f = tmp_path / "bad.yaml"
    _write(f, "a: [1, 2\n", OLD)
    with pytest.raises(yaml.YAMLError):
        yamlio.load(f)
    _write(f, "a: [1, 2]\n", OLD + 10**9)
    assert yamlio.load(f) == {"a": [1, 2]}
    with pytest.raises(OSError):
        yamlio.load(tmp_path / "missing.yaml")


def test_the_memo_can_be_turned_off(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_GRAPH_YAML_MEMO", "0")
    f = tmp_path / "x.yaml"
    _write(f, "a: 1\n", OLD)
    yamlio.load(f)
    yamlio.load(f)
    assert yamlio.stats == {"hits": 0, "misses": 2}


def test_the_store_loader_reads_through_it(tmp_path):
    from research_graph.loader import load_store

    s = tmp_path / "graph"
    (s / "nodes").mkdir(parents=True)
    (s / "schema.yaml").write_text("node_types: [WorkItem]\nedge_types: [depends_on]\nstatuses: [todo]\n",
                                   encoding="utf-8")
    (s / "edges.yaml").write_text("", encoding="utf-8")
    (s / "nodes" / "work.yaml").write_text("- {id: wi-a, type: WorkItem, status: todo, title: A}\n", encoding="utf-8")
    load_store(s)
    load_store(s)
    assert yamlio.stats == {"hits": 3, "misses": 3}   # schema, the node file and edges.yaml, parsed once


def test_the_memo_holds_a_file_per_item_store(tmp_path):
    """A split store (brain graph split) has a node file per item: 1,246 of a real store thrashed a cap of 1,024.
    Here, not in brain's suite: a brain venv may hold the pinned research_graph, older than this checkout's."""
    files = []
    for i in range(1300):
        f = tmp_path / f"wi-{i}.yaml"
        _write(f, f"id: wi-{i}\n", OLD)
        files.append(f)
    for f in files:
        yamlio.load(f)
    for f in files:
        yamlio.load(f)
    assert yamlio.stats == {"hits": 1300, "misses": 1300}   # none evicted


# --- the memo on disk, across processes (wi-brain-perf-budgets) ---


def ALL(path):   # the gate that lets every file go to disk
    return True


def _another_process():
    """What a new process sees: an empty memo, a sweep to come (the disk entries stay)."""
    yamlio.clear()
    yamlio._swept.clear()


def test_a_file_parsed_by_one_process_is_read_from_disk_by_the_next(tmp_path, monkeypatch):
    monkeypatch.delenv(yamlio.CACHE_ENV, raising=False)
    cache, f = tmp_path / "cache", tmp_path / "work.yaml"
    _write(f, "- {id: wi-a, status: todo, on: 2026-12-11}\n", OLD)
    with yamlio.disk_cache(cache, ALL):
        first = yamlio.load(f)
        assert yamlio.disk_stats == {"hits": 0, "writes": 1} and len(list(cache.glob("*.pkl"))) == 1
        _another_process()
        second = yamlio.load(f)
        assert second == first and second is not first and yamlio.disk_stats["hits"] == 1
        assert yamlio.stats["misses"] == 0   # not parsed again
        second[0]["status"] = "changed by a caller"
        assert yamlio.load(f)[0]["status"] == "todo"   # a fresh copy each read, from disk as from memory
    _another_process()
    yamlio.load(f)   # outside the block: no disk
    assert yamlio.disk_stats == {"hits": 0, "writes": 0} and yamlio.stats["misses"] == 1


def test_a_changed_file_misses_its_disk_entry(tmp_path):
    cache, f = tmp_path / "cache", tmp_path / "work.yaml"
    _write(f, "- {id: wi-a, status: todo}\n", OLD)
    with yamlio.disk_cache(cache, ALL):
        yamlio.load(f)
        _another_process()
        _write(f, "- {id: wi-a, status: doing}\n", OLD + 10**9)
        assert yamlio.load(f)[0]["status"] == "doing" and yamlio.disk_stats["hits"] == 0
        _another_process()
        _write(f, "- {id: wi-a, status: dones}\n", OLD + 10**9)   # the same size and time, another text: not racy
        assert yamlio.load(f)[0]["status"] == "doing"              # as the memo in memory: (size, mtime) decide


def test_a_racy_entry_is_checked_against_the_text(tmp_path):
    """An entry written in the file's clock tick is trusted only when the text's digest matches (todo -> done)."""
    cache, f = tmp_path / "cache", tmp_path / "work.yaml"
    _write(f, "- {id: wi-a, status: todo}\n")
    tick = f.stat().st_mtime_ns
    with yamlio.disk_cache(cache, ALL):
        assert yamlio.load(f)[0]["status"] == "todo"
        _another_process()
        _write(f, "- {id: wi-a, status: done}\n", tick)
        assert yamlio.load(f)[0]["status"] == "done" and yamlio.disk_stats["hits"] == 0
        _another_process()
        assert yamlio.load(f)[0]["status"] == "done" and yamlio.disk_stats["hits"] == 1   # same text: a hit


def test_an_entry_never_runs_code_and_a_torn_one_is_a_miss(tmp_path):
    import pickle
    cache, f = tmp_path / "cache", tmp_path / "work.yaml"
    _write(f, "a: 1\n", OLD)
    with yamlio.disk_cache(cache, ALL):
        yamlio.load(f)
        entry = next(cache.glob("*.pkl"))
        version, parser, key, size, mtime, read_at, digest, _blob = pickle.loads(entry.read_bytes())
        entry.write_bytes(pickle.dumps((version, parser, key, size, mtime, read_at, digest, pickle.dumps(_Boom()))))
        _another_process()
        with pytest.raises(pickle.UnpicklingError):
            yamlio._unpickle(pickle.dumps(_Boom()))
        assert yamlio.load(f) == {"a": 1}   # the entry's blob is refused at the first read: parsed again
        _another_process()
        entry.write_bytes(b"\x80\x05not a pickle")
        assert yamlio.load(f) == {"a": 1} and yamlio.stats["misses"] == 1
    assert not _Boom.ran


class _Boom:
    ran = False

    def __reduce__(self):
        return (_boom, ())


def _boom():
    _Boom.ran = True


def test_the_environment_turns_the_disk_cache_off_and_never_opens_one(tmp_path, monkeypatch):
    f = tmp_path / "x.yaml"
    _write(f, "a: 1\n", OLD)
    monkeypatch.setenv(yamlio.CACHE_ENV, str(tmp_path / "env-cache"))   # no folder of its own: only a gated block
    yamlio.load(f)
    assert not (tmp_path / "env-cache").exists()
    _another_process()
    monkeypatch.setenv(yamlio.CACHE_ENV, "0")
    with yamlio.disk_cache(tmp_path / "cache", ALL):
        yamlio.load(f)
    assert not (tmp_path / "cache").exists() and yamlio.disk_stats == {"hits": 0, "writes": 0}


def test_a_file_the_gate_refuses_stays_in_memory_and_its_old_entry_goes(tmp_path):
    """A sealed or confidential file never reaches the disk; one that became so has its entry removed; a gate that
    raises refuses (fail closed). The memo still holds it for the process."""
    cache, ok, secret = tmp_path / "cache", tmp_path / "work.yaml", tmp_path / "ddr.yaml"
    _write(ok, "a: plain\n", OLD)
    _write(secret, "who: the-secret-word\n", OLD)
    refuse = {str(secret)}
    with yamlio.disk_cache(cache, lambda p: p not in refuse):
        assert yamlio.load(secret) == {"who": "the-secret-word"} and yamlio.load(secret)["who"] == "the-secret-word"
        assert yamlio.stats == {"hits": 1, "misses": 1}   # the memo keeps it
        yamlio.load(ok)
    blobs = b"".join(e.read_bytes() for e in cache.iterdir())
    assert len(list(cache.glob("*.pkl"))) == 1 and b"the-secret-word" not in blobs and b"plain" in blobs
    _another_process()
    with yamlio.disk_cache(cache, ALL):
        yamlio.load(secret)   # an entry made while it was allowed
    assert len(list(cache.glob("*.pkl"))) == 2
    _another_process()

    def broken(path):
        raise RuntimeError("config.json unreadable")
    with yamlio.disk_cache(cache, broken):
        assert yamlio.load(secret) == {"who": "the-secret-word"}
        assert yamlio.disk_stats["hits"] == 0
    assert len(list(cache.glob("*.pkl"))) == 1   # refused now: its old entry removed
    assert b"the-secret-word" not in b"".join(e.read_bytes() for e in cache.iterdir())


def test_an_entry_of_another_parser_is_a_miss(tmp_path, monkeypatch):
    cache, f = tmp_path / "cache", tmp_path / "x.yaml"
    _write(f, "a: 1\n", OLD)
    with yamlio.disk_cache(cache, ALL):
        yamlio.load(f)
        _another_process()
        monkeypatch.setattr(yamlio, "PARSER", "SafeLoader pyyaml 7.0 research_graph 9.9")
        assert yamlio.load(f) == {"a": 1} and yamlio.disk_stats["hits"] == 0 and yamlio.stats["misses"] == 1


def test_a_cache_that_cannot_be_written_is_no_error(tmp_path):
    f, blocker = tmp_path / "x.yaml", tmp_path / "file-not-folder"
    _write(f, "a: 1\n", OLD)
    blocker.write_text("", encoding="utf-8")
    with yamlio.disk_cache(blocker / "cache", ALL):
        assert yamlio.load(f) == {"a": 1}
    assert yamlio.disk_stats["writes"] == 0


def test_old_entries_are_swept_at_a_process_first_write(tmp_path):
    _another_process()
    cache, f = tmp_path / "cache", tmp_path / "x.yaml"
    cache.mkdir()
    stale, recent = cache / "stale.pkl", cache / "recent.pkl"
    for p in (stale, recent):
        p.write_bytes(b"")
    old = 1_700_000_000
    os.utime(stale, (old, old))
    _write(f, "a: 1\n", OLD)
    with yamlio.disk_cache(cache, ALL):
        yamlio.load(f)
    assert not stale.exists() and recent.exists()
    os.utime(recent, (old, old))
    with yamlio.disk_cache(cache, ALL):
        _write(f, "a: 2\n", OLD + 10**9)
        yamlio.load(f)
    assert recent.exists()   # once per process: the next process sweeps it
    _another_process()
    with yamlio.disk_cache(cache, ALL):
        _write(f, "a: 3\n", OLD + 2 * 10**9)
        yamlio.load(f)
    assert not recent.exists()


def test_the_folder_is_bounded_the_oldest_entries_go_first(tmp_path, monkeypatch):
    """Every worktree adds its own copy of a store: the sweep keeps the folder under DISK_MAX_BYTES, the oldest
    entries removed first."""
    cache = tmp_path / "cache"
    files = []
    for i in range(6):
        f = tmp_path / f"wt-{i}" / "work.yaml"
        f.parent.mkdir()
        _write(f, "- {id: wi-a, title: " + "x" * 2000 + "}\n", OLD)
        files.append(f)
    with yamlio.disk_cache(cache, ALL):
        for f in files:
            yamlio.load(f)
    entries = sorted(cache.glob("*.pkl"), key=lambda e: e.stat().st_mtime)
    assert len(entries) == 6
    for i, e in enumerate(entries):   # a clear age order: the first written is the oldest
        os.utime(e, (2_000_000_000 - 1000 + i, 2_000_000_000 - 1000 + i))
    size = entries[0].stat().st_size
    monkeypatch.setattr(yamlio, "DISK_MAX_BYTES", size * 3 + size // 2)   # room for three entries
    monkeypatch.setattr(yamlio.time, "time", lambda: 2_000_000_000)
    _another_process()
    extra = tmp_path / "wt-new" / "work.yaml"
    extra.parent.mkdir()
    _write(extra, "a: new\n", OLD)
    with yamlio.disk_cache(cache, ALL):
        yamlio.load(extra)   # its first write sweeps: past the bound, the oldest go
    left = set(cache.glob("*.pkl"))
    assert set(entries[:3]).isdisjoint(left) and set(entries[3:]) <= left and len(left) == 4
    assert sum(e.stat().st_size for e in entries[3:]) <= yamlio.DISK_MAX_BYTES
