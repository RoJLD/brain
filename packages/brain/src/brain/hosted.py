"""A project's backlog wherever it lives: its own store, or a slice of a host's (wi-brain-hosted-project-plan,
spec-brain-scope-generalization §3.1).

A project whose items live in another project's store declares it in the registry (brain.projects)::

  shop:
    root: ../shop
    backlog: {in: acme, where: {any: [{repo: shop}, {module: M7}]}}

``in`` names the host: a registered project (an id or an alias), else ``<project>:<store>``, one of its stores
relative to its root. ``where`` is the filter, a clause (:data:`CLAUSES`, version 1 of the grammar):

- ``{repo: NAME}`` or ``{repo: [NAME, ...]}``: an item whose ``props.repo`` or ``props.repos`` names one of them;
- ``{module: ID}`` or ``{module: [ID, ...]}``: an item whose ``props.module`` names one of them;
- ``{any: [clause, ...]}``: one of the clauses holds; ``{all: [clause, ...]}``: every one does.

A clause is a mapping of one key. A prop may name several values, comma-separated or as a list; each one is compared
whole and without case, never as a substring (``module: M7`` does not take ``M70``). The grammar **narrows**: a key
this engine does not know is never skipped (a clause dropped from an ``all`` would widen the slice, one dropped from an
``any`` would narrow it in silence), so the project is refused until its engine knows it (:class:`HostedError`), and a
newer engine's clause lands in a registry once every machine runs it. A later engine may add a clause (a ``realizes``
over the modules' edges once they hold them); an older one refuses it.

A host may itself be hosted: the scope is resolved up the chain at any depth, each level's filter kept (all of them
hold), so a sub-project of a hosted project is the slice of its slice. A chain that comes back on itself is refused.

:func:`scope_of` answers every project: its own first store when it declares no backlog (``scope.where`` None: every
item; as before, whether that store exists or not), the host's store and the chained filter when it does, a clean
refusal (:class:`HostedError`, the commands exit 2) when the backlog cannot be resolved (a bad entry, a host that is not
loaded, a cycle, a chain that ends at no store). The planning commands read through it today (brain wave plan,
propose, placements and next: a filtered brain.waves.Plan, the cutter, the ranking and the placements unchanged; the
host's items stay their context, so a slice item placed after a host item keeps that constraint); the other readers
keep the project's own stores until they do (wi-brain-scope-resolver-everywhere), and a project with neither a store
nor a backlog is refused there. A hosted project has a root of its own: at a root another project is registered at,
it is not loaded, whichever entry comes first, nor is any other hosted entry there (brain.projects._load).
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path

from . import paths, projects, waves

KEY = "backlog"
KEYS = ("in", "where")
GRAMMAR = 1   # the version of where's grammar this engine reads
LEAVES = {"repo": ("repo", "repos"), "module": ("module",)}   # a leaf clause -> the props it reads
JOINS = ("any", "all")
CLAUSES = (*LEAVES, *JOINS)
WHERE_KEYS = tuple(LEAVES)   # what --where K=V accepts


class GuestName(str):
    """The name of a repo read as a hosted project's: its tags, if any, are its own versions, never the releases of the
    waves of the store that hosts it (brain.closemerged.span reads it by day)."""


class HostedError(ValueError):
    """A project's backlog that cannot be resolved: a bad key, a host that is not loaded, a cycle, no store."""


class NoStoreError(HostedError):
    """A host whose ``store`` holds no schema at its registered place (not checked out on this machine, most often): the
    registry is right."""

    def __init__(self, project: str, host: str, store: Path):
        super().__init__(f"project {project}: its host {host} has no graph store at {store.as_posix()}")


@dataclass
class Scope:
    """Where a project's backlog lives: ``store``, the items ``where`` keeps (None: every one), the ``host`` whose
    store it is ('' for the project's own) and the ``chain`` walked to it (the project first)."""
    project: str
    store: Path
    where: dict | None = None
    host: str = ""
    chain: list[str] = field(default_factory=list)
    repos: list = field(default_factory=list)   # brain.projects.Repo: the project's, then each host's not listed
    root: Path | None = None   # the root of the store's owner: its records, config.json and registry
    lifecycle: dict | None = None   # the store's owner's: what types its items (a life item stays its owner's to close)
    unread: list[str] = field(default_factory=list)   # the projects of the chain whose repos are not resolved: why

    @property
    def hosted(self) -> bool:
        return bool(self.host)

    @property
    def owner(self) -> str:
        """The project whose store this is: the host, else the project itself."""
        return self.host or self.project

    def keep(self, node: dict) -> bool:
        """Whether a node is in the scope: every node when ``where`` is None."""
        return self.where is None or matches(node, self.where)

    def ids(self, nodes: dict[str, dict]) -> set[str]:
        """The work items of ``nodes`` in the scope."""
        return {k for k, n in nodes.items() if isinstance(n, dict) and n.get("type") == "WorkItem" and self.keep(n)}

    def narrow(self, plan: waves.Plan) -> waves.Plan:
        """``plan`` (of this scope's store) narrowed to the scope's work items (none narrowed when ``where`` is None):
        the others stay its nodes, read as prerequisites and in the rank's counts, and are never planned, listed or
        proposed (brain.waves.Plan.is_item)."""
        if self.where is not None:
            plan.scope = frozenset(self.ids(plan.nodes))
        return plan

    def narrowed(self, clause: dict | None) -> Scope:
        """This scope with ``clause`` kept too (``--where``): both hold."""
        if not clause:
            return self
        where = clause if self.where is None else {"all": [self.where, clause]}
        return replace(self, where=where)

    def as_dict(self) -> dict:
        return {"project": self.project, "store": self.store.as_posix(), "host": self.host, "chain": self.chain,
                "where": self.where, "grammar": GRAMMAR}

    def line(self) -> str:
        """'scope: shop, in acme's store (notes/graph), where any of repo shop, module M7' ('' for an own store)."""
        if not self.hosted and self.where is None:
            return ""
        where = f", where {describe(self.where)}" if self.where is not None else ""
        if not self.hosted:
            return f"scope: {self.project}'s store{where}"
        via = f" through {', '.join(self.chain[1:-1])}" if len(self.chain) > 2 else ""
        return f"scope: {self.project}, in {self.host}'s store{via}{where}"


def own_nodes(plan: waves.Plan) -> dict[str, dict]:
    """The plan's nodes without the work items outside its scope (all of them for a whole store): what lists a
    slice's own items alone (brain next's priority lane and review debts)."""
    if plan.scope is None:
        return plan.nodes
    return {k: n for k, n in plan.nodes.items() if n.get("type") != "WorkItem" or plan.is_item(k)}


def as_dict(scope: Scope | None) -> dict:
    """A plan's ``scope`` key: the scope read, {} when none was."""
    return scope.as_dict() if scope is not None else {}


def with_open(plan: waves.Plan) -> waves.Plan:
    """``plan`` with brain.waves.OPEN_WAVE, the set of its open items in no wave (brain wave plan --open: lots outside
    any wave, no release label): a milestone of kind OPEN_KIND that no wave order, label or view counts. Taken again on
    a plan that holds it (its members read anew); :class:`ValueError` when the store holds a node of that id."""
    node = plan.nodes.get(waves.OPEN_WAVE)
    if node is not None and waves.kind(node) != waves.OPEN_KIND:
        raise ValueError(f"the store holds a node {waves.OPEN_WAVE}: --open cannot name the open items")
    plan.nodes[waves.OPEN_WAVE] = {"id": waves.OPEN_WAVE, "type": "Milestone", "status": "pending",
                                   "title": "Open items in no wave", "props": {"kind": waves.OPEN_KIND}}
    plan.members[waves.OPEN_WAVE] = [k for k in sorted(plan.nodes) if plan.is_item(k)
                                     and plan.status(k) in waves.OPEN and plan.wave_of(k) is None]
    return plan


def values(raw) -> list[str]:
    """A prop's values: a list's items, or a string's comma-separated parts, each stripped and casefolded."""
    parts = raw if isinstance(raw, list) else str(raw).split(",") if isinstance(raw, (str, int, float)) else []
    return [str(v).strip().casefold() for v in parts if str(v).strip()]


def matches(node: dict, clause: dict) -> bool:
    """Whether ``node`` (a graph node, its props under ``props``) satisfies ``clause`` (:func:`errors` says it is
    well formed; one that is not keeps nothing)."""
    if not isinstance(clause, dict) or len(clause) != 1:
        return False
    (key, value), = clause.items()
    if key in JOINS:
        found = [matches(node, c) for c in value] if isinstance(value, list) and value else [False]
        return any(found) if key == "any" else all(found)
    if key not in LEAVES:
        return False
    props = node.get("props") if isinstance(node.get("props"), dict) else {}
    have = {v for prop in LEAVES[key] for v in values(props.get(prop))}
    return bool(have & set(values(value)))


def errors(where: str, value) -> list[str]:
    """What is wrong in a ``backlog:`` entry (the registry's check, brain check --all): its keys, ``in``'s form and
    ``where``'s clauses; [] when it is well formed."""
    if not isinstance(value, dict):
        return [f"{where}: backlog is a mapping {{in: <project>[:<store>], where: <clause>}}"]
    out = []
    unknown = sorted(set(map(str, value)) - set(KEYS))
    if unknown:
        out.append(f"{where}: backlog: unknown key(s) {', '.join(unknown)} (known: {', '.join(KEYS)})")
    host = value.get("in")
    if not isinstance(host, str) or not host.split(":", 1)[0].strip():
        out.append(f"{where}: backlog.in names the host, a registered project (<project> or <project>:<store>)")
    if "where" not in value:
        out.append(f"{where}: backlog.where is required: the filter that selects the project's items in the host's "
                   "store (without one it would be the host's whole backlog)")
    else:
        out += clause_errors(f"{where}: backlog.where", value["where"])
    return out


def clause_errors(where: str, clause) -> list[str]:
    """What is wrong in a clause of the grammar (:data:`CLAUSES`); [] when it is well formed."""
    if not isinstance(clause, dict) or len(clause) != 1:
        return [f"{where}: a clause is a mapping of one key, one of {', '.join(CLAUSES)} (any or all to combine)"]
    (key, value), = clause.items()
    if key in JOINS:
        if not isinstance(value, list) or not value:
            return [f"{where}: {key} is a list of clauses, one at least"]
        return [e for k, c in enumerate(value) for e in clause_errors(f"{where}.{key}[{k}]", c)]
    if key not in LEAVES:
        return [f"{where}: unknown clause {key!r} (this engine reads {', '.join(CLAUSES)}, grammar {GRAMMAR}): the "
                "project is refused until its engine knows it"]
    names = value if isinstance(value, list) else [value]
    if not names or not all(isinstance(v, str) and v.strip() and "," not in v for v in names):
        return [f"{where}: {key} is a name or a list of names (no comma inside one)"]
    return []


def describe(clause) -> str:
    """A clause in words: 'any of repo shop, module M7'."""
    if not isinstance(clause, dict) or len(clause) != 1:
        return "?"
    (key, value), = clause.items()
    if key in JOINS:
        return f"{key} of " + ", ".join(describe(c) for c in value or [])
    names = value if isinstance(value, list) else [value]
    return f"{key} {'|'.join(map(str, names))}"


def where_of(pairs: list[str] | None) -> dict | None:
    """``--where K=V`` (repeatable; V may list names, comma-separated) as a clause, all of them holding; None for none.
    :class:`HostedError` for a key that is not one of :data:`WHERE_KEYS`."""
    found = []
    for pair in pairs or []:
        key, sep, value = pair.partition("=")
        key, names = key.strip(), [v.strip() for v in value.split(",") if v.strip()]
        if not sep or key not in WHERE_KEYS or not names:
            raise HostedError(f"--where {pair!r}: K=V, K one of {', '.join(WHERE_KEYS)} (an exact match; V may list "
                              "names, comma-separated)")
        found.append({key: names if len(names) > 1 else names[0]})
    if not found:
        return None
    return found[0] if len(found) == 1 else {"all": found}


def declared(p: projects.Project) -> dict | None:
    """The project's ``backlog:`` entry as declared, None without one."""
    return getattr(p, "backlog", None)


def for_command(p: projects.Project | None, root: Path, given: Path | None = None,
                where: list[str] | None = None) -> Scope:
    """The slice a planning command reads (brain.commands._common._plan_scope): ``p``'s scope (:func:`scope_of`), or
    with ``given`` (``--store``'s path) that store in place of the scope's, ``p``'s filter kept (the scope itself when
    it is its host's store; ``p`` None: a store no registered project names, read whole), then narrowed by ``where``
    (``--where K=V``). :class:`HostedError` when it cannot be resolved."""
    clause = where_of(where)
    if given is None:
        return scope_of(p, p.registry_dir or root).narrowed(clause)
    if p is None:
        return Scope("", given, root=root).narrowed(clause)
    sc = scope_of(p, p.registry_dir or root) if declared(p) is not None else None
    if sc and sc.store.resolve() == given.resolve():   # the host's own store: the same slice, read the same way
        return sc.narrowed(clause)
    repos, unread = _repos(p)
    return Scope(p.name, given, sc.where if sc else None, "", [p.name], repos, root, projects.lifecycle_for(p, given),
                 unread).narrowed(clause)


def refusal(p: projects.Project, root: Path, what: str) -> str:
    """Why ``what`` (a wave command that acts on whole waves) is refused for a hosted project ``p``: its waves are its
    host's, the final one of its chain (named even when the chain cannot be resolved: its backlog.in then)."""
    try:
        host = scope_of(p, p.registry_dir or root).owner
    except HostedError:
        host = str((declared(p) or {}).get("in") or "?").partition(":")[0]
    return (f"brain: {what}: project {p.name} is hosted in {host}'s store (backlog: in the registry): its waves are "
            f"{host}'s; run it there (--project {host}), or plan the slice (brain wave plan --open, propose, "
            "placements, next)")


def chain_errors(loaded: dict[str, projects.Project], root: Path | None = None) -> list[str]:
    """The registry check's half that reads more than an entry (brain check --all): each hosted project's chain
    resolved, its host loaded and no cycle; a host store missing on this machine is left to the planner's refusal (a
    registry is checked where its stores may not be checked out)."""
    out = []
    for p in loaded.values():
        if declared(p) is None or errors(f"project {p.name}", declared(p)):   # an entry's own errors: said apart
            continue
        try:
            scope_of(p, root)
        except NoStoreError:
            continue
        except HostedError as exc:
            out.append(str(exc))
    return out


def scope_of(p: projects.Project, root: Path | None = None, present: bool = True) -> Scope:
    """Where ``p``'s backlog lives (see the module's docstring); :class:`HostedError` when it cannot be resolved. Without
    ``present``, a host whose store is not at its registered place is no error: for a read that leaves the slice out
    wherever it meets it (another branch, a linked worktree)."""
    reg = projects.load(root) if declared(p) is not None else {}
    return _resolve(p, reg, root, [], present)


def _resolve(p: projects.Project, reg: dict, root: Path | None, seen: list[str], present: bool = True) -> Scope:
    if p.name in seen:
        raise HostedError(f"project {seen[0]}: its backlog's hosts come back on {p.name} "
                          f"({' -> '.join([*seen, p.name])}): a host chain ends at a project with a store")
    seen = [*seen, p.name]
    entry = declared(p)
    if entry is None:   # its own store, as before (a missing one too: the resolver everywhere refuses it later)
        store = projects.stores_of(p)[0]
        if present and len(seen) > 1 and not (store / "schema.yaml").is_file():
            raise NoStoreError(seen[0], p.name, store)
        repos, unread = _repos(p)
        return Scope(p.name, store, None, "", seen, repos, p.root, p.lifecycle, unread)
    found = errors(f"project {p.name}", entry)
    if found:
        raise HostedError("; ".join(found))
    name, _, store_ref = str(entry["in"]).partition(":")
    from . import projectids
    name = projectids.canonical(name.strip(), root, quiet=True) or name.strip()
    host = reg.get(name)
    if host is None:
        raise HostedError(f"project {p.name}: its backlog's host {name!r} is not a loaded project of the registry "
                          "(a write entry: a read-only one, a mount or a tombstone holds no store the brain plans)")
    if store_ref.strip():
        return _in_store(p, host, store_ref.strip(), entry["where"], seen, present)
    up = _resolve(host, reg, root, seen, present)
    where = entry["where"] if up.where is None else {"all": [up.where, entry["where"]]}
    repos, unread = _repos(p)
    return Scope(p.name, up.store, where, up.owner, up.chain, _merged_repos(repos, up.repos), up.root, up.lifecycle,
                 [*unread, *up.unread])


def guests(store: Path, root: Path | None = None) -> list[tuple[projects.Project, Scope]]:
    """The registered projects whose backlog is a slice of ``store``, at any depth of their chain, each with its scope
    (its ``store`` the one asked), in the registry's order (wi-brain-hosted-repos-overlay): whose repos deliver the
    store's items beside its owner's. A store read in a linked worktree is its main checkout's (brain.projects.places).
    One whose backlog cannot be resolved is in no store (``brain check --all`` says it)."""
    want, out = {projects._norm(x) for x in projects.places(store)}, []
    for p in projects.load(root).values():
        if declared(p) is None:
            continue
        try:
            sc = scope_of(p, root, present=False)
        except HostedError:
            continue
        if want & {projects._norm(x) for x in projects.places(sc.store)}:
            out.append((p, replace(sc, store=store)))
    return out


def _place(repo) -> str:
    """What tells a repo from another: its main checkout, whichever of its worktrees is named."""
    return projects._norm(paths.main_checkout(repo.path) or repo.path)


def with_guests(repos: list, store: Path, root: Path | None = None, sliced: bool = False) -> tuple[list, list[str]]:
    """(``repos``, then those of the projects ``store`` hosts (:func:`guests`) not listed yet, by main checkout, named by
    a :class:`GuestName`; why some are left out: a bad ``repos:`` entry, or a repo whose name another one read holds,
    since « <repo> #N » names one). ``sliced``: ``repos`` are a hosted slice's (:attr:`Scope.repos`), whose own are a
    hosted project's too."""
    out, unread, at = list(repos), [], {}
    for p, _ in guests(store, root):
        at = at or {_place(r): k for k, r in enumerate(out)}
        own, why = _repos(p)
        unread += why
        for r in own:
            place, guest = _place(r), replace(r, name=GuestName(r.name))
            if place in at:
                if sliced and at[place] < len(repos):
                    out[at[place]] = guest
            elif any(r.name == x.name for x in out):
                unread.append(f"project {p.name}: its repo {r.name} ({r.path}) is not read: another repo read here has "
                              "that name (name: in its repos: entry)")
            else:
                at[place] = len(out)
                out.append(guest)
    return out, unread


def _in_store(p: projects.Project, host: projects.Project, ref: str, where: dict, seen: list[str],
              present: bool = True) -> Scope:
    """``in: <host>:<store>``: one of the host's own stores, relative to its root."""
    if declared(host) is not None:
        raise HostedError(f"project {p.name}: backlog.in {host.name}:{ref}: {host.name} is hosted itself (its items "
                          f"live in another store): name the project alone")
    wanted = projects._norm(host.root / ref)
    stores = {projects._norm(s): s for s in projects.stores_of(host)}
    if wanted not in stores:
        raise HostedError(f"project {p.name}: backlog.in {host.name}:{ref}: not one of {host.name}'s stores ("
                          + ", ".join(projects._rel(s, host.root) for s in projects.stores_of(host)) + ")")
    store = stores[wanted]
    if present and not (store / "schema.yaml").is_file():
        raise NoStoreError(p.name, host.name, store)
    (own, unread), (theirs, up) = _repos(p), _repos(host)
    return Scope(p.name, store, where, host.name, [*seen, host.name], _merged_repos(own, theirs), host.root,
                 host.lifecycle, [*unread, *up])


def _repos(p: projects.Project) -> tuple[list, list[str]]:
    """(the project's repos, []), or ([], why) when they cannot be resolved, a bad ``repos:`` entry or a production
    checkout on another drive (no relative path leads to it): a plan reads no repo of it. Never raises: a command that
    reads no repo resolves the scope too."""
    try:
        return projects.repos_of(p), []
    except projects.RepoError as exc:   # it names the project
        return [], [str(exc)]
    except ValueError as exc:
        return [], [f"project {p.name}: {exc}"]


def _merged_repos(own: list, theirs: list) -> list:
    """The project's repos, then the host's it does not list (by checkout)."""
    seen = {projects._norm(r.path) for r in own}
    return [*own, *(r for r in theirs if projects._norm(r.path) not in seen)]
