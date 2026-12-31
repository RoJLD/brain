"""A lot's leftovers (wi-brain-lot-leftovers-harvest): what a session's note leaves to whoever continues, each point
named by a node of the graph, never left only in prose.

A lot (a session a coordinator started) ends its shared note with a ``## Left`` section (the close-item and
hand-over procedures), in the format ``leftovers/v1`` (:data:`FORMAT`)::

  ## Left
  - wi-lab-export-csv: the CSV export, not started
  - wi-lab-ui-page props.external_blocker: waits on the owner's install
  - les-lab-merge-renumber: the ADR number taken twice at merge
  - now: tell the coordinator the staging folder was renamed
  - [x] now: done by the coordinator before the archive

or the single line ``none``. Each point names one or more existing nodes (an item ``wi-...``, a DDR ``ddr-...``, a
lesson ``les-...``, any node of a registered project's stores), optionally a prop the point says is set on it
(``<id> props.<key>``), or is ``now``: the coordinator handles it before archiving, then ticks it (``[x]``). The
report's first line is :func:`line` (``brain leftovers line NOTE``): the ids fit in the 400 characters a coordinator
is relayed.

**The check** (:func:`check`, ``brain leftovers check``) reads every section a note leaves to whoever continues
(:data:`SECTIONS`: ``Left``, ``Not done``, ``Follow-up``, ``For whoever continues``...), whatever its format, and
gives each point a status:

- ``resolved``: it names at least one node that exists and no id-shaped word (:data:`ID_PREFIXES`) that does not, and
  each ``props.<key>`` it claims is set on its node;
- ``now``: a ``now`` point not ticked yet (``done``: ticked);
- ``unresolved``: anything else, with why: no node named, an unknown id, a prop not set.

What exists is read from the bytes of the stores' node files (:func:`known_ids`), never through the graph's loader:
the archive gate (brain.guards, ``guards.archive_leftovers``) runs it inside the hook's deadline. A note a session
wrote is found in its transcript (:func:`notes_of_session`): the files its Write calls created under a
``side-session-notes`` folder or ``<BRAIN_HOME>/handover``. The standard library and brain only.
"""

from __future__ import annotations

import json
import mmap
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

FORMAT = "leftovers/v1"   # the Left section's format and this check's JSON (brain.contracts: leftovers)
V = 1
# The headings whose points are left to whoever continues: a heading (## to ######) whose title starts with one of
# them, any case, before a word boundary ("Left / how to resume", "Left (stopped at 80 %)", "Follow-ups done" too).
SECTIONS = ("left", "leftovers", "not done", "follow-up", "follow-ups", "follow up", "follow ups", "followup",
            "for whoever continues", "findings for whoever continues")
# An id-shaped word that names no node is an error only with one of these prefixes: other hyphenated words
# (read-only, one-way) are prose.
ID_PREFIXES = ("wi", "ddr", "les", "adr", "feat", "spec", "ms", "wave", "era")
KINDS = ("resolved", "now", "done", "none", "unresolved")
NOTE_DIRS = ("side-session-notes",)   # a folder name that holds the desktop app's shared notes
WRITE_TOOLS = ("Write",)   # the tool calls that create a note (an Edit changes another's: not its own)
REPORT_KEYS = ("v", "format", "unresolved", "now", "errors", "ok", "notes")   # brain leftovers check --json
POINT_KEYS = ("section", "line", "text", "kind", "ids", "unknown", "props", "why", "shape")   # each point of a note
_WRITE_MARKS = tuple(f'"name":"{t}"'.encode() for t in WRITE_TOOLS) + tuple(
    f'"name": "{t}"'.encode() for t in WRITE_TOOLS)   # compact JSON (Claude Code's), or spaced
MAX_NOTE_BYTES = 2 * 1024 * 1024   # a note past this is not read (reported, never parsed)

_HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t#]*$")
_BULLET = re.compile(r"^ ?(?:[-*+]|\d{1,3}[.)])[ \t]+(.*)$")   # a top-level item: its bullet at the margin
_FENCE = re.compile(r"^ {0,3}(```|~~~)")
_CHECK = re.compile(r"^\[( |x|X)\][ \t]+")
_TOKEN = re.compile(r"(?<![\w/.\\-])((?=[a-z0-9_.]*-)[a-z][a-z0-9]*(?:[-_.][a-z0-9]+)+)(?![\w/\\-])")
_PROP = re.compile(r"(?<![\w-])([a-z][a-z0-9]*(?:-[a-z0-9]+)+)[ \t]+`?props\.([A-Za-z_][\w]*)")
# a pull request as a point names it: owner/repo#N, or its address on GitHub (read before a link's target is dropped)
_PR = re.compile(r"(?<![\w./-])([A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9_.-]+)#(\d+)\b|"
                 r"https://github\.com/([A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9_.-]+)/pull/(\d+)\b")
# with what GitHub's address may add to it, and nothing else that is glued to it
_PR_END = re.compile(_PR.pattern + r"(?:/(?:files|commits|checks)\b)?(?:#(?:issuecomment-|discussion_r|"
                                   r"pullrequestreview-)\d+)?")
# the words that only say where a pull request stands, in English and in French: any other word is something left, a
# review first of all, which a merge does not make, and « PR » itself but before a name: a second one, not named
_PR_WORDS = frozenset("""draft open opened ready merge merges merged merging close closed to be is are its it the for of
    on and or wait waits waiting awaits pending not yet still ouvert ouverte ouvertes à fusionner fusionné fusionnée
    fusionnées fermé fermée attend attendent attente en le les sa son et ou est sont de du pas encore""".split())
_PR_SAID = re.compile(r"(?:\b(?:prs?|pull requests?)\b[\s:*`\[(]*)?\0")   # a name, and « PR » before it
_PR_TITLE = re.compile(r"\W*(?:open |draft )?(?:prs?|pull requests?)\W*")   # a sub-heading that says no more
_TO_OPEN = re.compile(r"\bto (?:re)?open\b")
_LANGUAGE = re.compile(r"[\w+#.-]*")   # all a fence's opening line may say
_NOW = re.compile(r"^now\b[ \t]*(?:[:—–-]|$|\()", re.IGNORECASE)
_NONE = re.compile(r"^none\.?$", re.IGNORECASE)
# a node's id in a store's YAML: block (``- id: x``, ``  id: x``) or flow (``{id: x, ...}``), quoted or not
_ID_LINE = re.compile(rb"(?:^|[{,])[ \t]*(?:-[ \t]+)?id:[ \t]*[\"']?([A-Za-z0-9_.:-]+)", re.MULTILINE)
_NODE_START = re.compile(rb"^-[ \t]", re.MULTILINE)
_PROPS = re.compile(rb"(?:^[ \t]+|[{,][ \t]*)props[ \t]*:", re.MULTILINE)
_OWN_FILE = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9._]+)+$")   # nodes/<id>.yaml: a node in a file of its own


class LeftoversError(Exception):
    """A note or a session that cannot be read."""


@dataclass
class Point:
    section: str      # the heading it sits under
    line: int         # its first line in the note, 1-based
    text: str         # its text, its first line and continuation lines joined, at most 300 characters
    kind: str = "unresolved"   # one of KINDS
    ids: list[str] = field(default_factory=list)       # the existing nodes it names
    unknown: list[str] = field(default_factory=list)   # the id-shaped words of ID_PREFIXES that name no node
    props: list[str] = field(default_factory=list)     # the "<id> props.<key>" it claims, each found set
    why: str = ""     # why it is unresolved
    shape: str = ""   # a Left point not in the v1 shape (its id, now or none first): advice, never an error
    # the pull requests it names, (repo, number) each once; no annotation, so no field: leftovers/v1's JSON is unchanged
    prs = ()
    only_prs = False   # it says nothing beside them but where they stand, nor does its section around it


@dataclass
class Note:
    path: str
    points: list[Point] = field(default_factory=list)
    sections: list[str] = field(default_factory=list)
    error: str = ""
    # its left sections that say something and hold no point (a fenced block, their own heading); no annotation, so no
    # field: leftovers/v1's JSON is unchanged
    unsaid = ()

    def count(self, kind: str) -> int:
        return sum(1 for p in self.points if p.kind == kind)


# --- what exists ----------------------------------------------------------------------------------------------

class Known:
    """The ids of the nodes of some stores, read once from their files' bytes, and each one's text (its prop
    claims). A node in a file of its own (``nodes/<id>.yaml``, brain graph split's layout) is known by its file's name,
    read only when a prop of it is asked: a store of thousands of item files stays inside the hook's deadline."""

    def __init__(self, stores=None, ids=None):
        self._blobs: list[bytes] = []
        self._own: dict[str, Path] = {}   # an id -> its own file, not read yet
        self.ids: set[str] = set(ids or ())
        for store in stores or ():
            self._read(Path(store))

    def _read(self, store: Path) -> None:
        nodes = store / "nodes"
        if not nodes.is_dir():
            return
        for f in sorted(nodes.rglob("*.yaml")):
            if _OWN_FILE.match(f.stem) and f.stem.split("-", 1)[0] in ID_PREFIXES:
                self._own.setdefault(f.stem, f)
                self.ids.add(f.stem)
                continue
            try:
                blob = f.read_bytes()
            except OSError:
                continue
            self._blobs.append(blob)
            self.ids.update(m.decode("utf-8", "replace") for m in _ID_LINE.findall(blob))

    def __contains__(self, nid: str) -> bool:
        return nid in self.ids

    def has_prop(self, nid: str, key: str) -> bool:
        """``key:`` is set in ``nid``'s own text: its node, from its id's line to the next node of the file (a
        flow-style node is one line)."""
        id_rx = re.compile(rb"(?:^|[{,])[ \t]*(?:-[ \t]+)?id:[ \t]*[\"']?" + re.escape(nid.encode()) + rb"[\"']?[ \t\r]*"
                           rb"(?:[,}]|$)", re.MULTILINE)
        # the key under the node's props: an indented line (block) or a key of its flow mapping, never a value's words
        key_rx = re.compile(rb"(?:^[ \t]+|[{,][ \t]*)" + re.escape(key.encode()) + rb"[ \t]*:", re.MULTILINE)
        blobs = self._blobs
        if nid in self._own:
            try:
                blobs = [self._own[nid].read_bytes(), *blobs]
            except OSError:
                pass
        for blob in blobs:
            m = id_rx.search(blob)
            if not m:
                continue
            start = blob.rfind(b"\n", 0, m.start()) + 1
            nxt = _NODE_START.search(blob, m.end())
            text = blob[start:nxt.start() if nxt else len(blob)]
            props = _PROPS.search(text)   # only what follows the node's props key
            if props and key_rx.search(text, props.end()):
                return True
        return False


def known_ids(roots: list[Path] | None = None) -> Known:
    """What exists: the nodes of every registered project's stores (``projects.yaml``), or of ``roots``' (each a
    store folder, one that holds ``nodes/``, or a repo with ``notes/graph``). Bytes only, no YAML loader."""
    if roots is not None:
        stores = [r if (r / "nodes").is_dir() else r / "notes" / "graph" for r in roots]
        return Known(stores)
    from . import projects
    stores, seen = [], set()
    for p in projects.load().values():
        for s in projects.stores_of(p):
            key = os.path.normcase(str(Path(s).resolve()))
            if key not in seen:
                seen.add(key)
                stores.append(Path(s))
    return Known(stores)


# --- the note -------------------------------------------------------------------------------------------------

def is_left_heading(title: str) -> bool:
    t = re.sub(r"[*_`]", "", title).strip().lower()
    return any(re.match(re.escape(s) + r"(?![a-z])", t) for s in SECTIONS)


def _past_its_name(title: str) -> str:
    """What a left section's heading says past the words that make it one (:data:`SECTIONS`)."""
    t = re.sub(r"[*_`]", "", title).strip().lower()
    return t[max((len(s) for s in SECTIONS if t.startswith(s)), default=0):]


def _points(lines: list[str]) -> tuple[list[tuple[str, int, str, bool, int]], list[tuple[str, list[str]]]]:
    """((section, line, text, ticked, its section's rank) of every point of the note's left sections: each top-level
    list item (its bullet at the margin) with its continuation and nested lines, or each paragraph outside a list; a
    fenced block is skipped; a sub-heading starts a new point of the same section; (its title, what it says outside its
    points: its heading past the words of :data:`SECTIONS`, its sub-headings, its fenced blocks) of each section)."""
    out: list[tuple[str, int, str, bool, int]] = []
    section, level, fence, blank = "", 0, "", False
    said: list[tuple[str, list[str]]] = []
    beside: list[str] = []
    cur: dict | None = None

    def flush():
        nonlocal cur
        if cur is not None:
            out.append((section, cur["line"], " ".join(x.strip() for x in cur["parts"] if x.strip()), cur["ticked"],
                        len(said) - 1))
        cur = None

    for i, raw in enumerate(lines, 1):
        line = raw.rstrip("\r\n")
        f = _FENCE.match(line)
        if fence:
            if f and f.group(1) == fence:
                fence = ""
                beside.append(line[f.end():].strip("`~ "))   # not a fence's end, by Markdown's rule, when it says more
            else:
                beside.append(line)
            continue
        if f:
            fence, rest = f.group(1), line[f.end():].strip()
            beside.append("" if _LANGUAGE.fullmatch(rest) else rest)
            continue
        h = _HEADING.match(line)
        if h:
            flush()
            n = len(h.group(1))
            if section and n > level:   # a sub-heading inside a left section: the same section goes on
                beside.append(h.group(2))
                continue
            section, level = (h.group(2).strip(), n) if is_left_heading(h.group(2)) else ("", 0)
            beside = [_past_its_name(section)]
            if section:
                said.append((section, beside))
            continue
        if not section:
            continue
        if not line.strip():
            blank = True
            if cur is not None and not cur["list"]:   # a paragraph ends at a blank line; a list item goes on
                flush()
            continue
        b = _BULLET.match(line)
        if b:
            flush()
            body = b.group(1)
            c = _CHECK.match(body)
            cur = {"line": i, "parts": [body[c.end():] if c else body], "ticked": bool(c and c.group(1) in "xX"),
                   "list": True}
        elif cur is not None and (not blank or line[:1] in " \t"):
            cur["parts"].append(line)
        else:
            flush()
            cur = {"line": i, "parts": [line], "ticked": False, "list": False}
        blank = False
    flush()
    return out, said


def _clean(text: str) -> str:
    """The point's words: backticks, bold and links' targets taken out."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    return re.sub(r"[*`]", "", text).strip()


def _only_prs(text: str) -> bool:
    """Whether ``text`` says nothing but pull requests, each named, and where they stand (:data:`_PR_WORDS`)."""
    said = _PR_SAID.sub(" ", _PR_END.sub("\0", text).lower())
    return not _TO_OPEN.search(said) and all(w in _PR_WORDS for w in re.findall(r"[^\W_]+|#", said))


def _named(text: str) -> set[tuple[str, str]]:
    """The pull requests ``text`` names, (repo, number) each."""
    return {(a or c, b or d) for a, b, c, d in _PR.findall(text)}


def classify(section: str, line: int, text: str, ticked: bool, known: Known, beside=()) -> Point:
    words = _clean(text)
    p = Point(section, line, words[:300])
    p.prs = tuple(sorted(_named(text)))
    p.only_prs = bool(p.prs) and _only_prs(text) and all(_PR_TITLE.fullmatch(x.lower()) or _only_prs(x) for x in beside)
    if p.only_prs:   # those named beside it wait too
        p.prs = tuple(sorted(_named(text).union(*map(_named, beside))))
    head = words.lstrip("~ ").strip()
    if _NONE.match(head):
        p.kind = "none"
        return p
    if _NOW.match(head):
        p.kind = "done" if ticked else "now"
        return p
    tokens = list(dict.fromkeys(t for t in _TOKEN.findall(words.replace("\\", "/"))))
    p.ids = [t for t in tokens if t in known]
    # an unknown id: one of ID_PREFIXES and three parts at least, as every id has (spec-driven, wave-based are prose)
    p.unknown = [t for t in tokens if t not in known and t.split("-", 1)[0] in ID_PREFIXES and t.count("-") >= 2]
    missing = []
    for nid, key in dict.fromkeys(_PROP.findall(words)):
        if nid in known and known.has_prop(nid, key):
            p.props.append(f"{nid} props.{key}")
        elif nid in known:
            missing.append(f"props.{key} is not set on {nid}")
    why = []
    if p.unknown:
        why.append(f"names no existing node: {', '.join(p.unknown[:5])}")
    if missing:
        why.extend(missing)
    if not p.ids and not p.unknown:
        why.append("names no item (an id of the graph, now or none)")
    p.why = "; ".join(why)
    p.kind = "unresolved" if why else "resolved"
    if section.strip().lower().startswith("left") and p.kind == "resolved" and not any(
            head.startswith(i) for i in p.ids):
        p.shape = "a Left point starts with its id (leftovers/v1)"
    return p


def names_only_prs(p: Point) -> bool:
    """Whether an unresolved point is about pull requests alone: no word beside them but where they stand
    (:data:`_PR_WORDS`), so no node, known or not, nor in the note's left sections outside their points (a sub-heading,
    a fenced block). Once each is merged or closed nothing is left of it (the archive gate, brain.guards.leftovers_of,
    asks GitHub)."""
    return p.kind == "unresolved" and p.only_prs


def parse(text: str, known: Known, path: str = "") -> Note:
    lines = text.splitlines()
    note = Note(path)
    points, said = _points(lines)
    beside = [x for _, xs in said for x in xs]
    for section, line, words, ticked, _ in points:
        if section not in note.sections:
            note.sections.append(section)
        note.points.append(classify(section, line, words, ticked, known, beside))
    held = {k for *_, k in points}
    note.unsaid = tuple(title for k, (title, xs) in enumerate(said) if k not in held and any(
        re.search(r"\w", x) and not _NONE.match(x.strip(" :—–-(")) for x in xs))
    return note


def read(path: Path, known: Known) -> Note:
    try:
        if path.stat().st_size > MAX_NOTE_BYTES:
            return Note(str(path), error=f"over {MAX_NOTE_BYTES // 1024 // 1024} MiB: not read")
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return Note(str(path), error=f"cannot be read ({type(exc).__name__})")
    return parse(text, known, str(path))


def check(paths: list[Path], known: Known | None = None) -> list[Note]:
    """Each note of ``paths`` (a folder: its ``*.md``, not recursive), checked against ``known`` (default: every
    registered project's stores)."""
    known = known if known is not None else known_ids()
    files: list[Path] = []
    for p in paths:
        files += sorted(p.glob("*.md")) if p.is_dir() else [p]
    return [read(f, known) for f in dict.fromkeys(files)]


def line(note: Note) -> str:
    """The first line of a lot's report: its Left points' ids (a prop claimed with its key), its now points' count,
    or none; the unresolved count when there is one."""
    left = [p for p in note.points if p.section.strip().lower().startswith("left")] or note.points
    named = []
    for p in left:
        if p.kind == "resolved":
            named += p.props or p.ids
    named = list(dict.fromkeys(named))
    now = sum(1 for p in left if p.kind == "now")
    bad = note.count("unresolved")
    parts = named + ([f"now ({now})"] if now else [])
    out = "Left: " + (", ".join(parts) if parts else "none")
    return out + (f" [{bad} unresolved]" if bad else "")


_STOP = frozenset("the and for not its with from after before into once then this that was were are has have".split())


def draft(note: Note) -> list[str]:
    """For review, never run: a ``brain item add`` per unresolved point, its id and title to edit, then the id
    appended to the point."""
    stem = re.sub(r"[^a-z0-9]+", "-", Path(note.path).stem.lower()).strip("-") or "note"
    out = []
    for p in note.points:
        if p.kind != "unresolved" or p.unknown:
            continue
        words = [w for w in re.findall(r"[a-z0-9]+", p.text.lower()) if len(w) > 2 and w not in _STOP][:4]
        slug = "-".join(words)[:40].strip("-") or "point"
        title = p.text[:100].replace('"', "'")
        out.append(f'brain item add wi-{stem}-{slug} --title "{title}"   # {Path(note.path).name}:{p.line}')
    return out


def report(notes: list[Note], now_open: bool = False) -> dict:
    """The JSON document of a check (``leftovers/v1``): every note's points, the totals and ``ok`` (nothing
    unresolved, nor a now point open when ``now_open`` counts them: the archive gate's)."""
    unresolved = sum(n.count("unresolved") for n in notes)
    now = sum(n.count("now") for n in notes)
    errors = [n.path for n in notes if n.error]
    return {"v": V, "format": FORMAT, "unresolved": unresolved, "now": now, "errors": errors,
            "ok": not unresolved and not errors and not (now_open and now),
            "notes": [{"path": n.path, "sections": n.sections, "error": n.error,
                       "points": [asdict(p) for p in n.points]} for n in notes]}


def text_lines(notes: list[Note], now_open: bool = False) -> list[str]:
    out = []
    for n in notes:
        if n.error:
            out.append(f"{n.path}: {n.error}")
            continue
        if not n.points:
            out.append(f"{n.path}: no Left, Not done, Follow-up or For whoever continues section")
            continue
        out.append(f"{n.path}: {len(n.points)} point(s), {n.count('resolved')} resolved, {n.count('unresolved')} "
                   f"unresolved, {n.count('now')} now to handle")
        for p in n.points:
            if p.kind == "unresolved":
                out.append(f"  unresolved  line {p.line} ({p.section}): {p.text[:140]} -- {p.why}")
            elif p.kind == "now":
                out.append(f"  now{'*' if now_open else ' '}        line {p.line} ({p.section}): {p.text[:140]}")
            elif p.shape:
                out.append(f"  shape       line {p.line}: {p.shape}")
    return out


def summary(notes: list[Note], now_open: bool = False, limit: int = 5) -> str:
    """One line for a refusal: the unresolved points (and the open now points when they count), the first
    ``limit`` named by their note's name and line."""
    items = [(n, p) for n in notes for p in n.points if p.kind == "unresolved" or (now_open and p.kind == "now")]
    items += [(n, None) for n in notes if n.error]
    shown = []
    for n, p in items[:limit]:
        name = Path(n.path).name
        shown.append(f"{name}: {n.error}" if p is None else
                     f"{name}:{p.line} « {p.text[:80]} » ({p.why or 'a now point not ticked [x]'})")
    more = f" and {len(items) - limit} more" if len(items) > limit else ""
    return "; ".join(shown) + more


# --- a session's notes ------------------------------------------------------------------------------------------

def _note_path(path: str) -> bool:
    parts = [x.lower() for x in re.split(r"[\\/]+", path)]
    if not parts or not parts[-1].endswith(".md"):
        return False
    if any(d in parts for d in NOTE_DIRS):
        return True
    try:
        from . import paths
        home = os.path.normcase(str(paths.brain_home() / "handover"))
        return os.path.normcase(os.path.dirname(os.path.abspath(path))) == home
    except Exception:  # noqa: BLE001 - no BRAIN_HOME: the app's notes alone
        return False


def notes_in_transcript(transcript: Path, strict: bool = False) -> list[Path]:
    """The notes a transcript's Write calls created (:data:`NOTE_DIRS`, ``<BRAIN_HOME>/handover``), each once, that
    still exist. Only the lines that name a notes folder are parsed (mmap: a long transcript is not read as text).
    A transcript that cannot be read gives none (``strict``: its error)."""
    found: list[str] = []
    marks = [d.encode() for d in NOTE_DIRS] + [b"handover"]
    try:
        with open(transcript, "rb") as fh:
            size = os.fstat(fh.fileno()).st_size
            if not size:
                return []
            with mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                starts = set()
                for mark in marks:
                    pos = mm.find(mark)
                    while pos != -1:
                        s = mm.rfind(b"\n", 0, pos) + 1
                        starts.add(s)
                        e = mm.find(b"\n", pos)
                        pos = mm.find(mark, (e if e != -1 else size))
                for s in sorted(starts):
                    e = mm.find(b"\n", s)
                    e = e if e != -1 else size
                    if any(mm.find(w, s, e) != -1 for w in _WRITE_MARKS):   # parsed only when a Write call is there
                        found += _written(mm[s:e])
    except (OSError, ValueError):
        if strict:
            raise
        return []
    out = []
    for f in dict.fromkeys(found):
        p = Path(f)
        if _note_path(f) and p.is_file():
            out.append(p)
    return out


def _written(raw: bytes) -> list[str]:
    """The file paths a transcript line's Write calls name."""
    try:
        rec = json.loads(raw)
    except ValueError:
        return []
    msg = rec.get("message") if isinstance(rec, dict) else None
    content = msg.get("content") if isinstance(msg, dict) else None
    out = []
    for b in content if isinstance(content, list) else []:
        if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") in WRITE_TOOLS:
            fp = (b.get("input") or {}).get("file_path") if isinstance(b.get("input"), dict) else None
            if isinstance(fp, str) and fp:
                out.append(fp)
    return out


def notes_of_session(host_id: str, strict: bool = False) -> list[Path]:
    """The notes the desktop app's session ``host_id`` wrote (its transcript, found through its app file); [] when
    none or when its transcript is not on this machine."""
    from . import asks
    _, f = asks.of_host(host_id)
    return notes_in_transcript(f, strict) if f is not None else []


def group_folder(coordinator: str) -> Path | None:
    """The shared notes folder of the session group ``coordinator`` started (the desktop app's), when it exists."""
    from . import brief
    found = brief.notes_folder(coordinator)
    return Path(found) if found else None
