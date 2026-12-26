"""``brain perf --categories``: the hooks' run times per category (wi-brain-guard-timing-by-category), at zero token,
standard library only.

A hook's exec event (brain.selftime) names the path its run took, its ``category`` (the guard's: brain.guards.
CATEGORIES), and the seconds of its named parts, its ``steps`` (the start: bash to Python; the guard's config read,
parse, each check as ``guard:check``, the ledger writes, the notes). Per (hook, category), from the engine's exec
ledger of the period:

- the runs, their mean, p50, p95, p99 and max (nearest rank), and how many took SLOW_S (10 s) or more;
- the slow runs, slowest first: when, the hook, the category, the duration, and why: its largest steps and the part no
  step accounts for (the wait for a processor or a disk under load, mostly);
- ``--kills``: the runs Claude Code killed at the timeout, which write no event: the transcripts' ``hook_cancelled``
  entries of the period (brain.alerts reads the last 24 h of them), each filed under its category from the tool call
  it held (brain.guards.category on the transcript's tool_use of that id); a slow read (every transcript of the period),
  so asked for;
- ``--propose``: a soft deadline per guard category, from the history: the p99 times MARGIN (2), rounded up, bounded
  by FLOOR_S (5 s) and CEIL_S (27 s, brain.guards.DEADLINE_MAX_S: under guard.sh's backstop and the harness's 30 s),
  for a category with MIN_RUNS (30) runs; with the runs it would have cut, the kills, and the fail mode its leak risk
  asks (FAIL_MODES, brain.guards.DEADLINE_FAIL). A proposal printed as the config.json shape it would take
  (guards.deadlines and guards.deadline_fail, which the guard reads since wi-brain-guard-soft-deadline): the owner
  decides whether to set it.

**The machine's own deadlines** (wi-brain-guard-deadline-follows-load): :func:`remeasure`, run by brain sync and brain
refresh at most once a day, writes the proposal of the machine's last MEASURE_DAYS (7) days to
brain.guards.measured_file, which the guard reads: per category it takes the larger of the configured deadline and
this one. The view shows them while they hold.

An event written before 0.8.0 names no category: the guard's bash runs are filed as prefilter and cannot-run by their
task's suffix, the others as ``untagged``.
"""

from __future__ import annotations

import json
import math
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import paths, perf

SLOW_S = 10.0          # a run this slow or slower is listed with its steps
MARGIN = 2.0           # the proposal: p99 x MARGIN
FLOOR_S, CEIL_S = 5, 27   # bounded so (CEIL_S: brain.guards.DEADLINE_MAX_S, under the harness's 30 s)
MIN_RUNS = 30          # runs a category needs for a proposal
MEASURE_DAYS = 7       # the machine's own deadlines: the runs of its last days
MEASURE_EVERY = timedelta(days=1)
UNTAGGED = "untagged"
SUFFIX = re.compile(r"\s+\[([^\]]+)\]$")   # a hook's bash run: "hook guard shell [bash]"
SUFFIX_CATEGORY = {"bash": "prefilter", "cannot run": "cannot-run", "out of time": "out-of-time"}
BASH_RUNS = tuple(SUFFIX_CATEGORY.values())   # guard.sh's own runs: no deadline proposed for them
GUARD = "hook guard "
# What a guard category does when its deadline passes: closed where a leak is possible (a commit or a push the public
# and secrets checks did not finish judging; a session's security settings), ask for archive_session (the owner's
# card, as on an error), open elsewhere (the call goes through, as a harness kill does). brain.guards.DEADLINE_FAIL,
# which the guard applies (tests/test_guard_deadline.py checks they agree).
FAIL_MODES = {"shell:commit": "closed", "shell:push": "closed", "remote-control": "closed", "archive": "ask"}


def hook_of(task: str) -> str:
    """The hook a run belongs to: its task without the bash run's suffix ("hook guard shell [bash]": hook guard
    shell; "hook guard " with an empty argument: hook guard)."""
    return SUFFIX.sub("", task).strip()


def category_of(run: perf.Run) -> str:
    """The run's category, else the one its task's suffix implies (an event before 0.8.0), else UNTAGGED."""
    if run.category:
        return run.category
    m = SUFFIX.search(run.task)
    return SUFFIX_CATEGORY.get(m.group(1), UNTAGGED) if m else UNTAGGED


def _pct(sorted_xs: list[float], q: float) -> float:
    """The q-th percentile (0-100) of sorted values, nearest rank."""
    return sorted_xs[max(0, math.ceil(q / 100 * len(sorted_xs)) - 1)]


def table(runs: list[perf.Run], kills: dict[tuple[str, str], int] | None = None) -> list[dict]:
    """Per (hook, category): runs, mean, p50, p95, p99, max, the runs of SLOW_S or more, and the kills; the hooks in
    name order, each one's categories most runs first."""
    groups: dict[tuple[str, str], list[float]] = {}
    for r in runs:
        groups.setdefault((hook_of(r.task), category_of(r)), []).append(r.duration)
    for key in kills or {}:
        groups.setdefault(key, [])
    rows = []
    for (hook, cat), ds in groups.items():
        s = sorted(ds)
        row = {"hook": hook, "category": cat, "runs": len(s), "killed": (kills or {}).get((hook, cat), 0)}
        if s:
            row.update(mean_s=round(sum(s) / len(s), 3), p50_s=round(_pct(s, 50), 3), p95_s=round(_pct(s, 95), 3),
                       p99_s=round(_pct(s, 99), 3), max_s=round(s[-1], 3), slow=sum(d >= SLOW_S for d in s))
        rows.append(row)
    return sorted(rows, key=lambda r: (r["hook"], -r["runs"], r["category"]))


def why(run: perf.Run, top: int = 3) -> dict:
    """The run's largest steps (``top`` of them) and the part no step accounts for."""
    steps = sorted(run.steps, key=lambda kv: -kv[1])
    return {"steps": [[k, round(v, 3)] for k, v in steps[:top]],
            "unaccounted_s": round(max(run.duration - sum(v for _, v in run.steps), 0.0), 3)}


def slow_runs(runs: list[perf.Run], top: int) -> list[dict]:
    """The runs of SLOW_S or more, slowest first (``top`` of them; 0: all), each with why."""
    slow = sorted((r for r in runs if r.duration >= SLOW_S), key=lambda r: -r.duration)
    return [{"end": r.end.isoformat(), "hook": hook_of(r.task), "category": category_of(r),
             "duration_s": round(r.duration, 3), "version": r.version, **why(r)} for r in slow[:top or None]]


def propose(rows: list[dict], runs: list[perf.Run]) -> dict:
    """A soft deadline per guard category (module docstring): {"deadlines": [...], "config": the config.json shape}."""
    out = []
    for row in rows:
        if not row["hook"].startswith(GUARD.strip()) or row["category"] in BASH_RUNS:
            continue
        if row["runs"] < MIN_RUNS:
            out.append({**_key(row), "runs": row["runs"], "deadline_s": None,
                        "why": f"fewer than {MIN_RUNS} runs: the default deadline stays"})
            continue
        budget = min(CEIL_S, max(FLOOR_S, math.ceil(row["p99_s"] * MARGIN)))
        cut = sum(1 for r in runs if hook_of(r.task) == row["hook"] and category_of(r) == row["category"]
                  and r.duration > budget)
        out.append({**_key(row), "runs": row["runs"], "p99_s": row["p99_s"], "deadline_s": budget, "cut": cut,
                    "killed": row["killed"], "fail": FAIL_MODES.get(row["category"], "open")})
    tagged = [d for d in out if d["deadline_s"] is not None and d["category"] != UNTAGGED]
    config = {"guards": {"deadlines": {d["category"]: d["deadline_s"] for d in tagged},
                         "deadline_fail": {d["category"]: d["fail"] for d in tagged if d["fail"] != "open"}}}
    return {"margin": MARGIN, "floor_s": FLOOR_S, "ceil_s": CEIL_S, "min_runs": MIN_RUNS, "deadlines": out,
            "config": config}


def remeasure(now: datetime | None = None) -> bool:
    """The machine's own deadlines written for the guard (module docstring), from this machine's engine ledger; whether
    it wrote. Not before MEASURE_EVERY after the last measure; no file made while no category has MIN_RUNS runs, one
    already there then emptied. Never raises: a measure not taken leaves the last one, which the guard drops with age."""
    from . import guards, stateio

    now = now or datetime.now(timezone.utc)
    try:
        f = guards.measured_file()
        there = f.is_file()
        if there and timedelta(0) <= now - datetime.fromtimestamp(f.stat().st_mtime, timezone.utc) < MEASURE_EVERY:
            return False
        runs, _ = perf.load(None, now - timedelta(days=MEASURE_DAYS), now, None, GUARD.strip(), engine=True)
        own, counts = {}, {}
        for d in propose(table(runs), runs)["deadlines"]:
            cat = d["category"]
            if d["deadline_s"] is not None and cat != UNTAGGED:   # a category two hooks share: the longer
                own[cat] = max(own.get(cat, 0), d["deadline_s"])
                counts[cat] = counts.get(cat, 0) + d["runs"]
        if not own and not there:
            return False
        stateio.write_atomic(f, json.dumps({"v": guards.MEASURED_V, "at": now.isoformat(), "since_days": MEASURE_DAYS,
                                            "runs": counts, "deadlines": own}, indent=1, sort_keys=True) + "\n")
        return True
    except Exception:  # noqa: BLE001 - a measure never breaks the command that takes it
        return False


def _key(row: dict) -> dict:
    return {"hook": row["hook"], "category": row["category"]}


def kills(since: datetime, until: datetime) -> dict[tuple[str, str], int]:
    """The engine's hooks Claude Code killed at their timeout in the period, per (hook, category), from the
    transcripts' hook_cancelled entries (brain.alerts.hook_timeout_alerts reads the same): a guard's kill filed under
    the category of the tool call it held (brain.guards.category), found by its toolUseID in the same transcript;
    UNTAGGED when that call is not found, ``-`` for another hook."""
    from . import alerts, guards

    mine, out = alerts._engine_hooks(), {}
    try:
        files = [f for f in paths.projects_dir().rglob("*.jsonl") if f.stat().st_mtime >= since.timestamp()]
    except OSError:
        files = []
    for f in files:
        try:
            data = f.read_bytes()
        except OSError:
            continue
        at = data.find(alerts.CANCELLED)
        while at >= 0:
            start, end = data.rfind(b"\n", 0, at) + 1, data.find(b"\n", at)
            end = len(data) if end < 0 else end
            at = data.find(alerts.CANCELLED, end)
            try:
                line = json.loads(data[start:end])
            except ValueError:
                continue
            att = line.get("attachment") if isinstance(line, dict) else None
            when = perf._ts(line.get("timestamp")) if isinstance(att, dict) and att.get("timedOut") is True else None
            if not when or not since <= when <= until:
                continue
            m = alerts.HOOK_SCRIPT.search(str(att.get("command") or ""))
            if not m or m.group(1) not in mine:
                continue
            hook = " ".join(["hook", m.group(1), *([m.group(2)] if m.group(2) else [])])
            cat = "-"
            if m.group(1) == "guard":
                call = _tool_call(data, str(att.get("toolUseID") or ""))
                cat = guards.category({**call, "cwd": line.get("cwd")}) if call else UNTAGGED
            out[(hook, cat)] = out.get((hook, cat), 0) + 1
    return out


def _tool_call(data: bytes, tool_use_id: str) -> dict | None:
    """{"tool_name", "tool_input"} of the transcript's tool_use block ``tool_use_id``; None when it is not there."""
    if not tool_use_id.startswith("toolu_"):
        return None
    needle = f'"id":"{tool_use_id}"'.encode()
    at = data.find(needle)
    if at < 0:
        return None
    start, end = data.rfind(b"\n", 0, at) + 1, data.find(b"\n", at)
    try:
        line = json.loads(data[start:len(data) if end < 0 else end])
    except ValueError:
        return None
    content = (line.get("message") or {}).get("content") if isinstance(line, dict) else None
    for block in content if isinstance(content, list) else ():
        if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("id") == tool_use_id:
            return {"tool_name": block.get("name"), "tool_input": block.get("input")}
    return None


def report(runs: list[perf.Run], skipped: int, since: datetime, now: datetime, top: int = perf.TOP,
           with_kills: bool = False, with_proposal: bool = False, task: str | None = None) -> dict:
    killed = kills(since, now) if with_kills else None
    if killed and task:   # --task: a case-blind substring of the hook, as for the runs
        killed = {k: n for k, n in killed.items() if task.lower() in k[0].lower()}
    rows = table(runs, killed)
    rep = {"since": since.isoformat(), "until": now.isoformat(), "runs": len(runs), "skipped": skipped,
           "slow_s": SLOW_S, "kills_read": with_kills, "categories": rows, "slow": slow_runs(runs, top),
           "measured": in_force()}
    if with_proposal:
        rep["proposal"] = propose(rows, runs)
    return rep


def in_force() -> list[dict]:
    """The guard's deadline per category this machine measured: [{category, measured_s, configured_s, deadline_s,
    source}], what a run takes now (the larger, brain.guards.deadline_now); [] without a measure that holds."""
    from . import config, guards

    own = guards.measured_deadlines()
    if not own:
        return []
    try:
        conf = config.load().get("guards") or {}
    except Exception:  # noqa: BLE001 - as the guard: an unreadable config.json leaves the engine's deadlines
        conf = {}
    out = []
    for cat, s in sorted(own.items()):
        limit, source = guards.deadline_now(cat, conf, own)
        out.append({"category": cat, "measured_s": s, "configured_s": guards.deadline(cat, conf), "deadline_s": limit,
                    "source": source})
    return out


def _s(x) -> str:
    return "-" if x is None else perf._ms(x)


def render(rep: dict) -> list[str]:
    lines = [f"perf --categories: {rep['runs']} hook run(s), {rep['since'][:10]} to {rep['until'][:10]}"
             + (f" ({rep['skipped']} line(s) skipped)" if rep["skipped"] else "")
             + ("" if rep["kills_read"] else "; the kills: --kills reads the transcripts")]
    lines += ["", "per category (nearest-rank percentiles; slow: the runs of "
                  f"{perf.fmt_duration(rep['slow_s'])} or more; killed: at the harness timeout, no event)"]
    lines += perf._table(["hook", "category", "runs", "mean", "p50", "p95", "p99", "max", "slow", "killed"],
                         [[perf._task(r["hook"]), r["category"], r["runs"], _s(r.get("mean_s")), _s(r.get("p50_s")),
                           _s(r.get("p95_s")), _s(r.get("p99_s")), _s(r.get("max_s")), r.get("slow", 0),
                           r["killed"] if rep["kills_read"] else "?"] for r in rep["categories"]], "llrrrrrrrr")
    lines += ["", f"slow runs ({perf.fmt_duration(rep['slow_s'])} or more), slowest first, and why: the largest "
                  "steps, then what no step accounts for (a wait for a processor or a disk, mostly)"]
    if rep["slow"]:
        lines += perf._table(["end", "hook", "category", "took", "largest steps", "unaccounted"],
                             [[r["end"][:16].replace("T", " "), perf._task(r["hook"]), r["category"],
                               perf._ms(r["duration_s"]),
                               ", ".join(f"{k} {perf._ms(v)}" for k, v in r["steps"]) or "none recorded",
                               perf._ms(r["unaccounted_s"])] for r in rep["slow"]], "lllrll")
    else:
        lines.append("  none")
    if rep.get("measured"):
        lines += ["", "the guard's deadlines on this machine: the larger of the configured one and the one its own run "
                      "times ask for (brain sync measures them once a day)"]
        lines += perf._table(["category", "configured", "measured", "in force", "source"],
                             [[m["category"], f"{m['configured_s']:g} s", f"{m['measured_s']:g} s",
                               f"{m['deadline_s']:g} s", m["source"]] for m in rep["measured"]], "lrrrl")
    prop = rep.get("proposal")
    if prop:
        lines += ["", f"proposed soft deadlines per guard category (p99 x {prop['margin']:g}, rounded up, within "
                      f"{prop['floor_s']}-{prop['ceil_s']} s; cut: the runs of the period it would have stopped)"]
        lines += perf._table(["hook", "category", "runs", "p99", "deadline", "cut", "killed", "fail"],
                             [[perf._task(d["hook"]), d["category"], d["runs"], _s(d.get("p99_s")),
                               f"{d['deadline_s']} s" if d["deadline_s"] is not None else d["why"],
                               d.get("cut", ""), d.get("killed", "") if rep["kills_read"] else "?", d.get("fail", "")]
                              for d in prop["deadlines"]], "llrrlrrl")
        lines += ["", "as config.json would hold it (a proposal: the guard reads these keys; the owner decides)",
                  *("  " + x for x in json.dumps(prop["config"], indent=1).splitlines())]
    return lines


def main(since: str | None = None, task: str | None = None, top: int = perf.TOP, as_json: bool = False,
         with_kills: bool = False, with_proposal: bool = False, out=None, now: datetime | None = None) -> int:
    out = out or sys.stdout
    now = now or datetime.now(timezone.utc)
    try:
        start = perf.parse_since(since, now)
        runs, skipped = perf.load(None, start, now, None, task, engine=True)
    except perf.PerfError as exc:
        print(f"brain perf: {exc}", file=sys.stderr)
        return 2
    runs = [r for r in runs if r.task.startswith("hook ")]
    rep = report(runs, skipped, start, now, top, with_kills, with_proposal, task)
    if as_json:
        print(json.dumps(rep, ensure_ascii=False, indent=1), file=out)
    elif not runs and not any(r["killed"] for r in rep["categories"]):
        print(f"perf --categories: no hook run since {start.date()} in {Path(paths.ledger_dir()) / 'engine'}"
              + (f" for task ~{task!r}" if task else ""), file=out)
    else:
        print("\n".join(render(rep)), file=out)
    return 0
