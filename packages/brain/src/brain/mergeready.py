"""``brain merge-ready <pr>``: the merge gate's question, at zero token (wi-brain-merge-gate; RETRO-7 of 2026-11-03;
the lesson les-brain-stale-base-ci). Every check runs, and the answer is exit 0 or the list of what blocks:

- **open**: the PR is open, not a draft, and GitHub does not see a conflict;
- **fresh**: the base and the PR's head fetched again; main did not move, since the merge base, under a file the PR
  touches (a green CI on a stale base is not the merged tree: merge main, the CI runs again); a PR behind main on
  other files only is fresh;
- **merge-check**: ``brain merge-check`` on the head against the merge base: nothing the base brought up to it is lost
  (its lines in the journals, decision logs, edge files and CHANGELOGs, its nodes), a head that merged an older base
  included; a no-op for a head that merged nothing; a node field both sides changed is said, to check by eye, and stops
  no merge, but for what main alone added or changed inside it, or a merge that holds the merge base's value again
  (brain.mergecheck.loses);
- **ci**: every check of the head completed green (success, neutral or skipped); one failed blocks at once, unless a
  newer run of the same event, for the same PR, has the same check green or still running on the same commit
  (:func:`_superseded`), which the answer says. One still
  running, none failed and nothing else blocking, is awaited (:func:`await_ci`, wi-brain-gate-wait-running-ci): the
  head's checks read again every ``merge.ci_poll_seconds`` (default 20) for ``merge.ci_wait_seconds`` at most
  (default 2700, the engine's Windows jobs taking 20 to 35 min, wi-brain-ship-ci-wait-engine; 0, or ``--no-wait``:
  it blocks at once); past that it blocks naming the checks still running and the
  wait, and a head that changes during the wait blocks. A
  repo whose config.json says it has no CI (``merge.repos.<owner/name>.ci: false``) and whose head reports no check
  blocks here with a check marked :data:`LOCAL`: the merger's own local checks (brain ship: the views regenerated or
  the store checked, the targeted tests) answer it, never ``brain merge-ready`` alone;
- **review**: ``brain review stamp`` recorded the review of this head, with no finding left open but
  a low one filed as the follow-up item its line names (brain.review.standing); this machine's stamp, else the head's
  commit status ``brain/review`` that ``brain review stamp --pr`` posts, trusted from a login of
  ``merge.review_signers``, default the repo's owner (brain.review.status_review); a PR whose every
  file a glob of ``merge.repos.<owner/name>.review_exempt`` covers (records, docs, views: the review-every-pr rule
  asks code PRs only) passes without one (:func:`review_exempt`);
- **public**: for a public repo (config.json ``public.repos``), ``brain check --public --history`` stamped this head
  and the stamp is valid now (the push guard's question) and read every commit of the PR beyond its base (its range:
  brain.public.base_refusal, wi-brain-public-stamp-says-its-range); with none such here (a stamp is one machine's
  file: the PR checked on another one), the gate runs that check itself on the head (brain.public.check_head: deterministic
  for this machine's rules) and, green, stamps it here (wi-brain-ship-stamps-across-machines);
- **body**: the PR's title and body hold nothing ``brain check --public`` refuses (a private term, a secret, an
  address); public rules that do not load block too. For a private repo only a secret blocks: its PR may name its
  owner, projects and hosts;
- **pins**: each pinned decision the change touches (brain.pins) is kept or overridden in the PR body: ``Keeps <id or
  alias>`` for one in force, ``Overrides <id or alias>: <why>`` for one a later ADR supersedes (in a public repo's PR,
  its alias: ``brain adr pin --alias``, else ``pin-<8 hex>``);
- **same-item** (wi-brain-no-double-work, brain.sameitem), with claims on only (config.json ``coordination.claims``,
  brain.claims.mode; off, the check is not there): no earlier open PR of the repo (a lower number) names an item the
  PR's changelog fragments name, a PR stacked on the other's branch excepted; the open PRs read by ``gh pr list``,
  and when they cannot be read whole it blocks (fail closed).

A green answer writes the stamp ``<BRAIN_HOME>/merge-ready/<owner>/<repo>/<head sha>.json`` (what a merge guard
will ask; a push after it is a new head) and names the head to merge: ``gh pr merge N --match-head-commit <sha>``
refuses a head pushed since. gh reads the PR (``gh pr view --json``, run in the checkout); the repo is ``--slug``,
the remote's, else the PR's URL's.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from . import config, mergecheck, paths, privatecopy, public, resume, review
from .inventory import AuditError, git

FOLDER = "merge-ready"
FIELDS = "number,state,isDraft,mergeable,headRefName,headRefOid,baseRefName,title,body,statusCheckRollup,url"
GH_TIMEOUT = 120
GREEN = {"SUCCESS", "NEUTRAL", "SKIPPED"}
LOCAL = "local"   # a check's key: a block the merger's own local checks answer (brain ship), not this gate
CI_WAIT = 2700      # config.json merge.ci_wait_seconds: a check still running on the head awaited this long at most
CI_WAIT_MAX = 7200
CI_POLL = 20        # merge.ci_poll_seconds: the head's checks read again this often while awaited
CI_POLL_MAX = 600


class GateError(Exception):
    pass


@dataclass
class Gate:
    pr: int
    slug: str
    head: str = ""
    base: str = ""
    checks: list[dict] = field(default_factory=list)   # {"check", "ok", "detail"}
    rollup: list = field(default_factory=list)          # the head's checks as gh last read them (await_ci)
    waited: float = 0.0                                 # the seconds this gate awaited a running check (await_ci)

    def add(self, check: str, ok: bool, detail: str, local: bool = False) -> None:
        self.checks.append({"check": check, "ok": ok, "detail": detail, **({LOCAL: True} if local else {})})

    @property
    def ready(self) -> bool:
        return bool(self.checks) and all(c["ok"] for c in self.checks)

    @property
    def blocks(self) -> list[dict]:
        return [c for c in self.checks if not c["ok"]]

    def to_json(self) -> dict:
        return {"pr": self.pr, "repo": self.slug, "head": self.head, "base": self.base, "ready": self.ready,
                "checks": self.checks}


def gh_view(pr: str, slug: str, cwd: Path | None = None) -> dict:
    """The PR as ``gh pr view --json`` gives it, gh run in the checkout (``cwd``) when no slug names the repo."""
    exe = shutil.which("gh")
    if not exe:
        raise GateError("gh is not on the PATH")
    try:
        r = subprocess.run([exe, "pr", "view", str(pr), *(["--repo", slug] if slug else []), "--json", FIELDS],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=cwd,
                           timeout=GH_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GateError(f"gh pr view {pr}: {exc}") from None
    if r.returncode != 0:
        raise GateError(f"gh pr view {pr}: {(r.stderr or r.stdout).strip()[:300]}")
    try:
        return with_triggers(json.loads(r.stdout), slug, cwd)
    except ValueError:
        raise GateError(f"gh pr view {pr}: not JSON: {r.stdout.strip()[:200]}") from None


def slug_of_url(url: str) -> str:
    """``owner/name`` of a PR's URL (https://github.com/owner/name/pull/N), else ''."""
    m = re.search(r"github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/pull/", url or "")
    return f"{m.group(1)}/{m.group(2)}" if m else ""


def _fetch(repo: Path, remote: str, base: str, pr: int, branch: str) -> None:
    """The base (into its remote-tracking ref, whatever the remote's refspec) and the PR's head fetched again (its
    pull ref, else its branch)."""
    git(repo, "fetch", "--quiet", remote, f"+refs/heads/{base}:refs/remotes/{remote}/{base}")
    try:
        git(repo, "fetch", "--quiet", remote, f"+refs/pull/{pr}/head")
    except AuditError:
        git(repo, "fetch", "--quiet", remote, branch)


def _has(repo: Path, sha: str) -> bool:
    return bool(sha) and bool(git(repo, "cat-file", "-t", sha, allow=(0, 1, 128)).strip() == "commit")


def _names(repo: Path, a: str, b: str) -> set[str]:
    """The paths changed from ``a`` to ``b``, a rename as both its old and its new path."""
    return set(git(repo, "diff", "--name-only", "--no-renames", "-z", a, b).split("\0")) - {""}


def stale_files(repo: Path, base_sha: str, head: str) -> tuple[str, list[str]]:
    """(the merge base, the files main changed since it that the PR also changes)."""
    mb = git(repo, "merge-base", base_sha, head, allow=(0, 1)).strip()
    if not mb:
        raise GateError(f"no merge base between the base {base_sha[:8]} and the head {head[:8]}")
    return mb, sorted(_names(repo, mb, base_sha) & _names(repo, mb, head))


def _check_state(c: dict) -> str:
    """ok, running or failed: a check run by its status and conclusion, a commit status by its state."""
    if c.get("__typename") == "StatusContext":
        state = str(c.get("state") or "")
        return "running" if state in ("PENDING", "EXPECTED") else "ok" if state == "SUCCESS" else "failed"
    if str(c.get("status") or "") != "COMPLETED":
        return "running"
    return "ok" if str(c.get("conclusion") or "") in GREEN else "failed"


_RUN = re.compile(r"/actions/runs/(\d+)(?:/|$)")   # a check run's workflow run, in its detailsUrl
TRIGGER = "trigger"   # the key with_triggers adds to a check run: the event and the PR its run was started for


def _run_id(c: dict) -> int:
    """The workflow run a check run belongs to, 0 when its detailsUrl names none."""
    m = _RUN.search(str(c.get("detailsUrl") or ""))
    return int(m.group(1)) if m else 0


def _later(c, rollup: list) -> list[dict]:
    """The check runs that may answer the failed check run ``c``: the same check of the same workflow in a newer run
    (its id greater: an old run run again keeps its old merge commit), started later, green or still running. One
    skipped, neutral or failed answers nothing."""
    if not isinstance(c, dict) or c.get("__typename") != "CheckRun" or _check_state(c) != "failed":
        return []
    flow, name, run, start = c.get("workflowName"), c.get("name"), _run_id(c), str(c.get("startedAt") or "")
    if not (flow and name and run and start):
        return []
    return [x for x in rollup if isinstance(x, dict) and x.get("__typename") == "CheckRun"
            and (x.get("workflowName"), x.get("name")) == (flow, name) and _run_id(x) > run
            and str(x.get("startedAt") or "") > start
            and (_check_state(x) == "running" or x.get("conclusion") == "SUCCESS")]


def _superseded(c, rollup: list) -> dict | None:
    """The later run's check that answers the failed check run ``c`` on the same commit
    (wi-brain-merge-gate-superseded-run: a PR closed and reopened keeps its old red run, which GitHub lists beside the
    new one), None when none does. Both runs were started by the same event for the same one PR, as
    :func:`with_triggers` read them: a push or a dispatch tests the head alone, a pull_request its merge with the base.
    A trigger not read answers nothing."""
    mine = c.get(TRIGGER) if isinstance(c, dict) else None
    return next((x for x in _later(c, rollup) if x.get(TRIGGER) == mine), None) if mine else None


def _trigger(slug: str, run: int, cwd: Path | None) -> str:
    """« event #PR » of a workflow run (gh api), '' when it cannot be read, or belongs to no PR or to several."""
    try:
        r = subprocess.run([shutil.which("gh") or "gh", "api", f"repos/{slug}/actions/runs/{run}"], cwd=cwd,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=GH_TIMEOUT)
        data = json.loads(r.stdout) if r.returncode == 0 else {}
        prs = {p["number"] for p in data.get("pull_requests") or []}
        return f"{data['event']} #{prs.pop()}" if len(prs) == 1 and data.get("event") else ""
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.TimeoutExpired):
        return ""


def with_triggers(data: dict, slug: str, cwd: Path | None = None, read=_trigger) -> dict:
    """``data`` (gh pr view's answer), its failed checks that a later run may answer and those runs' checks given what
    started them (:data:`TRIGGER`), which the rollup does not say: one call per run, none for a PR with no such check."""
    rollup = data.get("statusCheckRollup") if isinstance(data, dict) else None
    slug = slug or slug_of_url(str(data.get("url") or "")) if isinstance(rollup, list) else ""
    if not slug:
        return data
    said: dict[int, str] = {}
    for c in rollup:
        later = _later(c, rollup)
        for x in [c, *later] if later else []:
            run = _run_id(x)
            if run not in said:
                said[run] = read(slug, run, cwd)
            x[TRIGGER] = said[run]
    return data


def ci_checks(rollup) -> list:
    """The head's CI checks: its rollup without the statuses brain posts itself (the review stamp,
    brain.review.STATUS_CONTEXT), which say nothing of a CI having run on the tree, nor the failures a later run of the
    same commit answers (:func:`_superseded`)."""
    if not isinstance(rollup, list):
        return rollup
    return [c for c in rollup if not (isinstance(c, dict) and c.get("__typename") == "StatusContext"
                                      and c.get("context") == review.STATUS_CONTEXT) and not _superseded(c, rollup)]


def ci(rollup: list[dict]) -> tuple[bool, str]:
    """(green, what is not): every check completed with success, neutral or skipped (:func:`ci_checks`); a failure left
    out is said, with the run that answers it."""
    left = [(c, x) for c in (rollup if isinstance(rollup, list) else []) if (x := _superseded(c, rollup))]
    out = "".join(f"; left out: {c['name']} ({str(c.get('conclusion')).lower()} in run {_run_id(c)}), answered by run "
                  f"{_run_id(x)}" for c, x in left)
    rollup = ci_checks(rollup)
    if not rollup:
        return False, "no check reported on the head"
    by: dict[str, list[str]] = {"ok": [], "running": [], "failed": []}
    for c in rollup:
        name = c.get("name") or c.get("context") or "?"
        state = _check_state(c)
        by[state].append(name if state != "failed" else f"{name} ({str(c.get('conclusion') or c.get('state') or '?').lower()})")
    if by["failed"] or by["running"]:
        return False, "; ".join(f"{k}: {', '.join(v)}" for k, v in by.items() if k != "ok" and v) + out
    return True, f"{len(rollup)} check(s) green{out}"


def _running_only(rollup) -> bool:
    """Some check of the head still running and none failed: the one state a wait can change into a pass."""
    rollup = ci_checks(rollup)
    if not isinstance(rollup, list) or not rollup or not all(isinstance(c, dict) for c in rollup):
        return False
    states = {_check_state(c) for c in rollup}
    return "running" in states and "failed" not in states


@dataclass
class CiWait:
    """How long the gate awaits a check still running on the head (config.json ``merge.ci_wait_seconds``, 0: not at
    all) and how often it reads the checks again (``merge.ci_poll_seconds``). ``clock`` and ``sleep`` are injectable:
    the tests never sleep; ``say`` takes a progress line per read."""
    seconds: float = CI_WAIT
    poll: float = CI_POLL
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    say: Callable[[str], None] | None = None


def _number(v, default: float, low: float, high: float) -> float:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and low <= v <= high else default


def ci_wait_of(cfg: config.Config | None = None, **kw) -> CiWait:
    """The gate's CI wait from config.json ``merge``: ``ci_wait_seconds`` (default :data:`CI_WAIT`, 0 to
    :data:`CI_WAIT_MAX`) and ``ci_poll_seconds`` (default :data:`CI_POLL`, 1 to :data:`CI_POLL_MAX`); a value out of
    range or of another type is the default (brain check reports it against the schema)."""
    cfg = cfg or config.load()
    merge = cfg.data.get("merge") if isinstance(cfg.data.get("merge"), dict) else {}
    return CiWait(_number(merge.get("ci_wait_seconds"), CI_WAIT, 0, CI_WAIT_MAX),
                  _number(merge.get("ci_poll_seconds"), CI_POLL, 1, CI_POLL_MAX), **kw)


def _awaitable(g: Gate, wait: CiWait | None, waived) -> dict | None:
    """The gate's ``ci`` check when a wait can turn it into a pass: blocked only by checks still running (none
    failed), a wait of more than 0 s, and no other block but ``waived``; else None."""
    c = next((x for x in g.checks if x["check"] == "ci"), None)
    if not wait or wait.seconds <= 0 or c is None or c["ok"] or c.get(LOCAL) or not _running_only(g.rollup):
        return None
    return None if any(x is not c and x["check"] not in waived for x in g.blocks) else c


def _read_checks(view, g: Gate, repo: Path | None) -> tuple[str, list, str]:
    """(the PR's head, its checks, '') as gh pr view reads them now; ('', [], why) when the read fails or answers
    what cannot be read."""
    try:
        data = view(str(g.pr), g.slug, repo)
    except GateError as exc:
        return "", [], str(exc)[:200]
    data = data if isinstance(data, dict) else {}
    head, rollup = str(data.get("headRefOid") or ""), data.get("statusCheckRollup")
    if not head or not isinstance(rollup, list) or not all(isinstance(x, dict) for x in rollup):
        return "", [], f"gh pr view answered what cannot be read: {str(data)[:120]}"
    return head, rollup, ""


def await_ci(g: Gate, view, repo: Path | None, wait: CiWait | None, waived=()) -> float:
    """The gate's ``ci`` check, blocked only by checks still running on the head (none failed), awaited: the head's
    checks read again (``view``, gh pr view) every ``wait.poll`` seconds until every one is done or ``wait.seconds``
    have passed; the seconds waited. No wait when ``wait`` is None or 0 s, when a check failed (it refuses at once),
    or when another check than ``ci`` blocks (``waived``: the blocks the caller answers itself, brain ship's
    ``fresh``): the gate would refuse anyway. Done green, the check passes; a check failed during the wait, it
    blocks with it; past the deadline, it blocks naming the checks still running and the wait; a head that changes
    during the wait blocks (what was checked is no longer the PR: gate it again); a read that fails or answers
    garbage is retried until the deadline, then named."""
    c = _awaitable(g, wait, waived)
    if c is None:
        return 0.0
    seconds = wait.seconds
    start = wait.clock()
    deadline, last, detail = start + seconds, "", c["detail"]
    while wait.clock() < deadline:
        if wait.say:
            wait.say(f"merge-ready {g.slug}#{g.pr}: {detail}; waiting for it ({int(wait.clock() - start)} s of "
                     f"{int(seconds)})")
        wait.sleep(max(0.0, min(wait.poll, deadline - wait.clock())))
        head, rollup, last = _read_checks(view, g, repo)
        waited = wait.clock() - start
        if last:
            continue
        if head != g.head:
            c.update(ok=False, detail=f"the head moved from {g.head[:8]} to {head[:8]} while its CI was awaited "
                                      f"({int(waited)} s): gate the new head")
            return waited
        g.rollup = rollup
        ok, why = ci(rollup)
        if not _running_only(rollup):
            c.update(ok=ok, detail=f"{why} (after waiting {int(waited)} s)")
            return waited
        detail = why
    waited = wait.clock() - start
    c.update(detail=f"{detail}: still running after waiting {int(waited)} s (merge.ci_wait_seconds {int(seconds)})"
             + (f"; the last read: {last}" if last else ""))
    return waited


def repo_settings(slug: str, cfg: config.Config) -> dict:
    """config.json ``merge.repos``'s entry for the repo ``slug`` (owner/name, any case); {} when it has none."""
    merge = cfg.data.get("merge") if isinstance(cfg.data.get("merge"), dict) else {}
    repos = merge.get("repos") if isinstance(merge.get("repos"), dict) else {}
    want = (slug or "").lower()
    return next((v for k, v in repos.items() if str(k).lower() == want and isinstance(v, dict)), {})


def has_ci(slug: str, cfg: config.Config) -> bool:
    """False only when config.json says so (``merge.repos.<slug>.ci: false``): a repo has a CI unless told."""
    return repo_settings(slug, cfg).get("ci") is not False


def no_ci_detail(slug: str) -> str:
    return (f"no CI: config.json merge.repos.{slug}.ci is false; the merger's local checks stand for it (brain ship: "
            "brain refresh or brain check, the targeted tests)")


def answer_local(g: Gate, head: str) -> None:
    """The checks of ``g`` marked :data:`LOCAL` (a repo that declares no CI) answered by the merger's own local
    checks, which passed on ``head`` before it calls this (brain.ship): each becomes ok, saying so."""
    for c in g.checks:
        if c.get(LOCAL) and not c["ok"]:
            c.update(ok=True, detail=f"no CI declared: the merger's local checks passed on {head[:8]} (the views or "
                                     "the store checked, the targeted tests)")


def review_exempt(slug: str, cfg: config.Config, files) -> str:
    """Why the PR of ``files`` needs no review stamp: every file matches a glob of config.json
    ``merge.repos.<slug>.review_exempt`` (records, docs, views: the review-every-pr rule asks code PRs only); '' when
    it needs one (no glob, no file, or a file no glob covers: a code PR, fail closed)."""
    globs = repo_settings(slug, cfg).get("review_exempt")
    globs = [x for x in globs if isinstance(x, str) and x] if isinstance(globs, list) else []
    files = sorted(files)
    if not globs or not files:
        return ""
    from .boundary import glob_regex
    rx = [glob_regex(x) for x in globs]
    if any(not any(r.match(f) for r in rx) for f in files):
        return ""
    return (f"n/a: {len(files)} file(s), each under merge.repos.{slug}.review_exempt (records, docs or views): the "
            "review is asked of code PRs only")


def stamp_path(slug: str, head: str) -> Path:
    owner, _, name = slug.partition("/")
    return paths.brain_home() / FOLDER / owner.lower() / name.lower() / f"{head}.json"


def stamp(g: Gate, together: dict | None = None) -> Path:
    """The head's stamp; ``together`` (brain merge-ready --with): the PRs it was checked with, the order, the tests."""
    f = stamp_path(g.slug, g.head)
    f.parent.mkdir(parents=True, exist_ok=True)
    rec = {"v": 1, "pr": g.pr, "repo": g.slug, "head": g.head, "base": g.base,
           "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "checks": [c["check"] for c in g.checks]}
    local = [c["check"] for c in g.checks if c.get(LOCAL)]
    if local:   # answered by the merger's local checks, not a CI (a repo that declares none)
        rec["local"] = local
    if together:
        rec["together"] = together
    f.write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8", newline="\n")
    return f


def _open(g: Gate, data: dict) -> None:
    state, draft, conflict = data.get("state"), data.get("isDraft"), data.get("mergeable") == "CONFLICTING"
    g.add("open", state == "OPEN" and not draft and not conflict,
          str(state).lower() + (", a draft" if draft else "") + (", a conflict with the base" if conflict else ""))


def _fresh(g: Gate, repo: Path, base_ref: str) -> str:
    """The fresh check; the merge base of the base and the head."""
    base_sha = git(repo, "rev-parse", "--verify", f"{base_ref}^{{commit}}").strip()
    mb, stale = stale_files(repo, base_sha, g.head)
    if stale:
        more = " ..." if len(stale) > 8 else ""
        why = (f"{base_ref} moved under {len(stale)} file(s) the PR touches: {', '.join(stale[:8])}{more}; merge it, "
               "the CI runs again")
    else:
        why = f"behind {base_ref} on other files only" if mb != base_sha else f"up to date with {base_ref}"
    g.add("fresh", not stale, why)
    return mb


KEPT = "nothing the base brought is lost"   # merge-check's passing detail, mergecheck.by_eye's clause after it


def by_eye(g: Gate) -> str:
    """The clause of the gate's merge-check on the fields both sides changed ('' without any): the merger repeats it in
    the merge's reason."""
    return next((c["detail"].partition(KEPT)[2] for c in g.checks if c["check"] == "merge-check"), "")


def _merge_check(g: Gate, repo: Path, mb: str) -> None:
    """brain merge-check on the head against the merge base: what the base brought up to it is not lost (a head that
    merged an older base too); a no-op for a head that merged nothing."""
    try:
        project = resume.project_for(repo)
    except (OSError, ValueError):
        project = None
    r = mergecheck.check(repo, project if project and project.registered else None, mb, fetch=False, head=g.head)
    lost = mergecheck.loses(r)
    said = (f"{len(mergecheck.only_lost(r))} line(s) or node change(s) and {len(r['lost_ids'])} node id(s) of the base "
            "lost") if lost else KEPT
    g.add("merge-check", not lost, said + mergecheck.by_eye(r))


def carried_review(repo: Path, head: str, base_sha: str, stamp_of=None) -> tuple[dict | None, str]:
    """(the review stamp ``head`` carries, how) when ``head`` is only the base merged into a reviewed head: a merge
    commit of two parents, the first one stamped, the second one on the base (``base_sha`` or before it), and its tree
    git's own merge of the two (the repo's merge driver, nothing resolved by hand: no conflict, no file changed after
    the merge). (None, '') otherwise: such a head needs its own stamp. ``stamp_of(sha)``: the first parent's
    stamp (default brain.review.check, this machine's)."""
    import tempfile

    from . import inventory, mergetogether  # mergetogether imports this module
    try:
        parents = git(repo, "rev-list", "--parents", "-n", "1", head).split()[1:]
    except AuditError:
        return None, ""
    if len(parents) != 2:
        return None, ""
    ours, theirs = parents
    st = (stamp_of or review.check)(ours)
    if not st or inventory._run_git(repo, ["merge-base", "--is-ancestor", theirs, base_sha])[0] != 0:
        return None, ""
    try:
        with tempfile.TemporaryDirectory(prefix="brain-carry-") as d:
            attrs = Path(d) / "attributes"
            attrs.write_text(mergetogether._attributes(repo, theirs), encoding="utf-8")
            tree, conflicts = mergetogether.merge_tree(repo, ours, theirs, mergetogether._driver(repo), attrs)
        mine = git(repo, "rev-parse", f"{head}^{{tree}}").strip()
    except (AuditError, GateError, OSError):
        return None, ""
    if conflicts or not tree or tree != mine:
        return None, ""
    return st, f"carried from {ours[:8]}: the head only merges the base into it, as git merges it"


def review_signers(slug: str, cfg: config.Config | None) -> list[str]:
    """The logins whose brain/review status the gate trusts: config.json ``merge.review_signers``, else the repo's
    owner (the one who can grant write access to post a status)."""
    merge = (cfg.data.get("merge") if cfg is not None and isinstance(cfg.data.get("merge"), dict) else {})
    given = merge.get("review_signers")
    given = [x for x in given if isinstance(x, str) and x.strip()] if isinstance(given, list) else []
    return given or [(slug or "").partition("/")[0]]


def _review_of(g: Gate, repo: Path | None, base_sha: str, exempt: str,
               cfg: config.Config | None) -> tuple[dict | None, str, str]:
    """(the head's review stamp, how it is held, why none): this machine's, else the head's brain/review status from
    a signer (not read for an exempt PR), else one carried from a reviewed first parent (its stamp or its status),
    never past a signer's status of the head that cannot be read."""
    st = review.check(g.head)
    if st:
        return st, "", ""
    signers = review_signers(g.slug, cfg)

    def posted(sha: str) -> tuple[dict | None, str]:   # a stamp of another machine: the PR head's commit status
        return review.status_review(g.slug, sha, signers, repo)
    why = ""
    if not exempt:
        st, why = posted(g.head)
        if st:
            return st, why, ""
    if (why and "not a signer" not in why) or repo is None or not base_sha:   # a signer's status unread: no carry
        return None, "", why
    st, how = carried_review(repo, g.head, base_sha,
                             stamp_of=lambda sha: review.check(sha) or (None if exempt else posted(sha)[0]))
    return st, how, why


def _review(g: Gate, repo: Path | None = None, base_sha: str = "", exempt: str = "",
            cfg: config.Config | None = None) -> None:
    st, how, why = _review_of(g, repo, base_sha, exempt, cfg)
    left = review.standing(st)[0]
    if not st and exempt:   # a records, docs or views PR: no stamp asked (review_exempt); a local one is judged
        g.add("review", True, exempt)
    elif not st:
        g.add("review", False, "no review stamp for the head (brain review stamp)" + (f"; {why}" if why else ""))
    else:
        g.add("review", not left, f"{left} finding(s) left open{_to_file(st)}" if left else
              review.said(st) + (f" ({how})" if how else ""))


def _to_file(st: dict) -> str:
    """The way out of the open lows that name no item, '' when there is none."""
    n = len(review.unfiled_lows(st))
    return f" ({n} low: file each as an item, its id first on its line, stamp again)" if n else ""


def _pins(g: Gate, repo: Path, data: dict, remote: str = "origin") -> None:
    """Each pinned decision the change touches kept or overridden in the PR body (brain.pins, wi-brain-decision-pins)."""
    try:
        touched, blocks = review.pins_gate(repo, f"{remote}/{g.base or 'main'}", g.head,
                                           str(data.get("body") or ""))
    except Exception as exc:   # an unreadable log or pins file blocks this check, never the gate's run
        g.add("pins", False, f"the pins could not be read: {exc}")
        return
    g.add("pins", not blocks, "; ".join(blocks[:3]) if blocks else
          f"{len(touched)} pinned decision(s) touched, each kept or overridden" if touched else "no pinned decision "
          "touched")


def _public_head(g: Gate, data: dict, cfg: config.Config, repo: Path, remote: str) -> tuple[bool, str]:
    """(whether a public repo's head may merge, why): its stamp valid on this machine and read on every commit of the
    PR, else the check run here on it (a stamp made on another machine stays there,
    wi-brain-ship-stamps-across-machines) and stamped when green; its findings, or why it could not run, block."""
    base = f"refs/remotes/{remote}/{g.base}"
    why = public.stamp_refusal(g.slug, g.head, cfg) or public.base_refusal(repo, g.slug, g.head, base, remote)
    if not why:
        return True, "the head is stamped"
    text = "\n".join([str(data.get("title") or ""), str(data.get("body") or "")])
    try:
        found, notes = public.check_head(repo, g.slug, g.head, base, text, cfg, remote)
    except public.PublicError as exc:
        return False, f"the head {why}, and the check could not run here: {exc}"
    if found:
        return False, f"the head {why}; the check run here on its commits beyond {g.base}: {found}"
    return True, "checked here and stamped (no valid stamp of this machine)" + (f"; {notes}" if notes else "")


def _public(g: Gate, data: dict, cfg: config.Config, repo: Path, remote: str) -> None:
    pub = public.is_public(g.slug, cfg)
    if pub:
        g.add("public", *_public_head(g, data, cfg, repo, remote))
    else:
        g.add("public", True, "n/a: not a public repo")
    rules = public.rules(cfg, g.slug)   # with the private graph's ids and titles, for a public repo
    if pub:
        public.with_drafts(rules, cfg, [], True)
    text = [str(data.get("title") or ""), *str(data.get("body") or "").splitlines()]
    found = public.scan_pr("PR title and body", enumerate(text), rules)   # line 0: the title
    if not pub:   # a private repo's PR may name its owner, projects and hosts: a secret alone blocks
        found = [f for f in found if f.check == "secret"]
    else:   # nor a passage of a private repo of this machine (brain.privatecopy), as the check before the push
        try:
            found += public.copied([privatecopy.Passage("PR title and body", tuple(enumerate(text)))], rules, cfg,
                                   g.slug, repo, remote)[0]
        except public.PublicError as exc:
            g.add("body", False, str(exc))
            return
    if rules.errors and pub:
        g.add("body", False, "the public rules do not load: " + "; ".join(rules.errors[:3]))
    else:
        g.add("body", not found, "; ".join(f"{'title' if f.line == 0 else f'body line {f.line}'}: {f.what}"
                                           for f in found[:5]) if found else
              "nothing private" if pub else "no secret (a private repo: names allowed)")


def _fetched(repo: Path, remote: str, g: Gate, branch: str, fetch: bool) -> None:
    """The base and the head fetched (unless ``fetch`` is off); the head must then be here."""
    if fetch:
        try:
            _fetch(repo, remote, g.base, g.pr, branch)
        except AuditError as exc:
            raise GateError(f"git fetch: {exc}") from None
    if not _has(repo, g.head):
        raise GateError(f"the head {g.head[:8] or '?'} is not in {repo} after the fetch")


def _same_item(g: Gate, data: dict, cfg: config.Config, repo: Path, mb: str, lister) -> None:
    """The same-item check (brain.sameitem, wi-brain-no-double-work), with claims on only: the items the PR's
    changelog fragments name (the files it adds since the merge base), and no earlier open PR of the repo naming one
    of them; open PRs that cannot be read block (fail closed)."""
    from . import sameitem
    if not sameitem.on(cfg.data):
        return
    added = [f for f in git(repo, "diff", "--name-only", "--no-renames", "--diff-filter=A", "-z", mb,
                            g.head).split("\0") if f]
    ids = sameitem.graph_ids(repo)   # the project's items, when its graph is found: a fragment's item, not a guess
    mine = sameitem.items(added, ids)
    if not mine:
        g.add("same-item", True, "no changelog fragment of this PR names an item")
        return
    try:
        prs = (lister or sameitem.gh_list)(g.slug, repo)
    except sameitem.SameItemError as exc:
        g.add("same-item", False, f"the open PRs could not be read ({exc}): fail closed, gate again")
        return
    hits = sameitem.clashes(mine, prs, number=g.pr, head=str(data.get("headRefName") or ""), base=g.base,
                            earlier_only=True, ids=ids)
    g.add("same-item", not hits, sameitem.say(hits, mine) if hits else
          f"no earlier open PR names {', '.join(sorted(mine))}")


def gate(repo: Path, pr: str, slug: str = "", remote: str = "", fetch: bool = True, view=gh_view,
         cfg: config.Config | None = None, wait: CiWait | None = None, lister=None) -> Gate:
    """Every check of the PR ``pr`` of the repo checked out at ``repo`` (``slug``: owner/name, default the remote's);
    ``wait``: a check still running on the head awaited, bounded, when nothing else blocks (:func:`await_ci`; None:
    it blocks at once, as brain merge-ready --no-wait); ``lister``: the repo's open PRs (brain.sameitem.gh_list)."""
    cfg = cfg or config.load()
    remote = remote or "origin"
    slug = slug or public.repo_slug(git(repo, "remote", "get-url", remote, allow=(0, 2)).strip())
    data = view(pr, slug, repo)
    slug = slug or slug_of_url(str(data.get("url") or ""))
    if not slug:
        raise GateError(f"the GitHub repo of PR {pr} is unknown (--slug OWNER/NAME)")
    g = Gate(int(data.get("number") or 0), slug, str(data.get("headRefOid") or ""),
             str(data.get("baseRefName") or ""))
    _open(g, data)
    _fetched(repo, remote, g, str(data.get("headRefName") or ""), fetch)
    mb = _fresh(g, repo, f"{remote}/{g.base}")
    _merge_check(g, repo, mb)
    rollup = ci_checks(data.get("statusCheckRollup") or [])
    g.rollup = rollup if isinstance(rollup, list) else []
    if not rollup and not has_ci(slug, cfg):   # no CI declared: the merger's local checks answer it (LOCAL)
        g.add("ci", False, no_ci_detail(slug), local=True)
    else:
        g.add("ci", *ci(data.get("statusCheckRollup") or []))
    _review(g, repo, git(repo, "rev-parse", "--verify", f"{remote}/{g.base}^{{commit}}", allow=(0, 128)).strip(),
            review_exempt(slug, cfg, _names(repo, mb, g.head)), cfg)
    _public(g, data, cfg, repo, remote)
    _pins(g, repo, data, remote)
    _same_item(g, data, cfg, repo, mb, lister)
    g.waited = await_ci(g, view, repo, wait)
    if g.waited and ci_ok(g):   # every other check is as old as the wait: the whole gate again, now, no wait
        return regated(gate(repo, pr, slug, remote, fetch, view, cfg, lister=lister), g.waited)
    return g


def ci_ok(g: Gate) -> bool:
    return any(c["check"] == "ci" and c["ok"] for c in g.checks)


def regated(g: Gate, waited: float) -> Gate:
    """``g``, the gate run again after a wait that ended green, its ``ci`` detail saying so (a check that started
    running again since blocks as any running check does: no second wait)."""
    g.waited = waited
    for c in g.checks:
        if c["check"] == "ci":
            c["detail"] += f" (gated again after waiting {int(waited)} s for the CI)"
    return g


def lines(g: Gate) -> list[str]:
    """The answer in text; a ready one names the full head to merge, so that no later push is merged unchecked."""
    out = [f"merge-ready {g.slug}#{g.pr} at {g.head[:8]} onto {g.base}: "
           + (f"READY: gh pr merge {g.pr} --match-head-commit {g.head}" if g.ready else f"{len(g.blocks)} block(s)")]
    out += [f"  {'ok   ' if c['ok'] else 'BLOCK'} {c['check']:<11} {c['detail']}" for c in g.checks]
    return out
