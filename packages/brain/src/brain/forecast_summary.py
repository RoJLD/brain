"""``brain forecast``'s result: :func:`summarize` turns the model and its futures (brain.forecast_sim) into the
forecast: per item, per milestone, the loose items and the whole backlog, what holds the dates, the deferred items,
the capacity and the error measured, the calibration on the saved snapshots, under the honesty bar (brain.forecast's
docstring). Split out of brain.forecast, which keeps every name (wi-brain-engine-debt, batch 8).
"""

from __future__ import annotations

import importlib
from datetime import datetime, timedelta

from . import __version__
from .forecast_settings import (
    CALIBRATED_MIN,
    COVERAGE,
    COVERAGE_TOL,
    FORMAT,
    HORIZON_DAYS,
    MODEL_V,
    NOT_MODELLED,
    settings,
)
from .forecast_sim import _quantile, quantiles


def calibration(reached: list[dict], snapshots: list[dict]) -> dict:
    """The judge on the snapshots (wi-brain-forecast-backtest replays the past): each reached milestone against the
    last snapshot taken before its date, covered when that date fell in the snapshot's p10-p90."""
    judged = covered = 0
    for m in reached:
        hit = _judge(m, snapshots)
        if hit is None:
            continue
        judged += 1
        covered += hit
    cov = covered / judged if judged else None
    ok = judged >= CALIBRATED_MIN and abs(cov - COVERAGE) <= COVERAGE_TOL
    return {"state": "calibrated" if ok else "uncalibrated", "judged": judged, "covered": covered,
            "coverage": round(cov, 3) if cov is not None else None, "needed": CALIBRATED_MIN}


def _judge(m: dict, snapshots: list[dict]) -> bool | None:
    """Whether reached milestone ``m``'s day fell in the p10-p90 of the last snapshot that dated it before that day;
    None when no such snapshot (or no day) judges it."""
    day = m.get("reached") or ""
    before = [s for s in snapshots if str(s.get("as_of") or "")[:10] < day and any(
        x["id"] == m["id"] and x.get("dates") for x in s.get("milestones") or [])]
    if not day or not before:
        return None
    snap = max(before, key=lambda s: s["as_of"])
    rng = next(x["dates"] for x in snap["milestones"] if x["id"] == m["id"])
    return rng["p10"] <= day <= rng["p90"]


def _dates(now: datetime, q: dict) -> dict:
    return {k: (now + timedelta(days=v)).date().isoformat() for k, v in q.items()}


def _shown(q: dict | None) -> str:
    """'range' (p90 within the horizon), 'partial' (only p10 within it), 'beyond'; '' without futures."""
    if not q:
        return ""
    return "range" if q["p90"] <= HORIZON_DAYS else "partial" if q["p10"] <= HORIZON_DAYS else "beyond"


def _group(ids: list[str], sim: dict, gate: list[tuple[float, float]] | None = None) -> dict | None:
    """A milestone's or the backlog's finish: its latest dated item's in each future, as quantiles (days from now);
    a future that kept none of them finishes at once. ``gate``: the milestone's own gate in each future (released
    on a day, a lag after its items), which it waits on too."""
    finish = [sim["finish"][i] for i in ids if i in sim["finish"]]
    if not sim["runs"] or not (finish or gate):
        return None
    out = []
    for k in range(sim["runs"]):
        x = max((f[k] for f in finish if f[k] is not None), default=0.0)
        if gate:
            x = max(x + gate[k][1], gate[k][0])
        out.append(x)
    return quantiles(out)


def _work(sim: dict, g: str) -> dict | None:
    """The work left (d) in group ``g``: the hours and dollars of the items each future kept, p10-p90."""
    w = sim["work"].get(g)
    if not w or not w["hours"]:
        return None
    return {"hours": quantiles(w["hours"]), "usd": quantiles(w["usd"])}


def _members(sim: dict) -> dict[str, list[str]]:
    """Item id -> the groups (milestones, '' and '*') it is a dated member of in the simulation."""
    member_of: dict[str, list[str]] = {}
    for g, ks in (sim.get("groups") or {}).items():
        for k in ks:
            member_of.setdefault(sim["plan"]["dated"][k]["id"], []).append(g)
    return member_of


def _kept(sim: dict, key: str, iid: str) -> list[float]:
    """An item's values of ``sim[key]`` (finish, start, hours) in the futures that kept it."""
    return [x for x in (sim.get(key) or {}).get(iid) or () if x is not None]


def _q(xs: list[float]) -> dict | None:
    """The quantiles of ``xs``, None when empty."""
    return quantiles(xs) if xs else None


def _unpassed(node: dict) -> list[str]:
    """The labels of a node's gates not passed yet."""
    return [g["label"] for g in node.get("gates") or [] if not g.get("passed")]


def _critical(t: dict, sim: dict, groups: list[str]) -> dict:
    """An item's criticality index in each of its ``groups``: the share of futures it was on the group's critical
    chain ({} when the simulation tracks no chain)."""
    if "on_chain" not in sim:
        return {}
    n_runs = sim["runs"]
    return {g: round(sim["on_chain"][g][t["id"]] / n_runs, 3) if n_runs else 0.0 for g in sorted(groups)}


def _item(t: dict, sim: dict, now: datetime, groups: list[str]) -> dict:
    """One dated item's forecast: its finish range and dates, the share of futures that kept it, its start, hours,
    unpassed gates, lateness against its due date and its criticality index in each of its ``groups``."""
    n_runs = sim["runs"]
    f = [x for x in sim["finish"][t["id"]] if x is not None]
    q, qs = _q(f), _q(_kept(sim, "start", t["id"]))
    dates = _dates(now, q) if q else None
    return {"id": t["id"], "priority": t["priority"] + ("?" if t["proposed"] and t["priority"] else ""),
            "milestone": t["milestone"], "wave": t.get("wave") or "",
            "parents": list(t.get("parents") or ([t["milestone"]] if t["milestone"] else [])),
            "status": t["status"], "basis": t["basis"],
            "kept": round(len(f) / n_runs, 3) if n_runs else None, "days": q,
            "dates": dates, "ddr": t["ddr"], "action": t.get("action") or [], "gates": _unpassed(t),
            "due": t.get("due") or "", "late": bool(t.get("due") and dates and dates["p80"] > t["due"]),
            "start": {"days": qs, "dates": _dates(now, qs)} if qs else None,
            "hours": _q(_kept(sim, "hours", t["id"])), "critical": _critical(t, sim, groups)}


def _block(sim: dict, now: datetime, ids: list[str], gate: list | None = None, held: str = "") -> dict:
    """The range of ``ids``; when one of them cannot be dated, none (the gate holds the whole group) and the range of
    the dated part apart."""
    q = _group(ids, sim, gate)
    out = {"days": q, "dates": _dates(now, q) if q else None, "shown": _shown(q)}
    if held or any(i in sim["plan"]["undated"] for i in ids):
        return {"days": None, "dates": None, "shown": "undated", "part": out}
    return out


def _milestone(m: dict, sim: dict, now: datetime, open_ids: list[str], deferred_ids: set[str]) -> dict:
    """One milestone's forecast: its counts, undated and deferred items, unpassed gates, range, work and chain."""
    plan = sim["plan"]
    held = plan.get("milestones", {}).get(m["id"], "")
    gate = (sim.get("mgate") or {}).get(m["id"])
    return {"id": m["id"], "title": m["title"], "items": len(m["members"]), "done": m["done"],
            "open": len(open_ids), "dated": sum(1 for i in open_ids if i in sim["finish"]),
            "undated": [i for i in open_ids if i in plan["undated"]],
            "deferred": [i for i in m["members"] if i in deferred_ids], "durations": m["durations"],
            "gates": _unpassed(m), "held": held, **_block(sim, now, open_ids, gate, held), "work": _work(sim, m["id"]),
            "chain": _chain(sim, m["id"])}


def _backlog(model: dict, sim: dict, now: datetime) -> dict:
    """The whole backlog's forecast; its range 'frozen' (the dated part when an item is undated), and none while the
    backlog grows."""
    plan, every = sim["plan"], [i["id"] for i in model["items"]]
    back = {"open": len(every), "dated": len(plan["dated"]), "undated": len(plan["undated"]),
            **_block(sim, now, every), "work": _work(sim, "*"), "chain": _chain(sim, "*")}
    back["frozen"] = back.pop("part", None) or {k: back[k] for k in ("days", "dates", "shown")}
    if model["flow"].get("growing"):
        back.update(days=None, dates=None, shown="growing")
    return back


def _gates(model: dict, plan: dict, items: list[dict], by_id: dict) -> dict:
    """What holds the dates: the DDRs and actions the dated items wait on, the delays, the undated items and why,
    the milestones' duration words, the declared gates and the items late against their due date."""
    return {"ddr": sorted({d for t in plan["dated"] for d in t["ddr"]}),
            "ddr_items": sorted(t["id"] for t in plan["dated"] if t["ddr"]),
            "delays_h": _q(model["delays_h"]),
            "undated": [{"id": i, "why": w, "milestone": by_id[i]["milestone"]} for i, w in plan["undated"].items()],
            "durations": [{"milestone": m["id"], "words": m["durations"]} for m in model["milestones"]
                          if m["durations"]],
            "action": sorted({d for t in plan["dated"] for d in t.get("action") or []}),
            "action_items": sorted(t["id"] for t in plan["dated"] if t.get("action")),
            "declared": _declared(model),
            "late": [{"id": i["id"], "due": i["due"], "p80": i["dates"]["p80"]} for i in items if i["late"]]}


def _deferred(model: dict) -> dict:
    """The deferred items: their count, ids, and median hours and dollars corrected by the backtests' median ratio."""
    defer = model["deferred"]
    return {"items": len(defer), "ids": [i["id"] for i in defer],
            "hours": round(sum((i["hours"] or {}).get("median") or 0 for i in defer)
                           * _median(model["ratios"].get("*")), 2),
            "usd": round(sum((i["usd"] or {}).get("median") or 0 for i in defer)
                         * _median(model["usd_ratios"].get("*")), 2)}


def _capacity(model: dict) -> dict:
    """The capacity measured: its days, work days, hours and lanes per day, total hours."""
    caps = model["capacity"]["days"]
    work_days = [d for d in caps if d["hours"] > 0]
    return {"days": len(caps), "since": model["capacity"].get("since"), "work_days": len(work_days),
            "hours": _q([d["hours"] for d in caps]), "lanes": _q([d["lanes"] for d in work_days]),
            "total_h": round(sum(d["hours"] for d in caps), 2)}


def _error(model: dict) -> dict:
    """The backtests' error: their count, the ratio of actual to estimate, the classes measured apart."""
    return {"backtests": len(model["ratios"].get("*") or []), "ratio": _q(model["ratios"].get("*")),
            "classes": sorted(k for k in model["ratios"] if k != "*")}


def _scope(model: dict, plan: dict) -> dict:
    """What the forecast covers: the open, dated and proposed items, what it keeps, its history."""
    return {"open": len(model["items"]), "dated": len(plan["dated"]),
            "proposed": sum(1 for i in model["items"] if i["proposed"]), "keep": model["keep"],
            "history": model["history"]}


def _loose(model: dict, sim: dict, now: datetime) -> dict:
    """The forecast of the items in no milestone."""
    loose = [i["id"] for i in model["items"] if not i["milestone"]]
    return {"open": len(loose), "dated": sum(1 for i in loose if i in sim["finish"]), **_block(sim, now, loose),
            "work": _work(sim, ""), "chain": _chain(sim, "")}


def summarize(model: dict, sim: dict, runs: int, seed: int, snapshots: list[dict] | None = None) -> dict:
    """The forecast of ``model`` from its simulation ``sim``: per item, milestone, the loose items and the backlog,
    what holds the dates, the deferred items, the capacity and the error measured, the calibration on
    ``snapshots``."""
    now = datetime.fromisoformat(model["now"])
    plan = sim["plan"]
    by_id = {i["id"]: i for i in model["items"]}
    member_of = _members(sim)
    items = [_item(t, sim, now, member_of.get(t["id"], [])) for t in plan["dated"]]
    deferred_ids = {i["id"] for i in model["deferred"]}
    milestones = [_milestone(m, sim, now, [i for i in m["members"] if i in by_id], deferred_ids)
                  for m in model["milestones"]]
    return {"forecast": FORMAT, "project": model["project"], "as_of": model["now"], "seed": seed, "runs": sim["runs"],
            "code": {"brain": __version__, "model": MODEL_V}, "inputs": model["inputs"], "settings": settings(),
            "calibration": calibration(model["reached"], snapshots or []), "capacity": _capacity(model),
            "error": _error(model), "scope": _scope(model, plan), "flow": model["flow"],
            "gates": _gates(model, plan, items, by_id), "deferred": _deferred(model),
            "quota": quota_pace(), "not_modelled": list(NOT_MODELLED), "backlog": _backlog(model, sim, now),
            "no_milestone": _loose(model, sim, now), "milestones": milestones, "items": items,
            "past": dict(sorted((model.get("past") or {}).items()))}


def _chain(sim: dict, g: str) -> dict | None:
    """Group ``g``'s most frequent critical chain: its items from the first to start to the last to end, what each
    one waited on (``by``: now, gate, dependency, lane), each one's criticality index for the group (``index``), the
    share of futures it was exactly that chain (``share``) and the share whose finish the group's own gate set
    (``gated``). None without futures or a chain."""
    runs, chains = sim.get("runs"), (sim.get("chains") or {}).get(g)
    gated = round((sim.get("gated") or {}).get(g, 0) / runs, 3) if runs else 0.0
    if not runs or not chains:
        return {"items": [], "by": [], "index": [], "share": 0.0, "gated": gated} if runs and gated else None
    (ids, by), n = max(chains.items(), key=lambda kv: (kv[1], kv[0]))
    on = sim["on_chain"][g]
    return {"items": list(ids), "by": list(by), "index": [round(on[i] / runs, 3) for i in ids],
            "share": round(n / runs, 3), "gated": gated}


def _declared(model: dict) -> list[dict]:
    """The gates written on the nodes (props.gate), each with what it holds: [{gate, kind, state, items,
    milestones}], state 'drawn', 'undated' or 'passed'."""
    out: dict[str, dict] = {}
    for kind, rows in (("items", model["items"]), ("milestones", model["milestones"])):
        for n in rows:
            for g in n.get("gates") or ():
                e = out.setdefault(g["label"], {"gate": g["label"], "kind": g["kind"], "state": (
                    "passed" if g.get("passed") else "undated" if g.get("undated") else "drawn"),
                    "items": [], "milestones": []})
                e[kind].append(n["id"])
    return [out[k] for k in sorted(out)]


def _median(xs: list[float] | None) -> float:
    return _quantile(xs, 0.5) if xs else 1.0


# --- the quota (wi-brain-quota-pacing) ---

def quota_pace() -> str:
    """The quota line of brain.quota once it is there (wi-brain-quota-pacing), else 'quota pace unknown'."""
    try:
        q = importlib.import_module(".quota", __package__)
    except ModuleNotFoundError:
        return "quota pace unknown"
    try:
        line = (q.load_status() or {}).get("line") if hasattr(q, "load_status") else ""
    except (OSError, ValueError, AttributeError):
        line = ""
    return line or "quota pace unknown"
