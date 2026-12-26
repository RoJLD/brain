"""The technology watch driven by the graph (wi-brain-tech-watch; packages/brain/docs/watch.md): what to watch is the
store's ``WatchSignal`` nodes (the tech layer, brain.techgraph), fetched without a model into a local history and
matched to the nodes that watch them without a model.

**Signals.** An active ``WatchSignal`` (``watch-<slug>``) names its ``source`` and what to read: ``repo``
(``owner/name``) for ``github-releases``, ``feed`` (an http or https URL) for ``rss`` (RSS 2.0, RSS 1.0 or Atom),
``query`` (the API's search query) for ``arxiv`` and ``hn``, and for ``huggingface`` a ``repo`` (an organisation: its
new models; ``org/model``: each change of that model) or a ``query`` (a search, newest first). Optional props:
``query`` (for the other sources, terms, a quoted phrase is one term: an entry matches when it holds all of them),
``authors`` (a list or a string separated by commas: an entry by one of them matches), ``action`` (:data:`ACTIONS`,
default ``digest-only``). The nodes that watch it reach it by ``watched_by`` (a Technology or a ResearchQuestion).
``manual`` fetches nothing; its ``query`` and ``authors`` still match what the other signals fetched.

**Fetch** (:func:`fetch`, ``brain watch fetch``): one request per signal per run, never more often than
:data:`MIN_INTERVAL_S` unless forced, so each source is read at the pace its terms allow: GitHub through ``gh api``
(the owner's own authenticated client and its rate limit), a feed by one conditional GET (its ETag and Last-Modified
sent back) of at most :data:`MAX_BYTES`, the arXiv API with :data:`ARXIV_GAP_S` seconds between two of its calls (its
terms: one request every three seconds), Hacker News through its search API (Algolia's), Hugging Face through its
public models API, both without a key. Each call passes the egress guard first (brain.egress, as a ``WebFetch`` of
its URL: a URL that carries the brain's private content to a host the owner did not list is refused) and runs under
the network helper's breaker (brain.net). A feed that declares entities is refused, never expanded. Nothing installs
a scheduled task: a schedule is the owner's decision.

**History** (:func:`db_path`): one SQLite file per project, ``$BRAIN_HOME/watch/<project>.sqlite`` (store ``watch``
of brain.classes, sealed, truth-local), ``PRAGMA user_version`` :data:`VERSION`. An entry is deduplicated by its URL
(:func:`url_key`: scheme, case of the host, default port, fragment, tracking parameters and a trailing slash folded),
by its DOI and by its arXiv id (version dropped): an entry seen again, through any signal, is counted ``seen`` and
not stored twice, but its sighting by that signal is (``sightings``: every signal that fetched an entry owns it;
the DOI and arXiv id come from the entry's own URL, never its text). One project's history never holds another's. Each signal's entries are written in one
transaction: a run cut between two signals keeps the first whole and the second absent, never half. A file written
by a newer engine (``user_version`` above this one's) is read-only: the commands that write refuse it.

**Match** (:func:`match`, ``brain watch match``): an entry is attached to a signal's watching nodes (the signal
itself when none watches it) when it was fetched for that signal and holds its terms, or the source ran the query
itself (arXiv, Hacker News, Hugging Face) (``fetched for it``), when it names the signal's repo (``names owner/name``:
its URL or text; a Hugging Face repo as ``huggingface.co/<repo>``), when it holds the terms of a signal with a
``query`` (``its terms``), or when its author is one the signal tracks (``by <author>``). A plan by default;
``--apply`` records the matches and applies each signal's action (:func:`apply`):

- ``digest-only``: kept in the history, for ``brain watch list`` and the digest;
- ``propose-item``: a WorkItem proposed (``wi-watch-<slug>-<hash>``, ``props.idea``, ``priority_proposed: P3``,
  ``watch_signal``, ``watch_url``, ``watched``), once per entry;
- ``revisit-question``: the watching node gets ``props.open`` (the owner's queue reads it) naming the entry, never a
  status change (spec-brain-decision-premises 3.2: a matched release is evidence, not a switch); a node whose
  ``open`` is already set keeps it, and the match is recorded as such;
- ``library-record``: waits for the reference library (``brain library``, not in this engine): kept unapplied, so the
  engine that has it applies it.

**The rubric** (:func:`score`, ``brain watch score``): a signal with ``props.rubric`` is a broad feed; its entries
that no other signal places are scored 0 to 10 by the local model (Ollama at ``$OLLAMA_HOST``, :func:`ask_model`),
newest first, :data:`MAX_SCORED` per run, one topic once (:func:`same_topic`), the ``quota`` best at or above the
``threshold`` kept; ``match`` takes a broad feed's own entries only through their kept score. A model host off this
machine is refused unless the egress guard's allow list names it. The scores live in the history's ``scores`` table
(version 2; a version 1 history steps up at its first open for a write, :data:`MIGRATIONS`).

**Vocabularies are v1 and kept open on read**: a ``source`` or an ``action`` this engine does not know is kept as
written, shown ``other`` and treated as ``digest-only``.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import shlex
import sqlite3
import subprocess
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from . import faults, graph, net, paths

WATCH = "WatchSignal"
FETCHED = ("github-releases", "rss", "arxiv", "hn", "huggingface")   # the sources this engine fetches
LATER: dict[str, str] = {}   # a source of the vocabulary this engine lists but does not fetch yet: its name
SERVER_QUERY = ("arxiv", "hn", "huggingface")   # the source runs the signal's query: its own entries need not hold it
SOURCES = (*FETCHED, *LATER, "manual")   # v1
ARXIV_API = "https://export.arxiv.org/api/query"
HN_API = "https://hn.algolia.com/api/v1/search_by_date"
HF_API = "https://huggingface.co/api/models"
ARXIV_GAP_S = 3.0       # between two arXiv calls of a run (its terms)
_sleep = time.sleep     # the tests replace these
_clock = time.monotonic
ACTIONS = ("propose-item", "library-record", "revisit-question", "digest-only")   # v1
DEFAULT_ACTION = "digest-only"
OTHER = "other"
VERSION = 2            # 1: entries, sightings, matches, runs; 2: scores (the rubric)
MAX_BYTES = 5_000_000   # a feed's body, at most
PER_FETCH = 30          # releases read per repo per run
TIMEOUT_S = 30
MIN_INTERVAL_S = 3600   # a signal is fetched at most once an hour unless forced
SUMMARY = 500           # the characters of an entry's summary kept
AGENT = "brain-watch/1 (a personal technology watch; one request per feed per run)"
TRACKING = re.compile(r"^(utm_[a-z]+|fbclid|gclid|mc_cid|mc_eid|ref_src)$", re.I)
_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_HF_REPO = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)?")
_ARXIV = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?", re.I)
_DOI = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>?#]+)", re.I)
SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
  id INTEGER PRIMARY KEY, url TEXT NOT NULL, url_key TEXT NOT NULL UNIQUE, doi TEXT, arxiv TEXT,
  title TEXT NOT NULL, summary TEXT NOT NULL DEFAULT '', author TEXT NOT NULL DEFAULT '', published TEXT NOT NULL
  DEFAULT '', source TEXT NOT NULL, signal TEXT NOT NULL, fetched TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS entries_doi ON entries(doi) WHERE doi IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS entries_arxiv ON entries(arxiv) WHERE arxiv IS NOT NULL;
CREATE TABLE IF NOT EXISTS matches (
  entry INTEGER NOT NULL REFERENCES entries(id), signal TEXT NOT NULL, node TEXT NOT NULL, action TEXT NOT NULL,
  why TEXT NOT NULL, matched TEXT NOT NULL, applied TEXT, outcome TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (entry, signal, node));
CREATE TABLE IF NOT EXISTS sightings (
  entry INTEGER NOT NULL REFERENCES entries(id), signal TEXT NOT NULL, PRIMARY KEY (entry, signal));
CREATE TABLE IF NOT EXISTS runs (
  signal TEXT PRIMARY KEY, at TEXT NOT NULL, status TEXT NOT NULL, new INTEGER NOT NULL DEFAULT 0,
  seen INTEGER NOT NULL DEFAULT 0, etag TEXT NOT NULL DEFAULT '', modified TEXT NOT NULL DEFAULT '');
"""
SCORES = """
CREATE TABLE IF NOT EXISTS scores (
  entry INTEGER NOT NULL REFERENCES entries(id), signal TEXT NOT NULL, score INTEGER NOT NULL,
  why TEXT NOT NULL DEFAULT '', model TEXT NOT NULL, topic INTEGER, kept INTEGER NOT NULL DEFAULT 0, at TEXT NOT NULL,
  PRIMARY KEY (entry, signal));
"""
SCHEMA += SCORES
# the step that moves a history up from a version, run in one transaction at its first open for a write
MIGRATIONS = {1: SCORES}
# the rubric (wi-brain-tech-watch-rubric): a signal with props.rubric is a broad feed, its entries scored by a local
# model, those the graph cannot place
DEFAULT_MODEL = "qwen3:latest"
DEFAULT_THRESHOLD = 6
DEFAULT_QUOTA = 10       # entries kept per signal and run, the best scores first
MAX_SCORED = 30          # entries scored per signal and run
SCORE_TIMEOUT_S = 300    # the first call loads the model
TOPIC_SIMILAR = 0.6      # two titles whose words overlap this much (Jaccard) are one topic, scored once
OLLAMA_ENV = "OLLAMA_HOST"
OLLAMA_DEFAULT = "http://localhost:11434"
_STOP = frozenset("a an and are as at be by for from has have how in into is it its new of on or the this to was "
                  "what when why with you your".split())


class WatchError(ValueError):
    """A signal, a source's answer or a history that does not hold: said in one line."""


# --- the signals -----------------------------------------------------------------------------------------------------

def _props(node: dict) -> dict:
    p = node.get("props")
    return p if isinstance(p, dict) else {}


def _list(value) -> list[str]:
    if value in (None, ""):
        return []
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return [v.strip() for v in str(value).split(",") if v.strip()]


def _int(value, default: int, lo: int, hi: int) -> int:
    """A prop read as an integer within [lo, hi]; the default when it is absent or not a number."""
    try:
        return max(lo, min(hi, int(str(value).strip())))
    except (TypeError, ValueError):
        return default


def terms(query) -> list[str]:
    """A query's terms, lower-cased: words, a quoted phrase one term; a query shlex cannot split, by spaces."""
    q = " ".join(str(query or "").split())
    try:
        parts = shlex.split(q)
    except ValueError:
        parts = q.split()
    return [p.lower() for p in parts if p.strip()]


def shown(field: str, value: str) -> str:
    known = {"source": SOURCES, "action": ACTIONS}[field]
    return value if value in known else OTHER


def signals(store: Path) -> list[dict]:
    """The store's active WatchSignal nodes, by id: {id, title, source, repo, feed, query, terms, authors, action
    (as written, ``digest-only`` when absent), watched (the nodes whose watched_by reaches it)}."""
    if not (store / "schema.yaml").is_file():
        raise WatchError(f"{store}: no graph store here (no schema.yaml): brain init, or --store")
    if WATCH not in (graph.load_schema(store).get("node_types") or []):
        raise WatchError(f"{WATCH}: not in {store / 'schema.yaml'} (the tech layer): research_graph --store {store} "
                         "layers add tech (a plan, then --write)")
    nodes = {nid: n for nid, (_, n) in graph.node_index(store).items()}
    files = [store / "edges.yaml", *sorted((store / "edges").glob("*.yaml"))]
    watched: dict[str, list[str]] = {}
    for f in files:
        for e in graph.load_yaml_list(f):
            if isinstance(e, dict) and e.get("type") == "watched_by" and e.get("from") and e.get("to"):
                watched.setdefault(str(e["to"]), []).append(str(e["from"]))
    out = []
    for nid in sorted(nodes):
        n = nodes[nid]
        if n.get("type") != WATCH or n.get("status", "active") != "active":
            continue
        p = _props(n)
        out.append({"id": nid, "title": " ".join(str(n.get("title") or nid).split()),
                    "source": str(p.get("source") or ""), "repo": str(p.get("repo") or "").strip(),
                    "feed": str(p.get("feed") or "").strip(), "query": str(p.get("query") or "").strip(),
                    "terms": terms(p.get("query")), "authors": _list(p.get("authors")),
                    "action": str(p.get("action") or DEFAULT_ACTION),
                    "rubric": " ".join(str(p.get("rubric") or "").split()),
                    "threshold": _int(p.get("threshold"), DEFAULT_THRESHOLD, 0, 10),
                    "quota": _int(p.get("quota"), DEFAULT_QUOTA, 1, MAX_SCORED),
                    "model": str(p.get("model") or DEFAULT_MODEL).strip(),
                    "watched": sorted(dict.fromkeys(watched.get(nid, [])))})
    return out


# --- the history -----------------------------------------------------------------------------------------------------

def db_path(project: str) -> Path:
    """The project's history: ``$BRAIN_HOME/watch/<project>.sqlite``."""
    safe = re.sub(r"[^A-Za-z0-9_.-]", "-", project or "default").strip(".") or "default"
    return paths.brain_home() / "watch" / f"{safe}.sqlite"


def connect(path: Path, write: bool = True) -> sqlite3.Connection | None:
    """The history at ``path``: made at :data:`VERSION` when ``write`` and missing; None when it is missing and only
    read. A history of a newer engine is refused for a write (WatchError), read as it is otherwise."""
    if not path.is_file():
        if not write:
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
    try:
        con = sqlite3.connect(path) if write else sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        v = con.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.DatabaseError as exc:
        raise WatchError(f"{path}: not a watch history ({exc}): move it aside, the next fetch starts afresh") from exc
    if v == 0 and not write:   # an empty file: no history yet
        con.close()
        return None
    if v > VERSION:
        if write:
            con.close()
            raise WatchError(f"{path}: written by a newer brain (v {v}, this engine knows v {VERSION}): brain update")
        return con
    if v == 0 and write:
        with con:
            con.executescript(SCHEMA)
            con.execute(f"PRAGMA user_version = {VERSION}")
    elif write and v < VERSION:   # an older engine's history: its steps up, each in one transaction
        for frm in range(v, VERSION):
            con.executescript(f"BEGIN; {MIGRATIONS[frm]} PRAGMA user_version = {frm + 1}; COMMIT;")
    return con


def _tables(con: sqlite3.Connection) -> set[str]:
    return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def url_key(url: str) -> str:
    """The URL a duplicate shares: no scheme (http and https alike), the host lower-cased without ``www.`` or a
    default port, no fragment, no tracking parameter (utm_*, fbclid, gclid...), no trailing slash."""
    u = (url or "").strip()
    try:
        s = urlsplit(u if "://" in u else "https://" + u)
        host = (s.hostname or "").lower().removeprefix("www.")
        port = s.port
    except ValueError:
        return u.lower()
    if port and port not in (80, 443):
        host = f"{host}:{port}"
    query = urlencode([(k, v) for k, v in parse_qsl(s.query, keep_blank_values=True) if not TRACKING.match(k)])
    path = s.path.rstrip("/") or ""
    return urlunsplit(("", host, path, query, "")).lstrip("/")


def ids_of(url: str) -> tuple[str | None, str | None]:
    """(DOI, arXiv id) an entry's own URL carries, arXiv's version dropped, both lower-cased. Never from its text: a
    summary that cites a paper is not that paper."""
    m, d = _ARXIV.search(url or ""), _DOI.search(url or "")
    return (d.group(1).rstrip(".,;)").lower() if d else None), (m.group(1).lower() if m else None)


def store_entries(con: sqlite3.Connection, signal: dict, entries: list[dict], at: str) -> tuple[int, int]:
    """Insert ``entries`` of ``signal`` (one transaction): (new, seen). A duplicate by URL, DOI or arXiv id, through
    any signal, is seen, not stored; either way the signal's sighting of the entry is recorded (``sightings``), so
    every signal that fetched it owns it."""
    new = 0
    with con:
        for e in entries:
            key = url_key(e["url"])
            doi, arxiv = ids_of(e["url"])
            cur = con.execute(
                "INSERT OR IGNORE INTO entries (url, url_key, doi, arxiv, title, summary, author, published, source, "
                "signal, fetched) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (e["url"], key, doi, arxiv, e["title"], e.get("summary", "")[:SUMMARY],
                 e.get("author", ""), e.get("published", ""), signal["source"], signal["id"], at))
            new += cur.rowcount
            row = con.execute("SELECT id FROM entries WHERE url_key = ? OR doi = ? OR arxiv = ? ORDER BY id LIMIT 1",
                              (key, doi, arxiv)).fetchone()
            if row is not None:
                con.execute("INSERT OR IGNORE INTO sightings (entry, signal) VALUES (?, ?)", (row[0], signal["id"]))
    return new, len(entries) - new


# --- the sources -----------------------------------------------------------------------------------------------------

def _text(s) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", str(s or "")).split())


def _iso(value: str) -> str:
    """A feed's date as ISO 8601 UTC, '' when unreadable (RFC 822 or ISO 8601)."""
    v = (value or "").strip()
    if not v:
        return ""
    try:
        d = parsedate_to_datetime(v)
    except (TypeError, ValueError, IndexError):
        try:
            d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            return ""
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def _child(el, *names: str):
    for c in el:
        if _local(c.tag) in names:
            return c
    return None


def _ctext(el, *names: str) -> str:
    c = _child(el, *names)
    return "".join(c.itertext()).strip() if c is not None else ""


def parse_feed(data: bytes) -> list[dict]:
    """An RSS 2.0, RSS 1.0 (RDF) or Atom document's entries: {url, title, summary, author, published}; an entry with
    no link is kept when its guid or id is a URL, dropped otherwise. A document that declares entities is refused,
    never expanded; one that is not a feed raises WatchError."""
    if b"<!entity" in data.lower():
        raise WatchError("the feed declares entities: refused, never expanded")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise WatchError(f"not XML ({exc})") from exc
    kind = _local(root.tag)
    if kind == "feed":   # Atom
        items = [c for c in root if _local(c.tag) == "entry"]
    elif kind == "rss":
        channel = _child(root, "channel")
        items = [c for c in (channel if channel is not None else []) if _local(c.tag) == "item"]
    elif kind == "rdf":
        items = [c for c in root if _local(c.tag) == "item"]
    else:
        raise WatchError(f"not RSS or Atom (its root is <{kind or '?'}>)")
    out = []
    for it in items:
        if kind == "feed":
            links = [c for c in it if _local(c.tag) == "link"]
            alt = [c for c in links if c.get("rel", "alternate") == "alternate"] or links
            url = (alt[0].get("href") or "").strip() if alt else ""
            author = ", ".join(n for n in (_ctext(c, "name") for c in it if _local(c.tag) == "author") if n)
            published = _ctext(it, "published") or _ctext(it, "updated")
            summary = _ctext(it, "summary", "content")
            guid = _ctext(it, "id")
        else:
            url = _ctext(it, "link") or (it.get("{http://www.w3.org/1999/02/22-rdf-syntax-ns#}about") or "")
            author = _ctext(it, "author", "creator")
            published = _ctext(it, "pubdate", "date")
            summary = _ctext(it, "description", "encoded")
            guid = _ctext(it, "guid")
        if not url and guid.startswith(("http://", "https://")):
            url = guid
        if not url.startswith(("http://", "https://")):
            continue
        out.append({"url": url, "title": _text(_ctext(it, "title")) or url, "summary": _text(summary)[:SUMMARY],
                    "author": _text(author), "published": _iso(published)})
    return out


def parse_releases(repo: str, data: str) -> list[dict]:
    """``gh api repos/<repo>/releases``'s answer: its published releases (drafts left out)."""
    try:
        rows = json.loads(data or "[]")
    except json.JSONDecodeError as exc:
        raise WatchError(f"gh api answered no JSON ({exc})") from exc
    if not isinstance(rows, list):
        raise WatchError(f"gh api answered {type(rows).__name__}, not a list of releases")
    out = []
    for r in rows:
        if not isinstance(r, dict) or r.get("draft") or not str(r.get("html_url") or "").startswith("https://"):
            continue
        name = " ".join(str(r.get("name") or r.get("tag_name") or "").split())
        tag = str(r.get("tag_name") or "")
        title = f"{repo} {name}" if tag in name or not tag else f"{repo} {name} ({tag})"
        out.append({"url": r["html_url"], "title": title.strip(),
                    "summary": _text(r.get("body"))[:SUMMARY] + (" (pre-release)" if r.get("prerelease") else ""),
                    "author": str((r.get("author") or {}).get("login") or ""),
                    "published": _iso(str(r.get("published_at") or r.get("created_at") or ""))})
    return out


def _gh(argv: list[str]) -> subprocess.CompletedProcess:
    return net.run("gh:api", argv, timeout=TIMEOUT_S, capture_output=True, text=True, encoding="utf-8",
                   errors="replace")


def fetch_releases(repo: str, runner: Callable[[list[str]], subprocess.CompletedProcess] = _gh) -> list[dict]:
    if not _REPO.fullmatch(repo or ""):
        raise WatchError(f"repo {repo!r}: owner/name")
    proc = runner(["gh", "api", "-H", "Accept: application/vnd.github+json",
                   f"repos/{repo}/releases?per_page={PER_FETCH}"])
    if proc.returncode != 0:
        first = ((proc.stderr or proc.stdout or "").strip().splitlines() or ["no message"])[0]
        raise WatchError(f"gh api repos/{repo}/releases: exit {proc.returncode}: {first[:200]}")
    return parse_releases(repo, proc.stdout)


def _open(req: urllib.request.Request):
    return urllib.request.urlopen(req, timeout=TIMEOUT_S)   # noqa: S310 (http and https only, checked before)


FEED_ACCEPT = "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.8"


def fetch_feed(url: str, etag: str = "", modified: str = "", opener=_open) -> tuple[list[dict] | None, str, str]:
    """One conditional GET of ``url``: (entries, or None when unchanged (304); its ETag; its Last-Modified)."""
    body, new_etag, new_mod = _get(url, etag, modified, opener, FEED_ACCEPT)
    return (None if body is None else parse_feed(body)), new_etag, new_mod


def fetch_json(url: str, etag: str = "", modified: str = "", opener=_open) -> tuple[bytes | None, str, str]:
    """One conditional GET of a JSON API's ``url``: (its body, or None when unchanged; its ETag; its Last-Modified)."""
    return _get(url, etag, modified, opener, "application/json")


def _get(url: str, etag: str, modified: str, opener, accept: str) -> tuple[bytes | None, str, str]:
    s = urlsplit(url)
    if s.scheme not in ("http", "https") or not s.hostname:
        raise WatchError(f"feed {url!r}: an http or https URL")
    headers = {"User-Agent": AGENT, "Accept": accept}
    if etag:
        headers["If-None-Match"] = etag
    if modified:
        headers["If-Modified-Since"] = modified

    def go():
        try:
            with opener(urllib.request.Request(url, headers=headers)) as resp:
                body = resp.read(MAX_BYTES + 1)
                return body, resp.headers.get("ETag") or "", resp.headers.get("Last-Modified") or ""
        except urllib.error.HTTPError as exc:
            if exc.code == 304:
                return None, etag, modified
            raise
    try:
        # arXiv asks for three seconds between two calls: no quick retry there (net's backoff is shorter)
        retries = 0 if s.hostname.lower().endswith("arxiv.org") else net.RETRIES
        body, new_etag, new_mod = net.call(f"http:{s.hostname.lower()}", go, retries=retries)
    except urllib.error.HTTPError as exc:
        raise WatchError(f"{s.hostname}: HTTP {exc.code}") from exc
    if body is not None and len(body) > MAX_BYTES:
        raise WatchError(f"{s.hostname}: an answer over {MAX_BYTES // 1_000_000} MB, not read")
    return body, new_etag, new_mod


def _json(data: bytes, what: str):
    try:
        return json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WatchError(f"{what} answered no JSON ({exc})") from exc


def parse_hn(data: bytes) -> list[dict]:
    """Hacker News' search API (Algolia's ``search_by_date``): its stories, each at the URL it links (its own item
    page for an Ask HN), the points and comments in the summary."""
    doc = _json(data, "Hacker News")
    hits = doc.get("hits") if isinstance(doc, dict) else None
    if not isinstance(hits, list):
        raise WatchError("Hacker News answered no hits")
    out = []
    for h in hits:
        if not isinstance(h, dict) or not str(h.get("objectID") or "").isdigit():
            continue
        item = f"https://news.ycombinator.com/item?id={h['objectID']}"
        url = str(h.get("url") or "")
        out.append({"url": url if url.startswith(("http://", "https://")) else item,
                    "title": _text(h.get("title") or h.get("story_title")) or item,
                    "summary": f"{h.get('points') or 0} points, {h.get('num_comments') or 0} comments on Hacker News: "
                               f"{item}", "author": _text(h.get("author")),
                    "published": _iso(str(h.get("created_at") or ""))})
    return out


def parse_hf(data: bytes) -> list[dict]:
    """Hugging Face's models API: a list (an organisation's or a search's models, each new model one entry at its
    page) or one model (its current revision one entry, at its commit: each change is new)."""
    doc = _json(data, "Hugging Face")
    out = []
    for m in doc if isinstance(doc, list) else [doc] if isinstance(doc, dict) else []:
        mid = str((m or {}).get("id") or (m or {}).get("modelId") or "") if isinstance(m, dict) else ""
        if not _HF_REPO.fullmatch(mid) or "/" not in mid:
            continue
        tags = [str(t) for t in m.get("tags") or [] if not str(t).startswith(("arxiv:", "region:"))][:8]
        summary = ", ".join(x for x in [str(m.get("pipeline_tag") or ""), *tags] if x)
        author = str(m.get("author") or mid.split("/")[0])
        if isinstance(doc, dict) and m.get("sha"):
            sha = str(m["sha"])
            out.append({"url": f"https://huggingface.co/{mid}/commit/{sha}", "title": f"{mid} updated ({sha[:7]})",
                        "summary": summary, "author": author,
                        "published": _iso(str(m.get("lastModified") or ""))})
        else:
            out.append({"url": f"https://huggingface.co/{mid}", "title": mid, "summary": summary, "author": author,
                        "published": _iso(str(m.get("createdAt") or m.get("lastModified") or ""))})
    if isinstance(doc, dict) and not out:
        raise WatchError(f"Hugging Face answered no model ({' '.join(str(doc.get('error') or 'no id').split())[:120]})")
    if not out and not isinstance(doc, (list, dict)):
        raise WatchError(f"Hugging Face answered {type(doc).__name__}, not models")
    return out


def source_url(s: dict) -> str:
    """The URL a signal's fetch reads (the one the egress guard judges); WatchError when the signal lacks what its
    source needs."""
    src, repo, query = s["source"], s["repo"], s["query"]
    if src == "github-releases":
        if not repo:
            raise WatchError("no repo")
        return f"https://api.github.com/repos/{repo}/releases"
    if src == "rss":
        if not s["feed"]:
            raise WatchError("no feed")
        return s["feed"]
    if src == "arxiv":
        if not query:
            raise WatchError("no query (the arXiv API's search_query: cat:cs.DL, all:\"graph database\"...)")
        return ARXIV_API + "?" + urlencode({"search_query": query, "sortBy": "submittedDate",
                                            "sortOrder": "descending", "max_results": PER_FETCH})
    if src == "hn":
        if not query:
            raise WatchError("no query (Hacker News' search words)")
        return HN_API + "?" + urlencode({"query": query, "tags": "story", "hitsPerPage": PER_FETCH})
    if src == "huggingface":
        if repo:
            if not _HF_REPO.fullmatch(repo):
                raise WatchError(f"repo {repo!r}: an organisation or org/model")
            if "/" in repo:
                return f"{HF_API}/{repo}"
            return HF_API + "?" + urlencode({"author": repo, "sort": "createdAt", "direction": -1,
                                             "limit": PER_FETCH})
        if not query:
            raise WatchError("no repo (an organisation or org/model) and no query")
        return HF_API + "?" + urlencode({"search": query, "sort": "createdAt", "direction": -1, "limit": PER_FETCH})
    raise WatchError(f"source {src!r}: not fetched by this engine")


def _egress(url: str, cwd: str) -> str:
    """The egress guard's refusal of a GET of ``url`` ('' when it passes, or with no brain here; a config.json that
    cannot be read refuses every fetch)."""
    from . import config, egress
    try:
        cfg = config.load()
    except Exception:   # noqa: BLE001 (no brain here: the guard is off)
        return ""
    found = egress.check_tool("WebFetch", {"url": url}, cwd, cfg)
    return found[1] if found else ""


def _ago(at: str, now: datetime) -> float:
    try:
        then = datetime.fromisoformat(at.replace("Z", "+00:00"))
    except ValueError:
        return float("inf")
    return (now - then).total_seconds()


def _stamp(now: datetime) -> str:
    return now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch(store: Path, project: str, only: list[str] | None = None, *, force: bool = False, cwd: str = ".",
          releases=fetch_releases, feed=fetch_feed, json_get=fetch_json) -> list[dict]:
    """Fetch each signal (``only``'s, else all) into the project's history: one row per signal {signal, source,
    status (fetched, unchanged, skipped, failed, waiting), new, seen, line}."""
    sigs = signals(store)
    if only:
        unknown = sorted(set(only) - {s["id"] for s in sigs})
        if unknown:
            raise WatchError(f"{', '.join(unknown)}: not an active WatchSignal of {store}")
        sigs = [s for s in sigs if s["id"] in only]
    now = faults.now().astimezone(timezone.utc)
    at = _stamp(now)
    con = connect(db_path(project))
    rows = []
    last_arxiv: float | None = None
    try:
        for s in sigs:
            row = {"signal": s["id"], "source": s["source"], "status": "skipped", "new": 0, "seen": 0, "line": ""}
            rows.append(row)
            if s["source"] not in FETCHED:
                row["line"] = (f"{LATER[s['source']]}: not fetched by this engine (wi-brain-tech-watch's next slice)"
                               if s["source"] in LATER else "manual: nothing to fetch" if s["source"] == "manual"
                               else f"source {s['source']!r}: unknown to this engine (kept, shown other)")
                continue
            last = con.execute("SELECT * FROM runs WHERE signal = ?", (s["id"],)).fetchone()
            if last and not force and last["status"] in ("fetched", "unchanged") \
                    and _ago(last["at"], now) < MIN_INTERVAL_S:
                row.update(status="waiting", line=f"fetched at {last['at']}: once an hour at most (--force)")
                continue
            try:
                url = source_url(s)
            except WatchError as exc:
                row["line"] = str(exc)
                continue
            refused = _egress(url, cwd)
            if refused:
                row["line"] = f"the egress guard: {refused}"
                continue
            etag, modified = (last["etag"], last["modified"]) if last else ("", "")
            try:
                if s["source"] == "github-releases":
                    entries = releases(s["repo"])
                elif s["source"] in ("rss", "arxiv"):
                    if s["source"] == "arxiv":
                        wait = ARXIV_GAP_S - (_clock() - last_arxiv) if last_arxiv is not None else 0.0
                        if wait > 0:
                            _sleep(wait)
                        last_arxiv = _clock()
                    entries, etag, modified = feed(url, etag, modified)
                else:
                    body, etag, modified = json_get(url, etag, modified)
                    entries = None if body is None else (parse_hn if s["source"] == "hn" else parse_hf)(body)
            except net.Unavailable as exc:
                row.update(status="failed", line=exc.line)
            except (WatchError, OSError, ValueError, http.client.HTTPException, subprocess.SubprocessError) as exc:
                row.update(status="failed", line=" ".join(str(exc).split())[:240] or type(exc).__name__)
            else:
                if entries is None:
                    row.update(status="unchanged", line="not modified since the last fetch")
                else:
                    new, seen = store_entries(con, s, entries, at)
                    row.update(status="fetched", new=new, seen=seen, line=f"{new} new, {seen} seen")
            with con:
                con.execute("INSERT OR REPLACE INTO runs (signal, at, status, new, seen, etag, modified) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (s["id"], at, row["status"], row["new"], row["seen"], etag or "", modified or ""))
    finally:
        con.close()
    return rows


# --- matching --------------------------------------------------------------------------------------------------------

def _holds(text: str, term: str) -> bool:
    return re.search(rf"(?<![\w]){re.escape(term)}(?![\w])", text) is not None


def why(signal: dict, entry: dict) -> str:
    """Why ``entry`` belongs to ``signal`` ('' when it does not): see the module's « Match »."""
    text = f"{entry['title']} {entry['summary']} {entry['url']}".lower()
    own = signal["id"] in entry.get("signals", ()) or entry["signal"] == signal["id"]
    has_terms = bool(signal["terms"]) and all(_holds(text, t) for t in signal["terms"])
    if own and signal.get("rubric"):   # a broad feed: its entries go only through the rubric's score
        sc = (entry.get("scores") or {}).get(signal["id"])
        if sc and sc["kept"]:
            return f"scored {sc['score']}/10 by {sc['model']}: {sc['why']}".rstrip(": ")
        return ""
    if own and signal["source"] in SERVER_QUERY:
        return "fetched for it" + (f", its query: {signal['query']}" if signal["query"] else "")
    if own and (not signal["terms"] or has_terms):
        return "fetched for it" + (f", its terms: {' '.join(signal['terms'])}" if signal["terms"] else "")
    if own:
        return ""
    repo = signal["repo"].lower()
    named = (re.escape(f"huggingface.co/{repo}") if signal["source"] == "huggingface" else
             rf"(?<![\w.-]){re.escape(repo)}")
    if repo and re.search(rf"{named}(?![\w.-])", text):
        return f"names {signal['repo']}"
    if has_terms:
        return f"its terms: {' '.join(signal['terms'])}"
    whole = " ".join((entry["author"] or "").split()).lower()
    names = {whole} | {a.strip().lower() for a in whole.split(",") if a.strip()}
    for a in signal["authors"]:
        if a.lower() in names:
            return f"by {a}"
    return ""


def _entries(con: sqlite3.Connection) -> list[dict]:
    """The entries, each with ``signals`` (every signal that fetched it) and ``scores`` ({signal: its score row}, a
    history before version 2 has none)."""
    seen: dict[int, set[str]] = {}
    for entry, sig in con.execute("SELECT entry, signal FROM sightings"):
        seen.setdefault(entry, set()).add(sig)
    scores: dict[int, dict[str, dict]] = {}
    if "scores" in _tables(con):
        for r in con.execute("SELECT * FROM scores"):
            scores.setdefault(r["entry"], {})[r["signal"]] = dict(r)
    return [{**dict(r), "signals": seen.get(r["id"], set()), "scores": scores.get(r["id"], {})}
            for r in con.execute("SELECT * FROM entries ORDER BY id")]


# --- the rubric: broad feeds scored by a local model ------------------------------------------------------------------

def words(title: str) -> frozenset[str]:
    """A title's topic: its words of three letters or more, lower-cased, common ones left out."""
    return frozenset(w for w in re.findall(r"[a-z0-9]{3,}", title.lower()) if w not in _STOP)


def same_topic(a: frozenset[str], b: frozenset[str]) -> bool:
    return bool(a and b) and len(a & b) / len(a | b) >= TOPIC_SIMILAR


def ollama_url() -> str:
    host = (os.environ.get(OLLAMA_ENV) or OLLAMA_DEFAULT).strip().rstrip("/")
    return host if "://" in host else f"http://{host}"


SYSTEM = ('You score one item against a reader\'s rubric. Answer only JSON: {"score": <integer 0 to 10>, "why": '
          '"<one short sentence>"}.')


def _post(url: str, body: dict) -> bytes:
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json", "User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=SCORE_TIMEOUT_S) as resp:   # noqa: S310 (the owner's model host)
        return resp.read(MAX_BYTES)


def ask_model(model: str, rubric: str, entry: dict, post=_post) -> tuple[int, str]:
    """One entry scored by the local model (Ollama's chat API, JSON out, temperature 0, no thinking): (0 to 10, why).
    An answer that is not that JSON raises WatchError."""
    body = {"model": model, "stream": False, "think": False, "format": "json",
            "options": {"temperature": 0, "num_predict": 200},
            "messages": [{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": f"Rubric: {rubric}\n\nItem title: {entry['title']}\n"
                                                     f"Item summary: {entry.get('summary') or '-'}"}]}
    url = ollama_url() + "/api/chat"
    raw = net.call(f"http:{urlsplit(url).hostname or 'ollama'}", lambda: post(url, body))
    try:
        content = json.loads(raw.decode("utf-8"))["message"]["content"]
        out = json.loads(content)
        score = int(out["score"])
    except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise WatchError(f"the model answered no score ({type(exc).__name__})") from exc
    if not 0 <= score <= 10:
        raise WatchError(f"the model answered {score}, not 0 to 10")
    return score, " ".join(str(out.get("why") or "").split())[:200]


def _model_refused() -> str:
    """'' when the model's host stays on the machine or is one the owner listed for the egress guard, else why
    not: the rubric and the entries would leave it."""
    from . import config, egress
    host = urlsplit(ollama_url()).hostname or ""
    if host in egress.LOCAL_HOSTS:
        return ""
    try:
        allow = egress.settings(config.load().data)["allow"]
    except Exception:   # noqa: BLE001 (no brain config: nothing listed)
        allow = []
    if egress.allowed(f"web:{host}", allow):
        return ""
    return (f"{OLLAMA_ENV} names {host}, not this machine: the rubric and the entries would leave it; list "
            f"web:{host} in config.json guards.egress.allow")


def score(store: Path, project: str, only: list[str] | None = None, *, ask=ask_model) -> list[dict]:
    """Score the entries of each rubric signal (props.rubric) that the graph cannot place: no other signal matches
    them. Newest first, :data:`MAX_SCORED` per signal and run; an entry whose title is the same topic as one scored
    (:func:`same_topic`) takes its score without a call; the ``quota`` best at or above the ``threshold`` are kept.
    One row per signal {signal, status (scored, skipped, failed), scored, kept, same_topic, line}."""
    sigs = signals(store)
    if only:
        unknown = sorted(set(only) - {s["id"] for s in sigs})
        if unknown:
            raise WatchError(f"{', '.join(unknown)}: not an active WatchSignal of {store}")
    broad = [s for s in sigs if s["rubric"] and (not only or s["id"] in only)]
    others = [s for s in sigs if not s["rubric"]]
    refused = _model_refused()
    con = connect(db_path(project))
    at = _stamp(faults.now().astimezone(timezone.utc))
    rows = []
    try:
        entries = _entries(con)
        for s in broad:
            row = {"signal": s["id"], "status": "scored", "scored": 0, "kept": 0, "same_topic": 0, "line": ""}
            rows.append(row)
            if refused:
                row.update(status="skipped", line=refused)
                continue
            mine = [e for e in entries if s["id"] in e["signals"] and s["id"] not in e["scores"]
                    and not any(why(o, e) for o in others)]
            mine.sort(key=lambda e: (e["published"] or e["fetched"], e["id"]), reverse=True)
            topics = [(words(e["title"]), e["id"], sc["score"], sc["why"]) for e in entries
                      for sig, sc in e["scores"].items() if sig == s["id"]]
            done: list[dict] = []
            for e in mine[:MAX_SCORED]:
                w = words(e["title"])
                twin = next((t for t in topics if same_topic(w, t[0])), None)
                if twin:
                    done.append({"entry": e["id"], "score": twin[2], "why": f"same topic as #{twin[1]}",
                                 "topic": twin[1]})
                    row["same_topic"] += 1
                    continue
                try:
                    sc, reason = ask(s["model"], s["rubric"], e)
                except net.Unavailable as exc:
                    row.update(status="failed", line=exc.line)
                    break
                except (WatchError, OSError, http.client.HTTPException) as exc:
                    row.update(status="failed", line=" ".join(str(exc).split())[:240] or type(exc).__name__)
                    break
                done.append({"entry": e["id"], "score": sc, "why": reason, "topic": None})
                topics.append((w, e["id"], sc, reason))
                row["scored"] += 1
            best = sorted((d for d in done if d["topic"] is None and d["score"] >= s["threshold"]),
                          key=lambda d: (-d["score"], d["entry"]))[:s["quota"]]
            kept = {d["entry"] for d in best}
            with con:
                con.executemany("INSERT OR IGNORE INTO scores (entry, signal, score, why, model, topic, kept, at) "
                                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                [(d["entry"], s["id"], d["score"], d["why"], s["model"], d["topic"],
                                  int(d["entry"] in kept), at) for d in done])
            row["kept"] = len(kept)
            over = sum(1 for d in done if d["topic"] is None and d["score"] >= s["threshold"]) - len(kept)
            row["line"] = (row["line"] or
                           f"{row['scored']} scored by {s['model']}, {row['same_topic']} same topic, "
                           f"{len(kept)} kept at {s['threshold']}/10 or more" +
                           (f", {over} over the quota of {s['quota']}" if over > 0 else ""))
    finally:
        con.close()
    return rows


def match(store: Path, project: str) -> list[dict]:
    """The matches not yet recorded in the project's history: {entry, url, title, signal, node, action (as
    written), why}; [] when the history is empty or missing."""
    sigs = signals(store)
    con = connect(db_path(project), write=False)
    if con is None:
        return []
    try:
        done = {(r[0], r[1], r[2]) for r in con.execute("SELECT entry, signal, node FROM matches")}
        out = []
        for e in _entries(con):
            for s in sigs:
                w = why(s, e)
                if not w:
                    continue
                for node in s["watched"] or [s["id"]]:
                    if (e["id"], s["id"], node) not in done:
                        out.append({"entry": e["id"], "url": e["url"], "title": e["title"], "published":
                                    e["published"], "signal": s["id"], "node": node, "action": s["action"], "why": w})
    finally:
        con.close()
    return out


def _proposal_id(title: str, key: str) -> str:
    from .premises import slugify
    h = hashlib.sha256(key.encode("utf-8")).hexdigest()[:6]
    return f"wi-watch-{slugify(title, 40) or 'entry'}-{h}"


def plan_line(m: dict) -> str:
    a = shown("action", m["action"])
    act = {"propose-item": "propose an item", "revisit-question": f"open a question on {m['node']}",
           "library-record": "a source record, once brain library exists (kept unapplied)",
           "digest-only": "keep for the digest", OTHER: f"keep for the digest (action {m['action']!r} unknown)"}[a]
    return f"{m['signal']} -> {m['node']}: {m['title']} <{m['url']}> ({m['why']}): {act}"


def apply(store: Path, project: str, today: str = "") -> list[dict]:
    """Record every new match and apply its signal's action (see the module's « Match »): the matches, each with
    its ``outcome`` and ``applied`` (the date, '' for a library record left for the library)."""
    found = match(store, project)
    today = today or faults.now().date().isoformat()
    con = connect(db_path(project))
    proposed: dict[str, str] = {}
    try:
        for m in found:
            a = shown("action", m["action"])
            applied = today
            if a == "propose-item":
                key = url_key(m["url"])
                nid = proposed.get(key) or _proposal_id(m["title"], key)
                if key not in proposed and nid not in graph.node_index(store):
                    props = {"idea": f"brain watch, {today}: {m['signal']} matched {m['url']} ({m['why']})",
                             "priority_proposed": "P3", "watch_signal": m["signal"], "watch_url": m["url"],
                             "watched": m["node"]}
                    graph.add_item(store, nid, f"Look at: {m['title']}"[:160], props=props, today=today)
                    m["outcome"] = f"proposed {nid}"
                else:
                    m["outcome"] = f"proposed already: {nid}"
                proposed[key] = nid
            elif a == "revisit-question":
                index = graph.node_index(store)
                node = index.get(m["node"], (None, {}))[1]
                have = str(_props(node).get("open") or "")
                if not node:
                    m["outcome"] = f"{m['node']} is not a node of this store: nothing written"
                elif have:
                    m["outcome"] = f"{m['node']} has a question open already"
                else:
                    text = (f"brain watch, {today}: {m['title']} <{m['url']}> ({m['signal']}, {m['why']}): does it "
                            f"reopen {m['node']}? evidence, not a switch")
                    graph.set_item(store, m["node"], [f"props.open={text}"])
                    m["outcome"] = f"props.open set on {m['node']}"
            elif a == "library-record":
                applied, m["outcome"] = "", "waits for brain library (wi-brain-reference-library)"
            else:
                m["outcome"] = "kept for the digest"
            m["applied"] = applied
            with con:
                con.execute("INSERT OR IGNORE INTO matches (entry, signal, node, action, why, matched, applied, "
                            "outcome) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (m["entry"], m["signal"], m["node"], m["action"], m["why"], today, applied or None,
                             m["outcome"]))
    finally:
        con.close()
    return found


# --- reading ---------------------------------------------------------------------------------------------------------

def history(project: str, *, signal: str = "", since: str = "", limit: int = 50) -> dict:
    """The history's entries, newest first, each with its matches and its rubric scores: {path, version, entries:
    [...], runs: [...]}."""
    path = db_path(project)
    con = connect(path, write=False)
    doc = {"path": str(path), "version": 0, "entries": [], "runs": []}
    if con is None:
        return doc
    tables = _tables(con)
    try:
        doc["version"] = con.execute("PRAGMA user_version").fetchone()[0]
        q, args = "SELECT * FROM entries", []
        where = []
        if signal:
            where.append("(signal = ? OR id IN (SELECT entry FROM matches WHERE signal = ?))")
            args += [signal, signal]
        if since:
            where.append("(fetched >= ? OR published >= ?)")
            args += [since, since]
        q += (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY published DESC, id DESC LIMIT ?"
        for r in con.execute(q, (*args, max(1, limit))):
            e = {k: r[k] for k in ("id", "url", "title", "author", "published", "source", "signal", "fetched", "doi",
                                   "arxiv")}
            e["matches"] = [dict(m) for m in con.execute(
                "SELECT signal, node, action, why, matched, applied, outcome FROM matches WHERE entry = ? "
                "ORDER BY signal, node", (r["id"],))]
            e["scores"] = [dict(s) for s in con.execute(
                "SELECT signal, score, why, model, topic, kept FROM scores WHERE entry = ? ORDER BY signal",
                (r["id"],))] if "scores" in tables else []
            doc["entries"].append(e)
        doc["runs"] = [dict(r) for r in con.execute("SELECT signal, at, status, new, seen FROM runs ORDER BY signal")]
    finally:
        con.close()
    return doc


def status(store: Path, project: str) -> dict:
    """The signals with their last run: {signals: [...], history}."""
    sigs = signals(store)
    con = connect(db_path(project), write=False)
    runs = {}
    if con is not None:
        try:
            runs = {r["signal"]: dict(r) for r in con.execute("SELECT signal, at, status, new, seen FROM runs")}
        finally:
            con.close()
    for s in sigs:
        s["last"] = runs.get(s["id"], {})
    return {"signals": sigs, "history": str(db_path(project))}


def render_status(doc: dict) -> list[str]:
    if not doc["signals"]:
        return ["no active WatchSignal in this store: brain item add watch-<slug> --type WatchSignal --prop "
                "source=github-releases --prop repo=owner/name --file nodes/tech.yaml --edges-file edges/tech.yaml, "
                "then brain item link TECH watched_by watch-<slug> --edges-file edges/tech.yaml"]
    out = []
    for s in doc["signals"]:
        what = s["repo"] or s["feed"] or s["query"] or "-"
        src = s["source"] if shown("source", s["source"]) != OTHER else f"{s['source']} (other)"
        act = s["action"] if shown("action", s["action"]) != OTHER else f"{s['action']} (other)"
        last = s["last"]
        when = f"last {last['status']} {last['at']}" if last else "never fetched"
        out.append(f"{s['id']}  {src} {what}  -> {act}  watched by {', '.join(s['watched']) or '-'}  ({when})")
    out.append(f"history: {doc['history']}")
    return out


def render_history(doc: dict) -> list[str]:
    if not doc["entries"]:
        return [f"no entry in {doc['path']}: brain watch fetch"]
    out = []
    for e in doc["entries"]:
        out.append(f"{(e['published'] or e['fetched'])[:10]}  {e['title']}  <{e['url']}>  ({e['signal']})")
        for s in e.get("scores") or []:
            kept = "kept" if s["kept"] else "not kept"
            out.append(f"    {s['signal']} scored {s['score']}/10 by {s['model']}, {kept}: {s['why']}")
        for m in e["matches"]:
            out.append(f"    -> {m['node']} [{m['action']}] {m['why']}: {m['outcome'] or 'recorded'}")
    return out


def window(project: str, since: str, until: str) -> dict:
    """The digest's watch section (wi-brain-tech-watch-digest): the entries fetched from ``since`` to ``until``
    (days, both included), by the node their matches reached, newest first: {entries (the count), nodes: [{node,
    entries: [{title, url, published, fetched, signal, action, outcome}]}], unmatched (fetched in the window, no match
    recorded yet)}. An empty dict when the project has no history."""
    con = connect(db_path(project), write=False)
    if con is None:
        return {}
    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "entries" not in tables:
            return {}
        rows = [dict(r) for r in con.execute(
            "SELECT * FROM entries WHERE substr(fetched, 1, 10) BETWEEN ? AND ? "
            "ORDER BY coalesce(nullif(published, ''), fetched) DESC, id DESC", (since[:10], until[:10]))]
        matched = {r["id"]: [dict(m) for m in con.execute(
            "SELECT signal, node, action, outcome FROM matches WHERE entry = ? "
            "ORDER BY node, action = 'digest-only', signal", (r["id"],))]   # the match that acted first
            if "matches" in tables else [] for r in rows}
    finally:
        con.close()
    nodes: dict[str, list[dict]] = {}
    for r in rows:
        here: set[str] = set()
        for m in matched[r["id"]]:
            if m["node"] in here:   # one line per entry and node, whichever of its signals matched
                continue
            here.add(m["node"])
            nodes.setdefault(m["node"], []).append(
                {"title": r["title"], "url": r["url"], "published": r["published"], "fetched": r["fetched"],
                 "signal": m["signal"], "action": m["action"], "outcome": m["outcome"]})
    order = sorted(nodes, key=lambda n: (-len(nodes[n]), n))
    return {"entries": len(rows), "nodes": [{"node": n, "entries": nodes[n]} for n in order],
            "unmatched": sum(1 for r in rows if not matched[r["id"]])}


def since_days(days: int) -> str:
    return _stamp(faults.now().astimezone(timezone.utc) - timedelta(days=days))
