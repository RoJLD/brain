"""Which YAML files the memo may keep on disk (wi-brain-perf-budgets): research_graph.yamlio's disk cache, opened by
brain.cli on ``<BRAIN_HOME>/cache/yaml``, writes a parsed file there only when its class is private or below.

A file's class is the strictest of (as brain.jsonld's ``store_class`` reads a store's, file by file):

- config.json ``classes.stores``: the first store whose glob matches the file's path relative to the config's repo,
  and relative to the repo that holds the file (a worktree of a project's repo is classed as its main checkout:
  ``records/ddr/**`` is confidential in either);
- the store declared by the deepest machine path that holds it (``$BRAIN_HOME/...``, ``~/...``: sealed ones);
- the class floor (brain.classes ``floor``, along the scope tree) of every registered project whose repo holds the
  file (its root's, or one of its stores'; a worktree counts as its main checkout).

A file no store classes is private, as in brain.jsonld (and every file, on a machine with no config.json at all). It
fails closed: when a config.json is named or found but cannot be read, when its classes are malformed, or when the
registry or the scope tree cannot be read, no file goes to disk; a project whose floor cannot be read makes its repo's files stay in memory;
a file whose class cannot be read stays in memory. Memory holds every file whatever its class (the per-process memo).
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

CEILING = "private"   # the strictest class a disk entry may hold
_FAIL = "sealed"      # the class of what cannot be read: never on disk


def gate(root: Path | None) -> Callable[[str], bool]:
    """``allow(path)`` for research_graph.yamlio.disk_cache, from config.json and the registry found from ``root``
    (read at its first call, once per process)."""
    state: dict[str, Callable[[str], bool]] = {}

    def allow(path: str) -> bool:
        if "check" not in state:
            # building it reads config.json, the registry and the scope tree through the same memo: those reads stay
            # in memory, never on disk, while the classes are not known yet
            state["check"] = _deny
            state["check"] = _checker(root)
        return state["check"](path)
    return allow


def _deny(path: str) -> bool:
    return False


def _checker(root: Path | None) -> Callable[[str], bool]:
    try:
        from . import classes, config
        cfg = config.load(root)
        if cfg.error:   # a config.json found but unreadable (or behind its engine): its classes are unknown
            raise ValueError(cfg.error)
        declared, problems = classes.stores(cfg)
        if problems:
            raise ValueError(problems[0])
        cfg_root = Path(cfg.root).resolve()
        machines = machine_bases(declared)
        floors = repo_floors(cfg, root)
    except Exception:  # noqa: BLE001 - classes unknown: nothing on disk (fail closed)
        return _deny
    seen: dict[str, bool] = {}

    def check(path: str) -> bool:
        if path not in seen:
            try:
                cls = file_class(Path(path), declared, cfg_root, machines, floors)
                seen[path] = _rank(cls) <= _rank(CEILING)
            except Exception:  # noqa: BLE001 - a class that cannot be read: memory only
                seen[path] = False
        return seen[path]
    return check


def machine_bases(declared: list) -> list[tuple[Path, str]]:
    """Each declared machine path ($BRAIN_HOME/..., ~/...), expanded and resolved once, and its store's class; one
    whose home cannot be found matches nothing (brain.jsonld.machine_store)."""
    from . import classes
    out = []
    for s in declared:
        for m in s.machine:
            try:
                out.append((classes.expand(m).resolve(), s.cls))
            except (OSError, RuntimeError):
                continue
    return out


def file_class(f: Path, declared: list, cfg_root: Path, machines: list[tuple[Path, str]],
               floors: dict[str, str]) -> str:
    """The strictest class of the file ``f``: its declared stores' (the globs, read against the config's repo and
    its own; the deepest machine path that holds it) and its repo's floor."""
    from . import classes
    p = f.resolve()
    top, main = repo_of(p.parent)
    rels = {p.relative_to(base).as_posix() for base in (cfg_root, top) if base is not None and p.is_relative_to(base)}
    found = [s.cls for rel in rels if (s := classes.store_of(declared, rel) if declared else None) is not None]
    holders = [(len(base.parts), cls) for base, cls in machines if base == p or base in p.parents]
    if holders:
        found.append(max(holders)[1])   # the deepest machine path's store, as brain.jsonld reads it
    if main is not None and str(main) in floors:
        found.append(floors[str(main)])
    return max(found, key=_rank, default="private")


def repo_floors(cfg, root: Path | None) -> dict[str, str]:
    """{a repo's main checkout: the strictest class floor of the registered projects whose root or a store is in it}
    (brain.classes ``floor``, the scope tree read once); a project whose floor cannot be read gives its repo the class
    of what cannot be read (sealed). Raises when the registry or the scope tree cannot be read."""
    from . import classes, projects, scopes
    classes.scope_nodes(cfg)   # raises on a scopes.yaml that cannot be read (fail closed)
    tree = scopes.load(cfg.root, cfg)
    out: dict[str, str] = {}
    for name, project in projects.load(root).items():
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
    checkout its ``.git`` file points into); (None, None) outside any."""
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
            main = gitdir.parents[2] if gitdir.parent.name == "worktrees" else d   # <main>/.git/worktrees/<name>
            found = (d, main)
            break
    _REPOS[key] = found
    return found


def _rank(cls: str) -> int:
    from . import classes
    if cls.startswith(classes.TENANT):
        return classes.RANK["confidential"]
    return classes.RANK.get(cls, len(classes.RANK))   # a class this engine does not know: past the strictest
