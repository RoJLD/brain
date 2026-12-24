"""Backfill the records from the transcripts already on this machine (``brain record backfill``), at zero token.

For each main transcript under the projects folder (``paths.projects_dir``) whose session started in [since, until):
- its ARs: first the local ledger's (the hooks' live capture, with every commit's SHA), then the transcript's and its
  subagents' (``actions.from_transcript``: pushes, pull requests, and the commits the repos' history confirms; a
  subagent's type goes to ``session.agent``). An AR already recorded is skipped: same id, or same tool call, kind,
  branch and PR (a push the hook keyed by its SHA and the transcript by its tool call). So is an AR of an unpublished
  repo (neither registered nor with a pull request: a scratch or test repo, a clone of a local folder);
- its SR (``transcript.SessionStats``, subagents' tokens included), written ``closed`` with the session's ARs, the
  items they and its ``brain item`` commands touched, its DDRs and its SessionEnd reason, once the transcript has been
  quiet for ``quiet_hours`` (a live session's SR waits for a later run). An SR already in records/sr is kept; with
  ``update``, one whose transcript grew since is rewritten, keeping its summary when it differs from its title and
  every id it listed.
Every record is secret-scanned and validated before it is written; a second run on the same transcripts writes
nothing but what git was too slow for the first time.

On a loaded machine a git lookup may not end in its time (``actions.GitTimeout``): the action it would have confirmed
is left out whole and counted (``ar-late``), and its session's SR waits for a later run too (``sr-late``), so that it
is not closed without what the next run finds; a session quiet for ``LATE_DAYS`` waits no more (a repo that never
answers would hold it for good), and an action found for it afterwards joins its SR. The report says how many, and
which lookups. A commit the live hook recorded without items is completed on its way to the records
(``actions.completed``): git may have been too slow for it then. Once it is ``LATE_DAYS`` old, one that git is too slow
for twice in a run goes to them as the hook recorded it, when its repo is known. One that ``brain record ar --import``
took to the records before stays without: an AR written is never changed.
"""

from __future__ import annotations

import json
import os
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from . import actions, paths, projects, provenance, records, transcript

QUIET_HOURS = 12
LATE_SHOWN = 3  # the late git lookups the report names
LATE_DAYS = 7  # past it, a quiet session is closed though an action of its waits for git, a commit recorded as it is
_ITEM_RE = re.compile(r"^(wi|ms|spec)-[a-z0-9-]+$")
_TS_TYPES = ("user", "assistant", "attachment", "system")  # the records SessionStats takes its times from


def first_ts(path: Path) -> str:
    """The time of a transcript's first timed record (the SR's start), '' when it has none."""
    for rec, _ in transcript.iter_records(path):
        if rec.get("type") in _TS_TYPES and rec.get("timestamp"):
            return rec["timestamp"]
    return ""


def main_transcripts(since: str = "", until: str = "") -> list[tuple[str, Path]]:
    """(start, path) of the main transcripts whose session started in [since, until), oldest first."""
    root = paths.projects_dir()
    out = []
    for f in root.glob("*/*.jsonl") if root.is_dir() else []:
        start = first_ts(f)
        if start and (not since or start >= since) and (not until or start < until):
            out.append((start, f))
    return sorted(out)


def known_repos(root: Path) -> list[Path]:
    """The work trees of the registered projects' repos (roots, production checkouts, repos and code_index entries),
    where the commits of a removed scratchpad worktree are looked for."""
    out: list[Path] = []
    for p in projects.load(root).values():
        folders = [p.root, *p.production]
        for e in [*(p.repos if isinstance(p.repos, list) else []), *p.code_index]:
            rel = e.get("path") if isinstance(e, dict) else e
            if rel:
                folders.append(Path(os.path.normpath(p.root / str(rel))))
        for d in folders:
            try:
                top = actions.git(d, "rev-parse", "--show-toplevel") if d.is_dir() else ""
            except actions.GitTimeout:
                top = str(d)   # too slow to say: the folder itself, whose history is read (or late) in its turn
            if top and Path(top) not in out:
                out.append(Path(top))
    return out


def _fingerprint(ar: dict) -> tuple | None:
    """What one action is, whatever its id: its tool call, kind, branch and PR (None without a tool call)."""
    if not ar.get("tool_use_id"):
        return None
    pr = ar.get("pr") or {}
    return (ar["tool_use_id"], ar["kind"], ar.get("branch", ""), pr.get("number"), pr.get("action"),
            ar.get("sha", "") if ar["kind"] in ("commit", "adr") else "", (ar.get("adr") or {}).get("id"))


def _end_reasons() -> dict[str, str]:
    """The last SessionEnd reason of each session, from the ledger's events."""
    out = {}
    for f in sorted(paths.ledger_dir().glob("events-*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if ev.get("event") == "session_end" and ev.get("session_id") and ev.get("reason"):
                out[ev["session_id"]] = ev["reason"]
    return out


def _quiet_since(stats: transcript.SessionStats, path: Path) -> datetime | None:
    last = transcript.parse_ts(stats.last_ts)
    try:
        mtime = datetime.fromtimestamp(os.path.getmtime(path), timezone.utc)
    except OSError:
        return last
    return max(last, mtime) if last else mtime


def _merge(old: dict, new: dict) -> dict:
    """The rewritten SR of ``update``: the new numbers, the old summary when it was written by hand, every id."""
    if old.get("summary") and old.get("summary") != old.get("title"):
        new["summary"] = old["summary"]
    for k in ("actions", "items", "ddrs"):
        ids = list(dict.fromkeys((old.get(k) or []) + (new.get(k) or [])))
        if ids:
            new[k] = sorted(ids) if k != "items" else ids
    for k in provenance.FIELDS:   # where it ran, as recorded (the session's own environment, the owner's hand) wins
        if old.get(k) and k in new:
            new[k] = old[k]
        elif old.get(k):
            new = _put_after(new, k, old[k])
    return new


def _put_after(rec: dict, key: str, value) -> dict:
    """``rec`` with ``key`` set, placed with the other provenance fields (after ``tool``)."""
    out: dict = {}
    for k, v in rec.items():
        out[k] = v
        if k == "tool" and key not in rec:
            out[key] = value
    out.setdefault(key, value)
    return out


class Report(dict):
    """The counts per month, and ``late``: the git lookups that did not end in time."""

    def __init__(self, counts: dict[str, Counter], late: list[str]) -> None:
        super().__init__(counts)
        self.late = late


def run(root: Path, since: str = "", until: str = "", quiet_hours: float = QUIET_HOURS, subagents: bool = True,
        ledger: bool = True, update: bool = False, dry_run: bool = False,
        now: datetime | None = None) -> Report:
    """Backfill; the counts per month (of the SR's start, of the AR's time): sr, sr-kept, sr-live, sr-stale,
    sr-updated, sr-late, ar-<kind>, ar-known, ar-unpublished, ar-late."""
    now = now or datetime.now(timezone.utc)
    b = _Backfill(root, update=update, dry_run=dry_run, now=now)
    sessions, stats_of = _sessions(main_transcripts(since, until), subagents)
    # ARs: the ledger first (live capture, richer), then each transcript and its subagents
    found_ars = [_ledger_ars(sessions, since, until)] if ledger else []
    b.publish(found_ars, sessions, subagents)
    for ars in found_ars:
        b.add(ars)
    # SRs
    ddrs_by, reasons = _ddrs_by(b.recs), _end_reasons()
    for sid, path in sessions.items():
        main = stats_of[sid][0]
        quiet = _quiet_since(main, path)
        if quiet and (now - quiet).total_seconds() < quiet_hours * 3600:
            b.report[(main.first_ts or "")[:7]]["sr-live"] += 1
            continue
        long_quiet = bool(quiet) and (now - quiet).days >= LATE_DAYS
        if long_quiet:
            b.late_sessions.discard(sid)
            if b.joined(sid, main):
                continue
        b.session(sid, path, stats_of[sid], ddrs_by.get(sid), reasons.get(sid, ""))
    return Report(b.report, list(dict.fromkeys(b.late)))


def _sessions(found: list[tuple[str, Path]], subagents: bool) -> tuple[dict[str, Path], dict[str, tuple]]:
    """{session id: its transcript} and {session id: (its stats, its subagents' stats, their count)}."""
    sessions, stats_of = {}, {}
    for _, path in found:
        if subagents:
            main, subs, n_subs = transcript.session_stats(path)
        else:
            main, subs, n_subs = transcript.SessionStats(), None, 0
            main.feed_file(path)
        sid = main.session_id or path.stem
        sessions[sid] = path
        stats_of[sid] = (main, subs, n_subs)
    return sessions, stats_of


def _ledger_ars(sessions: dict[str, Path], since: str, until: str) -> list[dict]:
    """The local ledger's ARs of the sessions found, or made in [since, until)."""
    return [a for a in records.ledger_records("ar") if a.get("session", {}).get("id") in sessions
            or ((not since or a.get("at", "") >= since) and (not until or a.get("at", "") < until))]


def _commit_shas(groups) -> set[str]:
    return {a["sha"] for ars in groups for a in ars if a["kind"] == "commit" and a.get("sha")}


def _ddrs_by(recs: dict) -> dict[str, list[str]]:
    """{session id: the DDRs it asked or that link it}: the ledger's, then the records'."""
    ddrs_by: dict[str, list[str]] = defaultdict(list)
    for d in records.ledger_records("ddr"):
        ddrs_by[(d.get("asked") or {}).get("by", "")].append(d["id"])
    for _, d in recs["ddr"]:
        for owner in ((d.get("asked") or {}).get("by"), (d.get("links") or {}).get("session")):
            if owner:
                ddrs_by[owner].append(d["id"])
    return ddrs_by


class _Backfill:
    """One run's state: the records already there (the ARs by id and by what they are, each session's ARs, the SRs),
    the repos whose actions are kept, and the report."""

    def __init__(self, root: Path, update: bool, dry_run: bool, now: datetime) -> None:
        self.root, self.update, self.dry_run, self.now = root, update, dry_run, now
        self.report: dict[str, Counter] = defaultdict(Counter)
        refused: list[records.Bad] = []
        self.recs = recs = records.load(root, refused)
        self.have_ids = {a["id"] for _, a in recs["ar"]} | records.ar_ids(root)   # a newer brain's lines included
        self.refused_files = {b.where for b in refused}
        self.have_fp = {fp for _, a in recs["ar"] if (fp := _fingerprint(a))}
        self.by_session: dict[str, list[dict]] = defaultdict(list)
        for _, a in recs["ar"]:
            self.by_session[a["session"]["id"]].append(a)
        self.srs = {sr.get("session_id"): (f, sr) for f, sr in recs["sr"]}
        self.published: set[str] = set()
        self.unnamed = False   # a known repo whose name did not come in time: no AR can be called unpublished
        self.by_files: set[str] = set()   # the names of such repos, as their own files say them
        self.as_is: dict[str, str] = {}   # the commits that go to the records without their items, and why
        self.late: list[str] = []
        self.late_sessions: set[str] = set()
        self.fresh: dict[str, list[dict]] = defaultdict(list)   # session -> the ARs this run writes

    def publish(self, found_ars: list[list[dict]], sessions: dict[str, Path], subagents: bool) -> None:
        """Each session's transcript ARs (and its subagents') into ``found_ars``, the commits read against the known
        repos' history; then the published repos: a registered one, or one with a pull request (a scratch or test
        repo's commits are left out). The sessions with an action git was too slow to confirm are noted."""
        with actions.waiting(each=actions.REPLAY_S):
            repos = known_repos(self.root)
            history = actions.History(repos, recorded=_commit_shas([*self.by_session.values(), *found_ars]))
            for sid, path in sessions.items():
                known_late = len(history.late)
                ars = actions.from_transcript(path, history=history)
                if subagents:
                    for f in transcript.subagent_files(path):
                        ars += actions.from_transcript(f, agent=transcript.agent_type(f), history=history)
                found_ars.append(ars)
                if len(history.late) > known_late:
                    self.late_sessions.add(sid)
            named: dict[str, list[Path]] = defaultdict(list)
            for r in repos:
                try:
                    named[history.name(r)].append(r)
                except actions.GitTimeout as exc:
                    self.unnamed = True
                    self.late.append(str(exc))
                    self.by_files.add(actions.name_in_files(r))
            self.published |= set(named)
            self._complete(found_ars, named, history)
        for late in history.late:
            self.report[late.at[:7]]["ar-late"] += 1
            self.late.append(late.why)
        candidates = [a for ars in [*self.by_session.values(), *found_ars] for a in ars]
        self.published |= {a["repo"] for a in candidates if a["kind"] == "pr" and a.get("repo")}

    def _complete(self, found_ars: list[list[dict]], named: dict[str, list[Path]], history: actions.History) -> None:
        """The commits the hook recorded without items, not in the records yet, completed in place from their repo: a
        known one (``named``), else one a command of the transcripts ran in. One git is still too slow for, or whose
        repo may be the one it did not name in time, is left to a later run; an old one is looked up twice, then kept
        as it is, since a repo that never answers would hold it for good."""
        bare = [(ars, a) for ars in found_ars for a in ars if a["kind"] == "commit" and a.get("source") == "hook"
                and a.get("sha") and not a.get("items") and a["id"] not in self.have_ids and a.get("repo")]
        tops, sure = history.tops() if bare else ([], True)
        sure = sure and not self.unnamed
        for top in tops:
            try:
                named[history.name(top)].append(top)
            except actions.GitTimeout:
                sure = False
        for ars, a in bare:
            i, old = ars.index(a), self._long_ago(a)
            try:
                try:
                    ars[i:i + 1] = actions.completed(a, named.get(a["repo"], []), sure)
                except actions.GitTimeout:
                    if not old:
                        raise
                    ars[i:i + 1] = actions.completed(a, named.get(a["repo"], []), sure)
            except actions.GitTimeout as exc:
                if old:
                    self.as_is[a["id"]] = str(exc)
                    continue
                del ars[i]
                history.late.append(actions.Late(a["at"], "commit", str(exc)))
                self.late_sessions.add(a["session"]["id"])

    def add(self, ars: list[dict]) -> None:
        """The ARs not recorded yet, of published repos, written (counted only, in a dry run)."""
        fresh = []
        for a in sorted(ars, key=lambda r: (r["at"], r["id"])):
            skip = self._skip(a)
            if skip:
                self.report[a["at"][:7]][skip] += 1
                if skip == "ar-late":
                    self.late_sessions.add(a["session"]["id"])
                continue
            fresh.append(a)
            self.have_ids.add(a["id"])
            if fp := _fingerprint(a):
                self.have_fp.add(fp)
        written = ([records.validate("ar", a) for a in fresh] if self.dry_run
                   else records.append_ars(self.root, fresh, set()))
        for a in written:
            self.report[a["at"][:7]][f"ar-{a['kind']}"] += 1
            if a["id"] in self.as_is:
                self.late.insert(0, f"{self.as_is[a['id']]} ({'would be ' * self.dry_run}recorded without its items: "
                                    f"over {LATE_DAYS} days old)")   # first: the report shows LATE_SHOWN of them
            self.by_session[a["session"]["id"]].append(a)
            self.fresh[a["session"]["id"]].append(a)

    def joined(self, sid: str, main: transcript.SessionStats) -> bool:
        """The actions this run found for a session whose SR stands, and their items, added to it: it was closed while
        git was too slow for them. False when there is none."""
        f, sr = self.srs.get(sid) or (None, {})
        ars = [a for a in self.fresh.get(sid, []) if a["id"] not in (sr.get("actions") or [])]
        if f is None or not ars or (self.update and (sr.get("end") or "") < main.last_ts):   # rewritten whole
            return False
        items = [i for a in ars for i in a.get("items", []) if _ITEM_RE.match(i)]
        more = {"actions": [a["id"] for a in ars], **({"items": items} if items else {})}
        self._write_sr({**sr, **more}, (f, sr))   # _merge keeps every id the SR had
        self.report[(main.first_ts or "")[:7]]["sr-updated"] += 1
        return True

    def _long_ago(self, a: dict) -> bool:
        at = transcript.parse_ts(a["at"])
        return bool(at) and (self.now - at).days >= LATE_DAYS

    def _skip(self, a: dict) -> str:
        """Why an AR is not written ('' when it is): one already recorded, or an unpublished repo's (left to a later run
        while a known repo's name did not come in time: it may be that one, and after LATE_DAYS its files say it)."""
        fp = _fingerprint(a)
        if a["id"] in self.have_ids or (fp and fp in self.have_fp):
            return "ar-known"
        if a.get("repo") and a["repo"] not in self.published and not (
                a["repo"] in self.by_files and self._long_ago(a)):
            return "ar-late" if self.unnamed else "ar-unpublished"
        return ""

    def session(self, sid: str, path: Path, stats: tuple, ddrs: list[str] | None, end_reason: str) -> None:
        """A quiet session's SR: written when new, rewritten when ``update`` and its transcript grew, else kept; left
        to a later run when an action of its waits for one."""
        main = stats[0]
        month = (main.first_ts or "")[:7]
        old = self.srs.get(sid)
        stale = old is not None and (old[1].get("end") or "") < main.last_ts
        if old and not (self.update and stale):
            self.report[month]["sr-stale" if stale else "sr-kept"] += 1
            return
        if sid in self.late_sessions:
            self.report[month]["sr-late"] += 1
            return
        sr = self._record(sid, path, stats, ddrs, end_reason)
        if not old and records.record_path(self.root, "sr", sr) in self.refused_files:
            self.report[month]["sr-refused"] += 1      # a newer brain's SR, or an unreadable one: never replaced
            return
        self._write_sr(sr, old)
        self.report[month]["sr-updated" if old else "sr"] += 1

    def _record(self, sid: str, path: Path, stats: tuple, ddrs: list[str] | None, end_reason: str) -> dict:
        """A session's SR, closed, with its ARs, the items they touched, its DDRs and where it ran."""
        main, subs, n_subs = stats
        ars = self.by_session.get(sid, [])
        items = [i for a in ars for i in a.get("items", []) if _ITEM_RE.match(i)]
        model = main.models.most_common(1)[0][0] if main.models else ""
        return main.record(path, status="closed", extra_items=items, actions=[a["id"] for a in ars],
                           ddrs=ddrs, subagents=subs, subagent_count=n_subs, end_reason=end_reason,
                           provenance=provenance.for_session(model, main.first_ts[:10], self.root, session_id=sid))

    def _write_sr(self, sr: dict, old: tuple | None) -> None:
        carry: frozenset[str] = frozenset()
        if old:
            sr, carry = records.keep_unknown("sr", old[1], _merge(old[1], sr))
        sr = records.validate("sr", sr, carry)
        if not self.dry_run:
            if old and records.record_path(self.root, "sr", sr) != old[0]:
                old[0].unlink()
            records.write(self.root, "sr", sr, replace=bool(old))


def _written(c: Counter) -> dict[str, int]:
    return {k[3:]: n for k, n in sorted(c.items()) if k.startswith("ar-")
            and k not in ("ar-known", "ar-unpublished", "ar-late")}


def _left(c: Counter) -> str:
    """What a run left to the next one because git was too slow: "2 action(s) and 1 session(s)", '' when nothing."""
    return " and ".join(f"{c[k]} {what}" for k, what in (("ar-late", "action(s)"), ("sr-late", "session(s)")) if c[k])


def format_report(report: dict[str, Counter], dry_run: bool = False) -> str:
    lines = []
    total: Counter = Counter()
    for month in sorted(report):
        c = report[month]
        total.update(c)
        kinds = ", ".join(f"{k} {n}" for k, n in _written(c).items())
        lines.append(f"{month}: {c['sr']} SR written, {c['sr-updated']} updated, {c['sr-kept']} kept, "
                     f"{c['sr-stale']} stale, {c['sr-live']} live; {sum(_written(c).values())} AR written"
                     + (f" ({kinds})" if kinds else "") + f", {c['ar-known']} already recorded"
                     + (f", {c['ar-unpublished']} of unpublished repos left out" if c["ar-unpublished"] else "")
                     + (f", {_left(c)} left to the next run" if _left(c) else ""))
    n_ar = sum(_written(total).values())
    lines.append(("dry run: would write " if dry_run else "backfill: ")
                 + f"{total['sr'] + total['sr-updated']} SR, {n_ar} AR"
                 + (f"; {total['sr-stale']} SR older than their transcript (--update rewrites them)"
                    if total["sr-stale"] else ""))
    late = getattr(report, "late", [])
    if _left(total) or late:
        lines.append(f"git too slow: {_left(total) or 'nothing'} left to the next run (run it again): "
                     + "; ".join(late[:LATE_SHOWN]) + (f"; and {len(late) - LATE_SHOWN} more"
                                                       if len(late) > LATE_SHOWN else ""))
    return "\n".join(lines)
