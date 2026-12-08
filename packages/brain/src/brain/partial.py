"""A machine that holds part of the registry (a partial machine): wi-brain-check-partial-machine,
wi-brain-sync-partial-machine and wi-brain-refresh-missing-repo, one cause.

A second machine (a server, a laptop, a container) often clones only some of the registry's projects
(``projects.yaml``): their roots are not there, so their stores and repos cannot be read. ``brain status``, ``health``
and ``resume`` already say « not on this machine »; ``check``, ``sync`` and ``refresh`` say it too, once, and act on it:

- :func:`absent` and :func:`summary`: the registered projects whose root is not on this machine, said in one line by
  ``brain check``, ``sync`` and ``refresh`` (never when every root is here).
- :func:`load`: whether a store's graph loads here, with the other stores' nodes its edges name (brain.crossstore),
  and the ids its edges name that no store on this machine holds (:attr:`Load.unknown`).
- ``brain sync`` never rewrites a generated view (the board, the module, plan, tech and docs views, FEATURES.md, the
  reference, the README, the render) from a store that does not load because an edge names an id no store here
  holds: the store's own passes, derived from its files, still run (the graph sync, the records', links' and
  projects' nodes), the views are left as they are and the line says why. Not a failure of the sync when only that
  keeps it from loading while a project is absent; a failure otherwise. A store that does not load for another reason
  only is synced as before (its check says why).
- ``brain check`` (and ``refresh``'s check) without ``--all``, on a machine where a project is absent: the edges whose
  end is in no store here are set aside as « not on this machine » (:func:`aside`: research_graph check is given those
  ids as another store's, labelled :data:`LABEL`), and every other check of the store still runs. ``brain check
  --all`` stays strict: the merger's machine holds every project, and an edge to an id in no store is an error there.
- The links graph (brain.links): a repo of the project whose checkout is not here keeps its previous Doc, Test and
  Workflow nodes and their edges (:func:`keep_previous`), said, instead of being dropped from the generated files.
"""

from __future__ import annotations

import os
import re
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from . import projects

LABEL = "not-on-this-machine"   # research_graph's --foreign-store label of the ids set aside
_UNKNOWN = re.compile(r"^edge .*: unknown (?:source|target) '([^']*)'")


def absent(root: Path | None) -> list[projects.Project]:
    """The registered projects (writable ones: brain.projects.load) whose root is not a folder on this machine, in the
    registry's order; [] when the registry does not load (its own check says why)."""
    try:
        projs = projects.load(root)
    except Exception:  # noqa: BLE001 - a registry that does not load: its check says why, nothing is absent here
        return []
    return [p for p in projs.values() if not p.root.is_dir()]


def _base(root: Path | None) -> Path | None:
    """The folder the registry's relative paths are read from, as the owner reads them: the main checkout of the
    registry's folder (a worktree's ``../x`` is its main checkout's sibling, brain.projects)."""
    f = projects.registry_file(root)
    if f is None:
        return root
    from . import paths
    return paths.main_checkout(f.parent) or f.parent


def _shown(path: Path, base: Path | None) -> str:
    """``path`` relative to ``base`` when it can be (``../lab``), else as it is."""
    if base is None:
        return str(path)
    try:
        return Path(os.path.relpath(path, base)).as_posix()
    except ValueError:   # another drive
        return str(path)


def clones(root: Path | None) -> list[dict]:
    """The checkouts a second machine needs for the registry and that this one lacks: each project whose root is not
    here, then each repo (``repos:``) of a project here whose checkout is not; {project, kind (root or repo), name,
    path (absolute), shown (relative to the registry's folder)}. What ``brain projects --absent`` and the installer's
    plan list (wi-brain-refresh-missing-repo)."""
    try:
        projs = list(projects.load(root).values())
    except Exception:  # noqa: BLE001 - a registry that does not load: its check says why
        return []
    base, out, seen = _base(root), [], set()
    for p in projs:
        if not p.root.is_dir():
            out.append({"project": p.name, "kind": "root", "name": p.name, "path": str(p.root),
                        "shown": _shown(p.root, base)})
            seen.add(projects._norm(p.root))
            continue
        try:
            repos = projects.repos_of(p)
        except projects.RepoError:
            continue
        for r in repos:
            key = projects._norm(r.path)
            if key in seen or r.path.is_dir():
                continue
            seen.add(key)
            out.append({"project": p.name, "kind": "repo", "name": r.name, "path": str(r.path),
                        "shown": _shown(r.path, base)})
    return out


def summary(root: Path | None) -> str:
    """One line naming the registered projects not on this machine, '' when every root is here."""
    gone = absent(root)
    if not gone:
        return ""
    base = _base(root)
    names = ", ".join(f"{p.name} ({_shown(p.root, base)})" for p in gone)
    return (f"not on this machine: {len(gone)} project(s) of the registry, {names}: their stores and repos are not "
            "read here: check sets aside an edge to an id no store here holds, and sync leaves the views of a store "
            "that does not load as they are (brain check --all, on a machine that holds them all, stays strict)")


@dataclass
class Load:
    """What loading a store here found: ``errors`` (research_graph's), ``unknown`` the ids its edges name that no store
    on this machine holds, ``absent`` the projects not on this machine."""
    errors: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    absent: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def only_absent(self) -> bool:
        """It does not load only because its edges name ids no store here holds, while a project is absent: those
        ids may be that project's (not on this machine), not an error of the store."""
        return bool(self.errors) and bool(self.absent) and all(_UNKNOWN.match(e) for e in self.errors)

    def line(self, label: str) -> str:
        """What sync says of a store that does not load: why its views are left as they are."""
        if self.only_absent:
            return (f"{label}: its graph does not load here: {len(self.errors)} edge(s) name {len(self.unknown)} "
                    f"id(s) no store on this machine holds ({_some(self.unknown)}), in the stores of the "
                    f"{len(self.absent)} project(s) not on this machine: its views are left as they are, not a "
                    "failure")
        return (f"{label}: its graph does not load ({len(self.errors)} error(s): {'; '.join(self.errors[:2])}; brain "
                "check says why): its views are left as they are")


def _some(ids: list[str], n: int = 3) -> str:
    return ", ".join(ids[:n]) + (f" and {len(ids) - n} more" if len(ids) > n else "")


def load(root: Path | None, store: Path) -> Load | None:
    """Whether ``store``'s graph loads here, with the other stores' nodes its edges name (brain.crossstore); None when
    research_graph is not in this Python (nothing is judged then)."""
    try:
        import yaml
        from research_graph.loader import ValidationError, load_store
    except ImportError:
        return None
    from . import crossstore
    try:
        foreign = crossstore.foreign_nodes(root, store)
    except (OSError, ValueError):   # an unreadable registry: the store alone
        foreign = None
    try:
        load_store(store, foreign=foreign)
    except ValidationError as exc:
        errors = [str(e) for e in exc.errors]
    except (yaml.YAMLError, OSError, ValueError) as exc:
        errors = [str(exc)]
    else:
        return Load()
    unknown = sorted({m.group(1) for m in map(_UNKNOWN.match, errors) if m})
    return Load(errors, unknown, [p.name for p in absent(root)])


def for_check(root: Path | None, store: Path, strict: bool) -> Load | None:
    """:func:`load` for brain check, None under ``strict`` (check --all) or when every project is here: the store is
    then checked as it always was, and not loaded once more."""
    return None if strict or not absent(root) else load(root, store)


@contextmanager
def aside(rep: Load | None):
    """research_graph's options that set aside the ids a store's edges name and no store here holds (``rep``, of
    :func:`for_check`), while a project is absent: a temporary store of those ids, labelled :data:`LABEL`, with the
    line that says so; ([], '') for None, a store that loads, or no project absent. Used as a context: the temporary
    store lives while research_graph check runs."""
    if rep is None or not rep.unknown or not rep.absent:
        yield [], ""
        return
    import yaml
    with tempfile.TemporaryDirectory(prefix="brain-aside-") as tmp:
        (Path(tmp) / "nodes").mkdir()
        nodes = [{"id": nid, "title": "not on this machine"} for nid in rep.unknown]
        (Path(tmp) / "nodes" / "aside.yaml").write_text(yaml.safe_dump(nodes, sort_keys=False), encoding="utf-8")
        refs = sum(1 for e in rep.errors if _UNKNOWN.match(e))
        yield (["--foreign-store", f"{LABEL}={tmp}"],
               f"not on this machine: {refs} edge(s) name {len(rep.unknown)} id(s) no store here holds "
               f"({_some(rep.unknown)}), set aside, not counted as errors: the stores of the {len(rep.absent)} "
               "project(s) not on this machine may hold them (brain check --all, on a machine that holds them all, "
               "checks them)")


def keep_previous(previous: tuple[list[dict], list[dict]], repos: list[str], now_ids: set[str],
                  hand_ids: set[str]) -> tuple[list[dict], list[dict]]:
    """The generated links of ``repos`` (not on this machine) kept from ``previous`` (the nodes and edges the
    generated files hold): their Doc, Test and Workflow nodes (ids ``<kind>:<repo>:...``), and the edges that touch
    one of them, an edge kept only when its other end is still a node of the store (``hand_ids``) or of the links
    (``now_ids`` and the kept nodes). Brain.links merges them into the derivation."""
    keys = {r.lower() for r in repos}

    def of_missing(nid: str) -> bool:
        parts = str(nid).split(":", 2)
        return len(parts) == 3 and parts[1].lower() in keys

    nodes = [n for n in previous[0] if isinstance(n, dict) and of_missing(n.get("id", "")) and n["id"] not in now_ids]
    ids = now_ids | hand_ids | {n["id"] for n in nodes}
    edges = [e for e in previous[1] if isinstance(e, dict)
             and (of_missing(e.get("from", "")) or of_missing(e.get("to", "")))
             and e.get("from") in ids and e.get("to") in ids]
    return nodes, edges
