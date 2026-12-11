"""Stale wave placements (wi-brain-wave-stale-placement): the open items a reached wave left behind, at zero token.

A wave's milestone counts only the items still linked to it, so a wave can read 100 % and be reached while items
planned for it fell out of it. Two finding kinds, each naming the item, the reached wave and the fix:

- ``prop``: an open item in no wave (``part_of`` none, carried to none) whose placement names a reached wave: its
  ``props.place`` (brain.placement's strict grammar) or its ``props.wave_planned``, ``props.planned_wave``,
  ``props.wave`` (its free-text grammar), a wave ``sN``, its id or its release, as a pin, a choice or a bound; unless
  its placement is settled elsewhere: a ``props.place`` that names a wave still ahead, no wave at all (items it comes
  after or with, a stage), « out » or « unplaced », or a newer format; else « out » to the owner or for later, or a
  pin, a choice or a bound on a pending wave or on a wave not made yet (a trigger beside the reached wave settles
  nothing);
- ``part_of``: an open item whose wave now is a reached wave: ``part_of`` it and not carried (the wave named is that
  one), or carried (``props.carried_to``) to it (the wave named is the one it was carried to, which left it behind).

An item carried to a pending wave (``part_of`` its first wave, ``props.carried_to`` the wave now) is not stale: that is
how brain.waves represents a carry. A dropped wave is not a reached one: an item whose wave is a dropped one is a plan
error of brain check already; a wave prop naming a dropped wave is not reported here (``brain wave placements`` lists
it as a stale pin).

``brain check`` prints each ``prop`` finding as a warning (exit 0: the old data of a store never turns its check red);
a ``part_of`` finding is the item brain.waves' own warning already names (« wave-sN: reached, and N open item(s)
still in it »), so brain check does not repeat it. ``brain wave retro`` lists both kinds for the waves up to the wave
it measures (threshold ``stale-placement``).
"""

from __future__ import annotations

from dataclasses import dataclass

from . import placement, waves

KEYS = ("wave_planned", "planned_wave", "wave")   # the free-text wave props read, in brain.placement's order
PLACE = placement.KEY                             # props.place, the structured placement (format v1)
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
    carried: bool = False   # its props.carried_to names ``wave``, a reached wave

    def fix(self) -> str:
        if not self.current:
            return "no pending wave to carry it to: add one (brain wave add), or drop it"
        if self.carried:
            return f"brain item set {self.item} props.carried_to={self.current}"
        if self.kind == PART_OF:
            return f"brain item set {self.item} props.carried_to={self.current} (or drop it)"
        place = (f'"place=wave {self.current}"' if self.key == PLACE else f"wave_planned={self.current}")
        return (f"brain item link {self.item} part_of {self.current} (or brain item set {self.item} {place}; for the "
                f"backlog, clear props.{self.key})")

    def line(self) -> str:
        if self.kind == PROP:
            what = f"props.{self.key} {self.text!r} names {self.wave}, reached, and it is in no pending wave"
        elif self.carried:
            what = f"carried to {self.wave}, reached, and carried no further"
        else:
            what = f"part_of {self.wave}, reached, and not carried"
        return f"{self.item}: open, {what}: {self.fix()}"

    def as_dict(self) -> dict:
        return {"item": self.item, "kind": self.kind, "wave": self.wave, "key": self.key, "text": self.text,
                "current": self.current, "carried": self.carried, "fix": self.fix()}


def _current(plan: waves.Plan) -> str:
    pend = [w for w in plan.waves if plan.status(w) == "pending"]
    return pend[0] if pend else ""


def _refs(rd: placement.Reading) -> list[placement.Ref]:
    """The waves a reading names: its pins, its choices, its earliest and latest bounds (« s12 or later »; « after
    s11 » is an earliest bound on s12): a bound on a reached wave is past too."""
    return list(rd.pins) + [r for c in rd.choices for r in c] + list(rd.earliest) + list(rd.latest)


def _reading(text: str, ctx: placement._Ctx, nid: str) -> placement.Reading:
    """The free text read as brain.placement reads it; when the text outside its parentheses holds no placement at
    all, read again with them opened (« with the format wave (s11) »: brain.placement takes a parenthesis for an
    aside). A placement outside them (« after wi-x (was s1) », « its own lot (was s1) », « round 2 (was s1) ») keeps
    the parenthesis an aside: history."""
    rd = placement.read_text(text, ctx.items, "text", nid)
    if not rd.empty() or "(" not in text:
        return rd
    return placement.read_text(text.replace("(", " ").replace(")", " "), ctx.items, "text", nid)


def _place(text: str, ctx: placement._Ctx) -> placement.Reading:
    return placement.read_place(text, ctx.items)


def _live(plan: waves.Plan, ctx: placement._Ctx, n: int | None) -> bool:
    """A wave place still ahead: a pending wave's, or one past every wave there is (a wave not made yet)."""
    if n is None:
        return False
    w = ctx.by_pos.get(n)
    return plan.status(w) == "pending" if w else n > max(ctx.by_pos, default=0)


def _places(ctx: placement._Ctx, rd: placement.Reading) -> list[int]:
    return [n for n in (ctx.seq(r)[0] for r in _refs(rd)) if n is not None]


def _place_settles(plan: waves.Plan, ctx: placement._Ctx, text: str) -> bool:
    """A props.place settles the item unless the waves it names are all past: one that names a wave still ahead, no
    wave at all (items it comes after or with, a stage), « out », « unplaced », or of a newer format (not read)."""
    rd = _place(text, ctx)
    if rd.refused or rd.out or rd.free or rd.before or rd.after_stage:
        return True
    named = _places(ctx, rd)
    return not named or any(_live(plan, ctx, n) for n in named)


def _settled(plan: waves.Plan, ctx: placement._Ctx, nid: str) -> bool:
    """The item's placement is told by something other than a wave it names that is past: a props.place that settles
    it (:func:`_place_settles`); without one, « out » to the owner or for later, or a pin, a choice or a bound on a
    wave still ahead (a prop naming a reached wave beside it is history)."""
    place = str(waves._props(plan.nodes.get(nid) or {}).get(PLACE) or "").strip()
    if place:
        return _place_settles(plan, ctx, place)
    pl = placement.place_of(plan, nid, ctx)
    # a trigger is no settlement here: brain.placement reads « s10, after the schema » as one once the pin on s10,
    # reached, is left out; the text named a wave, which is what fell behind
    return pl.out in ("owner", "later") or any(_live(plan, ctx, n) for n in (pl.pin, *pl.choice, pl.earliest,
                                                                              pl.latest))


def _prop_waves(plan: waves.Plan, ctx: placement._Ctx, nid: str) -> list[tuple[str, str, str]]:
    """(key, text, reached wave id) of each placement prop that names a reached wave, props.place first, in the order
    read; nothing when the item's placement is settled elsewhere (:func:`_settled`)."""
    props = waves._props(plan.nodes.get(nid) or {})
    out = []
    for key in (PLACE, *KEYS):
        text = " ".join(str(props.get(key) or "").split())
        if not text:
            continue
        rd = _place(text, ctx) if key == PLACE else _reading(text, ctx, nid)
        for n in _places(ctx, rd):
            w = ctx.by_pos.get(n)
            if w and plan.status(w) == "reached" and (key, text, w) not in out:
                out.append((key, text, w))
    return [] if not out or _settled(plan, ctx, nid) else out


def _left_in(plan: waves.Plan, nid: str) -> Finding | None:
    """The part_of finding of an item whose wave now is a reached one, else None."""
    now = plan.wave_of(nid)
    if not now or plan.status(now) != "reached":
        return None
    carried = bool(waves._props(plan.nodes[nid]).get("carried_to"))
    return Finding(nid, PART_OF, now, PART_OF, "", _current(plan), carried)


def findings(plan: waves.Plan) -> list[Finding]:
    """The stale placements of the plan's open items, by item."""
    ctx = placement._Ctx.of(plan)
    cur = _current(plan)
    out: list[Finding] = []
    for nid in sorted(k for k in plan.nodes if plan.is_item(k) and plan.status(k) in waves.OPEN):
        if plan.wave_of(nid) or waves._props(plan.nodes[nid]).get("carried_to"):
            left = _left_in(plan, nid)   # its wave is told by its edge or its carry; a prop beside it is history
            out += [left] if left else []
            continue
        out += [Finding(nid, PROP, w, key, text, cur) for key, text, w in _prop_waves(plan, ctx, nid)]
    return out


def up_to(plan: waves.Plan, found: list[Finding], wid: str) -> list[Finding]:
    """The findings whose reached wave is ``wid`` or a wave before it (the retro of ``wid``)."""
    order = {w: i for i, w in enumerate(plan.waves)}
    limit = order.get(wid)
    return [f for f in found if limit is not None and order.get(f.wave, limit + 1) <= limit]


def lines(plan: waves.Plan) -> list[str]:
    """brain check's warnings: one per ``prop`` finding. A ``part_of`` finding is an item of a reached wave's
    « reached, and N open item(s) still in it » warning (brain.waves.warnings, the same items: its wave now is that
    wave), which names the fix too: not repeated."""
    return [f"stale placement: {f.line()}" for f in findings(plan) if f.kind == PROP]
