"""The owner's card and dossier (wi-brain-owner-format; docs/owner.md): what a brain's sessions know of its owner, in two
layers. The engine holds the formats, the frozen vocabulary and the reads; every value stays in the owner's own repos.

- **The card**, ``notes/owner/card.yaml`` in the personal brain (``schemas/owner-card.schema.json``, v 1): the level,
  the way of working, the priority of the moment, the push-back's state, the goals, the constraints and the sources.
  Each top-level field has a data class and a **reach** (:data:`FIELDS`), which says which sessions receive it:
  ``everywhere`` (any session on the owner's machines, an employer's project included), ``own`` (the sessions of the
  owner's own spheres and of folders the registry does not know), ``personal`` (the personal sphere's only). A session
  receives its own reach's fields and those of the wider ones before it (:func:`received`). A field or a key this
  engine does not know has no known reach: it is kept in the file and shown at ``personal`` only.
- **The dossier**, ``notes/owner/dossier/<section>.yaml`` (``schemas/owner-dossier.schema.json``, v 1), one file per
  section, read on demand, never injected. :data:`SECTIONS` is the frozen list: each section's id (one may be added,
  none renamed), its floor class and the Anthropos extension it maps to. One file per section, so that each takes its
  own data class and a confidential one is sealed alone (``<section>.yaml.age``). A section without a file is empty.

A section's class is its floor or the stricter one its file declares (:func:`class_of`); a section this engine does not
know, or a class it cannot read, counts as confidential. The lines of a confidential section are never printed: what a
command prints, a cloud model may read.

:func:`check` (``brain owner check``) judges both: errors (the schemas, a person that ``members.yaml`` does not hold, an
amount of money in a constraint, a class under its floor, a confidential section's lines tracked by git in clear, a
secret), then warnings (a priority older than :data:`STALE_DAYS` days, a source that moved since the card, a card too
long to be read at every session start). Zero token; it writes nothing.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from . import config, graph, identity, schema, secretscan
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
KEYS = {"document": ("v", "reaches", "fields", "sections"), "field": ("class", "reach"),
        "section": ("id", "title", "floor", "anthropos")}   # brain owner sections --json's keys

# an amount of money: a sign or a currency's code beside digits, or a k after them ("55k")
_AMOUNT = re.compile(r"(?i)[€$£]\s*\d|\d[\d\s.,]*(?:[€$£]|k\b|(?:k\s*)?(?:eur|usd|gbp|chf|euros?|dollars?|pounds?)\b)")


@dataclass
class Doc:
    """A file of the card or the dossier as read: its data ({} when it cannot be trusted), whether it is there, what
    it breaks and what it only warns of. ``unknown``: the dotted paths of the keys this engine does not know."""
    file: Path
    present: bool = False
    data: dict = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    unknown: set[str] = field(default_factory=set)


@dataclass
class Entry:
    """A section of the dossier on disk: its id, its class, its state (``empty``: no file or no line; ``open``: lines
    in clear; ``sealed``: a sealed file alone; ``unread``: a file this engine cannot read) and its file."""
    id: str
    cls: str
    state: str
    doc: Doc

    @property
    def lines(self) -> list[dict]:
        rows = self.doc.data.get("lines")
        return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


# --- the vocabulary -----------------------------------------------------------------------------------------------

def vocabulary() -> dict:
    """What a program outside the engine reads (``brain owner sections --json``, the contract ``owner-sections``): the
    reaches, each field's class and reach, each section with its floor and its Anthropos extension (null: none)."""
    return {"v": V, "reaches": list(REACHES),
            "fields": {name: {"class": cls, "reach": reach} for name, (cls, reach) in FIELDS.items()},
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


def printable(cls: str) -> bool:
    """Whether a section's lines may be printed: below confidential only."""
    return RANK.get(cls, RANK[CONFIDENTIAL]) < RANK[CONFIDENTIAL]


# --- reading ------------------------------------------------------------------------------------------------------

def card_file(root: Path) -> Path:
    """The card, beside the brain's config.json, else at ``root``."""
    cfg = config.load(root)
    return (cfg.file.parent if cfg.file else Path(root)) / CARD


def _pushback(data: dict) -> dict:
    """``data`` with a bare YAML ``on`` or ``off`` (read as a boolean) back as the word the owner wrote."""
    push = data.get("pushback")
    if isinstance(push, dict) and isinstance(push.get("state"), bool):
        return {**data, "pushback": {**push, "state": "on" if push["state"] else "off"}}
    return data


def _load(f: Path, kind: str, name: str) -> Doc:
    """The file ``f`` read and judged against its schema; ``data`` stays {} when it is no document of this format (not
    YAML, no mapping, a newer ``v``)."""
    if not f.is_file():
        return Doc(f)
    doc = Doc(f, present=True)
    try:
        text = f.read_text(encoding="utf-8-sig")
        data = graph.load_yaml(text)
    except (OSError, ValueError, OverflowError, RecursionError, graph._yaml().YAMLError) as exc:
        doc.errors.append(f"{name}: not readable YAML ({type(exc).__name__})")   # never its text: it may be private
        return doc
    if not isinstance(data, dict):
        doc.errors.append(f"{name}: a mapping, got {type(data).__name__}")
        return doc
    refused = schema.newer(name, data.get("v"), schema.known_v(kind))
    if refused:   # its keys may mean something else: none is read
        doc.errors.append(refused)
        return doc
    doc.data = _pushback(identity.plain(data))
    doc.errors += [f"{name}: {e}" for e in schema.validate(kind, doc.data, schema.READ)[0]]
    doc.unknown = {p.removeprefix(f"{kind}.") for p in schema.unknown_fields(kind, doc.data)}
    # "- a fact: its detail" is a key in YAML: a confidential section's unknown keys are placed, never named
    quiet = kind == DOSSIER_KIND and not printable(class_of(f.stem, doc.data.get("class")))
    for said in sorted({f"an unknown field in {p.partition('.')[0] if '.' in p else 'the file'} (its name is not "
                        "printed)" if quiet else f"unknown field {p!r}" for p in doc.unknown}):
        doc.errors += schema.tolerate(f"{name}: {said}", notes=doc.warnings)
    doc.errors += [f"{name}:{n}: looks like a secret ({what}): it goes to a keystore"
                   for n, what in secretscan.scan_lines(text)]
    return doc


def read_card(root: Path) -> Doc:
    return _load(card_file(root), CARD_KIND, CARD)


def read_dossier(root: Path) -> list[Entry]:
    """Every section, in the frozen order, then those a newer brain added; ``root`` is the repo that holds the
    dossier."""
    base = Path(root) / DOSSIER
    names = {_section_of(f) for f in base.iterdir() if f.is_file()} - {""} if base.is_dir() else set()
    return [_entry(base, sid) for sid in (*BY_ID, *sorted(names - set(BY_ID)))]


def _section_of(f: Path) -> str:
    """The section a file of the dossier's folder is named after ('' for any other file)."""
    name = f.name
    for suffix in SEALED_SUFFIXES:
        name = name.removesuffix(suffix)
    return name.removesuffix(".yaml") if name.endswith(".yaml") else ""


def _entry(base: Path, sid: str) -> Entry:
    f, name = base / f"{sid}.yaml", f"{DOSSIER}/{sid}.yaml"
    doc = _load(f, DOSSIER_KIND, name)
    if not doc.present:
        sealed = next((s for x in SEALED_SUFFIXES if (s := base / f"{sid}.yaml{x}").is_file()), None)
        return Entry(sid, floor(sid), "sealed", Doc(sealed)) if sealed else Entry(sid, floor(sid), "empty", doc)
    entry = Entry(sid, class_of(sid, doc.data.get("class")), "open" if doc.data else "unread", doc)
    if entry.state == "open" and not entry.lines:
        entry.state = "empty"
    _judge(entry, name)
    return entry


def _judge(entry: Entry, name: str) -> None:
    """The errors of a section's file beyond its schema: its name, its class, its lines, a section unknown here."""
    doc, sid, declared = entry.doc, entry.id, entry.doc.data.get("class")
    if doc.data and doc.data.get("section") not in (None, sid):
        doc.errors.append(f"{name}: its section key names another section: a file is named after its section")
    if isinstance(declared, str) and RANK.get(declared, 0) < RANK[floor(sid)]:
        doc.errors.append(f"{name}: class {declared} is under the section's floor, {floor(sid)}")
    doc.errors += [f"{name}: lines[{i}] holds neither a text nor a ref" for i, r in enumerate(entry.lines)
                   if not r.get("text") and not r.get("ref")]
    if sid not in BY_ID:
        doc.errors += schema.tolerate(f"{name}: {sid!r} is not a section this engine knows (brain owner sections)",
                                      notes=doc.warnings)


# --- the reach ----------------------------------------------------------------------------------------------------

def reach_of(name: str) -> str:
    """The reach of a card's field; the narrowest for one this engine does not know."""
    return FIELDS[name][1] if name in FIELDS else PERSONAL


def received(card: Doc, reach: str) -> tuple[dict, list[str]]:
    """(the card as a session at ``reach`` receives it, the names of the fields left out). A key this engine does not
    know, inside a field too, is left out below ``personal``: nothing says how far it may go."""
    if reach not in REACHES:
        raise ValueError(f"reach {reach!r}: one of {', '.join(REACHES)}")
    rank = REACHES.index(reach)
    out = {k: v for k, v in card.data.items() if REACHES.index(reach_of(k)) <= rank}
    if reach != PERSONAL:
        out = {k: _known(v, k, card.unknown) for k, v in out.items()}
    return out, [k for k in card.data if k not in out]


def _known(value, path: str, unknown: set[str]):
    """``value`` without the keys whose dotted path (schema.field_path) is in ``unknown``."""
    if isinstance(value, dict):
        return {k: _known(v, f"{path}.{k}", unknown) for k, v in value.items() if f"{path}.{k}" not in unknown}
    if isinstance(value, list):
        return [_known(v, f"{path}[{i}]", unknown) for i, v in enumerate(value)]
    return value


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


def stale_priority(data: dict, today: date) -> int | None:
    """The days since the priority was set when they pass :data:`STALE_DAYS`, else None."""
    pri = data.get("priority")
    day = _day(pri.get("set")) if isinstance(pri, dict) else None
    age = (today - day).days if day else 0
    return age if age > STALE_DAYS else None


def check_card(root: Path, today: date) -> Doc:
    """The card with every error and warning of ``brain owner check``."""
    doc = read_card(root)
    if not doc.data:
        return doc
    data = doc.data
    doc.errors += _person(data.get("person"), root) + _amounts(data.get("constraints"))
    age = stale_priority(data, today)
    if age is not None:
        doc.warnings.append(f"{CARD}: the priority was set {age} days ago (over {STALE_DAYS}): confirm it or set the "
                            "next one; a session asks before it pushes back")
    updated = _day(data.get("updated"))
    if updated and updated > today:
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
    known = {p.get("person_id") for p in members.data.get("people") or [] if isinstance(p, dict)}
    return [] if person in known else [f"{CARD}: person {person!r} is no person_id of {identity.FILE}"]


def _amounts(constraints) -> list[str]:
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
    """The sections with every error of ``brain owner check``: a confidential section's lines that git tracks in clear
    among them (its class never goes to a git remote unsealed)."""
    entries = read_dossier(root)
    held = [e for e in entries if e.doc.present and not printable(e.cls) and e.state != "empty"]
    tracked = set(_git(Path(root), "ls-files", "-z", "--", DOSSIER).split("\0")) if held else set()
    for e in held:
        name = f"{DOSSIER}/{e.id}.yaml"
        if any(t == name or t.endswith(f"/{name}") for t in tracked):
            e.doc.errors.append(f"{name}: {e.cls}, tracked by git in clear: seal it and commit the sealed file alone "
                                "(docs/owner.md)")
    return entries


def check(root: Path, today: date) -> tuple[Doc, list[Entry]]:
    return check_card(root, today), check_dossier(root)
