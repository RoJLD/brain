"""The Resources tab (wi-brain-perf-cockpit-tab): the day of this machine as curves, its peaks and what was running then,
from the sampler's ledger (brain.perfmachine, as ``brain perf machine`` prints it). The live processes are the detail 9
opens from any tab (brain.resources_view)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import boards, perf, perfmachine, timing

BINS = 96          # the curve's columns: a quarter of an hour each over a day
REREAD_S = 60      # the ledger is joined again at most this often


def curves(pts: list, since: datetime, until: datetime, bins: int = BINS) -> dict:
    """{cpu, memory: [value or None]}: the mean of each of ``bins`` equal parts of the period, weighted by the time each
    sample covers; None where nothing was sampled."""
    lo, step = since.timestamp(), max((until - since).total_seconds(), 1) / bins
    out = {}
    for name in ("cpu", "memory"):
        got = [[0.0, 0.0] for _ in range(bins)]
        for p in pts:
            v, k = getattr(p, name), int((p.at - lo) / step)
            if v is not None and 0 <= k < bins:
                w = max(p.span, 1.0)
                got[k][0], got[k][1] = got[k][0] + v * w, got[k][1] + w
        out[name] = [round(a / w, 1) if w else None for a, w in got]
    return out


def read(cp) -> dict:
    """{projects: [], report, curves, since, until}; ``report`` null with ``why`` when the machine was not sampled."""
    now = datetime.now(timezone.utc)
    kept = cp.kept.get("machine")
    if kept and (now - kept[0]).total_seconds() < REREAD_S:
        return kept[1]
    until, since = now, now - timedelta(days=1)
    doc = {"projects": [], "since": perfmachine._iso(since.timestamp()), "until": perfmachine._iso(until.timestamp()),
           "host": timing.host(), "report": None, "curves": None, "why": ""}
    try:
        by, hosts, _ = perfmachine.read_samples(since, until, since)
        pts = perfmachine.points(by.get(perfmachine._pick_host(None, hosts), []))
        if pts:
            doc.update(curves=curves(pts, since, until), report=perfmachine.report(since, until, now))
        else:
            doc["why"] = "no sample of this machine in the last 24 h (brain sample tick, run every minute, writes them)"
    except (perf.PerfError, OSError, ValueError) as exc:
        doc["why"] = f"{type(exc).__name__}: {exc}"
    cp.kept["machine"] = (now, doc)
    return doc


def _curve(name: str, values: list, width: int) -> list[str]:
    room = max(24, min(width - 30, BINS))
    size = len(values) / room
    cut = []
    for k in range(room):
        part = [v for v in values[int(k * size):max(int(k * size) + 1, int((k + 1) * size))] if v is not None]
        cut.append(max(part) if part else None)
    known = [v for v in values if v is not None]
    steps = boards.spark([100.0] + [v or 0 for v in cut])[1:]   # the full block is 100 %, whatever the day's highest
    line = "".join(" " if v is None else c for v, c in zip(cut, steps))
    return [f"  {name:<8} {line.ljust(room)}  max {max(known):g} %, now {known[-1]:g} %" if known else
            f"  {name:<8} not sampled"]


def lines(data: dict, width: int) -> list[str]:
    """The curves, their hours, then the report's peaks and heaviest commands."""
    if not data.get("report"):
        return [data.get("why") or "no sample"]
    out = _curve("CPU", data["curves"]["cpu"], width) + _curve("memory", data["curves"]["memory"], width)
    room = max(24, min(width - 30, BINS))
    a, b = (datetime.fromisoformat(str(data[k]).replace("Z", "+00:00")).astimezone() for k in ("since", "until"))
    mid = a + (b - a) / 2
    row = f"{a:%H:%M}".ljust(room // 2) + f"{mid:%H:%M}".ljust(room - room // 2 - 5) + f"{b:%H:%M}"
    return [*out, " " * 11 + row, "", *perfmachine.render(data["report"])]


BOARDS = (boards.Page(
    "day", {"en": "Resources", "fr": "Ressources"}, read, "tick",
    {"what": "The last 24 hours of this machine: CPU and committed memory as curves (a blank: nothing sampled then; a full "
             "block: 100 %), their peaks with the sessions, commands and agents that ran then, and the commands that took the "
             "most. 9 again opens what runs now: each process, its session and its cost.",
     "from": "the sampler's ledger and the execution-time ledger (brain.perfmachine)",
     "read": f"every {REREAD_S} s at most, while this tab is shown",
     "detail": "brain perf machine [--day D]; brain resources"},
    "No sample of this machine", lines=lines, heading=lambda d: "the last 24 h"),)
