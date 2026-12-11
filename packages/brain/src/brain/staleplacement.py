"""Stale wave placements (wi-brain-wave-stale-placement): the open items a reached wave left behind, at zero token.

A wave's milestone counts only the items still linked to it, so a wave can read 100 % and be reached while items
planned for it fell out of it. Two finding kinds, each naming the item, the reached wave and the fix:

- ``prop``: an open item whose wave prop (``props.wave``, ``props.wave_planned``, ``props.planned_wave``, read as
  brain.placement reads them: a wave ``sN``, its id or its release) names a reached wave, while the item is in no
  pending wave now (part_of one, or carried to one) and its placement names no pending wave either;
- ``part_of``: an open item ``part_of`` a reached wave and not carried, or carried to a wave that is not pending (no
  ``props.carried_to`` naming a current wave).

An item carried to a pending wave (``part_of`` its first wave, ``props.carried_to`` the wave now) is not stale: that is
how brain.waves represents a carry. A dropped wave is not a reached one: brain check's plan errors cover it.

``brain check`` prints each finding as a warning (exit 0: the old data of a store never turns its check red), and
``brain wave retro`` lists the ones of the waves up to the wave it measures (threshold ``stale-placement``).
"""

from __future__ import annotations

from dataclasses import dataclass

from . import placement, waves

KEYS = ("wave_planned", "planned_wave", "wave")   # the wave props read, in brain.placement's order
PROP, PART_OF = "prop", "part_of"
KINDS = (PROP, PART_OF)


@dataclass(frozen=True)
class Finding:
    """One open item left behind by the reached wave ``wave``: ``kind`` prop (``key`` names the prop and ``text`` its
    value) or part_of; ``current`` the first pending wave the fix names ('' when there is none)."""
    item: str
    kind: str
    wave: str
    key: str
    text: str
    current: str
    carried: bool = False   # it has a props.carried_to (naming a wave that is not pending)

    def fix(self) -> str:
        if not self.current:
            return "no pending wave to carry it to: add one (brain wave add), or drop it"
        if self.carried:
            return f"brain item set {self.item} props.carried_to={self.current}"
        if self.kind == PART_OF:
            return f"brain item set {self.item} props.carried_to={self.current} (or drop it)"
        return (f"brain item link {self.item} part_of {self.current} (or brain item set {self.item} "
                f"wave_planned={self.current}; for the backlog, clear props.{self.key})")

    def line(self) -> str:
        if self.kind == PROP:
            what = f"props.{self.key} {self.text!r} names {self.wave}, reached, and it is in no pending wave"
        elif self.carried:
            what = f"part_of {self.wave}, reached, and carried to no pending wave"
        else:
            what = f"part_of {self.wave}, reached, and not carried"
        return f"{self.item}: open, {what}: {self.fix()}"

    def as_dict(self) -> dict:
        return {"item": self.item, "kind": self.kind, "wave": self.wave, "key": self.key, "text": self.text,
                "current": self.current, "fix": self.fix()}


def _current(plan: waves.Plan) -> str:
    pend = [w for w in plan.waves if plan.status(w) == "pending"]
    return pend[0] if pend else ""


def _in_pending(plan: waves.Plan, nid: str) -> bool:
    now = plan.wave_of(nid)
    return bool(now) and plan.status(now) == "pending"


def _refs(rd: placement.Reading) -> list[placement.Ref]:
    """The waves a reading names: its pins, its choices, its earliest and latest bounds (« s12 or later », « after
    s12 »: a bound on a reached wave is past too)."""
    return list(rd.pins) + [r for c in rd.choices for r in c] + list(rd.earliest) + list(rd.latest)


def _reading(text: str, ctx: placement._Ctx, nid: str) -> placement.Reading:
    """The text read as brain.placement reads it; when that names no wave, no stage and no « out », read again with
    its parentheses opened (« with the format wave (s11), beside wi-x »: brain.placement takes a parenthesis for an
    aside)."""
    rd = placement.read_text(text, ctx.items, "text", nid)
    if _refs(rd) or rd.before or rd.after_stage or rd.out or "(" not in text:
        return rd
    return placement.read_text(text.replace("(", " ").replace(")", " "), ctx.items, "text", nid)


def _prop_waves(plan: waves.Plan, ctx: placement._Ctx, nid: str) -> list[tuple[str, str, str]]:
    """(key, text, reached wave id) of each wave prop that names a reached wave, in the order read; nothing when the
    item's placement names a pending wave (its pin or choice): a prop naming a reached wave beside it is history."""
    props = waves._props(plan.nodes.get(nid) or {})
    out = []
    for key in KEYS:
        text = " ".join(str(props.get(key) or "").split())
        if not text:
            continue
        for r in _refs(_reading(text, ctx, nid)):
            n, _why = ctx.seq(r)
            w = ctx.by_pos.get(n) if n is not None else None
            if w and plan.status(w) == "reached" and (key, text, w) not in out:
                out.append((key, text, w))
    if not out:
        return []
    pl = placement.place_of(plan, nid, ctx)
    named = ([pl.pin] if pl.pin is not None else []) + list(pl.choice)
    if any(plan.status(ctx.by_pos.get(n, "")) == "pending" for n in named):
        return []
    return out


def findings(plan: waves.Plan) -> list[Finding]:
    """The stale placements of the plan's open items, by item then kind."""
    ctx = placement._Ctx.of(plan)
    cur = _current(plan)
    out: list[Finding] = []
    for nid in sorted(k for k in plan.nodes if plan.is_item(k) and plan.status(k) in waves.OPEN):
        if _in_pending(plan, nid):
            continue
        carried = bool(waves._props(plan.nodes[nid]).get("carried_to"))
        for w in plan.planned(nid):
            if plan.status(w) == "reached":
                out.append(Finding(nid, PART_OF, w, PART_OF, "", cur, carried))
        if plan.planned(nid):   # its wave is told by its edge; a prop beside it is history
            continue
        out += [Finding(nid, PROP, w, key, text, cur) for key, text, w in _prop_waves(plan, ctx, nid)]
    return out


def up_to(plan: waves.Plan, found: list[Finding], wid: str) -> list[Finding]:
    """The findings whose reached wave is ``wid`` or a wave before it (the retro of ``wid``)."""
    order = {w: i for i, w in enumerate(plan.waves)}
    limit = order.get(wid)
    return [f for f in found if limit is not None and order.get(f.wave, limit + 1) <= limit]


def lines(plan: waves.Plan) -> list[str]:
    """brain check's warnings, one per finding."""
    return [f"stale placement: {f.line()}" for f in findings(plan)]
