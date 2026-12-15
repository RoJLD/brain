"""The machine's history (wi-brain-sample-tick; spec-brain-perf-observatory slice 2, PO-1, PO-2 and PO-5): ``brain
sample --tick``, what a machine's scheduler runs every minute (a ``schedules:`` entry, brain.schedule; the owner
applies it), takes one sample (brain.sample) and appends it to ``<BRAIN_HOME>/ledger/machine-<yyyy-mm-dd>.jsonl``.
Nothing stays resident.

**The rates cover the whole minute.** A rate needs two readings, and a tick is a process of its own: the cumulative
counters of the last tick are kept in ``<BRAIN_HOME>/cache/sample-tick.json`` (derived: deleted, it costs one tick its
rates), so a tick sleeps on nothing and no second falls between two ticks. The rates are left out, as unknown, when
the last reading is older than GAP_MAX_S, from before a reboot, from another host, or when the machine slept between.

**The owners.** A tick's line holds no process row: every live process is counted once in ``processes.owners``, under
the nearest of itself and its ancestors that is known:

  session  an agent's CLI and what it runs; its ``session`` id when the command line names it
  suite    a pytest run and its workers
  mcp      an MCP server (``name``: its image's)
  brain    a brain command (``name``: ``brain check``, the engine's own task name, the only thing said of an argument)
  docker   Docker's programs and the virtual machine of WSL
  other    any other program by image name: the OTHERS on top by CPU and the OTHERS_MEMORY by memory
  rest     what is left, summed

A suite or a brain command also names the ``session`` it runs in. A session id is said only where IDLE_PCT of the
machine was used: the idle sessions are one row, so that a day of a busy machine stays near 3 MB. The process snapshot is the sample's one
system call; a command line is read for the few programs whose name says nothing (brain.resources.STEMS), once per
process: what it was is kept in the state file, its command line nowhere (PO-5). What a process used and then ended
between two ticks is in ``cpu.pct`` and in no owner; the exec ledger has the brain's own. Without psutil the command
lines are unknown, so an owner is told by its image name alone.

**Once a day**, the first tick of a UTC day adds ``sizes``: each project's graph stores, records and worktrees (their
count), this machine's ledger and the engine's venvs, within SIZES_BUDGET_S; then it packs and compacts.

**Packing** (:func:`pack`): the last OPEN_DAYS days stay plain lines; an older one is gzipped, ``machine-<day>.jsonl.gz``,
its lines unchanged, about a tenth of its size. The plain file goes once the packed one is read back equal.

**Retention** (:func:`compact`): the last RAW_DAYS days that have samples, counted and never dated against the clock,
so a clock that jumps ahead drops nothing and a machine off for a month keeps what it had. The day beyond becomes one
line per hour (:func:`hours`, ``sample-hour.schema.json``: p50, p95 and max of each measure, the top owners, no session
id) in ``ledger/machine-hours-<yyyy-mm>.jsonl``, kept for good. A day's files are removed only once every hour of it is
read back from there, and never when it holds a line of a newer format: an older engine does not drop what it cannot
read; nor is a day nothing is read of, nor the day being written, wherever the clock puts it. A crash between the two
leaves the day, and the next pass adds only the hours that are missing. An hour already there stays as it is: what a
clock set back by more than RAW_DAYS days adds to it later goes with its day.

**One tick at a time** (brain.shutdown.single_instance, a lock the system frees with its process): a second one leaves
without a line, so no minute is counted twice and no two passes write the same hours.

:func:`last` is the dead-man's reading (brain.schedule.watch_sampler, which brain alerts reads: the ticks stopped).
"""

from __future__ import annotations

import gzip
import json
import os
import re
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

from . import paths, resources, sample, shutdown, stateio, timing

STATE_V = 1
HOUR_V = 1
HOUR = "hour"
RAW_DAYS = 30             # the days of samples kept, the newest counted (PO-5)
OPEN_DAYS = 2             # of them, the ones left as plain lines: a tick begun before midnight still appends to its day
GAP_MAX_S = 900.0         # an older reading gives no rate: an average over it would hide what it is asked
ASLEEP_S = 30.0           # the machine slept this long between two ticks: no rate
REBOOT_S = 300            # two boot times further apart are two boots (the clock is adjusted now and then)
OTHERS, OTHERS_MEMORY = 5, 3   # the programs named by CPU and by memory besides the known owners
IDLE_PCT = 0.1            # under it a row says no session id: the idle ones are summed
HOUR_OWNERS = 8           # the owners an hour's line keeps
SIZES_BUDGET_S = 10.0     # the daily sizes' walks together
MCP = re.compile(r"(?<![a-z])mcp(?![a-z])")   # the word, in an image's name or an argument
RAW_FILE = re.compile(r"^machine-(\d{4}-\d{2}-\d{2})\.jsonl(\.gz)?$")
LOCK = "sample-tick"


# --- the files ------------------------------------------------------------------------------------------------------

def raw_file(day: str) -> Path:
    return paths.ledger_dir() / f"machine-{day}.jsonl"


def hours_file(month: str) -> Path:
    return paths.ledger_dir() / f"machine-hours-{month}.jsonl"


def raw_files() -> list[tuple[str, list[Path]]]:
    """The days of samples, oldest first, each with its packed file then its plain one (both, when a pack was cut
    short or the clock went back to a packed day); a name that is no day is left alone."""
    out: dict[str, list[Path]] = defaultdict(list)
    try:
        names = list(paths.ledger_dir().iterdir())
    except OSError:
        return []
    for p in names:
        m = RAW_FILE.match(p.name)
        try:
            if m and date.fromisoformat(m.group(1)):
                out[m.group(1)].append(p)
        except ValueError:
            continue
    return [(day, sorted(out[day], key=lambda p: p.suffix != ".gz")) for day in sorted(out)]


def day_lines(files: list[Path]) -> list[str]:
    """The lines of a day's files, one that is in both once (a pack cut short leaves both)."""
    return list(dict.fromkeys(line for f in files for line in sample.text_lines(f) if line.strip()))


def state_file() -> Path:
    return paths.brain_home() / "cache" / "sample-tick.json"


def load_state() -> dict:
    """The last tick's readings; {} when there are none, or none this engine reads (derived: never an error)."""
    try:
        st = json.loads(state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return st if isinstance(st, dict) and st.get("v") == STATE_V else {}


def elapsed(st: dict, epoch: float, clock: dict, host: str) -> float | None:
    """The seconds since the last tick's readings, or None when no rate may be taken over them (the module's
    docstring)."""
    was = st.get("clock") if isinstance(st.get("clock"), dict) else {}
    if st.get("host") != host or not isinstance(st.get("t"), (int, float)):
        return None
    dt = epoch - st["t"]
    if not sample.MIN_EVERY_S <= dt <= GAP_MAX_S:
        return None
    if clock and was:
        awake = clock["awake"] - was.get("awake", 0)
        if abs(clock["boot"] - was.get("boot", 0)) >= REBOOT_S or awake < 0 or dt - awake > ASLEEP_S:
            return None
    return dt


# --- the owners -----------------------------------------------------------------------------------------------------

def kind_by_name(name: str) -> tuple[str, str] | None:
    """(kind, name) of a program its image name is enough to tell, else None."""
    stem = resources._stem(name)
    if stem.startswith(("vmmem", "com.docker", "docker")) or stem == "containerd":
        return "docker", ""
    return ("mcp", name) if MCP.search(stem) else None


def kind_by_command(name: str, exe: str, cmd: list[str]) -> tuple[str, str, str] | None:
    """(kind, name, session id) of a program from its command line, None when it is none of the owners. Nothing of
    the line is kept but a session's id and a brain command's own name."""
    stem = resources._stem(name)
    kind = resources.kind_of(stem, exe, cmd)
    if kind == "cli":
        return "session", "", resources.session_flags(cmd).get("id", "")
    if kind == "brain":
        what = resources.brain_what(cmd)
        return ("mcp", "brain mcp", "") if what == "mcp" else ("brain", f"brain {what}".strip(), "")
    if kind:
        return kind, "", ""
    return ("mcp", name, "") if stem != "claude" and MCP.search(" ".join(cmd[1:]).lower()) else None


def identify(after: dict, ps, known: dict) -> dict[int, list]:
    """{pid: [created, kind, name, session id]} of the processes that are an owner, and ``[created]`` of those looked
    at that are none: the programs of brain.resources.STEMS are asked their command line once, ``known`` being the
    last tick's answer (a pid is the same process only with the same creation time)."""
    out: dict[int, list] = {}
    for (pid, created), row in after.items():
        if not pid:
            continue
        name = row[2]
        by_name = kind_by_name(name)
        if by_name:
            out[pid] = [created, *by_name, ""]
        elif resources._stem(name) in resources.STEMS:
            old = known.get(str(pid))
            if isinstance(old, list) and old and old[0] == created:
                out[pid] = old
                continue
            got = _asked(pid, name, ps)
            if got is not None:
                out[pid] = [created, *got]
    return out


def _asked(pid: int, name: str, ps) -> tuple | None:
    """What a process's command line says it is: an owner, () for none, None when it cannot be read (asked again at
    the next tick: it may have been starting)."""
    if ps is None:
        return None
    try:
        p = ps.Process(pid)
        cmd = [str(a) for a in p.cmdline()]
        return kind_by_command(name, str(p.exe() or ""), cmd) or () if cmd else None
    except Exception:  # noqa: BLE001 - psutil's errors are its own classes: gone, or not this user's to read
        return None


def owners(before: dict | None, after: dict, seconds: float, cores: int, who: dict[int, list]) -> list[dict]:
    """Every process of ``after`` counted once under its owner (the module's docstring), the busiest first: ``{kind,
    name, session, count, cpu_pct, rss_mb}``, ``cpu_pct`` in % of the machine over the interval, absent without one
    (``before`` None or ``seconds`` 0); a name or a session id that is unknown is absent."""
    procs = {key[0]: (key[1], row) for key, row in after.items() if key[0]}
    span = seconds * max(cores, 1) if before is not None else 0.0
    sums: dict[tuple, list] = defaultdict(lambda: [0, 0.0, 0])
    for pid, (created, row) in procs.items():
        old = (before or {}).get((pid, created))
        used = min(max(row[3] - (old[3] if old else 0.0), 0.0), span) if span else 0.0
        got = sums[_owner(pid, procs, who)]
        got[0], got[1], got[2] = got[0] + 1, got[1] + used, got[2] + row[4]
    for key in [k for k, v in sums.items() if k[2] and span and v[1] * 100 / span < IDLE_PCT]:
        idle, into = sums.pop(key), sums[(key[0], key[1], "")]
        into[:] = [a + b for a, b in zip(into, idle, strict=True)]
    others = {k: v for k, v in sums.items() if k[0] == "other"}
    named = set(sorted((k for k in others if others[k][1] > 0), key=lambda k: -others[k][1])[:OTHERS])
    named |= set(sorted(others, key=lambda k: -others[k][2])[:OTHERS_MEMORY])
    rest = [v for k, v in others.items() if k not in named]
    rows = [(k, v) for k, v in sums.items() if k[0] != "other" or k in named]
    if rest:
        rows.append((("rest", "", ""), [sum(v[i] for v in rest) for i in range(3)]))
    out = []
    for (kind, name, session), (count, used, rss) in sorted(rows, key=lambda kv: (-kv[1][1], -kv[1][2], kv[0])):
        row = {"kind": kind, "name": name, "session": session, "count": count}
        row = {k: v for k, v in row.items() if v != ""}
        if span:
            row["cpu_pct"] = round(used * 100 / span, 1)
        out.append({**row, "rss_mb": round(rss / sample.MIB)})
    return out


def _owner(pid: int, procs: dict, who: dict[int, list]) -> tuple[str, str, str]:
    """(kind, name, session id) of the nearest owner among ``pid`` and its ancestors, with the session it runs in; a
    parent older than its child only: Windows gives a dead parent's pid to another process."""
    own, at, created = None, pid, None
    for _ in range(sample.ANCESTORS_MAX):
        if at not in procs:
            break
        born, row = procs[at]
        if created is not None and born is not None and born > created:
            break
        tag = who.get(at) or []
        if len(tag) > 1:
            own = own or (tag[1], tag[2])
            if own[0] == "mcp":
                break   # one row per server whatever the sessions: each starts its own copy
            if tag[1] == "session":
                return own[0], own[1], tag[3]
        if row[1] == at:
            break
        at, created = row[1], born
    return (*own, "") if own else ("other", procs[pid][1][2], "")


# --- the sizes, once a day ------------------------------------------------------------------------------------------

def sizes(budget: float = SIZES_BUDGET_S) -> list[dict]:
    """The Brain's own data, what grows beside the code: ``{name, project, bytes, complete}`` of each project's graph
    stores and records, of the ledger and the engine's venvs; ``{name: worktrees, project, count}`` of its repos. A
    walk the budget cut says ``complete: false``; what cannot be read is left out."""
    from . import classes, probe, projects

    end = time.monotonic() + budget
    out: list[dict] = []
    seen: set[Path] = set()

    def walk(name: str, roots: list[Path], project: str = "") -> None:
        roots = [r for r in roots if r not in seen and r.is_dir()]
        seen.update(roots)
        if roots:
            got = [probe._size(r, end - time.monotonic()) for r in roots]
            size, done = sum(n for n, _ in got), all(d for _, d in got)
            if size or done:   # cut before its first file: unknown, not 0
                out.append({"name": name, **({"project": project} if project else {}), "bytes": size,
                            "complete": done})

    for p in projects.load().values():
        walk("graph", projects.stores_of(p), p.name)
        walk("records", [p.root / "records"], p.name)
        count = _worktrees(p, seen)
        if count:
            out.append({"name": "worktrees", "project": p.name, "count": count})
    for store in ("ledger", "venv", "venvs"):
        try:
            walk(store, [classes.home_store(store)])
        except classes.Refused:
            continue
    return out


def _worktrees(p, seen: set[Path]) -> int:
    """The linked worktrees of a project's repos, as git lists them (``.git/worktrees``): no git process."""
    from . import projects

    n = 0
    try:
        folders = [r.path / ".git" / "worktrees" for r in projects.repos_of(p)]
    except projects.RepoError:
        return 0
    for d in folders:
        if d not in seen and d.is_dir():
            seen.add(d)
            n += sum(1 for _ in d.iterdir())
    return n


# --- the hours ------------------------------------------------------------------------------------------------------

def percentile(xs: list[float], p: float) -> float:
    """The nearest-rank percentile of a list that is not empty."""
    s = sorted(xs)
    return s[min(max(-int(-p * len(s) // 100), 1), len(s)) - 1]


def hours(lines: list[dict]) -> list[dict]:
    """One line per host and hour (UTC) of ``lines``, in order: ``samples`` and the ``seconds`` they cover, each
    measure's p50, p95 and max (the available memory's least besides), each drive's least free space, the HOUR_OWNERS
    owners by their mean CPU (``cpu_pct``; an owner a sample does not list counts 0 there, and it is absent when no
    sample of the hour had a rate) with their ``max_cpu_pct``
    and ``max_rss_mb``, and the day's sizes when one of its samples took them. Session ids are left out: the sessions
    are one owner."""
    by: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for x in lines:
        at = str(x.get("at") or "")
        if re.match(r"\d{4}-\d{2}-\d{2}T\d{2}:", at):
            by[(at[:13], str(x.get("host") or "unknown"))].append(x)
    return [_hour(hour, host, xs) for (hour, host), xs in sorted(by.items())]


MEASURES = {**sample.PEAKS, "available_mb": ("memory", "available_mb"), "processes": ("processes", "count")}


def _hour(hour: str, host: str, xs: list[dict]) -> dict:
    out = {"v": HOUR_V, "kind": HOUR, "at": f"{hour}:00:00.000Z", "host": host, "samples": len(xs),
           "seconds": round(sum(sample._num(x, "interval_s") or 0.0 for x in xs))}
    measures = {}
    for key, where in MEASURES.items():
        got = [v for v in (sample._num(x, *where) for x in xs) if v is not None]
        if got:
            measures[key] = {"p50": percentile(got, 50), "p95": percentile(got, 95), "max": max(got)}
            if key == "available_mb":
                measures[key]["min"] = min(got)
    out["measures"] = measures
    least: dict[str, dict] = {}
    for d in (d for x in xs for d in _dicts(x.get("disks"))):
        free = sample._num(d, "free_gb")
        if free is not None and d.get("path") and free < least.get(d["path"], {}).get("free_gb", free + 1):
            least[d["path"]] = {k: d[k] for k in ("path", "free_gb", "total_gb") if k in d}
    if least:
        out["disks"] = [least[p] for p in sorted(least)]
    top = _hour_owners(xs)
    if top:
        out["owners"] = top
    taken = [x["sizes"] for x in xs if x.get("sizes")]
    if taken:
        out["sizes"] = taken[-1]
    return out


def _dicts(value) -> list[dict]:
    return [d for d in value if isinstance(d, dict)] if isinstance(value, list) else []


def owner_rows(line: dict) -> list[dict]:
    """A sample's owners ([] when it has none)."""
    procs = line.get("processes")
    return _dicts(procs.get("owners")) if isinstance(procs, dict) else []


def _hour_owners(xs: list[dict]) -> list[dict]:
    samples = 0
    sums: dict[tuple, dict] = {}
    for x in xs:
        rows = owner_rows(x)
        samples += any("cpu_pct" in r for r in rows)
        here: dict[tuple, list] = defaultdict(lambda: [0.0, 0.0])
        for r in rows:   # one sample's sessions (or a brain command run twice) are one owner of the hour
            got = here[(str(r.get("kind") or "other"), str(r.get("name") or ""))]
            got[0] += sample._num(r, "cpu_pct") or 0.0
            got[1] += sample._num(r, "rss_mb") or 0.0
        for key, (cpu, rss) in here.items():
            s = sums.setdefault(key, {"cpu": 0.0, "max_cpu": 0.0, "max_rss": 0.0})
            s["cpu"] += cpu
            s["max_cpu"], s["max_rss"] = max(s["max_cpu"], cpu), max(s["max_rss"], rss)
    top = sorted(sums.items(), key=lambda kv: (-kv[1]["cpu"], -kv[1]["max_rss"], kv[0]))[:HOUR_OWNERS]
    return [{"kind": kind, **({"name": name} if name else {}),
             **({"cpu_pct": round(s["cpu"] / samples, 1), "max_cpu_pct": round(s["max_cpu"], 1)} if samples else {}),
             "max_rss_mb": round(s["max_rss"])} for (kind, name), s in top]


def read_hours(path: Path) -> list[dict]:
    """The hours of a month's file: a line of another kind, of a higher ``v`` or not JSON is skipped."""
    try:
        return [x for x in _json_lines(sample.text_lines(path)) if _ours(x) and x.get("kind") == HOUR]
    except OSError:
        return []


def _json_lines(lines: list[str]) -> list[dict]:
    out = []
    for raw in lines:
        try:
            x = json.loads(raw)
        except ValueError:
            continue
        if isinstance(x, dict):
            out.append(x)
    return out


def _ours(x: dict) -> bool:
    v = x.get("v")
    return isinstance(v, int) and not isinstance(v, bool) and v <= HOUR_V


def compact(today: str) -> list[str]:
    """Each day of samples beyond the last RAW_DAYS that have some, and before ``today`` (the day being written: a
    clock set back may make it the oldest), turned into its hours, then removed; the days removed. A day stays while
    one of its hours is not read back from the hours' file, when a line of it is of a newer format, or when a file of
    it cannot be read or gives no sample."""
    gone = []
    for day, files in raw_files()[:-RAW_DAYS]:
        if day >= today:
            break
        try:
            lines = day_lines(files)
            want = hours(sample.samples(lines))
            if not want or any(not _ours(x) for x in _json_lines(lines)):
                continue
            if _keep(want):
                for f in reversed(files):   # the packed one last: cut between the two, the day is still whole in it
                    f.unlink()
                gone.append(day)
        except OSError as exc:
            timing._log_error("sample-tick", exc)
    return gone


def _sync(path: Path) -> None:
    """What was written to ``path`` is on the disk, not in the system's cache: asked before its source is removed."""
    with open(path, "r+b") as fh:
        os.fsync(fh.fileno())


def pack(today: str) -> list[str]:
    """Each day of samples but the last OPEN_DAYS, and before ``today`` (:func:`compact`), gzipped, then its plain file
    removed; the days packed. What a packed day already held stays: lines appended to it since (the clock went back)
    are added. The plain file goes only once the packed one is on the disk and read back equal."""
    done = []
    for day, files in raw_files()[:-OPEN_DAYS]:
        plain = raw_file(day)
        if day >= today or plain not in files:
            continue
        packed = plain.with_name(plain.name + ".gz")
        tmp = packed.with_name(f"{packed.name}.tmp")   # one name: a tick runs alone, and takes over a killed one's
        try:
            lines = day_lines(files)
            tmp.write_bytes(gzip.compress(("\n".join(lines) + "\n").encode("utf-8"), mtime=0))
            _sync(tmp)
            if [x for x in sample.text_lines_of(tmp.read_bytes()) if x] != lines:
                raise OSError(f"{packed.name}: not read back as written")
            os.replace(tmp, packed)
            plain.unlink()
            done.append(day)
        except OSError as exc:
            timing._log_error("sample-tick", exc)
    return done


def _keep(want: list[dict]) -> bool:
    """The hours of ``want`` their months' files lack, appended; whether all of them are there afterwards."""
    by: dict[Path, list[dict]] = defaultdict(list)
    for h in want:
        by[hours_file(h["at"][:7])].append(h)
    for f, hs in by.items():
        have = {(h.get("at"), h.get("host")) for h in read_hours(f)}
        timing.append_lines(f, [h for h in hs if (h["at"], h["host"]) not in have])
        if f.exists():
            _sync(f)
        have = {(h.get("at"), h.get("host")) for h in read_hours(f)}
        if any((h["at"], h["host"]) not in have for h in hs):
            return False
    return True


# --- the tick -------------------------------------------------------------------------------------------------------

def tick(recorder: sample.Recorder | None = None) -> tuple[dict, Path]:
    """One sample over the time since the last tick, appended to its day's file: (the line, the file). The first of a
    day also takes the sizes, packs and compacts; none of them ever costs the sample. brain.shutdown.Busy when another
    tick runs. OSError when the line cannot be written: the last tick's readings then stay, and the next tick covers
    the gap."""
    with shutdown.single_instance(LOCK, "brain sample --tick"):
        return _tick(recorder)


def _tick(recorder: sample.Recorder | None) -> tuple[dict, Path]:
    from .schedule import clock as read_clock

    st, host = load_state(), timing.host()
    rec = recorder or sample.Recorder()
    epoch, clock = time.time(), read_clock()
    seconds = elapsed(st, epoch, clock, host)
    if seconds:
        rec.restore(st.get("readings"), seconds)
    who: dict[int, list] = {}

    def table(before, after, dt, cores) -> dict:
        known = st.get("owners")
        who.update(identify(after, rec.ps, known if isinstance(known, dict) else {}))
        return {"owners": owners(before, after, dt, cores, who)}

    line = rec.take(table)
    line["disks"] = [{k: d[k] for k in ("path", "free_gb", "total_gb")} for d in line["disks"] if d["total_gb"]]
    path = raw_file(line["at"][:10])
    first = not path.exists() and not path.with_name(path.name + ".gz").exists()
    if first:
        line.update(_daily_sizes())
    timing.append(path, line)
    stateio.write_atomic(state_file(), json.dumps(
        {"v": STATE_V, "at": line["at"], "t": epoch, "host": host, "clock": clock, "readings": rec.dump(),
         "owners": {str(pid): tag for pid, tag in who.items()}}, ensure_ascii=False, separators=(",", ":")) + "\n")
    if first:
        for pass_ in (compact, pack):
            try:
                pass_(line["at"][:10])
            except Exception as exc:  # noqa: BLE001 - the sample is written: a pass that fails is tried again tomorrow
                timing._log_error("sample-tick", exc)
    return line, path


def _daily_sizes() -> dict:
    try:
        got = sizes()
    except Exception as exc:  # noqa: BLE001 - a bad registry is brain check's to say: the sample goes on without
        timing._log_error("sample-tick", exc)
        return {}
    return {"sizes": got} if got else {}


def last() -> dict:
    """The last tick on this machine, {at, clock} ({at} alone when its readings are gone: the newest day's last
    sample), {} before one."""
    st = load_state()
    if st.get("at"):
        return {"at": st["at"], "clock": st.get("clock")}
    for _, files in reversed(raw_files()):
        try:
            got = sample.samples(day_lines(files))
        except OSError:
            continue
        if got:
            return {"at": got[-1].get("at")}
    return {}
