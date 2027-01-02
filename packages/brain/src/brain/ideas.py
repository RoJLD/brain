"""The ideas of a store: what comes before a work item, a spec or a project (``brain idea``, ``brain ideas``;
wi-brain-ideation-board, docs/ideas.md). An idea is a node of type Idea (research_graph's ``ideas`` layer) in its own
project's store, or in its host's for a hosted project (brain.hosted): it holds the words as they were said
(``props.idea``), who said them (``props.by``) and where they came from (``props.source``), and leaves by one of four
doors: promoted (it became an item or a spec), superseded (folded into another node), deferred (put away, with a
reason) or dropped (given up, with a reason).

What the writers keep true:

- **Nothing that waits is lost.** An item that depends on an idea waits until it is decided (brain.chain.met). When an
  idea becomes something else, the edges that named it (:data:`MOVED`) name what it became; putting an idea away or
  giving it up is refused while something open waits on it.
- **A write is whole.** Each command checks, then writes several files; a refusal midway puts every file of the store
  back (:func:`whole`).
- **An idea that was an item goes back.** ``props.was`` keeps what the change of type took away (:func:`give_back`).
- **Never in a looser place.** An idea filed in a store for another project (``--scope``) is refused when that
  project is of a stricter class than the store, and any idea in a store whose repository is public
  (:func:`misplaced`).

The page (:data:`FILE`) shows the ideas of every store at one root; ``brain sync`` writes it, ``brain check`` names it
when stale. Nothing here reads the network, except the claims when they are on."""

from __future__ import annotations

import contextlib
import html
import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path

from . import crossstore, graph, hosted, projects, stateio

V = 1                     # brain ideas --json's shape (schemas/ideas.schema.json)
TYPE = "Idea"
FILE = "ideas_graph.md"
LAYER = "research_graph --store {store} layers add ideas --write"
UPGRADE = "research_graph --store {store} layers upgrade ideas --write"
OPEN, AWAY = ("open", "active"), ("deferred",)
LIVE = OPEN + AWAY                                         # what the commands may still decide on
DECIDED = ("promoted", "superseded", "validated", "dropped")
STATUSES = LIVE + DECIDED
WAITS = ("depends_on", "gated_by")                         # an edge of these from a node: it waits on the idea
MOVED = (*WAITS, "led_to")                                 # the incoming edges that follow the idea into what it became
BECAME = "promoted_to"
LINKS = ("theme", "module", "feature", "outcome")          # where an idea belongs, all optional
TAKEN = re.compile(r"stage|board|priority.*|size.*|wave_planned|carried_to")   # an item's props an idea does not have
SAID = re.compile(r"\s*([^,;:«»()\"]{1,60}?)\s*,\s*(\d{4}-\d{2}-\d{2})")       # « Ada, 2030-01-02: ... »
CLOSED = {"done", "dropped", "reached", "superseded", "promoted", "validated", "retired", "resolved", "rejected"}


class IdeaError(graph.GraphError):
    """A command on an idea that cannot be done: the reason, and nothing is written."""


# --- the store -----------------------------------------------------------------------------------------------------

def supported(store: Path) -> bool:
    return (store / "schema.yaml").is_file() and TYPE in (graph.load_schema(store).get("node_types") or [])


def ready(store: Path, became: bool = False) -> None:
    """IdeaError unless the store has the layer, at version 2 when the command writes what an idea ``became``."""
    if not (store / "schema.yaml").is_file():
        raise IdeaError(f"{store}: no graph store here (no schema.yaml): brain init, or --store")
    schema = graph.load_schema(store)
    if TYPE not in (schema.get("node_types") or []):
        raise IdeaError(f"{store / 'schema.yaml'} has no {TYPE} type (the ideas layer): {LAYER.format(store=store)}")
    if became and (BECAME not in (schema.get("edge_types") or []) or "promoted" not in graph._statuses(store, TYPE)):
        raise IdeaError(f"{store / 'schema.yaml'} holds the ideas layer before its version 2 (no {BECAME}): "
                        + UPGRADE.format(store=store))


def _props(node: dict) -> dict:
    p = node.get("props")
    return p if isinstance(p, dict) else {}


def _nodes(store: Path) -> dict[str, dict]:
    return {nid: n for nid, (_, n) in graph.node_index(store).items()}


def _day(text: str, what: str) -> str:
    from .premiseeval import is_day
    if not is_day(text):
        raise IdeaError(f"{what} {text!r}: YYYY-MM-DD")
    return text


@contextlib.contextmanager
def whole(store: Path):
    """The writes of the block, all or none: on any error each file of the store's layers is put back as it was."""
    def files() -> set[Path]:
        return {store / "edges.yaml", *(store / "nodes").glob("*.yaml"), *(store / "edges").glob("*.yaml")}
    before = {f: f.read_bytes() for f in files() if f.is_file()}
    try:
        yield
    except BaseException:
        for f in files() - set(before):
            f.unlink(missing_ok=True)
        for f, data in before.items():
            if not f.is_file() or f.read_bytes() != data:
                f.write_bytes(data)
        raise


def _idea(store: Path, nid: str, nodes: dict[str, dict], doing: str) -> dict:
    """The idea ``nid`` (its id or an alias), refused when it is none or already decided."""
    nid = nid if nid in nodes else graph.canonical(store, nid)
    node = nodes.get(nid)
    if node is None:
        raise IdeaError(f"{nid}: no node of this store ({store})")
    if node.get("type") != TYPE:
        raise IdeaError(f"{nid}: a {node.get('type')}, not an idea"
                        + (f": brain idea add --from {nid}" if node.get("type") == "WorkItem" else ""))
    if node.get("status") not in LIVE:
        raise IdeaError(f"{nid}: already {node.get('status')}: {doing} takes an idea that is {', '.join(LIVE)}")
    return node


@dataclass
class Edge:
    src: str
    type: str
    dst: str
    file: str          # relative to the store
    props: dict = field(default_factory=dict)
    generated: bool = False


def _edges(store: Path) -> list[Edge]:
    out = []
    for f in [store / "edges.yaml", *sorted((store / "edges").glob("*.yaml"))]:
        gen = f.name.startswith(graph.GENERATED_PREFIX)
        out += [Edge(str(e["from"]), str(e.get("type")), str(e["to"]), f.relative_to(store).as_posix(),
                     dict(e.get("props") or {}), gen)
                for e in graph.load_yaml_list(f) if isinstance(e, dict) and e.get("from") and e.get("to")]
    return out


@dataclass
class Waiting:
    """A node that waits on an idea: the store that holds the edge ('' for the idea's own), its type and status."""
    nid: str
    status: str
    store: str = ""

    def line(self) -> str:
        return f"{self.nid} [{self.status or '?'}]" + (f" in {self.store}" if self.store else "")


def _elsewhere(root: Path | None, store: Path, nid: str) -> list[tuple[str, Path, Edge]]:
    """The edges of the registry's other stores that name ``nid`` and would follow it (:data:`MOVED`)."""
    out = []
    for label, other in crossstore._others(root, store):
        files = [other / "edges.yaml", *graph.listing(other / "edges", "*.yaml")]
        try:
            if any(f.is_file() and nid.encode() in f.read_bytes() for f in files):
                out += [(label, other, e) for e in _edges(other) if e.dst == nid and e.type in MOVED]
        except crossstore._unreadable():   # its own check says why
            continue
    return out


def waiting(root: Path | None, store: Path, nid: str, nodes: dict[str, dict]) -> list[Waiting]:
    """The open nodes that depend on ``nid``, in its store and in the registry's others."""
    def one(src: str, held: dict[str, dict], label: str = "") -> list[Waiting]:
        status = str((held.get(src) or {}).get("status") or "")
        return [] if status in CLOSED else [Waiting(src, status, label)]
    out = [w for e in _edges(store) if e.dst == nid and e.type in WAITS for w in one(e.src, nodes)]
    for label, other, e in _elsewhere(root, store, nid):
        if e.type in WAITS:
            out += one(e.src, _nodes(other), label)
    return out


# --- where an idea may be filed ------------------------------------------------------------------------------------

def stamp(clause: dict | None) -> dict[str, str]:
    """The props that make a node satisfy a hosted project's filter (brain.hosted's grammar): the first branch of an
    ``any``, every branch of an ``all``, the first name of a leaf; {} without a filter."""
    out: dict[str, list[str]] = {}

    def walk(c) -> None:
        if not isinstance(c, dict) or len(c) != 1:
            return
        (key, value), = c.items()
        if key == "any":
            walk(value[0] if isinstance(value, list) and value else None)
        elif key == "all":
            for one in value if isinstance(value, list) else []:
                walk(one)
        elif key in hosted.LEAVES:
            name = str(value[0] if isinstance(value, list) else value).strip()
            have = out.setdefault(hosted.LEAVES[key][0], [])
            if name.casefold() not in (v.casefold() for v in have):
                have.append(name)
    walk(clause)
    return {k: ", ".join(v) for k, v in out.items()}


def scoped(root: Path | None, name: str, owner: str) -> str:
    """The project ``--scope`` names, '' when it is the store's own: a project of the registry with neither a store
    nor a hosted backlog (any other keeps its ideas with its items)."""
    from . import projectids
    name = projectids.canonical(name, root, what="--scope") or name
    if name == owner:
        return ""
    if name not in projects.raw(root):
        raise IdeaError(f"--scope {name}: no project of the registry (brain projects)")
    p = projects.load(root).get(name)
    if p is not None and (hosted.declared(p) is not None
                          or any((s / "schema.yaml").is_file() for s in projects.stores_of(p))):
        raise IdeaError(f"--scope {name}: this project keeps its own backlog, its ideas go there: brain --project "
                        f"{name} idea add")
    return name


def misplaced(at: Path, store: Path, owner: str, scope: str = "", root: Path | None = None) -> str:
    """Why an idea may not be filed in ``store`` (of the project ``owner``, in the checkout ``at``), '' when it may:
    its repository is public, or ``scope``'s class is stricter than the store's. ``root``: the brain whose config.json
    and scope tree say so."""
    from . import classes, config, public, scopes
    cfg = config.load(root)
    slug = public.remote_of(at, cfg)[1]
    if public.is_public(slug, cfg):
        mine = classes.own_project(cfg) or "<your brain's project>"
        return (f"{slug} is a public repository: an idea holds someone's words and never goes there. File it in the "
                f"brain's private store: brain --project {mine} idea add ... --scope {scope or owner}")
    if not scope:
        return ""
    have = _store_class(cfg, store, owner)
    want, node = classes.floor(cfg, scope)
    tree = scopes.load(cfg.root, cfg)
    if scopes.personal(tree, scope) and classes.RANK.get(want, -1) < classes.RANK[scopes.CONFIDENTIAL]:
        want, node = scopes.CONFIDENTIAL, scopes.PERSONAL_SPHERE
    if want and classes.RANK.get(have, -1) < classes.RANK[want]:
        return (f"--scope {scope} is {want} (set by {node}) and this store is {have or 'of no declared class'}: its "
                "ideas never go in a looser store")
    return ""


def _store_class(cfg, store: Path, owner: str) -> str:
    """The class of a store: the one config.json declares for its files when it is in the brain's own repository, else
    the floor of its project; '' without either."""
    from . import classes
    with contextlib.suppress(ValueError, classes.ClassError):   # not under the brain's root
        rel = (store.resolve() / "nodes" / "work.yaml").relative_to(cfg.root.resolve()).as_posix()
        found = classes.store_of(classes.stores(cfg)[0], rel, cfg.root)
        if found is not None:
            return "confidential" if found.kind == "tenant" else found.cls
    return classes.floor(cfg, owner)[0]


# --- writing -------------------------------------------------------------------------------------------------------

def new_id(store: Path, project: str, title: str, slug: str = "") -> str:
    from .msg import slug as ascii_slug
    from .premises import slugify
    text = slugify(ascii_slug(slug or title).replace("-", " "))
    if not text or text == "general" and "general" not in (slug or title).lower():
        raise IdeaError(f"{title!r} gives no id: --slug WORDS")
    return f"idea-{project}-{text}"


def add(store: Path, project: str, title: str, *, words: str, by: str, source: str = "chat", scope: str = "",
        props: dict | None = None, where: dict | None = None, slug: str = "", today: str = "") -> dict:
    """A new idea, open. ``where``: a hosted project's filter, which the node must satisfy (:func:`stamp` gives the
    props it asks for that were not given)."""
    ready(store)
    words, by, title = words.strip(), by.strip(), " ".join(title.split())
    if not words or not by or not title:
        raise IdeaError("an idea needs a title, the words as they were said (--words) and who said them (--by)")
    made = {"idea": words, "by": by, "source": source.strip() or "chat", "created": today or date.today().isoformat()}
    if scope:
        made["scope"] = scope
    made |= {k: v for k, v in (props or {}).items() if v}
    if where is not None and not hosted.matches({"props": made}, where):
        made = {**stamp(where), **made}
        if not hosted.matches({"props": made}, where):
            raise IdeaError(f"{project} reads the ideas where {hosted.describe(where)}: this one would not be among "
                            "them (its props: " + ", ".join(f"{k}={made[k]}" for k in ("repo", "module") if k in made)
                            + ")")
    return graph.add_item(store, new_id(store, project, title, slug), title, node_type=TYPE, status="open", props=made,
                          today=today or None)


@dataclass
class Change:
    """One item that would become an idea (:func:`plan_from`): why not, else the node and the edges it loses."""
    nid: str
    refused: list[str] = field(default_factory=list)
    node: dict = field(default_factory=dict)
    edges: list[Edge] = field(default_factory=list)


def plan_from(root: Path | None, store: Path, ids: list[str], *, by: str = "", words: str = "", today: str = "",
              claimed: dict[str, str] | None = None, keep=None) -> list[Change]:
    """What ``brain idea add --from`` would do to each item, nothing written. ``claimed``: item -> its holder;
    ``keep``: a hosted project's filter (brain.hosted.Scope.keep), whose own items alone it may change."""
    from . import waves
    ready(store)
    if words and len(ids) > 1:
        raise IdeaError("--words is one idea's: one --from at a time with it")
    nodes, edges, plan = _nodes(store), _edges(store), waves.load(store)
    out = []
    for ref in dict.fromkeys(ids):
        nid = ref if ref in nodes else graph.canonical(store, ref)
        node = nodes.get(nid)
        if node is None or keep is not None and not keep(node):
            out.append(Change(nid, [f"no item of this project ({store})"]))
        elif node.get("type") != "WorkItem":
            out.append(Change(nid, [f"a {node.get('type')}, not a work item"]))
        else:
            out.append(_change(root, store, node, [e for e in edges if e.src == nid], nodes, plan.wave_of(nid),
                               by=by, words=words, today=today or date.today().isoformat(),
                               holder=(claimed or {}).get(nid, "")))
    return out


def _change(root, store: Path, node: dict, own: list[Edge], nodes: dict, wave, *, by: str, words: str, today: str,
            holder: str) -> Change:
    nid, props = str(node["id"]), _props(node)
    ch = Change(nid)
    if node.get("status") != "todo":
        ch.refused.append(f"it is {node.get('status')}: only a todo item becomes an idea")
    if holder:
        ch.refused.append(f"claimed by {holder}")
    if wave:
        ch.refused.append(f"in the wave {wave}")
    if props.get("pr"):
        ch.refused.append(f"it has a pull request ({props['pr']})")
    ch.refused += [f"{w.line()} waits on it" for w in waiting(root, store, nid, nodes)]
    said = SAID.match(str(props.get("idea") or ""))
    who = by.strip() or str(props.get("by") or "") or (said.group(1) if said else "")
    idea = str(props.get("idea") or "") or words.strip()
    if not idea:
        ch.refused.append("it holds no words (props.idea): --words")
    elif words and props.get("idea"):
        ch.refused.append("it holds its words already (props.idea): without --words")
    if not who:
        ch.refused.append("who said it is not written: --by")
    gone = {"part_of": [e for e in own if e.type == "part_of" and (nodes.get(e.dst) or {}).get("type") == "Milestone"],
            **{t: [e for e in own if e.type == t] for t in WAITS}}
    ch.edges = [e for rows in gone.values() for e in rows if not e.generated]
    left = [{"from": e.src, "to": e.dst, "type": e.type} for e in own if e not in ch.edges and not e.generated]
    ch.refused += [f"unlink it first: {line}" for line in graph.endpoint_problems(store, left, {nid: TYPE})]
    if len(gone["part_of"]) > 1:
        ch.refused.append("part of several milestones: unlink all but one")
    if ch.refused:
        return ch
    was: dict = {"type": "WorkItem", "status": node["status"], "at": today}
    if gone["part_of"]:
        was["milestone"] = gone["part_of"][0].dst
    for key, etype in (("waits_on", "depends_on"), ("gated_by", "gated_by")):
        if gone[etype]:
            was[key] = [e.dst for e in gone[etype]]
    taken = {k: v for k, v in props.items() if TAKEN.fullmatch(k)}
    if taken:
        was["props"] = taken
    for k, v in (("idea", idea), ("by", who), ("source", "item"), ("created", said.group(2) if said else "")):
        if v and not props.get(k):
            was.setdefault("added", []).append(k)
            props = {**props, k: v}
    ch.node = {**node, "type": TYPE, "status": "open",
               "props": {**{k: v for k, v in props.items() if k not in taken}, "was": was}}
    return ch


def apply_from(store: Path, changes: list[Change]) -> None:
    """The changes of type written, all or none; refused whole while one of them is."""
    bad = [c for c in changes if c.refused]
    if bad:
        raise IdeaError("; ".join(f"{c.nid}: {'; '.join(c.refused)}" for c in bad))
    with whole(store):
        for c in changes:
            for e in c.edges:
                graph.unlink(store, e.src, e.dst, e.type)
            graph._edit(store, c.nid, lambda n, new=c.node: (n.clear(), n.update(new)))


def give_back(store: Path, nid: str) -> dict:
    """An idea that was an item, an item again (``props.was``): its type, status, props and edges as they were."""
    nodes = _nodes(store)
    node = _idea(store, nid, nodes, "--back")
    nid, props = str(node["id"]), dict(_props(node))
    was = props.pop("was", None)
    if not isinstance(was, dict) or not was.get("type"):
        raise IdeaError(f"{nid}: it was no item (no props.was): brain idea promote {nid} --new wi-...")
    for k in (*was.get("added", []), "deferred", "dropped"):
        props.pop(k, None)
    props |= was.get("props") or {}
    new = {**node, "type": was["type"], "status": was.get("status") or "todo", "props": props}
    if not props:
        new.pop("props")
    wanted = [(t, "depends_on") for t in was.get("waits_on") or []]
    wanted += [(t, "gated_by") for t in was.get("gated_by") or []]
    wanted += [(was["milestone"], "part_of")] if was.get("milestone") else []
    with whole(store):
        graph._edit(store, nid, lambda n: (n.clear(), n.update(new)))
        graph.append_edges(store, [{"from": nid, "to": t, "type": k} for t, k in wanted],
                           note=f"{date.today().isoformat()}: {nid} (brain idea promote --back)")
    return new


@dataclass
class Moved:
    """What a promotion or a merge wrote: the target, the edges re-pointed, the commands left for other stores."""
    idea: str
    target: str
    edges: list[str] = field(default_factory=list)
    left: list[str] = field(default_factory=list)
    made: dict | None = None


def _foreign_node(root, store: Path, nid: str) -> tuple[dict | None, str]:
    for label, other in crossstore._others(root, store):
        if nid in crossstore._ids(other):
            return _nodes(other).get(nid), label
    return None, ""


def _move_edges(root, store: Path, out: Moved, kind: str, dependents: str, nodes: dict, foreign: dict) -> None:
    """Re-point the incoming edges of the idea to what it became. What waits on it is pointed at an item, or at the
    idea it was folded into: a spec is active while the work goes on, so it would let the item start at once."""
    held = kind in ("WorkItem", TYPE)
    if dependents and (nodes.get(dependents) or {}).get("type") != "WorkItem":
        raise IdeaError(f"--dependents {dependents}: no work item of this store")
    edges = _edges(store)
    taken = {(e.src, e.dst) for e in edges if not e.generated and e.type not in graph.PREMISE_EDGES}
    for e in [e for e in edges if e.dst == out.idea and e.type in MOVED and not e.generated]:
        dst = out.target if held or e.type not in WAITS else dependents
        if not dst:
            raise IdeaError(f"{e.src} waits on {out.idea}, and {out.target} is a {kind}: name the item it now waits "
                            "on with --dependents ID")
        graph.unlink(store, e.src, e.dst, e.type)
        if e.src == dst or (e.src, dst) in taken:   # linked already: one edge per pair
            out.edges.append(f"{e.src} -{e.type}-> {out.idea} removed (it is linked to {dst} already)")
            continue
        taken.add((e.src, dst))
        new = {"from": e.src, "to": dst, "type": e.type, **({"props": e.props} if e.props else {})}
        graph.append_edges(store, [new], e.file, types={k: v["type"] for k, v in foreign.items() if v.get("type")})
        out.edges.append(f"{e.src} -{e.type}-> {dst}")
    for label, _, e in _elsewhere(root, store, out.idea):
        name = label.split(":", 1)[0]
        dst = out.target if held or e.type not in WAITS else dependents
        out.left.append(f"brain --project {name} item unlink {e.src} {out.idea} && brain --project {name} item link "
                        f"{e.src} {e.type} {dst or 'ID'}")


def _became(store: Path, out: Moved, foreign: dict, via: str) -> None:
    """The idea's ``promoted_to``; a curated edge the pair holds already is refused by the writer, and said."""
    for e in _edges(store):
        if (e.src, e.dst) == (out.idea, out.target) and e.type in WAITS and not e.generated:
            graph.unlink(store, e.src, e.dst, e.type)   # it waited on what it became
    graph.link(store, out.idea, BECAME, out.target, via=via, foreign=frozenset(foreign))


def _target(root, store: Path, ref: str, nodes: dict, idea: str) -> tuple[str, dict, dict]:
    """(its id, its node, {id: node} when another store of the registry holds it)."""
    nid = ref if ref in nodes else graph.canonical(store, ref)
    if nid == idea:
        raise IdeaError(f"{nid}: an idea does not become itself")
    if nid in nodes:
        return nid, nodes[nid], {}
    node, _ = _foreign_node(root, store, nid)
    if node is None:
        raise IdeaError(f"{ref}: unknown node, here and in the registry's other stores")
    return nid, node, {nid: node}


def promote(root, store: Path, nid: str, *, new: str = "", to: str = "", title: str = "", dependents: str = "",
            today: str = "") -> Moved:
    """The idea became ``to``, or ``new``, a work item made here with its words."""
    ready(store, became=True)
    nodes = _nodes(store)
    node = _idea(store, nid, nodes, "promote")
    nid, props = str(node["id"]), _props(node)
    with whole(store):
        made, foreign = None, {}
        if new:
            if not new.startswith("wi-"):
                raise IdeaError(f"--new {new}: it makes a work item (wi-...); a spec or an experiment is written "
                                "first, then named with --to")
            keep = {k: props[k] for k in (*LINKS, "repo", "repos", "idea") if props.get(k)}
            made = graph.add_item(store, new, title or str(node.get("title") or ""),
                                  props={**keep, "created": today or date.today().isoformat()}, today=today or None)
            target, kind = new, "WorkItem"
            nodes = {**nodes, new: made}
        else:
            target, tnode, foreign = _target(root, store, to, nodes, nid)
            kind = str(tnode.get("type"))
            if kind == TYPE:
                raise IdeaError(f"{target}: an idea: brain idea merge {nid} --into {target}")
        out = Moved(nid, target, made=made)
        graph.check_edges(store, [{"from": nid, "to": target, "type": BECAME}], {target: kind})
        _move_edges(root, store, out, kind, dependents, nodes, foreign)
        _became(store, out, foreign, "brain idea promote")
        graph._edit(store, nid, lambda n: n.update(status="promoted"))
    return out


def merge(root, store: Path, nid: str, into: str, *, dependents: str = "", today: str = "") -> Moved:
    """The idea folded into another node of this store, its words added there as ``extended_<date>``."""
    ready(store, became=True)
    nodes = _nodes(store)
    node = _idea(store, nid, nodes, "merge")
    nid, props, today = str(node["id"]), _props(node), today or date.today().isoformat()
    target, tnode, foreign = _target(root, store, into, nodes, nid)
    if foreign:
        raise IdeaError(f"{target}: in another store, where its words cannot be added from here: brain idea promote "
                        f"{nid} --to {target}")
    kind = str(tnode.get("type"))
    if kind == TYPE and tnode.get("status") not in LIVE:
        raise IdeaError(f"{target}: an idea already {tnode.get('status')}: name what it became")
    key = "extended_" + today.replace("-", "_")
    said = f"{props.get('by') or '?'}: {props.get('idea') or node.get('title')} ({nid})"

    def extend(n: dict) -> None:
        p = n.setdefault("props", {})
        p[key] = f"{p[key]}; {said}" if p.get(key) else said
    out = Moved(nid, target)
    with whole(store):
        _move_edges(root, store, out, kind, dependents, nodes, {})
        _became(store, out, {}, "brain idea merge")
        graph._edit(store, target, extend)
        graph._edit(store, nid, lambda n: n.update(status="superseded"))
    return out


def _unheld(root, store: Path, nid: str, nodes: dict, doing: str) -> None:
    held = waiting(root, store, nid, nodes)
    if held:
        raise IdeaError(f"{nid}: {', '.join(w.line() for w in held)} would wait for ever: unlink or re-point it, then "
                        f"{doing} the idea")


def defer(root, store: Path, nid: str, *, why: str, by: str = "", since: str = "", thaw_when: str = "",
          until: str = "", today: str = "") -> dict:
    """The idea put away with its reason; ``thaw_when``: the node or the day that brings it back, ``until``: the day
    to look at it again."""
    ready(store)
    nodes = _nodes(store)
    nid = str(_idea(store, nid, nodes, "defer")["id"])
    if not why.strip():
        raise IdeaError(f"{nid}: --why, the reason it waits")
    _unheld(root, store, nid, nodes, "defer")
    if thaw_when and re.match(r"\d{4}-", thaw_when):
        _day(thaw_when, "--thaw-when")
    elif thaw_when and thaw_when not in nodes and _foreign_node(root, store, thaw_when)[0] is None:
        raise IdeaError(f"--thaw-when {thaw_when}: neither a day (YYYY-MM-DD) nor a node of the registry's stores")
    row = {"since": _day(since, "--since") if since else today or date.today().isoformat(), "by": by.strip(),
           "why": why.strip(), "thaw_when": thaw_when, "review_by": _day(until, "--until") if until else ""}
    return _put(store, nid, "deferred", {k: v for k, v in row.items() if v})


def drop(root, store: Path, nid: str, *, why: str, by: str = "", today: str = "") -> dict:
    """The idea given up, with its reason."""
    ready(store)
    nodes = _nodes(store)
    nid = str(_idea(store, nid, nodes, "drop")["id"])
    if not why.strip():
        raise IdeaError(f"{nid}: --why, the reason it is given up")
    _unheld(root, store, nid, nodes, "drop")
    row = {"at": today or date.today().isoformat(), "by": by.strip(), "why": why.strip()}
    return _put(store, nid, "dropped", {k: v for k, v in row.items() if v})


def _put(store: Path, nid: str, status: str, row: dict) -> dict:
    def change(n: dict) -> None:
        n["status"] = status
        n.setdefault("props", {})[status] = row
    return graph._edit(store, nid, change)


# --- reading -------------------------------------------------------------------------------------------------------

def rows(store: Path, project: str = "", keep=None) -> list[dict]:
    """The ideas of ``store``, by status then id. ``keep``: a hosted project's filter (brain.hosted.Scope.keep)."""
    if not supported(store):
        return []
    return rows_of(_nodes(store), ((e.src, e.type, e.dst) for e in _edges(store)), project, keep)


def rows_of(nodes: dict[str, dict], edges: Iterable[tuple], project: str = "", keep=None) -> list[dict]:
    """The ideas of a graph already read: its nodes by id, its edges as (from, type, to)."""
    became: dict[str, list[str]] = {}
    for src, etype, dst in edges:
        if etype == BECAME:
            became.setdefault(str(src), []).append(str(dst))
    out = [_row(n, project, became.get(nid, []), nodes) for nid, n in nodes.items()
           if n.get("type") == TYPE and (keep is None or keep(n))]
    return sorted(out, key=lambda r: (_rank(r["status"]), r["id"]))


def _rank(status: str) -> int:
    return STATUSES.index(status) if status in STATUSES else len(STATUSES)


def _map(props: dict, key: str) -> dict:
    value = props.get(key)
    return value if isinstance(value, dict) else {"why": str(value)} if value else {}


def _row(n: dict, project: str, became: list[str], nodes: dict) -> dict:
    p = _props(n)
    thaw = str(_map(p, "deferred").get("thaw_when") or "")
    return {"id": str(n["id"]), "title": str(n.get("title") or ""), "status": str(n.get("status") or ""),
            "project": str(p.get("scope") or project), "idea": str(p.get("idea") or ""), "by": str(p.get("by") or ""),
            "source": str(p.get("source") or ""), "created": str(p.get("created") or ""),
            **{k: str(p.get(k) or "") for k in LINKS}, "open": str(p.get("open") or ""), "became": sorted(became),
            "deferred": {k: str(v) for k, v in _map(p, "deferred").items()},
            "dropped": {k: str(v) for k, v in _map(p, "dropped").items()},
            "thawed": bool(thaw and str((nodes.get(thaw) or {}).get("status") or "") in ("done", "reached")),
            "props": p}


def due(row: dict, today: str) -> bool:
    """A put-away idea to look at again: its day came, or the node it waited for is done."""
    if row["status"] not in AWAY:
        return False
    days = [str(row["deferred"].get(k) or "") for k in ("review_by", "thaw_when")]
    return row["thawed"] or any(re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) and d <= today for d in days)


def select(found: list[dict], statuses: list[str] | None = None, props: dict | None = None) -> list[dict]:
    """``found`` filtered: the live ones without ``statuses`` (``all``: every one), those that hold each of ``props``
    (a value: contained in it, without case)."""
    wanted = set(statuses or LIVE)

    def holds(r: dict) -> bool:
        return all(k in r["props"] and (v is None or v.casefold() in str(r["props"][k]).casefold())
                   for k, v in (props or {}).items())
    known = set(STATUSES)
    return [r for r in found if ("all" in wanted or r["status"] in wanted or not statuses and r["status"] not in known)
            and holds(r)]


def as_json(project: str, found: list[dict], counts: dict[str, int], today: str) -> dict:
    return {"v": V, "project": project, "today": today, "counts": counts,
            "ideas": [{**{k: v for k, v in r.items() if k != "thawed"}, "due": due(r, today)} for r in found]}


def count(found: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in found:
        out[r["status"]] = out.get(r["status"], 0) + 1
    return dict(sorted(out.items(), key=lambda kv: (_rank(kv[0]), kv[0])))


def _one(text: str, width: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= width else text[:width - 3].rstrip() + "..."


def outcome(r: dict) -> str:
    """What was decided of an idea, in a line: what it became, or why it waits or was given up."""
    if r["became"]:
        return ("into " if r["status"] == "superseded" else "became ") + ", ".join(r["became"])
    row = r["deferred"] if r["status"] == "deferred" else r["dropped"] if r["status"] == "dropped" else {}
    until = [f"{w} {row[k]}" for k, w in (("thaw_when", "until"), ("review_by", "look again on")) if row.get(k)]
    return "; ".join(x for x in (row.get("why", ""), *until) if x)


def render(found: list[dict], counts: dict[str, int], today: str, width: int = 118) -> list[str]:
    """``brain ideas``'s text: a block per status, each idea with who said it, its words and its question."""
    out, status = [], None
    for r in found:
        if r["status"] != status:
            status = r["status"]
            out += ([""] if out else []) + [f"{status} ({sum(1 for x in found if x['status'] == status)})"]
        mark = "  (to look at again)" if r.get("due") or "thawed" in r and due(r, today) else ""
        known = r["by"] and r["idea"].startswith(r["by"] + ",")   # an item's words open on who said them, and when
        who = ", ".join(x for x in ((r["project"],) if known else (r["by"], r["created"], r["project"])) if x)
        out.append(f"  {r['id']}  {_one(r['title'], width - 6 - len(r['id']))}{mark}")
        out.append(f"      {_one(who + ': ' + r['idea'] if r['idea'] else who, width - 6)}".rstrip())
        out += [f"      {_one(text, width - 6)}" for text in
                (f"question: {r['open']}" if r["open"] else "", outcome(r)) if text]
    told = ", ".join(f"{n} {s}" for s, n in counts.items()) or "none yet: brain idea add \"TITLE\" --words W --by B"
    return [*out, *([""] if out else []), f"ideas: {told}"]


# --- several projects ---------------------------------------------------------------------------------------------

NO_LAYER = "no ideas layer"


def collect(projs: Iterable[projects.Project], root: Path | None = None, stores: dict | None = None,
            today: str = "") -> dict:
    """The ideas of ``projs``, read only: ``{today, left_out, projects}``, each project with its ``rows`` (``due`` on
    each), why it is not read (``error``), its stores that hold no graph here (``missing``) and what the caller does
    not see: its stores (``left_out``), its ideas (``ideas_left_out``). An agent's session is not shown the personal
    sphere, by brain.agenda's rules: a project of it, its stores and its slice of another store; nor an idea filed for
    one of its projects. An idea is listed once: a hosted project's under its name, one of a store that several
    projects list under the first. ``stores``: the projects' graphs when already read (the cockpit's)."""
    from . import agenda
    projs, today = list(projs), today or date.today().isoformat()
    without = agenda.unseen(root)
    held = agenda._unseen_items(without, root)
    among = projects.roots(root, without.names, without.here) if without.names else []
    seen = [p for p in projs if not (without.names and projects.holder(p, among, without.names) in without.names)]
    taken: dict[str, set[str]] = {}   # a store's place -> the ids a project listed from it
    done = {p.name: _project_ideas(p, (stores or {}).get(p.name), root, without, held, taken, today)
            for p in sorted(seen, key=lambda p: hosted.declared(p) is None)}   # the hosted ones first
    return {"today": today, "left_out": len(projs) - len(seen), "projects": [done[p.name] for p in seen]}


def _project_ideas(p: projects.Project, st, root, without, held, taken: dict[str, set[str]], today: str) -> dict:
    """One project's part of :func:`collect`; a store that cannot be read is its error, never the others'."""
    from . import agenda, scopes, status
    out = {"project": p.name, "rows": [], "error": "", "missing": [], "left_out": 0, "ideas_left_out": 0}
    session = without is not scopes.NO_SPHERE
    if held is None:   # whose items a store holds cannot be told: nothing is read
        return {**out, "error": agenda.UNRESOLVED}
    if not p.root.is_dir() and hosted.declared(p) is None:
        return {**out, "error": agenda.NOT_HERE}
    try:
        at, keep = p, None
        if hosted.declared(p) is not None:
            sc = hosted.scope_of(p, root)
            at, keep = replace(projects.load(root)[sc.owner], stores=[sc.store]), sc.keep
        mine = agenda.seen(at, without)
        out["left_out"] = len(projects.stores_of(at)) - len(mine.stores)
        if out["left_out"] and not mine.stores:
            return out
        mine = replace(mine, stores=projects.stores_of(mine))
        out["missing"] = agenda.missing(mine, session)
        if len(out["missing"]) == len(mine.stores):
            return {**out, "missing": [], "error": agenda.NO_GRAPH}
        agenda.listed(mine.stores)
        if not any(supported(s) for s in mine.stores):
            return {**out, "error": NO_LAYER}
        known = st if st is not None and mine.stores == p.stores else status._store(mine)
        _, hidden = agenda.split(mine, known, held)
        found = rows_of(known.nodes, ((e["from"], e.get("type"), e.get("to")) for e in known.edges), p.name, keep)
        shown = [r for r in found if r["id"] not in hidden and not _for_one_of(r, without.names, root)]
    except hosted.HostedError as exc:   # it names the host, which may be one the caller does not see
        return {**out, "error": "its host's store cannot be read" if session else _one(str(exc), 200)}
    except Exception as exc:  # noqa: BLE001 - one broken store never hides the others
        return {**out, "error": f"{type(exc).__name__}: {_one(str(exc), 200)}"}
    places = agenda._places(mine)
    had = set().union(*(taken.get(x, ()) for x in places))
    for x in places:
        taken.setdefault(x, set()).update(r["id"] for r in found)
    out["rows"] = [{**{k: v for k, v in r.items() if k != "thawed"}, "due": due(r, today)}
                   for r in shown if r["id"] not in had]
    return {**out, "ideas_left_out": sum(r["id"] not in had for r in found) - len(out["rows"])}


def _for_one_of(r: dict, names: frozenset[str], root: Path | None) -> bool:
    """Whether an idea was filed for one of the projects ``names`` (``--scope``), by its name or an alias."""
    from . import projectids
    said = str(r["props"].get("scope") or "")
    return bool(names and said) and (said in names or projectids.canonical(said, root, quiet=True) in names)


def listed(doc: dict) -> list[dict]:
    """Every idea of :func:`collect`'s document, by status, then project, then id."""
    return sorted((r for p in doc["projects"] for r in p["rows"]),
                  key=lambda r: (_rank(r["status"]), r["status"], r["project"], r["id"]))


def gaps(doc: dict, most: int = 8) -> list[str]:
    """What the listing of several projects does not hold, in a line each: the projects not read and why, then how much
    of the personal sphere an agent's session is not shown, never which. ``most``: the names a line holds, the rest
    counted (the JSON names them all)."""
    from . import agenda

    def some(names: list[str]) -> str:
        return ", ".join(names[:most]) + (f" and {len(names) - most} more" if len(names) > most else "")
    ps = doc["projects"]
    why = {agenda.NOT_HERE: [], "no graph here": [], NO_LAYER: [], "not read": []}
    for p in ps:
        if p["error"] in (agenda.NOT_HERE, NO_LAYER):
            why[p["error"]].append(p["project"])
        elif p["error"] == agenda.NO_GRAPH:
            why["no graph here"].append(p["project"])
        elif p["error"]:
            why["not read"].append(f"{p['project']} ({p['error']})")
        elif p["missing"]:
            why["no graph here"].append(f"{p['project']} ({', '.join(p['missing'])})")
    hidden = {"project(s)": doc["left_out"], "store(s)": sum(p["left_out"] for p in ps),
              "idea(s)": sum(p["ideas_left_out"] for p in ps)}
    return [f"{k}: {some(names)}" for k, names in why.items() if names] + [
        agenda.left_out(n, what) for what, n in hidden.items() if n]


def scope_json(doc: dict, scope: str, shown: list[dict]) -> dict:
    """The document of several projects: ``ideas --json``'s, with what each project gave and what was not read."""
    found = listed(doc)
    return {"v": V, "project": scope, "today": doc["today"], "counts": count(found), "ideas": shown,
            "left_out": doc["left_out"],
            "projects": [{**{k: v for k, v in p.items() if k != "rows"}, "counts": count(p["rows"])}
                         for p in doc["projects"]]}


# --- the page ------------------------------------------------------------------------------------------------------

HEAD = ("# Ideas\n\nGENERATED by `brain sync` (brain.ideas) from the Idea nodes of {stores}. Do not edit: `brain idea "
        "add|promote|merge|defer|drop`.\n")


def _cell(text: str, width: int = 240) -> str:
    return html.escape(_one(text, width), quote=False).replace("|", "\\|") or "-"


def _here(root: Path) -> list[projects.Project]:
    """The projects at ``root``, its owner first; an unregistered root is its own."""
    return projects.at_root(root) or [projects.for_root(root)]


def stores_at(root: Path) -> list[tuple[str, Path]]:
    """(project, store) of every store with the layer whose project is registered at ``root``."""
    out, seen = [], set()
    for p in _here(root):
        if hosted.declared(p) is not None:
            continue
        for s in projects.stores_of(p):
            if s.resolve() not in seen and supported(s):
                seen.add(s.resolve())
                out.append((p.name, s))
    return out


def page(root: Path, stores: list[tuple[str, Path]]) -> str:
    """The page of one root, over all its stores; the same whichever project's sync writes it, and whatever the day."""
    names = ", ".join(f"`{_label(root, s)}`" for _, s in stores)
    found = [r for name, s in stores for r in rows(s, name)]
    found.sort(key=lambda r: (_rank(r["status"]), r["status"], r["project"], r["id"]))
    out = [HEAD.format(stores=names)]
    if not found:
        out.append("No idea yet: `brain idea add \"TITLE\" --words W --by B`.\n")
    for status, n in count(found).items():
        said = status in OPEN
        out += [f"## {status.capitalize()} ({n})\n", "| Idea | Project | Said by | "
                + ("In their words | Question |" if said else "Outcome |"), "|---" * (5 if said else 4) + "|"]
        for r in (r for r in found if r["status"] == status):
            who = ", ".join(x for x in (r["by"], r["created"]) if x)
            last = f"{_cell(r['idea'])} | {_cell(r['open'])}" if said else _cell(outcome(r))
            out.append(f"| `{r['id']}` {_cell(r['title'])} | {_cell(r['project'])} | {_cell(who)} | {last} |")
        out.append("")
    return "\n".join(out)


def _label(root: Path, store: Path) -> str:
    try:
        return store.resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return store.name


def view(root: Path, stores: list[tuple[str, Path]]) -> Path:
    """Where the page of ``root`` is: beside the board of the first project there, whichever store has ideas."""
    first = _here(root)[0]
    return projects.views_dir(first, projects.stores_of(first)[0]) / FILE


def _current(f: Path, text: str) -> bool:
    return f.is_file() and f.read_text(encoding="utf-8").replace("\r\n", "\n") == text


def write(root: Path) -> Path | None:
    """The page written when a store of ``root`` has the layer; its path when it changed."""
    stores = stores_at(root)
    if not stores:
        return None
    f, text = view(root, stores), page(root, stores)
    if _current(f, text):
        return None
    stateio.write_atomic(f, text)
    return f


def stale(root: Path) -> Path | None:
    """The page of ``root`` when it is missing or no longer says what the stores hold."""
    stores = stores_at(root)
    if not stores:
        return None
    f = view(root, stores)
    return None if _current(f, page(root, stores)) else f


# --- the check -----------------------------------------------------------------------------------------------------

def problems(store: Path) -> tuple[list[str], list[str]]:
    """(errors, warnings) of the store's ideas: one put away or given up with no reason, one promoted or folded that
    does not say into what: an error, a warning for an idea born before the layer's version 2 (neither ``created`` nor
    ``by``); the ideas that do not hold their words or who said them: one warning, counted."""
    errors, warnings, mute = [], [], []
    for r in rows(store):
        p, said, verb = r["props"], "", "drop" if r["status"] == "dropped" else "defer"
        if r["status"] in ("deferred", "dropped"):
            row = p.get(r["status"])
            if not isinstance(row, dict) or not str(row.get("why") or "").strip():
                said = f"{r['status']} with no reason: brain item set {r['id']} status=open, then brain idea {verb}"
        elif r["status"] in ("promoted", "superseded") and not r["became"]:
            said = f"{r['status']} with no {BECAME}: brain item link {r['id']} {BECAME} ID"
        if said:
            (errors if p.get("created") or p.get("by") else warnings).append(f"{r['id']}: {said}")
        if not r["idea"] or not r["by"]:
            mute.append(r["id"])
    if mute:
        more = f" and {len(mute) - 5} more" if len(mute) > 5 else ""
        warnings.append(f"{len(mute)} idea(s) without their words or who said them (props.idea, props.by): "
                        + ", ".join(mute[:5]) + more)
    return errors, warnings
