"""The text of ``brain usage``'s report: its header (the window's cost, tokens and plans, whose the cost is, where the
sessions ran, a session's start), then each ``--by`` table under its title, then brain.spend's views
(wi-brain-token-ledger; split out of brain.cost by wi-brain-engine-debt, batch 9). brain.cost builds the report
(brain.cost.report) and keeps these names (brain.cost.render_report, brain.cost.sources_line)."""

from __future__ import annotations

from . import actor, spend, usage
from .usage_tables import PART_DIMS, SEQ_SESSIONS, SOURCE_DIMS, TIME_DIMS, TOKENS, TOP, WAVE_DIMS


def sources_line(src: dict, limit: int = 3) -> str:
    """``provider anthropic $12 (100%); harness claude-code $12 (100%); account main (Max) $10 (83%), ...``."""
    parts = []
    for dim in SOURCE_DIMS:
        rows = src.get(dim) or []
        if not rows:
            continue
        shown = [f"{r['key']}" + (f" ({', '.join(r['plans'])})" if r.get("plans") else "")
                 + f" {usage.usd(r['cost'])} ({pct(r['share'])})" for r in rows[:limit]]
        parts.append(f"{dim} " + ", ".join(shown) + (f" and {len(rows) - limit} more" if len(rows) > limit else ""))
    return "; ".join(parts)


def pct(x: float) -> str:
    """A share as a whole percentage."""
    return f"{x:.0%}"


def render_report(rep: dict, top: int = TOP) -> list[str]:
    win = f"{rep['since'] or 'the start'} to {rep['until'] or 'now'}"
    t = rep["tokens"]
    lines = [f"brain usage: {rep['sessions']} session(s) from {win}: {usage.usd(rep['cost'])} at API prices "
             f"(plan {', '.join(p for p in rep['plans'] if p) or '-'}); input {usage.ktok(t.get('input'))}, output "
             f"{usage.ktok(t.get('output'))}, cache read {usage.ktok(t.get('cache_read'))}, cache write "
             f"{usage.ktok(t.get('cache_write'))}" + (f"; {rep['unpriced']} message(s) of unknown models unpriced"
                                                     if rep["unpriced"] else "")]
    a = rep.get("agents")
    if a and (a["subagents"]["cost"] or a["workflows"]["cost"]):
        whole = rep["cost"] or 1e-9
        lines.append(f"  whose: main threads {usage.usd(a['main'])} ({pct(a['main'] / whole)}), subagents "
                     f"{usage.usd(a['subagents']['cost'])} ({pct(a['subagents']['cost'] / whole)}, "
                     f"{a['subagents']['count']} agent(s)), workflows {usage.usd(a['workflows']['cost'])} "
                     f"({pct(a['workflows']['cost'] / whole)}, {a['workflows']['runs']} run(s), "
                     f"{a['workflows']['agents']} agent(s))")
    if rep.get("sessions") and rep.get("sources"):
        lines.append(f"  where: {sources_line(rep['sources'])}")
    others = actor.calls_line(rep.get("calls") or [])
    if others:
        lines.append(f"  other agents' calls to the Brain's MCP server (every project, cost not known): {others}")
    s = rep["start"]
    if s["n"]:
        lines.append(f"  a session's start ({usage.START_MESSAGES} first messages): median {usage.usd(s['median'])}, "
                     f"p90 {usage.usd(s['p90'])}")
    for dim, rows in rep["tables"].items():
        lines += ["", *_render_table(dim, rows, top)]
    return lines + spend.render(rep, top)


def _dist(r: dict) -> str:
    if r.get("n", 0) < 2:
        return ""
    return f"median {usage.usd(r['median'])} (p25-p75 {usage.usd(r['p25'])}-{usage.usd(r['p75'])}, " \
           f"p90 {usage.usd(r['p90'])})"


def _render_table(dim: str, rows: list[dict], top: int) -> list[str]:
    """One ``--by`` table: the first ``top`` rows (0: all; a time table shows all), under its title."""
    shown = rows[:top or None]
    more = f" (top {top} of {len(rows)})" if top and len(rows) > top else ""
    return _TABLES.get(dim, _table_groups)(dim, rows, shown, more)


def _or_none(lines: list[str], rows: list[dict]) -> list[str]:
    return lines if rows else lines + ["  none"]


def _table_sequences(dim: str, rows: list[dict], shown: list[dict], more: str) -> list[str]:
    lines = [f"Script candidates: 3-step sequences in {SEQ_SESSIONS}+ sessions{more}"]
    lines += [f"  {usage.usd(r['total']):>9} {r['count']:>5}x {r['sessions']:>3} sess  {r['key']}" for r in shown]
    return _or_none(lines, rows)


def _table_time(dim: str, rows: list[dict], shown: list[dict], more: str) -> list[str]:
    lines = [f"By {dim}"]
    lines += [f"  {r['key']:<10} {usage.usd(r['total']):>9} {pct(r['share']):>4}  {r['sessions']:>3} sess  "
              f"{r['messages']:>5} msg  out {usage.ktok(r['output']):>5}  top {r['top']}" for r in rows]
    return lines


def _table_workflow(dim: str, rows: list[dict], shown: list[dict], more: str) -> list[str]:
    lines = [f"By workflow run{more}: its agents, the session that launched it"]
    for r in shown:
        ph = ", ".join(f"{k} {n} {usage.usd(c)}" for k, n, c in r["phases"][:4])
        lines.append(f"  {r['key'][:18]:<18} {usage.usd(r['total']):>9} {pct(r['share']):>4}  {r['agents']:>3} "
                     f"agent(s)  <{r['session']} {r['start'][:10]}  {ph}  {r['title'][:40]}".rstrip())
    return _or_none(lines, rows)


def _split(parts: dict[str, float]) -> str:
    """A session's cost in its parts, those of nothing left out: « own $3.00, sub-agents $1.00, children $9.00 »."""
    words = {"own": "own", "agents": "sub-agents", "children": "children"}
    return ", ".join(f"{words[k]} {usage.usd(v)}" for k, v in parts.items() if v >= 0.005) or f"own {usage.usd(0)}"


def _tree_line(r: dict) -> str:
    """A session's line of --by tree: what its subtree spent, its split, tokens, time, failed commands, its title."""
    tokens = sum(part.get(k) or 0 for part in r["tokens"].values() for k in TOKENS)
    many = f"  {r['sessions']} sess" if r["sessions"] > 1 else ""
    return (f"  {usage.usd(r['total']):>9} {pct(r['share']):>4}  {usage.ktok(tokens):>6} tok {usage.hours(r['active_s']):>6}"
            f"  {r['fails']:>3} failed  {'  ' * r['depth']}{r['key']}{many}  {r['title'][:50]}  ({_split(r['cost'])})")


def _table_tree(dim: str, rows: list[dict], shown: list[dict], more: str) -> list[str]:
    """--by tree: under each session its costliest children, as many as the table's rows (``shown``), the others summed
    on one line."""
    top = len(shown)
    kids: dict[str, list[dict]] = {}
    for r in rows:
        kids.setdefault(r["parent"], []).append(r)
    lines = [f"By tree{f' (the {top} costliest under each)' if more else ''}: a session with all it started: its cost, "
             "tokens, active time and failed commands are its own, its sub-agents' and its children's"]

    def walk(up: str) -> None:
        level = kids.get(up, [])
        for r in level[:top]:
            lines.append(_tree_line(r))
            walk(r["session"])
        if left := level[top:]:
            pad = "  " * left[0]["depth"]
            lines.append(f"  {usage.usd(sum(r['total'] for r in left)):>9} {pct(sum(r['share'] for r in left)):>4}"
                         f"{'':33}{pad}{len(left)} more")
    walk("")
    return _or_none(lines, rows)


def _table_wave(dim: str, rows: list[dict], shown: list[dict], more: str) -> list[str]:
    """--by wave or version: each one's cost, its items' apart from the sessions that served no item."""
    lines = [f"By {dim}{more}: its items' sessions, then those with no item (coordination, reviews); an item counts in "
             "the wave that holds it now"]
    projs = {r["project"] for r in rows if r["project"]}
    for r in shown:
        name = f"{r['project']}/{r['key']}" if len(projs) > 1 and r["project"] else r["key"]
        said = [r["release"]] if r.get("release") else r["waves"] if dim == "version" else \
            ["dropped"] if r.get("status") == "dropped" else []
        what = f"  {', '.join(said)}" if said else ""
        lines.append(f"  {name[:34]:<34} {usage.usd(r['total']):>9} {pct(r['share']):>4}  {r['items']:>3} item(s) "
                     f"{usage.usd(r['on_items']):>9}  no item {usage.usd(r['itemless']):>9}  {r['sessions']:>3} sess "
                     f"{usage.hours(r['active_s']):>6}{what}  {r.get('title', '')[:40]}".rstrip())
    return _or_none(lines, rows)


def _agent_line(r: dict) -> str:
    """An agent label's or role's row: its cost, count, kind, runs, models and, with a map, the agents off it."""
    models = ", ".join(f"{m.removeprefix('claude-')} {n}" for m, n in sorted((r.get("models") or {}).items()))
    runs = f", {r['runs']} run(s)" if r["runs"] else ""
    mapped = ""
    if r.get("expected"):
        mapped = (f"  (map {r['expected']}: {r['off']} off" + (f", {r['unknown']} unknown" if r.get("unknown") else "")
                  + ")")
    return (f"  {str(r['key'])[:40]:<40} {usage.usd(r['total']):>9} {pct(r['share']):>4}  n {r['n']:>3}  "
            f"{r['kind']}" + runs + "  " + models + mapped)


def _table_agents(dim: str, rows: list[dict], shown: list[dict], more: str) -> list[str]:
    lines = [f"By agent {'label' if dim == 'agent' else 'role'}{more}: the subagents and the workflow agents"]
    return _or_none(lines + [_agent_line(r) for r in shown], rows)


def _table_session(dim: str, rows: list[dict], shown: list[dict], more: str) -> list[str]:
    lines = [f"By session{more}"]
    for r in shown:
        budget = f"/{usage.ktok(r['budget'])}" if r.get("budget") else ""
        items = ",".join(r["items"][:2])
        lines.append(f"  {r['key']} {usage.usd(r['total']):>9} {pct(r['share']):>4}  {r['project'][:12]:<12} "
                     f"{r['cls'][:9]:<9} {usage.ktok(r['peak']):>5}{budget:<6} {usage.hours(r['active_s']):>6}  "
                     + (f"<{r['parent']} " if r["parent"] else "") + f"{items + ' ' if items else ''}"
                     f"{r['title'][:60]}")
    return lines


def _group_extra(dim: str, r: dict) -> str:
    """What a group's row adds after its count: an item's class, status, sessions and peak, a part's calls, a
    family's title."""
    if dim == "item":
        budget = f"/{usage.ktok(r['budget'])}" if r.get("budget") else ""
        return f" {r['cls'] or '-'} {r['status']} {r['sessions']} sess peak {usage.ktok(r['peak'])}{budget}"
    if dim in PART_DIMS:
        return f" {r.get('calls', 0)} call(s)" if dim != "phase" else f" {r.get('calls', 0)} msg"
    if dim == "family":
        return f" {r['title'][:50]}"
    return ""


def _table_groups(dim: str, rows: list[dict], shown: list[dict], more: str) -> list[str]:
    """A table of groups (a session, item or part dimension, a family): each one's total, share and distribution."""
    unit = rows[0].get("unit", "session") if rows else "session"
    lines = [f"By {dim}{more}" + (f": per {unit}" if dim not in PART_DIMS else ": per session using it")]
    for r in shown:
        lines.append(f"  {str(r['key'])[:40]:<40} {usage.usd(r['total']):>9} {pct(r['share']):>4}  "
                     f"n {r.get('n', 1):>3}{_group_extra(dim, r)}  {_dist(r)}".rstrip())
    return lines


# _render_table's renderer of each dimension, _table_groups for any other
_TABLES = {"sequences": _table_sequences, **dict.fromkeys(TIME_DIMS, _table_time), "workflow": _table_workflow,
           "agent": _table_agents, "role": _table_agents, "session": _table_session, "tree": _table_tree,
           **dict.fromkeys(WAVE_DIMS, _table_wave)}
