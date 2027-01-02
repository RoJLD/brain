"""``brain forecast``: when each milestone and the whole backlog will be done, as ranges, at zero token
(wi-brain-backlog-forecast; spec-brain-psychohistory §4.1, §4.4 and §6; the owner, 2026-11-02, PSY-2 and PSY-5: a
calibrated Monte Carlo, ``brain forecast`` in text first).

A Monte Carlo of futures over the project's open work items. Each future draws, in this order:

  error      a shared estimate-error factor F: one quantile of the backtests' ratios actual / estimate of the active
             time (brain.cost.backtests), the class's own ratios once it has ``CLASS_MIN`` of them, else every item's.
             Estimates err together; drawn apart, the errors cancel out and the range narrows to a false precision;
  durations  each item's active hours from a lognormal fitted on the median and p25-p75 of its most alike finished
             items (brain.cost.raw_estimate), times F; its cost the same way, with the same draw; an item in progress
             keeps the draw minus what its sessions spent, at least ``REMAIN_MIN`` of it;
  capacity   the active hours a day of the sessions that served one of the project's items, drawn by blocks of up to
             a week from the last ``CAPACITY_DAYS`` days (a day without one counts, as zero), shared by lanes: the
             parallel sessions of a past day (its active hours over the hours a session was open, at most its peak);
  scope      an item whose priority is only proposed stays with the keep rate of the store's proposals (kept: validated
             or done; against dropped);
  gates      an item a pending blocking DDR names starts once the owner answers, after a delay drawn from their past answers;
             one a pending action DDR names (what only the owner may do), after a delay drawn from the actions done;
             the gates written on a node (props.gate, brain.gates: calendar, count, external, hardware, go_nogo) each
             draw a release day or a lag after its dependencies; a milestone's own gate holds its finish. An item
             blocked, with an external blocker, after another project's item not done, after a deferred one or behind
             a gate the forecast cannot date (hardware without a ready range, a count without a pace) is not dated,
             nor is what waits on it: listed apart, with the milestone triggers that name a duration and no gate. An
             item whose p80 passes its ``due`` date raises an alert.

An event-queue scheduler gives each free lane the ready item first by the owner's priority (in progress first, then P0
to P3, a validated priority before a proposed one), then their order (``props.order``, lower first), then the default
score of COST-5 (``SCORE``: value over effort). It returns each item's finish, a milestone's is its items' latest.

Out, from ``RUNS`` futures: p10, p50, p80 and p90 per item, per milestone and for the whole backlog, the work left
(hours and USD), and the honesty bar of PSY-2:
  - each number says its nature: (s) measured, (d) derived by the simulation, (e) estimated;
  - a date is a range p10-p90; the p50 is shown alone only once calibrated: ``CALIBRATED_MIN`` reached milestones
    judged against the snapshot taken before them, their coverage within ``COVERAGE_TOL`` of ``COVERAGE``;
  - beyond ``HORIZON_DAYS`` days, no date: the order, the work left and the gates;
  - no date for the whole backlog while it grows faster than it empties (items created against closed a day, from
    the store's git history); its frozen scope is shown apart;
  - the deferred items (the icebox, SB-12) stay out of every date and are shown apart (if everything thawed), as is
    the inflow; what is not modelled is said (risks, declared absences, the quota cap, other projects).

``--json`` is reproducible: the seed, the futures, the inputs' digests (the store's commit and files, the model's
inputs, the settings) and the code's version; the same inputs and seed give the same characters. Each run keeps its
result in ``<BRAIN_HOME>/forecast/<project>/latest.json`` (what ``brain status --quick`` reads); ``brain cost audit
--write``, the Monday task's command, writes the week's snapshot ``<BRAIN_HOME>/forecast/<project>/<day>.json``, which
the calibration judges once milestones are reached.

An item may be part of several milestones (wi-brain-forecast-two-parents): its row keeps its thematic milestone
(``milestone``: the first of its milestones that is not of kind wave, an era included), its wave (``wave``: the first of
kind wave) and every one (``parents``), additive keys of ``FORMAT`` 1. « (no milestone) » counts the open items with no
thematic milestone, a wave's alone included; a milestone's own range reads its members (``Store.milestone_items``).

What the scheduler knows is kept (wi-brain-forecast-starts-critical, ``MODEL_V`` 3, additive keys of ``FORMAT`` 1):
each dated item's ``start`` (p10-p90 days and dates), its drawn ``hours`` and its ``critical`` index per group it is a
member of (its milestones, its wave, ``*`` the backlog, ``""`` no milestone): the share of futures in which it lies on
the chain that sets that group's finish (Van Slyke 1963). The chain of a future is followed back from the group's last
item to end, each link what let the next one start (``by``: ``now``, ``gate``, ``dependency``, or ``lane``, the item
whose end freed the lane it waited for); a group's ``chain`` is its most frequent one, with each item's index, the
share of futures it was that chain and the share whose finish the milestone's own gate set. ``past``: the ledger's
first session, done day and active hours of each done or doing member of an open milestone (the past bars of the
cockpit's item level). ``brain forecast --critical [<milestone>]`` prints the chains (``critical_lines``).

The forecast runs in four steps, each in a module of its own (wi-brain-engine-debt, batch 8): the model's inputs
(brain.forecast_inputs: :func:`gather`), the futures (brain.forecast_sim: :func:`simulate` and its event queue), the
result (brain.forecast_summary: :func:`summarize`) and the text (brain.forecast_text: :func:`render`,
:func:`critical_lines`, :func:`status_line`); the settings they share are brain.forecast_settings'. This module keeps
every public name it had (``__all__``, the same objects, and the private ones the tests and the views read), the
files and the callers' entry points: :func:`run`, :func:`forecast`, :func:`waiting` and :func:`status_of`. A patch of
a moved name goes on the module whose code calls it (brain.forecast_summary.quota_pace for summarize's).
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

from . import cost, paths, projects, resume
from .forecast_inputs import (
    _past,
    _priority,
    action_gates,
    capacity,
    decision_gates,
    flow,
    gate_kind,
    gather,
    keep_rate,
)
from .forecast_settings import (
    BLOCK_DAYS,
    CALIBRATED_MIN,
    CAPACITY_DAYS,
    CLASS_MIN,
    CLOSED,
    COVERAGE,
    COVERAGE_TOL,
    DEFERRED,
    FLOW_DAYS,
    FORMAT,
    HORIZON_DAYS,
    INVALID_SCOPE,
    MAX_DAYS,
    MODEL_V,
    NOT_MODELLED,
    PRIORITY_RANK,
    QUANTILES,
    REMAIN_MIN,
    RUNS,
    SCORE,
    SEED,
    SIGMA_MIN,
    STATUS_RUNS,
    ForecastError,
    settings,
)
from .forecast_sim import _Calendar, _chains, _plan, _schedule, _tally, _walk, quantiles, simulate
from .forecast_summary import _chain, _shown, calibration, quota_pace, summarize
from .forecast_text import (
    BACKLOG,
    CHAIN_SHOWN,
    _kinds,
    backlog_line,
    bound,
    chain_text,
    critical_lines,
    group_of,
    growth,
    label,
    render,
    span,
    status_line,
)

__all__ = ["BACKLOG", "BLOCK_DAYS", "CALIBRATED_MIN", "CAPACITY_DAYS", "CHAIN_SHOWN", "CLASS_MIN", "CLOSED", "COVERAGE",
           "COVERAGE_TOL", "DEFERRED", "FLOW_DAYS", "FORMAT", "HORIZON_DAYS", "INVALID_SCOPE", "MAX_DAYS", "MODEL_V",
           "NOT_MODELLED", "PRIORITY_RANK", "QUANTILES", "REMAIN_MIN", "RUNS", "SCORE", "SEED", "SIGMA_MIN",
           "STATUS_RUNS", "ForecastError", "_Calendar", "_chain", "_chains", "_kinds", "_past", "_plan", "_priority",
           "_schedule", "_shown", "_tally", "_walk", "action_gates", "as_json", "backlog_line", "bound", "calibration",
           "capacity", "chain_text", "critical_lines", "decision_gates", "flow", "folder", "forecast", "gate_kind",
           "gather", "group_of", "growth", "keep_rate", "label", "load_latest", "load_snapshots", "quantiles",
           "quota_pace", "render", "run", "save", "settings", "simulate", "span", "status_line", "status_of",
           "summarize", "waiting"]


def run(model: dict, runs: int = RUNS, seed: int = SEED, snapshots: list[dict] | None = None) -> dict:
    return summarize(model, simulate(model, runs, seed), runs, seed, snapshots)


def forecast(p: projects.Project, led: cost.Ledger, now: datetime, runs: int = RUNS, seed: int = SEED) -> dict:
    """``p``'s forecast from the ledger ``led`` (brain.cost.load), judged on its saved snapshots."""
    return run(gather(p, led, now), runs, seed, load_snapshots(p.name))


# --- the files ---

def folder(project: str) -> Path:
    return paths.brain_home() / "forecast" / project


def save(res: dict, snapshot: bool = False) -> Path:
    """latest.json (each run), or the week's snapshot ``<day>.json`` (brain cost audit --write)."""
    out = folder(res["project"]) / (f"{res['as_of'][:10]}.json" if snapshot else "latest.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(as_json(res) + "\n", encoding="utf-8")
    return out


def load_snapshots(project: str) -> list[dict]:
    out = []
    for f in sorted(folder(project).glob("????-??-??.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("as_of"):
            out.append(data)
    return out


def load_latest(project: str) -> dict:
    if paths.other_brain():   # one's own, found by name alone: nothing of it is the other brain's
        return {}
    try:
        data = json.loads((folder(project) / "latest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def as_json(res: dict) -> str:
    return json.dumps(res, ensure_ascii=False, indent=1, sort_keys=True)


# --- brain queue: what a day of waiting costs (wi-brain-queue-priority) ---

def waiting(res: dict, ids, window: int = 7, today: date | None = None) -> dict:
    """What a day of the owner's waiting costs the milestones that ``ids`` (open items and milestones) move, from a
    forecast (``brain forecast --json``, its saved latest.json): for each dated item, its milestone's p50 minus its own
    p50 is its slack; waiting ``window`` days delays the milestone by what exceeds the slack, so its slip per day of
    waiting is ``max(0, window - slack) / window`` (1: on the critical path, 0: the slack absorbs the week). Returns
    the largest slip and its milestone, each item's slip, and the nearest held-up milestone with its p50 (days from
    ``today``). {} without a forecast."""
    if not res:
        return {}
    ms, items = _dated(res, "milestones"), _dated(res, "items")
    late = 0
    if today is not None and res.get("as_of"):
        late = max(0, (today - date.fromisoformat(str(res["as_of"])[:10])).days)
    out: dict = {"slip": 0.0, "slip_milestone": "", "items": {}}
    moved = set()
    for nid in ids:
        if nid in ms:
            moved.add(nid)
        it = items.get(nid)
        own = _own(it, ms)
        if not own:
            continue
        moved.update(x["id"] for x in own)
        row = out["items"][nid] = _slip(it, own, window)
        if row["slip"] > out["slip"]:
            out["slip"], out["slip_milestone"] = row["slip"], row["milestone"]
    if moved:
        near = min(moved, key=lambda mid: (ms[mid]["days"]["p50"], mid))
        out.update(nearest=near, nearest_days=round(max(0.0, ms[near]["days"]["p50"] - late), 1),
                   nearest_p50=(ms[near].get("dates") or {}).get("p50", ""))
    return out


def _dated(res: dict, key: str) -> dict[str, dict]:
    """{id: row} of a forecast's ``key`` (milestones or items) that have a p50."""
    return {x["id"]: x for x in res.get(key) or [] if (x.get("days") or {}).get("p50") is not None}


def _own(it: dict | None, ms: dict[str, dict]) -> list[dict]:
    """The dated milestones a dated item is part of: every one (its thematic one and its wave,
    wi-brain-forecast-two-parents), the slip being the tightest's; a forecast before the two parents names one."""
    return [ms[x] for x in (it.get("parents") or [it.get("milestone")]) if x in ms] if it else []


def _slip(it: dict, own: list[dict], window: int) -> dict:
    """An item's slip per day of waiting against the tightest of its milestones ``own``: that milestone, the
    item's slack (the milestone's p50 minus its own), the slip, the milestone's p50 date."""
    m = min(own, key=lambda x: (x["days"]["p50"], x["id"]))
    slack = max(0.0, m["days"]["p50"] - it["days"]["p50"])
    slip = round(max(0.0, window - slack) / window, 3)
    return {"milestone": m["id"], "slack_days": round(slack, 1), "slip": slip,
            "p50": (m.get("dates") or {}).get("p50", "")}


# --- brain status ---

def status_of(p: projects.Project, root: Path | None, now: datetime, quick: bool = False) -> dict:
    """``p``'s forecast for brain status: computed with ``STATUS_RUNS`` futures and saved, or with ``--quick`` the
    last one saved, invalidated once the open items moved by more than ``INVALID_SCOPE``."""
    if quick:
        res = load_latest(p.name)
        if not res:
            return {"line": "no forecast saved (brain forecast)"}
        line = status_line(res) + f" as of {res['as_of'][:16].replace('T', ' ')} UTC"
        try:
            st = resume.Store.load(resume.graph_store(p))
            n = len(st.open_items())
        except (OSError, TypeError, ValueError):
            n = None
        was = (res.get("scope") or {}).get("open")
        if n is not None and was and abs(n - was) / was > INVALID_SCOPE:
            line += f"; invalidated: {was} open items then, {n} now"
        return {"line": line, "as_of": res["as_of"]}
    try:
        led = cost.load([p], root, refresh=False)
        res = forecast(p, led, now, runs=STATUS_RUNS)
    except (ForecastError, OSError, ValueError) as exc:
        return {"error": str(exc)}
    save(res)
    return {"line": status_line(res), "as_of": res["as_of"]}
