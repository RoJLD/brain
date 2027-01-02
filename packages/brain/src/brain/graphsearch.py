"""``brain graphs search WORDS [--layer L] [--project P | --all] [--confidential] [--json]``: one local full-text
search over every graph layer of the stores ``brain graphs`` lists (wi-brain-graphs-search; spec decision premises
§8.4, PREM-8, option A; docs/graphs.md, « Searching the graphs »).

The index is one SQLite file under ``<BRAIN_HOME>/cache/graphs-search/`` (derived, sealed with the cache, rebuilt at
will): one row per node of each store and overlay of the projects in scope, with its id, type, layer (the store's own
``schema.yaml`` ``layers:``, else the catalogue's, as brain.graphs counts them), title and the text of its props. A
store's rows are replaced, in one transaction, only when its files changed (``schema.yaml`` and ``nodes/*.yaml``: their
names, sizes and modification times, with the store's class, the index's own version, the engine's version and the
layer catalogue, make its stamp); a call on unchanged stores reads the index as it is. A store gone from the disk loses
its rows at the next call. One search at a time opens the index, under its lock (brain.filelock), in WAL mode.

**Store classes** (spec §8.4, SB-6): the index is local and never leaves the machine; a store whose class
(brain.jsonld ``store_class``: config.json ``classes.stores`` and the project's floor, read for the project that reads
the store and for each project that owns it, the strictest kept) is ``sealed`` or stricter is never indexed, and its
rows are dropped when it becomes so, then scrubbed from the file (:func:`scrub`); a ``confidential`` (or tenant) store
is indexed but searched only with ``--confidential``, as ``brain notes find`` does; a store whose class cannot be read
is left out (fail closed). Each one left out is named in ``skipped`` with why; ``stores`` lists the ones searched.

**Ranking**: SQLite FTS5 with ``bm25`` (the id weighs most, then the title, the type and the props' text), every word
of the query as a prefix. Where the interpreter's SQLite lacks FTS5 the index is a plain table in its own file and the
search a plain scan (each word a substring, a simple score: the id, then the title, then the rest), said once per
call: the JSON's ``notice``, the text's first line on stderr.

The ``--json`` keys are a public contract (``v`` 1, keys only added; the ``graphs-search`` entry of brain.contracts):
``v, query, scope, engine, notice, hits, stores, skipped``; each hit ``id, type, layer, store, project, title,
snippet, score, open``; each store ``project, store, class, nodes, rebuilt``; each skipped store ``project, store,
class, why``. ``engine`` is ``fts5`` or ``scan`` (``meaning`` or ``words`` with ``--meaning``, brain.meaning); ``score`` is larger for a better hit (the negated bm25 under fts5).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shlex
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path

import yaml
from research_graph import layers as rg_layers

from . import __version__, classes, filelock, graphs, paths, projects, scopes

V = 1
INDEX_V = 1   # the index's own shape: a change of it rebuilds every store's rows
DIR = "graphs-search"   # under <BRAIN_HOME>/cache
ENGINES = ("fts5", "scan", "meaning", "words")   # the last two: brain graphs search --meaning (brain.meaning)
MEANING = "meaning"   # the index file of brain.meaning: whole texts, their passages and vectors, apart from this one's
LIMIT = 20
NEVER = "sealed"   # this class and the stricter ones are never indexed
WEIGHTS = {"id": 4.0, "type": 1.0, "title": 3.0, "body": 1.0}   # bm25's column weights
LOCK_TTL = 600.0   # the index's lock: a holder on this host keeps it while it runs (brain.filelock)
LOCK_WAIT = 120.0   # seconds a search waits for another one to finish with the index
SNIPPET_TOKENS = 12
SCAN_CONTEXT = 40   # the scan's snippet: characters each side of the first word found
NO_LAYER = ("-", "(no layer)", "none")   # what --layer takes for the nodes no layer holds
NOTICE = ("FTS5 is missing in this Python's sqlite3: a plain scan (each word a substring, no bm25 rank); "
          "an interpreter whose SQLite has FTS5 ranks the hits")
KEYS = {"document": ("v", "query", "scope", "engine", "notice", "hits", "stores", "skipped"),
        "hit": ("id", "type", "layer", "store", "project", "title", "snippet", "score", "open"),
        "store": ("project", "store", "class", "nodes", "rebuilt"),
        "skipped": ("project", "store", "class", "why")}


PERSONAL = ("of the personal sphere: left out of a search across projects (brain graphs search --all --personal, in the "
            "owner's own terminal)")


class SearchError(ValueError):
    """A query that cannot run (no word in it, or the index out of reach)."""


class Busy(SearchError):
    """Another search held the index longer than the wait: try again."""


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
    """The index of ``engine`` (``fts5``, ``scan``, or brain.meaning's ``meaning``: one file each, never one read by
    another)."""
    return paths.brain_home() / "cache" / DIR / f"index-{engine}.sqlite"


def _create(con: sqlite3.Connection, engine: str) -> None:
    con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    con.execute("CREATE TABLE stores (key TEXT PRIMARY KEY, project TEXT, label TEXT, cls TEXT, stamp TEXT, "
                "nodes INTEGER)")
    if engine == MEANING:
        from . import meaning
        meaning.create(con)
    elif engine == "fts5":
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
    except sqlite3.OperationalError as exc:
        if "locked" in str(exc):   # another call is writing it: a live index, never one to replace
            raise
        return False
    except sqlite3.DatabaseError:
        return False
    return got.get("v") == str(INDEX_V) and got.get("engine") == engine


def connect(engine: str) -> sqlite3.Connection:
    """The index of ``engine``, made first when it is missing, of another shape or unreadable: an empty one written to
    a temporary file of this process and thread, then renamed over it (never a half-made file another call opens).
    Called under the index's lock (:func:`opened`): no other connection is open on it, so the file and its WAL are
    replaced under no reader. The connection writes in WAL mode and overwrites what it deletes (``secure_delete``)."""
    path = index_path(engine)
    if not _sound(path, engine):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")
        tmp.unlink(missing_ok=True)
        con = sqlite3.connect(tmp)
        try:
            _create(con, engine)
        finally:
            con.close()
        for side in ("-wal", "-shm", "-journal"):   # the old file's own: never read with the new one
            path.with_name(path.name + side).unlink(missing_ok=True)
        os.replace(tmp, path)
    con = sqlite3.connect(path, timeout=30)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA secure_delete=ON")
    return con


@contextlib.contextmanager
def opened(engine: str, wait: float = LOCK_WAIT):
    """The index of ``engine`` open under its lock (brain.filelock, ``<BRAIN_HOME>/locks/graphs-search-<engine>.lock``):
    one search at a time reads and writes it, across processes and threads (a cockpit's worker beside a command).
    :class:`Busy` once ``wait`` seconds passed with another holder."""
    lock = filelock.Lock(f"graphs-search-{engine}", ttl=LOCK_TTL, what="brain graphs search's index")
    try:
        lock.acquire(wait=wait)
    except filelock.Held as exc:
        raise Busy(f"brain graphs search: its index is busy ({filelock.describe(exc.holder)}): "
                   "try again") from None
    except filelock.LockError as exc:
        raise SearchError(f"brain graphs search: {exc}") from None
    try:
        con = connect(engine)
        try:
            yield con
        finally:
            con.close()
    finally:
        lock.release()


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


class Unread(str):
    """The class of a store whose own cannot be read: :data:`NEVER`, so nothing of it is indexed or shown; but a search
    that does not read a store's index erases nothing of it for a class it did not read (brain.meaning ``sweep``)."""


def _class(cfg, store: Path, project: str) -> tuple[str, str]:
    """(the store's class, why); ``sealed`` when it cannot be read: the index fails closed."""
    from . import jsonld
    try:
        return jsonld.store_class(cfg, store, project)
    except Exception as exc:   # a floor or a config that cannot be read, whatever it raises: never index the store
        return Unread(NEVER), f"its class cannot be read, {graphs._one(exc)}: the index fails closed"


def _rank(cls: str) -> int:
    return classes.RANK["confidential"] if cls.startswith(classes.TENANT) else classes.RANK.get(cls, len(classes.RANK))


def owners(root: Path | None) -> dict[str, list[str]] | None:
    """Each registered store (its resolved path) -> the projects that list it as their own (an overlay is another
    project's store: its owner's floor applies to it). None when the registry cannot be read: an overlay's owner is
    then unknown, and the overlay is never indexed (:func:`classifier`)."""
    try:
        reg = projects.load(root)
    except (OSError, ValueError, yaml.YAMLError, SystemExit):   # unreadable, malformed or refused: owners unknown
        return None
    out: dict[str, list[str]] = {}
    for q in reg.values():
        for s in projects.stores_of(q):
            out.setdefault(str(Path(s).resolve()), []).append(q.name)
    return out


def classifier(root: Path | None):
    """``(store, project) -> (class, why)`` from config.json at ``root``: the strictest of the store's class read for
    ``project`` (the one that reads it) and for each project that owns it (an overlay's own project, by the registry);
    every store ``sealed`` when config.json cannot be read (no store is indexed then)."""
    from . import config
    try:
        cfg = config.load(root)
    except Exception as exc:   # no config, whatever it raises: every store's class is unknown, so none is indexed
        failed = graphs._one(exc)
        return lambda store, project, overlay=False: (Unread(NEVER), f"config.json cannot be read, {failed}: the "
                                                                     "index fails closed")
    own = owners(root)

    read: dict[tuple, tuple[str, str]] = {}   # asked once each: a search asks for its own index, then brain.meaning's

    def classify(store: Path, project: str, overlay: bool = False) -> tuple[str, str]:
        asked = (str(store), project, overlay)
        if asked not in read:
            read[asked] = strictest(store, project, overlay)
        return read[asked]

    def strictest(store: Path, project: str, overlay: bool) -> tuple[str, str]:
        if own is None and overlay:   # another project's store whose owner cannot be read: never indexed
            return Unread(NEVER), "owner unknown: the project registry cannot be read, so its own project's class is unknown"
        names = [project, *(n for n in (own or {}).get(str(Path(store).resolve()), []) if n != project)]
        best = ("", "")
        for name in names:
            cls, why = _class(cfg, store, name)
            read_one = isinstance(best[0], Unread) and not isinstance(cls, Unread) and _rank(cls) == _rank(best[0])
            if not best[0] or _rank(cls) > _rank(best[0]) or read_one:
                best = (cls, why if name == project else f"{why}; its own project {name}'s class")
        return best
    return classify


def scope_stores(root: Path, scope: list[projects.Project], classify=None) -> list[Store]:
    """Each store and overlay of the projects in ``scope``, once each (two projects that share a store: named by the
    first, its class the strictest of theirs), with its class."""
    classify = classify or classifier(root)
    out: dict[str, Store] = {}
    for p in scope:
        for path, overlay in [*((s, False) for s in projects.stores_of(p)), *((o, True) for o in p.overlays)]:
            path = Path(path)
            key = str(path.resolve())
            if not (path / "schema.yaml").is_file() or not (path / "nodes").is_dir():
                out.setdefault(key, Store(key, path, p.name, graphs._rel(path, p.root), error=graphs.NOT_A_STORE))
                continue
            cls, why = classify(path, p.name, overlay=True) if overlay else classify(path, p.name)
            s = out.setdefault(key, Store(key, path, p.name, graphs._rel(path, p.root), cls, why))
            if _rank(cls) > _rank(s.cls):   # a project that shares it under a stricter floor wins
                s.cls, s.why = cls, why
    return list(out.values())


# --- a store's rows ---------------------------------------------------------------------------------------------------

def _node_files(store: Path) -> list[Path]:
    return sorted((store / "nodes").glob("*.yaml"))


def engine_key() -> str:
    """What the rows' layers depend on beside a store's own files: the engine's version and the layer catalogue (each
    layer's name, version and node types), so an engine update that moves a type to another layer rebuilds them."""
    cat = [[la.name, la.version, sorted(la.node_types)] for la in rg_layers.catalogue().values()]
    return hashlib.sha256(json.dumps([__version__, sorted(cat)], default=str).encode("utf-8")).hexdigest()


def stamp(store: Store, engine: str = "") -> str:
    """What says a store changed: the index's version, ``engine`` (:func:`engine_key`), the store's class, and the
    name, size and modification time of its schema.yaml and node files."""
    files = [store.path / "schema.yaml", *_node_files(store.path)]
    seen = []
    for f in files:
        try:
            st = f.stat()
        except OSError:
            continue
        seen.append([f.name, st.st_size, st.st_mtime_ns])
    return hashlib.sha256(json.dumps([INDEX_V, engine, store.cls, seen]).encode("utf-8")).hexdigest()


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


def _replace(con: sqlite3.Connection, s: Store) -> int:
    """The store's rows replaced by its files' (inside :func:`refresh`'s transaction); how many."""
    got = rows(s.path)
    con.execute("DELETE FROM nodes WHERE store = ?", (s.key,))
    con.executemany("INSERT INTO nodes (store, layer, id, type, title, body) VALUES (?, ?, ?, ?, ?, ?)",
                    [(s.key, *r) for r in got])
    return len(got)


def refresh(con: sqlite3.Connection, stores: list[Store], classify=None, *, replace=_replace,
            stamped=stamp, outside=None) -> dict[str, bool]:
    """The index brought up to the stores: each indexable store whose stamp changed has its rows replaced in one
    transaction; a store of ``NEVER`` or stricter, or no store at all, loses its rows. A store the index holds
    outside the scope loses them too when it is gone from the disk or, read again by ``classify`` (``(store,
    project) -> (class, why)``), has become ``NEVER`` or stricter. Rows dropped are scrubbed from the file
    (:func:`scrub`). Returns {key: rebuilt} for the indexable stores. ``replace`` and ``stamped`` are how a store's rows
    are written and what says it changed, ``outside(con, key, class)`` what else leaves a store outside the scope that
    stays (brain.meaning has its own); one that marks the scrub pending (:data:`SCRUB`) gets it at the end."""
    known = dict(con.execute("SELECT key, stamp FROM stores").fetchall())
    salt = engine_key()
    rebuilt: dict[str, bool] = {}
    dropped = scrub_pending(con)   # an earlier scrub cut short (killed, a full disk): it runs again now
    for s in stores:
        if s.error or _rank(s.cls) >= classes.RANK[NEVER]:
            if s.key in known:
                _drop(con, s.key)
                dropped = True
            continue
        now = stamped(s, salt)
        if known.get(s.key) == now:
            rebuilt[s.key] = False
            continue
        with con:
            n = replace(con, s)
            con.execute("INSERT OR REPLACE INTO stores VALUES (?, ?, ?, ?, ?, ?)",
                        (s.key, s.project, s.label, s.cls, now, n))
        rebuilt[s.key] = True
    others = set(known) - {s.key for s in stores}
    readers = dict(con.execute("SELECT key, project FROM stores").fetchall()) if others else {}
    for key in sorted(others):
        # outside the scope, whether it is an overlay is not known here: read as one (an unknown owner drops it)
        cls = classify(Path(key), readers.get(key) or "", overlay=True)[0] if classify and Path(key).is_dir() else ""
        if not Path(key).is_dir() or (cls and _rank(cls) >= classes.RANK[NEVER]):
            _drop(con, key)
            dropped = True
        elif outside is not None:
            outside(con, key, cls or "private")
    if dropped or scrub_pending(con):
        scrub(con)
    return rebuilt


def _tables(con: sqlite3.Connection) -> tuple[str, ...]:
    """The tables that hold a store's rows: ``nodes``, and in brain.meaning's index its passages and files."""
    if con.execute("SELECT value FROM meta WHERE key = 'engine'").fetchone() == (MEANING,):
        from . import meaning
        return meaning.TABLES
    return ("nodes",)


def _drop(con: sqlite3.Connection, key: str) -> None:
    """A store's rows deleted, and the scrub marked pending in the same transaction (:data:`SCRUB`): a scrub cut
    short runs again at the next open."""
    with con:
        mark_scrub(con)
        for table in _tables(con):
            con.execute(f"DELETE FROM {table} WHERE store = ?", (key,))
        con.execute("DELETE FROM stores WHERE key = ?", (key,))


SCRUB = "scrub_pending"   # meta's key while dropped rows may still lie in the file's free pages or FTS5's segments


def mark_scrub(con: sqlite3.Connection) -> None:
    """The scrub marked pending, in the transaction that deletes what must leave the file."""
    con.execute("INSERT OR REPLACE INTO meta VALUES (?, '1')", (SCRUB,))


def scrub_pending(con: sqlite3.Connection) -> bool:
    return con.execute("SELECT 1 FROM meta WHERE key = ?", (SCRUB,)).fetchone() is not None


def scrub(con: sqlite3.Connection) -> None:
    """The deleted rows' text out of the file, not only out of the tables: FTS5's segments merged (``optimize``: the
    old ones freed, overwritten under ``secure_delete``), the file rewritten without its free pages (VACUUM), the WAL
    written back and emptied; then the pending mark cleared. Run after a store's rows are dropped (it turned sealed,
    or it is gone), and at the next open while a scrub cut short left its mark."""
    engine = (con.execute("SELECT value FROM meta WHERE key = 'engine'").fetchone() or ("",))[0]
    with con:
        if engine in ("fts5", MEANING):
            con.execute("INSERT INTO nodes(nodes) VALUES ('optimize')")
    con.execute("VACUUM")
    con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    with con:
        con.execute("DELETE FROM meta WHERE key = ?", (SCRUB,))
    con.execute("PRAGMA wal_checkpoint(TRUNCATE)")


# --- the query --------------------------------------------------------------------------------------------------------

def terms(words: str) -> list[str]:
    """The query's words: its runs of letters and digits, as FTS5's unicode61 tokenizer splits them (an underscore or
    a sign separates words, never makes one)."""
    return re.findall(r"[^\W_]+", words or "")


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


def _scan_snippet(title: str, body: str, folded: list[str]) -> str:
    """The words found in the body (else the title), in brackets, with some context each side. ``casefold`` keeps a
    string's length for the text a graph holds (letters that grow, as ß, only shift the window)."""
    for source in (body, title):
        low = source.casefold()
        at = min((low.find(t) for t in folded if t in low), default=-1)
        if at >= 0:
            start, end = max(0, at - SCAN_CONTEXT), min(len(source), at + SCAN_CONTEXT)
            part = source[start:end]
            for t in folded:
                part = re.sub(f"({re.escape(t)})", r"[\1]", part, flags=re.IGNORECASE)
            return ("..." if start else "") + part + ("..." if end < len(source) else "")
    return body[:2 * SCAN_CONTEXT]


SCAN_FIELDS = (("id", 2), ("title", 4), ("type", 3), ("body", 5))   # a weight's name and the field's index in a row


def _scan_score(row: tuple, folded: list[str]) -> float | None:
    """The row's score, None when a word is in none of its fields (each word within one field, case folded as
    Unicode folds it)."""
    fields = [(WEIGHTS[name], str(row[i]).casefold()) for name, i in SCAN_FIELDS]
    score = 0.0
    for t in folded:
        found = [w for w, field in fields if t in field]
        if not found:
            return None
        score += sum(found)
    return score


def _scan_rows(con, keys: list[str], ts: list[str], layer: str | None, limit: int) -> list[tuple]:
    """The plain scan: the stores' rows read, each word a case-folded substring of one field (as FTS5 folds it)."""
    where = [f"store IN ({','.join('?' * len(keys))})"] + (["layer = ?"] if layer is not None else [])
    got = con.execute(f"SELECT store, layer, id, type, title, body FROM nodes WHERE {' AND '.join(where)}",
                      [*keys, *([layer] if layer is not None else [])]).fetchall()
    folded = [t.casefold() for t in ts]
    scored = []
    for row in got:
        score = _scan_score(row, folded)
        if score is not None:
            st, la, i, ty, ti, bo = row
            scored.append((st, la, i, ty, ti, _scan_snippet(ti, bo, folded), score))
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
           confidential: bool = False, limit: int = LIMIT, engine: str | None = None,
           wait: float = LOCK_WAIT, without: scopes.Sphere = scopes.NO_SPHERE) -> dict:
    """The hits for ``words`` in the stores of ``scope`` (``every``: the scope is --all), the index refreshed first for
    the stores that changed. Raises :class:`SearchError` when ``words`` holds no word, :class:`Busy` when another
    search holds the index past ``wait`` seconds (the cockpit waits a few: its quit is never held up). ``without``: the
    personal sphere (brain.scopes), its stores neither indexed nor searched, named in ``skipped``."""
    ts = terms(words)
    if not ts:
        raise SearchError("brain graphs search: no word to search (letters or digits)")
    engine = engine or ("fts5" if fts5_available() else "scan")
    classify = classifier(root)
    kept, hidden = _apart(scope, without)
    stores = [s for s in scope_stores(root, kept, classify) if not without.holds(s.path)]
    by_key = {s.key: s for s in stores}
    with opened(engine, wait) as con:
        rebuilt = refresh(con, stores, classify)
        counts = dict(con.execute("SELECT key, nodes FROM stores").fetchall())
        searched = [k for k in rebuilt if left_out(by_key[k], confidential) is None]
        found = _query(con, engine, searched, ts, _layer_value(layer), limit)
    notice = NOTICE if engine == "scan" else ""
    if index_path(MEANING).is_file():   # its own index is cleaned here too: its next search may never come
        from . import meaning
        notice = notice or meaning.sweep(root, classify)
    doc = {"v": V, "query": " ".join(ts), "scope": "all" if every else "project", "engine": engine,
           "notice": notice}
    return {**doc, "hits": [_hit(by_key[row[0]], row) for row in found],   # the stores searched only (skipped: why)
            "stores": [{"project": by_key[k].project, "store": by_key[k].label, "class": by_key[k].cls,
                        "nodes": counts.get(k, 0), "rebuilt": rebuilt[k]} for k in searched],
            "skipped": [x for x in (left_out(s, confidential) for s in stores) if x] + hidden}


def _apart(scope: list[projects.Project], without: scopes.Sphere) -> tuple[list[projects.Project], list[dict]]:
    """(the projects of ``scope`` outside ``without``, the ``skipped`` entry of each store ``without`` holds, nothing
    of it read: no class, no count)."""
    kept = [p for p in scope if p.name not in without.names]
    hidden = [(p.name, graphs._rel(Path(s), p.root)) for p in scope for s in [*projects.stores_of(p), *p.overlays]
              if p.name in without.names or without.holds(s)]
    # a store outside its reader's root (an overlay) by its folder's name: never the path of the sphere's project
    return kept, [{"project": name, "store": Path(label).name if Path(label).is_absolute() else label, "class": None,
                   "why": PERSONAL} for name, label in hidden]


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
    rank = {"fts5": "bm25", "scan": "a plain scan", "meaning": "by words and meaning"}.get(doc["engine"], "by words")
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
