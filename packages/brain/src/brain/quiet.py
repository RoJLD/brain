"""Quiet mode (wi-brain-quiet-mode): moments with no interruption. ``brain quiet --for 2h`` or a project's declared
``notify: quiet_hours: "22:00-07:00"`` (local time) holds every notification below ``critical``; a critical one still
goes through. What was held is summed up in one message per project when the quiet ends.

Quiet silences notifications and nothing else. No task is paused, no scheduled task is disabled and no window is
opened or closed: a collector, whose data cannot be recovered, runs on, and the alerts pass keeps recording what it
finds (this module imports neither the scheduler nor the alerts). The state is two files in ``<BRAIN_HOME>/notify``:
``quiet.json`` (the manual quiet's end) and ``held.jsonl`` (one line per held notification: its text stays on this
machine, like the alerts state).
"""

from __future__ import annotations

import dataclasses
import json
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Mapping

from . import faults, paths, stateio, timing

STATE = "quiet.json"
HELD = "held.jsonl"
PASS = "critical"          # the level that is never held
DURATION = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(m|min|h|d)\s*$")
UNITS = {"m": 60, "min": 60, "h": 3600, "d": 86400}
HOURS = re.compile(r"^\s*([01]?\d|2[0-3]):([0-5]\d)\s*-\s*([01]?\d|2[0-3]):([0-5]\d)\s*$")
MAX_LINES = 25             # the summary names this many held notifications, then counts the rest
RANK = {"info": 0, "warn": 1, "error": 2, "critical": 3}


class QuietError(Exception):
    pass


def folder() -> Path:
    return paths.brain_home() / "notify"


def duration(text: str) -> timedelta:
    """2h, 90m, 1d; at most 7 days (a quiet with no end is a way to forget the alerts)."""
    m = DURATION.match(str(text))
    if not m or float(m.group(1)) <= 0:
        raise QuietError(f"{text!r}: a duration such as 90m, 2h or 1d")
    d = timedelta(seconds=float(m.group(1)) * UNITS[m.group(2)])
    if d > timedelta(days=7):
        raise QuietError(f"{text!r}: at most 7d")
    return d


def hours(text: str) -> tuple[int, int]:
    """'22:00-07:00' as minutes from midnight (start, end); the window may cross midnight."""
    m = HOURS.match(str(text))
    if not m or m.group(1, 2) == m.group(3, 4):
        raise QuietError(f"{text!r}: quiet_hours is HH:MM-HH:MM, local time (e.g. 22:00-07:00)")
    return int(m.group(1)) * 60 + int(m.group(2)), int(m.group(3)) * 60 + int(m.group(4))


def in_hours(text: str, now: datetime) -> bool:
    if not text:
        return False
    start, end = hours(text)
    t = now.astimezone()
    cur = t.hour * 60 + t.minute
    return start <= cur < end if start < end else (cur >= start or cur < end)


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _at(text) -> datetime | None:
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None


def manual_until(now: datetime | None = None) -> datetime | None:
    """The end of the manual quiet when it is running, else None."""
    now = now or faults.now()
    try:
        data = json.loads((folder() / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    until = _at(data.get("until")) if isinstance(data, dict) else None
    return until if until is not None and until > now else None


def start(span: timedelta, now: datetime | None = None) -> datetime:
    now = now or faults.now()
    until = now + span
    # atomic (brain.stateio): a write cut short leaves the quiet as it was, never a half file read as no quiet
    stateio.write_atomic(folder() / STATE, json.dumps({"since": _iso(now), "until": _iso(until)}))
    return until


def stop() -> bool:
    """End the manual quiet; True when one was recorded."""
    try:
        (folder() / STATE).unlink()
        return True
    except OSError:
        return False


def active(quiet_hours: str = "", now: datetime | None = None) -> str:
    """Why notifications below critical are held now ('' when they are not)."""
    now = now or faults.now()
    until = manual_until(now)
    if until is not None:
        return f"brain quiet, until {until.astimezone():%H:%M}"
    if in_hours(quiet_hours, now):
        return f"quiet hours {quiet_hours}"
    return ""


def holds(level: str, quiet_hours: str = "", now: datetime | None = None) -> bool:
    return level != PASS and bool(active(quiet_hours, now))


# --- the held notifications ---

def held() -> list[dict]:
    try:
        return _rows((folder() / HELD).read_text(encoding="utf-8"))
    except OSError:
        return []


def _rows(text: str) -> list[dict]:
    out = []
    for line in text.split("\n"):   # not splitlines: a message may hold a line separator (U+2028) as it is
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            out.append(row)
    return out


def _take_off(sent: list[dict]) -> None:
    """Take the rows ``sent`` off the held file as it is now, each as many times as it was sent: a message held since
    they were read stays, an equal one too. Under the folder's lock, which :func:`hold` takes before it opens the
    file: a writer that waits finds the new one. Raises OSError, the file as it was."""
    f = folder() / HELD
    gone = Counter(_same(r) for r in sent)
    with timing.locked(f.parent):
        try:
            rows = _rows(f.read_text(encoding="utf-8"))
        except FileNotFoundError:   # another end of the quiet took them all
            return
        keep = []
        for r in rows:
            if gone[_same(r)]:
                gone[_same(r)] -= 1
            else:
                keep.append(r)
        if keep:
            stateio.write_atomic(f, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in keep))
        else:
            stateio._unlink(f)   # waits for a reader that has it open (Windows)


def _same(row: dict) -> str:
    return json.dumps(row, ensure_ascii=False, sort_keys=True)


def hold(msg, now: datetime) -> None:
    """Keep ``msg`` (a notify.Message) for the summary."""
    folder().mkdir(parents=True, exist_ok=True)
    row = {"at": _iso(now), "project": msg.project, "level": msg.level, "source": msg.source, "key": msg.key,
           "title": msg.heading(), "body": msg.body.strip()[:600], **({"via": msg.via} if msg.via else {})}
    # under the folder's lock (notify.send may run in several sessions), the file opened under it: _take_off replaces it
    timing.append_text(folder() / HELD, timing.line(row), replaced=True)


def summary_text(rows: list[dict]) -> tuple[str, str]:
    """(level, body) of one project's held notifications: the highest level among them, then one line each (the latest
    of a key at a level), the oldest first. Past MAX_LINES, the keys whose last word has the highest level are named,
    then the latest: an alert that closed is at info by then, and its lines are shown or left out together."""
    latest: dict[tuple, tuple[int, dict]] = {}   # in the order they were held, which no clock set back can turn round
    for i, r in enumerate(rows):
        latest[(r.get("level"), r.get("key") or r.get("title"))] = (i, r)
    about: dict[object, list[tuple[int, dict]]] = {}
    for (_, what), row in sorted(latest.items(), key=lambda x: x[1][0]):
        about.setdefault(what, []).append(row)
    shown: list[tuple[int, dict]] = []
    for mine in sorted(about.values(), key=lambda x: (RANK.get(x[-1][1].get("level"), 0), x[-1][0]), reverse=True):
        room = MAX_LINES - len(shown)
        if len(mine) > room:   # one still open is named by its last line alone
            mine = mine[-1:] if room and RANK.get(mine[-1][1].get("level"), 0) else []
        shown += mine
    kept = [r for _, r in latest.values()]
    level = max((r.get("level", "info") for r in kept), key=lambda x: RANK.get(x, 0), default="info")
    lines = [f"- {str(r.get('at', ''))[11:16]}Z {r.get('level')}: "
             f"{(str(r.get('body') or r.get('title')).splitlines() or [''])[0][:160]}" for _, r in sorted(shown, key=lambda x: x[0])]
    if len(kept) > len(shown):
        lines.append(f"- and {len(kept) - len(shown)} more")
    return level, f"{len(rows)} held during the quiet:\n" + "\n".join(lines)


def _replaced(now: datetime) -> set[tuple]:
    """The held messages of the alerts that one of the same key has followed out, as (project, key, the time held), from
    the notify audit; none when it cannot be read. The order of its lines tells, not their times: a clock set back would
    make an older message the newer one, and what is held, dropped for it, is said by no one else."""
    from . import notify
    try:
        lines = notify.history(now)
    except OSError:
        return set()
    waiting: dict[tuple, set] = {}
    out: set[tuple] = set()
    for line in lines:
        if not isinstance(line, dict) or line.get("source") != "alerts" or not line.get("key"):
            continue
        what = (line.get("project"), line["key"])
        if line.get("outcome") == "held":
            waiting.setdefault(what, set()).add(line.get("at"))
            out.discard((*what, line.get("at")))   # held again at the same time: that one waits
        elif line.get("outcome") == "sent":
            out |= {(*what, at) for at in waiting.pop(what, ())}
    return out


def _fresh(rows: list[dict], replaced: set[tuple]) -> list[dict]:
    """The held rows less the alerts' that a message of their key has followed out (a critical one passes a quiet): told
    after it, « resolved » would be the last word on an alert that is open."""
    return [r for r in rows if r.get("source") != "alerts"
            or (r.get("project"), r.get("key"), r.get("at")) not in replaced]


def release(registry: Mapping, *, now: datetime | None = None, dry_run: bool = False,
            env: Mapping[str, str] | None = None) -> list[str]:
    """Send the sum-up of what was held to each project whose quiet has ended; the lines to print. A summary that
    failed to send, or whose sends are switched off ($BRAIN_NOTIFY), stays held for the next call. The pointers (a blocking question about a rule or a note: their
    ``project`` is empty) have a sum-up of their own, through the routes of the project that asked (``via``), which
    names no project, source nor host either. Called by ``brain quiet --off`` and by every alerts pass."""
    from . import notify   # here: notify imports this module
    now = now or faults.now()
    rows = held()
    if not rows:
        return []
    sent, lines, replaced = [], [], _replaced(now)
    by: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        by.setdefault((str(r.get("project")), str(r.get("via") or "")), []).append(r)
    for (named, via), mine in by.items():
        fresh = _fresh(mine, replaced)
        level, body = summary_text(fresh or mine)
        project = notify.carrier(registry, via or named, level)
        name = named or f"{via or 'no project named'} (a pointer)"
        try:
            cfg = notify.config(project) if project is not None else None   # every project's channels, as a send's
        except notify.NotifyError:
            cfg = None
        if cfg is None:
            lines.append(f"quiet: {name}: {len(mine)} held, project not in the registry (kept)")
            continue
        if active(cfg.quiet_hours, now):
            continue
        if not fresh:
            lines.append(f"quiet: {name}: {len(mine)} held, a newer message of each has left: no summary")
            sent += [] if dry_run else mine
            continue
        msg = notify.Message(named, level, body, f"{len(fresh)} held during the quiet", source="quiet")
        if not named:
            msg = dataclasses.replace(msg, source="", host="", via=via)
        res = notify.send(cfg, msg, dry_run=dry_run, force=True, now=now, env=env,
                          queue=False)   # a summary that fails stays held: the next pass sends it again
        lines.append(f"quiet: {name}: summary of {len(fresh)} held: {res.status}")
        if not dry_run and res.status not in ("failed", "off", "dry-run"):   # the last two: $BRAIN_NOTIFY
            sent += mine
    if sent:
        try:
            _take_off(sent)
        except OSError as exc:   # the sum-up left: said, and the pass goes on
            lines.append(f"quiet: {len(sent)} held could not be taken off ({type(exc).__name__}: {exc}): the next pass "
                         "sums them up again")
    return lines


def summary(projs=None, now: datetime | None = None) -> dict:
    """{until, hours: {project: window}, active, held}: what ``brain status`` and the cockpit show."""
    from . import notify, projects
    now = now or faults.now()
    if projs is None:
        try:
            projs = list(projects.load().values())
        except Exception:   # noqa: BLE001 (a registry error is not the quiet's to report)
            projs = []
    wins = {}
    for p in projs:
        try:
            q = notify.config(p).quiet_hours
        except notify.NotifyError:
            continue
        if q:
            wins[p.name] = q
    until = manual_until(now)
    return {"until": _iso(until) if until else "", "hours": wins,
            "active": bool(until) or any(in_hours(w, now) for w in wins.values()), "held": len(held())}


def line(s: dict) -> str:
    """The one line that says it ('' when nothing is quiet, declared or held)."""
    if not (s["until"] or s["hours"] or s["held"]):
        return ""
    parts = []
    if s["until"]:
        parts.append(f"quiet until {_at(s['until']).astimezone():%H:%M} (brain quiet --off ends it)")
    elif s["active"]:
        parts.append("quiet (declared hours)")
    else:
        parts.append("not quiet")
    if s["hours"]:
        parts.append("hours " + ", ".join(f"{k} {v}" for k, v in sorted(s["hours"].items())))
    parts.append(f"{s['held']} held" if s["held"] else "none held")
    return "; ".join(parts) + "; critical still goes through, no task paused"
