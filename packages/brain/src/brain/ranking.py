"""The rank of the work frontier (wi-brain-prioritization), at zero token: the owner's priority first (a confirmed
one before the same one proposed), then the owner's explicit order (``props.order``, lower first), then WSJF, value
over effort, then the id. ``brain next`` lists each wave's items in this order, its quick wins first, and ``--explain``
shows each score's parts; the cockpit's frontier sorts by it and shows the size, the value and the score. Given ages
(``brain next``'s, brain.ageing), an open P2 or P3 item climbs by its age: a quarter of a band per full week beyond
14 days, one band at most, and an aged P2 that reaches the P1s' band ranks after every P1 (``Ranker.key``).

- **Value**, derived by default from the graph (COST-5's default score, ``SCORE``): a base, plus the value of the
  features the item delivers (``delivers`` edges to Feature nodes and their ``props.value``), plus a milestone it moves
  (``part_of`` a milestone of the roadmap: a wave or an era is a timebox, not a milestone moved), plus half a point
  for each open item that depends on it. The owner overrides it on an item with ``props.value`` (high, medium, low)
  and ``props.value_reason``; the override wins, is marked and counted (if it is frequent, the weights are wrong).
- **Effort**, the active hours the item's size stands for (``brain.sizing.HOURS``); an item without a size counts as
  ``DEFAULT_SIZE`` and is marked so.
- **Quick wins**: carried or startable items of size S whose value is high (an override ``high``, or a derived value
  at or above ``HIGH``), named on a line of their own at the top of the wave (the rows keep the rank's order).

- **The priority proposed** (wi-brain-priority-proposal): an item written without a priority gets one proposed at zero
  token, never applied: ``props.priority_proposed`` with its ``priority_proposed_reason``, marked
  ``priority_proposed_by: score``. The total adds to the value above (what it delivers, a milestone moved, what it
  unblocks) the wave it is placed in (``PROPOSAL["wave"]``), the nearest stated deadline (its own ``due`` or
  ``deadline``, or a pending milestone's it is part of), the owner's own words in its idea (``WORDS``: the text in quotes
  when there is some) and its size; ``LEVELS`` turn the total into P1 to P3. A P0 is never scored: it is only
  inherited, like any validated priority of an open item that waits on it (the proposal is at least that). The
  owner validates it (``brain item priority``: ``props.priority`` and ``props.priority_validated``); brain sync
  recomputes the score's proposals when their signals move and never touches a validated priority. ``brain item
  priority --backfill --write`` puts the score's proposal beside a priority no validation stamps where they differ
  (``priority_proposed_by: backfill``), never changing ``props.priority``: the lane lists it for the owner.

Every number here is a written setting, not a hidden constant (spec-brain-psychohistory 4.3); ``brain forecast``
breaks its ties with the same ``SCORE``.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from . import ageing, sizing

# COST-5's default score: value = base + the value of the features delivered + a milestone moved + 0.5 per open
# item unblocked (brain forecast's tie-breaker too).
SCORE = {"base": 1.0, "feature": {"high": 3.0, "medium": 2.0, "low": 1.0}, "milestone": 1.0, "unblocks": 0.5}
VALUE = {"high": 5.0, "medium": 3.0, "low": 1.0}   # an owner's props.value on the derived scale
HIGH = 4.0            # a derived value at or above reads high (a high feature and a milestone moved)
MEDIUM = 2.5          # at or above reads medium, below low
DEFAULT_SIZE = "M"    # the effort of an item without a size
PRIORITY = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
OPEN = ("todo", "doing", "blocked")
TIMEBOXES = ("wave", "era")   # milestone kinds that do not count as a milestone moved


@dataclass(frozen=True)
class Score:
    id: str
    value: float
    parts: dict = field(default_factory=dict)   # base, features, milestone, unblocks (the derivation)
    override: str = ""    # props.value when the owner set one
    size: str = ""        # props.size, "" when none (the effort is DEFAULT_SIZE's)
    hours: float = 0.0
    score: float = 0.0
    aged: float = 0.0     # the priority bands it climbs by its age (brain.ageing), 0 when it is not aged
    age: dict = field(default_factory=dict)   # {days, born, source, priority, band} when aged

    @property
    def level(self) -> str:
        """high, medium or low: the override, else the derived value against HIGH and MEDIUM."""
        if self.override:
            return self.override
        return "high" if self.value >= HIGH else "medium" if self.value >= MEDIUM else "low"

    @property
    def quick_win(self) -> bool:
        return self.size == "S" and self.level == "high"

    def as_dict(self) -> dict:
        return {"value": self.value, "level": self.level, "parts": dict(self.parts), "override": self.override,
                "size": self.size, "hours": self.hours, "score": self.score, "quick_win": self.quick_win,
                "aged": self.aged, "age": dict(self.age) or None, "explain": self.explain()}

    def explain(self) -> str:
        """``score 12.5 = value 3.75 / 0.3 h (S)``, the value's parts or its override, then its ageing when it climbs
        (``; aged 30 d (created 2026-11-11): P3 -> band 2.5``, brain.ageing)."""
        if self.override:
            why = f"{self.override}, the owner's (derived {_g(sum(self.parts.values()))})"
        else:
            why = " + ".join(f"{k} {_g(v)}" for k, v in self.parts.items() if v or k == "base")
        size = self.size or f"{DEFAULT_SIZE}?, no size"
        text = f"score {_g(self.score)} = value {_g(self.value)} ({why}) / {_g(self.hours)} h ({size})"
        if self.aged:
            a = self.age
            text += f"; aged {a['days']} d ({a['source']} {a['born']}): {a['priority']} -> band {_g(a['band'])}"
        return text


def _g(x: float) -> str:
    return f"{round(x, 2):g}"


class Ranker:
    """The scores of a store's open items, from its nodes ({id: node}) and edges (dicts with from, to, type);
    ``ages`` (brain.ageing.Ages, brain next's): the P2 and P3 items climb by their age, none without it."""

    def __init__(self, nodes: dict, edges, ages: ageing.Ages | None = None) -> None:
        self.nodes = nodes
        self.ages = ages
        self.features: dict[str, set[str]] = {}
        self.moves: dict[str, set[str]] = {}
        waiting: dict[str, set[str]] = {}   # target -> the open items that wait on it (one count per item)
        for e in edges:
            src, dst, etype = str(e.get("from")), str(e.get("to")), e.get("type")
            target = nodes.get(dst) or {}
            if etype == "delivers" and target.get("type") == "Feature":
                self.features.setdefault(src, set()).add(dst)
            elif etype == "part_of" and target.get("type") == "Milestone" \
                    and str(_props(target).get("kind") or "") not in TIMEBOXES:
                self.moves.setdefault(src, set()).add(dst)
            elif etype in ("depends_on", "gated_by") and (nodes.get(src) or {}).get("status") in OPEN:
                waiting.setdefault(dst, set()).add(src)
        self.waiting = waiting
        self.dependents = Counter({k: len(v) for k, v in waiting.items()})
        self._memo: dict[str, Score] = {}

    def score(self, nid: str) -> Score:
        if nid not in self._memo:
            self._memo[nid] = self._score(nid)
        return self._memo[nid]

    def _score(self, nid: str) -> Score:
        node = self.nodes.get(nid) or {}
        p = _props(node)
        parts = {"base": SCORE["base"],
                 "features": sum(SCORE["feature"].get(str(_props(self.nodes[f]).get("value") or ""), 0.0)
                                 for f in self.features.get(nid, ())),
                 "milestone": SCORE["milestone"] if self.moves.get(nid) else 0.0,
                 "unblocks": SCORE["unblocks"] * self.dependents.get(nid, 0)}
        override = str(p.get("value") or "").lower()   # an item's; a Feature's value is its own, not an override
        override = override if override in VALUE and node.get("type") == "WorkItem" else ""
        value = VALUE[override] if override else sum(parts.values())
        size = str(p.get("size") or "")
        size = size if size in sizing.SIZES else ""   # off the scale (brain check warns): DEFAULT_SIZE's effort
        hours = sizing.HOURS[size or DEFAULT_SIZE]
        aged, age = self._aged(nid, node)
        return Score(nid, round(value, 4), parts, override, size, hours, round(value / hours, 4), aged, age)

    def _aged(self, nid: str, node: dict) -> tuple[float, dict]:
        """The bands an open P2 or P3 work item climbs by its age, and what it stands on (brain.ageing)."""
        if self.ages is None or node.get("type") != "WorkItem" or node.get("status") not in OPEN:
            return 0.0, {}
        pri, _ = self.priority(nid)
        if pri not in ageing.LEVELS:
            return 0.0, {}
        born, source = self.ages.of(nid, _props(node))
        aged = ageing.bonus(born, self.ages.today)
        if not aged:
            return 0.0, {}
        band = max(PRIORITY[pri] - aged, ageing.FLOOR)
        return round(PRIORITY[pri] - band, 4), {"days": (self.ages.today - born).days, "born": born.isoformat(),
                                                "source": source, "priority": pri, "band": band}

    def priority(self, nid: str) -> tuple[str, bool]:
        """An item's priority (P0 to P3, "" when it has none) and whether it is only proposed."""
        p = _props(self.nodes.get(nid) or {})
        pri, proposed = str(p.get("priority") or ""), False
        if pri not in PRIORITY:
            pri, proposed = str(p.get("priority_proposed") or "").rstrip("?"), True
        return (pri, proposed) if pri in PRIORITY else ("", proposed)

    def key(self, nid: str) -> tuple:
        """The rank: priority (confirmed before proposed, none last; with ``ages``, an aged P2 or P3 one band higher
        at most, after every item born in P1's band when it reaches it), the owner's order, the score (highest first),
        the id."""
        pri, proposed = self.priority(nid)
        s = self.score(nid)
        order = order_of(self.nodes.get(nid) or {})
        tail = (proposed, math.inf if order is None else order, -s.score, nid)
        if self.ages is None:   # unaged (the planner's, the cockpit's): the key's shape of old
            return (PRIORITY.get(pri, 9), *tail)
        band = PRIORITY.get(pri, 9) - s.aged
        return band, bool(s.aged) and band <= ageing.FLOOR, *tail   # an aged P2 never passes a fresh P1

    def ranked(self, ids) -> list[str]:
        return sorted(ids, key=self.key)

    def overrides(self, ids) -> list[str]:
        """The items among ``ids`` whose value the owner set (COST-5's revisit counts them)."""
        return [i for i in ids if self.score(i).override]


def order_of(node: dict) -> float | None:
    """The owner's explicit order (props.order, a number: lower first), None when there is none or it is text."""
    order = _props(node).get("order")
    ok = isinstance(order, (int, float)) and not isinstance(order, bool) and math.isfinite(order)
    return order if ok else None


def _props(node: dict) -> dict:
    p = node.get("props")
    return p if isinstance(p, dict) else {}


# --- the priority proposed (wi-brain-priority-proposal) ---

PROPOSAL = {"wave": {"current": 1.5, "next": 0.5},       # placed in the current wave, or in the next one
            "deadline": ((14, 2.0), (60, 1.0)),            # the nearest due or deadline within N days (or past)
            "words": {"high": 2.0, "low": -0.5},           # the owner's words in its idea
            "size": {"S": 0.5, "M": 0.0, "L": -0.25, "XL": -0.5}}   # a small item a little higher
LEVELS = (("P1", 4.0), ("P2", 2.0))   # the level proposed at or above each total; below the last: P3 (P0: inherited)
PROPOSED_BY = "score"                 # props.priority_proposed_by of a proposal of this score's (brain sync's to redo)
BACKFILLED = "backfill"               # ... of the score's proposal beside a priority no validation stamps
WORDS = {   # matched whole, in any case; a low phrase is read first (« pas urgent » is not « urgent »)
    "low": ("pas urgent", "not urgent", "pas important", "not important", "low priority", "plus tard", "later",
            "someday", "un jour", "nice to have", "peut-être", "peut-etre", "maybe", "à réfléchir", "a reflechir",
            "à terme"),
    "high": ("urgent", "urgence", "asap", "au plus vite", "tout de suite", "bloquant", "blocking", "blocker",
             "critique", "critical", "prioritaire", "important", "must"),
}
QUOTED = re.compile(r"«([^»]*)»|“([^”]*)”")   # the owner quoted; ASCII quotes are a session's (commands, titles)


@dataclass(frozen=True)
class Proposal:
    id: str
    priority: str                 # P0 to P3
    total: float
    parts: dict = field(default_factory=dict)   # value, wave, deadline, words, size
    facts: dict = field(default_factory=dict)   # what each part that counts stands on
    inherited: tuple = ()         # (a validated priority, the open item that waits on it) when it wins over the total

    def reason(self) -> str:
        """``score 3.5 = value 2 (base 1 + milestone 1) + wave 1.5 (wave-s3, current) -> P2``, then what it inherits."""
        why = " + ".join(f"{k} {_g(v)}" + (f" ({self.facts[k]})" if self.facts.get(k) else "")
                         for k, v in self.parts.items() if v or k == "value")
        text = f"score {_g(self.total)} = {why} -> {level(self.total)}"
        if self.inherited:
            text += f"; {self.inherited[1]} ({self.inherited[0]}) waits on it -> {self.inherited[0]}"
        return text

    def as_dict(self) -> dict:
        return {"id": self.id, "priority": self.priority, "total": self.total, "parts": dict(self.parts),
                "facts": dict(self.facts), "inherited": list(self.inherited), "reason": self.reason()}


def level(total: float) -> str:
    """P1, P2 or P3 for a total (``LEVELS``)."""
    return next((p for p, at in LEVELS if total >= at), "P3")


def owner_words(props: dict) -> tuple[str, list[str]]:
    """(high, low or "", the phrases found) in the owner's words of an item's idea: ``props.idea`` and every
    ``props.idea_*``, the text in quotes when a value has some (the owner's own words), else the whole value. Both
    kinds found cancel out."""
    said = []
    for k, v in props.items():
        if k == "idea" or str(k).startswith("idea_"):
            quoted = [next(g for g in m.groups() if g is not None) for m in QUOTED.finditer(str(v))]
            said += quoted or [str(v)]
    text = " ".join(said).lower()
    found: dict[str, list[str]] = {}
    for kind in ("low", "high"):
        found[kind] = []
        for w in WORDS[kind]:
            pat = rf"(?<!\w){re.escape(w)}(?!\w)"
            if re.search(pat, text):
                found[kind].append(w)
                text = re.sub(pat, " ", text)
    if bool(found["high"]) != bool(found["low"]):
        return ("high" if found["high"] else "low"), found["high"] or found["low"]
    return "", found["high"] + found["low"]


def _due(props: dict) -> date | None:
    """An item's or a milestone's stated deadline (``due``, else ``deadline``), None without a date."""
    for k in ("due", "deadline"):
        try:
            return date.fromisoformat(str(props[k])[:10])
        except (KeyError, ValueError):
            continue
    return None


def propose(plan, nid: str, today: date, current: str = "", following: str = "") -> Proposal:
    """The priority proposed for ``nid``: ``plan`` is a brain.waves.Plan (its ranker, nodes, parents and wave_of),
    ``current`` and ``following`` the ids of the current and the next wave. The total of the value brain next ranks by
    and of ``PROPOSAL``'s terms gives P1 to P3 (``LEVELS``); the best validated priority among the open items that
    wait on it (depends_on, gated_by) wins when it is higher."""
    p = _props(plan.nodes.get(nid) or {})
    s = plan.ranker.score(nid)
    parts: dict[str, float] = {"value": s.value}
    facts = {"value": f"{s.override}, the owner's" if s.override
             else " + ".join(f"{k} {_g(v)}" for k, v in s.parts.items() if v or k == "base")}
    wave = plan.wave_of(nid)
    where = "current" if wave and wave == current else "next" if wave and wave == following else ""
    parts["wave"] = PROPOSAL["wave"].get(where, 0.0)
    if where:
        facts["wave"] = f"{wave}, {where}"
    dues = [(d, src) for d, src in [(_due(p), nid)] + [(_due(_props(plan.nodes.get(m) or {})), m)
                                                       for m in plan.parents.get(nid, ())
                                                       if (plan.nodes.get(m) or {}).get("status") == "pending"] if d]
    parts["deadline"] = 0.0
    if dues:
        due, src = min(dues)
        left = (due - today).days
        parts["deadline"] = next((w for days, w in PROPOSAL["deadline"] if left <= days), 0.0)
        if parts["deadline"]:
            facts["deadline"] = f"due {due.isoformat()}" + (f", {src}'s" if src != nid else "")
    kind, said = owner_words(p)
    parts["words"] = PROPOSAL["words"].get(kind, 0.0)
    if kind:
        facts["words"] = ", ".join(f"« {w} »" for w in said)
    parts["size"] = PROPOSAL["size"].get(s.size, 0.0)
    if parts["size"]:
        facts["size"] = s.size
    total = round(sum(parts.values()), 4)
    priority, inherited = level(total), ()
    for src in sorted(plan.ranker.waiting.get(nid, ())):
        pri = str(_props(plan.nodes.get(src) or {}).get("priority") or "")
        if pri in PRIORITY and PRIORITY[pri] < PRIORITY[priority]:
            priority, inherited = pri, (pri, src)
    return Proposal(nid, priority, total, parts, facts, inherited)


def stamped(props: dict) -> bool:
    """The owner validated the item's priority: ``props.priority_validated`` (brain item priority) or the older
    ``props.validated``."""
    return bool(props.get("priority_validated") or props.get("validated"))


def backfilled(props: dict) -> bool:
    """A backfill's proposal waits beside a priority no validation stamps (``priority_proposed_by: backfill``, a
    level other than the priority held)."""
    pri, pro = str(props.get("priority") or ""), str(props.get("priority_proposed") or "").rstrip("?")
    return (props.get("priority_proposed_by") == BACKFILLED and pri in PRIORITY and pro in PRIORITY and pro != pri
            and not stamped(props))


def proposed_only(nodes: dict) -> list[str]:
    """The open work items whose priority waits on the owner's validation: proposed with no ``props.priority``, or a
    backfill's proposal beside a priority no validation stamps (:func:`backfilled`); the owner's batch to validate
    (brain queue, brain next, brain item priority)."""
    out = []
    for nid, n in nodes.items():
        p = _props(n)
        if n.get("type") != "WorkItem" or n.get("status") not in OPEN:
            continue
        if (str(p.get("priority") or "") not in PRIORITY
                and str(p.get("priority_proposed") or "").rstrip("?") in PRIORITY) or backfilled(p):
            out.append(nid)
    return sorted(out)
