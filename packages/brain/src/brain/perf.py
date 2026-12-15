"""``brain perf``: the execution-time ledger read back (spec 2026-10-30 governance §3.9), at zero token, standard library
only.

It reads the exec events of ``$BRAIN_HOME/ledger/exec-<yyyy-mm>.jsonl`` from the month of ``--since``, or the JSONL
files and folders named by ``--from`` (a project's own events store, same schema: brain.timing); events of another
kind (the ops error events) are left aside, and a line that is not an exec event is skipped and counted. A run belongs
to the period by its end. Per (project, task):

- the slowest steps: runs, failed runs (exit not 0), the median, p90 and max duration of the successful runs (all runs
  when none succeeded) and the total, longest median first;
- the trends: the median of the last RECENT_DAYS (7) days against the median before, in the period, for the tasks with
  MIN_RUNS (2) successful runs on each side, largest change first; slower when the median grew RATIO times (1.5) and by
  MIN_DELTA_S (1 s) at least, faster when it shrank as much;
- the regressions after a change: the median at the task's latest version (the version of its last run) against the
  version it ran before, MIN_RUNS successful runs each, when it grew RATIO times and by MIN_DELTA_S;
- the time lost per ISO week: the time of the failed runs (they must be redone), plus, for the successful runs slower
  than RATIO times their task's median, the time over that median.

``--engine`` reads the engine's own events instead (brain.selftime, ``$BRAIN_HOME/ledger/engine/``: every brain
command and every hook, project brain, the engine's version), with two more sections: the errors the engine caught
(per task, exception class and module:function, never a message) and the hooks' time per ISO week, the synchronous
ones apart (they block the tool call), against HOOK_WEEK_S (1 h, the revisit trigger of the PERF ADR: then
wi-brain-native-hooks). A run with a caught error counts in its row's ``errors``. A third section tells load from code
(:func:`load_split`, wi-brain-perf-load-split; spec-brain-perf-observatory §2.1), for the commands where the time goes:

- load: each run's concurrency is the number of other heavy brain runs (HEAVY_S, 1 s or more, a command or a hook)
  alive when it started, read from the ledger alone; the median per bucket (LOADS: 0-1 other, « quiet », 2-3, 4-7,
  8+) and the factor of the loaded runs over the quiet median of their own version, so that a slower version which
  ran on busy days is not counted as load;
- code: the quiet runs' median per engine version, and the factor from the first version to the last;
- the verdict: what grew RATIO times and by MIN_DELTA_S: ``code``, ``load``, ``code and load``, ``steady`` (neither),
  or ``unknown`` when a side has fewer than SPLIT_RUNS runs to say it (its factor is absent, never 1).

The commands that stay up waiting (RESIDENT) are neither load nor judged. Only brain runs are seen: an antivirus,
a suite or any other program makes a « quiet » run slower too, which the machine's samples tell (brain.sample).
"""

from __future__ import annotations

import json
import re
import statistics
import sys
from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import paths
from .timing import fmt_duration

RATIO, MIN_DELTA_S, MIN_RUNS, RECENT_DAYS, SINCE_DAYS, TOP = 1.5, 1.0, 2, 7, 28, 10
TASK_WIDTH = 48
HOOK_WEEK_S = 3600.0
HEAVY_S = 1.0            # a brain run this long is load for the runs that start while it is alive
LOADS = (("0-1", 0), ("2-3", 2), ("4-7", 4), ("8+", 8))   # the others alive at a run's start: a bucket and its floor
QUIET = LOADS[0][0]
SPLIT_RUNS = 5           # the runs a side of the load split needs before its factor is said
VERSIONS_SHOWN = 6       # the last versions a load-split line shows
# The commands that stay up waiting on a client, a key, a CI run or a clock: alive for hours, they load nothing.
RESIDENT = frozenset({"brain serve", "brain mcp serve", "brain tui", "brain sample", "brain gate", "brain ship"})
# The hooks Claude Code runs async (hooks.json: capture, except at session end): they do not block a tool call.
ASYNC_HOOKS = ("hook capture post-tool-use", "hook capture session-start", "hook capture stop")


class PerfError(Exception):
    """A bad --since or --from (exit code 2)."""


@dataclass(frozen=True)
class Run:
    project: str
    task: str
    version: str
    host: str
    end: datetime
    duration: float
    exit: int | None
    error: str = ""
    category: str = ""       # the path the run took (brain.selftime.tag; the guard's, brain.guards.CATEGORIES)
    steps: tuple = ()        # ((name, seconds), ...): its parts of 10 ms or more (brain.selftime.step)

    @property
    def ok(self) -> bool:
        return self.exit in (0, None)

    @property
    def start(self) -> float:
        """Its start, epoch seconds."""
        return self.end.timestamp() - self.duration


def _ts(text) -> datetime | None:
    if not isinstance(text, str) or "T" not in text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def parse_since(text: str | None, now: datetime) -> datetime:
    """``28d``, ``4w``, a date (YYYY-MM-DD, UTC midnight) or an ISO time; default SINCE_DAYS days before ``now``."""
    if not text:
        return now - timedelta(days=SINCE_DAYS)
    m = re.fullmatch(r"\s*(\d+)\s*([dw])\s*", text)
    if m:
        return now - timedelta(days=int(m.group(1)) * (7 if m.group(2) == "w" else 1))
    dt = _ts(text) or _ts(f"{text.strip()}T00:00:00")
    if not dt:
        raise PerfError(f"--since {text!r}: expected Nd, Nw, YYYY-MM-DD or an ISO time")
    return dt


def _months(d: Path, kind: str, since: datetime) -> list[Path]:
    """``<d>/<kind>-[bash-]<yyyy-mm>[-<dd>].jsonl`` (a month's file, or a day's: brain.selftime) from ``since``'s
    month on."""
    from .stateio import month_of

    month = since.astimezone(timezone.utc).strftime("%Y-%m")
    return sorted(f for f in d.glob(f"{kind}-*.jsonl") if month_of(f.name) >= month)


def files(sources: list[str] | None, since: datetime, engine: bool = False) -> list[Path]:
    """The JSONL files to read: --from files and folders (*.jsonl), else the ledger's exec months from ``since``'s
    (``engine``: the engine's own, brain.selftime)."""
    if engine:
        return _months(paths.ledger_dir() / "engine", "exec", since)
    if not sources:
        return _months(paths.ledger_dir(), "exec", since)
    out: list[Path] = []
    for s in sources:
        p = Path(s).expanduser()
        if p.is_dir():
            out += sorted(p.glob("*.jsonl"))
        elif p.is_file():
            out.append(p)
        else:
            raise PerfError(f"--from {s}: no such file or folder")
    return out


def _run(ev) -> Run | None:
    if not isinstance(ev, dict):
        return None
    end = _ts(ev.get("end") or ev.get("at"))
    d, code, task = ev.get("duration_s"), ev.get("exit"), ev.get("task")
    if (not end or not isinstance(task, str) or not task or isinstance(d, bool) or not isinstance(d, (int, float))
            or d < 0 or (code is not None and (isinstance(code, bool) or not isinstance(code, int)))):
        return None
    cat = ev.get("category")
    steps = ev.get("steps") if isinstance(ev.get("steps"), dict) else {}
    return Run(str(ev.get("project") or "-"), task, str(ev.get("version") or ""), str(ev.get("host") or ""), end,
               float(d), code, str(ev.get("error") or ""), cat if isinstance(cat, str) else "",
               tuple((str(k), float(v)) for k, v in steps.items()
                     if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0))


def load(sources: list[str] | None = None, since: datetime | None = None, until: datetime | None = None,
         project: str | None = None, task: str | None = None, engine: bool = False) -> tuple[list[Run], int]:
    """(the exec runs of the period, sorted by end; the number of lines skipped). ``task``: a case-blind substring.
    ``engine``: the engine's own events (brain.selftime)."""
    now = datetime.now(timezone.utc)
    since = since or now - timedelta(days=SINCE_DAYS)
    runs, skipped = [], 0
    for f in files(sources, since, engine):
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            skipped += 1
            continue
        for line in text.splitlines():
            if not line.strip():
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                skipped += 1
                continue
            if not isinstance(ev, dict) or ev.get("kind", "exec") != "exec":
                continue
            r = _run(ev)
            if r is None:
                skipped += 1
                continue
            if r.end < since or (until and r.end > until):
                continue
            if project and r.project != project:
                continue
            if task and task.lower() not in r.task.lower():
                continue
            runs.append(r)
    return sorted(runs, key=lambda r: r.end), skipped


def _groups(runs: list[Run]) -> dict[tuple[str, str], list[Run]]:
    out: dict[tuple[str, str], list[Run]] = {}
    for r in runs:
        out.setdefault((r.project, r.task), []).append(r)
    return out


def _p90(xs: list[float]) -> float:
    s = sorted(xs)
    return s[max(0, -(-9 * len(s) // 10) - 1)]  # nearest rank


def _durations(runs: list[Run]) -> list[float]:
    return [r.duration for r in runs if r.ok] or [r.duration for r in runs]


def slowest(runs: list[Run]) -> list[dict]:
    rows = []
    for (project, task), rs in _groups(runs).items():
        ds = _durations(rs)
        rows.append({"project": project, "task": task, "runs": len(rs), "failed": sum(not r.ok for r in rs),
                     "errors": sum(bool(r.error) for r in rs), "median_s": round(statistics.median(ds), 3), "p90_s": round(_p90(ds), 3),
                     "max_s": round(max(ds), 3), "total_s": round(sum(r.duration for r in rs), 3),
                     "last_s": round(rs[-1].duration, 3)})
    return sorted(rows, key=lambda r: (-r["median_s"], r["project"], r["task"]))


def _verdict(before: float, after: float) -> str:
    if after >= RATIO * before and after - before >= MIN_DELTA_S:
        return "slower"
    if before >= RATIO * after and before - after >= MIN_DELTA_S:
        return "faster"
    return ""


def trends(runs: list[Run], now: datetime) -> list[dict]:
    cut = now - timedelta(days=RECENT_DAYS)
    rows = []
    for (project, task), rs in _groups(runs).items():
        before = [r.duration for r in rs if r.ok and r.end < cut]
        recent = [r.duration for r in rs if r.ok and r.end >= cut]
        if len(before) < MIN_RUNS or len(recent) < MIN_RUNS:
            continue
        b, a = statistics.median(before), statistics.median(recent)
        if b <= 0:
            continue
        rows.append({"project": project, "task": task, "before_s": round(b, 3), "recent_s": round(a, 3),
                     "change": round(a / b - 1, 4), "runs_before": len(before), "runs_recent": len(recent),
                     "verdict": _verdict(b, a)})
    return sorted(rows, key=lambda r: (-r["change"], r["project"], r["task"]))


def regressions(runs: list[Run]) -> list[dict]:
    rows = []
    for (project, task), rs in _groups(runs).items():
        latest = rs[-1].version
        if not latest:
            continue
        first = next(i for i, r in enumerate(rs) if r.version == latest)
        previous = next((r.version for r in reversed(rs[:first]) if r.version and r.version != latest), "")
        if not previous:
            continue
        old = [r.duration for r in rs if r.ok and r.version == previous]
        new = [r.duration for r in rs if r.ok and r.version == latest]
        if len(old) < MIN_RUNS or len(new) < MIN_RUNS:
            continue
        b, a = statistics.median(old), statistics.median(new)
        if b > 0 and _verdict(b, a) == "slower":
            rows.append({"project": project, "task": task, "from": previous, "to": latest, "before_s": round(b, 3),
                         "after_s": round(a, 3), "change": round(a / b - 1, 4), "runs_before": len(old),
                         "runs_after": len(new), "since": next(r.end for r in rs if r.version == latest).isoformat()})
    return sorted(rows, key=lambda r: (-r["change"], r["project"], r["task"]))


def weeks(runs: list[Run]) -> list[dict]:
    base = {}
    for k, rs in _groups(runs).items():
        ok = [r.duration for r in rs if r.ok]
        if ok:
            base[k] = statistics.median(ok)
    out: dict[str, dict] = {}
    for r in runs:
        y, w, _ = r.end.isocalendar()
        row = out.setdefault(f"{y}-W{w:02d}", {"week": f"{y}-W{w:02d}", "runs": 0, "total_s": 0.0, "failed_s": 0.0,
                                               "slow_s": 0.0})
        row["runs"] += 1
        row["total_s"] += r.duration
        median = base.get((r.project, r.task))
        if not r.ok:
            row["failed_s"] += r.duration
        elif median and r.duration > RATIO * median:
            row["slow_s"] += r.duration - median
    rows = []
    for k in sorted(out):
        row = out[k]
        row["lost_s"] = row["failed_s"] + row["slow_s"]
        rows.append({k2: round(v, 3) if isinstance(v, float) else v for k2, v in row.items()})
    return rows


def engine_errors(since: datetime, until: datetime | None = None) -> list[dict]:
    """The error events the engine caught (brain.selftime) in the period, per (task, class, module:function): their
    count, first and last time, most first."""
    out: dict[tuple, dict] = {}
    for f in _months(paths.ledger_dir() / "engine", "error", since):
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            at = _ts(ev.get("at")) if isinstance(ev, dict) and ev.get("kind") == "error" else None
            if not at or at < since or (until and at > until):
                continue
            details = ev.get("details") if isinstance(ev.get("details"), dict) else {}
            key = (str(ev.get("task") or "-"), str(ev.get("code") or "-"), str(details.get("where") or ""))
            row = out.setdefault(key, {"task": key[0], "code": key[1], "where": key[2], "count": 0,
                                       "first": at.isoformat(), "last": at.isoformat()})
            row["count"] += 1
            row["first"], row["last"] = min(row["first"], at.isoformat()), max(row["last"], at.isoformat())
    return sorted(out.values(), key=lambda r: (-r["count"], r["task"], r["code"]))


def hook_weeks(runs: list[Run]) -> list[dict]:
    """The hooks' time per ISO week: all, and the synchronous ones' (they block the tool call; not ASYNC_HOOKS)."""
    out: dict[str, dict] = {}
    for r in runs:
        if not r.task.startswith("hook "):
            continue
        y, w, _ = r.end.isocalendar()
        row = out.setdefault(f"{y}-W{w:02d}", {"week": f"{y}-W{w:02d}", "runs": 0, "total_s": 0.0, "blocking_s": 0.0})
        row["runs"] += 1
        row["total_s"] += r.duration
        if not r.task.startswith(ASYNC_HOOKS):
            row["blocking_s"] += r.duration
    return [{k: round(v, 3) if isinstance(v, float) else v for k, v in out[k].items()} for k in sorted(out)]


def _heavy(r: Run) -> bool:
    return r.duration >= HEAVY_S and r.task not in RESIDENT


def concurrency(runs: list[Run]) -> list[int]:
    """For each run, how many other heavy ones (HEAVY_S or more, never a RESIDENT one) were alive when it started. A
    run still going is in no ledger yet, so it is not counted."""
    heavy = [(r.start, r.end.timestamp()) for r in runs if _heavy(r)]
    starts, ends = sorted(s for s, _ in heavy), sorted(e for _, e in heavy)
    # alive at a start: those started by then, less those ended by then; a heavy run counts itself, so one less
    return [max(bisect_right(starts, r.start) - bisect_right(ends, r.start) - _heavy(r), 0) for r in runs]


def _bucket(others: int) -> str:
    return next(name for name, floor in reversed(LOADS) if others >= floor)


def _version_key(v: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", v)[:3]), v


def load_split(runs: list[Run], task: str | None = None, top: int = TOP) -> list[dict]:
    """Load told from code (the module's docstring) for the commands whose median is MIN_DELTA_S or more, the one that
    took the most time first: ``[{task, runs, total_s, loads: [{others, runs, median_s}], versions: [{version, runs,
    median_s}], load: {factor, runs} | None, code: {factor, from, to} | None, verdict}]``. ``runs``: every engine run
    of the period, since each is another one's load; ``task``: only the tasks that hold this text are judged."""
    by: dict[str, list[tuple[Run, str]]] = {}
    for r, others in zip(runs, concurrency(runs), strict=True):
        if r.ok and r.task not in RESIDENT and (not task or task.lower() in r.task.lower()):
            by.setdefault(r.task, []).append((r, _bucket(others)))
    rows = [_split_row(name, rs) for name, rs in by.items()
            if statistics.median(r.duration for r, _ in rs) >= MIN_DELTA_S]
    return sorted(rows, key=lambda r: (-r["total_s"], r["task"]))[:top or None]


def _split_row(task: str, rs: list[tuple[Run, str]]) -> dict:
    loads: dict[str, list[float]] = {}
    quiet: dict[str, list[float]] = {}
    for r, bucket in rs:
        loads.setdefault(bucket, []).append(r.duration)
        if bucket == QUIET and r.version:
            quiet.setdefault(r.version, []).append(r.duration)
    medians = {v: statistics.median(quiet[v]) for v in sorted(quiet, key=_version_key)}
    load, load_grew = _load_factor(rs, quiet, medians)
    code, code_grew = _code_factor(quiet, medians)
    grew = [name for name, yes in (("code", code_grew), ("load", load_grew)) if yes]
    return {"task": task, "runs": len(rs), "total_s": round(sum(r.duration for r, _ in rs), 3),
            "loads": [{"others": b, "runs": len(loads[b]), "median_s": round(statistics.median(loads[b]), 3)}
                      for b, _ in LOADS if b in loads],
            "versions": [{"version": v, "runs": len(quiet[v]), "median_s": round(m, 3)} for v, m in medians.items()],
            "load": load, "code": code,
            "verdict": " and ".join(grew) or ("steady" if load and code else "unknown")}


def _load_factor(rs: list[tuple[Run, str]], quiet: dict[str, list[float]],
                 medians: dict[str, float]) -> tuple[dict | None, bool]:
    """The loaded runs over the quiet median of their own version: ({factor, runs}, whether it grew); (None, False)
    under SPLIT_RUNS loaded runs of a version that has SPLIT_RUNS quiet ones."""
    pairs = [(r.duration, medians[r.version]) for r, bucket in rs
             if bucket != QUIET and len(quiet.get(r.version, ())) >= SPLIT_RUNS and medians[r.version] > 0]
    if len(pairs) < SPLIT_RUNS:
        return None, False
    factor = statistics.median(d / m for d, m in pairs)
    return ({"factor": round(factor, 2), "runs": len(pairs)},
            factor >= RATIO and statistics.median(d - m for d, m in pairs) >= MIN_DELTA_S)


def _code_factor(quiet: dict[str, list[float]], medians: dict[str, float]) -> tuple[dict | None, bool]:
    """The quiet median of the last version over the first's: ({factor, from, to}, whether it grew); (None, False)
    without two versions of SPLIT_RUNS quiet runs."""
    known = [v for v in medians if len(quiet[v]) >= SPLIT_RUNS]
    if len(known) < 2 or medians[known[0]] <= 0:
        return None, False
    first, last = medians[known[0]], medians[known[-1]]
    return {"factor": round(last / first, 2), "from": known[0], "to": known[-1]}, _verdict(first, last) == "slower"


def report(runs: list[Run], skipped: int, since: datetime, now: datetime, project: str | None = None,
           top: int = TOP, engine: bool = False, split: list[dict] | None = None) -> dict:
    rep = {"since": since.isoformat(), "until": now.isoformat(), "project": project, "runs": len(runs),
           "tasks": len(_groups(runs)), "projects": sorted({r.project for r in runs}), "skipped": skipped,
           "slowest": slowest(runs)[:top or None], "trends": trends(runs, now)[:top or None],
           "regressions": regressions(runs), "weeks": weeks(runs)}
    if engine:
        rep.update(engine=True, errors=engine_errors(since, now), hook_weeks=hook_weeks(runs),
                   load_split=load_split(runs, top=top) if split is None else split)
    return rep


def _table(headers: list[str], rows: list[list], align: str) -> list[str]:
    cells = [[str(c) for c in row] for row in [headers, *rows]]
    widths = [max(len(r[i]) for r in cells) for i in range(len(headers))]
    return ["  " + "  ".join(c.rjust(w) if a == "r" else c.ljust(w) for c, w, a in zip(r, widths, align)).rstrip()
            for r in cells]


def _task(t: str) -> str:
    return t if len(t) <= TASK_WIDTH else t[:TASK_WIDTH - 3] + "..."


def _split_lines(rows: list[dict]) -> list[str]:
    """The load split in words: the medians by load with the two factors and the verdict, then each command's quiet
    median per engine version."""
    lines = ["", f"load or code (the median by how many other brain runs of {HEAVY_S:g} s or more were alive at the "
                 f"start, {QUIET} being quiet; grew: x{RATIO:g} and {MIN_DELTA_S:g} s)"]
    if not rows:
        return [*lines, f"  none: no command with a median of {MIN_DELTA_S:g} s or more"]

    def cell(r: dict, bucket: str) -> str:
        got = next((x for x in r["loads"] if x["others"] == bucket), None)
        return f"{fmt_duration(got['median_s'])} ({got['runs']})" if got else "-"
    lines += _table(["task", *(b for b, _ in LOADS), "load", "code", "verdict"],
                    [[_task(r["task"]), *(cell(r, b) for b, _ in LOADS),
                      f"x{r['load']['factor']:g}" if r["load"] else "-",
                      f"x{r['code']['factor']:g}" if r["code"] else "-", r["verdict"]] for r in rows], "lrrrrrrl")
    lines.append("  the quiet median per engine version")
    for r in rows:
        shown = r["versions"][-VERSIONS_SHOWN:]
        text = ", ".join(f"{v['version']} {fmt_duration(v['median_s'])} ({v['runs']})" for v in shown)
        lines.append(f"    {_task(r['task'])}: {text or 'no quiet run'}")
    return lines


def _ms(s: float) -> str:
    """A hook or a quick command in milliseconds (0.512 s: 512 ms), a longer one as fmt_duration."""
    return f"{s * 1000:.0f} ms" if s < 1 else fmt_duration(s)


def render(rep: dict) -> list[str]:
    engine = rep.get("engine")
    scope = ("the engine's own runs (commands and hooks)" if engine else
             f"project {rep['project']}" if rep["project"] else f"{len(rep['projects'])} project(s)")
    lines = [f"perf: {rep['runs']} run(s) of {rep['tasks']} task(s), {scope}, {rep['since'][:10]} to "
             f"{rep['until'][:10]}" + (f" ({rep['skipped']} line(s) skipped)" if rep["skipped"] else "")]
    lines += ["", "slowest steps (median of the successful runs)"]
    if engine:
        lines += _table(["task", "runs", "failed", "errors", "median", "p90", "max", "total"],
                        [[_task(r["task"]), r["runs"], r["failed"], r["errors"], _ms(r["median_s"]), _ms(r["p90_s"]),
                          _ms(r["max_s"]), fmt_duration(r["total_s"])] for r in rep["slowest"]], "lrrrrrrr")
    else:
        lines += _table(["project", "task", "runs", "failed", "median", "p90", "max", "total"],
                        [[r["project"], _task(r["task"]), r["runs"], r["failed"], fmt_duration(r["median_s"]),
                          fmt_duration(r["p90_s"]), fmt_duration(r["max_s"]), fmt_duration(r["total_s"])]
                         for r in rep["slowest"]], "llrrrrrr")
    lines += ["", f"trends (median of the last {RECENT_DAYS} days against before)"]
    if rep["trends"]:
        lines += _table(["project", "task", "before", "last days", "change", ""],
                        [[r["project"], _task(r["task"]), fmt_duration(r["before_s"]), fmt_duration(r["recent_s"]),
                          f"{r['change']:+.0%}", r["verdict"]] for r in rep["trends"]], "llrrrl")
    else:
        lines.append(f"  none: no task has {MIN_RUNS} successful runs both in the last {RECENT_DAYS} days and before")
    lines += ["", f"regressions after a change (median at the latest version against the one before, x{RATIO:g})"]
    if rep["regressions"]:
        lines += _table(["project", "task", "versions", "before", "after", "change"],
                        [[r["project"], _task(r["task"]), f"{r['from']} -> {r['to']}", fmt_duration(r["before_s"]),
                          fmt_duration(r["after_s"]), f"{r['change']:+.0%}"] for r in rep["regressions"]], "lllrrr")
    else:
        lines.append("  none")
    lines += ["", f"time lost per week (failed runs, and the time over the median of runs slower than x{RATIO:g})"]
    lines += _table(["week", "runs", "total", "failed", "slow", "lost"],
                    [[r["week"], r["runs"], fmt_duration(r["total_s"]), fmt_duration(r["failed_s"]),
                      fmt_duration(r["slow_s"]), fmt_duration(r["lost_s"])] for r in rep["weeks"]], "lrrrrr")
    if engine:
        lines += ["", f"hooks per week (blocking: the synchronous ones; over {fmt_duration(HOOK_WEEK_S)} a week is "
                      "the PERF ADR's trigger for native hooks)"]
        lines += (_table(["week", "runs", "total", "blocking", ""],
                         [[r["week"], r["runs"], fmt_duration(r["total_s"]), fmt_duration(r["blocking_s"]),
                           "over the trigger" if r["blocking_s"] > HOOK_WEEK_S else ""] for r in rep["hook_weeks"]],
                         "lrrrl") if rep["hook_weeks"] else ["  none"])
        lines += _split_lines(rep["load_split"])
        lines += ["", "errors the engine caught (class and module:function; their text is in ledger/errors.log)"]
        lines += (_table(["task", "error", "where", "count", "last"],
                         [[_task(r["task"]), r["code"], r["where"], r["count"], r["last"][:16].replace("T", " ")]
                          for r in rep["errors"]], "lllrl") if rep["errors"] else ["  none"])
    return lines


def main(project: str | None = None, since: str | None = None, task: str | None = None, top: int = TOP,
         sources: list[str] | None = None, as_json: bool = False, out=None, now: datetime | None = None,
         engine: bool = False) -> int:
    out = out or sys.stdout
    now = now or datetime.now(timezone.utc)
    if engine and (sources or project):
        print("brain perf: --engine reads the engine's own events, not with --from or --project", file=sys.stderr)
        return 2
    try:
        start = parse_since(since, now)
        # the engine's split counts every run as another one's load: the task's filter comes after the read
        runs, skipped = load(sources, start, now, project, None if engine else task, engine)
    except PerfError as exc:
        print(f"brain perf: {exc}", file=sys.stderr)
        return 2
    split = load_split(runs, task, top) if engine else None
    if engine and task:
        runs = [r for r in runs if task.lower() in r.task.lower()]
    rep = report(runs, skipped, start, now, project, top, engine, split)
    if as_json:
        print(json.dumps(rep, ensure_ascii=False, indent=1), file=out)
    elif not runs and not rep.get("errors"):
        where = ", ".join(sources) if sources else str(paths.ledger_dir() / ("engine" if engine else ""))
        print(f"perf: no exec event since {start.date()} in {where}"
              + (f" for project {project}" if project else "") + (f" and task ~{task!r}" if task else "")
              + (f" ({skipped} line(s) skipped)" if skipped else "")
              + ("; every brain command and hook writes them (unless BRAIN_SELFTIME=0)" if engine else
                 "; brain timed -- COMMAND (or brain.timing.timed) writes them"), file=out)
    else:
        print("\n".join(render(rep)), file=out)
    return 0
