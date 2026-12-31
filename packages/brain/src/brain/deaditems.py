"""The open items that look finished, shown by ``brain next`` and closed by nobody but a reader
(wi-brain-close-merged-precision), at zero token, from the store and git.

An item outlives its work when nothing reads again what it waited for. Two groups, each only shown:

- **delivered, to close** (:func:`delivered`): the item records its own pull requests, they arrived, and nothing speaks
  against it:

  - it waits on a release alone (``props.external_blocker``) and the release the brain pins holds the engine's pull
    requests among them and every one the blocker names (brain.releasedeps: the pinned tag's history), those of
    another repo being merged;
  - or it waits on nothing (no blocker, not ``blocked``) and each pull request of its ``props.pr`` is merged, on the
    engine's default branch or on that of a registered project's repo.

  Its own pull requests are ``props.pr``'s, else ``props.merged``'s or ``props.merged_<date>``'s: one that the blocker
  alone names is what the item waits for (« turn the key on once the release holds #12 »), not its delivery.

  **One doubt keeps an item out**, and free text is read by what is allowed in it, never by a list of what is not:

  - each of these records, a ``merged`` prop beside ``props.pr`` too, says references, dates, commits and « merged »
    alone (:data:`WHOLE`): any other word (« 1 of 3 », « then the docs ») may say that work is left. A ``merged`` prop
    may also say « on <the owner>'s word », who approved the merge (:func:`_approved`);
  - its blocker is the way from a merge to an install, step by step (:func:`_steps`), and nothing else: one release
    awaited, its tag, its pin, the install. Any other step may be a gesture after the release. A version it names is
    the pin's or an earlier one (an earlier one after « after » or « next »), a day it names is not after the pinned
    tag's;
  - it holds none of :data:`KEPT`, nor a key that starts with ``left`` or ``open``, is no standing debt item, and its
    ``props.lots`` are all closed;
  - no pull request of it was taken out since (:func:`_undone`), nor is in a repo not known here (a bare ``#12``,
    another owner's);
  - what the plan knows (:func:`waiting`): a pending DDR, a prerequisite, another worker's claim, an open item that is
    part of it, a wait on the owner said in prose (brain.ownerwaits, as ``brain check`` warns of it);

- **to look at** (:func:`look_at`), a weaker sign, as often wrong as right: a brainstorm whose answers are recorded
  (``props.decided*``) and a parent whose ``props.lots`` lists items alone, all closed. A question still open on it is
  said; one that says what is left (``props.left``) or stands is left out.

An item only its owner closes (brain.typologies.owner_clause) is in neither. What cannot be read (no clone, a git that
fails, a repo no project registers, a broken catalog) shows nothing.
"""

from __future__ import annotations

import math
import re
from functools import lru_cache
from pathlib import Path
from typing import Callable, Iterable

from . import closemerged, ownerwaits, releasedeps, speccontext, targets, typologies, waves

FIRST = 20   # the items brain next's text names per group; --json holds them all
SHOWN = 80   # a blocker's characters on its item's line
MERGED = re.compile(r"merged(?:_\d{4}_\d{2}_\d{2})?")   # not merged_by, nor merged_<number> (another pull request)
LOTS = "lots"
KEPT = ("needs", "waiting_for", "gate", "after_external", "external_note",   # it waits on somebody or something
        "every", "start", "scheduled",   # it comes back, or has a day of its own
        "done", "dropped")   # it was closed once and reopened on purpose
WHOLE = frozenset("merged and et on at utc".split())   # what a whole delivery is said with, besides its references
URL = re.compile(r"https?://github\.com/", re.I)
COMMIT = re.compile(r"\b(?=[0-9a-f]*\d)[0-9a-f]{7,40}\b")
HOUR = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")
NUMBER = r"(?:v?\d+(?:\.(?:\d+|x))+|v\d+)"   # a version: « 1.0 », « v1 » and « 0.3.x » too, never a bare number
VERSION = re.compile(rf"(?<![\w.-]){NUMBER}(?![\w-])")
MERGE_NOTE = re.compile(r"#(?: merged)?(?: on)?(?: @)?(?: \(~\))?")   # « #12 merged on <day> (<commit>) »
UNDO = re.compile(r"\b(?:revert(?:s|ed|ing)?|undo(?:es|ne)?|undid|(?:back|roll)(?:s|ed|ing)?[ -]?(?:out|back))\b", re.I)
UNDO_GREP = "revert|undo|undid|undone|back|roll"   # what git log selects, in more commits than UNDO keeps
REVERT_BRANCH =re.compile(r"^Merge pull request #\d+ from \S+/revert-(\d+)-")   # what GitHub's button names it


def _open(nodes: dict[str, dict]) -> list[tuple[str, dict, dict]]:
    """(id, node, props) of each open work item, by id."""
    return [(nid, n, waves._props(n)) for nid, n in sorted(nodes.items())
            if n.get("type") == "WorkItem" and n.get("status") in waves.OPEN]


# --- what arrived ----------------------------------------------------------------------------------------------------

def _undone(message: str) -> tuple[set[int], set[str]]:
    """What a commit's message says it takes out, (pull requests, commits): those of each line that says « revert »,
    « back out » or « roll back », as ``git revert``, GitHub's button or a person write it. A line that only speaks of
    a revert counts too: a doubt."""
    m = REVERT_BRANCH.match(message)
    numbers, commits = {int(m.group(1))} if m else set(), set()
    for k, line in enumerate(message.splitlines()):
        if not k and closemerged.MERGE.match(line):
            continue   # its own number, its branch's name
        own = closemerged.SQUASH.match(line.strip()) if not k and not line.lower().startswith("revert") else None
        said = own.group("title") if own else line   # without its own number, at the end of its subject
        if UNDO.search(said):
            numbers |= {n for _, n in releasedeps.refs(said)}   # by number or by address
            commits |= set(COMMIT.findall(said))
    return numbers, commits


def _landings(repo: Path, end: str) -> dict[str, str]:
    """Each commit of ``end`` -> the commit of its first-parent line that brought it."""
    parents = {}
    for line in closemerged._git(repo, "rev-list", "--parents", end, "--").splitlines():
        sha, *above = line.split()
        parents[sha] = above
    line, at = [], next(iter(parents), "")
    while at in parents:
        line.append(at)
        at = parents[at][0] if parents[at] else ""
    out: dict[str, str] = {}
    for main in reversed(line):
        todo = [main]
        while todo:
            sha = todo.pop()
            if sha not in out:
                out[sha] = main
                todo += parents.get(sha, ())
    return out


def _gone(repo: Path, end: str, merges: dict[str, int]) -> set[int]:
    """The pull requests of ``merges`` (merge commit -> number) that a commit of ``end`` says it takes out, by number,
    by merge commit or by a commit of theirs; a commit taken out by the pull request that brought it is that one's own
    affair."""
    log = closemerged._git(repo, "log", "-i", "-E", f"--grep={UNDO_GREP}", f"--format=%H%n%B{closemerged.END}", end,
                           "--")
    out, named = set(), []
    for record in log.split(closemerged.END):
        sha, _, body = record.strip().partition("\n")
        numbers, commits = _undone(body.strip())
        out |= numbers
        named += [(sha, c) for c in commits]
    landed = _landings(repo, end) if named else {}
    for sha, start in named:
        for full in [start] if start in landed else [c for c in landed if c.startswith(start)]:
            if landed[full] != landed.get(sha) and landed[full] in merges:
                out.add(merges[landed[full]])
    return out


def _history(repo: Path) -> tuple[set[int], set[int]]:
    """(the pull requests merged on the first-parent line of ``repo``'s default branch, those taken out since)."""
    end = closemerged._default_end(repo)
    log = closemerged._git(repo, "log", "--first-parent", "--reverse", f"--format=%H%n%B{closemerged.END}", end, "--")
    prs = []
    for record in log.split(closemerged.END):
        sha, _, body = record.strip().partition("\n")
        pr = closemerged._pr_of(body.strip())
        prs += [closemerged.MergedPR("", *pr, sha, "")] if pr else []
    titled = closemerged._reverted(prs)
    return {p.number for p in prs}, {p.number for p in prs if id(p) in titled} | _gone(
        repo, end, {p.sha: p.number for p in prs})


class _Merges:
    """Which pull requests arrived: the engine's by the gate, another repo's by its default branch; a repo is read once,
    and only when an item names it."""

    def __init__(self, gate: releasedeps.Gate, repos: Callable[[], Iterable[tuple[str, Path]]]):
        self.gate, self._repos, self._read = gate, repos, {}
        self._paths: dict[str, Path] | None = None

    def engine(self, repo: str) -> bool:
        return self.gate.on and repo in self.gate.names

    def _path(self, repo: str) -> Path | None:
        """The checkout of ``repo`` (``name`` or ``owner/name``: then its origin's too), None when none is known."""
        if self._paths is None:
            self._paths = {}
            for n, p in self._repos():   # the first of a name stands: the project's own come first
                for key in (n, Path(p).name):
                    self._paths.setdefault(key.lower(), Path(p))
        path = self._paths.get(repo.split("/")[-1])
        if path is None or "/" not in repo:
            return path
        from . import public   # only for a repo named with its owner; brain.branches would bring the cockpit
        slug = public.repo_slug(closemerged._git(path, "remote", "get-url", "origin"))   # a CloseError: _of says none
        return path if slug.lower() == repo else None

    def _of(self, repo: str) -> tuple[set[int], set[int]] | None:
        """:func:`_history` of ``repo``, None when it cannot be read; a gate read from no clone says no revert."""
        key = "" if self.engine(repo) else repo
        if key not in self._read:
            try:
                path = Path(self.gate.clone) if not key and self.gate.clone else self._path(repo) if key else None
                self._read[key] = _history(path) if path else (set(), set())
            except (closemerged.CloseError, OSError):
                self._read[key] = None
        return self._read[key]

    def _stands(self, repo: str, number: int, there: Iterable[int] | None = None) -> bool:
        """Whether a pull request is among ``there`` (its repo's merges when None) and was not taken out since."""
        read = self._of(repo)
        return read is not None and number in (read[0] if there is None else there) and number not in read[1]

    def released(self, repo: str, number: int) -> bool:
        """Whether the pinned release holds an engine pull request, not reverted since."""
        return self.engine(repo) and self._stands(repo, number, self.gate.known)

    def merged(self, repo: str, number: int) -> bool:
        return bool(repo) and self._stands(repo, number,
                                           self.gate.known | self.gate.pending if self.engine(repo) else None)


# --- what an item says -----------------------------------------------------------------------------------------------

def _words(text: str) -> list[str]:
    """The words of ``text`` besides its references, days, hours and commits, lower case."""
    text = releasedeps.PR.sub(" ", URL.sub("", text))
    for known in (releasedeps.DAY, HOUR, COMMIT):
        text = known.sub(" ", text)
    words = (w.removesuffix(".") for w in re.split(r"[\s,;:()/&+]+", text.lower()))
    return [w for w in words if w]


@lru_cache(maxsize=8)
def _approved(names: tuple[str, ...]) -> re.Pattern:
    """« on <name>'s word », the one phrase a merge log may hold besides :data:`WHOLE`: it says who approved the merge,
    never what is left. ``names``: the owner's."""
    return re.compile(rf"(?<![\w-])on\s+(?:{'|'.join(map(re.escape, names)) or '(?!)'})['’]s\s+word(?![\w'’-])", re.I)


def _refs(value: object, names: tuple[str, ...] = ()) -> list[tuple[str, int]] | None:
    """The pull requests ``value`` records, [] when it says nothing, None when it says anything else than whole pull
    requests (:data:`WHOLE`), and, for a log, the word of one of ``names`` (:func:`_approved`)."""
    text = ", ".join(map(str, value)) if isinstance(value, list) else str(value or "")
    found = releasedeps.refs(text)
    return found if (found or not text.strip()) and WHOLE.issuperset(_words(_approved(names).sub(" ", text))) else None


def _own(props: dict, names: tuple[str, ...] = ()) -> list[tuple[str, int]]:
    """The pull requests an item records as its own, in ``props.pr`` and its ``merged`` props; [] when one of these says
    more than that, or may (a ``pr_2``). ``names``: the owner's, whose word a merge log may name."""
    if any(v and re.fullmatch(r"prs|pr_.*", str(k)) for k, v in props.items()):
        return []
    found = [_refs(props.get("pr")), *(_refs(v, names) for k, v in props.items() if MERGED.fullmatch(str(k)))]
    return [] if None in found else [r for refs in found for r in refs]


@lru_cache(maxsize=8)
def _steps(names: frozenset, owner: str) -> tuple[re.Pattern, re.Pattern]:
    """(the step that awaits a release, those that may stand beside it), as :func:`_route` writes a blocker's steps:
    ``#`` for a pull request. ``names``: the engine's; ``owner``: who signs the tag."""
    who = re.escape(owner.lower()) or "(?!)"
    engine = "(?:" + "|".join(["engine", *(re.escape(n) for n in sorted(names))]) + ")"
    state, carries = r"is (?:out|cut|tagged|released|pinned)", r"(?:that|which) (?:carries|holds|contains) (?:it|#)"
    once = r"(?:(?:once|when|until|waits? for|waiting for|waits? until) )?"
    awaited = (rf"{once}(?:(?:the|its|a|{who}'s) )?(?:next )?(?:(?:{engine}|{NUMBER}) )*(?:release|version|tag)"
               rf"(?: {NUMBER})?(?: of the (?:{engine} )?release)?(?: after (?:the )?{NUMBER})?(?: {carries})?"
               rf"(?: {state})?|{once}(?:{NUMBER}|it|#) {state}")
    install = (rf"(?:(?:the|{who}) )?install(?:s|ed|\.ps1|\.sh)?(?: it)?(?: -apply)?(?: by {who})?"
               rf"(?: on (?:each|every|all|the) machines?)?(?: by {who})?")
    beside = (rf"#(?: merged)?|{carries}|(?:tagged|released|pinned)|(?:(?:the|its) )?pin(?: pr)?|{install}"
              rf"|{who} (?:signs|cuts|tags|pins) (?:the (?:release|tag)|it)")
    return re.compile(awaited), re.compile(beside)


def _version(text: str) -> tuple[float, ...]:
    """« v1.0 » as (1, 0, 0), an ``x`` as later than every number."""
    parts = [math.inf if p == "x" else int(p) for p in text.removeprefix("v").split(".")]
    return tuple(parts + [0] * (3 - len(parts)))


def _route(blocker: str, gate: releasedeps.Gate, owner: str = "") -> bool:
    """Whether ``blocker`` says the way to the pinned release and its install, and nothing more: see the module."""
    text = releasedeps.PR.sub(" # ", URL.sub("", blocker.replace("’", "'")))
    for known, mark in ((releasedeps.DAY, "@"), (COMMIT, "~")):
        text = known.sub(mark, text)
    text = re.sub(r"\( ", "(", " ".join(text.lower().split()))
    text = re.sub(r"#(?:(?: ?,| and| \+)* #)+", "#", MERGE_NOTE.sub("#", text))
    steps = [s.strip() for s in re.split(r"[,:;()]|\.(?=\s|$)|\bthen\b|\band\b", text)]
    if steps[0] == owner.lower():
        steps = steps[1:]   # « Ada: the release ... »
    awaited, beside = _steps(gate.names, owner)
    waits = [s for s in steps if awaited.fullmatch(s)]
    if len(waits) != 1 or re.search(r"\b(?:then|and)\W*$", text) or not all(
            s in waits or beside.fullmatch(s) for s in steps if s):
        return False
    versions, pin = [_version(v) for v in VERSION.findall(text)], VERSION.fullmatch(gate.pin.lower())
    later = re.search(r"\b(?:next|after)\b", waits[0])   # the version named with one of them is not the awaited one
    return all(pin and (v < _version(pin.group()) if later else v <= _version(pin.group())) for v in versions) and all(
        d <= gate.cut for d in releasedeps.DAY.findall(blocker))


def _awaited(blocker: str, own: list[tuple[str, int]], merges: _Merges, owner: str) -> bool:
    """Whether ``blocker`` waits for a release alone and the pinned one is it, holding the item's ``own`` pull
    requests."""
    return bool(any(merges.engine(r) for r, _ in own) and _route(blocker, merges.gate, owner)
                and all(merges.released(r, n) if merges.engine(r) else merges.merged(r, n) for r, n in own)
                and all(merges.released(r, n) for r, n in releasedeps.refs(blocker)))


def _lots(props: dict, nid: str) -> list[str]:
    """The ids ``props.lots`` names, but the item's own."""
    ids = dict.fromkeys(m.group(1).rstrip(".") for m in targets._ID_RE.finditer(str(props.get(LOTS) or "")))
    return [i for i in ids if i != nid]


def _closed(props: dict, nid: str, every: dict[str, dict]) -> bool:
    """Whether ``props.lots`` lists work items alone, all closed: a lot said in words, or filed nowhere here, may be
    open."""
    lots = _lots(props, nid)
    return bool(lots) and not re.search(r"\w", targets._ID_RE.sub("", str(props[LOTS]))) and all(
        (every.get(i) or {}).get("type") == "WorkItem" and every[i].get("status") not in waves.OPEN for i in lots)


def _left(props: dict, *starts: str) -> bool:
    """Whether an item says what is left, by a key that starts with one of ``starts`` (``left_2026_12_20`` too), or
    stands."""
    return closemerged.standing(props) or any(v and str(k).lower().startswith(starts) for k, v in props.items())


def _held(props: dict, nid: str, every: dict[str, dict]) -> bool:
    """Whether an item says itself that it is not finished, whatever merged."""
    return bool(_left(props, "left", "open") or any(props.get(k) for k in KEPT)
                or (props.get(LOTS) and not _closed(props, nid, every)))


def _owners(kinds: typologies.Kinds | None) -> Callable[[dict], bool]:
    """Whether an item of these props is its owner's to close; a catalog that cannot be read says yes of all."""
    kinds = kinds or typologies.Kinds()
    try:
        cat = kinds.cat or typologies.engine()
    except ValueError:   # a CatalogError is one: a broken install
        return lambda props: True
    return lambda props: typologies.owner_clause(props, kinds.lifecycle, cat) is not None


# --- the two groups --------------------------------------------------------------------------------------------------

def waiting(plan: waves.Plan, root: Path | None = None) -> set[str]:
    """The items the plan itself knows unfinished: a pending DDR, a prerequisite not met, another worker's claim, an
    open item that is part of it, or a wait on the owner (of the brain at ``root``) said in prose; every open item when
    that prose cannot be read."""
    try:
        prose = {nid for nid, _, _ in ownerwaits.findings(plan, ownerwaits.names(root))}
    except Exception:  # noqa: BLE001 - props of an odd shape: a doubt, and brain next never fails on them
        return {nid for nid, _, _ in _open(plan.nodes)}
    parents = {str(e.get("to")) for e in plan.edges
               if e.get("type") == "part_of" and plan.status(str(e["from"])) in waves.OPEN}
    return {nid for nid, _, _ in _open(plan.nodes)
            if nid in parents or nid in prose or plan.ddrs.get(nid) or plan.blockers(nid) or plan.held(nid)}


def delivered(nodes: dict[str, dict], gate: releasedeps.Gate,
              repos: Callable[[], Iterable[tuple[str, Path]]] = tuple, kinds: typologies.Kinds | None = None,
              every: dict[str, dict] | None = None, skip: Iterable[str] = (), owner: str = "",
              names: Iterable[str] = ()) -> list[dict]:
    """The open items whose work arrived, by id, but those of ``skip`` (:func:`waiting`'s): ``{"id", "prs", "why",
    "blocker"}``, ``prs`` the pull requests recorded, ``why`` ``released`` (the awaited release is pinned) or
    ``merged``, ``blocker`` the start of what it waits on. ``repos`` gives the repos known here (name, path), the
    project's own first, asked for only when an item records a pull request of another repo than the engine; ``kinds``
    what the items' typologies are read with; ``every`` the whole store when ``nodes`` is a slice; ``owner`` the
    owner's name, as a blocker says it, ``names`` all of theirs, as a merge log may (brain.ownerwaits.names)."""
    merges, owners, out, every, skip = _Merges(gate, repos), _owners(kinds), [], every or nodes, set(skip)
    names = tuple(names)
    for nid, n, p in _open(nodes):
        own, why = ([], "") if nid in skip or _held(p, nid, every) else _arrived(n, p, merges, owner, names)
        if own and not owners(p):
            out.append({"id": nid, "prs": list(dict.fromkeys(f"{r.split('/')[-1]} #{k}" for r, k in own)), "why": why,
                        "blocker": waves._short(p.get("external_blocker") or "", SHOWN)})
    return out


def _arrived(node: dict, props: dict, merges: _Merges, owner: str,
             names: tuple[str, ...]) -> tuple[list[tuple[str, int]], str]:
    """(the item's own pull requests, ``released`` or ``merged``) when they all arrived, else ([], "")."""
    blocker, own = str(props.get("external_blocker") or "").strip(), _own(props, names)
    if blocker:
        return (own, "released") if merges.gate.on and _awaited(blocker, own, merges, owner) else ([], "")
    own = own if props.get("pr") else []   # a merge logged alone may be a step's
    ok = node.get("status") != "blocked" and all(merges.merged(*r) for r in own)
    return (own, "merged") if ok else ([], "")


def look_at(nodes: dict[str, dict], skip: Iterable[str] = (), kinds: typologies.Kinds | None = None,
            every: dict[str, dict] | None = None) -> list[dict]:
    """The open items that may be finished, by id, but those of ``skip``: ``{"id", "why", "open"}``, ``open`` whether
    a question still waits on the item (``props.open``); ``kinds`` and ``every`` as :func:`delivered` takes them."""
    out, skip, owners, every = [], set(skip), _owners(kinds), every or nodes
    for nid, n, p in _open(nodes):
        why = "" if nid in skip or _left(p, "left") else "a brainstorm, its answers recorded" if _answered(n, p) \
            else f"its {len(_lots(p, nid))} lot(s) closed" if _closed(p, nid, every) else ""
        if why and not owners(p):
            out.append({"id": nid, "why": why, "open": bool(p.get("open"))})
    return out


def _answered(node: dict, props: dict) -> bool:
    return speccontext.is_brainstorm(node) and any(str(k).startswith("decided") and v for k, v in props.items())


def lines(done: list[dict], maybe: list[dict], pin: str = "") -> list[str]:
    """What brain next says of both groups; [] when they are empty."""
    out = []
    if done:
        out.append(f"Delivered, to close ({len(done)}): brain item close ID --pr \"REPO #N\", each once checked (what "
                   "else its blocker asks for, an install)")
        out += _some([f"  {r['id']} ({', '.join(r['prs'])}: "
                      + (f"the pinned {pin} holds it); its blocker: {r['blocker']}" if r["why"] == "released"
                         else "merged)") for r in done])
    if maybe:
        out.append(f"To look at, maybe finished ({len(maybe)}): close it, or write what is left (props.left)")
        out += _some([f"  {r['id']} ({r['why']}" + ("; props.open still asks" if r["open"] else "") + ")"
                      for r in maybe])
    return out


def _some(rows: list[str]) -> list[str]:
    return rows if len(rows) <= FIRST else [*rows[:FIRST], f"  ... {len(rows) - FIRST} more (--json)"]
