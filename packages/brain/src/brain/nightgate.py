"""The night queue's merge gate (brain.nightqueue, wi-brain-night-queue-v1), at zero token: for each PR a lot's
result names, first whether it is merged already (the lot merged it itself when its head commit is in the lot's
worktree: flagged, with its one-way-door check), then whether it is the lot's own (its worktree's repo and the branch it
was on when the lot started, a commit made on that branch since), whether the night holds it for the morning (a repo outside
``night.repos``, unfinished, a draft or not open, a file list gh may have cut, a one-way door, merges off, no merger
declared or not this machine), and else that PR alone is merged: ``brain merge-ready`` (the standing merge
authorization's conditions), then ``gh pr merge --match-head-commit``, never ``brain ship --run`` (which takes the whole
queue and the ship requests). Every command runs from <BRAIN_HOME>, never from the lot's folder, whose files are the
lot's. docs/night.md, « The merge gate »."""

from __future__ import annotations

import fnmatch
import json
import os
import re
import sys
from pathlib import Path

from . import paths
from .nightqueue import MERGED_ELSEWHERE, LotRun, Runner, _clean, _json_result, default_runner

# A one-way door (the standing ADR's list, as files and words a PR shows): held for the owner's word in the morning
ONE_WAY_GLOBS = ("*contracts.lock/*", "*schemas/*", "*.schema.json", "LICENSE*", "*/LICENSE*", "NOTICE*", "*/NOTICE*",
                 "*pyproject.toml", "*migrations.py")
VERSION_TITLE = re.compile(r"^\s*(release|version|bump|pin|tag)\b|\bv?\d+\.\d+\.\d+\b", re.I)
VERSION_BRANCH = re.compile(r"(^|/)(release|version|bump|pin|tag)[-/]", re.I)
DOOR_BODY = re.compile(r"^\s*(Contract:|One-way door:)", re.I | re.M)
FILES_CUT = 100   # gh pr view --json files gives 100 files at most: a list that long may hide a one-way door
# git reads a commit's parents from the commit alone: a session can write a replacement, a graft or a commit graph
TRUE_PARENTS = {"GIT_NO_REPLACE_OBJECTS": "1", "GIT_GRAFT_FILE": os.devnull}
LISTED = 100   # the pull requests of a branch gh is asked for
ALREADY = re.compile(r"\balready merged\b", re.I)   # gh pr merge on a PR merged meanwhile: it says so and exits 0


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
    """The engine's command, isolated (``-I``): python -m would first look for its modules in the folder it runs in."""
    return [sys.executable, "-I", "-m", "brain", *args]


def _tail(text: str) -> str:
    """The end of a command's error for the digest: cleaned of secrets whole, then cut (half a token has no shape)."""
    return _clean(text.strip())[-200:].strip()


def gate_pr(pr: dict, lot: dict, run: LotRun, st: dict, runner: Runner = default_runner) -> dict:
    """The night's merge gate for one PR: {repo, number, head, state (merged, held, failed), why; lot_merged and
    doors for a PR the lot merged itself}. Only a PR the lot made (:func:`_not_the_lots`) is gated; a PR the lot
    merged itself, against its brief, is flagged with its one-way-door check (a door stops the night)."""
    out = {"repo": pr["repo"], "number": pr["number"], "state": "held", "why": ""}
    info, why = _pr_info(pr, runner)
    out["head"] = str(info.get("headRefOid") or "")
    if not why and info.get("state") == "MERGED":   # first, whatever branch the lot's worktree is on now
        return {**out, **_merged_already(info, lot, run, st, runner)}
    why = why or _not_the_lots(info, lot, run, runner)
    why = why or _not_mergeable(info, run, st)
    if why:
        out["why"] = why
    elif not st["merge"]:
        out["why"] = "night.merge is off: held for the morning"
    else:
        out["state"], out["why"] = _merge_one(pr, out["head"], lot, st, runner)
    return out


def _merged_already(info: dict, lot: dict, run: LotRun, st: dict, runner: Runner) -> dict:
    """A PR the lot's result names that is merged already: the lot merged it itself, against its brief, when its
    head commit is in the lot's worktree (its history or its reflog keep it after a switch; a worktree gone counts as
    the lot's: fail closed). Its one-way-door check runs, and a file list gh may have cut counts as a door (a door
    stops the night)."""
    head = str(info.get("headRefOid") or "")
    cwd = Path(lot["cwd"])
    c = runner(["git", "-C", str(cwd), "cat-file", "-e", f"{head}^{{commit}}"], paths.brain_home(), 60) \
        if head and cwd.is_dir() else None
    if c is not None and c.rc != 0:
        return {"state": "merged", "why": f"{MERGED_ELSEWHERE} this lot (its head {head[:8]} is not in the lot's "
                                          "worktree)"}
    return _lot_merged(info, run, st, "merged by the lot itself, against its brief")


def _lot_merged(info: dict, run: LotRun, st: dict, why: str) -> dict:
    """The gate's word on a PR the lot merged: ``why``, with its one-way-door check."""
    doors = one_way(info, run.one_way_door, st.get("hold") or [])
    files = info.get("files") or []
    if len(files) >= FILES_CUT:
        doors.append(f"{len(files)} files: gh may have cut the list, a one-way door cannot be ruled out")
    return {"state": "merged", "lot_merged": True, "doors": doors,
            "why": why + (": a one-way door merged without the owner's word: " + "; ".join(doors) if doors else
                          " (no one-way door found)")}


def watch(run: LotRun, st: dict, since: tuple[str, str], known: set, runner: Runner,
          bound: float = 120) -> tuple[list[dict], list[dict], set[int], str]:
    """What GitHub says of the pull requests of the lot's branch: (the gate's rows of those merged since ``since``, but
    the ``known`` ones (its second time is this night's start: a merge before it is said as such); the rows of the open ones whose auto-merge is armed; the numbers that the lot's result does not
    name; why GitHub did not say, '' when it did). The repo and the branch are those read before the first session
    (threat T45): a session can merge past the rules that deny it, or have GitHub merge later, and say nothing. One from
    another branch is not seen here, only when the lot's result names it; a fork's branch of the same name is not its."""
    v = runner(["gh", "pr", "list", "--repo", run.repo, "--head", run.branch, "--state", "all", "--limit", str(LISTED),
                "--json", "number,title,headRefName,headRefOid,body,files,state,mergedAt,isCrossRepository,"
                          "autoMergeRequest"], paths.brain_home(), bound)
    try:
        found = json.loads(v.out) if v.rc == 0 and not v.timed_out else None
    except ValueError:
        found = None
    if not isinstance(found, list) or len(found) >= LISTED or \
            not all(isinstance(x, dict) and isinstance(x.get("number"), int) for x in found):
        cut = f"{LISTED} or more, the list is cut" if isinstance(found, list) and len(found) >= LISTED else ""
        return [], [], set(), (f"gh did not say which pull requests of {run.branch} are merged: "
                               f"{cut or _tail(v.err) or f'exit {v.rc}'}")
    named = {(p["repo"].lower(), p["number"]): p["repo"] for p in run.prs}   # as the result spells it
    merged, armed, unnamed = [], [], set()
    first, began = since
    for x in found:
        key = (run.repo.lower(), x["number"])
        if x.get("isCrossRepository") is True:
            continue
        row = {"repo": named.get(key, run.repo), "number": x["number"], "head": str(x.get("headRefOid") or "")}
        if key not in named:
            unnamed.add(x["number"])
        if x.get("state") == "OPEN" and x.get("autoMergeRequest"):
            armed.append({**row, "state": "held", "why": "its auto-merge is armed: GitHub merges it once its checks pass"})
        elif x.get("state") == "MERGED" and key not in known and str(x.get("mergedAt") or began) >= first:   # all UTC
            when = "during the night" if str(x.get("mergedAt") or began) >= began else \
                f"since the night of {first[:10]}, which was killed, and before this one"
            merged.append({**row, **_lot_merged(x, run, st, f"merged from the lot's branch {when}, by the lot "
                                                "or by someone else" + ("" if key in named else
                                                                        ", and its result does not name it"))})
    return merged, armed, unnamed, ""


def _not_the_lots(info: dict, lot: dict, run: LotRun, runner: Runner) -> str:
    """Why a PR the lot's result names is not the lot's ('' when it is): its repo and its branch must be those of the
    lot's worktree before its first turn (a session can switch its worktree, and its remote), never a fork's branch of
    the same name, and its head a commit of that branch, made from where it was then (a session can fetch any
    commit)."""
    head = str(info.get("headRefOid") or "")
    if head and head == run.base:
        return f"not the lot's: its head {head[:8]} was there before the lot started, nothing new to merge"
    if not run.repo or run.repo.lower() != str(info.get("repo") or "").lower():
        return (f"not the lot's: its repo {info.get('repo')} is not its worktree's when the lot started "
                f"({run.repo or 'unreadable'})")
    if info.get("isCrossRepository") is not False:
        return "not the lot's: its branch is a fork's, or gh does not say"
    if not run.branch or run.branch != info.get("headRefName"):
        return (f"not the lot's: its branch {info.get('headRefName')!r} is not the branch its worktree was on when the "
                f"lot started ({run.branch or 'none, or unreadable'})")
    for old, new, why in ((head, f"refs/heads/{run.branch}", "is not a commit of that branch in the lot's worktree"),
                          (run.base, head, "does not come from where that branch was when the lot started")):
        c = runner(["git", "-c", "core.commitGraph=false", "-C", lot["cwd"], "merge-base", "--is-ancestor", old, new],
                   paths.brain_home(), 60, env={**os.environ, **TRUE_PARENTS}) if old and new else None
        if c is None or c.rc != 0:
            return f"not the lot's: its head {head[:8] or '?'} {why}"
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


def _pr_info(pr: dict, runner: Runner) -> tuple[dict, str]:
    """(gh pr view's JSON, '') or ({}, why it could not be read)."""
    v = runner(["gh", "pr", "view", str(pr["number"]), "--repo", pr["repo"], "--json",
                "number,title,headRefName,headRefOid,body,files,state,isDraft,isCrossRepository"], paths.brain_home(), 120)
    info = _json_result(v.out) if v.rc == 0 else {}
    if info:
        info["repo"] = pr["repo"]
    return (info, "") if info else ({}, f"gh pr view could not read it: {_tail(v.err) or 'exit ' + str(v.rc)}")


MERGE_METHODS = (("mergeCommitAllowed", "--merge"), ("squashMergeAllowed", "--squash"),
                 ("rebaseMergeAllowed", "--rebase"))   # as brain.ship picks the repo's allowed method


def _merge_one(pr: dict, head: str, lot: dict, st: dict, runner: Runner) -> tuple[str, str]:
    """This PR alone merged: (merged, held or failed, why). Never ``brain ship --run``, which would also merge the
    queue's other entries and, on the merger, the ship requests of every repo. Nothing is merged but on the machine
    that config.json declares the merger of the PR's repo (:func:`_not_the_merger`). ``brain merge-ready`` gates it
    (open, fresh, merge-check, CI green at the head, the review stamp with no finding open but a low
    filed as an item, the public check's stamp),
    then ``gh pr merge --match-head-commit`` merges that head only, and the PR is read back: merged (by someone else
    when gh says it was already), or a failure (the night stops)."""
    refused = _not_the_merger(str(pr.get("repo") or "")) or _gate_refusal(pr, head, lot, st, runner)
    if refused:
        return "held", refused
    cwd = paths.brain_home()
    v = runner(["gh", "repo", "view", pr["repo"], "--json", ",".join(k for k, _ in MERGE_METHODS)], cwd, 120)
    allowed = _json_result(v.out)
    method = next((flag for k, flag in MERGE_METHODS if allowed.get(k) is True), "--merge")
    m = runner(["gh", "pr", "merge", str(pr["number"]), "--repo", pr["repo"], method, "--match-head-commit", head],
               cwd, 300)
    after, _why = _pr_info(pr, runner)
    if m.rc == 0 and after.get("state") == "MERGED":
        if ALREADY.search(m.out + m.err):
            return "merged", f"{MERGED_ELSEWHERE} the night: someone else merged it while its gate ran"
        return "merged", "merged at its gated head under the standing authorization (brain merge-ready, gh pr merge)"
    detail = "past its bound" if m.timed_out else (_tail(m.err) or f"exit {m.rc}")
    return "failed", f"gh pr merge did not merge it ({detail}; it reads {after.get('state') or 'unreadable'})"


def _not_the_merger(repo: str) -> str:
    """Why the night merges nothing of ``repo`` here ('' when it may): config.json ``merge.repos.<owner/name>.merger``,
    else ``merge.merger``, names another machine, or none. With none, every machine merges by day; an unattended merge
    waits for the owner to declare one."""
    from . import merger
    elsewhere = merger.elsewhere(repo=repo)
    if elsewhere:
        return f"not the merger: {elsewhere}"
    return "" if merger.name(repo=repo) else (f"no merger is declared for {repo or 'its repo'} (config.json "
                                              "merge.merger, or its merge.repos entry): the night merges nothing there")


def _gate_refusal(pr: dict, head: str, lot: dict, st: dict, runner: Runner) -> str:
    """Why brain merge-ready does not let this PR's gated head merge ('' when it does): a check that blocks, or a
    head that moved since the night read it."""
    g = runner(brain_argv("merge-ready", str(pr["number"]), "--repo-dir", lot["cwd"], "--slug", pr["repo"],
                          "--json"), paths.brain_home(), st["lot_timeout_minutes"] * 60.0)
    gate = _json_result(g.out)
    if g.rc != 0 or gate.get("ready") is not True:
        blocks = [str(c.get("check")) for c in gate.get("checks") or [] if isinstance(c, dict) and not c.get("ok")]
        return f"the merge gate refused it: {', '.join(blocks) or _tail(g.err) or g.rc}"
    if gate.get("head") != head:
        return f"its head moved during the gate ({str(gate.get('head'))[:8]}, not {head[:8]})"
    return ""
