"""The settings contract of the personal brain's ``config.json`` (wi-brain-config-settings-contract): ``brain config
list``, ``get``, ``set`` and ``unset``, the same shape as the apps hub's ``hub.ps1 config``, so that a settings app
reads and writes the brain's settings only through the engine.

The registry is the keys of ``schemas/config.schema.json`` (:func:`brain.config.entries`, the one behind ``brain
config --keys``); what a schema cannot say of a key is data in ``schemas/config.settings.json``: the owner-only keys
(moved by a reviewed PR, never by a command), the masked ones (their value names a person, a user, a host, an
account...) and the path keys. Each key has a kind: bool, int, number, enum, path, text, list or object; only the
scalar kinds are settable.

``set`` is a plan (``from -> to``), nothing written; ``--apply`` types the value against the contract, checks the
whole config.json as it would be (brain.config.check_config, the check of ``brain config --check``: a change that adds
an error is refused), then edits the file's text at the value's place only, so its key order, indentation, line
endings, BOM and non-ASCII text stay as they were (a set then a set back is byte-identical), and appends a JSON line
``{time, action, key, from, to}`` to ``<BRAIN_HOME>/ledger/config-<yyyy-mm>.jsonl``. ``unset`` removes a key, and the
parent objects the removal leaves empty, so the default applies again.
"""

from __future__ import annotations

import copy
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from fnmatch import fnmatchcase
from functools import lru_cache
from pathlib import Path

from . import config, paths, timing

SETTINGS = Path(__file__).resolve().parent / "schemas" / "config.settings.json"
SCALARS = ("bool", "int", "number", "enum", "path", "text")
MASK = "<masked>"
_KINDS = {"boolean": "bool", "integer": "int", "number": "number", "string": "text", "array": "list",
          "object": "object"}
_BOM = b"\xef\xbb\xbf"


class Refused(ValueError):
    """A change the contract refuses, its message naming the key and the fix."""


@lru_cache(maxsize=None)
def settings() -> dict:
    """schemas/config.settings.json: the owner-only, masked and path keys."""
    return json.loads(SETTINGS.read_text(encoding="utf-8"))


def _matches(key: str, patterns) -> str | None:
    """The first pattern that names ``key`` or a parent of it, None when none does."""
    for p in patterns:
        base = p[:-2] if p.endswith(".*") else p
        if fnmatchcase(key, base) or fnmatchcase(key, base + ".*"):
            return p
    return None


def owner_only(key: str) -> str | None:
    return _matches(key, settings()["owner_only"]["keys"])


def masked(key: str) -> bool:
    return _matches(key, settings()["masked"]["keys"]) is not None


@dataclass
class Setting:
    key: str
    kind: str
    purpose: str
    default: object = None
    allowed: list | None = None
    types: tuple = ()            # the schema's JSON types, in order ("null" when null is allowed)
    owner_only: str | None = None   # the pattern of config.settings.json that makes it owner-only
    masked: bool = False

    @property
    def settable(self) -> bool:
        return self.kind in SCALARS and not self.owner_only


def _purpose(text: str) -> str:
    """A description's first sentence."""
    first = re.split(r"(?<=[.!?])\s+(?=[A-Z])", text.strip(), maxsplit=1)[0] if text else ""
    return first if len(first) <= 200 else first[:197].rstrip() + "..."


def _types(sub: dict) -> tuple:
    """A key's JSON types, in the schema's order; a const's own type."""
    types = sub.get("type")
    types = tuple([types] if isinstance(types, str) else types or ())
    if "const" in sub and not types:
        types = ({bool: "boolean", int: "integer", float: "number"}.get(type(sub["const"]), "string"),)
    return types


def _kind(key: str, sub: dict, types: tuple) -> str:
    solid = [t for t in types if t != "null"]
    if "enum" in sub:
        return "enum"
    kind = _KINDS.get(solid[0], "text") if solid else \
        "object" if ("properties" in sub or "additionalProperties" in sub) else "text"
    return "path" if kind == "text" and _matches(key, settings()["paths"]["keys"]) else kind


def _setting(key: str, sub: dict) -> Setting:
    types = _types(sub)
    kind = _kind(key, sub, types)
    allowed = list(sub["enum"]) if "enum" in sub else [sub["const"]] if "const" in sub else None
    default = sub["default"] if "default" in sub else copy.deepcopy(config.DEFAULTS.get(key))
    return Setting(key, kind, _purpose(sub.get("description", "")), default, allowed, types, owner_only(key),
                   masked(key))


@lru_cache(maxsize=None)
def registry() -> dict[str, Setting]:
    """{key: Setting} for every key the contract knows, in the schema's order."""
    return {k: _setting(k, sub) for k, sub in config.entries()}


def setting(key: str) -> Setting:
    s = registry().get(key)
    if s is None:
        raise Refused(f"{key}: not a key of config.json's contract (brain config list names every key)")
    return s


_MISSING = object()


def lookup(data: dict, key: str):
    """The value at the dotted ``key`` in ``data``, :data:`_MISSING` when absent."""
    node = data
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            return _MISSING
        node = node[part]
    return node


def _personal_path(value) -> bool:
    return isinstance(value, str) and bool(re.match(r"^([A-Za-z]:|[\\/]|~)", value))


def redact(key: str, value):
    """``value`` as list and get show it: a masked key's value, an absolute path and, inside an object, each masked
    key's value replaced by :data:`MASK`."""
    s = registry().get(key)
    if value is None:
        return None
    if masked(key) or (s is not None and s.kind == "path" and _personal_path(value)):
        return MASK
    if isinstance(value, dict):
        return {k: redact(f"{key}.{k}", v) for k, v in value.items()}
    return value


def row(s: Setting, data: dict) -> dict:
    """A key as list and get give it: key, value (null when config.json does not hold it), default, source, kind,
    allowed, purpose, and whether set may change it."""
    value = lookup(data, s.key)
    found = value is not _MISSING
    return {"key": s.key, "value": redact(s.key, value) if found else None, "default": s.default,
            "source": config.FILE if found else "default", "kind": s.kind, "allowed": s.allowed,
            "purpose": s.purpose, "masked": s.masked, "owner_only": bool(s.owner_only), "settable": s.settable}


def rows(cfg: config.Config) -> list[dict]:
    return [row(s, cfg.data) for s in registry().values()]


def shown(value, kind: str) -> str:
    """A value in text: a list or an object as its count, the rest as JSON."""
    if isinstance(value, list):
        return f"{len(value)} item{'s' if len(value) != 1 else ''}"
    if isinstance(value, dict):
        return f"{len(value)} key{'s' if len(value) != 1 else ''}"
    if value == MASK:
        return MASK
    return json.dumps(value, ensure_ascii=False)


# --- typing a value -----------------------------------------------------------------------------------------------

def _as(t: str, text: str):
    if t == "null":
        if text == "null":
            return None
    elif t == "boolean":
        if text.lower() in ("true", "false"):
            return text.lower() == "true"
    elif t == "integer":
        if re.fullmatch(r"-?\d+", text.strip()):
            return int(text)
    elif t == "number":
        if re.fullmatch(r"-?\d+", text.strip()):
            return int(text)
        try:
            v = float(text)
        except ValueError:
            return _MISSING
        return v if v == v and v not in (float("inf"), float("-inf")) else _MISSING
    elif t == "string":
        return text
    return _MISSING


def coerce(s: Setting, text: str):
    """``text`` typed as ``s`` takes it; :class:`Refused` naming the key when it cannot be."""
    if s.kind == "enum":
        for v in s.allowed or []:
            if text == (v if isinstance(v, str) else json.dumps(v)):
                return v
        if text == "null" and "null" in s.types:
            return None
        raise Refused(f"{s.key} is one of {', '.join(map(str, s.allowed or []))}, not {text!r}")
    order = ["null", *[t for t in s.types if t != "null"]] if "null" in s.types else list(s.types)
    for t in order:
        v = _as(t, text)
        if v is not _MISSING:
            return v
    want = {"bool": "true or false", "int": "a whole number", "number": "a number"}.get(s.kind, s.kind)
    raise Refused(f"{s.key} is {want}" + (" or null" if "null" in s.types else "") + f", not {text!r}")


# --- the file's text, edited at the value's place ------------------------------------------------------------------

@dataclass
class _Member:
    key: str
    kstart: int
    kend: int
    vstart: int
    vend: int
    obj: _Obj | None = None


@dataclass
class _Obj:
    start: int
    end: int = 0
    members: list = field(default_factory=list)

    def member(self, key: str) -> _Member | None:
        return next((m for m in reversed(self.members) if m.key == key), None)   # the last one, as json.loads keeps


_DECODER = json.JSONDecoder()


def _ws(text: str, i: int) -> int:
    while i < len(text) and text[i] in " \t\r\n":
        i += 1
    return i


def _object(text: str, i: int) -> tuple[_Obj, int]:
    obj = _Obj(i)
    i = _ws(text, i + 1)
    if text[i] == "}":
        obj.end = i + 1
        return obj, i + 1
    while True:
        i = _ws(text, i)
        kstart = i
        key, i = _DECODER.raw_decode(text, i)
        kend = i
        i = _ws(text, i)
        if text[i] != ":":
            raise ValueError(f"':' expected at {i}")
        i = _ws(text, i + 1)
        vstart, sub = i, None
        if text[i] == "{":
            sub, i = _object(text, i)
        else:
            _, i = _DECODER.raw_decode(text, i)
        obj.members.append(_Member(key, kstart, kend, vstart, i, sub))
        i = _ws(text, i)
        if text[i] == ",":
            i += 1
            continue
        if text[i] == "}":
            obj.end = i + 1
            return obj, i + 1
        raise ValueError(f"',' or '}}' expected at {i}")


def _parse(text: str) -> _Obj:
    i = _ws(text, 0)
    if i >= len(text) or text[i] != "{":
        raise ValueError("config.json is not an object")
    obj, _ = _object(text, i)
    return obj


def _line_indent(text: str, i: int) -> str:
    start = text.rfind("\n", 0, i) + 1
    return re.match(r"[ \t]*", text[start:]).group(0)


def _layout(text: str, root: _Obj) -> tuple[str | None, str]:
    """(the indentation unit, None for a one-line file; the line ending)."""
    eol = "\r\n" if "\r\n" in text else "\n"
    if root.members:
        lead = text[root.start + 1:root.members[0].kstart]
        if "\n" in lead:
            return lead.rsplit("\n", 1)[1] or None, eol
    return None, eol


def _dump(value, unit: str | None, base: str, eol: str) -> str:
    return (eol + base).join(json.dumps(value, ensure_ascii=False, indent=unit).split("\n"))


def _insert(text: str, obj: _Obj, key: str, value, unit: str | None, eol: str) -> str:
    """``text`` with ``"key": value`` appended to ``obj``, in the layout of its members."""
    if not obj.members:
        base = _line_indent(text, obj.start)
        return text[:obj.start] + _dump({key: value}, unit, base, eol) + text[obj.end:]
    first, last = obj.members[0], obj.members[-1]
    lead = text[obj.start + 1:first.kstart]
    if "\n" not in lead:   # a one-line object: the space its members are separated by
        lead = text[obj.members[-2].vend:last.kstart].lstrip(",") if len(obj.members) > 1 else " "
    sep = text[first.kend:first.vstart]
    base = lead.rsplit("\n", 1)[1] if "\n" in lead else ""
    member = "," + lead + json.dumps(key, ensure_ascii=False) + sep + _dump(value, unit, base, eol)
    return text[:last.vend] + member + text[last.vend:]


def _remove(text: str, obj: _Obj, m: _Member) -> str:
    """``text`` without the member ``m`` of ``obj`` (an object left empty becomes ``{}``)."""
    i = obj.members.index(m)
    if len(obj.members) == 1:
        return text[:obj.start] + "{}" + text[obj.end:]
    if i < len(obj.members) - 1:
        return text[:m.kstart] + text[obj.members[i + 1].kstart:]
    return text[:obj.members[i - 1].vend] + text[m.vend:]


def edit_text(text: str, key: str, value=_MISSING) -> str:
    """config.json's ``text`` with ``key`` set to ``value`` (its parents made when missing), or removed when ``value``
    is not given (with the parents it leaves empty); the rest of the text as it was."""
    root = _parse(text)
    unit, eol = _layout(text, root)
    parts = key.split(".")
    chain: list[tuple[_Obj, _Member | None]] = []
    obj = root
    for depth, part in enumerate(parts):
        m = obj.member(part)
        chain.append((obj, m))
        if m is None:
            if value is _MISSING:
                return text
            nested = value
            for p in reversed(parts[depth + 1:]):
                nested = {p: nested}
            return _insert(text, obj, part, nested, unit, eol)
        if depth < len(parts) - 1:
            if m.obj is None:
                raise Refused(f"{'.'.join(parts[:depth + 1])} is not an object in {config.FILE}: fix it by a PR")
            obj = m.obj
    obj, m = chain[-1]
    if value is not _MISSING:
        return text[:m.vstart] + _dump(value, unit, _line_indent(text, m.kstart), eol) + text[m.vend:]
    while len(chain) > 1 and len(chain[-1][0].members) == 1:   # an object the removal empties goes with it
        chain.pop()
    obj, m = chain[-1]
    return _remove(text, obj, m)


def _edited(data: dict, key: str, value=_MISSING) -> dict:
    """``data`` as :func:`edit_text` leaves it, built on the parsed data: the check that the text edit is right."""
    out = copy.deepcopy(data)
    parts = key.split(".")
    node = out
    if value is not _MISSING:
        for p in parts[:-1]:
            node = node.setdefault(p, {})
        node[parts[-1]] = value
        return out
    trail = []
    for p in parts[:-1]:
        if not isinstance(node.get(p), dict):
            return out
        trail.append((node, p))
        node = node[p]
    node.pop(parts[-1], None)
    while trail and not trail[-1][0][trail[-1][1]]:
        parent, p = trail.pop()
        del parent[p]
    return out


# --- the change: a plan, then its apply ----------------------------------------------------------------------------

@dataclass
class Change:
    action: str          # set or unset
    key: str
    before: object       # _MISSING when config.json does not hold it
    after: object        # _MISSING for an unset
    file: Path
    setting: Setting
    written: bool = False
    log: Path | None = None
    warnings: list = field(default_factory=list)

    @property
    def noop(self) -> bool:
        if self.before is _MISSING or self.after is _MISSING:
            return self.before is self.after
        return json.dumps(self.before, sort_keys=True) == json.dumps(self.after, sort_keys=True)   # 1 is not true

    def side(self, v):
        return None if v is _MISSING else redact(self.key, v)

    def as_dict(self) -> dict:
        return {"action": self.action, "key": self.key, "file": str(self.file),
                "from": self.side(self.before), "to": self.side(self.after),
                "default": self.setting.default, "changed": not self.noop, "applied": self.written,
                "log": str(self.log) if self.log else None, "warnings": self.warnings}

    def line(self) -> str:
        def one(v):
            return f"- (default {shown(self.setting.default, self.setting.kind)})" if v is _MISSING else \
                shown(redact(self.key, v), self.setting.kind)
        head = f"{config.FILE}: {self.key}: {one(self.before)} -> {one(self.after)}"
        if self.noop:
            return f"{head} (nothing to change)"
        return f"{head} (" + (f"written; logged to {self.log}" if self.written else
                              "plan: nothing written; --apply writes it") + ")"


def _target(root: Path | None) -> tuple[config.Config, Path]:
    cfg = config.load(root)
    if cfg.file is None:
        raise Refused(f"no {config.FILE} found: brain init writes one, or BRAIN_CONFIG names it")
    if cfg.error:
        raise Refused(f"{cfg.error}: fix {cfg.file} by hand first (brain config --check)")
    return cfg, cfg.file


def _writable(key: str) -> Setting:
    s = setting(key)
    if s.owner_only:
        raise Refused(f"{key} is owner-only ({s.owner_only} in config.settings.json): moved by a reviewed PR to "
                      f"{config.FILE}, never by brain config set or unset")
    if s.kind not in SCALARS:
        raise Refused(f"{key} is a{'n' if s.kind == 'object' else ''} {s.kind}: edit {config.FILE} by a PR "
                      "(brain config set and unset take a scalar key: bool, int, number, enum, path or text)")
    return s


def _read(f: Path) -> tuple[bytes, str]:
    raw = f.read_bytes()
    bom = _BOM if raw.startswith(_BOM) else b""
    return bom, raw[len(bom):].decode("utf-8")


def plan(root: Path | None, key: str, text: str | None) -> Change:
    """The change ``brain config set KEY TEXT`` (``text`` None: ``unset KEY``) would make; nothing written."""
    s = _writable(key)
    _, f = _target(root)
    _, body = _read(f)
    data = json.loads(body)
    before = lookup(data, key)
    after = coerce(s, text) if text is not None else _MISSING
    return Change("set" if text is not None else "unset", key, before, after, f, s)


def apply(change: Change) -> Change:
    """Write ``change`` when the whole config.json, as it would be, adds no error to today's (brain config --check),
    then log it; :class:`Refused` (nothing written) otherwise. A change that changes nothing writes and logs nothing."""
    if change.noop:
        return change
    f = change.file
    bom, body = _read(f)
    data = json.loads(body)
    try:
        new_body = edit_text(body, change.key, change.after)
    except ValueError as exc:
        raise Refused(f"{f.name}: its text could not be edited ({exc}): fix it by a PR") from exc
    expected = _edited(data, change.key, change.after)
    if json.loads(new_body) != expected:   # the text edit must give the data the change asks; else write nothing
        raise Refused(f"{f.name}: the edit of {change.key} would not give the expected file: fix it by a PR")
    notes: list[str] = []
    before = config.check_config(config._upcast(config.Config(f, f.parent.resolve(), data)), notes)
    after = config.check_config(config._upcast(config.Config(f, f.parent.resolve(), expected)), notes)
    added = [e for e in after if e not in before]
    if added:
        raise Refused(f"{change.key}: {config.FILE} as it would be breaks the contract: " + "; ".join(added))
    change.warnings = before
    tmp = f.with_name(f".{f.name}.{os.getpid()}.tmp")
    tmp.write_bytes(bom + new_body.encode("utf-8"))
    os.replace(tmp, f)
    change.written = True
    now = datetime.now(timezone.utc)
    change.log = paths.ledger_dir() / f"config-{now:%Y-%m}.jsonl"
    timing.append(change.log, {"time": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
                               "action": change.action, "key": change.key,
                               "from": None if change.before is _MISSING else change.before,
                               "to": None if change.after is _MISSING else change.after})
    return change
