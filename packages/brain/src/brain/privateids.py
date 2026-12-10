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
"""

from __future__ import annotations

import re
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


def find(line: str, idx: Index) -> list[str]:
    """What ``line`` holds of ``idx``: the private ids, then the ADR titles, each said once."""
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
