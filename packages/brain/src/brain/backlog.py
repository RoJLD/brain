"""``brain next --all`` and ``--scope REF`` (wi-brain-next-all): every project of the registry in one table, then the
open items of all of them in one order, at zero token, from the stores' files and git. Read only: nothing is written,
in any project.

**A project's row**: its open wave (the lowest release not closed) when it has one, its open items by state, and the
first ones to take (its wave's, else its frontier's). The states are exclusive, the first that holds (:func:`state`):
``doing``; ``blocked`` (an unmet prerequisite, or the status blocked with nothing waiting on the owner); ``waiting``
on the owner; ``claimed`` by another worker (brain.planclaims); ``startable``.

- A **hosted** project (no store of its own, or an empty one): its items live in another store, whose items name it
  by their ``props.repo`` (else ``props.where``): its id, an alias of it or its folder. Its row counts those and says
  where they live (``hosted``); when no item names it, its counts are unknown (null, « - »), never 0.
- A **read-only** project or a tenant mount: its row says so, its counts are unknown; nothing is read there.
- A store that does not parse, or a folder missing here: the row says why, its counts are unknown (a hosted item that
  names the project stays in ``hosted``, never shown as its whole backlog).
- The totals count an item once, whatever rows show it.

**The waves compiled** (:meth:`Backlog.scope_row`, wi-brain-waves-per-project): each project plans its own waves in its
own store, and every node of the scope tree with projects below it adds up the open waves of those projects and, for a
project with sub-projects, its own. It is computed from the same rows, never a plan of its own: nothing is planned,
carried or closed there. An item counts once at each node, whatever projects name it; ``unread`` counts the projects
whose items are not known, so a sum is never read as a whole when it is not.

**The order** (:meth:`Backlog.key`) is over every open item, its wave or none, and unaged (brain.ageing lifts what is
old; this list is what is worth doing). It is cut in groups (:data:`GROUPS`), since the owner asked for « the largest
results with the smallest sizes first, then the important ones of medium size »:

1. ``small``: size S and a high effect; 2. ``medium``: size M and a high effect; 3. ``large``: size L or XL and a high
effect; 4. ``rest``: every other item.

A **high effect** (:meth:`Backlog.high`) is a priority P0 or P1, or a P2 that frees 5 open items or more; a P3 never
has one, whatever it frees: its priority says so. An item without a size counts as M and is marked unsized. What an
item **frees** is the open items that wait on it, directly or through others, in every store, each counted once
(brain.chain.downstream), compared by band first (:data:`BANDS`): ``large`` from 5, ``some`` from 1, ``none``.

- Inside the first three groups: a confirmed priority before a proposed one, then the priority, then the owner's
  ``props.order``, then the band, then the exact count, then the id.
- Inside the last one: the priority (confirmed before proposed, none last), the owner's order, the band, the size (the
  smaller first), how many of the freed items are P0 or P1, the exact count, the id.

An item that waits on the owner, on another item or on another worker keeps its place and says so; the text lists, by
group, those one can act on (``startable``, ``waiting``), ``--json`` the whole order.

A prerequisite in another store is read there, and one merged in the engine is met only once the pinned release holds
it (brain.releasedeps). The items merged and not closed yet of a project with an open wave count done, as ``brain
next`` counts them (brain.lots.merged_of: what still holds work and a life item stay open).

``--json`` is ``next-all/v1`` (docs/next-all.md, brain.contracts): a reader ignores a key and a row's ``kind`` it does
not know. The compiled rows are under a key of their own, ``scopes``, so ``projects`` holds one row per project.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from functools import cached_property
from pathlib import Path

from . import (chain, closemerged, config, crossstore, hosted, lots, planclaims, projects, ranking, ready, releasedeps, scopes,
               sizing, typologies, waves)

V = 1
FORMAT = f"next-all/v{V}"
# What an item frees, the least of each band. 5: the count from which a P2 is worth a P1's place. Measured on a registry
# of 1136 open items: 32 of its 488 P2s reach it, beside 62 P0s and P1s, few enough to read (3 would give 62, 8 only 9).
BANDS = (("large", 5), ("some", 1), ("none", 0))
HIGH = ("P0", "P1")       # a high effect by the owner's word alone
BY_EFFECT = ("P2",)       # a high effect only from the band « large »; a P3 never
GROUPS = {"small": ("S",), "medium": ("M",), "large": ("L", "XL")}   # a high effect's group -> its sizes, in order
REST = "rest"
TITLES = {"small": "Small, large effect", "medium": "Medium, large effect", "large": "Large, one at a time",
          REST: "Everything else"}
STATES = ("startable", "doing", "blocked", "waiting", "claimed")
ACT = ("startable", "waiting")   # the states the text lists: the others wait on no one who reads it
TOP, NEXT = 5, 3                 # the items each group lists, and each row's next ones
KINDS = {"project": "write", "read": "read", "mount": "mount"}   # a scope tree node shown as a row -> its access
KEYS = {"document": ("v", "format", "scope", "owner", "projects", "scopes", "totals", "backlog", "ready", "gate",
                     "errors"),
        "project": ("project", "kind", "parent", "title", "access", "found", "wave", "open", *STATES, "next", "hosted",
                    "note"),
        "wave": ("id", "release", "items", "open", "done"),
        "scope": ("scope", "parent", "title", "projects", "unread", "waves", "open", *STATES),
        "waves": ("projects", "items", "open", "done"),
        "hosted": ("project", "store", "items", "by"),
        "item": ("rank", "group", "id", "project", "for", "title", "state", "status", "priority", "proposed", "order",
                 "effect", "frees", "frees_high", "size", "wave", "after", "unreleased", "waits_on_owner", "claim",
                 "explain"),
        "ready": (*ready.KEYS, "project"),
        "totals": ("projects", "open", *STATES), "gate": ("state", "pin", "repo", "pending", "error"),
        "states": STATES, "effects": tuple(b for b, _ in BANDS), "groups": (*GROUPS, REST)}


def band(frees: int) -> str:
    return next(name for name, least in BANDS if frees >= least)


def state(plan: waves.Plan, nid: str) -> str:
    """An open item's one state (the docstring's order)."""
    status = plan.status(nid)
    if status == "doing":
        return "doing"
    if plan.blockers(nid):
        return "blocked"
    if plan.owner_waits(nid):
        return "waiting"
    if status == "blocked":
        return "blocked"
    return "claimed" if plan.held(nid) else "startable"


@dataclass
class Part:
    """One loaded project as read: its own plan (its waves), the ids of its work items, what could not be read."""
    project: projects.Project
    plan: waves.Plan | None = None
    stores: list[tuple[str, Path]] = field(default_factory=list)   # (its path from the project's root, the store)
    note: str = ""


@dataclass
class Backlog:
    """Every store of the registry read once, and the plan of their nodes and edges together."""
    root: Path
    tree: scopes.Tree
    node: str = scopes.GLOBAL
    parts: dict[str, Part] = field(default_factory=dict)
    plan: waves.Plan = field(default_factory=lambda: waves.Plan({}))   # every store's: the prerequisites, the chains
    home: dict[str, str] = field(default_factory=dict)   # node id -> the project whose store holds it
    store: dict[str, str] = field(default_factory=dict)  # node id -> that store, from its project's root
    errors: list[str] = field(default_factory=list)

    # --- what each item is ---

    @cached_property
    def items(self) -> list[str]:
        """Every open work item, whatever the scope."""
        return [i for i in self.plan.nodes if self.open(i)]

    def open(self, nid: str) -> bool:
        return self.plan.is_item(nid) and self.plan.status(nid) in waves.OPEN

    @cached_property
    def _down(self) -> dict[str, set[str]]:
        return chain.dependents(self.plan.edges)

    def frees(self, nid: str) -> tuple[int, int]:
        """(the open items it frees, those of them P0 or P1)."""
        if nid not in self._freed:
            found = chain.downstream([nid], self._down, self.open)
            self._freed[nid] = len(found), sum(1 for i in found if self.plan.ranker.priority(i)[0] in HIGH)
        return self._freed[nid]

    @cached_property
    def _freed(self) -> dict[str, tuple[int, int]]:
        return {}

    def size(self, nid: str) -> str:
        """Its size, '' when it has none (or one off the scale)."""
        s = str(waves._props(self.plan.nodes.get(nid) or {}).get("size") or "")
        return s if s in sizing.SIZES else ""

    def high(self, nid: str) -> bool:
        """Whether it has a high effect: the owner's P0 or P1, or a P2 that frees a large band."""
        pri, _ = self.plan.ranker.priority(nid)
        return pri in HIGH or (pri in BY_EFFECT and band(self.frees(nid)[0]) == BANDS[0][0])

    def group(self, nid: str) -> str:
        size = self.size(nid) or ranking.DEFAULT_SIZE
        return next(g for g, sizes in GROUPS.items() if size in sizes) if self.high(nid) else REST

    def key(self, nid: str) -> tuple:
        """Its place in the order: its group's, then its place inside it (the docstring)."""
        pri, proposed = self.plan.ranker.priority(nid)
        order = ranking.order_of(self.plan.nodes[nid])
        order = math.inf if order is None else order
        n, high = self.frees(nid)
        level, effect = ranking.PRIORITY.get(pri, 9), [b for b, _ in BANDS].index(band(n))
        group = self.group(nid)
        if group != REST:
            return list(GROUPS).index(group), proposed, level, order, effect, -n, nid
        size = list(sizing.SIZES).index(self.size(nid) or ranking.DEFAULT_SIZE)
        return len(GROUPS), level, proposed, order, effect, size, -high, -n, nid

    def wave_of(self, nid: str) -> str:
        """The wave of its own project it is in now, '' for none (two projects may name their waves alike)."""
        part = self.parts.get(self.home.get(nid, ""))
        return (part.plan.wave_of(nid) or "") if part and part.plan else ""

    # --- the projects the items live under ---

    @cached_property
    def _named(self) -> dict[str, str]:
        """A name an item's ``props.repo`` may give a project -> its id: its id, an alias, its folder."""
        out = {a.lower(): nid for a, nid in self.tree.aliases.items() if nid in self.parts}
        for name, part in self.parts.items():
            if not part.project.shares_root_with:
                out.setdefault(projects._repo_folder(part.project.root).lower(), name)
        out.update({name.lower(): name for name in self.parts})
        return out

    def named(self, nid: str) -> dict[str, str]:
        """The projects an item names beside its own store's -> the prop that names them."""
        p = waves._props(self.plan.nodes[nid])
        by = "repo" if p.get("repo") else "where"
        out = {}
        for part in str(p.get(by) or "").split(","):
            words = re.split(r"[\s(]", part.strip(), maxsplit=1)[0]
            project = self._named.get(words.split("/")[-1].lower())
            if project and project != self.home.get(nid):
                out[project] = f"props.{by}"
        return out

    @cached_property
    def hosted(self) -> dict[str, list[str]]:
        """project -> the open items other stores hold for it."""
        out: dict[str, list[str]] = defaultdict(list)
        for nid in self.items:
            for project in self.named(nid):
                out[project].append(nid)
        return out

    @cached_property
    def _ever(self) -> set[str]:
        """The projects other stores hold an item for, open or closed: one with none open has 0, not an unknown count."""
        return {project for nid in self.plan.nodes if self.plan.is_item(nid) for project in self.named(nid)}

    @cached_property
    def own(self) -> dict[str, list[str]]:
        """project -> the open items of its own stores."""
        out: dict[str, list[str]] = defaultdict(list)
        for nid in self.items:
            out[self.home[nid]].append(nid)
        return out

    @cached_property
    def shown(self) -> list[str]:
        """The nodes of the scope that get a row, in the registry's order."""
        under = None if self.node == scopes.GLOBAL else set(self.tree.subtree(self.node))
        return [k for k, n in self.tree.nodes.items() if n.kind in KINDS and (under is None or k in under)]

    @cached_property
    def scoped(self) -> list[str]:
        """The open items of the scope, each once, in their order."""
        ids = {i for name in self.shown for i in [*self.own.get(name, ()), *self.hosted.get(name, ())]}
        return sorted(ids, key=self.key)

    # --- the rows ---

    def row(self, name: str) -> dict:
        """A project's row (KEYS["project"])."""
        n = self.tree.nodes[name]
        part = self.parts.get(name)
        out = {"project": name, "kind": "project", "parent": n.parent,
               "title": n.title or (part.project.title if part else ""), "access": KINDS[n.kind], "found": None,
               "wave": None, "open": None, **dict.fromkeys(STATES), "next": [], "hosted": [], "note": ""}
        if part is None:
            return out | {"note": self._unloaded(name)}
        out |= {"found": part.project.root.is_dir(), "note": part.note}
        own, hosted = self.own.get(name, []), self.hosted.get(name, [])
        out["hosted"] = self._hosts(name, hosted)
        where = ", ".join(f"{h['items']} in {h['project']}'s store" for h in out["hosted"])
        if part.note:   # its own items are not known: what another store holds is no count of them
            return out | {"note": f"{part.note}; {where}" if where else part.note}
        bare = part.plan is None or not any(part.plan.is_item(i) for i in part.plan.nodes)
        if bare and name not in self._ever:
            here = "no item in its store" if part.plan else "no store here"
            return out | {"note": f"{here}, and no item of another store names it"}
        ids = sorted(hosted if bare else own, key=self.key)
        held = Counter(state(self.plan, i) for i in ids)
        out |= {"open": len(ids), **{s: held[s] for s in STATES}}
        if bare:
            out["note"] = f"its items live in another store: {where or 'none open'}"
        elif where:
            out["note"] = f"and {where}"
        wave = self._wave(part)
        out["wave"] = wave
        act = [i for i in ids if state(self.plan, i) == "startable"]
        inside = [i for i in act if wave and self.wave_of(i) == wave["id"]]
        return out | {"next": (inside or act)[:NEXT]}

    @cached_property
    def compiled(self) -> dict[str, list[str]]:
        """Each node of the scope that has a shown project below it -> the shown projects of its subtree (itself when
        it is one), in the tree's order, the scope's own node first."""
        shown, out = set(self.shown), {}
        for nid in ([scopes.GLOBAL] if self.node == scopes.GLOBAL else []) + self.tree.subtree(self.node):
            under = [k for k in self.tree.subtree(nid) if k in shown]
            if set(under) - {nid}:
                out[nid] = under
        return out

    def scope_row(self, nid: str, rows: dict[str, dict]) -> dict:
        """The waves and the open items under a node, added up from its projects' ``rows`` (KEYS["scope"]): the same
        items as the totals of a ``--scope`` on it. Its counts are unknown when no project below it has known ones and
        no other store holds an item for them."""
        n, under = self.tree.nodes.get(nid), self.compiled[nid]
        unread = [k for k in under if rows[k]["open"] is None]
        found = [rows[k]["wave"] for k in under if rows[k]["wave"]]
        out = {"scope": nid, "parent": n.parent if n else "", "title": n.title if n else "", "projects": len(under),
               "unread": len(unread),
               "waves": {"projects": len(found), **{k: sum(w[k] for w in found) for k in ("items", "open", "done")}},
               "open": None, **dict.fromkeys(STATES)}
        ids = {i for k in under for i in [*self.own.get(k, ()), *self.hosted.get(k, ())]}
        if not ids and len(unread) == len(under):
            return out
        held = Counter(state(self.plan, i) for i in ids)
        return out | {"open": len(ids), **{s: held[s] for s in STATES}}

    def _unloaded(self, name: str) -> str:
        if self.tree.nodes[name].kind == "mount":
            return "a tenant: another brain, never read into"
        if self.tree.nodes[name].kind == "read":
            return "read only: its items are not read"
        return projects.unloaded(name, self.root) or "not loaded"

    def _hosts(self, name: str, ids: list[str]) -> list[dict]:
        by: dict[tuple[str, str], list[str]] = defaultdict(list)
        for i in ids:
            by[self.home[i], self.store.get(i, "")].append(i)
        return [{"project": p, "store": s, "items": len(found),
                 "by": ", ".join(sorted({self.named(i)[name] for i in found}))} for (p, s), found in by.items()]

    def _wave(self, part: Part) -> dict | None:
        pend = waves.pending_waves(part.plan) if part.plan else []
        if not pend:
            return None
        ids = part.plan.items_of(pend[0])
        status = [part.plan.status(i) for i in ids]
        return {"id": pend[0], "release": part.plan.label(pend[0]), "items": len(ids),
                "open": sum(s in waves.OPEN for s in status), "done": status.count("done")}

    def item(self, rank: int, nid: str) -> dict:
        """An item's row (KEYS["item"])."""
        pri, proposed = self.plan.ranker.priority(nid)
        n, high = self.frees(nid)
        return {"rank": rank, "group": self.group(nid), "id": nid, "project": self.home[nid],
                "for": sorted(self.named(nid)), "title": str(self.plan.nodes[nid].get("title") or ""),
                "state": state(self.plan, nid),
                "status": self.plan.status(nid), "priority": pri, "proposed": bool(pri and proposed),
                "order": ranking.order_of(self.plan.nodes[nid]), "effect": band(n), "frees": n, "frees_high": high,
                "size": self.size(nid), "wave": self.wave_of(nid), "after": self.plan.blockers(nid),
                "unreleased": self.plan.unreleased(nid), "waits_on_owner": self.plan.owner_waits(nid),
                "claim": self.plan.claims.get(nid), "explain": self.explain(nid)}

    def explain(self, nid: str) -> str:
        """Each part of its place: its group and why, then what is compared inside it."""
        pri, proposed = self.plan.ranker.priority(nid)
        order = ranking.order_of(self.plan.nodes[nid])
        n, high = self.frees(nid)
        least = dict(BANDS)
        said = {"large": f"{least['large']} or more", "some": f"1 to {least['large'] - 1}", "none": "nothing"}
        why = "" if self.group(nid) != REST else \
            f" (P0 or P1, or P2 that frees {least['large']} or more, is a large effect)"
        parts = [f"group {TITLES[self.group(nid)].lower()}{why}"]
        parts.append(f"priority {pri} ({'proposed' if proposed else 'confirmed'})" if pri else "no priority")
        parts += [f"the owner's order {order:g}"] if order is not None else []
        parts.append(f"effect {band(n)} ({said[band(n)]}): frees {n} open item(s), {high} of them P0 or P1")
        size = self.size(nid)
        return "; ".join([*parts, f"size {size}" if size else f"no size, read as {ranking.DEFAULT_SIZE}"])

    def ready(self, today: date) -> list[dict]:
        """brain.ready's rows over the scope, each with its project."""
        return [{**r, "project": self.home[r["id"]]} for r in ready.rows(self.plan, today, only=self.scoped)]

    def ready_by_project(self, today: date) -> dict[str, list[dict]]:
        """brain.ready's rows of every store, by the project that holds them (the alerts pass)."""
        out: dict[str, list[dict]] = defaultdict(list)
        for r in ready.rows(self.plan, today):
            out[self.home[r["id"]]].append(r)
        return out

    def as_dict(self, today: date) -> dict:
        """``next-all/v1`` (KEYS["document"])."""
        rows = [self.row(name) for name in self.shown]
        by = {r["project"]: r for r in rows}
        held = Counter(state(self.plan, i) for i in self.scoped)
        gate = self.plan.gate if self.plan.gate is not None else releasedeps.Gate()
        return {"v": V, "format": FORMAT, "scope": self.node, "owner": config.name_of(self.root), "projects": rows,
                "scopes": [self.scope_row(k, by) for k in self.compiled],
                "totals": {"projects": len(rows), "open": len(self.scoped), **{s: held[s] for s in STATES}},
                "backlog": [self.item(k, i) for k, i in enumerate(self.scoped, 1)], "ready": self.ready(today),
                "gate": gate.as_dict(), "errors": list(self.errors)}


# --- reading ---

def read(root: Path, node: str = scopes.GLOBAL, *, overlay: bool = True) -> Backlog:
    """Every store of the registry read once. ``overlay``: the claims of other workers and the items merged and not
    closed are read too (brain next --all; not the alerts pass, which reads no network and no pull request). A store
    that cannot be read is said (``errors``, its row's note) and the others are read."""
    b = Backlog(root, scopes.load(root), node)
    seen: set[str] = set()
    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    ddrs: dict[str, list[str]] = defaultdict(list)
    claims: dict[str, dict] = {}
    for name, p in projects.load(root).items():
        part = b.parts[name] = Part(p)
        _read_part(b, part, seen)
        if part.plan is None:
            continue
        if overlay:
            _overlay(b, part, claims)
        for k, n in part.plan.nodes.items():
            if k not in nodes:
                nodes[k], b.home[k] = n, name
            elif n.get("type") == "WorkItem":
                b.errors.append(f"{name}: {k} is also in {b.home[k]}'s store, and counted there (brain check --all)")
        edges += part.plan.edges
        for k, found in part.plan.ddrs.items():
            ddrs[k] += [d for d in found if d not in ddrs[k]]
    b.plan = waves.build(nodes, edges, ddrs)
    b.plan.claims, b.plan.gate = claims, releasedeps.read(root)
    b.errors += b.plan.gate.lines()
    return b


def _read_part(b: Backlog, part: Part, seen: set[str]) -> None:
    """A project's stores not read yet (a store two entries name is the first's) into one plan of its own."""
    p = part.project
    if not p.root.is_dir():
        part.note = "not found on this machine"
        return
    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    ddrs: dict[str, list[str]] = {}
    for store in projects.stores_of(p):
        if not (store / "schema.yaml").is_file() or crossstore._key(store) in seen:
            continue
        seen.add(crossstore._key(store))
        rel = crossstore._rel(store, p.root)
        try:
            one = waves.load(store, p.root)
        except Exception as exc:   # noqa: BLE001 - one store's bad file or record: said, the other stores are read
            part.note = f"{rel} cannot be read ({type(exc).__name__}): brain --project {p.name} check says why"
            b.errors.append(f"{p.name}: {part.note}")
            continue
        part.stores.append((rel, store))
        nodes.update(one.nodes)
        edges += one.edges
        ddrs.update(one.ddrs)
        for k in one.nodes:
            b.store.setdefault(k, rel)
    if part.stores:
        part.plan = waves.build(nodes, edges, ddrs)


def _overlay(b: Backlog, part: Part, claims: dict[str, dict]) -> None:
    """The claims on a project's items, and its items merged and not closed counted done (a project with an open
    wave: brain next reads them from the release before it)."""
    p, (_, store) = part.project, part.stores[0]
    view = planclaims.read(b.root, store, p.name)
    if view.error:
        b.errors.append(f"{p.name}: {view.lines()[0]}")
    planclaims.mark(part.plan, view)
    claims.update(part.plan.claims)
    pend = waves.pending_waves(part.plan)
    if not pend:
        return
    try:
        try:
            found, bad = projects.repos_of(p), ""
        except ValueError as exc:   # RepoError, a path on another Windows drive: what merged in hosted repos still counts
            found, bad = [], " ".join(str(exc).split())[:160]
            b.errors.append(f"{p.name}: the merged items could not be read ({bad})")
        unread: list[str] = []
        for _, at in part.stores:   # brain wave plan's repos, for each of the stores read as one here
            found, why = hosted.with_guests(found, at, b.root)
            unread += why
        b.errors += [f"{p.name}: the merges of a project's repos could not be read ({why})"
                     for why in dict.fromkeys(unread)]
        if bad and not found:
            return
        repos = [(r.name, r.path) for r in found]
        kinds = typologies.Kinds(p.lifecycle, typologies.load(config.load(b.root)))   # the stores of a part are its own
        merged = lots.merged_of(part.plan, pend[0], repos, kinds)
    except (ValueError, RuntimeError, OSError) as exc:   # RepoError, CatalogError, a path on another Windows drive
        b.errors.append(f"{p.name}: the merged items could not be read ({' '.join(str(exc).split())[:160]})")
        return
    b.errors += [f"{p.name}: the merges of {repo} could not be read ({' '.join(str(why).split())[:160]}): its items "
                 "merged and not closed count open" for repo, why in (merged[0].get("skipped") or {}).items()
                 if not str(why).startswith(closemerged.NO_LEDGER)]   # a planning repo is left out by design
    part.plan = lots.as_done(part.plan, merged[1])


# --- the text ---

def _cell(v) -> str:
    return "-" if v is None else str(v)


def _table(rows: list[dict]) -> list[str]:
    """The projects' table, its columns as wide as their longest cell; a row's note under it."""
    head = ["project", "wave", "open", *STATES, "next"]
    cells = []
    for r in rows:
        w = r["wave"]
        name = r["project"] + ("" if r["access"] == "write" else f" ({r['access']})")
        cells.append([name, f"{w['release']} ({w['open']}/{w['items']} open)" if w else "-", _cell(r["open"]),
                      *(_cell(r[s]) for s in STATES), ", ".join(r["next"]) or "-"])
    width = [max(len(c[k]) for c in [head, *cells]) for k in range(len(head) - 1)]

    def text(c: list[str]) -> str:
        left = [c[k].ljust(width[k]) if k < 2 else c[k].rjust(width[k]) for k in range(len(width))]
        return "  " + "  ".join([*left, c[-1]]).rstrip()
    out = [text(head)]
    for r, c in zip(rows, cells):
        out.append(text(c))
        if r["note"]:
            out.append(f"      {r['note']}")
    return out


def _wave_lines(rows: list[dict]) -> list[str]:
    """The compiled rows of the nodes with an open wave below them, [] when no project has one."""
    rows = [r for r in rows if r["waves"]["projects"]]
    if not rows:
        return []
    wide = max(len(r["scope"]) for r in rows)
    out = ["Waves by scope (computed from the projects' own, each item once):"]
    for r in rows:
        w = r["waves"]
        known = "not known" if r["open"] is None else f"{r['open']} open item(s) in all"
        out.append(f"  {r['scope']:<{wide}}  {w['projects']} of {r['projects']} project(s) in a wave: {w['done']} of "
                   f"{w['items']} item(s) done, {w['open']} open; {known}"
                   + (f" ({r['unread']} project(s) with no known count)" if r["unread"] and known != "not known"
                      else ""))
    return out


def _effect(r: dict) -> str:
    return f"frees {r['frees']}" + (f" ({r['frees_high']} P0/P1)" if r["frees_high"] else "")


def _item_lines(r: dict, owner: str, explain: bool, wide: tuple[int, int]) -> list[str]:
    pri = (r["priority"] + ("?" if r["proposed"] else "")) or "-"
    out = [f"  {r['rank']:>4}. {pri:<3} {_effect(r):<{wide[0]}} {r['size'] or 'unsized':<7} {r['project']:<{wide[1]}} "
           f"{r['id']}: {waves._short(r['title'], 90)}"]
    if r["waits_on_owner"]:
        out.append(f"        waits on {owner}: {'; '.join(r['waits_on_owner'])}")
    return out + ([f"        {r['explain']}"] if explain else [])


def _group_lines(rows: list[dict], listed: dict[str, list[dict]], owner: str, explain: bool) -> list[str]:
    """Each group as a section: its title, how many of its items one can take and how many are held, its first ones."""
    out: list[str] = []
    shown = [r for found in listed.values() for r in found]
    wide = (max((len(_effect(r)) for r in shown), default=0), max((len(r["project"]) for r in shown), default=0))
    for group, title in TITLES.items():
        held = Counter(r["state"] for r in rows if r["group"] == group)
        if not held:
            continue
        take = sum(held[s] for s in ACT)
        names = {"doing": "in progress", "blocked": "after another item or blocked", "claimed": "claimed"}
        rest = [f"{held[s]} {said}" for s, said in names.items() if held[s]]
        out.append(f"{title}: {take} to take" + (f" (and {', '.join(rest)})" if rest else ""))
        for r in listed[group]:
            out += _item_lines(r, owner, explain, wide)
    return out


def render(data: dict, top: int = TOP, explain: bool = False) -> list[str]:
    """The text of :meth:`Backlog.as_dict`: the projects, then the first ``top`` items to take of each group."""
    t, owner = data["totals"], data["owner"]
    scope = "" if data["scope"] == scopes.GLOBAL else f" under {data['scope']}"
    out = [f"{t['projects']} project(s){scope}: {t['open']} open item(s), {t['startable']} startable, "
           f"{t['doing']} doing, {t['blocked']} blocked, {t['waiting']} waiting on {owner}, {t['claimed']} claimed"]
    out += _table(data["projects"])
    out += _wave_lines(data["scopes"])
    rows = data["backlog"]
    listed = {g: [r for r in rows if r["group"] == g and r["state"] in ACT][:top] for g in TITLES}
    out += _group_lines(rows, listed, owner, explain)
    out += ready.lines(data["ready"])
    return [ready.plain(line) for line in out + [f"not read: {e}" for e in data["errors"]]]
