"""The joint forecast: the projects of a scope-tree node simulated together, in one run
(wi-brain-forecast-joint, first batch; spec-brain-psychohistory §4.1: dates do not sum, so a node's forecast is
simulated at the node, every project together).

Each project's model is gathered as ``brain forecast`` gathers it alone (:func:`brain.forecast_inputs.gather`: its
items' estimates come from its own finished items; a project with fewer than ``cost.MIN_SIMILAR`` of them takes the
scope's, :func:`_from_scope`, and its items' ``basis`` reads ``scope:<basis>``), then :func:`merge` makes one model of
them, which the same simulation and summary read (:func:`brain.forecast_sim.simulate`,
:func:`brain.forecast_summary.summarize`):

  ids        every item and milestone is named ``<project>:<id>``, the name ``after_external`` and an external gate
             already use, so two stores may hold the same id;
  capacity   one, the scope's: the active hours and the lanes of the sessions that served an item of any of its
             projects (the caller gives it, measured on the ledger joined to all of them), with the error ratios of
             the same ledger. The projects' own capacities are not added up: a day's hours are counted once;
  order      one: the scheduler's (in progress, the priority, the order, the default score), over every project;
  links      an item held « after another project » whose item is open in the scope waits on it as on a dependency
             and is dated; one that names an item outside the scope stays undated, as alone;
  the rest   the keep rate over every project's proposals; the owner's answer and action delays, once per root; the
             inflow summed.

The result is a forecast as ``brain forecast --json`` gives one (the same keys: the scope's backlog, every milestone,
every item, under the same honesty bar), named ``scope:<node>``, plus ``joint``: the node, each project's own range
from the same futures (its latest dated item in each), the links resolved, and what is left out (``left_out``): each
project or store of the scope not simulated under its own name, with why (a folder not on this machine, no graph store,
a hosted project, a store read under a project before it, or a second store: each project gives one, its first that no
project before it gave), then this batch's limits.

``brain forecast --scope <node>`` runs it on a node that holds several projects (brain.commands.forecast).

Not in this batch (``LEFT_OUT``, said in the result and its text): a milestone's own external gate is not resolved
between stores; no range per scope node below the one asked; the quota cap (not modelled alone either); no snapshot,
so the joint forecast is not judged yet and stays uncalibrated.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from . import cost, crossstore, gates, paths, projects, stateio
from .forecast_inputs import _capacity_of, _digest, _ratios
from .forecast_inputs import gather as gather_one
from .forecast_settings import RUNS, SEED, ForecastError, settings
from .forecast_sim import simulate
from .forecast_summary import _block, _q, summarize

OTHER = "after another project"   # the reason gather gives an item that waits on another project's item
LEFT_OUT = ("a milestone's own external gate is not resolved between stores",
            "no range per scope node below the one asked",
            "no snapshot: the joint forecast is not judged yet",
            "the capacity counts the sessions of this machine's ledger only: with other machines' missing, dates "
            "come out late")


def name(project: str, nid: str) -> str:
    """An item's or a milestone's name in the joint model: ``<project>:<id>`` ('' stays '')."""
    return f"{project}:{nid}" if nid else ""


def _ref(why: str, known: set[str], same: dict[str, list[str]]) -> str:
    """The item of the scope (``known``) a reason « after another project: … » names, by its first word as the model
    alone reads it (brain.gates.parse_ref); '' for none. It is looked for under the projects that hold a store of the
    one named (``same``) first: a link is read in a project's first store."""
    ref = gates.parse_ref(why.split(":", 1)[1]) if why.startswith(OTHER + ":") else None
    names = [name(p, ref[1]) for p in (*same.get(ref[0], ()), ref[0])] if ref else []
    return next((n for n in names if n in known), "")


def _gates(project: str, held: list[dict], known: set[str], same: dict[str, list[str]]) -> list[dict]:
    """A node's prepared gates in the joint model: a calendar counted from an item names it in full; an external gate
    the scope resolves (its item is in ``known``) is left out: the dependency replaces it."""
    out = []
    for g in held:
        if _ref(str(g.get("undated") or ""), known, same):
            continue
        out.append({**g, "after": name(project, g["after"])} if g.get("after") else dict(g))
    return out


def _item(project: str, row: dict, known: set[str], linked: list[dict], same: dict[str, list[str]]) -> dict:
    """One item's row in the joint model; ``linked`` gains the link the scope resolves."""
    nid = name(project, row["id"])
    out = {**row, "id": nid, "project": project, "milestone": name(project, row.get("milestone") or ""),
           "wave": name(project, row.get("wave") or ""),
           "parents": [name(project, p) for p in row.get("parents") or []]}
    if "deps" not in row:   # a deferred item's row is bare
        return out
    out["deps"] = [name(project, d) for d in row["deps"]]
    out["gates"] = _gates(project, row.get("gates") or [], known, same)
    ref = _ref(row.get("why") or "", known, same)
    if ref and ref != nid:
        out["why"] = ""
        out["deps"] = sorted(set(out["deps"]) | {ref})
        linked.append({"item": nid, "after": ref})
    return out


def _milestone(project: str, m: dict) -> dict:
    return {**m, "id": name(project, m["id"]), "project": project,
            "members": [name(project, i) for i in m["members"]],
            "gates": [{**g, "after": name(project, g["after"])} if g.get("after") else dict(g)
                      for g in m.get("gates") or []]}


def _flow(flows: list[dict]) -> dict:
    """The scope's inflow: the items created and closed over the longest window its stores have."""
    days = max((f.get("days") or 0 for f in flows), default=0)
    created, closed = sum(f.get("created") or 0 for f in flows), sum(f.get("closed") or 0 for f in flows)
    if not days:
        return {"days": 0, "created": 0, "closed": 0}
    return {"days": days, "since": min(f["since"] for f in flows if f.get("since")), "created": created,
            "closed": closed, "created_per_day": round(created / days, 2), "closed_per_day": round(closed / days, 2),
            "growing": created > closed, "start": min(f["start"] for f in flows if f.get("start"))}


def _keep(models: list[dict]) -> dict:
    kept, dropped = (sum(m["keep"][k] for m in models) for k in ("kept", "dropped"))
    return {"kept": kept, "dropped": dropped, "rate": round((kept + 1) / (kept + dropped + 2), 4)}


def _once(models: list[dict], roots: list[str], key: str) -> list[float]:
    """The delays of ``key``, each root's once (projects that share a root read the same decisions)."""
    seen, out = set(), []
    for m, root in zip(models, roots, strict=True):
        if root not in seen:
            seen.add(root)
            out += m.get(key) or []
    return sorted(out)


def _each(models: list[dict], key: str):
    """(project, row) for each row of ``key`` in every model, in the models' order."""
    for m in models:
        for x in m.get(key) or []:
            yield m["project"], x


def _rows(models: list[dict], same: dict[str, list[str]]) -> tuple[dict, list[dict]]:
    """(the joint model's items, deferred items, milestones, reached milestones and past, the links resolved)."""
    known = {name(p, i["id"]) for key in ("items", "deferred") for p, i in _each(models, key)}
    linked: list[dict] = []
    past = {name(m["project"], k): v for m in models for k, v in (m.get("past") or {}).items()}
    return {"items": [_item(p, i, known, linked, same) for p, i in _each(models, "items")],
            "deferred": [_item(p, i, known, linked, same) for p, i in _each(models, "deferred")],
            "milestones": [_milestone(p, x) for p, x in _each(models, "milestones")],
            "reached": [{**r, "id": name(p, r["id"])} for p, r in _each(models, "reached")], "past": past}, linked


def _inputs(models: list[dict], model: dict) -> dict:
    """The joint model's digests: each project's own, and the merged model's (a scope has no commit of its own)."""
    each = {m["project"]: m["inputs"] for m in models}
    return {"projects": each, "store_commit": "",
            "store_digest": _digest(sorted((p, i.get("store_digest")) for p, i in each.items())),
            "model_digest": _digest(model), "settings_digest": _digest(settings())}


def merge(node: str, models: list[dict], shared: dict, roots: list[str] | None = None,
          same: dict[str, list[str]] | None = None) -> dict:
    """One model of the projects' ``models`` (each as :func:`brain.forecast_inputs.gather` returns it), for scope
    ``node``. ``shared``: what is measured once for the scope: ``capacity``, ``ratios``, ``usd_ratios``,
    ``history``. ``roots``: each model's project root (its own name when not given). ``same``: {a project:
    those that hold a store it lists too}, so that a link which names the first still finds its item."""
    names = [m["project"] for m in models]
    roots = roots or names
    rows, linked = _rows(models, same or {})
    model = {"project": f"scope:{node}", "now": models[0]["now"] if models else "", **rows,
             "ratios": shared["ratios"], "usd_ratios": shared["usd_ratios"], "history": shared["history"],
             "capacity": shared["capacity"], "keep": _keep(models), "delays_h": _once(models, roots, "delays_h"),
             "action_delays_h": _once(models, roots, "action_delays_h"), "flow": _flow([m["flow"] for m in models]),
             "joint": {"node": node, "projects": names, "linked": linked}}
    model["inputs"] = _inputs(models, model)
    return model


def _stores(p: projects.Project) -> dict[str, Path]:
    """{key: store} of the project's stores with a schema, in its order ({} when its folder is not here)."""
    return {crossstore._key(s): s for s in p.stores if (s / "schema.yaml").is_file()} if p.root.is_dir() else {}


def _unread(p: projects.Project, first: dict[str, str]) -> list[str]:
    """What of a project of the scope is not simulated under its name, and why, a line each; ``first``: each store
    read -> the project it is counted under."""
    stores = _stores(p)
    if not p.root.is_dir():
        return [f"{p.name}: its folder is not on this machine"]
    if not stores:
        host = str((p.backlog or {}).get("in") or "").partition(":")[0].strip()
        return [f"{p.name}: " + (f"a hosted project, its items are read only as {host}'s" if host else
                                 "no graph store")]
    return [f"{p.name}: its store {crossstore._rel(store, p.root)} is " + (
                f"{first[key]}'s, its items are counted there" if key in first else
                "not simulated: a forecast reads one store of a project")
            for key, store in stores.items() if first.get(key) != p.name]


def _shares(projs: list[projects.Project]) -> tuple[list[projects.Project], dict[str, list[str]], list[str]]:
    """(the projects that give a store, each with the one it gives first; each project's holders of a store it lists
    too; what is not simulated, and why): each store of the scope is given once, by the first project that can."""
    read: list[projects.Project] = []
    first: dict[str, str] = {}        # a store given -> the project it is counted under
    same: dict[str, list[str]] = {}
    for p in projs:
        stores = _stores(p)
        same[p.name] = [first[key] for key in stores if key in first]
        key = next((k for k in stores if k not in first), "")
        if key:
            first[key] = p.name
            read.append(replace(p, stores=[stores[key]]) if same[p.name] else p)
    return read, same, [line for p in projs for line in _unread(p, first)]


def _from_scope(model: dict, project: str, led: cost.Ledger, pool: list[dict]) -> dict:
    """``model`` with its items estimated from ``pool``, the scope's finished items, when the project has fewer than
    ``cost.MIN_SIMILAR`` finished items of its own; untouched otherwise. An item keeps its own class, theme and kind;
    its default score follows its new hours."""
    if model["history"] >= cost.MIN_SIMILAR or len(pool) <= model["history"]:
        return model
    for row in (*model["items"], *model["deferred"]):
        it = led.items.get(row["id"])
        if it is None or it.project != project:   # an id two stores hold: the ledger knows one of them only
            continue
        est = cost.raw_estimate(pool, cost.target_of(led, row["id"]))
        if not est.get("active_s"):
            continue
        before = (row["hours"] or {}).get("median") or 1.0
        row["hours"] = {k: round(v / 3600, 4) for k, v in est["active_s"].items()}
        row["usd"] = {k: round(v, 4) for k, v in est["cost"].items()} if est.get("cost") else None
        row.update(basis=f"scope:{est['basis']}", n=est["n"])
        if "score" in row:   # value over effort (brain.forecast_inputs), the value unchanged
            row["score"] = round(row["score"] * max(before, 0.25) / max(row["hours"]["median"] or 1.0, 0.25), 4)
    return model


def gather(node: str, projs: list[projects.Project], led: cost.Ledger, now: datetime) -> dict:
    """The joint model of ``projs`` under scope ``node``: each project gathered with the ledger joined to it alone
    (its estimates, as ``brain forecast`` alone, or the scope's when its own history is too short), the capacity and
    the error ratios measured on ``led``, the ledger joined to all of them. A project gives its first store that no
    project before it gave: a store two projects list is simulated once, its items the first one's. A project or a
    store not simulated is named in ``joint.left_out``; none simulated: ForecastError."""
    read, same, out = _shares(projs)
    if not read:
        raise ForecastError(f"scope {node}: no project with a graph store ({'; '.join(out)})")
    if any(same[p.name] for p in read):   # one read from another store than its first: its sessions are counted too
        led = cost.Ledger(led.rows, read)
    pool = cost.history(led)
    models = [_from_scope(gather_one(p, cost.Ledger(led.rows, [p]), now), p.name, led, pool) for p in read]
    starts = [m["flow"]["start"] for m in models if m["flow"].get("start")]
    shared = {"capacity": _capacity_of(led, {"start": min(starts)} if starts else {},
                                       now.astimezone(timezone.utc).date()),
              "ratios": _ratios(cost.backtests(led, "active_s")), "usd_ratios": _ratios(cost.backtests(led)),
              "history": len(pool)}
    model = merge(node, models, shared, [str(p.root) for p in read], same)
    if out:
        model["joint"]["left_out"] = out
    return model


def save(res: dict) -> Path:
    """``<BRAIN_HOME>/forecast/@scope/<node>/latest.json`` (no project is named with an @): the node's last joint
    forecast."""
    out = paths.brain_home() / "forecast" / "@scope" / res["joint"]["node"] / "latest.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    stateio.write_atomic(out, json.dumps(res, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    return out


def _projects(model: dict, sim: dict, now: datetime) -> list[dict]:
    """Each project's own range from the scope's futures: its latest dated item in each, and what is left undated."""
    out = []
    for p in model["joint"]["projects"]:
        ids = [i["id"] for i in model["items"] if i["project"] == p]
        dated = [i for i in ids if i in sim["finish"]]
        hours = [sum(sim["hours"][i][k] or 0.0 for i in dated) for k in range(sim["runs"])]
        out.append({"project": p, "open": len(ids), "dated": len(dated), "undated": len(ids) - len(dated),
                    **_block(sim, now, ids), "hours": _q(hours)})
    return out


def run(model: dict, runs: int = RUNS, seed: int = SEED) -> dict:
    """The joint forecast of a merged ``model``: the scope's forecast and, under ``joint``, each project's range."""
    sim = simulate(model, runs, seed)
    res = summarize(model, sim, runs, seed, [])
    res["joint"] = {**model["joint"], "ranges": _projects(model, sim, datetime.fromisoformat(model["now"])),
                    "left_out": [*model["joint"].get("left_out", []), *LEFT_OUT]}
    return res


def _range(r: dict) -> str:
    """A project's range as text: its dates p10–p90 within the horizon, or why none is shown."""
    part = r.get("part") or r
    if not part.get("dates"):
        return "no date"
    if part["shown"] == "beyond":
        return "beyond the horizon: no date"
    span = f"{part['dates']['p10']} – " + (part["dates"]["p90"] if part["shown"] == "range" else "beyond the horizon")
    return span + (f" for its {r['dated']} dated item(s)" if r.get("part") else "")


def away_lines(res: dict) -> list[str]:
    """The projects and the stores of the scope not simulated under their name, each with why; [] when all are."""
    away = [x for x in res["joint"]["left_out"] if x not in LEFT_OUT]
    return ["  not simulated under its own name:", *(f"    {x}" for x in away)] if away else []


def lines(res: dict) -> list[str]:
    """The joint part of the text: each project's range from the same futures, the links
    the scope resolved, the projects not simulated and why, and this first batch's limits."""
    j = res["joint"]
    out = ["", f"Simulated together under {j['node']}: {len(j['projects'])} project(s), one capacity, one order (d)"]
    width = max((len(r["project"]) for r in j["ranges"]), default=0)
    for r in j["ranges"]:
        out.append(f"  {r['project']:<{width}}  {r['open']:>4} open, {r['undated']:>4} undated  {_range(r)}")
    out.append(f"  links between projects resolved: {len(j['linked'])}"
               + "".join(f"\n    {x['item']} after {x['after']}" for x in j["linked"][:10]))
    out += away_lines(res)
    out.append("  limits of this batch: " + "; ".join(x for x in j["left_out"] if x in LEFT_OUT))
    return out
