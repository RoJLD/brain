"""``brain forecast``'s futures: :func:`simulate` draws ``runs`` futures of the model brain.forecast_inputs gathered
(the shared error factor, each item's duration and cost, the capacity by blocks of past days, the proposals kept,
the gates' releases) and schedules each one in an event queue (:func:`_schedule`), keeping each item's start and
finish, the work left and the critical chains (brain.forecast's docstring says the method). Split out of
brain.forecast, which keeps every name (wi-brain-engine-debt, batch 8); :func:`simulate` and :func:`_schedule` run in
steps. The draws are made in the order they always were: the same model and seed give the same futures.
"""

from __future__ import annotations

import bisect
import heapq
import math
import random
from collections import Counter
from dataclasses import dataclass, field

from . import gates as gate_data
from .forecast_settings import BLOCK_DAYS, MAX_DAYS, PRIORITY_RANK, QUANTILES, REMAIN_MIN, RUNS, SEED, SIGMA_MIN


def _lognormal(q: dict | None, scale: float = 1.0) -> tuple[float, float] | None:
    """(mu, sigma) of the lognormal whose median and p25-p75 are ``q``'s (times ``scale``)."""
    if not q or not q.get("median"):
        return None
    med = max(q["median"] * scale, 1e-6)
    lo, hi = max((q.get("p25") or med) * scale, 1e-6), max((q.get("p75") or med) * scale, 1e-6)
    return math.log(med), max((math.log(hi) - math.log(lo)) / (2 * 0.6745), SIGMA_MIN)


def _quantile(xs: list[float], p: float) -> float:
    if not xs:
        return 0.0
    k = (len(xs) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def quantiles(xs: list[float], extra: tuple = ()) -> dict:
    xs = sorted(xs)
    out = {k: round(_quantile(xs, q), 3) for k, q in (*extra, *QUANTILES)}
    return dict(sorted(out.items()))


class _Calendar:
    """One future's lane hours day after day, drawn by blocks of up to ``BLOCK_DAYS`` past days; ``w(t)``: a lane's
    work hours by day ``t`` (days from now), ``t(w)`` its inverse (the first moment it is reached)."""

    def __init__(self, rng: random.Random, hours: list[float], lanes: int) -> None:
        self.rng, self.hist, self.lanes = rng, hours, max(1, lanes)
        self.h: list[float] = []
        self.cum = [0.0]

    def _extend(self) -> None:
        n = len(self.hist)
        k = self.rng.randrange(n)
        for j in range(min(BLOCK_DAYS, n)):
            self.h.append(self.hist[(k + j) % n] / self.lanes)
            self.cum.append(self.cum[-1] + self.h[-1])

    def w(self, t: float) -> float:
        while len(self.h) <= t and len(self.h) < MAX_DAYS:
            self._extend()
        k = min(int(t), len(self.h) - 1)
        return self.cum[k] + (t - k) * self.h[k]

    def t(self, w: float) -> float:
        if w <= 0:
            return 0.0
        while self.cum[-1] < w and len(self.h) < MAX_DAYS:
            self._extend()
        if self.cum[-1] < w:
            return float(MAX_DAYS)
        k = bisect.bisect_left(self.cum, w) - 1  # cum[k] < w <= cum[k + 1]: day k has capacity
        return k + (w - self.cum[k]) / self.h[k]


# --- the plan: what the futures can date, in the scheduler's order ---

def _plan(model: dict) -> dict:
    """The items the futures can date, in the scheduler's order, with the reason of each one that cannot."""
    by_id = {i["id"]: i for i in model["items"]}
    deferred = {i["id"] for i in model["deferred"]}
    why: dict[str, str] = {}
    state: dict[str, int] = {}

    def visit(nid: str) -> str:
        if state.get(nid) == 2:
            return why.get(nid, "")
        if state.get(nid) == 1:
            why[nid] = "a dependency cycle"
            return why[nid]
        state[nid] = 1
        it = by_id[nid]
        reason = it["why"] or ("no estimate: no finished item to estimate from" if not it["hours"] else "")
        for d in it["deps"]:
            if reason:
                break
            if d in deferred:
                reason = f"after a deferred item: {d}"
            elif d in by_id and visit(d):
                reason = f"after an item not dated: {d}"
        if reason:
            why[nid] = reason
        state[nid] = 2
        return reason

    for i in model["items"]:
        visit(i["id"])
    dated = [i for i in model["items"] if i["id"] not in why]
    held = {m["id"]: _held(m, set(why) | deferred) for m in model["milestones"]}

    def key(i: dict) -> tuple:
        return (0 if i["status"] == "doing" else 1, PRIORITY_RANK.get(i["priority"], 4), 1 if i["proposed"] else 0,
                i["order"] if i["order"] is not None else math.inf, -i["score"], i["id"])

    dated.sort(key=key)
    return {"dated": dated, "undated": {i: why[i] for i in sorted(why)},
            "milestones": {m: w for m, w in sorted(held.items()) if w}}


def _held(m: dict, undated: set[str]) -> str:
    """Why a milestone's own gates hold it undated ('' when they do not): a gate the forecast cannot date, or a
    calendar counted from an item not dated."""
    gs = m.get("gates") or []
    return (next((g["undated"] for g in gs if g.get("undated")), "")
            or next((f"after an item not dated: {g['after']}" for g in gs if g.get("after") in undated), ""))


# --- the futures ---

@dataclass
class _Setup:
    """What every future of :func:`simulate` reads: the dated items in priority order (``tasks``), their indices,
    dependencies and dependents, their lognormals, the capacity's days and lanes, the keep rate, the owner's delays,
    the milestones' own gates and the groups (``*`` the backlog, ``""`` no milestone, each milestone)."""
    tasks: list[dict]
    idx: dict[str, int]
    deps: list[list[int]]
    dependents: list[list[int]]
    dur: list
    usd: list
    hist: list[float]
    lanes: list[int]
    keep: float
    delays: list[float]
    act_delays: list[float]
    mgates: dict[str, list[dict]]
    groups: dict[str, list[int]]


@dataclass
class _Draws:
    """One future's draws per item, in the tasks' order: its hours, kept or not, release (work hours), lag (days),
    dollars; ``waits``: an item -> the items whose calendar counts from its end, with their days."""
    d: list[float] = field(default_factory=list)
    kept: list[bool] = field(default_factory=list)
    release: list[float] = field(default_factory=list)
    lag: list[float] = field(default_factory=list)
    dollars: list[float] = field(default_factory=list)
    waits: dict[int, list[tuple[int, float]]] = field(default_factory=dict)


def simulate(model: dict, runs: int = RUNS, seed: int = SEED) -> dict:
    """The futures: {item: [finish day or None (left out of that future)]}, and per future the hours and USD of the
    dated items it kept: plain lists, in the order of the futures."""
    plan = _plan(model)
    s = _setup(model, plan)
    out = _empty(s, plan)
    if not s.tasks or not any(h > 0 for h in s.hist):
        return out
    for f in range(runs):
        _future(model, s, out, seed, f)
    _tally(out, [t["id"] for t in s.tasks])
    del out["path_id"], out["links"], out["mgate_by"]
    return out


def _setup(model: dict, plan: dict) -> _Setup:
    """:func:`simulate`'s first step: what every future reads, from the model and its plan."""
    tasks = plan["dated"]
    idx = {t["id"]: k for k, t in enumerate(tasks)}
    deps, dependents = _links(tasks, idx)
    delays = model["delays_h"]
    mgates = {m["id"]: m.get("gates") or [] for m in model["milestones"]
              if m.get("gates") and m["id"] not in plan["milestones"]}
    return _Setup(tasks=tasks, idx=idx, deps=deps, dependents=dependents,
                  dur=[_lognormal(t["hours"]) for t in tasks], usd=[_lognormal(t["usd"]) for t in tasks],
                  hist=[d["hours"] for d in model["capacity"]["days"]],
                  lanes=[d["lanes"] for d in model["capacity"]["days"] if d["hours"] > 0] or [1],
                  keep=model["keep"]["rate"], delays=delays,
                  act_delays=model.get("action_delays_h") or delays,   # no action done yet: the owner's answer delays
                  mgates=mgates, groups=_groups(model, tasks))


def _links(tasks: list[dict], idx: dict[str, int]) -> tuple[list[list[int]], list[list[int]]]:
    """(each task's dated dependencies, each task's dependents), as task indices."""
    deps = [[idx[d] for d in t["deps"] if d in idx] for t in tasks]
    dependents: list[list[int]] = [[] for _ in tasks]
    for k, ds in enumerate(deps):
        for d in ds:
            dependents[d].append(k)
    return deps, dependents


def _groups(model: dict, tasks: list[dict]) -> dict[str, list[int]]:
    """The groups the futures follow, each its tasks' indices in priority order: ``*`` the whole backlog, ``""`` the
    items in no milestone, then each open milestone's members."""
    members = {m["id"]: set(m["members"]) for m in model["milestones"]}
    return {"*": list(range(len(tasks))), "": [k for k, t in enumerate(tasks) if not t["milestone"]],
            **{m: [k for k, t in enumerate(tasks) if t["id"] in ids] for m, ids in members.items()}}


def _empty(s: _Setup, plan: dict) -> dict:
    """The futures' result before the first one: an empty list per item, group and milestone gate."""
    tasks, groups = s.tasks, s.groups
    return {"finish": {t["id"]: [] for t in tasks}, "start": {t["id"]: [] for t in tasks},
            "hours": {t["id"]: [] for t in tasks}, "runs": 0, "plan": plan,
            "work": {g: {"hours": [], "usd": []} for g in groups}, "mgate": {m: [] for m in s.mgates},
            "mgate_by": {m: [] for m in s.mgates},
            "groups": groups, "chains": {g: Counter() for g in groups}, "path_id": {}, "links": [],
            "gated": Counter(), "on_chain": {g: Counter() for g in groups}}


def _future(model: dict, s: _Setup, out: dict, seed: int, f: int) -> None:
    """Future ``f``: its draws (the shared error, each item's in priority order, the capacity's own stream, the
    gates' own stream), its schedule, then what it adds to ``out``."""
    rng = random.Random(f"{seed}:{f}")
    u = rng.random()
    factor = {c: _quantile(r, u) for c, r in model["ratios"].items()}
    usd_factor = {c: _quantile(r, u) for c, r in model["usd_ratios"].items()}
    cal = _Calendar(random.Random(f"{seed}:{f}:capacity"), s.hist, rng.choice(s.lanes))
    grng = random.Random(f"{seed}:{f}:gates")   # its own stream: a gate added leaves the other draws as they were
    dr = _Draws()
    for k, t in enumerate(s.tasks):
        streams = (rng, grng, cal)
        if model.get("draws") == "item":   # brain.whatif: an item moved or left out leaves the others' draws as they were
            own = random.Random(f"{seed}:{f}:{t['id']}")
            streams = (own, own, cal)
        _draw(s, k, t, streams, (factor, usd_factor), dr)
    trace: dict = {}
    done = _schedule(dr.d, dr.kept, dr.release, s.deps, s.dependents, cal.lanes, dr.lag, cal, dr.waits, trace)
    for k, t in enumerate(s.tasks):
        out["finish"][t["id"]].append(round(cal.t(done[k]), 4) if dr.kept[k] else None)
        out["start"][t["id"]].append(round(cal.t(trace["start"][k]), 4) if dr.kept[k] else None)
        out["hours"][t["id"]].append(round(dr.d[k], 4) if dr.kept[k] else None)
    for m, gs in s.mgates.items():
        _milestone_gate(out, m, gs, grng, s)
    _chains(out, s.groups, done, dr.kept, trace, s.tasks)
    for g, ks in s.groups.items():
        out["work"][g]["hours"].append(sum(dr.d[k] for k in ks if dr.kept[k]))
        out["work"][g]["usd"].append(sum(dr.dollars[k] for k in ks if dr.kept[k]))
    out["runs"] += 1


def _draw(s: _Setup, k: int, t: dict, streams: tuple, factors: tuple[dict, dict], dr: _Draws) -> None:
    """Item ``k``'s draws in one future, appended to ``dr``: its hours (one normal draw for its time and its cost:
    they go together, times the error factor of its class; an item in progress less what it spent), kept or not, its
    release by the owner's delays and its gates, its lag, its dollars."""
    rng, grng, cal = streams
    factor, usd_factor = factors
    z = rng.gauss(0.0, 1.0)  # one draw for the item's time and cost: they go together
    x = math.exp(s.dur[k][0] + s.dur[k][1] * z) * factor.get(t["class"], factor.get("*", 1.0))
    if t["status"] == "doing":
        x = max(x - t["spent_h"], REMAIN_MIN * x)
    dr.d.append(x)
    dr.kept.append(not t["proposed"] or rng.random() < s.keep)
    gate, wait = _gate_draw(s, k, t, rng, grng, dr.waits)
    dr.release.append(cal.w(gate) if gate else 0.0)
    dr.lag.append(wait)
    dr.dollars.append(math.exp(s.usd[k][0] + s.usd[k][1] * z) * usd_factor.get(t["class"], usd_factor.get("*", 1.0))
                      if s.usd[k] else 0.0)


def _gate_draw(s: _Setup, k: int, t: dict, rng: random.Random, grng: random.Random,
               waits: dict[int, list[tuple[int, float]]]) -> tuple[float, float]:
    """(the day item ``k`` is released, its lag in days): its DDR's answer delay, its action's, each gate's draw; a
    calendar counted from another item's end goes to ``waits`` instead (from that item's own end, not from the last
    dependency's)."""
    gate = rng.choice(s.delays) / 24 if t["ddr"] and s.delays else 0.0
    if t.get("action") and s.act_delays:
        gate = max(gate, grng.choice(s.act_delays) / 24)
    wait = 0.0
    for g in t.get("gates") or ():
        rel, lg = gate_data.draw(g, grng, s.delays)
        if g.get("after") in s.idx:   # counted from that item's own end, not from the last dependency's
            waits.setdefault(s.idx[g["after"]], []).append((k, lg))
            lg = 0.0
        gate, wait = max(gate, rel), max(wait, lg)
    return gate, wait


def _milestone_gate(out: dict, m: str, gs: list[dict], grng: random.Random, s: _Setup) -> None:
    """Milestone ``m``'s own gates in one future: its release (the latest of theirs) and lag, and the item a calendar
    counts from when one set it (``mgate_by``, -1 for none)."""
    rels, lags = [(0.0, -1)], [0.0]   # (release, the item it counts from or -1)
    for g in gs:
        rel, lg = gate_data.draw(g, grng, s.delays)
        src = -1
        if g.get("after"):   # a calendar from an item's end: that item's finish in this future, plus the count
            fin = (out["finish"].get(g["after"]) or [None])[-1] if g["after"] in s.idx else None
            rel, lg = (fin or 0.0) + lg, 0.0
            src = s.idx[g["after"]] if fin is not None else -1
        rels.append((rel, src))
        lags.append(lg)
    rel, src = max(rels, key=lambda r: (r[0], r[1] >= 0))   # a tie: the item's end sets it
    out["mgate"][m].append((rel, max(lags)))
    out["mgate_by"][m].append(src)


# --- the critical chains (wi-brain-forecast-starts-critical) ---

def _tally(out: dict, ids: list[str]) -> None:
    """The futures' chains by the items' ids, each counted by its items (whatever its links were in each future)
    with its links' most frequent labels; each item's count on its groups' chains (``on_chain``)."""
    for g, chains in out["chains"].items():
        on, total, labels = out["on_chain"][g], Counter(), {}
        for (pid, by), n in chains.items():
            total[pid] += n
            labels.setdefault(pid, Counter())[by] += n
        for pid, n in total.items():
            for k in out["links"][pid]:
                on[ids[k]] += n
        out["chains"][g] = Counter({(tuple(ids[k] for k in out["links"][pid]), labels[pid].most_common(1)[0][0]): n
                                    for pid, n in total.items()})


def _chains(out: dict, groups: dict[str, list[int]], done: list[float], kept: list[bool], trace: dict,
            tasks: list[dict]) -> None:
    """One future's critical chains: for each group, its last item to finish and, followed back through ``pred``,
    the items whose ends set it (members of the group or not: a lane another milestone's item held counts), counted
    per chain of task indices and what each link was in that future, in ``chains`` (``links``: a chain's items by its
    number; ``on_chain`` sums them per item once the futures are done, and the links' labels are the most frequent
    of the chain's). A milestone whose own gate is released after its items' end (and its lag) has its finish set by
    that gate: by the chain of the item a calendar counts from (``mgate_by``), else no chain in that future
    (``gated``)."""
    pred, by = trace["pred"], trace["by"]
    fin = [x if kept[k] else -1.0 for k, x in enumerate(done)]
    paths: dict[int, tuple[int, tuple[str, ...]]] = {}   # an end -> its chain: groups ending on one item share it
    seen: dict[int, tuple[tuple[int, ...], int]] = {}   # an item walked -> (a chain through it, its place there)
    for g, ks in groups.items():
        if not ks:
            continue
        end = max(ks, key=fin.__getitem__)    # ks ascend: a tie goes to the first in priority order
        if fin[end] < 0:
            continue
        end = _gated_end(out, g, end, fin, tasks)
        if end < 0:
            out["gated"][g] += 1
            continue
        key = paths.get(end)
        if key is None:   # once per end and future: a chain is hashed once, then counted by its number
            path = _walk(end, pred, seen, len(tasks))
            pid = out["path_id"].setdefault(path, len(out["path_id"]))
            if pid == len(out["links"]):
                out["links"].append(path)
            key = paths[end] = (pid, tuple(by[k] for k in path))
        out["chains"][g][key] += 1


def _gated_end(out: dict, g: str, end: int, fin: list[float], tasks: list[dict]) -> int:
    """The item whose chain set group ``g``'s finish in this future: its last item to end, unless its own gate is
    released later (and its lag): then the item that gate's calendar counts from (``mgate_by``), or -1 (no chain)."""
    gate = (out["mgate"].get(g) or [None])[-1]
    if gate is None or gate[0] <= out["finish"][tasks[end]["id"]][-1] + gate[1]:
        return end
    src = ((out.get("mgate_by") or {}).get(g) or [-1])[-1]
    return src if src >= 0 and fin[src] >= 0 else -1


def _walk(end: int, pred: list[int], seen: dict[int, tuple[tuple[int, ...], int]], n: int) -> tuple[int, ...]:
    """The chain to ``end``, first item first: ``pred`` followed back until an item a chain already walked in this
    future (``seen``, its head then shared) or one that waited on nothing; ``seen`` gains its new items."""
    walk, k = [], end
    while k >= 0 and k not in seen and len(walk) <= n:   # pred goes back in time: never a loop, bounded all the same
        walk.append(k)
        k = pred[k]
    head = seen[k][0][:seen[k][1] + 1] if k >= 0 and k in seen else ()
    path = head + tuple(reversed(walk))
    for i in range(len(head), len(path)):
        seen[path[i]] = (path, i)
    return path


# --- the scheduler ---

def _schedule(dur: list[float], kept: list[bool], release: list[float], deps: list[list[int]],
              dependents: list[list[int]], lanes: int, lag: list[float] | None = None,
              cal: _Calendar | None = None, waits: dict[int, list[tuple[int, float]]] | None = None,
              trace: dict | None = None) -> list[float]:
    """The event queue: each item's finish in a lane's work hours. The items are given in priority order, so an
    item's index is its rank; an item left out is satisfied at once and holds no lane. ``lag``: calendar days an item
    still waits once all its dependencies are done (a Go/NoGo's answer); ``waits``: an item -> (a later item, calendar
    days it waits from that item's end: a calendar gate counted from it). Both turned into work hours by ``cal``.

    ``trace`` (a dict, filled): ``start`` each item's start in work hours, ``pred`` the item whose end let it start
    (-1: none) and ``by`` what that was (``BY``): ``now`` ready at once, ``gate`` released by a gate (``pred``: the
    item whose end it counts from, a Go/NoGo's lag after its last dependency or a calendar from an item; -1 for one
    absolute, a DDR's delay or a calendar day), ``dependency`` the last of its dependencies to end, ``lane`` the item
    whose end freed the lane it waited for (the capacity). Followed back from an item, ``pred`` is the chain that set
    its finish (wi-brain-forecast-starts-critical)."""
    q = _Queue(dur, kept, release, deps, dependents, lanes, lag, cal, waits)
    q.run()
    if trace is not None:
        trace.update(start=q.start, pred=q.pred, by=q.by)
    return q.done


class _Queue:
    """:func:`_schedule`'s event queue: the ready items by rank, the ones waiting for their release, the running
    ones by their end; ``free`` lanes; per item its count of dependencies left, start, end, ``pred`` and ``by``."""

    def __init__(self, dur: list[float], kept: list[bool], release: list[float], deps: list[list[int]],
                 dependents: list[list[int]], lanes: int, lag: list[float] | None,
                 cal: _Calendar | None, waits: dict[int, list[tuple[int, float]]] | None) -> None:
        self.dur, self.kept, self.dependents, self.lag, self.cal = dur, kept, dependents, lag, cal
        self.waits = waits or {}
        n = len(dur)
        self.n = n
        self.left = [sum(1 for d in deps[k] if kept[d]) for k in range(n)]
        self.done = [0.0] * n
        self.start = [0.0] * n
        self.pred = [-1] * n
        self.by = ["now"] * n
        self.since = [0.0] * n            # when an item joined the ready queue
        self.cause: list[tuple[str, int]] = [("now", -1)] * n
        self.src = [-1] * n               # the item whose end set an item's release (-1: an absolute gate, or none)
        self.freed = -1                   # the item whose end freed the last lane
        self.ready: list[int] = []
        self.waiting: list[tuple[float, int]] = []
        self.running: list[tuple[float, int]] = []
        self.release = list(release)
        self.now, self.free = 0.0, lanes

    def gate(self, k: int, at: float, after: int = -1) -> float:   # ``after``: the dependency that ended at ``at``
        if self.lag and self.cal and self.lag[k]:
            held = self.cal.w(self.cal.t(at) + self.lag[k])
            if after >= 0 and held >= self.release[k]:
                self.src[k] = after
            return max(self.release[k], held)
        return self.release[k]

    def ended(self, k: int, at: float) -> None:   # the calendars counted from k's end start at ``at``
        release = self.release
        for j, days in self.waits.get(k, ()):
            held = self.cal.w(self.cal.t(at) + days) if self.cal else release[j]
            if held > release[j]:
                release[j], self.src[j] = held, k if self.kept[k] else -1   # an item left out ends at once: from now

    def run(self) -> None:
        """The items left out end at once, the ones with no dependency left are released, then the events in
        time order: a lane takes the first ready item; an item's end or a release, whichever comes first."""
        kept, release = self.kept, self.release
        for k in range(self.n):
            if not kept[k]:
                self.ended(k, 0.0)
        for k in range(self.n):
            if kept[k] and not self.left[k]:
                release[k] = self.gate(k, 0.0)
                heapq.heappush(self.waiting, (release[k], k)) if release[k] > 0 else heapq.heappush(self.ready, k)
        while self.ready or self.waiting or self.running:
            self._start_ready()
            t_run = self.running[0][0] if self.running else math.inf
            t_rel = self.waiting[0][0] if self.waiting else math.inf
            if t_run == math.inf and t_rel == math.inf:
                break
            if t_run <= t_rel:
                self._finish()
            else:
                self.now, k = heapq.heappop(self.waiting)
                self.since[k], self.cause[k] = self.now, ("gate", self.src[k])
                heapq.heappush(self.ready, k)

    def _start_ready(self) -> None:
        """Each free lane takes the ready item of the best rank."""
        now = self.now
        while self.free and self.ready:
            k = heapq.heappop(self.ready)
            heapq.heappush(self.running, (now + self.dur[k], k))
            self.free -= 1
            self.start[k] = now
            # it waited in the queue: the lane's end let it start; else what made it ready
            freed = self.freed
            self.by[k], self.pred[k] = ("lane", freed) if now > self.since[k] and freed >= 0 else self.cause[k]

    def _finish(self) -> None:
        """The first running item ends: its lane is free, its calendars start, and each dependent with no dependency
        left is released, ready at once or waiting for its gate."""
        now, k = heapq.heappop(self.running)
        self.now = now
        self.done[k] = now
        self.free += 1
        self.freed = k
        self.ended(k, now)
        for j in self.dependents[k]:
            self.left[j] -= 1
            if self.kept[j] and not self.left[j]:
                self.release[j] = self.gate(j, now, k)
                if self.release[j] > now:
                    heapq.heappush(self.waiting, (self.release[j], j))
                else:
                    self.since[j], self.cause[j] = now, ("dependency", k)
                    heapq.heappush(self.ready, j)
