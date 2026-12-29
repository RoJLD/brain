"""A shift's data and its sheet say the same thing (docs/shift.md).

A **shift** is a planned series of gestures a person plays from a sheet, block by block. The sheet is prose; a planner
needs a few lines of data beside it: how long, which hours are forbidden, what it touches, where one may stop
(``schemas/shift.schema.json``). They live in one of two places:

- **the sheet's own YAML front matter** (a ``.md`` file): one hash freezes the prose and the data together;
- **a file beside it** (``.yaml`` or ``.yml``), for a sheet already frozen, which is never changed: ``sheet`` names it
  and its SHA-256.

:func:`check` reads one such file and refuses what would let the two drift apart: a step with no heading in the sheet,
a block of the sheet that is neither a step nor named in ``outside``, a hash that is not the file's. A **block** is a
heading that starts with ``block_word`` (``## Block 2: read the bucket``); a line in a code fence is no heading. A step
finds its heading by its id, the slug of the heading's word and label (``block-2``), or by ``heading``, the start of
any heading of the sheet; it must find exactly one.

It reads files and prints: it plays nothing, plans nothing, and « they agree » says nothing of whether the shift may
start. A condition with any key but ``probe``, ``arg`` and ``human`` is refused in every mode: the data can name no
command.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from . import graph, schema

KIND = "shift"                    # brain.schema's kind
BLOCK_WORD = "Block"
DATA_SUFFIXES = (".yaml", ".yml")
CONDITION_KEYS = {"probe", "arg", "human"}
_EOL = re.compile(r"\r\n|\r|\n")
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)$")
_HEADING = re.compile(r" {0,3}#{1,6}[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$")
_LABEL_END = re.compile(r"\s*(?::|\(|\s[—–-]\s|$)")   # what closes a block's label: a colon, a bracket, a spaced dash


class SheetError(Exception):
    """The file cannot be read as a shift's data at all."""


@dataclass
class Report:
    """What :func:`check` found in one file: ``errors`` refuse it; ``notes`` are for a person."""
    file: str
    id: str = ""
    steps: int = 0
    unknown_min: list[str] = field(default_factory=list)   # the steps whose duration is written as not known
    errors: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _split(text: str) -> list[str]:
    """The lines of ``text`` as Markdown ends them. ``str.splitlines`` also ends one at a form feed or U+2028, where a
    reader of the sheet sees no new line: a heading, or a fence's end, would be read there and shown nowhere."""
    return _EOL.split(text)


def headings(text: str) -> list[str]:
    """The texts of the Markdown headings (``#``) of ``text``, in order, those of a code fence left out."""
    return _scan(text)[0]


def _scan(text: str) -> tuple[list[str], bool]:
    """(:func:`headings`, whether a code fence is still open at the end)."""
    out, fence = [], ""
    for line in _split(text):
        m = _FENCE.match(line)
        if fence:
            if m and m[1][0] == fence[0] and len(m[1]) >= len(fence) and not m[2].strip():
                fence = ""
            continue
        if m and not (m[1][0] == "`" and "`" in m[2]):
            fence = m[1]
            continue
        h = _HEADING.match(line)
        if h and h[1]:
            out.append(h[1])
    return out, bool(fence)


def slug(text: str) -> str:
    """``Block B2 à-blanc`` as ``block-b2-a-blanc``."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")


def block_id(heading: str, word: str) -> str:
    """The id a block's heading gives its step (``Block 2: read the bucket``: ``block-2``); "" when the heading is no
    block's."""
    first, _, rest = heading.partition(" ")
    if first.casefold() != word.casefold() or not rest.strip():
        return ""
    rest = rest.strip()
    return slug(f"{first} {rest[:_LABEL_END.search(rest).start()]}")


def split_front_matter(text: str) -> tuple[str, str]:
    """(the YAML front matter, the rest) of a sheet; :class:`SheetError` when it has none."""
    lines = _split(text)
    if lines[0].rstrip() == "---":
        for i, line in enumerate(lines[1:], 1):
            if line.rstrip() == "---":
                return "\n".join(lines[1:i]), "\n".join(lines[i + 1:])
    raise SheetError("no front matter: a sheet starts with its data between two lines ---, or the data are in a .yaml "
                     "file beside it (docs/shift.md)")


def _read(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as exc:
        raise SheetError(f"cannot be read: {exc.strerror or exc}") from None


def _text(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise SheetError("not UTF-8 text") from None


def _data(text: str) -> dict:
    """The mapping of a YAML text; a key written twice is refused, since a load keeps the last one in silence."""
    import yaml
    from research_graph import yamlio
    try:
        data = yamlio.loads(text)
        twice = graph.repeated_keys(text) if isinstance(data, dict) else []
    except (yaml.YAMLError, ValueError) as exc:
        raise SheetError(f"not YAML: {' '.join(str(exc).split())}") from None
    if not isinstance(data, dict):
        raise SheetError("its data are not a mapping")
    if twice:
        raise SheetError(f"the key {twice[0]} is {schema.REPEATED}")
    return data


def _hash_error(what: str, entry: dict, folder: Path) -> tuple[str, bytes]:
    """("" or what is wrong with the file ``entry`` names, its bytes). Its path is relative: the schema refuses any
    other before this opens it (a network path would send the machine's credentials to the host it names)."""
    path = folder / entry["file"]
    try:
        if path.exists() and not path.is_file():   # a folder, a device
            raise SheetError("cannot be read: no regular file")
        raw = _read(path)
    except SheetError as exc:
        return f"{what} {entry['file']}: {exc}", b""
    found = hashlib.sha256(raw).hexdigest()
    if found != entry["sha256"]:
        return f"{what} {entry['file']}: its SHA-256 is {found[:16]}..., not {entry['sha256'][:16]}...", raw
    return "", raw


def _find(start: str, heads: list[str]) -> list[int]:
    """The headings ``start`` names: the one equal to it, else those that start with it."""
    exact = [i for i, h in enumerate(heads) if h == start]
    return exact if len(exact) == 1 else [i for i, h in enumerate(heads) if h.startswith(start)]


def _condition_errors(data: dict) -> list[str]:
    """What is wrong with the conditions, judged before the schema's word and in every mode: a key a newer brain might
    add is only noted elsewhere, here it could be a command."""
    out = []
    conditions = data.get("conditions")
    for i, cond in enumerate(conditions if isinstance(conditions, list) else []):
        if not isinstance(cond, dict):   # the schema says it
            continue
        for key in sorted(map(str, set(cond) - CONDITION_KEYS)):
            out.append(f"conditions[{i}]: {key!r} is no key of a condition: it names a probe or human, never a command")
        if ("probe" in cond) == ("human" in cond):
            out.append(f"conditions[{i}]: one of probe and human")
        elif "arg" in cond and "probe" not in cond:
            out.append(f"conditions[{i}]: arg goes with probe")
    return out


def _rules(data: dict) -> list[str]:
    """The other rules of the data alone that a schema cannot say (the data are valid against it)."""
    out = []
    if data["forbidden"] and not data.get("tz"):
        out.append("forbidden: its hours need tz, their timezone")
    out += [f"forbidden: {hours} starts and ends at the same time" for hours in data["forbidden"]
            if hours[:5] == hours[6:]]
    if any(a["shift"] == data["id"] for a in data["after"]):
        out.append("after: the shift comes after itself")
    ids = [s["id"] for s in data["steps"]]
    out += [f"steps: {i} is there twice" for i in dict.fromkeys(ids) if ids.count(i) > 1]
    repo = data["repo"]
    if repo and (repo["branch"] is None) != (repo["head"] is None):
        out.append("repo: branch and head go together, both null when the shift merges no branch")
    if not data["steps"][-1]["stop"]:
        out.append(f"steps: {ids[-1]} is the last one, so one stops after it: stop: true")
    return out


def compare(data: dict, sheet: str) -> list[str]:
    """What the data (valid against the schema) and the sheet's text do not both say: the steps against the headings."""
    heads, still_open = _scan(sheet)
    if still_open:   # the headings after it are code to a reader of Markdown: nothing sure can be said of them
        return ["the sheet opens a code fence and never closes it: no heading after it is read"]
    word = data.get("block_word") or BLOCK_WORD
    blocks ={i: b for i, h in enumerate(heads) if (b := block_id(h, word))}
    out: list[str] = []
    taken: dict[int, str] = {}

    def take(who: str, hits: list[int], named: str) -> None:
        if not hits:
            out.append(f"{who}: no heading of the sheet {named}")
        elif len(hits) > 1:
            out.append(f"{who}: {len(hits)} headings of the sheet {named}: give more of the one meant")
        elif hits[0] in taken:
            out.append(f"{who}: the heading {heads[hits[0]]!r} is already {taken[hits[0]]}'s")
        else:
            taken[hits[0]] = who

    for step in data["steps"]:
        if "heading" in step:
            take(f"step {step['id']}", _find(step["heading"], heads), f"starts with {step['heading']!r}")
        else:
            take(f"step {step['id']}", [i for i, b in blocks.items() if b == step["id"]],
                 f"is « {word} ... » with this id")
    for start in data.get("outside") or []:
        take(f"outside {start!r}", _find(start, heads), "starts so")
    out += [f"block {heads[i]!r} of the sheet: no step has it, and outside does not name it"
            for i in blocks if i not in taken]
    return out


def check(path: Path, mode: str | None = None) -> Report:
    """The report of one shift: ``path`` is a sheet with its front matter, or the data file beside a frozen sheet.
    ``mode``: brain.schema's (default: :func:`brain.schema.mode`)."""
    path = Path(path)
    rep = Report(str(path))
    try:
        text, beside = _text(_read(path)), path.suffix.lower() in DATA_SUFFIXES
        head, sheet = (text, "") if beside else split_front_matter(text)
        data = _data(head)
    except SheetError as exc:
        rep.errors.append(str(exc))
        return rep
    rep.id = data["id"] if isinstance(data.get("id"), str) else ""
    rep.errors, rep.notes = schema.validate(KIND, data, mode or schema.mode())
    if not schema.newer(KIND, data.get("v"), schema.known_v(KIND)):
        rep.errors += _condition_errors(data)
    if rep.errors:   # its shape is not sure: nothing below can be read safely
        return rep
    rep.steps = len(data["steps"])
    rep.unknown_min = [s["id"] for s in data["steps"] if s["min"] is None]
    rep.errors += _rules(data)
    known = True
    if beside and "sheet" not in data:
        rep.errors.append("sheet: missing: a data file names its sheet and the sheet's SHA-256")
        known = False
    elif beside:
        error, raw = _hash_error("sheet", data["sheet"], path.parent)
        try:
            sheet = _text(raw)
        except SheetError as exc:
            error = error or f"sheet {data['sheet']['file']}: {exc}"
        if error:   # another version of the sheet: its headings would answer for the wrong text
            rep.errors.append(error)
            known = False
    elif "sheet" in data:
        rep.errors.append("sheet: a front matter's sheet is its own file: leave it out")
    if known:
        rep.errors += compare(data, sheet)
    rep.errors += [e for f in data["frozen"] if (e := _hash_error("frozen", f, path.parent)[0])]
    return rep
