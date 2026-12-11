"""The engine's changelog fragments checked against the records' ADR titles (wi-brain-fragment-adr-title-lint).

A fragment (``packages/brain/changes/<item>.md``, ``changes/<item>.md``: installer/changelog.py) tends to restate its
item's decision, and so to repeat the ADR's title. ``brain check --public`` refuses such a line in the public repo
(brain.privateids), but only once the ADR is in the records store it reads: the records PR, opened in a worktree of
the records repo, merges after the engine PR, and then engine main fails the public check and the push guard refuses
every push until a PR rewords the fragment. This check refuses the line first, with the public check's own matcher
(:func:`brain.privateids.find`: an ADR's id, or its title on its first 8 words, case and punctuation ignored), against:

- the index ``brain check --public`` reads (:func:`brain.privateids.index`: every store of the registry, the public
  repo's published stores aside), the store found as it finds it (config.json, the public repo of the checkout's
  remote, else config.json engine.repo);
- the ADRs of the same projects' decision logs in every worktree of their repos (``git worktree list``) that the
  store does not hold yet: an ADR written in a records worktree whose PR has not merged, or not synced into the
  store, which the public check will refuse once it is.

It runs in ``python packages/brain/installer/changelog.py check`` (so in release_check.py, on every PR, and in
``brain release prepare``) and in ``brain check --public`` (so before every push to the public repo, by the push
guard: the worktrees' ADRs only, the store's being the ``graph`` check's already). With no records store reachable
(no config.json, no public repo named, a registry with no ADR, the brain package missing: a stranger's clone, CI) it
checks nothing and says so in a note.
"""

from __future__ import annotations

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
    """The ADRs written in another worktree of a registered project's decision log, that ``base`` does not hold: the
    projects whose stores are all published (``base.published``) aside, their decisions being public already."""
    from . import crossstore, notes, projects, tidy
    out = Drafts()
    try:
        loaded = projects.load(cfg.root)
        labels = [label for label, _ in crossstore.stores(list(loaded.values()))]
    except Exception:   # noqa: BLE001 - an unreadable registry: privateids.index says it in its errors
        return out
    known = {k for keys in base.titles.values() for k in keys}
    tops: dict[str, list[str]] = {}
    read: set[tuple[str, str]] = set()
    for pname, p in loaded.items():
        mine = [lab for lab in labels if lab.split(":", 1)[0] == pname]
        if not mine or all(lab in base.published for lab in mine):
            continue
        for log in [x for x in (p.decision_logs or [p.decisions]) if x]:
            top = _top(Path(log).parent)
            if top is None:
                continue
            if str(top) not in tops:
                tops[str(top)] = [w.path for w in tidy.worktrees(top) if not w.prunable]
            rel = Path(log).resolve().relative_to(top)
            kind = "sdr" if Path(log).name == "scientific_decisions.md" else "adr"
            for wt in tops[str(top)]:
                other = Path(wt) / rel
                if not (other.is_file() or notes.fragmented(other)):
                    continue
                text = notes.log_text(other)
                if (kind, text) in read:   # most worktrees hold the same log: read once
                    continue
                read.add((kind, text))
                for nid, title in entries(text, kind):
                    w = privateids.words(title)
                    key = tuple(w[:privateids.WINDOW])
                    new_title = (len(w) >= privateids.MIN_WORDS and key not in known
                                 and key not in out.index.titles.get(len(key), {}))
                    new_id = (kind == "adr" and bool(privateids.TOKEN.fullmatch(nid)) and nid not in base.ids
                              and nid not in out.index.ids)
                    if new_title:
                        privateids.add_title(out.index, nid, title)
                    if new_id:
                        out.index.ids[nid] = f"the private ADR {nid}"
                    if new_title or new_id:
                        out.where.setdefault(nid, wt)
    return out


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


def scan(repo: Path, files: list[str] | None = None, cfg=None, *, slug: str = "", store: bool = True) -> Report:
    """The fragments of ``repo`` (``files``, repo-relative: its fragments by default) checked against the records'
    ADRs; ``slug``: the public repo (default: the checkout's remote's, else config.json engine.repo); ``store``: the
    store's index too, not only the worktrees' drafts (the public check reads it itself)."""
    from . import config, public
    rep = Report()
    try:
        cfg = cfg or config.load()
    except Exception as exc:   # noqa: BLE001 - a config.json that does not load: no store reachable, said
        rep.notes.append(SKIPPED + f"config.json cannot be read ({exc})")
        return rep
    if cfg.file is None:
        rep.notes.append(SKIPPED + "no config.json found, so no records store is reachable")
        return rep
    slug = slug or public.remote_of(repo, cfg)[1]
    slug = slug if public.is_public(slug, cfg) else public.engine_repo(cfg)
    if not slug:
        rep.notes.append(SKIPPED + "config.json public.repos names no public repo")
        return rep
    base = privateids.index(cfg.root, slug)
    rep.notes += base.errors
    dr = drafts(cfg, base)
    if not base and not dr.index:
        rep.notes.append(SKIPPED + f"no ADR in the registry's stores ({cfg.root})")
        return rep
    rep.checked = True
    for path in fragments(repo) if files is None else [f for f in files if is_fragment(f)]:
        try:
            text = (repo / path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for n, line in enumerate(text.splitlines(), 1):
            rep.findings += [(path, n, reword(what)) for what in find(line, base if store else None, dr)]
    return rep
