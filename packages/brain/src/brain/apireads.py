"""``brain serve``'s plan, document and cockpit reads (wi-brain-api-reads, spec-brain-frontend §2.1; docs/serve.md):
what :mod:`brain.readapi` answers on :data:`READS`, one function each. ``brain.readapi`` keeps the request, the token,
the personal sphere, the cache and the envelope; a read here takes the project and gives its ``data``.

Each is the command's own ``--json`` document, or a part of it, made by the functions the command calls:

- ``/v1/status``: ``brain status --quick --json``; its quota is the last one written on this machine;
- ``/v1/next``: ``brain next --json`` without the merges, the release check, the claims and the transcripts
  (:data:`UNREAD`);
- ``/v1/milestones``: the Milestones tab's three views, the ``plan`` panel of ``brain tui --json``: the tree
  (brain.planviews), ``bands`` (brain.planbands) and ``path``, the document of ``brain milestone path --json``;
- ``/v1/forecast``: the last ``brain forecast`` saved, without its rows per item (:data:`LONG`); null when none is;
- ``/v1/features``: ``brain features list --json``, with its filters;
- ``/v1/journal``: ``brain journal last N --json``;
- ``/v1/adr/<id>``: ``brain adr show --json``, by an ADR's id or the id of a node it decides;
- ``/v1/specs/<id>``: ``brain spec show --json``, by the id of a Spec node alone: no path is taken;
- ``/v1/cockpit``: the cockpit's panels as counts and states (:func:`cockpit`).

Nothing here runs a brain command, reaches the network, writes a record or computes a forecast: what would need it is
left out, and the answer says so (a null, or the document's own ``error``). Git is run read only, on this machine: what
the pinned release of the engine holds (brain.releasedeps), and the checkout a session's folder belongs to. A text (a
journal entry, an ADR, a spec) that names a node of the personal sphere is left out whole, as a message is in the
queue.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

ADR, SPEC = "/v1/adr/{id}", "/v1/specs/{id}"
BY_ID = {"/v1/adr/": ADR, "/v1/specs/": SPEC}
# each path's parameters beside ``project``, each given once
PARAMS = {"/v1/status": (), "/v1/next": (), "/v1/milestones": (), "/v1/forecast": (),
          "/v1/features": ("status", "domain", "repo", "module", "value"), "/v1/journal": ("last",), ADR: (),
          SPEC: ("section", "toc"), "/v1/cockpit": ()}
READS = tuple(PARAMS)
# seconds an answer is kept when it also reads what the watch does not look at: the ledgers, the alert events, the
# transcripts, the engine's clone (the pinned release), a spec wherever its node puts it (0: read at each request)
FRESH = {"/v1/status": 60.0, "/v1/next": 300.0, "/v1/milestones": 300.0, "/v1/cockpit": 10.0, SPEC: 0.0}
NOT_READ = "not read by brain serve (brain next reads it)"
UNREAD = ("forecast", "merged", "session_asks", "delivered", "look_at")   # /v1/next: null
LONG = ("items", "past", "inputs")   # /v1/forecast leaves out: a row per item, the past bars, the inputs' digests
SESSION = ("session_id", "project", "state", "role", "step", "model", "effort", "context", "budget", "ctx_pct",
           "ctx_step", "output_tokens", "cost_usd", "last_write", "age_s", "kids", "kids_live")   # no title, no folder


class Missing(Exception):
    """Nothing to answer with: a 404, its text for a person."""


class Withheld(Exception):
    """A document that names a node of the personal sphere: a 403."""


def names_private(text: str, private: set[str]) -> bool:
    """Whether ``text`` names a node of ``private`` (the personal sphere's ids), by the words the queue reads."""
    from .queue import NODE_WORD
    return bool(private) and any(w in private or w.rstrip(".:-/") in private for w in NODE_WORD.findall(text))


def _store(p, memo: dict):
    """Every store of ``p`` read as one (brain.status), kept with the graphs the watch drops."""
    from . import status
    key = ("resume", p.name)
    if key not in memo:
        memo[key] = status._store(p)
    return memo[key]


def status(p, root: Path, memo: dict) -> dict:
    """``brain status --quick --json`` of one project; the quota as last written (the command computes and writes
    it)."""
    from . import depprobes, quiet, quota
    from . import status as of
    probes = depprobes.last()
    counts = of.queues([p], True, False, root)
    row = of.collect(p, quick=True, queue=counts.get(p.name), sched={}, st=_store(p, memo))
    return {"status": 1, "projects": [row],
            "quota": {k: v for k, v in quota.load_status().items() if k not in ("now", "v")},
            "memory": of.memory_of(root), "quiet": quiet.summary([p]),
            "probes": {k: probes[k] for k in ("host", "at", "probes", "errors")}}


def next_(p, root: Path) -> dict:
    """``brain next --json`` from the graph and the pinned release. The claims are on a remote: the document's own
    ``claims.error`` says they were not read, so an item shown startable may be held by another worker."""
    from . import (ageing, claims, config, faults, hosted, lots, planclaims, priorities, ready, releasedeps, reviewowed,
                   waves)
    scope = hosted.for_command(p, root)
    root = scope.root or root if scope.hosted else root   # a hosted slice reads its host's records
    on, why = claims.mode(config.load(root).data)
    view = planclaims.View(mode=on, why=why, project=scope.owner, now=faults.now(),
                           error=NOT_READ if on == "on" else "")
    gate = releasedeps.read(root)
    pl = ready.link(planclaims.mark(waves.load(scope.store, root), view), root, scope.store, gate)
    scope.narrow(pl)
    mine = hosted.own_nodes(pl)
    ages = ageing.Ages(ageing.today(), skipped=NOT_READ)   # an item without props.created does not age
    rep = waves.next_report(pl.aged(ages)) | {"host": scope.owner if scope.hosted else ""}
    return rep | {"lots": _lots(scope, root, rep, view, gate), "proposals": priorities.rows(mine, pl.ranker),
                  "claims": view.as_dict(), "ageing": ages.as_dict(), "review_owed": reviewowed.rows(mine),
                  "ready": ready.rows(pl, faults.now().date()), "gate": gate.as_dict(), "errors": [],
                  "scope": scope.as_dict(), **dict.fromkeys(UNREAD)}


def _lots(scope, root: Path, rep: dict, view, gate) -> dict | None:
    """The current wave's lots, as brain next shows them: None without one, or when they cannot be cut."""
    from . import lots
    open_ = scope.hosted and not (rep["current"] or {}).get("open")
    if rep["current"] is None and not open_:
        return None
    try:
        return lots.plan(scope.store, root, "" if open_ else rep["current"]["id"], scope.project, read_merged=False,
                         claims=view, gate=gate, scope=scope, open_=open_).as_dict()
    except Exception:   # noqa: BLE001 - a summary, as in brain next: the waves are answered whatever it says
        return None


def milestones(p, root: Path, memo: dict) -> dict:
    from . import cockpit, forecast
    return cockpit._plan_of(_store(p, memo), forecast.load_latest(p.name), p.name, root)


def forecast(p) -> dict | None:
    from . import forecast as of
    return {k: v for k, v in of.load_latest(p.name).items() if k not in LONG} or None


def features(p, stores: list[Path], got: dict) -> list[dict]:
    """``brain features list --json`` of the project's first store, as the command; its index is made in memory."""
    import sqlite3

    from . import features as of
    from . import graph, projects
    if not stores or not of.has_type(graph.load_schema(stores[0])):
        return []
    try:
        repo = next((r.name for r in projects.repos_of(p) if r.path.resolve() == p.root.resolve()), "")
    except (ValueError, OSError):   # one that cannot be resolved here: the folder's name, as the command
        repo = ""
    db = sqlite3.connect(":memory:")
    try:
        of._fill(db, of.load_store(stores[0], repo or projects._repo_folder(p.root).lower(), coverage=False))
        return of.query_list(db, *(_one(got, k) for k in PARAMS["/v1/features"]))
    finally:
        db.close()


def _one(got: dict, name: str) -> str:
    return (got.get(name) or [""])[0].strip()


def journal(p, last: int, private: set[str]) -> list[dict]:
    """The journal's last entries, oldest first, those that name a personal node left out (fewer are then given)."""
    from . import reads
    try:
        entries = reads.journal_last(p.journal, last)
    except reads.ReadError:
        raise Missing(f"{p.name} has no journal here") from None
    return [e for e in entries if not names_private(f"{e['title']}\n{e['text']}", private)]


def adr(p, stores: list[Path], ref: str, private: set[str]) -> dict:
    from . import reads
    if ref in private:
        raise Missing(f"no such ADR or node in {p.name}")
    try:
        out = reads.adr_show(p, p.root, stores, ref)
    except reads.ReadError:
        raise Missing(f"no such ADR or node in {p.name}") from None
    if (out["node"] or {}).get("id") in private:   # an alias answered to one
        raise Missing(f"no such ADR or node in {p.name}")
    seen = [e for e in out["adrs"] if not names_private(f"{e.get('title')}\n{e.get('text')}", private)]
    if out["adrs"] and not seen:
        raise Withheld("this decision names a node of the personal sphere: brain adr show, in a terminal, reads it")
    return {**out, "adrs": seen}


def spec(p, stores: list[Path], ref: str, section: str, toc: bool, private: set[str]) -> dict:
    """A spec by its node's id. The whole document is looked at, whatever the part asked: a section or the headings of
    one that is withheld would say what it holds."""
    from . import reads
    missing = Missing(f"no such spec in {p.name}, or its document is not on this machine")
    hit = reads._node_entry(stores, ref)
    if not hit or hit[1].get("type") != "Spec" or {ref, hit[1].get("id")} & private:
        raise missing
    nid = str(hit[1]["id"])
    try:
        whole = reads.spec_show(p.root, stores, nid)
        if not whole["file"].endswith(".md"):
            raise missing
    except (reads.ReadError, OSError, UnicodeDecodeError):
        raise missing from None
    if names_private(whole["text"], private):
        raise Withheld("this spec names a node of the personal sphere: brain spec show, in a terminal, reads it")
    if not (section or toc):
        return whole
    try:
        return reads.spec_show(p.root, stores, nid, section, toc=toc)
    except reads.ReadError:
        raise Missing(f"no such section in {nid}: toc=1 lists them") from None


def cockpit(p, root: Path, memo: dict, sessions) -> dict:
    """The cockpit's panels of one project as counts and states: the queue by kind and by band, the open alerts as the
    files tell them (no probe), the milestones, the frontier, and the sessions of the last hours (``sessions``, a
    brain.cockpit.Sessions kept between two reads): each one's state and numbers, no title, folder or branch."""
    from . import alerts
    from . import cockpit as of
    from . import status as st_
    st = _store(p, memo)
    rows = sessions.rows({p.name})
    skipped = {"skipped": st_.QUICK}
    return {"cockpit": 1, "scope": p.name, "read_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "panels": {
                "queue": st_.queues([p], True, False, root).get(p.name) or {},
                "alerts": st_.alerts_of(p, {"audit": skipped, "stacks": skipped, "code_index": skipped}, None, {},
                                        alerts.state_load()),
                "milestones": st_.milestones(st),
                "frontier": of.frontier_rows(st),
                "sessions": {"hours": sessions.hours,
                             "by_state": {s: sum(r["state"] == s for r in rows) for s in of.STATES},
                             "rows": [{k: r.get(k) for k in SESSION} for r in rows]}}}
