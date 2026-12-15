"""The machine sampled, for as long as one asks (wi-brain-sample-manual; spec-brain-perf-observatory slice 1, the
performance observatory's ADR of 2026-11-30): ``brain sample --for D --every S [--out FILE]`` writes one JSON line per
sample (``schemas/sample.schema.json``, v 1), so a session records a suite or a lot and reads its own peak; the
scheduled tick (``brain sample --tick``, brain.sampletick) runs the same unit, :meth:`Recorder.take`, once a minute.

A sample holds the machine's counters and one process snapshot:

  cpu        ``pct``, the whole machine busy since the last sample; ``max_core_pct``, its busiest core (psutil);
             ``cores``
  memory     the commit charge (``committed_pct``, ``commit_mb``, ``commit_limit_mb``: what the governor guards on
             Windows) beside the physical RAM (``total_mb``, ``available_mb``); brain.resources' reader
  disks      each fixed drive's ``path``, ``free_gb``, ``total_gb``, ``used_pct``
  disk_io    the machine's ``read_bps`` and ``write_bps`` since the last sample (psutil)
  network    ``up_bps`` and ``down_bps`` since the last sample, loopback left out (brain.resources' reader)
  processes  ``source``, ``count`` and ``rows``: the TOP processes by CPU and the TOP by resident memory since the last
             sample, each with its ancestors (so a tree can be rebuilt from the ``ppid`` chain), as ``{pid, ppid,
             name, cpu_pct, rss_mb}``; names only, never a command line (the ADR's PO-5); a tick's line has
             ``owners`` instead, every process counted once under what it works for (brain.sampletick)
  cost_ms    what the sample itself took

The process snapshot is one system call: on Windows ``NtQuerySystemInformation(SystemProcessInformation)`` through
ctypes gives every process's parent, name, CPU times and working set at once (~0.02 s for 650 processes, where psutil
asking each process its CPU times took ~6 s under load: the spec's §2.4); elsewhere psutil's process walk, which reads
/proc. Without either the processes are absent. A process's ``cpu_pct`` is its CPU time since the last snapshot over
the interval and the cores (% of the machine, as brain resources says it); the Idle process (pid 0) is left out.

A measure that cannot be read is left out of the line, never written as 0: a reader takes a missing key as unknown and
skips a key it does not know (the ADR's rule for the sample ledger). The first sample comes one interval after the
start, since every rate needs two readings.

:func:`peaks` reads samples back (a file written by ``--out``, or the lines just taken): the CPU, busiest core and
committed memory peaks with when and the processes on top then, the least available memory, the disk and network
peaks, and the sampler's own cost; ``brain sample`` prints them at its end, ``brain sample --read FILE`` from a file.
"""

from __future__ import annotations

import json
import os
import shutil
import statistics
import time
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from pathlib import Path

from . import paths, resources, timing

V = 1
KIND = "sample"
TOP = 5                 # the processes kept by CPU, and as many by memory (their ancestors besides)
MIN_EVERY_S = 1.0       # a shorter interval would measure the sampler more than the machine
MIB, GIB = 1 << 20, 1 << 30
GZIP = b"\x1f\x8b"       # its magic, which no JSON line starts with
ANCESTORS_MAX = 64      # a ppid chain longer than this is a loop (a reused pid): cut


class SampleError(ValueError):
    """A bad duration or interval, an unreadable file."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --- the process snapshot -------------------------------------------------------------------------------------------

def snapshot(ps=None) -> tuple[str, dict[tuple, tuple]] | None:
    """(source, {(pid, created): (pid, ppid, name, cpu seconds, resident bytes)}) of every process, from one system
    call (Windows) or psutil's walk; None when neither can read it."""
    if os.name == "nt":
        try:
            return "ntquery", _nt_processes()
        except (OSError, AttributeError, ValueError):
            pass
    if ps is None:
        return None
    out = {}
    for p in ps.process_iter(["pid", "ppid", "name", "cpu_times", "memory_info", "create_time"]):
        i = p.info
        ct, mi = i.get("cpu_times"), i.get("memory_info")
        if i.get("pid") is None or ct is None or mi is None:
            continue
        out[(i["pid"], i.get("create_time"))] = (i["pid"], i.get("ppid") or 0, str(i.get("name") or ""),
                                                 float(ct.user + ct.system), int(mi.rss))
    return "psutil", out


def _nt_processes() -> dict[tuple, tuple]:
    """Every process from NtQuerySystemInformation(SystemProcessInformation): one call, grown until it fits."""
    import ctypes
    from ctypes import wintypes

    class Name(ctypes.Structure):   # UNICODE_STRING
        _fields_ = [("Length", wintypes.USHORT), ("MaximumLength", wintypes.USHORT), ("Buffer", ctypes.c_void_p)]

    size_t, i64 = ctypes.c_size_t, ctypes.c_longlong

    class Info(ctypes.Structure):   # SYSTEM_PROCESS_INFORMATION, up to WorkingSetSize
        _fields_ = [("NextEntryOffset", wintypes.ULONG), ("NumberOfThreads", wintypes.ULONG),
                    ("WorkingSetPrivateSize", i64), ("HardFaultCount", wintypes.ULONG),
                    ("NumberOfThreadsHighWatermark", wintypes.ULONG), ("CycleTime", ctypes.c_ulonglong),
                    ("CreateTime", i64), ("UserTime", i64), ("KernelTime", i64), ("ImageName", Name),
                    ("BasePriority", wintypes.LONG), ("UniqueProcessId", ctypes.c_void_p),
                    ("InheritedFromUniqueProcessId", ctypes.c_void_p), ("HandleCount", wintypes.ULONG),
                    ("SessionId", wintypes.ULONG), ("UniqueProcessKey", ctypes.c_void_p),
                    ("PeakVirtualSize", size_t), ("VirtualSize", size_t), ("PageFaultCount", wintypes.ULONG),
                    ("PeakWorkingSetSize", size_t), ("WorkingSetSize", size_t)]

    query = ctypes.WinDLL("ntdll").NtQuerySystemInformation
    query.restype = wintypes.LONG
    size = 1 << 20
    for _ in range(8):
        buf = ctypes.create_string_buffer(size)
        need = wintypes.ULONG(0)
        status = query(5, buf, size, ctypes.byref(need)) & 0xFFFFFFFF
        if status == 0xC0000004:   # STATUS_INFO_LENGTH_MISMATCH: processes started since the size was asked
            size = max(need.value + (1 << 16), size * 2)
            continue
        if status:
            raise OSError(f"NtQuerySystemInformation: status {status:#x}")
        break
    else:
        raise OSError("NtQuerySystemInformation: the process list kept growing")
    out, off, base = {}, 0, ctypes.addressof(buf)
    while off + ctypes.sizeof(Info) <= size:
        e = Info.from_address(base + off)
        pid = int(e.UniqueProcessId or 0)
        name = ctypes.wstring_at(e.ImageName.Buffer, e.ImageName.Length // 2) if e.ImageName.Buffer else ""
        out[(pid, int(e.CreateTime))] = (pid, int(e.InheritedFromUniqueProcessId or 0), name,
                                         (e.UserTime + e.KernelTime) / 1e7, int(e.WorkingSetSize))
        if not e.NextEntryOffset:
            break
        off += e.NextEntryOffset
    return out


def notable(before: dict[tuple, tuple], after: dict[tuple, tuple], seconds: float, cores: int,
            top: int = TOP) -> list[dict]:
    """The ``top`` processes by CPU over the interval and the ``top`` by resident memory, each with its ancestors,
    as rows ordered by pid. A process absent from ``before`` started during the interval: all its CPU time is the
    interval's. pid 0 (Idle) is left out."""
    if seconds <= 0:
        return []
    span = seconds * max(cores, 1)
    rows: dict[int, dict] = {}
    for key, (pid, ppid, name, cpu, rss) in after.items():
        if pid == 0:
            continue
        old = before.get(key)
        used = cpu - old[3] if old else cpu
        rows[pid] = {"pid": pid, "ppid": ppid, "name": name,
                     "cpu_pct": round(min(max(used, 0.0), span) * 100 / span, 1), "rss_mb": round(rss / MIB, 1)}
    keep = {r["pid"] for r in sorted(rows.values(), key=lambda r: -r["cpu_pct"])[:top] if r["cpu_pct"] > 0}
    keep |= {r["pid"] for r in sorted(rows.values(), key=lambda r: -r["rss_mb"])[:top]}
    for pid in list(keep):
        seen, at = 0, rows[pid]["ppid"]
        while at in rows and at not in keep and seen < ANCESTORS_MAX:
            keep.add(at)
            at, seen = rows[at]["ppid"], seen + 1
    return [rows[p] for p in sorted(keep)]


# --- the machine's other counters -----------------------------------------------------------------------------------

def drives(ps=None) -> list[str]:
    """The fixed drives' roots: psutil's partitions; on Windows without it, the letters of type DRIVE_FIXED; else
    the root and BRAIN_HOME's."""
    if ps is not None:
        try:
            return sorted({p.mountpoint for p in ps.disk_partitions(all=False)
                           if p.fstype and "cdrom" not in (p.opts or "")})
        except (OSError, AttributeError):
            pass
    if os.name == "nt":
        try:
            import ctypes
            k32 = ctypes.WinDLL("kernel32")
            mask = k32.GetLogicalDrives()
            return [d for d in (f"{chr(65 + i)}:\\" for i in range(26) if mask >> i & 1) if k32.GetDriveTypeW(d) == 3]
        except (OSError, AttributeError):
            return []
    return sorted({"/", paths.brain_home().anchor or "/"})


def _disk(path: str) -> dict | None:
    try:
        u = shutil.disk_usage(path)
    except OSError:
        return None
    if not u.total:
        return None
    return {"path": path, "free_gb": round(u.free / GIB, 1), "total_gb": round(u.total / GIB, 1),
            "used_pct": round(100.0 * (u.total - u.free) / u.total, 1)}


def _memory(ps) -> dict:
    m = resources._memory(ps)
    out = {"committed_pct": m.get("committed_pct")}
    for key, name in (("commit_total", "commit_mb"), ("commit_limit", "commit_limit_mb"), ("total", "total_mb"),
                      ("available", "available_mb")):
        if isinstance(m.get(key), (int, float)):
            out[name] = round(m[key] / MIB)
    return {k: v for k, v in out.items() if v is not None}


class Recorder:
    """The readings between two samples: the machine's counters (brain.resources' Sampler), the processes' CPU
    times, the disk I/O counters and the cores' (psutil). :meth:`prime` once, then :meth:`take` per sample; a tick,
    a process of its own, gives the last one's readings back instead (:meth:`dump`, :meth:`restore`)."""

    def __init__(self, ps=...) -> None:
        self.ps = resources._psutil() if ps is ... else ps
        self.machine = resources.Sampler(ps=self.ps)
        self.cores = self.machine.cores
        self._procs: dict[tuple, tuple] | None = None
        self._io: tuple | None = None
        self._cores: list[tuple[float, float]] | None = None
        self._t = 0.0
        self._drives = drives(self.ps)

    def _read(self) -> tuple[float, tuple | None, tuple[str, dict] | None]:
        io = None
        if self.ps is not None:
            try:
                c = self.ps.disk_io_counters()
                io = (int(c.read_bytes), int(c.write_bytes)) if c else None
            except (OSError, AttributeError, RuntimeError):
                io = None
        try:
            snap = snapshot(self.ps)
        except Exception:  # noqa: BLE001 - psutil's errors are its own classes; a snapshot never fails the sample
            snap = None
        return time.monotonic(), io, snap

    def _cores_pct(self) -> list[float] | None:
        """Each core's busy % since the last reading, from its cumulative times; None on the first or unreadable."""
        try:
            now = [resources.idle_total(t) for t in self.ps.cpu_times(percpu=True)] if self.ps is not None else None
        except (OSError, AttributeError):
            now = None
        before, self._cores = self._cores, now
        if not now or not before or len(now) != len(before):
            return None
        return [min(max(100.0 * (1 - (i - i0) / (t - t0)), 0.0), 100.0) if t > t0 else 0.0
                for (i, t), (i0, t0) in zip(now, before, strict=True)]

    def prime(self) -> None:
        """The first readings: every rate of the first sample is measured from here."""
        self.machine.prime()
        self._cores_pct()
        self._t, self._io, snap = self._read()
        self._procs = snap[1] if snap else None

    def dump(self) -> dict:
        """The last readings as JSON holds them: cumulative counters, no name of anything but a network adapter."""
        net = self.machine._net
        return {"cpu": self.machine._cpu, "cores": self._cores, "io": self._io, "net": list(net[1:]) if net else None,
                "procs": None if self._procs is None else   # unread is not « no process »: their times are unknown
                [[pid, created, round(row[3], 3)] for (pid, created), row in self._procs.items()]}

    def restore(self, readings, seconds_: float) -> bool:
        """Take up the ``readings`` :meth:`dump` gave ``seconds_`` ago in another process, instead of :meth:`prime`;
        False when they are not readings (the next sample then has no rate)."""
        try:
            cpu, cores, io, net = (readings[k] for k in ("cpu", "cores", "io", "net"))
            at = time.monotonic() - seconds_
            got = (tuple(map(float, cpu)) if cpu else None, [(float(i), float(t)) for i, t in cores] if cores else None,
                   (int(io[0]), int(io[1])) if io else None,
                   (at, {str(k): (int(rx), int(tx)) for k, (rx, tx) in net[0].items()}, net[1]) if net else None,
                   None if readings["procs"] is None else
                   {(int(pid), created): (int(pid), 0, "", float(used), 0) for pid, created, used in readings["procs"]})
        except (TypeError, ValueError, KeyError, AttributeError, IndexError):
            return False
        self.machine._cpu, self._cores, self._io, self.machine._net, self._procs = got
        self._t = at
        return True

    def take(self, table: Callable | None = None) -> dict:
        """One sample: the counters since the last reading (or :meth:`prime`), then the readings swapped. ``table``:
        what the ``processes`` say besides their count, from (the processes before, None without, the ones now, the
        seconds between, the cores); default the top ones' rows (:func:`notable`)."""
        t0 = time.perf_counter()
        at = _now()
        cpu = {"pct": self.machine.cpu(), "cores": self.cores}
        cores = self._cores_pct()
        if cores:
            cpu["max_core_pct"] = round(max(cores), 1)
        net = self.machine.network()
        t, io, snap = self._read()
        dt = t - self._t if self._t else 0.0
        line = {"v": V, "kind": KIND, "at": timing.iso(at), "host": timing.host()}
        if dt > 0:
            line["interval_s"] = round(dt, 2)
        line["cpu"] = {k: v for k, v in cpu.items() if v is not None}
        line["memory"] = _memory(self.ps)
        line["disks"] = [d for d in map(_disk, self._drives) if d]
        if io and self._io and dt > 0:
            line["disk_io"] = {"read_bps": round(max(io[0] - self._io[0], 0) / dt),
                               "write_bps": round(max(io[1] - self._io[1], 0) / dt)}
        line["network"] = {k: net[k] for k in ("up_bps", "down_bps") if net.get(k) is not None}
        if snap:
            procs = {"source": snap[0], "count": sum(1 for k in snap[1] if k[0] != 0)}
            if table is not None:
                procs.update(table(self._procs if dt > 0 else None, snap[1], dt, self.cores))
            elif self._procs is not None and dt > 0:
                procs["rows"] = notable(self._procs, snap[1], dt, self.cores)
            line["processes"] = procs
        self._t, self._io, self._procs = t, io, (snap[1] if snap else None)
        line["cost_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        return line


# --- recording and reading back -------------------------------------------------------------------------------------

def seconds(text: str, what: str) -> float:
    """5s, 10m, 1h (brain.alerts' durations); a bare number is seconds here."""
    from .alerts import seconds as parse

    t = str(text).strip()
    try:
        s = float(t) if t.replace(".", "", 1).isdigit() else parse(t)
    except ValueError:
        raise SampleError(f"{what} {text!r}: a duration such as 5s, 10m, 1h") from None
    if s <= 0:
        raise SampleError(f"{what} {text!r}: a duration above 0")
    return s


def record(for_s: float, every_s: float, write, recorder: Recorder | None = None, sleep=None,
           clock=None) -> tuple[list[dict], bool]:
    """Sample every ``every_s`` seconds for ``for_s`` seconds (one sample at least), each line given to ``write`` as
    it is taken; (the lines, whether it was interrupted). The first sample comes one interval after the start."""
    if every_s < MIN_EVERY_S:
        raise SampleError(f"--every {every_s:g} s: {MIN_EVERY_S:g} s at least")
    rec = recorder or Recorder()
    sleep, clock = sleep or time.sleep, clock or time.monotonic
    lines: list[dict] = []
    try:
        rec.prime()
        start = clock()
        for i in range(1, max(int(for_s // every_s), 1) + 1):
            wait = start + i * every_s - clock()
            if wait > 0:
                sleep(wait)
            line = rec.take()
            lines.append(line)
            write(line)
    except KeyboardInterrupt:   # Ctrl+C, or a signal brain.shutdown turned into one: what was taken stays
        return lines, True
    return lines, False


def read(path: Path) -> list[dict]:
    """The samples of a file ``--out`` wrote, or of a day of the machine's history, packed or not (``.jsonl.gz``): a
    line of another kind, of a higher ``v`` or not JSON is skipped."""
    try:
        return samples(text_lines(path))
    except OSError as exc:
        raise SampleError(f"{path}: {exc.strerror or exc}") from None


def text_lines(path: Path) -> list[str]:
    """The lines of a file, unpacked when it is gzipped; a bad byte of a plain one costs its line, not the file.
    OSError when it cannot be read, a packed file cut short or damaged included."""
    data = Path(path).read_bytes()
    if str(path).endswith(".gz") and data[:2] != GZIP:   # emptied or zeroed: unreadable, not a day without a sample
        raise OSError(f"{Path(path).name} is no gzip file")
    return text_lines_of(data)


def text_lines_of(data: bytes) -> list[str]:
    if data[:2] == GZIP:
        import gzip
        import zlib
        try:
            data = gzip.decompress(data)
        except (EOFError, zlib.error) as exc:   # gzip raises these beside OSError
            raise OSError(f"a damaged gzip file: {exc}") from None
    return data.decode("utf-8", errors="replace").split("\n")


def samples(lines: Iterable[str]) -> list[dict]:
    """The samples among ``lines`` (:func:`read`)."""
    out = []
    for raw in lines:
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        v = line.get("v") if isinstance(line, dict) else None
        if isinstance(v, int) and not isinstance(v, bool) and v <= V and line.get("kind") == KIND:
            out.append(line)
    return out


def _num(line: dict, *keys):
    v = line
    for k in keys:
        v = v.get(k) if isinstance(v, dict) else None
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _peak(lines: list[dict], keys: tuple, low: bool = False) -> dict | None:
    """The highest (``low``: the lowest) value of ``keys``, the first sample that has it and the processes on top of
    its CPU then; None when no sample has the measure (unknown, never 0)."""
    best = None
    for line in lines:
        v = _num(line, *keys)
        if v is not None and (best is None or (v < best[0] if low else v > best[0])):
            best = (v, line)
    if best is None:
        return None
    v, line = best
    procs = line.get("processes") if isinstance(line.get("processes"), dict) else {}
    rows = [r for r in procs.get("rows") or procs.get("owners") or []
            if isinstance(r, dict) and _num(r, "cpu_pct") is not None]
    top = sorted(rows, key=lambda r: -r["cpu_pct"])[:3]
    return {"value": v, "at": line.get("at"), "top": [_top(r) for r in top]}


def _top(r: dict) -> dict:
    """A process row, or a tick's owner by its kind and name (``mcp x.exe``, ``session 1a2b3c4d``)."""
    kind, name = r.get("kind"), r.get("name")
    if kind is None:
        return {"name": name, "pid": r.get("pid"), "cpu_pct": r["cpu_pct"]}
    text = name if kind in ("other", "brain") and name else " ".join(
        str(x) for x in (kind, name or (str(r.get("session") or "")[:8] if kind == "session" else "")) if x)
    return {"name": text, "cpu_pct": r["cpu_pct"]}


PEAKS = {"cpu_pct": ("cpu", "pct"), "max_core_pct": ("cpu", "max_core_pct"),
         "committed_pct": ("memory", "committed_pct"), "read_bps": ("disk_io", "read_bps"),
         "write_bps": ("disk_io", "write_bps"), "up_bps": ("network", "up_bps"), "down_bps": ("network", "down_bps")}
LABELS = {"cpu_pct": "CPU", "max_core_pct": "busiest core", "committed_pct": "committed memory",
          "read_bps": "disk read", "write_bps": "disk write", "up_bps": "network up", "down_bps": "network down"}


def peaks(lines: Iterable[dict]) -> dict:
    """{samples, first, last, hosts, peaks: {measure: {value, at, top}}, least_available_mb, cost_ms: {median, max}}:
    what a recording says at a glance; a measure no sample has is left out."""
    lines = list(lines)
    costs = [c for c in (_num(x, "cost_ms") for x in lines) if c is not None]
    out = {"samples": len(lines), "first": lines[0].get("at") if lines else None,
           "last": lines[-1].get("at") if lines else None,
           "hosts": sorted({str(x.get("host")) for x in lines if x.get("host")}),
           "peaks": {k: p for k, keys in PEAKS.items() if (p := _peak(lines, keys))}}
    least = _peak(lines, ("memory", "available_mb"), low=True)
    if least:
        out["least_available_mb"] = {"value": least["value"], "at": least["at"]}
    if costs:
        out["cost_ms"] = {"median": round(statistics.median(costs), 1), "max": max(costs)}
    return out


def render(doc: dict) -> list[str]:
    """The peaks in words; a measure no sample had is said unknown."""
    if not doc["samples"]:
        return ["brain sample: no sample"]
    out = [f"brain sample: {doc['samples']} sample(s), {doc['first']} to {doc['last']}"
           + (f" on {', '.join(doc['hosts'])}" if doc["hosts"] else "")]
    for key, label in LABELS.items():
        p = doc["peaks"].get(key)
        if not p:
            out.append(f"  {label:<17} unknown")
            continue
        value = f"{p['value']:g} %" if key.endswith("_pct") else resources.rate_text(p["value"])
        top = ", ".join(f"{r['name']} {r['cpu_pct']:g} %" for r in p["top"]) if key == "cpu_pct" else ""
        out.append(f"  {label:<17} peak {value} at {p['at']}" + (f" (on top: {top})" if top else ""))
    least = doc.get("least_available_mb")
    if least:
        out.append(f"  {'available memory':<17} least {least['value']:g} MiB at {least['at']}")
    if doc.get("cost_ms"):
        out.append(f"  the sampler's own cost: median {doc['cost_ms']['median']:g} ms, max {doc['cost_ms']['max']:g} ms"
                   " a sample")
    return out
