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
  account (:func:`unfit`), whatever its field, and counts what it dropped by field, never the value.
- **The document.** ``brain machines --json`` prints ``machines/v1`` (``schemas/machines.schema.json``, the contract
  ``machines``): each provider with its state and its commit, then the machines. ``inventory`` holds ``cpu``,
  ``memory``, ``gpus`` and ``platform`` under the names the status document (``brain doctor --json``) gives them. All of
  it is **declared** by the project, nothing is measured: no machine is reached, no state is told.
"""

from __future__ import annotations

import json
import math
import re
import subprocess
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from . import atlaspin, config, docjoin, machine, paths, schema

KIND = "machines"            # its schema and its contract
V = 1
FORMAT = f"{KIND}/v{V}"
DIR = "inventory"            # under $BRAIN_HOME: one pinned copy per provider
PINNED, UNPINNED, UNREADABLE = "pinned", "unpinned", "unreadable"   # a provider's states
VERBS = ("wake", "shutdown")   # what can be asked of a machine from afar; cutting its power is never one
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
NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]{0,61}[A-Za-z0-9])?\Z")   # a machine's name, an alias
DAY = re.compile(r"\d{4}-\d\d-\d\d\Z")                       # the one text without a letter, a version apart
CLOCK = re.compile(r"\s@\s\d+(?:\.\d+)?\s?[GM]Hz\b", re.I)   # « CPU @ 2.40GHz »: the one @ that is no account
PUNCTUATION = frozenset(" ._+()-,®")   # no : / \ @ = ~ $ %: a path, a URL, an address with its port, a MAC, an account
UNFIT = re.compile("|".join((
    r"(?<!\d)\d{1,3}([ ._,-])\d{1,3}\1\d{1,3}\1\d{1,3}(?!\d)",              # an IPv4 address, whatever cuts it
    r"(?<!\d)(?:192[ ._-]168|172[ ._-](?:1[6-9]|2\d|3[01])|169[ ._-]254)(?!\d)",   # the start of a private one
    r"(?<![0-9a-z])[0-9a-f]{2}([ ._-])[0-9a-f]{2}(?:\2[0-9a-f]{2}){4}(?![0-9a-z])",   # a MAC by pairs
    r"(?<![0-9a-z])[0-9a-f]{4}([ ._-])[0-9a-f]{4}\3[0-9a-f]{4}(?![0-9a-z])",   # by fours, or a cut IPv6 address
    r"(?<![0-9a-z])(?=[0-9a-f]*\d)[0-9a-f]{12,}(?![0-9a-z])",               # a bare MAC, a digest, a UUID's end
    r"(?<![0-9a-z])(?=[a-z]*\d)(?=\d*[a-z])[0-9a-z]{16,}(?![0-9a-z])",      # a token, a long serial number
    r"(?<!\d)\d{7,}(?!\d)",                                                 # a serial, an account or a phone number
    r"(?<![\w.-])(?:\w(?:[\w-]*\w)?\.)+[a-z][\w-]*\w(?![\w-])",             # a host name with its domain, a file name
    r"(?<![0-9a-z])(?:serial(?: ?(?:number|no))?|s\.?n|service tag|asset tag|port|token|passw(?:or)?d|secret|login"
    r"|user(?:name)?|account)(?![0-9a-z])[ ._-]*[\w.-]*\d",                 # a value said by its label: port 22
)), re.I)
# A path of the file whose name says what it holds is refused in the configuration: a short serial number reads like
# any other word, so its text alone does not give it away. What proves that a machine can be woken may be such a path
# (``remote``): only whether it is there is read, never what it holds.
UNFIT_PATH = frozenset(
    "ip ips ipv4 ipv6 addr address addresses mac macs serial sn port ports token password passwd pass secret user "
    "username login account key keys url endpoint ssh broadcast uuid".split())


def unfit(text: str) -> bool:
    """Whether ``text`` may hold what never leaves the read project: an address (IPv4, IPv6, MAC, a host name with its
    domain, a URL), a path, a serial number, a port, a token or an account. It errs on the side of dropping: a model
    written ``A.Standard.B2`` reads like a host name and is dropped."""
    text = CLOCK.sub("", text)
    plain = all(c in PUNCTUATION or c.isalpha() or c in "0123456789" for c in text)
    return not plain or bool(UNFIT.search(text))


class _Reader:
    """Reads one machine's values, counting what it leaves out by the field's name."""

    def __init__(self, dropped: Counter):
        self.dropped = dropped

    def text(self, value, field: str, number: bool = False) -> str | None:
        """One line of text, or None. ``number``: a version, which YAML may give as a number (13, 24.04) and which
        needs no letter; any other text needs one, a day (2026-12-01) apart: a number alone could be a port."""
        if value is None or value == "":
            return None
        if number and isinstance(value, (int, float)) and not isinstance(value, bool):
            value = str(value)
        if isinstance(value, str):
            text = " ".join(unicodedata.normalize("NFKC", value).split())
            if not text:
                return None
            says = number or any(c.isalpha() for c in text) or DAY.match(text)
            if says and len(text) <= MAX_TEXT and not unfit(text):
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
        read, out = one or self.text, []
        for v in values if isinstance(values, list) else [values]:
            text = read(v, field)
            if text is not None and text not in out:
                out.append(text)
        return out

    def whole(self, value, field: str, most: int) -> int | None:
        if value is None:
            return None
        if isinstance(value, int) and not isinstance(value, bool) and 0 < value <= most:
            return value
        self.dropped[field] += 1
        return None

    def platform(self, value, field: str) -> dict:
        return {k: self.text(_dict(value).get(k), f"{field}.{k}", number=k == "version") for k in PLATFORM}


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _rows(value) -> list[dict]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def closed(raw: dict, dropped: Counter) -> dict | None:
    """A machine by the closed list, from ``raw`` (the same shape, its values not yet judged: :func:`_extract`'s, or a
    machine of a pinned copy); None without a name that may be shown. Every key is always there: None, or an empty
    list, when the project declares nothing. ``dropped`` counts what was left out, by field."""
    r = _Reader(dropped)
    name = r.name(raw.get("name"), "name")
    if name is None:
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
    out = {"name": r.name(raw.get("name"), "target.name"), "when": r.text(raw.get("when"), "target.when"),
           "roles": r.texts(raw.get("roles"), "target.roles"),
           "platform": r.platform(raw.get("platform"), "target.platform")}
    return out if out["name"] or out["when"] or out["roles"] or any(out["platform"].values()) else None


# --- the configuration: which field of the file means what ------------------------------------------------------------

class ProviderError(Exception):
    """A file this engine does not read as the provider's configuration says."""


def _paths(value) -> list[str]:
    return [p for p in (value if isinstance(value, list) else [value]) if isinstance(p, str) and p]


def _values(node, path: str) -> list:
    """The values at a dotted path of ``node`` (``hardware.disks[].size``: one per item of the list ``disks``)."""
    found = [node]
    for part in path.split("."):
        values = [v.get(part.removesuffix("[]")) for v in found if isinstance(v, dict)]
        found = [x for v in values if isinstance(v, list) for x in v] if part.endswith("[]") else values
    return [v for v in found if v is not None]


def _first(node, spec):
    """What the first of the paths that declares something holds."""
    return next((v for p in _paths(spec) for v in _values(node, p)), None)


def _all(node, spec) -> list:
    """What every path declares, in their order, a list's items one by one."""
    return [x for p in _paths(spec) for v in _values(node, p) for x in (v if isinstance(v, list) else [v])]


def _size(value, unit: str):
    """``value`` in ``unit`` as bytes; anything but a positive number as it is (:func:`closed` drops it)."""
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0:
        return round(value * UNITS[unit])
    return value


def _holds(value) -> bool:
    """Whether a value says yes: not absent, false, zero, empty, nor a word for no."""
    if isinstance(value, str):
        return value.strip().lower() not in ("", "false", "no", "off", "none", "null", "0")
    return bool(value)


def _can(node, spec) -> bool:
    """Whether a verb is offered: ``spec`` is a path that must hold, or a list of alternatives, each a path or a list
    of paths that must all hold."""
    alternatives = spec if isinstance(spec, list) else [spec]
    return any(_paths(one) and all(any(_holds(v) for v in _values(node, p)) for p in _paths(one))
               for one in alternatives)


def _platform(node, spec) -> dict:
    return {k: _first(node, _dict(spec).get(k)) for k in PLATFORM}


def _extract(name, node: dict, spec: dict) -> dict:
    """What the configuration reads of one machine of the file, in the document's shape, not yet judged
    (:func:`closed`)."""
    f = _dict(spec.get("fields"))
    cpu, memory, gpus, disks, target = (_dict(f.get(k)) for k in ("cpu", "memory", "gpus", "disks", "target"))
    return {
        "name": name, "aliases": _all(node, f.get("aliases")), "family": _first(node, f.get("family")),
        "roles": _all(node, f.get("roles")), "model": _first(node, f.get("model")),
        "inventory": {
            "cpu": {"model": _first(node, cpu.get("model")), "cores": _first(node, cpu.get("cores"))},
            "memory": {"total_bytes": _size(_first(node, memory.get("total")), memory.get("unit", "B"))},
            "gpus": [{"vendor": _first(g, gpus.get("vendor")), "name": _first(g, gpus.get("name")),
                      "vram_bytes": _size(_first(g, gpus.get("vram")), gpus.get("unit", "B"))}
                     for g in _all(node, gpus.get("each"))],
            "platform": _platform(node, f.get("platform"))},
        "disks": [{"total_bytes": _size(v, disks.get("unit", "B"))} for v in _all(node, disks.get("total"))],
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


def _words(path: str) -> set[str]:
    """The words of a path: ``hardware.serialNumber`` holds hardware, serial and number."""
    return set(re.split(r"[^a-z0-9]+", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", path).lower()))


def problems(pid: str, spec) -> list[str]:
    """What is wrong in ``inventory.providers.<pid>`` that the schema of config.json cannot say; [] when nothing is."""
    where = f"inventory.providers.{pid}"
    if not docjoin.NAME_RE.fullmatch(pid):
        return [f"{where}: a provider's id names its pinned copy: lower-case letters, digits, - and _"]
    fields = _dict(spec).get("fields")
    read = _mapped(fields, "fields") + _mapped(_dict(spec).get("key"), "key")
    out = [f"{where}.{field}: {path!r} names what never leaves the read project (an address, a serial number, a port, "
           "a key, an account)" for field, path in read if _words(path) & UNFIT_PATH]
    for name, size in (("memory", "total"), ("gpus", "vram"), ("disks", "total")):
        part = _dict(_dict(fields).get(name))
        if part.get(size) and part.get("unit") not in UNITS:
            out.append(f"{where}.fields.{name}: {size} needs its unit ({', '.join(UNITS)})")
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


def check(cfg) -> list[str]:
    """``brain config --check``'s lines on the providers: what the schema cannot say of them (:func:`problems`)."""
    return [f"{config.FILE}: {e}" for pid, spec in providers(cfg.data).items() for e in problems(pid, spec)]


# --- pinning ----------------------------------------------------------------------------------------------------------

def _machines(doc, spec: dict, where: str) -> list[tuple[object, dict]]:
    """(name, machine as written) of every machine of the file; :class:`ProviderError` on a version the provider does
    not read, or a document without the list it names. No message holds a value of the file."""
    accepted, at = [str(v) for v in spec.get("versions") or []], spec.get("version_path") or "version"
    if accepted and str(machine._dotted(doc, at)) not in accepted:
        raise ProviderError(f"{where}: its {at} is not one this provider reads ({', '.join(accepted)})")
    at = spec.get("nodes") or "nodes"
    nodes, key = machine._dotted(doc, at), spec.get("key") or "name"
    if isinstance(nodes, dict):
        return [(name, node) for name, node in nodes.items() if isinstance(node, dict)]
    if isinstance(nodes, list):
        return [(node.get(key), node) for node in nodes if isinstance(node, dict)]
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


def _read(checkout: Path, ref: str, file: str, spec: dict) -> tuple[str, list[dict], dict[str, int], str]:
    """(the commit, the machines, what was left out, "") of ``file`` at ``ref``, or (.., why it is refused)."""
    try:
        sha, why = atlaspin.commit_of(checkout, ref)
        doc, why = atlaspin.yaml_at(checkout, sha, file, "machines file") if sha else (None, why)
    except (OSError, subprocess.SubprocessError) as exc:
        return "", [], {}, f"{checkout}: git could not read it ({type(exc).__name__})"
    if why:
        return sha, [], {}, why
    where = f"{file} at {sha[:12]}"
    try:
        nodes, dropped = _judged([_extract(name, node, spec) for name, node in _machines(doc, spec, where)])
    except ProviderError as exc:
        return sha, [], {}, str(exc)
    return sha, nodes, dropped, "" if nodes else f"{where}: no machine with a name that may be shown"


def pin(root: Path, pid: str, checkout: Path, ref: str, now: datetime | None = None) -> tuple[dict | None, list[str]]:
    """Read the provider ``pid``'s file at ``ref`` from the clone ``checkout`` and write its machines, by the closed
    list, to its copy: (the copy, []), or (None, why), the copy pinned before kept."""
    known = providers(config.load(root).data)
    if pid not in known:
        return None, [f"{pid!r} is not a provider of config.json inventory.providers "
                      f"({', '.join(known) or 'none is declared'})"]
    spec = known[pid]
    errors = _wrong(pid, spec)
    if errors:
        return None, errors
    project, file = spec["project"], spec["file"].replace("\\", "/").lstrip("/")
    why = atlaspin.refused(root, project, checkout, ref, {"nodes": file})
    if why:
        return None, [why]
    sha, nodes, dropped, why = _read(checkout, ref, file, spec)
    if why:
        return None, [why]
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    copy = {"v": V, "provider": pid, "project": project, "pinned": {"ref": sha, "at": stamp}, "dropped": dropped,
            "nodes": nodes}
    from . import stateio
    stateio.write_atomic(copy_file(pid), json.dumps(copy, indent=1, ensure_ascii=False) + "\n")
    return copy, []


# --- the document -----------------------------------------------------------------------------------------------------

def _load(pid: str, project: str) -> tuple[dict | None, str, str]:
    """(the provider's pinned copy or None, its state, why it is not read). No reason holds a path of this machine."""
    f, said = copy_file(pid), f"$BRAIN_HOME/{DIR}/{pid}.json"
    if not f.is_file():
        return None, UNPINNED, f"not pinned on this machine: brain machines pin {pid} --from <a clone> --ref <commit>"
    try:
        copy = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        return None, UNREADABLE, f"{said}: not readable ({type(exc).__name__}): pin it again"
    v, pinned = _dict(copy).get("v"), _dict(_dict(copy).get("pinned"))
    if not isinstance(v, int) or isinstance(v, bool) or v > V:
        return None, UNREADABLE, f"{said}: its v is not one this engine reads ({V}): brain update, or pin it again"
    if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", str(pinned.get("ref"))) \
            or not isinstance(copy.get("nodes"), list):
        return None, UNREADABLE, f"{said}: not a pinned copy: pin it again"
    if copy.get("project") != project:
        return None, UNREADABLE, f"{said}: pinned from another project than config.json names now: pin it again"
    return copy, PINNED, ""


def _provider(pid: str, spec) -> tuple[dict, list[dict]]:
    """A provider's row and its machines: those of its pinned copy, judged again by the closed list."""
    wrong, project = _wrong(pid, spec), _dict(spec).get("project")
    project = project if isinstance(project, str) else ""
    copy, state, why = (None, UNREADABLE, wrong[0]) if wrong else _load(pid, project)
    row = {"id": pid, "project": project, "state": state, "reason": why, "pinned": None, "machines": 0, "dropped": {}}
    if copy is None:
        return row, []
    before = {k: n for k, n in _dict(copy.get("dropped")).items()
              if isinstance(n, int) and not isinstance(n, bool) and n > 0}
    nodes, dropped = _judged(_rows(copy["nodes"]), before)
    at = str(copy["pinned"].get("at"))
    row.update(pinned={"ref": copy["pinned"]["ref"],
                       "at": at if re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", at) else None},
               machines=len(nodes), dropped=dropped)
    return row, [{"name": n["name"], "provider": pid, **n} for n in nodes]


def document(cfg_data: dict | None) -> dict:
    """``machines/v1``: every declared provider with its state, then the machines of those pinned here, in the order
    of config.json and of each file. Reads the pinned copies only: no project, no machine, no network."""
    read = [_provider(pid, spec) for pid, spec in providers(cfg_data).items()]
    return {"v": V, "format": FORMAT, "providers": [row for row, _ in read], "nodes": [n for _, ns in read for n in ns]}


# --- brain doctor and the text view -----------------------------------------------------------------------------------

def doctor_block(cfg_data: dict | None, me: str) -> dict:
    """``brain doctor``'s ``inventory``: the providers that answer, ``local`` first, the names of the machines they
    give, this one first and once (its ``hosts.<name>.aliases`` are its other names in a project's file), and a note."""
    doc = document(cfg_data)
    if not doc["providers"]:
        return {"providers": ["local"], "nodes": [me],
                "note": "this machine alone: no inventory provider is declared (wi-brain-inventory-providers)"}
    other_names = _dict(machine.hosts(cfg_data).get(me)).get("aliases")
    mine = {me.lower(), *(a.lower() for a in _paths(other_names))}
    others = [n["name"] for n in doc["nodes"] if not mine & {a.lower() for a in (n["name"], *n["aliases"])}]
    return {"providers": ["local", *(p["id"] for p in doc["providers"] if p["state"] == PINNED)],
            "nodes": [me, *dict.fromkeys(others)],
            "note": "this machine; " + "; ".join(_said(p) for p in doc["providers"]) + " (brain machines)"}


def _said(p: dict) -> str:
    if p["state"] != PINNED:
        return f"{p['id']}: {p['state']}, {p['reason']}"
    when = f" on {p['pinned']['at'][:10]}" if p["pinned"]["at"] else ""
    return f"{p['id']}: {p['machines']} machine(s) declared, pinned at {p['pinned']['ref'][:12]}{when}"


def _gib(n: int | None) -> str:
    return "?" if n is None else f"{n / 2**30:.4g} GiB"


def _planned(target: dict) -> str:
    system = " ".join(v for v in (target["platform"]["distro"], target["platform"]["version"]) if v)
    said = ", ".join(v for v in (target["name"], system) if v) or ", ".join(target["roles"]) or "a change"
    return f"planned: {said}" + (f" ({target['when']})" if target["when"] else "")


def _line(n: dict) -> str:
    """One machine as text: what its project declares of it, nothing said where it declares nothing."""
    inv, platform = n["inventory"], n["inventory"]["platform"]
    facts = [n["family"], n["model"], inv["cpu"]["model"],
             inv["memory"]["total_bytes"] and f"{_gib(inv['memory']['total_bytes'])} of memory",
             *(f"{g['name'] or g['vendor'] or 'graphics card'} ({_gib(g['vram_bytes'])})" for g in inv["gpus"]),
             " ".join(v for v in (platform["distro"] or platform["os"], platform["version"]) if v), n["lifecycle"],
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
