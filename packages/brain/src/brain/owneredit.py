"""One field of the owner's card changed in place, or proposed (wi-brain-owner-commands; docs/owner.md): what ``brain
owner set`` writes and what ``brain owner propose`` asks.

:func:`edit` changes the card's text where the field stands, so that the owner's comments, order and layout stay, and
judges the result before anything is written: the new text must read back as the card it was with that one change, and
break nothing it did not break before. When it cannot be sure (an alias, a layout it does not follow), it refuses and
the owner edits the file by hand. :func:`propose` runs the same change without writing it and gives the decision to ask
(brain.decisions); for a line of the dossier it refuses a confidential section, whose content never goes through a
session a cloud model runs.

The fields come from the card's schema (:func:`fields`): a text, a day or a list of texts. The envelope is not one
(``updated`` is set by each change), nor are ``sources`` (a list of mappings, written by hand).
"""

from __future__ import annotations

import copy
import re
import shlex
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from . import graph, owner, pushback, schema, secretscan, stateio, termtext

TEXT, DAY, LIST, STATE = "text", "day", "list", "state"
DEFAULT_STATE = "pushback.state"   # the tracked default: set by the owner, never proposed


class EditError(ValueError):
    """A change that is refused: nothing was written."""


@dataclass(frozen=True)
class Edit:
    """A change of the card, judged and not written: the file, the field, its value before (None: absent) and after,
    the file's whole new text, and its bytes as they were read, which :func:`write` compares again."""
    file: Path
    field: str
    old: object
    new: object
    text: str
    seen: bytes


@dataclass(frozen=True)
class Proposal:
    """The decision ``brain owner propose`` asks: its title, its question, its options and its id's words."""
    title: str
    question: str
    options: list[str]
    slug: str


def fields() -> dict[str, str]:
    """Each field a change may name (``priority.now``) and its kind, as the card's schema has them."""
    out = {}
    for name, sub in schema.load(owner.CARD_KIND)["properties"].items():
        if name not in (*owner.ENVELOPE, "pushback"):
            inner = {f"{name}.{k}": v for k, v in sub["properties"].items()} if sub["type"] == "object" else {name: sub}
            out.update({path: kind for path, v in inner.items() if (kind := _kind(v))})
    return {**out, DEFAULT_STATE: STATE}


def _kind(sub: dict) -> str:
    if sub.get("type") == "string":
        return DAY if sub.get("format") == "date" else TEXT
    return LIST if sub.get("type") == "array" and sub["items"].get("type") == "string" else ""


# --- the value ----------------------------------------------------------------------------------------------------

def _value(field: str, kind: str, given: list[str], today: date):
    """The value ``given`` on the command line, as the field's kind reads it."""
    values = [v.strip() for v in given]
    if not all(values):
        raise EditError(f"{field}: an empty value (take a field out of {owner.CARD} by hand)")
    if kind == LIST:
        return list(dict.fromkeys(values))
    if len(values) > 1:
        raise EditError(f"{field} takes one value, {len(values)} given: write it between quotes")
    if kind == STATE and values[0] not in (pushback.ON, pushback.OFF):
        raise EditError(f"{field} is the tracked default, on or off: brain owner pushback snooze holds on one machine")
    if kind != DAY:
        return values[0]
    day = today.isoformat() if values[0] == "today" else values[0]
    if not owner.is_day(day) or day > today.isoformat():
        raise EditError(f"{field}: a day, YYYY-MM-DD, not after today, or the word today")
    return day


# --- the edit -----------------------------------------------------------------------------------------------------

def edit(root: Path, field: str, given: list[str], today: date, add: bool = False) -> Edit:
    """The card at ``root`` with ``field`` set to ``given`` (``add``: a list's values kept, the new ones after them),
    ``updated`` set to ``today``, and ``priority.set`` too when the priority is given: naming it confirms it."""
    kind = fields().get(field)
    if kind is None:
        raise EditError(f"{field!r} is no field to set: one of {', '.join(fields())}")
    if add and kind != LIST:
        raise EditError(f"--add: {field} is no list")
    card, raw, seen = _read(root)
    keys, old = field.split("."), _get(card.data, field.split("."))
    value = _value(field, kind, given, today)
    fresh = None
    if field == "constraints" and (figures := owner.amounts(value)):   # its own, whatever the card broke before
        raise EditError(figures[0])
    if add and old is not None:
        if not isinstance(old, list):
            raise EditError(_BY_HAND)
        fresh = [v for v in value if v not in old]
        if not fresh:
            raise EditError(f"{field}: already there")
        value = old + fresh
    changes = [(keys, value, fresh)]
    if field == "priority.now":
        changes.append((["priority", "set"], today.isoformat(), None))
    changes.append((["updated"], today.isoformat(), None))
    return Edit(card.file, field, old, value, _changed(card, raw, changes), seen)


def _read(root: Path) -> tuple[owner.Doc, str, bytes]:
    """The card, its text and its bytes, from one read: a file saved after it is not the one :func:`write` compares."""
    f = owner.card_file(root)
    try:
        if not owner._there(f):   # a folder, a pipe: no card
            raise FileNotFoundError
        seen = f.read_bytes()
        raw = seen.decode("utf-8")
        card = owner.read_text(f, raw.removeprefix("\ufeff"))
    except (OSError, UnicodeDecodeError):   # not there, or not readable: its own read says which
        card, raw, seen = owner.read_card(root), "", b""
        if card.data:   # there again since
            raise EditError(_MOVED) from None
    if not card.data:
        raise EditError("; ".join(card.errors) or f"no card: {owner.CARD} is not in this brain (docs/owner.md)")
    return card, raw, seen


_MOVED = f"{owner.CARD} changed since it was read: run the command again"


def write(done: Edit) -> None:
    """``done`` in its file, refused when the file is no longer the one that was read (an editor saved it, another
    command wrote it): that change would be lost without a word."""
    try:
        if done.file.read_bytes() != done.seen:
            raise EditError(_MOVED)
        stateio.write_atomic(done.file, done.text, keep_mode=True)
    except OSError as exc:   # no permission, a full disk, the card gone: it is as it was
        raise EditError(f"{done.file} cannot be written ({exc.strerror or type(exc).__name__})") from exc


def _changed(card: owner.Doc, raw: str, changes: list) -> str:
    """``raw``, the card's text, with each of ``changes`` (its keys, its value, the values added to a list or None),
    refused unless it reads back as the card with these changes and breaks nothing more than it did."""
    bom, text, wanted = raw[:raw.startswith("\ufeff")], raw.removeprefix("\ufeff"), copy.deepcopy(card.data)
    try:
        for keys, value, fresh in changes:
            text = _put(text, keys, value, fresh)
            _set(wanted, keys, value)
    except (graph._yaml().YAMLError, TypeError) as exc:
        raise EditError(_BY_HAND) from exc
    got = owner.read_text(card.file, text)
    broken = [e for e in got.errors if e not in card.errors]
    if broken:
        raise EditError("; ".join(broken))
    if got.data != wanted:
        raise EditError(_BY_HAND)
    return bom + text


_BY_HAND = f"{owner.CARD}: its layout does not let this field be changed alone: edit the file by hand"


def _get(data: dict, keys: list[str]):
    for key in keys:
        data = data.get(key) if isinstance(data, dict) else None
    return data


def _set(data: dict, keys: list[str], value) -> None:
    for key in keys[:-1]:
        data = data.setdefault(key, {})
    data[keys[-1]] = value


# --- the text -----------------------------------------------------------------------------------------------------

def _put(text: str, keys: list[str], value, fresh: list | None) -> str:
    """``text`` with the value at ``keys`` replaced where it stands, or added at the end of the mapping it belongs
    to."""
    yaml = graph._yaml()
    # the pure Python loader: its marks count characters; it refuses a tab the card's own read takes (before a comment),
    # so it reads a space there: the marks are the same, and the read-back judges the text itself
    node = yaml.compose(text.replace("\t", " "), Loader=yaml.SafeLoader)
    for depth, key in enumerate(keys):
        if not isinstance(node, yaml.MappingNode):
            raise EditError(_BY_HAND)
        found = next((v for k, v in node.value if k.value == key), None)
        if found is None:
            return _insert(text, node, keys[depth:], value)
        node = found
    start, end = node.start_mark.index, _end(text, node)
    if isinstance(node, yaml.SequenceNode) and not node.flow_style:
        lead = _newline(text) + " " * node.start_mark.column
        if fresh:
            return _after(text, end, "".join(f"{lead}- {_scalar(v)}" for v in fresh))
        return text[:start] + lead.join(f"- {_scalar(v)}" for v in value) + text[end:]
    if fresh:   # after the last value, before the comment that may follow it; in an empty list, before its ]
        at = _end(text, node.value[-1]) if node.value else node.end_mark.index - 1
        return text[:at] + (", " if node.value else "") + ", ".join(map(_scalar, fresh)) + text[at:]
    return text[:start] + (" " if start == end else "") + _render(value) + text[end:]


def _insert(text: str, parent, keys: list[str], value) -> str:
    """``text`` with the entry ``keys`` (one key, or a key and the one under it) added to the mapping ``parent``."""
    if parent.flow_style:
        inner = _render(value) if len(keys) == 1 else f"{{{keys[1]}: {_render(value)}}}"
        at = parent.end_mark.index - 1
        return text[:at] + (", " if parent.value else "") + f"{keys[0]}: {inner}" + text[at:]
    lead = _newline(text) + " " * parent.value[0][0].start_mark.column
    entry = f"{lead}{keys[0]}:" + (f"{lead}  {keys[1]}:" if len(keys) > 1 else "")
    return _after(text, _end(text, parent), f"{entry} {_render(value)}")


def _after(text: str, at: int, added: str) -> str:
    """``text`` with ``added`` at the end of the line that holds ``at``, past the comment that ends it."""
    line = re.compile(r"[^\r\n]*").match(text, at)
    return text[:line.end()] + added + text[line.end():]


def _end(text: str, node) -> int:
    """Where a node's last character is. A block's own mark is past the blank lines and the comments that follow it, so
    its last entry's is read."""
    if not isinstance(node.value, str) and not node.flow_style:
        last = node.value[-1]
        return _end(text, last[1] if isinstance(last, tuple) else last)
    end = node.end_mark.index
    while end > node.start_mark.index and text[end - 1].isspace():   # a block text's mark is on the next line
        end -= 1
    return end


def _newline(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _render(value) -> str:
    return f"[{', '.join(map(_scalar, value))}]" if isinstance(value, list) else _scalar(value)


def _scalar(value: str) -> str:
    """``value`` as YAML on one line, right inside brackets too; a day is written bare, as the owner writes it."""
    if owner.is_day(value):
        return value
    style = '"' if len(value.splitlines()) > 1 else None
    return graph._yaml().safe_dump([value], default_flow_style=True, default_style=style, allow_unicode=True,
                                   width=float("inf")).strip()[1:-1]


# --- the proposal -------------------------------------------------------------------------------------------------

def propose(root: Path, field: str, given: list[str], today: date, add: bool = False) -> Proposal:
    """The decision that asks the owner to change ``field``, a card's field or a section of the dossier (a line for it).
    ``root`` must hold what it changes, since the decision, which quotes it, is recorded there. A value the owner could
    not read as it is, or not paste, is refused (:func:`_unshown`)."""
    section, given = _section(root, field), [v.strip() for v in given]
    if odd := _unshown(given):
        raise EditError(f"the value holds {odd}")
    if section:
        return _line(root, section, given)
    if field.split(".")[0] == "pushback":
        raise EditError("the push-back's switch is the owner's alone: a session proposes no change of it")
    if not owner.is_home(root):
        raise EditError("run it in the brain that holds the card, or a git worktree of it (brain --root <the worktree> "
                        "owner propose ...): the decision quotes the card and is recorded beside it")
    done = edit(root, field, given, today, add)
    now = "it is not set" if done.old is None else f"it reads {_quote(done.old)}" if said(done.old) else "it is empty"
    if add and done.old:
        asked = f"add {_quote([v for v in done.new if v not in done.old])}"
    elif fields()[field] == DAY and given == ["today"]:   # what the Accept line sets, and the same question every day
        asked = "set it to the day the owner accepts"
    else:
        asked = f"set it to {_quote(done.new)}"
    return Proposal(f"The owner's card: {field}", f"{field} of the owner's card: {asked}? Today {now}.",
                    [f"Accept::the owner runs it in their own terminal{_to_paste(field, given, add)}", *_OTHERS],
                    f"owner-card-{field}")


def _quote(value) -> str:
    """A value as a question quotes it: a view that renders Markdown must hide nothing of it."""
    return f"« {termtext.span(said(value))} »"


_PASTED = "a line to paste would not be the one shown; take it out"


def _unshown(values: list[str]) -> str:
    """What keeps ``values`` from being pasted as they are shown, '' when nothing: a character a terminal acts on or
    does not show (brain.termtext), or ``--%`` alone, which PowerShell 7 drops even between quotes (and then splits the
    values after it)."""
    if "--%" in values:
        return "--% alone, which PowerShell does not pass on: put it in a longer text"
    named = next(filter(None, map(termtext.odd, values)), "")
    return f"{named}: {_PASTED}" if named else ""


def beside(name: str, text: str, allowed: str = "") -> None:
    """Refuse ``text``, which a view prints beside the line to paste (``--why``, ``--item``), when it holds such a
    character: an escape sequence there rewrites that line on the screen."""
    if named := termtext.odd(text, allowed):
        raise EditError(f"{name} holds {named}: {_PASTED}")


# What a shell reads as a quote: PowerShell takes the typographic ones too (l’atelier)
_SINGLE, _DOUBLE = "'\u2018\u2019\u201a\u201b", '"\u201c\u201d\u201e'


def _to_paste(field: str, given: list[str], add: bool) -> str:
    """The end of the Accept option: the line to paste, or the one of each shell."""
    lines = _command(field, given, add)
    if "" in lines:
        return f": {termtext.span(lines[''])}"
    return ", " + " ; ".join(f"in {shell}: {termtext.span(line)}" for shell, line in lines.items())


def _command(field: str, given: list[str], add: bool) -> dict[str, str]:
    """The ``brain owner set`` line that makes the change, to paste in a terminal: one that bash and PowerShell read
    alike (its key ''), else one for each. PowerShell's first: pasted in bash it runs nothing else, when bash's may run
    a part of the value in PowerShell, where a typographic quote ends the text."""
    head = " ".join(["brain owner set", *(["--add"] if add else []), field,
                     *(["--"] if any(v.startswith("-") for v in given) else [])])
    both = [_quoted(v) for v in given]
    if all(both):
        return {"": " ".join([head, *both])}
    doubled = [re.sub(f"[{_SINGLE}]", lambda m: m[0] * 2, v) for v in given]
    return {"PowerShell 7": " ".join([head, *(f"'{v}'" for v in doubled)]), "bash": f"{head} {shlex.join(given)}"}


def _quoted(value: str) -> str:
    """``value`` as one word for bash and for PowerShell alike, '' when no form is."""
    if re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./:+-]*", value):
        return value
    if not any(c in value for c in _SINGLE + '"'):   # Windows PowerShell 5.1 drops a " it passes to a program
        return f"'{value}'"
    return "" if any(c in value for c in _DOUBLE + "$`\\!") else f'"{value}"'


_OTHERS = ["Edit::the answer's free text gives the value to write instead", "Reject::nothing changes"]


def _section(root: Path, field: str) -> str:
    """The dossier's section ``field`` names ('' for a card's field), refused when it is a confidential one, in any
    spelling (``Health``, ``dossier.health``)."""
    for word in re.split(r"[\W_]+", field.casefold()):
        if word in owner.BY_ID and not owner.printable(owner.floor(word)):
            raise EditError(_refused(word))
    entry = next((e for e in owner.read_dossier(root) if e.id == field), None)
    if entry and not owner.printable(entry.cls):   # its file declares it so, or nothing says what it holds
        raise EditError(_refused(field))
    return entry.id if entry else ""


def _refused(section: str) -> str:
    return (f"{section} is a confidential section: nothing of it goes through a session a cloud model runs. Its owner, "
            "or a local model's session, writes it in the section's own file (docs/owner.md)")


def _line(root: Path, section: str, given: list[str]) -> Proposal:
    if not (Path(root) / owner.DOSSIER).is_dir():
        raise EditError(f"no {owner.DOSSIER}/ here: brain --project <the one that holds the dossier> owner propose ...")
    text = _value(section, TEXT, given, date.min)
    if secretscan.scan_lines(text):
        raise EditError(f"{section}: the line looks like a secret: it goes to a keystore")
    return Proposal(f"The owner's dossier: {section}", f"The section {section} of the owner's dossier: add the line "
                    f"{_quote(text)}?",
                    [f"Accept::the line is written in {owner.DOSSIER}/{section}.yaml", *_OTHERS],
                    f"owner-dossier-{section}")


def said(value) -> str:
    """A value on one line, as a question or a confirmation quotes it; an entry of a list may be no text (an unquoted
    colon makes it a mapping)."""
    return " ; ".join(map(said, value)) if isinstance(value, list) else " ".join(str(value).split())
