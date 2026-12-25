"""The graph atlas: ``brain graphs --atlas [--project P | --all] [--json]`` (wi-brain-graph-atlas-registry;
spec-brain-graph-atlas, the federation of GA-1; docs/graphs.md, « The atlas »).

``brain graphs`` lists each project's stores, layers, code indexes and documentation graphs with their counts
(brain.graphs). The atlas says, on top of that list and at zero token, what each of those graphs **is**: one entry per
graph with its id in the hub's grammar (``graph:<project>/<local>``), its typology, role, specialities, backend,
freshness with its reason, writer and readers; for a store, its layers (each with what its layer file says of itself:
``typology``, ``role``, ``speciality``) and the shape of each of its edge types, measured (chain, forest, DAG or
general; bipartite or not; its depth); then the relations between graphs that the data shows (``derives``,
``joins``). It reads what brain.graphs reads, plus each store's edges once, and writes nothing: no store, no record,
no cache. Every graph stays in its store with its writer (GA-1: a federation, not a merged database).

The JSON is the ``brain graphs --json`` document (``v`` 1) unchanged, plus additive keys: ``atlas`` (this module's
version, :data:`ATLAS`), ``relations``, and each project's ``graphs``. They are a public contract (keys only added; a
change of a key's meaning is ``atlas`` 2). A reader shows a typology, role, speciality, backend, shape, state or
relation it does not know as it is, never refuses it; each vocabulary is closed with ``other``.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict, deque
from pathlib import Path, PurePosixPath, PureWindowsPath

from research_graph import layers as rg_layers

from . import graphs, projects, scopes

ATLAS = 1
PREFIX = "graph:"   # the hub's id grammar, <kind>:<namespace>/<local> (atlas_version 1): kind graph, namespace project
NO_LAYER = "(no-layer)"   # a store's nodes no layer holds: their layer's local after '#'
TYPOLOGIES = rg_layers.TYPOLOGIES
ROLES = rg_layers.ROLES
SPECIALITIES = rg_layers.SPECIALITIES
# An edge type's shape, from the most to the least specific; ``lattice`` is reserved for a checked order
# (wi-brain-fca-lattice), never measured here.
SHAPES = ("chain", "forest", "dag", "general", "lattice")
STATES = ("current", "stale", "missing", "unreadable", "unknown")
RELATIONS = ("derives", "imports", "exports", "projects", "joins", "realises")
CODE_STATE = {"OK": "current", "STALE": "stale", "NOT INDEXED": "missing", "ERROR": "unknown"}
CODE_STORAGE = {"gitnexus": "kuzu", "cbm": "sqlite"}   # what each code index backend keeps its graph in; else its name
SHA = re.compile(r"[0-9a-f]{7,40}")
STORE_READERS = ("brain graphs",)
STORE_WRITER = "brain and research_graph commands"   # a written layer's writer: its own commands (its layer's query)
# The keys of version 1, beside brain graphs --json v 1's (the contract graphs-atlas, contracts.lock.json): a key is
# only added here; a change of a key's meaning, or of a vocabulary's word, is ATLAS 2.
KEYS = {
    "document": ("atlas", "relations"),
    "project": ("graphs",),
    "entry": ("id", "project", "name", "kind", "typology", "role", "speciality", "family", "criticality", "backend",
              "tool", "browsable", "viewer_url", "source", "freshness", "writer", "readers", "regenerate", "nodes",
              "edges", "layers", "topology", "lens"),
    "layer": ("id", "name", "catalogue", "typology", "role", "speciality", "mode", "nodes", "edges", "freshness"),
    "freshness": ("state", "reason", "commit", "day"),
    "topology": ("edge_types", "components", "largest_component", "isolated", "dangling"),
    "edge_type": ("count", "shape", "bipartite", "acyclic", "depth", "from", "to"),
    "relation": ("type", "from", "to", "via", "count"),
    "lens": ("meaning", "colour_by", "scale"),
    "kinds": ("store", "overlay", "code-index", "docgraph", "registry", "lens"),
    "shapes": SHAPES, "states": STATES, "relations": RELATIONS,
}


# --- ids -----------------------------------------------------------------------------------------------------------

def graph_id(project: str, local: str) -> str:
    return f"{PREFIX}{project}/{local}"


def _outside(path: str) -> bool:
    return PurePosixPath(path).is_absolute() or PureWindowsPath(path).is_absolute()


def store_locals(stores: list[dict]) -> list[str]:
    """Each store row's local, in the registry's order: a store inside its project's root, its path relative to that
    root; a store outside it (an overlay, a store declared by a full path), ``overlay/<n>`` or ``outside/<n>``, its
    rank among the project's stores of that kind as declared (1 the first). It is built from no part of the path, so
    that an id never holds a machine's folder (a home folder, an account's name) and two stores outside the root
    (two overlays at the usual ``notes/graph`` of two repos) never share an id; the entry's ``source`` says where it
    is."""
    rank: Counter = Counter()
    out = []
    for s in stores:
        if not _outside(s["path"]):
            out.append(s["path"])
            continue
        kind = "overlay" if s["read_only"] else "outside"
        rank[kind] += 1
        out.append(f"{kind}/{rank[kind]}")
    return out


# --- the shape of an edge type ----------------------------------------------------------------------------------------

def shape(pairs: list[tuple[str, str]], type_of: dict[str, str]) -> dict:
    """An edge type's measured shape over its ``(from, to)`` pairs: ``chain`` (each node one edge in and one out at
    most, no cycle), ``forest`` (one edge out at most: one parent, no cycle), ``dag`` (no cycle), else ``general``;
    ``bipartite`` when no node type is both a source and a target; ``depth`` the longest path in edges (``None`` with
    a cycle). A pair given twice counts once in the degrees; ``type_of`` names each node's type (``?`` unknown)."""
    succ: dict[str, set[str]] = defaultdict(set)
    indeg: Counter = Counter()
    nodes: set[str] = set()
    for a, b in set(pairs):   # each distinct pair once: a set, so each (a, b) adds one degree
        nodes.update((a, b))
        succ[a].add(b)
        indeg[b] += 1
    depth = _depth(nodes, succ, indeg)
    acyclic = depth is not None
    max_out = max((len(v) for v in succ.values()), default=0)
    max_in = max(indeg.values(), default=0)
    kind = ("general" if not acyclic else "chain" if max_out <= 1 and max_in <= 1 else
            "forest" if max_out <= 1 else "dag")
    sources = Counter(type_of.get(a, "?") for a, _ in pairs)
    targets = Counter(type_of.get(b, "?") for _, b in pairs)
    return {"count": len(pairs), "shape": kind, "bipartite": not (set(sources) & set(targets)), "acyclic": acyclic,
            "depth": depth, "from": dict(sorted(sources.items())), "to": dict(sorted(targets.items()))}


def _depth(nodes: set[str], succ: dict[str, set[str]], indeg: Counter) -> int | None:
    """The longest path in edges over a topological order (Kahn's), ``None`` when a cycle leaves nodes unordered."""
    order, ready = [], deque(n for n in nodes if indeg[n] == 0)
    left = dict(indeg)
    while ready:
        n = ready.popleft()
        order.append(n)
        for m in succ.get(n, ()):
            left[m] -= 1
            if left[m] == 0:
                ready.append(m)
    if len(order) != len(nodes):
        return None
    longest = dict.fromkeys(nodes, 0)
    for n in order:
        for m in succ.get(n, ()):
            longest[m] = max(longest[m], longest[n] + 1)
    return max(longest.values(), default=0)


def _components(types: dict[str, str], edges: list[tuple[str, str, str]]) -> tuple[Counter, set[str]]:
    """The weak components over the store's own nodes (each root's size) and the own nodes an edge touches."""
    parent = {n: n for n in types}

    def find(n: str) -> str:
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n
    linked = {end for _, a, b in edges for end in (a, b) if end in parent}
    for _, a, b in edges:
        if a in parent and b in parent:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb
    return Counter(find(n) for n in types), linked


def topology(types: dict[str, str], edges: list[tuple[str, str, str]], known: dict[str, str] | None = None) -> dict:
    """A store's topology: each edge type's shape (:func:`shape`), its weak components and isolated nodes over its
    own nodes, and its edges whose end no store of the atlas holds (``dangling``). ``known``: every node the atlas
    read with its type, the store's own included, so that an end another store of the atlas holds has its type in
    ``from``/``to`` (``?`` only for an end no store of the atlas holds); the store's own nodes when not given."""
    by_type: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for et, a, b in edges:
        by_type[et].append((a, b))
    sizes, linked = _components(types, edges)
    known = known if known is not None else types
    dangling = sum(1 for _, a, b in edges if a not in known or b not in known)
    return {"edge_types": {et: shape(pairs, known) for et, pairs in
                           sorted(by_type.items(), key=lambda kv: (-len(kv[1]), kv[0]))},
            "components": len(sizes), "largest_component": max(sizes.values(), default=0),
            "isolated": sum(1 for n in types if n not in linked), "dangling": dangling}


# --- freshness -------------------------------------------------------------------------------------------------------

def _fresh(state: str, reason: str, commit=None, day=None) -> dict:
    return {"state": state, "reason": reason, "commit": commit, "day": day}


def _git_fresh(f: dict | None, role: str) -> dict:
    """A layer's or a store's freshness from git (brain.graphs.freshness): a source of truth is current as committed;
    a generated layer as last regenerated (its sources are not compared: a source changed in a way that changes none
    of its nodes leaves it as it is)."""
    if not f:
        return _fresh("unknown", "not in a git checkout")
    if not f.get("commit"):
        return _fresh("unknown", "never committed" + ("; uncommitted changes" if f.get("uncommitted") else ""))
    said = {"source": "source of truth, last written", "generated": "generated, last regenerated",
            "import": "read from another repo, last changed there"}.get(role, "last changed")
    reason = f"{said} {f['day']} ({f['commit']})" + ("; uncommitted changes" if f.get("uncommitted") else "")
    return _fresh("current", reason, f["commit"], f["day"])


def _docgraph_fresh(d: dict, generated: dict, folder: Path | None) -> dict:
    """A documentation graph's freshness: a pinned copy as pinned (the read project's head is not read here); a
    document that names the commit it describes, against that checkout's head; else unknown, with why."""
    at = str(generated.get("at") or "")
    day = at[:10] or None
    ref = d.get("ref") or ""
    if not d.get("ok"):
        return _fresh("unknown", f"not read: {graphs._one(d.get('error') or 'invalid')}", None, day)
    if d.get("read_only"):
        return _fresh("unknown", f"pinned at {ref[:12]} (brain docgraph pin); the read project's head is not read "
                                 "here", ref or None, day)
    if not ref:
        return _fresh("unknown", "names no commit it describes (generated.ref)" + (f"; generated {at}" if at else ""),
                      None, day)
    state, reason = _against_head(folder, ref)
    return _fresh(state, reason, ref, day)


def _against_head(folder: Path | None, ref: str) -> tuple[str, str]:
    """The commit a document describes against its checkout's head: ``current`` only when it is the head itself;
    ``stale`` when it is an ancestor of the head (with the number of commits behind); ``unknown`` with why when the
    checkout lacks it, or when it is ahead of the head or on another line of history (the head does not hold what it
    describes, and no count of commits behind says how far)."""
    at = ref[:12]
    commit = _git_line(folder, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}") if SHA.fullmatch(ref) else None
    head = _git_line(folder, "rev-parse", "--verify", "--quiet", "HEAD")
    if not commit or not head:
        return "unknown", f"describes {at}, a commit this checkout does not hold"
    if commit == head:
        return "current", f"describes the head ({at})"
    if graphs._git(folder, "merge-base", "--is-ancestor", commit, head) is None:
        return "unknown", f"describes {at}, a commit not in the head's history (ahead of the head or on another branch)"
    behind = (_git_line(folder, "rev-list", "--count", f"{commit}..{head}") or "?")
    return "stale", f"describes {at}, {behind} commit(s) behind the head"


def _git_line(folder: Path | None, *args: str) -> str:
    """git's output in ``folder`` on one line, ``""`` when git fails or there is no folder."""
    return (graphs._git(folder, *args) or "").strip() if folder else ""


# --- entries -------------------------------------------------------------------------------------------------------

def _entry(project: str, local: str, kind: str, **fields) -> dict:
    """An atlas entry: a peer graph atlas's entry fields (id, name, family, backend, browsable, viewer_url, freshness
    with its reason, criticality, role, source), so that two atlases meet entry by entry, and the atlas's own.
    ``family`` and ``criticality`` stay ``None`` until their vocabularies are mapped (a peer's entries carry theirs:
    brain.atlaspin); ``lens`` is a lens's meaning and colour dimension, ``None`` for a graph."""
    out = {"id": graph_id(project, local), "project": project, "name": local, "kind": kind,
           "typology": "other", "role": "other", "speciality": [], "family": None, "criticality": None,
           "backend": "", "tool": "", "browsable": False, "viewer_url": None, "source": "",
           "freshness": _fresh("unknown", ""), "writer": [], "readers": [], "regenerate": None,
           "nodes": None, "edges": None, "layers": [], "topology": None, "lens": None}
    out.update(fields)
    return out


def _ordered(values, vocabulary) -> list[str]:
    """The distinct values, those of ``vocabulary`` in its order first, then any other as written."""
    seen = {v for v in values if v}
    return [v for v in vocabulary if v in seen] + sorted(seen - set(vocabulary))


def _layer(la: dict, store_id: str, cat: dict, read_only: bool) -> dict:
    said = cat[la["name"]].atlas() if la["name"] in cat else {}
    role = said.get("role") or ("generated" if la["mode"] == "generated" else "source")
    if read_only:
        role = "import"
    return {"id": f"{store_id}#{la['name'] or NO_LAYER}", "name": la["name"], "catalogue": la["catalogue"],
            "typology": said.get("typology") or "property-multigraph", "role": role,
            "speciality": said.get("speciality"), "mode": la["mode"], "nodes": la["nodes"],
            "edges": la["edge_count"], "freshness": _git_fresh(la["freshness"], role)}


def _store_fresh(s: dict, base: Path | None, found: bool) -> dict:
    """A store's freshness: missing when its project's root or the store is not there; unreadable when its schema or
    one of its node or edge files does not parse (the file and the error its reason: what was counted is not the
    store); else its files' last commit."""
    if not found:
        return _fresh("missing", "the project's root is not on this machine")
    if s["error"] == graphs.NOT_A_STORE:
        return _fresh("missing", s["error"])
    if s["error"]:
        return _fresh("unreadable", graphs._one(s["error"]))
    files = sorted({f for la in s["layers"] for f in la["files"]})
    if not files:
        return _fresh("unknown", "holds no node or edge file")
    folder = Path(s["path"]) if Path(s["path"]).is_absolute() or base is None else base / s["path"]
    return _git_fresh(graphs.freshness(folder, files), "import" if s["read_only"] else "source")


def _store_people(s: dict) -> dict:
    """Who writes a store (its own commands for a written layer, each generator), who reads it, what regenerates
    it; an overlay is written in its own repo."""
    readers = sorted({r for la in s["layers"] for r in la["read_by"]} | set(STORE_READERS))
    if s["read_only"]:
        return {"writer": ["its own repo (read only here)"], "readers": readers, "regenerate": None}
    generators = sorted({la["generator"] for la in s["layers"] if la["generator"]})
    written = [STORE_WRITER] if any(la["mode"] != "generated" for la in s["layers"]) else []
    return {"writer": written + generators, "readers": readers, "regenerate": "brain sync" if generators else None}


def store_graph(project: str, base: Path | None, s: dict, cat: dict, known: dict[str, str], found: bool = True,
                local: str | None = None) -> dict:
    """A store's (or an overlay's) atlas entry, from its row of brain.graphs (its ``_graph`` taken out); ``found``:
    whether the project's root is on this machine; ``local``: its id's local (:func:`store_locals`; its path when
    not given); ``known``: see :func:`topology`."""
    measured = s.pop("_graph", None)
    read_only = s["read_only"]
    local = local if local is not None else store_locals([s])[0]
    sid = graph_id(project, local)
    layer_rows = [_layer(la, sid, cat, read_only) for la in s["layers"]]
    roles = {la["role"] for la in layer_rows}
    role = "import" if read_only else ("generated" if roles == {"generated"} else "source")
    return _entry(project, local, "overlay" if read_only else "store",
                  typology="property-multigraph", role=role,
                  speciality=_ordered((la["speciality"] for la in layer_rows), SPECIALITIES),
                  backend="yaml", tool="research_graph", source=s["path"], freshness=_store_fresh(s, base, found),
                  **_store_people(s), nodes=s["nodes"], edges=s["edges"], layers=layer_rows,
                  topology=topology(measured["types"], measured["edges"], known) if measured else None)


def _code_fresh(c: dict) -> dict:
    """A code index's freshness: its state as brain index says it; a row read from the record of a backend this
    machine lacks is unknown (the index may live elsewhere), its record's state kept in the reason."""
    why = graphs._one(c["why"])
    if c.pop("_absent", False):
        return _fresh("unknown", f"backend {c['backend']} is not on this machine; its last record says {c['state']}"
                                 + (f": {why}" if why else ""))
    return _fresh(CODE_STATE.get(c["state"], "unknown"), why)


def code_graph(project: str, c: dict) -> dict:
    backend = c["backend"] or "-"
    return _entry(project, f"code-index/{c['repo'] or '-'}/{backend}", "code-index",
                  typology="code-property-graph", role="analysis", speciality=["development"],
                  backend=CODE_STORAGE.get(c["backend"], c["backend"]), tool=c["backend"], source=c["repo"],
                  freshness=_code_fresh(c),
                  writer=[f"brain index --backend {c['backend']}"] if c["backend"] else [],
                  readers=sorted(set(c["read_by"]) | set(c["query"])),
                  regenerate=f"brain index --backend {c['backend']}" if c["backend"] else None)


def docgraph_graph(project: str, d: dict, folder: Path | None) -> dict:
    generated = d.pop("_generated", None) or {}
    pinned = bool(d.get("read_only"))
    return _entry(project, f"docgraph/{d['name'] or d['path']}", "docgraph",
                  typology="link-graph", role="import" if pinned else "generated", speciality=["development"],
                  backend="json", tool="docgraph", source=d["path"],
                  freshness=_docgraph_fresh(d, generated, folder),
                  writer=["brain docgraph pin"] if pinned else ([str(generated["by"])] if generated.get("by") else []),
                  readers=list(d["read_by"]), nodes=d["nodes"], edges=d["edges"])


# --- relations ------------------------------------------------------------------------------------------------------

def _relation(kind: str, a: str, b: str, via: str, count: int | None = None) -> dict:
    return {"type": kind, "from": a, "to": b, "via": via, "count": count}


def relations(projects_out: list[dict]) -> list[dict]:
    """The relations the data shows, each between two entries: a project's store ``joins`` its overlays; a store's
    code layer ``joins`` the code index ``brain code-map`` reads; a store whose edges name another store's nodes
    ``joins`` it (cross-store edges, counted, kept on the entry by :func:`_cross`). The vocabulary's other types
    (``derives``, ``imports``, ``exports``, ``projects``, ``realises``) are produced by the entries that ship them
    (docs/graphs.md, « What the atlas does not do yet »)."""
    out = [r for p in projects_out for r in _project_relations(p["graphs"])]
    for p in projects_out:
        for g in p["graphs"]:
            out += [_relation("joins", g["id"], other, "cross-store edges", n)
                    for other, n in sorted((g.pop("_cross", None) or {}).items())]
    return out


def _project_relations(entries: list[dict]) -> list[dict]:
    """A project's own relations: its first store joins each overlay; a store's code layer joins each code index
    ``brain code-map`` reads."""
    stores = [g for g in entries if g["kind"] == "store"]
    out = [_relation("joins", stores[0]["id"], o["id"], "overlays: read with the store")
           for o in entries if o["kind"] == "overlay" and stores]
    maps = [g for g in entries if g["kind"] == "code-index" and "brain code-map" in g["readers"]]
    for s in stores:
        code = next((la for la in s["layers"] if la["name"] == "code"), None)
        out += [_relation("joins", code["id"], m["id"], "brain code-map") for m in maps] if code else []
    return out


def _cross(entry: dict, edges: list[tuple[str, str, str]], own: set[str], owners: dict[str, str]) -> None:
    """The other stores ``entry``'s edges name, with how many edges (an edge counts once per other store, both its
    ends there or one): kept on the entry until :func:`relations`."""
    found: Counter = Counter()
    for _, a, b in edges:
        found.update({owners[end] for end in (a, b)
                      if end not in own and end in owners and owners[end] != entry["id"]})
    if found:
        entry["_cross"] = dict(found)


# --- the atlas ------------------------------------------------------------------------------------------------------

def build(root: Path, scope: list[projects.Project], every: bool, without: scopes.Sphere = scopes.NO_SPHERE) -> dict:
    """The atlas of ``scope``'s graphs (``every``: --all): brain.graphs' registry with the additive keys; a read
    project's pinned graph and lens registries add its entries and their relations (brain.atlaspin). ``without``: see
    :func:`brain.graphs.registry`."""
    from . import atlaspin
    reg = graphs.registry(root, scope, every, measure=True, without=without)
    cat = rg_layers.catalogue()
    owners: dict[str, str] = {}   # each node id the atlas read: the store that holds it (the first, when two do)
    known: dict[str, str] = {}    # and its type there, for every store's from/to (topology)
    pin_relations: list[dict] = []
    for p in reg["projects"]:
        for s, local in zip(p["stores"], store_locals(p["stores"]), strict=True):
            for nid, ntype in (s.get("_graph") or {}).get("types", {}).items():
                owners.setdefault(nid, graph_id(p["name"], local))
                known.setdefault(nid, ntype)
    for p in reg["projects"]:
        base = Path(p["root"]) if p["root"] else None
        entries = []
        for s, local in zip(p["stores"], store_locals(p["stores"]), strict=True):
            g = s.get("_graph")
            entry = store_graph(p["name"], base, s, cat, known, bool(p["found"]), local)
            if g:
                _cross(entry, g["edges"], set(g["types"]), owners)
            entries.append(entry)
        entries += [code_graph(p["name"], c) for c in p["code_index"]]
        folder = base if base is not None else root
        entries += [docgraph_graph(p["name"], d, folder) for d in p["docgraph"]]
        if p["access"] == "read":
            pinned, rels = atlaspin.entries(p["name"])
            entries += pinned
            pin_relations += rels
        p["graphs"] = entries
    reg["atlas"] = ATLAS
    reg["relations"] = relations(reg["projects"]) + pin_relations
    return reg


# --- the text ---------------------------------------------------------------------------------------------------

def _said_lines(g: dict) -> list[str]:
    """What a peer's registry says of an entry (its family, criticality, a lens's colour dimension), on one line."""
    colour = (g.get("lens") or {}).get("colour_by")
    said = [f"{key} {graphs._one(value)}" for key, value in
            (("family", g["family"]), ("criticality", g["criticality"]), ("colours by", colour)) if value]
    return ["    " + "; ".join(said)] if said else []


def _graph_lines(g: dict) -> list[str]:
    spec = "+".join(g["speciality"]) or "-"
    count = f"; {g['nodes']} node(s), {g['edges']} edge(s)" if g["nodes"] is not None else ""
    f = g["freshness"]
    out = [f"  {g['id']}  {g['kind']}, {g['typology']}, {g['role']}, {spec}, {g['backend'] or '-'}; "
           f"{f['state']}: {graphs._one(f['reason']) or '-'}{count}"]
    out += _said_lines(g)
    for la in g["layers"]:
        out.append(f"    #{la['name'] or NO_LAYER}  {la['role']}, {la['speciality'] or '-'}, {la['mode']}: "
                   f"{la['nodes']} node(s), {la['edges']} edge(s)")
    t = g["topology"]
    if t:
        out.append(f"    {t['components']} component(s), the largest {t['largest_component']}; {t['isolated']} "
                   f"isolated; {t['dangling']} edge(s) to a node no store here holds")
        for et, sh in t["edge_types"].items():
            depth = f", depth {sh['depth']}" if sh["depth"] is not None else ""
            out.append(f"    -{et}-> {sh['count']}: {sh['shape']}{', bipartite' if sh['bipartite'] else ''}{depth}")
    return out


def lines(atlas: dict) -> list[str]:
    """The atlas as text: one block per project, then the relations."""
    out: list[str] = []
    for p in atlas["projects"]:
        read = " (read only)" if p["access"] == "read" else ""
        out.append(p["name"] + read + (f": {graphs._one(p['title'])}" if p["title"] else ""))
        out += [line for g in p["graphs"] for line in _graph_lines(g)] or ["  no graph"]
    if atlas["relations"]:
        out.append("relations")
        out += [f"  {r['from']} {r['type']} {r['to']} ({r['via']}" + (f", {r['count']}" if r["count"] else "") + ")"
                for r in atlas["relations"]]
    return out
