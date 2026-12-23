"""A graph store as one JSON-LD document (wi-brain-graph-export-jsonld, the first graph adapter slice): ``brain graph
export --format jsonld`` (docs/graph-export.md; the format ``brain-graph-jsonld`` v 1 in docs/formats.md).

research_graph's model is the pivot (a node: an id, a type, a status, a title, a level, an anchor, a repo and its
props; an edge: a source, a type and a target): this module writes it as JSON-LD 1.1, the standard library alone (the
Lite tier: no RDF library, no network), flat, so that any JSON-LD processor reads it the same way (no ``@nest``, no
scoped context: rdflib 7 ignores a scoped context under ``@nest``, measured 2026-12-08).

- **The context is in the document**, never fetched (:func:`context`): local prefixes under ``urn:``, never a public
  address: ``brain:`` (the vocabulary: types, edge types, fields), ``node:`` (the ids), ``prop:`` (the props), with
  schema.org, SKOS and PROV-O where they mean the same thing (:data:`TYPE_CLASSES`, :data:`EDGE_IRIS`, a node's title
  ``schema:name``, its ``aliases`` ``skos:altLabel``). Everything but the edge types is fixed by the format's ``v``.
- **Each node once**, an object of ``@graph``: ``@id`` ``node:<id>`` (percent-encoded where an IRI cannot hold a
  character as it is), ``@type`` ``brain:<Type>`` then a standard class when one fits, its fields under their names,
  ``aliases`` (a list of texts) beside them, each other prop as ``prop:<key>`` (the key percent-encoded): a text, a
  number or a boolean as it is, any other value (a list, a mapping, null) an ``@json`` literal, so an RDF reading loses
  neither order nor shape. A YAML date is its ISO text.
- **Each edge a property of its source** (its type a term of the context, ``@type: @id``) whose values are ``node:``
  ids, sorted, with no reification: an edge's props are left out, counted in the header
  (``brain:edge_props_left_out``) and said on stderr. The target may be outside the document (another store's node,
  or one ``--select`` left out): a reference, as in any RDF graph. An edge whose source is another store's node sits
  on an object of that ``@id`` alone, with no ``@type``.
- **A header** first in ``@graph`` (``@type`` ``brain:GraphExport``): ``brain:format``, ``brain:v``, the engine, the
  project, the store, its class, the selection and the counts. A reader checks the format and ``v`` first.

The class ceiling (:func:`store_class`, :func:`refusal`): a store leaves only at or under the ceiling, ``private`` by
default (``public`` asked by ``--ceiling``), never ``confidential``, ``sealed``, ``resident``, ``secret`` or a
tenant's store, whatever is asked. Its class is the strictest of its files' (brain.classes: the declared store whose
glob matches first; a file no store classes is private) and of its project's floor in the scope tree.

:func:`read` turns a document back into the model (the round trip the tests check).
"""

from __future__ import annotations

import datetime as _dt
import json
import math
import re
import sys
from pathlib import Path
from urllib.parse import quote, unquote

FORMAT = "brain-graph-jsonld"
V = 1
PREFIXES = {
    "brain": "urn:brain:",               # the vocabulary: local, never a public address
    "node": "urn:brain:node:",           # the ids
    "prop": "urn:brain:prop:",           # the props
    "schema": "https://schema.org/",
    "skos": "http://www.w3.org/2004/02/skos/core#",
    "prov": "http://www.w3.org/ns/prov#",
}
# A node's fields beside its props, under their names; a field with no value is left out.
FIELDS = {"title": "schema:name", "status": "brain:status", "level": "brain:level", "anchor": "brain:anchor",
          "repo": "brain:repo"}
ALIASES = "aliases"                      # research_graph.aliases.KEY: a node's other names, skos:altLabel
# The standard class a node type also takes, where it means the same thing: schema.org for what is written
# (documents, sources), PROV-O for decisions (entities) and what produced them (activities).
TYPE_CLASSES = {
    "Spec": "schema:CreativeWork", "Doc": "schema:CreativeWork", "Paper": "schema:CreativeWork",
    "Runbook": "schema:CreativeWork",
    "ADR": "prov:Entity", "DDR": "prov:Entity", "SDR": "prov:Entity", "Verdict": "prov:Entity",
    "Session": "prov:Activity", "Action": "prov:Activity", "Run": "prov:Activity",
}
# The standard property an edge type is, one for one (two types never share an IRI); any other is brain:<type>.
# broader: the scope tree's and the tags' parent, once a store holds them.
EDGE_IRIS = {"produced_by": "prov:wasGeneratedBy", "broader": "skos:broader"}
HEADER = "brain:GraphExport"
CEILINGS = ("public", "private")         # what --ceiling may ask: never above private
DEFAULT_CEILING = "private"
_TERM = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_RESERVED = set(PREFIXES) | set(FIELDS) | {ALIASES}
_ID_SAFE = "-._~:/@!$&'()*+,;="          # kept as they are in an id's IRI; the rest percent-encoded


class ExportError(Exception):
    """A store that does not load, a selection that names nothing, a document this engine cannot read (exit 1)."""


class Refused(ExportError):
    """A store above the export's class ceiling (exit 2)."""


# --- the store's class --------------------------------------------------------------------------------------------

def _rank(cls: str) -> int:
    from . import classes
    return classes.RANK["confidential"] if cls.startswith(classes.TENANT) else classes.RANK[cls]


def _strictest(stores):
    """The declared store of the strictest class among ``stores`` (None left out), the first of equal ones; None for
    none."""
    best = None
    for s in stores:
        if s is not None and (best is None or _rank(s.cls) > _rank(best.cls)):
            best = s
    return best


def _in_main_checkout(p: Path) -> Path | None:
    """The same folder as ``p`` (resolved) in the main checkout, when ``p`` is in a linked git worktree; else None."""
    from . import paths
    top = paths.worktree_top(p)
    main = paths.linked_main(top)
    return None if main is None else main / p.relative_to(top)


def store_files(store: Path) -> list[Path]:
    """The files a load reads: schema.yaml, edges.yaml, nodes/*.yaml, edges/*.yaml."""
    out = [store / "schema.yaml", store / "edges.yaml"]
    for sub in ("nodes", "edges"):
        out += sorted((store / sub).glob("*.yaml")) if (store / sub).is_dir() else []
    return [f for f in out if f.is_file()]


class Declared:
    """config.json's declared stores (``classes.stores``) ready to class many files: each machine path expanded and
    resolved once, here, and each folder once, at its first file (a store's thousands of files share a few folders;
    Path.resolve is a system call per component on Windows)."""

    def __init__(self, cfg):
        from . import classes
        self.stores, _ = classes.stores(cfg)
        self.root = Path(cfg.root).resolve()
        self.machine: dict[Path, object] = {}   # a machine path -> its store (of two stores of one path, the first)
        for base, s in classes.machine_bases(self.stores):
            self.machine.setdefault(base, s)
        from . import paths
        top = paths.worktree_top(self.root)   # config.json read in a linked worktree: its twin paths in the main one
        self._config_wt = (top, paths.linked_main(top)) if top is not None else (None, None)
        self._folders: dict[Path, list[tuple[Path, str | None, object, bool]]] = {}

    def _twins(self, own: Path) -> list[Path]:
        """The same folder as ``own`` in the other checkouts of its repo that this config classes: in the main
        checkout when ``own`` is in a linked worktree, in the config's worktree when the config is read in a linked
        worktree and ``own`` is in that worktree's main checkout (a store brain.projects.seen_from still reads there)."""
        out = []
        same = _in_main_checkout(own)
        if same is not None:
            out.append(same)
        top, main = self._config_wt
        base = same if same is not None else own   # another worktree's file: through the main checkout first
        if main is not None and not own.is_relative_to(self.root) and base.is_relative_to(main):
            twin = top / base.relative_to(main)
            if twin != own:
                out.append(twin)
        return out

    def _folder(self, d: Path) -> list[tuple[Path, str | None, object, bool]]:
        """The places of ``d``, each (resolved, its path in the config's repo or None outside it, the machine store
        that holds it, whether a place no store declares counts): ``d`` itself, which always counts, then its twins in
        the other checkouts of its repo (:meth:`_twins`): the worktree may sit beside the checkout or inside it
        (``<repo>/.claude/worktrees/<name>``, where its own path matches no glob). A twin in the config's repo counts
        like ``d``; one outside it counts only by a machine path that holds it (``~/...``). :meth:`store_of` classes a
        file at each place and keeps the strictest, so an export from a worktree, and the stores
        brain.projects.seen_from reads there, never fall below the class of the same file in another checkout, nor
        below private by default."""
        if d not in self._folders:
            own = d.resolve()
            self._folders[d] = [(p, p.relative_to(self.root).as_posix() if p.is_relative_to(self.root) else None,
                                 next((self.machine[x] for x in (p, *p.parents) if x in self.machine), None),
                                 p == own or p.is_relative_to(self.root))
                                for p in (own, *self._twins(own))]
        return self._folders[d]

    def store_of(self, f: Path):
        """(the file's label, the declared store that classes it or None): the first store whose glob matches its
        path in the config's repo, or the store of the deepest machine path that holds it ($BRAIN_HOME/..., ~/...),
        in or out of the repo, the stricter of the two. A file is classed so at its own place and at its twins in the
        other checkouts of its repo (:meth:`_folder`), the strictest kept, a place no store declares counting as
        private: None (private by default) when that is the strictest."""
        from . import classes
        if f.is_symlink():   # a link is classed where its file is
            f = f.resolve()
        found, labels = [], []
        for folder, inside, held, counts in self._folder(f.parent):
            p = folder / f.name
            rel = "" if inside is None else f.name if inside == "." else f"{inside}/{f.name}"
            s = classes.store_of(self.stores, rel, p.parents[rel.count("/")]) if rel and self.stores else None
            m = self.machine.get(p, held)   # a machine path that is the file itself is deeper than any folder's
            c = _strictest([s, m])
            if c is None and not counts:   # a twin outside the config's repo that no machine path holds
                continue
            found.append(c)
            labels.append(rel or p.as_posix())
        best = _strictest(found)
        if best is not None and None in found and _rank(best.cls) < _rank("private"):
            best = None   # an undeclared place is private: never let a lower class through
        return labels[found.index(best)], best   # the place that decides (the first undeclared one for None)


def store_class(cfg, store: Path, project: str) -> tuple[str, str]:
    """(the store's class, why): the strictest of its files' (config.json ``classes.stores``: the first store whose
    glob matches, or the store declared by the deepest machine path that holds the file, $BRAIN_HOME/... or ~/...,
    expanded, the stricter of the two; a file no store classes is private) and of the project's floor along
    the scope tree (brain.classes.floor). A floor that cannot be read raises :class:`Refused`: the ceiling fails
    closed."""
    from . import classes
    declared = Declared(cfg)
    best, why = "private", "it holds no file: private by default"
    first = True
    for f in store_files(store):
        label, s = declared.store_of(f)
        cls = s.cls if s is not None else "private"
        if first or _rank(cls) > _rank(best):
            best = cls
            why = (f"its file {label} is in the store {s.name} ({s.cls})" if s is not None
                   else f"its file {label} is in no declared store: private by default")
        first = False
    try:
        fl, node = classes.floor(cfg, project) if project else ("", "")
    except Exception as exc:   # noqa: BLE001 - the scope tree unread: refuse rather than guess (fail closed)
        raise Refused(f"the class floor of project {project} cannot be read ({exc}): the store is not exported") \
            from None
    if fl and _rank(fl) > _rank(best):
        best, why = fl, f"its project {project} is under the floor {fl} that scope {node} sets"
    return best, why


def refusal(cls: str, why: str, ceiling: str = DEFAULT_CEILING) -> str:
    """'' when a store of ``cls`` may be exported under ``ceiling``, else the refusal's message."""
    if ceiling not in CEILINGS:
        return f"--ceiling {ceiling!r} is not one of {', '.join(CEILINGS)} (an export never goes above private)"
    if _rank(cls) <= _rank(ceiling):
        return ""
    return (f"the store is {cls} ({why}), above the export's ceiling {ceiling}: never exported"
            + ("" if ceiling == "private" else " (--ceiling private allows a private store)"))


# --- values and keys -----------------------------------------------------------------------------------------------

def plain(value):
    """A value as JSON holds it: a date or a time as its ISO text, a mapping's keys as text, a number JSON cannot hold
    (nan, inf) as its text, a set sorted; the rest as it is."""
    if isinstance(value, (_dt.date, _dt.datetime, _dt.time)):
        return value.isoformat()
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [plain(v) for v in (sorted(value, key=str) if isinstance(value, set) else value)]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _literal(value) -> bool:
    return isinstance(value, (str, int, float, bool))


def node_iri(nid) -> str:
    """``node:<id>``, the id percent-encoded where an IRI cannot hold a character as it is (a space, ``#``, ``%``)."""
    return "node:" + quote(str(nid), safe=_ID_SAFE)


def id_of(iri: str) -> str:
    """The id a ``node:`` compact IRI (or its expansion) names."""
    for pre in ("node:", PREFIXES["node"]):
        if isinstance(iri, str) and iri.startswith(pre):
            return unquote(iri[len(pre):])
    raise ExportError(f"{iri!r} is not a node of a {FORMAT} document")


def prop_key(key) -> str:
    """A prop's key on its node: ``prop:<key>``, percent-encoded (``prop:priority``, ``prop:a%20b``)."""
    return "prop:" + quote(str(key), safe="")


def edge_key(etype: str) -> str:
    """An edge type's key on its source: the type itself (a term of the context) unless it is not a plain term or
    names a field, ``aliases`` or a prefix: then the compact IRI ``brain:edge:<type>``, percent-encoded."""
    if _TERM.match(etype) and etype not in _RESERVED:
        return etype
    return "brain:edge:" + quote(etype, safe="")


def _etype_of(k: str) -> str:
    return unquote(k[len("brain:edge:"):]) if k.startswith("brain:edge:") else k


def _is_aliases(value) -> bool:
    return isinstance(value, list) and all(isinstance(a, str) for a in value)


# --- the selection -------------------------------------------------------------------------------------------------

def own_nodes(g) -> list[str]:
    """The store's own nodes (another store's, which an edge names, left out)."""
    from research_graph.model import FOREIGN
    return sorted((n for n, a in g.nodes(data=True) if not a.get(FOREIGN) and not a.get("overlay")), key=str)


def words(terms: list[str] | None) -> list[str]:
    """The selection's terms, each ``--select`` value split at its commas."""
    return [w.strip() for t in terms or [] for w in str(t).split(",") if w.strip()]


def select(g, terms: list[str] | None, hops: int = 0) -> list[str]:
    """The own nodes ``terms`` name (an id, an alias of one, or ``type:<Type>``; :func:`words`), then those within
    ``hops`` edges of them, either way, the store's own only. No term: every own node. A term that names nothing
    raises :class:`ExportError`."""
    from research_graph import aliases
    own = own_nodes(g)
    asked = words(terms)
    if not asked:
        return own
    mine = set(own)
    chosen: set[str] = set()
    index = None
    for w in asked:
        if w.startswith("type:"):
            t = w[len("type:"):]
            found = {n for n in own if g.nodes[n].get("type") == t}
            if not found:
                raise ExportError(f"--select {w}: the store holds no node of type {t!r}")
            chosen |= found
            continue
        if w in mine:
            chosen.add(w)
            continue
        index = aliases.holders(g) if index is None else index
        nid = aliases.answering(g, w, index)
        if nid is None:
            raise ExportError(f"--select {w}: no node of the store has this id or alias")
        print(f"brain: {aliases.notice(w, nid, 'selected as')}", file=sys.stderr)
        chosen.add(nid)
    ring = set(chosen)
    for _ in range(max(0, int(hops))):
        nxt: set[str] = set()
        for n in ring:
            nxt |= set(g.successors(n)) | set(g.predecessors(n))
        ring = (nxt & mine) - chosen
        if not ring:
            break
        chosen |= ring
    return sorted(chosen, key=str)


# --- the document --------------------------------------------------------------------------------------------------

def raw_edges(store: Path) -> list[dict]:
    """Every edge the store's files hold, in file order (edges.yaml, then edges/*.yaml): the loaded DiGraph keeps one
    edge per node pair, a document keeps them all."""
    from research_graph import yamlio
    out: list[dict] = []
    files = [store / "edges.yaml"] + (sorted((store / "edges").glob("*.yaml")) if (store / "edges").is_dir() else [])
    for f in files:
        if f.is_file():
            data = yamlio.load(f) or []
            out += [e for e in data if isinstance(e, dict)] if isinstance(data, list) else []
    return out


def context(edge_types) -> dict:
    """The document's ``@context``: the prefixes, the fields, ``aliases``, then each edge type the document holds as
    a term (its standard IRI when :data:`EDGE_IRIS` has one, else ``brain:<type>``)."""
    ctx: dict = {"@version": 1.1, **PREFIXES, **FIELDS, ALIASES: {"@id": "skos:altLabel", "@container": "@set"}}
    for t in sorted(edge_types):
        if edge_key(t) == t:
            ctx[t] = {"@id": EDGE_IRIS.get(t, f"brain:{t}"), "@type": "@id"}
    return ctx


def _node_object(nid, a: dict) -> dict:
    t = a.get("type")
    obj: dict = {"@id": node_iri(nid), "@type": [f"brain:{t}"] + ([TYPE_CLASSES[t]] if t in TYPE_CLASSES else [])}
    for f in FIELDS:
        v = plain(a.get(f))
        if v not in (None, ""):
            obj[f] = v if _literal(v) else {"@value": v, "@type": "@json"}
    props = plain(dict(a.get("props") or {}))
    if _is_aliases(props.get(ALIASES)):
        obj[ALIASES] = props.pop(ALIASES)
    for k in sorted(props, key=str):
        v = props[k]
        obj[prop_key(k)] = v if _literal(v) else {"@value": v, "@type": "@json"}
    return obj


def _edges_of(by_type: dict[str, list[str]]) -> dict:
    out = {}
    for t in sorted(by_type):
        targets = sorted(set(by_type[t]), key=str)
        k = edge_key(t)
        out[k] = [node_iri(d) for d in targets] if k == t else [{"@id": node_iri(d)} for d in targets]
    return out


def document(g, store: Path, *, select_terms: list[str] | None = None, hops: int = 0, header: dict | None = None
             ) -> tuple[dict, int]:
    """(the JSON-LD document of the store's graph ``g``, loaded from ``store``; the number of edges whose props it
    left out). ``select_terms`` and ``hops``: :func:`select`. ``header``: more of the header (engine, project, store,
    class), each as ``brain:<key>``."""
    from research_graph.model import FOREIGN
    chosen = select(g, select_terms, hops)
    kept = set(chosen)
    seen: set[tuple[str, str, str]] = set()
    by_source: dict[str, dict[str, list[str]]] = {}
    with_props: set[tuple[str, str, str]] = set()
    for e in raw_edges(store):
        s, d, t = e.get("from"), e.get("to"), e.get("type")
        if not isinstance(t, str) or s not in g or d not in g:
            continue   # a premise whose end is gone: set aside by the load, refused by check
        own_source = not g.nodes[s].get(FOREIGN)
        if (own_source and s not in kept) or (not own_source and d not in kept):
            continue   # an edge travels with its source; another store's source, with its target in the document
        if e.get("props"):   # a copy of an edge listed twice may carry them
            with_props.add((s, t, d))
        if (s, t, d) in seen:
            continue
        seen.add((s, t, d))
        by_source.setdefault(s, {}).setdefault(t, []).append(d)
    left_out = len(with_props)
    asked = words(select_terms)
    head = {"@id": "_:export", "@type": HEADER, "brain:format": FORMAT, "brain:v": V,
            **{f"brain:{k}": v for k, v in (header or {}).items() if v not in (None, "")},
            "brain:select": {"@value": asked, "@type": "@json"}, "brain:hops": int(hops) if asked else 0,
            "brain:nodes": len(chosen), "brain:edges": len(seen), "brain:edge_props_left_out": left_out}
    graph = [head]
    for nid in chosen:
        graph.append({**_node_object(nid, g.nodes[nid]), **_edges_of(by_source.pop(nid, {}))})
    for s in sorted(by_source, key=str):   # another store's node, as the source of an edge of this store
        graph.append({"@id": node_iri(s), **_edges_of(by_source[s])})
    return {"@context": context({t for _, t, _ in seen}), "@graph": graph}, left_out


def dumps(doc: dict) -> str:
    """The document's text: UTF-8 JSON, two spaces of indent, a final newline; the same graph, the same text."""
    return json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


# --- reading it back -----------------------------------------------------------------------------------------------

def _value(v):
    return v["@value"] if isinstance(v, dict) and v.get("@type") == "@json" and "@value" in v else v


def read(doc: dict) -> tuple[dict, dict[str, dict], list[tuple[str, str, str]]]:
    """(the header, {id: {type, title, status, level, anchor, repo, props}}, [(source, type, target)]) of a document
    of this format: the round trip. A document of another format, or of a higher ``v``, raises :class:`ExportError`
    (a reader never guesses a newer shape)."""
    graph = doc.get("@graph") if isinstance(doc, dict) else None
    if not isinstance(graph, list) or not graph or not isinstance(graph[0], dict):
        raise ExportError(f"not a {FORMAT} document: no @graph")
    head = graph[0]
    if head.get("@type") != HEADER or head.get("brain:format") != FORMAT:
        raise ExportError(f"not a {FORMAT} document: its first object is not its header")
    v = head.get("brain:v")
    if not isinstance(v, int) or isinstance(v, bool) or v > V:
        raise ExportError(f"{FORMAT} v {v!r}: this engine reads v {V} and before")
    nodes: dict[str, dict] = {}
    edges: list[tuple[str, str, str]] = []
    for obj in graph[1:]:
        nid = id_of(obj.get("@id"))
        types = obj.get("@type") or []
        types = [types] if isinstance(types, str) else types   # a processor's compaction writes one type as a text
        props: dict = {}
        for k, val in obj.items():
            if k in ("@id", "@type") or k in FIELDS:
                continue
            if k == ALIASES:
                props[ALIASES] = val
            elif k.startswith("prop:"):
                props[unquote(k[len("prop:"):])] = _value(val)
            else:
                edges += [(nid, _etype_of(k), id_of(x["@id"] if isinstance(x, dict) else x)) for x in val]
        if types:
            nodes[nid] = {"type": types[0][len("brain:"):], **{f: _value(obj.get(f)) for f in FIELDS},
                          "props": props}
    return head, nodes, edges
