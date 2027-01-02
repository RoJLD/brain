"""The green PRs no one merges (wi-brain-green-pr-waiting, the alert half): the open PRs of the repos this brain writes
that are green, reviewed and without conflict, with how long each has waited and whose word it needs. Zero token,
read-only.

A repo is read when it is a registered project's (one with ``access: read`` is not loaded: the brain does not write
it), has a GitHub remote and a checkout on this machine. Its PR **waits** when it is open, no draft, and:

  - every check of its head is green (brain.mergeready.ci), or its repo declares no CI (config.json
    ``merge.repos.<owner/name>.ci: false``) and its head shows no check;
  - GitHub sees no conflict. It computes that when asked, and answers « unknown » the first time: the repo is asked
    once more AGAIN seconds later, and a PR still unknown then is listed and says so;
  - its review is not known to be unfinished. A stamp for the head with a finding left open keeps it out (but a low one
    filed as a follow-up item, brain.review.standing): it waits on its author. No stamp here is « review: unknown on
    this machine »: a stamp is a file of the machine that made it, so such a PR is listed, and is not said to be
    unreviewed. A PR of records or docs alone needs none (``review_exempt``).

It has waited since the last of its checks ended or its stamp was written, else since it was opened. Whose word it
needs: the owner's; or a coordinator's too, where the run mode in force grants this repo's merges (brain.runmodes) and
no file of the PR is held; the machine that merges the repo is named when it is another one (brain.merger).

:func:`run`, called by ``brain alerts`` (not ``--quick``) for the brain's own project, reads each repo with one ``gh pr
list`` (a second one while GitHub computes conflicts) and keeps the readings in ``<BRAIN_HOME>/cache/green-prs.json``
(derived). A repo that was read is not asked again for EVERY; one that could not be is asked at each pass, alone.
:func:`last` reads them back. A repo gh could not read keeps its last reading, dated, with why: :func:`alert` names it
and never counts it as « none waiting ». The one alert, key ``green-prs``, opens once a PR has waited WAIT, so that a
PR in the hands of its merger raises nothing, and lists them all, the longest first.
"""

from __future__ import annotations

import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

from . import branches, config, merger, mergeready, net, paths, projects, review, runmodes, stateio

KEY = "green-prs"
FIELDS = "number,title,isDraft,mergeable,headRefOid,createdAt,statusCheckRollup,files"
LIMIT = 100                      # the open PRs of a repo read at most, the newest first
FILES_MAX = 100                  # gh gives a PR's first files only: past that, its files are not all known
EVERY = timedelta(minutes=30)    # a pass may run every few minutes: a reading younger than this is kept
WAIT = timedelta(hours=1)
WORKERS = 4                      # repos read at once
AGAIN = 5.0                      # seconds GitHub has to compute the conflicts it was first asked about
SHOWN = 8                        # PRs the alert names
UNKNOWN = "review: unknown on this machine"
COMPUTED = ("MERGEABLE", "CONFLICTING")
_LATEST: dict[str, dict] = {}    # this process's last run, by file: read back even when it could not be saved


def state_file() -> Path:
    return paths.brain_home() / "cache" / "green-prs.json"


def last() -> dict:
    """The last readings on this machine: {at, repos: {owner/name: {at, prs, error}}}; {} when none ever ran."""
    mem = _LATEST.get(str(state_file()))
    if mem is not None:
        return mem
    try:
        data = json.loads(state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    repos = data.get("repos") if isinstance(data, dict) else None
    if not isinstance(repos, dict) or not all(isinstance(r, dict) and isinstance(r.get("prs"), list)
                                              for r in repos.values()):
        return {}
    return data


def run(root: Path | None = None, now: datetime | None = None) -> dict:
    """The readings, each taken again once EVERY old or when it failed, and saved. Never raises: a run that breaks is
    every repo's reading failed (the alerts pass goes on)."""
    from . import alerts
    now = now or alerts._now()
    was = last()
    if was and all(_fresh(r, now) for r in was["repos"].values() or [{"at": was.get("at")}]):
        return was
    try:
        repos = _read_all(root, was.get("repos") or {}, now)
    except Exception as exc:  # noqa: BLE001 - one probe of the alerts pass must not take it down
        from .capture import _log_error
        _log_error("greenprs", exc)
        why = f"the read failed ({type(exc).__name__})"
        repos = {k: {**r, "error": why} for k, r in (was.get("repos") or {}).items()} or \
            {"every repo": {"at": "", "prs": [], "error": why}}
    data = {"at": alerts._iso(now), "repos": repos}
    _LATEST[str(state_file())] = data
    try:
        stateio.write_atomic(state_file(), json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    except OSError:
        pass   # a cache: this process reads its own run, the next pass reads the repos again
    return data


def _fresh(r: dict, now: datetime) -> bool:
    """The reading ``r`` holds: taken well, less than EVERY ago."""
    from . import alerts
    at = alerts._ts(r.get("at"))
    return bool(at) and not r.get("error") and timedelta(0) <= now - at < EVERY


def _read_all(root: Path | None, was: dict, now: datetime) -> dict:
    from . import alerts
    refs: dict[str, branches.RepoRef] = {}
    for r in branches.repos(list(projects.load(root).values())):
        if r.slug:
            refs.setdefault(r.slug.lower(), r)
    cfg = config.load()
    mode = runmodes.mode(cfg)
    out = {r.slug: was[r.slug] for r in refs.values() if _fresh(was.get(r.slug) or {}, now)}
    due = [r for r in refs.values() if r.slug not in out]
    with ThreadPoolExecutor(WORKERS) as pool:
        read = list(pool.map(_listed, due))
    for r, (rows, why) in zip(due, read, strict=True):
        if rows is None:
            old = was.get(r.slug) or {}
            out[r.slug] = {"at": old.get("at") or "", "prs": old.get("prs") or [], "error": why}
        else:
            found = [w for w in (waiting(p, r.slug, cfg, mode) for p in rows) if w]
            out[r.slug] = {"at": alerts._iso(now), "prs": found, "error": ""}
    return out


def _listed(r: branches.RepoRef) -> tuple[list[dict] | None, str]:
    """(the open PRs of ``r``, ''), else (None, why they could not be read); asked twice while GitHub has not computed
    the conflicts of one of them (a second read that fails leaves the first)."""
    rows, why = _asked(r)
    if rows and any(p.get("mergeable") not in COMPUTED and not p.get("isDraft") for p in rows):
        time.sleep(AGAIN)
        rows = _asked(r)[0] or rows
    return rows, why


def _asked(r: branches.RepoRef) -> tuple[list[dict] | None, str]:
    """One ``gh pr list``: (its rows, ''), else (None, why it could not be read)."""
    try:
        res = net.call(f"gh:{r.slug}", lambda: branches._gh(["pr", "list", "--repo", r.slug, "--state", "open", "--limit",
                                                             str(LIMIT), "--json", FIELDS], r.path), retries=0)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, f"gh did not answer ({type(exc).__name__})"
    if res.returncode:
        err = (res.stderr or "").strip().splitlines()
        return None, f"gh pr list failed ({err[-1] if err else res.returncode})"
    try:
        rows = json.loads(res.stdout)
    except ValueError:
        rows = None
    if not isinstance(rows, list) or not all(isinstance(p, dict) and isinstance(p.get("number"), int) for p in rows):
        return None, "gh pr list answered what cannot be read"
    return rows, ""


def waiting(p: dict, slug: str, cfg: config.Config, mode: dict) -> dict | None:
    """The PR ``p`` (gh pr list's row) as one that waits for a merge: {number, title, since, word, notes}; None when
    it waits on something else (a check, a conflict, a finding, its author)."""
    rollup = p.get("statusCheckRollup") or []
    green, _why = mergeready.ci(rollup)
    no_ci = not rollup and not mergeready.has_ci(slug, cfg)
    if p.get("isDraft") or p.get("mergeable") == "CONFLICTING" or not (green or no_ci):
        return None
    files = [str(f.get("path") or "") for f in p.get("files") or [] if isinstance(f, dict)]
    stamp, note = _review(str(p.get("headRefOid") or ""), slug, cfg, files)
    if stamp and review.standing(stamp)[0]:
        return None
    notes = ([note] if note else []) + (["no CI in this repo"] if no_ci else []) + \
        ([] if p.get("mergeable") == "MERGEABLE" else ["conflicts: not computed yet by GitHub"])
    return {"number": p["number"], "title": str(p.get("title") or ""), "since": _since(p, rollup, stamp),
            "word": _word(slug, cfg, mode, files), "notes": notes}


def _review(head: str, slug: str, cfg: config.Config, files: list[str]) -> tuple[dict | None, str]:
    """(the stamp of ``head`` on this machine, what the alert says of the review)."""
    try:
        stamp = review.check(head) if head else None
    except (OSError, ValueError):   # a stamp cut or unreadable says nothing
        stamp = None
    if isinstance(stamp, dict):
        return stamp, ""
    exempt = len(files) < FILES_MAX and mergeready.review_exempt(slug, cfg, files)
    return None, "" if exempt else UNKNOWN


def _since(p: dict, rollup: list[dict], stamp: dict | None) -> str:
    from . import alerts
    ends = [alerts._ts(c.get("completedAt") or c.get("startedAt")) for c in rollup if isinstance(c, dict)]
    ends.append(alerts._ts((stamp or {}).get("at")))
    ends = [t for t in ends if t] or [t for t in [alerts._ts(p.get("createdAt"))] if t]
    return alerts._iso(max(ends)) if ends else ""


def _word(slug: str, cfg: config.Config, mode: dict, files: list[str]) -> str:
    """Whose word the merge needs, and the machine that makes it when it is not this one."""
    from .boundary import glob_regex
    who = f"{config.display_name(cfg)}'s word"
    rule = next((r for repo, r in mode["merge"].items() if repo.lower() == slug.lower()), None)
    if rule is not None and files and len(files) < FILES_MAX:
        hold = [glob_regex(g) for g in rule["hold"]]
        if not any(rx.match(f) for rx in hold for f in files):
            who += f", or a coordinator's under run_modes.{mode['name']}"
    if merger.elsewhere(cfg.data, slug):
        who += f"; merged by {merger.name(cfg.data, slug)}"
    return who


# --- the alert ---

def alert(data: dict, now: datetime) -> tuple[str, str, str] | None:
    """(level, message, since) of the one alert, None when every repo was read and no PR has waited WAIT. warn: PRs
    wait; info: none known to, and a repo could not be read."""
    from . import alerts
    repos = data.get("repos") or {}
    found = []
    for slug, r in sorted(repos.items()):
        asof = f"as read {alerts._short(alerts._ts(r['at']))}" if r.get("error") and alerts._ts(r.get("at")) else ""
        for p in r.get("prs") or []:
            since = alerts._ts(p.get("since"))
            found.append((now - since if since else timedelta(0), since, slug, p, asof))
    unread = [f"{slug} ({r['error']})" for slug, r in sorted(repos.items()) if r.get("error")]
    found.sort(key=lambda x: -x[0].total_seconds())
    if not found or found[0][0] < WAIT:
        return ("info", f"the open PRs of {', '.join(unread)} could not be read: whether a green one waits there is "
                        "not known", "") if unread else None
    shown = [f"{slug}#{p['number']} ({'; '.join([_ago(age), p['word'], *p['notes'], *([asof] if asof else [])])})"
             for age, _since_, slug, p, asof in found[:SHOWN]]
    more = f" and {len(found) - SHOWN} more" if len(found) > SHOWN else ""
    text = f"{len(found)} green PR(s) without conflict wait for a merge: {', '.join(shown)}{more}"
    if unread:
        text += f"; not read: {', '.join(unread)}"
    at = alerts._ts(data.get("at"))
    if at and now - at > 2 * EVERY:   # a view of a machine whose alerts pass does not run
        text += f"; read {alerts._short(at)}, not since"
    return "warn", text, alerts._iso(found[0][1])


def _ago(d: timedelta) -> str:
    h = d.total_seconds() / 3600
    return f"{h * 60:.0f} min" if h < 1 else f"{h:.0f} h" if h < 48 else f"{h / 24:.0f} days"
