"""A partial machine (one with only some of the registry's projects): wi-brain-check-partial-machine,
wi-brain-sync-partial-machine and wi-brain-refresh-missing-repo, one cause.

A second machine (a server, a laptop, a container) often clones only some of the registry's projects
(``projects.yaml``): their roots are not there, so their stores and repos cannot be read. ``brain status``, ``health``
and ``resume`` already say « not on this machine »; ``check``, ``sync`` and ``refresh`` say it too, once, and act on it:

- :func:`absent` and :func:`summary`: the registered projects whose root is not on this machine, said in one line by
  ``brain check``, ``sync`` and ``refresh`` (never when every root is here).
- :func:`load`: whether a store's graph loads here, with the other stores' nodes its edges name (brain.crossstore),
  and the ids its edges name that no store on this machine holds (:attr:`Load.unknown`); of those, the ids of a
  project not on this machine: an id that bears its name (:func:`bearer`, :attr:`Load.owners`).
- ``brain sync`` never rewrites a view derived from the graph (the board, the module, plan, tech and docs views,
  FEATURES.md, the reference, the README) of a store that does not load because an edge names an id no store here
  holds: the store's own passes, derived from its files, still run (the graph sync, the records', links' and
  projects' nodes), and so do the views that do not read its graph (the render, AGENTS.md, the decision queue); the
  graph's views are left as they are and the line says why. Not a failure of the sync when every such id is an absent
  project's; a failure otherwise (a typo). A store that does not load for another reason only (an edge to an alias of
  its own node among them: research_graph's error then goes on with its hint) is synced as before (its check says why).
- ``brain check`` (and ``refresh``'s check) without ``--all``, on a machine where a project is absent: an edge whose
  end is in no store here and bears an absent project's name is set aside as « not on this machine » (:func:`aside`:
  research_graph check is given those ids as another store's, labelled :data:`LABEL`), and every other check of the
  store still runs; any other unknown id is an error as before. ``brain check --all`` stays strict: the merger's
  machine holds every project, and an edge to an id in no store is an error there.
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
# research_graph's error for an edge's end no store holds, the id last: an error that goes on after it (an alias hint,
# « (an alias of 'x': ...) », research_graph.aliases.hint) names one of the store's own nodes, never set aside
_UNKNOWN = re.compile(r"^edge .*: unknown (?:source|target) '([^']*)'$")
_TOKENS = re.compile(r"[a-z0-9]+")


def _key(name: str) -> str:
    """A project's name as an id bears it: lower case, its separators dropped (data-studio: datastudio)."""
    return "".join(_TOKENS.findall(name.lower()))


def _spans(tokens: list[str], keys: dict[str, str]) -> list[tuple[int, int, str]]:
    """Each run of ``tokens`` that is a name of ``keys`` (its separators dropped): (first, end, name)."""
    longest = max(map(len, keys), default=0)
    out = []
    for i in range(len(tokens)):
        joined = ""
        for j in range(i, len(tokens)):
            joined += tokens[j]
            if len(joined) > longest:
                break
            if joined in keys:
                out.append((i, j + 1, keys[joined]))
    return out


def bearer(nid: str, names: list[str], present: list[str] = ()) -> str:
    """The project of ``names`` (the absent ones) whose name ``nid`` bears as one or more whole segments of the id,
    separators aside (``wi-lab-datastudio-packaging`` and ``wi-data-studio-x`` bear data-studio, ``wi-datastudios``
    does not), the longest first; '' when it bears none. A name of ``present`` (the projects here) that spans more of
    the id over it wins: with lab absent and lab-tools here, ``wi-lab-tools-tpyo`` is lab-tools', not set aside. The
    registry declares no id prefix: by convention a project's ids name it, and this is how an id no store here holds is
    read as an absent project's rather than a typo of the store's own."""
    gone = {_key(n): n for n in names if _key(n)}
    if not gone:
        return ""
    here = {_key(n): n for n in present if _key(n) and _key(n) not in gone}
    tokens = _TOKENS.findall(str(nid).lower())
    covers = _spans(tokens, here)
    for i, j, name in sorted(_spans(tokens, gone), key=lambda s: s[0] - s[1]):
        if not any(a <= i and j <= b and b - a > j - i for a, b, _ in covers):
            return name
    return ""


def _registered(root: Path | None) -> list[projects.Project]:
    try:
        return list(projects.load(root).values())
    except Exception:  # noqa: BLE001 - a registry that does not load: its check says why, nothing is absent here
        return []


def absent(root: Path | None) -> list[projects.Project]:
    """The registered projects (writable ones: brain.projects.load) whose root is not a folder on this machine, in the
    registry's order; [] when the registry does not load (its own check says why)."""
    return [p for p in _registered(root) if not p.root.is_dir()]


def present(root: Path | None) -> list[str]:
    """The names of the registered projects whose root is here (what :func:`bearer` weighs against the absent ones)."""
    return [p.name for p in _registered(root) if p.root.is_dir()]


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
            "read here: check sets aside an edge to an id of theirs (one that bears their name), and sync leaves the "
            "graph's views of a store that does not load as they are (brain check --all, on a machine that holds "
            "them all, stays strict)")


def split_dangling(lines: list[str], ends: list[str], gone: list[str],
                   here: list[str] = ()) -> tuple[list[str], list[str]]:
    """The registry check's dangling cross-store edges (brain.crossstore.Report: each line and the id in no store it
    names), split into those whose id bears the name of a project of ``gone`` (not on this machine: set aside;
    :func:`bearer`, the projects ``here`` weighed) and the others (warned as before)."""
    theirs = [line for line, end in zip(lines, ends, strict=True) if bearer(end, gone, here)]
    return theirs, [line for line in lines if line not in theirs]


@dataclass
class Load:
    """What loading a store here found: ``errors`` (research_graph's), ``unknown`` the ids its edges name that no store
    on this machine holds, ``absent`` the projects not on this machine, ``owners`` {id: the absent project it bears}
    for the ids of ``unknown`` that bear one (:func:`bearer`): the only ones set aside."""
    errors: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    absent: list[str] = field(default_factory=list)
    owners: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def aside_ids(self) -> list[str]:
        """The ids set aside as not on this machine: those that bear an absent project's name."""
        return sorted(self.owners)

    def refs(self) -> int:
        """The edges' ends that name an id set aside."""
        return sum(1 for e in self.errors if (m := _UNKNOWN.match(e)) and m.group(1) in self.owners)

    @property
    def only_absent(self) -> bool:
        """It does not load only because its edges name ids of the projects not on this machine (each bears an absent
        project's name): not an error of the store. A typo, an alias of the store's own node or an id that bears no
        absent project is still one."""
        return bool(self.errors) and self.refs() == len(self.errors)

    def named(self) -> str:
        """The absent projects the ids set aside bear, by name."""
        return ", ".join(sorted(set(self.owners.values())))

    def line(self, label: str) -> str:
        """What sync says of a store that does not load: why its views are left as they are."""
        if self.only_absent:
            return (f"{label}: its graph does not load here: {len(self.errors)} edge(s) name {len(self.unknown)} "
                    f"id(s) of the project(s) not on this machine ({self.named()}: {_some(self.unknown)}): its "
                    "views are left as they are, not a failure")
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
    gone = [p.name for p in absent(root)]
    here = present(root)
    owners = {nid: who for nid in unknown if (who := bearer(nid, gone, here))}
    return Load(errors, unknown, gone, owners)


def for_check(root: Path | None, store: Path, strict: bool) -> Load | None:
    """:func:`load` for brain check, None under ``strict`` (check --all) or when every project is here: the store is
    then checked as it always was, and not loaded once more."""
    return None if strict or not absent(root) else load(root, store)


@contextmanager
def aside(rep: Load | None):
    """research_graph's options that set aside the ids a store's edges name, that no store here holds and that bear
    the name of a project not on this machine (``rep``, of :func:`for_check`): a temporary store of those ids,
    labelled :data:`LABEL`, with the line that says so; ([], '') for None, a store that loads, or no such id. Any other
    unknown id (a typo, an alias of the store's own node) is left to research_graph check, an error as before. Used as
    a context: the temporary store lives while research_graph check runs."""
    ids = rep.aside_ids if rep is not None else []
    if not ids:
        yield [], ""
        return
    import yaml
    with tempfile.TemporaryDirectory(prefix="brain-aside-") as tmp:
        (Path(tmp) / "nodes").mkdir()
        nodes = [{"id": nid, "title": "not on this machine"} for nid in ids]
        (Path(tmp) / "nodes" / "aside.yaml").write_text(yaml.safe_dump(nodes, sort_keys=False), encoding="utf-8")
        yield (["--foreign-store", f"{LABEL}={tmp}"],
               f"not on this machine: {rep.refs()} edge(s) name {len(ids)} id(s) of the project(s) not on this "
               f"machine ({rep.named()}: {_some(ids)}), set aside, not counted as errors (brain check --all, on "
               "a machine that holds them all, checks them)")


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
