"""``brain serve``'s plan, document and cockpit reads (wi-brain-api-reads, spec-brain-frontend §2.1; docs/serve.md):
what :mod:`brain.readapi` answers on :data:`READS`, one function each. ``brain.readapi`` keeps the request, the token,
the personal sphere, the cache and the envelope; a read here takes the project and gives its ``data``.

Each is the command's own ``--json`` document, or a part of it, made by the functions the command calls:

- ``/v1/status``: ``brain status --quick --json``, its alerts counted; its quota is the last one written on this machine;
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
left out, and the answer says so (a null, ``left_out``, or the document's own ``error``). What the engine keeps to
read faster (``<BRAIN_HOME>/cache``) may be written, as by any read. Git is run read only, on this machine: what
the pinned release of the engine holds (brain.releasedeps), and the checkout a session's folder belongs to. A text (a
journal entry, an ADR, a spec) that names a node of the personal sphere is left out whole, as a message is in the
queue, and so is a file declared confidential or stricter or placed under a personal project (:class:`Shown`); the
envelope's ``withheld`` counts them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import reads, scopes

ADR, SPEC = "/v1/adr/{id}", "/v1/specs/{id}"
BY_ID = {"/v1/adr/": ADR, "/v1/specs/": SPEC}
# each path's parameters beside ``project``, each given once
PARAMS = {"/v1/status": (), "/v1/next": (), "/v1/milestones": (), "/v1/forecast": (),
          "/v1/features": ("status", "domain", "repo", "module", "value"), "/v1/journal": ("last",), ADR: (),
          SPEC: ("section", "toc"), "/v1/cockpit": ()}
READS = tuple(PARAMS)
# seconds an answer is kept when it also reads what the watch does not look at: the ledgers, the alert events, the
# transcripts, the engine's clone (the pinned release), what the machine can start now (/v1/next's lots.caps: its
# memory, the working sessions, the quota), a spec wherever its node puts it (0: read at each request, never kept)
FRESH = {"/v1/status": 60.0, "/v1/next": 30.0, "/v1/milestones": 300.0, "/v1/cockpit": 10.0, SPEC: 0.0}
NOT_READ = "not read by brain serve (brain next reads it)"
UNREAD = ("forecast", "merged", "session_asks", "delivered", "look_at")   # /v1/next: null
LONG = ("items", "past", "inputs")   # /v1/forecast leaves out: a row per item, the past bars, the inputs' digests
SESSION = ("session_id", "project", "state", "role", "model", "effort", "context", "budget", "ctx_pct",
           "ctx_step", "output_tokens", "cost_usd", "last_write", "age_s", "kids", "kids_live")   # no title, no folder
PLAN = ("step", "total", "done")   # a session's plan in numbers: a step's words are its own


class Missing(Exception):
    """Nothing to answer with: a 404, its text for a person."""


class Withheld(Exception):
    """A document that names a node of the personal sphere, or that its class or its place keeps back: a 403."""


@dataclass
class Shown:
    """What an answer may show beside its project's own class: no file another rule keeps, no text that names a node of
    the personal sphere. ``withheld`` counts what one answer left out, and the envelope says it."""
    private: scopes.Ids
    tree: object
    cfg: object                      # config.json's: its classes.stores
    places: list                     # (a project's root, resolved; its name), every one the registry places
    withheld: int = 0
    declared: list | None = None     # the declared stores; None when one of them, or the
                                     # file, does not read (every file is kept)

    def __post_init__(self):
        from . import classes
        block = self.cfg.data.get("classes")
        stores, errors = classes.stores(self.cfg)
        said = block.get("stores") if isinstance(block, dict) else None
        self.declared = None if self.cfg.error or errors and len(stores) < (len(said) if isinstance(said, dict) else 1) else stores

    def names(self, *texts) -> bool:
        return any(self.private.named_in(str(t)) for t in texts if t)

    def whole_sphere(self) -> None:
        """Before a text is looked at: the ids it must not name are all known, else it is refused."""
        if self.private.unread:
            raise reads.ReadError("a project of the personal sphere cannot be read in full on this machine, so no text "
                                  "can be checked against it: journal, decisions and specs are not served")

    def keeps(self, name: str, file: Path) -> bool:
        """Whether ``file``, read for project ``name``, is kept back: declared confidential or stricter
        (config.json classes.stores), or under the root of a project of the personal sphere. Both the path given and
        the file it leads to are looked at."""
        from . import classes
        if self.declared is None:
            return True
        real = file.resolve()
        over = [(len(root.parts), n) for root, n in self.places if real.is_relative_to(root)]
        nearest = {n for depth, n in over if depth == max(over)[0]}
        if name not in nearest and any(scopes.personal(self.tree, n) for n in nearest):
            return True
        top, found = self.cfg.root, []
        for path, base in ((file, top), (real, top.resolve())):
            if path.is_relative_to(base):
                found.append(classes.store_of(self.declared, path.relative_to(base).as_posix(), top))
        found += [next((s for base, s in classes.machine_bases(self.declared) if real.is_relative_to(base)), None)]
        return any(s is not None and s.rank >= classes.RANK["confidential"] for s in found)

    def keeps_log(self, name: str, log: Path) -> bool:
        """Whether one of a log's files (the legacy one, its fragments) is kept back: then the whole log is, since a
        fragment may continue another's entry."""
        return any(self.keeps(name, f) for f in [log, *sorted(log.with_suffix("").glob("*.md"))] if f.is_file())

    def clean(self, data):
        """``data`` with each text that names a personal node replaced by null, a key that does dropped, and counted."""
        if isinstance(data, str) and self.names(data):
            self.withheld += 1
            return None
        if isinstance(data, list):
            return [self.clean(v) for v in data]
        if isinstance(data, dict):
            kept = {k: v for k, v in data.items() if not self.names(k)}
            self.withheld += len(data) - len(kept)
            return {k: self.clean(v) for k, v in kept.items()}
        return data


def _store(p, memo: dict):
    """Every store of ``p`` read as one (brain.status), kept with the graphs the watch drops."""
    from . import status
    key = ("resume", p.name)
    if key not in memo:
        memo[key] = status._store(p)
    return memo[key]


def _alerts(got: dict) -> dict:
    """A project's open alerts (brain.status.alerts_of) as level, source and how many: a subject or a message may name
    a session, a branch or another project's work."""
    if "error" in got:
        return {"error": "the alerts could not be read (brain alerts says why)"}
    by: dict[tuple, int] = {}
    for a in got["alerts"]:
        key = (a.get("level"), a.get("source"))
        by[key] = by.get(key, 0) + 1
    return {"open": got["open"], "counts": got["counts"], "last_pass": got["last_pass"],
            "alerts": [{"level": level, "source": source, "count": n} for (level, source), n in by.items()],
            **({"unread": sorted(got["unread"])} if got.get("unread") else {})}


def status(p, root: Path, memo: dict, private: scopes.Ids) -> dict:
    """``brain status --quick --json`` of one project, its alerts counted (:func:`_alerts`); the quota as last written
    (the command computes and writes it), without the items of every project a full ``brain usage quota`` adds."""
    from . import depprobes, quiet, quota
    from . import status as of
    probes = depprobes.last()
    counts = of.queues([p], True, False, root, private)
    row = of.collect(p, quick=True, queue=counts.get(p.name), sched={}, st=_store(p, memo))
    return {"status": 1, "projects": [{**row, "alerts": _alerts(row["alerts"])}],
            "quota": {k: v for k, v in quota.load_status().items() if k not in ("now", "v", "live", "queue")},
            "memory": of.memory_of(root), "quiet": quiet.summary([p]),
            "probes": {k: probes[k] for k in ("host", "at", "probes", "errors")}}


def next_(p, root: Path, tree) -> dict:
    """``brain next --json`` from the graph and the pinned release. The claims are on a remote: the document's own
    ``claims.error`` says they were not read, so an item shown startable may be held by another worker."""
    from . import (ageing, claims, config, faults, hosted, lots, planclaims, priorities, ready, releasedeps, reviewowed,
                   waves)
    scope = hosted.for_command(p, root)
    if any(scopes.personal(tree, name) for name in (*scope.chain, scope.owner)):
        raise Withheld(f"the backlog of {p.name} is held by a project of the personal sphere: brain next, in a "
                       "terminal, reads it")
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
    saved = of.load_latest(p.name)
    return {**{k: v for k, v in saved.items() if k not in LONG}, "left_out": [k for k in LONG if k in saved]} \
        if saved else None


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


def journal(p, last: int, shown: Shown) -> list[dict]:
    """The journal's last entries, oldest first, those that name a personal node left out and counted."""
    shown.whole_sphere()
    try:
        entries = reads.journal_last(p.journal, last)
    except reads.ReadError:
        raise Missing(f"{p.name} has no journal here") from None
    if shown.keeps_log(p.name, p.journal):
        raise Withheld(f"the journal of {p.name} is kept back by its class or its place: brain journal last, in a "
                       "terminal, reads it")
    out = [e for e in entries if not shown.names(e["title"], e["text"])]
    shown.withheld += len(entries) - len(out)
    return out


def adr(p, stores: list[Path], ref: str, shown: Shown) -> dict:
    """An ADR, or those that decide a node. One that names a personal node, or whose log is kept back, is left out and
    counted, its title among the inherited ones too; withheld whole when none is left."""
    missing = Missing(f"no such ADR or node in {p.name}")
    shown.whole_sphere()
    if ref in shown.private:
        raise missing
    try:
        out = reads.adr_show(p, p.root, stores, ref)
    except reads.ReadError:
        if _known(stores, ref):   # the node is there: its store does not load
            raise reads.ReadError(f"the graph of {p.name} does not load (brain check, run in it, says why)") from None
        raise missing from None
    if (out["node"] or {}).get("id") in shown.private:   # an alias answered to one
        raise missing
    kept = [log for log in reads.logs(p) if shown.keeps_log(p.name, log)]
    texts = {e["id"]: e for e in reads.adr_entries(p)} if out["inherited"] or kept else {}

    def hidden(e: dict) -> bool:
        entry = texts.get(e["id"]) or e
        file = p.root / entry["file"] if entry.get("file") else None   # None: in no log read, maybe in one kept back
        return any(file in (None, log) or file.parent == log.with_suffix("") for log in kept) \
            or shown.names(e["id"], e.get("title"), entry.get("title"), entry.get("text"))

    rows = {k: [e for e in out[k] if not hidden(e)] for k in ("adrs", "inherited")}
    if out["adrs"] and not rows["adrs"]:
        raise Withheld("this decision names a node of the personal sphere, or its log is kept back: brain adr show, in "
                       "a terminal, reads it")
    shown.withheld += sum(len(out[k]) - len(rows[k]) for k in rows)
    return {**out, **rows}


def _known(stores: list[Path], ref: str) -> bool:
    """Whether a store's files hold the node ``ref``, or cannot say it: one of them does not parse."""
    from . import graph
    try:
        return reads._node_entry(stores, ref) is not None
    except graph.unreadable():
        return True


def spec(p, stores: list[Path], ref: str, section: str, toc: bool, shown: Shown) -> dict:
    """A spec by its node's id. The whole document is looked at, whatever the part asked: a section or the headings of
    one that is withheld would say what it holds."""
    missing = Missing(f"no such spec in {p.name}, or its document is not on this machine")
    shown.whole_sphere()
    hit = reads._node_entry(stores, ref)
    if not hit or hit[1].get("type") != "Spec" or {ref, hit[1].get("id")} & shown.private:
        raise missing
    nid = str(hit[1]["id"])
    try:
        whole = reads.spec_show(p.root, stores, nid)
        if not whole["file"].endswith(".md"):
            raise missing
    except (reads.ReadError, OSError, UnicodeDecodeError):
        raise missing from None
    if shown.keeps(p.name, p.root / whole["file"]) or shown.names(whole["text"], whole["file"]):
        raise Withheld("this spec names a node of the personal sphere, or is kept back by its class or its place: brain "
                       "spec show, in a terminal, reads it")
    if not (section or toc):
        return whole
    try:
        return reads.spec_show(p.root, stores, nid, section, toc=toc)
    except reads.ReadError:
        raise Missing(f"no such section in {nid}: toc=1 lists them") from None


def cockpit(p, root: Path, memo: dict, sessions, private: scopes.Ids) -> dict:
    """The cockpit's panels of one project as counts and states: the queue by kind and by band, the open alerts as the
    files tell them (no probe), the milestones, the frontier, and the sessions of the last hours (``sessions``, a
    brain.cockpit.Sessions kept between two reads): each one's state and numbers, its plan's too, no title, folder,
    branch or step's words."""
    from . import alerts
    from . import cockpit as of
    from . import status as st_
    st = _store(p, memo)
    rows = sessions.rows({p.name})
    skipped = {"skipped": st_.QUICK}
    return {"cockpit": 1, "scope": p.name, "read_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "panels": {
                "queue": st_.queues([p], True, False, root, private).get(p.name) or {},
                "alerts": _alerts(st_.alerts_of(p, {"audit": skipped, "stacks": skipped, "code_index": skipped}, None,
                                                {}, alerts.state_load())),
                "milestones": st_.milestones(st),
                "frontier": of.frontier_rows(st),
                "sessions": {"hours": sessions.hours,
                             "by_state": {s: sum(r["state"] == s for r in rows) for s in of.STATES},
                             "rows": [{**{k: r.get(k) for k in SESSION},
                                       "plan": {k: (r.get("plan") or {}).get(k) for k in PLAN}} for r in rows]}}}
