"""What a note leaves to do, filed as proposed items (wi-brain-report-followups; docs/leftovers.md): ``brain leftovers
file`` reads the points brain.leftovers checks, and each one left to no node becomes one item, so that nobody types it
again. It writes nothing without ``--write``.

**The points** are those of the left sections (brain.leftovers ``SECTIONS``), and of the same words in French or in a
bold line or a « Left: » alone on its line, as a report sent by message has them (:class:`_Layout`). A nested list under
a line that only introduces it is one point per item.

**What a point says of its item** is taken from its own words, and only where it states it: the id it starts with; the
group right after it, ``(P2, S: one branch and a test, D7)``, or one that ends its sentence, or a sentence ``Size: M``;
its first sentence, the title; the rest, ``props.detail``. A level that a sentence speaks of, or another item's, is
never the point's. What it does not give is left out and said: a size without a reason says :data:`NO_REASON`. A
priority is always a proposal, the lot's (``props.priority_proposed``); without one, brain item add's own score proposes
one, as for any item. Two values for a field: neither is kept.

**Its state** (:func:`_judge`): ``new``, to write; ``waits``, for an explicit choice; ``named``, about a node that
exists; ``broken``, not to be filed as written (two ids, no sentence). The plan is read by a person, so **in doubt a
point waits**: only one that carries its own mark, an id at its start or a priority, is ever ``new``. :func:`_doubts`
says what else makes it wait: a twin of brain.itemtwins, an id already taken, words that say it is done, an id with no
priority nor size under a heading that does not say « to file » (often a word on an item held elsewhere).
**Nothing is dropped unsaid**: every point is shown with all its words, and a line of a left section that no point holds
is listed (:func:`_unread`).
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

ID = r"wi-[a-z0-9]+(?:-[a-z0-9]+)+"
_END = r"(?![\w'’-]|[./]\w)"
_LEVEL = r"(?:P[0-3]|XL|S|M|L)"
_LEFT = re.compile(r"(?:restes?|reste à faire|non faite?s?|pas faite?s?|à (?:déposer|classer|créer|suivre)|"
                   r"suites? à donner|pour la suite|to (?:be )?filed?)\b", re.IGNORECASE)
_FILES = re.compile(r"(?:follow[- ]?ups?|to (?:be )?filed?|à (?:déposer|classer|créer)|suites? à donner)\b",
                    re.IGNORECASE)
_DONE = (r"(?:filed|done|fixed|closed|merged|delivered|resolved|shipped|handled|déposée?s?|faite?s?|corrigée?s?|"
         r"fermée?s?|fusionnée?s?|livrée?s?|réglée?s?|résolue?s?|traitée?s?)")
_HANDLED = re.compile(rf"(?<!not )(?<!be )(?<!pas )(?<!non )(?<!to )\b{_DONE}\b|\b(?:not to (?:be )?filed?|dropped|"
                      r"rejected|ne pas (?:déposer|classer|créer))\b", re.IGNORECASE)
_SAID_DONE = re.compile(   # « Filed. », « now fixed », « is closed. », « resolved by », « merged in acme/lab#12 »
    rf"(?:^|[.:;(–—✅✔☑]\s*|\b(?:already|now|déjà)\s+){_DONE}\b|^\W*[✅✔☑]|"
    rf"\b(?:is|are|was|were|been|est|sont|été)\s+{_DONE}\s*(?:$|[.,;:(])|\b{_DONE}\s+(?:by|as|par)\b|"
    rf"\b{_DONE}\s+(?:in|with|en|dans|avec)\s+(?:\S*#\d|PR\b|this\b|cette\b)", re.IGNORECASE)
# « once acme/lab#12 is merged »: a condition, not a state
_ONCE = re.compile(r"\b(?:once|when|after|until|if|unless|une fois|quand|après|dès|si)\b[^.;:,(–—]*", re.IGNORECASE)
_NOTHING = re.compile(r"(?:nothing|none|rien|aucune?|néant|n/a)(?: left| else| more| à déposer| à signaler| de plus)?"
                      r"\.?", re.IGNORECASE)
_NO = re.compile(rf"\b(?:nothing|none|no|n/a|not applicable|rien|aucune?|néant|pas d[e'’]|{_DONE})(?!\w)",
                 re.IGNORECASE)
_BLOCK = re.compile(r"^\s*(`{3,}|~{3,})")   # indented too: a list item's own block
_ITEM = re.compile(r"^(\s*(?:[-*+]|\d{1,3}[.)])[ \t]+)(?=`{3,}[^`]*$|~{3,})")   # a list item that starts with its block
_CODE_AT = 4   # the indent from which a line under nothing is code
_TICKED = re.compile(r"\s*(?:[-*+]|\d{1,3}[.)])[ \t]+\[[xX]\]")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\ufeff\ufffe\uffff]")
_BREAK = "\x01"   # put by _Layout before a point's nested item or its next paragraph: its title ends there
_STOP = re.compile(r"([.!?…]+)(\s?[»”\"')]+)?(?=\s|$)")   # what may end a sentence (:func:`_stops`)
_ALONE = re.compile(r"^(?:\*\*|__|\*)(?=[^\s*_])(.+?)(?:\*\*|__|\*)[ \t]*(?:\([^()]*\))?[ \t]*:?[ \t]*$")
_COLON = re.compile(r"^([^\W\d_][^:]{0,80}?)[ \t]*:[ \t]*$")
_OVER = re.compile(r"\[[xX]\][ \t]|(?:\[ \][ \t]+)?[*_`]*now\b[*_`]*[ \t]*(?:[:—–-]|$|\()", re.IGNORECASE)
_NESTED = re.compile(r"^([ \t]+)((?:[-*+]|\d{1,3}[.)])[ \t]+(.*))$")
_STARTS = re.compile(rf"(?:\[[ xX]\][ \t]+)?[*_`~\[]*{ID}{_END}")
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
# what a group of fields may be about, when it stands in the same sentence
_ANOTHER = re.compile(rf"\b(?:{'|'.join(leftovers.ID_PREFIXES)})-\w|#\d|\bPR\s*\d")
_STOP_FR = frozenset("""le la les un une des du de au aux et ou en dans sur sous par pour avec sans ne pas plus que qui
est sont ce cet cette ces son sa ses leur il elle on se""".split())
_ABBR = frozenset("e.g i.e etc vs cf ex env approx no fig resp incl dr mr mrs mme st".split())
_REF = re.compile(r"(?:(?!\d+:)(?P<note>.+?):)?(?:(?P<line>\d+):)?(?P<id>[^\s:=]+)(?:=(?P<new>.*))?")


class FollowupError(Exception):
    """A choice, a prop or a note that cannot be read: nothing is written."""


@dataclass
class Point:
    line: int
    section: str         # the heading it stands under, the nearest one
    under: tuple = ()    # the headings inside the left section it stands under, the nearest one last
    above: str = ""      # the left section's own
    text: str = ""       # its words, the markup out
    note: str = ""       # its note's name as the plan shows it
    listed: bool = True  # an item of a list; False: a paragraph
    state: str = ""      # new, waits, named, broken, now, intro, handled, skipped; '' until judged
    opens: bool = False  # its first line ends with a colon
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
    def name(self) -> str:
        """The point as the plan prints it and a choice takes it."""
        return f"{self.ref}:{self.key}"

    @property
    def key(self) -> str:
        """The id the plan prints and a choice names it by: its item's, else the first it starts with, else a slug of
        its words (other words, another key)."""
        return self.id or (self.ids or [self.odd or slug(self.title or self.text)])[0]

    @property
    def given(self) -> bool:
        return bool(self.priority or self.size)

    @property
    def files(self) -> bool:
        """Whether the heading right above it says that what it lists is to be filed (Follow-up, To file). A Left
        section holds the steps of the work too, a paragraph what is said of the list."""
        return bool(_FILES.match(self.section) and (self.listed or self.ids))

    def missing(self) -> list[str]:
        gone = [k for k in ("priority", "size", "module") if not getattr(self, k)]
        return gone + (["the size's reason"] if self.size and not self.size_reason else [])


# --- the note's lines ------------------------------------------------------------------------------------------------

def _is_left(title: str) -> bool:
    return leftovers.is_left_heading(title) or bool(_LEFT.match(re.sub(r"[*_`]", "", title).strip()))


class _Layout:
    """The note's lines as brain.leftovers reads them (``rows``, line for line): a bold line and a « Left: » alone are
    headings, a left section's title starts with « Left: », a nested point stands at the margin. Beside them, the
    headings of each line inside its section (``under``), the lines of a left section (``inside``), its
    headings (``heads``) and those with nothing under them (``hollow``), the lines that only introduce a list
    (``intros``), the points a code block or a comment belongs to (``coded``, ``commented``), and the block nothing
    closes (``unclosed``). A nested item, or a paragraph, that is a point's own is marked :data:`_BREAK`."""

    def __init__(self, text: str):
        self.rows: list[str] = []
        self.under: list[tuple] = []
        self.plain: list[tuple[int, str]] = []   # the lines outside code
        self.inside: set[int] = set()
        self.heads: set[int] = set()
        self.hollow: list[tuple[int, str]] = []
        self.intros: set[int] = set()
        self.coded: set[int] = set()
        self.commented: set[int] = set()
        self._bare: list[tuple[int, int, str]] = []   # the headings (level, line, words) with no line under them yet
        self._fence, self._opened, self._blank = "", 0, True
        self._deep = 0                           # the deepest indent of a fence that closes the block
        self._top = 0                            # the left section's level, 0 outside one
        self._sub: tuple = ()                    # the headings inside it, (level, words), the nearest one last
        self._said: tuple = ()                   # the line with a colon that leads the line, under them
        self._levels: list[tuple[int, int, str]] = []   # the points the line may be nested in: (indent, line, words)
        self._at, self._colon = 0, 0             # the last point's line; a paragraph's that ends with a colon
        for n, line in enumerate(text.splitlines(), 1):
            self.rows.append(self._row(n, line))
            self.under.append((*(title for _, title in self._sub), *self._said))
            self.inside.update({n} if self._top else ())
        self._heads(0)
        self.unclosed = self._opened if self._fence else 0

    def _heads(self, level: int) -> None:
        """A heading of ``level``, 0 at the note's end: the ones as deep or deeper that wait for a line hold nothing,
        one above it goes on waiting."""
        self.hollow += [(n, title) for deep, n, title in self._bare if deep >= level]
        self._bare = [x for x in self._bare if x[0] < level]

    def _row(self, n: int, line: str) -> str:
        line = _CONTROL.sub(" ", line)
        if self._fence == "<!--":
            _, end, line = line.partition("-->")
            if not end:
                return ""
            self._fence = ""
        line = re.sub(r"^(\s*)```([^`]+)```", r"\1`\2`", line)   # code on its own line, not a block
        item = None if self._fence else _ITEM.match(line)
        if item:   # the item stays, without its block; one that is no point leaves nothing under its heading
            bare, row = self._bare, self._listed(n, item[1]).replace(_BREAK, "")
            self._block(n, " " * len(item[1].expandtabs(4)) + line[item.end():])
            if leftovers._BULLET.match(row):
                return row
            self._bare = bare
            return ""
        if self._fence or _BLOCK.match(line):
            return self._block(n, line)
        said, line = line, self._uncomment(n, line)
        self.plain.append((n, line))
        line = re.sub(r"^(\s*)[•◦▪‣]\s+", r"\1- ", line)
        row = self._heading(n, line)
        if row is None:
            row = self._listed(n, line)
        if said != line and "<!--" in said:
            self.commented.add(self._at)
        self._blank = not line.strip()
        return row

    def _uncomment(self, n: int, line: str) -> str:
        """The line without its comments, outside code marks; one that is not closed there opens a block."""
        out, at = "", 0
        for m in re.finditer(r"`[^`]*`|<!--.*?(-->|$)", line):
            if m.group().startswith("<!--"):
                out, at = out + line[at:m.start()], m.end()
                if not m.group(1):
                    self._fence, self._opened = "<!--", n
        return out + line[at:]

    def _block(self, n: int, line: str) -> str:
        """A line of a code block: never read, so blank for brain.leftovers too. A block ends at a fence of its own
        kind, as long at least and not deeper."""
        f = _BLOCK.match(line)
        if not self._fence:
            self._fence, self._opened, self._deep = f.group(1), n, _indent(line) + 3
            self.coded.add(self._at)
        elif (f and f.group(1).startswith(self._fence) and not line.strip().strip(self._fence[0])
              and _indent(line) <= self._deep):
            self._fence = ""
        return ""

    def _title(self, line: str) -> tuple[str, int, str] | None:
        """(its kind: #, bold, colon, list or text; its level; its words) of a line that is the title of what follows. A
        line with a colon that holds a full sentence is text (« A run is lost. To see it: »), unless that sentence is a
        section's name (« Left. Two points: »)."""
        h, bullet = leftovers._HEADING.match(line), leftovers._BULLET.match(line)
        if h:
            return "#", len(h.group(1)), re.sub(r"^\d+[.)]\s+", "", h.group(2))
        words = bullet.group(1) if bullet else line
        alone, colon = _ALONE.match(words), _COLON.match(words)
        if not (alone or colon) or not bullet and _STARTS.match(line):
            return None
        title = (alone or colon).group(1).rstrip(" :")
        if bullet:   # « - **Left:** », never « - Left pane frozen: »
            return ("list", 6, title) if _is_name(title) else None
        end = None if alone else _full(title)
        return ("bold" if alone else "colon" if end is None or _is_name(title[:end]) else "text"), 6, title

    def _enter(self, kind: str, level: int, title: str, left: bool) -> None:
        """What a title opens: a line with a colon leads what follows it, under the heading it stands under; a heading
        deeper than the section's goes on with it; any other opens a left section, or ends the one before."""
        if kind == "text" or kind == "colon" and not left:
            self._said = (title,) if self._top else ()
        elif self._top and level > self._top:
            self._sub, self._said = (*(x for x in self._sub if x[0] < level), (level, title)), ()
        else:
            self._top, self._sub, self._said = (level if left else 0), (), ()

    def _heading(self, n: int, line: str) -> str | None:
        """The row of a heading, a bold line, a line that ends in a colon; None for any other."""
        found = self._title(line)
        if found is None:
            return None
        kind, level, title = found
        left = _is_left(title)
        self._enter(kind, level, title, left)
        if kind == "text":   # a point too
            return None
        self._levels, self._at = [], n
        self._colon = n if kind == "colon" and not left else 0   # « Checks: »: a paragraph too
        if self._colon:
            self._bare = []
        else:
            self._heads(level)
            self._bare += [(level, n, title)] if self._top else []
            self.heads.add(n)
        if left:
            return f"{'#' * level} Left: {title}"
        return f"###### {title}" if kind == "bold" else line

    def _listed(self, n: int, line: str) -> str:
        """A list item at the margin, or a nested one that is a point of its own, moved there."""
        bullet, nested = leftovers._BULLET.match(line), _NESTED.match(line)
        moves = nested and not bullet and self._moves(n, _indent(line), nested.group(3))
        self._bare = [] if line.strip() else self._bare
        if bullet:
            self._levels = [(0, n, bullet.group(1))]
        if bullet or moves:
            self._at = n
            self.intros.update({self._colon} if self._colon else ())
            self._colon = 0
        elif line.strip() and self._blank and line[:1] not in " \t":
            self._levels, self._at, self._colon = [], n, 0
        elif nested or line.strip() and self._blank:
            return re.sub(r"^(\s*)", lambda m: m[1] + _BREAK, line)
        return nested.group(2) if moves else line

    def _moves(self, n: int, width: int, words: str) -> bool:
        """Whether a nested item is a point of its own: under no item (and no code), beside a nested one that is, under
        a line that only introduces it, or one ticked or to handle now, or it gives a priority, or starts with an id its
        parent lacks, or a point stands between its parent and it. Else it is the detail of the point above."""
        self._levels = [x for x in self._levels if x[0] <= width]
        if not self._levels:
            moves = width < _CODE_AT
        else:
            indent, line, parent = self._levels[-1]
            led = indent < width and _introduces(parent)
            moves = (indent == width or led or line != self._at or bool(_OVER.match(parent)) or _marked(_clean(words))
                     or bool(_STARTS.match(words)) and not _STARTS.match(parent))
            self.intros.update({line} if led else ())
        if moves:
            self._levels = [*(x for x in self._levels if x[0] < width), (width, n, words)]
        return moves


def _indent(line: str) -> int:
    """The width of a line's leading blanks, a tab going to the next stop of four."""
    line = line.expandtabs(4)
    return len(line) - len(line.lstrip())


def _is_name(title: str) -> bool:
    """Whether ``title`` is a left section's name and nothing else."""
    title = re.sub(r"[*_`]", "", title).strip(" .:!?…")
    return title.lower() in leftovers.SECTIONS or bool(_LEFT.fullmatch(title))


def _full(text: str) -> int | None:
    """Where the first full sentence of ``text`` ends, when something else follows it."""
    return next((m.end() for m in _STOP.finditer(text) if text[m.end():].strip() and _stops(text, m)), None)


def _introduces(text: str) -> bool:
    """Whether a list item only introduces the list under it: it ends with a colon, and it is no point itself (an id, a
    priority, a full sentence before the one that ends there)."""
    text = _clean(text)
    return text.endswith(":") and not (_HEAD.match(text) or _full(text[:-1]) or _fielded(text))


def _clean(raw: str) -> str:
    """The point's words: bold, italics, code marks and what is struck out, a link as its words and its address; code is
    kept as it is (``*.part``), and :data:`_BREAK` too."""
    parts = re.split(r"`([^`]*)`", raw)
    code = parts[1::2]
    text = "".join(p if not i % 2 else f"\x00{i // 2}\x00" for i, p in enumerate(parts))   # code set aside, then back
    text = re.sub(r"~~(?=\S)(.+?)(?<=\S)~~(?!\w)", "", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]*)\)", lambda m: m[1] if re.search(r"#\d|^wi-|\x00", m[1]) or m[1] == m[2]
                  else f"{m[1]} ({m[2]})", text)
    text = re.sub(r"\*\*", "", text)
    text = re.sub(r"(?<![\w*])\*(?=\S)([^*]+?)(?<=\S)\*(?![\w*])", r"\1", text)
    return re.sub(r"\s+", " ", re.sub(r"\x00(\d+)\x00", lambda m: code[int(m[1])], text)).strip()


def _flat(text: str, at: str = " ") -> str:
    """``text`` with ``at`` for each :data:`_BREAK`."""
    return re.sub(rf"\s*{_BREAK}\s*", at, text).strip()


# --- a point's fields ------------------------------------------------------------------------------------------------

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
    bare = re.split(r"\s*[,;/·|—–]\s*|\s+-\s+", text.strip())
    if all(re.fullmatch(rf"{_LEVEL}\??|[A-Z]\d{{1,2}}", x) for x in bare):   # « P2 / S », « P2 — S — D7 »: no reason
        text = ", ".join(bare)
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
    levels before its colon, else one that ends a sentence (:func:`_ending`)."""
    g = _GROUP.match(rest, re.match(r"[\s:,—–-]*", rest).end())
    got = _group(g.group(1) or g.group(2) or "", modules) if g else None
    if got:
        return got, rest[g.end():], ""
    bare = _BARE.match(rest)
    if bare:
        return _group(re.sub(r"[\s,/·]+", ",", bare.group(1)), modules), rest[bare.end():], ""
    return _ending(rest, modules)


def _ending(rest: str, modules: set[str] | None) -> tuple[_Fields, str, str]:
    """:func:`_fields` for the one group of a priority that ends a sentence where no other item nor pull request is
    named; any other is said, not taken."""
    groups = [(_group(g.group(1) or g.group(2) or "", modules), g) for g in _GROUP.finditer(rest)]
    groups = [(got, g) for got, g in groups if got.priority and not got.extra]
    if len(groups) == 1:
        got, g = groups[0]
        if re.match(rf"\s*(?:[.;:!{_BREAK}]|$)", rest[g.end():]) and not _ANOTHER.search(rest[:g.start()]):
            return got, rest[:g.start()].rstrip() + rest[g.end():], ""
    return _Fields(), rest, groups[0][1].group() if groups else ""


def _keep(p: Point, got: _Fields, body: str, modules: set[str] | None) -> None:
    """The point's fields: one value each, or none and why."""
    for name, rx in _SAID.items():
        values = getattr(got, name) + [(m.group(1), (m.group(2) or "").strip()) for m in rx.finditer(body)]
        levels = list(dict.fromkeys(v for v, _ in values))
        if len(levels) > 1:
            said = ", ".join(f"{v} ({why})" if why else v for v, why in values)
            p.said.append(f"two values for its {name}, none kept: {said}")
        elif levels and name == "module":
            _keep_module(p, levels[0], modules)
        elif levels:
            setattr(p, name, levels[0])
            setattr(p, f"{name}_reason", "; ".join(dict.fromkeys(why for _, why in values if why)))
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
    """(the first sentence, without its full stop; the rest): it ends at the point's first nested item or paragraph at
    the latest (:data:`_BREAK`). A sentence past :data:`TITLE_MAX` is cut at a clause, and the rest is then the whole
    body."""
    line = body.partition(_BREAK)[0]
    m = next((m for m in _STOP.finditer(line) if _stops(body, m)), None)
    end, stop = (m.start() if m.group() == "." else m.end(), m.end()) if m else (len(line), len(line))
    title, rest = body[:end].strip(" ,;:"), _flat(body[stop:])
    if len(title) > TITLE_MAX:
        cut = max(title.rfind(s, 80, TITLE_MAX) for s in ("; ", " : ", ": ", " — ", " – ", ", "))
        return title[:cut if cut > 0 else title.rfind(" ", 0, TITLE_MAX)].strip(" ,;:—–"), _flat(body)
    if len(re.findall(r"[^\W\d_]{2,}", re.sub(_GROUP, " ", title))) < 2:   # « (#12) »: no word on what it is
        return "", _flat(body)
    return title, rest


def _start(p: Point, words: str) -> str:
    """The ids the point's ``words`` start with, or the one that is misspelt, kept; what follows them."""
    rest, m = words, _HEAD.match(words)
    while m:
        p.ids.append(m.group(1) or m.group(2))
        rest = rest[m.end():]
        m = _AND.match(rest)
    odd = None if p.ids else _LIKE.match(words)
    if odd and (len(re.findall(r"[-_/]", odd.group(1))) > 1 or re.match(r"\s*[:(]", words[odd.end():])):
        p.odd, rest = odd.group(1), words[odd.end():]
    claim = p.ids and _CLAIM.match(rest)
    p.claim = claim.group(1) if claim else ""
    return rest


def _read(raw: str, ticked: bool, p: Point, modules: set[str] | None) -> Point:
    words = _clean(raw)
    p.text = _flat(words)
    if ticked or not re.search(r"\w", p.text) or _NOTHING.fullmatch(p.text):
        p.state = "handled"
        return p
    if leftovers._NOW.match(p.text):
        p.state, p.id = "now", "now"
        return p
    p.opens = words.partition(_BREAK)[0].rstrip().endswith(":")
    got, body, p.beside = _fields(_start(p, words), modules)
    more = p.ids and _AND.match(body)
    if more:
        p.ids.append(more.group(1))
    p.id = p.ids[0] if len(p.ids) == 1 else ""
    body = re.sub(rf"^[\s:,.;—–{_BREAK}-]+", "", body)
    p.title, p.detail = _sentence(body)
    p.detail = " ".join(filter(None, [f"({', '.join(got.extra)})" if got.extra else "", p.detail]))
    _keep(p, got, re.sub(rf"\s*{_BREAK}\s*(?:[-*+]\s+)?", ". ", body), modules)   # a nested « Size: M » is a sentence
    return p


def _points(layout: _Layout, modules: set[str] | None, note: str) -> list[Point]:
    out = []
    for section, line, raw, ticked, _rank in leftovers._points(layout.rows)[0]:
        above = section.removeprefix("Left: ")
        under = layout.under[line - 1]
        p = Point(line, under[-1] if under else above, under, above, note=note,
                  listed=bool(leftovers._BULLET.match(layout.rows[line - 1])))
        out.append(_read(raw, ticked, p, modules))
        if line in layout.intros and not (p.state or p.ids or p.given):
            p.state = "intro"   # what it introduces is read on its own
        p.said += ["its code block stays in the note"] if line in layout.coded else []
        p.said += ["its comment stays in the note"] if line in layout.commented else []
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


# --- the plan --------------------------------------------------------------------------------------------------------

@dataclass
class Plan:
    points: list[Point]
    index: itemtwins.Index
    unread: list[tuple[str, str]] = field(default_factory=list)   # (ref, what no point read holds)

    def of(self, *states: str) -> list[Point]:
        return [p for p in self.points if p.state in states]

    @property
    def left(self) -> bool:
        """Whether something still waits: a choice, a point to write otherwise or left on a closed node, something not
        read."""
        return bool(self.of("waits", "broken") or self.unread or any(_nowhere(p) for p in self.of("named")))


def _nowhere(p: Point) -> bool:
    """Whether a point about nodes that exist is left on closed ones only, and no prop that is set holds it."""
    return not p.claim and all(i.status in itemtwins.CLOSED for i in p.about)


def _tokens(text: str) -> list[str]:
    return list(dict.fromkeys(leftovers._TOKEN.findall(text)))


def _unknown(text: str, index: itemtwins.Index) -> list[str]:
    """The items' ids of ``text`` that no node holds."""
    return [t for t in _tokens(text) if re.fullmatch(ID, t) and not index.get(t)]


def _here(names: list[str], index: itemtwins.Index) -> list[itemtwins.Item]:
    """The nodes the names answer to, each once, but for those of a branch that is not merged."""
    return list(dict.fromkeys(i for i in map(index.get, names) if i and not i.pending))


def _about(p: Point, index: itemtwins.Index) -> list[itemtwins.Item]:
    """The nodes a point is about, when it files nothing: the ones it starts with, or names in a Left section."""
    if not p.ids:
        return [] if p.given or p.files or p.beside else _here(_tokens(p.text), index)
    found = _here(p.ids, index)
    if len(found) < len(p.ids):
        return []
    if len(found) > 1 or p.claim or not p.given or not p.title:
        return found
    alike = index.score(itemtwins.words(p.title), itemtwins.words(found[0].title)) >= itemtwins.CLOSE
    return found if alike else []


def _cannot(p: Point, index: itemtwins.Index) -> str:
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
    other = next((t for t in _unknown(p.text, index) if t not in p.ids and re.search(
        rf"{re.escape(t)}\s*[(\[]\s*{_LEVEL}\b", p.text)), "")
    if other:
        return f"proposes {other} too, with fields of its own: write one point each"
    return "" if p.title else "no sentence says what it is: nothing to title it with"


def _doubts(p: Point, index: itemtwins.Index) -> Iterator[str]:
    """Why a point that could be filed waits for a choice."""
    held = index.get(p.id)
    if held:
        yield (f"on a branch already: {held.shown()}" if held.pending else
               f"the id is taken by {held.shown()}: --take {p.key}=ANOTHER-ID, or the point is about that one")
    names = [] if p.ids else [i.shown() for i in map(index.get, _tokens(p.text)) if i] + [
        f"{t} (no node holds it)" for t in _unknown(p.text, index)]
    if names:
        yield f"it proposes no id and names {', '.join(names)}: a new item, or a word on that one?"
    if not p.ids and not p.priority:
        yield "no id at its start, no priority: an item, a step of the work, or a detail of what stands above?"
    elif not p.ids and p.opens:
        yield "its line ends with a colon: an item, or what introduces the list?"
    elif not p.given and not p.files:
        yield "no priority, no size: an item to file, or a word on one this checkout does not hold?"
    yield from _says(p)


def _says(p: Point) -> Iterator[str]:
    """What a point's words, or its headings', say against filing it."""
    if p.text.startswith(">"):
        yield "it is a quotation"
    for title in dict.fromkeys((p.above, *p.under, p.section)):
        if _HANDLED.search(title):
            yield f"its heading says it is handled (« {title} »), and no node here says so"
    if _SAID_DONE.search(_ONCE.sub("", p.text[len(p.id) if p.ids else 0:].lstrip(" :"))):
        yield "its own words say something is done or filed"
    if not p.ids and not p.given and _NO.search(p.title):
        yield "does it say that nothing is left?"


def _settled(p: Point, index: itemtwins.Index) -> bool:
    """Whether the point files nothing, its state then said: about nodes that exist, or not to be filed as written."""
    held = index.get(p.odd) if p.odd else None
    if held:   # another spelling of an id that exists
        p.ids, p.id, p.odd = [held.id], held.id, ""
    p.about = _about(p, index)
    if p.about:
        unset = [i.id for i in p.about if p.claim and i.props is not None and p.claim not in i.props]
        why = f"props.{p.claim} is not set on {unset[0]}" if unset else ""
    else:
        why = _cannot(p, index)
    if why or p.about:
        p.state, p.why = ("broken", [why]) if why else ("named", [])
    return bool(p.state)


def _judge(p: Point, index: itemtwins.Index) -> None:
    if _settled(p, index):
        return
    p.id, p.state = p.id or slug(p.title), "new"
    p.twins = index.near(p.title, p.id)
    for why in [*_doubts(p, index), *(f"{t.why} as {t.item.shown()}" for t in p.twins if t.why)]:
        _wait(p, why)


def _wait(p: Point, why: str) -> None:
    p.state = "waits"
    p.why.append(why)


def _pairs(found: list[Point], index: itemtwins.Index) -> Iterator[tuple[Point, Point, str]]:
    """(a point, another of the notes for the same item, why), both ways: the same id, or nearly the same words."""
    said = {id(p): itemtwins.words(p.title) for p in found}
    for a, b in combinations(found, 2):
        same = a.id == b.id
        if same or itemtwins.close_id(a.id, b.id) or index.score(said[id(a)], said[id(b)]) >= itemtwins.CLOSE:
            for p, o in ((a, b), (b, a)):
                yield p, o, (f"{o.ref} {'proposes the same id' if same else f'says nearly the same ({o.id})'}: --take "
                             "one, --skip the other")


def _point_at(ref: str, found: list[Point], what: str) -> tuple[Point, str | None]:
    """(the one point a choice names by the id the plan prints, the id it gives). A line, and a note's name, only tell
    two points of one id apart: a note changed since its plan gives no point, never another one."""
    m = _REF.fullmatch(ref)
    hits = [p for p in found if m and p.key == m["id"] and m["note"] in (None, p.note)
            and m["line"] in (None, str(p.line))]
    if len(hits) != 1:
        here = ", ".join(p.name for p in hits or found)
        raise FollowupError(f"--{what} {ref}: {'several points have' if hits else 'no point has'} that id there; as "
                            f"the plan prints them: {here or 'none'}")
    return hits[0], m["new"]


def _choices(refs: list[str], found: list[Point], what: str) -> dict[int, str]:
    """{id() of the point each ref names: the id it gives, ''}."""
    out = {}
    for ref in refs:
        p, nid = _point_at(ref, found, what)
        if id(p) in out:
            raise FollowupError(f"--{what} {ref}: that point is named twice")
        if what == "take" and nid is not None and not sameitem.ITEM.fullmatch(nid):
            raise FollowupError(f"--take {ref}: {nid!r} is no item id (wi-words-with-hyphens)")
        out[id(p)] = nid or ""
    return out


def _take(p: Point, nid: str, index: itemtwins.Index) -> None:
    """The explicit choice: a point that waits is filed, under ``nid`` when it gives one. Refused for an id that a node
    holds, here or on a branch, or that is one misspelt."""
    held = index.get(nid or p.id)
    if held and (nid or not held.pending):
        raise FollowupError(f"--take {p.name}: {held.shown()} has that id; give the new item its own (--take "
                            f"{p.key}=wi-...)")
    close = next((t for t in index.near("", nid) if t.why), None) if nid else None
    if close:
        raise FollowupError(f"--take {p.name}={nid}: {close.why} as {close.item.shown()}")
    p.id = nid or p.id
    p.state, p.said, p.why = "new", [*p.said, *(f"taken, though: {w}" for w in p.why)], []


def _taken(found: list[Point], taken: dict[int, str], waited: set[int], index: itemtwins.Index) -> None:
    """The points taken, made new. Refused for a point the plan does not show waiting (``waited``), and when two would
    then be written under one id, or one all but the same."""
    for p in (p for p in found if id(p) in taken):
        if id(p) not in waited:
            about = f"it is about {p.about[0].shown()}, a new item starts with its own id" if p.about else ""
            raise FollowupError(f"--take {p.name}: "
                                f"{about or '; '.join(p.why) or f'it is {p.state}, it waits for no choice'}")
        _take(p, taken[id(p)], index)
    for a, b in combinations([p for p in found if p.state == "new"], 2):
        given = taken.get(id(a)) or taken.get(id(b))
        if a.id == b.id or given and itemtwins.close_id(a.id, b.id):
            raise FollowupError(f"{a.ref} and {b.ref} would be written as {a.id} and {b.id}: give one another id "
                                "(--take ID=ANOTHER-ID) or --skip it")


def _choose(out: Plan, take: list[str], skip: list[str]) -> None:
    """The points skipped, the ones that wait for one another, then the points taken."""
    open_ = [p for p in out.points if p.state != "handled"]
    taken, skipped = _choices(take, open_, "take"), _choices(skip, open_, "skip")
    if set(taken) & set(skipped):
        raise FollowupError("a point is both taken and skipped")
    pairs = list(_pairs(out.of("new", "waits"), out.index))
    waited = {id(p) for p in out.of("waits")} | {id(p) for p, _, _ in pairs}   # as the plan without choices shows them
    for p in open_:
        p.state = "skipped" if id(p) in skipped else p.state
    for p, other, why in pairs:
        if "skipped" not in (p.state, other.state):
            _wait(p, why)
    _taken(out.points, taken, waited, out.index)


def plan(notes: list[tuple[str, str]], index: itemtwins.Index, modules: set[str] | None, take: list[str] = (),
         skip: list[str] = ()) -> Plan:
    """The notes' points (each ``(its name, its text)``), judged, the choices applied."""
    layouts = [(name, _Layout(text)) for name, text in notes]
    out = Plan([p for name, layout in layouts for p in _points(layout, modules, name)], index)
    for p in out.points:
        if not p.state:
            _judge(p, index)
    _choose(out, list(take), list(skip))
    out.unread = [u for name, layout in layouts for u in _unread(name, layout, out.points, index)]
    return out


def _unread(name: str, layout: _Layout, found: list[Point], index: itemtwins.Index) -> Iterator[tuple[str, str]]:
    """What the note says that no point holds: :func:`_lost`'s lines, a heading with nothing under it, a block nothing
    closes."""
    yield from ((f"{name}:{n}", what) for n, what in _lost(layout, [p for p in found if p.note == name], found, index))
    for n, title in layout.hollow:
        yield f"{name}:{n}", f"« {title} »: a heading with nothing under it (« none » says there is nothing)"
    if layout.unclosed:
        yield (f"{name}:{layout.unclosed}", "the code block or comment that starts there is never closed: what follows "
                                            "is not read")


def _lost(layout: _Layout, mine: list[Point], found: list[Point], index: itemtwins.Index) -> Iterator[tuple[int, str]]:
    """(line, what it says) of an item's id no node holds and no point starts with, of a line of a left section that no
    point holds, and of a line outside them that reads like a point (:func:`_states`)."""
    own = {i for p in found for i in (*p.ids, p.id)}
    pending = "\n".join(p.text for p in found if p.state not in ("new", "named"))
    holders = _holders(layout, mine)
    for n, line in layout.plain:
        text = _clean(re.sub(r"^\s*(?:#+|[-*+•◦▪‣]|\d+[.)])\s+(?:\[[ xX]\]\s+)?", "", line))
        lost = [t for t in _unknown(text, index) if t not in own and t not in pending]
        own.update(lost)
        yield from ((n, f"{t}: no node holds it, and no point starts with it") for t in lost)
        if lost or n in layout.heads or not re.search(r"\w", text):
            continue
        if not (_holds(holders.get(n), n, line, text) if n in layout.inside else not _states(text, index)):
            yield n, f"« {text} »: no point holds this line"


def _holders(layout: _Layout, mine: list[Point]) -> dict[int, Point]:
    """The point each line of the left sections belongs to: the last one that starts at it or above, since the last
    heading."""
    starts, out, holder = {p.line: p for p in mine}, {}, None
    for n in range(1, len(layout.rows) + 1):
        holder = None if n in layout.heads or n not in layout.inside else starts.get(n, holder)
        if holder:
            out[n] = holder
    return out


def _holds(p: Point | None, n: int, line: str, text: str) -> bool:
    """Whether the point ``p`` shows the words of the note's line ``n``: a handled one shows none, so that an open item
    nested in it is not held."""
    if p is None or p.state == "handled" and n != p.line and _NESTED.match(line) and not _TICKED.match(line):
        return False
    return _words(text) in _words(p.text)


def _words(text: str) -> str:
    """``text`` without the marks that a line alone and a whole point do not clean alike."""
    return " ".join(re.sub(r"[`*~_]", "", text).split())


def _states(text: str, index: itemtwins.Index) -> bool:
    """Whether a line outside the left sections reads like a point: a priority of its own, « Left: » and its text, or a
    sentence that starts like a section's name and ends with a colon."""
    return _left_line(text) or text.endswith(":") and _is_left(text) or _fielded(text) and not any(
        map(index.get, _tokens(text)))


def _marked(text: str) -> bool:
    """Whether a nested item gives a priority: in a group, or bare before its colon (« P0, M: a run is lost »)."""
    text = re.sub(r"^\[[ xX]\]\s+", "", text)
    return _fielded(text) or bool(_BARE.match(_HEAD.sub("", text, count=1)))


def _fielded(text: str) -> bool:
    return any(got.priority and not got.extra for got in (
        _group(g.group(1) or g.group(2) or "", None) for g in _GROUP.finditer(text)))


def _left_line(text: str) -> bool:
    """« Left: the legend is cut » on one line; not « Left: wi-a, now (1) », the line a report starts with."""
    title, colon, rest = text.partition(":")
    ids = "|".join(leftovers.ID_PREFIXES)
    rest = re.sub(rf"\b(?:{ids})-[\w-]+(?: props\.\w+)?(?:\s*\([^)]*\))?|\bnow\b\s*(?:\([^)]*\))?(?::.*)?|^\W*none\W*$|"
                  r"\[\d+ unresolved\]", " ", rest)
    return bool(colon) and len(title) < 40 and _is_left(title) and len(re.findall(r"[^\W\d_]{2,}", rest)) > 1


# --- what is written -------------------------------------------------------------------------------------------------

def lot_of(note: str) -> str:
    """The lot a note's name gives: ``lot-bench-2026-12-24.md`` is lot-bench's."""
    stem = Path(note).stem
    return re.sub(r"[-_.]?\d{4}-\d{2}-\d{2}[-_.]?", "-", stem).strip("-_.") or stem


def props(p: Point, pr: str = "") -> dict:
    """The item's props: what the point says, then where it comes from."""
    who = lot_of(p.note)
    origin = f"{who}'s report ({Path(p.note).name}:{p.line})" + (f", left by {pr}" if pr else "")
    own = {"module": p.module, "origin": origin, "detail": p.detail}
    if p.priority:
        own.update(priority_proposed=p.priority, priority_proposed_by=who, priority_proposed_reason=p.priority_reason)
    if p.size:
        own.update(size=p.size, size_reason=p.size_reason or NO_REASON)
    return {k: v for k, v in own.items() if v}


def _words_lines(p: Point) -> list[str]:
    """A point that files nothing (about a node, to handle now, an introduction): all its own words, then the nodes."""
    out = [f"{p.state:<7} {p.name}", f"          {p.text}", *(f"          {x}" for x in _where(p))]
    out += [f"          about: {i.shown()[:150]}" for i in p.about]
    return out + (["          closed: this point is left nowhere (--skip it, or start it with an id of its own)"]
                  if p.about and _nowhere(p) else [])


def _given(p: Point) -> str:
    """The fields the point gives, each with its reason."""
    fields = [(f"{p.priority}?" if p.priority else "", p.priority_reason), (p.size, p.size_reason), (p.module, "")]
    said = "; ".join(f"{v}: {why}" if why else v for v, why in fields if v)
    return f"  ({said})" if said else ""


def _point_lines(p: Point) -> list[str]:
    """A point to write, that waits or that cannot be filed: its item with all its words, what it does not give, why,
    what is close."""
    head = f"{p.state:<7} {p.name}{_given(p)}"
    if p.state == "broken":
        return [head, *(f"          {x}" for x in [p.text, *_where(p), *p.said, *p.why])]
    more = [f"detail: {p.detail}"] if p.detail else []
    more += [f"not given: {', '.join(p.missing())}"] if p.missing() else []
    more += p.said + [f"waits: {w}" for w in p.why]
    more += [f"closest: {t.item.shown()[:150]} ({t.score:.2f})" for t in p.twins if not t.why]
    return [head, *(f"          {x}" for x in [p.title, *_where(p), *more])]


def _where(p: Point) -> list[str]:
    """The headings the point stands under, but for a section's bare name and the point's own words."""
    names = [h for h in dict.fromkeys((p.above, *p.under)) if not _is_name(h) and h not in p.text]
    return [f"under {' '.join(f'« {h} »' for h in names)}"] if names else []


def lines(pl: Plan, write: bool) -> list[str]:
    """The plan as text: each point with its item, what it does not give, what is close to it."""
    if not pl.points and not pl.unread:
        return [*(f"note: {n}" for n in pl.index.notes),
                "no point left: no Left, Not done, Follow-up or For whoever continues section"]
    out = _listing(pl)
    n = {s: len(pl.of(s)) for s in ("new", "waits", "broken", "named", "now", "handled", "skipped")}
    out.append(f"{n['new']} to write, {n['waits']} waiting for a choice (--take ID[=ANOTHER-ID] or --skip ID), "
               f"{n['broken']} to write otherwise in the note, {n['named']} about a node that exists, {n['now']} to "
               f"handle now, {n['handled'] + n['skipped']} handled or skipped")
    if n["new"] and not write:
        out.append("nothing written: --write writes them, each priority as a proposal")
    return out


def _listing(pl: Plan) -> list[str]:
    """Every point but the handled and the skipped ones, then what no point holds."""
    out = [f"note: {n}" for n in pl.index.notes]
    for state in ("new", "waits", "broken"):
        out += [x for p in pl.of(state) for x in _point_lines(p)]
    for state in ("named", "now", "intro"):
        out += [x for p in pl.of(state) for x in _words_lines(p)]
    for p in pl.of("handled"):   # a heading is shown even when all under it is ticked
        out += [f"handled {p.ref}  {x}" for x in _where(p) if not any(x in y for y in out)]
    return out + [f"unread  {ref}  {what}" for ref, what in pl.unread]
