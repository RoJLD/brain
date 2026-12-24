"""The new alerts a run of brain.alerts finds while an event file or a declared path was not read
(wi-brain-alerts-missing-path-rings).

What was not read may hold the line that closes an alert, or the run that proves a task: brain.alertgaps keeps the open
alerts, and here the others are not rung again as new. Two are left out (:func:`rung`):

- one a pass has sent, then a pass has closed. Their history (``$BRAIN_HOME/alerts/alert-<yyyy-mm>.jsonl``) says it, so
  the line that closed it was read once. Its last opening counts, no later than that send, never its ``since``: read
  alone, the first line of an alert raised again since is the one that was closed. A later opening rings, even one
  written before the alert closed: nothing says that the pass which closed it could read that line;
- ``unproven`` or ``silent`` for a task whose ``ledger:`` names its proof, when no run of it was read at all.

Both are said with what was not read (``unread``). Everything else rings, a task whose last run read is too old included:
a path that is missing for good must not silence what stops. Holding back every new alert while a path is missing would.
"""

from __future__ import annotations

import json
from datetime import datetime

from .alertgaps import Gaps
from .alerts import EXPIRED, Alert, Config, Events, _event_key, _runs, _start, _ts, clean_key, state_dir

PROOFS = ("unproven", "silent")   # a task's alerts that say no run is there
RUNS = ("result", "killed")       # those of one run, the last to start


def closed_until(project: str) -> dict[str, datetime]:
    """{key: when a pass last sent it before one closed it} of the project's alerts that the history says resolved: an
    opening no later than that is closed. One that expired was not resolved. Unreadable, the history says nothing."""
    out: dict[str, datetime] = {}
    opened: dict[str, datetime] = {}
    for f in sorted(state_dir().glob("alert-*.jsonl")):
        try:
            lines = f.read_text(encoding="utf-8", errors="replace").split("\n")
        except OSError:
            return {}
        for line in lines:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            at = _ts(ev.get("at")) if isinstance(ev, dict) and ev.get("project") == project else None
            if at is None:
                continue
            key = clean_key(str(ev.get("key") or ""))
            if ev.get("state") != "resolved":
                opened[key] = at
            elif key in opened and not str(ev.get("message") or "").startswith(EXPIRED):
                out[key] = opened[key]
    return out


def rung(found: list[Alert], cfg: Config, events: Events, was_open: object, gaps: Gaps) -> list[Alert]:
    """``found`` less the new alerts that what was not read may close (``was_open``: the last pass's, which stay as they
    are found)."""
    if not events.unread:
        return found
    old = was_open if isinstance(was_open, dict) else {}
    closed: dict[str, datetime] | None = None
    out = []
    for a in found:
        if a.key in old:
            out.append(a)
            continue
        kind = a.key.rpartition(":")[2] if a.key.startswith("task:") else ""
        if kind in PROOFS and a.source != "events" and _unproven(cfg, a.subject, events):
            gaps.add("ledger", f"{a.subject}: no run of it in what was read", lambda key, was: False)
            continue
        opened = _opening(a, kind, cfg, events)
        if opened is not None:
            closed = closed_until(cfg.project) if closed is None else closed
            if a.key in closed and opened <= closed[a.key]:
                gaps.add("events", f"{a.key}: open in what was read, closed by an earlier pass", lambda key, was: False)
                continue
        out.append(a)
    return out


def _unproven(cfg: Config, task: str, events: Events) -> bool:
    """Whether the declared ``task`` is proven by the exec events, and none of them was read."""
    t = cfg.tasks.get(task)
    return t is not None and bool(t.ledger) and not _runs(t, events.rows)


def _opening(a: Alert, kind: str, cfg: Config, events: Events) -> datetime | None:
    """When the alert of an event was last opened, or the run of a ``result`` ended (it may have started before another's
    alert was closed); None for the others, which no line closes."""
    if a.source == "events":
        return next((_ts(ev["at"]) for ev in reversed(events.rows) if _event_key(ev) == a.key), None)
    runs = _runs(cfg.tasks[a.subject], events.rows) if a.source == "ledger" and kind in RUNS else []
    return _ts(max(runs, key=lambda ev: _start(ev) or _ts(ev["at"]))["at"]) if runs else None
