"""What an item waits on and what it frees: the one reading of the ``depends_on`` and ``gated_by`` edges that the
queue (brain.queue), the cockpit (brain.cockpit), ``brain status`` (brain.status), the waves (brain.waves) and the
ranking of the whole backlog (brain.backlog) share (wi-brain-next-all), at zero token.

- **can start**: a todo item whose prerequisites are all satisfied (:func:`can_start`). What waits on the owner, a
  claim of another worker or a merge not released yet is the caller's to add (brain.waves.Plan.startable does).
- **frees**: the open nodes that wait on an item, directly or through others, each counted once, a cycle walked once
  and the item itself never counted (:func:`downstream`). A node that is closed waits on nothing, so the walk stops
  there.

Standard library only: the cockpit and the hooks' readers import it at no cost.
"""

from __future__ import annotations

from typing import Callable, Iterable, Mapping

SATISFIED = frozenset({"done", "reached", "validated", "active", "live"})   # research_graph's satisfied prerequisites
WAITS = ("depends_on", "gated_by")   # the edges from an item to what it waits on


def met(node_type: str | None, status: str | None) -> bool:
    """Whether a prerequisite of that type and status is met: one of :data:`SATISFIED`, but for an Idea at ``active``,
    which is being brainstormed and not decided yet. An Idea at ``promoted`` is not met either: what waited on it is linked to
    what it became, and ``research_graph check`` names an item that was left behind (research_graph.model.met, its twin, says the same)."""
    return status in SATISFIED and not (node_type == "Idea" and status == "active")


def prerequisites(edges: Iterable[dict], kinds: tuple[str, ...] = WAITS) -> dict[str, list[str]]:
    """node -> what it waits on, in the edges' order."""
    out: dict[str, list[str]] = {}
    for e in edges:
        if e.get("type") in kinds and e.get("from"):
            out.setdefault(str(e["from"]), []).append(str(e.get("to")))
    return out


def dependents(edges: Iterable[dict], kinds: tuple[str, ...] = WAITS, up: tuple[str, ...] = ()) -> dict[str, set[str]]:
    """node -> the nodes that wait on it: the other way of ``kinds``, and the way of ``up`` (``part_of``: a milestone
    waits on its items)."""
    out: dict[str, set[str]] = {}
    for e in edges:
        src, dst, kind = str(e.get("from")), str(e.get("to")), e.get("type")
        if kind in kinds:
            out.setdefault(dst, set()).add(src)
        elif kind in up:
            out.setdefault(src, set()).add(dst)
    return out


def downstream(starts: Iterable[str], down: Mapping[str, Iterable[str]], is_open: Callable[[str], bool]) -> set[str]:
    """The open nodes that wait on ``starts``, directly or through other open ones: each once, the starts left out (a
    cycle back to one ends there)."""
    starts = set(starts)
    seen: set[str] = set()
    stack = [y for x in starts for y in down.get(x, ())]
    while stack:
        x = stack.pop()
        if x in seen or x in starts or not is_open(x):
            continue
        seen.add(x)
        stack += down.get(x, ())
    return seen


def unmet(targets: Iterable[str], status: Callable[[str], str], kind: Callable[[str], str]) -> list[str]:
    """The prerequisites among ``targets`` not met yet (:func:`met`), in their order; ``kind``: a node's type."""
    return [t for t in targets if not met(kind(t), status(t))]


def can_start(status: str, waits_on: Iterable[str]) -> bool:
    """Whether an item of that status, whose unmet prerequisites are ``waits_on``, can start."""
    return status == "todo" and not list(waits_on)
