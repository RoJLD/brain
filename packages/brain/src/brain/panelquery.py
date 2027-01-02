"""The cockpit's filter bar as data (wi-brain-tui-panel-search, UX-10; docs/cockpit.md): what is typed in a panel's bar,
read as words and ``field:value`` tokens, every one of which a row must meet.

  kind:decision,action    one of the values (a value may be cut short: kind:dec)
  -cat:keys               not that one
  age:>7  score:>=3       a number over, under (> >= < <=) or equal; age in days (queue, frontier), 30m, 2h, 7d (sessions)
  p:P0-P1                 a range of priorities
  ms:cockpit              the value holds the text
  is:blocking             a flag of the panel
  anything else           a word the row holds, as the search always read it; "two words" kept together

A token whose field the panel does not know is a word like any other, so that a search typed for every panel still means
something in each. The tokens are declared here per panel (:data:`TOKENS`); a board's and a plugin's come from its filters.
"""

from __future__ import annotations

import re
import shlex
from collections.abc import Callable
from dataclasses import dataclass, field

ALL = "all"
_NUMBER = re.compile(r"^(>=|<=|>|<|=)?\s*(-?\d+(?:\.\d+)?)\s*(m|h|d)?$")
_RANGE = re.compile(r"^P([0-3])-P?([0-3])$", re.I)
_TOKEN = re.compile(r"^(-?)([a-z][a-z_]*):(.+)$", re.I)
_UNITS = {"m": 60, "h": 3600, "d": 86400}


def _shown_state(r: dict) -> str:
    from . import cockpit
    return cockpit.shown_state(r) if r.get("state") else ""


@dataclass(frozen=True)
class Token:
    """A field of a panel's bar: how a row's value is read, and how it is compared."""
    get: Callable[[dict], object]
    kind: str = "word"                 # word (one of its values), text (holds), number, span (seconds), priority, flag
    values: tuple[str, ...] = ()       # the values it takes, when they are a closed list
    chip: bool = False                 # offered as a chip beside the bar
    hides: str = ""                    # the panel's own filter (brain.cockpit FILTERS) it stands in for


def _of(key: str) -> Callable[[dict], object]:
    return lambda r: r.get(key)


def _tokens() -> dict[str, dict[str, Token]]:
    from . import cockpit, queue
    priorities = ("P0", "P1", "P2", "P3")
    return {
        "queue": {"kind": Token(_of("kind"), values=queue.KINDS, chip=True, hides="kind"),
                  "cat": Token(_of("category"), chip=True),
                  "band": Token(lambda r: r.get("band") or "later", values=queue.BANDS, chip=True, hides="band"),
                  "project": Token(_of("project")), "age": Token(_of("age_days"), "number"),
                  "unblocks": Token(_of("unblocks"), "number"), "score": Token(_of("score"), "number"),
                  "is": Token(lambda r: ["blocking"] * bool(r.get("blocking")) + ["recommended"] * bool(r.get("recommended")),
                              "flag", ("blocking", "recommended"))},
        "sessions": {"state": Token(lambda r: _shown_state(r),
                                    values=(*cockpit.STATES, "waiting", "drain"), chip=True, hides="state"),
                     "role": Token(lambda r: r.get("role") or "solo", values=("master", "relay", "sub", "solo"), chip=True),
                     "project": Token(_of("project"), chip=True), "model": Token(_of("model"), "text"),
                     "effort": Token(_of("effort")), "branch": Token(_of("branch"), "text"),
                     "ctx": Token(_of("ctx_pct"), "number"), "cost": Token(_of("cost_usd"), "number"),
                     "age": Token(_of("age_s"), "span")},
        "frontier": {"p": Token(_of("priority"), "priority", priorities, chip=True, hides="priority"),
                     "ms": Token(_of("milestone"), "text", chip=True, hides="milestone"), "project": Token(_of("project")),
                     "age": Token(_of("age_days"), "number"), "unblocks": Token(_of("unblocks"), "number"),
                     "score": Token(_of("score"), "number")},
        "milestones": {"project": Token(_of("project"), chip=True), "items": Token(_of("items"), "number"),
                       "done": Token(_of("done"), "number")},
        "alerts": {"level": Token(_of("level"), values=("critical", "error", "warn", "info"), chip=True),
                   "project": Token(_of("project"), chip=True), "key": Token(_of("key"), "text")},
        "agenda": {"sphere": Token(_of("sphere"), hides="sphere"), "bucket": Token(_of("bucket"), hides="bucket"),
                   "project": Token(_of("project"))},
    }


def tokens(name: str) -> dict[str, Token]:
    """The fields of a panel's bar: its own, else its filters' (a board, a plugin's panel)."""
    from . import cockpit
    own = _tokens().get(name)
    if own is not None:
        return own
    out = {f: Token(_of(f), values=tuple(v for v in vs if v != ALL) if (name, f) not in cockpit.OPEN_VALUES else (),
                    chip=i < 3, hides=f) for i, (f, vs) in enumerate((cockpit.FILTERS.get(name) or {}).items())}
    return {**out, "project": Token(_of("project"))} if name in cockpit.COLUMNS else out


@dataclass(frozen=True)
class Query:
    words: tuple[str, ...] = ()
    terms: tuple[tuple[str, str, bool, str], ...] = ()   # (field, its value, negated, as typed)
    problems: tuple[str, ...] = ()                       # what a token asks that cannot be
    known: dict = field(default_factory=dict, compare=False, hash=False)

    def __bool__(self) -> bool:
        return bool(self.words or self.terms)

    def fields(self) -> set[str]:
        """The panel's own filters this query stands in for: they no longer apply."""
        return {self.known[f].hides for f, _, _, _ in self.terms if self.known[f].hides}


def split(text: str) -> list[str]:
    """The query's parts; an open quote is a character like any other while it is being typed."""
    try:
        lexer = shlex.shlex(text or "", posix=True)
        lexer.whitespace_split, lexer.commenters, lexer.escape, lexer.quotes = True, "", "", '"'
        return list(lexer)
    except ValueError:
        return (text or "").split()


def parse(name: str, text: str) -> Query:
    """What is typed in the bar of the panel ``name``."""
    known, words, terms, problems = tokens(name), [], [], []
    for part in split(text):
        m = _TOKEN.match(part)
        f = m.group(2).lower() if m else ""
        if f not in known:
            words.append(part.lower())
            continue
        terms.append((f, m.group(3), bool(m.group(1)), part))
        why = _problem(f, known[f], m.group(3))
        problems += [why] if why else []
    return Query(tuple(words), tuple(terms), tuple(problems), known)


def _problem(f: str, t: Token, value: str) -> str:
    if t.kind in ("number", "span"):
        bad = [v for v in value.split(",") if not _NUMBER.match(v)]
        if bad:
            return f"{f}:{bad[0]}: a number, as {f}:>3"
        odd = [v for v in value.split(",") if _foreign(t, _NUMBER.match(v))]
        return f"{f}:{odd[0]}: a number without a unit here{' (days)' if f == 'age' else ''}, as {f}:>3" if odd else ""
    if t.values and t.kind != "priority":
        bad = [v for v in value.split(",") if v and not any(x.startswith(v.lower()) for x in t.values)]
        return f"{f}:{bad[0]}: one of {', '.join(t.values)}" if bad else ""
    return ""


def _foreign(t: Token, m: re.Match) -> bool:
    """A unit on a plain number: refused, not read as something else."""
    return t.kind == "number" and bool(m.group(3))


def _meets(t: Token, r: dict, value: str) -> bool:
    got = t.get(r)
    return any(_one(t, got, v.strip()) for v in value.split(",") if v.strip())


def _one(t: Token, got, v: str) -> bool:
    if t.kind in ("number", "span"):
        m = _NUMBER.match(v)
        if not m or got is None or _foreign(t, m):
            return False
        want = float(m.group(2)) * (_UNITS.get(m.group(3) or "d") if t.kind == "span" else 1)
        return {">": got > want, ">=": got >= want, "<": got < want, "<=": got <= want}.get(m.group(1) or "=", got == want)
    low = v.lower()
    if t.kind == "priority":
        mine, span = str(got or "").rstrip("?").upper(), _RANGE.match(v)
        if span:
            return mine[:1] == "P" and mine[1:].isdigit() and int(span.group(1)) <= int(mine[1:]) <= int(span.group(2))
        return mine == v.upper() or (low == "none" and not mine)
    if isinstance(got, (list, tuple, set)):
        return any(str(x).lower().startswith(low) for x in got)
    mine = str(got or "").rstrip("?").lower()
    return (low == "none" and not mine) or (low in mine if t.kind == "text" else mine.startswith(low))


def keeps(name: str, r: dict, q: Query, text: str) -> bool:
    """Whether a row meets every word and token; ``text``: what its words are looked for in (cockpit.haystack)."""
    return all(w in text for w in q.words) and all(_meets(q.known[f], r, v) != neg for f, v, neg, _ in q.terms)


def hiding(name: str, rows: list[dict], q: Query, haystack: Callable[[str, dict], str]) -> list[str]:
    """The parts of a query that keep no row at all on their own; every part of it when none does alone."""
    parts = [(w, Query((w,), (), (), q.known)) for w in q.words] + [(t[3], Query((), (t,), (), q.known)) for t in q.terms]
    alone = [said for said, one in parts if not any(keeps(name, r, one, haystack(name, r)) for r in rows)]
    return alone or [said for said, _ in parts]


def chips(name: str, rows: list[dict], text: str) -> list[dict]:
    """The chips beside the bar: ``[{field, values, value}]``, the values the panel's rows hold; ``value``: the one the query
    asks for, '' when it asks none or several."""
    out, q = [], parse(name, text)
    for f, t in tokens(name).items():
        if not t.chip:
            continue
        own = {str(v).rstrip("?") for r in rows if (v := t.get(r))}
        values = [v for v in t.values if v in own] + sorted(own - set(t.values))
        asked = [v for g, v, neg, _ in q.terms if g == f and not neg]
        out.append({"field": f, "values": values, "value": asked[0] if len(asked) == 1 and asked[0] in values else ""})
    return out


def with_value(text: str, f: str, value: str) -> str:
    """The query with its ``f`` token set to ``value`` ('' takes it out): what picking in a chip writes in the bar."""
    kept = [p for p in split(text) if not ((m := _TOKEN.match(p)) and m.group(2).lower() == f and not m.group(1))]
    said = [f'"{p}"' if re.search(r"\s", p) else p for p in kept]
    return " ".join([*said, *([f'"{f}:{value}"' if " " in value else f"{f}:{value}"] if value else [])])


def for_panel(search, name: str) -> str:
    """The query of one panel out of a text (every panel's) or a ``{panel: text}`` whose ``*`` is every panel's."""
    if not isinstance(search, dict):
        return search or ""
    return " ".join(x for x in (search.get("*"), search.get(name)) if x and x.strip())


def of_flags(texts: list[str] | str | dict[str, str]) -> str | dict[str, str]:
    """``--search TEXT`` (every panel) and ``--search PANEL:TEXT``, repeatable; what it gave already, unchanged."""
    if isinstance(texts, (str, dict)):
        return texts
    from . import cockpit
    out: dict[str, str] = {}
    for t in texts:
        panel, sep, rest = t.partition(":")
        key, said = (panel, rest) if sep and panel in cockpit.COLUMNS else ("*", t)
        out[key] = f"{out[key]} {said}".strip() if key in out else said
    return out.get("*", "") if set(out) <= {"*"} else out


def help_lines(name: str) -> list[str]:
    """The panel's fields, for its help (i) and the bar's tooltip."""
    got = tokens(name)
    if not got:
        return []
    words = [f + (f":{'|'.join(t.values)}" if t.values and len(t.values) < 7 else ":>3" if t.kind == "number"
                  else ":<2h" if t.kind == "span" else ":...") for f, t in got.items()]
    return [f"Its bar (/) takes words and {', '.join(words)}; a comma is or, a leading - is not"]
