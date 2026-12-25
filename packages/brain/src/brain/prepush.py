"""The pre-push hook and the audit of ``main`` (wi-brain-main-prepush-guard; spec-brain-multi-seat § 3.7, OW-6): the
guards of a harness without Claude's hooks. Zero token, standard library only.

**The hook** (:data:`HOOK`, a POSIX shell script that git runs before every push, whatever the harness that runs git:
it needs git and sh, never the brain command) refuses:

- a push to ``main`` or ``master`` (an update, a creation or a deletion of ``refs/heads/main`` or
  ``refs/heads/master``): ``main`` moves only by a merged pull request;
- a non-fast-forward update of any other ref (a force push: the remote's tip is not an ancestor of the pushed commit,
  or is not known here), except under ``refs/claims/`` (the claims' compare-and-swap, spec § 3.2).

A new ref and the deletion of a ref other than main or master pass. ``git push --no-verify`` skips the hook: it is
client-side, hence the audit. ``brain prepush install [--repo R]... [--apply]`` writes it in each repo's hooks folder
(``git rev-parse --git-path hooks``: ``core.hooksPath`` honoured, shared by the repo's worktrees), a plan without
``--apply``; a ``pre-push`` hook that is not the brain's is never overwritten (said, nothing changed there). The
installer (``install.ps1 -Apply``) runs it on every clone the brain writes; ``brain init`` writes it in a new brain
that is already a git checkout and names it in its next steps otherwise. The memory sync's own git folder is left
alone: it moves its ``memory/<machine>/<date>`` branch with a lease, never ``main``.

**The audit** (:func:`audit`, ``brain check --history``, run on the merger): every first-parent commit of the
default branch since a day (30 days back by default, ``--since``) is a pull request's merge (« Merge pull request
#N », two parents or more) or a squash naming its pull request (a subject ending ``(#N)``); any other is flagged,
an error: a push that went around the hook.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

NAME = "pre-push"
MARKER = "# brain pre-push: written by brain prepush install (wi-brain-main-prepush-guard)"
HOOK = "\n".join((
    "#!/bin/sh",
    MARKER,
    "# Refuses, whatever the harness that runs git: a push to main or master (an update, a creation or a deletion),",
    "# and a non-fast-forward update of any other ref outside refs/claims/ (a force push). A new ref and the deletion",
    "# of another ref pass. git push --no-verify skips it: the merger's audit (brain check --history) flags a commit",
    "# of main that came from no pull request. brain prepush install --apply rewrites this file.",
    "refused=0",
    "while read -r lref lsha rref rsha; do",
    '  [ -n "$rref" ] || continue',
    '  case "$rref" in',
    "    refs/heads/main|refs/heads/master)",
    '      echo "brain pre-push: refused: a push to ${rref#refs/heads/} on $1: it moves only by a merged pull request"'
    " >&2",
    "      refused=1; continue ;;",
    "    refs/claims/*) continue ;;",
    "  esac",
    '  case "$lsha" in *[!0]*) ;; *) continue ;; esac',
    '  case "$rsha" in *[!0]*) ;; *) continue ;; esac',
    '  if ! git merge-base --is-ancestor "$rsha" "$lsha" 2>/dev/null; then',
    '    echo "brain pre-push: refused: $rref on $1 is not a fast-forward of the remote\'s tip (a force push, or a tip'
    ' not fetched here): no force push outside refs/claims/" >&2',
    "    refused=1",
    "  fi",
    "done",
    "exit $refused",
    ""))
AUDIT_DAYS = 30
PR_MERGE = re.compile(r"^Merge pull request #\d+ ")
SQUASH = re.compile(r"\(#\d+\)\s*$")


NO_PROMPT = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}   # a fetch never waits on a credential prompt


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=30, stdin=subprocess.DEVNULL, env={**os.environ, **NO_PROMPT},
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


# --- the install: a plan, then an apply ---

@dataclass(frozen=True)
class Plan:
    repo: str
    file: str = ""
    state: str = ""   # ok, write, update, foreign, error
    error: str = ""   # for a foreign one, what the link is that keeps the brain's from being written; '' for another hook

    @property
    def dead(self) -> bool:
        """The hook is a link that leads nowhere: git runs none."""
        return self.state == "foreign" and bool(self.error) and not Path(self.file).exists()

    def line(self, applied: bool) -> str:
        if self.state == "error":
            return f"prepush  {self.repo}: {self.error}"
        if self.state == "foreign" and self.error:
            return (f"prepush  {self.repo}: refused, its pre-push hook ({self.file}) is {self.error}: nothing is written "
                    "through a link (take the link out, or set right what it leads to, and run this again)")
        if self.state == "foreign":
            return (f"prepush  {self.repo}: refused, its pre-push hook is not the brain's ({self.file}): nothing "
                    "changed there (chain it by hand, or move it aside and run this again)")
        if self.state == "ok":
            return f"prepush  {self.repo}: pre-push hook ok"
        verb = {"write": "written", "update": "updated"}[self.state]
        return f"prepush  {self.repo}: pre-push hook {verb}" + ("" if applied else " (--apply)")


def _plain(path: str) -> str:
    r"""``path`` as its owner writes it: ``os.readlink`` on Windows gives its long form (``\\?\C:\x``,
    ``\\?\UNC\server\share``)."""
    if path.startswith("\\\\?\\UNC\\"):
        return "\\\\" + path[8:]
    return path.removeprefix("\\\\?\\")


def plan(repo: Path) -> Plan:
    """What install would do in ``repo``: ok (the hook is there), write (none), update (the brain's, older or not
    executable: git would skip it), foreign (another hook, a program or a text of any encoding, or a link to anything but
    the brain's hook as it is, which a write would change where it points: left), error (not a git checkout, or one that
    git or the system does not let read)."""
    r = _git(repo, "rev-parse", "--path-format=absolute", "--git-path", "hooks")
    if r.returncode:
        why = next((ln.strip() for ln in r.stderr.splitlines() if ln.strip()), "")   # another user's checkout, say
        none = not why or "not a git repository" in why
        return Plan(str(repo), state="error", error="not a git checkout" if none else why)
    first, _, rest = r.stdout.strip().partition("\n")
    if first.startswith("--path-format"):   # git before 2.31 prints the option back, then the path from ``repo``
        first = str(Path(repo).absolute() / rest.strip())
    f = Path(first) / NAME
    try:
        current = f.read_bytes().decode("utf-8", errors="replace").replace("\r\n", "\n")
    except FileNotFoundError:
        if f.is_symlink():
            return Plan(str(repo), f.as_posix(), "foreign", f"a link to {_plain(os.readlink(f))}, which is missing")
        return Plan(str(repo), f.as_posix(), "write")
    except OSError as exc:
        return Plan(str(repo), f.as_posix(), "error", error=f"{f.as_posix()}: {exc}")
    if MARKER not in current:
        return Plan(str(repo), f.as_posix(), "foreign")
    runs = os.name != "posix" or os.access(f, os.X_OK)
    if current == HOOK and runs:
        return Plan(str(repo), f.as_posix(), "ok")
    if f.is_symlink():
        what = "an older hook of the brain's" if current != HOOK else "the brain's hook, not executable"
        return Plan(str(repo), f.as_posix(), "foreign", f"a link to {_plain(os.readlink(f))}, {what}")
    return Plan(str(repo), f.as_posix(), "update")


def apply(p: Plan) -> None:
    """The hook written (LF endings, executable): OSError when it cannot be."""
    f = Path(p.file)
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(f, "w", encoding="utf-8", newline="\n") as out:
        out.write(HOOK)
    f.chmod(0o755)


def install(repos: list[Path], do_apply: bool = False, as_json: bool = False) -> int:
    """``brain prepush install``: each repo's plan, written with ``do_apply``; 1 when one is an error or foreign."""
    plans = []
    for p in (plan(r) for r in repos):
        if do_apply and p.state in ("write", "update"):
            try:
                apply(p)
            except OSError as exc:
                p = Plan(p.repo, p.file, "error", error=f"{p.file}: {exc}")
        plans.append(p)
    rc = 1 if any(p.state in ("error", "foreign") for p in plans) else 0
    if as_json:
        print(json.dumps([{"repo": p.repo, "file": p.file, "state": p.state, "error": p.error,
                           "applied": do_apply and p.state in ("write", "update")} for p in plans], indent=1))
    else:
        print("\n".join(p.line(do_apply) for p in plans))
    return rc


# --- the audit of main's first-parent history ---

@dataclass(frozen=True)
class Commit:
    sha: str
    parents: int
    subject: str
    at: str

    @property
    def from_pr(self) -> bool:
        return (self.parents >= 2 and bool(PR_MERGE.match(self.subject))) or (self.parents <= 1
                                                                              and bool(SQUASH.search(self.subject)))


def branch_of(repo: Path) -> str:
    """The ref the audit reads: the remote's default branch (origin/HEAD), else origin/main, origin/master, main,
    master; '' when none exists."""
    head = _git(repo, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD").stdout.strip()
    for ref in ([head] if head else []) + ["origin/main", "origin/master", "main", "master"]:
        if _git(repo, "rev-parse", "-q", "--verify", f"{ref}^{{commit}}").returncode == 0:
            return ref
    return ""


def audit(repo: Path, since: str = "", now: datetime | None = None,
          fetch: bool = True) -> tuple[str, list[Commit], list[Commit]]:
    """(the ref read, its first-parent commits since ``since`` (a day; ``AUDIT_DAYS`` back by default), the ones
    that are neither a pull request's merge nor a squash naming its pull request), origin fetched first (``fetch``).
    It reads subjects: a direct push whose subject imitates a PR's passes, as a forged commit would pass any
    client-side reader. ValueError for a day that is not one, or a repo with no default branch."""
    if since and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", since):
        raise ValueError(f"--since {since!r}: a day, YYYY-MM-DD")
    day = since or ((now or datetime.now(timezone.utc)) - timedelta(days=AUDIT_DAYS)).strftime("%Y-%m-%d")
    if fetch and _git(repo, "remote").stdout.split().count("origin"):
        try:   # the remote's main as it is now; offline, the last fetch's (said by the ref's tip, not an error)
            _git(repo, "fetch", "-q", "origin")
        except subprocess.TimeoutExpired:
            pass
    ref = branch_of(repo)
    if not ref:
        raise ValueError(f"{repo}: no main or master branch to audit")
    r = _git(repo, "log", "--first-parent", f"--since={day}T00:00:00Z", "--format=%H%x00%P%x00%cI%x00%s", ref)
    if r.returncode:
        raise ValueError(f"git log {ref}: {r.stderr.strip()[:200]}")
    commits = []
    for line in r.stdout.splitlines():
        parts = line.split("\0")
        if len(parts) == 4:
            commits.append(Commit(parts[0], len(parts[1].split()), parts[3], parts[2]))
    return ref, commits, [c for c in commits if not c.from_pr]


def audit_lines(repo: Path, since: str = "") -> tuple[int, list[str]]:
    """``brain check --history``'s lines: one error per commit not from a pull request, then the summary."""
    try:
        ref, commits, bad = audit(repo, since)
    except ValueError as exc:
        return 1, [f"error: history: {exc}"]
    except subprocess.TimeoutExpired as exc:
        return 1, [f"error: history: git did not answer in {exc.timeout:.0f} s ({' '.join(exc.cmd[3:5])})"]
    lines = [f"error: history: {c.sha[:10]} {c.at[:10]} on {ref} came from no pull request (not a « Merge pull "
             f"request #N » nor a squash naming its PR): {c.subject[:80]}" for c in bad]
    lines.append(f"history  {len(commits)} first-parent commit(s) of {ref} since {since or f'{AUDIT_DAYS} days'}: "
                 + (f"{len(bad)} not from a pull request" if bad else "each from a pull request"))
    return (1 if bad else 0), lines
