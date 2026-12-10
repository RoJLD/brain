"""A graph store as one lens document (wi-brain-graph-export-a1): ``brain graph export --format lens`` or ``--to
ADAPTER`` (docs/graph-export.md, « The lens document »; the format ``brain-graph-lens`` v 1 in docs/formats.md).

The shape a graph gateway serves to its viewers and agents, the one GitNexus' web view reads from ``/api/graph``:
``{lens, nodes, relationships, meta}``. A hub's gateway reads the file as one more lens, as it is, without copying
the store or learning its YAML: research_graph's model stays the pivot and the store the truth.

- **A node** ``{id, label, properties}``: ``id`` the node's own id (the declaration's ``key``; the target never gives
  one back), ``label`` ``CodeElement`` (the gateway's one node label; a viewer colours by ``domainType``), and
  ``properties``: ``name`` (the title, else the id), ``domainType`` and ``community`` (the type), ``filePath`` (the
  anchor, when it has one), ``status``, ``level``, ``repo``, then each prop under its key (``prop_<key>`` when the key
  is one of these names): a text, a number or a boolean as it is, any other value (a list, a mapping) its JSON text,
  null and an empty text left out. A field with no value is left out, never an invented ``""`` (a viewer would read it as a value).
- **Another store's node** an edge of the store names is a node too, ``properties.foreign`` true with its store's
  label, so no relationship points at nothing; its class is held to the same ceiling as the store's (brain graph).
- **A relationship** ``{id, sourceId, targetId, type, confidence, reason}`` per edge of the store's files (two of one
  pair kept; ``id`` ``<source>-><target>:<type>``, numbered ``#2`` from the second), ``confidence`` 1.0 (an edge of the
  store is a fact, not a guess). An edge's props are left out, counted (``meta.edge_props_left_out``). An edge whose
  other end the selection left out is left out, counted (``meta.edges_outside``).
- **meta**: the format and its ``v`` (a reader checks both first), the engine, project, store and class, the counts,
  ``truncated`` false, and ``freshness``, the store's own declaration of its age (:func:`freshness`).

The file is a snapshot: its age is now minus ``meta.freshness.generated_at``, read at read time. A file's mtime says
when it was copied, not when its content changed, so the store declares it: ``source`` ``content``.
"""

from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path

from . import jsonld

FORMAT = "brain-graph-lens"
V = 1
LABEL = "CodeElement"                     # the gateway's one node label: a viewer colours by properties.domainType
BACKEND = "brain"                         # lens.backend: what the lens is read from
FIELDS = {"title": "name", "anchor": "filePath", "status": "status", "level": "level", "repo": "repo"}
RESERVED = {"name", "domainType", "community", "filePath", "status", "level", "repo", "foreign", "store"}
FRESHNESS_SOURCE = "content"              # the age comes from the document, never from the file's mtime


def _iso(t: _dt.datetime) -> str:
    return t.astimezone(_dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _value(v):
    """A prop's value as a property holds it: a text, a number or a boolean as it is, anything else its JSON text
    (a date its ISO text); None for null."""
    v = jsonld.plain(v)
    if v is None or isinstance(v, (str, int, float, bool)):
        return v
    return json.dumps(v, ensure_ascii=False, sort_keys=True)


def _properties(nid, a: dict) -> dict:
    t = a.get("type") or "Node"
    props: dict = {"name": str(a.get("title") or nid), "domainType": t, "community": t}
    for f, key in FIELDS.items():
        if f == "title":
            continue
        v = _value(a.get(f))
        if v not in (None, ""):
            props[key] = v
    for k in sorted((a.get("props") or {}), key=str):
        v = _value(a["props"][k])
        if v in (None, ""):
            continue
        props[f"prop_{k}" if str(k) in RESERVED or str(k).startswith("prop_") else str(k)] = v
    return props


def freshness(store: Path, generated_at: _dt.datetime, ttl_hours: float | None = None) -> dict:
    """The store's own declaration of its age: ``{source, generated_at, source_commit, source_mtime, uncommitted,
    ttl_hours, age_hours, stale, reason}``. ``source_commit`` and ``source_mtime`` (its commit time, ISO) are the last
    commit that touched the store's files (none outside git, or before a first commit); ``uncommitted`` whether one of
    them has changes no commit holds. ``age_hours`` the content's age when the file was written (from that commit), and
    ``stale`` null: a snapshot's staleness is decided at read time, against ``ttl_hours`` (the owner's declared
    refresh, null when none)."""
    from . import graphs
    files = [f.relative_to(store).as_posix() for f in jsonld.store_files(store)]
    graphs._clear()   # the checkout as it is now, not as an earlier call of this process read it
    fr = graphs.freshness(store, files) if files else None
    commit = (fr or {}).get("commit")
    when = None
    if commit:
        out = graphs._git(store, "show", "-s", "--format=%ct", commit)   # Unix seconds: one form on every Python
        try:
            when = _dt.datetime.fromtimestamp(int(out.strip()), _dt.timezone.utc) if out and out.strip() else None
        except (ValueError, OverflowError, OSError):
            when = None
    age = max(0.0, round((generated_at - when).total_seconds() / 3600.0, 2)) if when else None   # a clock ahead: 0
    reason = ("a snapshot: its age is now minus generated_at, read at read time; the content's own age is "
              "source_mtime's (its last commit)")
    if fr is None:
        reason += "; the store is in no git checkout: its content's age is unknown"
    elif fr.get("uncommitted"):
        reason += "; some of its files have uncommitted changes, newer than source_mtime"
    return {"source": FRESHNESS_SOURCE, "generated_at": _iso(generated_at), "source_commit": commit,
            "source_mtime": _iso(when) if when else None, "uncommitted": (fr or {}).get("uncommitted"),
            "ttl_hours": ttl_hours, "age_hours": age, "stale": None, "reason": reason}


def _end(g, n, kept: set) -> str:
    """How an edge's end stands: ``foreign`` (another store's node), ``kept`` (a chosen node) or ``out``."""
    from research_graph.model import FOREIGN
    return "foreign" if g.nodes[n].get(FOREIGN) else "kept" if n in kept else "out"


def _relationships(g, store: Path, kept: set) -> tuple[list[dict], set, int, int]:
    """(the relationships of the store's edges whose ends are in the document, the other stores' nodes they name, the
    number of them whose props are left out, the number of a chosen node's edges whose other end the selection left
    out). Every edge of the files is kept, the second of a pair numbered ``#2``."""
    rels: list[dict] = []
    seen: dict[tuple, int] = {}
    foreign: set = set()
    with_props = outside = 0
    for e in jsonld.raw_edges(store):
        s, d, t = e.get("from"), e.get("to"), e.get("type")
        if not isinstance(t, str) or s not in g or d not in g:
            continue   # a premise whose end is gone: set aside by the load, refused by check
        ends = (_end(g, s, kept), _end(g, d, kept))
        if "kept" not in ends or "out" in ends:
            outside += "kept" in ends
            continue
        foreign |= {n for n, w in zip((s, d), ends) if w == "foreign"}
        with_props += bool(e.get("props"))
        seen[(s, d, t)] = k = seen.get((s, d, t), 0) + 1
        rels.append({"id": f"{s}->{d}:{t}" + (f"#{k}" if k > 1 else ""), "sourceId": str(s), "targetId": str(d),
                     "type": t, "confidence": 1.0, "reason": "an edge of the store"})
    return rels, foreign, with_props, outside


def _foreign_node(g, n) -> dict:
    """Another store's node: its type, title and status as its store gives them, ``foreign`` and its store."""
    from research_graph.model import FOREIGN, kind
    a = g.nodes[n]
    props = _properties(n, {"type": kind(g, n), "title": a.get("title"), "status": a.get("status")})
    return {"id": str(n), "label": LABEL, "properties": {**props, "foreign": True, "store": str(a.get(FOREIGN))}}


def document(g, store: Path, *, select_terms: list[str] | None = None, hops: int = 0, header: dict | None = None,
             generated_at: _dt.datetime | None = None, ttl_hours: float | None = None) -> tuple[dict, int]:
    """(the lens document of the store's graph ``g``, loaded from ``store``; the number of edges whose props it left
    out). ``select_terms`` and ``hops``: :func:`brain.jsonld.select`. ``header``: the engine, project, store and class,
    into ``meta``; ``lens.name`` is the store's label."""
    chosen = jsonld.select(g, select_terms, hops)
    rels, foreign, with_props, outside = _relationships(g, store, set(chosen))
    nodes = [{"id": str(n), "label": LABEL, "properties": _properties(n, g.nodes[n])} for n in chosen]
    nodes += [_foreign_node(g, n) for n in sorted(foreign, key=str)]
    head = dict(header or {})
    meta = {"format": FORMAT, "v": V, **{k: v for k, v in head.items() if v not in (None, "")},
            "select": jsonld.words(select_terms), "hops": int(hops) if select_terms else 0,
            "node_count": len(nodes), "edge_count": len(rels), "foreign_nodes": len(foreign), "truncated": False,
            "edge_props_left_out": with_props, "edges_outside": outside,
            "freshness": freshness(store, generated_at or _dt.datetime.now(_dt.timezone.utc), ttl_hours)}
    lens = {"name": str(head.get("store") or store.name), "backend": BACKEND, "schema_type": "domain"}
    return {"lens": lens, "nodes": nodes, "relationships": rels, "meta": meta}, with_props


def dumps(doc: dict) -> str:
    """The document's text: UTF-8 JSON, two spaces of indent, a final newline."""
    return json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def read(doc: dict) -> tuple[dict, dict[str, dict], list[tuple[str, str, str]]]:
    """(meta, {id: properties} of the store's own nodes, [(source, type, target)]) of a document of this format: the
    round trip the tests check. Another format, or a higher ``v``, raises :class:`brain.jsonld.ExportError`."""
    meta = doc.get("meta") if isinstance(doc, dict) else None
    if not isinstance(meta, dict) or meta.get("format") != FORMAT:
        raise jsonld.ExportError(f"not a {FORMAT} document: no meta.format {FORMAT}")
    v = meta.get("v")
    if not isinstance(v, int) or isinstance(v, bool) or v > V:
        raise jsonld.ExportError(f"{FORMAT} v {v!r}: this engine reads v {V} and before")
    try:
        nodes = {n["id"]: n["properties"] for n in doc.get("nodes") or [] if not n["properties"].get("foreign")}
        edges = [(r["sourceId"], r["type"], r["targetId"]) for r in doc.get("relationships") or []]
    except (KeyError, TypeError, AttributeError) as exc:
        raise jsonld.ExportError(f"not a {FORMAT} document: a node or relationship lacks {exc}") from None
    return meta, nodes, edges
