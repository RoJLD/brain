"""``brain forecast``'s text: :func:`render` (the milestones, the whole backlog, the inputs and, with ``--items``, each
item), the critical chains of ``--critical`` (:func:`critical_lines`) and the line brain status shows
(:func:`status_line`), all read from a forecast's result (brain.forecast_summary). Split out of brain.forecast, which
keeps every name (wi-brain-engine-debt, batch 8); :func:`render` runs in sections, each a function of its own.
"""

from __future__ import annotations

import math
from collections import Counter
from datetime import date

from . import config
from .forecast_inputs import gate_kind
from .forecast_settings import HORIZON_DAYS, ForecastError


def _md(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{d:%b} {d.day}"


def span(block: dict, calibrated: bool = False) -> str:
    """'Nov 3 – Nov 7', 'Nov 20 – beyond 6 weeks', 'beyond 6 weeks'; p10 · p50 · p90 once calibrated."""
    shown, dt = block.get("shown"), block.get("dates")
    if not dt:
        return "no date"
    if shown == "beyond":
        return f"beyond {HORIZON_DAYS // 7} weeks"
    if shown == "partial":
        return f"{_md(dt['p10'])} – beyond {HORIZON_DAYS // 7} weeks"
    if calibrated:
        return f"{_md(dt['p10'])} · {_md(dt['p50'])} · {_md(dt['p90'])}"
    return f"{_md(dt['p10'])} – {_md(dt['p90'])}"


def _hours(w: dict | None) -> str:
    if not w or not w.get("hours"):
        return "-"
    h = w["hours"]
    return f"{h['p10']:.0f}–{h['p90']:.0f} h"


def _usd(q: dict | None) -> str:
    return f"${q['p10']:,.0f}–${q['p90']:,.0f}" if q else "-"


def label(res: dict) -> str:
    c = res["calibration"]
    return ("calibrated" if c["state"] == "calibrated" else
            f"uncalibrated: {c['judged']} of {c['needed']} reached milestones judged")


def growth(fl: dict) -> str:
    if not fl.get("days"):
        return "inflow unknown (no git history)"
    return (f"created {fl['created_per_day']:g}/day, closed {fl['closed_per_day']:g}/day over {fl['days']} day(s) "
            f"(s)")


def _kinds(ids: list[str], undated: list[dict]) -> str:
    """'2 after another project, 1 external blocker': the gates holding ``ids``, the most frequent first."""
    why = {u["id"]: u["why"] for u in undated}
    kinds = Counter(gate_kind(why[i]) for i in ids if i in why)
    return ", ".join(f"{n} {k}" for k, n in sorted(kinds.items(), key=lambda x: (-x[1], x[0])))


def backlog_line(res: dict) -> str:
    b, cal = res["backlog"], res["calibration"]["state"] == "calibrated"
    part = f" (its {b['dated']} dated items of {b['open']})" if b["undated"] else ""
    if b["shown"] == "growing":
        return (f"no date: it grows faster than it empties ({growth(res['flow'])}); today's scope alone{part}: "
                f"{span(b['frozen'], cal)} (d)")
    if b["shown"] == "undated":
        return (f"no date: {b['undated']} item(s) wait on gates the forecast cannot date; today's scope{part}: "
                f"{span(b['frozen'], cal)} (d)")
    if not b.get("dates"):
        return "no date: " + ("no observed capacity" if res["runs"] else "nothing to simulate")
    return f"{span(b, cal)} (d)" + ("; the inflow is not simulated" if res["flow"].get("days") else
                                    "; inflow unknown")


def _milestone_text(m: dict, undated: list[dict], cal: bool) -> str:
    if not m["open"] and not m.get("dates") and m["shown"] != "undated":
        text = f"no open item ({m['done']}/{m['items']} done): its trigger decides"
    elif m["shown"] == "undated":
        why = ", ".join(x for x in (gate_kind(m["held"]) if m.get("held") else "", _kinds(m["undated"], undated)) if x)
        text = f"not dated: {why}" + (
            f"; its dated part {span(m['part'], cal)}" if (m.get("part") or {}).get("dates") else "")
    else:
        text = span(m, cal)
    if m.get("deferred"):
        text += f"; {len(m['deferred'])} deferred item(s) out"
    if m.get("gates"):
        text += f"; gated: {', '.join(m['gates'])}"
    if m["durations"]:
        text += f"; its trigger names {', '.join(m['durations'])} with no gate (not modelled)"
    return text


def render(res: dict, show_items: bool = False) -> list[str]:
    """``brain forecast``'s text: its head, the milestones, the whole backlog, the inputs and, with ``show_items``,
    each item."""
    cal = res["calibration"]["state"] == "calibrated"
    undated = res["gates"]["undated"]
    lines = _head_lines(res, cal) + _milestone_lines(res, undated, cal)
    b = res["backlog"]
    lines += ["", f"Whole backlog: {b['open']} open item(s), {b['dated']} dated; work left {_hours(b.get('work'))}, "
                  f"{_usd((b.get('work') or {}).get('usd'))} at API prices (d)",
              f"  {backlog_line(res)}"]
    lines += ["", "Inputs", *_input_lines(res), *_gate_lines(res["gates"], undated), *_tail_lines(res)]
    if show_items:
        lines += _item_lines(res)
    return lines


def _head_lines(res: dict, cal: bool) -> list[str]:
    """The project, the time, the futures, the seed and the label, the legend, and why nothing was simulated."""
    lines = [f"brain forecast {res['project']}: {res['as_of'].replace('T', ' ')[:16]} UTC, {res['runs']} futures, seed "
             f"{res['seed']} — {label(res).upper() if not cal else 'CALIBRATED'}",
             "  (s) measured, (d) derived, (e) estimated; dates p10–p90"
             + ("" if cal else ", the p50 alone once calibrated") + f"; beyond {HORIZON_DAYS // 7} weeks no date"]
    if not res["runs"]:
        why = ("no finished item with sessions to estimate from" if not res["scope"]["history"] else
               "no observed capacity in the last days" if not res["capacity"]["total_h"] else "no open item to date")
        lines.append(f"  nothing simulated: {why}")
    return lines


def _milestone_lines(res: dict, undated: list[dict], cal: bool) -> list[str]:
    """The milestones, the dated ones first by their median, then the items in no milestone."""
    lines = ["", "Milestones (open items; work left p10–p90 (d); done p10–p90 (d))"]

    def order(m: dict) -> tuple:
        q = m.get("days") or (m.get("part") or {}).get("days")
        return (0 if m.get("days") else 1 if m["open"] else 2, (q or {}).get("p50", 0), m["id"])

    rows = sorted(res["milestones"], key=order)
    width = max([len(m["id"]) for m in rows] + [14])
    for m in rows:
        lines.append(f"  {m['id']:<{width}} {m['open']:>3} it.  {_hours(m.get('work')):>10}  "
                     f"{_milestone_text(m, undated, cal)}")
    nm = res["no_milestone"]
    if nm["open"]:
        text = (span(nm, cal) if nm.get("dates") else
                f"not dated: {_kinds([u['id'] for u in undated if not u['milestone']], undated)}"
                + (f"; its dated part {span(nm['part'], cal)}" if (nm.get("part") or {}).get("dates") else ""))
        lines.append(f"  {'(no milestone)':<{width}} {nm['open']:>3} it.  {_hours(nm.get('work')):>10}  {text}")
    return lines


def _input_lines(res: dict) -> list[str]:
    """The inputs measured: the capacity, the error factor, the scope."""
    lines = []
    c = res["capacity"]
    if c["hours"]:
        lines.append(f"  capacity (s)   {c['work_days']} of {c['days']} day(s) since {c['since']} with item work, "
                     f"{c['total_h']:.0f} h; a day p10–p90 {c['hours']['p10']:.1f}–{c['hours']['p90']:.1f} h, "
                     f"median {c['hours']['p50']:.1f} h; lanes {c['lanes']['p10']:.0f}–{c['lanes']['p90']:.0f}"
                     if c["lanes"] else f"  capacity (s)   no item work in {c['days']} day(s)")
    e = res["error"]
    lines.append(f"  error F (s)    {e['backtests']} backtests of the active time, ratio actual/estimate p10 "
                 f"{e['ratio']['p10']:.2f} · p50 {e['ratio']['p50']:.2f} · p90 {e['ratio']['p90']:.2f}"
                 + (f"; own factor: {', '.join(e['classes'])}" if e["classes"] else "")
                 if e["ratio"] else "  error F        no backtest yet: F = 1 (the range is too narrow)")
    s = res["scope"]
    lines.append(f"  scope (s)      {s['proposed']} item(s) with a proposed priority, each kept with p "
                 f"{s['keep']['rate']:.2f} ({s['keep']['kept']} proposals kept, {s['keep']['dropped']} dropped)")
    return lines


def _gate_lines(g: dict, undated: list[dict]) -> list[str]:
    """What holds the dates: the blocking DDRs, the items not dated, the owner's actions, the declared gates, the
    milestone triggers that name a duration, the alerts."""
    lines = []
    if g["ddr"]:
        lines.append(f"  gates (s)      {len(g['ddr'])} blocking DDR(s) hold {len(g['ddr_items'])} item(s); "
                     f"{config.name_of()}'s "
                     f"answer p10–p90 {g['delays_h']['p10']:.1f}–{g['delays_h']['p90']:.1f} h" if g["delays_h"] else
                     f"  gates          {len(g['ddr'])} blocking DDR(s), no answered DDR to time them")
    if g["undated"]:
        lines.append(f"  not dated      {len(g['undated'])} item(s): {_kinds([u['id'] for u in undated], undated)} "
                     "(--items lists them)")
    if g.get("action"):
        lines.append(f"  actions (s)    {len(g['action'])} pending action(s) only {config.name_of()} may do hold "
                     f"{len(g['action_items'])} item(s), timed by the actions done")
    for x in g.get("declared") or ():
        held = ", ".join(f"{len(x[k])} {k[:-1]}(s)" for k in ("milestones", "items") if x[k])
        lines.append(f"  gate           {x['gate']} ({x['state']}) holds {held}")
    if g["durations"]:
        lines.append(f"  calendar       {len(g['durations'])} milestone trigger(s) name a duration with no gate, not "
                     "modelled: " + ", ".join(f"{x['milestone']} ({', '.join(x['words'])})" for x in g["durations"]))
    for x in g.get("late") or ():
        lines.append(f"  ALERT          {x['id']}: its p80 {x['p80']} passes its due date {x['due']}")
    return lines


def _tail_lines(res: dict) -> list[str]:
    """The deferred items, the inflow, the quota, what is not modelled and the inputs' digests."""
    d = res["deferred"]
    return [f"  deferred       {d['items']} item(s) in the icebox, out of every date"
            + (f"; if everything thawed: {d['hours']:.0f} h, ${d['usd']:,.0f} (e)" if d["items"] else ""),
            f"  inflow         {growth(res['flow'])}; not simulated",
            f"  quota          {res['quota']}",
            f"  not modelled   {'; '.join(res['not_modelled'])}",
            f"  inputs         store {res['inputs']['store_commit'][:10] or '-'} "
            f"{res['inputs']['store_digest']}, model {res['inputs']['model_digest']}, brain "
            f"{res['code']['brain']} model v{res['code']['model']}"]


def _item_lines(res: dict) -> list[str]:
    """--items: each dated item's p10 · p50 · p80 · p90 by its median, then each item not dated and why."""
    lines = ["", "Items (p10 · p50 · p80 · p90 (d); ? a proposed priority, kept: the share of futures)"]
    for it in sorted(res["items"], key=lambda i: ((i["days"] or {}).get("p50", 0), i["id"])):
        dt = it["dates"]
        when = " · ".join(_md(dt[k]) for k in ("p10", "p50", "p80", "p90")) if dt else "-"
        waits = [*it["ddr"], *(it.get("action") or []), *(it.get("gates") or [])]
        extra = (f" kept {it['kept']:.0%}" if it["kept"] is not None and it["kept"] < 1 else "") + (
            f" after {', '.join(waits)}" if waits else "") + (f" due {it['due']}" if it.get("due") else "")
        lines.append(f"  {it['id']:<42} {it['priority'] or '-':<4} {when}{extra}")
    for u in res["gates"]["undated"]:
        lines.append(f"  {u['id']:<42} not dated: {u['why']}")
    return lines


# --- the critical chains (wi-brain-forecast-starts-critical) ---

BACKLOG = "*"           # the whole backlog's group in the futures (its chain: backlog.chain)
CHAIN_SHOWN = 4         # a chain's items a line names before « … »


def _short_id(nid: str, project: str) -> str:
    pre = f"wi-{project}-"
    return nid[len(pre):] if project and nid.startswith(pre) else nid


def bound(chain: dict | None) -> str:
    """What a chain says of its group's finish: 'capacity-bound' (its links are mostly lanes another item freed),
    'dependency-bound' (mostly depends_on, or a gate counted from the item before: a Go/NoGo's lag, a calendar from
    an item), 'one item' (a chain of one), '' without one."""
    if not chain or not chain.get("items"):
        return ""
    links = chain["by"][1:]
    lane, dep = links.count("lane"), links.count("dependency") + links.count("gate")
    if not links:
        return "one item"
    return "capacity-bound" if lane >= dep else "dependency-bound"


def chain_text(chain: dict | None, project: str = "", res: dict | None = None, limit: int = CHAIN_SHOWN) -> str:
    """« a 41 % → b 38 % → … (+3) · capacity-bound: 2 lanes, 2.7 h/day · this chain in 12 % of futures »; its own
    gate when it set the finish in most futures; '' without a chain."""
    if not chain:
        return ""
    if not chain.get("items"):
        return f"its own gate sets its finish in {chain.get('gated', 0):.0%} of futures"
    names = [f"{_short_id(i, project)} {x:.0%}" for i, x in zip(chain["items"], chain["index"], strict=True)]
    head = " → ".join(names[:limit]) + (f" → … (+{len(names) - limit})" if len(names) > limit else "")
    kind = bound(chain)
    cap = (res or {}).get("capacity") or {}
    if kind == "capacity-bound" and cap.get("lanes") and cap.get("hours"):
        kind += f": {cap['lanes']['p50']:.0f} lane(s), {cap['hours']['p50']:.1f} h/day"
    tail = [kind] if kind else []
    if chain["by"] and chain["by"][0] == "gate":
        tail.append("after a gate")
    tail.append(f"this chain in {chain['share']:.0%} of futures")
    if chain.get("gated"):
        tail.append(f"its own gate sets the finish in {chain['gated']:.0%}")
    return " · ".join([head, *tail])


def group_of(res: dict, ref: str) -> tuple[str, dict] | None:
    """(group id, its block) for ``ref``: a milestone's id, the same without its ``ms-<project>-`` prefix, ``*`` or
    ``backlog`` (the whole backlog), ``-`` (no milestone); None when the forecast has no such group. A joint forecast
    (brain.forecast_joint) looks for either form in each of its projects; ForecastError when several have it."""
    if ref in (BACKLOG, "backlog"):
        return BACKLOG, res.get("backlog") or {}
    if ref in ("-", "(no milestone)"):
        return "", res.get("no_milestone") or {}
    ms = {m["id"]: m for m in res.get("milestones") or []}
    for mid in (ref, f"ms-{res.get('project')}-{ref}", f"ms-{ref}"):
        if mid in ms:
            return mid, ms[mid]
    mid = _in_scope((res.get("joint") or {}).get("projects") or [], ms, ref)
    return (mid, ms[mid]) if mid else None


def _in_scope(names: list[str], ms: dict[str, dict], ref: str) -> str:
    """The id of the one milestone ``ref`` names in the projects ``names`` of a joint forecast ('' for none)."""
    found = []
    for p in names:
        found += [mid for mid in (f"{p}:{ref}", f"{p}:ms-{p}-{ref}", f"{p}:ms-{ref}") if mid in ms][:1]
    if len(found) > 1:
        raise ForecastError(f"--critical {ref}: several milestones: {', '.join(found)}: name one in full")
    return found[0] if found else ""


def critical_lines(res: dict, ref: str | None = None) -> list[str]:
    """``brain forecast --critical``: each dated group's critical chain (the backlog first, then the milestones by
    their median); with ``ref`` one group's chain and its items, each with its criticality index, its start and its
    finish p10-p90, the items outside the group marked."""
    head = (f"brain forecast {res.get('project') or ''} --critical: "
            f"{str(res.get('as_of') or '').replace('T', ' ')[:16]} UTC, {res.get('runs', 0)} futures, "
            f"{label(res).upper()}")
    return [head, *(_every_chain(res) if ref is None else _one_chain(res, ref))]


def _every_chain(res: dict) -> list[str]:
    """Each group's chain, the backlog first, then the milestones by their median."""
    p = res.get("project") or ""
    out = ["  the chain of each group (most futures): criticality index, share of futures in which the item lies on "
           "the chain that sets the group's finish (Van Slyke 1963)"]
    rows = [("backlog", (res.get("backlog") or {}).get("chain"))]
    ms = sorted((m for m in res.get("milestones") or [] if m.get("chain")),
                key=lambda m: ((m.get("days") or (m.get("part") or {}).get("days") or {}).get("p50", math.inf),
                               m["id"]))
    rows += [(m["id"], m["chain"]) for m in ms]
    width = max([len(r[0]) for r in rows] + [14])
    out += [f"  {g:<{width}} {chain_text(c, p, res)}" for g, c in rows if c]
    return out if len(out) > 1 else [*out, "  no chain: nothing simulated"]


def _one_chain(res: dict, ref: str) -> list[str]:
    """One group's chain, its members by their index (◆ on the chain), then the items of other groups on it."""
    p = res.get("project") or ""
    found = group_of(res, ref)
    if found is None:
        raise ForecastError(f"--critical {ref}: no such milestone in the forecast (an id, its short name, backlog or -)")
    gid, block = found
    chain = block.get("chain")
    name = {BACKLOG: "backlog", "": "(no milestone)"}.get(gid, gid)
    out = [f"  {name}: {chain_text(chain, p, res) or 'no chain: nothing simulated'}"]
    by = {i["id"]: i for i in res.get("items") or []}
    members = [i for i in res.get("items") or [] if gid in (i.get("critical") or {})]
    on = set((chain or {}).get("items") or [])
    out.append("  ◆ on its chain · criticality index · start and end p10–p90 (d)")
    for i in sorted(members, key=lambda i: (-(i["critical"].get(gid) or 0), i["id"])):
        out.append(_critical_row(i, gid, i["id"] in on, p))
    return out + _outside(chain, gid, by, p)


def _outside(chain: dict | None, gid: str, by: dict[str, dict], project: str) -> list[str]:
    """The items of other groups on a group's chain (a lane they held, a dependency outside it), named in one line."""
    outside = [nid for nid in (chain or {}).get("items") or []
               if nid not in by or gid not in (by[nid].get("critical") or {})]
    if not outside:
        return []
    names = ", ".join(_short_id(x, project) for x in outside[:CHAIN_SHOWN]) + (
        ", …" if len(outside) > CHAIN_SHOWN else "")
    return [f"  and {len(outside)} item(s) of other groups on its chain: {names}"]


def _critical_row(it: dict, gid: str, on: bool, project: str) -> str:
    st, dt = (it.get("start") or {}).get("dates"), it.get("dates")
    when = (f"start {_md(st['p10'])}–{_md(st['p90'])}" if st else "start -") + (
        f", end {_md(dt['p10'])}–{_md(dt['p90'])}" if dt else "")
    crit = f"{(it.get('critical') or {}).get(gid, 0):.0%}"
    return f"  {'◆' if on else ' '} {_short_id(it['id'], project):<40} {it.get('priority') or '-':<4} {crit:>5}  {when}"


# --- brain status ---

def status_line(res: dict) -> str:
    """The line brain status shows: the nearest milestone's range and the backlog's verdict."""
    if not res:
        return "no forecast yet (brain forecast)"
    cal = res["calibration"]["state"] == "calibrated"
    tag = "p10–p50–p90" if cal else "p10–p90, uncalibrated"
    near = [m for m in res["milestones"] if m.get("dates")]
    near.sort(key=lambda m: (m["days"]["p50"], m["id"]))
    head = f"next {near[0]['id']} {span(near[0], cal)} ({tag})" if near else "no milestone dated"
    b = res["backlog"]
    tail = (f"backlog no date: it grows faster than it empties ({res['flow']['created_per_day']:g}/day in, "
            f"{res['flow']['closed_per_day']:g}/day out)" if b["shown"] == "growing"
            else f"backlog {span(b, cal)}" if b.get("dates") else "backlog not dated")
    return f"{head}; {tail} (brain forecast)"
