"""Fast YAML reads (wi-brain-yaml-fast-load): one helper for every load of research_graph and of the brain command.

- :func:`loads` parses through libyaml (``CSafeLoader``) when PyYAML has it, else the pure-Python ``SafeLoader``: the
  same data, about 9 times faster (288 store files: 3.96 s pure, 0.43 s with libyaml, measured 2026-11-03).
- :func:`load` reads a file through a per-process memo keyed by (path, size, mtime_ns): a command reads the same
  store file 2 to 7 times (sync, check, status...). The memo keeps the data pickled and each read unpickles a fresh
  copy (copy on read, about 35 times cheaper than parsing again), so a caller may change what it got. A file whose
  modification time is within RACY_NS of when it was read (a write in the same clock tick, as git's racy index) is
  checked against its text's digest too, so two writes of the same size in one tick are never confused.
- ``RESEARCH_GRAPH_YAML_MEMO=0`` turns the memo off; :func:`clear` empties it.
- The memo may also live on disk, across processes (wi-brain-perf-budgets), within :func:`disk_cache` (a command's
  run: the brain command opens it on ``<BRAIN_HOME>/cache/yaml``): a file the process has not parsed yet is read from
  the folder's entry when that entry was made from the same (path, size, mtime_ns) by the same parser (DISK_VERSION,
  the loader, PyYAML's and this package's versions), with the same racy check; else it is parsed and its entry
  written (a temporary file, then a rename: a reader never sees half an entry). Only a file the block's ``allow``
  accepts goes to disk (the brain command's: a file of class private or below); any other stays in memory and its
  old entry, if any, is removed; an ``allow`` that raises refuses. An entry is the memo's pickle, read back by an
  unpickler that builds the types a safe YAML load gives and refuses any other class. A cache that cannot be read or
  written is skipped, never an error; ``RESEARCH_GRAPH_YAML_CACHE=0`` turns it off. The first write of a process
  sweeps the folder: entries not rewritten for DISK_DAYS removed, then the oldest until the folder holds at most
  DISK_MAX_BYTES (one process's writes may pass the bound until the next sweep).
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import os
import pickle
import tempfile
import time
from pathlib import Path
from typing import Callable

import yaml

from . import __version__

LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
RACY_NS = 2_000_000_000   # 2 s: a coarse file system clock (FAT, some network shares) ticks at 2 s
# a file-per-item store has a node file per item: 1,246 of them thrashed a cap of 1,024 (1.5 s a re-read, not 0.15 s)
MAX_ENTRIES = 8192
DISK_VERSION = 2    # an entry's layout: another version is a miss
DISK_DAYS = 30      # an entry not rewritten for this long is removed by the sweep
DISK_MAX_BYTES = 256 * 1024 * 1024   # the folder's bound: the sweep removes the oldest entries past it
PARSER = f"{LOADER.__name__} pyyaml {yaml.__version__} research_graph {__version__}"   # who made an entry
CACHE_ENV = "RESEARCH_GRAPH_YAML_CACHE"

# os.path.normcase(abspath) -> (size, mtime_ns, read_at_ns, digest, pickled data)
_memo: dict[str, tuple[int, int, int, bytes, bytes]] = {}
stats = {"hits": 0, "misses": 0}
disk_stats = {"hits": 0, "writes": 0}   # the disk entries read and written (disk_cache)
# the (folder, allow) disk_cache opened, innermost last
_disk: list[tuple[str, Callable[[str], bool]]] = []


class _DatesAsText(LOADER):
    """The loader, a date that does not exist (``2026-02-30``) read as its text."""


def _date_or_text(loader, node):
    try:
        return loader.construct_yaml_timestamp(node)
    except ValueError:
        return loader.construct_scalar(node)


_DatesAsText.add_constructor("tag:yaml.org,2002:timestamp", _date_or_text)   # its own table: LOADER's is copied


def loads(text: str, bad_dates_as_text: bool = False):
    """The data of a YAML text (libyaml when available). A date that does not exist raises ValueError, or with
    ``bad_dates_as_text`` is its text (brain merge-check compares two sides, and refuses neither for it)."""
    return yaml.load(text, Loader=_DatesAsText if bad_dates_as_text else LOADER)


def _on() -> bool:
    return os.environ.get("RESEARCH_GRAPH_YAML_MEMO", "1") != "0"


def load(path: str | os.PathLike):
    """The data of the YAML file ``path``: from the memo when the file has not changed, else parsed (and kept). Raises
    OSError when it cannot be read, yaml.YAMLError when it is not YAML; neither is kept."""
    p = os.fspath(path)
    st = os.stat(p)
    key = os.path.normcase(os.path.abspath(p))
    on = _on()
    hit, text, read_at = _memo_read(p, key, st) if on else (None, None, 0)
    if hit is not None:
        stats["hits"] += 1
        return hit[0]
    folder = _disk_folder(p, key) if on else None
    found = _disk_read(folder, p, key, st, text) if folder is not None else None
    if found is not None:
        _keep(key, found[0])
        disk_stats["hits"] += 1
        return found[1]
    stats["misses"] += 1
    if text is None:   # read_at: before the text kept was read, so a racy write after it is never taken for old
        read_at = time.time_ns()
        text = Path(p).read_text(encoding="utf-8")
    data = loads(text)
    if on:
        _remember(key, st, read_at, text, data, folder)
    return data


def _memo_read(p: str, key: str, st: os.stat_result) -> tuple[tuple | None, str | None, int]:
    """((a fresh copy of the data,) or None, the text when it had to be read, the time just before that read): the
    memo's entry of ``key`` when it was made from this (size, mtime_ns), a racy one checked against the text's
    digest."""
    hit = _memo.get(key)
    if not hit or hit[0] != st.st_size or hit[1] != st.st_mtime_ns:
        return None, None, 0
    if hit[2] - st.st_mtime_ns > RACY_NS:
        return (_unpickle(hit[4]),), None, 0
    read_at = time.time_ns()
    text = Path(p).read_text(encoding="utf-8")
    if hashlib.blake2b(text.encode("utf-8"), digest_size=16).digest() == hit[3]:
        return (_unpickle(hit[4]),), text, read_at
    return None, text, read_at


def _keep(key: str, entry: tuple) -> None:
    if len(_memo) >= MAX_ENTRIES:
        _memo.pop(next(iter(_memo)))
    _memo[key] = entry


def _remember(key: str, st: os.stat_result, read_at: int, text: str, data, folder: str | None) -> None:
    """``data`` kept in the memo (and in ``folder``'s entry, when the disk cache is open); data that cannot be
    pickled is not kept."""
    try:
        blob = pickle.dumps(data, protocol=pickle.HIGHEST_PROTOCOL)
    except (pickle.PicklingError, TypeError, RecursionError):
        return
    entry = (st.st_size, st.st_mtime_ns, read_at, hashlib.blake2b(text.encode("utf-8"), digest_size=16).digest(), blob)
    _keep(key, entry)
    if folder is not None:
        _disk_write(folder, key, entry)


def clear() -> None:
    _memo.clear()
    stats.update(hits=0, misses=0)
    disk_stats.update(hits=0, writes=0)


@contextlib.contextmanager
def disk_cache(folder: str | os.PathLike | None, allow: Callable[[str], bool]):
    """The memo kept on disk in ``folder`` too, for the time of the block (None: no change), for the files ``allow``
    accepts (it gets the file's path; one it refuses, or one it raises on, stays in memory and its old entry is
    removed). ``RESEARCH_GRAPH_YAML_CACHE=0`` turns it off."""
    if folder is None:
        yield
        return
    _disk.append((os.fspath(folder), allow))
    try:
        yield
    finally:
        _disk.pop()


def _disk_folder(p: str, key: str) -> str | None:
    """The folder ``p``'s entry lives in, when the disk cache is open and its ``allow`` accepts ``p``; else None (and
    the entry a refused file may have left is removed)."""
    if not _disk or os.environ.get(CACHE_ENV, "").strip() == "0":
        return None
    folder, allow = _disk[-1]
    try:
        ok = bool(allow(p))
    except Exception:  # noqa: BLE001 - a class that cannot be read is no permission: memory only
        ok = False
    if ok:
        return folder
    with contextlib.suppress(OSError):
        os.unlink(_entry_path(folder, key))   # a store that became sealed leaves no copy behind
    return None


def _entry_path(folder: str, key: str) -> str:
    return os.path.join(folder, hashlib.blake2b(key.encode("utf-8"), digest_size=16).hexdigest() + ".pkl")


class _Unpickler(pickle.Unpickler):
    """The memo's pickles hold what a safe YAML load builds: the builtin containers and scalars, which need no class,
    and datetime's dates and times. Any other class is refused: an entry is data, never code."""

    ALLOWED = {("datetime", "date"), ("datetime", "datetime"), ("datetime", "time"), ("datetime", "timedelta"),
               ("datetime", "timezone"), ("builtins", "set"), ("builtins", "frozenset"), ("builtins", "bytearray")}

    def find_class(self, module, name):
        if (module, name) not in self.ALLOWED:
            raise pickle.UnpicklingError(f"{module}.{name} is not a YAML value")
        return super().find_class(module, name)


def _unpickle(blob: bytes):
    return _Unpickler(io.BytesIO(blob)).load()


def _disk_read(folder: str, p: str, key: str, st: os.stat_result, text: str | None):
    """(the memo entry, its data) of the file ``p`` (memo key ``key``) from ``folder`` when it was made from this
    (size, mtime_ns), the racy case checked against the text's digest as in memory; None for any other entry or any
    error, a class the unpickler refuses included."""
    try:
        with open(_entry_path(folder, key), "rb") as fh:
            version, parser, path, size, mtime_ns, read_at, digest, blob = _Unpickler(fh).load()
        if (version, parser, path, size, mtime_ns) != (DISK_VERSION, PARSER, key, st.st_size, st.st_mtime_ns):
            return None
        if read_at - mtime_ns <= RACY_NS:
            if text is None:
                text = Path(p).read_text(encoding="utf-8")
            if hashlib.blake2b(text.encode("utf-8"), digest_size=16).digest() != digest:
                return None
        return (size, mtime_ns, read_at, digest, blob), _unpickle(blob)
    except Exception:  # noqa: BLE001 - a missing, old, torn or foreign entry is a miss
        return None


def _disk_write(folder: str, key: str, entry: tuple) -> None:
    """``entry`` written to ``folder`` whole (a temporary file renamed over the old one); an error leaves the cache
    as it was."""
    try:
        os.makedirs(folder, exist_ok=True)
        _sweep(folder)
        fd, tmp = tempfile.mkstemp(dir=folder, prefix=".entry-", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as fh:
                pickle.dump((DISK_VERSION, PARSER, key, *entry), fh, protocol=pickle.HIGHEST_PROTOCOL)
            os.replace(tmp, _entry_path(folder, key))
            disk_stats["writes"] += 1
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise
    except Exception:  # noqa: BLE001 - a cache that cannot be written is no cache, never an error
        pass


_swept: set[str] = set()


def _sweep(folder: str, max_bytes: int | None = None) -> None:
    """Once per process and folder, at its first write: the entries (and torn temporary files) not rewritten for
    DISK_DAYS removed, then the oldest ones until the folder holds at most ``max_bytes`` (DISK_MAX_BYTES)."""
    if folder in _swept:
        return
    _swept.add(folder)
    limit = DISK_MAX_BYTES if max_bytes is None else max_bytes
    now = time.time()
    kept: list[tuple[float, int, str]] = []
    with contextlib.suppress(OSError):
        for e in os.scandir(folder):
            with contextlib.suppress(OSError):
                st = e.stat()
                if now - st.st_mtime > DISK_DAYS * 86400:
                    os.unlink(e.path)
                else:
                    kept.append((st.st_mtime, st.st_size, e.path))
    total = sum(size for _, size, _ in kept)
    for _, size, path in sorted(kept):   # the oldest first
        if total <= limit:
            break
        with contextlib.suppress(OSError):
            os.unlink(path)
            total -= size
