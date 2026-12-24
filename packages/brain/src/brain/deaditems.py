"""The open items that look finished, shown by ``brain next`` and closed by nobody but a reader
(wi-brain-close-merged-precision), at zero token, from the store and git.

An item outlives its work when nothing reads again what it waited for. Two groups, each only shown:

- **delivered, to close** (:func:`delivered`): the item records its own pull requests and they arrived:

  - it waits on a release (``props.external_blocker`` says release, pin or tag) and the release the brain pins holds
    the engine's pull requests among them and every one the blocker names (brain.releasedeps: the pinned tag's
    history), those of another repo being merged; a blocker that names a later version still waits;
  - or it waits on nothing (no blocker, not ``blocked``, no open lot in ``props.lots``) and each pull request of its
    ``props.pr`` is merged, on the engine's default branch or on that of a registered project's repo.

  Its own pull requests are ``props.pr``'s, else ``props.merged``'s or ``props.merged_<date>``'s: one that the blocker
  alone names is what the item waits for (« turn the key on once the release holds #12 »), not its delivery. One doubt
  is enough to say nothing: a pull request whose repo is not known here (a bare ``#12``, another owner's), one
  reverted since, a ``props.pr`` that says a part or a step. Left out too: an item with ``props.left`` (work left) or
  ``props.open`` (a question), and a standing debt item (brain.closemerged.standing);
- **to look at** (:func:`look_at`), a weaker sign, as often wrong as right: a brainstorm whose answers are recorded
  (``props.decided*``) and a parent whose ``props.lots`` lists items alone, all closed. A question still open on it is
  said.

An item only its owner closes (brain.typologies.owner_clause) is in neither. What cannot be read (no clone, a git that
fails, a repo no project registers, a broken catalog) shows nothing.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, Iterable

from . import closemerged, releasedeps, speccontext, targets, typologies, waves

FIRST = 20   # the items brain next's text names per group; --json holds them all
RELEASE = re.compile(r"\b(?:[Rr]eleases?(?! notes)|[Pp]in(?:ned)?|[Tt]ag(?:ged)?)\b")   # not a card's PIN
VERSION = re.compile(r"(?<![\w.])v?(\d+)\.(\d+)\.(\d+)(?![\w.]*\d)")
MERGED = re.compile(r"merged(?:_\d{4}_\d{2}_\d{2})?")   # not merged_by, nor merged_<number> (another pull request)
PART = re.compile(r"\b(?:parts?|steps?|phases?|slices?|partly|partial)\b", re.I)   # a props.pr that is not the whole
LOTS = "lots"


def _open(nodes: dict[str, dict]) -> list[tuple[str, dict, dict]]:
    """(id, node, props) of each open work item, by id."""
    return [(nid, n, waves._props(n)) for nid, n in sorted(nodes.items())
            if n.get("type") == "WorkItem" and n.get("status") in waves.OPEN]


def _history(repo: Path) -> tuple[set[int], set[int]]:
    """(the pull requests merged on the first-parent line of ``repo``'s default branch, those reverted since)."""
    log = closemerged._git(repo, "log", "--first-parent", "--reverse", f"--format=%B{closemerged.END}",
                           closemerged._default_end(repo), "--")
    found = (closemerged._pr_of(body.strip()) for body in log.split(closemerged.END))   # a newline before each body
    prs = [closemerged.MergedPR("", *pr, "", "") for pr in found if pr]
    gone = closemerged._reverted(prs)
    return {p.number for p in prs}, {p.number for p in prs if id(p) in gone}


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

    def _of(self, repo: str) -> tuple[set[int], set[int]]:
        key = "" if self.engine(repo) else repo
        if key not in self._read:
            try:
                path = Path(self.gate.clone) if not key and self.gate.clone else self._path(repo) if key else None
                self._read[key] = _history(path) if path else (set(), set())
            except (closemerged.CloseError, OSError):
                self._read[key] = (set(), set())
        return self._read[key]

    def released(self, repo: str, number: int) -> bool:
        """Whether the pinned release holds an engine pull request, not reverted since."""
        return self.engine(repo) and number in self.gate.known and number not in self._of(repo)[1]

    def merged(self, repo: str, number: int) -> bool:
        if not repo:
            return False
        there, gone = self._of(repo)
        if self.engine(repo):
            there = self.gate.known | self.gate.pending
        return number in there and number not in gone


def _own(props: dict) -> list[tuple[str, int]]:
    """The pull requests an item records as its own: ``props.pr``'s, else those of its ``merged`` props."""
    return releasedeps.refs(props.get("pr")) or [r for k, v in props.items() if MERGED.fullmatch(str(k))
                                                 for r in releasedeps.refs(v)]


def _versions(text: str) -> list[tuple[int, ...]]:
    return [tuple(map(int, m.groups())) for m in VERSION.finditer(text)]


def _awaited(blocker: str, own: list[tuple[str, int]], merges: _Merges) -> bool:
    """Whether ``blocker`` waits for a release and the pinned one is it, holding the item's ``own`` pull requests."""
    pin = _versions(merges.gate.pin)
    return bool(RELEASE.search(blocker) and any(merges.engine(r) for r, _ in own)
                and all(merges.released(r, n) if merges.engine(r) else merges.merged(r, n) for r, n in own)
                and all(merges.released(r, n) for r, n in releasedeps.refs(blocker))
                and all(pin and v <= pin[0] for v in _versions(blocker)))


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


def _owners(kinds: typologies.Kinds | None) -> Callable[[dict], bool]:
    """Whether an item of these props is its owner's to close; a catalog that cannot be read says yes of all."""
    kinds = kinds or typologies.Kinds()
    try:
        cat = kinds.cat or typologies.engine()
    except ValueError:   # a CatalogError is one: a broken install
        return lambda props: True
    return lambda props: typologies.owner_clause(props, kinds.lifecycle, cat) is not None


def delivered(nodes: dict[str, dict], gate: releasedeps.Gate,
              repos: Callable[[], Iterable[tuple[str, Path]]] = tuple, kinds: typologies.Kinds | None = None,
              every: dict[str, dict] | None = None) -> list[dict]:
    """The open items whose work arrived, by id: ``{"id", "prs", "why"}``, ``prs`` the pull requests recorded and
    ``why`` ``released`` (the awaited release is pinned) or ``merged``. ``repos`` gives the repos known here (name,
    path), the project's own first, asked for only when an item records a pull request of another repo than the
    engine; ``kinds`` what the items' typologies are read with; ``every`` the whole store when ``nodes`` is a slice."""
    merges, owners, out, every = _Merges(gate, repos), _owners(kinds), [], every or nodes
    for nid, n, p in _open(nodes):
        own, why = ([], "") if _held(p, nid, every) else _arrived(n, p, merges)
        if own and not owners(p):
            out.append({"id": nid, "prs": list(dict.fromkeys(f"{r.split('/')[-1]} #{k}" for r, k in own)), "why": why})
    return out


def _held(props: dict, nid: str, every: dict[str, dict]) -> bool:
    """Whether an item says itself that it is not finished, whatever merged."""
    return bool(props.get("left") or props.get("open") or closemerged.standing(props)
                or PART.search(str(props.get("pr") or "")) or (props.get(LOTS) and not _closed(props, nid, every)))


def _arrived(node: dict, props: dict, merges: _Merges) -> tuple[list[tuple[str, int]], str]:
    """(the item's own pull requests, ``released`` or ``merged``) when they all arrived, else ([], "")."""
    blocker = str(props.get("external_blocker") or "").strip()
    if blocker:
        own = _own(props)
        return (own, "released") if merges.gate.on and _awaited(blocker, own, merges) else ([], "")
    own = releasedeps.refs(props.get("pr"))
    ok = node.get("status") != "blocked" and all(merges.merged(*r) for r in own)
    return (own, "merged") if ok else ([], "")


def look_at(nodes: dict[str, dict], skip: Iterable[str] = (), kinds: typologies.Kinds | None = None,
            every: dict[str, dict] | None = None) -> list[dict]:
    """The open items that may be finished, by id, but those of ``skip``: ``{"id", "why", "open"}``, ``open`` whether
    a question still waits on the item (``props.open``); ``kinds`` and ``every`` as :func:`delivered` takes them."""
    out, skip, owners, every = [], set(skip), _owners(kinds), every or nodes
    for nid, n, p in _open(nodes):
        why = "" if nid in skip else "a brainstorm, its answers recorded" if _answered(n, p) \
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
        out.append(f"Delivered, to close ({len(done)}): brain item close ID --pr \"REPO #N\", each once checked (an "
                   "install its blocker asks for)")
        out += _some([f"  {r['id']} ({', '.join(r['prs'])}: "
                      + (f"the pinned {pin} holds it" if r["why"] == "released" else "merged") + ")" for r in done])
    if maybe:
        out.append(f"To look at, maybe finished ({len(maybe)}): close it, or write what is left (props.left)")
        out += _some([f"  {r['id']} ({r['why']}" + ("; props.open still asks" if r["open"] else "") + ")"
                      for r in maybe])
    return out


def _some(rows: list[str]) -> list[str]:
    return rows if len(rows) <= FIRST else [*rows[:FIRST], f"  ... {len(rows) - FIRST} more (--json)"]
