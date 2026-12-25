"""The open items closest to a title, shown where a double is born (wi-brain-idea-triage), at zero token.

``brain item add`` and a lesson that becomes an item (``brain lesson add`` and ``seen``, ``brain lint lessons
--propose``) print the :data:`FIRST` open work items whose titles are closest to the new one. Nothing is refused nor
linked: a neighbour is most often a parent, a sibling or the next step, and the reader says which. An agent's session is
shown no title of the personal sphere (:func:`shown`).

**Close**: the cosine of the two titles' content words (brain.lint.words), each word weighted by how rare it is among
the open items' titles; two titles that share fewer than :data:`MIN_SHARED` words are not close. Over the doubles a
triage found by hand, this measure held the twin among its first three more often than the words brain.speccontext
ranks a brainstorm's neighbours by, which reads one title's rarest words alone.
"""

from __future__ import annotations

import math
from collections import Counter
from pathlib import Path
from typing import Callable, Iterable

from . import graph, lint, waves

FIRST = 3
MIN_SHARED = 2
SHOWN = 110   # a title's characters on its line


def _title(node: dict) -> str:
    return " ".join(str(node.get("title") or "").split())   # YAML reads « 2026 » as a number


def closest(nodes: Iterable[dict], title: str, skip: Iterable[str] = (),
            first: int = FIRST) -> list[tuple[float, dict]]:
    """The ``first`` open work items of ``nodes`` closest to ``title`` (score, node), the closest first; those of
    ``skip`` are left out."""
    skip, said = set(skip), lint.words(title)
    pool = [(n, lint.words(_title(n))) for n in nodes
            if n.get("type") == "WorkItem" and n.get("status") in waves.OPEN and n.get("id") not in skip]
    held = Counter(w for _, words in pool for w in words)

    def weigh(words: frozenset) -> float:   # squared, as both vectors of the cosine carry each weight
        return sum((math.log((len(pool) + 1) / (held[w] + 1)) + 0.1) ** 2 for w in sorted(words))

    size, found = weigh(said), []
    for n, words in pool:
        both = said & words
        if len(both) >= MIN_SHARED:
            found.append((round(weigh(both) / math.sqrt(size * weigh(words)), 3), n))
    return sorted(found, key=lambda x: (-x[0], str(x[1]["id"])))[:first]


def rows(found: list[tuple[float, dict]]) -> list[str]:
    """One line per neighbour: its id, its status and its title."""
    out = []
    for _, n in found:
        title = _title(n)
        out.append(f"  {n['id']} [{n.get('status')}] {title if len(title) <= SHOWN else title[:SHOWN - 1] + '…'}")
    return out


def shown(store: Path, root: Path | None = None) -> Callable[[dict], bool] | None:
    """Whether this caller may be shown a node of ``store``, None for no node at all: an agent's session sees neither a
    store of the personal sphere nor the items a project of it keeps in another's (brain.agenda ``unseen``), those that
    its slice alone describes in whatever store; by the registry of ``root`` and by the brain's own, when the project
    acted on holds one too. Raises when that cannot be told: the caller then says nothing."""
    from . import agenda
    slices = []
    for at in dict.fromkeys((root, None)):
        without = agenda.unseen(at)
        if agenda._left_out(store, without):
            return None
        slices += agenda.slices(without.names, at) if without.names else []

    def may(node: dict) -> bool:
        try:
            return not any(s.scope.keep(node) for s in slices)
        except Exception:  # noqa: BLE001 - a doubt hides it
            return False
    return may


def of_new(store: Path, nid: str, root: Path | None = None) -> list[str]:
    """What the command that wrote the item ``nid`` prints of its neighbours; [] when it has none, is not open, or when
    who may see them cannot be told (:func:`shown`; ``root``: the brain's). A store that cannot be read says so on its
    line: the item is written already."""
    try:
        may = shown(store, root)
    except Exception:  # noqa: BLE001 - a doubt about who sees a title shows none, and names nothing
        return []
    if may is None:
        return []
    try:
        nodes = {i: n for i, (_, n) in graph.node_index(store).items()}
        node = nodes.get(nid) or {}
        if node.get("type") != "WorkItem" or node.get("status") not in waves.OPEN:
            return []
        found = closest(filter(may, nodes.values()), _title(node), {nid})
    except Exception as exc:  # noqa: BLE001 - a hint: it never fails the command whose item is written
        return [f"close to it: not read ({type(exc).__name__}: {' '.join(str(exc).split())[:120]})"]
    if not found:
        return []
    return ["close to it, already open: if one of them holds this work, extend it and drop the new one (brain item "
            f"close {nid} --status dropped --evidence \"double of ID\")", *rows(found)]
