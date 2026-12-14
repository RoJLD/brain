"""Children stalled mid-lot (wi-brain-child-stalled-alert): a child session whose process stopped with its work
unfinished, reported to its coordinator instead of being found the next morning. Standard library only, read-only,
zero token, no network.

Seen twice (a child stopped overnight with its PR open; lots stalled a day and more on a remote host with their
commits unpushed, its temporary folder full): the coordinator learns of a child only from its reports, and a child
whose process died, or whose turn ended on a usage refusal, sends none.

A child is **stalled** when all of these hold:

  - it has a parent in the session tree (brain.sessions: the app's ``spawnedFrom``, the ledger's SessionStart, the
    briefs) and is not archived: the app's flag where its files are on this machine; elsewhere (a remote host, which
    the app drives from another machine) its SessionEnd in the ledger, which the archive leaves when
    it stops the process (a crash, a kill or a hung process leaves none), as brain.sessions.alive reads it;
  - it has been silent CHILD_HOURS or more (its transcript's last write, else the app's last activity, else its
    SessionStart) and at most CHILD_DAYS (past that, the app's auto-archive and ``brain tidy`` are the net);
  - it waits on no one the owner's queue already shows: its turn did not end on a question (``asking``), nor on a
    wrap-up marked blocked (its report's ``blocked``);
  - it holds unfinished work: its folder (the app's worktree, else the folder its transcript last ran in, else its
    SessionStart's) has modified or untracked files, or commits on no remote branch (``git rev-list HEAD --not
    --remotes``: never pushed), or it has a PR the app (or its last report) saw OPEN.

How it stopped, read from its transcript's tail (brain.cockpit): ``stale`` (silent mid-turn: a dead or hung
process), ``error`` (its turn ended on a ``<synthetic>`` message: an API error or a usage refusal, which the cockpit
reads as idle), ``unknown`` (no transcript on this machine), all at level warn; ``idle`` (its turn ended cleanly: it waits on a message, its coordinator's merge or
answer) at info. Nothing here writes the desktop app's files, nor resumes a session: the coordinator decides.

Read by ``brain alerts`` (the ``child`` source, key ``child:<id>``, carried by the brain's own project, as the master
watch is; a project's ``levels: {child: ...}``; probed, never with ``--quick``) and by the coordinator's ``brain
resume`` (its children that stalled, in the last section).
"""

from __future__ import annotations

import subprocess
import time
from datetime import timezone
from pathlib import Path

from . import paths, sessions

CHILD_HOURS = 3.0     # silent this long with unfinished work: stalled (a lot's turn rarely runs an hour in silence)
CHILD_DAYS = 7.0      # silent longer: left to the app's auto_archive_inactive_days (7) and brain tidy
GIT_TIMEOUT = 10.0    # seconds one git call in a child's folder may take
STOPPED = ("stale", "error", "unknown")   # how a child stopped, at warn; ``idle`` is info
OPEN = "OPEN"


def _git(folder: Path, *args: str) -> str | None:
    """git's stdout in ``folder``, None when git is missing, slow or fails (never a lock: --no-optional-locks)."""
    try:
        r = subprocess.run(["git", "--no-optional-locks", "-c", "core.quotePath=false", "-C", str(folder), *args],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=GIT_TIMEOUT,
                           stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, ValueError, subprocess.SubprocessError):   # ValueError: a path holding a NUL
        return None
    return r.stdout if r.returncode == 0 else None


def _count(text: str | None) -> int:
    try:
        return int((text or "0").strip() or 0)
    except ValueError:
        return 0


def git_work(folder: str) -> dict:
    """{dirty, unpushed} in ``folder`` (counts), {} when it is gone, not a git work tree or a main checkout (whose
    files the ``checkout`` alert names: a child works in a worktree), {error} when git cannot read it. ``unpushed``:
    the commits of HEAD on no remote-tracking branch (pushed nowhere), 0 in a repo with no remote at all."""
    p = Path(folder) if folder else None
    if p is None or not p.is_dir():
        return {}
    dirs = (_git(p, "rev-parse", "--is-inside-work-tree", "--git-dir", "--git-common-dir") or "").split()
    if len(dirs) != 3 or dirs[0] != "true" or (p / dirs[1]).resolve() == (p / dirs[2]).resolve():
        return {}
    from . import alerts
    lines, why = alerts._porcelain(p)   # the main checkouts' reading: renames, nested worktrees left out
    if lines is None:
        return {"error": why}
    remotes = (_git(p, "remote") or "").split()
    ahead = _git(p, "rev-list", "--count", "HEAD", "--not", "--remotes") if remotes else None
    return {"dirty": len(lines), "unpushed": _count(ahead)}


def _mtime(f: Path | None) -> float:
    try:
        return f.stat().st_mtime if f else 0.0
    except OSError:
        return 0.0


def transcripts() -> dict[str, Path]:
    """{session: its main transcript} under Claude Code's projects folder: one listing for every child; a file gone
    between the listing and its stat is skipped, the newest copy of a session wins (as paths.find_transcript)."""
    try:
        files = list(paths.projects_dir().glob("*/*.jsonl"))
    except OSError:
        return {}
    out: dict[str, tuple[float, Path]] = {}
    for f in files:
        t = _mtime(f)
        if t and t >= out.get(f.stem, (0.0, f))[0]:
            out[f.stem] = (t, f)
    return {sid: f for sid, (_, f) in out.items()}


def _synthetic(records: list[dict]) -> bool:
    """The last assistant record is the client's own (``<synthetic>``): an API error or a usage refusal."""
    for r in reversed(records):
        if r.get("type") == "assistant":
            return (r.get("message") or {}).get("model") == "<synthetic>"
    return False


def how_stopped(f: Path | None, records: list[dict]) -> str:
    """stale, error, unknown, idle or asking (see the module's docstring); ``records``: the tail of ``f``. A
    ``<synthetic>`` last message is an error whether its stop reason ends the turn or not (``stop_sequence``)."""
    from . import cockpit
    if f is None:
        return "unknown"
    turn = cockpit.turn(records)
    if turn == "asking":
        return "asking"
    if _synthetic(records):
        return "error"
    return "stale" if turn == "active" else "idle"


def _silent_since(node: dict, f: Path | None) -> float:
    """When the child was last heard of (seconds): its transcript's last write, the app's last activity, its start."""
    from . import transcript
    active = node.get("active")   # the app's, in milliseconds; a value of another type is not a date
    active = float(active) / 1000 if isinstance(active, (int, float)) and not isinstance(active, bool) else 0.0
    started = transcript.parse_ts(str(node.get("started") or "")) if node.get("started") else None
    if started is not None and started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    return max(_mtime(f), active, started.timestamp() if started else 0.0)


def _open_prs(prs, key_repo: str, key_num: str) -> list[str]:
    return [f"{p.get(key_repo) or '?'}#{p.get(key_num)}" for p in prs or []
            if isinstance(p, dict) and str(p.get("state") or "").upper() == OPEN and p.get(key_num)]


def _prs(node: dict, report: dict) -> tuple[list[str], str]:
    """(the PRs seen OPEN as ``repo#n``, the app's worktree or cwd): the app's own file first, else the last report."""
    work = sessions.app_work(node.get("host_id") or "") if node.get("host_id") else None
    if not work:
        return _open_prs(report.get("prs"), "repo", "number"), ""
    prs = [f"{repo}#{num}" for repo, num, state in work["prs"] if state == OPEN and num]
    folder = next((d for d in reversed(work["folders"]) if d), "")
    return prs or _open_prs(report.get("prs"), "repo", "number"), folder


def _candidate(node: dict, ends: dict[str, str], parents: set[str] | None) -> bool:
    """A child (of one of ``parents`` when given), not archived (the app's flag; elsewhere its SessionEnd)."""
    pk = node.get("parent_key")
    return bool(pk) and (parents is None or pk in parents) and sessions.alive(node, ends)


def _row(tree: sessions.Tree, key: str, f: Path | None, silent: float) -> dict | None:
    """The stalled child's row, None when it waits on the owner or holds no unfinished work."""
    from . import cockpit
    node = tree.nodes[key]
    sid = node.get("session") or ""
    records = cockpit.tail(f) if f else []
    how = how_stopped(f, records)
    report = sessions.read_report(sid) if sid else {}
    if how == "asking" or (how == "idle" and report.get("blocked")):
        return None   # it waits on the owner: brain queue shows it
    prs, folder = _prs(node, report)
    folder = folder or str(cockpit.meta(records).get("folder") or node.get("cwd") or "")
    work = git_work(folder)
    if not (work.get("dirty") or work.get("unpushed") or prs):
        return None
    return {**_who(tree, key), "how": how, "silent_h": round(silent / 3600, 1), "folder": folder,
            "dirty": work.get("dirty", 0), "unpushed": work.get("unpushed", 0), "prs": prs,
            **({"error": work["error"]} if work.get("error") else {})}


def _who(tree: sessions.Tree, key: str) -> dict:
    """The child's ids and name, its parent's key, name and whether it is archived."""
    node = tree.nodes[key]
    parent = tree.nodes.get(node["parent_key"]) or {}
    return {"key": key, "host_id": node.get("host_id") or "", "session": node.get("session") or "",
            "name": str(node.get("name") or node.get("title") or ""), "parent_key": node["parent_key"],
            "parent": tree.parent_name(key), "parent_state": "archived" if parent.get("archived") else ""}


def stalled(tree: sessions.Tree | None = None, now: float | None = None, hours: float = CHILD_HOURS,
            files: dict[str, Path] | None = None, parents: set[str] | None = None) -> list[dict]:
    """The stalled children (of ``parents``, ids of their parents' keys, when given), the longest silent first:
    [{key, host_id, session, name, parent_key, parent, parent_state, how, silent_h, folder, dirty, unpushed, prs,
    error?}]. ``tree``: brain.sessions.load(now) when None (the briefs included: on a remote host they alone name a
    child's parent). The git calls run only for a child past the silence and waiting on no one."""
    now = time.time() if now is None else now
    tree = sessions.load(now) if tree is None else tree
    files = transcripts() if files is None else files
    out = []
    for key, node in tree.nodes.items():
        if not _candidate(node, tree.ends, parents):
            continue
        f = files.get(node.get("session") or "")
        silent = now - _silent_since(node, f)
        if hours * 3600 <= silent <= CHILD_DAYS * 86400:
            row = _row(tree, key, f, silent)
            out += [row] if row else []
    return sorted(out, key=lambda r: -r["silent_h"])


def safe_stalled(where: str, parents: set[str] | None = None) -> list[dict]:
    """:func:`stalled`, [] on any failure, logged (brain.capture): a probe never breaks brain status, brain alerts,
    the cockpit or brain resume."""
    try:
        return stalled(parents=parents)
    except Exception as exc:  # noqa: BLE001 - a read-only probe must not take its readers down
        from .capture import _log_error
        _log_error(f"childwatch-{where}", exc)
        return []


HOW = {"stale": "stopped mid-turn (a dead or hung process)", "error": "its turn ended on an API error or a usage "
       "refusal", "unknown": "no transcript on this machine",
       "idle": "its turn ended: it waits on a message"}


def level(row: dict) -> str:
    return "warn" if row["how"] in STOPPED else "info"


def work_text(row: dict) -> str:
    parts = ([f"{row['unpushed']} commit(s) pushed nowhere"] if row["unpushed"] else []) \
        + ([f"{row['dirty']} modified or untracked file(s)"] if row["dirty"] else []) \
        + ([f"PR {', '.join(row['prs'])} open"] if row["prs"] else [])
    return ", ".join(parts) + (f" in {row['folder']}" if row["folder"] and (row["unpushed"] or row["dirty"]) else "")


def describe(row: dict) -> str:
    """One line: who, whose child, how long silent, how it stopped, what it holds, what to do."""
    who = row["host_id"] or row["session"]
    name = f"{row['name']} ({sessions.short(who)})" if row["name"] else who
    parent = row["parent"] + (" (archived: tell its successor)" if row["parent_state"] else "")
    return (f"child {name} of {parent} silent {row['silent_h']:g} h, {HOW.get(row['how'], row['how'])}: "
            f"{work_text(row)}: resume it (a message to {who}) or take its work over; brain sessions show {who}")


def resume_line(me: dict) -> str:
    """The coordinator's line in ``brain resume``: its own children that stalled (a predecessor's children, after a
    hand-over, are in ``brain alerts``), '' when none or on any failure."""
    ids = {i for i in (me.get("host_id"), me.get("session")) if i}
    mine = safe_stalled("resume", parents=ids) if ids else []
    if not mine:
        return ""
    return f"Stalled children ({len(mine)}): " + "; ".join(describe(r) for r in mine) + "."
