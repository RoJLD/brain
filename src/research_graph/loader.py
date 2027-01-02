from __future__ import annotations

import os
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path

import networkx as nx
import yaml

from . import aliases, premises, yamlio
from .model import FOREIGN
from .schema import Schema, load_schema

LEFT_OUT = "left_out"   # graph.graph[LEFT_OUT]: the edges load_lenient left out, each said in one line
LEFT_OUT_SHOWN = 3
# the generated edges that do not take a node pair's one edge (the ideas layer's overlaps, written by a triage): any other
# edge of the pair is the one the DiGraph holds, whatever the order of the files; graph.graph[BESIDE] holds them all
BESIDE = "beside"
BESIDE_EDGES = frozenset({"overlaps"})


class ValidationError(Exception):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__(f"{len(errors)} store validation error(s):\n" + "\n".join(errors))


def _load_yaml_list(path: Path) -> list:
    try:
        data = yamlio.load(path)
    except yaml.YAMLError as exc:
        raise ValidationError([f"malformed YAML in {path}: {exc}"]) from exc
    if data is None:
        return []
    if not isinstance(data, list):
        raise ValidationError([f"{path}: expected a YAML list, got {type(data).__name__}"])
    return data


def read_foreign(stores: Iterable[tuple[str, str | Path]]) -> dict[str, dict]:
    """The nodes of other stores an edge of a store may name, for :func:`load_store`'s ``foreign``: {id: {store,
    type, title, status}}, ``stores`` being (label, store folder) pairs. They are read, not validated (each store's
    own check validates it): a file that does not parse, or a folder without nodes/, is left out. An id two of
    them hold keeps the first's."""
    out: dict[str, dict] = {}
    for name, path in stores:
        for nf in sorted((Path(path) / "nodes").glob("*.yaml")):
            try:
                entries = _load_yaml_list(nf)
            except ValidationError:
                continue
            for rn in entries:
                if isinstance(rn, dict) and rn.get("id") is not None:
                    out.setdefault(str(rn["id"]), {"store": name, "type": rn.get("type"),
                                                   "title": rn.get("title") or "", "status": rn.get("status")})
    return out


def _foreign_node(g: nx.DiGraph, nid: str, entry: Mapping | str) -> None:
    """Add another store's node an edge names: no type of this store (FOREIGN names its store), its own title,
    status and type (``foreign_type``) when ``entry`` gives them (a bare string is the store's label alone)."""
    info = {"store": entry} if isinstance(entry, str) else dict(entry)
    g.add_node(nid, type=None, foreign_type=info.get("type"), title=info.get("title") or "",
               status=info.get("status"), level=None, layer=None, anchor=None, repo=None, props={},
               **{FOREIGN: str(info.get("store") or "another store")})


def _edge_problems(s, d, et, schema: Schema, seen: set[str], foreign: Mapping, g: nx.DiGraph,
                   memo: dict) -> list[str]:
    """What is wrong with one edge: its type, an end neither the store nor ``foreign`` holds (an alias's says which
    id to write: an edge names ids, research_graph.aliases; ``memo`` keeps its index for the load), no end of the
    store's."""
    out = [] if et in schema.edge_types else [f"edge {s}->{d}: unknown type {et!r}"]
    ends = (("source", s), ("target", d))
    out += [f"edge {s}->{d}: unknown {end} {nid!r}{aliases.hint(g, str(nid), memo)}" for end, nid in ends
            if nid not in seen and nid not in foreign]
    if not out and s not in seen and d not in seen:
        out.append(f"edge {s}->{d}: both ends are other stores' nodes (an edge belongs to the store of one)")
    return out


def _add_edges(g: nx.DiGraph, raw_edges: list, schema: Schema, seen: set[str], foreign: Mapping,
               errors: list[str], lenient: bool = False) -> None:
    """The store's edges into ``g``. An endpoint the store does not hold is refused as unknown, unless ``foreign``
    holds it (another store's node: added once, see :func:`_foreign_node`); one end at least is the store's own.
    ``lenient``: an edge whose only fault is an unknown end is left out and listed (:func:`left_out`)."""
    memo: dict = {}   # the alias index, built once on the first unknown end (aliases.hint)
    for re_ in raw_edges:
        if not isinstance(re_, dict):
            errors.append(f"edge entry is not a mapping: {re_!r}")
            continue
        s, d, et = re_.get("from"), re_.get("to"), re_.get("type")
        problems = _edge_problems(s, d, et, schema, seen, foreign, g, memo)
        missing = [f"{end} {nid!r}" for end, nid in (("source", s), ("target", d)) if nid not in seen
                   and nid not in foreign]
        if premises.is_premise(et) and et in schema.edge_types and problems and missing:
            # a premise whose end is gone (a regenerated node): set aside, refused by check by name (premises)
            premises.set_aside(g, s, d, et, re_.get("props"), missing)
            continue
        if lenient and missing and et in schema.edge_types:
            g.graph.setdefault(LEFT_OUT, []).append(
                f"{s} -{et}-> {d}: unknown " + ", ".join(
                    f"{end} {nid!r}{aliases.hint(g, str(nid), memo)}" for end, nid in (("source", s), ("target", d))
                    if nid not in seen and nid not in foreign))
            continue
        errors += problems
        if problems:
            continue
        for end in (s, d):
            if end not in seen and end not in g:
                _foreign_node(g, end, foreign[end])
        if premises.is_premise(et):   # kept in the table; in the DiGraph only when its pair is free
            premises.record(g, s, d, et, re_.get("props", {}))
            continue
        if et in BESIDE_EDGES:
            g.graph.setdefault(BESIDE, []).append({"from": s, "to": d, "type": et, "props": re_.get("props", {})})
            if not g.has_edge(s, d):
                g.add_edge(s, d, type=et, props=re_.get("props", {}))
            continue
        if g.has_edge(s, d) and (premises.is_premise(g.edges[s, d]["type"]) or g.edges[s, d]["type"] in BESIDE_EDGES):
            g.add_edge(s, d, type=et, props=re_.get("props", {}))   # the other stays in its table
            continue
        if g.has_edge(s, d):
            # A DiGraph keeps one edge per node pair: the later edge replaces the earlier one.
            g.graph.setdefault("collapsed_edges", []).append(
                f"{s}->{d}: {g.edges[s, d]['type']!r} replaced by {et!r} (one edge per node pair)"
            )
        g.add_edge(s, d, type=et, props=re_.get("props", {}))


def load_store(store_dir: str | Path, schema: Schema | None = None,
               foreign: Mapping[str, Mapping | str] | None = None) -> nx.DiGraph:
    """Load and validate a store. ``foreign``: the ids of other stores an edge of this one may name, {id: the
    store's label, or {store, type, title, status}} (:func:`read_foreign`); without it an edge to an id the store
    does not hold is refused, as it always was. Another store's node is added with the attribute ``foreign`` (its
    store's label) and no type of this store, so no listing of the store's own nodes holds it.

    Within :func:`research_graph.snapshots.disk_index` (a brain command's run), a store loaded with its own schema is
    read from its snapshot while none of its files changed (research_graph.snapshots): the same graph, without
    reading its files. The snapshot holds the store's own data alone: another store's node keeps its id there, and
    its type, title, status and store are put back from ``foreign`` on each read (they are the other store's, whose
    class the store's sources do not say), the snapshot keyed by the ids ``foreign`` holds."""
    if schema is None:
        from . import snapshots
        if snapshots.active():
            store = Path(store_dir)
            ids = sorted(str(k) for k in (foreign or {}))
            key = f"{os.path.normcase(os.path.abspath(store))}|{snapshots.digest(ids)}"
            code = [__file__, premises.__file__, sys.modules[Schema.__module__].__file__]
            return snapshots.cached("store", key, snapshots.store_sources(store),
                                    lambda: _load_store(store, None, foreign), _own_data,
                                    lambda data: _with_foreign(data, foreign or {}), code=code)
    return _load_store(Path(store_dir), schema, foreign)


def load_lenient(store_dir: str | Path, foreign: Mapping[str, Mapping | str] | None = None) -> nx.DiGraph:
    """:func:`load_store` for a read: a store it refuses only because an edge names an id no store given holds (a
    merge that lost a node's file) is loaded without those edges, which :func:`left_out` lists for the reader to say.
    Any other fault is refused as before, and ``check`` (:func:`load_store`) still refuses every one. A sound store
    costs what it did: its snapshot is the strict load's; a store with such an edge is read from its files."""
    try:
        return load_store(store_dir, foreign=foreign)
    except ValidationError:
        return _load_store(Path(store_dir), None, foreign, lenient=True)


def left_out(g: nx.DiGraph) -> list[str]:
    """The edges :func:`load_lenient` left out of ``g``, each ``<from> -<type>-> <to>: unknown <end>``; [] for a
    sound store."""
    return list(g.graph.get(LEFT_OUT, []))


def left_out_note(g: nx.DiGraph, store: str | Path) -> str:
    """What a read says of :func:`left_out`, on one line: how many, the first ones, where to see them all; '' when
    nothing was left out."""
    lost = left_out(g)
    if not lost:
        return ""
    more = f"; and {len(lost) - LEFT_OUT_SHOWN} more" if len(lost) > LEFT_OUT_SHOWN else ""
    return " ".join(f"{Path(store).as_posix()}: {len(lost)} edge(s) left out, an end is in no store: {'; '.join(lost[:LEFT_OUT_SHOWN])}{more} "
                    "(check refuses the store until they are fixed)".split())


def _own_data(g: nx.DiGraph) -> dict:
    """The snapshot of a loaded store: :func:`research_graph.snapshots.graph_data` with each other store's node
    emptied (its id alone, listed in ``foreign``), so no other store's text is written."""
    from . import snapshots
    data = snapshots.graph_data(g)
    others = [n for n, a in data["node"].items() if FOREIGN in a]
    data["node"] = {n: ({} if n in others else a) for n, a in data["node"].items()}
    data["foreign"] = others
    data["networkx"] = nx.__version__   # here, not in the key: the key names the file a store now sealed must find
    return data


def _with_foreign(data: dict, foreign: Mapping) -> nx.DiGraph:
    """The graph of :func:`_own_data`'s snapshot, each other store's node given back its attributes from
    ``foreign``, as :func:`_add_edges` gives them."""
    from . import snapshots
    if data.pop("networkx") != nx.__version__:
        raise ValueError("written with another networkx")   # a miss: built again and written over
    others = data.pop("foreign")
    g = snapshots.graph_of(data)
    for nid in others:
        _foreign_node(g, nid, foreign[nid])
    return g


def _load_store(store: Path, schema: Schema | None, foreign: Mapping[str, Mapping | str] | None,
                lenient: bool = False) -> nx.DiGraph:
    """:func:`load_store` (``lenient``: :func:`load_lenient`), always from the store's files."""
    from . import snapshots

    structural: list[str] = []
    if schema is None and not (store / "schema.yaml").exists():
        structural.append(f"missing schema.yaml in store: {store}")
    if not (store / "nodes").is_dir():
        structural.append(f"missing nodes/ directory in store: {store}")
    if not (store / "edges.yaml").exists():
        structural.append(f"missing edges.yaml in store: {store}")
    if structural:
        raise ValidationError(structural)

    if schema is None:
        schema = load_schema(store / "schema.yaml")

    raw_nodes: list = []
    for nf in snapshots.listing(store / "nodes", "*.yaml"):
        raw_nodes.extend(_load_yaml_list(nf))
    raw_edges = _load_yaml_list(store / "edges.yaml")
    # Layer edges (work, data, risk, platform) live beside edges.yaml, which `sync` regenerates.
    if (store / "edges").is_dir():
        for ef in snapshots.listing(store / "edges", "*.yaml"):
            raw_edges.extend(_load_yaml_list(ef))

    errors: list[str] = []
    g = nx.DiGraph()
    if schema.owner:
        g.graph["owner"] = schema.owner
    seen: set[str] = set()

    for rn in raw_nodes:
        if not isinstance(rn, dict):
            errors.append(f"node entry is not a mapping: {rn!r}")
            continue
        nid = rn.get("id")
        if nid is None:
            errors.append(f"node without id: {rn!r}")
            continue
        if nid in seen:
            errors.append(f"duplicate node id: {nid}")
            continue
        seen.add(nid)
        if rn.get("type") not in schema.node_types:
            errors.append(f"node {nid}: unknown type {rn.get('type')!r}")
        if rn.get("status") not in schema.statuses:
            errors.append(f"node {nid}: unknown status {rn.get('status')!r}")
        elif rn.get("status") not in schema.allowed_statuses(rn.get("type")):
            errors.append(
                f"node {nid}: status {rn.get('status')!r} not allowed for type {rn.get('type')!r}"
            )
        missing = schema.missing_props(rn.get("type"), rn.get("props"))
        if missing:
            errors.append(f"node {nid}: {rn.get('type')} needs props {', '.join(missing)}")
        level = rn.get("level")
        if level is not None and schema.levels and level not in schema.levels:
            errors.append(f"node {nid}: unknown level {level!r}")
        g.add_node(
            nid,
            type=rn.get("type"),
            title=rn.get("title", ""),
            status=rn.get("status"),
            level=level,
            layer=schema.layer_of(rn.get("type")),
            anchor=rn.get("anchor"),
            repo=rn.get("repo"),   # the repo the anchor's path is in, when it is not the store's (validate)
            props=rn.get("props", {}),
        )

    _add_edges(g, raw_edges, schema, seen, foreign or {}, errors, lenient)

    if errors:
        raise ValidationError(errors)
    return g


def apply_overlay(g: nx.DiGraph, overlay_dir: str | Path, repo_root: str | Path = ".") -> nx.DiGraph:
    """Add a sibling repo's graph store (e.g. ``../ops-repo/ops/graph``) to ``g``, read-only.

    The overlay has its own ``schema.yaml`` (its nodes are validated against it, not against this repo's
    schema), ``nodes/*.yaml``, ``edges/*.yaml`` and ``external.yaml`` listing the ids of ``g`` it points to;
    each must exist in ``g``. Overlay ids must not clash with ``g``. Anchors are rewritten relative to
    ``repo_root`` so the overlay's files stay resolvable (a node's with a ``repo`` stays relative to that repo).
    Nothing is ever written to the overlay.
    """
    overlay = Path(overlay_dir)
    repo_root = Path(repo_root)
    schema = load_schema(overlay / "schema.yaml")
    overlay_repo = overlay.resolve().parents[1]
    errors: list[str] = []
    added: list[str] = []
    for nf in sorted((overlay / "nodes").glob("*.yaml")):
        for rn in _load_yaml_list(nf):
            nid = rn.get("id")
            if nid in g:
                errors.append(f"overlay node {nid}: id already used by this graph")
                continue
            ntype, status = rn.get("type"), rn.get("status")
            if ntype not in schema.node_types:
                errors.append(f"overlay node {nid}: unknown type {ntype!r}")
            if status not in schema.allowed_statuses(ntype):
                errors.append(f"overlay node {nid}: status {status!r} not allowed for type {ntype!r}")
            missing = schema.missing_props(ntype, rn.get("props"))
            if missing:
                errors.append(f"overlay node {nid}: {ntype} needs props {', '.join(missing)}")
            anchor = rn.get("anchor")
            if anchor and not rn.get("repo"):   # another repo's anchor stays relative to that repo
                path, _, frag = anchor.partition("#")
                try:
                    rel = Path(os.path.relpath(overlay_repo / path, repo_root.resolve())).as_posix()
                except ValueError:  # Windows: overlay and repo on different drives -> keep it absolute
                    rel = (overlay_repo / path).as_posix()
                anchor = f"{rel}#{frag}" if frag else rel
            g.add_node(nid, type=ntype, title=rn.get("title", ""), status=status, level=None,
                       layer=schema.layer_of(ntype), anchor=anchor, repo=rn.get("repo"), props=rn.get("props", {}),
                       overlay=str(overlay))
            added.append(nid)
    for ext in _load_yaml_list(overlay / "external.yaml"):
        if ext.get("id") not in g or ext.get("id") in added:
            errors.append(f"overlay external {ext.get('id')!r} does not exist in this graph")
    for ef in sorted((overlay / "edges").glob("*.yaml")):
        for re_ in _load_yaml_list(ef):
            s, d, et = re_.get("from"), re_.get("to"), re_.get("type")
            if et not in schema.edge_types:
                errors.append(f"overlay edge {s}->{d}: unknown type {et!r}")
            elif s not in g or d not in g:
                errors.append(f"overlay edge {s}->{d}: unknown endpoint")
            else:
                g.add_edge(s, d, type=et, props=re_.get("props", {}), overlay=str(overlay))
    if errors:
        raise ValidationError(errors)
    g.graph.setdefault("overlays", []).append(str(overlay))
    return g
