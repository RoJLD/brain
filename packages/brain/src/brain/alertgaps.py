"""What a run of brain.alerts could not read, and the open alerts that leaves unknown
(wi-brain-alerts-unread-source-closes).

The pass takes an alert it does not find for a closed one. A source that was not read (an error, a timeout, a file or a
repo that is not on this machine, ``--quick``, a view that does not measure it) finds nothing either, so each source
says here what it did not read (:func:`gather`, and the readers of brain.alerts that are given the :class:`Gaps`), and
the alerts of the last pass that it would have told of stay open as that pass left them (:meth:`Gaps.kept`). What was
read still closes its own: one repo, one file, one event. An event read closes any of them, ``brain alerts resolve KEY``
included, when it is newer than the alert's ``since``, whenever it could be read (:func:`still_open`). ``since`` is the
last opening: an alert raised again after a ``resolved``, or found by its source all the same (:func:`overruled`), is
open since then, and that line closes nothing more.
"""

from __future__ import annotations

from datetime import datetime
from typing import Callable, Mapping

from .alerts import (NOT_COUNTED, OPEN_TEXTS, RANK, Alert, Config, Events, _event_key, _iso, _of_error, _runs, _told,
                     _ts, clean_key)   # brain.alerts imports this module when it reads

BY_ABSENCE = ("missed", "unproven", "unmeasured")   # a task's alerts that say a run, or a recent one, is not there


class Gaps:
    """What one project's run could not read, by source, and which of the last pass's open alerts that leaves unknown:
    those stay open as that pass left them (:meth:`kept`), neither resolved nor rung again. A source that was read and
    no longer holds an alert closes it."""

    def __init__(self):
        self.rows: list[dict] = []

    def add(self, source: str, why: str = "", covers: Callable[[str, dict], bool] | None = None,
            said: bool = True) -> None:
        """``source`` was not read. ``why``: '' for one that was not asked (``--quick``, a view that does not measure
        it), which nothing says. ``covers(key, was)``: whether that open alert is one the reading would have told of
        (None: every one of the source). ``said`` False: a standing state of this machine (a repo that is not on it),
        said only when it keeps an alert."""
        self.rows.append({"source": source, "why": why, "covers": covers, "said": said})

    def kept(self, project: str, last_open: Mapping[str, dict], found: set[str]) -> list[Alert]:
        """The alerts of ``last_open`` (:func:`_open_of`) that this run neither found nor could tell closed."""
        out = []
        for key, was in last_open.items():
            if key in found:
                continue
            rows = [r for r in self.rows if r["source"] == was.get("source")
                    and (r["covers"] is None or r["covers"](key, was))]
            for r in rows:
                r["said"] = True
            if rows:
                out.append(Alert(project, key, was["level"], was["source"], was.get("subject") or "", was["message"],
                                 was.get("since") or ""))
        return out

    def said(self) -> dict[str, str]:
        """{source: why it was not read}, for the views and the JSON (after :meth:`kept`)."""
        out: dict[str, list[str]] = {}
        for r in self.rows:
            if r["why"] and r["said"] and r["why"] not in out.setdefault(r["source"], []):
                out[r["source"]].append(r["why"])
        return {src: "; ".join(why)[:400] for src, why in sorted(out.items()) if why}

    def repos(self, source: str, prefix: str, rows) -> None:
        """The rows of ``source`` (one per repo, key ``<prefix>:<repo>``) that say an ``error``; a row that names no
        repo's folder is the project's whole list, not read. A repo that is not here, or has no default branch, is one
        every run finds so: said only when it keeps an alert."""
        from .branches import NO_DEFAULT
        if not isinstance(rows, list):
            self.add(source)
            return
        for r in rows:
            if r.get("error"):
                one = clean_key(f"{prefix}:{r['repo']}")
                self.add(source, f"{r['repo']}: {r['error']}".lstrip(": "),
                         (lambda key, was, one=one: key == one) if r.get("path") else None,
                         not r.get("absent") and r["error"] != NO_DEFAULT)


def _open_of(last_open: object) -> dict[str, dict]:
    """The open alerts of the last pass, by key, those another tool or an older engine wrote in another shape left out
    (their key closes as it did)."""
    return {key: was for key, was in last_open.items() if isinstance(was, dict)
            and all(isinstance(was.get(k, ""), str) for k in OPEN_TEXTS)
            and was.get("level") in RANK and was.get("message")} if isinstance(last_open, dict) else {}


def _resolved_after(events: list[dict], key: str, *since: str | None) -> datetime | None:
    """When the last alert event read of ``key`` resolved it, if that is after each ``since``; else None."""
    last = next((ev for ev in reversed(events) if ev.get("kind") == "alert" and _event_key(ev) == key), None)
    if last is None or last.get("state") != "resolved":
        return None
    at = _ts(last["at"])
    return at if all(at > start for start in map(_ts, since) if start) else None


def still_open(last_open: object, events: list[dict]) -> dict[str, dict]:
    """The open alerts of the last pass, by key, less those an alert event read has resolved since they opened."""
    return {key: was for key, was in _open_of(last_open).items()
            if not _resolved_after(events, key, was.get("since"))}


def overruled(found: list[Alert], last_open: object, events: list[dict], now: datetime) -> None:
    """An alert its source finds though an event resolved it (typed while the stack was down) is open since ``now``. The
    alert events themselves (source ``events``) say it by their fold."""
    was = _open_of(last_open)
    for a in found:
        at = _resolved_after(events, a.key, a.since, (was.get(a.key) or {}).get("since"))
        if at and a.source != "events":
            a.since = _iso(now) if _ts(_iso(now)) >= at else at.isoformat()


def gather(cfg: Config, read: Events, failed: Mapping[str, str], *, sched: dict, stacks_rows, index_rows, audit,
           base: dict | None, rows: Mapping[str, object]) -> Gaps:
    """What the measures and the event files of a project leave unknown. ``rows``: the checkouts', branches', premises',
    items' and children's, by source (None: not probed); ``failed``: why a source has no rows, when it is an error."""
    gaps = Gaps()
    event_gaps(gaps, cfg, read)
    scheduler_gaps(gaps, cfg, sched)
    measured_gaps(gaps, stacks_rows, index_rows, failed)
    audit_gaps(gaps, audit, base, failed)
    gaps.repos("checkout", "checkout", rows["checkout"])
    gaps.repos("branch", "branches", rows["branch"])
    unknown_gaps(gaps, "premise", rows["premise"])
    unknown_gaps(gaps, "ready", rows["ready"])
    for source in ("premise", "ready", "child"):
        if failed.get(source) or not isinstance(rows[source], list):
            gaps.add(source, failed.get(source, ""))
    return gaps


def event_gaps(gaps: Gaps, cfg: Config, events: Events) -> None:
    """What the event files that could not be read leave unknown. What was read closes an alert by what is no older than
    its ``since``: a good run of the task, for an error and for a task proven by the exec ledger; the day of the error
    event itself; the ledger's two months, for an alert it opened."""
    if not events.unread:
        return

    def ran(was: dict, runs: list[dict], good: bool) -> bool:
        after = _ts(was.get("since"))
        return after is not None and any(_ts(ev["at"]) > after and (ev.get("exit") == 0 or not good) for ev in runs)

    def unknown(key: str, was: dict) -> bool:
        if _of_error(key, was):
            return not (_told(events.rows, key, was.get("since"))
                        or ran(was, [ev for ev in events.rows if ev.get("kind", "exec") == "exec"
                                     and str(ev.get("task")) == was.get("subject")], good=True))
        return not _told(events.aged, key, was.get("since"))

    def no_run_since(key: str, was: dict) -> bool:
        t = cfg.tasks.get(was.get("subject") or "")
        runs = _runs(t, events.rows) if t is not None and t.ledger else None
        if runs and key.rpartition(":")[2] in BY_ABSENCE:   # judged on them: more runs would only take it away
            return False
        return runs is not None and not ran(was, runs, good=False)

    why = "; ".join(events.unread)
    gaps.add("events", why, unknown)
    gaps.add("ledger", why, no_run_since, said=False)   # the same files, said above


def scheduler_gaps(gaps: Gaps, cfg: Config, sched: dict) -> None:
    """The scheduler a project declares, not read: its tasks' alerts, and those of the tasks that
    :func:`brain.alerts.scheduler_alerts` then leaves out, whose source is the ledger (declared, and not in the
    scheduler)."""
    if cfg.scheduler and (not sched or "error" in sched):
        why = str(sched.get("error") or "")
        gaps.add("scheduler", why)
        gaps.add("ledger", why, lambda key, was: was.get("subject") in cfg.tasks
                 and ("error" in sched or not cfg.tasks[was["subject"]].ledger))


def measured_gaps(gaps: Gaps, stacks_rows, index_rows, failed: Mapping[str, str]) -> None:
    """The stacks and the code index, not read whole (``failed``: why, a registry error), or one of them half read: a
    stack that answers while Compose does not say whether its containers follow the compose file, a repo indexed at its
    head while GitNexus does not say whether it still lists it. Only the alert that half would tell of stays."""
    from . import codeindex, stackreads, stacks

    if not isinstance(stacks_rows, list):
        gaps.add("stack", failed.get("stack", ""))
    if not isinstance(index_rows, list):
        gaps.add("code-index", failed.get("code-index", ""))
    for source, name, mark, half in (("stack", "name", stacks.UNCOMPARED, " STALE"),
                                     ("code-index", "repo", codeindex.UNLISTED, "GitNexus")):
        rows = {"stack": stacks_rows, "code-index": index_rows}[source]
        for r in rows if isinstance(rows, list) else []:
            if r.get("state") == "OK" and mark in str(r.get("why") or ""):
                gaps.add(source, f"{r[name]}: {mark}", lambda key, was, one=clean_key(f"{source}:{r[name]}"), half=half:
                         key == one and half in was["message"], said=False)
    for r in stacks_rows if isinstance(stacks_rows, list) else []:   # a stack that is not read may need it
        if r.get("state") == "OFF" and stackreads.UNSURE in str(r.get("why") or ""):
            gaps.add("stack", f"{r['name']}: OFF, but {stackreads.UNSURE}",
                     lambda key, was, one=clean_key(f"stack:{r['name']}"): key == one, said=False)


def audit_gaps(gaps: Gaps, measured, base: dict | None, failed: Mapping[str, str]) -> None:
    """An audit that failed or was not run, or whose written view has no counts to compare with (``base``); and one
    that counted fewer repos than when the alert was raised (the message names those it did not count: a repo that is
    never on this machine hides nothing new)."""
    if not isinstance(measured, dict) or not measured.get("counts"):
        gaps.add("audit", failed.get("audit", ""))
        return
    if not base:
        gaps.add("audit", "the written view (notes/audit.md) holds no counts", said=False)
    for repo in measured.get("unreadable") or []:
        gaps.add("audit", f"{repo} not found", lambda key, was, repo=repo: repo not in
                 was["message"].partition(NOT_COUNTED)[2].split(", "), said=False)


def unknown_gaps(gaps: Gaps, source: str, rows) -> None:
    """A premise store that was not evaluated hides every premise; a check that could not be, or an item that waits on
    one no store read holds (``unknown``), its own alert."""
    for r in rows or []:
        if r.get("key") == "premise:unreadable":
            gaps.add(source, f"{r['subject']}: {r['message']}")
        elif r.get("unknown"):
            gaps.add(source, f"{r['subject']}: {r['unknown']}", lambda key, was, one=clean_key(r["key"]): key == one,
                     said=False)
