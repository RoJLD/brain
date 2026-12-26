"""Snapshots of what a read builds from a store, kept across processes (wi-brain-perf-budgets, step 2).

The YAML memo (:mod:`research_graph.yamlio`) saves the parse of each file, but a read still stats, opens and checks
every file of a store and builds its graph again: with a store of one file per item (a thousand node files and more),
that is most of a read command's time. A snapshot keeps the built result instead (a store's loaded graph, the other
stores' nodes its edges name, the records of a repo) in one file, valid while its **sources** are unchanged.

- **Sources**: the folders and files the result was built from, each folder with the pattern of its names
  (``nodes/*.yaml``). Their **stamp** is every matching name with its size and modification time (``os.scandir``:
  one listing per folder, no open), and the absence of a folder or file that is not there. A file edited, added,
  removed or renamed, a folder created or removed, a branch switched (git rewrites the files it changes) changes the
  stamp, and a snapshot whose stamp differs is never read: it is rebuilt and written again.
- **Racy writes**: a snapshot is written only when every source is older than RACY_NS (the same 2 s as the memo): a
  later write to a source then always moves its modification time, even on a coarse clock. A read of sources that
  are younger builds without writing.
- **Key**: the snapshot's kind, the caller's key (a store's normalised path, a digest of what else went in) and
  IDENTITY (the layout VERSION, this package's and Python's versions), and the caller adds the versions and files
  of what else builds its result (networkx's version for a graph; its own module files as sources, so an engine
  edited in place rebuilds): another engine's snapshot is a miss.
- **Format**: one pickle per snapshot (a temporary file, then a rename: a reader never sees half a file), read back
  by the memo's unpickler (:class:`research_graph.yamlio._Unpickler`): builtin containers and scalars, and
  datetime's types; any other class is refused, so a snapshot is data, never code. A graph is kept as its plain
  dicts (:func:`graph_data`) and rebuilt by :func:`graph_of`. A result that does not round-trip through that
  unpickler is not written.
- **Where**: only inside :func:`disk_index` (the brain command opens it around a command's run on
  ``<BRAIN_HOME>/cache/index``), only for sources the block's ``allow`` accepts, every file of them: the brain
  command's gate (brain.yamlcache) accepts a file of class confidential or below while the folder is sealed, so a
  snapshot of a sealed, resident, secret or tenant store is never written and the one it may have left is removed
  (a refused source: the result stays in the process). Outside the block, or with
  ``RESEARCH_GRAPH_YAML_CACHE=0``, every read builds as before. A snapshot that cannot be read or written is a miss,
  never an error. The folder is swept as the memo's (DISK_DAYS, DISK_MAX_BYTES).
"""

from __future__ import annotations

import contextlib
import fnmatch
import hashlib
import os
import pickle
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable, Iterable, TypeVar

from . import __version__, yamlio

T = TypeVar("T")

VERSION = 1          # a snapshot's layout: another version is a miss
RACY_NS = yamlio.RACY_NS


# who made a snapshot; a caller adds to its key the versions of what else builds its result (networkx, for a graph)
IDENTITY = f"v{VERSION} research_graph {__version__} python {sys.version_info[0]}.{sys.version_info[1]}"

# (folder, allow) of each disk_index block open, innermost last
_open: list[tuple[str, Callable[[str], bool]]] = []
stats = {"hits": 0, "misses": 0, "writes": 0, "refused": 0}

# A source: (folder, pattern) for the names of a folder matching a pattern (fnmatch, case folded as the platform's
# paths), or (file, None) for one file.
Source = tuple[str, "str | None"]


@contextlib.contextmanager
def disk_index(folder: str | os.PathLike | None, allow: Callable[[str], bool]):
    """Snapshots kept in ``folder`` for the time of the block (None: no change), for results whose every source file
    ``allow`` accepts (it gets each file's path; one refused, or an ``allow`` that raises, keeps the result in this
    process only). ``RESEARCH_GRAPH_YAML_CACHE=0`` turns it off."""
    if folder is None:
        yield
        return
    _open.append((os.fspath(folder), allow))
    try:
        yield
    finally:
        _open.pop()


def active() -> bool:
    """Whether a :func:`disk_index` block is open (and not turned off)."""
    return bool(_open) and os.environ.get(yamlio.CACHE_ENV, "").strip() != "0"


missed: list[str] = []   # the folders :func:`listing` could not read: what was built meanwhile is never kept


def listing(folder: str | os.PathLike, pattern: str) -> list[Path]:
    """The files of ``folder`` whose name matches ``pattern``, sorted, as ``sorted(folder.glob(pattern))``: none for a
    folder that is not there. One that cannot be listed (a lock of an instant) gives none too, which ``glob`` does
    without a word: it is noted in :data:`missed`, and :func:`cached` gives what was built from it and keeps none."""
    where = Path(folder)
    try:
        names = os.listdir(where)
    except (FileNotFoundError, NotADirectoryError):
        return []
    except OSError:
        missed.append(str(where))
        return []
    return sorted(where / n for n in names if fnmatch.fnmatch(n, pattern))


def stamp(sources: Iterable[Source]) -> tuple[tuple, list[str]]:
    """(the stamp of ``sources``, the paths of their files): per source, its matching names with their size,
    modification time and whether the name is a link, sorted, or ``None`` for a folder or file that is not there."""
    parts: list = []
    paths: list[str] = []
    for where, pattern in sources:
        where = os.fspath(where)
        if pattern is None:
            try:
                st = os.stat(where)
            except OSError:
                parts.append((where, None, None))
                continue
            parts.append((where, None, (st.st_size, st.st_mtime_ns)))
            paths.append(where)
            continue
        try:
            entries = list(os.scandir(where))
        except OSError:
            parts.append((where, pattern, None))
            continue
        found = []
        for e in entries:
            if not fnmatch.fnmatch(e.name, pattern):
                continue
            try:
                st = e.stat()
            except OSError:
                continue
            found.append((e.name, st.st_size, st.st_mtime_ns, e.is_symlink()))
            paths.append(e.path)
        parts.append((where, pattern, tuple(sorted(found))))
    return tuple(parts), paths


def _newest(stamp_: tuple) -> int:
    """The newest modification time in ``stamp_`` (ns), 0 for none."""
    newest = 0
    for _where, pattern, found in stamp_:
        if found is None:
            continue
        if pattern is None:
            newest = max(newest, found[1])
        else:
            newest = max([newest, *(m for _n, _s, m, _link in found)])
    return newest


def _allowed(allow: Callable[[str], bool], paths: list[str]) -> bool:
    try:
        return all(allow(p) for p in paths)
    except Exception:  # noqa: BLE001 - a class that cannot be read is no permission: this process only
        return False


def _fingerprint(allow: Callable[[str], bool], sources: list) -> str | None:
    """``allow.fingerprint`` of the sources' folders, when the gate offers one (brain.yamlcache: a digest of what its
    verdict depends on but the files' names); None otherwise or on any error, and then each file is asked about."""
    fp = getattr(allow, "fingerprint", None)
    if fp is None:
        return None
    try:
        folders = sorted({where if pattern is not None else os.path.dirname(where) for where, pattern in sources})
        out = fp(folders)
        return out if isinstance(out, str) else None
    except Exception:  # noqa: BLE001 - no fingerprint: each file is asked about
        return None


def _path(folder: str, kind: str, key: str) -> str:
    digest = hashlib.blake2b(f"{kind}\0{key}".encode("utf-8"), digest_size=16).hexdigest()
    return os.path.join(folder, f"{kind}-{digest}.pkl")


def cached(kind: str, key: str, sources: Iterable[Source], build: Callable[[], T],
           encode: Callable[[T], object] = lambda x: x, decode: Callable[[object], T] = lambda x: x,
           code: Iterable[str] = (), refused: Callable[[], T] | None = None) -> T:
    """``build()``, or the snapshot of the same ``kind`` and ``key`` made from the same stamp of ``sources`` and of
    the ``code`` files (the builder's own modules: stamped, so an engine edited in place rebuilds, but not data, so
    the block's ``allow`` is not asked about them). ``encode`` turns the result into what the snapshot keeps (builtin
    containers, scalars, dates), ``decode`` turns that back (a fresh object on each read, so a caller may change
    it). Outside :func:`disk_index`: ``build()``. ``refused``: what to build instead when the block's ``allow``
    refuses a source (default ``build``), a cheaper read the snapshot would have made needless.

    The stamp reads each folder's listing (``os.scandir``), as the file system keeps it: on Windows a file written in
    place shows its new size and time there once its writer closes it; the engine's writes (a temporary file, then a
    rename) and git's are closed before they appear.

    The gate is asked about every source file when a snapshot is written; a snapshot keeps the gate's fingerprint
    (``allow.fingerprint``, when it has one), and a read under the same fingerprint and the same stamp (the same
    files) takes that verdict instead of asking about each file again; under another one, or none, each file is
    asked."""
    if not active():
        return build()
    folder, allow = _open[-1]
    data = list(sources)
    code_ = [(os.fspath(c), None) for c in code]
    data_stamp, paths = stamp(data)
    before = (data_stamp, stamp(code_)[0])
    entry = _path(folder, kind, key)
    fp = _fingerprint(allow, data)
    found, fp_written = _read(entry, kind, key, before)
    if found is _MISS or fp is None or fp_written != fp:
        if not _allowed(allow, paths):
            stats["refused"] += 1
            with contextlib.suppress(OSError):
                os.unlink(entry)   # a store that became sealed leaves no copy behind
            return (refused or build)()
    if found is not _MISS:
        try:
            out = decode(found)
        except Exception:  # noqa: BLE001 - a snapshot that does not decode is a miss
            pass
        else:
            stats["hits"] += 1
            if fp_written != fp:   # the classes changed and still allow it: the next read takes the new verdict
                with contextlib.suppress(Exception):   # encoded again: decode may have filled in what is not kept
                    _write(folder, entry, kind, key, before, encode(out), fp)
            return out
    stats["misses"] += 1
    unlisted = len(missed)
    result = build()
    if len(missed) > unlisted:   # a folder that did not list, between two stamps that did
        return result
    after = (stamp(data)[0], stamp(code_)[0])
    if after == before and time.time_ns() - max(_newest(before[0]), _newest(before[1])) > RACY_NS:
        try:
            kept = encode(result)
        except Exception:  # noqa: BLE001 - a result that cannot be kept is used, not written
            return result
        _write(folder, entry, kind, key, before, kept, fp)
    return result


_MISS = object()


def _read(entry: str, kind: str, key: str, stamp_: tuple):
    """(the data of the snapshot file ``entry``, the gate's fingerprint it was written under) when it was made for this
    kind, key and stamp by this IDENTITY; (_MISS, None) for any other or any error (a class the unpickler refuses
    included)."""
    try:
        with open(entry, "rb") as fh:
            identity, kind_, key_, stamp_written, fp, blob = yamlio._Unpickler(fh).load()
        if (identity, kind_, key_, stamp_written) != (IDENTITY, kind, key, stamp_):
            return _MISS, None
        return yamlio._unpickle(blob)[0], fp
    except Exception:  # noqa: BLE001 - a missing, old, torn or foreign snapshot is a miss
        return _MISS, None


def _write(folder: str, entry: str, kind: str, key: str, stamp_: tuple, data, fp: str | None = None) -> None:
    """The snapshot written whole (a temporary file renamed over the old one), when ``data`` round-trips through the
    restricted unpickler; an error leaves the folder as it was."""
    try:
        blob = pickle.dumps((data,), protocol=pickle.HIGHEST_PROTOCOL)   # in a tuple: None is a result too
        yamlio._unpickle(blob)   # what the reader would refuse is never written
        os.makedirs(folder, exist_ok=True)
        yamlio._sweep(folder)
        fd, tmp = tempfile.mkstemp(dir=folder, prefix=".snapshot-", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as fh:
                pickle.dump((IDENTITY, kind, key, stamp_, fp, blob), fh, protocol=pickle.HIGHEST_PROTOCOL)
            os.replace(tmp, entry)
            stats["writes"] += 1
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise
    except Exception:  # noqa: BLE001 - a snapshot that cannot be written is no snapshot, never an error
        pass


def digest(obj) -> str:
    """A digest of a plain value (what else went into a result besides its sources: a store's ``foreign``), for a
    snapshot's key."""
    return hashlib.blake2b(pickle.dumps(obj, protocol=4), digest_size=16).hexdigest()


def store_sources(store: str | os.PathLike) -> list[Source]:
    """What :func:`research_graph.loader.load_store` reads from a store: schema.yaml, edges.yaml, nodes/*.yaml and
    edges/*.yaml (one file per item or a few large ones alike)."""
    s = os.fspath(store)
    return [(os.path.join(s, "schema.yaml"), None), (os.path.join(s, "edges.yaml"), None),
            (os.path.join(s, "nodes"), "*.yaml"), (os.path.join(s, "edges"), "*.yaml")]


def graph_data(g) -> dict:
    """A networkx DiGraph as the plain dicts it is made of (its graph, node, successor and predecessor maps; an edge's
    attribute dict is one object in both maps, kept so by pickle)."""
    return {"graph": g.graph, "node": dict(g._node), "succ": g._succ, "pred": g._pred}


def graph_of(data: dict):
    """The DiGraph :func:`graph_data` was taken from (networkx's own setters, which reset its cached views)."""
    import networkx as nx
    g = nx.DiGraph()
    g.graph.update(data["graph"])
    g._node = data["node"]
    g._succ = g._adj = data["succ"]
    g._pred = data["pred"]
    return g
