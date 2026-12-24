"""What a note leaves to do, filed as proposed items (wi-brain-report-followups; docs/leftovers.md): ``brain leftovers
file`` reads the points brain.leftovers checks, and each one left to no node becomes one item, so that nobody types it
again. It writes nothing without ``--write``.

**The points** are those of the left sections (brain.leftovers ``SECTIONS``), and of the same words in French or in a
bold line or a « Left: » alone on its line, as a report sent by message has them (:class:`_Layout`). A nested list of ids
under a line that names none is one point per id.

**What a point says of its item** is taken from its own words, and only where it states it: the id it starts with; the
group right after it, ``(P2, S: one branch and a test, D7)``, or one that ends its sentence, or a sentence ``Size: M``;
its first sentence, the title; the rest, ``props.detail``. A level that a sentence speaks of, or another item's, is never
the point's. What it does not give is left out and said: no size without the reason it gives, or :data:`NO_REASON`. A
priority is always a proposal, the lot's (``props.priority_proposed``); without one, brain item add's own score proposes
one, as for any item. Two values for a field: neither is kept.

**Its state** (:func:`_judge`): ``new``, to write; ``waits``, for an explicit choice (:func:`_doubts`: a twin of
brain.itemtwins, an id already taken, words that say it is done, or a point that gives no priority and no size under a
heading that does not say « to file »: read on real notes, most often a step of the work, or a word on an item held
elsewhere); ``named``, about a node that exists; ``broken``, not to be filed as written (two ids, no sentence). In doubt
a point waits, and what is not read is listed (:func:`_unread`): nothing is dropped unsaid.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

from . import itemtwins, leftovers, lint, sameitem

NO_REASON = "no reason given in the report"
TITLE_MAX = 300   # a first sentence past this is cut at a clause, the whole of it kept in the detail
OWN_PROPS = ("priority_proposed", "priority_proposed_by", "priority_proposed_reason", "size", "size_reason", "origin",
             "detail", "created", "id", "type", "status", "title", "aliases")   # written from the point, or the node's own
OWNERS_PROPS = re.compile(r"priority|priority_reason|(?:\w+_)?validated\w*")   # the owner's word

ID = r"wi-[a-z0-9]+(?:-[a-z0-9]+)+"
_END = r"(?![\w'’-]|[./]\w)"
_LEVEL = r"(?:P[0-3]|XL|S|M|L)"
_LEFT = re.compile(r"(?:restes?|reste à faire|non faite?s?|pas faite?s?|à (?:déposer|classer|créer|suivre)|"
                   r"suites? à donner|pour la suite|to (?:be )?filed?)\b", re.IGNORECASE)
_FILES = re.compile(r"(?:follow[- ]?ups?|to (?:be )?filed?|à (?:déposer|classer|créer)|suites? à donner)\b", re.IGNORECASE)
_DONE = (r"(?:filed|done|fixed|closed|merged|delivered|déposée?s?|faite?s?|corrigée?s?|fermée?s?|fusionnée?s?|livrée?s?)")
_HANDLED = re.compile(rf"(?<!not )(?<!be )(?<!pas )(?<!non )(?<!to )\b{_DONE}\b|\b(?:not to (?:be )?filed?|dropped|rejected|"
                      r"ne pas (?:déposer|classer|créer))\b", re.IGNORECASE)
_SAID_DONE = re.compile(rf"(?:^|[.:;(–—✅✔☑]\s*)(?:(?:already|déjà|now)\s+)?{_DONE}\b|\b(?:already|déjà)\s+{_DONE}\b|^\W*[✅✔☑]",
                        re.IGNORECASE)
_NOTHING = re.compile(r"(?:nothing|none|rien|aucune?|néant|n/a)(?: left| else| more| à déposer| à signaler| de plus)?\.?",
                      re.IGNORECASE)
_NO = re.compile(r"(?:nothing|none|no|rien|aucune?|néant)\b", re.IGNORECASE)
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_ALONE = re.compile(r"^(?:\*\*|__|\*)(?=[^\s*_])(.+?)(?:\*\*|__|\*)[ \t]*(?:\([^()]*\))?[ \t]*:?[ \t]*$")
_COLON = re.compile(r"^([^\W\d_][^:]{0,80}?)[ \t]*:[ \t]*$")
_NESTED = re.compile(r"^([ \t]+)((?:[-*+]|\d{1,3}[.)])[ \t]+(.*))$")
_STARTS = re.compile(rf"(?:\[[ xX]\][ \t]+)?[*_`~\[]*{ID}{_END}")
_FIELDS_AHEAD = re.compile(rf"[*_`~\]]*[\s,]*(?:[(\[][^)\]]*\b{_LEVEL}\b|P[0-3]\b)")
_HEAD = re.compile(rf"({ID}){_END}|(wi-[a-z0-9]+)(?=\s*(?:[:(\[,—–]|$))")
_LIKE = re.compile(r"(wi[-_][\w./-]*\w)(?!['’])", re.IGNORECASE)   # an id misspelt: WI-LAB-X, wi_lab_x, wi-a/wi-b
_AND = re.compile(rf"\s*(?:[,;&/+]|and\b|et\b|or\b|ou\b)\s*({ID}){_END}")
_CLAIM = re.compile(r"\s+props\.(\w+)")
_GROUP = re.compile(r"\(((?:[^()]|\([^()]*\))*)\)|\[([^\[\]]*)\]")
_WHY = r"(?:\s*[:=—–]\s*|\s+-\s+|\s+(?i:because|since|car|parce que)\s+)(.+)"
_ONE = {
    "priority": re.compile(rf"(?:(?i:proposed|priority|priorité|proposée?)\s*:?\s*)*(P[0-3])\??"
                           rf"(?:\s+(?i:proposed|proposée?))?(?:{_WHY})?"),
    "size": re.compile(rf"(?:(?i:size|taille)\s*:?\s*)?(XL|S|M|L)\??(?:{_WHY})?"),
}
_MODULE = re.compile(r"((?i:module)\s*:?\s*)?([A-Z]\d{1,2})")
_BARE = re.compile(rf"[\s,:—–-]*(P[0-3]\??(?:[\s,/·]+{_LEVEL}\??)*)\s*[:—–](?=\s)")
_SAID = {   # a field that a sentence of its own states: « Size: M, one parser and its tests. »
    "priority": re.compile(r"(?:^|[.;]\s+)(?i:(?:proposed )?priority|priorité(?: proposée)?)\s*:\s*(P[0-3])\b"
                           r"(?=\s*(?:[.,;:(—–]|$))(?:\s*[:,(—–]\s*([^.;)]+))?"),
    "size": re.compile(r"(?:^|[.;]\s+)(?i:size|taille)\s*:\s*(XL|S|M|L)\b(?=\s*(?:[.,;:(—–]|$))"
                       r"(?:\s*[:,(—–]\s*([^.;)]+))?"),
    "module": re.compile(r"(?:^|[.;]\s+)(?i:module)\s*:\s*([A-Z]\d{1,2})\b(?=\s*(?:[.,;:(—–]|$))()"),
}
_ANOTHER = re.compile(r"\bwi-\w|#\d")   # beside a group of fields: they may be that one's
_STOP_FR = frozenset("""le la les un une des du de au aux et ou en dans sur sous par pour avec sans ne pas plus que qui est
sont ce cet cette ces son sa ses leur il elle on se""".split())
_ABBR = frozenset("e.g i.e etc vs cf ex env approx no fig resp incl dr mr mrs mme st".split())
_REF = re.compile(r"(?:(?P<note>.+):)?(?P<line>\d+)(?:=(?P<id>.*))?")


class FollowupError(Exception):
    """A choice, a prop or a note that cannot be read: nothing is written."""


@dataclass
class Point:
    line: int
    section: str         # the heading it stands under, the nearest one
    text: str = ""       # its words, the markup out
    note: str = ""       # its note's name as the plan shows it
    listed: bool = True  # an item of a list; False: a paragraph
    state: str = ""      # new, waits, named, broken, handled, skipped; '' until judged
    ids: list[str] = field(default_factory=list)   # the ids it starts with
    odd: str = ""        # a word at its start that is an id misspelt
    claim: str = ""      # « wi-x props.key »: the prop it says is set
    title: str = ""
    detail: str = ""
    priority: str = ""
    priority_reason: str = ""
    size: str = ""
    size_reason: str = ""
    module: str = ""
    beside: str = ""     # a group of fields that may be another's: not taken
    id: str = ""         # its item's: the one it starts with, a slug, or --take's
    said: list[str] = field(default_factory=list)   # what the plan says of its fields
    why: list[str] = field(default_factory=list)    # why it waits or cannot be filed
    about: list[itemtwins.Item] = field(default_factory=list)   # the nodes it is about
    twins: list[itemtwins.Twin] = field(default_factory=list)

    @property
    def ref(self) -> str:
        return f"{self.note}:{self.line}"

    @property
    def given(self) -> bool:
        return bool(self.priority or self.size)

    @property
    def files(self) -> bool:
        """Whether it is there to be filed: it gives a priority or a size, or the heading right above it says so
        (Follow-up, To file) and it is an item of its list. A Left section holds the steps of the work too, a paragraph
        what is said of the list."""
        return self.given or bool(_FILES.match(self.section) and (self.listed or self.ids))

    def missing(self) -> list[str]:
        return [k for k, v in {"priority": self.priority, "size": self.size, "module": self.module}.items() if not v] + (
            ["the size's reason"] if self.size and not self.size_reason else [])


# --- the note's lines ----------------------------------------------------------------------------------------------

def _is_left(title: str) -> bool:
    return leftovers.is_left_heading(title) or bool(_LEFT.match(re.sub(r"[*_`]", "", title).strip()))


class _Layout:
    """The note's lines as brain.leftovers reads them (``rows``, line for line): a bold line and a « Left: » alone are
    headings, a left section's title starts with « Left: », a nested point stands at the margin. Beside them, the
    nearest heading of each line (``under``, '' for the section's own), the lines that introduce a nested list
    (``intros``), the points a code block belongs to (``coded``), and the block nothing closes (``unclosed``)."""

    def __init__(self, text: str):
        self.rows: list[str] = []
        self.under: list[str] = []
        self.plain: list[tuple[int, str]] = []   # the lines outside code
        self.intros: set[int] = set()
        self.coded: set[int] = set()
        self._fence, self._opened, self._blank = "", 0, True
        self._top, self._sub = 0, ""             # the left section's level (0: outside one), the heading inside it
        self._parent: str | None = None          # the text of the list item at the margin, None without one
        self._at, self._indent = 0, None         # the line of the last point; the indent of the nested ones moved
        for n, line in enumerate(_COMMENT.sub(lambda m: re.sub(r"[^\n]", "", m[0]), text).splitlines(), 1):
            self.rows.append(self._row(n, line))
            self.under.append(self._sub)
        self.unclosed = self._opened if self._fence else 0

    def _row(self, n: int, line: str) -> str:
        line = re.sub(r"^(\s*)```([^`]+)```", r"\1`\2`", line)   # code on its own line, not a block
        f = leftovers._FENCE.match(line)
        if self._fence or f:
            return self._block(n, line, f)
        self.plain.append((n, line))
        line = re.sub(r"^(\s*)[•◦▪‣]\s+", r"\1- ", line)
        row = self._heading(n, line)
        if row is None:
            row = self._listed(n, line)
        self._blank = not line.strip()
        return row

    def _block(self, n: int, line: str, f: re.Match | None) -> str:
        if not self._fence:
            self._fence, self._opened = f.group(1), n
            self.coded.add(self._at)
        elif f and f.group(1) == self._fence:
            self._fence = ""
        return line

    def _heading(self, n: int, line: str) -> str | None:
        """The row of a heading, a bold line, a line that ends in a colon; None for any other."""
        h = leftovers._HEADING.match(line)
        bullet = leftovers._BULLET.match(line)
        alone = _ALONE.match(line) or bullet and _ALONE.match(bullet.group(1))
        colon = _COLON.match(line) or bullet and _COLON.match(bullet.group(1))
        if not (h or alone or colon):
            return None
        level = len(h.group(1)) if h else 6
        title = re.sub(r"^\d+[.)]\s+", "", h.group(2)) if h else (alone or colon).group(1).rstrip(" :")
        left = _is_left(title)
        if not left and (bullet or not h and _STARTS.match(line)):
            return None
        self._parent, self._indent, self._at = None, None, 0
        if self._top and level > self._top or self._top and not (h or alone) and not left:
            self._sub = title
        else:
            self._top, self._sub = (level if left else 0), ""
        if left:
            return f"{'#' * level} Left: {title}"
        if h or alone:
            return line if h else f"###### {title}"
        self.intros.add(n)   # « Checks: »: a paragraph, and the heading of what follows
        return line

    def _listed(self, n: int, line: str) -> str:
        """A list item at the margin, or a nested one that is a point of its own, moved there."""
        bullet, nested = leftovers._BULLET.match(line), _NESTED.match(line)
        if bullet:
            self._parent, self._at, self._indent = bullet.group(1), n, None
        elif nested and self._moves(len(nested.group(1).expandtabs(4)), nested.group(3)):
            if self._at and self._parent is not None and self._parent.rstrip("*_ ").endswith(":"):
                self.intros.add(self._at)
            self._at = n
            return nested.group(2)
        elif line.strip() and self._blank and line[:1] not in " \t":
            self._parent, self._at, self._indent = None, n, None
        return line

    def _moves(self, width: int, words: str) -> bool:
        """Whether a nested item is a point of its own: under no item at the margin, beside one that moved, or it starts
        with an id that its parent lacks, or that has fields of its own."""
        starts = _STARTS.match(words)
        moves = (self._indent is None or width <= self._indent) if self._parent is None else width == self._indent or bool(
            starts and (not _STARTS.match(self._parent) or _FIELDS_AHEAD.match(words[starts.end():])))
        if moves:
            self._indent = width
        return moves


def _clean(raw: str) -> str:
    """The point's words: bold, italics, code marks and what is struck out, a link as its words and its address; code is
    kept as it is (``*.part``)."""
    raw = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\ufeff\ufffe\uffff]", " ", re.sub(r"~~.+?~~", "", raw))
    out = []
    for i, part in enumerate(re.split(r"`([^`]*)`", raw)):
        if not i % 2:
            part = re.sub(r"\[([^\]]+)\]\(([^)]*)\)", lambda m: m[1] if re.search(r"#\d|^wi-", m[1]) or m[1] == m[2]
                          else f"{m[1]} ({m[2]})", part)
            part = re.sub(r"\*\*", "", part)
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

    def one(self, text: str, modules: set[str] | None) -> str:
        """The field ``text`` states, then kept: its name, '' when it is none."""
        for name, rx in _ONE.items():
            m = rx.fullmatch(text)
            if m:
                why = (m.group(2) or "").strip()
                level = re.fullmatch(rf"({_LEVEL})\??", why)   # « P1–P2 », « P2 - S »: a second value, no reason
                getattr(self, name).append((m.group(1), "" if level else why))
                if level:
                    self.one(level.group(1), modules)
                return name
        m = _MODULE.fullmatch(text)
        if m and (m.group(1) or m.group(2) in (modules or ())):
            self.module.append((m.group(2), ""))
            return "module"
        return ""


def _group(text: str, modules: set[str] | None) -> _Fields:
    """The fields of « P2, S: one branch, and a test; D7 »: with a semicolon, a field's reason runs up to it."""
    out = _Fields()
    text = re.sub(r"(P[0-3]\??)\s*/\s*(?=(?:XL|S|M|L)\b)", r"\1, ", text)
    for part in text.split(";"):
        whole = part.strip()
        if ";" in text and re.match(rf"{_LEVEL}\s*[:=—–]", whole) and out.one(whole, modules):
            continue
        last = ""   # the field whose reason a comma may go on
        for piece in filter(None, map(str.strip, part.split(","))):
            name = out.one(piece, modules)
            if name:
                last = name if getattr(out, name)[-1][1] else ""
            elif last:
                value, why = getattr(out, last)[-1]
                getattr(out, last)[-1] = (value, f"{why}, {piece}")
            else:
                out.extra.append(piece)
    return out


def _fields(rest: str, modules: set[str] | None) -> tuple[_Fields, str, str]:
    """(the point's fields, its body without them, a group of fields not taken): the group right after its id, else bare
    levels before its colon, else one that ends a sentence where no other item or pull request is named."""
    g = _GROUP.match(rest, re.match(r"[\s:,—–-]*", rest).end())
    if g:
        got = _group(g.group(1) or g.group(2) or "", modules)
        if got:
            return got, rest[g.end():], ""
    bare = _BARE.match(rest)
    if bare:
        return _group(re.sub(r"[\s,/·]+", ",", bare.group(1)), modules), rest[bare.end():], ""
    groups = [(_group(g.group(1) or g.group(2) or "", modules), g) for g in _GROUP.finditer(rest)]
    groups = [(got, g) for got, g in groups if got.priority and not got.extra]
    if len(groups) == 1:
        got, g = groups[0]
        if re.match(r"\s*(?:[.;:!]|$)", rest[g.end():]) and not _ANOTHER.search(rest[:g.start()]):
            return got, rest[:g.start()].rstrip() + rest[g.end():], ""
    return _Fields(), rest, groups[0][1].group() if groups else ""


def _keep(p: Point, got: _Fields, body: str, modules: set[str] | None) -> None:
    """The point's fields: one value each, or none and why."""
    for name, rx in _SAID.items():
        values = getattr(got, name) + [(m.group(1), (m.group(2) or "").strip()) for m in rx.finditer(body)]
        levels = list(dict.fromkeys(v for v, _ in values))
        if len(levels) > 1:
            p.said.append(f"two values for its {name} ({', '.join(levels)}): none kept")
        elif levels and name == "module":
            _keep_module(p, levels[0], modules)
        elif levels:
            setattr(p, name, levels[0])
            setattr(p, f"{name}_reason", next((why for _, why in values if why), ""))
    if p.beside:
        p.said.append(f"{p.beside} is not taken: it stands beside another name, or inside the sentence")


def _keep_module(p: Point, name: str, modules: set[str] | None) -> None:
    if modules is None or name in modules:
        p.module = name
    else:
        p.said.append(f"module {name} is not in the store's registry: left out")


def _stops(body: str, m: re.Match) -> bool:
    """Whether the mark ``m`` ends a sentence: not an abbreviation's, an initial's, nor one a small letter follows."""
    after = body[m.end():].lstrip()[:1]
    word = re.search(r"[\w.]*$", body[:m.start()]).group().lower()
    return not (m.group(1) == "." and (word in _ABBR or len(word) == 1) or after.isalpha() and not after.isupper())


def _sentence(body: str) -> tuple[str, str]:
    """(the first sentence, without its full stop; the rest). A sentence past :data:`TITLE_MAX` is cut at a clause, and
    the rest is then the whole body."""
    m = next((m for m in re.finditer(r"([.!?…]+)(\s?[»”\"')]+)?(?=\s|$)", body) if _stops(body, m)), None)
    end, stop = (m.start() if m.group() == "." else m.end(), m.end()) if m else (len(body), len(body))
    title, rest = body[:end].strip(" ,;:"), body[stop:].strip()
    if len(title) > TITLE_MAX:
        cut = max(title.rfind(s, 80, TITLE_MAX) for s in ("; ", " : ", ": ", " — ", " – ", ", "))
        return title[:cut if cut > 0 else title.rfind(" ", 0, TITLE_MAX)].strip(" ,;:—–"), body
    if len(re.findall(r"[^\W\d_]{2,}", re.sub(_GROUP, " ", title))) < 2:   # « (#12) »: no word on what it is
        return "", body
    return title, rest


def _read(raw: str, ticked: bool, p: Point, modules: set[str] | None) -> Point:
    p.text = _clean(raw)
    if ticked or not re.search(r"\w", p.text) or leftovers._NOW.match(p.text) or _NOTHING.fullmatch(p.text):
        p.state = "handled"
        return p
    rest, m = p.text, _HEAD.match(p.text)
    while m:
        p.ids.append(m.group(1) or m.group(2))
        rest = rest[m.end():]
        m = _AND.match(rest)
    odd = None if p.ids else _LIKE.match(p.text)
    if odd and (len(re.findall(r"[-_/]", odd.group(1))) > 1 or re.match(r"\s*[:(]", p.text[odd.end():])):
        p.odd, rest = odd.group(1), p.text[odd.end():]
    claim = p.ids and _CLAIM.match(rest)
    p.claim = claim.group(1) if claim else ""
    got, body, p.beside = _fields(rest, modules)
    more = p.ids and _AND.match(body)
    if more:
        p.ids.append(more.group(1))
    p.id = p.ids[0] if len(p.ids) == 1 else ""
    body = re.sub(r"^[\s:,.;—–-]+", "", body)
    p.title, p.detail = _sentence(body)
    p.detail = " ".join(filter(None, [f"({', '.join(got.extra)})" if got.extra else "", p.detail]))
    _keep(p, got, body, modules)
    return p


def _points(layout: _Layout, modules: set[str] | None, note: str) -> list[Point]:
    out = []
    for section, line, raw, ticked in leftovers._points(layout.rows):
        p = Point(line, layout.under[line - 1] or section.removeprefix("Left: "), note=note,
                  listed=bool(leftovers._BULLET.match(layout.rows[line - 1])))
        out.append(_read(raw, ticked, p, modules))
        if line in layout.intros and not (p.ids or p.given):
            p.state = "handled"   # what it introduces is read on its own
        elif line in layout.coded:
            p.said.append("its code block stays in the note")
    return out


def points(text: str, modules: set[str] | None, note: str = "") -> list[Point]:
    """Every point of the note's left sections, read and not judged yet. ``modules``: the store's registry of modules,
    None when it has none."""
    return _points(_Layout(text), modules, note)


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
    unread: list[tuple[str, str]] = field(default_factory=list)   # (ref, what no point read holds)

    def of(self, *states: str) -> list[Point]:
        return [p for p in self.points if p.state in states]

    @property
    def left(self) -> bool:
        """Whether something still waits: a choice, a point to write otherwise, something not read."""
        return bool(self.of("waits", "broken") or self.unread)


def _tokens(text: str) -> list[str]:
    return list(dict.fromkeys(leftovers._TOKEN.findall(text)))


def _unknown(text: str, index: itemtwins.Index) -> list[str]:
    """The items' ids of ``text`` that no node holds."""
    return [t for t in _tokens(text) if re.fullmatch(ID, t) and not index.get(t)]


def _about(p: Point, index: itemtwins.Index) -> list[itemtwins.Item]:
    """The nodes a point is about, when it files nothing: the ones it starts with, or names in a Left section."""
    if not p.ids:
        return [] if p.files or p.beside else list(dict.fromkeys(
            i for i in map(index.get, _tokens(p.text)) if i and not i.pending))
    found = [i for i in map(index.get, p.ids) if i and not i.pending]
    if len(found) < len(p.ids):
        return []
    alike = index.score(itemtwins.words(p.title), itemtwins.words(found[0].title)) >= itemtwins.CLOSE
    return found if len(found) > 1 or p.claim or not p.given or not p.title or alike else []


def _cannot(p: Point) -> str:
    """Why a point cannot be filed as written, '' when it can."""
    if p.odd:
        return f"starts with {p.odd}, which is no item id (one id, wi-words-with-hyphens, in lower case)"
    first = _tokens(p.text)[:1]
    if first and p.text.startswith(first[0]) and first[0].split("-")[0] in set(leftovers.ID_PREFIXES) - {"wi"}:
        return f"starts with {first[0]}, which no node holds and which names no item"
    if len(p.ids) > 1:
        return f"{len(p.ids)} ids in one point ({', '.join(p.ids)}): write one point each"
    if p.claim:
        return f"names a prop of {p.ids[0]}, which no node here holds"
    return "" if p.title else "no sentence says what it is: nothing to title it with"


def _doubts(p: Point, index: itemtwins.Index) -> Iterator[str]:
    """Why a point that could be filed waits for a choice."""
    held = index.get(p.id)
    if held and held.pending:
        yield f"on a branch already: {held.shown()}"
    elif held:
        yield f"the id is taken by {held.shown()}: --take {p.ref}=ANOTHER-ID, or the point is about that one"
    names = [] if p.ids else [i.shown() for i in map(index.get, _tokens(p.text)) if i] + [
        f"{t} (no node holds it)" for t in _unknown(p.text, index)]
    if names:
        yield f"it proposes no id and names {', '.join(names)}: a new item, or a word on that one?"
    if not p.files:
        yield ("no priority, no size: an item to file, or a word on one this checkout does not hold?" if p.ids else
               "no id, no priority, no size: a step of the work, or an item?")
    if _HANDLED.search(p.section):
        yield f"its heading says it is handled (« {p.section} »), and no node here says so"
    if _SAID_DONE.search(p.text[len(p.id) if p.ids else 0:].lstrip(" :")):
        yield "its own words say something is done or filed"
    if not p.ids and not p.given and _NO.match(p.title):
        yield "says there is nothing?"


def _judge(p: Point, index: itemtwins.Index) -> None:
    held = index.get(p.odd) if p.odd else None
    if held:   # another spelling of an id that exists
        p.ids, p.id, p.odd = [held.id], held.id, ""
    p.about = _about(p, index)
    unset = next((i for i in p.about if p.claim and i.props is not None and p.claim not in i.props), None)
    why = f"props.{p.claim} is not set on {unset.id}" if unset else "" if p.about else _cannot(p)
    if why or p.about:
        p.state, p.why = ("broken", [why]) if why else ("named", [])
        return
    p.id, p.state = p.id or slug(p.title), "new"
    for why in _doubts(p, index):
        _wait(p, why)
    p.twins = index.near(p.title, p.id)
    for t in p.twins:
        if t.why:
            _wait(p, f"{t.why} as {t.item.shown()}")


def _wait(p: Point, why: str) -> None:
    p.state = "waits"
    p.why.append(why)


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
        if id(hits[0]) in out:
            raise FollowupError(f"--{what} {ref}: that point is named twice")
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
    layouts = [(name, _Layout(text)) for name, text in notes]
    found = [p for name, layout in layouts for p in _points(layout, modules, name)]
    taken, skipped = _choices(list(take), found, "take"), _choices(list(skip), found, "skip")
    if set(taken) & set(skipped):
        raise FollowupError("a point is both taken and skipped")
    for p in found:
        if id(p) in skipped:
            p.state = "skipped"
        elif p.state != "handled":
            _judge(p, index)
    _judge_pairs([p for p in found if p.state in ("new", "waits")], index)
    for p in found:
        if id(p) in taken:
            _take(p, taken[id(p)], index)
    new = [p.id for p in found if p.state == "new"]
    twice = sorted({i for i in new if new.count(i) > 1})
    if twice:
        raise FollowupError(f"two points would be written as {', '.join(twice)}: give one another id (--take "
                            "NAME:LINE=ID) or --skip it")
    return Plan(found, index, [u for name, layout in layouts for u in _unread(name, layout, found, index)])


def _unread(name: str, layout: _Layout, found: list[Point], index: itemtwins.Index) -> Iterator[tuple[str, str]]:
    """What the note says that no point holds: an item's id no node holds, fields given outside the sections read, a
    « Left: » with its text on the same line, a code block nothing closes."""
    own = {i for p in found for i in (*p.ids, p.id)}
    read = "\n".join(p.text for p in found)
    pending = "\n".join(p.text for p in found if p.state in ("waits", "broken", "skipped", "handled"))
    for n, line in layout.plain:
        text = _clean(re.sub(r"^\s*(?:#+|[-*+•◦▪‣]|\d+[.)])\s+(?:\[[ xX]\]\s+)?", "", line))
        lost = [t for t in _unknown(text, index) if t not in own and t not in pending]
        own.update(lost)
        for t in lost:
            yield f"{name}:{n}", f"{t}: no node holds it, and no point starts with it"
        if not lost and text and text not in read and (_fielded(text) and not any(map(index.get, _tokens(text)))
                                                       or _left_line(text)):
            yield f"{name}:{n}", f"« {text[:120]} »: not in a list under Left, Not done, Follow-up or To file"
    if layout.unclosed:
        yield f"{name}:{layout.unclosed}", "the code block that starts there is never closed: what follows is not read"


def _fielded(text: str) -> bool:
    return any(got.priority and not got.extra for got in (
        _group(g.group(1) or g.group(2) or "", None) for g in _GROUP.finditer(text)))


def _left_line(text: str) -> bool:
    """« Left: the legend is cut » on one line; not « Left: wi-a, now (1) », the line a report starts with."""
    title, colon, rest = text.partition(":")
    rest = re.sub(r"[a-z]+-[\w-]+(?: props\.\w+)?|\bnow\b[^,;]*|\bnone\b.*|\[\d+ unresolved\]", " ", rest)
    return bool(colon) and len(title) < 40 and _is_left(title) and len(re.findall(r"[^\W\d_]{2,}", rest)) > 2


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


def _named_lines(p: Point) -> list[str]:
    return [f"named   {p.ref}  {i.shown()[:150]}" + (": it is closed, so this point is left nowhere"
                                                    if i.status in itemtwins.CLOSED else "") for i in p.about]


def _point_lines(p: Point) -> list[str]:
    """A point to write, that waits or that cannot be filed: its item, what it does not give, why, what is close."""
    fields = ", ".join(filter(None, [f"{p.priority}?" if p.priority else "", p.size, p.module]))
    more = [f"detail: {p.detail[:160]}{'...' if len(p.detail) > 160 else ''}"] if p.detail else []
    more += [f"not given: {', '.join(p.missing())}"] if p.state != "broken" and p.missing() else []
    more += p.said + [f"waits: {w}" if p.state == "waits" else w for w in p.why]
    more += [f"closest: {t.item.shown()[:150]} ({t.score:.2f})" for t in p.twins if not t.why]
    head = f"{p.state:<7} {p.ref}  {p.id or ', '.join(p.ids)}" + (f"  ({fields})" if fields else "")
    return [head.rstrip(), *(f"          {x}" for x in [p.title or p.text[:200], *more])]


def lines(pl: Plan, write: bool) -> list[str]:
    """The plan as text: each point with its item, what it does not give, what is close to it."""
    out = [f"note: {n}" for n in pl.index.notes]
    for state in ("new", "waits", "broken"):
        out += [x for p in pl.of(state) for x in _point_lines(p)]
    out += [x for p in pl.of("named") for x in _named_lines(p)]
    out += [f"unread  {ref}  {what}" for ref, what in pl.unread]
    if not pl.points and not pl.unread:
        return [*out, "no point left: no Left, Not done, Follow-up or For whoever continues section"]
    n = {s: len(pl.of(s)) for s in ("new", "waits", "broken", "named", "handled", "skipped")}
    out.append(f"{n['new']} to write, {n['waits']} waiting for a choice (--take NAME:LINE[=ID] or --skip NAME:LINE), "
               f"{n['broken']} to write otherwise in the note, {n['named']} about a node that exists, "
               f"{n['handled'] + n['skipped']} handled or skipped")
    if n["new"] and not write:
        out.append("nothing written: --write writes them, each priority as a proposal")
    return out
