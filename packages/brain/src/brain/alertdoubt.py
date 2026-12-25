"""The new alerts a run of brain.alerts finds while an event file or a declared path was not read
(wi-brain-alerts-missing-path-rings).

What was not read may hold the line that closes an alert, or the run that proves a task: brain.alertgaps keeps the open
alerts, and here the others are not rung again as new. Two are left out (:func:`rung`):

- one a pass has sent, then a pass has closed. Their history (``$BRAIN_HOME/alerts/alert-<yyyy-mm>.jsonl``) says it, so
  the line that closed it was read once. Its last opening counts, no later than that send, never its ``since``: read
  alone, the first line of an alert raised again since is the one that was closed. A later opening rings, even one
  written before the alert closed: nothing says that the pass which closed it could read that line;
- ``unproven`` or ``silent`` for a task whose ``ledger:`` names its proof, when no run of it was read at all. One the
  scheduler itself says never ran is ``unproven`` all the same.

Both are said with what was not read (``unread``). A task left out has nothing to ring with, for good if the path is gone
for good with it: each path that was not read then has an alert of its own (:class:`Paths`), at info, which no one is
sent unless info is routed, and after GONE at warn. It names the tasks no run of which was read, and stays open until the
path is read, or each task it names is proven. Once it was told, it hides no other: a task it does not name rings. All
the rest rings, a task whose last run read is too old included:
a path that is missing for good must not silence what stops. Holding back every new alert while a path is missing would.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Mapping

from . import projectids
from .alertgaps import Gaps
from .alerts import EXPIRED, Alert, Config, Events, _event_key, _iso, _runs, _start, _ts, clean_key, state_dir

PROOFS = {("unproven", "ledger"), ("silent", "scheduler")}   # a task's alerts that say no proof is there, by source
GONE = timedelta(days=1)          # a path not read for so long is no passing failure
NAMES = (": no run of ", " in what was read")   # what a path's alert says around the tasks it names
RUNS = ("result", "killed")       # those of one run, the last to start


def closed_until(project: str) -> dict[str, datetime]:
    """{key: when a pass last sent it before one closed it} of the project's alerts that the history says resolved: an
    opening no later than that is closed. One that expired was not resolved. Unreadable, the history says nothing."""
    out: dict[str, datetime] = {}
    opened: dict[str, datetime] = {}
    called = projectids.names(project)   # an event written before a rename holds the old key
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
            at = _ts(ev.get("at")) if isinstance(ev, dict) and ev.get("project") in called else None
            if at is None:
                continue
            key = clean_key(str(ev.get("key") or ""))
            if ev.get("state") != "resolved":
                opened[key] = at
            elif key in opened and not str(ev.get("message") or "").startswith(EXPIRED):
                out[key] = opened[key]
    return out


def rung(found: list[Alert], cfg: Config, events: Events, was_open: object, last_open: Mapping[str, dict], gaps: Gaps,
         now: datetime) -> list[Alert]:
    """``found`` less the new alerts that what was not read may close (``was_open``: the last pass's, which stay as they
    are found), and the alerts of the paths that leave a task out (``last_open``: those of the last pass that no event
    resolved since)."""
    if not events.unread:
        return found
    old = was_open if isinstance(was_open, dict) else {}
    closed: dict[str, datetime] | None = None
    paths, out = Paths(cfg, events, last_open, now), []
    for a in found:
        if a.key in old:
            out.append(a)
            continue
        kind = a.key.rpartition(":")[2] if a.key.startswith("task:") else ""
        if (kind, a.source) in PROOFS and _unproven(cfg, a.subject, events) and paths.hide(a.subject):
            gaps.add("ledger", f"{a.subject}: no run of it in what was read", lambda key, was: False)
            continue
        opened = _opening(a, kind, cfg, events)
        if opened is not None:
            closed = closed_until(cfg.project) if closed is None else closed
            if a.key in closed and opened <= closed[a.key]:
                gaps.add("events", f"{a.key}: open in what was read, closed by an earlier pass", lambda key, was: False)
                continue
        out.append(a)
    for key, was in last_open.items():   # a task that runs says nothing of the proof its last run did not leave
        if key.startswith("task:") and key.endswith(":silent") and _unproven(cfg, was.get("subject") or "", events):
            gaps.add("scheduler", f"{was['subject']}: no run of it in what was read",
                     lambda k, _, one=key: k == one, said=False)
    return out + paths.alerts([a.subject for a in out if a.key.startswith("task:") and a.key.endswith((":unproven", ":silent"))])


class Paths:
    """The alerts of the declared paths that were not read, one each, so that a path that goes is told though another is
    known to be missing. Their source is the ledger, the proofs of the tasks: no event opens them, so none is missed when
    one closes."""

    def __init__(self, cfg: Config, events: Events, last_open: Mapping[str, dict], now: datetime):
        self.cfg, self.events, self.now, self.hidden = cfg, events, now, False
        self.was = {path: last_open.get(clean_key(f"events:unreadable:{path}")) for path in events.lost}

    def _named(self, path: str) -> set[str] | None:
        """The tasks that the alert of ``path`` told; None while it is not told: a task may still be added to it."""
        was = self.was[path]
        if was is None or was.get("level") == "info" and self.cfg.levels.get("ledger") != "info":
            return None
        return set(str(was.get("message")).partition(NAMES[0])[2].partition(NAMES[1])[0].split(", "))

    def hide(self, task: str) -> bool:
        """Whether ``task``, no run of which was read, is left out: the alert of a path says it, or will."""
        named = [self._named(path) for path in self.was]
        hidden = any(names is None or task in names for names in named)
        self.hidden = self.hidden or hidden
        return hidden

    def alerts(self, ringing: list[str]) -> list[Alert]:
        """Those of this run, while a task is left out, or for a path whose alert is open: that a task runs, or that the
        scheduler does not answer, brings no path back. ``ringing``: the tasks that ring on their own."""
        tasks = [t for t in sorted(self.cfg.tasks) if t not in ringing and not self.cfg.tasks[t].running
                 and _unproven(self.cfg, t, self.events)]
        out = []
        for path, why in self.events.lost.items():
            was, named = self.was[path], self._named(path)
            mine = [t for t in tasks if named is None or t in named]
            if not mine or was is None and not self.hidden:
                continue
            since = _ts((was or {}).get("since")) or self.now
            level = "info" if abs(self.now - since) < GONE else self.cfg.levels.get("ledger") or "warn"
            out.append(Alert(self.cfg.project, clean_key(f"events:unreadable:{path}"), level, "ledger", path,
                             f"{why}{NAMES[0]}{', '.join(mine)}{NAMES[1]}: whether they leave their proof is not known",
                             _iso(since)))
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
