"""The owner's card and dossier (wi-brain-owner-format; docs/owner.md): what a brain's sessions know of its owner, in
two layers. The engine holds the formats, the frozen vocabulary and the reads; every value stays in the owner's own
repos.

- **The card**, ``notes/owner/card.yaml`` in the personal brain (``schemas/owner-card.schema.json``, v 1): the level,
  the way of working, the priority of the moment, the push-back's state, the goals, the constraints and the sources.
  Each top-level field has a data class and a **reach** (:data:`FIELDS`), which says which sessions receive it:
  ``everywhere`` (any session on the owner's machines, an employer's project included), ``own`` (the sessions of the
  owner's own spheres and of folders the registry does not know), ``personal`` (the personal sphere's only). A session
  receives its own reach's fields and those of the wider ones before it (:func:`received`). A field, a key or a value
  the schema does not know has no known reach: it is kept in the file and shown at ``personal`` only, and an error
  told below ``personal`` quotes no value (:func:`errors_at`).
- **The dossier**, ``notes/owner/dossier/<section>.yaml`` (``schemas/owner-dossier.schema.json``, v 1), one file per
  section, read on demand, never injected, its reach ``personal`` (:data:`DOSSIER_REACH`): the sessions of the
  personal sphere only. ``brain owner check`` takes no reach, so it gives a section's errors without a quote of the
  file (:func:`unquoted`). :data:`SECTIONS` is the frozen list: each section's id (one may be added, none renamed),
  its floor class and the Anthropos extension it maps to. One file per section, so that each takes its own data class
  and a confidential one is sealed alone (``<section>.yaml.age``). A section without a file is empty.

A section's class is its floor or the stricter one its file declares (:func:`class_of`), its ``section`` key counting
like its name (:func:`_class_in`); a section this engine does not know, a class it cannot read or a file it cannot read
counts as confidential. Of a confidential section's file a command prints its id, class, state and number of lines, its
``home`` and its ``updated`` when they are valid, and nothing else, no key and no value in an error either: what a
command prints, a cloud model may read.

A file that is no document of its format gives no data at all (:func:`_read`): not YAML, a key that is not text or is
written twice, a merge key, a type the format does not use, a ``v`` that is not the integer 1, a line that looks like a
secret.

:func:`check` (``brain owner check``) judges both: errors (the schemas, a person that ``members.yaml`` does not hold, an
amount of money in a constraint, a class under its floor, a confidential section git tracks in clear, a file of the
dossier's folder that is no section's, a secret), then warnings (a priority older than :data:`STALE_DAYS` days, a source
that moved since the card, a card too long to be read at every session start). Zero token; it writes nothing.
:func:`check_lines` is the one ``brain check`` adds: the stale priority. This module only reads: brain.owneredit changes
the card, brain.pushback keeps this machine's switch.
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from research_graph import yamlio

from . import __version__, config, faults, graph, identity, paths, schema, secretscan
from .classes import RANK

V = 1   # the vocabulary's version (brain owner sections --json)
FOLDER = "notes/owner"
CARD = f"{FOLDER}/card.yaml"
DOSSIER = f"{FOLDER}/dossier"
CARD_KIND, DOSSIER_KIND = "owner-card", "owner-dossier"   # their schemas

EVERYWHERE, OWN, PERSONAL = "everywhere", "own", "personal"
REACHES = (EVERYWHERE, OWN, PERSONAL)   # the widest first: a session receives its reach's fields and those before it
CONFIDENTIAL = "confidential"

STALE_DAYS = 14    # a priority set longer ago is confirmed before any push-back
CARD_LINES = 40    # the card is read at every session start: about 20 lines, a warning past this
SEALED_SUFFIXES = (".age", ".gpg", ".pgp")

# field -> (data class, reach): the card's top-level fields
FIELDS = {
    "v": ("private", EVERYWHERE),
    "person": ("private", EVERYWHERE),
    "updated": ("private", EVERYWHERE),
    "level": ("private", EVERYWHERE),
    "way_of_working": ("private", EVERYWHERE),
    "priority": ("private", OWN),
    "pushback": ("private", OWN),
    "goals": ("private", OWN),
    "constraints": ("private", OWN),
    "sources": ("private", OWN),
}
ENVELOPE = ("v", "person", "updated")
DOSSIER_REACH = PERSONAL   # the dossier's, whole: a session of the owner's other projects has the card alone
HOMES = ("local", "anthropos")   # where a section is kept


@dataclass(frozen=True)
class Section:
    """A section of the dossier: its frozen id, its title, its floor class, the Anthropos extension it maps to
    (``<app>/<extension>``, or the app alone; '' when Anthropos has none: the section stays local)."""
    id: str
    title: str
    floor: str
    anthropos: str = ""


SECTIONS = (
    Section("career", "Career", "private", "career"),
    Section("health", "Health and sport", CONFIDENTIAL, "life/sante"),
    Section("mental", "Mental health", CONFIDENTIAL, "life/mental"),
    Section("finances", "Finances", CONFIDENTIAL, "life/finances"),
    Section("relations", "Relations", CONFIDENTIAL, "life/relations"),
    Section("home", "Home", "private", "life/habitat"),
    Section("learning", "Learning", "private", "life/apprentissage"),
    Section("life-projects", "Life projects", "private", "life/projets"),
    Section("time", "Time and rhythm", "private", "life/temps"),
    Section("meaning", "Meaning", "private", "life/sens"),
    Section("leisure", "Leisure and passions", "private"),
    Section("mobility", "Mobility", "private", "life/mobilite"),
    Section("admin", "Papers and administration", CONFIDENTIAL, "life/administratif"),
    Section("legacy", "Legacy", CONFIDENTIAL, "life/legacy"),
)
BY_ID = {s.id: s for s in SECTIONS}
KEYS = {"document": ("v", "reaches", "fields", "dossier", "sections"), "field": ("class", "reach"),
        "dossier": ("reach",), "section": ("id", "title", "floor", "anthropos")}   # brain owner sections --json's keys

# An amount of money: digits beside a currency's sign, code or name. A k alone is no money (a 5k run); a code that is
# also a word or a term (try, cad, inr) counts in capitals only; pounds are a weight unless they are said a currency.
_SIGN = r"[$¢£¤¥€\u20a0-\u20cf]"   # the last range: Unicode's block of currency signs
_CODE = ("(?:eur|usd|gbp|chf|aud|nzd|jpy|cny|hkd|sgd|nok|dkk|isk|pln|czk|huf|krw|brl|mxn|zar|"
         "(?-i:CAD|SEK|INR|TRY|MAD|ILS|AED|SAR|THB|RUB|UAH|TND|DZD|XOF|XAF|XPF|IDR|MYR|VND|TWD|RON|BGN))")
_NAME = "(?:euros?|dollars?|francs?|yens?|yuans?|rupees?|roubles?|rubles?|pesos?|kron[aeo]r?|zlotys?|zł|kr|(?-i:Rs))"
_WHOSE = ("(?:us|american|canadian|australian|new zealand|hong kong|singapore|swiss|french|belgian|cfa|danish|swedish|"
          "norwegian|czech|mexican|indian|japanese|chinese)")   # the one word read between digits and a currency's name
_POUNDS = r"(?:british pounds?|pounds? sterling)"
_SCALE = "(?:thousand|mille|millions?|milliards?|billions?|mio|mrd|bn|mn|md|k|m)"   # read before a currency only
_AMOUNT = re.compile(
    rf"(?i)(?:{_SIGN}|\b(?:[km]?{_CODE}|{_NAME}|s?fr\.|(?-i:Rs)\.))\s{{0,3}}(?:[:~≈<>=≤≥]{{1,2}}\s?|[+(-])?\.?\d|"
    rf"\d(?:[.,](?!\s)[–-]*)?(?:\s{{0,3}}|[–-])\(?(?:{_SCALE}\.?\s?(?:d['’])?\(?)?"
    rf"(?:(?-i:[A-Z]{{1,2}})?{_SIGN}|(?:{_CODE}|(?:{_WHOSE}\s)?{_NAME}|{_POUNDS}|cents?|fr)\b)")

# The dossier's folder: a section's file, in clear or sealed; a README; then the only other names a message may give, a
# section's in another spelling and git's own files (any other may say something of the owner).
_SECTION_FILE = re.compile(r"([a-z][a-z0-9-]*)\.yaml(?:\.age|\.gpg|\.pgp)?")
_README = re.compile(r"(?i)readme(?:\.(?:md|txt))?")
_NEAR = re.compile(rf"(?i)(?:{'|'.join(BY_ID)})\.(?:ya?ml|json|txt|md)(?:\.(?:age|gpg|pgp|bak|old|orig))?~?")
_GIT_FILES = (".gitignore", ".gitkeep", ".gitattributes")

# What a YAML text says beside its data: a comment, an anchor's name, a directive. Read on a file whose keys and values
# are an envelope's alone (:func:`_holds`), where none of these signs has another place.
_ASIDE = re.compile("[#&%]")

# where an unknown key sits, when its path starts with a place of the format; else it is in the file
_PLACES = {CARD_KIND: re.compile(r"(level|priority|pushback|goals|sources\[\d+\])\."),
           DOSSIER_KIND: re.compile(r"(lines\[\d+\])\.")}
_TAGS = {"scalar": {"str", "int", "float", "bool", "null", "timestamp"}, "sequence": {"seq"}, "mapping": {"map"}}
_DROP = object()   # _fit's: a value left out


@dataclass
class Doc:
    """A file of the card or the dossier as read: its data ({} when it cannot be trusted), whether it is there, what
    it breaks and what it only warns of. ``about``: for an error or a warning that quotes the file, the card's field it
    concerns ('' for the file) and the same without the quote (:func:`errors_at`, :func:`unquoted`).
    ``aside``: whether its text may say more than its data (:data:`_ASIDE`)."""
    file: Path
    present: bool = False
    data: dict = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    unknown: set[str] = field(default_factory=set)   # the dotted paths of the keys this engine does not know
    about: dict[str, tuple[str, str]] = field(default_factory=dict)
    aside: bool = False


@dataclass
class Entry:
    """A section of the dossier on disk: its id, its class, its state (``empty``: no file, or nothing beyond its
    envelope; ``open``: something in clear; ``sealed``: a sealed file alone; ``unread``: a file this engine cannot
    read) and its file."""
    id: str
    cls: str
    state: str
    doc: Doc

    @property
    def lines(self) -> list[dict]:
        rows = self.doc.data.get("lines")
        return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []

    @property
    def home(self) -> str | None:
        """``local`` (the default) or ``anthropos``; None for any other value, which is never printed."""
        home = self.doc.data.get("home", "local")
        return home if home in HOMES else None

    @property
    def updated(self) -> str | None:
        """The day the file gives; None for any other value, which is never printed."""
        day = self.doc.data.get("updated")
        return day if is_day(day) else None


_HELD = re.compile(rf"(?i)(?:^|/){FOLDER}/(?:card\.|dossier/)")


def named(path) -> bool:
    """Whether ``path``, as it is written, is the card or in the dossier's folder, in any repo and in any case."""
    return bool(_HELD.search(os.path.normpath(str(path)).replace("\\", "/")))


def holds(path: Path, root: Path) -> bool:
    """Whether ``path`` is the card or a file of the dossier's folder: by its name (:func:`named`), or because a link
    leads from one to the other in the repo ``root``. What a command that prints any document it is given (``brain spec
    show``) leaves to ``brain owner show``, which knows the reaches and the classes. Files are compared by what the
    system says they are, not by their names. A folder the dossier links to is held back whole, with what its own links
    lead to; a link to a folder that holds the dossier itself (the repo's root) is not one of its folders. A folder this
    user may not list holds back nothing but what its name says; a dossier linked from another repo is not known here."""
    try:
        real = path.resolve()
    except (OSError, RuntimeError):   # RuntimeError: a link that loops, before Python 3.13
        real = path
    if named(path) or named(real):
        return True
    ids = {i for f in (card_file(root), Path(root) / CARD) if (i := _file_id(f))} | _dossier_ids(Path(root) / DOSSIER)
    return any(_file_id(p) in ids for p in (real, *real.parents))


def _dossier_ids(base: Path) -> set[tuple]:
    """What :func:`_file_id` gives for the dossier's folder and all it holds, the folders its links lead to walked too
    (each once: a link may loop), but those that hold the dossier itself."""
    here = _file_id(base)
    if here is None:
        return set()
    above = {i for p in Path(os.path.realpath(base)).parents if (i := _file_id(p))}
    out, left = {here}, [base]
    while left:
        try:
            entries = list(left.pop().iterdir())
        except OSError:
            continue
        for f in entries:
            i = _file_id(f)
            if i is None or i in above or i in out:
                continue
            out.add(i)
            if f.is_dir():
                left.append(f)
    return out


def _file_id(f: Path) -> tuple | None:
    """What tells a file or a folder from every other on this machine, its links followed; None when it is not there.
    A file system that numbers no file (every inode 0) tells them by their real names."""
    try:
        st = os.stat(f)
        return (st.st_dev, st.st_ino) if st.st_ino else (st.st_dev, os.path.normcase(os.path.realpath(f)))
    except (OSError, ValueError):
        return None


# --- the vocabulary -----------------------------------------------------------------------------------------------

def vocabulary() -> dict:
    """What a program outside the engine reads (``brain owner sections --json``, the contract ``owner-sections``): the
    reaches, each field's class and reach, the dossier's reach, each section with its floor and its Anthropos extension
    (null: none)."""
    return {"v": V, "reaches": list(REACHES),
            "fields": {name: {"class": cls, "reach": reach} for name, (cls, reach) in FIELDS.items()},
            "dossier": {"reach": DOSSIER_REACH},
            "sections": [{"id": s.id, "title": s.title, "floor": s.floor, "anthropos": s.anthropos or None}
                         for s in SECTIONS]}


def floor(section: str) -> str:
    """The floor class of a section; confidential for one this engine does not know (a newer brain's)."""
    known = BY_ID.get(section)
    return known.floor if known else CONFIDENTIAL


def class_of(section: str, declared=None) -> str:
    """The class a section's file is held to: the stricter of its floor and the class it declares, confidential at
    least when that class is not one this engine knows."""
    low = floor(section)
    if declared is None:
        return low
    high = declared if isinstance(declared, str) and declared in RANK else CONFIDENTIAL
    return max(low, high, key=RANK.__getitem__)


def _word(key: str) -> str:
    """``key`` without its case nor the spaces and signs around it: what ``Class :`` or ``SECTION`` was meant to be."""
    return re.sub(r"[\W_]+", "", key).casefold()


def _misspelt(key: str) -> bool:
    """Whether ``key`` is one of the two keys a class comes from, in another spelling."""
    return _word(key) in ("class", "section") and key != _word(key)


def _class_in(section: str, data: dict) -> str:
    """The class of a section's file as read, named after ``section``: the strictest of that section's floor, the class
    declared and the floor of the section its ``section`` key names (a health section saved as home.yaml). Confidential
    at least when nothing says it surely: no data was read, the ``class`` key is empty, the ``section`` key names none
    this engine knows, either is spelt otherwise, or a line carries a class (no line has one in version 1)."""
    named, rows = data.get("section", section), data.get("lines")
    inner = [k for r in rows if isinstance(r, dict) for k in r] if isinstance(rows, list) else []
    unsure = (not data or data.get("class", "") is None or not isinstance(named, str)
              or any(map(_misspelt, data)) or any(_word(k) == "class" for k in inner))
    return max(class_of(section, data.get("class")), CONFIDENTIAL if unsure else floor(named), key=RANK.__getitem__)


def printable(cls: str) -> bool:
    """Whether a section's lines may be printed: below confidential only."""
    return RANK.get(cls, RANK[CONFIDENTIAL]) < RANK[CONFIDENTIAL]


# --- reading ------------------------------------------------------------------------------------------------------

def card_file(root: Path) -> Path:
    """The card: beside the brain's config.json, else at ``root``. When ``root`` is another checkout of that brain (a git
    worktree), its own card, even where an environment variable names the main checkout's config.json."""
    cfg = config.load(root)
    home = cfg.file.parent if cfg.file else Path(root)
    return (Path(root) if _same_brain(Path(root), home) else home) / CARD


def _same_brain(root: Path, home: Path) -> bool:
    """Whether ``root`` is a checkout of the brain at ``home``: it holds a config.json, in the same git repo and at the
    same place in it (an app's folder of that repo, with a config.json of its own, is none)."""
    main = paths.main_checkout(root) if (root / config.FILE).is_file() else None
    return main is not None and main == paths.main_checkout(home) and _place(root) == _place(home)


def _place(folder: Path) -> str:
    """Where ``folder`` stands in its checkout: ``.`` at its top."""
    top = paths.worktree_top(folder) or paths.main_checkout(folder)   # a linked worktree's, else the main checkout's
    return os.path.relpath(folder.resolve(), top.resolve()) if top else str(folder)


def is_home(root: Path) -> bool:
    """Whether ``root`` is the brain that holds the card, or would hold it."""
    return card_file(root).resolve() == (Path(root) / CARD).resolve()


def _pushback(data: dict) -> dict:
    """``data`` with a bare YAML ``on`` or ``off`` (read as a boolean) back as the word the owner wrote."""
    push = data.get("pushback")
    if isinstance(push, dict) and isinstance(push.get("state"), bool):
        return {**data, "pushback": {**push, "state": "on" if push["state"] else "off"}}
    return data


def _load(f: Path, kind: str, name: str, text: str | None = None) -> Doc:
    """The file ``f`` read (:func:`_read`) and judged against its schema; ``text``: as if it held that text."""
    doc = Doc(f, present=text is not None or _there(f))
    if not doc.present:
        return doc
    data, doc.errors = _read(doc, kind, name, text)
    doc.data = _pushback(identity.plain(data))
    if data:
        _judge_schema(doc, kind, name, quiet=kind == DOSSIER_KIND and not printable(_class_in(f.stem, doc.data)))
    return doc


def _there(f: Path) -> bool:
    """Whether the file ``f`` is there. One this user may not look at is: its read then says why, where "no file" would
    be a guess."""
    try:
        return stat.S_ISREG(f.stat().st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        return True


def _read(doc: Doc, kind: str, name: str, text: str | None = None) -> tuple[dict, list[str]]:
    """(the data of ``doc``'s file, []), or ({}, what makes it no document of ``kind``'s format): its keys may then
    mean something else, or its values be a secret, so none is read. No message quotes the file: nothing says its
    class."""
    try:
        text = doc.file.read_text(encoding="utf-8-sig") if text is None else text
        doc.aside = bool(_ASIDE.search(text))
        hits = secretscan.scan_lines(text)
        if hits:
            return {}, [f"{name}:{n}: looks like a secret ({what}): it goes to a keystore, nothing of the file is read "
                        "until then" for n, what in hits]
        odd = _odd(graph._yaml().compose(text, Loader=yamlio.LOADER), set(), set())
        data = None if odd else graph.load_yaml(text)
    except (OSError, ValueError, OverflowError, RecursionError, graph._yaml().YAMLError) as exc:
        return {}, [f"{name}: not readable YAML ({type(exc).__name__})"]
    if odd:
        return {}, [f"{name}: {odd}"]
    if not isinstance(data, dict):
        return {}, [f"{name}: a mapping, got {type(data).__name__}"]
    v, known = data.get("v"), schema.known_v(kind)
    if schema.newer(name, v, known):
        return {}, [f"{name}: a v above {known}, written by brain > {__version__}: brain update"]
    if type(v) is not int or v != known:   # true equals 1 in Python: not here
        return {}, [f"{name}: {'its v is not' if 'v' in data else 'no v, it must be'} the integer {known}: nothing of "
                    "it is read"]
    return data, []


def _odd(node, above: set[int], seen: set[int]) -> str:
    """What a YAML tree holds that these formats do not, '' when nothing: a key that is not text or is written twice,
    a type beyond text, numbers, booleans and dates, an alias that holds itself. ``above``: the nodes ``node`` is in;
    ``seen``: those already judged."""
    if node is None or id(node) in seen:
        return "an alias that holds itself" if id(node) in above else ""
    seen.add(id(node))
    if node.tag.removeprefix("tag:yaml.org,2002:") not in _TAGS[node.id]:
        return "a YAML type this format does not use: text, numbers, dates, lists and mappings only"
    if node.id == "scalar":   # Python refuses to write an integer of over 4300 digits, whatever base it was read in
        return "a number too long to be one" if node.tag.endswith(":int") and len(node.value) > 100 else ""
    below = node.value
    if node.id == "mapping":
        if said := _odd_keys([k for k, _ in node.value]):
            return said
        below = [v for _, v in node.value]
    above.add(id(node))
    said = next((s for n in below if (s := _odd(n, above, seen))), "")
    above.discard(id(node))
    return said


def _odd_keys(keys: list) -> str:
    """What the keys of a YAML mapping are that these formats do not take, '' when nothing."""
    texts = [k.value for k in keys if k.tag == "tag:yaml.org,2002:str"]
    if any(k.tag == "tag:yaml.org,2002:merge" for k in keys):
        return "a merge key (<<), which this format does not use: write the keys it brings in out in full"
    if len(texts) < len(keys):
        return "a key that is not text (a number, a date, a bare on or yes): write it between quotes"
    return "a key written twice in one mapping: YAML would keep the last one alone" if len(set(texts)) < len(texts) \
        else ""


def _judge_schema(doc: Doc, kind: str, name: str, quiet: bool) -> None:
    """The schema's errors and the unknown keys. ``quiet``, for a section whose lines are not printed: the place alone,
    never a value nor a key's name ("- a fact: its detail" is a key in YAML)."""
    top = _top if kind == CARD_KIND else lambda path: ""
    for e in schema.validate(kind, doc.data, schema.READ)[0]:
        path, _, said = e.partition(": ")   # a path holds the schema's keys alone
        placed = e if said.startswith("missing ") else f"{path}: its value is not valid"
        _say(doc, name, top(path.removeprefix(kind).removeprefix(".")), placed if quiet else e, placed)
    doc.unknown = {p.removeprefix(f"{kind}.") for p in schema.unknown_fields(kind, doc.data)}
    odd = {p for p in doc.unknown if kind == DOSSIER_KIND and p in doc.data and _misspelt(p)}
    for word in sorted({_word(p) for p in odd}):
        doc.errors.append(f"{name}: a key that reads {word} in another spelling: write it {word}; the section is held "
                          "as confidential")
    for p in sorted(doc.unknown - odd):
        at = _PLACES[kind].match(p)
        placed = f"an unknown field in {at[1] if at else 'the file'} (its name is not printed)"
        _say(doc, name, top(p), placed if quiet else f"unknown field {p!r}", placed, tolerated=True)
    doc.warnings = list(dict.fromkeys(doc.warnings))   # two unknown keys of one place, unnamed, are one note


def _top(path: str) -> str:
    """The top-level field a dotted path starts with."""
    return re.split(r"[.\[]", path, maxsplit=1)[0]


def _say(doc: Doc, name: str, at: str, said: str, placed: str, tolerated: bool = False) -> None:
    """One error of ``doc`` on the card's field ``at``, with ``placed``, the same without a quote of the file.
    ``tolerated``: a note in read mode, an error in strict mode (schema.tolerate)."""
    message, noted = f"{name}: {said}", len(doc.warnings)
    for e in schema.tolerate(message, notes=doc.warnings) if tolerated else [message]:
        if e not in doc.errors:
            doc.errors.append(e)
        doc.about[e] = (at, f"{name}: {placed}")
    for note in doc.warnings[noted:]:
        doc.about[note] = (at, f"{name}: {placed}{note.removeprefix(message)}")


def read_card(root: Path) -> Doc:
    return _load(card_file(root), CARD_KIND, CARD)


def read_text(f: Path, text: str) -> Doc:
    """The card ``f`` as if it held ``text``: what a change would make of it (brain.owneredit)."""
    return _load(f, CARD_KIND, CARD, text)


def read_dossier(root: Path) -> list[Entry]:
    """Every section, in the frozen order, then those a newer brain added; ``root`` is the repo that holds the
    dossier. A folder this user may not read leaves every section unread, with one error between them."""
    base = Path(root) / DOSSIER
    try:
        os.stat(f"{base}/.")   # a folder that lists its files but does not let them be opened is not read either
        names = {_section_of(f) for f in base.iterdir() if _there(f)} - {""}
    except (FileNotFoundError, NotADirectoryError):
        names = set()
    except OSError as exc:
        doc = Doc(base, errors=[f"{DOSSIER}/: the folder cannot be read ({type(exc).__name__}): nothing says what its "
                                "sections hold"])
        return [Entry(sid, _class_in(sid, {}), "unread", doc) for sid in BY_ID]
    return [_entry(base, sid) for sid in (*BY_ID, *sorted(names - set(BY_ID)))]


def unread(entries: list[Entry]) -> bool:
    """Whether the dossier's folder itself could not be read: its sections then share one file and one error."""
    return entries[0].doc is entries[-1].doc


def is_there(entry: Entry) -> bool:
    """Whether the section has a file, in clear or sealed."""
    return entry.doc.present or entry.state == "sealed"


def _section_of(f: Path) -> str:
    """The section a file of the dossier's folder is named after ('' for any other file)."""
    m = _SECTION_FILE.fullmatch(f.name)
    return m[1] if m else ""


def class_at(path: str, root: Path | None = None) -> str | None:
    """The class of the file ``path`` (/-separated, in its repo) when it is of the dossier: its section's, as its text in
    the repo ``root`` gives it, else the section's floor; confidential for a file no section names. None for any other
    file, a README, and a section that holds nothing."""
    folder, _, name = path.rpartition("/")
    if folder != DOSSIER and not folder.startswith(f"{DOSSIER}/"):
        return None
    sid = _section_of(Path(name)) if folder == DOSSIER else ""
    if not sid:
        return None if _README.fullmatch(name) or name in _GIT_FILES else CONFIDENTIAL
    if root is None:
        return floor(sid)
    entry = _entry(Path(root) / DOSSIER, sid)
    return None if entry.doc.present and entry.state == "empty" else entry.cls


def _entry(base: Path, sid: str) -> Entry:
    f, name = base / f"{sid}.yaml", f"{DOSSIER}/{sid}.yaml"
    doc = _load(f, DOSSIER_KIND, name)
    if not doc.present:
        sealed = next((s for x in SEALED_SUFFIXES if _there(s := base / f"{sid}.yaml{x}")), None)
        return Entry(sid, _class_in(sid, {}), "sealed", Doc(sealed)) if sealed else Entry(sid, floor(sid), "empty", doc)
    entry = Entry(sid, _class_in(sid, doc.data), "unread", doc)
    if doc.data:
        entry.state = "open" if _holds(entry) else "empty"
    _judge(entry, name)
    return entry


def _holds(entry: Entry) -> bool:
    """Whether a section's file holds anything beyond its envelope: an unknown key, a line of any type, an envelope key
    whose value is not its own (a fact written after ``home:``), or a comment (a fact commented out)."""
    data = entry.doc.data
    envelope = (data.get("section") in (None, entry.id) and data.get("home") in (None, *HOMES)
                and data.get("class") in (None, *RANK)
                and all(data.get(k) is None or is_day(data[k]) for k in ("pulled", "updated")))
    return (bool(entry.doc.unknown) or data.get("lines") not in (None, "", [], {}) or not envelope
            or entry.doc.aside)


def _judge(entry: Entry, name: str) -> None:
    """The errors of a section's file beyond its schema: its name, its class, its lines, a section unknown here."""
    doc, sid, declared = entry.doc, entry.id, entry.doc.data.get("class")
    if doc.data and doc.data.get("section") not in (None, sid):
        doc.errors.append(f"{name}: its section key names another section: a file is named after its section")
    if isinstance(declared, str) and declared in RANK and RANK[declared] < RANK[floor(sid)]:
        doc.errors.append(f"{name}: class {declared} is under the section's floor, {floor(sid)}")
    rows = doc.data.get("lines")
    doc.errors += [f"{name}: lines[{i}] holds neither a text nor a ref"
                   for i, r in enumerate(rows if isinstance(rows, list) else [])
                   if isinstance(r, dict) and not r.get("text") and not r.get("ref")]
    if sid not in BY_ID:
        doc.errors += schema.tolerate(f"{name}: {sid!r} is not a section this engine knows (brain owner sections)",
                                      notes=doc.warnings)


# --- the reach ----------------------------------------------------------------------------------------------------

def reach_of(name: str) -> str:
    """The reach of a card's field; the narrowest for one this engine does not know."""
    return FIELDS[name][1] if name in FIELDS else PERSONAL


def received(card: Doc, reach: str) -> tuple[dict, list[str]]:
    """(the card as a session at ``reach`` receives it, the names of the known fields this reach leaves out). Below ``personal`` a
    key this engine does not know and a value its schema refuses are left out, inside a field too, and such a key is
    not named: nothing says how far they may go."""
    if reach == PERSONAL:
        return dict(card.data), []
    fits = _fit(card.data, schema.load(CARD_KIND))
    out = {k: v for k, v in fits.items() if reaches(reach_of(k), reach)}
    return out, [k for k in card.data if k in FIELDS and not reaches(reach_of(k), reach)]


def reaches(field_reach: str, reach: str) -> bool:
    """Whether a session at ``reach`` receives what has the reach ``field_reach``."""
    if reach not in REACHES:
        raise ValueError(f"reach {reach!r}: one of {', '.join(REACHES)}")
    return REACHES.index(field_reach) <= REACHES.index(reach)


def content(entry: Entry, reach: str) -> list[dict]:
    """The lines of a section as a session at ``reach`` receives them: none when its class or the reach keeps them."""
    return entry.lines if printable(entry.cls) and reaches(DOSSIER_REACH, reach) else []


def unquoted(doc: Doc, said: list[str]) -> list[str]:
    """The errors or the warnings ``said`` of ``doc`` without a quote of its file: what ``brain owner check`` tells of a
    section, to a session of any reach."""
    return list(dict.fromkeys(doc.about.get(e, ("", e))[1] for e in said))


def errors_at(doc: Doc, reach: str) -> list[str]:
    """The errors of ``doc`` as a session at ``reach`` may read them. Below ``personal`` none quotes the file, and those
    of a card's field left out are one line that names none."""
    if reach == PERSONAL:
        return doc.errors
    out, kept = [], False
    for e in doc.errors:
        name, placed = doc.about.get(e, ("", e))
        if name and not reaches(reach_of(name), reach):
            kept = True
        elif placed not in out:
            out.append(placed)
    return out + ([f"{CARD}: an error in what this reach does not receive (brain owner check says it)"] if kept else [])


def _fit(value, sub: dict):
    """``value`` as far as the schema ``sub`` knows it: a key it does not name and a value it refuses are left out
    (:data:`_DROP` for ``value`` itself)."""
    if isinstance(value, dict) and sub.get("type") == "object":
        kept = {k: _fit(v, sub["properties"][k]) for k, v in value.items() if k in sub["properties"]}
        return {k: v for k, v in kept.items() if v is not _DROP}
    if isinstance(value, list) and sub.get("type") == "array":
        return [v for v in (_fit(v, sub["items"]) for v in value) if v is not _DROP]
    broken: list[str] = []
    schema._validate(value, sub, sub, "", broken)
    return _DROP if broken else value


def render(data: dict) -> list[str]:
    """The card's fields as text, one line per value (the envelope left out)."""
    out: list[str] = []
    for name, value in data.items():
        if name in ENVELOPE:
            continue
        if isinstance(value, dict):
            out.append(f"{name}:")
            out += [f"  {k}: {_flat(v)}" for k, v in value.items()]
        elif isinstance(value, list):
            out.append(f"{name}:")
            out += [f"  - {_flat(v)}" for v in value]
        else:
            out += [f"{name}: {line}" if i == 0 else f"  {line}" for i, line in enumerate(str(value).splitlines())]
    return out


def _flat(value) -> str:
    if isinstance(value, dict):
        return ", ".join(f"{k}: {_flat(v)}" for k, v in value.items())
    if isinstance(value, list):
        return "; ".join(map(_flat, value))
    return " ".join(str(value).split())


# --- the check ----------------------------------------------------------------------------------------------------

def _day(value) -> date | None:
    try:
        return date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def is_day(value) -> bool:
    """Whether ``value`` is a day as the schemas write it, YYYY-MM-DD."""
    return isinstance(value, str) and bool(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value)) and bool(_day(value))


def today() -> date:
    """The day it is for the owner, in this machine's time zone: the one a change writes and a check compares with."""
    return faults.now().astimezone().date()


def _priority_day(data: dict) -> date | None:
    """The day the card says its priority was set; None without a priority or a valid day."""
    pri = data.get("priority")
    return _day(pri["set"]) if isinstance(pri, dict) and is_day(pri.get("set")) else None


def stale_priority(data: dict, today: date) -> int | None:
    """The days since the priority was set when they pass :data:`STALE_DAYS`, else None."""
    day = _priority_day(data)
    age = (today - day).days if day else 0
    return age if age > STALE_DAYS else None


def _ahead(day: date | None, today: date) -> bool:
    """Whether ``day`` is to come, tomorrow left out: it has begun on a machine further east."""
    return day is not None and (day - today).days > 1


def _stale(data: dict, today: date) -> list[str]:
    age, day = stale_priority(data, today), _priority_day(data)
    if age is None and not _ahead(day, today):
        return []
    when = f"set on {day}, in the future" if age is None else f"set {age} days ago (over {STALE_DAYS})"
    return [f"{CARD}: the priority was {when}: the owner confirms it (brain owner set priority.set today) or sets the "
            "next one (priority.now); a session asks before it pushes back"]


def check_lines(root: Path, today: date) -> list[str]:
    """What ``brain check`` warns of: a priority that is stale or set in the future, or one whose age is not known
    (a card that cannot be read, no valid day). The rest is ``brain owner check``'s."""
    card = read_card(root)
    if card.present and not card.data:
        return [f"{CARD}: not read, so nothing says how old its priority is (brain owner check says why)"]
    if "priority" in card.data and _priority_day(card.data) is None:
        mend = "brain owner set priority.set today; " if isinstance(card.data["priority"], dict) else ""
        return [f"{CARD}: its priority has no valid day it was set, so nothing says how old it is ({mend}brain owner "
                "check says what is wrong)"]
    return _stale(card.data, today)


def check_card(root: Path, today: date) -> Doc:
    """The card with every error and warning of ``brain owner check``."""
    doc = read_card(root)
    if not doc.data:
        return doc
    data = doc.data
    doc.errors += _person(data.get("person"), root) + amounts(data.get("constraints"))
    doc.warnings += _stale(data, today)
    updated = _day(data.get("updated"))
    if _ahead(updated, today):
        doc.warnings.append(f"{CARD}: updated {updated} is in the future")
    doc.warnings += _sources(data.get("sources"), updated, doc.file.parents[len(Path(CARD).parts) - 1])
    size = len(render(data))
    if size > CARD_LINES:
        doc.warnings.append(f"{CARD}: {size} lines once rendered (over {CARD_LINES}): it is read at every session "
                            "start, move facts to a section of the dossier")
    return doc


def _person(person, root: Path) -> list[str]:
    """An error when members.yaml holds no such person (a brain without one has no person ids to compare)."""
    members = identity.load(root)
    if members is None or not isinstance(person, str):
        return []
    known = {identity._id(p) for p in identity._list(members.data, "people")}
    return [] if person in known else [f"{CARD}: person {person!r} is no person_id of {identity.FILE}"]


def amounts(constraints) -> list[str]:
    rows = constraints if isinstance(constraints, list) else []
    return [f"{CARD}: constraints[{i}] holds an amount of money: write the rule it gives, the figure stays in its "
            "section" for i, c in enumerate(rows) if isinstance(c, str) and _AMOUNT.search(c)]


def _sources(sources, updated: date | None, base: Path) -> list[str]:
    """The sources read after the card was last updated, and those that changed since they were read (a file found on
    this machine; a URL or another machine's path is not judged)."""
    out = []
    for i, s in enumerate(sources if isinstance(sources, list) else []):
        read = _day(s.get("read")) if isinstance(s, dict) else None
        if read is None:
            continue
        if updated and read > updated:
            out.append(f"{CARD}: sources[{i}] was read on {read}, after the card's update of {updated}")
        moved = _changed(str(s.get("ref") or ""), base)
        if moved and moved > read:
            out.append(f"{CARD}: sources[{i}] changed on {moved}, after it was read on {read}: read it again")
    return out


def _changed(ref: str, base: Path) -> date | None:
    """The day a source's file last changed: its last commit's, else (not in git, or changed and not committed) its
    own; None when ``ref`` is no file here."""
    if "://" in ref:
        return None
    try:
        f = base / Path(ref.partition("#")[0]).expanduser()   # an absolute path replaces base
        if not f.is_file():
            return None
        said = _git(f.parent, "log", "-1", "--format=%cs", "--", f.name).strip()
        dirty = _git(f.parent, "status", "--porcelain", "--", f.name).strip()
        return _day(said) if said and not dirty else date.fromtimestamp(f.stat().st_mtime)
    except (OSError, RuntimeError, ValueError):   # RuntimeError: ~ with no home
        return None


def _git(folder: Path, *args: str) -> str:
    """git's output in ``folder``; '' when it fails (no git, no repo)."""
    try:
        r = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, timeout=20, check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else ""


def check_dossier(root: Path) -> list[Entry]:
    """The sections with every error of ``brain owner check``: a confidential section that holds something and that git
    tracks in clear among them (its class never goes to a git remote unsealed). A sealed section whose clear file is
    gone from the folder but not from git counts too."""
    entries = read_dossier(root)
    held = [] if unread(entries) else [e for e in entries if not printable(e.cls) and e.state != "empty"]
    tracked = set(_git(Path(root), "ls-files", "-z", "--", DOSSIER).split("\0")) if held else set()
    for e in held:
        name = f"{DOSSIER}/{e.id}.yaml"
        if name in tracked:
            e.doc.errors.append(f"{name}: {e.cls}, tracked by git in clear: seal it and commit the sealed file alone "
                                "(docs/owner.md)")
    return entries


def _is_stray(f: Path, base: Path) -> bool:
    """Whether ``f``, under the dossier's folder ``base``, is a file nothing there reads."""
    if os.path.isdir(f) and not f.is_symlink():
        return False
    return not (f.parent == base and _there(f) and (_section_of(f) or _README.fullmatch(f.name)))


def strays(root: Path) -> list[str]:
    """An error for the files of the dossier's folder, at any depth, that are neither a section's, in clear or sealed,
    nor a README: nothing reads nor judges them. A name is given only when it is a section's in another spelling
    (``health.yml``) or one of git's own files: any other may say something of the owner."""
    base = Path(root) / DOSSIER
    names = [f.name if f.parent == base else "" for f in sorted(base.rglob("*")) if _is_stray(f, base)] \
        if os.path.isdir(base) else []   # os.path: False, never an error
    known = [n for n in names if _NEAR.fullmatch(n)]
    gits = [n for n in names if n in _GIT_FILES]
    rest = len(names) - len(known) - len(gits)
    out = [f"{DOSSIER}/{n}: no section's file, so nothing judges it: a section is <id>.yaml, or <id>.yaml.age sealed"
           for n in known]
    out += [f"{DOSSIER}/{n}: no section's file: move it one folder up, to {FOLDER}/" for n in gits]
    return out + ([f"{DOSSIER}/: {rest} other file(s) that are no section's, no sealed one and no README (their names "
                   "are not printed): move them out"] if rest else [])


def check(root: Path, today: date) -> tuple[Doc, list[Entry], list[str]]:
    """(the card, the sections, the errors on the dossier's other files), as ``brain owner check`` reads them."""
    return check_card(root, today), check_dossier(root), strays(root)
