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

**A private repo** is a repo of any entry of the registry that names a local path (brain.projects.guarded: an entry the
walk skips, read only or with a typo, is compared too), read from the top of its checkout, but: the public repo itself;
one whose ``origin`` is a repo of ``public.repos`` (another remote does not make it public: a private clone may have
the public repo as its upstream); one named in ``public.public_names`` (a public third-party tool); the repos of the
project the public repo belongs to (:func:`_own`): the planning repo of a public engine describes it in the words its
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
MAX_PUBLISHED = 1_000_000   # a published file over it is not read: what it holds stays a finding
GIT_SUBJECT = re.compile(r"(?:Merge (?:pull request|branch|branches|remote-tracking branch|tag|commit)\b|Revert \")")
# a fenced block, closed: a line that opens with an inline ```span``` is prose, and a fence left open hides nothing
FENCE = re.compile(r"(?ms)^[ \t]*(`{3,}|~{3,})[^`\n]*\n.*?^[ \t]*\1[`~]*[ \t]*$")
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


def checkout(path: Path) -> Path | None:
    """The top of the git checkout ``path`` is in (a project may sit in a subfolder of its repo), None when it is in
    none or is not on this machine."""
    if not path.is_dir():
        return None
    path = path.resolve()
    return next((d for d in (path, *path.parents) if (d / ".git").exists()), None)


def _slug(top: Path) -> str:
    """``owner/name`` of the checkout's own remote: ``origin``, else its only one; '' when none says."""
    from . import public
    names = _git(top, "remote").decode("utf-8", "replace").split()
    name = "origin" if "origin" in names else names[0] if len(names) == 1 else ""
    return public.repo_slug(_git(top, "remote", "get-url", name).decode("utf-8", "replace")) if name else ""


def _registry(cfg: config.Config) -> list[tuple[str, list[tuple[str, str, Path | None, str]]]]:
    """[(project, [(repo, folder, its checkout here or None, its slug)])] of every entry that names a local path."""
    from . import projects
    out = []
    try:
        entries = projects.guarded(cfg.root)
    except Exception as exc:   # noqa: BLE001 - a registry that cannot be read never makes a shorter list
        raise CopyError(f"the projects registry cannot be read ({type(exc).__name__}: {exc})") from exc
    for p in entries:
        try:
            repos = projects.repos_of(p)
        except (ValueError, OSError) as exc:
            raise CopyError(f"project {p.name}: {exc}") from exc
        tops = [(r, checkout(Path(r.path))) for r in repos]
        out.append((p.name, [(r.name, r.folder or r.name, top, _slug(top) if top else "") for r, top in tops]))
    return out


def _own(repos: list[tuple[str, str, Path | None, str]], slug: str) -> bool:
    """Whether a project with ``repos`` is the public repo's own: it holds its checkout, or, where that is not on this
    machine, a repo of its name."""
    name = slug.rsplit("/", 1)[-1].lower()
    return bool(name) and any(s.lower() == slug.lower() if top else name in (repo.lower(), folder.lower())
                              for repo, folder, top, s in repos)


def private_repos(cfg: config.Config, slug: str, repo: Path) -> tuple[list[tuple[str, Path]], int]:
    """([(name, checkout)] of the private repos here, how many of the registry's are not), for the public repo
    ``slug`` checked in ``repo``."""
    from . import denylist, paths, public
    declared = {denylist.key(n) for n in denylist.public_names(cfg)}
    mine = paths.main_checkout(repo)
    found: dict[Path, str] = {}
    absent = 0
    for _, repos in (entry for entry in _registry(cfg) if not _own(entry[1], slug)):
        for name, folder, top, origin in repos:
            if declared & {denylist.key(name), denylist.key(folder)}:
                continue
            if top is None:
                absent += 1
            elif not public.is_public(origin, cfg) and (mine is None or paths.main_checkout(top) != mine):
                found.setdefault(top, name)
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
        for i, pair in enumerate(zip(words, words[1:], strict=False)):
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
        try:
            text = (repo / rel).read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:   # tracked, not on disk: a deletion not committed, a sparse checkout
            continue
        except OSError as exc:
            raise CopyError(f"{name}: a tracked document cannot be read ({type(exc).__name__})") from exc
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
            if m.isfile() and m.size <= MAX_PUBLISHED:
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
    repos, absent = private_repos(cfg, slug, repo)
    if not repos:
        return Compared([], 0, absent)
    t = _Targets(passages)
    for name, path in repos:
        _read_private(t, name, path)
    ref = published_ref(repo, remote) if t.found() else ""
    if ref:
        _drop_published(t, repo, ref)
    return Compared(t.copies(), len(repos), absent)
