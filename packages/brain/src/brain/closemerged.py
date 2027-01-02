"""``brain wave close-merged X.Y.Z``: the items a wave's merged PRs deliver, closed from the PRs themselves
(wi-brain-close-from-fragments; packages/brain/README.md and docs/release.md, « 1. Before the version PR »).

Zero token and git only: in each repo of the project, the pull requests merged on its default branch (as last
fetched) since the repo's last release tag before X.Y.Z, or, in the repo of a project the store hosts (brain.hosted),
since the day the wave before was reached (:func:`span`). They are read with ``git log
--first-parent``: a merge commit ``Merge pull request #N from ...`` whose body's first line is the PR's title, or a
squash commit ``Title (#N)``. Each is mapped to the items it delivers:

- by its changelog fragment, a file the PR added in a fragment folder (``changes/`` or ``packages/<name>/changes/``,
  the folders the changelog compiler reads): ``<item>.md``, or ``<item>-<section>.md`` (upgrade, added, fixes,
  changes) and ``<item>-<n>.md``; a fragment that names no item is listed;
- by an item id its title names (any case).

A revert PR (its title ``Revert "<title>"``) maps no item, and takes the PR it reverts out of its items' lists.

The plan proposes only what a merged PR finishes (wi-brain-wave-close-merged-finished-only): each open item a changelog
fragment is named after, closed done with ``--pr "<repo> #N"`` (after the refs its props.pr holds already) and its
outcome from the PR's title, dated by its merge. Left open, and said:

- an item that still holds work (:func:`kept_open`): a step left, a question open, a gesture awaited, a standing item;
- an item that a title alone names, « named by a merged pull request »: the PR that files an item, or does a part of
  it, names it too.

Then the items already closed, and the wave's open items that no merged PR names (still to merge, or to carry: ``brain
wave close``). ``--write`` closes the first ones (brain.graph.close_item), refused while a repo could not be read. A
fragment of a part whose rest no prop records still closes its item: the plan is read before ``--write``. A rebase merge
leaves no trace of its PR on the default branch and is not read.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path, PurePosixPath

from . import graph, hosted, typologies, waves

MERGE = re.compile(r"^Merge pull request #(\d+) from \S+")
SQUASH = re.compile(r"^(?P<title>.*\S)\s+\(#(?P<n>\d+)\)$")
REVERT = re.compile(r'^Revert "(?P<title>.+)"$')
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*[A-Za-z0-9]")
TAG = re.compile(r"^v?(\d+\.\d+\.\d+)$")
SUFFIX = re.compile(r"^(?:upgrade|added|fixes|changes|\d+)$")   # <item>-<suffix>.md: one PR's second fragment
CLOSED = ("done", "dropped")
NO_LEDGER = "no changelog fragment folder"   # a repo the overlay leaves out by design, not one git could not read
DAY =re.compile(r"^\d{4}-\d{2}-\d{2}")   # a props.reached: its day, then what closed it
# props.left, left_<date>, open, open_questions; not opened_<date>, nor one answered, moved or of before a day
LEFT = re.compile(r"^(left|open)(?:$|_(?!(?:.*_)?(?:(?:answered|moved)(?:_|$)|before_\d)))", re.I)
PROGRESS_LEFT = re.compile(r"\bleft:\s*(?!(?:nothing|none|rien)\b)(\S.*)", re.I | re.S)   # « the first half merged; left: the second one »
SEP = "\x1f"   # between a commit's fields in git log's output
END = "\x1e"   # after each commit


class CloseError(RuntimeError):
    """git failed, or no release tag to start from."""


@dataclass
class MergedPR:
    repo: str          # the repo's name in the registry: the PR is "<repo> #<number>"
    number: int
    title: str
    sha: str
    day: str           # the merge's date, YYYY-MM-DD
    fragments: list[str] = field(default_factory=list)   # the changelog fragments it added

    @property
    def ref(self) -> str:
        return f"{self.repo} #{self.number}"

    @property
    def reverts(self) -> str:
        """The title of the PR this one reverts, else ''."""
        m = REVERT.match(self.title)
        return _bare(m.group("title")) if m else ""


@dataclass(frozen=True)
class Days:
    """What the store's waves say of a release's range, for a hosted project's repo, which does not tag them: the day the
    wave before was reached (props.reached), the day the release's own was ('' while it is open)."""
    first: str = ""
    last: str = ""


@dataclass
class Plan:
    version: str
    wave: str
    ranges: dict[str, str] = field(default_factory=dict)        # repo -> the range read (tag, its date..end)
    prs: list[MergedPR] = field(default_factory=list)
    to_close: dict[str, list[MergedPR]] = field(default_factory=dict)   # open item -> its merged PRs
    closed: dict[str, list[MergedPR]] = field(default_factory=dict)     # already done or dropped
    other: dict[str, str] = field(default_factory=dict)         # an item of another status: its status
    outside: list[str] = field(default_factory=list)            # items to close that are not the wave's
    unmapped: list[MergedPR] = field(default_factory=list)      # merged PRs that name no item
    reverted: dict[str, str] = field(default_factory=dict)      # a PR reverted -> the PR that reverted it
    stray: list[str] = field(default_factory=list)              # fragments that name no item ("<repo>: <path>")
    waiting: list[str] = field(default_factory=list)            # the wave's open items no merged PR names
    skipped: dict[str, str] = field(default_factory=dict)       # repo -> why it was not read
    earlier: dict[str, str] = field(default_factory=dict)       # item -> the props.pr it holds already
    kept: dict[str, str] = field(default_factory=dict)          # merged, still holds work, kept open -> why
    named: dict[str, list[MergedPR]] = field(default_factory=dict)      # open, named by a merged PR's title alone
    titled: list[str] = field(default_factory=list)             # overlay only: those of to_close a title alone names
    owner: dict[str, str] = field(default_factory=dict)         # merged, left to its owner (a life item) -> why

    def as_dict(self) -> dict:
        def prs(xs):
            return [{"pr": p.ref, "title": p.title, "merged": p.day, "fragments": p.fragments} for p in xs]
        return {"version": self.version, "wave": self.wave, "ranges": self.ranges,
                "close": {i: prs(v) for i, v in self.to_close.items()},
                "closed": {i: prs(v) for i, v in self.closed.items()}, "other": self.other,
                "outside": self.outside, "unmapped": prs(self.unmapped), "reverted": self.reverted,
                "stray": self.stray, "waiting": self.waiting, "skipped": self.skipped, "owner": self.owner,
                "kept": self.kept, "named": {i: prs(v) for i, v in self.named.items()}}


def _bare(title: str) -> str:
    """A title without the ``(#N)`` a squash merge appends."""
    m = SQUASH.match(title)
    return m.group("title") if m else title


def _git(repo: Path, *args: str) -> str:
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CloseError(f"git {' '.join(args[:2])}: {exc}") from exc
    if r.returncode:
        raise CloseError(f"git {' '.join(args[:2])} in {repo}: {r.stderr.strip() or r.returncode}")
    return r.stdout


def release_tags(repo: Path) -> dict[tuple[int, int, int], str]:
    """The repo's release tags (vX.Y.Z or X.Y.Z), by their release."""
    out = {}
    for name in _git(repo, "tag", "--list").split():
        m = TAG.match(name)
        key = waves.release_key(m.group(1)) if m else None
        if key is not None:
            out[key] = name
    return out


def _default_end(repo: Path) -> str:
    """The default branch as last fetched: origin/HEAD's target, else origin/main or origin/master, else HEAD."""
    try:
        head = _git(repo, "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD").strip()
    except CloseError:
        head = ""
    for spec in ([head] if head else []) + ["refs/remotes/origin/main", "refs/remotes/origin/master"]:
        try:
            _git(repo, "rev-parse", "--verify", "--quiet", spec)
        except CloseError:
            continue
        return spec
    return "HEAD"


def days_of(wp: waves.Plan, wid: str) -> Days:
    """The :class:`Days` of the wave ``wid``, from the nearest earlier wave that was reached and says its day (a wave
    planned after the current one has a pending one before it); none when none does, nor without a wave. The open items
    of a plan with no pending wave (brain.hosted.with_open) are read from the day the last one was reached on."""
    def day(w: str) -> str:
        m = DAY.match(str((wp.nodes[w].get("props") or {}).get("reached") or ""))
        try:
            return date.fromisoformat(m.group()).isoformat() if m and wp.status(w) == "reached" else ""
        except ValueError:   # 2026-13-45
            return ""
    if wid not in wp.live:
        return Days()
    if waves.OPEN_WAVE in wp.nodes and not waves.pending_waves(wp):
        return Days(day(wid))
    before = reversed(wp.live[:wp.live.index(wid)])
    return Days(next((d for d in map(day, before) if d), ""), day(wid))


def span(repo: Path, version: str, since: str = "", until: str = "", days: Days | None = None) -> tuple[str, str, str]:
    """(from, to, the range in words): the last release tag before ``version`` (``since`` instead) to its own tag when
    it is cut, else the default branch (``until`` instead). ``days``: a hosted project's repo, whose tags are its own
    versions if it has any, read from the commit before that day (that day's merges read, for either wave) to the end of
    the day the wave was reached; ``from`` is '' for a repo younger than that day, its whole history. A ``since`` or an
    ``until`` it does not hold is another repo's, and leaves it read by day; without that day it is not read, rather than
    by its own tags in silence, and one of them never ends its range."""
    key = waves.release_key(version)
    if key is None:
        raise CloseError(f"{version}: not a release X.Y.Z")
    for option, ref in (("--since", since), ("--until", until)):
        if ref.startswith("-"):   # git would read it as an option, --output=FILE included
            raise CloseError(f"{option} {ref!r} is no ref")
    tags = release_tags(repo)
    if days is not None:
        since, until = _held(repo, since), _held(repo, until)
        if not since and not days.first:
            raise CloseError(f"{repo.name}: a hosted project's repo, and no wave before {version} holds the day it was "
                             "reached (props.reached; or --since REF)")
        if not since:
            return _span_by_day(repo, days, until)
    start = since or next((tags[k] for k in sorted(tags, reverse=True) if k < key), "")
    if not start:
        raise CloseError(f"{repo.name}: no release tag before {version} (--since REF)")
    end = until or (tags.get(key) if days is None else "") or _default_end(repo)
    said = " (its own tag)" if days is not None and {start, end} & set(tags.values()) else ""
    return start, end, f"{start} ({_git(repo, 'log', '-1', '--format=%cs', start).strip()})..{end}{said}"


def _held(repo: Path, ref: str) -> str:
    """``ref`` when ``repo`` holds that commit, else ''."""
    try:
        return ref if ref and _git(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}") else ""
    except CloseError:
        return ""


def _span_by_day(repo: Path, days: Days, until: str) -> tuple[str, str, str]:
    """:func:`span` by the days of the waves: the first-parent commits' dates, the latest first."""
    tip = until or _default_end(repo)
    line = [x.split() for x in _git(repo, "log", "--first-parent", "--format=%H %cs", tip).splitlines()]
    start = next((sha for sha, day in line if day < days.first), "")
    end, last = tip, "" if until else days.last
    if last:   # nothing by that day: an empty range
        end = next((sha for sha, day in line if day <= last), start or line[-1][0])
    return start, end, f"{days.first}..{last or tip} (by day: a hosted project's repo)"


def merged_prs(repo: Path, name: str, start: str, end: str) -> list[MergedPR]:
    """The PRs merged on the first-parent line of ``end`` since ``start`` ('': its first commit), oldest first, with the
    changelog fragments each added: one ``git log`` whose diffs are against the first parent (a merge commit's: what its PR brought), not
    one ``git diff`` a commit (hundreds of PRs since a tag took tens of seconds; brain wave plan reads them too)."""
    log = _git(repo, "log", "--first-parent", "--reverse", "--diff-merges=first-parent", "--no-renames",
               "--name-status", f"--format={END}%H{SEP}%cs{SEP}%B{SEP}", f"{start}..{end}" if start else end)
    out = []
    for record in log.split(END):
        if record.count(SEP) < 3:
            continue
        sha, day, body, files = record.split(SEP, 3)
        pr = _pr_of(body)
        if pr is None:
            continue
        number, title = pr
        added = [line.split("\t", 1)[1] for line in files.splitlines() if line.startswith("A\t")]
        out.append(MergedPR(name, number, title, sha.strip(), day, [f for f in added if is_fragment(f)]))
    return out


def _pr_of(body: str) -> tuple[int, str] | None:
    """(its number, its title) from a merge commit's message, or None for a commit that merged no PR."""
    lines = [x.strip() for x in body.splitlines()]
    head = lines[0] if lines else ""
    m = MERGE.match(head)
    if m:
        title = next((x for x in lines[1:] if x), "")
        return int(m.group(1)), title
    m = SQUASH.match(head)
    return (int(m.group("n")), m.group("title")) if m else None


def is_fragment(path: str) -> bool:
    """A changelog fragment: a Markdown file but the README, right under ``changes/`` or ``packages/<name>/changes/``."""
    parts = PurePosixPath(path).parts
    folder_ok = parts[:-1] == ("changes",) or (len(parts) == 4 and parts[0] == "packages"
                                               and parts[2] == "changes")
    return folder_ok and parts[-1].endswith(".md") and parts[-1].lower() != "readme.md"


def fragment_item(path: str, ids: set[str]) -> str:
    """The item a fragment names: its name, or ``<item>-<suffix>`` (:data:`SUFFIX`); '' for none."""
    stem = PurePosixPath(path).stem
    if stem in ids:
        return stem
    head, _, tail = stem.rpartition("-")
    return head if head in ids and SUFFIX.match(tail) else ""


def items_of(pr: MergedPR, ids: set[str]) -> tuple[list[str], list[str]]:
    """(the items a PR delivers, its fragments that name none): each fragment's item, then the ids its title names
    (any case); in that order, once each. A revert delivers nothing."""
    if pr.reverts:
        return [], []
    found, stray = [], []
    for f in pr.fragments:
        hit = fragment_item(f, ids)
        (found if hit else stray).append(hit or f)
    lower = {i.lower(): i for i in ids}
    found += [lower[t.lower()] for t in TOKEN.findall(pr.title) if t.lower() in lower]
    return list(dict.fromkeys(found)), stray


def finishing(prs: list[MergedPR], item: str, ids: set[str]) -> list[MergedPR]:
    """The PRs of ``prs`` that added a changelog fragment named after ``item``: what finishes it; a title only names
    it."""
    return [p for p in prs if any(fragment_item(f, ids) == item for f in p.fragments)]


def _reverted(prs: list[MergedPR]) -> dict[int, MergedPR]:
    """id(a reverted PR) -> the revert: the latest earlier PR of the same repo whose title the revert names."""
    out = {}
    for i, pr in enumerate(prs):
        if not pr.reverts:
            continue
        hit = next((p for p in reversed(prs[:i]) if p.repo == pr.repo and _bare(p.title) == pr.reverts
                    and id(p) not in out), None)
        if hit is not None:
            out[id(hit)] = pr
    return out


def plan(store: Path, repos: list[tuple[str, Path]], version: str, since: str = "", until: str = "",
         root: Path | None = None, lifecycle=None, cat: typologies.Catalog | None = None) -> Plan:
    """What close-merged does for the wave ``version`` (its release or its id) over ``repos`` ((name, checkout));
    ``lifecycle``, the project's when the store is its own, ``cat`` the brain's typology catalog. An open item that
    takes the owner's clause (a life item) is never closed on its PRs: it goes to ``owner``, with why
    (wi-brain-life-typology); one that still holds work goes to ``kept``, with why (:func:`kept_open`); one no fragment
    is named after goes to ``named``. What is left, ``to_close``, holds the PRs of its fragments alone."""
    wp = waves.load(store, root)
    wid = wp.for_release(version)   # its label, or the current wave when the release jumped (wave ids decoupled)
    if wid is None:
        raise CloseError(f"{version}: no wave of that release (brain wave add {version})")
    out = Plan(version if waves.release_key(version) else wp.label(wid), wid)
    _read(out, repos, since, until, days=days_of(wp, wid))
    nodes = {k: n for k, n in wp.nodes.items() if n.get("type") == "WorkItem"}
    ids = set(nodes)
    _map(out, wp, ids)
    for item, prs in list(out.to_close.items()):
        props = nodes[item].get("props") or {}
        mark, why = typologies.owner_clause(props, lifecycle, cat), kept_open(props)
        done = finishing(prs, item, ids)
        if mark:
            out.owner[item] = typologies.owner_note(item, mark)
        elif why:
            out.kept[item] = why
        elif not done:
            out.named[item] = prs
        else:
            out.to_close[item] = done
            continue
        del out.to_close[item]
    members = set(wp.items_of(wid))
    out.outside = sorted(i for i in out.to_close if i not in members)
    said = {*out.to_close, *out.owner, *out.kept, *out.named}   # a merged PR names them: not « still to merge »
    out.waiting = [i for i in wp.items_of(wid) if wp.status(i) in waves.OPEN and i not in said]
    out.earlier = {i: str((nodes[i].get("props") or {}).get("pr") or "") for i in out.to_close
                   if (nodes[i].get("props") or {}).get("pr")}
    return out


def overlay(wp: waves.Plan, repos: list[tuple[str, Path]], version: str,
            kinds: typologies.Kinds | None = None) -> Plan:
    """The mapping alone, for a plan that counts what merged as done (brain wave plan, brain next; wi-brain-wave-plan-
    merged): the PRs merged since the last tag before ``version`` in ``repos``, each item they deliver sorted by its
    status (``to_close``: the open ones, merged but not closed yet). A repo that cannot be read (no tag before
    ``version``, git missing or failing, ``version`` not a release) is in ``skipped`` and maps nothing: its items stay
    open, as a rebase merge's do. So is a repo with no changelog fragment folder (a planning repo: the title of the PR
    that files or records an item names it, so its titles do not say what merged); close-merged itself, a step someone
    reviews, still reads it. An open item a merged PR maps stays open, out of ``to_close``, with why, in two cases: it
    takes the owner's clause (a life item, by ``kinds``) and goes to ``owner``, as in :func:`plan`; or it still holds
    work and is ``kept`` (:func:`kept_open`), as there too. One that a title alone names stays in ``to_close`` (work
    merged is not started again) and is ``titled``: :func:`plan` leaves it open, to be closed by hand once checked."""
    out = Plan(version, wp.resolve(version) or "")
    _read(out, repos, "", "", ledger=True, days=days_of(wp, out.wave))
    ids = {k for k, n in wp.nodes.items() if n.get("type") == "WorkItem"}
    _map(out, wp, ids)
    if not out.to_close:
        return out
    kinds = kinds or typologies.Kinds()
    cat = kinds.cat or typologies.engine()   # built once, not once an item
    for item in list(out.to_close):
        props = (wp.nodes.get(item) or {}).get("props") or {}
        mark, why = typologies.owner_clause(props, kinds.lifecycle, cat), kept_open(props)
        if mark:   # before ``kept``, as in plan
            out.owner[item] = typologies.owner_note(item, mark)
        elif why:
            out.kept[item] = why
        if mark or why:
            del out.to_close[item]
        elif not finishing(out.to_close[item], item, ids):
            out.titled.append(item)
    return out


def standing(props: dict) -> bool:
    """A repo's standing debt item: the one its audit defers into (props.audit_repo), or one said standing
    (props.standing). It takes a batch each wave and no merge closes it."""
    return bool(props.get("audit_repo")) or str(props.get("standing") or "").strip().lower() in ("true", "yes", "1")


def kept_open(props: dict) -> str:
    """Why an open item a merged PR maps stays open, in the overlay and in close-merged ('' when it does not): a
    standing item, a step recorded as left (``left``, ``left_<date>``: kept doing after its PR merged, for a step after
    the pin or an install), a question (``open``, ``open_questions``), a gesture it waits on (``external_blocker``), or
    a last ``progress`` record (by its date) that says « left: ... »."""
    if standing(props):
        return "standing: no merge closes it"
    found = {}
    for key, raw in props.items():
        text, m = _text(raw), LEFT.match(str(key))
        if m and text:
            found.setdefault(m.group(1).lower(), text)
    last = max((k for k, v in props.items() if str(k).lower().startswith("progress") and v), default="", key=str)
    said = PROGRESS_LEFT.search(_text(props.get(last)))
    found["progress"] = said.group(1) if said else ""
    found["external_blocker"] = _text(props.get("external_blocker"))
    for key, what in (("left", "left"), ("open", "open"), ("external_blocker", "waits on"), ("progress", "left")):
        value = found.get(key)
        if value:
            return f"{what}: " + (value if len(value) <= 80 else value[:77].rstrip(" ,;:") + "...")
    return ""


def _text(value) -> str:
    """A prop's text on one line, '' for none."""
    return " ".join(str(value or "").split())


def has_fragment_folder(repo: Path, end: str) -> bool:
    """Whether ``end`` holds a changelog fragment folder (``changes/`` or ``packages/<name>/changes/``, the folders
    :func:`is_fragment` reads)."""
    for d in _git(repo, "ls-tree", "-r", "-d", "--name-only", end).splitlines():
        parts = PurePosixPath(d).parts
        if parts == ("changes",) or (len(parts) == 3 and parts[0] == "packages" and parts[2] == "changes"):
            return True
    return False


def _read(out: Plan, repos: list[tuple[str, Path]], since: str, until: str, ledger: bool = False,
          days: Days | None = None) -> None:
    """Each repo's merged PRs into ``out.prs``, its range into ``out.ranges``, or why it was not read (``ledger``, the
    overlay's: nor a repo with no changelog fragment folder). The repos are read side by side (their git runs, ~0.1 s
    each on Windows, six or so a repo), their answers taken in their order."""
    if len(repos) > 1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=min(len(repos), 8)) as pool:
            futures = [pool.submit(_read_repo, name, path, out.version, since, until, ledger, days)
                       for name, path in repos]
            answers = (f.result() for f in futures)
            _take(out, repos, answers)
        return
    _take(out, repos, (_read_repo(name, path, out.version, since, until, ledger, days) for name, path in repos))


def _take(out: Plan, repos: list[tuple[str, Path]], answers) -> None:
    """Each repo's answer (:func:`_read_repo`) into ``out``, in the repos' order."""
    for (name, _), (read, prs, said) in zip(repos, answers):
        if not read:
            out.skipped[name] = said
            continue
        out.prs += prs
        out.ranges[name] = said


def _read_repo(name: str, path: Path, version: str, since: str, until: str, ledger: bool,
               days: Days | None = None) -> tuple[bool, list[MergedPR], str]:
    """(True, its merged PRs, its range) of one repo, or (False, [], why it was not read)."""
    try:
        start, end, said = span(path, version, since, until, days if isinstance(name, hosted.GuestName) else None)
        if ledger and not has_fragment_folder(path, end):
            return False, [], (f"{NO_LEDGER} at {end}: its PR titles name the items they file, "
                               "not what merged")
        prs = merged_prs(path, name, start, end)
    except CloseError as exc:
        return False, [], str(exc)
    return True, prs, said


def _map(out: Plan, wp: waves.Plan, ids: set[str]) -> None:
    """Each PR's items sorted by their status, a reverted PR left out, what names nothing listed."""
    gone = _reverted(out.prs)
    reverts = {id(r) for r in gone.values()}
    for pr in out.prs:
        if id(pr) in gone:
            out.reverted[pr.ref] = gone[id(pr)].ref
            continue
        hits, stray = items_of(pr, ids)
        out.stray += [f"{pr.ref}: {f}" for f in stray]
        if not hits and id(pr) not in reverts:   # a revert of a PR not in the range is said
            out.unmapped.append(pr)
        for i in hits:
            _place(out, i, wp.status(i), pr)


def _place(out: Plan, item: str, status: str, pr: MergedPR) -> None:
    if status in waves.OPEN:
        out.to_close.setdefault(item, []).append(pr)
    elif status in CLOSED:
        out.closed.setdefault(item, []).append(pr)
    else:
        out.other[item] = status or "no status"


def outcome(prs: list[MergedPR]) -> str:
    return "; ".join(dict.fromkeys(p.title for p in prs if p.title))


def refs(p: Plan, item: str) -> str:
    """props.pr for ``item``: the refs it holds already (an earlier PR of it), then its merged PRs', once each."""
    have = [x.strip() for x in p.earlier.get(item, "").split(",") if x.strip()]
    return ", ".join(dict.fromkeys([*have, *(x.ref for x in p.to_close[item])]))


def write(store: Path, p: Plan, done: list[str]) -> None:
    """Each item of ``p.to_close`` closed done with its PRs, the outcome from their titles, dated by the last merge;
    ``done`` gets each id as it is written (what a failure part way left written)."""
    for item, prs in p.to_close.items():
        graph.close_item(store, item, refs(p, item), outcome(prs), today=max(x.day for x in prs))
        done.append(item)


def render(p: Plan, written: bool) -> list[str]:
    lines = [f"wave {p.version} ({p.wave}): {len(p.prs)} merged PR(s) read"]
    lines += [f"  {repo}: {rng}" for repo, rng in p.ranges.items()]
    lines += [f"  {repo}: not read: {why}" for repo, why in p.skipped.items()]
    verb = "closed" if written else "to close"
    for item in p.to_close:
        where = " (not in this wave)" if item in p.outside else ""
        lines.append(f"{verb}: {item}{where} --pr \"{refs(p, item)}\" --outcome \"{outcome(p.to_close[item])}\"")
    for item, prs in p.closed.items():
        lines.append(f"already closed: {item} ({', '.join(x.ref for x in prs)})")
    for item, status in p.other.items():
        lines.append(f"left as it is: {item} ({status})")
    for item, why in p.owner.items():
        lines.append(f"left to its owner: {why}")
    for item, why in p.kept.items():
        lines.append(f"work left, not closed: {item} ({why})")
    for item, prs in p.named.items():
        lines.append(f"named by a merged pull request, not closed: {item} ({', '.join(x.ref for x in prs)})")
    if p.named:
        lines.append("  (their titles name them, no changelog fragment does: brain item close each one that is "
                     "finished)")
    for pr, by in p.reverted.items():
        lines.append(f"reverted: {pr} by {by}: its items left out")
    for pr in p.unmapped:
        lines.append(f"names no item: {pr.ref} {pr.title}")
    for f in p.stray:
        lines.append(f"fragment names no item: {f}")
    for item in p.waiting:
        lines.append(f"no merged PR: {item} (still to merge, or brain wave close {p.version} --carry-to)")
    tail = "written; then brain sync and brain check" if written else "not written: --write"
    lines.append(f"close-merged {p.version}: {len(p.to_close)} item(s) {verb}, {len(p.closed)} already closed, "
                 f"{len(p.kept)} with work left, {len(p.named)} named only, {len(p.waiting)} with no merged PR; "
                 f"{tail}")
    return lines
