"""``brain serve``: the brain's resident read API on loopback, the public contract ``brain-api/v1``
(wi-brain-api-serve, spec-brain-frontend §2; docs/serve.md).

A read through the ``brain`` command starts a process and loads the graph each time (6 to 42 s on a loaded machine);
this server loads each project's graph once, keeps its answers, and reads them again when the project's files change
(a watch of their sizes and modification times, every ``--watch`` seconds, as the cockpit's). It answers GET and HEAD
only, with JSON; no endpoint runs a command, writes a record or answers a question.

**Endpoints** (:data:`PATHS`), each per project (``?project=<id>`` of the registry; default: the project the server
runs in):

- ``/v1/health``: the engine's version and whether a graph is loaded; the one path served without the token;
- ``/v1/projects``: the registry's projects (id, title; a project of the personal sphere marked, without its title);
- ``/v1/items``: ``brain items --json``'s rows, with its filters (``status``, ``priority``, ``prop``, ``text``,
  ``type``, ``milestone``, ``wave``, ``repo``, ``all``, ``limit``; a repeatable one repeated);
- ``/v1/items/<id>``: ``brain item show --json`` without the history (git is not read);
- ``/v1/queue``: ``brain queue --json`` v1 without the transcripts' denied calls (``--no-transcripts``); ``all=1``:
  every project's, as ``--all``;
- ``/v1/decisions/pending``: ``brain decision pending --json``; ``all=1``: every project's;
- ``/v1/status``, ``/v1/next``, ``/v1/milestones``, ``/v1/forecast``, ``/v1/features``, ``/v1/journal``,
  ``/v1/adr/<id>``, ``/v1/specs/<id>``, ``/v1/cockpit``: the plan, the documents and the cockpit's panels (brain.apireads says each);
- ``/v1/structure``: a project in numbers only (:func:`structure`), the one read a project of the personal sphere has.

**The envelope**: ``{v: "brain-api/v1", generated_at, project, source_mtime, data}``, ``data`` the command's own
``--json`` document for the same read, or the server's own for health, projects, structure and cockpit (``project`` null
for a read of no project or of all of them; ``redacted``, when present, the count of lines the secret scan dropped;
``withheld``, when present, the count of entries and texts left out for the personal sphere or their class;
``unchecked``, when present, the count of personal projects this machine cannot read in full). **An
error**: ``{v, error: {status, code, message}}`` with the HTTP status. A reader ignores a key it does not know; an
endpoint or a key added is additive, a key removed or renamed is a ``brain-api/v2`` served beside v1
(schemas/brain-api.schema.json, the contract ``brain-api`` of brain.contracts).

**Security** (spec-brain-frontend §2.2): it binds a loopback address only; a request whose ``Host`` or ``Origin`` is
not loopback, or whose ``Sec-Fetch-Site`` is neither ``same-origin`` nor ``none``, is refused (403) before anything is
read; any method but GET and HEAD answers 405; every path but ``/v1/health`` needs the machine's token
(``Authorization: Bearer``, brain.ipcauth; the file read on each request, so a rotation revokes at once; 401); a path
outside :data:`PATHS` 404, an unknown or malformed parameter 400; a project id is looked up in the registry, never used
as a path; a project of the personal sphere (under the scope tree's sphere ``personal``, or with a class floor of
confidential or stricter) is refused (403) everywhere but on ``/v1/structure``, which answers counts; no CORS header; a request body over 1 MB
413; a connection silent for 30 s closed; every answer through the secret scan (brain.secretscan). No secret is an
endpoint.

Nothing here starts on its own: ``brain serve`` runs in the foreground of whoever launched it (the hub page's bridge
starts it as its child while the page is served, and ``--parent-pid`` makes it exit with that parent).
"""

from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import re
import sys
import threading
import time
import traceback
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from . import __version__, apireads, ipcauth, scopes, secretscan

API = "brain-api/v1"
DEFAULT_PORT = 8792            # brain mcp serve --http takes 8791
MAX_BODY = 1_000_000
MAX_QUERY = 2_000              # characters of a query string
SOCKET_TIMEOUT = 30.0          # seconds a connection may stay silent
WATCH_S = 2.0                  # seconds between two looks at the watched files (the cockpit's re-read)
UNREAD_S = 5.0                 # seconds the personal sphere's ids are kept while a store of it cannot be read
HOT_MAX = 32                   # answers read again after a change, before anyone asks (the last ones asked)
ANSWERS_MAX = 64               # answers kept per project (the oldest dropped first): a search box asks many
FETCH_SITES = ("same-origin", "none")
STRUCTURE = "/v1/structure"    # the one path a project of the personal sphere is answered on
PATHS = ("/v1/health", "/v1/projects", "/v1/items", "/v1/items/{id}", "/v1/queue", "/v1/decisions/pending",
         STRUCTURE, *apireads.READS)
BY_ID = {"/v1/items/": "/v1/items/{id}", **apireads.BY_ID}   # the paths whose last step is a node's id
ERROR_CODES = {400: "bad_request", 401: "unauthorized", 403: "forbidden", 404: "not_found",
               405: "method_not_allowed", 413: "payload_too_large", 500: "internal_error"}

PROJECT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:#@+=%/-]{0,199}")          # a node's id, decoded once (fullmatch): looked
CLIMBS = re.compile(r"(?:^|[/:])\.{0,2}(?:/|$)")                     # up in the graph, never a path; one that climbs, or
#                                                                     holds an empty step, is refused all the same
WORD = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:?+-]{0,63}$")          # a status, priority, type, milestone, wave, repo
STATUSES = ("todo", "doing", "blocked", "done", "dropped")
FLAGS = {"1": True, "true": True, "yes": True, "0": False, "false": False, "no": False}

# Each endpoint's parameters: name -> (repeatable, validator). Anything else is a 400.
ITEM_FILTERS = {"status": True, "priority": True, "prop": True, "text": False, "type": True, "milestone": True,
                "wave": False, "repo": False, "all": False, "limit": False}
PARAMS = {"/v1/health": set(), "/v1/projects": set(), "/v1/items": {"project", *ITEM_FILTERS},
          "/v1/items/{id}": {"project"}, "/v1/queue": {"project", "all"},
          "/v1/decisions/pending": {"project", "all"}, STRUCTURE: {"project"},
          **{path: {"project", *names} for path, names in apireads.PARAMS.items()}}


class ApiError(Exception):
    """A request refused: its HTTP status and what to tell the reader (``code`` defaults to the status's)."""

    def __init__(self, status: int, message: str, code: str = ""):
        super().__init__(message)
        self.status, self.message, self.code = status, message, code or ERROR_CODES.get(status, "error")


def iso(ts: float | None = None) -> str:
    return datetime.fromtimestamp(time.time() if ts is None else ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def envelope(data, project: str | None, source_mtime: float | None, generated_at: str | None = None,
             withheld: int = 0, unchecked: int = 0) -> dict:
    """An answer of brain-api/v1: ``data`` passed through the secret scan, ``redacted`` its dropped lines, if any;
    ``withheld``: the entries and the texts left out of it, if any (brain.apireads.Shown); ``unchecked``: the projects
    of the personal sphere whose ids could not all be read, if any (brain.scopes.Ids)."""
    data, dropped = secretscan.clean(data)
    out = {"v": API, "generated_at": generated_at or iso(), "project": project,
           "source_mtime": None if source_mtime is None else iso(source_mtime), "data": data}
    if dropped:
        out["redacted"] = dropped
    if withheld:
        out["withheld"] = withheld
    if unchecked:
        out["unchecked"] = unchecked
    return out


def error_body(status: int, message: str, code: str = "") -> dict:
    return {"v": API, "error": {"status": status, "code": code or ERROR_CODES.get(status, "error"),
                                "message": secretscan.clean(message)[0]}}


# --- the request: path and parameters ---------------------------------------------------------------------------------

def route(raw_path: str) -> tuple[str, str]:
    """(the endpoint of :data:`PATHS`, the id of ``/v1/items/<id>`` and its like or ''); ApiError 404 for any other
    path. An id is one step of the path: its slashes (a Doc's, a Test's, a Workflow's) come percent-encoded (``%2F``), and it is
    decoded once."""
    path = urlsplit(raw_path).path
    if path in PATHS:
        return path, ""
    for head, endpoint in BY_ID.items():
        step = path[len(head):] if path.startswith(head) else ""
        nid = unquote(step)
        if "/" not in step and ID.fullmatch(nid) and not CLIMBS.search(nid):
            return endpoint, nid
    raise ApiError(404, "no such endpoint; brain-api/v1 serves " + ", ".join(PATHS))


def params(raw_path: str, endpoint: str) -> dict[str, list[str]]:
    """The query's parameters, each a list; ApiError 400 for an unknown one, a repeated single one or a long query."""
    query = urlsplit(raw_path).query
    if len(query) > MAX_QUERY:
        raise ApiError(400, f"a query is at most {MAX_QUERY} characters")
    try:
        got = parse_qs(query, keep_blank_values=True, strict_parsing=False, max_num_fields=64)
    except ValueError as exc:
        raise ApiError(400, f"the query does not parse: {exc}") from None
    allowed = PARAMS[endpoint]
    unknown = sorted(set(got) - allowed)
    if unknown:
        raise ApiError(400, f"{endpoint} takes {', '.join(sorted(allowed)) or 'no parameter'}, not "
                            f"{', '.join(unknown)}")
    for name, values in got.items():
        if len(values) > 1 and not (endpoint == "/v1/items" and ITEM_FILTERS.get(name, False)):
            raise ApiError(400, f"{name} is given once")
        for v in values:
            if len(v) > 300:
                raise ApiError(400, f"{name}: at most 300 characters")
    return got


def flag(got: dict, name: str) -> bool:
    value = (got.get(name) or ["0"])[0].strip().lower()
    if value not in FLAGS:
        raise ApiError(400, f"{name} is 1 or 0")
    return FLAGS[value]


def words(got: dict, name: str, rx: re.Pattern = WORD, allowed: tuple = ()) -> list[str]:
    out = []
    for v in got.get(name) or []:
        v = v.strip()
        if not rx.match(v) or (allowed and v not in allowed):
            raise ApiError(400, f"{name}: {v!r} is not one" + (f" of {', '.join(allowed)}" if allowed else ""))
        out.append(v)
    return out


def _props(got: dict) -> dict:
    """``prop``'s filters: key -> None (the key is set) or the text its value contains."""
    props = {}
    for p in got.get("prop") or []:
        key, sep, value = p.partition("=")
        if not WORD.match(key.strip()):
            raise ApiError(400, f"prop: {key!r} is not a prop's name")
        props[key.strip()] = value if sep else None
    return props


def _limit(got: dict, name: str = "limit", default: str = "0") -> int:
    limit = (got.get(name) or [default])[0].strip()
    if not re.fullmatch("[0-9]{1,6}", limit) or int(limit) > 100_000:
        raise ApiError(400, f"{name} is a whole number (0: all)")
    return int(limit)


def item_filters(got: dict) -> dict:
    """``brain items``' keyword arguments (brain.reads.items) and the limit, from the query's filters."""
    text = (got.get("text") or [""])[0].strip()
    wave = (words(got, "wave") or [""])[0]
    repo = (words(got, "repo") or [""])[0]
    return {"statuses": words(got, "status", allowed=STATUSES) or None, "every": flag(got, "all"),
            "priorities": words(got, "priority") or None, "repo": repo or None, "props": _props(got) or None,
            "text": text or None, "types": words(got, "type") or None, "wave": wave,
            "milestones": words(got, "milestone") or None, "limit": _limit(got)}


# --- the projects: the registry, the personal sphere, the watched files -----------------------------------------------

def _scan(d: Path, pattern: re.Pattern, recurse: bool, out: list) -> None:
    """(path, size, mtime_ns) of the files of ``d`` whose name matches; os.scandir's entries (no extra stat on
    Windows)."""
    try:
        with os.scandir(d) as it:
            for e in it:
                try:
                    if e.is_dir(follow_symlinks=False):
                        if recurse and not e.name.startswith("."):
                            _scan(Path(e.path), pattern, True, out)
                    elif pattern.search(e.name):
                        st = e.stat()
                        out.append((e.path, st.st_size, st.st_mtime_ns))
                except OSError:
                    continue
    except OSError:
        return


YAML = re.compile(r"\.ya?ml$")
MD = re.compile(r"\.md$")


def watched(p, others=(), files=()) -> list[tuple[str, int, int]]:
    """What a project's reads depend on: its stores (every YAML, the module registry and waves included), the
    registry's other stores (``others``: a graph loads the nodes of theirs its edges name), its DDRs, its notes and
    specs (the logs and the journals, with their fragments' folders, the specs' questions), its last forecast, the owner's queue order
    (BRAIN_HOME) and ``files`` (the registry, the scope tree, config.json). Sorted: the signature a change is told by."""
    from . import forecast, paths
    out: list = []
    for s in [*p.stores, *others]:
        _scan(s, YAML, True, out)
    for f in files:
        _scan(Path(f).parent, re.compile("^" + re.escape(Path(f).name) + "$"), False, out)
    _scan(p.root / "records" / "ddr", YAML, False, out)
    _scan(p.root / "notes", MD, False, out)
    _scan(p.root / "docs" / "specs", MD, True, out)
    for log in {Path(f) for f in [*(getattr(p, "journals", None) or []), *(getattr(p, "decision_logs", None) or [])]}:
        _scan(log.parent, re.compile("^" + re.escape(log.name) + "$"), False, out)
        _scan(log.with_suffix(""), MD, True, out)
    _scan(forecast.folder(p.name), re.compile(r"^latest\.json$"), False, out)
    _scan(paths.ledger_dir(), re.compile(r"^queue-.*\.jsonl$"), False, out)
    return sorted(set(out))


def _absent(path: Path) -> bool:
    try:
        os.stat(path)
    except (FileNotFoundError, NotADirectoryError):
        return True
    except OSError:
        return False
    return False


def whole(p):
    """``p`` with the stores the rest of the engine reads for it (brain.projects.stores_of): one registered with
    ``stores: []`` holds its root's notes/graph, when there is one (one this account cannot look at is kept)."""
    from . import projects
    if p.stores:
        return p
    q = copy.copy(p)
    q.stores = [s for s in projects.stores_of(p) if not _absent(s)]
    return q


@dataclass
class Seen:
    """One reading of the registry and the scope tree, for all that a request or a look of the watch asks of them."""
    reg: dict
    tree: object

    def personal(self, name: str) -> bool:
        return scopes.personal(self.tree, name)


@dataclass
class Inputs:
    """What every project's reads also depend on: every store of the registry, those of the personal sphere's projects
    among them (a change there is seen, its time is no other project's), and the files that declare them."""
    stores: list
    private: frozenset
    files: list


@dataclass
class Cached:
    """A project's state: its files' signature, the graphs loaded for it (brain.reads.memoized) and its answers."""
    sig: tuple = ()
    newest: float | None = None
    memo: dict = field(default_factory=dict)
    answers: dict = field(default_factory=dict)   # key -> (the signatures it was made from, its JSON bytes, when)
    hot: list = field(default_factory=list)       # the keys asked, the last first
    names: set = field(default_factory=set)       # of the all=1 answers: the projects they were made from


class _Unsaid(io.TextIOBase):
    """Within: what this thread writes on stderr is counted (``lines``), never shown, since a read's notes name the
    store and its nodes; the other threads' lines (the request log) still go out."""

    def __init__(self):
        self.lines, self.thread, self.out = 0, threading.get_ident(), sys.stderr

    def write(self, text: str) -> int:
        if threading.get_ident() != self.thread:
            return self.out.write(text)
        self.lines += text.count("\n")
        return len(text)

    def flush(self) -> None:
        self.out.flush()

    def __enter__(self):
        self.out, sys.stderr = sys.stderr, self
        return self

    def __exit__(self, *exc) -> None:
        sys.stderr = self.out


class Reader:
    """The reads of brain-api/v1 over the registry of ``root``, each answer kept until its project's files change.
    One read computes at a time (``compute``: the research_graph engine redirects the process's stdout while it runs);
    a kept answer is served without waiting for it."""

    def __init__(self, root: Path, watch_s: float = WATCH_S):
        self.root, self.watch_s = Path(root), watch_s
        self.compute = threading.Lock()
        self.state_lock = threading.Lock()
        self.cache: dict[str, Cached] = {}
        self.day = date.today()
        self.ids: tuple = ((), 0.0, None)   # (the stores' files as read, when, private_ids' answer)
        self.sessions: tuple = ((), None)   # (the registry's file as read, the cockpit's transcripts: _sessions)

    # the registry, read on each request (a few milliseconds): a project added or moved is seen at once
    def registry(self) -> dict:
        from . import projects
        try:
            return projects.load(self.root)
        except (OSError, ValueError) as exc:
            raise ApiError(500, f"the registry does not load: {exc}") from None

    def tree(self):
        return scopes.load(self.root)

    def seen(self) -> Seen:
        return Seen(self.registry(), self.tree())

    def inputs(self, seen: Seen) -> Inputs:
        from . import config, projects
        cfg = config.load(self.root)
        files = [f for f in (projects.registry_file(self.root), cfg.file, scopes.scopes_file(cfg)) if f]
        held = {n: whole(q).stores for n, q in seen.reg.items()}
        return Inputs([s for stores in held.values() for s in stores],
                      frozenset(s for n, stores in held.items() if seen.personal(n) for s in stores), files)

    def private_ids(self) -> scopes.Ids:
        """The ids the stores of the personal sphere's projects hold: never in an answer, even as another store's
        foreign node (a cross-store edge) or an alias (FE-3). Kept, with what it takes to look for them in a text,
        until a store or the registry changes; :data:`UNREAD_S` at most while one cannot be read."""
        seen = self.seen()
        inputs, now = self.inputs(seen), time.monotonic()
        files: list = [(str(s), os.path.isdir(s / "nodes"), 0) for s in inputs.stores]
        for s in inputs.stores:
            _scan(s, YAML, True, files)
        for f in inputs.files:
            _scan(Path(f).parent, re.compile("^" + re.escape(Path(f).name) + "$"), False, files)
        sig, (was, at, ids) = tuple(sorted(set(files))), self.ids
        if ids is None or was != sig or (ids.unread and now - at >= UNREAD_S):
            ids = scopes.personal_ids({n: whole(q) for n, q in seen.reg.items()}, seen.tree)
            self.ids = sig, now, ids
        return ids

    def default(self) -> str:
        from . import resume
        p = resume.project_for(self.root)
        return p.name if p.registered else ""

    def project(self, got: dict, endpoint: str = "", seen: Seen | None = None):
        """The project a request names (its ``project``, else the server's own), checked against the registry and the
        personal sphere, whose projects :data:`STRUCTURE` alone answers."""
        name = (got.get("project") or [""])[0].strip() or self.default()
        if not name:
            raise ApiError(400, "project is required: this server runs in no registered project")
        if not PROJECT.match(name):
            raise ApiError(400, "project is a registry id")
        seen = seen or self.seen()
        if name not in seen.reg:
            raise ApiError(404, f"no project {name} in the registry")
        if endpoint != STRUCTURE and seen.personal(name):
            raise ApiError(403, f"{name} belongs to the personal sphere: brain serve answers it by its structure only "
                                f"({STRUCTURE}?project={name})", "personal_sphere")
        return seen.reg[name]

    def shared(self, seen: Seen) -> list:
        """The registered projects outside the personal sphere whose root exists: what ``all=1`` reads."""
        return [p for n, p in seen.reg.items() if not seen.personal(n) and os.path.isdir(p.root)]

    # the watch
    def refresh(self, name: str, p, inputs: Inputs) -> Cached:
        """The project's state, its answers dropped when a watched file changed (or the day did: a rank ages)."""
        p = whole(p)
        others = [s for s in inputs.stores if s not in p.stores]
        files = watched(p, others, inputs.files)
        sig = tuple(files)
        hidden = tuple(str(s) + os.sep for s in others if s in inputs.private)
        today = date.today()
        with self.state_lock:
            c = self.cache.get(name)
            if c is None or c.sig != sig or today != self.day:
                newest = max((f[2] for f in files if not f[0].startswith(hidden)), default=None)
                c = self.cache[name] = Cached(sig=sig, newest=None if newest is None else newest / 1e9,
                                              hot=c.hot if c is not None else [])
            if today != self.day:
                self.day = today
                for other in self.cache.values():
                    other.answers.clear()
            return c

    def loaded(self) -> list[str]:
        with self.state_lock:
            return sorted(n for n, c in self.cache.items() if n != "*" and (c.memo or c.answers))

    def answer(self, endpoint: str, nid: str, got: dict) -> tuple[int, bytes]:
        """(200, the envelope's JSON) of one read, kept or computed; ApiError when refused."""
        if endpoint == "/v1/health":
            return 200, _dump(envelope({"engine": __version__, "api": API, "graph_loaded": bool(self.loaded())},
                                       None, None))
        if endpoint == "/v1/projects":
            return 200, _dump(envelope(self.projects(), None, None))
        every = endpoint in ("/v1/queue", "/v1/decisions/pending") and flag(got, "all")
        seen = self.seen()
        if every:
            targets, inputs = self.shared(seen), self.inputs(seen)
            states = [(p.name, p, self.refresh(p.name, p, inputs)) for p in targets]
            key = (endpoint, "all")
            return 200, self._kept_or_made("*", key, states, lambda: self._all(endpoint, targets, states))
        p = self.project(got, endpoint, seen)
        c = self.refresh(p.name, p, self.inputs(seen))
        key = (endpoint, nid, tuple(sorted((k, tuple(v)) for k, v in got.items() if k != "project")))
        body = self._kept_or_made(p.name, key, [(p.name, p, c)], lambda: self._one(endpoint, nid, got, p, c))
        if endpoint == STRUCTURE:   # kept as its counts alone, stamped when asked: the time of a change is not said
            body = _dump(envelope(json.loads(body), p.name, None))
        return 200, body

    def _kept_or_made(self, owner: str, key, states, make) -> bytes:
        with self.state_lock:
            hit = self._hit(owner, key, states)
        if hit is not None:
            return hit
        with self.compute:
            with self.state_lock:   # another request may have made it while this one waited
                hit = self._hit(owner, key, states)
            if hit is not None:
                return hit
            body = make()
        if apireads.FRESH.get(key[0]) == 0:   # read at each request: never kept, never made before anyone asks
            return body
        with self.state_lock:
            holder = self._holder(owner, states)
            if owner == "*":
                holder.names.update(n for n, _, _ in states)
            holder.answers.pop(key, None)
            holder.answers[key] = (tuple(c.sig for _, _, c in states), body, time.monotonic())
            while len(holder.answers) > ANSWERS_MAX:   # the oldest first (a dict keeps its insertion order)
                holder.answers.pop(next(iter(holder.answers)))
            holder.hot = [key, *[k for k in holder.hot if k != key]][:HOT_MAX]
        return body

    def _holder(self, owner: str, states) -> Cached:
        if owner == "*":
            return self.cache.setdefault("*", Cached())
        return states[0][2]

    def _hit(self, owner: str, key, states) -> bytes | None:
        holder = self.cache.get("*") if owner == "*" else states[0][2]
        got = holder.answers.get(key) if holder is not None else None
        if got is None or got[0] != tuple(c.sig for _, _, c in states):
            return None
        fresh = apireads.FRESH.get(key[0])   # it also reads what the watch does not look at: kept a while only
        if fresh is not None and time.monotonic() - got[2] >= fresh:
            return None
        return got[1]

    def projects(self) -> dict:
        tree = self.tree()
        rows = []
        for name, p in sorted(self.registry().items()):
            if scopes.personal(tree, name):
                rows.append({"id": name, "personal": True})
            else:
                rows.append({"id": name, "title": getattr(p, "title", "") or "", "personal": False})
        return {"default": self.default() or None, "projects": rows}

    def _one(self, endpoint: str, nid: str, got: dict, p, c: Cached) -> bytes:
        from . import decisions, queue, reads
        held = whole(p)
        stores = [s for s in held.stores if os.path.isfile(s / "schema.yaml")]   # False when unreadable
        if endpoint == STRUCTURE:
            if not os.path.isdir(p.root) or len(stores) < len(held.stores):   # a part of it read as the whole would be a lie
                raise ApiError(404, f"{p.name} is not on this machine in full (its root or one of its stores is "
                                    "missing): no count is given", "not_here")
            memo = {} if scopes.personal(self.tree(), p.name) else c.memo   # the graph of a personal one is not kept
            said, failed = _Unsaid(), ""
            try:
                with said, reads.memoized(memo):
                    data = structure(held, stores)
            except Exception as exc:   # noqa: BLE001 - its text may quote the store: its type alone is said
                failed = type(exc).__name__
            if failed or said.lines:
                print(f"brain serve: {STRUCTURE} of {p.name}: {failed or 'read'}, {said.lines} line(s) unsaid (brain "
                      "check, run in it, says them)", file=sys.stderr)
            if failed:
                raise ApiError(500, f"the structure of {p.name} could not be read (brain check, run in it, says why)",
                               "read_failed")
            return _dump(data)
        if endpoint.startswith("/v1/items") and any(not _absent(s / "schema.yaml") for s in held.stores
                                                    if s not in stores):   # there, but not readable: never left out
            raise ApiError(500, f"a store of {p.name} cannot be read by this account", "read_failed")
        private = self.private_ids()
        if endpoint in apireads.PARAMS:
            return self._read(endpoint, nid, got, held, stores, c, private)
        if endpoint == "/v1/items/{id}" and nid in private:
            raise ApiError(404, f"no such node in {p.name}")
        reads_of = {"/v1/items": lambda: _items(p, stores, got, private),
                    "/v1/items/{id}": lambda: _item(p, stores, nid, private),
                    "/v1/queue": lambda: queue.build(p, transcripts=False, hidden=private),
                    "/v1/decisions/pending": lambda: decisions.pending(p, decisions.KINDS)}
        with reads.memoized(c.memo):
            try:
                data = reads_of[endpoint]()
            except reads.ReadError as exc:
                raise ApiError(500, str(exc), "read_failed") from None
        return _dump(envelope(scopes.scrub(data, private), p.name, c.newest, unchecked=len(private.unread)))

    def _sessions(self):
        """The transcripts the cockpit read, kept between two reads (brain.cockpit.Sessions); new ones once the
        registry changed, which says what project a session's folder belongs to."""
        from . import cockpit, projects, queue
        sig = cockpit.signature([f for f in [projects.registry_file(self.root)] if f])
        if self.sessions[1] is None or self.sessions[0] != sig:
            self.sessions = sig, cockpit.Sessions(queue.Placer(list(self.registry().values())))
        return self.sessions[1]

    def _read(self, endpoint: str, nid: str, got: dict, p, stores: list[Path], c: Cached, private: scopes.Ids) -> bytes:
        """One of brain.apireads' answers, its refusals said as this API's."""
        from . import config, features, projects, reads
        if not os.path.isdir(p.root) or len(stores) < len(p.stores):
            raise ApiError(404, f"{p.name} is not on this machine in full (its root or one of its stores is missing)",
                           "not_here")
        for name, allowed in (("status", features.STATUSES), ("value", features.VALUES)):   # the others are free text
            words(got, name, allowed=allowed)
        shown = apireads.Shown(private, self.tree(), config.load(self.root),
                               [(q.root.resolve(), q.name) for q in projects.guarded(self.root)])
        last, toc, section = _limit(got, "last", "1"), flag(got, "toc"), (got.get("section") or [""])[0].strip()
        if toc and section:
            raise ApiError(400, "section or toc, not both")
        made = {"/v1/status": lambda: apireads.status(p, self.root, c.memo, private),
                "/v1/next": lambda: apireads.next_(p, self.root, shown.tree),
                "/v1/milestones": lambda: apireads.milestones(p, self.root, c.memo),
                "/v1/forecast": lambda: apireads.forecast(p),
                "/v1/features": lambda: apireads.features(p, stores, got),
                "/v1/journal": lambda: apireads.journal(p, last, shown),
                apireads.ADR: lambda: apireads.adr(p, stores, nid, shown),
                apireads.SPEC: lambda: apireads.spec(p, stores, nid, section, toc, shown),
                "/v1/cockpit": lambda: apireads.cockpit(p, self.root, c.memo, self._sessions(), private)}
        with reads.memoized(c.memo):
            try:
                data = made[endpoint]()
            except apireads.Missing as exc:
                raise ApiError(404, str(exc)) from None
            except apireads.Withheld as exc:
                raise ApiError(403, str(exc), "personal_sphere") from None
            except reads.ReadError as exc:
                raise ApiError(500, str(exc), "read_failed") from None
        data = shown.clean(scopes.scrub(data, private))
        return _dump(envelope(data, p.name, c.newest, withheld=shown.withheld, unchecked=len(private.unread)))

    def _all(self, endpoint: str, targets: list, states) -> bytes:
        from . import decisions, queue
        private = self.private_ids()
        if endpoint == "/v1/queue":
            data = [d for d in queue.collect(targets, transcripts=False, hidden=private)
                    if d["project"] != queue.OUTSIDE]
        else:
            data = [decisions.pending(p, decisions.KINDS) for p in targets]
        newest = max((c.newest for _, _, c in states if c.newest is not None), default=None)
        return _dump(envelope(scopes.scrub(data, private), None, newest, unchecked=len(private.unread)))

    def watch_once(self) -> int:
        """One look at the projects already read: those whose files changed get their last-asked answers again
        (before anyone asks); how many answers were made."""
        made = 0
        with self.state_lock:
            names = [n for n in self.cache if n != "*"]
        try:
            seen = self.seen()
            inputs = self.inputs(seen)
        except ApiError:
            return made
        with self.state_lock:   # the all=1 answers that hold a project that left, or moved into the sphere
            every = self.cache.get("*")
            if every is not None and any(n not in seen.reg or seen.personal(n) for n in every.names):
                del self.cache["*"]
        for name in names:
            p = seen.reg.get(name)
            if p is None:   # gone from the registry
                with self.state_lock:
                    self.cache.pop(name, None)
                continue
            if seen.personal(name):   # maybe moved into the sphere since: its counts alone stay
                with self.state_lock:
                    kept = self.cache.get(name)
                    if kept is not None:
                        kept.answers = {k: v for k, v in kept.answers.items() if k[0] == STRUCTURE}
                        kept.hot = [k for k in kept.hot if k[0] == STRUCTURE]
                        kept.memo = {}
            with self.state_lock:
                before = self.cache[name].sig if name in self.cache else None
            c = self.refresh(name, p, inputs)
            if before is None or c.sig == before:
                continue
            for key in list(c.hot):
                endpoint, nid, items = key
                try:
                    got = {k: list(v) for k, v in items}
                    self._kept_or_made(name, key, [(name, p, c)],
                                       lambda e=endpoint, i=nid, g=got, pr=p, st=c: self._one(e, i, g, pr, st))
                    made += 1
                except Exception:   # noqa: BLE001 - a request will say why
                    continue
        return made


def _items(p, stores: list[Path], got: dict, private: set[str]) -> list[dict]:
    """``brain items --json``'s rows of the project's stores, without a foreign node of the personal sphere."""
    from . import reads
    f = item_filters(got)
    limit = f.pop("limit")
    rows: list = []
    for store in stores:
        rows += reads.items(p.root, store, **f)
    rows = [r for r in rows if r.get("id") not in private]
    return rows[:limit] if limit else rows


def _item(p, stores: list[Path], nid: str, private: set[str]) -> dict:
    """``brain item show --json`` without its history; 404 for no node, or one of the personal sphere (an alias may
    answer to one), the asked id never echoed."""
    from . import reads
    try:
        detail, _ = reads.item(p.root, stores, nid, git=False)
    except reads.ReadError as exc:
        if "no such node" in str(exc):
            raise ApiError(404, f"no such node in {p.name}") from None
        raise
    if detail.get("id") in private:
        raise ApiError(404, f"no such node in {p.name}")
    return {**detail, "history": None}


def structure(p, stores: list[Path]) -> dict:
    """A project in numbers (FE-3): its own items by status, its milestones and how many are reached, the decisions
    that wait on the owner (None when a store's could not be read). The keys are fixed and every value is a count: a
    status this engine does not know is counted as ``other``, its name unsaid, and so no title, text or id is here."""
    from . import decisions, reads
    items, milestones = {}, {}   # id -> status: an item two stores hold counts once
    for store in stores:
        for r in reads.items(p.root, store, every=True, types=("WorkItem", "Milestone")):
            if not r.get("store"):   # a foreign node is another project's
                (milestones if r.get("type") == "Milestone" else items).setdefault(r["id"], r.get("status"))
    counts = dict.fromkeys((*STATUSES, "other"), 0)
    for status in items.values():
        counts[status if status in STATUSES else "other"] += 1
    pending = decisions.pending(p, decisions.KINDS)
    known = not any("error" in s for s in pending["stores"])
    return {"items": counts,
            "milestones": {"total": len(milestones), "reached": sum(s == "reached" for s in milestones.values())},
            "decisions": {"waiting": pending["waiting_on_owner"] if known else None}}


def _dump(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str).encode("utf-8")


# --- HTTP -------------------------------------------------------------------------------------------------------------

class _Handler(BaseHTTPRequestHandler):
    server_version = "brain-serve"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    timeout = SOCKET_TIMEOUT

    def log_message(self, fmt, *args):   # the request line and status only, never a header
        print(f"brain serve: {self.address_string()} {fmt % args}", file=sys.stderr)

    def _send(self, status: int, body: bytes, head: bool = False, headers: dict | None = None) -> None:
        self.send_response(status)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if status >= 400:   # a refused request's body may be unread: never reuse the connection after it
            self.send_header("Connection", "close")
            self.close_connection = True
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body and not head:
            self.wfile.write(body)

    def _fail(self, exc: ApiError, head: bool = False, headers: dict | None = None) -> None:
        self._send(exc.status, _dump(error_body(exc.status, exc.message, exc.code)), head, headers)

    def _drain(self) -> bool:
        """Read a request's body, if it has one (up to MAX_BODY: a server that closes with it unread resets the
        connection on Windows); False when it is larger (413)."""
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return True
        if length > MAX_BODY:
            return False
        if length > 0:
            try:
                self.rfile.read(length)
            except OSError:
                pass
        return True

    def _gate(self, method: str) -> None:
        """ApiError for a request that may not reach a read: Host, Origin, Sec-Fetch-Site, size, method, token."""
        if not ipcauth.is_loopback(ipcauth.host_of(self.headers.get("Host"))) or \
                not ipcauth.origin_ok(self.headers.get("Origin")):
            raise ApiError(403, "only a loopback Host and Origin are served")
        if self.headers.get("Transfer-Encoding"):   # a body this server would not read: refused, the connection closed
            raise ApiError(400, "a request body in chunks is refused")
        site = self.headers.get("Sec-Fetch-Site")
        if site is not None and site.strip().lower() not in FETCH_SITES:
            raise ApiError(403, "a cross-site request is refused (Sec-Fetch-Site)")
        if not self._drain():
            raise ApiError(413, f"a request is at most {MAX_BODY} bytes")
        if method not in ("GET", "HEAD"):
            raise ApiError(405, "brain-api/v1 is read only: GET and HEAD")
        if urlsplit(self.path).path == "/v1/health":
            return
        if not ipcauth.authorized(self.headers.get("Authorization"), ipcauth.read() or ""):
            # the file read on each request: a rotated token revokes the old one at once, a deleted one refuses all
            raise ApiError(401, "the machine's token is required (brain ipc token)")

    def _handle(self, method: str) -> None:
        head = method == "HEAD"
        try:
            self._gate(method)
            endpoint, nid = route(self.path)
            got = params(self.path, endpoint)
            status, body = self.server.reader.answer(endpoint, nid, got)
        except ApiError as exc:
            extra = {}
            if exc.status == 405:
                extra["Allow"] = "GET, HEAD"
            elif exc.status == 401:
                extra["WWW-Authenticate"] = 'Bearer realm="brain"'
            self._fail(exc, head, extra)
            return
        except Exception as exc:   # noqa: BLE001 - a read that breaks answers 500, the server stays up
            at = traceback.extract_tb(exc.__traceback__)[-1]   # its text may quote a store: its type and its place only
            print(f"brain serve: {type(exc).__name__} at {Path(at.filename).name}:{at.lineno}", file=sys.stderr)
            self._fail(ApiError(500, "the read failed; brain serve's log says where"), head)
            return
        self._send(status, body, head)

    def do_GET(self):
        self._handle("GET")

    def do_HEAD(self):
        self._handle("HEAD")

    def do_POST(self):
        self._handle("POST")

    do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_POST


class HTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, reader: Reader, host: str, port: int):
        self.reader = reader
        if ":" in host:
            import socket
            self.address_family = socket.AF_INET6
        super().__init__((host, port), _Handler)


def make(root: Path, host: str = "127.0.0.1", port: int = DEFAULT_PORT, watch_s: float = WATCH_S) -> HTTPServer:
    """The server, bound but not serving yet; ValueError for an address that is not loopback, TokenError when the
    machine has no token (it never serves unauthenticated)."""
    if not ipcauth.is_loopback(host):
        raise ValueError(f"brain serve binds a loopback address only, not {host}: a reader on another machine is the "
                         "remote face's (behind its own authentication), not this server's")
    ipcauth.require()
    return HTTPServer(Reader(root, watch_s), host, port)


def _watch(httpd: HTTPServer, stop: threading.Event, parent: int) -> None:
    """Every ``watch_s`` seconds: the changed projects' answers made again; the server shut down when ``parent`` (a
    pid, 0: none) has exited."""
    from .filelock import pid_alive
    while not stop.wait(httpd.reader.watch_s):
        if parent and not pid_alive(parent):
            # shut down first: a parent that read stderr through a pipe took it along, and a write to a pipe whose
            # reader died raises, which would end this thread and leave the server running on, an orphan
            httpd.shutdown()
            with contextlib.suppress(Exception):
                print(f"brain serve: its parent {parent} exited: stopping", file=sys.stderr, flush=True)
            return
        with contextlib.suppress(Exception):
            httpd.reader.watch_once()


def serve(root: Path, host: str = "127.0.0.1", port: int = DEFAULT_PORT, watch_s: float = WATCH_S,
          parent: int = 0, out=None) -> int:
    """Serve in the foreground: one JSON line on ``out`` (stdout) once bound, ``{v, url, pid}``, for the process that
    started it; the default project's items and queue read at once, so the first page waits less."""
    httpd = make(root, host, port, watch_s)
    bound = httpd.server_address[1]
    url = f"http://{'[' + host + ']' if ':' in host else host}:{bound}"
    print(f"brain serve: {API} on {url}/v1/ (token: {ipcauth.token_file()})", file=sys.stderr)
    out = out or sys.stdout
    print(json.dumps({"v": API, "url": url, "pid": os.getpid()}), file=out, flush=True)
    stop = threading.Event()
    threading.Thread(target=_warm, args=(httpd.reader,), daemon=True).start()
    threading.Thread(target=_watch, args=(httpd, stop, parent), daemon=True).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        httpd.server_close()
    return 0


def _warm(reader: Reader) -> None:
    with contextlib.suppress(Exception):
        for endpoint in ("/v1/items", "/v1/queue"):
            reader.answer(endpoint, "", {})
