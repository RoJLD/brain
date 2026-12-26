"""The personal graph's ids and ADR titles that a public repo refuses (wi-brain-public-private-ids): the ``graph``
check of ``brain check --public`` and of the public commit guard (brain.public, brain.guards). Zero token: the stores'
node files are read as YAML, the lines matched by one regex and set lookups.

What is refused, in the lines of a public repo (its files, the lines its commits add, their messages):

- an id of the personal graph, of the shapes ``wi-``, ``adr-``, ``feat-``, ``ddr-``, ``spec-`` and ``les-``, that a
  store of the registry holds (brain.crossstore: every store of every registered project on this machine):

  - an ADR's or a DDR's id, whatever its project, but one a published store holds (below): the owner's decisions and
    answers stay private;
  - any other id of a project that is not the public repo's own: the projects with a repo named as the public repo
    (``acme/engine``: a project with a repo ``engine``), whose items, features, specs and lessons the engine cites on
    purpose (its CHANGELOG, its docstrings, FEATURES.md);

- an ADR's title, of 4 words or more, matched on its first 8 words (or all of them when shorter), whatever the case
  and the punctuation between the words: a title copied whole, or cut where a view truncates it; again, but one of a
  published store.

A **published store** is one inside a checkout of the public repo itself (a store of an own project under that
project's repo named as the public repo: a public brain such as ``acme/ledger``, whose ``notes/graph`` is pushed with
it; wi-brain-public-check-own-ids): its ADRs, DDRs and their titles are already public, so they pass in that repo, and
its commit guard accepts a new ADR. An own project's store elsewhere (the private brain that decides for a public
engine) stays private. Ids are unique across the registry's stores (brain check --all), so an id a published store
holds is that store's; one another store holds too is refused all the same.

An id that no store holds passes (a test's invented ``adr-2026-01-01-x``), as does a file under ``public.allow``; an
id followed by a file's extension (``adr-x.md``) is the id. The index is read only for a repo of ``public.repos``
(brain.public.rules with its slug): a render or a PR body checked without its repo checks no graph id.
The ids are not part of the stamp's key (brain.public.rules_hash): a new item every few minutes would void every
stamp, and a line checked before an id existed cannot hold it.

**The guard hook's reading** (:func:`quick`, wi-brain-guard-faster). A fresh process judges each call that leaves the
machine, and parsing every nodes file took it more than a second. ``<BRAIN_HOME>/cache/private-ids.json`` keeps, per nodes
file (its path, size and time), the hashes of its ids and of its ADR titles' windows: never an id nor a title. It only
answers « this line holds none of them ». A line that may hold one is read again with the whole index, whose words the
finding uses, so a hash that collides refuses nothing. A file that changed is parsed again, alone; one written less than
:data:`RACY_NS` ago is not kept (two writes of one size in one tick of the clock); a cache that cannot be read is built
again. It is a file the guards answer from: a session's write into it is refused (brain.stamppaths ``CACHE``).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

PREFIXES = ("wi", "adr", "feat", "ddr", "spec", "les")
ALWAYS = ("ADR", "DDR")   # refused whatever their project
TOKEN = re.compile(r"(?<![A-Za-z0-9_-])((?:" + "|".join(PREFIXES) + r")-[A-Za-z0-9](?:[A-Za-z0-9_.-]*[A-Za-z0-9])?)")
WORD = re.compile(r"\w+")
MIN_WORDS = 4
WINDOW = 8


@dataclass
class Index:
    ids: dict[str, str] = field(default_factory=dict)                   # id -> what the finding says
    titles: dict[int, dict[tuple, str]] = field(default_factory=dict)   # window -> {its words: the ADR's id}
    firsts: set[str] = field(default_factory=set)                       # the first words of the windows
    own: list[str] = field(default_factory=list)                        # the public repo's own projects
    published: list[str] = field(default_factory=list)                  # the labels of the stores pushed with it
    errors: list[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.ids or self.titles)


def words(text: str) -> list[str]:
    return [w.lower() for w in WORD.findall(text)]


def _public_checkouts(p, name: str) -> list[Path]:
    """The checkouts of ``p``'s repos named (by name or folder) as the public repo's ``name``; [] when its repos
    cannot be read (a RepoError, a path on another drive: not this repo's project)."""
    from . import projects
    try:
        repos = projects.repos_of(p)
    except (ValueError, OSError):
        return []
    return [Path(r.path) for r in repos if name in (r.name.lower(), r.folder.lower())]


def own_projects(loaded: dict, slug: str) -> list[str]:
    """The projects of ``loaded`` with a repo (by name or folder) named as the public repo ``owner/name``."""
    name = slug.rsplit("/", 1)[-1].lower()
    return [pname for pname, p in loaded.items() if _public_checkouts(p, name)]


def _inside(path: Path, top: Path) -> bool:
    try:
        return path.resolve().is_relative_to(top.resolve())
    except OSError:
        return False


def published_stores(loaded: dict, stores: list, slug: str) -> list[str]:
    """The labels of ``stores`` pushed with the public repo ``slug``: a store of one of its own projects that lies in
    a checkout of that repo (a public brain's own ``notes/graph``), never one beside it."""
    name = slug.rsplit("/", 1)[-1].lower()
    tops = {pname: _public_checkouts(p, name) for pname, p in loaded.items()}
    return [label for label, store in stores
            if any(_inside(Path(store), top) for top in tops.get(label.split(":", 1)[0], []))]


_CACHE: dict[tuple, Index] = {}


def _stamp(stores: list) -> tuple:
    """What the index of ``stores`` depends on: each nodes file's path, size and time (a commit guard that runs
    twice in one process reads them once)."""
    out = []
    for _, store in stores:
        for f in sorted((Path(store) / "nodes").glob("*.yaml")):
            try:
                st = f.stat()
                out.append((str(f), st.st_size, st.st_mtime_ns))
            except OSError:
                out.append((str(f), -1, -1))
    return tuple(out)


def index(root: Path, slug: str) -> Index:
    """The ids and ADR titles a public repo ``slug`` refuses, read from every store of the registry at ``root``;
    kept for this process while no nodes file changes."""
    from . import crossstore, projects
    try:
        loaded = projects.load(root)
        stores = crossstore.stores(list(loaded.values()))
    except Exception as exc:   # noqa: BLE001 - an unreadable registry: said in the check's notes
        return Index(errors=[f"the personal graph's ids are not checked: the registry cannot be read ({exc})"])
    key = (str(root), slug.lower(), _stamp(stores))
    if key not in _CACHE:
        _CACHE.clear()
        _CACHE[key] = _build(loaded, stores, slug)
    return _CACHE[key]


def _build(loaded: dict, stores: list, slug: str) -> Index:
    from . import graph
    idx = Index()
    idx.own = own_projects(loaded, slug) if slug else []
    idx.published = published_stores(loaded, stores, slug) if slug else []
    for label, store in stores:
        project = label.split(":", 1)[0]
        if label in idx.published:   # pushed with the repo: its decisions, ids and titles are public already
            continue
        try:
            nodes = graph.node_index(store)
        except Exception as exc:   # noqa: BLE001 - a store that does not load: said, the others still read
            idx.errors.append(f"the ids of {label} are not checked: {type(exc).__name__}")
            continue
        for nid, (_, node) in nodes.items():
            kind = str(node.get("type") or "")
            if kind == "ADR" and isinstance(node.get("title"), str):
                add_title(idx, nid, node["title"])
            if not TOKEN.fullmatch(nid):
                continue
            if kind in ALWAYS:
                idx.ids.setdefault(nid, f"the private {kind} {nid} ({label})")
            elif project not in idx.own:
                idx.ids.setdefault(nid, f"the private id {nid} ({label}, not this repo's project)")
    return idx


CACHE_V = 1
CACHE_FILES = 20000        # past it, only the files of the stores read now are kept
RACY_NS = 2_000_000_000    # research_graph.yamlio's: a coarse file system clock ticks at 2 s


def _hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8", "surrogatepass")).hexdigest()[:16]


class Quick:
    """What :func:`find` takes in the place of an :class:`Index`: the hashes that say a line holds nothing, and where
    the whole index is read from when it may."""

    errors: tuple = ()

    def __init__(self, root: Path, slug: str, marks: set[str]):
        self.root, self.slug = root, slug
        self.marks = marks   # "i<hash>" an id refused; "t<n>:<hash>" a title's first n words; "f<hash>" its first word
        self.sizes = sorted({int(m[1:m.index(":")]) for m in marks if m[0] == "t"})
        self._firsts: dict[str, bool] = {}

    def __bool__(self) -> bool:
        return bool(self.marks)

    def may_hold(self, line: str) -> bool:
        """Whether ``line`` may hold an id or a title of the index: False only when :func:`find` finds nothing."""
        for m in TOKEN.finditer(line):
            token = m.group(1)
            while token:   # as _held
                if "i" + _hash(token) in self.marks:
                    return True
                token = token.rpartition(".")[0]
        w = words(line) if self.sizes else []
        for i, first in enumerate(w):
            if first not in self._firsts:
                self._firsts[first] = "f" + _hash(first) in self.marks
            if self._firsts[first] and any(i + k <= len(w) and f"t{k}:{_hash(' '.join(w[i:i + k]))}" in self.marks
                                           for k in self.sizes):
                return True
        return False


def quick(root: Path, slug: str) -> Index | Quick:
    """:func:`index` for one call of the guard hook: a :class:`Quick` from the hashes kept on disk, else (the registry or
    a nodes file does not read) the whole index, which says so."""
    from . import crossstore, projects
    try:
        loaded = projects.load(root)
        stores = crossstore.stores(list(loaded.values()))
        own = own_projects(loaded, slug) if slug else []
        published = published_stores(loaded, stores, slug) if slug else []
        marks: set[str] = set()
        for label, entries in _kept([(lab, Path(s)) for lab, s in stores if lab not in published]):
            mine = label.split(":", 1)[0] in own
            for e in entries:
                if e[0] == "o":   # an id refused but to its own project's repo
                    if not mine:
                        marks.add("i" + e[1:])
                else:
                    marks.add(e)
        return Quick(root, slug, marks)
    except Exception:   # noqa: BLE001 - whatever it is, the whole index judges the call and says what it could not read
        return index(root, slug)


def _kept(stores: list[tuple[str, Path]]) -> list[tuple[str, list[str]]]:
    """(label, the hashes of its nodes files) of each store, from the cache for each file whose size and time have not
    changed, else parsed and kept. Raises what a file that does not read raises."""
    from . import graph, paths
    cache = paths.brain_home() / "cache" / "private-ids.json"
    try:
        data = json.loads(cache.read_text(encoding="utf-8"))
        old = data["files"] if data.get("v") == CACHE_V and isinstance(data.get("files"), dict) else {}
    except (OSError, ValueError, LookupError, AttributeError):
        old = {}
    out, now, changed = [], {}, False
    for label, store in stores:
        entries: list[str] = []
        for path, size, mtime in _nodes_files(store / "nodes"):
            had = old.get(path)
            if isinstance(had, list) and len(had) == 3 and had[:2] == [size, mtime] and isinstance(had[2], str):
                now[path] = had
                entries += had[2].split()
                continue
            read_at = time.time_ns()
            got = _marks(graph.load_yaml_list(Path(path)))
            entries += got
            if read_at - mtime > RACY_NS:
                now[path] = [size, mtime, " ".join(got)]
                changed = True
        out.append((label, entries))
    if changed:
        if len(old) + len(now) <= CACHE_FILES:   # another registry's stores (a worktree's) keep theirs
            here = {os.path.dirname(p) for p in now}
            now = {**{p: e for p, e in old.items() if os.path.dirname(p) not in here}, **now}
        try:
            cache.parent.mkdir(parents=True, exist_ok=True)
            tmp = cache.with_name(f".{cache.name}.{os.getpid()}.tmp")
            tmp.write_text(json.dumps({"v": CACHE_V, "files": now}), encoding="utf-8")
            os.replace(tmp, cache)
        except OSError:   # not kept: the next call parses again
            pass
    return out


def _nodes_files(folder: Path) -> list[tuple[str, int, int]]:
    """(path, size, mtime_ns) of the files brain.graph.node_index reads in ``folder``: one listing, which gives the sizes and
    times on Windows without opening each file."""
    try:
        with os.scandir(folder) as found:
            files = [(e.path, e.stat()) for e in found if os.path.normcase(e.name).endswith(".yaml")]
    except (FileNotFoundError, NotADirectoryError):
        return []
    return [(p, st.st_size, st.st_mtime_ns) for p, st in files]


def _marks(nodes: list) -> list[str]:
    """The hashes of a nodes file's ids and ADR titles, as :func:`_build` takes them: "i" an ADR's or DDR's id, "o" any
    other, "t<n>:" a title's window, "f" its first word."""
    idx, out = Index(), []
    for n in nodes:
        if not (isinstance(n, dict) and n.get("id")):
            continue
        nid, kind = str(n["id"]), str(n.get("type") or "")
        if kind == "ADR" and isinstance(n.get("title"), str):
            add_title(idx, nid, n["title"])
        if TOKEN.fullmatch(nid):
            out.append(("i" if kind in ALWAYS else "o") + _hash(nid))
    out += [f"t{k}:{_hash(' '.join(key))}" for k, keys in idx.titles.items() for key in keys]
    return out + ["f" + _hash(w) for w in idx.firsts]


def add_title(idx: Index, nid: str, title: str) -> None:
    """Refuse the ADR ``nid``'s ``title`` in ``idx``: its first :data:`WINDOW` words, when it has :data:`MIN_WORDS`
    or more (brain.pins checks an alias against its project's decisions with it too)."""
    w = words(title)
    if len(w) >= MIN_WORDS:
        key = tuple(w[:WINDOW])
        idx.titles.setdefault(len(key), {}).setdefault(key, nid)
        idx.firsts.add(key[0])


def _held(token: str, idx: Index) -> str:
    """The id of ``idx`` that ``token`` is, or that it starts with before a ``.`` (a file name: ``adr-x.md``)."""
    while token:
        if token in idx.ids:
            return token
        token = token.rpartition(".")[0]
    return ""


def find(line: str, idx: Index | Quick) -> list[str]:
    """What ``line`` holds of ``idx``: the private ids, then the ADR titles, each said once."""
    if isinstance(idx, Quick):
        if not idx.may_hold(line):
            return []
        idx = index(idx.root, idx.slug)
    out = [idx.ids[nid] for m in TOKEN.finditer(line) if (nid := _held(m.group(1), idx))]
    if idx.titles:
        w = words(line)
        for i, first in enumerate(w):
            if first not in idx.firsts:
                continue
            for k, keys in idx.titles.items():
                nid = keys.get(tuple(w[i:i + k])) if i + k <= len(w) else None
                if nid:
                    out.append(f"the title of the private ADR {nid}")
    return list(dict.fromkeys(out))
