"""The priorities proposed, then validated by the owner (wi-brain-priority-proposal), at zero token. The score is
brain.ranking's (:func:`brain.ranking.propose`); this module writes it and reads it back:

- :func:`propose_new`: ``brain item add`` without ``--priority`` writes the proposal on the new work item:
  ``props.priority_proposed``, its ``priority_proposed_reason`` (the score's parts) and ``priority_proposed_by:
  score``, the mark of a proposal not validated that brain sync may redo;
- :func:`recompute`: ``brain sync`` (and ``brain item priority --recompute``) redoes the score's proposals of the open
  items when their signals moved (the level or its reason changed). It never touches a validated priority
  (``props.priority``), nor a proposal another module wrote (the audit's, a lesson's: no ``priority_proposed_by``);
- :func:`validate`: the owner's validation (``brain item priority ID... --accept`` or ``--set P``):
  ``props.priority`` and ``props.priority_validated`` (« <owner>, <date>: P1 as proposed », or « P2 (proposed P1) »);
  the proposal stays beside it, so that how often the owner changes it can be counted;
- :func:`lane`: the proposals waiting on the owner, ranked as brain next ranks (``brain queue``, ``brain next`` and
  ``brain item priority`` list them for a batch validation);
- :func:`backfill`: what the score proposes for the open items whose priority carries no validation
  (``props.priority`` without ``priority_validated`` or ``validated``), against the priority they hold; a report,
  and with ``write`` (``brain item priority --backfill --write``) the score's proposal written beside each priority
  it disagrees with (``priority_proposed_by: backfill``), never changing ``props.priority``. The lane lists those
  (``P2->P3?``); ``--accept`` takes the proposal, ``--set P`` any level, both stamping the validation, after which
  the item leaves the backfill. A backfill's proposal is not recomputed by brain sync: a new ``--backfill --write``
  refreshes it, and takes it away where the score now agrees.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from pathlib import Path

from . import graph, ranking, waves

VALIDATED = "priority_validated"   # the owner's validation stamp: "<by>, <date>: P1 as proposed"


class PriorityError(Exception):
    """A validation refused: an unknown item, nothing proposed to accept, a level off the scale."""


def _props(node: dict) -> dict:
    p = node.get("props")
    return p if isinstance(p, dict) else {}


def _plan(store: Path) -> tuple[waves.Plan, str, str]:
    """The store's plan, its current wave and the next one (ids, "" when none)."""
    plan = waves.load(store)
    pend = waves.pending_waves(plan)
    return plan, (pend[0] if pend else ""), (pend[1] if len(pend) > 1 else "")


def _validated(p: dict) -> bool:
    return str(p.get("priority") or "") in ranking.PRIORITY


def proposal(store: Path, nid: str, today: date | None = None) -> ranking.Proposal:
    """The priority the score proposes for ``nid`` now."""
    plan, cur, nxt = _plan(store)
    return ranking.propose(plan, nid, today or date.today(), cur, nxt)


def _sets(pr: ranking.Proposal) -> list[str]:
    return [f"priority_proposed={pr.priority}", f"priority_proposed_reason={pr.reason()}",
            f"priority_proposed_by={ranking.PROPOSED_BY}"]


def propose_new(store: Path, nid: str, today: date | None = None) -> ranking.Proposal | None:
    """Write the score's proposal on an open work item that carries no priority, validated or proposed; None when it
    carries one or is closed (nothing written)."""
    found = graph.node_index(store, generated=False).get(nid)
    if found is None:
        raise PriorityError(f"{nid}: unknown node")
    p = _props(found[1])
    if (found[1].get("type") != "WorkItem" or found[1].get("status") not in ranking.OPEN or p.get("priority")
            or p.get("priority_proposed")):
        return None
    pr = proposal(store, nid, today)
    graph.set_item(store, nid, _sets(pr))
    return pr


def recompute(store: Path, *, write: bool, today: date | None = None) -> list[tuple[str, str, ranking.Proposal]]:
    """(id, the level it held, the proposal now) of each open work item whose score's proposal moved: its level or
    its reason. ``write``: the new proposal written. A validated priority and another module's proposal are left."""
    plan, cur, nxt = _plan(store)
    today = today or date.today()
    out = []
    for nid, n in sorted(plan.nodes.items()):
        p = _props(n)
        if (n.get("type") != "WorkItem" or n.get("status") not in ranking.OPEN or _validated(p)
                or p.get("priority_proposed_by") != ranking.PROPOSED_BY):
            continue
        pr = ranking.propose(plan, nid, today, cur, nxt)
        if pr.priority != p.get("priority_proposed") or pr.reason() != p.get("priority_proposed_reason"):
            out.append((nid, str(p.get("priority_proposed") or ""), pr))
    if write:
        for nid, _, pr in out:
            graph.set_item(store, nid, _sets(pr))
    return out


def validate(store: Path, ids: list[str], *, by: str, today: date | None = None,
             level: str = "") -> list[tuple[str, str, str]]:
    """The owner's validation of each item: (id, the priority now, the stamp). ``level`` empty: the proposal as it
    stands (refused on an item already validated or with nothing proposed); else that level, on any work item (a
    validated priority changed is validated again). Every item is checked before one is written."""
    level = level.strip().upper()
    if level and level not in ranking.PRIORITY:
        raise PriorityError(f"{level}: not a priority (P0 to P3)")
    index = graph.node_index(store, generated=False)
    today = today or date.today()
    plan = []
    for nid in ids:
        found = index.get(nid)
        if found is None or found[1].get("type") != "WorkItem":
            raise PriorityError(f"{nid}: no work item of that id")
        p = _props(found[1])
        proposed = str(p.get("priority_proposed") or "").rstrip("?")
        proposed = proposed if proposed in ranking.PRIORITY else ""
        if not level and _validated(p) and not ranking.backfilled(p):
            raise PriorityError(f"{nid}: its priority {p['priority']} is validated already (--set P to change it)")
        if not level and not proposed:
            raise PriorityError(f"{nid}: nothing proposed to accept (--set P gives it one)")
        new = level or proposed
        held = str(p.get("priority") or "")
        stamp = f"{by}, {today.isoformat()}: {new}" + (" as proposed" if new == proposed
                                                       else f" (proposed {proposed})" if proposed else "")
        if ranking.backfilled(p):   # the hand priority it replaces, or keeps
            stamp += f", was {held}" if new != held else ", kept against the proposal"
        plan.append((nid, new, stamp))
    for nid, new, stamp in plan:
        graph.set_item(store, nid, [f"priority={new}", f"{VALIDATED}={stamp}"])
    return plan


def lane(store: Path) -> list[dict]:
    """The proposals waiting on the owner (brain.ranking.proposed_only), in brain next's order: the level proposed,
    the owner's order, value over effort."""
    plan = waves.load(store)
    return rows(plan.nodes, plan.ranker)


def rows(nodes: dict, ranker: ranking.Ranker | None = None) -> list[dict]:
    """The proposals waiting on the owner among ``nodes``, ranked by ``ranker`` (brain next's order), else by the
    level proposed then the id (brain queue's lane, which reads no edge for it)."""
    ids = ranking.proposed_only(nodes)
    ids = ranker.ranked(ids) if ranker is not None else sorted(
        ids, key=lambda i: (ranking.PRIORITY[str(_props(nodes[i]).get("priority_proposed")).rstrip("?")], i))
    out = []
    for nid in ids:
        n = nodes[nid]
        p = _props(n)
        out.append({"id": nid, "title": " ".join(str(n.get("title") or "").split()), "status": n.get("status"),
                    "proposed": str(p.get("priority_proposed")).rstrip("?"),
                    "held": str(p.get("priority") or "") if ranking.backfilled(p) else "",
                    "by": str(p.get("priority_proposed_by") or ""),
                    "reason": str(p.get("priority_proposed_reason") or p.get("priority_reason") or "")})
    return out


def mark(row: dict) -> str:
    """``P2?`` for a proposal, ``P2->P3?`` for a backfill's beside the priority held."""
    return f"{row['held']}->{row['proposed']}?" if row.get("held") else f"{row['proposed']}?"


def lane_line(lane_rows: list[dict], owner: str, first: int = 5) -> str:
    """« 3 priorities proposed, to validate by <owner> (P1 1, P2 2): wi-a P1?, wi-b P2?, ...; brain item priority
    ... », "" when none."""
    if not lane_rows:
        return ""
    by = Counter(r["proposed"] for r in lane_rows)
    head = ", ".join(f"{k} {by[k]}" for k in sorted(by, key=lambda k: ranking.PRIORITY.get(k, 9)))
    shown = ", ".join(f"{r['id']} {mark(r)}" for r in lane_rows[:first]) + (
        ", ..." if len(lane_rows) > first else "")
    return (f"{len(lane_rows)} priorit{'y' if len(lane_rows) == 1 else 'ies'} proposed, to validate by {owner} "
            f"({head}): {shown}; brain item priority lists them, ID... --accept or --all --accept validates")


def backfill(store: Path, today: date | None = None, *, write: bool = False) -> dict:
    """What the score proposes for the open work items whose priority carries no validation stamp, against the
    priority they hold: their count, how many agree, the pairs (held -> proposed). ``write``: the score's proposal
    written beside each priority it disagrees with (``priority_proposed``, its reason, ``priority_proposed_by:
    backfill``), and a backfill's proposal the score now agrees with taken away; ``props.priority`` is never changed,
    and an item carrying another module's proposal (the audit's, a lesson's) is left. ``written`` and ``removed``
    name them (with ``write`` false: what it would write)."""
    plan, cur, nxt = _plan(store)
    today = today or date.today()
    pairs: Counter = Counter()
    writes: list[tuple[str, ranking.Proposal]] = []
    removes: list[str] = []
    for nid, n in sorted(plan.nodes.items()):
        p = _props(n)
        if (n.get("type") != "WorkItem" or n.get("status") not in ranking.OPEN or not _validated(p)
                or ranking.stamped(p)):
            continue
        pr = ranking.propose(plan, nid, today, cur, nxt)
        held = str(p["priority"])
        pairs[(held, pr.priority)] += 1
        mine = p.get("priority_proposed_by") in (ranking.BACKFILLED, ranking.PROPOSED_BY) or not p.get(
            "priority_proposed")
        if not mine:
            continue
        if pr.priority != held:
            if (p.get("priority_proposed_by") != ranking.BACKFILLED or p.get("priority_proposed") != pr.priority
                    or p.get("priority_proposed_reason") != pr.reason()):
                writes.append((nid, pr))
        elif p.get("priority_proposed_by") == ranking.BACKFILLED:
            removes.append(nid)
    if write:
        for nid, pr in writes:
            graph.set_item(store, nid, [f"priority_proposed={pr.priority}", f"priority_proposed_reason={pr.reason()}",
                                        f"priority_proposed_by={ranking.BACKFILLED}"])
        for nid in removes:
            graph.set_item(store, nid, ["priority_proposed=", "priority_proposed_reason=", "priority_proposed_by="])
    proposed: Counter = Counter()
    for (_, b), v in pairs.items():
        proposed[b] += v
    return {"items": sum(pairs.values()), "same": sum(v for (a, b), v in pairs.items() if a == b),
            "pairs": {f"{a}->{b}": v for (a, b), v in sorted(pairs.items())},
            "proposed": {k: proposed[k] for k in sorted(proposed, key=lambda k: ranking.PRIORITY[k])},
            "written": [nid for nid, _ in writes], "removed": removes, "write": write}
