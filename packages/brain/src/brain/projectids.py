"""Project ids, the doctrine (spec-brain-project-ids: ID-1 to ID-3): a project's registry key is its **id**; its name
is a label; the names and keys it had are aliases that resolve to it; a project that ends leaves a tombstone.

- **The id.** The key of an entry of ``projects.yaml`` (and of a container of ``scopes.yaml``): kebab-case from a
  letter, 2 to 40 characters (:data:`ID`), unique across projects, containers and every alias, never reused once
  retired (the entry stays, as a tombstone). ``title`` and ``label`` change by an edit; the key by ``brain project
  rename`` alone (brain.projectrename), which leaves the old one as an alias: records, ledgers, ``BRAIN_HOME`` files
  and ``--project`` lines keep naming it, and their readers ask :func:`names`. A key that is not kebab-case today is a
  warning, never an error (``brain project add`` mints kebab-case ones only).
- **Lineage** (wi-brain-project-lineage, ID-2): ``lineage``, a list of events, each one kind of
  :data:`LINEAGE_KINDS` (``merged_into: <id>``, ``split_into: [<id>, ...]``, ``split_from: <id>``, ``became: <a
  process, a procedure, a schedule>``) with its date ``at`` and its decision ``adr``: where a project went, event by
  event, appended, never rewritten. A merged tombstone resolves: ``--project OLD`` runs as the project it was merged
  into (followed through a chain), with a notice; a split, became-process or archived one is refused, its fate said
  (:func:`fate`). brain.projectnodes turns the registry and its lineage into Project nodes.
- **The identity keys** (``brain projects --keys``): ``aliases``, the names the project had or people type (a list of
  ids of the same grammar); ``label``, a short display name (``title`` stays the one line saying what it is);
  ``status``, ``active`` (the default) or the fate of a project that ended (:data:`STATUSES`: ``merged``, ``split``,
  ``became-process``, ``archived``). A container of ``scopes.yaml`` takes ``aliases`` too.
- **A tombstone** (a ``status`` other than ``active``): the entry of a project that ended, kept so that its id and
  aliases are never reused and an old record still resolves. It holds :data:`TOMBSTONE_KEYS` only, no root, store or
  ledger: no command loads it (brain.projects); ``brain check --all`` refuses one that holds a live key. A status this
  engine does not know is a note (strict, CI: an error) and the entry is not loaded either: the key narrows. It
  may keep the ``repos:`` it held, read for their names only (:func:`tombstone_repo_names`: the deny feeds, its
  Project node), never resolved: no guard protects them.
- **An alias resolves with a notice**: ``--project OLD``, a scope reference, a plugged project's verb
  (``brain OLD ...``, brain.plugins) and ``brain docgraph pin OLD`` run as the project's id and say so on stderr
  (:func:`canonical`); ``$BRAIN_PROJECT`` resolves one silently (brain.timing, a hook's path); brain check --all refuses an alias that is another node's id or alias (:func:`check`).
- **Private stays private**: the aliases and the label of a private project join the deny terms with its key
  (brain.scopes.private_terms, brain.denylist).
- **A node id is a birth mark** (ID-3): ``wi-<slug>-...`` says where an item was born, never where it lives; no code
  reads a project from an id (a test of the engine's sources holds it).
- **A repo's** ``name:`` **is its frozen id** (:func:`repo_name_warnings`): a repo without one is named after its
  folder, and brain check --all warns when its project's graph names a repo token no registered repo answers to while
  that repo has no ``name:`` (a clone in another folder: give it the name the ids use).

Zero token: the registry and the tree are read as files.
"""

from __future__ import annotations

import re
import sys
from datetime import date
from pathlib import Path

ID = re.compile(r"[a-z][a-z0-9-]{1,39}\Z")
ACTIVE = "active"
STATUSES = (ACTIVE, "merged", "split", "became-process", "archived")
#: What a tombstone holds: its names, its place and its class (the deny feed reads it); access narrows, so it may stay;
#: its lineage (where it went); the repos it spanned, read for their names only (the deny feed, its Project node).
TOMBSTONE_KEYS = {"title", "label", "status", "aliases", "parent", "classes", "access", "lineage", "repos"}
#: The kinds of a lineage event (wi-brain-project-lineage): one per event, beside its date and its ADR.
LINEAGE_KINDS = ("merged_into", "split_into", "split_from", "became")
EVENT_KEYS = (*LINEAGE_KINDS, "at", "adr")
#: The status a kind leaves on the entry that holds it: merged_into ends a project as merged, became as
#: became-process; split_into and split_from leave either an active project or a split tombstone.
KIND_STATUS = {"merged_into": ("merged",), "became": ("became-process",), "split_into": (ACTIVE, "split"),
               "split_from": (ACTIVE, "split", "merged", "became-process", "archived")}
DATE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
#: The identity keys every entry of the registry may hold, whatever its kind (a project, a read-only one, a mount, a
#: notes home); ``status`` is a project's (a tombstone is one).
NAME_KEYS = ("aliases", "label")
#: The prefixes of the ids that name a repo (``code:<repo>:...``), read by :func:`repo_name_warnings`.
REPO_IDS = re.compile(r"^(?:code|doc|test):([^:]+):")


def aliases(entry) -> list[str]:
    """The aliases an entry declares, as strings (an entry of another shape: none; check() says why)."""
    value = entry.get("aliases") if isinstance(entry, dict) else None
    return [a for a in value if isinstance(a, str) and a] if isinstance(value, list) else []


def names(project: str, root: Path | None = None) -> frozenset[str]:
    """``project``'s key and its aliases: every name an append-only ledger may hold it under, written before a rename.
    The key alone when the registry cannot be read (its own check says why): a reader never fails for it."""
    from . import projects
    try:
        entry = projects.raw(root).get(project)
    except Exception:  # noqa: BLE001 - whatever a hand-written registry holds
        entry = None
    return frozenset([project, *aliases(entry)])


def other_names(entry) -> list[str]:
    """An entry's aliases, then its label: the names as private as its id (the deny feeds)."""
    return aliases(entry) + [t for t in [label(entry)] if t]


def label(entry) -> str:
    value = entry.get("label") if isinstance(entry, dict) else None
    return value if isinstance(value, str) else ""


def status(entry) -> str:
    """An entry's status: ``active`` when it declares none."""
    value = entry.get("status", ACTIVE) if isinstance(entry, dict) else ACTIVE
    return value if isinstance(value, str) else repr(value)


def is_tombstone(entry) -> bool:
    """The entry of a project that ended: a ``status`` other than ``active``, known or not (the key narrows: a status
    this engine does not know is never read as a live project)."""
    return isinstance(entry, dict) and "status" in entry and entry["status"] != ACTIVE


def why_unloaded(name: str, entry) -> str:
    """What :func:`brain.projects.unloaded` says of a tombstone: its status and its fate (:func:`fate`)."""
    st = status(entry)
    if st not in STATUSES:
        return (f"{name!r} is not loaded: its status {st!r} is not one this engine knows ({', '.join(STATUSES)}): "
                "a newer brain's? it is read as a tombstone")
    went = fate(entry)
    return (f"{name!r} is a tombstone (status {st}{': ' + went if went else ''}): the project ended; its id and "
            "aliases stay reserved and its records keep naming it, but no command loads it")


# --- lineage (wi-brain-project-lineage, spec-brain-project-ids ID-2): where a project went, event by event ---

def lineage(entry) -> list[dict]:
    """An entry's lineage events, in the order declared: ``lineage`` is a list of mappings, each one kind of
    :data:`LINEAGE_KINDS` with its ``at`` (a date) and ``adr``. A single mapping is read as one event (a reader
    tolerates it; :func:`lineage_errors` says the list is the form to write); anything else reads as none."""
    value = entry.get("lineage") if isinstance(entry, dict) else None
    if isinstance(value, dict):
        value = [value]
    events = [e for e in value if isinstance(e, dict)] if isinstance(value, list) else []
    # YAML reads an unquoted 2026-12-03 as a date: the same event either way, its at a string
    return [{**e, "at": e["at"].isoformat()} if isinstance(e.get("at"), date) else e for e in events]


def targets(event: dict, kind: str) -> list[str]:
    """The ids an event names under ``kind`` (split_into: a list; the others: one), as strings."""
    value = event.get(kind)
    values = value if isinstance(value, list) else [value] if value is not None else []
    return [str(v) for v in values if isinstance(v, str) and v]


def kind_of(event: dict) -> str:
    """The event's kind: the first of :data:`LINEAGE_KINDS` it holds ('' for none)."""
    return next((k for k in LINEAGE_KINDS if k in event), "")


def fate(entry) -> str:
    """One line on where a project went, from its lineage: « merged into X on D (adr) », « split into A, B »,
    « split from X », « became P »; '' when it declares none."""
    words = {"merged_into": "merged into", "split_into": "split into", "split_from": "split from",
             "became": "became"}
    out = []
    for e in lineage(entry):
        k = kind_of(e)
        if not k:
            continue
        when = f" on {e['at']}" if isinstance(e.get("at"), str) else ""
        adr = f" ({e['adr']})" if isinstance(e.get("adr"), str) else ""
        out.append(f"{words[k]} {', '.join(targets(e, k))}{when}{adr}")
    return "; ".join(out)


def merged_into(entry) -> str:
    """The id a merged tombstone went into: its last merged_into event's ('' for none)."""
    got = [t for e in lineage(entry) for t in targets(e, "merged_into")]
    return got[-1] if got else ""


def successor(name: str, registry: dict) -> tuple[str, list[str]]:
    """(the live project a merged tombstone ``name`` now is, the chain walked): merged_into followed while the target
    is itself a merged tombstone; ('', chain) when the chain ends on no live project of the registry (a cycle, an
    unknown id, a tombstone of another status): the caller refuses then."""
    chain = [name]
    while True:
        entry = registry.get(chain[-1])
        if not (isinstance(entry, dict) and is_tombstone(entry)):
            return (chain[-1], chain) if entry is not None and len(chain) > 1 else ("", chain)
        nxt = merged_into(entry) if status(entry) == "merged" else ""
        if not nxt or nxt in chain:
            return "", chain + ([nxt] if nxt else [])
        chain.append(nxt)


def lineage_errors(where: str, nid: str, entry: dict, ids: set[str]) -> tuple[list[str], list[str]]:
    """(errors, warnings) of an entry's lineage: a list of mappings, each one known kind with its target(s) (ids of
    the registry, never an alias: an id never moves; became names a process, a procedure or a schedule, free text of
    one line), ``at`` a date, ``adr`` a string; the kind matching the entry's status (:data:`KIND_STATUS`). A single
    mapping, an unknown kind or key is a note (strict, CI: an error): a newer brain's. A tombstone merged, split or
    became-process with no event saying where it went is a warning (its Project node cannot say it)."""
    from . import schema
    errors: list[str] = []
    warnings: list[str] = []
    value = entry.get("lineage")
    st = status(entry)
    if value is None:
        if st in ("merged", "split", "became-process"):
            warnings.append(f"{where}: a tombstone {st} with no lineage: say where it went (lineage: [{{"
                            f"{ {'merged': 'merged_into', 'split': 'split_into', 'became-process': 'became'}[st]}: "
                            "..., at: YYYY-MM-DD, adr: ...}], brain projects --keys)")
        return errors, warnings
    if isinstance(value, dict):
        errors += schema.tolerate(f"{where}: lineage is a list of events, not one mapping (read as one event)")
    elif not isinstance(value, list) or not all(isinstance(e, dict) for e in value):
        return [f"{where}: lineage is a list of events {{<kind>: ..., at, adr}} (kinds: {', '.join(LINEAGE_KINDS)})"], []
    for i, e in enumerate(lineage(entry), 1):
        at = f"{where}: lineage event {i}"
        kinds = [k for k in LINEAGE_KINDS if k in e]
        unknown = sorted(set(map(str, e)) - set(EVENT_KEYS))
        if unknown:
            errors += schema.tolerate(f"{at}: unknown key(s) {', '.join(unknown)} (kinds: {', '.join(LINEAGE_KINDS)})")
        if len(kinds) != 1:
            if kinds or not unknown:
                errors.append(f"{at}: one kind per event, of {', '.join(LINEAGE_KINDS)} (holds "
                              f"{', '.join(kinds) or 'none'})")
            continue
        k = kinds[0]
        errors += _event_target_errors(at, nid, k, e.get(k), ids)
        if st in STATUSES and st not in KIND_STATUS[k]:
            errors.append(f"{at}: {k} on a project whose status is {st} (it goes with status "
                          f"{' or '.join(KIND_STATUS[k])})")
        if not isinstance(e.get("at"), str) or not DATE.match(e["at"]):
            errors.append(f"{at}: at is the event's date, YYYY-MM-DD (quoted or not)")
        if "adr" in e and (not isinstance(e["adr"], str) or not e["adr"].strip()):
            errors.append(f"{at}: adr is the id of the decision that made it")
    return errors, warnings


def _event_target_errors(at: str, nid: str, kind: str, value, ids: set[str]) -> list[str]:
    if kind == "became":
        if not isinstance(value, str) or not value.strip() or "\n" in value:
            return [f"{at}: became names what the project became, one line (a process, a procedure, a schedule)"]
        return []
    if kind == "split_into":
        if not isinstance(value, list) or not value or not all(isinstance(v, str) for v in value):
            return [f"{at}: split_into is a list of the projects' ids it split into"]
    elif not isinstance(value, str):
        return [f"{at}: {kind} is a project's id"]
    out = []
    for t in value if isinstance(value, list) else [value]:
        if t == nid:
            out.append(f"{at}: {kind} {t!r} is its own id")
        elif t not in ids:
            out.append(f"{at}: {kind} {t!r} is no project of the registry (an id, never an alias: an id never moves; "
                       "a project that ended stays as a tombstone)")
    return out


def lineage_check(registry: dict) -> tuple[list[str], list[str]]:
    """(errors, warnings) of the registry's lineage: each entry's (:func:`lineage_errors`), a merged_into chain that
    loops, and a split's two sides that disagree (A split_into B while B is not split_from A, or the reverse: a
    warning, the Project nodes take the union)."""
    errors: list[str] = []
    warnings: list[str] = []
    from . import projects   # here: brain.projects imports this module
    ids = {str(n) for n, e in registry.items() if e is None or isinstance(e, dict)}
    for nid, entry in registry.items():
        if not isinstance(entry, dict) or ("lineage" not in entry and not is_tombstone(entry)):
            continue
        if projects.is_mount(entry) or projects.is_knowledge(entry):   # no lineage: brain.projects refuses the key
            continue
        e, w = lineage_errors(f"project {nid}", str(nid), entry, ids)
        errors += e
        warnings += w
    loops: set[frozenset] = set()
    for nid, entry in registry.items():
        if isinstance(entry, dict) and status(entry) == "merged" and merged_into(entry):
            live, chain = successor(str(nid), registry)
            cycle = frozenset(chain[chain.index(chain[-1]):]) if not live and chain[-1] in chain[:-1] else None
            if cycle and cycle not in loops:   # one error per loop, not per member
                loops.add(cycle)
                errors.append(f"project {nid}: merged_into loops ({' -> '.join(chain)}): a merge ends on a live "
                              "project")
    into = {(str(a), b) for a, e in registry.items() for ev in lineage(e) for b in targets(ev, "split_into")}
    frm = {(b, str(a)) for a, e in registry.items() for ev in lineage(e) for b in targets(ev, "split_from")}
    for a, b in sorted(into - frm):
        if b in ids:
            warnings.append(f"project {a}: split into {b}, while {b} says no split_from {a} (add it to {b}'s lineage)")
    for a, b in sorted(frm - into):
        if a in ids:
            warnings.append(f"project {b}: split from {a}, while {a} says no split_into {b} (add it to {a}'s lineage)")
    return errors, warnings


# --- the names in use: ids and aliases, across the registry and the scope tree ---

def taken(registry: dict, containers: dict) -> dict[str, str]:
    """{every name in use: what holds it}: each registry key and container id (``project X``, ``scope X``), each
    alias (``an alias of project X``): what a new project's id may not be (brain project add). The first holder wins;
    :func:`check` reports a second one."""
    out: dict[str, str] = {}
    for kind, nodes in (("project", registry), ("scope", containers)):
        for nid in nodes:
            out.setdefault(str(nid), f"{kind} {nid}")
    for kind, nodes in (("project", registry), ("scope", containers)):
        for nid, entry in nodes.items():
            for a in aliases(entry):
                out.setdefault(a, f"an alias of {kind} {nid}")
    return out


def alias_map(registry: dict, containers: dict | None = None) -> dict[str, str]:
    """{alias: the id it resolves to}. An alias that is an id, or that two nodes declare, resolves to none
    (:func:`check` refuses both): never a guess between two projects."""
    nodes = {**(containers or {}), **registry}
    out: dict[str, str] = {}
    seen: dict[str, int] = {}
    for nid, entry in nodes.items():
        for a in dict.fromkeys(aliases(entry)):
            seen[a] = seen.get(a, 0) + 1
            out[a] = str(nid)
    return {a: nid for a, nid in out.items() if seen[a] == 1 and a not in nodes}


def notice(alias: str, nid: str, what: str = "--project") -> str:
    return f"brain: note: {what} {alias}: {alias!r} is an alias of {nid!r} (the project's id, frozen): running as {nid}"


def canonical(name: str | None, root: Path | None = None, *, what: str = "--project",
              quiet: bool = False) -> str | None:
    """The registry key ``name`` names: itself when it is a key (or names nothing: the caller says so), else the id
    its alias resolves to, with a notice on stderr (``what`` names where it was typed; ``quiet``: none, for a reader
    on a hook's path that must say nothing)."""
    if not name:
        return name
    from . import config, projects, scopes
    reg = projects.raw(root)   # a registry that cannot be read raises here as in the command's own read
    if name in reg:
        return _merged(name, name, reg, what, quiet)
    containers = scopes.nodes_of(config.load(root))
    if name in containers:   # a container's id is never a project's alias
        return name
    nid = alias_map(reg, containers).get(name)
    if nid not in reg:   # no alias, or a container's (an alias two nodes declare resolves to none)
        return name
    if not quiet:
        print(notice(name, nid, what), file=sys.stderr)
    return _merged(nid, nid, reg, what, quiet)


def _merged(typed: str, nid: str, reg: dict, what: str, quiet: bool) -> str:
    """``nid``, or the live project a merged tombstone went into (:func:`successor`), with a notice: after a merge the
    old id means its target (spec-brain-project-ids 4.2). Any other tombstone stays itself: the caller refuses it and
    says its fate (a split has no one successor to guess)."""
    entry = reg.get(nid)
    if not (isinstance(entry, dict) and is_tombstone(entry) and status(entry) == "merged"):
        return nid
    live, chain = successor(nid, reg)
    if not live:
        return nid
    if not quiet:
        print(f"brain: note: {what} {typed}: {nid!r} was merged into {' then '.join(map(repr, chain[1:]))} "
              f"({fate(entry)}): running as {live}", file=sys.stderr)
    return live


# --- the check (brain check --all, through brain.scopes.check) ---

def check(registry: dict, containers: dict) -> tuple[list[str], list[str]]:
    """(errors, warnings) of the names: an alias of the wrong shape, an alias that is its own id, another node's id
    or another node's alias, a label that is not one line; an id that is not kebab-case is a warning (frozen as it
    is). A tombstone's keys are brain.projects.check's."""
    errors: list[str] = []
    warnings: list[str] = []
    holders: dict[str, str] = {}
    for kind, nodes in (("project", registry), ("scope", containers)):
        for nid in nodes:
            holders.setdefault(str(nid), f"{kind} {nid}")
    for kind, nodes in (("project", registry), ("scope", containers)):
        for nid, entry in nodes.items():
            nid = str(nid)
            where = f"{kind} {nid}"
            if kind == "project" and not ID.match(nid) and nid != "global":
                warnings.append(f"{where}: its id is not kebab-case from a letter, 2 to 40 characters ({ID.pattern}): "
                                "an id is frozen, so it stays as it is (a new project takes one; brain projects --keys)")
            if not isinstance(entry, dict):
                continue
            errors += _alias_errors(where, nid, entry, holders)
            if "label" in entry and (not isinstance(entry["label"], str) or not entry["label"].strip()
                                     or "\n" in entry["label"]):
                errors.append(f"{where}: label is one line of text (a short display name)")
    lineage_errs, lineage_warns = lineage_check(registry)
    return errors + lineage_errs, warnings + lineage_warns


def _alias_errors(where: str, nid: str, entry: dict, holders: dict[str, str]) -> list[str]:
    value = entry.get("aliases")
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(a, str) for a in value):
        return [f"{where}: aliases is a list of names (ids of the same grammar: kebab-case from a letter)"]
    errors = []
    for a in value:
        if a == "global":
            errors.append(f"{where}: alias {a!r} is the tree's root")
        elif not ID.match(a):
            errors.append(f"{where}: alias {a!r} is not kebab-case from a letter, 2 to 40 characters")
        elif a == nid:
            errors.append(f"{where}: alias {a!r} is its own id")
        elif holders.get(a) == f"an alias of {where}":
            errors.append(f"{where}: alias {a!r} is listed twice")
        elif a in holders:
            errors.append(f"{where}: alias {a!r} is {holders[a]} already: an id or an alias is never reused (two "
                          "nodes answering to one name would route a --project to the wrong store)")
        else:
            holders[a] = f"an alias of {where}"
    return errors


def tombstone_errors(where: str, entry: dict) -> list[str]:
    """A tombstone holds :data:`TOMBSTONE_KEYS` only: a root, a store or a ledger would make a project that ended
    live again; its status is a string (an unknown one is a note, strict an error)."""
    from . import schema
    errors = []
    extra = sorted(set(map(str, entry)) - TOMBSTONE_KEYS)
    if extra:
        errors.append(f"{where}: a tombstone (status {status(entry)}) holds {', '.join(sorted(TOMBSTONE_KEYS))} "
                      f"only, not {', '.join(extra)} (a live key: the project ended; remove them, or set status: "
                      "active)")
    st = entry.get("status")
    if not isinstance(st, str):
        errors.append(f"{where}: status is one of {', '.join(STATUSES)}")
    elif st not in STATUSES:
        errors += schema.tolerate(f"{where}: status {st!r} is not one of {', '.join(STATUSES)}")
    if "title" in entry and not isinstance(entry["title"], str):
        errors.append(f"{where}: title is a string")
    if "repos" in entry and not isinstance(entry["repos"], list):
        errors.append(f"{where}: a tombstone's repos is the list it held (read for their names only)")
    return errors


def tombstone_repo_names(entry, folders: bool = False) -> list[str]:
    """The names of the repos an entry's ``repos:`` declares (an entry's ``name``, else its path's last folder),
    never resolved on disk: its Project node reads them. ``folders``: each path's last folder too, beside its name
    (the deny feeds: a private repo's folder is as private as its name, as brain.projects.repos_of gives both)."""
    out: list[str] = []
    declared = entry.get("repos") if isinstance(entry, dict) else None
    for e in declared if isinstance(declared, list) else []:
        e = {"path": e} if isinstance(e, str) else e
        if not isinstance(e, dict):
            continue
        name = e.get("name") if isinstance(e.get("name"), str) and e.get("name") else None
        path = e.get("path") if isinstance(e.get("path"), str) else ""
        folder = Path(path.replace("\\", "/").rstrip("/")).name
        for t in ([name or folder] + ([folder] if folders else [])):
            if t and t not in out:
                out.append(t)
    return out


# --- a repo's name: is its frozen id (folds wi-brain-repo-name-portable's warning) ---

def repo_name_warnings(projs, root: Path | None = None) -> list[str]:
    """For each loaded project that spans a repo without ``name:`` (named after its folder), the repo tokens its
    stores' ids use (``code:<repo>:``, ``doc:<repo>:``, ``test:<repo>:``) that no registered repo answers to: a clone
    in another folder than the one the ids were made in. One warning per such repo, naming the tokens."""
    from . import projects
    known = projects.repo_tokens(root)
    out = []
    for p in projs:
        nameless = _nameless(p)
        if not nameless:
            continue
        used: set[str] = set()
        for store in projects.stores_of(p):
            if (store / "nodes").is_dir():
                used |= {m.group(1).lower() for nid in projects.node_ids(store) if (m := REPO_IDS.match(nid))}
        stray = sorted(used - known)
        if not stray:
            continue
        for path, folder in nameless:
            out.append(f"project {p.name}: its repo {path} has no name: and is named after its folder ({folder}), "
                       f"while its graph's ids name {', '.join(stray[:3])}{' ...' if len(stray) > 3 else ''}: a clone "
                       "in another folder? give the repo name: <the name its ids use> (a repo's name is its frozen id)")
    return out


def _nameless(p) -> list[tuple[str, str]]:
    """(path as declared, folder name) of each repo of ``p`` without ``name:``: its ``repos:`` entries, or its root
    when it declares none (the default); [] for a project that shares its root (its repo is its owner's)."""
    from . import projects
    if p.shares_root_with:
        return []
    declared = p.repos if isinstance(p.repos, list) else []
    if not declared:
        return [(".", projects._repo_folder(p.root).lower())] if p.root.is_dir() else []
    out = []
    for e in declared:
        e = {"path": e} if isinstance(e, str) else e
        if isinstance(e, dict) and isinstance(e.get("path"), str) and not e.get("name"):
            path = projects._resolve_root(e["path"], p.root)
            out.append((e["path"], projects._repo_folder(path).lower() if path.is_dir() else Path(e["path"]).name))
    return out
