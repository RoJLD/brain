"""What a note leaves to do, filed as proposed items (wi-brain-report-followups; docs/leftovers.md): ``brain leftovers
file`` reads the points brain.leftovers checks, and each one left to no node becomes one item, so that nobody types it
again. It writes nothing without ``--write``.

**The points** are those of the left sections (brain.leftovers ``SECTIONS``), and of the same words in French or in a
bold line or a « Left: » alone on its line, as a report sent by message has them. A nested list of ids under a line that
names none is one point per id.

**What a point says of its item** is taken from its own words, and only where it states it: the id it starts with; the
group beside it, ``(P2, S: one branch and a test, D7)``, or a sentence of its own (``Size: M, ...``); its first
sentence, the title; the rest, ``props.detail``. A level that a sentence speaks of, or another item's, is never the
point's. What it does not give is left out and said: no size without the reason it gives, or :data:`NO_REASON`. A
priority is always a proposal, the lot's (``props.priority_proposed``); without one, brain item add's own score proposes
one, as for any item. Two values for a field: neither is kept.

**Its state** (:func:`judge`): ``new``, to write; ``waits``, for an explicit choice (a twin of brain.itemtwins, two
points that say the same, an id already taken, words that say it is done, or a point of a Left section that gives no
priority and no size: read on real notes, most often a step of the work, or a word on an item held elsewhere); ``named``, about a node that exists; ``broken``, not to be filed as written (two ids, no sentence).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

from . import itemtwins, leftovers, lint, sameitem

NO_REASON = "no reason given in the report"
TITLE_MAX = 300   # a first sentence past this is cut at a clause, the whole of it kept in the detail
OWN_PROPS = ("priority_proposed", "priority_proposed_by", "priority_proposed_reason", "size", "size_reason", "origin",
             "detail", "created")   # written from the point alone: --prop never sets them
OWNERS_PROPS = ("priority", "priority_reason", "priority_validated")   # the owner's

ID = r"wi-[a-z0-9]+(?:-[a-z0-9]+)+"
_ID_END = r"(?![\w-]|[./]\w)"
_MARK = r"[*_`~\[]*"
_LEFT = re.compile(r"(?:restes?|reste à faire|non faite?s?|pas faite?s?|à (?:déposer|classer|créer|suivre)|suites?|"
                   r"pour la suite|to (?:be )?filed?)\b", re.IGNORECASE)
_FILES = re.compile(r"(?:follow[- ]?ups?|to (?:be )?filed?|à (?:déposer|classer|créer)|suites?)\b", re.IGNORECASE)
_HANDLED = re.compile(r"(?<!not )(?<!be )(?<!pas )(?<!non )(?<!to )\b(?:filed|done|fixed|closed|merged|déposée?s?|faite?s?|"
                      r"corrigée?s?|fermée?s?|fusionnée?s?)\b", re.IGNORECASE)
_SAID_DONE = re.compile(r"(?:already|déjà|filed|done|fixed|closed|merged|delivered|déposée?|faite?|corrigée?|fermée?|"
                        r"fusionnée?|livrée?)\b", re.IGNORECASE)
_NOTHING = re.compile(r"(?:nothing|none|rien|aucune?|néant|n/a)(?: left| else| more| à déposer| à signaler| de plus)?\.?",
                      re.IGNORECASE)
_BOLD = re.compile(r"^(?:\*\*|__)(?=[^\s*_])(.+?)(?:\*\*|__)[ \t]*:?[ \t]*$")
_COLON = re.compile(r"^([^\W\d_][^:]{0,80}?)[ \t]*:[ \t]*$")
_NESTED = re.compile(rf"^[ \t]+((?:[-*+]|\d{{1,3}}[.)])[ \t]+(?:\[[ xX]\][ \t]+)?{_MARK}{ID}{_ID_END}(.*))$")
_FIELD_AHEAD = re.compile(r"[*_`\s,]*[(\[]?\s*P[0-3]\b")
_HEAD = re.compile(rf"({ID}){_ID_END}")
_AND = re.compile(rf"\s*(?:,|and\b|et\b|&|/|\+)\s*({ID}){_ID_END}")
_CLAIM = re.compile(r"\s+props\.\w")
_GROUP = re.compile(r"\(((?:[^()]|\([^()]*\))*)\)|\[([^\[\]]*)\]")
_WHY = r"(?:\s*[:=—–]\s*|\s+-\s+|\s+(?i:because|since|car|parce que)\s+)(.+)"
_PRIORITY = re.compile(rf"(?:(?i:proposed|priority|priorité|proposée?)\s*:?\s*)*(P[0-3])\??"
                       rf"(?:\s+(?i:proposed|proposée?))?(?:{_WHY})?")
_SIZE = re.compile(rf"(?:(?i:size|taille)\s*:?\s*)?(XL|S|M|L)\??(?:{_WHY})?")
_MODULE = re.compile(r"((?i:module)\s*:?\s*)?([A-Z]\d{1,2})")
_BARE = re.compile(r"[\s,:—–-]*((?:P[0-3]\??|XL|S|M|L)(?:[\s,/·]+(?:P[0-3]\??|XL|S|M|L))*)\s*[:—–](?=\s)")
_SAID = {   # a field that a sentence of its own states: « Size: M, one parser and its tests. »
    "priority": re.compile(r"(?:^|[.;]\s+)(?i:(?:proposed )?priority|priorité(?: proposée)?)\s*:?\s*(P[0-3])\b"
                           r"(?=\s*(?:[.,;:(—–]|$))(?:\s*[:,(—–]\s*([^.;)]+))?"),
    "size": re.compile(r"(?:^|[.;]\s+)(?i:size|taille)\s*:?\s*(XL|S|M|L)\b(?=\s*(?:[.,;:(—–]|$))"
                       r"(?:\s*[:,(—–]\s*([^.;)]+))?"),
    "module": re.compile(r"(?:^|[.;]\s+)(?i:module)\s*:?\s*([A-Z]\d{1,2})\b(?=\s*(?:[.,;:(—–]|$))()"),
}
_STOP_FR = frozenset("""le la les un une des du de au aux et ou en dans sur sous par pour avec sans ne pas plus que qui est
sont ce cet cette ces son sa ses leur il elle on se""".split())
_ABBR = frozenset("e.g i.e etc vs cf ex env approx no fig resp incl p".split())
_REF = re.compile(r"(?:(?P<note>.+):)?(?P<line>\d+)(?:=(?P<id>.*))?")


class FollowupError(Exception):
    """A choice, a prop or a note that cannot be read: nothing is written."""


@dataclass
class Point:
    line: int
    section: str
    text: str            # its words, the markup out
    note: str = ""       # its note's name as the plan shows it
    listed: bool = True  # an item of a list; False: a paragraph
    state: str = ""      # new, waits, named, broken, handled, skipped; '' until judged
    ids: list[str] = field(default_factory=list)   # the ids it starts with
    claims: bool = False   # « wi-x props.key »: a prop it says is set
    title: str = ""
    detail: str = ""
    priority: str = ""
    priority_reason: str = ""
    size: str = ""
    size_reason: str = ""
    module: str = ""
    id: str = ""         # its item's: the one it starts with, a slug, or --take's
    said: list[str] = field(default_factory=list)   # what the plan says of its fields
    why: list[str] = field(default_factory=list)    # why it waits or cannot be filed
    about: list[itemtwins.Item] = field(default_factory=list)   # the nodes it names
    twins: list[itemtwins.Twin] = field(default_factory=list)

    @property
    def ref(self) -> str:
        return f"{self.note}:{self.line}"

    @property
    def given(self) -> bool:
        return bool(self.priority or self.size)

    @property
    def files(self) -> bool:
        """Whether it is there to be filed: it gives a priority or a size, or its section says so (Follow-up, To file)
        and it is an item of its list. A Left section holds the steps of the work too, a paragraph what is said of the
        list."""
        return self.given or bool(_FILES.match(self.section) and (self.listed or self.ids))

    def missing(self) -> list[str]:
        return [k for k, v in {"priority": self.priority, "size": self.size, "module": self.module}.items() if not v] + (
            ["the size's reason"] if self.size and not self.size_reason else [])


# --- the note's lines ----------------------------------------------------------------------------------------------

def _lines(text: str) -> list[str]:
    """The note as brain.leftovers reads one: a bold line and a « Left: » alone are headings, a left section's title in
    French starts with « Left: », a nested id under a line that names none is at the margin. Line for line."""
    out, fence, parent = [], "", ""
    for line in text.splitlines():
        f = leftovers._FENCE.match(line)
        if fence or f:
            fence = ("" if f and f.group(1) == fence else fence) if fence else f.group(1)
            out.append(line)
            continue
        bullet, nested = leftovers._BULLET.match(line), _NESTED.match(line)
        if bullet:
            parent = bullet.group(1)
        elif nested and (not re.match(rf"(?:\[[ xX]\]\s+)?{_MARK}{ID}", parent) or _FIELD_AHEAD.match(nested.group(2))):
            line = nested.group(1)
        out.append(line if bullet or nested else _heading(line))
    return out


def _is_left(title: str) -> bool:
    return leftovers.is_left_heading(title) or bool(_LEFT.match(re.sub(r"[*_`]", "", title).strip()))


def _heading(line: str) -> str:
    h = leftovers._HEADING.match(line)
    if h:
        return line if leftovers.is_left_heading(h.group(2)) or not _is_left(h.group(2)) else \
            f"{h.group(1)} Left: {h.group(2)}"
    bold, colon = _BOLD.match(line), _COLON.match(line)
    title = (bold or colon).group(1).rstrip(" :") if bold or colon else ""
    if title and _is_left(title):
        return f"###### Left: {title}"
    return f"###### {title}" if bold else line


def _clean(raw: str) -> str:
    """The point's words: bold, italics and code marks out, a link as its words and its address; code is kept as it is
    (``*.part``)."""
    out = []
    for i, part in enumerate(re.split(r"`([^`]*)`", raw)):
        if not i % 2:
            part = re.sub(r"\[([^\]]+)\]\(([^)]*)\)", lambda m: m[1] if re.search(r"#\d|^wi-", m[1]) or m[1] == m[2]
                          else f"{m[1]} ({m[2]})", part)
            part = re.sub(r"\*\*|__(?=\S)|(?<=\S)__|~~", "", part)
            part = re.sub(r"(?<![\w*])\*(?=\S)([^*]+?)(?<=\S)\*(?![\w*])", r"\1", part)
        out.append(part)
    text = re.sub(r"\[([^\]]+)\]\((?!P[0-3])[^)\s]*\)", r"\1", "".join(out))   # a link whose words were code
    return re.sub(r"\s+", " ", text).strip()


# --- a point's fields -------------------------------------------------------------------------------------------------

@dataclass
class _Fields:
    """What a group of fields says: each value it gives with its reason, and what it says beside them."""
    priority: list[tuple[str, str]] = field(default_factory=list)
    size: list[tuple[str, str]] = field(default_factory=list)
    module: list[tuple[str, str]] = field(default_factory=list)
    extra: list[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.priority or self.size or self.module)

    def one(self, text: str, modules: set[str] | None) -> bool:
        """Whether ``text`` is one field, then kept."""
        for name, rx in (("priority", _PRIORITY), ("size", _SIZE)):
            m = rx.fullmatch(text)
            if m:
                getattr(self, name).append((m.group(1), (m.group(2) or "").strip()))
                return True
        m = _MODULE.fullmatch(text)
        if m and (m.group(1) or m.group(2) in (modules or ())):
            self.module.append((m.group(2), ""))
            return True
        return False


def _group(text: str, modules: set[str] | None) -> _Fields:
    """The fields of « P2, S: one branch, and a test; D7 »: with a semicolon, a field's reason runs up to it."""
    out, last = _Fields(), None
    text = re.sub(r"(P[0-3]\??)\s*/\s*(?=(?:XL|S|M|L)\b)", r"\1, ", text)
    for part in text.split(";"):
        whole = part.strip()
        if ";" in text and re.match(r"(?:P[0-3]|XL|S|M|L)\s*[:=—–]", whole) and out.one(whole, modules):
            continue
        for piece in filter(None, map(str.strip, part.split(","))):
            before = {k: len(getattr(out, k)) for k in ("priority", "size", "module")}
            if out.one(piece, modules):
                name = next(k for k, n in before.items() if len(getattr(out, k)) > n)
                last = name if getattr(out, name)[-1][1] else None
            elif last:   # the comma was the reason's own
                value, why = getattr(out, last)[-1]
                getattr(out, last)[-1] = (value, f"{why}, {piece}")
            else:
                out.extra.append(piece)
        last = None
    return out


def _fields(rest: str, modules: set[str] | None) -> tuple[_Fields, str]:
    """(the fields of the point, its body without them): the group right after its id, else bare levels before its
    colon, else the one group of its text that holds nothing but fields and follows no other item's id."""
    bare = _BARE.match(rest)
    head = re.match(r"[\s:,—–-]*", rest).end()
    g = _GROUP.match(rest, head)
    if g:
        got = _group(g.group(1) or g.group(2) or "", modules)
        if got:
            return got, rest[g.end():]
    if bare:
        return _group(re.sub(r"[\s,/·]+", ",", bare.group(1)), modules), rest[bare.end():]
    found = []
    for g in _GROUP.finditer(rest):
        got = _group(g.group(1) or g.group(2) or "", modules)
        if got.priority and not got.extra and not re.search(rf"{ID}\s*$", rest[:g.start()]):
            found.append((got, g))
    if not found:
        return _Fields(), rest
    both = _Fields(*([v for got, _ in found for v in getattr(got, k)] for k in ("priority", "size", "module")))
    g = found[0][1]
    return both, rest[:g.start()].rstrip() + rest[g.end():] if len(found) == 1 else rest


def _keep(p: Point, got: _Fields, body: str, modules: set[str] | None) -> None:
    """The point's fields: one value each, or none and why."""
    for name, rx in _SAID.items():
        values = [v for v in getattr(got, name) if v[0]] + [
            (m.group(1), (m.group(2) or "").strip()) for m in rx.finditer(body)]
        levels = list(dict.fromkeys(v for v, _ in values))
        if len(levels) > 1:
            p.said.append(f"two values for its {name} ({', '.join(levels)}): none kept")
        elif name == "module" and levels and modules is not None and levels[0] not in modules:
            p.said.append(f"module {levels[0]} is not in the store's registry: left out")
        elif levels:
            setattr(p, name, levels[0])
            if name != "module":
                setattr(p, f"{name}_reason", next((why for _, why in values if why), ""))


def _sentence(body: str) -> tuple[str, str]:
    """(the first sentence, without its full stop; the rest). A sentence past :data:`TITLE_MAX` is cut at a clause, and
    the rest is then the whole body."""
    end, stop = len(body), len(body)
    for m in re.finditer(r"[.!?…]+(?=\s|$)", body):
        after = body[m.end():].lstrip()[:1]
        word = re.search(r"[\w.]*$", body[:m.start()]).group().lower()
        if m.group() == "." and (word in _ABBR or len(word) == 1) or after and after.isalpha() and not after.isupper():
            continue
        end, stop = m.start() if m.group() == "." else m.end(), m.end()
        break
    title, rest = body[:end].strip(" ,;:"), body[stop:].strip()
    if len(title) <= TITLE_MAX:
        return title, rest
    cut = max((title.rfind(s, 80, TITLE_MAX) for s in ("; ", " : ", ": ", " — ", " – ", ", ")), default=-1)
    return title[:cut if cut > 0 else title.rfind(" ", 0, TITLE_MAX)].strip(" ,;:—–"), body


def _read(raw: str, ticked: bool, p: Point, modules: set[str] | None) -> Point:
    p.text = _clean(raw)
    if (ticked or raw.lstrip().startswith("~~") or leftovers._NOW.match(p.text) or _NOTHING.fullmatch(p.text)
            or not re.match(ID, p.text) and p.text.endswith(":")):   # what a line that ends in a colon introduces
        p.state = "handled"
        return p
    rest, m = p.text, _HEAD.match(p.text)
    while m:
        p.ids.append(m.group(1))
        rest = rest[m.end():]
        m = _AND.match(rest)
    p.id = p.ids[0] if len(p.ids) == 1 else ""
    p.claims = bool(p.ids and _CLAIM.match(rest))
    got, body = _fields(rest, modules)
    body = re.sub(r"^[\s:,.;—–-]+", "", body)
    p.title, p.detail = _sentence(body)
    if len(re.findall(r"[^\W\d_]{2,}", re.sub(_GROUP, " ", p.title))) < 2:   # « (#12) », « see above » in brackets
        p.title, p.detail = "", body
    p.detail = " ".join(filter(None, [f"({', '.join(got.extra)})" if got.extra else "", p.detail]))
    _keep(p, got, body, modules)
    return p


def points(text: str, modules: set[str] | None, note: str = "") -> list[Point]:
    """Every point of the note's left sections, read and not judged yet. ``modules``: the store's registry of modules,
    None when it has none."""
    rows = _lines(text)
    return [_read(raw, ticked, Point(line, section.removeprefix("Left: "), "", note,
                                     bool(leftovers._BULLET.match(rows[line - 1]))), modules)
            for section, line, raw, ticked in leftovers._points(rows)]


def slug(title: str) -> str:
    """An id from a title's first five words, for a point that proposes none."""
    said = [w for w in re.findall(r"[a-z0-9]+", itemtwins.plain(title))
            if len(w) > 2 and w not in lint._STOP and w not in _STOP_FR]
    return "wi-" + ("-".join(said[:5])[:60].strip("-") or "point")


# --- the plan ---------------------------------------------------------------------------------------------------------

@dataclass
class Plan:
    points: list[Point]
    index: itemtwins.Index
    outside: list[tuple[str, str]] = field(default_factory=list)   # (ref, id) of an id no section read holds

    def of(self, *states: str) -> list[Point]:
        return [p for p in self.points if p.state in states]

    @property
    def left(self) -> bool:
        """Whether something still waits: a choice, a point to write otherwise, an id outside the sections."""
        return bool(self.of("waits", "broken") or self.outside)


def _wait(p: Point, why: str) -> None:
    p.state = "waits"
    if why not in p.why:
        p.why.append(why)


def _named(p: Point, items: list[itemtwins.Item]) -> None:
    p.state, p.about = "named", items


def _broken(p: Point, why: str) -> None:
    p.state = "broken"
    p.why.append(why)


def _judge_id(p: Point, index: itemtwins.Index) -> None:
    """A point that starts with ids: about the nodes they name, or the item its one id proposes."""
    found = [i for i in map(index.get, p.ids) if i and not i.pending]
    if len(found) == len(p.ids) and (len(found) > 1 or p.claims or not p.given):
        return _named(p, found)
    if len(p.ids) > 1:
        return _broken(p, f"{len(p.ids)} ids in one point ({', '.join(p.ids)}): write one point each")
    if p.claims:
        return _broken(p, f"names a prop of {p.ids[0]}, which no node here holds")
    item = index.get(p.id)
    if item and not item.pending:
        alike = index.score(itemtwins.words(p.title), itemtwins.words(item.title)) >= itemtwins.CLOSE
        if alike or not p.title:
            return _named(p, [item])
        _wait(p, f"the id is taken by {item.shown()}: --take {p.ref}=ANOTHER-ID, or the point is about that one")
    elif item:
        _wait(p, f"on a branch already: {item.shown()}")
    elif not p.files:
        _wait(p, "no priority, no size: an item to file, or a word on one this checkout does not hold?")
    return None


def _judge_words(p: Point, index: itemtwins.Index) -> None:
    """A point that starts with no id: what it names in its text, and whether it is an item at all."""
    tokens = [t for t in dict.fromkeys(leftovers._TOKEN.findall(p.text))]
    named = [i for i in dict.fromkeys(map(index.get, tokens)) if i]
    unknown = [t for t in tokens if re.fullmatch(ID, t) and t.count("-") > 1 and not index.get(t)]
    p.id = slug(p.title)
    if named and not p.files:
        return _named(p, named)
    if named or unknown:
        _wait(p, "it proposes no id and names " + ", ".join([i.shown() for i in named] + [
            f"{t} (no node holds it)" for t in unknown]) + ": a new item, or a word on that one?")
    elif not p.files:
        _wait(p, "no id, no priority, no size: a step of the work, or an item?")
    return None


def _judge(p: Point, index: itemtwins.Index) -> None:
    (_judge_id if p.ids else _judge_words)(p, index)
    if p.state in ("named", "broken"):
        return
    if not p.title:
        return _broken(p, "no sentence says what it is: nothing to title it with")
    p.state = p.state or "new"
    if _HANDLED.search(p.section):
        _wait(p, f"its heading says it is handled (« {p.section} »), and no node here says so")
    if _SAID_DONE.match(p.title):
        _wait(p, "its own words say it is done or filed")
    p.twins = index.near(p.title, p.id)
    for t in p.twins:
        if t.why:
            _wait(p, f"{t.why} as {t.item.shown()}")
    return None


def _judge_pairs(found: list[Point], index: itemtwins.Index) -> None:
    """Two points of the notes for one item: the same id, or nearly the same words."""
    said = {id(p): itemtwins.words(p.title) for p in found}
    for a, b in combinations(found, 2):
        same = a.id == b.id
        if same or itemtwins.close_id(a.id, b.id) or index.score(said[id(a)], said[id(b)]) >= itemtwins.CLOSE:
            for p, o in ((a, b), (b, a)):
                _wait(p, f"{o.ref} {'proposes the same id' if same else f'says nearly the same ({o.id})'}: --take one, "
                         "--skip the other")


def _choices(refs: list[str], found: list[Point], what: str) -> dict[int, str]:
    """{id() of the point each ref names: the id it gives, ''}."""
    out = {}
    for ref in refs:
        m = _REF.fullmatch(ref)
        hits = [p for p in found if m and p.line == int(m["line"]) and m["note"] in (None, p.note)]
        if len(hits) != 1:
            here = ", ".join(p.ref for p in found if p.state != "handled")
            raise FollowupError(f"--{what} {ref}: {'several notes have a point' if hits else 'no point'} there "
                                f"(NAME:LINE of {here or 'none'})")
        out[id(hits[0])] = m["id"] or ""
        if what == "take" and m["id"] is not None and not sameitem.ITEM.fullmatch(m["id"]):
            raise FollowupError(f"--take {ref}: {m['id']!r} is no item id (wi-words-with-hyphens)")
    return out


def _take(p: Point, nid: str, index: itemtwins.Index) -> None:
    """The explicit choice: the point is filed, under ``nid`` when it gives one; refused when it cannot be."""
    if p.state in ("broken", "handled") or not p.title:
        raise FollowupError(f"--take {p.ref}: " + ("; ".join(p.why) or "nothing is left there to file")
                            + " (change the note)")
    p.id = nid or p.id
    held = index.get(p.id) if p.id else None
    if p.state == "named" and not nid or held and not held.pending:
        raise FollowupError(f"--take {p.ref}: {(held or p.about[0]).shown()} has that name; give the new item's own "
                            f"(--take {p.ref}=wi-...)")
    p.state, p.why = "new", []


def plan(notes: list[tuple[str, str]], index: itemtwins.Index, modules: set[str] | None, take: list[str] = (),
         skip: list[str] = ()) -> Plan:
    """The notes' points (each ``(its name, its text)``), judged, the choices applied."""
    found = [p for name, text in notes for p in points(text, modules, name)]
    taken, skipped = _choices(list(take), found, "take"), _choices(list(skip), found, "skip")
    if set(taken) & set(skipped):
        raise FollowupError("a point is both taken and skipped")
    for p in found:
        if p.state != "handled":
            _judge(p, index)
        if id(p) in skipped:
            p.state = "skipped"
    _judge_pairs([p for p in found if p.state in ("new", "waits")], index)
    for p in found:
        if id(p) in taken:
            _take(p, taken[id(p)], index)
    new = [p.id for p in found if p.state == "new"]
    twice = sorted({i for i in new if new.count(i) > 1})
    if twice:
        raise FollowupError(f"two points would be written as {', '.join(twice)}: give one another id (--take "
                            "NAME:LINE=ID) or --skip it")
    return Plan(found, index, _outside(notes, found, index))


def _outside(notes: list[tuple[str, str]], found: list[Point], index: itemtwins.Index) -> list[tuple[str, str]]:
    """The items' ids a note names that no node holds and no point read names: a section this command does not read."""
    read = {t for p in found for t in leftovers._TOKEN.findall(p.text)}
    out: dict[str, str] = {}
    for name, text in notes:
        fence = ""
        for i, line in enumerate(text.splitlines(), 1):
            f = leftovers._FENCE.match(line)
            if fence or f:
                fence = ("" if f and f.group(1) == fence else fence) if fence else f.group(1)
                continue
            for t in leftovers._TOKEN.findall(_clean(line)):
                if re.fullmatch(ID, t) and t.count("-") > 1 and t not in read and not index.get(t):
                    out.setdefault(t, f"{name}:{i}")
    return [(ref, t) for t, ref in out.items()]


# --- what is written ----------------------------------------------------------------------------------------------------

def lot_of(note: str) -> str:
    """The lot a note's name gives: ``lot-bench-2026-12-24.md`` is lot-bench's."""
    stem = Path(note).stem
    return re.sub(r"[-_.]?\d{4}-\d{2}-\d{2}[-_.]?", "-", stem).strip("-_.") or stem


def props(p: Point, lot: str = "", pr: str = "", given: dict | None = None) -> dict:
    """The item's props: ``given`` (--prop), then what the point says, then where it comes from."""
    who = lot or lot_of(p.note)
    own = {"module": p.module, "origin": f"{who}'s report ({Path(p.note).name}:{p.line})" + (f", left by {pr}" if pr else ""),
           "detail": p.detail}
    if p.priority:
        own.update(priority_proposed=p.priority, priority_proposed_by=who, priority_proposed_reason=p.priority_reason)
    if p.size:
        own.update(size=p.size, size_reason=p.size_reason or NO_REASON)
    return {**(given or {}), **{k: v for k, v in own.items() if v}}


def _point_lines(p: Point) -> list[str]:
    fields = [f"{p.priority}?" if p.priority else "", p.size, p.module]
    out = [f"{p.state:<7} {p.ref}  {p.id or ', '.join(p.ids)}" + (f"  ({', '.join(filter(None, fields))})"
                                                                if any(fields) else "")]
    if p.state == "named":
        out = [f"{p.state:<7} {p.ref}  {i.shown()[:150]}" + (": it is closed, so this point is left nowhere"
                                                            if i.status in itemtwins.CLOSED else "") for i in p.about]
        return out
    out.append(f"          {p.title or p.text[:200]}")
    if p.state in ("new", "waits"):
        gone = p.missing()
        out += [f"          detail: {p.detail[:160]}{'...' if len(p.detail) > 160 else ''}"] if p.detail else []
        out += [f"          not given: {', '.join(gone)}"] if gone else []
    out += [f"          {s}" for s in p.said] + [f"          waits: {w}" if p.state == "waits" else f"          {w}"
                                                  for w in p.why]
    out += [f"          closest: {t.item.shown()[:150]} ({t.score:.2f})" for t in p.twins if not t.why]
    return out


def lines(pl: Plan, write: bool) -> list[str]:
    """The plan as text: each point with its item, what it does not give, what is close to it."""
    out = [f"note: {n}" for n in pl.index.notes]
    for state in ("new", "waits", "broken", "named"):
        for p in pl.of(state):
            out += _point_lines(p)
    for ref, nid in pl.outside:
        out.append(f"unread  {ref}  {nid}: no node holds it, and it stands in no Left, Not done or Follow-up section")
    n = {s: len(pl.of(s)) for s in ("new", "waits", "broken", "named", "handled", "skipped")}
    if not pl.points and not pl.outside:
        return [*out, "no point left: no Left, Not done, Follow-up or For whoever continues section"]
    out.append(f"{n['new']} to write, {n['waits']} waiting for a choice (--take NAME:LINE[=ID] or --skip NAME:LINE), "
               f"{n['broken']} to write otherwise in the note, {n['named']} about a node that exists, "
               f"{n['handled'] + n['skipped']} handled or skipped")
    if n["new"] and not write:
        out.append("nothing written: --write writes them, each priority as a proposal")
    return out
