"""``brain forecast``'s inputs: :func:`gather` reads a project's store, its DDRs, the ledger and the store's git
history into the model the futures draw from (plain data, what the digest covers): its open items with their
estimates, the milestones, the error ratios, the capacity, the scope's keep rate, the gates, the inflow, the deferred
items and the past (brain.forecast's docstring says what each one is). Split out of brain.forecast, which keeps
every name (wi-brain-engine-debt, batch 8); :func:`gather` runs in steps, each a function of its own.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import cost, diffs, graph, projects, ranking, records, resume, waves
from . import gates as gate_data
from .forecast_settings import (
    CAPACITY_DAYS,
    CLASS_MIN,
    CLOSED,
    DEFERRED,
    FLOW_DAYS,
    PRIORITY_RANK,
    ForecastError,
    settings,
)

_DURATION_RE = gate_data.DURATION_RE   # a trigger's duration words: a calendar gate the store has not written
_LINE_RE = re.compile(r"^\+- \{id: ([\w.-]+), type: WorkItem, status: (\w+)")


def _ts(text) -> datetime | None:
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")) if text else None
    except ValueError:
        return None


def _day(text) -> date | None:
    try:
        return date.fromisoformat(str(text)[:10])
    except ValueError:
        return None


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, timeout=60)
    if res.returncode:
        raise ForecastError(res.stderr.decode("utf-8", "replace").strip() or f"git {args[0]} failed")
    return res.stdout.decode("utf-8", "replace")


# --- the inflow ---

def flow(store: Path, today: date) -> dict:
    """The work items created and closed (done or dropped) a day over the last ``FLOW_DAYS`` days, from the store's
    git history (the first-parent chain: on main, the day a PR landed); {"days": 0} outside git. A node's first line
    (``- {id: X, type: WorkItem, status: S``) dates its creation and its closing; a store written another way is read
    by the engine's timeline (research_graph.history), slower."""
    try:
        top = Path(_git(store, "rev-parse", "--show-toplevel").strip())
        rel = Path(store).resolve().relative_to(top.resolve()).as_posix()
        log = _git(top, *diffs.argv("log", "--first-parent", "--reverse", "-p", "-U0", "--format=%x00%cI",
                                    "--", f"{rel}/nodes" if rel != "." else "nodes"))
    except (ForecastError, OSError, ValueError, subprocess.TimeoutExpired):
        return {"days": 0, "created": 0, "closed": 0}
    created, closed, first, matched = _flow_log(log)
    if not matched and first:
        created, closed = _timeline_flow(store)
    if not first:
        return {"days": 0, "created": 0, "closed": 0}
    start = max(first, today - timedelta(days=FLOW_DAYS - 1))
    days = (today - start).days + 1
    n_in = sum(1 for d in created.values() if start <= d <= today)
    n_out = sum(1 for d in closed.values() if start <= d <= today)
    return {"days": days, "since": start.isoformat(), "created": n_in, "closed": n_out,
            "created_per_day": round(n_in / days, 2), "closed_per_day": round(n_out / days, 2),
            "growing": n_in > n_out, "start": first.isoformat()}


def _flow_log(log: str) -> tuple[dict[str, date], dict[str, date], date | None, bool]:
    """(each item's creation day, each one's closing day, the log's first day, whether a node's first line matched)
    from the store's first-parent log (brain.diffs: the engine's one reader)."""
    created: dict[str, date] = {}
    closed: dict[str, date] = {}
    first, day, matched = None, None, False
    for when, files in diffs.log_records(log):
        ts = _ts(when)
        day = ts.astimezone(timezone.utc).date() if ts else day
        first = first or day
        for line in diffs.lines(files, "+"):
            m = _LINE_RE.match(line)
            if m and day:
                matched = True
                nid, status = m.groups()
                created.setdefault(nid, day)
                if status in CLOSED:
                    closed.setdefault(nid, day)
    return created, closed, first, matched


def _timeline_flow(store: Path) -> tuple[dict, dict]:
    from research_graph import history  # the engine; only for a store not written one node a line

    created, closed = {}, {}
    for e in history.timeline(store, types={"WorkItem"}):
        if e.kind == "created":
            created.setdefault(e.id, e.commit.when.astimezone(timezone.utc).date())
        if e.kind in ("created", "status") and e.new in CLOSED:
            closed.setdefault(e.id, e.commit.when.astimezone(timezone.utc).date())
    return created, closed


# --- the capacity ---

def capacity(rows: list[dict], start: date, today: date) -> dict:
    """{days: [{day, hours, lanes}], ...}: each day of [start, today] (at most ``CAPACITY_DAYS``), the active hours of
    the sessions that served one of the scope's items (a session's active time shared among its days by their
    messages), and its lanes: the active hours over the hours one such session was open, at least 1, at most the
    peak of sessions open together."""
    start = max(start, today - timedelta(days=CAPACITY_DAYS - 1))
    hours = {start + timedelta(days=k): 0.0 for k in range((today - start).days + 1)}
    spans: dict[date, list[tuple[datetime, datetime]]] = {d: [] for d in hours}
    for r in rows:
        if not r.get("served"):
            continue
        _add_hours(r, hours)
        _add_spans(r, spans)
    days = []
    for d in sorted(hours):
        open_h, peak = _open_hours(spans[d])
        lanes = max(1, min(peak, round(hours[d] / open_h))) if open_h and hours[d] else 0
        days.append({"day": d.isoformat(), "hours": round(hours[d], 3), "lanes": lanes})
    return {"days": days, "since": start.isoformat()}


def _add_hours(r: dict, hours: dict[date, float]) -> None:
    """A session's active hours added to its days of ``hours``, shared by their messages (evenly without any)."""
    per = {_day(d): (v.get("messages") or 0) for d, v in (r.get("days") or {}).items()}
    n = sum(per.values())
    for d, m in per.items():
        if d in hours:
            hours[d] += (r.get("active_s") or 0) / 3600 * (m / n if n else 1 / len(per))


def _add_spans(r: dict, spans: dict[date, list[tuple[datetime, datetime]]]) -> None:
    """The part of a session's open span that falls in each day of ``spans``, added to it."""
    a, b = _ts(r.get("start")), _ts(r.get("end"))
    if a and b and b > a:
        for d in spans:
            lo = max(a, datetime(d.year, d.month, d.day, tzinfo=timezone.utc))
            hi = min(b, datetime(d.year, d.month, d.day, tzinfo=timezone.utc) + timedelta(days=1))
            if hi > lo:
                spans[d].append((lo, hi))


def _open_hours(spans: list[tuple[datetime, datetime]]) -> tuple[float, int]:
    """(hours at least one span is open, the most spans open together)."""
    ev = sorted([(a, 1) for a, _ in spans] + [(b, -1) for _, b in spans], key=lambda x: (x[0], x[1]))
    cur = peak = 0
    total, since = 0.0, None
    for t, k in ev:
        if cur == 0 and k > 0:
            since = t
        cur += k
        peak = max(peak, cur)
        if cur == 0 and since is not None:
            total += (t - since).total_seconds() / 3600
            since = None
    return total, peak


# --- the owner's gates and the scope ---

def _ddrs(root: Path) -> list[dict]:
    yaml = graph._yaml()
    out = []
    for f in sorted((root / records.RECORDS_DIR / "ddr").glob("*.yaml")):
        try:
            d = graph.load_yaml_file(f)
        except (OSError, yaml.YAMLError):
            continue
        if isinstance(d, dict) and d.get("id"):
            out.append(d)
    return out


def decision_gates(root: Path, ddrs: list[dict] | None = None) -> tuple[dict[str, list[str]], list[float]]:
    """({item: [the pending blocking DDRs naming it]}, the hours the owner took to answer each answered DDR)."""
    gates: dict[str, list[str]] = {}
    delays = []
    for d in _ddrs(root) if ddrs is None else ddrs:
        asked, answer = _ts((d.get("asked") or {}).get("at")), _ts((d.get("answer") or {}).get("at"))
        if asked and answer and answer >= asked:
            delays.append(round((answer - asked).total_seconds() / 3600, 3))
        if d.get("status") == "pending" and d.get("blocking"):
            for i in (d.get("links") or {}).get("items") or []:
                gates.setdefault(str(i), []).append(d["id"])
    return gates, sorted(delays)


def action_gates(ddrs: list[dict]) -> tuple[dict[str, list[str]], list[float]]:
    """({item: [the pending DDRs of kind action naming it]}: what only the owner may do, a gate whether or not it is
    flagged blocking; the hours the owner took to do each action done (asked to answered))."""
    gates: dict[str, list[str]] = {}
    delays = []
    for d in ddrs:
        if (d.get("kind") or "decision") != "action":
            continue
        asked, answer = _ts((d.get("asked") or {}).get("at")), _ts((d.get("answer") or {}).get("at"))
        if asked and answer and answer >= asked:
            delays.append(round((answer - asked).total_seconds() / 3600, 3))
        if d.get("status") == "pending":
            for i in (d.get("links") or {}).get("items") or []:
                gates.setdefault(str(i), []).append(d["id"])
    return gates, sorted(delays)


def keep_rate(work: list[dict]) -> dict:
    """The share of proposals the owner kept: an item validated (props.validated, or props.priority_validated) or done
    with a proposed priority only,
    against one dropped without a validation; (kept + 1) / (resolved + 2), so that no count gives 0 or 1."""
    kept = dropped = 0
    for n in work:
        p = n.get("props") or {}
        stamped = p.get("validated") or p.get("priority_validated")   # brain item priority's stamp counts too
        if stamped or (n.get("status") == "done" and p.get("priority_proposed") and not p.get("priority")):
            kept += 1
        elif n.get("status") == "dropped" and not stamped:
            dropped += 1
    return {"kept": kept, "dropped": dropped, "rate": round((kept + 1) / (kept + dropped + 2), 4)}


def _priority(props: dict) -> tuple[str, bool]:
    """(P0..P3 or '', proposed): the owner's priority, else the proposed one."""
    p = str(props.get("priority") or "").strip()
    if p in PRIORITY_RANK:
        return p, False
    q = str(props.get("priority_proposed") or "").strip()
    return (q, True) if q in PRIORITY_RANK else ("", True)


def _store_digest(store: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(store.rglob("*.yaml")):
        h.update(f.relative_to(store).as_posix().encode())
        h.update(f.read_bytes().replace(b"\r\n", b"\n"))
    return "sha256:" + h.hexdigest()[:16]


def _digest(data) -> str:
    return "sha256:" + hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False,
                                                 default=str).encode()).hexdigest()[:16]


def _part_of_milestones(nodes: dict[str, dict], edges: list[dict], items) -> dict[str, set[str]]:
    """{item: the Milestones it is part of}, for each of ``items`` that is part of one."""
    by: dict[str, set[str]] = {}
    for e in edges:
        if e.get("type") == "part_of" and e.get("from") in items and (nodes.get(e.get("to")) or {}).get(
                "type") == "Milestone":
            by.setdefault(e["from"], set()).add(e["to"])
    return by


def _parents(nodes: dict[str, dict], edges: list[dict], items) -> dict[str, dict]:
    """{item: {milestone, wave, parents}}: the Milestones each of ``items`` is part of, its thematic one (the first by
    id not of kind wave: an era counts) and its wave apart, so an item in both keeps both. Its wave is the one it is
    in now (brain.waves: the wave its props.carried_to names once the planned one closed without it, else the one it
    is part of), added to its parents when it is not part of it."""
    by = _part_of_milestones(nodes, edges, items)
    plan = waves.Plan(nodes)
    for nid, ms in by.items():
        plan.parents[nid] = sorted(ms)
    out = {}
    for nid in items:
        ms = by.get(nid, set())
        carried = ((nodes.get(nid) or {}).get("props") or {}).get("carried_to")
        if not ms and not carried:
            continue
        wave = plan.wave_of(nid) or ""
        thematic = sorted(m for m in ms if waves.kind(nodes[m]) != waves.WAVE)
        out[nid] = {"milestone": thematic[0] if thematic else "", "wave": wave,
                    "parents": sorted(ms | ({wave} if wave else set()))}
    return out


# --- the model ---

@dataclass
class _Context:
    """What :func:`gather` reads once and its steps read again: the store's nodes and edges as the rows need them,
    the ledger and its history pool, the DDRs and their gates, the ranker, the inflow and the gates' resolver."""
    today: date
    nodes: dict[str, dict]
    work: list[dict]
    status: dict[str, str]
    deps: dict[str, list[str]]
    parents: dict[str, dict]
    led: cost.Ledger
    pool: list
    ddrs: list[dict]
    gates: dict[str, list[str]]
    delays: list[float]
    acts: dict[str, list[str]]
    act_delays: list[float]
    ranker: ranking.Ranker
    flow: dict
    resolver: gate_data.Resolver

    def prepared(self, props: dict) -> list[dict]:
        """The gates a node's props declare, each prepared for the draws (brain.gates)."""
        return [gate_data.prepare(g, today=self.today, resolver=self.resolver, nodes=self.nodes, ddrs=self.ddrs,
                                  work=self.work, flow=self.flow) for g in gate_data.of(props)]


def gather(p: projects.Project, led: cost.Ledger, now: datetime) -> dict:
    """The model's inputs for project ``p``: its items with their estimates, the error ratios, the capacity, the
    scope's keep rate, the gates, the inflow and the deferred items; plain data (what the digest covers)."""
    store = resume.graph_store(p)
    if not store:
        raise ForecastError(f"{p.name}: no graph store")
    st = resume.Store.load(store)
    ctx = _context(p, st, store, led, now.astimezone(timezone.utc).date())
    items, deferred = _item_rows(ctx)
    milestones = _milestone_rows(st, ctx)
    reached = [{"id": m["id"], "reached": str((m.get("props") or {}).get("reached") or "")[:10]}
               for m in st.of_type("Milestone") if m.get("status") == "reached"]
    past = _past(led, ctx.status, {i for m in milestones for i in m["members"]})
    ratios, usd_ratios = _ratios(cost.backtests(led, "active_s")), _ratios(cost.backtests(led))
    cap = _capacity_of(led, ctx.flow, ctx.today)
    commit = _commit(store)
    model = {"project": p.name, "now": now.astimezone(timezone.utc).isoformat(timespec="minutes"),
             "items": items, "deferred": deferred, "milestones": milestones, "reached": reached,
             "ratios": ratios, "usd_ratios": usd_ratios, "history": len(ctx.pool), "capacity": cap,
             "keep": keep_rate(ctx.work), "delays_h": ctx.delays, "action_delays_h": ctx.act_delays, "flow": ctx.flow,
             "past": past}
    model["inputs"] = {"store_commit": commit, "store_digest": _store_digest(store), "model_digest": _digest(model),
                       "settings_digest": _digest(settings())}
    return model


def _context(p: projects.Project, st: resume.Store, store: Path, led: cost.Ledger, today: date) -> _Context:
    """:func:`gather`'s first step: what the store, the DDRs, the ledger and the git history give once."""
    work = st.of_type("WorkItem")
    status = {n["id"]: str(n.get("status") or "") for n in work}
    deps: dict[str, list[str]] = {}
    for e in st.edges:
        if e.get("type") in ("depends_on", "gated_by") and e["from"] in status:
            deps.setdefault(e["from"], []).append(e["to"])
    parents = _parents(st.nodes, st.edges, status)
    pool = cost.history(led)
    ddrs = _ddrs(p.root)
    gates, delays = decision_gates(p.root, ddrs)
    acts, act_delays = action_gates(ddrs)
    ranker = ranking.Ranker(st.nodes, st.edges)   # the value brain next ranks by (features, milestone, unblocks)
    fl = flow(store, today)
    resolver = gate_data.Resolver(p.registry_dir or None, here=(p.name, st.nodes))
    return _Context(today=today, nodes=st.nodes, work=work, status=status, deps=deps, parents=parents, led=led,
                    pool=pool, ddrs=ddrs, gates=gates, delays=delays, acts=acts, act_delays=act_delays,
                    ranker=ranker, flow=fl, resolver=resolver)


def _estimate(ctx: _Context, nid: str) -> dict:
    """An item's estimate from its most alike finished items (brain.cost.raw_estimate): its class, basis, count,
    active hours and dollars (median, p25, p75), None where the pool has none."""
    led = ctx.led
    tgt = cost.target_of(led, nid) if nid in led.items else {"class": "standard", "theme": "", "milestone": "",
                                                                "kind": "build", "chars": 0}
    e = cost.raw_estimate(ctx.pool, tgt)
    hours = {k: round(v / 3600, 4) for k, v in e["active_s"].items()} if e.get("active_s") else None
    usd = {k: round(v, 4) for k, v in e["cost"].items()} if e.get("cost") else None
    return {"class": tgt.get("class") or "standard", "basis": e["basis"], "n": e["n"], "hours": hours, "usd": usd}


def _item_rows(ctx: _Context) -> tuple[list[dict], list[dict]]:
    """(the open items' rows, the deferred items' rows), in the store's order."""
    items, deferred = [], []
    for n in ctx.work:
        s = ctx.status[n["id"]]
        if s not in resume.WORK_OPEN and s != DEFERRED:
            continue
        row = _row(ctx, n, s)
        if s == DEFERRED:
            deferred.append(row)
            continue
        items.append(_open_row(ctx, n, row))
    return items, deferred


def _row(ctx: _Context, n: dict, s: str) -> dict:
    """An item's row as a deferred one keeps it: its title, status, priority, parents and estimate."""
    nid = n["id"]
    pri, proposed = _priority(n.get("props") or {})
    est = _estimate(ctx, nid)
    return {"id": nid, "title": " ".join(str(n.get("title") or "").split())[:120], "status": s,
            "priority": pri, "proposed": proposed,
            **(ctx.parents.get(nid) or {"milestone": "", "wave": "", "parents": []}), **est}


def _open_row(ctx: _Context, n: dict, row: dict) -> dict:
    """An open item's row completed: what its sessions spent, its order, dependencies, DDRs and actions, gates, due
    date, why it cannot be dated, and its default score (value over effort)."""
    nid, s, props = n["id"], row["status"], n.get("props") or {}
    order = props.get("order")
    gs = ctx.prepared(props)
    action = sorted(ctx.acts.get(nid, []))
    row.update(spent_h=round(_spent(ctx.led, nid, s), 4), order=order if isinstance(order, (int, float)) else None,
               deps=_deps_of(ctx, nid, gs),
               ddr=sorted(d for d in ctx.gates.get(nid, []) if d not in action), action=action, gates=gs,
               due=str(props["due"])[:10] if _day(props.get("due")) else "",
               why=_gate_text(s, props, ctx.resolver) or next((f"{g['undated']}" for g in gs if g.get("undated")), ""))
    effort = (row["hours"] or {}).get("median") or 1.0
    value = ctx.ranker.score(nid).value
    row["score"] = round(value / max(effort, 0.25), 4)
    return row


def _spent(led: cost.Ledger, nid: str, s: str) -> float:
    """The active hours an item in progress has spent in its sessions (0 for any other)."""
    if nid in led.items and s == "doing":
        return sum(sh * (r.get("active_s") or 0) for r, sh in led.items[nid].sessions) / 3600
    return 0.0


def _deps_of(ctx: _Context, nid: str, gs: list[dict]) -> list[str]:
    """An item's open or deferred dependencies: its depends_on and gated_by edges, and the items a calendar of its
    gates counts from (a dependency too)."""
    after = [g["after"] for g in gs if g.get("after")]   # a calendar counted from an item's end: a dependency
    status = ctx.status
    return sorted({d for d in ctx.deps.get(nid, []) + after if status.get(d) in resume.WORK_OPEN or
                   status.get(d) == DEFERRED})


def _milestone_rows(st: resume.Store, ctx: _Context) -> list[dict]:
    """The open milestones (neither reached nor dropped): their members, done count, duration words and gates."""
    out = []
    wplan = waves.build(st.nodes, st.edges)
    for m in st.of_type("Milestone"):
        if m.get("status") in ("reached", "dropped"):
            continue
        # a wave's members are the items in it now (carried in counted, carried out not: brain.waves), as the Tree's
        of = wplan.items_of(m["id"]) if waves.kind(m) == waves.WAVE else st.milestone_items(m["id"])
        members = [i for i in of if ctx.status.get(i) != "dropped"]
        trig = str((m.get("props") or {}).get("trigger") or "")
        gs = ctx.prepared(m.get("props") or {})
        out.append({"id": m["id"], "title": " ".join(str(m.get("title") or "").split())[:120],
                    "members": members, "done": sum(1 for i in members if ctx.status.get(i) == "done"),
                    "durations": [] if gs else sorted({w.group(0).lower() for w in _DURATION_RE.finditer(trig)}),
                    "gates": gs})
    return out


def _ratios(tests: list[dict]) -> dict[str, list[float]]:
    """The backtests' ratios actual / estimate: every one's (``*``), and a class's own once it has ``CLASS_MIN``."""
    out: dict[str, list[float]] = {"*": sorted(round(t["ratio"], 4) for t in tests if t["ratio"] > 0)}
    by: dict[str, list[float]] = {}
    for t in tests:
        if t["ratio"] > 0:
            by.setdefault(t["class"] or "", []).append(round(t["ratio"], 4))
    out.update({k: sorted(v) for k, v in by.items() if len(v) >= CLASS_MIN})
    return out


def _capacity_of(led: cost.Ledger, fl: dict, today: date) -> dict:
    """The capacity measured since the store's first day or the first session that served an item, whichever came
    first (today without either)."""
    starts = [d for d in (_day(fl.get("start")),) if d]
    starts += [_day(r.get("start")) for r in led.rows if r.get("served") and _day(r.get("start"))]
    return capacity(led.rows, min(starts) if starts else today, today)


def _commit(store: Path) -> str:
    """The store's commit ('' outside git)."""
    try:
        return _git(store, "rev-parse", "HEAD").strip()
    except (ForecastError, OSError, subprocess.TimeoutExpired):
        return ""


def _past(led: cost.Ledger, status: dict[str, str], ids: set[str]) -> dict[str, dict]:
    """{item: {first, done, hours, sessions}}: what the ledger saw of each done or doing item of ``ids`` (the open
    milestones' members): the day of its first session, its done day (props.done, else its last session's), its
    active hours and its sessions; the item level's past bars read it (wi-brain-tui-trajectories-items)."""
    out = {}
    for nid in sorted(ids):
        it = led.items.get(nid)
        if status.get(nid) not in ("done", "doing") or not it or not it.sessions:
            continue
        out[nid] = {"first": it.first_start[:10], "done": it.done_day if status[nid] == "done" else "",
                    "hours": round(sum(sh * (r.get("active_s") or 0) for r, sh in it.sessions) / 3600, 2),
                    "sessions": len(it.sessions)}
    return out


def gate_kind(why: str) -> str:
    """'blocked', 'external blocker', 'after another project', 'after a deferred item', 'after an item not dated',
    'a dependency cycle' or 'no estimate': the part of a reason before its colon."""
    return why.split(":", 1)[0]


def _gate_text(status: str, props: dict, resolver: gate_data.Resolver | None = None) -> str:
    """Why an item cannot be dated ('' when it can): blocked, an external blocker, another project's item (none
    once ``after_external`` resolves to a ``<project>:<id>`` that is done)."""
    if status == "blocked":
        return "blocked" + (f": {str(props['external_blocker'])[:80]}" if props.get("external_blocker") else "")
    if props.get("external_blocker"):
        return f"external blocker: {str(props['external_blocker'])[:80]}"
    if props.get("after_external"):
        if resolver and resolver.status(props["after_external"]) == "done":
            return ""
        text = str(props["after_external"]).strip()   # its first word, the link, is never cut (forecast_joint)
        return f"after another project: {text[:max(80, len((text.split() or [''])[0]))]}"
    return ""
