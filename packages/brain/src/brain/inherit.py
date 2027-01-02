"""What a node of the scope tree hands down: one table, one fold (wi-brain-scope-inheritance, spec-brain-scope-resolver).

A setting written on a node of the tree (brain.scopes: a container of ``scopes.yaml``, a project of ``projects.yaml``)
holds for everything under it. How two levels combine is the setting's own nature, declared once in :data:`KEYS`:

- ``tighten``: a guard. A lower node only makes it stricter; a looser value is ignored, never an error. "Stricter" is
  the key's ``order``: ``min`` (the smallest number), ``rank`` (the lowest of an ordered list), ``bans`` (a set that
  only grows), ``allow-set`` (a set that only shrinks), ``remainder`` (the smallest of what each level has left);
- ``floor``: the strictest class along the chain;
- ``nearest``: a preference. The closest node that says something wins;
- ``stack``: every level's, root first;
- ``union``: every level's, together; a name given twice is refused, or, for the never-grantable categories, added to.

A node may ``lock`` a preference (nearest, stack, union): what is under it no longer changes it. A guard is never
locked, it tightens by nature.

**The layers**, in this one order: the engine's constant; the brain's own file (``config.json``, ``permissions.yaml``),
which *replaces* the engine's value, being the owner's word; each ancestor from the root down; the project's own entry.
:func:`fold` is pure: layers in, an :class:`Effective` out, with one step per layer that says what it asked and what
came of it (:data:`EFFECTS`). :func:`effective` reads the files and folds; ``brain scope explain`` prints it.

**What is applied today.** The class floor and the facets, as before, and the usage caps (``usage``: brain.governor),
once ``scopes.yaml`` is at ``v: 2``. :attr:`Key.since` names the release from which a key is read along the chain, ''
while it is not: such a setting is refused on a node (:func:`container_errors`), since a guard accepted and applied by
nobody is worse than none. At ``v: 1`` a container holds no setting and a project's own ``usage``, ``notify`` and
``audit`` hold for that project alone. An older engine refuses ``v: 2`` in its check and passes over the settings in its
hooks, so a node may hold one only when config.json's ``engine.min`` names an engine that reads it (:func:`gate_errors`).

Every key of config.json has a nature: a :class:`Key`, or a pattern of :data:`OUTSIDE` with the reason why the tree does
not carry it. tests/test_inherit.py holds that, so a new config key states its own.
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

from . import config, graph, paths, permissions, projects, scopes

TIGHTEN, FLOOR, NEAREST, STACK, UNION = "tighten", "floor", "nearest", "stack", "union"
LOCKABLE = (NEAREST, STACK, UNION)
# what a layer's value became: default (the engine's), set (the first value, or the brain's own file's), tightened,
# added (it widens: access, recipients, channels), same, replaced, ignored (looser, or not read), locked, invalid
EFFECTS = ("default", "set", "tightened", "added", "same", "replaced", "ignored", "locked", "invalid")
ENGINE, ROOT = "engine", scopes.GLOBAL
SETTINGS_V = 2   # the v of scopes.yaml from which a container holds settings and a project's reach what is under it
CAP = ("a start below this node is refused while that many run on this machine: the count is the machine's, not the "
       "node's")
CHANNELS = ("the channels' names are shared: a project may already route to a channel any other project declares "
            "(brain notify lists them)")


@dataclass(frozen=True)
class Key:
    """One setting of the tree. ``name``'s ``*`` is resolved leaf by leaf (``notify.levels.*``)."""
    name: str
    merge: str
    order: str = ""
    root: str = ""        # where the brain itself holds it: a dotted path of config.json, or permissions.yaml#never
    guard: bool = False   # it protects something: never locked
    own: bool = False     # a project's own entry is read today
    bad: str = "skip"     # a value it cannot read: skip (the chain's holds), closed (the strictest, `closed`)
    closed: object = None
    since: str = ""       # the release from which it is read along the chain; '' not yet
    waits: str = ""       # the item that will read it, when the next slices of this one do not
    note: str = ""        # what the value means, or what else has a say


SELF = "wi-brain-scope-inheritance"
KEYS: tuple[Key, ...] = (
    Key("usage.sessions", TIGHTEN, "min", "usage.guard.sessions", guard=True, own=True, since="0.15.0", note=CAP),
    Key("usage.brainstorms", TIGHTEN, "min", "usage.guard.brainstorms", guard=True, own=True, since="0.15.0", note=CAP),
    Key("usage.warn", TIGHTEN, "min", "usage.guard.warn", guard=True, own=True, since="0.15.0"),
    Key("usage.critical", TIGHTEN, "min", "usage.guard.critical", guard=True, own=True, since="0.15.0"),
    Key("automation.levels.*", TIGHTEN, "rank", "automation.levels.*", guard=True, bad="closed", closed="manual",
        note="the machine's own file may lower it further: brain automation explain"),
    Key("never", UNION, "bans", "permissions.yaml#never", guard=True),
    Key("classes.floor", FLOOR, "rank", guard=True, own=True, since="0.4.0"),
    Key("perimeter", NEAREST, own=True, since="0.12.0"),
    Key("distribution", NEAREST, own=True, since="0.12.0"),
    Key("brief.classes.*.model", NEAREST, root="brief.classes.*.model"),
    Key("brief.classes.*.effort", NEAREST, root="brief.classes.*.effort"),
    Key("brief.classes.*.budget", NEAREST, root="brief.classes.*.budget"),
    Key("brief.ceiling", TIGHTEN, "rank", "brief.ceiling", note="it warns, it refuses nothing"),
    Key("brief.agent_models.*", NEAREST, root="brief.agent_models.*"),
    Key("notify.channels", UNION, own=True, note=CHANNELS),
    Key("notify.levels.*", NEAREST, own=True),
    Key("notify.decisions", NEAREST, own=True),
    Key("notify.throttle", NEAREST, own=True),
    Key("notify.quiet_hours", NEAREST, own=True, note="critical passes; the machine's own quiet adds to it"),
    Key("wave_plan.max_items", NEAREST, root="wave_plan.max_items"),
    Key("wave_plan.max_points", NEAREST, root="wave_plan.max_points"),
    Key("wave_plan.starvation_share", NEAREST, root="wave_plan.starvation_share"),
    Key("audit.max_lines", NEAREST, own=True),
    Key("audit.complexity", NEAREST, own=True),
    Key("language", NEAREST),
    Key("capabilities.forbid", TIGHTEN, "bans", guard=True, waits="wi-brain-scope-adoption-state"),
    Key("capabilities.require", UNION, waits="wi-brain-scope-adoption-state"),
    Key("budgets", TIGHTEN, "remainder", guard=True, waits="a spend counted per node"),
    Key("providers", TIGHTEN, "allow-set", guard=True, bad="closed", closed=(), waits="a reader of the allowed providers"),
    Key("notes_home", NEAREST, waits="wi-brain-notes-capture"),
    Key("notes_share", TIGHTEN, "allow-set", guard=True, waits="wi-brain-notes-capture"),
)

# Settings that follow the tree with a reader of their own: their merge, and the command that explains them.
ELSEWHERE: dict[str, tuple[str, str]] = {
    "permissions": (TIGHTEN, "brain permissions --explain RULE"),
    "rules": (STACK, "brain lint rules"),
    "vault.recipients": (UNION, "brain vault"),
    "access": (UNION, "brain access"),
}

# The settings that follow the tree today, read by brain.scopes itself
FOLLOWED = ("classes.floor", *projects.FACETS)

# The names a node may write, by their top word. PLANNED: applied from a later slice of this item; LATER: when another
# item reads them; RETIRED: reserved once, never read, each with the place to write instead.
PLANNED = ("usage", "automation", "never", "notify", "brief", "wave_plan", "audit", "lock", "language")
LATER = ("capabilities", "budgets", "providers", "notes_home", "notes_share")
RETIRED = {"quiet": "write notify: {quiet_hours: \"HH:MM-HH:MM\"} on each project, in projects.yaml",
           "rules": "write the rules in source/rules/scopes/<id>.md, with scope: <id>",
           "members": "write the person's memberships in members.yaml, with scope: <id>"}
NODE_SETTINGS = frozenset((*PLANNED, *LATER, *RETIRED))

_OWN = "the brain's own, one value for every node"
# {a pattern of config.json's dotted keys: why the tree does not carry it}
OUTSIDE: dict[str, str] = {
    "v": "the format's version",
    "usage.plans": "the account's", "usage.accounts": "the account's", "usage.prices": "the providers' prices",
    "usage.master_budget": "one coordinator serves many nodes",
    "usage.guard.*": "the machine's memory and the account's quota",
    "automation.v": "the section's version", "automation.archive_scope": _OWN,
    "brief.done": _OWN, "brief.never": _OWN, "brief.after_merge": _OWN,
    "scopes": "where the tree itself is read", "registry": "where the projects are read",
    "scope_types": "the tree's own vocabulary", "grades": "the vocabulary of brain access",
    "classes.stores": "each store's class; a node's floor binds it (classes.floor)",
    "audit.*": "how strict the brain's own check is",
    "guards.*": "read before the project is known, or the machine's", "floor.*": "the machine's locked floor",
    "run_modes.*": "one night crosses projects", "night.*": "one night crosses projects",
    "public.*": "derived from the class floor, and the brain's own", "merge.*": "its axis is the repo",
    "hosts": "the machines'", "power.*": "the machine's", "ipc.*": "the machine's", "tier.*": "the machine's profile",
    "inventory.*": "the machines'", "typologies": "one catalogue per brain",
    **{f"{k}*": _OWN for k in (
        "identity", "rules", "source", "memory", "knowledge", "records", "template", "engine", "adapters", "secrets",
        "probes", "moved", "branches", "tidy", "features", "modules", "views", "overlap", "hints", "projects",
        "compiled", "vault", "spool", "storage", "session_archive", "integrity", "coordination")},
}


class _Absent:
    """No value: a key that is absent, or null. ``[]`` and ``""`` are values."""

    def __repr__(self) -> str:
        return "ABSENT"


ABSENT = _Absent()


@dataclass(frozen=True)
class Layer:
    """What one level says of a key. ``root``: the brain's own file, whose value replaces. ``lock``: it locks the key
    for what is under it. ``fault``: why its value cannot be read; ``faults``: what is wrong in a part of it, the rest
    being read; ``unread``: why this engine passes over it."""
    node: str
    where: str
    value: object = ABSENT
    root: bool = False
    lock: bool = False
    fault: str = ""
    faults: tuple[str, ...] = ()
    unread: str = ""
    why: str = ""


@dataclass(frozen=True)
class Step:
    node: str
    where: str
    value: object
    effect: str
    why: str = ""


@dataclass
class Effective:
    """A key's value on a node, and how it came to be. ``problems``: the faults met; ``unknown``: the keys of the chain
    this engine does not know; ``stale``: why the chain could not be read to the root ('' when it was); ``notes``."""
    key: Key
    name: str
    value: object = None
    steps: list[Step] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    stale: str = ""
    scope: str = ROOT
    closing: Step | None = None   # the unreadable value that closed the guard, when it moved the value
    reader: Step | None = None    # the level the key's one reader names, when it has one (the class floor)

    @property
    def source(self) -> Step | None:
        """The layer that set the value: the last whose effect moved it, one that closed a guard included."""
        moved = ("default", "set", "tightened", "added", "replaced")
        return self.reader or next((s for s in reversed(self.steps) if s.effect in moved or s is self.closing), None)

    def as_dict(self) -> dict:
        """What ``brain scope explain --json`` prints: the engine's own document, which may change."""
        def step(s: Step) -> dict:
            out = {"node": s.node, "where": s.where, "value": shown(self.key, s.value), "effect": s.effect}
            return {**out, "why": s.why} if s.why else out
        return {"v": 1, "key": self.name, "scope": self.scope, "merge": self.key.merge, "order": self.key.order or None,
                "value": shown(self.key, self.value), "stale": self.stale or None, "unknown": self.unknown,
                "problems": self.problems, "notes": self.notes, "steps": [step(s) for s in self.steps]}


# --- the fold: pure -------------------------------------------------------------------------------------------------

def ranks(key: Key) -> tuple[str, ...]:
    """The ordered words of a ``rank`` key, the strictest first."""
    from . import brief, classes, gestures
    if key.name == "classes.floor":
        return tuple(reversed(classes.CLASSES))
    return tuple(brief.BUDGETS) if key.name == "brief.ceiling" else tuple(gestures.LEVELS)


def fold(key: Key, layers: list[Layer], name: str = "") -> Effective:
    """``layers``, root to leaf, folded by ``key``'s merge."""
    out = Effective(key, name or key.name)
    value: object = ABSENT
    locked = ""
    for layer in layers:
        given, effect, why = layer.value, "", layer.why
        if layer.unread and given is not ABSENT:
            out.steps.append(Step(layer.node, layer.where, given, "ignored", layer.unread))
            continue
        if layer.fault:
            out.problems.append(f"{layer.node}: {out.name}: {layer.fault}")
            if key.bad != "closed":
                out.steps.append(Step(layer.node, layer.where, _plain(given), "invalid", layer.fault))
                continue
            closed, before = _plain(key.closed), value
            value = closed if value is ABSENT else _combine(key, value, closed, False)[0]
            out.steps.append(Step(layer.node, layer.where, _plain(given), "invalid",
                                  f"{layer.fault}: read as {text(closed)}"))
            if value != before:
                out.closing = out.steps[-1]
            continue
        out.problems += [f"{layer.node}: {out.name}: {f}" for f in layer.faults]
        if given is not ABSENT:
            if locked:
                out.steps.append(Step(layer.node, layer.where, given, "locked", f"{locked} locks it"))
                continue
            if layer.node == ENGINE:
                value, effect = given, "default"
            elif (layer.root and key.name != "never") or value is ABSENT:
                value, effect = given, "same" if value is not ABSENT and value == given else "set"
            else:
                value, effect, said, faults = _combine(key, value, given, layer.root)
                why = why or said
                out.problems += [f"{layer.node}: {out.name}: {f}" for f in faults]
            out.steps.append(Step(layer.node, layer.where, given, effect, why))
        if layer.lock and key.merge in LOCKABLE and not key.guard:
            locked = locked or layer.node
    out.value = None if value is ABSENT else value
    return out


def _combine(key: Key, value, given, root: bool) -> tuple[object, str, str, list[str]]:
    """(the value after ``given``, the effect, why, faults) below the first value."""
    if key.merge == NEAREST:
        return given, "same" if given == value else "replaced", "", []
    if key.merge == STACK:
        return [*value, *given], "added" if given else "same", "", []
    if key.order == "bans" and isinstance(value, dict):
        return _bans(value, given, root)
    if key.order == "bans" or (key.merge == UNION and isinstance(value, (list, tuple))):
        new = [x for x in given if x not in value]
        grown = "tightened" if key.order == "bans" else "added"
        return [*value, *new], grown if new else "same", "", []
    if key.merge == UNION:
        twice = sorted(set(value) & set(given))
        new = {k: v for k, v in given.items() if k not in value}
        return ({**value, **new}, "added" if new else "invalid" if twice else "same", "",
                [f"{k!r} is declared above already: this one is not read" for k in twice])
    if key.order == "allow-set":
        kept = [x for x in value if x in given]
        if len(kept) == len(value):
            return value, *_loose(len(given) > len(value), "a guard never allows more than the level above"), []
        return kept, "tightened", "", []
    at = ranks(key).index if key.order == "rank" else (lambda x: x)
    if at(given) < at(value):
        return given, "tightened", "", []
    beyond = {"min": "above", "remainder": "above", "rank": "looser than"}[key.order]
    return value, *_loose(at(given) > at(value), f"{beyond} {text(value)}: a guard only tightens"), []


def _loose(looser: bool, why: str) -> tuple[str, str]:
    return ("ignored", why) if looser else ("same", "")


NEVER_LISTS = ("why", "find", "names", "deny", "probes")


def _bans(value: dict, given: dict, root: bool) -> tuple[dict, str, str, list[str]]:
    """The never-grantable categories: each level adds its patterns, reasons and rules to a category, and its own
    categories; none is taken away. A category new below the brain's own file brings what finds it and what denies it."""
    out = {k: {f: list(v.get(f) or []) for f in NEVER_LISTS} for k, v in value.items()}
    faults, moved = [], False
    for name, body in given.items():
        missing = [] if root or name in out else [f for f in ("find", "deny") if not body.get(f)]
        if missing:
            faults.append(f"the new category {name!r} has no {' nor '.join(missing)}: it is not read")
            continue
        mine = out.setdefault(name, {f: [] for f in NEVER_LISTS})
        for f in NEVER_LISTS:
            new = [x for x in body.get(f) or [] if x not in mine[f]]
            mine[f] += new
            moved = moved or bool(new)
    return out, "tightened" if moved else "invalid" if faults else "same", "", faults


# --- the values: how they read, how they print ------------------------------------------------------------------------

def _plain(value):
    return None if value is ABSENT else list(value) if isinstance(value, tuple) else value


def text(value) -> str:
    if value is None or value is ABSENT:
        return "nothing"
    if isinstance(value, (list, tuple)):
        return ", ".join(map(str, value)) or "none"
    if isinstance(value, dict) and set(value) == {"count"}:
        return f"{value['count']} declared"
    return str(value) if value != "" else '""'


def text_of(e: Effective) -> str:
    """The value as one line of text."""
    return text(shown(e.key, e.value))


def shown(key: Key, value):
    """A value as a person or a document may see it: a channel holds addresses, so only how many there are; a category
    by its name."""
    if key.name == "notify.channels" and isinstance(value, dict):
        return {"count": len(value)}
    if key.name == "never" and isinstance(value, dict):
        return sorted(map(str, value))
    return _plain(value)


def _number(whole: bool, least: float = 0, most: float | None = None) -> Callable[[object], str]:
    def check(v) -> str:
        ok = isinstance(v, int if whole else (int, float)) and not isinstance(v, bool) and v >= least
        ok = ok and (most is None or v <= most)
        return "" if ok else (f"a {'whole ' if whole else ''}number of {least} or more"
                              + (f", {most} at most" if most is not None else ""))
    return check


def _word(v) -> str:
    return "" if isinstance(v, str) else "a word"


def _words(v) -> str:
    return "" if isinstance(v, list) and all(isinstance(x, str) for x in v) else "a list of words"


def _one_of(options: Callable[[], tuple[str, ...]]) -> Callable[[object], str]:
    return lambda v: "" if isinstance(v, str) and v in options() else f"one of {', '.join(options())}"


def _hours(v) -> str:
    from . import quiet
    if v == "":
        return ""
    try:
        quiet.hours(v)
    except quiet.QuietError:
        return "HH:MM-HH:MM, or an empty text for no quiet hours"
    return ""


def _levels() -> tuple[str, ...]:
    from . import notify
    return tuple(notify.LEVELS)


def _route(v) -> str:
    names = v.get("channels") if isinstance(v, dict) and set(v) <= {"channels", "mode"} else v
    return "a list of channel names" if _words(names) else ""


def _mapping(v) -> str:
    return "" if isinstance(v, dict) and all(isinstance(x, dict) for x in v.values()) else "a mapping of mappings"


_SHARE = _number(False, 0, 0.5)
# what is wrong in a value ('' when nothing), by key; a key without a line waits for its shape
SHAPES: dict[str, Callable[[object], str]] = {
    "usage.sessions": _number(True), "usage.brainstorms": _number(True),
    "usage.warn": _number(False), "usage.critical": _number(False),
    "automation.levels.*": _one_of(lambda: ranks(key_of("automation.levels.*"))),
    "never": lambda v: "" if isinstance(v, dict) else "a mapping of category -> {" + ", ".join(NEVER_LISTS) + "}",
    "classes.floor": _one_of(lambda: ranks(key_of("classes.floor"))),
    "perimeter": lambda v: "" if isinstance(v, str) and v.strip() else "a word",
    "distribution": lambda v: "" if isinstance(v, str) and v.strip() else "a word",
    "brief.classes.*.model": _word, "brief.classes.*.effort": _word, "brief.classes.*.budget": _word,
    "brief.ceiling": _one_of(lambda: ranks(key_of("brief.ceiling"))), "brief.agent_models.*": _word,
    "notify.channels": _mapping, "notify.levels.*": _route, "notify.decisions": _one_of(_levels),
    "notify.throttle": _number(True), "notify.quiet_hours": _hours,
    "wave_plan.max_items": _number(True, 1), "wave_plan.max_points": _number(True, 1),
    "wave_plan.starvation_share": _SHARE, "audit.max_lines": _number(True, 1), "audit.complexity": _number(True, 1),
    "language": lambda v: "" if isinstance(v, str) and re.fullmatch(r"[a-z]{2,3}(-[A-Z]{2})?", v) else
    "a short language tag, fr or en-GB",
    "capabilities.forbid": _words, "capabilities.require": _words, "providers": _words, "notes_share": _words,
    "notes_home": _word,
}


def _never_read(v: dict, root: bool) -> tuple[dict, tuple[str, ...]]:
    """(what brain.permissions reads of a ``never`` section, what is wrong in the rest): a category it cannot read, or
    a field of one, is left out alone. Below the brain's own file, :func:`_bans` says what a new category lacks."""
    out, faults = {}, []
    for name, body in v.items():
        errors = [e.split(": ", 1)[-1] for e in permissions.categories({"never": {name: body}})[1]]
        errors = [e for e in errors if root or "needs its find" not in e]
        faults += errors
        if any(e.startswith(f"never.{name}: ") for e in errors):   # the whole category
            continue
        bad = {f for f in NEVER_LISTS if any(e.startswith(f"never.{name}.{f}: ") for e in errors)}
        out[name] = {k: x for k, x in (body or {}).items() if k not in bad}
    return out, tuple(faults)


def _never_lists(v: dict) -> dict:
    """A ``never`` section with a list under every field, the form :func:`_bans` adds up."""
    def many(x) -> list:
        return [str(y) for y in x] if isinstance(x, list) else [str(x)] if x not in (None, "") else []
    return {str(k): {f: many((body or {}).get(f)) for f in NEVER_LISTS} for k, body in v.items()}


# --- the table, by name -----------------------------------------------------------------------------------------------

def _pattern(name: str) -> re.Pattern:
    """A key's name as a pattern: each ``*`` one word, the last one up to the end of the name."""
    parts = name.split(".")
    return re.compile(r"\.".join("(.+)" if p == "*" and i == len(parts) - 1 else "([^.]+)" if p == "*" else re.escape(p)
                                 for i, p in enumerate(parts)))


def key_of(name: str, keys: tuple[Key, ...] = KEYS) -> Key | None:
    """The key of the table ``name`` is, or is a leaf of."""
    return next((k for k in keys if k.name == name), None) or next(
        (k for k in keys if "*" in k.name and _pattern(k.name).fullmatch(name)), None)


def _fill(pattern: str, key: Key, name: str) -> list[str]:
    """The words of ``pattern`` (a key's ``name`` or ``root``) with the leaf ``name``'s words in place of its ``*``."""
    m = _pattern(key.name).fullmatch(name)
    words = iter(m.groups() if m else ())
    return [next(words, "*") if p == "*" else p for p in pattern.split(".")]


def _at(data, words: list[str]):
    for w in words:
        if not isinstance(data, dict):
            return ABSENT
        data = data.get(w, ABSENT)
    return ABSENT if data is None else data


def nature(entry: str, keys: tuple[Key, ...] = KEYS) -> str:
    """Why config.json's key ``entry`` is, or is not, carried by the tree: its merge, or the reason of
    :data:`OUTSIDE`; '' when nobody said (a test fails on it)."""
    for k in keys:
        if k.root and (k.root == entry or k.root.startswith(f"{entry}.*")):
            return k.merge
    return next((why for pat, why in OUTSIDE.items() if fnmatchcase(entry, pat)), "")


# --- the files --------------------------------------------------------------------------------------------------------

@dataclass
class Source:
    """What the layers are read from: the brain's folder, its config, its tree, and the tree's ``v``."""
    base: Path | None
    cfg: config.Config
    tree: scopes.Tree
    declared: dict        # scopes.yaml's containers as written
    v: int
    at: Path | None = None
    wrong: str = ""                     # why its v is not one this engine reads
    over: config.Config | None = None   # the config.json $BRAIN_CONFIG names beside cfg, for a cap (:func:`_own`)


def source(at: Path | None = None) -> Source:
    """The one brain's files for the folder ``at`` (:func:`brain.paths.brain_dir`)."""
    base = paths.brain_dir(at) or at
    return source_of(config.load(base), base, at)


def source_of(cfg: config.Config, base: Path | None = None, at: Path | None = None) -> Source:
    """The same from a config.json already read. A ``v`` above the one this engine knows gives no setting: brain check
    says which engine reads it."""
    base = base or cfg.root
    data, _, _ = scopes.raw(cfg)
    v = data.get("v")
    nodes = data.get("scopes")
    known = v is None or isinstance(v, int) and not isinstance(v, bool) and v <= scopes.KNOWN_V
    wrong = "" if known else f"{scopes.FILE}: v: {v!r} is not one this engine reads (1 to {scopes.KNOWN_V})"
    return Source(base, cfg, scopes.load(base, cfg), nodes if isinstance(nodes, dict) else {},
                  v if known and v is not None else 1, at, wrong)


def _own(src: Source) -> Source:
    """``src`` as the usage guard reads it: the brain's own files, and the config.json that ``$BRAIN_CONFIG`` names
    beside them, which only lowers a cap (:attr:`Source.over`)."""
    held = config.anchored(src.cfg)
    return src if held is None else dataclasses.replace(source_of(held, src.base, src.at), over=src.cfg)


def handed(names_: list[str], nid: str, src: Source) -> tuple[dict[str, tuple[object, str]], list[str]]:
    """({name: (the value, the node that set it)} of the keys that ``nid``'s ancestors set, what of them cannot be
    read: a chain that stops before the root, a node's value of the wrong shape). Its reader puts them under the brain's
    own value and above the node's, which it reads itself."""
    up, stale = chain(src, nid)
    out: dict[str, tuple[object, str]] = {}
    for name in names_:
        key = key_of(name)
        e = fold(key, [x for n in up for x in _node_layers(key, name, src, n, nid)], name)
        if e.source is not None:
            out[name] = (e.value, e.source.node)
    wrong = [f"{'scope' if src.tree.nodes[n].kind == 'container' else 'project'} {n}: {e}"
             for n in up if src.v >= SETTINGS_V for e in _unreadable(src, n, {x.split('.')[0] for x in names_})]
    return out, ([f"project {nid}: {stale}"] if stale else []) + wrong


def _unreadable(src: Source, nid: str, tops: set[str]) -> list[str]:
    spec = src.tree.nodes[nid].data
    if src.tree.nodes[nid].kind == "container":
        spec = next((v for k, v in src.declared.items() if str(k) == nid), spec)
    if not isinstance(spec, dict):
        return ["a node is a mapping"]
    return [e for top in sorted(tops & set(map(str, spec))) for e in _shape_errors(top, spec[top])]


def chain(src: Source, nid: str) -> tuple[list[str], str]:
    """(``nid``'s ancestors from the root down, why the chain stops before the root: '' when it reaches it)."""
    tree, up, seen = src.tree, [], {nid}
    node = tree.nodes.get(nid)
    while node is not None and node.parent != ROOT:
        parent = tree.canonical(node.parent)
        if parent not in tree.nodes:
            return up[::-1], f"the chain above {nid} stops at {node.parent!r}, no node of the tree"
        if parent in seen:
            return up[::-1], f"the parents of {nid} loop back at {parent}"
        if tree.nodes[parent].kind != "container" and parent in src.declared:
            return up[::-1], f"the chain above {nid} stops at {parent!r}, declared twice: as a project and a container"
        up.append(parent)
        seen.add(parent)
        node = tree.nodes[parent]
    given = node.data.get("parent") if node is not None else None
    if given is not None and not isinstance(given, str):   # read as no parent: what is above it is not known
        return up[::-1], f"the chain above {nid} stops at {node.id}, whose parent is not a node's id"
    return up[::-1], ""


def _read_chain(src: Source, nid: str) -> tuple[list[str], str]:
    """:func:`chain` for a key that follows the tree today (:data:`FOLLOWED`): the ancestors its own reader takes,
    brain.scopes' (``Tree.chain``), so that the explanation says what is applied."""
    tree = src.tree
    up = tree.chain(nid)
    last = tree.nodes.get(up[-1] if up else nid)
    if last is None:
        return up[-2::-1], f"the chain above {nid} stops at {up[-1]!r}, no node of the tree"
    return up[::-1], "" if last.parent == ROOT else f"the parents of {nid} loop back at {last.parent}"


def _engine(key: Key, name: str) -> tuple[object, str]:
    """(the engine's own value, the constant that holds it); ABSENT when the engine sets none."""
    words = _fill(key.name, key, name)
    if words[0] == "usage":
        from . import governor
        return governor.DEFAULTS[words[1]], "governor.DEFAULTS"
    if words[0] == "automation":
        from . import gestures
        a = gestures.automation(words[2])
        return (gestures.effective(a, a.default), "gestures.CATALOGUE") if a else (ABSENT, "")
    if name == "never":
        return ({c.name: {**{f: [] for f in NEVER_LISTS}, "find": [p.pattern for p in c.find.pats],
                          "names": [p.pattern for p in c.names.pats] if c.names else [], "probes": list(c.probes)}
                 for c in permissions.categories({})[0]}, "permissions.NEVER")
    if words[0] == "brief":
        from . import brief
        found = (_at(brief.CLASSES, words[2:]), "brief.CLASSES") if words[1] == "classes" else (
            brief.CEILING, "brief.CEILING") if words[1] == "ceiling" else (
            config.AGENT_MODELS.get(words[2], ABSENT), "config.AGENT_MODELS")
        return found
    if words[0] == "wave_plan":
        from . import lotpolicy
        return getattr(lotpolicy, words[1].upper()), f"lotpolicy.{words[1].upper()}"
    if words[0] == "audit":
        from . import structure
        return structure.DEFAULTS[words[1]], "structure.DEFAULTS"
    if name == "notify.throttle":
        from . import notify
        return notify.THROTTLE, "notify.THROTTLE"
    return ("error", "notify") if name == "notify.decisions" else (ABSENT, "")


def _root_layers(key: Key, name: str, src: Source) -> list[Layer]:
    """What the brain's own files say: config.json's key, or permissions.yaml's never."""
    if key.root == "permissions.yaml#never":
        f = permissions.permissions_file(src.base)
        try:
            data = graph.load_yaml_file(f) if f is not None and f.is_file() else None
        except Exception as exc:  # noqa: BLE001 - said, never raised: the engine's own list still holds
            return [Layer(ROOT, permissions.FILE, root=True, fault=f"not readable YAML ({type(exc).__name__})")]
        return _layer(key, ROOT, permissions.FILE, _at(data, ["never"]), root=True)
    if not key.root:
        return []
    if key.name == "automation.levels.*":
        return _level_layers(key, _fill(key.root, key, name)[2], src)
    if src.cfg.error:
        return [Layer(ROOT, config.FILE, root=True, fault=src.cfg.error)]
    words = _fill(key.root, key, name)
    value = _at(src.cfg.data, words)
    if words[:2] == ["brief", "agent_models"] and value is ABSENT and words[2] in _leaves(src.cfg.data, words[:2]):
        value = ""   # null drops the role: it runs on the session's model
    out = _layer(key, ROOT, config.FILE, value, root=True)
    if words[0] == "usage" and src.over is not None:   # it may lower a cap, never raise it
        out += _layer(key, ROOT, f"{src.over.file.name if src.over.file else config.FILE} of $BRAIN_CONFIG",
                      _at(src.over.data, words))
    return out


def _level_layers(key: Key, gesture: str, src: Source) -> list[Layer]:
    """A gesture's level in config.json as brain.automation reads it (its ``config_layer``: a section it cannot read
    closes every level): capped by the gesture's ceiling, and by the config.json found without $BRAIN_CONFIG when that
    variable names another."""
    from . import automation, gestures
    a = gestures.automation(gesture)
    if a is None:   # a newer engine's gesture, or a typo: brain.automation passes over what the file says of it
        return [Layer(ROOT, config.FILE, "manual", root=True, why="no gesture of this engine's catalogue: read as manual")]

    def one(cfg: config.Config, where: str, root: bool) -> list[Layer]:
        layer = automation.config_layer(cfg)
        if layer.error:
            return [Layer(ROOT, where, root=root, fault=layer.error)]
        given = layer.levels.get(gesture, ABSENT)
        if given is ABSENT and not root:   # the cap is what that file gives, its default included
            given = gestures.effective(a, a.default)
        out = _layer(key, ROOT, where, given, root=root)
        if given is ABSENT or out[0].fault or gestures.effective(a, given) == given:
            return out
        return [Layer(ROOT, where, gestures.effective(a, given), root=root,
                      why=f"{given} is above what this gesture allows")]
    out = one(src.cfg, config.FILE, True)
    anchor = automation.anchor_config(src.cfg)
    if anchor is not None:
        out += one(anchor, f"{config.FILE} found without BRAIN_CONFIG", False)
    return out


def _layer(key: Key, node: str, where: str, value, **more) -> list[Layer]:
    """The layer of ``value``, its shape checked; [] when there is none and nothing else to say."""
    if value is ABSENT:
        return [Layer(node, where, **more)] if more.get("lock") else []
    check = SHAPES.get(key.name)
    fault = check(value) if check is not None else ""
    if not fault and key.name == "never":
        value, faults = _never_read(value, bool(more.get("root")))
        return [Layer(node, where, _never_lists(value), faults=faults, **more)]
    return [Layer(node, where, value, fault=fault, **more)]


def _leaves(data, words: list[str]) -> list[str]:
    found = _at(data, words)
    return [str(k) for k in found] if isinstance(found, dict) else []


def _settings(src: Source, nid: str) -> dict:
    """The mapping a node writes its settings in, a project's ``software:`` keys lifted and its ``notify:`` file read.
    Raises what brain.notify raises on a file it cannot read."""
    node = src.tree.nodes[nid]
    data = node.data if node.kind == "container" else projects.lifted(node.data)
    if node.kind == "project" and isinstance(data.get("notify"), str):
        from . import notify
        p = projects.load(src.base).get(nid)
        data = {**data, "notify": notify._entry(p) if p is not None else None}
    return data


def _node_layers(key: Key, name: str, src: Source, nid: str, target: str) -> list[Layer]:
    node = src.tree.nodes[nid]
    where = scopes.FILE if node.kind == "container" else projects.REGISTRY
    try:
        data = _settings(src, nid) if key.name.startswith(("notify.", "audit.")) else node.data
        data = data if isinstance(data, dict) else {}
    except Exception as exc:  # noqa: BLE001 - a hand-written file: said in the explanation, never raised
        return [Layer(nid, where, fault=" ".join(str(exc).split()))]
    if key.name in projects.FACETS and not {node.kind, src.tree.nodes[target].kind} <= set(scopes.FACET_KINDS):
        return []
    value = _at(data, _fill(key.name, key, name))
    unread = _unread(key, src, node, target)
    if unread:
        return [] if value is ABSENT else [Layer(nid, where, value, unread=unread)]
    return _layer(key, nid, where, value, lock=src.v >= SETTINGS_V and _locks(data.get("lock"), name))


def _unread(key: Key, src: Source, node: scopes.Node, target: str) -> str:
    """Why this engine does not read ``key`` on ``node`` for ``target`` ('' when it does)."""
    if key.name in FOLLOWED:
        return ""
    if node.id == target and node.kind != "container" and key.own:
        return ""
    if src.v < SETTINGS_V and key.name == "notify.channels" and node.id != target:
        return f"{node.id}'s own declaration, not handed down before {scopes.FILE} v: {SETTINGS_V}"
    if src.v < SETTINGS_V:
        return (f"{node.id}'s own: it reaches nothing under it" if node.id != target and key.own else "not read here") \
            + f" before {scopes.FILE} v: {SETTINGS_V}"
    return "" if key.since else f"this engine does not apply it along the tree yet ({key.waits or SELF})"


def _locks(names, name: str) -> bool:
    return isinstance(names, list) and any(isinstance(n, str) and (name == n or name.startswith(f"{n}.")) for n in names)


def _floor(out: Effective, src: Source) -> None:
    """The class floor has one reader, brain.scopes.floor: its value and the node it names are the answer, the steps
    only say what each level asked."""
    cls, nid = scopes.floor(src.tree, out.scope)
    node = src.tree.nodes.get(nid)
    step = next((s for s in out.steps if s.node == nid and s.value == cls), None)
    if cls and step is None:
        step = Step(nid or out.scope, scopes.FILE if node is None or node.kind == "container" else projects.REGISTRY, cls,
                    "set", "as brain.scopes reads the floor")
        out.steps.append(step)
    out.value, out.reader = cls or None, step


def effective(name: str, scope: str, src: Source, keys: tuple[Key, ...] = KEYS) -> Effective:
    """``name``'s value on the node ``scope`` (``global``: the brain itself), read from ``src``. KeyError when the
    table has no such key."""
    key = key_of(name, keys)
    if key is None or "*" in name:
        raise KeyError(name)
    if key.name.startswith("usage."):
        src = _own(src)
    value, constant = _engine(key, name)
    layers = [] if value is ABSENT else [Layer(ENGINE, constant, value)]
    layers += _root_layers(key, name, src)
    stale = ""
    if scope != ROOT:
        up, stale = (_read_chain if name in FOLLOWED else chain)(src, scope)
        for nid in [*up, scope]:
            layers += _node_layers(key, name, src, nid, scope)
        if stale and key.bad == "closed" and key.since and src.v >= SETTINGS_V:
            layers.append(Layer(scope, projects.REGISTRY, fault=stale))
    out = fold(key, layers, name)
    out.scope = scope
    if name == "classes.floor" and scope != ROOT:
        _floor(out, src)
    out.stale = f"{stale}: what is above is not read (brain check --all)" if stale else ""
    out.problems += src.tree.problems + ([src.wrong] if src.wrong else [])
    out.unknown = [f"{n}.{k}" for n in ([*chain(src, scope)[0], scope] if scope != ROOT else ())
                   for k in _unknown(src.tree.nodes[n])]
    out.notes = _notes(key, src, scope)
    if key.name.startswith("usage.") and (out.stale or out.problems):
        out.notes += _kept_cap(out, src)
    return out


def _kept_cap(e: Effective, src: Source) -> list[str]:
    """What the usage guard holds while a file cannot be read, when it is not what the files give now."""
    from . import governor
    if src.base is None or paths.brain_dir(src.base, worktree=False) != src.base:
        return []   # another checkout of the brain: the guard reads the brain's own
    st = governor.settings(str(src.base))
    if e.scope != ROOT and e.scope not in st["projects"]:
        return []
    cap = e.name.split(".")[1]
    held, node = governor.caps(st, e.scope)[cap], governor.cap_from(st, e.scope, cap)
    return [] if held == e.value else [f"the usage guard holds {text(held)}, of {node or config.FILE}, as last read "
                                       "before this (brain usage guard)"]


def _unknown(node: scopes.Node) -> list[str]:
    known = scopes.NODE_KEYS if node.kind == "container" else set(projects.KEYS)
    return sorted(set(map(str, node.data)) - known - NODE_SETTINGS)


def _notes(key: Key, src: Source, scope: str) -> list[str]:
    out = [key.note] if key.note else []
    node = src.tree.nodes.get(scope)
    if node is not None and key.name in projects.FACETS and node.kind not in scopes.FACET_KINDS:
        out.append(f"{scope} is a {node.kind}, which carries no {key.name}")
    if node is not None and node.kind == "read" and key.guard and key.name != "classes.floor":
        out.append("read-only project, no path known: this reaches no folder of it")
    if node is not None and node.kind == "project" and key.root and not key.since and src.base is not None:
        p = projects.load(src.base).get(scope)
        own = p.root / config.FILE if p is not None else None
        if own is not None and own.is_file() and own.resolve() != (src.base / config.FILE).resolve():
            out.append(f"{scope} holds a {config.FILE} of its own, not read here; a command run from its folder without "
                       "$BRAIN_PERSONAL may still read it")
    return out


def _engine_leaves(head: str) -> list[str]:
    """The leaves of a ``*`` key that the engine itself sets."""
    from . import brief, gestures
    return {"automation.levels": [a.id for a in gestures.CATALOGUE], "brief.classes": list(brief.CLASSES),
            "brief.agent_models": list(config.AGENT_MODELS)}.get(head, [])


def names(src: Source, scope: str, keys: tuple[Key, ...] = KEYS, engine: bool = False) -> list[str]:
    """Every leaf name worth a line on ``scope``: each key of the table, and for a ``*`` the leaves a file declares,
    with the engine's own when ``engine``."""
    up = [*chain(src, scope)[0], scope] if scope != ROOT else []
    out: list[str] = []
    for key in keys:
        if "*" not in key.name:
            out.append(key.name)
            continue
        head, tail = key.name.split(".*", 1)
        found = _engine_leaves(head) if engine else []
        found += _leaves(src.cfg.data, key.root.split(".*", 1)[0].split(".")) if key.root else []
        for nid in up:
            try:
                found += _leaves(_settings(src, nid), head.split("."))
            except Exception:  # noqa: BLE001 - said where the key itself is explained
                continue
        out += [f"{head}.{leaf}{tail}" for leaf in dict.fromkeys(found)]
    return out


# --- the checks (brain.scopes, brain.projects) ------------------------------------------------------------------------

def _applied(top: str) -> bool:
    return any(k.since for k in KEYS if k.name.split(".")[0] == top)


def container_errors(where: str, spec: dict, v=1) -> list[str]:
    """What is wrong in a container's settings: one written under a ``v`` that holds none, one this engine does not
    apply or that is retired, each refused in both modes with what to do; a value of the wrong shape. A name that is
    no setting is not its business."""
    errors = []
    for name in sorted(set(map(str, spec)) & NODE_SETTINGS):
        if not _applied(name):
            errors.append(f"{where}: {_refusal(name)}")
        elif not (isinstance(v, int) and v >= SETTINGS_V):
            errors.append(f"{where}: {name} is read from v: {SETTINGS_V} of {scopes.FILE} on, and this file is at v: {v}")
        else:
            errors += [f"{where}: {e}" for e in _shape_errors(name, spec[name])]
    return errors


def _shape_errors(top: str, value) -> list[str]:
    """``usage`` is the one setting a node holds today: as a project's own (brain.governor)."""
    from . import governor
    return governor.project_limits({top: value})[1] if value is not None else [f"{top}: is empty, it sets nothing"]


def setting_errors(cfg: config.Config, data: dict) -> list[str]:
    """Every container's :func:`container_errors`, then the gate (:func:`gate_errors`)."""
    nodes = data.get("scopes")
    v = data.get("v") or 1
    return [e for nid, spec in (nodes.items() if isinstance(nodes, dict) else ()) if isinstance(spec, dict)
            for e in container_errors(f"scope {nid}", spec, v)] + gate_errors(cfg, data)


def gate_errors(cfg: config.Config, data: dict) -> list[str]:
    """Why a container may not hold a setting yet: config.json ``engine.min`` is unset, or names an engine that would
    pass over it in silence."""
    nodes = data.get("scopes")
    if data.get("v") != SETTINGS_V or not isinstance(nodes, dict):
        return []
    return [e for nid, spec in nodes.items() if isinstance(spec, dict)
            for top in sorted(set(map(str, spec)) & NODE_SETTINGS) for e in _gate(cfg, f"scope {nid}", top)]


def entry_gate_errors(root: Path | None, reg: dict) -> list[str]:
    """The same of a project's own entry: a cap an older engine does not know on it, or its ``usage`` once it reaches the
    projects under it."""
    having = {str(n): e["usage"] for n, e in reg.items() if isinstance(e, dict) and isinstance(e.get("usage"), dict)}
    if not having:
        return []
    src = source_of(config.load(root), root)
    above = {src.tree.canonical(n.parent) for n in src.tree.nodes.values()} if src.v >= SETTINGS_V else set()
    out = []
    for name, usage in having.items():
        late = [f"usage.{k}" for k in ("warn", "critical") if k in usage]
        for what in late or (["usage"] if name in above else []):
            out += _gate(src.cfg, f"project {name}", what,
                         "" if late else " for the projects under it")
    return out


def _gate(cfg: config.Config, where: str, name: str, to: str = "") -> list[str]:
    from .update import version_of
    eng = cfg.data.get("engine")
    least = version_of(str(eng["min"])) if isinstance(eng, dict) and eng.get("min") else None
    since = max((k.since for k in KEYS if k.since and (k.name + ".").startswith(name + ".")), key=version_of, default="")
    if not since or (least is not None and least >= version_of(since)):
        return []
    return [f"{where}: {name} is applied{to} by brain {since} and later, and {config.FILE} engine.min is "
            f"{eng['min'] if least is not None else 'not set'}: an older engine would pass over it. Update every machine, "
            f"then set engine.min to {since}"]


def looser(src: Source) -> list[str]:
    """The values of the tree that change nothing, for brain check's warnings: looser than the level above. A warning,
    never an error: tightening a parent stays a change of one line."""
    if src.v < SETTINGS_V:
        return []
    out = []
    for nid, node in src.tree.nodes.items():
        for key in KEYS:
            if not key.since or not key.root or "*" in key.name or _at(node.data, key.name.split(".")) is ABSENT:
                continue
            last = effective(key.name, nid, src).steps[-1]
            if last.node == nid and last.effect in ("ignored", "locked"):
                out.append(f"{'scope' if node.kind == 'container' else 'project'} {nid}: {key.name} "
                           f"{text(shown(key, last.value))} changes nothing: {last.why}")
    return out


def project_errors(where: str, entry: dict) -> list[str]:
    """The same for a project's entry: a setting of the tree that no reader takes from it yet."""
    return [f"{where}: {_refusal(k)}" for k in sorted(set(map(str, entry)) & (NODE_SETTINGS - set(projects.KEYS)))]


def _refusal(name: str) -> str:
    if name in RETIRED:
        return f"{name} is retired, it was never read: {RETIRED[name]}"
    if name in LATER:
        waits = next(k.waits for k in KEYS if k.name.split(".")[0] == name)
        return f"{name} is not applied yet ({waits}): nothing would read it"
    return f"{name} is not applied yet along the tree ({SELF}): nothing would read it"
