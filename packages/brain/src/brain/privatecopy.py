"""The text a push would copy out of a private repo (wi-brain-public-check-host-and-private-text): ``brain check --public
--history`` compares what the commits to push add, their messages and the PR's title and body with the private repos of
the registry that are on this machine, and refuses a passage of

- :data:`SUBJECT_WORDS` words or more of one of their commit subjects (every branch; git's own « Merge ... » and
  « Revert ... » subjects left out);
- :data:`PROSE_WORDS` words or more of one of their documents (the Markdown and text files git tracks, as they are on
  disk; a fenced code block left out: two repos share an idiom, not a secret).

Words are runs of letters and digits, lowercased, as brain.privatetext cuts them, so case, punctuation and line breaks
do not hide a copy; a renamed word in the middle leaves the windows beside it. The sizes are measured on the engine's
own history (docs/guards.md, « Text copied from a private repo »). Their code is not compared.

**A private repo** is a repo of a project of the registry (brain.projects.repos_of) whose checkout is here, but: a repo
of ``public.repos``; one named in ``public.public_names`` (a public third-party tool); the repos of the public repo's
own projects (brain.privateids.own_projects): the planning repo of a public engine describes it in the words its
commits and changelog use, and its rules and notes are brain.privatetext's. One not on this machine is counted, never
compared.

**What is public already** is no leak: a passage the remote's default branch holds, in a file or a commit message, is
dropped. So a private repo that took a template or a licence from the public one refuses nothing.

Everything is compared in memory: no index, no hash and no text is written. A finding names the place in the public
repo and the private repo it comes from, never the passage. A private repo git cannot read stops the check
(:class:`CopyError`): it never passes under a shorter list.
"""

from __future__ import annotations

import io
import re
import subprocess
import tarfile
from dataclasses import dataclass, field
from pathlib import Path

from . import config
from .privatetext import WORD

SUBJECT_WORDS = 8
PROSE_WORDS = 12
PROSE = (".md", ".markdown", ".txt", ".rst")
MAX_FILE = 1_000_000
GIT_SUBJECT = re.compile(r"(?:Merge (?:pull request|branch|branches|remote-tracking branch|tag|commit)\b|Revert \")")
FENCE = re.compile(r"(?ms)^[ \t]*(```+|~~~+)[^\n]*\n.*?(?:^[ \t]*\1[ \t]*$|\Z)")
SUBJECT, DOCUMENT = "a commit subject", "a document"


class CopyError(Exception):
    """A private repo of this machine, or what the public one has published, cannot be read."""


@dataclass(frozen=True)
class Passage:
    """Lines that leave together: a file's added lines in one commit, a message, a PR's text."""
    path: str
    rows: tuple[tuple[int, str], ...]
    commit: str = ""


@dataclass(frozen=True)
class Copy:
    path: str
    line: int
    commit: str
    what: str


@dataclass
class Compared:
    copies: list[Copy] = field(default_factory=list)
    repos: int = 0       # the private repos compared
    absent: int = 0      # those of the registry not on this machine


def _git(repo: Path, *args: str, timeout: float = 120) -> bytes:
    try:
        p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, timeout=timeout,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        raise CopyError(f"{repo.name}: git {args[0]}: {type(exc).__name__}") from exc
    if p.returncode:
        raise CopyError(f"{repo.name}: git {args[0]} failed (exit {p.returncode})")
    return p.stdout


def private_repos(cfg: config.Config, slug: str) -> tuple[list[tuple[str, Path]], int]:
    """([(name, checkout)] of the private repos here, how many of the registry's are not)."""
    from . import denylist, privateids, projects, public
    never = denylist.never_derived(cfg)
    try:
        loaded = projects.load(cfg.root)
    except Exception as exc:   # noqa: BLE001 - a registry that cannot be read never makes a shorter list
        raise CopyError(f"the projects registry cannot be read ({type(exc).__name__}: {exc})") from exc
    own = set(privateids.own_projects(loaded, slug))
    found: dict[Path, str] = {}
    absent = 0
    for pname, p in loaded.items():
        if pname in own:
            continue
        try:
            repos = projects.repos_of(p)
        except (ValueError, OSError) as exc:
            raise CopyError(f"project {pname}: {exc}") from exc
        for r in repos:
            if denylist.key(r.name) in never or denylist.key(r.folder or r.name) in never:
                continue
            path = Path(r.path)
            if not (path / ".git").exists():
                absent += 1
            elif not public.is_public(public.remote_of(path, cfg)[1], cfg):
                found.setdefault(path.resolve(), r.name)
    return [(name, path) for path, name in found.items()], absent


def _runs(rows) -> list[list[tuple[str, int]]]:
    """``rows`` as runs of (word, its line): a line that does not follow the one before starts another run."""
    out: list[list[tuple[str, int]]] = []
    last = None
    for n, text in rows:
        if last is None or n != last + 1:
            out.append([])
        out[-1] += [(w.lower(), n) for w in WORD.findall(text)]
        last = n
    return out


class _Targets:
    """The windows of the text to publish, by size: {window: None, then the private source that holds it}."""

    def __init__(self, passages: list[Passage]):
        self.runs = [(p, run) for p in passages for run in _runs(p.rows)]
        self.windows: dict[int, dict[tuple, str]] = {SUBJECT_WORDS: {}, PROSE_WORDS: {}}
        for _, run in self.runs:
            words = [w for w, _ in run]
            for size, held in self.windows.items():
                held.update((tuple(words[i:i + size]), "") for i in range(len(words) - size + 1))
        self.heads = {size: {w[:2] for w in held} for size, held in self.windows.items()}

    def hits(self, text: str, size: int):
        """The windows of ``text`` that the text to publish holds too."""
        held, heads = self.windows[size], self.heads[size]
        if not held:
            return
        words = [w.lower() for w in WORD.findall(text)]
        for i, pair in enumerate(zip(words, words[1:])):
            if pair in heads and (w := tuple(words[i:i + size])) in held:
                yield w

    def found(self) -> bool:
        return any(src for held in self.windows.values() for src in held.values())

    def copies(self) -> list[Copy]:
        """One per run of windows copied, at the line it starts; a subject's and a document's on one line are one."""
        out: dict[tuple, Copy] = {}
        for size, held in self.windows.items():
            for p, run in self.runs:
                last = -2
                for i in range(len(run) - size + 1):
                    src = held[tuple(w for w, _ in run[i:i + size])]
                    if src and i != last + 1:
                        line = run[i][1]
                        out.setdefault((p.path, line, p.commit),
                                       Copy(p.path, line, p.commit, f"{size} words or more of {src}"))
                    last = i if src else last
        return list(out.values())


def _mark(t: _Targets, text: str, size: int, source: str) -> None:
    for w in t.hits(text, size):
        if not t.windows[size][w]:
            t.windows[size][w] = source


def _read_private(t: _Targets, name: str, repo: Path) -> None:
    for subject in set(_git(repo, "log", "--all", "--format=%s").decode("utf-8", "replace").splitlines()):
        if not GIT_SUBJECT.match(subject):
            _mark(t, subject, SUBJECT_WORDS, f"{SUBJECT} of {name}")
    for rel in _git(repo, "ls-files", "-z").decode("utf-8", "replace").split("\0"):
        if not rel.lower().endswith(PROSE):
            continue
        f = repo / rel
        try:
            if f.stat().st_size > MAX_FILE:
                continue
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:   # tracked, not on disk (a deletion not committed)
            continue
        _mark(t, FENCE.sub("\n", text), PROSE_WORDS, f"{DOCUMENT} of {name}")


def published_ref(repo: Path, remote: str) -> str:
    """The remote-tracking ref of ``remote``'s default branch, '' when none is here (nothing published yet)."""
    if not remote:
        return ""
    refs = set(_git(repo, "for-each-ref", "--format=%(refname)", f"refs/remotes/{remote}").decode().split())
    return next((r for b in ("HEAD", "main", "master") if (r := f"refs/remotes/{remote}/{b}") in refs), "")


def _drop_published(t: _Targets, repo: Path, ref: str) -> None:
    """The windows the published side of ``repo`` already holds taken back: its messages, then its files."""
    texts = [_git(repo, "log", "--format=%B", ref).decode("utf-8", "replace")]
    with tarfile.open(fileobj=io.BytesIO(_git(repo, "archive", "--format=tar", ref))) as tar:
        for m in tar:
            if m.isfile() and m.size <= MAX_FILE:
                texts.append(tar.extractfile(m).read().decode("utf-8", "replace"))
    for text in texts:
        for size, held in t.windows.items():
            for w in t.hits(text, size):
                held[w] = ""


def compare(passages: list[Passage], cfg: config.Config, slug: str, repo: Path, remote: str) -> Compared:
    """The passages copied from the private repos of this machine into what leaves for the public repo ``slug``, whose
    checkout is ``repo`` (``remote``: the one its default branch is published on). Nothing is read when there is no
    text to compare. CopyError when a repo cannot be read."""
    passages = [p for p in passages if any(text.strip() for _, text in p.rows)]
    if not passages:
        return Compared()
    repos, absent = private_repos(cfg, slug)
    if not repos:
        return Compared([], 0, absent)
    t = _Targets(passages)
    for name, path in repos:
        _read_private(t, name, path)
    ref = published_ref(repo, remote) if t.found() else ""
    if ref:
        _drop_published(t, repo, ref)
    return Compared(t.copies(), len(repos), absent)
