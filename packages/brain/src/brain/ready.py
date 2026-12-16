"""The items that just became free to start (wi-brain-dependency-ready-alert), at zero token: ``brain alerts``
(source ``ready``, level info), ``brain next`` and ``brain next --all`` announce a startable item whose last
prerequisite was met in the last :data:`READY_DAYS` days, in a wave or in none.

- **startable**: brain.waves.Plan.startable (todo, every prerequisite met, nothing waiting on the owner, held by no
  other worker), another store's prerequisite read there, an engine change met only once the pinned release holds it
  (brain.releasedeps, :func:`link`);
- **the day**: the latest day one of its prerequisites was met (brain.releasedeps.Gate.met_on: its ``props.done`` or
  ``props.reached``, or the day the release that holds it was pinned). A prerequisite without a day is passed over;
  an item none of whose prerequisites has one is not announced, and neither is one created after that day: it was
  born free.

The window is short because the list is a nudge, not a queue: on a planning store of 2000 items, 7 days announced
about 85 items and 3 days a third of them. Nothing is written: an item leaves the list by its age or its start.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from . import releasedeps, waves

READY_DAYS = 3
KEYS = ("id", "title", "priority", "day", "met")   # a row's keys (brain next --json's ready)
SHOWN = 10


def link(plan: waves.Plan, root: Path | None, store: Path, gate: releasedeps.Gate | None = None) -> waves.Plan:
    """``plan`` (of ``store``) with what its prerequisites need beyond its store: the nodes other stores of the
    registry hold (whole, their props included: the gate reads their pull requests) and the gate of the pinned
    engine release (``gate``, when already read)."""
    from . import crossstore
    wanted = crossstore.outside(store, set(plan.nodes))
    if wanted:
        for _, other in crossstore.holders(root, store):
            plan.foreign.update({k: n for k, n in nodes_of(other).items()
                                 if k in wanted and k not in plan.foreign})
    plan.gate = gate if gate is not None else releasedeps.read(root)
    return plan


def nodes_of(store: Path) -> dict[str, dict]:
    """A store's nodes by id, a file that does not parse left out (its own check says so)."""
    from . import crossstore
    out: dict[str, dict] = {}
    for f in sorted((store / "nodes").glob("*.yaml")):
        try:
            out.update({str(n["id"]): n for n in waves._list(f) if isinstance(n, dict) and n.get("id")})
        except crossstore._unreadable():
            continue
    return out


def rows(plan: waves.Plan, today: date, days: int = READY_DAYS, only=None) -> list[dict]:
    """The items of ``plan`` (``only`` these ids) whose last prerequisite was met in the last ``days`` days, the
    latest first, then by rank: {id, title, priority, day, met (the prerequisites met that day)}."""
    found = []
    for nid in plan.deps if only is None else [i for i in only if i in plan.deps]:
        last, met = _last(plan, nid)
        if last is None or (today - last).days > days or not plan.is_item(nid) or not plan.startable(nid):
            continue
        if _day(waves._props(plan.nodes[nid]).get("created")) and \
                _day(waves._props(plan.nodes[nid]).get("created")) > last:
            continue
        pri, proposed = plan.ranker.priority(nid)
        found.append({"id": nid, "title": str(plan.nodes[nid].get("title") or ""),
                      "priority": f"{pri}{'?' if pri and proposed else ''}", "day": last.isoformat(), "met": met})
    return sorted(found, key=lambda r: (-date.fromisoformat(r["day"]).toordinal(), plan.ranker.key(r["id"])))


def _last(plan: waves.Plan, nid: str) -> tuple[date | None, list[str]]:
    """(the latest day a prerequisite of ``nid`` was met, those met that day); (None, []) when none has a day."""
    node = plan.nodes.get(nid) or {}
    by: dict[date, list[str]] = {}
    for d in dict.fromkeys(plan.deps.get(nid, ())):
        dep = plan.nodes.get(d) or plan.foreign.get(d) or {}
        day = _day(plan.gate.met_on(dep, node) if plan.gate is not None else releasedeps.day_of(dep))
        if day:
            by.setdefault(day, []).append(d)
    return (max(by), by[max(by)]) if by else (None, [])


def _day(text: object) -> date | None:
    m = releasedeps.DAY.search(str(text or ""))
    try:
        return date.fromisoformat(m.group(0)) if m else None
    except ValueError:   # 2026-02-31
        return None


def line(r: dict) -> str:
    """'wi-x (P1, since 2026-11-11, after wi-a): its title'."""
    pri = f"{r['priority']}, " if r["priority"] else ""
    return f"{r['id']} ({pri}since {r['day']}, after {', '.join(r['met'])}): {waves._short(r['title'], 80)}"


def plain(text: str) -> str:
    """``text`` without what a terminal would act on: another project's title may hold an escape sequence."""
    return "".join(ch if ch.isprintable() else " " for ch in text)


def lines(found: list[dict], shown: int = SHOWN) -> list[str]:
    """brain next's section, [] without a row."""
    if not found:
        return []
    out = [f"Ready: {len(found)} item(s) whose last prerequisite was met in the last {READY_DAYS} days:"]
    out += [plain(f"  {line(r)}") for r in found[:shown]]
    return out + ([f"  and {len(found) - shown} more (--json: ready)"] if len(found) > shown else [])


def alert_rows(found: list[dict]) -> list[dict]:
    """The rows as brain.alerts reads them: key, subject, message."""
    return [{"key": f"ready:{r['id']}", "subject": r["id"],
             "message": f"free to start since {r['day']} (after {', '.join(r['met'])}): {waves._short(r['title'], 100)}"}
            for r in found]
