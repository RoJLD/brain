"""Which YAML files the memo may keep on disk (wi-brain-perf-budgets): research_graph.yamlio's disk cache, opened by
brain.cli on ``<BRAIN_HOME>/cache/yaml``, writes a parsed file there only when its class is private or below.

A file's class is the strictest of (as brain.jsonld's ``store_class`` reads a store's, file by file):

- config.json ``classes.stores``: the first store whose glob matches the file's path relative to the config's repo,
  and relative to the repo that holds the file (a worktree of a project's repo is classed as its main checkout:
  ``records/ddr/**`` is confidential in either);
- the store declared by the deepest machine path that holds it (``$BRAIN_HOME/...``, ``~/...``: sealed ones), a file of
  a worktree read at its place in the main checkout too (wi-brain-cache-worktree-of-sealed-path);
- the class floor (brain.classes ``floor``, along the scope tree) of every registered project whose repo holds the
  file (its root's, or one of its stores'; a worktree counts as its main checkout). A root or a store in no git
  checkout is its own place: its floor holds every file under it, and a glob is read from such a root as from a repo
  (wi-brain-sealed-caches-without-git).

A file no store classes is private, as in brain.jsonld (and every file, on a machine with no config.json at all). It
fails closed: when a config.json is named or found but cannot be read, when its classes are malformed, or when the
registry or the scope tree cannot be read, no file goes to disk; a project whose floor cannot be read keeps its
repo's files in memory; a file whose class cannot be read stays in memory. Memory holds every file whatever its class
(the per-process memo).

The read index (research_graph.snapshots, ``<BRAIN_HOME>/cache/index``) takes the same gate with a higher ceiling,
:data:`INDEX_CEILING` (the owner's answer of 2026-12-15): a result built from confidential
files may be kept there, as brain graphs search indexes a confidential store under the cache, when the index's own
folder is of class sealed or stricter (its declared machine store, else the engine stores' floor, sealed). A sealed,
resident, secret, tenant or unknown class never goes to disk, and neither does anything when the folder is classed
looser than sealed (the ceiling falls back to private).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

CEILING = "private"   # the strictest class a YAML cache entry may hold
INDEX_CEILING = "confidential"   # the read index's (the owner, 2026-12-15), in a folder of class sealed or stricter
INDEX_FOLDER_MIN = "sealed"      # the loosest class the index's folder may have for INDEX_CEILING to hold
_FAIL = "sealed"      # the class of what cannot be read: never on disk
# how file_class reads the classes, part of the fingerprint: raise it when a file's class may come out stricter than
# before, so that a snapshot an older engine wrote is asked about again (2: a project in no git checkout, a worktree of
# a repo under a sealed machine path; 3: a worktree of a repo nested in the config's, a bare repository's worktrees)
RULES = 3


def gate(root: Path | None) -> Callable[[str], bool]:
    """``allow(path)`` for research_graph.yamlio.disk_cache, from config.json and the registry found from ``root``
    (read at its first call, once per process)."""
    return gates(root)[0]


def gates(root: Path | None, index: Path | None = None) -> tuple[Callable[[str], bool], Callable[[str], bool]]:
    """(the YAML cache's ``allow``, ceiling :data:`CEILING`; the read index's, ceiling :data:`INDEX_CEILING` when
    ``index``, its folder, is classed sealed or stricter, else :data:`CEILING`), one reading of the classes shared by
    both (at the first call of either, once per process)."""
    state: dict = {}

    def built() -> None:
        if "classify" not in state:
            # building it reads config.json, the registry and the scope tree through the same memo: those reads stay
            # in memory, never on disk, while the classes are not known yet
            state["classify"], state["fingerprint"] = _unknown, _no_fingerprint
            state["classify"], state["index_ceiling"], state["fingerprint"] = _classifier(root, index)

    def classify(path: str) -> str | None:
        built()
        return state["classify"](path)

    def allow(path: str) -> bool:
        return _fits(classify(path), CEILING)

    def allow_index(path: str) -> bool:
        cls = classify(path)
        return _fits(cls, state.get("index_ceiling", CEILING))

    def fingerprint(folders) -> str | None:
        """A digest of everything the verdict on the files of ``folders`` depends on but their names (the classes
        declared, the machine paths, the projects' floors, the ceiling, each folder resolved and its repo); None when
        the classes cannot be read. The same files under the same fingerprint get the same verdict
        (research_graph.snapshots reads a snapshot without asking the gate about each file again)."""
        built()
        return state["fingerprint"](folders)

    allow_index.fingerprint = fingerprint
    return allow, allow_index


def _unknown(path: str) -> str | None:
    return None


def _no_fingerprint(folders) -> str | None:
    return None


def _fits(cls: str | None, ceiling: str) -> bool:
    """Whether a file of class ``cls`` (None: it cannot be read) may go to disk under ``ceiling``: a tenant's store
    never (it is sealed to its own recipients), any other class up to the ceiling."""
    from . import classes
    if cls is None or cls.startswith(classes.TENANT):
        return False
    return _rank(cls) <= _rank(ceiling)


def _classifier(root: Path | None, index: Path | None) -> tuple[Callable[[str], str | None], str, Callable]:
    """(a file's class, None when it cannot be read; the read index's ceiling; the fingerprint of a verdict, see
    :func:`gates`). Classes that cannot be read: every file None and no fingerprint (fail closed)."""
    try:
        from . import classes, config, projects
        cfg = config.load(root)
        if cfg.error:   # a config.json found but unreadable (or behind its engine): its classes are unknown
            raise ValueError(cfg.error)
        declared, problems = classes.stores(cfg)
        if problems:
            raise ValueError(problems[0])
        cfg_root = Path(cfg.root).resolve()
        machines = machine_bases(declared)
        loaded = projects.load(root)
        floors, plain = repo_floors(cfg, root, loaded), _plain_roots([p.root for p in loaded.values()])
        ceiling = INDEX_CEILING if index is not None and _rank(folder_class(index, machines)) >= _rank(
            INDEX_FOLDER_MIN) else CEILING
    except Exception:  # noqa: BLE001 - classes unknown: nothing on disk (fail closed)
        return _unknown, CEILING, _no_fingerprint
    seen: dict[str, str | None] = {}
    memo: dict = {}

    def classify(path: str) -> str | None:
        if path not in seen:
            try:
                seen[path] = file_class(Path(path), declared, cfg_root, machines, floors, memo, plain)
            except Exception:  # noqa: BLE001 - a class that cannot be read: memory only
                seen[path] = None
        return seen[path]

    import hashlib
    base = repr(([(d.name, d.cls, list(d.globs), list(d.machine)) for d in declared],
                 [(str(b), c) for b, c in machines], sorted(floors.items()), str(cfg_root), ceiling, CEILING,
                 RULES))

    def fingerprint(folders) -> str | None:
        try:
            places = []
            for f in folders:
                d = _resolved_dir(Path(f))
                top, main = repo_of(d)
                places.append((str(d), str(top), str(main), [str(r) for r in plain(d)] if top is None else []))
            return hashlib.blake2b(repr((base, places)).encode("utf-8"), digest_size=16).hexdigest()
        except Exception:  # noqa: BLE001 - no fingerprint: each file is asked about
            return None
    return classify, ceiling, fingerprint


def folder_class(folder: Path, machines: list[tuple[Path, str]]) -> str:
    """The class of an engine folder under BRAIN_HOME (the read index's): the store of the deepest declared machine
    path that holds it, else the floor of the engine's own stores (brain.classes FLOOR, sealed: COMPAT-6)."""
    from . import classes
    p = folder.resolve()
    holders = [(len(base.parts), cls) for base, cls in machines if _rel(p, base) is not None]
    return max(holders)[1] if holders else classes.FLOOR


def machine_bases(declared: list) -> list[tuple[Path, str]]:
    """Each declared machine path ($BRAIN_HOME/..., ~/...), expanded and resolved once, and its store's class
    (brain.classes.machine_bases)."""
    from . import classes
    return [(base, s.cls) for base, s in classes.machine_bases(declared)]


def file_class(f: Path, declared: list, cfg_root: Path, machines: list[tuple[Path, str]],
               floors: dict[str, str], memo: dict | None = None,
               plain: Callable[[Path], list[Path]] = lambda folder: []) -> str:
    """The strictest class of the file ``f``: its declared stores' (the globs, read against the config's repo and
    its own, the config's also for the same file of the main checkout when ``f`` is in a worktree, or outside any
    checkout the project roots ``plain`` gives, :func:`_plain_roots`; the deepest machine path that holds it, and
    that holds the same file in the main checkout when ``f`` is in a worktree) and the floors over its folder
    (:func:`_floors_over`). ``memo``, kept by the caller for one ``machines``, ``floors`` and ``plain``,
    holds what each folder decides."""
    from . import classes
    p = _resolved(f)
    folder = str(p.parent)
    known = memo.get(folder) if memo is not None else None
    if known is None:
        top, main = repo_of(p.parent)
        places = [p.parent] if main == top else [p.parent, main / p.parent.relative_to(top)]
        known = ([b for b in (cfg_root, top) if b is not None and _rel(p.parent, b) is not None]
                 + (plain(p.parent) if top is None else []),
                 # a machine path holds the file when it holds its folder, or is the file itself (below)
                 [(d, [(len(base.parts), cls) for base, cls in machines if _rel(d, base) is not None])
                  for d in places],
                 _floors_over(p.parent, main, floors),
                 # a worktree of a repo nested in the config's: a glob of the config names the main checkout's place
                 [(d, b) for d in places[1:] for b in dict.fromkeys((cfg_root, repo_of(cfg_root)[1]))
                  if b is not None and _rel(d, b) is not None])
        if memo is not None:
            memo[folder] = known
    bases, places, over, nested = known
    rels = {rel for base in bases if (rel := _rel(p, base)) is not None}
    found = [s.cls for rel in rels
             if (s := classes.store_of(declared, rel, p.parents[rel.count("/")]) if declared else None) is not None]
    found += [s.cls for d, base in nested
              if (s := classes.store_of(declared, _rel(d / p.name, base), base) if declared else None) is not None]
    names = memo.get("\0names") if memo is not None else None
    if names is None:   # each machine path's last name, case-folded once
        names = [(os.path.normcase(base.name), base, cls) for base, cls in machines]
        if memo is not None:
            memo["\0names"] = names
    name = os.path.normcase(p.name)
    for d, above in places:
        holders = above + [(len(base.parts), cls) for last, base, cls in names
                           if last == name and _rel(d / p.name, base) == "."]
        if holders:
            found.append(max(holders)[1])   # the deepest machine path's store, as brain.jsonld reads it
    # the strictest; a tenant's store wins a tie with confidential (it ranks as confidential but is sealed to its own
    # recipients: never on disk, whatever else classes the file)
    return max(found + over, key=lambda c: (_rank(c), c.startswith("tenant:")), default="private")


def _floors_over(folder: Path, main: Path | None, floors: dict[str, str]) -> list[str]:
    """The floors (:func:`repo_floors`) whose place holds ``folder`` or ``main``, its main checkout (None outside
    any): by path, so a project in no git checkout keeps its floor, over a checkout inside its folder too."""
    return [cls for place, cls in floors.items()
            if any(_rel(d, Path(place)) is not None for d in (folder, main) if d is not None)]


# a folder's resolved path, once per process: a store's hundreds of files share a few folders, and Path.resolve() is a
# system call per component on Windows
_DIRS: dict[str, Path] = {}


def _resolved(f: Path) -> Path:
    """``f.resolve()``, its folder resolved once per process; a file that is itself a link is resolved whole."""
    if f.is_symlink():
        return f.resolve()
    return _resolved_dir(f.parent) / f.name


def _resolved_dir(d: Path) -> Path:
    key = str(d)
    if key not in _DIRS:
        _DIRS[key] = d.resolve()
    return _DIRS[key]


def _rel(p: Path, base: Path) -> str | None:
    """``p`` relative to ``base`` as a /-separated path ("." for ``base`` itself), or None outside it: the same answer
    as ``p.relative_to(base)`` and ``base in p.parents``, by comparing the paths' parts (case-folded on Windows, as
    pathlib compares them) instead of building every parent."""
    pp, bp = p.parts, base.parts
    if len(bp) > len(pp):
        return None
    fold = os.path.normcase
    if any(fold(a) != fold(b) for a, b in zip(pp, bp)):
        return None
    return "/".join(pp[len(bp):]) or "."


def repo_floors(cfg, root: Path | None, loaded: dict | None = None) -> dict[str, str]:
    """{a repo's main checkout, or a root or store in no checkout: the strictest class floor of the registered projects
    whose root or a store is in it} (brain.classes ``floor``, the scope tree read once); a project whose floor cannot be
    read gives its repo the class of what cannot be read (sealed). ``loaded``: the registry, when the caller read it.
    Raises when the registry or the scope tree cannot be read."""
    from . import classes, projects, scopes
    classes.scope_nodes(cfg)   # raises on a scopes.yaml that cannot be read (fail closed)
    tree = scopes.load(cfg.root, cfg)
    out: dict[str, str] = {}
    for name, project in (projects.load(root) if loaded is None else loaded).items():
        try:
            floor = _floor(tree, name)
        except Exception:  # noqa: BLE001 - a floor that cannot be read: its repo stays in memory
            floor = _FAIL
        if not floor:
            continue
        places = [Path(project.root)]
        try:
            places += [Path(s) for s in projects.stores_of(project)]
        except Exception:  # noqa: BLE001 - its root still carries the floor
            pass
        for place in places:
            main = repo_of(place.resolve())[1] or place.resolve()
            key = str(main)
            if key not in out or _rank(floor) > _rank(out[key]):
                out[key] = floor
    return out


def _plain_roots(roots: list[Path]) -> Callable[[Path], list[Path]]:
    """``plain(folder)``: those of the registered projects' ``roots`` that hold ``folder``, a folder in no git
    checkout: a glob is read from each as from a checkout's top. They are resolved at the first such folder: a command
    whose YAML files are all in checkouts pays nothing."""
    known: list[Path] = []

    def plain(folder: Path) -> list[Path]:
        if not known:
            known.extend(sorted({Path(r).resolve() for r in roots}))
        return [r for r in known if _rel(folder, r) is not None]
    return plain


def _floor(tree, project: str) -> str:
    """brain.classes ``floor`` of ``project`` on a scope tree already read: the strictest along its scope chain."""
    from . import classes, scopes
    project = tree.canonical(project)
    best = ""
    for _node, f in scopes.floors(tree, project) if project in tree.nodes else []:
        if f in classes.CLASSES and (not best or classes.RANK[f] > classes.RANK[best]):
            best = f
    return best


_REPOS: dict[str, tuple[Path | None, Path | None]] = {}


def repo_of(folder: Path) -> tuple[Path | None, Path | None]:
    """(the top of the git checkout that holds ``folder``, its main checkout: the same, or for a worktree the
    checkout its ``.git`` file points into, or the bare repository); (None, None) outside any."""
    key = str(folder)
    if key in _REPOS:
        return _REPOS[key]
    found: tuple[Path | None, Path | None] = (None, None)
    for d in (folder, *folder.parents):
        git = d / ".git"
        if git.is_dir():
            found = (d, d)
            break
        if git.is_file():
            target = git.read_text(encoding="utf-8").strip().removeprefix("gitdir:").strip()
            gitdir = (d / target).resolve()
            main = d
            if gitdir.parent.name == "worktrees":   # <main>/.git/worktrees/<name>; a bare repository is its own place
                common = gitdir.parents[1]
                main = common.parent if common.name == ".git" else common
            found = (d, main)
            break
    _REPOS[key] = found
    return found


def _rank(cls: str) -> int:
    from . import classes
    if cls.startswith(classes.TENANT):
        return classes.RANK["confidential"]
    return classes.RANK.get(cls, len(classes.RANK))   # a class this engine does not know: past the strictest
