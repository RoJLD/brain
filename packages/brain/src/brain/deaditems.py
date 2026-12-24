"""The open items that look finished, shown by ``brain next`` and closed by nobody but a reader
(wi-brain-close-merged-precision), at zero token, from the store and git.

An item outlives its work when nothing reads again what it waited for. Two groups, each only shown:

- **delivered, to close** (:func:`delivered`): the item records its own pull request and that one arrived:

  - it waits on a release (``props.external_blocker`` says release, pin or tag) and the release the brain pins holds
    every engine pull request the item records and its blocker names (brain.releasedeps: the pinned tag's history);
  - or it waits on nothing and each pull request of its ``props.pr`` is merged, on the engine's default branch or on
    that of a registered project's repo.

  Its own pull request is ``props.pr``, else ``props.merged`` or ``props.merged_<date>``: a pull request that the
  blocker alone names is what the item waits for (« turn the key on once the release holds #12 »), not its delivery.
  Left out: an item with ``props.left`` (work left) or ``props.open`` (a question), and a standing debt item
  (brain.closemerged.standing);
- **to look at** (:func:`look_at`), a weaker sign, as often wrong as right: a brainstorm whose answers are recorded
  (``props.decided*``) and a parent whose every lot is closed (the ids its ``props.lots`` names). A question still open
  on it is said.

What cannot be read (no clone, a git that fails, a repo no project registers) shows nothing.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, Iterable

from . import closemerged, releasedeps, speccontext, targets, waves

FIRST = 20   # the items brain next's text names per group; --json holds them all
RELEASE = re.compile(r"\b(?:release|pin|tag)\b", re.I)
MERGED = re.compile(r"merged(?:_\d{4}_\d{2}_\d{2})?")   # not merged_by, nor merged_<number> (another pull request)
LOTS = "lots"


def _open(nodes: dict[str, dict]) -> list[tuple[str, dict, dict]]:
    """(id, node, props) of each open work item, by id."""
    return [(nid, n, waves._props(n)) for nid, n in sorted(nodes.items())
            if n.get("type") == "WorkItem" and n.get("status") in waves.OPEN]


class _Merges:
    """Which pull requests are merged: the engine's by the gate, another repo's by its default branch, read once and
    only when an item names it."""

    def __init__(self, gate: releasedeps.Gate, repos: Callable[[], Iterable[tuple[str, Path]]]):
        self.gate, self._repos, self._read = gate, repos, {}
        self._paths: dict[str, Path] | None = None

    def _numbers(self, repo: str) -> set[int]:
        name = repo.split("/")[-1]
        if self._paths is None:
            self._paths = {}
            for n, p in self._repos():   # the first of a name stands: the project's own come first
                for key in (n, Path(p).name):
                    self._paths.setdefault(key.lower(), Path(p))
        if name not in self._read:
            path = self._paths.get(name)
            try:
                self._read[name] = releasedeps._numbers(path, closemerged._default_end(path)) if path else set()
            except (closemerged.CloseError, OSError):
                self._read[name] = set()
        return self._read[name]

    def merged(self, repo: str, number: int) -> bool:
        if self.gate.on and repo in self.gate.names:
            return number in self.gate.known or number in self.gate.pending
        return bool(repo) and number in self._numbers(repo)


def _own(props: dict) -> list[tuple[str, int]]:
    """The pull requests an item records as its own: ``props.pr``'s, else those of its ``merged`` props."""
    return releasedeps.refs(props.get("pr")) or [r for k, v in props.items() if MERGED.fullmatch(str(k))
                                                 for r in releasedeps.refs(v)]


def delivered(nodes: dict[str, dict], gate: releasedeps.Gate,
              repos: Callable[[], Iterable[tuple[str, Path]]] = tuple) -> list[dict]:
    """The open items whose work arrived, by id: ``{"id", "prs", "why"}``, ``prs`` the pull requests recorded and
    ``why`` ``released`` (the awaited release is pinned) or ``merged``. ``repos`` gives the repos known here (name,
    path), the project's own first, asked for only when an item records a pull request of another repo than the
    engine."""
    merges, out = _Merges(gate, repos), []
    for nid, _, p in _open(nodes):
        if p.get("left") or p.get("open") or closemerged.standing(p):
            continue
        blocker = str(p.get("external_blocker") or "").strip()
        if blocker:
            own = [(r, n) for r, n in _own(p) if r in gate.names]
            waited = own + [(r, n) for r, n in releasedeps.refs(blocker) if r in gate.names]
            if own and gate.on and RELEASE.search(blocker) and all(n in gate.known for _, n in waited):
                out.append(_row(nid, own, "released"))
        else:
            own = releasedeps.refs(p.get("pr"))
            if own and all(merges.merged(r, n) for r, n in own):
                out.append(_row(nid, own, "merged"))
    return out


def _row(nid: str, prs: list[tuple[str, int]], why: str) -> dict:
    return {"id": nid, "prs": list(dict.fromkeys(f"{r.split('/')[-1]} #{n}" for r, n in prs)), "why": why}


def look_at(nodes: dict[str, dict], skip: Iterable[str] = ()) -> list[dict]:
    """The open items that may be finished, by id, but those of ``skip``: ``{"id", "why", "open"}``, ``open`` whether
    a question still waits on the item (``props.open``)."""
    out, skip = [], set(skip)
    for nid, n, p in _open(nodes):
        if nid in skip:
            continue
        ids = dict.fromkeys(m.group(1).rstrip(".") for m in targets._ID_RE.finditer(str(p.get(LOTS) or "")))
        lots = [i for i in ids if i != nid and (nodes.get(i) or {}).get("type") == "WorkItem"]
        if speccontext.is_brainstorm(n) and any(str(k).startswith("decided") and v for k, v in p.items()):
            why = "a brainstorm, its answers recorded"
        elif lots and all(nodes[i].get("status") not in waves.OPEN for i in lots):
            why = f"its {len(lots)} lot(s) closed"
        else:
            continue
        out.append({"id": nid, "why": why, "open": bool(p.get("open"))})
    return out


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
