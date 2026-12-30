"""The engine's changelog fragments checked against the records' ADR titles (wi-brain-fragment-adr-title-lint).

An entry under ``packages/brain/changes/`` or ``changes/`` (installer/changelog.py) often says again what its item
decided, in the very words of the decision's heading. ``brain check --public`` refuses such a line in the public repo
(brain.privateids), but only once the ADR is in the records store it reads: the records PR, opened in a worktree of
the records repo, merges after the engine PR, and then engine main fails the public check and the push guard refuses
every push until a PR rewords the fragment. This check refuses the line first, with the public check's own matcher
(:func:`brain.privateids.find`: an ADR's id, or its title on its first 8 words, case and punctuation ignored), against:

- the index ``brain check --public`` reads (:func:`brain.privateids.index`: every store of the registry, the public
  repo's published stores aside), the store found as it finds it (config.json, the public repo of the checkout's
  remote, else config.json engine.repo);
- the ADRs of the same projects' logs on their repos' default branch, fetched and not pulled here;
- the ADRs of the same projects' decision logs in every worktree of their repos (``git worktree list``) that the
  store does not hold yet: an ADR written in a records worktree whose PR has not merged, or not synced into the
  store, which the public check will refuse once it is. Neither a scientific decision log (the public check refuses
  no SDR) nor a project with a store published with the public repo (its decisions are public there) is read.

With the store's index, a fragment line holding any other id the public check refuses (another project's item, a
DDR) is refused as well, as it would be there; a fragment under ``public.allow`` is read by neither check. It runs
in ``python packages/brain/installer/changelog.py check`` (so in release_check.py, on every PR, and in ``brain release
prepare``) and in ``brain check --public`` (so before every push to the public repo, by the push guard), where
brain.public.scan_lines reads the worktrees' drafts in the fragments of the tree and, with ``--history``, of the
branch's commits (the store's ADRs being the ``graph`` check's already). With no records store reachable (no
config.json, no public repo named, a registry with no ADR, the brain package missing or older than the check: a
stranger's clone, CI) it checks nothing and says so in a note.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from . import privateids

FOLDERS = ("packages/brain/changes", "changes")   # installer/changelog.py DISTRIBUTIONS: the fragments' folders
SKIPPED = "the changelog fragments are not checked against the records' ADR titles: "


@dataclass
class Drafts:
    """The ADRs of the records repos' other worktrees that the store does not hold yet."""
    index: privateids.Index = field(default_factory=privateids.Index)
    where: dict[str, str] = field(default_factory=dict)   # ADR id -> the worktree that holds it


@dataclass
class Report:
    findings: list[tuple[str, int, str]] = field(default_factory=list)   # (path, line, what)
    notes: list[str] = field(default_factory=list)
    checked: bool = False

    def problems(self) -> list[str]:
        return [f"{path}:{n}: {what}" for path, n, what in self.findings]


def is_fragment(path: str) -> bool:
    """Whether the repo-relative ``path`` is a changelog fragment (a ``.md`` of a fragments folder, its README
    aside)."""
    folder, _, name = path.replace("\\", "/").rpartition("/")
    return folder in FOLDERS and name.endswith(".md") and name.lower() != "readme.md"


def fragments(repo: Path) -> list[str]:
    """The repo-relative paths of ``repo``'s fragments."""
    return sorted(p.relative_to(repo).as_posix() for folder in FOLDERS if (repo / folder).is_dir()
                  for p in (repo / folder).glob("*.md") if is_fragment(p.relative_to(repo).as_posix()))


def reword(what: str) -> str:
    return f"{what}: reword the line (brain check --public refuses it in the public repo)"


def drafts(cfg, base: privateids.Index) -> Drafts:
    """The ADRs written in a worktree of a registered project's decision log that ``base`` does not hold: the
    projects whose stores are all published (``base.published``) aside, their decisions being public already. The
    registry is read as :func:`brain.privateids.index` read it (:func:`scan` reads no draft when it could not)."""
    from . import crossstore, projects
    loaded = projects.load(cfg.root)
    labels = [label for label, _ in crossstore.stores(list(loaded.values()))]
    out = Drafts()
    known = {k for keys in base.titles.values() for k in keys}
    tops: dict[Path, list[str]] = {}
    seen: set[tuple[str, str]] = set()
    for log, kind in _logs(loaded, labels, base.published):
        for wt, text in [*_worktree_texts(log, kind, tops, seen), *_fetched_text(log)]:
            for nid, title in entries(text, kind):
                _add(out, base, known, nid, title, wt)
    return out


def _logs(loaded: dict, labels: list[str], published: list[str]) -> list[tuple[Path, str]]:
    """(ADR log, ``adr``) of each project of ``loaded`` with a store and none ``published``: a scientific decision
    log is not read (the public check refuses no SDR, brain.privateids indexing the ADR nodes' titles alone), nor a
    project with a published store (its decisions, public in that repo, are not in the store's index to compare)."""
    out = []
    for pname, p in loaded.items():
        mine = [lab for lab in labels if lab.split(":", 1)[0] == pname]
        if mine and not any(lab in published for lab in mine):
            out += [(Path(x), "adr") for x in (p.decision_logs or [p.decisions])
                    if x and Path(x).name != "scientific_decisions.md"]
    return out


def _worktree_texts(log: Path, kind: str, tops: dict, seen: set) -> list[tuple[str, str]]:
    """(worktree, the log's text there) for each worktree of ``log``'s repo that holds it, a text ``seen`` already
    (most worktrees hold the same log) read once; ``tops``: each repo's worktrees, listed once."""
    from . import notes, tidy
    top = _top(log.parent)
    try:
        rel = log.resolve().relative_to(top) if top is not None else None
    except ValueError:   # a log outside its checkout (a link): no worktree holds it
        rel = None
    if top is None or rel is None:
        return []
    if top not in tops:
        tops[top] = [w.path for w in tidy.worktrees(top) if not w.prunable]
    out = []
    for wt in tops[top]:
        other = Path(wt) / rel
        if not (other.is_file() or notes.fragmented(other)):
            continue
        try:
            text = notes.log_text(other)
        except (OSError, UnicodeDecodeError):   # a worktree removed meanwhile, a log that is not UTF-8: not read
            continue
        key = (kind, hashlib.sha256(text.encode("utf-8")).hexdigest())
        if key not in seen:
            seen.add(key)
            out.append((wt, text))
    return out


def _fetched_text(log: Path) -> list[tuple[str, str]]:
    """(the ref, the text) of the log's fragments that its repo's default branch holds, as last fetched, and this
    checkout has not: an ADR merged and not pulled here is as private as one of the store. [] when git does not say."""
    import subprocess

    from . import privatecopy
    top = _top(log.parent)
    try:
        ref = privatecopy.published_ref(top, "origin") if top is not None else ""
        folder = log.with_suffix("").resolve().relative_to(top).as_posix() if ref else ""
    except (privatecopy.CopyError, ValueError):
        return []
    if not folder:
        return []

    def git(*args: str, data: bytes | None = None) -> bytes:
        return subprocess.run(["git", "-C", str(top), *args], capture_output=True, timeout=60, input=data).stdout
    try:
        names = git("ls-tree", "-r", "-z", "--name-only", ref, "--", f"{folder}/").decode("utf-8", "replace").split("\0")
        due = [n for n in names if n.endswith(".md") and "\n" not in n and not (top / n).is_file()]
        text = git("cat-file", "--batch", data="".join(f"{ref}:{n}\n" for n in due).encode("utf-8")) if due else b""
    except (OSError, subprocess.SubprocessError):
        return []
    return [(f"{ref}, not pulled here", text.decode("utf-8", "replace"))] if text else []


def _add(out: Drafts, base: privateids.Index, known: set, nid: str, title: str, wt: str) -> None:
    """The ADR ``nid`` of the worktree ``wt`` into ``out``: its title when ``base`` refuses no such words, its id when
    ``base`` does not hold it."""
    w = privateids.words(title)
    key = tuple(w[:privateids.WINDOW])
    new_title = len(w) >= privateids.MIN_WORDS and key not in known and key not in out.index.titles.get(len(key), {})
    new_id = bool(privateids.TOKEN.fullmatch(nid)) and nid not in base.ids and nid not in out.index.ids
    if new_title:
        privateids.add_title(out.index, nid, title)
    if new_id:
        out.index.ids[nid] = f"the private ADR {nid}"
    if new_title or new_id:
        out.where.setdefault(nid, wt)


def entries(text: str, kind: str = "adr") -> list[tuple[str, str]]:
    """(id, title) of each ADR (or SDR) of a decision log, the ids research_graph sync gives them
    (:func:`brain.notes.adr_id`: ``<kind>-<date>-<slug>``, then ``-1``, ``-2``... on a repeat), each stem counted in a
    dict rather than against every entry before it (:func:`brain.notes.adr_entries`): the log read in linear time."""
    from . import actions, notes
    count: dict[str, int] = {}
    out = []
    for day, title in notes.headings(text):
        stem = f"{kind}-{day}-{actions.slug(title) if title else 'entry'}"
        n = count.get(stem, 0)
        count[stem] = n + 1
        out.append((f"{stem}-{n}" if n else stem, title))
    return out


def _top(folder: Path) -> Path | None:
    """The top of the git checkout holding ``folder``, resolved; None outside one."""
    import subprocess
    try:
        r = subprocess.run(["git", "-C", str(folder), "rev-parse", "--show-toplevel"], capture_output=True,
                           text=True, timeout=30, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    return Path(r.stdout.strip()).resolve() if r.returncode == 0 and r.stdout.strip() else None


def find(line: str, base: privateids.Index | None, dr: Drafts) -> list[str]:
    """What ``line`` holds of the store's index ``base`` (None: not read) and of the worktrees' ``dr``."""
    out = privateids.find(line, base) if base is not None else []
    for what in privateids.find(line, dr.index):
        nid = what.rsplit(" ", 1)[-1]
        out.append(f"{what} (not in the store yet: written in {dr.where[nid]})" if nid in dr.where else what)
    return list(dict.fromkeys(out))


def scan(repo: Path, files: list[str] | None = None, cfg=None, *, slug: str = "") -> Report:
    """The fragments of ``repo`` (``files``, repo-relative: its fragments by default) checked against the store's
    index and the records worktrees' drafts, as ``brain check --public`` checks them: a file under ``public.allow``
    is not read, and a line holding any other id that check refuses (another project's item, a DDR) is refused too;
    ``slug``: the public repo (default: the checkout's remote's, else config.json engine.repo). No fragment to read:
    nothing read, not even the records."""
    from . import boundary, config
    rep = Report()
    paths = fragments(repo) if files is None else [f for f in files if is_fragment(f)]
    if not paths:
        return rep
    cfg = cfg or config.load()
    reached = _reach(repo, cfg, slug)
    if isinstance(reached, str):
        rep.notes.append(SKIPPED + reached)
        return rep
    base, dr, rep.notes = reached
    rep.checked = True
    allow = [boundary.glob_regex(g) for g in config.allowed(cfg)]   # public.Rules.allowed's globs
    for path in [p for p in paths if not any(rx.match(p) for rx in allow)]:
        try:
            text = (repo / path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for n, line in enumerate(text.splitlines(), 1):
            rep.findings += [(path, n, reword(what)) for what in find(line, base, dr)]
    return rep


def _reach(repo: Path, cfg, slug: str) -> tuple[privateids.Index, Drafts, list[str]] | str:
    """(the store's index, the worktrees' drafts, the index's notes) of the records ``brain check --public`` reads for
    ``repo``, or why none is reachable."""
    from . import public
    if cfg.file is None:
        return "no config.json found, so no records store is reachable"
    slug = slug or public.remote_of(repo, cfg)[1]
    slug = slug if public.is_public(slug, cfg) else public.engine_repo(cfg)
    if not slug:
        return "config.json public.repos names no public repo" + (f" ({cfg.error})" if cfg.error else "")
    base = privateids.index(cfg.root, slug)
    if not base and base.errors:   # the registry, or every store, could not be read
        return "; ".join(base.errors)
    dr = drafts(cfg, base)
    if not base and not dr.index:
        return f"no ADR in the registry's stores ({cfg.root})"
    return base, dr, list(base.errors)
