"""Action records (AR) from git and gh commands: parse the command, ask the local repo (never the network), build
the AR. Used live by the PostToolUse hook and afterwards on transcripts (``brain record ar --from-transcript``).

What counts as evidence:
- commit: HEAD of the resolved repo, committed less than 15 minutes before the hook runs; on a transcript (the tool
  output rarely shows the SHA: ``git commit -q``), the one commit of the repo's history whose committer date falls
  within the tool call and whose subject is written in the command;
- push: the refs git printed (``src -> dst``), the tool's ``gitOperation.push``, or GitHub's
  ``remote: .../pull/new/<branch>`` line; a command that only mentions ``git push`` (in a commit message, say)
  records nothing;
- pull request: the PR URL gh printed, the tool's ``gitOperation.pr``, or the number given to ``gh pr merge``;
- tag: a ``git tag <name>`` that creates a tag;
- ADR: a ``## YYYY-MM-DD — title`` heading the commit added to notes/decisions.md or notes/scientific_decisions.md.

Each AR is signed: ``actor``, the agent and the client that made the action, and what that name rests on
(brain.actor).

The repo is the command's ``git -C <dir>`` or last ``cd <dir>``, else the hook's cwd. On a transcript, a folder that
is gone (a removed worktree) is replaced by the repo of its nearest existing parent, and what only the local repo
could tell (a push's SHA, a repo name) is left out rather than read from today's state.

A lookup git does not end in time is not an empty answer (:class:`GitTimeout`). In a transcript, the action it would
have confirmed is left out whole, never recorded without its items or ADRs, and said (:class:`Late`): in the history's
``late``, which ``brain record backfill`` reports, else on stderr. The live hook, which alone sees some commits (a
message in a file, a branch deleted since), records the commit it knows without its items, says so in
ledger/errors.log, and the backfill completes it (:func:`completed`) when nothing recorded it before. The hook's lookups
share ``HOOK_S`` seconds, each operation of the call its part (:meth:`_Waits.share`), since a tag or a push without
output is recorded by the hook or never; what was late is looked up again in the time the others left
(:func:`_in_turn`). The session goes on beside its hook, and may switch branch: the branch and the commit an operation
was made on are read once, before any lookup (:func:`_head`). A transcript's lookups, which no session waits on, have
``REPLAY_S`` each.
"""

from __future__ import annotations

import contextlib
import os
import re
import shlex
import subprocess
import sys
import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import actor, diffs, secretscan
from .transcript import iso, iter_records, parse_ts

COMMIT_MAX_AGE_S = 900
HOOK_S = 20.0  # the live hook's lookups, all together (_Waits.share): under the 30 s its harness gives it
PART_S = 4.0  # an operation's part of them at a second try, at least: two lookups of a slow git, which a tag needs
REPLAY_S = 120.0  # one lookup for a transcript read afterwards: a loaded machine took over 5 s, no session waits
# a path read from the top of the checkout, whatever the folder git runs in; a decision log is looked for in that folder
# too, since a project may sit in a folder of its repo
TOP = ":(top)"
LATE_MAX = 3  # late lookups in a row in one folder: its next ones get their usual time (a disk gone, not slow)
LATE_TOTAL_S = 900.0  # what the late lookups of a run may cost in all: past it, every one gets its usual time
_SEP_RE = re.compile(r"&&|\|\||;|\||\n")
_ASSIGN_RE = re.compile(r"^\s*(?:export\s+|\$env:)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(\"[^\"]*\"|'[^']*'|\S+)\s*$")
_CD_RE = re.compile(r"^\s*(?:cd|pushd|Set-Location|Push-Location|sl)\s+(?:-Path\s+|-LiteralPath\s+)?(\"[^\"]*\"|'[^']*'|\S+)\s*$", re.I)
_GIT_RE = re.compile(
    r"^\s*(?:[A-Za-z_][A-Za-z0-9_]*=\S+\s+)*git((?:\s+(?:-C\s+(?:\"[^\"]*\"|'[^']*'|\S+)|-c\s+\S+|--no-pager|--git-dir=\S+|--work-tree=\S+))*)\s+(commit|push|tag)\b(.*)$"
)
_GIT_C_RE = re.compile(r"-C\s+(\"[^\"]*\"|'[^']*'|\S+)")
_GH_RE = re.compile(r"^\s*gh\s+pr\s+(create|merge)\b(.*)$")
_PR_URL_RE = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)")
_REF_RE = re.compile(r"^\s*[+*-]?\s*(\[[^\]]+\]|[0-9a-f]{7,40}\.\.\.?([0-9a-f]{7,40}))\s+(\S+)\s+->\s+(\S+)", re.M)
_TO_RE = re.compile(r"^To\s+(\S+)", re.M)
_ESCAPED_RE = re.compile(r"\\([\\\"`$])")
_REMOTE_RE = re.compile(r"^(?:(?!file:)[a-z][a-z0-9+.\-]*://[^/\s]+/|[\w.-]+@[\w.-]+:/?)(?:[\w.-]+/)*?"
                        r"([\w.-]+/[\w.-]+?)(?:\.git)?/?$")
_PULL_NEW_RE = re.compile(r"^remote:\s+https://github\.com/([\w.-]+/[\w.-]+)/pull/new/(\S+)", re.M)
_ADR_HEAD_RE = re.compile(r"^\+##\s+(\d{4}-\d{2}-\d{2})\s*[—:\-]*\s*(.*?)\s*$")
_NODE_RE = re.compile(r"^- \{id:\s*([A-Za-z0-9_.-]+)")
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def slug(text: str, maxlen: int = 48) -> str:
    """research_graph's slug (``research_graph.sync._slug``): ADR ids must match the ones it generates."""
    s = _SLUG_RE.sub("-", text.lower()).strip("-")
    return s[:maxlen].strip("-") or "entry"


def _unquote(s: str) -> str:
    s = s.strip()
    return s[1:-1] if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'" else s


def _expand(word: str, env: dict[str, str]) -> str:
    def sub(m):
        name = m.group(1) or m.group(2) or m.group(3)
        return env.get(name, os.environ.get(name, m.group(0)))
    return re.sub(r"\$\{([A-Za-z_]\w*)\}|\$env:([A-Za-z_]\w*)|\$([A-Za-z_]\w*)", sub, word)


def norm_dir(word: str, base: str | Path | None, env: dict[str, str] | None = None,
             exists: bool = True) -> Path | None:
    """A folder named in a command, made absolute against ``base``; None when it cannot be resolved (or, with
    ``exists``, is not there)."""
    p = _expand(_unquote(word), env or {})
    if "$" in p or "%" in p or "`" in p:
        return None
    p = os.path.expanduser(p)
    m = re.match(r"^/([a-zA-Z])(/.*)?$", p)
    if os.name == "nt" and m:  # Git Bash /d/work -> D:/work
        p = f"{m.group(1).upper()}:{m.group(2) or '/'}"
    if not os.path.isabs(p) and base is None:
        return None
    path = Path(p) if os.path.isabs(p) else Path(base) / p
    if not exists:
        return Path(os.path.normpath(path))
    try:
        return path.resolve() if path.is_dir() else None
    except OSError:
        return None


def parse_command(command: str, cwd: str | Path) -> list[dict]:
    """Git and gh operations in a shell command, each with the folder it runs in (``dir``, an existing one) and the
    folder the command named (``path``, which may be gone since; None when a variable is unknown).

    [{"op": "commit"|"push"|"tag"|"pr-create"|"pr-merge", "dir": Path, "path": Path | None, "args": str}]"""
    env: dict[str, str] = {}
    here = want = Path(cwd)
    ops: list[dict] = []
    for seg in _SEP_RE.split(command or ""):
        if not seg.strip():
            continue
        m = _ASSIGN_RE.match(seg)
        if m and not seg.strip().startswith("git"):
            env[m.group(1)] = _expand(_unquote(m.group(2)), env)
            continue
        m = _CD_RE.match(seg)
        if m:
            d = norm_dir(m.group(1), here, env)
            if d:
                here = d
            want = norm_dir(m.group(1), want, env, exists=False)
            continue
        m = _GIT_RE.match(seg)
        if m:
            d, p = here, want
            for c in _GIT_C_RE.findall(m.group(1)):
                d = norm_dir(c, d, env) or d
                p = norm_dir(c, p, env, exists=False)
            ops.append({"op": m.group(2), "dir": d, "path": p, "args": m.group(3).strip()})
            continue
        m = _GH_RE.match(seg)
        if m:
            ops.append({"op": f"pr-{m.group(1)}", "dir": here, "path": want,
                        "args": _expand(m.group(2).strip(), env)})
    return ops


def replay_dir(path: Path | None, history: "History | None" = None) -> Path | None:
    """For a command read in a transcript: the work tree of the folder it named, else of its nearest existing parent
    (a removed worktree's commits live in its main checkout); None when no repo holds it."""
    if path is None:
        return None
    for p in (path, *path.parents):
        if p.is_dir():
            return history.top(p) if history else _top(p)
    return None


class GitTimeout(Exception):
    """A git lookup that did not end in its time: too slow, which is not the "no such commit" of an empty answer.
    ``kept``: the ARs that stand without it. ``lost``: no transcript gives the action back, and the options of the
    command that records it by hand."""

    def __init__(self, why: str, kept: list[dict] | None = None, lost: str = "") -> None:
        super().__init__(why)
        self.kept, self.lost = kept or [], lost


@dataclass(frozen=True)
class Late:
    """An action left out because a lookup did not end in its time: the call's time, the operation, the lookup."""
    at: str
    op: str
    why: str


@dataclass
class _Waits:
    """The time the lookups of one run have: ``each``, or all together until ``end`` (a monotonic time), those of the
    operation under way until ``until``."""
    each: float = 0.0
    end: float | None = None
    until: float | None = None
    late: dict[str, int] = field(default_factory=dict)   # folder -> its late lookups in a row
    names: dict[str, str] = field(default_factory=dict)   # folder -> its repo's name (_named), asked once
    lost: float = 0.0   # what the late ones cost so far

    def share(self, left: int, least: float = 0.0) -> None:
        """An operation starts, ``left`` of them still to do, itself included: of the time they share, its lookups have
        one part, of ``least`` seconds at least while there is time; what it does not use goes to the next ones."""
        if self.end is not None:
            now = time.monotonic()
            self.until = min(self.end, now + max(least, (self.end - now) / left))

    def of(self, d: str, timeout: float) -> float:
        if self.end is not None:
            return (self.end if self.until is None else self.until) - time.monotonic()
        patient = self.late.get(d, 0) < LATE_MAX and self.lost < LATE_TOTAL_S
        return max(timeout, self.each) if patient else timeout


_WAITS: ContextVar[_Waits | None] = ContextVar("brain_git_waits", default=None)


@contextlib.contextmanager
def waiting(each: float = 0.0, total: float | None = None):
    """Inside, every :func:`git` lookup has ``each`` seconds (its own ``timeout`` when longer), or they share ``total``
    seconds, and one that does not end in time raises :class:`GitTimeout`. A run already open keeps its own times."""
    if _WAITS.get() is not None:
        yield
        return
    token = _WAITS.set(_Waits(each, None if total is None else time.monotonic() + total))
    try:
        yield
    finally:
        _WAITS.reset(token)


def git(d: str | Path, *args: str, timeout: float = 5) -> str:
    """Output of a local git command in ``d`` ('' on any failure, no answer within ``timeout`` included: a session may
    wait on it); no prompt, no pager. Inside :func:`waiting`, its times, and no answer in time is a
    :class:`GitTimeout`."""
    waits = _WAITS.get()
    wait = waits.of(str(d), timeout) if waits else timeout
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_PAGER="cat", LC_ALL="C")
    try:
        if wait <= 0:
            raise subprocess.TimeoutExpired("git", 0)
        out = subprocess.run(["git", "-C", str(d), *args], capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=wait, env=env, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as exc:
        if waits is None:
            return ""
        waits.late[str(d)] = waits.late.get(str(d), 0) + 1
        waits.lost += max(wait, 0)
        rest = list(args)
        while rest[:1] == ["-c"]:   # the command is named, not its settings (brain.diffs' argv)
            rest = rest[2:]
        raise GitTimeout(f"git {''.join(rest[:1])} in {d}: no answer in {max(wait, 0):.0f} s") from exc
    except (OSError, subprocess.SubprocessError):
        return ""
    if waits:
        waits.late.pop(str(d), None)
    return out.stdout.strip() if out.returncode == 0 else ""


def remote_repo(url: str) -> str:
    """owner/name of a remote URL (https://, ssh://, git@host:), credentials stripped; '' for a local path or
    file:// (a clone of a folder is not a published repo)."""
    m = _REMOTE_RE.match(secretscan.strip_url_credentials(url))
    return m.group(1) if m else ""


def repo_name(d: str | Path) -> str:
    """owner/name of the origin remote, else the repo folder's name."""
    name = remote_repo(git(d, "remote", "get-url", "origin"))
    if name:
        return name
    top = git(d, "rev-parse", "--show-toplevel")
    return Path(top).name if top else Path(d).name


def _key(text: str) -> str:
    return slug(text.split("/")[-1], 32)


def _session(meta: dict) -> dict:
    s = {"id": meta.get("session_id") or "unknown", "tool": meta.get("tool") or "claude-code"}
    for k in ("model", "version", "effort", "permission_mode", "surface", "agent"):
        if meta.get(k):
            s[k] = str(meta[k])
    return s


def make_ar(kind: str, key: str, at: str, meta: dict, source: str, tool_use_id: str = "", **fields) -> dict:
    rec = {"v": 1, "id": f"ar-{at[:10]}-{kind}-{slug(key, 64)}", "kind": kind, "at": at}
    rec.update({k: v for k, v in fields.items() if v not in (None, "", [], {})})
    rec["session"] = _session(meta)
    rec["source"] = source
    rec["actor"] = actor.of(meta.get("client", rec["session"]["tool"]), actor.known_by(source),
                            rec["session"].get("version"))
    if tool_use_id:
        rec["tool_use_id"] = tool_use_id
    cleaned, _ = secretscan.clean(rec)
    return cleaned


def changed_items(d: str | Path, sha: str) -> list[str]:
    """WorkItem, Milestone and Spec ids whose node blocks a commit changed in any notes/graph/nodes/*.yaml."""
    diff = git(d, *diffs.argv("show", "--format=", "-U0", sha, "--", f"{TOP}*nodes/*.yaml"))
    items: list[str] = []
    lines_by_file: dict[str, list[int]] = {}
    for f in diffs.parse(diff):   # brain.diffs: the engine's one reader (a merge's combined diff included)
        if f.new:
            spans = lines_by_file.setdefault(f.new, [])
            for h in f.hunks:
                spans.extend(range(h.new_start, h.new_start + max(h.new_count, 1)))
    for f, numbers in lines_by_file.items():
        text = git(d, "show", f"{sha}:{f}")
        owner, block_of = None, {}
        for i, line in enumerate(text.splitlines(), 1):
            m = _NODE_RE.match(line)
            if m:
                owner = m.group(1)
            elif line.startswith("#") or (line and not line.startswith(" ")):
                owner = None
            block_of[i] = owner
        for n in numbers:
            nid = block_of.get(n)
            if nid and re.match(r"^(wi|ms|spec)-[a-z0-9-]+$", nid) and nid not in items:
                items.append(nid)
    return items


def added_adrs(d: str | Path, sha: str) -> list[dict]:
    """ADR and SDR headings a commit added to notes/decisions.md or notes/scientific_decisions.md, and the fragments it
    added to their folders (notes/decisions/<id>.md, research_graph.fragments), each named by its own id."""
    from research_graph import fragments as frags
    out = []
    for fname, kind in (("notes/decisions.md", "adr"), ("notes/scientific_decisions.md", "sdr")):
        diff = git(d, *diffs.argv("show", "--format=", "-U0", sha, "--", TOP + fname, fname))
        for line in diffs.lines(diffs.parse(diff), "+"):
            m = _ADR_HEAD_RE.match(line)
            if m:
                date, title = m.group(1), m.group(2)
                out.append({"id": f"{kind}-{date}-{slug(title) if title else 'entry'}", "title": title[:120],
                            "file": fname})
        folder = fname[:-3] + "/"
        added = git(d, "show", "--format=", "--name-only", "--diff-filter=A", sha, "--", TOP + folder, folder)
        for rel in (x.strip() for x in (added or "").splitlines()):
            frag = frags.from_text(Path(rel), git(d, "show", f"{sha}:{rel}") or "") if rel.endswith(".md") else None
            if frag is not None and frag.heading:
                out.append({"id": frag.id, "title": frag.heading[1][:120], "file": rel})
    return out


_ORIGIN_RE = re.compile(r'^\[remote "origin"\][^\[]*?^\s*url\s*=\s*(\S+)', re.M)
# What only git resolves: a URL it rewrites or resets, another file that may hold the origin.
_UNSURE_RE = re.compile(r"insteadof|include|worktreeconfig|^[ \t]*url[ \t]*=[ \t]*$", re.I | re.M)
_SECTION_RE = re.compile(r'\s*\[\s*([\w-]+)(?:\s+"([^"]*)")?\s*(?:\.[^\]]*)?\]')
_KEY_RE = re.compile(r"^\s*(insteadof|path)\s*=(.*)", re.I)
# a value read as git reads it: quoted whole or not at all, a comment after it, no escape but a backslash's
_VALUE_RE = re.compile(r'\s*(?:"((?:[^"\\]|\\\\)*)"|((?:[^"\\;#]|\\\\)*))\s*(?:[;#].*)?')


def _git_folders(d: Path) -> tuple[Path, Path, Path]:
    """(the top folder of the checkout ``d`` is in, its git folder, the one that holds its configuration), read in the
    files alone: a worktree, a submodule and a git folder kept apart have a ``.git`` file. OSError or ValueError when
    they do not say it, and for a folder that is gone: the checkout around it is another one."""
    if not d.is_dir():
        raise FileNotFoundError(f"no folder {d}")
    d = d.resolve()
    top = next((p for p in (d, *d.parents) if (p / ".git").exists() or (p / "HEAD").is_file()), d)
    if not (top / ".git").exists():   # a bare repo, maybe inside another one's checkout, or no repo at all
        raise FileNotFoundError(f"no checkout around {d}")
    own = top / ".git"
    if own.is_file():
        own = top / own.read_text(encoding="utf-8").partition("gitdir:")[2].strip()
    common = own / "commondir"
    return top, own, own / common.read_text(encoding="utf-8").strip() if common.is_file() else own


def _user_rewrites() -> list[tuple[str | None, str]]:
    """The (base, insteadOf) pairs of the user's own git configuration (GIT_CONFIG_GLOBAL, else ~/.gitconfig and the XDG
    one) and of the files it includes, whatever their condition; the base None for one only git can read. OSError when a
    file that is there does not read. The system's configuration is not looked at: only git knows where it is."""
    own, home = os.environ.get("GIT_CONFIG_GLOBAL"), Path(os.environ.get("HOME") or os.path.expanduser("~"))
    todo = [Path(own)] if own else [
        home / ".gitconfig", Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "git" / "config"]
    seen: set[Path] = set()
    out: list[tuple[str | None, str]] = []
    while todo:
        f = todo.pop()
        if f in seen or not f.is_file():
            continue
        seen.add(f)
        section, base = "", None
        for line in f.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            if line.lstrip().startswith(("#", ";")):
                continue
            head = _SECTION_RE.match(line)
            if head:
                section, base = head.group(1).lower(), head.group(2)
            m = _KEY_RE.match(line[head.end():] if head else line)
            included = section in ("include", "includeif")
            if not m or m.group(1).lower() == "path" and not included:
                continue
            read = _VALUE_RE.fullmatch(m.group(2))
            value = (read.group(1) or read.group(2) or "").strip().replace("\\\\", "\\") if read else ""
            if not read:   # any URL may be rewritten by it
                out.append((None, ""))
            elif included:
                todo.append(f.parent / (home / value[2:] if value.startswith("~/") else value))
            else:
                out.append((base if section == "url" else None, value))
    return out


def name_in_files(d: Path) -> str:
    """:func:`repo_name` read in the checkout's own files, without git; '' when they do not say it for sure: an action
    under a wrong name would be dropped by the backfill, for good."""
    try:
        top, _, holds = _git_folders(d)
        config, rewrites = (holds / "config").read_text(encoding="utf-8"), _user_rewrites()
    except (OSError, ValueError):
        return ""
    m = _ORIGIN_RE.search(config)
    url = m.group(1) if m else ""
    name = remote_repo(url)
    if _UNSURE_RE.search(config) or not name and "origin" in config.lower():   # quoted, or spelled another way
        return ""
    for base, old in rewrites if url else ():   # git applies one of them at most: none may change the name
        if url.startswith(old) and (base is None or remote_repo(base + url[len(old):]) != name):
            return ""
    return name or top.name


def _named(d: Path) -> str:
    """:func:`repo_name`, once for the operations of a call, or :func:`name_in_files` when git is too slow to say it;
    the :class:`GitTimeout` when they do not say it either."""
    waits = _WAITS.get()
    known = waits.names if waits else {}
    if str(d) in known:
        return known[str(d)]
    try:
        name = repo_name(d)
    except GitTimeout:
        name = name_in_files(d)
        if not name:
            raise
    if "/" in name:   # a folder's name may stand for a git that failed: asked again
        known[str(d)] = name
    return name


def _ref(folder: Path, name: str) -> str:
    """The SHA the ref ``name`` holds, in its own file or in packed-refs; '' when neither says it."""
    if (folder / name).is_file():
        return (folder / name).read_text(encoding="utf-8").strip()
    packed = folder / "packed-refs"
    lines = packed.read_text(encoding="utf-8").splitlines() if packed.is_file() else []
    return next((line.partition(" ")[0] for line in lines if line.partition(" ")[2] == name), "")


def _head(d: Path) -> dict[str, str]:
    """HEAD's ``branch`` ("HEAD" when on none) and ``sha`` ('' in a repo without a commit, or no repo), read in the git
    folder's files, at once; asked of git when they do not say both (refs kept in another format)."""
    try:
        _, own, shared = _git_folders(d)
        to = os.readlink(own / "HEAD").replace(os.sep, "/") if (own / "HEAD").is_symlink() else ""   # core.preferSymlinkRefs
        head = f"ref: {to}" if to.startswith("refs/") else (own / "HEAD").read_text(encoding="utf-8").strip()
        name = head.removeprefix("ref: ")
        sha = head if name == head else _ref(shared, name)
    except (OSError, ValueError):
        name = head = sha = ""
    if re.fullmatch(r"[0-9a-f]{40,64}", sha):
        return {"branch": "HEAD" if name == head else name.removeprefix("refs/heads/"), "sha": sha}
    sha, _, branch = git(d, "rev-parse", "HEAD", "--abbrev-ref", "HEAD").partition("\n")
    return {"branch": branch, "sha": sha}


def _made_on(op: dict) -> tuple[str, str]:
    """(the branch, the commit) HEAD was on when the hook started; a :class:`GitTimeout` when that was not read in time:
    read now, it could be the session's next ones."""
    if "sha" not in op:
        raise GitTimeout(f"git rev-parse in {op['dir']}: HEAD not read in time")
    return op["branch"], op["sha"]


def _commit(op: dict, at: str, meta: dict, source: str, tuid: str, now: datetime) -> list[dict]:
    d, (branch, sha) = op["dir"], _made_on(op)
    line = git(d, "log", "-1", "--format=%H%x1f%cI%x1f%s", sha) if sha else ""
    if not line:
        return []
    sha, cdate, subject = (line.split("\x1f") + ["", ""])[:3]
    when = parse_ts(cdate)
    if not when or abs((now - when).total_seconds()) > COMMIT_MAX_AGE_S:
        return []
    repo = ""
    try:
        repo = _named(d)
        return _commit_ars(d, sha, when, subject, branch, meta, source, tuid, repo)
    except GitTimeout as exc:   # the commit is known: recorded without items, which is what the backfill completes
        kept = [_commit_ar(repo, sha, iso(when), subject, branch, [], meta, source, tuid)] if repo else []
        raise GitTimeout(f"commit {sha[:10]}, {subject!r}: {exc}", kept) from exc


def _commit_ar(repo: str, sha: str, at: str, subject: str, branch: str, items: list[str], meta: dict, source: str,
               tuid: str) -> dict:
    return make_ar("commit", f"{_key(repo)}-{sha[:10]}", at, meta, source, tuid, repo=repo,
                   branch=branch if branch != "HEAD" else "", sha=sha, subject=subject, items=items)


def completed(ar: dict, dirs: list[Path], sure: bool = True) -> list[dict]:
    """A commit's AR the hook recorded without items, with those it changed and the ARs of the ADRs it added: git may
    have been too slow then. Read in the first of ``dirs``, its repo's checkouts, that holds the commit; as it is when
    the commit touched neither the graph nor a decision log, or when no checkout holds it. Not ``sure`` (git was too
    slow to name them all): one of the others may hold it, a :class:`GitTimeout`."""
    d = next((d for d in dirs if git(d, "rev-parse", "--verify", "-q", f"{ar['sha']}^{{commit}}")), None)
    if d is None and not sure:
        raise GitTimeout(f"commit {ar['sha'][:10]}: the checkouts of {ar['repo']} not all named in time")
    logs = ("notes/decisions*", "notes/scientific_decisions*")
    if d is None or not git(d, "show", "--format=", "--name-only", ar["sha"], "--", f"{TOP}*nodes/*.yaml", *logs,
                            *(TOP + log for log in logs)):
        return [ar]
    meta = {**ar["session"], "session_id": ar["session"]["id"], "client": actor.of_record(ar)["client"]}
    return _commit_ars(d, ar["sha"], parse_ts(ar["at"]), ar.get("subject", ""), ar.get("branch", ""), meta,
                       ar["source"], ar.get("tool_use_id", ""), ar["repo"])


def _commit_ars(d: Path, sha: str, when: datetime, subject: str, branch: str, meta: dict, source: str,
                tuid: str, repo: str = "") -> list[dict]:
    """The commit's AR, with the items it changed, and one AR per ADR it added."""
    repo = repo or repo_name(d)
    at_c = iso(when)
    recs = [_commit_ar(repo, sha, at_c, subject, branch, changed_items(d, sha), meta, source, tuid)]
    for i, adr in enumerate(added_adrs(d, sha)):
        recs.append(make_ar("adr", f"{_key(repo)}-{sha[:10]}-{i}", at_c, meta, source, tuid, repo=repo, sha=sha,
                            adr=adr))
    return recs


class History:
    """The repos' commit histories, for the commits of a transcript: each repo's ``git log --all``, work tree and
    name read once. ``repos`` are searched when the folder a commit ran in is gone (a removed scratchpad worktree:
    its commits are in its main checkout, which the folder's path does not name). A commit in ``recorded`` (SHAs)
    has its ARs already and is skipped. A lookup that did not end in time is remembered as such, never as an empty
    answer, and raised again to each that needs it; ``late`` holds the actions left out for one."""

    def __init__(self, repos: list[Path] | None = None, recorded: set[str] | None = None) -> None:
        self.repos = list(repos or [])
        self.recorded = set(recorded or ())
        self.late: list[Late] = []
        self._read: dict[tuple[str, str], object] = {}

    def _once(self, what: str, d: Path, read):
        """``read(d)``, once per folder: its answer, or the :class:`GitTimeout` it ended in, raised again."""
        key = (what, str(d))
        if key not in self._read:
            try:
                self._read[key] = read(d)
            except GitTimeout as exc:
                self._read[key] = exc
        got = self._read[key]
        if isinstance(got, GitTimeout):
            raise GitTimeout(str(got))
        return got

    def top(self, d: Path) -> Path | None:
        return self._once("top", d, _top)

    def tops(self) -> tuple[list[Path], list[Path]]:
        """(the work trees the commands read so far ran in, the folders whose own git did not name in time)."""
        got = [(d, x) for (what, d), x in self._read.items() if what == "top"]
        return (list(dict.fromkeys(x for _, x in got if isinstance(x, Path))),
                [Path(d) for d, x in got if isinstance(x, GitTimeout)])

    def name(self, d: Path) -> str:
        return self._once("name", d, repo_name)

    def log(self, d: Path) -> list[tuple[str, datetime, str]]:
        """(sha, committer date, subject) of every commit reachable from a ref of the repo at ``d``."""
        return self._once("log", d, _log_all)


def _top(d: Path) -> Path | None:
    top = git(d, "rev-parse", "--show-toplevel")
    return Path(top) if top else None


def _log_all(d: Path) -> list[tuple[str, datetime, str]]:
    out = []
    for line in git(d, "log", "--all", "--format=%H%x1f%cI%x1f%s", timeout=60).splitlines():
        sha, cdate, subject = (line.split("\x1f") + ["", ""])[:3]
        when = parse_ts(cdate)
        if when:
            out.append((sha, when, subject))
    return out


def _unescape(command: str) -> str:
    """A command's text with the shell escapes of a quoted message undone (bash \\\\ \\" \\` \\$ '\\'', PowerShell
    `")."""
    return _ESCAPED_RE.sub(r"\1", command.replace("'\\''", "'")).replace('`"', '"')


def _commit_logged(op: dict, command: str, start: str, end: str, branch: str, meta: dict, source: str, tuid: str,
                   history: History) -> list[dict]:
    """The commits a call read in a transcript made: those of the repo whose committer date is within the call (a
    second of slack) and whose subject the command holds; the known repos are searched when its folder is gone. None
    found while a repo's history did not come in time: :class:`GitTimeout`, not "no commit"."""
    t0, t1 = parse_ts(start), parse_ts(end)
    if not t0 or not t1 or op["path"] is None:
        return []
    text = _unescape(command)
    dirs = [op["dir"]] if op["dir"] else []
    if not op["path"].is_dir():
        dirs += [r for r in history.repos if r != op["dir"]]
    out, seen, late = [], set(), None
    for d in dirs:
        try:
            commits = history.log(d)
        except GitTimeout as exc:   # another repo may hold it
            late = late or exc
            continue
        for sha, when, subject in commits:
            if (sha not in seen and subject and (t0 - when).total_seconds() <= 1 and (when - t1).total_seconds() <= 1
                    and subject in text):
                seen.add(sha)
                if sha not in history.recorded:
                    out += _commit_ars(d, sha, when, subject, branch, meta, source, tuid, history.name(d))
        if seen:
            break
    if late and not seen:
        raise late
    return out


def _quiet_push(op: dict) -> str | None:
    """The branch a push without output (-q, piped) sent, when its remote-tracking ref now equals the local branch:
    a local check, right after the command."""
    words = [_unquote(w) for w in op["args"].split() if not w.startswith("-") and not re.match(r"^\d?[<>]|&", w)]
    remote = words[0] if words else "origin"
    branch = words[1].split(":")[-1].lstrip("+") if len(words) > 1 else "HEAD"
    if branch == "HEAD":
        branch, _ = _made_on(op)
    if not branch or branch == "HEAD" or not re.fullmatch(r"[\w./-]+", branch + remote):
        return None
    op["to"] = branch
    local = op["sha"] if branch == op.get("branch") else git(op["dir"], "rev-parse", f"refs/heads/{branch}")
    tracking = git(op["dir"], "rev-parse", f"refs/remotes/{remote}/{branch}")
    return branch if local and local == tracking else None


def _repo_by_hand(d: Path) -> str:
    """The --repo of a command that records an action of ``d`` by hand, which the record needs: the name known by now or
    the one in the checkout's files (git was too slow), else OWNER/NAME, for the reader to fill in."""
    waits = _WAITS.get()
    name = (waits.names.get(str(d)) if waits else "") or name_in_files(d) or "OWNER/NAME"
    return f"--repo {shlex.quote(name)}"


def _by_hand(op: dict, repo: str = "") -> str:
    """The options that record a quiet push by hand, into ``repo`` when git printed it."""
    return (f"--repo {shlex.quote(repo)}" if repo else _repo_by_hand(op["dir"])) + " --kind push" + (
        f" --branch {shlex.quote(op['to'])}" if op.get("to") else "")


def _pushed_sha(op: dict, branch: str) -> str:
    """The SHA a push sent, '' when git is too slow to say: what git printed is the evidence, the SHA a detail."""
    if branch == op.get("branch"):
        return op["sha"]
    try:
        return git(op["dir"], "rev-parse", branch)
    except GitTimeout:
        return ""


def _push(op: dict, output: str, git_op: dict, at: str, meta: dict, source: str, tuid: str) -> list[dict]:
    refs = [f"{m[2]} -> {m[3]}" for m in _REF_RE.findall(output)]
    heads = [m[1] for m in _REF_RE.findall(output) if m[1]]
    pushed = (git_op.get("push") or {}).get("branch") if isinstance(git_op.get("push"), dict) else None
    new = _PULL_NEW_RE.search(output)
    if not refs and not pushed and new:
        pushed = new.group(2)
    to = _TO_RE.search(output)
    repo = (remote_repo(to.group(1)) if to else "") or (new.group(1) if new else "")
    quiet = not refs and not pushed and source == "hook"   # nothing printed names it: no transcript shows it either
    try:
        pushed = _quiet_push(op) if quiet else pushed
        if not refs and not pushed:
            return []
        repo = repo or ((_named if source == "hook" else repo_name)(op["dir"]) if op["dir"] else "")
    except GitTimeout as exc:
        raise GitTimeout(str(exc), lost=_by_hand(op, repo) if quiet else "") from exc
    if not repo:
        return []
    branch = pushed or (refs[0].split(" -> ")[-1] if refs else "")
    sha = heads[0] if heads else _pushed_sha(op, branch) if branch and source == "hook" else ""
    key = f"{_key(repo)}-{slug(branch, 24)}-{(sha or tuid[-8:] or at[11:19]).lower()[:10]}"
    return [make_ar("push", key, at, meta, source, tuid, repo=repo, branch=branch,
                sha=sha if re.fullmatch(r"[0-9a-f]{7,40}", sha or "") else "", refs=refs)]


def _pr(op: dict, output: str, git_op: dict, at: str, meta: dict, source: str, tuid: str) -> list[dict]:
    action = "created" if op["op"] == "pr-create" else "merged"
    gpr = git_op.get("pr") if isinstance(git_op.get("pr"), dict) else {}
    if gpr.get("action") not in (None, action):  # a chain like create && merge: the operation is the other one
        gpr = {}
    url, repo, number = gpr.get("url", ""), "", gpr.get("number")
    explicit = re.match(r"(\d+)\b", op["args"]) if action == "merged" else None
    m = _PR_URL_RE.search(url) or _PR_URL_RE.search(op["args"]) or _PR_URL_RE.search(output)
    if explicit:
        number = int(explicit.group(1))
        if m and int(m.group(2)) != number:
            m = None
    if m:
        repo, number, url = m.group(1), int(m.group(2)), url or m.group(0)
    if not number:
        return []
    r = re.search(r"(?:--repo|-R)[=\s]+(\S+)", op["args"])
    named = _unquote(r.group(1)) if r else ""
    if not repo and re.search(r"[$%`]", named):  # a variable the command does not set (a function's $1)
        return []
    repo = repo or named or (repo_name(op["dir"]) if op["dir"] else "")
    if not repo:
        return []
    pr = {"number": int(number), "url": url, "action": action} if url else {"number": int(number), "action": action}
    return [make_ar("pr", f"{_key(repo)}-{number}-{action}", at, meta, source, tuid, repo=repo, pr=pr)]


def _tag(op: dict, at: str, meta: dict, source: str, tuid: str) -> list[dict]:
    words = op["args"].split()
    if not words or any(w in ("-l", "--list", "-d", "--delete", "-v", "--verify", "--contains") for w in words):
        return []
    name, skip = "", False
    for w in words:
        if skip:
            skip = False
            continue
        if w in ("-m", "-F", "-u", "--message", "--file", "--local-user"):
            skip = True
            continue
        if not w.startswith("-"):
            name = _unquote(w)
            break
    try:
        sha = git(op["dir"], "rev-parse", f"{name}^{{commit}}") if name else ""
        if not sha:
            return []
        repo = _named(op["dir"])
    except GitTimeout as exc:   # the live hook alone records a tag
        raise GitTimeout(str(exc), lost=f"{_repo_by_hand(op['dir'])} --kind tag --tag {shlex.quote(name)}") from exc
    return [make_ar("tag", f"{_key(repo)}-{slug(name, 32)}", at, meta, source, tuid, repo=repo, tag=name, sha=sha)]


def _in_time(op: dict, ars_of, history: History | None, replay: bool) -> tuple[list[dict], GitTimeout | None]:
    """(the operation's ARs, None) or (those that stand, the lookup that did not end in time). A folder read in a
    transcript (``replay``) that git was too slow to resolve costs a push or a pull request nothing when the output
    names its repo."""
    late = None
    if replay and op["op"] == "tag":   # recorded by the live hook alone
        return [], None
    if replay:
        try:
            op["dir"] = replay_dir(op["path"], history)
        except GitTimeout as exc:
            op["dir"], late = None, exc
            if op["op"] == "commit":
                return [], late
    try:
        found = ars_of(op)
    except GitTimeout as exc:
        return exc.kept, exc
    return found, None if found else late


def _in_turn(ops: list[dict], look, waits: _Waits) -> list[tuple[list[dict], GitTimeout | None]]:
    """``look(op)`` for each operation, in their order. When they share their time (the live hook), one that is late
    puts off, in its folder, those of its kind, which would be late too in so short a part, and the commits, which could
    spend all the time on their items. All of them are then looked up once more in the time left, with parts long enough
    for a tag: after the others, a commit that is recorded already, whose items the backfill gives, and what is in a
    folder late again."""
    got: list = [None] * len(ops)
    late: set[tuple] = set()
    for i, op in enumerate(ops):
        waits.share(len(ops) - i)
        if (op["op"], op["dir"]) not in late and not (op["op"] == "commit" and op["dir"] in (d for _, d in late)):
            got[i] = look(op)
            if got[i][1] and waits.end is not None:
                late.add((op["op"], op["dir"]))
    again = [i for i, x in enumerate(got) if x is None or x[1]] if waits.end is not None else []
    slow: set[Path | None] = set()
    while again:
        known = {op["dir"] for op, x in zip(ops, got) if op["op"] == "commit" and x and x[0]}
        i = min(again, key=lambda i: (ops[i]["dir"] in slow, ops[i]["op"] == "commit" and ops[i]["dir"] in known))
        waits.share(len(again), PART_S)
        again.remove(i)
        found = look(ops[i])
        if found == ([], None) and got[i] is None and ops[i]["op"] == "push":   # looked at so late, nobody can say
            found = [], GitTimeout(f"git rev-parse in {ops[i]['dir']}: looked up too late", lost=_by_hand(ops[i]))
        elif found[1]:
            slow.add(ops[i]["dir"])
        if found[0] or got[i] is None:   # nothing found this late says nothing: the repo has moved on
            got[i] = found
    return got


def _say_late(late: Late, source: str, kept: bool = False, lost: str = "") -> None:
    """A late lookup no history collects: in ledger/errors.log for the hook, whose stderr nobody reads, else on
    stderr."""
    text = f"{late.op} of {late.at} {'recorded without its items' if kept else 'not recorded'}: {late.why}"
    if source == "hook":
        from .capture import _log_error  # loaded on a late lookup only: capture imports this module

        after = ("brain record backfill completes it, unless brain record ar --import records it first" if kept else
                 f"no transcript shows it: if it was made, brain record ar {lost}, by hand" if lost else
                 "brain record backfill looks for it in the transcript"
                 + ", which gives back a commit only when its message is in the command" * (late.op == "commit"))
        _log_error("capture git", GitTimeout(f"{text} ({after})"))
    else:
        print(f"brain: {text}; run it again", file=sys.stderr)


def from_tool_call(command: str, cwd: str | Path, response, meta: dict, at: str | None = None,
                   tool_use_id: str = "", source: str = "hook", family: str = "",
                   now: datetime | None = None, started: str = "", branch: str = "",
                   history: History | None = None) -> list[dict]:
    """ARs for one Bash or PowerShell call. ``family`` limits to 'git' or 'gh' operations (one hook each). A call
    read in a transcript (``source`` transcript) finds its commits in the repos' ``history`` when it is given,
    ``started`` being the time of the call and ``branch`` the session's. An operation whose lookups did not end in
    time gives no AR (a commit the hook knows: its AR without items); it goes to ``history.late``, or is said
    (:func:`_say_late`)."""
    now = now or datetime.now(timezone.utc)
    at = at or iso(now)
    resp = response if isinstance(response, dict) else {"stdout": str(response or "")}
    output = f"{resp.get('stdout', '')}\n{resp.get('stderr', '')}"
    git_op = resp.get("gitOperation") if isinstance(resp.get("gitOperation"), dict) else {}

    def ars_of(op: dict) -> list[dict]:
        if op["op"] == "commit" and source == "hook":
            return _commit(op, at, meta, source, tool_use_id, now)
        if op["op"] == "commit" and history is not None:
            moved = source == "transcript" and op["path"] != Path(cwd)
            return _commit_logged(op, command, started or at, at, "" if moved else branch, meta, source,
                                  tool_use_id, history)
        if op["op"] == "push":
            return _push(op, output, git_op, at, meta, source, tool_use_id)
        if op["op"] == "tag" and source == "hook":
            return _tag(op, at, meta, source, tool_use_id)
        return _pr(op, output, git_op, at, meta, source, tool_use_id) if op["op"].startswith("pr-") else []

    out: list[dict] = []
    ops = [op for op in parse_command(command, cwd)
           if not family or family == ("gh" if op["op"].startswith("pr-") else "git")]
    heads: dict[Path, dict] = {}
    with waiting(total=HOOK_S) if source == "hook" else waiting(each=REPLAY_S):
        waits = _WAITS.get()
        waits.share(len(ops) + 1)
        for op in ops if source == "hook" else ():
            if op["op"] in ("commit", "push"):
                if op["dir"] not in heads:
                    heads[op["dir"]] = {}
                    with contextlib.suppress(GitTimeout):   # said by the operation that needs it
                        heads[op["dir"]] = _head(op["dir"])
                op.update(heads[op["dir"]])
        got = _in_turn(ops, lambda op: _in_time(op, ars_of, history, source == "transcript"), waits)
    for op, (found, late) in zip(ops, got):
        out += found
        if late and history is not None:
            history.late.append(Late(at, op["op"], str(late)))
        elif late:
            _say_late(Late(at, op["op"], str(late)), source, kept=bool(found), lost=late.lost)
    seen, unique = set(), []
    for r in out:
        if r["id"] not in seen:
            seen.add(r["id"])
            unique.append(r)
    return unique


@waiting(each=REPLAY_S)   # one run for the whole transcript: its late lookups counted together
def from_transcript(path: str | Path, agent: str = "", history: History | None = None) -> list[dict]:
    """ARs recovered from a transcript: pushes, pull requests (created, merged, linked) and the commits the repos'
    history confirms (``_commit_logged``; share one ``History`` across transcripts). Tags need the live hook.
    ``agent`` is the subagent type when the transcript is a subagent's. An action left out because git was too slow is
    in ``history.late`` (said on stderr when no history is given)."""
    uses: dict[str, tuple[str, str, str, str]] = {}
    meta: dict = {"tool": "claude-code", "agent": agent}
    own = history is None
    history = History() if history is None else history
    out: dict[str, dict] = {}
    linked: list[dict] = []
    for rec, _ in iter_records(path):
        t = rec.get("type")
        if rec.get("sessionId"):
            meta["session_id"] = rec["sessionId"]
        if t == "assistant":
            msg = rec.get("message") or {}
            if msg.get("model") and msg.get("model") != "<synthetic>":
                meta.update(model=msg["model"], version=rec.get("version"), effort=rec.get("effort"),
                            surface=rec.get("entrypoint"))
            for b in msg.get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") in ("Bash", "PowerShell"):
                    uses[b.get("id", "")] = ((b.get("input") or {}).get("command", ""), rec.get("cwd") or ".",
                                             rec.get("timestamp") or "", rec.get("gitBranch") or "")
        elif t == "user":
            if rec.get("permissionMode"):
                meta["permission_mode"] = rec["permissionMode"]
            tur = rec.get("toolUseResult")
            content = (rec.get("message") or {}).get("content")
            if not isinstance(tur, dict) or not isinstance(content, list):
                continue
            for b in content:
                if not (isinstance(b, dict) and b.get("type") == "tool_result" and b.get("tool_use_id") in uses):
                    continue
                cmd, cwd, started, branch = uses[b["tool_use_id"]]
                for r in from_tool_call(cmd, cwd, tur, dict(meta), at=_iso_ts(rec.get("timestamp")),
                                        tool_use_id=b["tool_use_id"], source="transcript", started=started,
                                        branch=branch, history=history):
                    out.setdefault(r["id"], r)
        elif t == "pr-link" and rec.get("prRepository") and rec.get("prNumber"):
            linked.append(rec)
    have = {(r.get("repo"), (r.get("pr") or {}).get("number")) for r in out.values() if r["kind"] == "pr"}
    for rec in linked:
        repo, n = rec["prRepository"], int(rec["prNumber"])
        if (repo, n) in have:
            continue
        have.add((repo, n))
        r = make_ar("pr", f"{_key(repo)}-{n}-linked", _iso_ts(rec.get("timestamp")), dict(meta), "transcript",
                repo=repo, pr={"number": n, "url": rec.get("prUrl", ""), "action": "linked"})
        out.setdefault(r["id"], r)
    for late in history.late if own else []:
        _say_late(late, "transcript")
    return sorted(out.values(), key=lambda r: (r["at"], r["id"]))


def _iso_ts(ts: str | None) -> str:
    dt = parse_ts(ts)
    return iso(dt) if dt else iso(datetime.now(timezone.utc))
