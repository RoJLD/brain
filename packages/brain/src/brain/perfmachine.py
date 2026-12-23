"""What ran when the machine was at its highest (wi-brain-perf-machine-join; spec-brain-perf-observatory slice 3, PO-3):
``python -m brain.perfmachine [--day YYYY-MM-DD | --since 7d] [--host H] [--top N] [--json]`` joins the machine's
samples (brain.sampletick) by time with the exec, events, guards and token ledgers. All is local and read only, at zero
token, and UTC. Default: today.

**What is known comes first**: the samples, their span and gaps (more than GAP_S, 15 min, without one), and each ledger.
What is not known is said, and is ``null`` in ``--json``; it is never shown as 0:

- a ledger that holds nothing for the period is ``missing``, with the reason; one that lacks some of its days or months
  has them in ``absent``, and a peak there, or before the ledger's first line, is unknown in it (:meth:`Ledger.knows`);
- the token ledger is as ``brain usage`` last wrote it: the hours after that are unknown;
- a measure that a sample lacks, or that is no finite number, is unknown; a line that cannot be used is ``skipped``;
- one host at a time: the samples and the exec runs of another host are counted and left out; the events, the guards
  and the tokens name no host, so they are joined with this machine's own samples only.

**A peak**, of the CPU and of the committed memory: the samples at HIGH (90 %) or more of the period's highest value,
those MERGE_S (5 min) apart or less taken as one. The line follows the period's own maximum, so a quiet day has its
peaks too, and a saturated one whose minutes read 87 to 90 % has a few long ones, not a hundred. The longest come
first, and the one that holds the highest value is always shown. Each says:

- its ``label``, what ran, the LABEL_OWNERS biggest and the others' sum. CPU: the owners of its samples
  (brain.sampletick: the suites and sessions, the brain commands with how many runs were alive, the MCP servers, other
  programs) by their mean share, in % of the whole machine (all its cores), the peak's own unit. Memory: what grew, the
  owners' resident memory at the highest sample against their usual one (their median over the period's samples; « not
  usual » for one that most samples do not name);
- what is ``unattributed``: the CPU of the programs too small to be named and, mostly, of the processes that ended
  between two samples (``ended_pct``), which are in ``cpu.pct`` and in no owner: a suite's git and Python children are
  such. When it is more than all the named owners hold together, the label says « mostly unattributed » first and
  guesses nothing (for the memory, when their growth is less than half of the commit charge's);
- the brain runs of brain.perf.HEAVY_S (1 s) or more alive in it, per task: how many, how long in it, their CPU time
  and sessions when the events have them (brain.selftime.usage), and how many shorter ones; a run still going is in no
  ledger yet;
- the sessions active in it, started and ended; the guard's runs and its decisions; the tokens of the UTC hours it
  touches (the token ledger's grain is the hour, so they are the whole hours', cache reads counted).

**Load or code**, for each command whose median in the period is brain.perf.MIN_DELTA_S (1 s) or more, in brain.perf's
words (``code``, ``load``, ``code and load``, ``steady``, ``unknown``) and by its rules (RATIO, SPLIT_RUNS):

- load: the period's runs made on a busy machine over the quiet median of their own version. Busy: BUSY_PCT (70 %) or
  more of CPU, the mean of the samples that cover the run, quiet under it. From there the engine's commonest runs took
  1.5 times (RATIO) their median under it (measured on 22 cores over 6 days);
- code: the quiet median of the version that ran in the period over an earlier one's, over the last SINCE_DAYS days;
- a run with less than half its time in samples is ``uncovered``. A side the covered runs cannot tell (``by``:
  ``samples``) is told with the uncovered ones too (``by``: ``ledger``), those by brain.perf's own split, how many other
  heavy brain runs were alive; what the samples saw always wins over it.

Names only: no command line, path, prompt or reason is read out, and a session is its short name or the first 8
characters of its id.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path, PureWindowsPath

from . import paths, perf, sample, sampletick, timing
from .timing import fmt_duration

HIGH = 0.9                         # of the period's highest value: from here a sample belongs to a peak
MERGE_S = 300.0                    # two stretches this close are one peak
GAP_S = sampletick.GAP_MAX_S       # longer than this without a sample is a gap: the tick gives no rate over it either
BUSY_PCT = 70.0                    # the machine is busy: the module's docstring says where it comes from
COVERED = 0.5                      # of a run's time in samples, for its CPU to be known
PEAKS_SHOWN, LABEL_OWNERS, TASKS_SHOWN, SESSIONS_SHOWN, GAPS_SHOWN, ABSENT_SHOWN = 5, 3, 4, 3, 6, 5
NAME_MAX = 32
LATE = timedelta(days=1)           # a run is written at its end: one alive at the period's end is in the next file
NAMES_BACK = timedelta(days=31)    # a session's name is on its start, which may be long before the peak
RUN_MAX_S = perf.SINCE_DAYS * 86400.0   # no run is longer than all that is read: such a line is broken
LOADED = perf.LOADS[-1][0]         # perf's split knows quiet and the rest: a busy machine is any bucket but quiet
TITLES = {"cpu": "CPU", "memory": "committed memory"}   # the measures, Point's fields
BUSIEST = tuple(k for k in sample.PEAKS if k not in ("cpu_pct", "committed_pct"))
EXEC_FILE = re.compile(r"^exec-(bash-)?(\d{4}-\d{2})(-\d{2})?\.jsonl$")
GUARD_TASK = "hook guard"
NO_HOST = "its lines name no host: joined with this machine's own samples only"
NO_PROCESS = "unknown: its samples name no process"


def _num(d, *keys, top: float = 1e15) -> float | None:
    """The number at ``keys``, None (unknown) when it is not one from 0 to ``top``: NaN, an infinity and a broken
    counter cost their own measure, never the report."""
    v = sample._num(d, *keys)
    return v if v is not None and 0 <= v <= top else None


@dataclass(frozen=True, slots=True)
class Point:
    """A sample, its numbers checked, and the time it covers, epoch seconds: its rates are means from ``start`` to
    ``at``. Out of the period only its CPU is kept, for the runs it covers."""
    at: float
    start: float
    cpu: float | None
    memory: float | None = None    # the commit charge, %
    commit: float | None = None    # the same, MiB
    owners: tuple = ()             # (:func:`_key`, session id, CPU % | None, resident MiB | None) of each
    rest: tuple = ()               # the values of BUSIEST

    @property
    def span(self) -> float:
        return self.at - self.start


@dataclass
class Ledger:
    """What a ledger holds of the period: ``lines`` that fell in it, None when it cannot be joined (``why``)."""
    lines: int | None = None
    skipped: int = 0
    other_hosts: int = 0
    absent: tuple = ()             # the days or months of the period it has no file for
    why: str = ""
    first: float = -math.inf       # before its first line, and after its last write, nothing is known
    last: float = math.inf

    def knows(self, start: float, end: float) -> bool:
        """Whether what it holds of [start, end] can be counted: a day without a file is not a day without a line."""
        return (self.lines is not None and end >= self.first and start <= self.last
                and not any(d.startswith(self.absent) for d in _days(_utc(start), _utc(end))))


@dataclass
class Runs:
    """The exec runs of the host over the longer window, by end, with what perf.Run does not carry."""
    runs: list
    more: dict                     # {(task, end, duration): (session id, CPU seconds | None)} of the heavy ones

    def __post_init__(self) -> None:
        self.ends = [r.end.timestamp() for r in self.runs]
        self.longest = max((r.duration for r in self.runs if r.task not in perf.RESIDENT), default=0.0)

    def alive(self, start: float, end: float) -> list:
        """The runs alive at a moment of [start, end], but the ones that stay up waiting (perf.RESIDENT)."""
        lo, hi = bisect_right(self.ends, start), bisect_right(self.ends, end + self.longest)
        return [r for r in self.runs[lo:hi] if r.start < end and r.task not in perf.RESIDENT]


# --- the period and the readers -------------------------------------------------------------------------------------

def period(day: str | None, since: str | None, now: datetime) -> tuple[datetime, datetime]:
    """[start, end) in UTC of ``--day`` (default today) or from ``--since`` to now. perf.PerfError on a bad one."""
    now, said = now.astimezone(timezone.utc), f"--since {since!r}" if since else f"--day {day!r}"
    try:
        if since:
            start, until = perf.parse_since(since, now).astimezone(timezone.utc), now
        else:
            d = date.fromisoformat(day) if day else now.date()
            start = datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
            until = min(start + timedelta(days=1), now) if start <= now else now
        if start - timedelta(days=perf.SINCE_DAYS) - NAMES_BACK < datetime(1970, 1, 1, tzinfo=timezone.utc):
            raise OverflowError   # what is read before it too: Windows has no time before 1970
    except OverflowError:
        raise perf.PerfError(f"{said}: too far back") from None
    except ValueError:
        raise perf.PerfError(f"{said}: expected YYYY-MM-DD") from None
    if start > now or (since and start == now):
        raise perf.PerfError(f"{said}: not in the past")
    return start, until


def _utc(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, timezone.utc)


def _iso(ts: float) -> str:
    return timing.iso(_utc(ts))


def _days(since: datetime, until: datetime) -> list[str]:
    """The UTC days of [since, until)."""
    first, last = since.date(), max(until - timedelta(microseconds=1), since).date()
    return [(first + timedelta(days=i)).isoformat() for i in range((last - first).days + 1)]


def _absent(what: str, names: tuple) -> str:
    if not names:
        return ""
    more = len(names) - ABSENT_SHOWN
    return f"no {what} ledger for {', '.join(names[:ABSENT_SHOWN])}" + (f" and {more} more" if more > 0 else "")


def _point(x: dict, at: float, inside: bool) -> Point:
    start = at - min(_num(x, "interval_s") or 0.0, GAP_S)
    cpu = _num(x, "cpu", "pct", top=100.0)
    if not inside:
        return Point(at, start, cpu)
    return Point(at, start, cpu, _num(x, "memory", "committed_pct", top=1000.0), _num(x, "memory", "commit_mb"),
                 tuple((_key(r), str(r.get("session") or ""), _num(r, "cpu_pct"), _num(r, "rss_mb"))
                       for r in sampletick.owner_rows(x)), tuple(_num(x, *sample.PEAKS[k]) for k in BUSIEST))


def read_samples(since: datetime, until: datetime, window: datetime) -> tuple[dict[str, list[Point]], Counter, Ledger]:
    """({host: its samples from ``window`` to just after ``until``}, the samples per host in the period, the ledger). A
    file that cannot be read is said: its day is not a quiet one."""
    days, wanted = _days(since, until), set(_days(window, until + timedelta(seconds=GAP_S)))
    out, hosts, led = defaultdict(list), Counter(), Ledger()
    read, damaged = set(), []
    for day, files in sampletick.raw_files():
        if day not in wanted:
            continue
        lines: dict[str, None] = {}
        for f in files:   # one by one: a pack cut short does not cost the plain file beside it
            try:
                lines.update(dict.fromkeys(sampletick.day_lines([f])))
                read.add(day)
            except OSError:
                damaged += [day] if day in days else []
        good = 0
        for x in sample.samples(lines):
            at = perf._ts(x.get("at"))
            if at is not None:
                good, host, inside = good + 1, str(x.get("host") or "unknown"), since <= at < until
                out[host].append(_point(x, at.timestamp(), inside))
                hosts[host] += inside
        led.skipped += len(lines) - good if day in days else 0
    led.absent = tuple(d for d in days if d not in read)
    led.lines = None if len(led.absent) == len(days) else 0
    led.why = "; ".join(filter(None, [_absent("machine", led.absent), damaged and
                                      f"a damaged file of {', '.join(damaged[:ABSENT_SHOWN])} left out"]))
    return out, +hosts, led


def points(pts: list[Point]) -> list[Point]:
    """One host's samples by time, no second covered twice; one without an interval covers the time since the one
    before, unless a gap."""
    out: list[Point] = []
    for p in sorted(pts, key=lambda p: p.at):
        before = out[-1].at if out else -math.inf
        start = p.start if p.start < p.at else before if p.at - before <= GAP_S else p.at
        out.append(p if before <= start == p.start else replace(p, start=max(start, before)))
    return out


def read_runs(since: datetime, until: datetime, window: datetime, now: datetime,
              host: str) -> tuple[Runs | None, Ledger]:
    """(the host's runs from ``window`` to a day after ``until``, None without any before it; the ledger). The hooks'
    bash fast paths (a few ms each, most of the lines) are read for the period alone."""
    d, late = paths.ledger_dir() / "engine", min(until + LATE, now)
    days, near, wide = _days(since, until), _days(since, late), set(_days(window, late))
    sources, have = [], set()
    for f in sorted(d.glob("exec-*.jsonl")) if d.is_dir() else []:
        m = EXEC_FILE.match(f.name)
        if not m:
            continue
        name = m.group(2) + (m.group(3) or "")
        among = days if m.group(1) else wide
        if name in among or (not m.group(3) and name in {x[:7] for x in among}):
            sources.append(f)
            have |= {x for x in days if x.startswith(name)}
    led = Ledger(absent=tuple(x for x in days if x not in have))
    led.why = _absent("exec", led.absent)
    if len(led.absent) == len(days):
        return None, led
    read, led.skipped = perf.load([str(f) for f in sources], window, late)
    runs = [r for r in read if r.duration <= RUN_MAX_S]   # nor a NaN
    led.skipped += len(read) - len(runs)
    mine = [r for r in runs if r.host == host]
    led.other_hosts = sum(r.host != host and since <= r.end < until for r in runs)
    if not mine or mine[0].end >= until:
        whose = " of this host" if any(r.end < until for r in runs) else ""
        led.why = f"no exec run{whose} from {window.date()} to {days[-1]}"
        return None, led
    led.lines, led.first = sum(since <= r.end < until for r in mine), mine[0].start
    named = [f for f in sources if "bash" not in f.name and any(x.startswith(f.stem[5:]) for x in near)]
    return Runs(mine, _more(named)), led


def _more(files: list[Path]) -> dict[tuple, tuple[str, float | None]]:
    """{(task, end, duration): (session id, CPU seconds)} of the heavy runs whose event has either (an older engine's
    has none): perf.Run does not carry them."""
    out: dict[tuple, tuple[str, float | None]] = {}
    for ev in _json_lines(files, lambda raw: '"duration_s":0.' not in raw and   # most lines: not worth their parse
                          ('"session_id"' in raw or '"cpu_time_s"' in raw)):
        r = perf._run(ev)
        if r and perf._heavy(r):
            sid = ev.get("session_id")
            out[(r.task, r.end, r.duration)] = (sid if isinstance(sid, str) else "", _num(ev, "cpu_time_s"))
    return out


def _json_lines(files: list[Path], wanted=str.strip):
    """What each wanted line of ``files`` holds, None for one that is not JSON; a file that cannot be read has none."""
    for f in files:
        try:
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for raw in filter(wanted, lines):
            try:
                yield json.loads(raw)
            except ValueError:
                yield None


def read_rows(kind: str, since: datetime, until: datetime, joined: bool,
              back: timedelta = timedelta(0)) -> tuple[list[tuple[float, dict]], Ledger]:
    """(the rows of ``ledger/<kind>-<yyyy-mm>.jsonl`` from ``back`` before the period to its end, with their time; the
    ledger). Not ``joined``: none is read."""
    months, d = list(dict.fromkeys(d[:7] for d in _days(since, until))), paths.ledger_dir()
    led = Ledger(absent=tuple(m for m in months if not (d / f"{kind}-{m}.jsonl").is_file()))
    led.why = _absent(kind, led.absent)
    if len(led.absent) == len(months) or not joined:
        led.why = led.why if len(led.absent) == len(months) else NO_HOST
        return [], led
    rows, first = [], None
    for ev in _json_lines(perf._months(d, kind, since - back)):
        at = perf._ts(ev.get("at")) if isinstance(ev, dict) else None
        if at is None:
            led.skipped += 1
            continue
        first = min(first or at, at)
        if at < until:
            rows.append((at.timestamp(), ev))
    if not any(f.name[len(kind) + 1:-6] < months[0] for f in d.glob(f"{kind}-*.jsonl")):   # it began in the period
        if not rows:
            led.why = f"the {kind} ledger begins on {first.date()}" if first else f"no {kind} line could be read"
            return [], led
        led.first = min(at for at, _ in rows)
    led.lines = sum(at >= since.timestamp() for at, _ in rows)
    return sorted(rows, key=lambda r: r[0]), led


def read_tokens(since: datetime, until: datetime, joined: bool) -> tuple[dict[str, Counter], Ledger]:
    """({UTC hour: {session id: tokens}} of the period, as ``brain usage`` last left the token ledger; the ledger,
    ``lines`` the sessions with an hour in the period, ``skipped`` those of its days without hours)."""
    from . import usage

    led, f = Ledger(why="no token ledger (usage/sessions.json: brain usage writes it)"), usage.ledger_file()
    if not f.is_file():
        return {}, led
    if not joined:
        led.why = NO_HOST
        return {}, led
    written, st = f.stat().st_mtime, usage.ledger()
    rows = st.data.get("rows")
    if st.status not in ("ok", "newer") or not isinstance(rows, dict):
        led.why = "the token ledger cannot be read (usage/sessions.json)"
        return {}, led
    days, out, seen, first = set(_days(since, until)), defaultdict(Counter), set(), None
    for r in filter(lambda r: isinstance(r, dict), rows.values()):
        hours, sid = r.get("hours"), r.get("session_id")
        if not isinstance(hours, dict):
            led.skipped += isinstance(r.get("days"), dict) and bool(days & set(r["days"]))
            continue
        for hour, got in hours.items():
            n = _num(got, "tokens")
            if n is None or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d", hour):
                continue
            first = min(first or hour, hour)
            if hour[:10] in days and isinstance(sid, str):
                out[hour][sid] += n
                seen.add(sid)
    begun = perf._ts(f"{first}:00:00") if first else None
    led.why = ""
    if written < until.timestamp():
        at = _utc(written)
        led.why = f"token ledger as of {at:%H:%M}" + ("" if at.date().isoformat() in days else f" on {at.date()}")
    if begun and begun < until and written >= since.timestamp():
        led.lines, led.first, led.last = len(seen), begun.timestamp(), written
    else:
        led.why = led.why or f"the token ledger begins on {begun.date() if begun else 'no hour'}"
    return out, led


# --- the names ------------------------------------------------------------------------------------------------------

def _plain(text: str) -> str:
    """One short ASCII line, for any console's code page."""
    return " ".join(str(text).split()).encode("ascii", "replace").decode("ascii")[:NAME_MAX]


def session_names(events: list[tuple[float, dict]]) -> dict[str, str]:
    """{session id: the short name its last start gave it}; a name that holds a path is none."""
    out = {}
    for _, ev in events:
        name, sid = ev.get("name"), ev.get("session_id")
        if isinstance(name, str) and isinstance(sid, str) and name.strip() and not re.search(r"[\\/]", name):
            out[sid] = _plain(name)
    return out


def _session(sid: str, names: dict[str, str]) -> str:
    return names.get(sid) or _plain(sid[:8])


def _key(row: dict) -> tuple[str, str, str]:
    """(kind, name, session id) of an owner: a brain command's sessions are one owner, how many ran is told apart."""
    kind = str(row.get("kind") or "other")
    return kind, str(row.get("name") or ""), str(row.get("session") or "") if kind in ("suite", "session") else ""


def owner_name(key: tuple[str, str, str], names: dict[str, str]) -> str:
    """``pytest (session lot-x)``, ``brain check``, ``mcp node``, ``MsMpEng``: an owner as the label says it."""
    kind, name, sid = key
    program = _plain(re.sub(r"\.exe$", "", PureWindowsPath(name).name, flags=re.I))
    if kind == "rest":
        return "programs too small to be named"
    if kind == "suite":
        return f"pytest (session {_session(sid, names)})" if sid else "pytest"
    if kind == "session":
        return f"session {_session(sid, names)}" if sid else "other sessions"
    if kind == "mcp":
        return program if program.startswith("brain") else f"mcp {program}".strip()
    return program or kind


# --- the peaks ------------------------------------------------------------------------------------------------------

def stretches(pts: list[Point], measure: str, line: float) -> list[list[Point]]:
    """The samples at ``line`` or more, those MERGE_S apart or less together."""
    out: list[list[Point]] = []
    for p in pts:
        v = getattr(p, measure)
        if v is None or v < line:
            continue
        if out and p.start - out[-1][-1].at <= MERGE_S:
            out[-1].append(p)
        else:
            out.append([p])
    return out


def peaks(pts: list[Point], measure: str, top: int) -> tuple[dict, list[list[Point]]] | None:
    """({highest, at, line, seconds, count}, the ``top`` peaks (0: all), the longest first and always the one of the
    highest value); None when no sample has the measure."""
    known = [p for p in pts if getattr(p, measure) is not None]
    if not known:
        return None
    best = max(known, key=lambda p: (getattr(p, measure), -p.at))
    highest = getattr(best, measure)
    line = min(round(HIGH * highest, 1), highest)   # rounded, it could pass a highest of 0.06
    found = stretches(pts, measure, line)
    ranked = sorted(found, key=lambda g: (-_seconds(g), g[0].at))
    shown = ranked[:top or None]
    if not any(p is best for g in shown for p in g):
        shown[-1] = next(g for g in found if any(p is best for p in g))
    return {"highest": highest, "at": _iso(best.at), "line": line, "seconds": round(sum(map(_seconds, found))),
            "count": len(found)}, shown


def _seconds(group: list[Point]) -> float:
    return sum(p.span for p in group)


def _mean(pairs: list[tuple[float, float]]) -> float:
    """The mean of (value, weight), plain when nothing weighs."""
    total = sum(w for _, w in pairs)
    return sum(v * w for v, w in pairs) / total if total else statistics.fmean(v for v, _ in pairs)


def shares(group: list[Point]) -> tuple[dict[tuple, float], dict[str, float], float] | None:
    """({owner: its mean % of the machine}, {session id: the same, all it runs}, the CPU of no owner at all: what ended
    between two samples) over the samples whose owners have a CPU; None without one: unknown, not unattributed."""
    told = [(p, p.span or 1.0) for p in group if p.cpu is not None and any(o[2] is not None for o in p.owners)]
    if not told:
        return None
    total = sum(w for _, w in told)
    owners: dict[tuple, float] = defaultdict(float)
    sessions: dict[str, float] = defaultdict(float)
    for p, w in told:
        for key, sid, cpu, _ in p.owners:
            if cpu is not None:
                owners[key] += cpu * w / total
                if sid:
                    sessions[sid] += cpu * w / total
    return owners, sessions, max(_mean([(p.cpu, w) for p, w in told]) - sum(owners.values()), 0.0)


def cpu_label(owners: dict[tuple, float], ended: float, names: dict[str, str], alive: list | None) -> str:
    """The peak in a line (the module's docstring); ``alive``: its heavy brain runs, None when unknown."""
    named = sorted(((v, k) for k, v in owners.items() if k[0] != "rest" and v > 0), key=lambda x: (-x[0], x[1]))
    shown, said = [x for x in named[:LABEL_OWNERS] if round(x[0]) >= 1], []
    for v, k in shown:
        n = 0
        if k[0] == "brain" and k[1] != "brain":   # the bare name is no command: nothing to count
            n = sum(r.task == k[1] or r.task.startswith(k[1] + " ") for r in alive or ())
        said.append(f"{owner_name(k, names)}{f' x{n}' if n > 1 else ''} {v:.0f} %")
    held, others = sum(v for v, _ in named), sum(v for v, _ in named[len(shown):])
    said += [f"{len(named) - len(shown)} others {others:.0f} %"] if round(others) >= 1 else []
    unattributed = ended + sum(v for k, v in owners.items() if k[0] == "rest")
    rest = f"unattributed {unattributed:.0f} %"
    if unattributed > held:
        return f"mostly {rest}" + (f"; named: {', '.join(said)}" if said else "")
    return ", ".join([*said, rest] if round(unattributed) >= 1 else said)


def _memory_of(p: Point) -> dict[tuple, float]:
    out: dict[tuple, float] = defaultdict(float)
    for key, _, _, rss in p.owners:
        if rss is not None:
            out[key] += rss
    return out


def usual_memory(pts: list[Point]) -> tuple[dict[tuple, float], float | None]:
    """({owner: its median resident MiB}, the median commit charge) over the period's samples, once a report; an owner
    a sample does not name counts 0 there, and is left out when that is its median."""
    held: dict[tuple, list[float]] = defaultdict(list)
    n = 0
    for p in pts:
        here = _memory_of(p)
        n += bool(here)
        for key, rss in here.items():
            held[key].append(rss)
    usual = {}
    for key, xs in held.items():
        zeros = n - len(xs)
        xs.sort()
        a, b = (xs[i - zeros] if i >= zeros else 0.0 for i in ((n - 1) // 2, n // 2))
        usual[key] = (a + b) / 2
    commits = [p.commit for p in pts if p.commit is not None]
    return {k: v for k, v in usual.items() if v}, statistics.median(commits) if commits else None


def memory_label(rows: list[tuple[tuple, float, float]], grew: float | None, names: dict[str, str]) -> str:
    """What grew, in GiB; ``rows``: (owner, its MiB, its usual ones or 0), what grew most first; ``grew``: the commit
    charge's growth over its median, MiB (None: unknown)."""
    if not rows:
        return NO_PROCESS
    named = [r for r in rows if r[0][0] != "rest"]
    more = [r for r in named if r[1] - r[2] >= max(0.05 * (grew or 0.0), 100.0)]
    said = [f"{owner_name(key, names)} {now / 1024:.1f} GiB ({f'usually {usual / 1024:.1f}' if usual else 'not usual'})"
            for key, now, usual in (more or sorted(named, key=lambda r: -r[1]))[:LABEL_OWNERS]]
    if not said or (grew or 0.0) > 2 * sum(max(now - usual, 0.0) for _, now, usual in named):
        return "mostly unattributed" + (f"; named: {', '.join(said)}" if said else "")
    return ", ".join(said)


@dataclass
class Joined:
    """What a peak is joined with, and what each ledger knows (:meth:`Ledger.knows`)."""
    ledgers: dict[str, Ledger]
    runs: Runs | None
    events: list[tuple[float, dict]]
    guards: list[tuple[float, dict]]
    tokens: dict[str, Counter]
    names: dict[str, str]
    usual: dict[tuple, float]
    commit: float | None


def peak_row(group: list[Point], measure: str, j: Joined) -> dict:
    """A peak and all that ran in it."""
    start, end = group[0].start, group[-1].at
    top = max(group, key=lambda p: (getattr(p, measure), -p.at))
    alive = j.runs.alive(start, end) if j.runs and j.ledgers["exec"].knows(start, end) else None
    heavy = None if alive is None else [r for r in alive if perf._heavy(r)]
    got = shares(group)
    row = {"from": _iso(start), "to": _iso(end), "seconds": round(_seconds(group)), "samples": len(group),
           "max": getattr(top, measure), "mean": round(_mean([(getattr(p, measure), p.span) for p in group]), 1),
           "at": _iso(top.at)}
    if measure == "cpu":
        row["label"] = cpu_label(got[0], got[2], j.names, heavy) if got else NO_PROCESS
        rows = [{"cpu_pct": round(v, 1), "key": k} for k, v in sorted(got[0].items(), key=lambda x: (-x[1], x[0]))
                ] if got else []
    else:
        held = sorted(((k, v, j.usual.get(k, 0.0)) for k, v in _memory_of(top).items()),
                      key=lambda r: (r[2] - r[1], -r[1], r[0]))
        row["label"] = memory_label(held, None if None in (top.commit, j.commit) else top.commit - j.commit, j.names)
        rows = [{"rss_mb": round(v), "usual_mb": round(u) if u else None, "key": k} for k, v, u in held]
    row["owners"] = [{"kind": k[0], "who": owner_name(k, j.names), **r}
                     for r in rows[:sampletick.HOUR_OWNERS] for k in [r.pop("key")]]
    row["named_samples"] = sum(any(o[2 if measure == "cpu" else 3] is not None for o in p.owners) for p in group)
    small = sum(v for k, v in got[0].items() if k[0] == "rest") if got else 0.0
    row["unattributed_pct"] = round(got[2] + small, 1) if got and measure == "cpu" else None
    row["ended_pct"] = round(got[2], 1) if got and measure == "cpu" else None
    row["runs"] = None if alive is None else {"tasks": _tasks(heavy, start, end, j), "light": len(alive) - len(heavy)}
    row["sessions"] = _sessions(got and got[1], start, end, j)
    row["guards"] = {"runs": None if alive is None else sum(r.task.startswith(GUARD_TASK) for r in alive),
                     "decisions": dict(sorted(Counter(_plain(ev.get("decision") or "unknown")
                                                      for ev in _within(j.guards, start, end)).items()))
                     if j.ledgers["guards"].knows(start, end) else None}
    row["tokens"] = _tokens(start, end, j)
    return row


def _within(rows: list[tuple[float, dict]], start: float, end: float) -> list[dict]:
    lo, hi = bisect_left(rows, start, key=lambda r: r[0]), bisect_right(rows, end, key=lambda r: r[0])
    return [ev for _, ev in rows[lo:hi]]


def _tasks(heavy: list, start: float, end: float, j: Joined) -> list[dict]:
    """The heavy runs per task, the longest in the peak first; their CPU time is their whole run's, None when one of
    them does not say it."""
    by: dict[str, list] = defaultdict(list)
    for r in heavy:
        by[r.task].append(r)
    out = []
    for task, rs in by.items():
        more = [j.runs.more.get((r.task, r.end, r.duration), ("", None)) for r in rs]
        cpu = [c for _, c in more]
        out.append({"task": _task_name(task), "count": len(rs),
                    "seconds": round(sum(min(r.end.timestamp(), end) - max(r.start, start) for r in rs)),
                    "cpu_s": None if None in cpu else round(sum(cpu), 1),
                    "sessions": sorted({_session(sid, j.names) for sid, _ in more if sid})})
    return sorted(out, key=lambda t: (-t["seconds"], t["task"]))


def _task_name(task: str) -> str:
    return perf._task(task.encode("ascii", "replace").decode("ascii"))


def _sessions(active: dict[str, float] | None, start: float, end: float, j: Joined) -> dict:
    out = {"active": None if active is None else [
        {"who": _session(sid, j.names), "cpu_pct": round(v, 1)}
        for sid, v in sorted(active.items(), key=lambda x: (-x[1], x[0]))]}
    here = _within(j.events, start, end) if j.ledgers["events"].knows(start, end) else None
    for key, event in (("started", "session_start"), ("ended", "session_end")):
        out[key] = None if here is None else list(dict.fromkeys(
            _session(str(ev.get("session_id") or ""), j.names) for ev in here
            if ev.get("event") == event and ev.get("source") != "compact"))   # a compaction starts no session
    return out


def _tokens(start: float, end: float, j: Joined) -> dict | None:
    hours, at = [], start - start % 3600
    while at < end or not hours:
        hours.append(_iso(at)[:13])
        at += 3600
    if not j.ledgers["tokens"].knows(max(start, at - 3600), end):   # an hour that began after its last write
        return None
    by: Counter = Counter()
    for h in hours:
        by.update(j.tokens.get(h, {}))
    return {"hours": hours, "total": sum(by.values()),
            "sessions": [{"who": _session(sid, j.names), "tokens": n} for sid, n in by.most_common(SESSIONS_SHOWN)]}


# --- load or code ---------------------------------------------------------------------------------------------------

def busy(cpu: float) -> bool:
    return cpu >= BUSY_PCT


def cpu_over(start: float, end: float, pts: list[Point], ats: list[float]) -> float | None:
    """The machine's mean CPU over [start, end] by the samples that cover it; None under COVERED of it."""
    got, i = [], bisect_left(ats, start)
    while i < len(pts) and pts[i].start < max(end, start + 1e-6):
        shared = min(pts[i].at, end) - max(pts[i].start, start)
        if pts[i].cpu is not None and shared >= 0:
            got.append((pts[i].cpu, shared))
        i += 1
    return _mean(got) if got and sum(w for _, w in got) >= COVERED * (end - start) else None


def commands(runs: Runs, pts: list[Point], since: datetime, until: datetime, window: datetime, top: int) -> dict:
    """The verdict per slow command of the period (the module's docstring), the one that took the most time first."""
    of: dict[bool, dict[str, list]] = {True: defaultdict(list), False: defaultdict(list)}
    for r in runs.runs[bisect_left(runs.ends, since.timestamp()):bisect_left(runs.ends, until.timestamp())]:
        if r.task not in perf.RESIDENT:
            of[r.ok][r.task].append(r)
    slow, failed = ({task: rs for task, rs in of[ok].items()
                     if statistics.median(r.duration for r in rs) >= perf.MIN_DELTA_S} for ok in (True, False))
    judged: dict[str, list[tuple]] = defaultdict(list)
    for r, others in zip(runs.runs, perf.concurrency(runs.runs), strict=True):
        if r.ok and r.task in slow and r.end < until:
            judged[r.task].append((r, perf._bucket(others)))
    ats, rows = [p.at for p in pts], []
    for task, mine in slow.items():
        seen, every, uncovered = [], [], 0
        for r, bucket in judged[task]:
            cpu = cpu_over(r.start, r.end.timestamp(), pts, ats)
            if cpu is None:
                uncovered += r.end >= since
            else:   # what the samples saw wins over how many other brain runs there were
                bucket = LOADED if busy(cpu) else perf.QUIET
                seen.append((r, bucket))
            every.append((r, bucket))
        rows.append({**_command(task, mine, seen, every, since), "uncovered": uncovered})
    rows.sort(key=lambda r: (-r["total_s"], r["task"]))
    return {"since": _iso(window.timestamp()), "busy_pct": BUSY_PCT, "count": len(rows),
            "runs": sum(r["runs"] for r in rows), "uncovered": sum(r["uncovered"] for r in rows),
            "failed": sum(task not in of[True] for task in failed), "rows": rows[:top or None]}


def _command(task: str, mine: list, seen: list[tuple], every: list[tuple], since: datetime) -> dict:
    ran, told, grew = {r.version for r in mine}, {}, []
    sides = {"samples": _split(task, seen, ran, since), "ledger": _split(task, every, ran, since)}
    for side in ("code", "load"):
        told[side], more = next((({**got[side][0], "by": by}, got[side][1]) for by, got in sides.items()
                                 if got[side][0]), (None, False))
        grew += [side] if more else []
    return {"task": _task_name(task), "runs": len(mine), "total_s": round(sum(r.duration for r in mine), 3),
            "median_s": round(statistics.median(r.duration for r in mine), 3),
            "quiet": _side([r.duration for r, b in seen if b == perf.QUIET and r.version in ran]),
            "busy": _side([r.duration for r, b in seen if b != perf.QUIET and r.end >= since]),
            "load": told["load"], "code": told["code"],
            "verdict": " and ".join(grew) or ("steady" if told["load"] and told["code"] else "unknown")}


def _side(durations: list[float]) -> dict | None:
    return {"runs": len(durations), "median_s": round(statistics.median(durations), 3)} if durations else None


def _split(task: str, rs: list[tuple], ran: set[str], since: datetime) -> dict[str, tuple[dict | None, bool]]:
    """perf's split of the quiet runs of the whole window and the loaded ones of the period: {load, code: (its factor,
    whether it grew)}. A code factor whose last version did not run in the period is not the period's: left out."""
    rs = [(r, b) for r, b in rs if b == perf.QUIET or r.end >= since]
    if not rs:
        return {"load": (None, False), "code": (None, False)}
    row = perf._split_row(task, rs)
    grew, code = row["verdict"].split(" and "), row["code"]
    code = code if code and code["to"] in ran else None
    return {"load": (row["load"], "load" in grew), "code": (code, bool(code) and "code" in grew)}


# --- the report -----------------------------------------------------------------------------------------------------

def _pick_host(asked: str | None, hosts: Counter) -> str:
    """The host asked, else this machine's, else (it has no sample in the period) the one with the most samples."""
    here = timing.host()
    return asked or (here if here in hosts or not hosts else min(hosts, key=lambda h: (-hosts[h], h)))


def coverage(pts: list[Point], since: datetime, until: datetime, found: bool) -> dict:
    """The samples of the period, the time they cover, its gaps and the samples each measure is missing from."""
    lo, hi = since.timestamp(), until.timestamp()
    if not found:
        return {"samples": None, "first": None, "last": None, "covered_s": None, "period_s": round(hi - lo),
                "gaps": None, "unknown": None}
    gaps, last = [], lo
    for start, at in [*((p.start, p.at) for p in pts), (hi, hi)]:
        if start - last > GAP_S:
            gaps.append({"from": _iso(last), "to": _iso(start), "seconds": round(start - last)})
        last = at
    first, last = (_iso(pts[0].start), _iso(pts[-1].at)) if pts else (None, None)
    return {"samples": len(pts), "first": first, "last": last, "covered_s": round(_seconds(pts)),
            "period_s": round(hi - lo), "gaps": gaps,
            "unknown": {"cpu_pct": sum(p.cpu is None for p in pts),
                        "committed_pct": sum(p.memory is None for p in pts)}}


def _busiest(pts: list[Point]) -> dict:
    out = {}
    for i, key in enumerate(BUSIEST):
        best = max(((p.rest[i], -p.at) for p in pts if p.rest[i] is not None), default=None)
        out[key] = best and {"value": best[0], "at": _iso(-best[1])}
    return out


def report(since: datetime, until: datetime, now: datetime, host: str | None = None, top: int | None = None) -> dict:
    """The whole report (``--json``), its keys always there: null is unknown."""
    window = min(since, until - timedelta(days=perf.SINCE_DAYS))
    by, hosts, samples = read_samples(since, until, window)
    lo, hi = since.timestamp(), until.timestamp()
    host = _pick_host(host, hosts)
    pts = points(by.get(host, []))
    here = [p if p.start >= lo else replace(p, start=lo) for p in pts if lo <= p.at < hi]
    found = samples.lines is not None
    if found:
        samples.lines, samples.other_hosts = len(here), sum(hosts.values()) - len(here)
    joined = host == timing.host()
    tokens, of_tokens = read_tokens(since, until, joined)   # the largest file: read and let go before the runs are held
    runs, exec_ = read_runs(since, until, window, now, host)
    events, of_events = read_rows("events", since, until, joined, NAMES_BACK)
    guards, of_guards = read_rows("guards", since, until, joined)
    ledgers = {"samples": samples, "exec": exec_, "events": of_events, "guards": of_guards, "tokens": of_tokens}
    j = Joined(ledgers, runs, events, guards, tokens, session_names(events), *usual_memory(here))
    out = {"since": _iso(lo), "until": _iso(hi), "host": host, "hosts": dict(sorted(hosts.items())),
           "missing": [k for k, led in ledgers.items() if led.lines is None],
           "ledgers": {k: {"lines": led.lines, "skipped": led.skipped, "other_hosts": led.other_hosts,
                           "absent": list(led.absent), "why": led.why} for k, led in ledgers.items()},
           "coverage": coverage(here, since, until, found)}
    for measure in TITLES:
        got = peaks(here, measure, PEAKS_SHOWN if top is None else top)
        out[measure] = got and {**got[0], "peaks": [peak_row(g, measure, j) for g in got[1]]}
    out["busiest"] = _busiest(here) if found else None
    out["commands"] = commands(runs, pts, since, until, window, perf.TOP if top is None else top) if runs else None
    return out


# --- in words -------------------------------------------------------------------------------------------------------

def _when(start: str, end: str, dated: bool) -> str:
    """``10:00-10:05``, or with its date when the period has several days."""
    a, b = f"{start[5:10]} {start[11:16]}" if dated else start[11:16], end[11:16]
    return f"{a} to {end[5:10]} {b}" if dated and start[:10] != end[:10] else f"{a}-{b}"


def _coverage_lines(rep: dict, dated: bool) -> list[str]:
    cov, out = rep["coverage"], []
    unit = {"samples": "", "exec": " run(s)", "events": " event(s)", "guards": " decision(s)",
            "tokens": " session(s), by the hour"}
    for name, led in rep["ledgers"].items():
        said = [] if led["lines"] is None else [f"{led['lines']}{unit[name]}"]
        if name == "samples" and cov["samples"]:
            said[0] += (f", {_when(cov['first'], cov['last'], dated)}, {fmt_duration(cov['covered_s'])} of "
                        f"{fmt_duration(cov['period_s'])}")
        said += [led["why"]] if led["why"] else []
        said += [f"{led['other_hosts']} of another host left out"] if led["other_hosts"] else []
        said += [f"{led['skipped']} line(s) skipped"] if led["skipped"] else []
        out.append(f"  {name:8} {'; '.join(said)}")
    more = []
    if cov["gaps"]:
        rest = len(cov["gaps"]) - GAPS_SHOWN
        more = ["no sample " + ", ".join(_when(g["from"], g["to"], dated) for g in cov["gaps"][:GAPS_SHOWN])
                + (f" and {rest} more gap(s)" if rest > 0 else "")]
    more += [f"{n} sample(s) without {k}: unknown" for k, n in (cov["unknown"] or {}).items() if n]
    return [out[0], *(f"           {x}" for x in more), *out[1:]]


def _share(pct: float) -> str:
    return f"{pct:.0f} %" if pct >= 0.95 else "under 1 %"


def _peak_lines(i: int, p: dict, dated: bool) -> list[str]:
    out = [f"  {i}. {_when(p['from'], p['to'], dated)}  {fmt_duration(p['seconds'])}, up to {p['max']:g} %, "
           f"{p['mean']:g} % on average", f"     {p['label']}"]
    if 0 < p["named_samples"] < p["samples"]:
        out.append(f"     (only {p['named_samples']} of its {p['samples']} samples say who used it)")
    if p["unattributed_pct"] and round(p["unattributed_pct"]) >= 1:
        out.append(f"     (unattributed: {_share(p['ended_pct'])} by processes that ended between two samples, "
                   f"{_share(p['unattributed_pct'] - p['ended_pct'])} by programs too small to be named)")
    return out + [f"     {name:11} {said}" for name, said in (
        ("brain runs", _said_runs(p["runs"])), ("sessions", _said_sessions(p["sessions"])),
        ("guards", _said_guards(p["guards"])), ("tokens", _said_tokens(p["tokens"])))]


def _said_runs(runs: dict | None) -> str:
    if runs is None:
        return "unknown"
    said = [t["task"] + (f" x{t['count']}" if t["count"] > 1 else "") + f" {fmt_duration(t['seconds'])}"
            for t in runs["tasks"][:TASKS_SHOWN]]
    more = len(runs["tasks"]) - TASKS_SHOWN
    said += [f"{more} more command(s)"] if more > 0 else []
    said += [f"{runs['light']} run(s) under {perf.HEAVY_S:g} s"] if runs["light"] else []
    return ", ".join(said) or "none"


def _said_sessions(s: dict) -> str:
    active = s["active"]
    said = ["unknown" if active is None else
            ", ".join(f"{x['who']} {_share(x['cpu_pct'])}" for x in active[:SESSIONS_SHOWN]) or "none seen"]
    said += [f"{len(active)} active"] if len(active or ()) > SESSIONS_SHOWN else []
    said += ["starts and ends unknown"] if s["started"] is None else [f"{len(s[k])} {k}" for k in ("started", "ended")
                                                                      if s[k]]
    return "; ".join(said)


def _said_guards(g: dict) -> str:
    said = ["runs unknown" if g["runs"] is None else f"{g['runs']} run(s)"]
    said += ["decisions unknown"] if g["decisions"] is None else [f"{n} {k}" for k, n in g["decisions"].items()]
    return ", ".join(said)


def _said_tokens(t: dict | None) -> str:
    from .usage import ktok

    if t is None:
        return "unknown"
    most = ", ".join(f"{x['who']} {ktok(x['tokens'])}" for x in t["sessions"])
    span = t["hours"][0][11:] + (f"-{t['hours'][-1][11:]}" if len(t["hours"]) > 1 else "")
    return f"{ktok(t['total'])} in the whole hour(s) {span}" + (f": {most}" if most else "")


def _measure_lines(rep: dict, measure: str, dated: bool) -> list[str]:
    got = rep[measure]
    if not got:
        return ["", f"{TITLES[measure]}: unknown, no sample has it"]
    shown = len(got["peaks"])
    out = ["", f"{TITLES[measure]}: highest {got['highest']:g} % at {_when(got['at'], got['at'], dated)[:-6]}; "
               f"{fmt_duration(got['seconds'])} at {got['line']:g} % or more, in {got['count']} peak(s)"
               + (f", {shown} shown" if shown < got["count"] else "")]
    for i, p in enumerate(got["peaks"], 1):
        out += _peak_lines(i, p, dated)
    return out


def _busiest_line(rep: dict, dated: bool) -> list[str]:
    from .resources import rate_text

    said = []
    for key, p in (rep["busiest"] or {}).items():
        if p:
            value = f"{p['value']:g} %" if key.endswith("_pct") else rate_text(p["value"])
            said.append(f"{sample.LABELS[key]} {value} at {_when(p['at'], p['at'], dated)[:-6]}")
    return ["", "highest of the rest: " + ", ".join(said)] if said else []


def _command_lines(rep: dict) -> list[str]:
    got = rep["commands"]
    if got is None:
        return ["", f"load or code: unknown, {rep['ledgers']['exec']['why']}"]
    least = f"{perf.MIN_DELTA_S:g} s"
    out = ["", f"load or code: the commands with a median of {least} or more (grew: x{perf.RATIO:g} and {least})",
           f"  busy: its runs with {BUSY_PCT:g} % of CPU or more; quiet: under it, since {got['since'][:10]}, of the "
           "same version(s)"]

    def side(x: dict | None) -> str:
        return f"{fmt_duration(x['median_s'])} ({x['runs']})" if x else "-"

    def factor(x: dict | None) -> str:
        return (f"x{x['factor']:g}{'*' if x['by'] == 'ledger' else ''}"
                + (f" from {x['from']}" if "from" in x else "")) if x else "-"
    if got["rows"]:
        out += perf._table(["task", "runs", "median", "quiet", "busy", "no sample", "load", "code", "verdict"],
                           [[r["task"], r["runs"], fmt_duration(r["median_s"]), side(r["quiet"]), side(r["busy"]),
                             r["uncovered"], factor(r["load"]), factor(r["code"]), r["verdict"]] for r in got["rows"]],
                           "lrrrrrrrl")
    if any(r[k] and r[k]["by"] == "ledger" for r in got["rows"] for k in ("load", "code")):
        out.append("  *: with runs no sample covers, told by how many other brain runs were alive")
    more = got["count"] - len(got["rows"])
    out += [f"  {more} more command(s): --top 0 shows them all"] if more else []
    out += [f"  {got['failed']} more slow command(s) had no successful run: not judged"] if got["failed"] else []
    return [*out, f"  {got['uncovered']} of the {got['runs']} run(s) of these {got['count']} command(s) had no sample "
                  "covering them" if got["count"] else "  no command to judge"]


def render(rep: dict) -> list[str]:
    """The report in words, ASCII: a console's code page takes it."""
    dated = rep["coverage"]["period_s"] > 86400
    hosts = [_plain(h) for h in rep["hosts"] if h != rep["host"]]
    start, end = (rep[k][:16].replace("T", " ") for k in ("since", "until"))
    out = [f"perfmachine: {_plain(rep['host'])}, {start} to {end} UTC"
           + (f" (--host for {', '.join(hosts)})" if hosts else ""), *_coverage_lines(rep, dated)]
    if rep["coverage"]["samples"] is None:
        out += ["", "CPU and committed memory: unknown, " + rep["ledgers"]["samples"]["why"]]
    else:
        for measure in TITLES:
            out += _measure_lines(rep, measure, dated)
        out += [*_busiest_line(rep, dated), "", "a peak: the samples within a tenth of the period's highest; a share: "
                                                "% of the whole machine, all its cores"]
    return out + _command_lines(rep)


def main(argv: list[str] | None = None, out=None, now: datetime | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m brain.perfmachine", description=__doc__.split("\n\n")[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    when = p.add_mutually_exclusive_group()
    when.add_argument("--day", metavar="YYYY-MM-DD", help="one UTC day (default today)")
    when.add_argument("--since", help="from Nd, Nw, YYYY-MM-DD or an ISO time to now, instead of one day")
    p.add_argument("--host", help="the machine to read, when the samples hold several (default this one)")
    p.add_argument("--top", type=int, help=f"the peaks per measure (default {PEAKS_SHOWN}) and the commands (default "
                                           f"{perf.TOP}); 0: all")
    p.add_argument("--json", action="store_true", help="one JSON object; null is unknown, missing names the ledgers")
    args = p.parse_args(argv)
    if args.top is not None and args.top < 0:
        p.error("--top must be 0 or more")
    now = now or datetime.now(timezone.utc)
    try:
        since, until = period(args.day, args.since, now)
    except perf.PerfError as exc:
        print(f"brain.perfmachine: {exc}", file=sys.stderr)
        return 2
    rep = report(since, until, now, args.host, args.top)
    print(json.dumps(rep, indent=1) if args.json else "\n".join(render(rep)), file=out or sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
