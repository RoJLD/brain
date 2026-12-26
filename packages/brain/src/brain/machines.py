"""The machines a read-only project declares, pinned at a commit and given as JSON by a closed list of fields
(the first provider of wi-brain-inventory-providers beside this machine's own probe; docs/machines.md).

A project the brain only reads (``access: read`` in the registry) may keep a file that describes its machines: a
cluster's nodes, a rack's servers. ``config.json`` ``inventory.providers.<id>`` says which project, which file and
which of its fields means what (the closed list's names on one side, dotted paths in the file on the other): the
engine names no project and guesses no field.

- **The pin.** ``brain machines pin <id> --from <a clone> --ref <commit|tag>`` reads the file through the atlas pin's
  door (brain.atlaspin: ``git show <commit>:<path>``, never a checkout, never a write there), keeps what the list below
  allows and writes it to ``$BRAIN_HOME/inventory/<id>.json``. The file itself is never copied: what is not on the list
  is dropped before anything is written.
- **The closed list.** :func:`closed` is the only way a machine gets in, at the pin and again when the copy is read. It
  builds each machine from the names it knows, so a key the project adds cannot pass, whatever the file or a copy
  edited by hand holds. It drops any text that looks like an address, a path, a serial number, a port, a token or an
  account (brain.machinetext), whatever its field, and counts what it dropped by field, never the value.
- **The document.** ``brain machines --json`` prints ``machines/v1`` (``schemas/machines.schema.json``, the contract
  ``machines``): each provider with its state and its commit, then the machines. ``inventory`` holds ``cpu``,
  ``memory``, ``gpus`` and ``platform`` under the names the status document (``brain doctor --json``) gives them. All of
  it is **declared** by the project, nothing is measured: no machine is reached, no state is told.
"""

from __future__ import annotations

import json
import re
import subprocess
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from . import atlaspin, config, docjoin, graph, machine, machinetext, paths, schema

KIND = "machines"            # its schema and its contract
V = 1
FORMAT = f"{KIND}/v{V}"
LOCAL = "local"              # brain doctor's own provider: this machine's probe
DIR = "inventory"            # under $BRAIN_HOME: one pinned copy per provider
TIME = "%Y-%m-%dT%H:%M:%SZ"  # a time, in UTC
PINNED, UNPINNED, UNREADABLE = "pinned", "unpinned", "unreadable"   # a provider's states
VERBS = ("wake", "shutdown")   # what can be asked of a machine from afar; cutting its power is never one
YES = ("true", "yes", "on", "1", "enabled")   # the texts that prove one of them can
UNITS = {"B": 1, "MB": 10**6, "MiB": 2**20, "GB": 10**9, "GiB": 2**30, "TB": 10**12, "TiB": 2**40}
PLATFORM = ("os", "distro", "version", "arch")   # the status document's inventory.platform
# The names ``dropped`` counts by: the closed list, as the document and the configuration name it.
FIELDS = ("name", "aliases", "family", "roles", "model", "cpu.model", "cpu.cores", "memory", "gpus.vendor", "gpus.name",
          "gpus.vram", *(f"platform.{k}" for k in PLATFORM), "disks", "lifecycle", "zone", "target.name", "target.when",
          "target.roles", *(f"target.platform.{k}" for k in PLATFORM))

# --- what a value may be ----------------------------------------------------------------------------------------------

MAX_TEXT = 80                # a longer text is prose, not a fact
MAX_BYTES = 10**18           # past it, a size is a mistake of the unit
MAX_CORES = 4096
MAX_LIST = 64                # roles or aliases of one machine; a longer list is no description
NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]{0,61}[A-Za-z0-9])?\Z")   # a machine's name, an alias
ANY = re.compile(r"")                                        # a version: it may be a number, and needs no letter
DAY = re.compile(r"(?:19|20)\d\d(?:-\d\d){0,2}\Z")           # when something is planned: a year, a month, a day
PROJECT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")       # a project's name in the registry: no URL, no path
# what a field holds, for the text rule: a version may be a number, a system hold a revision, a slash part two models
KINDS = {**dict.fromkeys(("model", "cpu.model", "gpus.vendor", "gpus.name"), machinetext.HARDWARE),
         **dict.fromkeys((f"{p}platform.{k}" for p in ("", "target.") for k in ("os", "distro")), machinetext.SYSTEM),
         **dict.fromkeys(("platform.version", "target.platform.version"), machinetext.VERSION)}
NOTHING = ("none", "no", "false", "n/a", "na", "-", "aucun", "aucune")   # a card, a disk or a part said to be absent


class _Reader:
    """Reads one machine's values, counting what it leaves out by the field's name."""

    def __init__(self, dropped: Counter):
        self.dropped = dropped

    def text(self, value, field: str, bare: re.Pattern | None = None) -> str | None:
        """One line of text, or None. It needs a letter, since a number alone could be a port, unless it is what
        ``bare`` matches: a version (:data:`ANY`) or a time (:data:`DAY`), which YAML may give as a number."""
        if value is None or value == "":
            return None
        if bare and isinstance(value, (int, float)) and not isinstance(value, bool):
            value = _as_written(value)
        if isinstance(value, str):
            text = " ".join(unicodedata.normalize("NFKC", value).split())
            if not text:
                return None
            says = any(c.isalpha() for c in text) or bare and bare.match(text)
            if says and len(text) <= MAX_TEXT and not machinetext.unfit(text, KINDS.get(field, machinetext.WORD)):
                return text
        self.dropped[field] += 1
        return None

    def name(self, value, field: str) -> str | None:
        text = self.text(value, field)
        if text is not None and not NAME.match(text):
            self.dropped[field] += 1
            return None
        return text

    def texts(self, values, field: str, one=None) -> list[str]:
        """The values that pass, in their order, none twice."""
        read, out, values = one or self.text, [], values if isinstance(values, list) else [values]
        self.dropped[field] += max(0, len(values) - MAX_LIST)
        for v in values[:MAX_LIST]:
            text = read(v, field)
            if text is not None and text not in out:
                out.append(text)
        return out

    def whole(self, value, field: str, most: int) -> int | None:
        if value is None:
            return None
        if isinstance(value, int) and not isinstance(value, bool) and 0 < value <= most:
            return int(value)
        self.dropped[field] += 1
        return None

    def platform(self, value, field: str) -> dict:
        return {k: self.text(_dict(value).get(k), f"{field}.{k}", ANY if k == "version" else None) for k in PLATFORM}


def _as_written(value) -> str:
    """A number of the file by the text it is written by (brain.graph.load_yaml_written): 24.10, not 24.1."""
    return getattr(value, "written", None) or str(value)


def _blank(value) -> bool:
    """Whether a value declares nothing: absent, or left empty."""
    return value is None or value in ("", [], {}) or isinstance(value, str) and not value.strip()


def _absent(value) -> bool:
    """Whether a value says that there is no such thing, or says nothing: ``gpu: none``."""
    return _blank(value) or value is False or isinstance(value, str) and value.strip().lower() in NOTHING


class _Unread:
    """A value the file holds (``of``) and the mapping cannot read: counted by :func:`closed`, never shown."""

    def __init__(self, of=None):
        self.of = of


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _rows(value) -> list[dict]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def closed(raw: dict, dropped: Counter) -> dict | None:
    """A machine by the closed list, from ``raw`` (the same shape, its values not yet judged: :func:`_extract`'s, or a
    machine of a pinned copy); None without a name that may be shown. Every key is always there: None, or an empty
    list, when the project declares nothing. ``dropped`` counts what was left out, by field."""
    r, left_out = _Reader(dropped), dropped["name"]
    name = r.name(raw.get("name"), "name")
    if name is None:
        dropped["name"] = left_out + 1   # once, a name absent or blank too: a machine is never lost in silence
        return None
    inv, remote = _dict(raw.get("inventory")), raw.get("remote")
    cpu, memory = _dict(inv.get("cpu")), _dict(inv.get("memory"))
    gpus = [{"vendor": r.text(g.get("vendor"), "gpus.vendor"), "name": r.text(g.get("name"), "gpus.name"),
             "vram_bytes": r.whole(g.get("vram_bytes"), "gpus.vram", MAX_BYTES)} for g in _rows(inv.get("gpus"))]
    disks = [{"total_bytes": r.whole(d.get("total_bytes"), "disks", MAX_BYTES)} for d in _rows(raw.get("disks"))]
    return {
        "name": name,
        "aliases": [a for a in r.texts(raw.get("aliases"), "aliases", r.name) if a.lower() != name.lower()],
        "family": r.text(raw.get("family"), "family"),
        "roles": r.texts(raw.get("roles"), "roles"),
        "model": r.text(raw.get("model"), "model"),
        "inventory": {
            "cpu": {"model": r.text(cpu.get("model"), "cpu.model"),
                    "cores": r.whole(cpu.get("cores"), "cpu.cores", MAX_CORES)},
            "memory": {"total_bytes": r.whole(memory.get("total_bytes"), "memory", MAX_BYTES)},
            "gpus": [g for g in gpus if any(v is not None for v in g.values())],
            "platform": r.platform(inv.get("platform"), "platform")},
        "disks": [d for d in disks if d["total_bytes"] is not None],
        "lifecycle": r.text(raw.get("lifecycle"), "lifecycle"),
        "zone": r.text(raw.get("zone"), "zone"),
        "target": _target(_dict(raw.get("target")), r),
        "remote": [v for v in VERBS if isinstance(remote, list) and v in remote],
    }


def _target(raw: dict, r: _Reader) -> dict | None:
    """What the project plans for a machine; None when it plans nothing."""
    out = {"name": r.name(raw.get("name"), "target.name"), "when": r.text(raw.get("when"), "target.when", DAY),
           "roles": r.texts(raw.get("roles"), "target.roles"),
           "platform": r.platform(raw.get("platform"), "target.platform")}
    return out if out["name"] or out["when"] or out["roles"] or any(out["platform"].values()) else None


# --- the configuration: which field of the file means what ------------------------------------------------------------

class ProviderError(Exception):
    """A file this engine does not read as the provider's configuration says."""


def _paths(value) -> list[str]:
    return [p for p in (value if isinstance(value, list) else [value]) if isinstance(p, str) and p]


def _values(node, path: str, unread: bool = False) -> list:
    """The values at a dotted path of ``node`` (``hardware.disks[].size``: one per item of the list ``disks``, or the
    one of ``disks`` when it is written alone). ``unread``: with an :class:`_Unread` for each part of the path written
    as a text or a list where the mapping goes further (``system: ubuntu 24.04`` for ``system.distro``)."""
    found, lost = [node], []
    for part in path.split("."):
        lost += [_Unread(v) for v in found if not isinstance(v, dict) and not _absent(v)]
        found = [v.get(part.removesuffix("[]")) for v in found if isinstance(v, dict)]
        if part.endswith("[]"):
            found = [x for v in found for x in (v if isinstance(v, list) else [v])]
    return [v for v in found if v is not None] + (lost if unread else [])


def _first(node, spec, alone: bool = False):
    """What the first of the paths that declares something holds; a value left empty declares nothing, and one the
    mapping cannot read gives way to a later path's. ``alone``: so does a number that a path gives several times (the
    cores of two processors, the sizes of four modules): the first is not the machine's, and nothing is added up."""
    found = []
    for path in _paths(spec):
        here = [v for v in _values(node, path, unread=True) if not _blank(v)]
        given = [v for v in here if not _absent(v) and v != 0]   # an empty slot may say 0
        found += [_Unread(here)] if alone and len(given) > 1 else given if alone and given else here
    return next((v for v in found if not isinstance(v, _Unread)), found[0] if found else None)


def _all(node, spec) -> list:
    """What every path declares, in their order, a list's items one by one; a value two paths cannot read, once."""
    out = []
    for path in _paths(spec):
        before = [v.of for v in out if isinstance(v, _Unread)]
        out += [x for v in _values(node, path, unread=True) for x in (v if isinstance(v, list) else [v])
                if not (isinstance(x, _Unread) and any(x.of is of for of in before))]
    return out


def _cards(node, gpus: dict) -> list:
    """The graphics cards at the first path that gives any the mapping can read: each a mapping, or a text, its name."""
    found = [[g for g in _all(node, p) if not _absent(g)] for p in _paths(gpus.get("each"))]
    read = [cards for cards in found if any(
        isinstance(g, str) or isinstance(g, dict) and any(not isinstance(v, _Unread) for v in _card(g, gpus).values())
        for g in cards)]
    # else the first that holds a card to count, before one said to be absent by its name
    read = read or [cards for cards in found if any(not isinstance(g, dict) or _card(g, gpus) for g in cards)]
    return next(iter(read or [cards for cards in found if cards]), [])


def _card(card, spec: dict) -> dict:
    """One card as the mapping reads it; a card that holds something in which the mapping finds nothing is counted, and
    one said to be absent by its name (``{name: none, vram: 0}``) is none."""
    if not isinstance(card, dict):
        return {"name": card}
    # a path that says « none » gives way to one that says more
    says = {k: [p for p in _paths(spec.get(k)) if any(not _absent(v) for v in _values(card, p, unread=True))]
            for k in ("vendor", "name")}
    said = {k: _first(card, paths_ or spec.get(k)) for k, paths_ in says.items()}
    out = {k: v for k, v in said.items() if not _absent(v)}
    vram = _first(card, spec.get("vram"), alone=True)
    if not out and said["name"] is not None and (_absent(vram) or vram == 0):
        return {}
    out |= {} if vram is None else {"vram_bytes": _size(vram, spec.get("unit", "B"))}
    return out or {"name": _Unread(card)}


def _sizes(node, spec, unit: str) -> list:
    """What every path of the disks declares, one size per disk. A disk of a list is read by the first of its paths
    that gives a size (``disks[].size``, ``disks[].capacity``); whatever else its paths meet is counted, before or
    after it (another size, a text), and a disk that no path reads counts at least once."""
    out, read, unread = [], {}, {}
    for path in _paths(spec):
        disks, each, size = path.rpartition("[]")
        disks, size = (disks, size.removeprefix(".")) if each else (path, "")
        turn = Counter()
        for i, disk in enumerate(_values(node, f"{disks}[]", unread=True)):
            if _absent(disk):
                continue
            # a disk is known by its place, since an alias (``[*ssd, *ssd]``) makes two of them one object; a text
            # where the mapping goes further, by what it is, since each path meets it at another place
            held = disk.of if isinstance(disk, _Unread) else disk
            at = (disks, i) if isinstance(held, (dict, int, float)) else (id(held), turn[id(held)])
            turn[id(held)] += 1
            given = [disk] if isinstance(disk, _Unread) or not size else [v for v in _all(disk, size) if not _absent(v)]
            if at not in read and any(isinstance(v, (int, float)) and not isinstance(v, bool)
                                      and 0 < _size(v, unit) <= MAX_BYTES for v in given):
                out += given
                read[at] = given
                continue
            met = [v.of if isinstance(v, _Unread) else v for v in given if v not in read.get(at, [])]
            # by the object: two paths may meet the same one
            unread.setdefault(at, set()).update(id(v) for v in met if v is not held)
    return out + [_Unread() for at, met in unread.items() for _ in range(max(len(met), at not in read))]


def _size(value, unit: str):
    """``value`` in ``unit`` as bytes; anything but a size as it is (:func:`closed` drops it)."""
    if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value <= MAX_BYTES:
        return round(value * UNITS[unit])
    return value


def _holds(value) -> bool:
    """Whether a value says yes. A text does only when it is one of :data:`YES`: « disabled », « unknown » or any other
    word is no proof that a machine can be acted on. A list does when one of its items does, a mapping when one of its
    values is neither empty nor false and it does not say ``enabled: false``."""
    if isinstance(value, str):
        return value.strip().lower() in YES
    if isinstance(value, list):
        return any(_holds(v) for v in value)
    if isinstance(value, dict):
        return (any(v is not False and not _blank(v) for v in value.values())
                and ("enabled" not in value or _holds(value["enabled"])))
    return bool(value)


def _can(node, spec) -> bool:
    """Whether a verb is offered: ``spec`` is a path that must hold, or a list of alternatives, each a path or a list
    of paths that must all hold."""
    return any(all(any(_holds(v) for v in _values(node, p)) for p in one) for one in _ways(spec))


def _ways(spec) -> list[list[str]]:
    """The alternatives of a verb, each the paths that must all hold."""
    return [paths_ for one in (spec if isinstance(spec, list) else [spec]) if (paths_ := _paths(one))]


def _platform(node, spec) -> dict:
    return {k: _first(node, _dict(spec).get(k)) for k in PLATFORM}


def _extract(name, node: dict, spec: dict) -> dict:
    """What the configuration reads of one machine of the file, in the document's shape, not yet judged
    (:func:`closed`)."""
    f = _dict(spec.get("fields"))
    cpu, memory, gpus, disks, target = (_dict(f.get(k)) for k in ("cpu", "memory", "gpus", "disks", "target"))
    unit = disks.get("unit", "B")
    return {
        "name": name, "aliases": _all(node, f.get("aliases")), "family": _first(node, f.get("family")),
        "roles": _all(node, f.get("roles")), "model": _first(node, f.get("model")),
        "inventory": {
            "cpu": {"model": _first(node, cpu.get("model")), "cores": _first(node, cpu.get("cores"), alone=True)},
            "memory": {"total_bytes": _size(_first(node, memory.get("total"), alone=True), memory.get("unit", "B"))},
            "gpus": [_card(g, gpus) for g in _cards(node, gpus)],
            "platform": _platform(node, f.get("platform"))},
        "disks": [{"total_bytes": _size(v, unit)} for v in _sizes(node, disks.get("total"), unit)],
        "lifecycle": _first(node, f.get("lifecycle")), "zone": _first(node, f.get("zone")),
        "target": {"name": _first(node, target.get("name")), "when": _first(node, target.get("when")),
                   "roles": _all(node, target.get("roles")), "platform": _platform(node, target.get("platform"))},
        "remote": [v for v in VERBS if _can(node, _dict(spec.get("remote")).get(v))],
    }


def _mapped(fields, where: str) -> list[tuple[str, str]]:
    """(field, path) of every path the configuration reads a value from (a unit is not one)."""
    if isinstance(fields, dict):
        return [x for k, v in fields.items() if k != "unit" for x in _mapped(v, f"{where}.{k}")]
    return [(where, p) for p in _paths(fields)]


def problems(pid: str, spec) -> list[str]:
    """What is wrong in ``inventory.providers.<pid>`` that the schema of config.json cannot say; [] when nothing is."""
    where = f"inventory.providers.{pid}"
    if not docjoin.NAME_RE.fullmatch(pid) or pid == LOCAL:
        return [f"{where}: a provider's id names its pinned copy: lower-case letters, digits, - and _, and not "
                f"{LOCAL}, this machine's own probe"]
    spec = _dict(spec)
    fields = spec.get("fields")
    read = _mapped(fields, "fields") + _mapped(spec.get("nodes"), "nodes")
    read += [(k, p) for k, p in _mapped(spec.get("key"), "key") if p.lower() != "key"]   # a list may say key: pear
    out = [] if not isinstance(spec.get("project"), str) or PROJECT.match(spec["project"]) else [
        f"{where}.project: the name of a project of the registry is expected"]
    out += [f"{where}.{field}: {path!r} names what never leaves the read project (an address, a serial number, a port, "
           "a key, an account)" for field, path in read if machinetext.unfit_path(path)]
    for name, size in (("memory", "total"), ("gpus", "vram"), ("disks", "total")):
        part = _dict(_dict(fields).get(name))
        if part.get(size) and not (isinstance(part.get("unit"), str) and part["unit"] in UNITS):
            out.append(f"{where}.fields.{name}: {size} needs its unit ({', '.join(UNITS)})")
    if _dict(fields).get("gpus") and not _paths(_dict(_dict(fields)["gpus"]).get("each")):
        out.append(f"{where}.fields.gpus: each, the path of the card or of the list of them, is missing")
    file = spec.get("file")
    if isinstance(file, str) and (not file.strip("/\\ ") or not file.isprintable()):
        out.append(f"{where}.file: a path in the project's repository is expected")
    return out


def _wrong(pid: str, spec) -> list[str]:
    """Why the provider ``pid`` cannot be used: its shape, by the schema of config.json, then :func:`problems`. A key
    the schema does not know is a newer brain's: ``brain config --check`` says it, and it is not read here."""
    errors, _ = schema.validate("config", {"inventory": {"providers": {pid: spec}}}, schema.READ)
    at = "config.inventory.providers."
    return [e.removeprefix("config.") for e in errors if e.startswith(at)] or problems(pid, spec)


def providers(cfg_data: dict | None) -> dict[str, dict]:
    """``config.json`` ``inventory.providers``, by id, as written."""
    found = _dict(_dict(cfg_data).get("inventory")).get("providers")
    return {str(k): v for k, v in found.items()} if isinstance(found, dict) else {}


def unread(cfg) -> str:
    """Why the configuration says nothing of the providers, which is not that it declares none; "" when it is read."""
    if cfg.error:
        return cfg.error
    inv = cfg.data.get("inventory", {})
    if not isinstance(inv, dict) or not isinstance(inv.get("providers", {}), dict):
        return f"{config.FILE}: inventory.providers: a mapping of providers by id is expected"
    return ""


def check(cfg) -> list[str]:
    """``brain config --check``'s lines on the providers: what the schema cannot say of them (:func:`problems`)."""
    return [f"{config.FILE}: {e}" for pid, spec in providers(cfg.data).items() for e in problems(pid, spec)]


# --- pinning ----------------------------------------------------------------------------------------------------------

def _machines(doc, spec: dict, where: str) -> list[tuple[object, dict]]:
    """(name, machine as written) of every entry of the file's list, one with nothing under its name a machine that
    declares nothing, any other that is no mapping without a name (:func:`closed` counts it left out);
    :class:`ProviderError` on a version the provider does not read, or a document without the list it names. No message
    holds a value of the file."""
    accepted, at = [str(v) for v in spec.get("versions") or []], spec.get("version_path") or "version"
    if accepted and _as_written(machine._dotted(doc, at)) not in accepted:
        raise ProviderError(f"{where}: its {at} is not one this provider reads ({', '.join(accepted)})")
    at = spec.get("nodes") or "nodes"
    nodes, key = machine._dotted(doc, at), spec.get("key") or "name"
    if isinstance(nodes, dict):
        return [(name if isinstance(node, (dict, type(None))) else None, _dict(node)) for name, node in nodes.items()]
    if isinstance(nodes, list):
        return [(_dict(node).get(key), _dict(node)) for node in nodes]
    raise ProviderError(f"{where}: no mapping nor list of machines at {at!r}")


def _apart(nodes: list[dict], dropped: Counter) -> list[dict]:
    """The machines, each name once (the first kept), an alias kept only when it can mean one machine: never another
    machine's name, nor an alias two of them claim. Compared without their case."""
    out: dict[str, dict] = {}
    for n in nodes:
        if n["name"].lower() in out:
            dropped["name"] += 1
        else:
            out[n["name"].lower()] = n
    claims = Counter(a for n in out.values() for a in {a.lower() for a in n["aliases"]})
    for n in out.values():
        kept = [a for a in n["aliases"] if a.lower() not in out and claims[a.lower()] == 1]
        dropped["aliases"] += len(n["aliases"]) - len(kept)
        n["aliases"] = kept
    return list(out.values())


def _judged(raws: list[dict], before: dict[str, int] | None = None) -> tuple[list[dict], dict[str, int]]:
    """(the machines of the closed list, {field: how many values were left out}); ``before``: those left out already."""
    dropped = Counter(before or {})
    nodes = _apart([n for raw in raws if (n := closed(raw, dropped)) is not None], dropped)
    return nodes, {k: dropped[k] for k in FIELDS if dropped[k]}


def copy_file(pid: str) -> Path:
    return paths.brain_home() / DIR / f"{pid}.json"


def _silent(found: list[tuple[object, dict]], spec: dict) -> list[str]:
    """The fields of the mapping that no machine of the file declares: a path mistyped, or a field the project
    renamed; by the configuration's names only. A verb is declared where the paths of one of its alternatives are all
    there, whatever they say."""
    f, gpus = _dict(spec.get("fields")), _dict(_dict(spec.get("fields")).get("gpus"))
    nodes = [node for _, node in found]
    cards = [g for node in nodes for g in _cards(node, gpus) if not isinstance(g, _Unread)]
    asked = [(x, nodes) for x in _mapped({k: v for k, v in f.items() if k != "gpus"}, "fields")]
    asked += [(x, nodes if x[0].endswith(".each") else cards) for x in _mapped(gpus, "fields.gpus")]
    heard = {field: False for (field, _), _ in asked}
    for (field, path), among in asked:
        heard[field] = heard[field] or any(_values(n, path) for n in among)
    if any(not isinstance(g, dict) for g in cards) and "fields.gpus.name" in heard:
        heard["fields.gpus.name"] = True   # a card written as a text is its name
    heard |= {f"remote.{verb}": any(all(_values(n, p) for p in one) for n in nodes for one in _ways(how))
              for verb, how in _dict(spec.get("remote")).items()}
    return [field for field, any_ in heard.items() if not any_]


def _committed(checkout: Path, sha: str) -> str | None:
    """When the project wrote the commit ``sha``, in UTC."""
    said = atlaspin._git(checkout, "show", "-s", "--no-show-signature",   # log.showSignature writes before the date
                         "--format=%ct", sha).stdout.decode("ascii", "replace").strip()
    try:
        return _stamp(datetime.fromtimestamp(int(said), timezone.utc))
    except (ValueError, OverflowError, OSError):
        return None


def _stamp(at: datetime) -> str:
    return at.strftime(TIME)


def _read(checkout: Path, ref: str, file: str, spec: dict) -> tuple[dict, list[str]]:
    """What a pinned copy holds of ``file`` at ``ref`` (``pinned`` without its ``at``, ``dropped``, ``nodes``) and what
    to say of the read; :class:`ProviderError` with why it is refused. Neither quotes the file: an error is told by its
    name, since a parser's message may hold a piece of it."""
    twice: list[str] = []

    def load(text: str):
        doc = graph.load_yaml_written(text)
        twice.extend(graph.repeated_keys(text))
        return doc
    try:
        sha, why = atlaspin.commit_of(checkout, ref)
        doc, why = atlaspin.yaml_at(checkout, sha, file, "machines file", load, quote=False) if sha else (None, why)
        if why:
            raise ProviderError(why)
        committed, where = _committed(checkout, sha), f"{file} at {sha[:12]}"
    except (OSError, ValueError, subprocess.SubprocessError) as exc:   # ValueError: a ref git cannot be given
        raise ProviderError(f"{checkout}: git could not read it ({type(exc).__name__})") from None
    try:
        found = _machines(doc, spec, where)
        nodes, dropped = _judged([_extract(name, node, spec) for name, node in found])
        silent = _silent(found, spec) if found else []
    except (ValueError, ArithmeticError, RecursionError) as exc:   # nested without end, a number no machine has
        raise ProviderError(f"{where}: not a list of machines this engine can read ({type(exc).__name__})") from None
    if found and not nodes:
        raise ProviderError(f"{where}: none of its {len(found)} entries is a machine with a name that may be shown")
    notes = [f"no machine declares what is mapped to {', '.join(silent)}: a path mistyped, or a field the project "
             "renamed?"] if silent else []
    if twice:   # how many, never which: a key is the project's text
        notes.append(f"the file writes {len(twice)} key(s) twice in one mapping and YAML keeps the last: a machine, "
                     "or a field of one, may be missing")
    return {"pinned": {"ref": sha, "committed": committed}, "dropped": dropped, "nodes": nodes}, notes


def pin(root: Path, pid: str, checkout: Path, ref: str,
        now: datetime | None = None) -> tuple[dict | None, list[str], list[str]]:
    """Read the provider ``pid``'s file at ``ref`` from the clone ``checkout`` and write its machines, by the closed
    list, to its copy: (the copy, [], notes), or (None, why, []), the copy pinned before kept."""
    cfg = config.load(root)
    known = providers(cfg.data)
    if pid not in known:
        return None, [unread(cfg) or f"{pid!r} is not a provider of config.json inventory.providers "
                      f"({', '.join(known) or 'none is declared'})"], []
    spec = known[pid]
    errors = _wrong(pid, spec)
    if errors:
        return None, errors, []
    project, file = spec["project"], spec["file"].replace("\\", "/").lstrip("/")
    why = atlaspin.refused(root, project, checkout, ref, {"nodes": file})
    if why:
        return None, [why], []
    try:
        read, notes = _read(checkout, ref, file, spec)
    except ProviderError as exc:
        return None, [str(exc)], []
    read["pinned"]["at"] = _stamp(now or datetime.now(timezone.utc))
    copy = {"v": V, "provider": pid, "project": project, **read}
    from . import stateio
    try:
        stateio.write_atomic(copy_file(pid), json.dumps(copy, indent=1, ensure_ascii=False) + "\n")
    except OSError as exc:
        return None, [f"$BRAIN_HOME/{DIR}/{pid}.json: not written ({type(exc).__name__}: {exc.strerror}); the copy "
                      "pinned before, if any, is as it was"], []
    return copy, [], notes


# --- the document -----------------------------------------------------------------------------------------------------

def _fits(value, like) -> bool:
    """Whether a part of a copy has the shape a pin writes, ``like``: a mapping where it writes one, a list where it
    writes one. A part of another type would read as nothing declared; one that is missing does."""
    if isinstance(like, dict):
        return isinstance(value, dict) and all(_fits(value[k], v) for k, v in like.items() if k in value)
    return isinstance(value, list) == isinstance(like, list) and not isinstance(value, dict)


def _is_copy(copy: dict) -> bool:
    """Whether ``copy`` holds what a pin writes: its commit, its counts, and machines that all have a name."""
    ref, nodes, like = _dict(copy.get("pinned")).get("ref"), copy.get("nodes"), closed({"name": "x"}, Counter())
    target = closed({"name": "x", "target": {"name": "x"}}, Counter())["target"]
    del like["target"]
    return (isinstance(ref, str) and bool(re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", ref))
            and isinstance(copy.get("dropped", {}), dict) and isinstance(nodes, list)
            and all(_fits(n, like) and (n.get("target") is None or _fits(n["target"], target))
                    and closed(n, Counter()) is not None for n in nodes))


def _load(pid: str, project: str) -> tuple[dict | None, str, str]:
    """(the provider's pinned copy or None, its state, why it is not read). No reason holds a path of this machine."""
    f, said = copy_file(pid), f"$BRAIN_HOME/{DIR}/{pid}.json"
    try:
        copy = json.loads(f.read_text(encoding="utf-8"))
    except (FileNotFoundError, NotADirectoryError):
        return None, UNPINNED, f"not pinned on this machine: brain machines pin {pid} --from <a clone> --ref <commit>"
    except (OSError, ValueError, RecursionError) as exc:
        return None, UNREADABLE, f"{said}: not readable ({type(exc).__name__}): pin it again"
    v = _dict(copy).get("v")
    if not isinstance(v, int) or isinstance(v, bool) or v > V:
        return None, UNREADABLE, f"{said}: its v is not one this engine reads ({V}): brain update, or pin it again"
    if not _is_copy(copy):
        return None, UNREADABLE, f"{said}: not a pinned copy: pin it again"
    if copy.get("project") != project:
        return None, UNREADABLE, f"{said}: pinned from another project than config.json names now: pin it again"
    return copy, PINNED, ""


def _provider(pid: str, spec) -> tuple[dict, list[dict]]:
    """A provider's row and its machines: those of its pinned copy, judged again by the closed list."""
    wrong, project = _wrong(pid, spec), _dict(spec).get("project")
    project = project if isinstance(project, str) and PROJECT.match(project) else ""   # never a URL typed there
    copy, state, why = (None, UNREADABLE, wrong[0]) if wrong else _load(pid, project)
    row = {"id": pid, "project": project, "state": state, "reason": why, "pinned": None, "machines": 0, "dropped": {}}
    if copy is None:
        return row, []
    before = {k: n for k, n in _dict(copy.get("dropped")).items()
              if isinstance(n, int) and not isinstance(n, bool) and 0 < n <= atlaspin.MAX_NODES}   # a count only
    nodes, dropped = _judged(_rows(copy["nodes"]), before)
    row.update(pinned={"ref": copy["pinned"]["ref"], "committed": _time(copy["pinned"].get("committed")),
                       "at": _time(copy["pinned"].get("at"))}, machines=len(nodes), dropped=dropped)
    return row, [{"name": n["name"], "provider": pid, **n} for n in nodes]


def _time(value) -> str | None:
    """A time of a pinned copy as :func:`_stamp` writes one, None for anything else."""
    try:
        return _stamp(datetime.strptime(value, TIME))
    except (TypeError, ValueError):
        return None


def document(cfg_data: dict | None) -> dict:
    """``machines/v1``: every declared provider with its state, then the machines of those pinned here, in the order
    of config.json and of each file. Reads the pinned copies only: no project, no machine, no network."""
    read = [_provider(pid, spec) for pid, spec in providers(cfg_data).items()]
    return {"v": V, "format": FORMAT, "providers": [row for row, _ in read], "nodes": [n for _, ns in read for n in ns]}


# --- brain doctor and the text view -----------------------------------------------------------------------------------

def doctor_block(cfg, me: str) -> dict:
    """``brain doctor``'s ``inventory``, from the configuration ``cfg`` (brain.config.Config): the providers that
    answer, ``local`` first, the names of the machines they give, this one first and once (its ``hosts.<name>.aliases``
    are its other names in a project's file), and a note."""
    doc = document(cfg.data)
    if not doc["providers"]:
        why = ("config.json does not say its inventory providers (brain config --check)" if unread(cfg) else
               "no inventory provider is declared (wi-brain-inventory-providers)")
        return {"providers": [LOCAL], "nodes": [me], "note": f"this machine alone: {why}"}
    other_names = _dict(machine.hosts(cfg.data).get(me)).get("aliases")
    mine = {me.lower(), *(a.lower() for a in _paths(other_names))}
    others = [n["name"] for n in doc["nodes"] if not mine & {a.lower() for a in (n["name"], *n["aliases"])}]
    return {"providers": [LOCAL, *(p["id"] for p in doc["providers"] if p["state"] == PINNED)],
            "nodes": [me, *dict.fromkeys(others)],
            "note": "this machine; " + "; ".join(_said(p) for p in doc["providers"]) + " (brain machines)"}


def _said(p: dict) -> str:
    if p["state"] != PINNED:
        return f"{p['id']}: {p['state']}, {p['reason']}"
    written, read = p["pinned"]["committed"], p["pinned"]["at"]
    when = ", ".join(x for x in (written and f"written {written[:10]}", read and f"read {read[:10]}") if x)
    return (f"{p['id']}: {p['machines']} machine(s) declared, pinned at {p['pinned']['ref'][:12]}"
            + (f" ({when})" if when else ""))


def _gib(n: int | None) -> str:
    return "?" if n is None else f"{n / 2**30:.4g} GiB"


def _planned(target: dict) -> str:
    platform = target["platform"]
    system = " ".join(v for v in (platform["distro"] or platform["os"], platform["version"]) if v)
    said = ", ".join(v for v in (target["name"], system) if v) or ", ".join(target["roles"]) or "a change"
    return f"planned: {said}" + (f" ({target['when']})" if target["when"] else "")


def _line(n: dict) -> str:
    """One machine as text: what its project declares of it, nothing said where it declares nothing."""
    inv, platform, total = n["inventory"], n["inventory"]["platform"], sum(d["total_bytes"] for d in n["disks"])
    facts = [n["family"], " + ".join(n["roles"]), n["zone"] and f"zone {n['zone']}", n["model"], inv["cpu"]["model"],
             inv["cpu"]["cores"] and f"{inv['cpu']['cores']} cores",
             inv["memory"]["total_bytes"] and f"{_gib(inv['memory']['total_bytes'])} of memory",
             *(f"{g['name'] or g['vendor'] or 'graphics card'} ({_gib(g['vram_bytes'])})" for g in inv["gpus"]),
             total and f"{len(n['disks'])} disk(s), {total / 1e12:.3g} TB",
             " ".join(v for v in (platform["distro"] or platform["os"], platform["version"], platform["arch"]) if v),
             n["lifecycle"],
             n["target"] and _planned(n["target"]), n["remote"] and f"remote: {' and '.join(n['remote'])}"]
    return ", ".join(x for x in facts if x) or "nothing declared"


def lines(doc: dict) -> list[str]:
    """``brain machines`` as text: each provider, then its machines, one line each."""
    if not doc["providers"]:
        return ["no provider: config.json inventory.providers names the projects whose machines are read "
                "(docs/machines.md)"]
    out = []
    for p in doc["providers"]:
        out.append(_said(p))
        if p["dropped"]:
            out.append(f"  left out: {', '.join(f'{k} {n}' for k, n in p['dropped'].items())} "
                       "(docs/machines.md, « The closed list »)")
        mine = [(n["name"] + (f" ({', '.join(n['aliases'])})" if n["aliases"] else ""), n)
                for n in doc["nodes"] if n["provider"] == p["id"]]
        w = max([len(said) for said, _ in mine] + [0])
        out += [f"  {said:<{w}}  {_line(n)}" for said, n in mine]
    return out
