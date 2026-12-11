"""The night queue's merge gate (brain.nightqueue, wi-brain-night-queue-v1), at zero token: for each PR a lot's
result names, whether it is the lot's own (its worktree's branch and head commit), whether the lot merged it itself
(flagged, with its one-way-door check), whether the night holds it for the morning (a repo outside ``night.repos``,
unfinished, a draft or not open, a file list gh may have cut, a one-way door, merges off, another PR open in the ship
queue), and else ``brain ship`` queues it and ``brain ship --run`` merges it under its own gate (the standing merge
authorization's conditions). docs/night.md, « The merge gate »."""

from __future__ import annotations

import fnmatch
import re
import sys
from pathlib import Path

from .nightqueue import LotRun, Result, Runner, _json_result, default_runner

# A one-way door (the standing ADR's list, as files and words a PR shows): held for the owner's word in the morning
ONE_WAY_GLOBS = ("*contracts.lock/*", "*schemas/*", "*.schema.json", "LICENSE*", "*/LICENSE*", "NOTICE*", "*/NOTICE*",
                 "*pyproject.toml", "*migrations.py")
VERSION_TITLE = re.compile(r"^\s*(release|version|bump|pin|tag)\b|\bv?\d+\.\d+\.\d+\b", re.I)
VERSION_BRANCH = re.compile(r"(^|/)(release|version|bump|pin|tag)[-/]", re.I)
DOOR_BODY = re.compile(r"^\s*(Contract:|One-way door:)", re.I | re.M)
FILES_CUT = 100   # gh pr view --json files gives 100 files at most: a list that long may hide a one-way door
OPEN_SHIP = ("queued", "running")   # a ship queue entry's status the merger would take (brain.ship.OPEN_STATES)

def one_way(info: dict, lot_says: bool, extra: list[str] = ()) -> list[str]:
    """Why a PR is a one-way door, held for the owner's word ([] when it is not): the lot's own word, its files (a
    contract lock, a schema, a licence, pyproject, migrations; ``night.hold``), a version, tag or pin PR (its title
    or branch), a ``Contract:`` or ``One-way door:`` line in its body."""
    hit = _door_files(info, (*ONE_WAY_GLOBS, *extra))
    version = VERSION_TITLE.search(str(info.get("title") or "")) or \
        VERSION_BRANCH.search(str(info.get("headRefName") or ""))
    why = [("the lot says it touches a one-way door", lot_says),
           ("it touches " + ", ".join(hit[:5]) + (f" and {len(hit) - 5} more" if len(hit) > 5 else ""), bool(hit)),
           ("a version, tag or pin PR (its title or branch)", bool(version)),
           ("its body declares a contract or a one-way door", bool(DOOR_BODY.search(str(info.get("body") or ""))))]
    return [text for text, holds in why if holds]


def _door_files(info: dict, globs: tuple) -> list[str]:
    files = [str(f.get("path") or "") for f in info.get("files") or [] if isinstance(f, dict)]
    return sorted({f for f in files if any(fnmatch.fnmatch(f, g) for g in globs)})


def brain_argv(*args: str) -> list[str]:
    return [sys.executable, "-m", "brain", *args]


def gate_pr(pr: dict, lot: dict, run: LotRun, st: dict, runner: Runner = default_runner) -> dict:
    """The night's merge gate for one PR: {repo, number, head, state (merged, held, failed), why; lot_merged and
    doors for a PR the lot merged itself}. Only a PR the lot made (its worktree's branch and head commit) is gated;
    a PR the lot merged itself, against its brief, is flagged with its one-way-door check (a door stops the night)."""
    out = {"repo": pr["repo"], "number": pr["number"], "state": "held", "why": ""}
    info, why = _pr_info(pr, lot, runner)
    out["head"] = str(info.get("headRefOid") or "")
    why = why or _not_the_lots(info, lot, runner)
    if not why and info.get("state") == "MERGED":
        doors = one_way(info, run.one_way_door, st.get("hold") or [])
        out.update(state="merged", lot_merged=True, doors=doors,
                   why="merged by the lot itself, against its brief" + (
                       ": a one-way door merged without the owner's word: " + "; ".join(doors) if doors else
                       " (no one-way door found)"))
        return out
    why = why or _not_mergeable(info, run, st)
    if why:
        out["why"] = why
    elif not st["merge"]:
        out["why"] = "night.merge is off: held for the morning"
    else:
        out["state"], out["why"] = _ship(pr, lot, st, runner)
    return out


def _not_the_lots(info: dict, lot: dict, runner: Runner) -> str:
    """Why a PR the lot's result names is not the lot's ('' when it is): its branch must be the branch the lot's
    worktree is on, and its head commit one the worktree holds."""
    cwd = Path(lot["cwd"])
    b = runner(["git", "-C", str(cwd), "rev-parse", "--abbrev-ref", "HEAD"], cwd, 60)
    branch = b.out.strip() if b.rc == 0 else ""
    head = str(info.get("headRefOid") or "")
    if not branch or branch == "HEAD" or branch != info.get("headRefName"):
        return (f"not the lot's: its branch {info.get('headRefName')!r} is not the branch of the lot's worktree "
                f"({branch or 'unreadable'})")
    c = runner(["git", "-C", str(cwd), "cat-file", "-e", f"{head}^{{commit}}"], cwd, 60) if head else None
    if c is None or c.rc != 0:
        return f"not the lot's: its head {head[:8] or '?'} is not in the lot's worktree"
    return ""


def _not_mergeable(info: dict, run: LotRun, st: dict) -> str:
    """Why the night holds a PR whatever night.merge says ('' when it does not): a repo the night may not merge in
    (night.repos: the standing authorization's), unfinished (a checkpointed lot, a draft, not open), a file list gh
    may have cut, a one-way door."""
    doors = one_way(info, run.one_way_door, st.get("hold") or [])
    files = info.get("files") or []
    repo = str(info.get("repo") or "")
    for why, holds in ((f"{repo or 'its repo'} is not one the night may merge in (night.repos)",
                        repo not in (st.get("repos") or [])),
                       ("its lot stopped checkpointed: unfinished work", run.state == "checkpoint"),
                       ("a draft", info.get("isDraft") is True),
                       (f"not open ({info.get('state')})", info.get("state") != "OPEN"),
                       (f"{len(files)} files: gh may have cut the list, the one-way door check cannot be trusted",
                        len(files) >= FILES_CUT),
                       ("a one-way door, the owner's word: " + "; ".join(doors), bool(doors))):
        if holds:
            return why
    return ""


def _pr_info(pr: dict, lot: dict, runner: Runner) -> tuple[dict, str]:
    """(gh pr view's JSON, '') or ({}, why it could not be read)."""
    v = runner(["gh", "pr", "view", str(pr["number"]), "--repo", pr["repo"], "--json",
                "number,title,headRefName,headRefOid,body,files,state,isDraft"], Path(lot["cwd"]), 120)
    info = _json_result(v.out) if v.rc == 0 else {}
    if info:
        info["repo"] = pr["repo"]
    return (info, "") if info else ({}, f"gh pr view could not read it: {v.err.strip()[-200:] or 'exit ' + str(v.rc)}")


def _ship(pr: dict, lot: dict, st: dict, runner: Runner) -> tuple[str, str]:
    """The PR queued with brain ship and the merger run: (merged, held or failed, why). The merger takes every open
    entry of the machine's ship queue, so the night runs it only when that queue holds no other PR: one the night
    never gated is never merged by it."""
    cwd = Path(lot["cwd"])
    others = _ship_others(pr, runner, cwd)
    if others:
        return "held", f"the ship queue holds other PRs ({others}): the night merges only its own"
    q = runner(brain_argv("ship", str(pr["number"]), "--repo-dir", lot["cwd"], "--slug", pr["repo"], "--json"), cwd, 300)
    if q.rc != 0:
        return "held", f"brain ship could not queue it: {q.err.strip()[-200:] or q.out.strip()[-200:]}"
    r = runner(brain_argv("ship", "--run", "--json"), cwd, st["lot_timeout_minutes"] * 60.0)
    if r.timed_out:
        return "failed", f"brain ship --run passed its bound of {st['lot_timeout_minutes']} min"
    return _ship_outcome(_json_result(r.out), pr, r)


def _ship_others(pr: dict, runner: Runner, cwd: Path) -> str:
    """The ship queue's open entries other than ``pr``, as text ('' when there are none); its own text when the
    queue cannot be read (the night then holds the PR)."""
    r = runner(brain_argv("ship", "--list", "--json"), cwd, 120)
    rows = _json_result(r.out).get("entries") if r.rc == 0 else None
    if not isinstance(rows, list):
        return "brain ship --list could not be read"
    mine = (pr["repo"], pr["number"])
    return ", ".join(f"{e.get('repo')}#{e.get('pr')}" for e in rows if isinstance(e, dict)
                     and e.get("status") in OPEN_SHIP and (e.get("repo"), e.get("pr")) != mine)


def _ship_outcome(rep: dict, pr: dict, r: Result) -> tuple[str, str]:
    """The night's verdict from brain ship --run's report: merged; held only when its gate refused the PR (or a red
    base keeps it waiting); every other end (failed, culprit, stopped, an error, no report) a failure."""
    status, reason = _entry(rep.get("done"), pr, "status"), "-"
    reason = _entry(rep.get("done"), pr, "reason") or reason
    if _entry(rep.get("waiting"), pr, "pr") and not status:
        status = "waiting"
    verdicts = {"merged": ("merged", "merged by brain ship under the standing authorization"),
                "refused": ("held", f"the merge gate refused it: {reason}"),
                "waiting": ("held", "its base's last full suite was red: it waits in the ship queue")}
    if status in verdicts:
        return verdicts[status]
    if status:
        return "failed", f"the merger {status}: {reason}"
    why = rep.get("stopped") or rep.get("error") or r.err.strip()[-200:] or f"exit {r.rc}, no report"
    return "failed", f"brain ship --run did not merge it: {why}"


def _entry(rows, pr: dict, key: str):
    """``key`` of the row of ``rows`` (a ship report's done or waiting) that is ``pr``; None when none is."""
    row = next((x for x in rows or [] if isinstance(x, dict) and x.get("repo") == pr["repo"]
                and x.get("pr") == pr["number"]), None)
    return row.get(key) if row else None
