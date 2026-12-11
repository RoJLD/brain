"""``brain graphs search WORDS [--layer L] [--project P | --all] [--confidential] [--json]``: one local full-text
search over every graph layer of the stores ``brain graphs`` lists (wi-brain-graphs-search; spec decision premises
§8.4, PREM-8, option A; docs/graphs.md, « Searching the graphs »).

The index is one SQLite file under ``<BRAIN_HOME>/cache/graphs-search/`` (derived, sealed with the cache, rebuilt at
will): one row per node of each store and overlay of the projects in scope, with its id, type, layer (the store's own
``schema.yaml`` ``layers:``, else the catalogue's, as brain.graphs counts them), title and the text of its props. A
store's rows are replaced, in one transaction, only when its files changed (``schema.yaml`` and ``nodes/*.yaml``: their
names, sizes and modification times, with the store's class and the index's own version, make its stamp); a call on
unchanged stores reads the index as it is. A store gone from the disk loses its rows at the next call.

**Store classes** (spec §8.4, SB-6): the index is local and never leaves the machine; a store whose class
(brain.jsonld ``store_class``: config.json ``classes.stores`` and the project's floor) is ``sealed`` or stricter is
never indexed, and its rows are dropped when it becomes so; a ``confidential`` (or tenant) store is indexed but
searched only with ``--confidential``, as ``brain notes find`` does; a store whose class cannot be read is left out
(fail closed). Each one left out is named in ``skipped`` with why.

**Ranking**: SQLite FTS5 with ``bm25`` (the id weighs most, then the title, the type and the props' text), every word
of the query as a prefix. Where the interpreter's SQLite lacks FTS5 the index is a plain table in its own file and the
search a plain scan (each word a substring, a simple score: the id, then the title, then the rest), said once per
call: the JSON's ``notice``, the text's first line on stderr.

The ``--json`` keys are a public contract (``v`` 1, keys only added; the ``graphs-search`` entry of brain.contracts):
``v, query, scope, engine, notice, hits, stores, skipped``; each hit ``id, type, layer, store, project, title,
snippet, score, open``; each store ``project, store, class, nodes, rebuilt``; each skipped store ``project, store,
class, why``. ``engine`` is ``fts5`` or ``scan``; ``score`` is larger for a better hit (the negated bm25 under fts5).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from research_graph import layers as rg_layers

from . import classes, graphs, paths, projects

V = 1
INDEX_V = 1   # the index's own shape: a change of it rebuilds every store's rows
DIR = "graphs-search"   # under <BRAIN_HOME>/cache
ENGINES = ("fts5", "scan")
LIMIT = 20
NEVER = "sealed"   # this class and the stricter ones are never indexed
WEIGHTS = {"id": 4.0, "type": 1.0, "title": 3.0, "body": 1.0}   # bm25's column weights
SNIPPET_TOKENS = 12
SCAN_CONTEXT = 40   # the scan's snippet: characters each side of the first word found
NO_LAYER = ("-", "(no layer)", "none")   # what --layer takes for the nodes no layer holds
NOTICE = ("FTS5 is missing in this Python's sqlite3: a plain scan (each word a substring, no bm25 rank); "
          "an interpreter whose SQLite has FTS5 ranks the hits")
KEYS = {"document": ("v", "query", "scope", "engine", "notice", "hits", "stores", "skipped"),
        "hit": ("id", "type", "layer", "store", "project", "title", "snippet", "score", "open"),
        "store": ("project", "store", "class", "nodes", "rebuilt"),
        "skipped": ("project", "store", "class", "why")}


class SearchError(ValueError):
    """A query that cannot run (no word in it)."""


# --- the engine and the index file ----------------------------------------------------------------------------------

def fts5_available() -> bool:
    """Whether this interpreter's SQLite has FTS5."""
    con = sqlite3.connect(":memory:")
    try:
        con.execute("CREATE VIRTUAL TABLE t USING fts5(a)")
        return True
    except sqlite3.OperationalError:
        return False
    finally:
        con.close()


def index_path(engine: str) -> Path:
    """The index of ``engine`` (``fts5`` or ``scan``: one file each, never one read by the other)."""
    return paths.brain_home() / "cache" / DIR / f"index-{engine}.sqlite"


def _create(con: sqlite3.Connection, engine: str) -> None:
    con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    con.execute("CREATE TABLE stores (key TEXT PRIMARY KEY, project TEXT, label TEXT, cls TEXT, stamp TEXT, "
                "nodes INTEGER)")
    if engine == "fts5":
        con.execute("CREATE VIRTUAL TABLE nodes USING fts5(store UNINDEXED, layer UNINDEXED, id, type, title, body, "
                    "tokenize='unicode61')")
    else:
        con.execute("CREATE TABLE nodes (store TEXT, layer TEXT, id TEXT, type TEXT, title TEXT, body TEXT)")
        con.execute("CREATE INDEX nodes_store ON nodes (store)")
    con.execute("INSERT INTO meta VALUES ('v', ?), ('engine', ?)", (str(INDEX_V), engine))
    con.commit()


def _sound(path: Path, engine: str) -> bool:
    """The index at ``path`` is one this engine wrote, of this shape."""
    if not path.is_file():
        return False
    try:
        con = sqlite3.connect(path, timeout=30)
        try:
            got = dict(con.execute("SELECT key, value FROM meta").fetchall())
            con.execute("SELECT count(*) FROM nodes").fetchone()   # an fts5 table SQLite cannot open raises here
        finally:
            con.close()
    except sqlite3.DatabaseError:
        return False
    return got.get("v") == str(INDEX_V) and got.get("engine") == engine


def connect(engine: str) -> sqlite3.Connection:
    """The index of ``engine``, made first when it is missing, of another shape or unreadable: an empty one written to
    a temporary file of this process, then renamed over it (never a half-made file another call opens)."""
    path = index_path(engine)
    if not _sound(path, engine):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        tmp.unlink(missing_ok=True)
        con = sqlite3.connect(tmp)
        try:
            _create(con, engine)
        finally:
            con.close()
        os.replace(tmp, path)
    return sqlite3.connect(path, timeout=30)


# --- the stores in scope ----------------------------------------------------------------------------------------------

@dataclass
class Store:
    """A store of the scope: its key in the index (its resolved path), project, label (as brain graphs shows it),
    class and why, and whether it is a store at all."""
    key: str
    path: Path
    project: str
    label: str
    cls: str = "private"
    why: str = ""
    error: str = ""


def _class(cfg, store: Path, project: str) -> tuple[str, str]:
    """(the store's class, why); ``sealed`` when it cannot be read: the index fails closed."""
    from . import jsonld
    try:
        return jsonld.store_class(cfg, store, project)
    except Exception as exc:   # a floor or a config that cannot be read, whatever it raises: never index the store
        return NEVER, f"its class cannot be read, {graphs._one(exc)}: the index fails closed"


def _rank(cls: str) -> int:
    return classes.RANK["confidential"] if cls.startswith(classes.TENANT) else classes.RANK.get(cls, len(classes.RANK))


def scope_stores(root: Path, scope: list[projects.Project]) -> list[Store]:
    """Each store and overlay of the projects in ``scope``, once each (two projects that share a store: the first),
    with its class."""
    from . import config
    try:
        cfg = config.load(root)
    except Exception as exc:   # no config, whatever it raises: every store's class is unknown, so none is indexed
        cfg, failed = None, graphs._one(exc)
    else:
        failed = ""
    out, seen = [], set()
    for p in scope:
        for path in [*projects.stores_of(p), *p.overlays]:
            path = Path(path)
            key = str(path.resolve())
            if key in seen:
                continue
            seen.add(key)
            s = Store(key, path, p.name, graphs._rel(path, p.root))
            if not (path / "schema.yaml").is_file() or not (path / "nodes").is_dir():
                s.error = graphs.NOT_A_STORE
            elif cfg is None:
                s.cls, s.why = NEVER, f"config.json cannot be read, {failed}: the index fails closed"
            else:
                s.cls, s.why = _class(cfg, path, p.name)
            out.append(s)
    return out


# --- a store's rows ---------------------------------------------------------------------------------------------------

def _node_files(store: Path) -> list[Path]:
    return sorted((store / "nodes").glob("*.yaml"))


def stamp(store: Store) -> str:
    """What says a store changed: the index's version, the store's class, and the name, size and modification time of
    its schema.yaml and node files."""
    files = [store.path / "schema.yaml", *_node_files(store.path)]
    seen = []
    for f in files:
        try:
            st = f.stat()
        except OSError:
            continue
        seen.append([f.name, st.st_size, st.st_mtime_ns])
    return hashlib.sha256(json.dumps([INDEX_V, store.cls, seen]).encode("utf-8")).hexdigest()


def text(value) -> str:
    """A prop's searchable words: its strings, those of its lists and mappings (their values), never a number or a
    flag."""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return " ".join(filter(None, (text(v) for v in value.values())))
    if isinstance(value, (list, tuple)):
        return " ".join(filter(None, (text(v) for v in value)))
    return ""


SKIP_FIELDS = frozenset({"id", "type", "title"})


def rows(store: Path) -> list[tuple[str, str, str, str, str]]:
    """Each node of the store as ``(layer, id, type, title, body)``: its layer as brain.graphs counts it ('' when no
    layer holds its type), the body the text of its other fields and props. A file that does not parse is left out
    (brain check says why)."""
    schema, _ = graphs._schema(store)
    by_type = graphs._type_layers(schema, rg_layers.catalogue())
    out = []
    for nf in _node_files(store):
        for n in graphs._yaml_list(nf) or []:
            nid = str(n.get("id") or "")
            if not nid:
                continue
            ntype = str(n.get("type") or "")
            title = str(n.get("title") or n.get("name") or "")
            body = " ".join(filter(None, (text(v) for k, v in n.items() if k not in SKIP_FIELDS)))
            out.append((by_type.get(ntype) or "", nid, ntype, title, " ".join(body.split())))
    return out


def refresh(con: sqlite3.Connection, stores: list[Store]) -> dict[str, bool]:
    """The index brought up to the stores: each indexable store whose stamp changed has its rows replaced in one
    transaction; a store of ``NEVER`` or stricter, or no store at all, loses its rows; a store gone from the disk
    too. Returns {key: rebuilt} for the indexable stores."""
    known = dict(con.execute("SELECT key, stamp FROM stores").fetchall())
    rebuilt: dict[str, bool] = {}
    for s in stores:
        if s.error or _rank(s.cls) >= classes.RANK[NEVER]:
            if s.key in known:
                _drop(con, s.key)
            continue
        now = stamp(s)
        if known.get(s.key) == now:
            rebuilt[s.key] = False
            continue
        got = rows(s.path)
        with con:
            con.execute("DELETE FROM nodes WHERE store = ?", (s.key,))
            con.executemany("INSERT INTO nodes (store, layer, id, type, title, body) VALUES (?, ?, ?, ?, ?, ?)",
                            [(s.key, *r) for r in got])
            con.execute("INSERT OR REPLACE INTO stores VALUES (?, ?, ?, ?, ?, ?)",
                        (s.key, s.project, s.label, s.cls, now, len(got)))
        rebuilt[s.key] = True
    for key in set(known) - {s.key for s in stores}:
        if not Path(key).is_dir():
            _drop(con, key)
    return rebuilt


def _drop(con: sqlite3.Connection, key: str) -> None:
    with con:
        con.execute("DELETE FROM nodes WHERE store = ?", (key,))
        con.execute("DELETE FROM stores WHERE key = ?", (key,))


# --- the query --------------------------------------------------------------------------------------------------------

def terms(words: str) -> list[str]:
    return re.findall(r"\w+", words or "")


def _layer_value(layer: str | None) -> str | None:
    if layer is None:
        return None
    return "" if layer.strip().lower() in NO_LAYER else layer.strip()


def _fts_rows(con, keys: list[str], ts: list[str], layer: str | None, limit: int) -> list[tuple]:
    match = " ".join('"' + t.replace('"', '""') + '"*' for t in ts)
    w = WEIGHTS
    where = [f"nodes.store IN ({','.join('?' * len(keys))})"] + (["nodes.layer = ?"] if layer is not None else [])
    sql = (f"SELECT nodes.store, nodes.layer, nodes.id, nodes.type, nodes.title, "
           f"snippet(nodes, -1, '[', ']', '...', {SNIPPET_TOKENS}), "
           f"bm25(nodes, 0, 0, {w['id']}, {w['type']}, {w['title']}, {w['body']}) AS r "
           f"FROM nodes WHERE nodes MATCH ? AND {' AND '.join(where)} ORDER BY r, nodes.id LIMIT ?")
    got = con.execute(sql, [match, *keys, *([layer] if layer is not None else []), limit]).fetchall()
    return [(st, la, i, ty, ti, " ".join(sn.split()), round(-r, 4)) for st, la, i, ty, ti, sn, r in got]


def _like(term: str) -> str:
    return "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _scan_snippet(title: str, body: str, ts: list[str]) -> str:
    for source in (body, title):
        low = source.lower()
        at = min((low.find(t.lower()) for t in ts if t.lower() in low), default=-1)
        if at >= 0:
            start, end = max(0, at - SCAN_CONTEXT), min(len(source), at + SCAN_CONTEXT)
            part = source[start:end]
            for t in ts:
                part = re.sub(f"({re.escape(t)})", r"[\1]", part, flags=re.IGNORECASE)
            return ("..." if start else "") + part + ("..." if end < len(source) else "")
    return body[:2 * SCAN_CONTEXT]


def _scan_score(nid: str, ntype: str, title: str, body: str, ts: list[str]) -> float:
    score = 0.0
    for t in (t.lower() for t in ts):
        for field, weight in ((nid, WEIGHTS["id"]), (title, WEIGHTS["title"]), (ntype, WEIGHTS["type"]),
                              (body, WEIGHTS["body"])):
            if t in field.lower():
                score += weight
    return score


def _scan_rows(con, keys: list[str], ts: list[str], layer: str | None, limit: int) -> list[tuple]:
    like = " AND ".join("(id || ' ' || type || ' ' || title || ' ' || body) LIKE ? ESCAPE '\\'" for _ in ts)
    where = [f"store IN ({','.join('?' * len(keys))})", like] + (["layer = ?"] if layer is not None else [])
    got = con.execute(f"SELECT store, layer, id, type, title, body FROM nodes WHERE {' AND '.join(where)}",
                      [*keys, *(_like(t) for t in ts), *([layer] if layer is not None else [])]).fetchall()
    scored = [(st, la, i, ty, ti, _scan_snippet(ti, bo, ts), _scan_score(i, ty, ti, bo, ts))
              for st, la, i, ty, ti, bo in got]
    return sorted(scored, key=lambda r: (-r[6], r[2]))[:limit]


def open_command(store: Path, nid: str) -> str:
    """The command that shows a node: its props and its links both ways (research_graph item)."""
    return f"research_graph --store {shlex.quote(store.resolve().as_posix())} item {shlex.quote(nid)}"


def left_out(s: Store, confidential: bool) -> dict | None:
    """Why the search leaves ``s`` out (``skipped``'s entry), None when it searches it."""
    if s.error:
        return {"project": s.project, "store": s.label, "class": None, "why": s.error}
    if _rank(s.cls) >= classes.RANK[NEVER]:
        why = f"{s.cls}: never indexed ({s.why})"
    elif _rank(s.cls) >= classes.RANK["confidential"] and not confidential:
        why = f"{s.cls}: indexed on this machine, searched only with --confidential ({s.why})"
    else:
        return None
    return {"project": s.project, "store": s.label, "class": s.cls, "why": why}


def search(root: Path, scope: list[projects.Project], words: str, *, every: bool = False, layer: str | None = None,
           confidential: bool = False, limit: int = LIMIT, engine: str | None = None) -> dict:
    """The hits for ``words`` in the stores of ``scope`` (``every``: the scope is --all), the index refreshed first for
    the stores that changed. Raises :class:`SearchError` when ``words`` holds no word."""
    ts = terms(words)
    if not ts:
        raise SearchError("brain graphs search: no word to search (letters or digits)")
    engine = engine or ("fts5" if fts5_available() else "scan")
    stores = scope_stores(root, scope)
    by_key = {s.key: s for s in stores}
    con = connect(engine)
    try:
        rebuilt = refresh(con, stores)
        counts = dict(con.execute("SELECT key, nodes FROM stores").fetchall())
        searched = [k for k in rebuilt if left_out(by_key[k], confidential) is None]
        found = _query(con, engine, searched, ts, _layer_value(layer), limit)
    finally:
        con.close()
    doc = {"v": V, "query": " ".join(ts), "scope": "all" if every else "project", "engine": engine,
           "notice": NOTICE if engine == "scan" else ""}
    return {**doc, "hits": [_hit(by_key[row[0]], row) for row in found],
            "stores": [{"project": by_key[k].project, "store": by_key[k].label, "class": by_key[k].cls,
                        "nodes": counts.get(k, 0), "rebuilt": rebuilt[k]} for k in rebuilt],
            "skipped": [x for x in (left_out(s, confidential) for s in stores) if x]}


def _query(con: sqlite3.Connection, engine: str, keys: list[str], ts: list[str], layer: str | None,
           limit: int) -> list[tuple]:
    """The rows that match, best first: ``(store, layer, id, type, title, snippet, score)``."""
    if not keys:
        return []
    return (_fts_rows if engine == "fts5" else _scan_rows)(con, keys, ts, layer, limit)


def _hit(s: Store, row: tuple) -> dict:
    _, layer, nid, ntype, title, snippet, score = row
    return {"id": nid, "type": ntype, "layer": layer or None, "store": s.label, "project": s.project, "title": title,
            "snippet": snippet, "score": score, "open": open_command(s.path, nid)}


# --- the text ---------------------------------------------------------------------------------------------------------

def lines(doc: dict) -> list[str]:
    """The hits as text, grouped by layer (the groups in the order of their best hit), each with its open command."""
    hits, many = doc["hits"], len({(h["project"], h["store"]) for h in doc["hits"]}) > 1 or doc["scope"] == "all"
    searched = len(doc["stores"])
    rank = "bm25" if doc["engine"] == "fts5" else "a plain scan"
    out = [f"{len(hits)} hit(s) for « {doc['query']} » in {searched} store(s) ({rank})"]
    groups: dict[str | None, list[dict]] = {}
    for h in hits:
        groups.setdefault(h["layer"], []).append(h)
    for name, group in groups.items():
        out.append(f"{name or '(no layer)'}: {len(group)}")
        for h in group:
            where = f" [{h['project']} {h['store']}]" if many else ""
            out.append(f"  {h['id']}  {h['type']}{where}  {graphs._one(h['title'])}")
            if h["snippet"] and h["snippet"] != h["title"]:
                out.append(f"      {graphs._one(h['snippet'])}")
            out.append(f"      {h['open']}")
    out += [f"left out: {s['project']} {s['store']}: {graphs._one(s['why'])}" for s in doc["skipped"]]
    if not hits and not searched:
        out.append("no store to search in this scope (brain graphs lists them)")
    return out
