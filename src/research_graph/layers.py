"""``research_graph layers``: graph templates as layers (spec-brain-graph-templates, GT-1 and GT-5).

A layer is a fragment of a store's schema.yaml kept as data in the package (``templates/layers/<name>.yaml``): its node
types, its edge types with the endpoints each allows, its statuses and levels, its mode (``written`` by commands,
``generated`` by a sync, ``projected`` to a tool), the commands and views it feeds, the checks it gets, its GitNexus
projection and fictitious examples (ids ``example-*``, or a fictitious repo ``example`` where the engine fixes the id's
shape). The catalogue holds the layers real stores have proven; a domain template composes them and adds its own
layer file; the owner's own types go in a layer of their own (``local`` by convention), which nothing here touches.

A store's schema.yaml is the union of its layers (:func:`compose`): a node type belongs to one layer only (two layers
may share an edge name: an edge is a name), ``templates:`` records each layer's version, ``endpoints:`` the edge
endpoints research_graph check verifies (validate.endpoint_errors) and ``edge_props:`` the rules on an edge type's props
(schema.EdgeProps, validate.edge_prop_errors; one layer states an edge's rules). Adding a layer to a store is a plan, then its
write (:func:`add_plan`): the schema's own text is kept, the new types, edges, statuses and layer appended, and the
result checked by parsing it back and loading the store with it. Nothing is ever removed or renamed here: a type
renamed or retired is a migration (brain template upgrade, a later item).

    research_graph layers [--json]                          the catalogue, and the store's layers
    research_graph layers --by-speciality [--json]          the catalogue grouped by speciality (GA-3)
    research_graph layers show NAME [--json]                one layer
    research_graph layers compose NAME... [--owner X]       the schema.yaml those layers make
    research_graph layers add NAME... [--write]             add them to --store: the plan, then --write
    research_graph layers propose --typology T --stage S    the layers that stage proposes that the store lacks
"""

from __future__ import annotations

import difflib
import re
import textwrap
from dataclasses import dataclass, field
from functools import lru_cache
from importlib.resources import files
from pathlib import Path

import yaml

from . import yamlio
from .loader import ValidationError, load_store
from .schema import ANY, parse_edge_props, parse_schema
from .validate import edge_prop_errors, endpoint_errors

LAYERS = files(__package__) / "templates" / "layers"
MODES = ("written", "generated", "projected")
REQUIRED = ("name", "version", "title", "mode", "node_types", "statuses")
KEYS = set(REQUIRED) | {"requires", "generator", "edge_types", "status_by_type", "levels", "required_props", "ids",
                        "commands", "views", "checks", "projection", "lifecycle", "examples", "edge_props",
                        "typology", "role", "speciality", "since", "status_since"}
# What a layer says of itself for the graph atlas (brain graphs --atlas, docs: README.md « Graph templates »): the kind
# of graph it is, its role and the speciality it serves (GA-3). Each list is closed with ``other``; a layer file may
# name a value it does not hold (a newer catalogue's), read and shown as written, never refused.
TYPOLOGIES = ("property-multigraph", "link-graph", "code-property-graph", "graph-of-graphs", "architecture",
              "bipartite-registry", "neural", "rdf", "simulation", "other")
ROLES = ("source", "generated", "view", "import", "analysis", "export", "other")
SPECIALITIES = ("development", "decisions", "operations", "research", "knowledge", "other")
ATLAS_KEYS = ("typology", "role", "speciality")
TOKEN_RE = re.compile(r"[a-z][a-z0-9-]*")
NAME_RE = re.compile(r"[a-z][a-z0-9_]*")
# the schema.yaml keys a composition writes, in order
SCHEMA_KEYS = ("templates", "node_types", "edge_types", "statuses", "levels", "layers", "status_by_type",
               "required_props", "endpoints", "edge_props")
LIST_KEYS = ("templates", "node_types", "edge_types", "statuses", "levels")
MAP_KEYS = ("layers", "status_by_type", "required_props", "endpoints", "edge_props")
WIDTH = 120


class LayerError(ValueError):
    """A layer file, a name or a composition that does not hold: nothing is composed or written."""


@dataclass(frozen=True)
class Layer:
    name: str
    version: int
    title: str
    mode: str
    node_types: dict[str, str]
    edges: dict[str, tuple[dict, ...]]          # edge -> its {from, to} pairs as written ("*" or a list), maybe none
    statuses: tuple[str, ...]
    requires: tuple[str, ...] = ()
    status_by_type: dict[str, tuple[str, ...]] = field(default_factory=dict)
    levels: tuple[str, ...] = ()
    required_props: dict[str, tuple[str, ...]] = field(default_factory=dict)
    data: dict = field(default_factory=dict, compare=False)   # the file as read: commands, views, examples...
    source: str = ""
    # edge -> the rules on its props as written ({required, values, required_if}: schema.EdgeProps), one of its edges
    edge_props: dict[str, dict] = field(default_factory=dict)
    # node type -> the layer version it joined at, for a type that joined after version 1 (its file's ``since:``)
    since: dict[str, int] = field(default_factory=dict)
    # node type -> {status: the layer version it joined at}, for a status that joined after version 1 (``status_since:``)
    status_since: dict[str, dict[str, int]] = field(default_factory=dict)

    def types_at(self, version: int) -> list[str]:
        """Its node types at ``version``: those that joined at that version or before, in its order."""
        return [t for t in self.node_types if self.since.get(t, 1) <= version]

    def joined(self, after: int, version: int | None = None) -> dict[str, list[str]]:
        """The statuses that joined its types after version ``after`` and up to ``version`` (None: its own), by type, in
        its order."""
        upto = self.version if version is None else version
        found = {t: [s for s in self.status_by_type.get(t, self.statuses) if after < said.get(s, 1) <= upto]
                 for t, said in self.status_since.items()}
        return {t: names for t, names in found.items() if names}

    def version_held(self, types, statuses: dict | None = None) -> int | None:
        """The highest version of the layer whose node types are all in ``types`` (a store's entry of ``layers:``),
        None when not even version 1's are: a store's layer at an older version is the layer, at that version.
        ``statuses`` (:func:`_allowed`: the statuses a store allows, by type): the statuses that joined by that version
        are wanted too, so a version made of a status alone is told from the one before."""
        held = set(types)
        return max((v for v in range(1, self.version + 1) if set(self.types_at(v)) <= held
                    and (statuses is None or all(set(names) <= set(statuses.get(t) or ())
                                                 for t, names in self.joined(1, v).items()))), default=None)

    def lifecycle(self) -> dict:
        return self.data.get("lifecycle") or {}

    def atlas(self) -> dict:
        """What the layer says of itself for the graph atlas: ``{typology, role, speciality}``, ``None`` where its file
        says nothing."""
        return {key: self.data.get(key) for key in ATLAS_KEYS}

    def ref(self) -> dict:
        """Its entry in a schema's ``templates:``."""
        return {"layer": self.name, "version": self.version}


def speciality_groups(pairs) -> list[tuple[str | None, list]]:
    """``(speciality, item)`` pairs grouped by speciality (GA-3), each group's items in their given order: the
    specialities of ``SPECIALITIES`` in its order first, then any other word as written (a newer catalogue's: shown,
    never refused), sorted, then ``None`` (an item that says no speciality: a store's own layer, no layer)."""
    groups: dict[str | None, list] = {}
    for spec, item in pairs:
        groups.setdefault(spec or None, []).append(item)
    words = [s for s in groups if s is not None]
    order = [s for s in SPECIALITIES if s in groups] + sorted(set(words) - set(SPECIALITIES))
    return [(s, groups[s]) for s in order] + ([(None, groups[None])] if None in groups else [])


# --- reading a layer -----------------------------------------------------------------------------------------------

def _strs(value, where: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise LayerError(f"{where}: a list of names")
    return tuple(value)


def _end(value, where: str):
    if value == ANY or (isinstance(value, list) and value and all(isinstance(v, str) and v for v in value)):
        return value
    raise LayerError(f"{where}: a list of node types or \"*\"")


def _keys(data, where: str) -> None:
    if not isinstance(data, dict):
        raise LayerError(f"{where}: a mapping")
    said = [f"misses {', '.join(k for k in REQUIRED if k not in data)}"] if set(REQUIRED) - set(data) else []
    said += [f"unknown key(s) {', '.join(sorted(set(data) - KEYS))}"] if set(data) - KEYS else []
    if said:
        raise LayerError(f"{where}: " + "; ".join(said))


def _whole(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 1


# a layer's head: (the key, what it must be, what it is said to be)
_HEAD = (("name", lambda v: isinstance(v, str) and bool(NAME_RE.fullmatch(v)), "name is lower case letters, digits "
                                                                                "and '_'"),
         ("version", _whole, "version is a whole number, 1 or more"),
         ("mode", lambda v: v in MODES, f"mode is one of {', '.join(MODES)}"),
         ("node_types", lambda v: isinstance(v, dict) and all(isinstance(t, str) and t for t in v),
          "node_types maps each type to a line that says what it is"))


def _token(v) -> bool:
    return v is None or (isinstance(v, str) and bool(TOKEN_RE.fullmatch(v)))


def _head(data, source: str) -> str:
    """The layer's name, once its keys, name, version, mode and types hold."""
    _keys(data, f"layer {source or '?'}")
    for key, ok, said in _HEAD:
        if not ok(data[key]):
            raise LayerError(f"layer {data['name'] if key != 'name' else source or '?'}: {said}")
    for key in ATLAS_KEYS:
        if not _token(data.get(key)):
            raise LayerError(f"layer {data['name']}: {key} is one word, lower case letters, digits and '-'")
    return data["name"]


def _pairs(et: str, spec, where: str) -> tuple[dict, ...]:
    """An edge type's {from, to} pairs: a mapping with from and to, a list of them, or a mapping without (none)."""
    if not isinstance(spec, (list, dict)):
        raise LayerError(f"{where}: edge_types[{et}]: a {{from, to, why}} mapping, a list of them, or {{why}}")
    pairs = spec if isinstance(spec, list) else ([spec] if "from" in spec or "to" in spec else [])
    out = []
    for i, p in enumerate(pairs):
        if not isinstance(p, dict) or "from" not in p or "to" not in p:
            raise LayerError(f"{where}: edge_types[{et}][{i}]: from and to")
        out.append({"from": _end(p["from"], f"{where}: edge_types[{et}][{i}].from"),
                    "to": _end(p["to"], f"{where}: edge_types[{et}][{i}].to")})
    return tuple(out)


def _per_type(raw, types, key: str, where: str, allowed=None) -> dict[str, tuple[str, ...]]:
    """``status_by_type`` or ``required_props``: {one of its types: names}, a status among ``allowed``."""
    out = {}
    for t, names in (raw or {}).items():
        if t not in types:
            raise LayerError(f"{where}: {key}: {t!r} is not one of its types")
        out[t] = _strs(names, f"{where}: {key}[{t}]")
        stray = sorted(set(out[t]) - set(allowed)) if allowed is not None else []
        if stray:
            raise LayerError(f"{where}: {key}[{t}]: {stray} not in statuses")
    return out


def _since(raw, types, version: int, where: str) -> dict[str, int]:
    """``since``: {one of its types: the version it joined at, 1 to the layer's version}; a type it does not name
    joined at version 1, and one type at least did."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise LayerError(f"{where}: since: a mapping of its types to the version each joined at")
    for t, v in raw.items():
        if t not in types:
            raise LayerError(f"{where}: since: {t!r} is not one of its types")
        if not _whole(v) or v > version:
            raise LayerError(f"{where}: since[{t}]: a whole number from 1 to its version ({version})")
    if all(raw.get(t, 1) > 1 for t in types):
        raise LayerError(f"{where}: since: no type at version 1: a layer holds one from its first version")
    return {t: v for t, v in raw.items() if v > 1}


def _status_since(raw, types, allowed: dict, version: int, where: str) -> dict[str, dict[str, int]]:
    """``status_since``: {one of its types: {one of that type's statuses: the version it joined at, 1 to the layer's}};
    a status it does not name joined with its type."""
    if raw is None:
        return {}
    if not isinstance(raw, dict) or not all(isinstance(said, dict) for said in raw.values()):
        raise LayerError(f"{where}: status_since: a mapping of its types to {{status: the version it joined at}}")
    for t, said in raw.items():
        if t not in types:
            raise LayerError(f"{where}: status_since: {t!r} is not one of its types")
        for s, v in said.items():
            if s not in allowed[t]:
                raise LayerError(f"{where}: status_since[{t}]: {s!r} is not one of its statuses")
            if not _whole(v) or v > version:
                raise LayerError(f"{where}: status_since[{t}][{s}]: a whole number from 1 to its version ({version})")
    found = {t: {s: v for s, v in said.items() if v > 1} for t, said in raw.items()}
    return {t: said for t, said in found.items() if said}


def parse_layer(data, source: str = "") -> Layer:
    """A layer from a layer file's data, checked."""
    name = _head(data, source)
    where = f"layer {name}"
    types = data["node_types"]
    statuses = _strs(data["statuses"], f"{where}: statuses")
    edges = {et: _pairs(et, spec, where) for et, spec in (data.get("edge_types") or {}).items()}
    edge_props = data.get("edge_props") or {}
    try:
        parse_edge_props(edge_props, frozenset(edges), f"{where}: edge_props")
    except ValueError as exc:
        raise LayerError(str(exc).replace("unknown edge type", "not one of its edges")) from exc
    by_type = _per_type(data.get("status_by_type"), types, "status_by_type", where, statuses)
    return Layer(name, data["version"], str(data["title"]), data["mode"], dict(types), edges, statuses,
                 _strs(data.get("requires"), f"{where}: requires"),
                 by_type, _strs(data.get("levels"), f"{where}: levels"),
                 _per_type(data.get("required_props"), types, "required_props", where), data, source,
                 dict(edge_props), _since(data.get("since"), types, data["version"], where),
                 _status_since(data.get("status_since"), types, {t: by_type.get(t, statuses) for t in types},
                               data["version"], where))


def load_layer_file(path: str | Path) -> Layer:
    """A layer of a file of its own (a domain template's layer)."""
    try:
        data = yamlio.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise LayerError(f"layer file {path}: {exc}") from exc
    return parse_layer(data, str(path))


def _one_layer_each(layers, where: str) -> None:
    """A node type belongs to one layer only."""
    owner: dict[str, str] = {}
    for layer in layers:
        for t in layer.node_types:
            if t in owner:
                raise LayerError(f"{where}type {t} is in layers {owner[t]} and {layer.name}: a type belongs to one "
                                 "layer")
            owner[t] = layer.name


@lru_cache(maxsize=1)
def catalogue() -> dict[str, Layer]:
    """The engine's layers, by name: each file's name is its layer's, a node type is in one layer only, and what a
    layer requires is in the catalogue."""
    out: dict[str, Layer] = {}
    for f in sorted((p for p in LAYERS.iterdir() if p.name.endswith(".yaml")), key=lambda p: p.name):
        layer = parse_layer(yamlio.loads(f.read_text(encoding="utf-8")), f"templates/layers/{f.name}")
        if f.name != f"{layer.name}.yaml":
            raise LayerError(f"templates/layers/{f.name}: holds layer {layer.name!r}")
        out[layer.name] = layer
    _one_layer_each(out.values(), "the catalogue: ")
    _one_rule_each(out.values(), "the catalogue: ")
    unknown = [(la.name, r) for la in out.values() for r in la.requires if r not in out]
    if unknown:
        raise LayerError(f"layer {unknown[0][0]}: requires {unknown[0][1]!r}, which is not in the catalogue")
    return out


def resolve(names, extra: dict[str, Layer] | None = None) -> list[Layer]:
    """The layers ``names`` names with what they require, each once, a layer after those it requires; ``extra``:
    layers of files of their own (a domain template's), by name, never one of the catalogue's names."""
    cat, extra = catalogue(), dict(extra or {})
    clash = sorted(set(extra) & set(cat))
    if clash:
        raise LayerError(f"layer {', '.join(clash)}: a name of the catalogue's; a template's own layer has its own")
    known = {**cat, **extra}
    out: list[Layer] = []

    def visit(name: str, path: tuple[str, ...]) -> None:
        if any(la.name == name for la in out):
            return
        if name in path:
            raise LayerError(f"layers: a cycle of requires: {' -> '.join(path + (name,))}")
        if name not in known:
            raise LayerError(f"layer {name!r}: not in the catalogue ({', '.join(sorted(cat))})")
        for r in known[name].requires:
            visit(r, path + (name,))
        out.append(known[name])

    for n in names:
        visit(n, ())
    return out


# --- composing ----------------------------------------------------------------------------------------------------

def _union(seqs) -> list:
    out: list = []
    for seq in seqs:
        out += [x for x in seq if x not in out]
    return out


# what each layer gives to a schema's list and mapping keys
_LISTS = {"node_types": lambda la: list(la.node_types), "edge_types": lambda la: list(la.edges),
          "statuses": lambda la: list(la.statuses), "levels": lambda la: list(la.levels)}
_MAPS = {"layers": lambda la: {la.name: list(la.node_types)},
         "status_by_type": lambda la: {t: list(s) for t, s in la.status_by_type.items()},
         "required_props": lambda la: {t: list(k) for t, k in la.required_props.items()}}


def _grown_endpoints(ends: dict, new: list[Layer], ends_for: set[str] | None) -> dict:
    """``ends`` with the pairs of ``new``'s edges (those in ``ends_for``; None: every edge), each pair once."""
    out = dict(ends)   # an edge the layers leave alone keeps its text's form (a mapping or a list)
    for la in new:
        for et, pairs in la.edges.items():
            if pairs and (ends_for is None or et in ends_for):
                have = _listed(out.get(et))
                out[et] = have + [dict(p) for p in pairs if p not in have]
    return out


def _listed(value) -> list:
    return [] if value is None else list(value) if isinstance(value, list) else [value]


def merged(data: dict, new: list[Layer], ends_for: set[str] | None = None,
           props_for: set[str] | None = None) -> dict:
    """The schema data ``data`` becomes with the layers ``new`` added (``data`` empty: their composition). An empty
    optional key stays out. ``ends_for`` and ``props_for``: the edges whose endpoints and prop rules the layers bring
    (None: every edge)."""
    out = dict(data)
    for key, of in _LISTS.items():
        value = _union([data.get(key) or []] + [of(la) for la in new])
        if value or key in data:
            out[key] = value
    for key, of in _MAPS.items():
        value = dict(data.get(key) or {})
        for la in new:
            value.update(of(la))
        if value or key in data:
            out[key] = value
    ends = _grown_endpoints(data.get("endpoints") or {}, new, ends_for)
    if ends:
        out["endpoints"] = ends
    rules = dict(data.get("edge_props") or {})
    for la in new:   # a rule the schema holds already is kept (never replaced: the text keeps it too)
        rules.update({et: r for et, r in la.edge_props.items() if (props_for is None or et in props_for)
                      and et not in rules})
    if rules:
        out["edge_props"] = rules
    out["templates"] = list(data.get("templates") or []) + [la.ref() for la in new]
    return out


def _one_rule_each(layers, where: str = "") -> None:
    """An edge's prop rules come from one layer, or from layers that say the same."""
    seen: dict[str, Layer] = {}
    for la in layers:
        for et, rules in la.edge_props.items():
            if et in seen and seen[et].edge_props[et] != rules:
                raise LayerError(f"{where}edge {et}: prop rules in layers {seen[et].name} and {la.name} differ: one "
                                 "layer owns them")
            seen.setdefault(et, la)


def compose_layers(layers: list[Layer], owner: str | None = None) -> dict:
    """The schema data of ``layers`` (resolved), ``owner`` first when given; refused unless the loader accepts it."""
    _one_layer_each(layers, "")
    _one_rule_each(layers)
    data = {**({"owner": owner} if owner else {}), **merged({}, layers)}
    parse_schema(data)
    return data


def compose(names, owner: str | None = None, extra: dict[str, Layer] | None = None) -> dict:
    return compose_layers(resolve(names, extra), owner)


# --- the text ----------------------------------------------------------------------------------------------------

def flow(value) -> str:
    """One value in YAML flow style (a list, a mapping, a scalar), as a schema.yaml line holds it."""
    return yaml.safe_dump(value, default_flow_style=True, width=10**6, sort_keys=False,
                          allow_unicode=True).strip().removesuffix("...").strip()


def _continuation(items: list[str], col: int, first: str = "") -> list[str]:
    """``first`` then ``items``, the lines after the first indented by ``col``, wrapped at :data:`WIDTH`, the last
    one closing the list."""
    lines, line = [], first or " " * col
    for i, item in enumerate(items):
        piece = item + (", " if i < len(items) - 1 else "]")
        if len(line) + len(piece.rstrip()) > WIDTH and line.strip() and not line.endswith("["):
            lines.append(line.rstrip())
            line = " " * col
        line += piece
    return lines + [line]


def _wrapped(head: str, items: list[str]) -> list[str]:
    """``head [a, b, ...]`` wrapped at :data:`WIDTH`, the continuation lines under the first item."""
    return _continuation(items, len(head) + 1, head + "[") if items else [head + "[]"]


def _entry(pad: str, key: str, value) -> list[str]:
    """One entry of a mapping: a list of names wrapped, another value on its line, or as a block list (a block mapping)
    when that line would pass :data:`WIDTH`."""
    if isinstance(value, list) and all(isinstance(x, str) for x in value):
        return _wrapped(f"{pad}{key}: ", [flow(x) for x in value])
    line = f"{pad}{key}: {flow(value)}"
    if len(line) <= WIDTH or not isinstance(value, (list, dict)) or not value:
        return [line]
    if isinstance(value, dict):
        return [f"{pad}{key}:"] + [ln for k, v in value.items() for ln in _entry(pad + "  ", flow(k), v)]
    return [f"{pad}{key}:"] + [f"{pad}  - {flow(x)}" for x in value]


def _key_lines(key: str, value) -> list[str]:
    if key == "templates":
        return ["templates:   # the catalogue's layers that composed this schema (research_graph layers)"] + \
            [f"  - {flow(t)}" for t in value]
    if isinstance(value, list):
        return _wrapped(f"{key}: ", [flow(v) for v in value])
    return [f"{key}:"] + [ln for k, v in value.items() for ln in _entry("  ", k, v)]


def render(data: dict, header: str = "") -> str:
    """A schema.yaml text for a composition (:func:`compose`)."""
    out = [f"# {ln}".rstrip() for ln in header.splitlines()] if header else []
    if data.get("owner"):
        out.append(f"owner: {flow(data['owner'])}")
    for key in SCHEMA_KEYS:
        if key in data:
            out += _key_lines(key, data[key])
    return "\n".join(out) + "\n"


def header_for(layers: list[Layer]) -> str:
    text = ("The vocabulary of this graph store, composed from the catalogue's layers (research_graph layers): "
            f"{', '.join(la.name for la in layers)}. research_graph check validates every node and edge against it, "
            "endpoints included. Add a layer with research_graph layers add NAME (a plan, then --write); your own "
            "types go in a layer of your own (local), which no command of the catalogue touches.")
    return "\n".join(textwrap.wrap(text, WIDTH - 2))


# --- a store's layers --------------------------------------------------------------------------------------------

def store_layers(data: dict) -> dict:
    """What a schema's data holds of the catalogue: ``recorded`` (its ``templates:``), ``present`` (the catalogue's
    layers whose name and types it has, or recorded), ``exact`` (those whose types are those of the version they hold,
    no more), ``other`` (its layers that are not the catalogue's). A layer whose types are those of an older version of the
    catalogue's (a type joined it later: its ``since:``) is present at that version, never a stranger of that name;
    ``versions``: each present layer's version, the one recorded, else the highest whose types it holds (None: recorded
    without a version)."""
    cat = catalogue()
    layers = {n: set(ts or []) for n, ts in (data.get("layers") or {}).items()}
    recorded = _recorded(data)
    held, exact = _held(cat, layers, _allowed(data))
    present = list(held) + [n for n, _ in recorded if n in cat and n not in held]
    said = {n: v for n, v in recorded if n in cat and _whole(v)}
    return {"recorded": recorded, "present": present, "exact": exact,
            "versions": {n: said.get(n, held.get(n)) for n in present}, "other": [n for n in layers if n not in cat]}


def _allowed(data: dict) -> dict[str, list]:
    """The statuses a store's schema allows each of its types: the type's own list, else every status."""
    by_type, every = data.get("status_by_type") or {}, data.get("statuses") or []
    return {t: list(by_type.get(t) or every) for t in data.get("node_types") or []}


def _held(cat: dict[str, Layer], layers: dict[str, set], statuses: dict[str, list]) -> tuple[dict[str, int], list[str]]:
    """The catalogue's layers a store's ``layers:`` holds, each with the highest version whose types and joined statuses it
    has, and those whose types are that version's, no more."""
    held = {n: cat[n].version_held(ts, statuses) for n, ts in layers.items() if n in cat}
    held = {n: v for n, v in held.items() if v is not None}
    return held, [n for n, v in held.items() if set(cat[n].types_at(v)) == layers[n]]


def _recorded(data: dict) -> list[tuple[str, int]]:
    return [(t.get("layer"), t.get("version")) for t in data.get("templates") or [] if isinstance(t, dict)]


def proposed(typology: str, stage: str) -> list[Layer]:
    """The catalogue's layers a typology may take and a stage proposes (each layer's ``lifecycle``)."""
    def takes(lc: dict) -> bool:
        typ, at = lc.get("typologies") or [], lc.get("proposed_at") or []
        return (ANY in typ or typology in typ) and (ANY in at or stage in at)
    return [la for la in catalogue().values() if takes(la.lifecycle())]


# --- editing a schema's text ---------------------------------------------------------------------------------------

_TOP = re.compile(r"^(?!-\s|-$)[^\s#]")   # a top-level key: not a comment, nor a list item at the margin


def _block(lines: list[str], key: str) -> tuple[int, int] | None:
    """(the line of top-level ``key:``, the end of its block: the next top-level line) or None."""
    pat = re.compile(rf"^{re.escape(key)}\s*:")
    start = next((i for i, ln in enumerate(lines) if pat.match(ln)), None)
    if start is None:
        return None
    end = next((j for j in range(start + 1, len(lines)) if _TOP.match(lines[j])), len(lines))
    return start, end


def _last_content(lines: list[str], start: int, end: int) -> int:
    """The block's last line that is neither blank nor a comment at the margin (one that heads the next key)."""
    return max([k for k in range(start + 1, end) if lines[k].strip() and not lines[k].startswith("#")],
               default=start)


def _strip_comment(line: str) -> str:
    """The line without a trailing comment (not inside quotes)."""
    quote = None
    for i, ch in enumerate(line):
        if quote:
            quote = None if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i].rstrip()
    return line.rstrip()


def _value(line: str) -> str:
    return _strip_comment(line).split(":", 1)[1].strip()


def _pad(lines: list[str], start: int, end: int, default: str = "  ") -> str:
    """The indentation of the block's first entry."""
    first = next((lines[k] for k in range(start + 1, end) if lines[k].strip() and
                  not lines[k].lstrip().startswith("#")), None)
    return first[:len(first) - len(first.lstrip())] if first else default


def _close_of(lines: list[str], start: int, end: int) -> int:
    """The line that closes the flow list opened on ``start``."""
    depth = 0
    for k in range(start, end):
        code = _strip_comment(lines[k])
        depth += code.count("[") - code.count("]")
        if depth <= 0:
            return k
    raise LayerError(f"schema.yaml: the list at line {start + 1} is not closed")


def _value_end(lines: list[str], start: int, stop: int) -> int:
    """The last line of the value written on ``start``, before ``stop``: neither a blank nor a comment line after it."""
    return max(k for k in range(start, stop) if k == start or _strip_comment(lines[k]).strip())


def _append_flow(lines: list[str], start: int, end: int, items: list[str]) -> None:
    k = _close_of(lines, start, end)
    code = _strip_comment(lines[k])
    rest, inner = lines[k][len(code):], code[:code.rfind("]")].rstrip()
    sep = "" if inner.endswith("[") else ", "
    if len(inner + sep + ", ".join(items) + "]") <= WIDTH:
        lines[k] = inner + sep + ", ".join(items) + "]" + rest
    else:   # the items on lines of their own, under the list's first item
        lines[k] = inner + ("," if sep else "") + rest
        lines[k + 1:k + 1] = _continuation(items, lines[start].index("[") + 1)


def _append_list(lines: list[str], key: str, items: list[str], block: bool = False) -> None:
    """Append ``items`` (flow texts) to the top-level list ``key``, flow or block, or add the key at the end."""
    if not items:
        return
    found = _block(lines, key)
    if found is None:
        lines += ([f"{key}:"] + [f"  - {x}" for x in items]) if block else _wrapped(f"{key}: ", items)
        return
    start, end = found
    if "[" in _value(lines[start]):
        _append_flow(lines, start, end, items)
        return
    pad = _pad(lines, start, end)
    last = _last_content(lines, start, end)
    lines[last + 1:last + 1] = [f"{pad}- {x}" for x in items]


def _append_map(lines: list[str], key: str, entries: list[tuple[str, object]]) -> None:
    """Append ``entries`` ((key, value)) to the top-level mapping ``key``, or add the key at the end."""
    if not entries:
        return
    found = _block(lines, key)
    if found is None:
        lines += [f"{key}:"] + [ln for k, v in entries for ln in _entry("  ", k, v)]
        return
    start, end = found
    if _value(lines[start]) not in ("", "{}"):
        raise LayerError(f"schema.yaml: {key} is not a block mapping")
    if _value(lines[start]) == "{}":
        lines[start] = f"{key}:"
    pad, last = _pad(lines, start, end), _last_content(lines, start, end)
    lines[last + 1:last + 1] = [ln for k, v in entries for ln in _entry(pad, k, v)]


def _grow_entry(lines: list[str], key: str, entry: str, value: list) -> None:
    """The entry ``entry`` of the top-level mapping ``key`` now holds ``value`` (its old items first). A list of names
    and a block list get the new items after their own, another value is written again; the comments beside it stay,
    what follows the entry is never touched, and an entry that holds ``value`` already is left as it is."""
    start, end = _block(lines, key) or (None, None)
    pat = re.compile(rf"^(\s+){re.escape(entry)}\s*:")
    i = next((k for k in range(start + 1, end) if pat.match(lines[k])), None) if start is not None else None
    if i is None:
        raise LayerError(f"schema.yaml: {key}: no entry {entry}")
    pad = pat.match(lines[i]).group(1)
    stop = next((k for k in range(i + 1, end) if lines[k].strip() and not lines[k].lstrip().startswith("#")
                 and len(lines[k]) - len(lines[k].lstrip()) <= len(pad)), end)
    if _value(lines[i]):
        close = _value_end(lines, i, stop)
        have = yaml.safe_load("\n".join(lines[i:close + 1]))[entry]
        if have == value:
            return
        old = _listed(have)
        if isinstance(have, list) and old == value[:len(old)] and all(isinstance(x, str) for x in value):
            _append_flow(lines, i, close + 1, [flow(x) for x in value[len(old):]])
            return
        notes = [ln[len(_strip_comment(ln)):].strip() for ln in lines[i:close + 1]]
        lines[i:close + 1] = [f"{pad}{n}" for n in notes if n] + _entry(pad, entry, value)
        return
    items = [k for k in range(i + 1, stop) if lines[k].lstrip().startswith("- ")]
    if not items:
        raise LayerError(f"schema.yaml: {key}: {entry} is not a list")
    item_pad = lines[items[0]][:len(lines[items[0]]) - len(lines[items[0]].lstrip())]
    lines[items[-1] + 1:items[-1] + 1] = [f"{item_pad}- {flow(x)}" for x in value[len(items):]]


def _grow_endpoints_text(lines: list[str], old: dict, new: dict) -> None:
    """The endpoints the store declares that gain pairs (an edge type two layers share), grown in the text."""
    for et in [et for et, value in new.items() if et in old and _listed(value) != _listed(old[et])]:
        _grow_entry(lines, "endpoints", et, _listed(new[et]))


def edited(text: str, data: dict, want: dict) -> str:
    """``text`` with what ``want`` adds to ``data`` appended, key by key, in the text's own style (its line ends
    kept)."""
    lines = text.splitlines()
    for key in LIST_KEYS:
        _append_list(lines, key, [flow(x) for x in _new_items(data, want, key)], block=key == "templates")
    for key in MAP_KEYS:
        _append_map(lines, key, [(k, want[key][k]) for k in _new_items(data, want, key)])
    _grow_endpoints_text(lines, data.get("endpoints") or {}, want.get("endpoints") or {})
    nl = "\r\n" if "\r\n" in text else "\n"
    return nl.join(lines) + (nl if text.endswith("\n") or not text else "")


def _new_items(data: dict, want: dict, key: str) -> list:
    """What ``want`` holds under ``key`` that ``data`` does not: list items, or a mapping's keys."""
    have = data.get(key) or ()
    return [x for x in want.get(key) or () if x not in have]


# --- adding a layer: a plan, then its write --------------------------------------------------------------------

@dataclass
class Plan:
    store: Path
    before: str
    after: str = ""
    added: list[str] = field(default_factory=list)      # the layers added, in order
    lines: list[str] = field(default_factory=list)      # what it adds, said
    problems: list[str] = field(default_factory=list)   # why it cannot be written

    def diff(self) -> str:
        return "".join(difflib.unified_diff(self.before.splitlines(keepends=True), self.after.splitlines(keepends=True),
                                            "schema.yaml", "schema.yaml (planned)"))


def _clashes(data: dict, new: list[Layer]) -> list[str]:
    """A type of a layer to add that the store already has (under another layer): refused, nothing moves."""
    where = {t: layer for layer, ts in (data.get("layers") or {}).items() for t in ts or []}
    known = set(data.get("node_types") or [])
    out = []
    for la in new:
        clash = [t for t in la.node_types if t in known]
        if clash:
            under = sorted({where[t] for t in clash if t in where})
            out.append(f"layer {la.name}: type(s) {', '.join(clash)} already in the store"
                       + (f" (layer {', '.join(under)})" if under else "")
                       + ": rename that layer to the catalogue's by hand first (no node moves), or keep your own")
    return out


def _older_ends(data: dict, have: dict, new: list[Layer]) -> list[str]:
    """A layer to add whose edges name a type the store lacks, one a later version of a layer it holds brings (a
    store's layer at an older version is present, its later types are not): refused, upgrade that layer first."""
    known = set(data.get("node_types") or []) | {t for la in new for t in la.node_types}
    owner = {t: la for la in catalogue().values() for t in la.node_types}
    out = []
    for la in new:
        named = {t for pairs in la.edges.values() for p in pairs for end in (p["from"], p["to"]) if end != ANY
                 for t in end}
        for t in sorted(named - known):
            if t in owner and owner[t].name in have["present"]:
                of = owner[t]
                out.append(f"layer {la.name}: its edges name {t}, of layer {of.name} since v{of.since.get(t, 1)}, "
                           f"which the store's {of.name} lacks: research_graph layers upgrade {of.name} first")
    return out


def _edge_split(data: dict, new: list[Layer]) -> tuple[set[str], list[str]]:
    """The edge types whose endpoints the layers declare (new to the store, or checked there already), and those left
    unchecked (in the store without endpoints)."""
    old, checked = set(data.get("edge_types") or []), set(data.get("endpoints") or {})
    edges = {et for la in new for et, ps in la.edges.items() if ps}
    return {et for et in edges if et not in old or et in checked}, sorted(edges & old - checked)


def _props_split(data: dict, new: list[Layer]) -> tuple[set[str], list[str]]:
    """The edge types whose prop rules the layers bring (new to the store, or ruled there already), and those left
    unchecked (in the store without rules: a layer never starts refusing the props of old edges)."""
    old, ruled = set(data.get("edge_types") or []), set(data.get("edge_props") or {})
    edges = {et for la in new for et in la.edge_props}
    return {et for et in edges if et not in old or et in ruled}, sorted(edges & old - ruled)


def _left_lines(left: list[str], left_props: list[str]) -> list[str]:
    return ([f"edge type(s) {', '.join(left)} already in the store without endpoints: left unchecked"] if left else []) \
        + ([f"edge type(s) {', '.join(left_props)} already in the store without prop rules: their props left "
            "unchecked"] if left_props else [])


def _wanted(data: dict, have: dict, new: list[Layer]) -> tuple[dict, list[str]]:
    """The schema data once ``new`` is added, and what is left unchecked, said (an edge type in the store without
    endpoints or prop rules: a layer never starts checking old edges). An edge type the store checks already gets the
    new pairs: more pairs only allow more, so no edge that passed is refused."""
    (ends_for, left), (props_for, left_props) = _edge_split(data, new), _props_split(data, new)
    base = data if "templates" in data else \
        {**data, "templates": [{"layer": n, "version": have["versions"][n]} for n in have["exact"]]}
    return merged(base, new, ends_for, props_for), _left_lines(left, left_props)


def _rehearse(store: Path, after: str, want: dict, foreign=None) -> list[str]:
    """The planned text read back and the store loaded with it (``foreign``: the ids of the other stores its edges may
    name, as research_graph check reads them): what would break."""
    try:
        got = yamlio.loads(after) or {}
    except yaml.YAMLError:
        got = None
    if not isinstance(got, dict) or {k: got.get(k) for k in want} != want:
        return ["the additions could not be placed in schema.yaml's text: edit it by hand; the composition is:\n"
                + render(want)]
    try:
        schema = parse_schema(got)
        graph = load_store(store, schema=schema, foreign=foreign)
        return endpoint_errors(graph, schema) + edge_prop_errors(graph, schema)
    except (ValueError, ValidationError) as exc:
        return [f"the store does not load with the planned schema: {exc}"]


def _to_add(data: dict, have: dict, names, extra) -> tuple[list[Layer], list[str], list[str]]:
    """The layers ``names`` adds (with what they require) that the store lacks, a line for each one named that it
    holds already, and the problems: a layer of the store's with a catalogue layer's name but not its types."""
    present, own = set(have["present"]), set(data.get("layers") or {})
    wanted = resolve(names, extra)
    return ([la for la in wanted if la.name not in present | own],
            [f"layer {n}: already in the store" for n in names if n in present],
            [f"layer {la.name}: the store has a layer of that name without the catalogue's types "
             f"({', '.join(la.types_at(1))} from its version 1): rename the store's layer first" for la in wanted
             if la.name in own - present])


def add_plan(store: str | Path, names, extra: dict[str, Layer] | None = None, foreign=None) -> Plan:
    """What adding the layers ``names`` (and what they require) to ``store`` writes in its schema.yaml: the text with
    the additions appended, read back and the store loaded with it (``foreign``: the ids of the other stores its edges
    may name, loader.read_foreign); ``problems`` say why it cannot be written."""
    store = Path(store)
    try:
        before = (store / "schema.yaml").read_bytes().decode("utf-8")   # its line ends as they are (CRLF kept)
    except (OSError, UnicodeDecodeError) as exc:
        raise LayerError(f"{store / 'schema.yaml'}: {exc}") from exc
    plan = Plan(store, before, after=before)
    data = yamlio.loads(before) or {}
    have = store_layers(data)
    new, plan.lines, plan.problems = _to_add(data, have, names, extra)
    plan.problems += _clashes(data, new) + _older_ends(data, have, new)
    if not new or plan.problems:
        return plan
    want, left = _wanted(data, have, new)
    try:
        plan.after = edited(before, data, want)
    except LayerError as exc:
        plan.problems.append(f"{exc}: edit schema.yaml by hand; the composition is:\n" + render(want))
    plan.added = [la.name for la in new]
    plan.lines += [f"add layer {la.name} v{la.version} ({la.mode}): {', '.join(la.node_types)}" for la in new]
    plan.lines += left
    plan.problems += [] if plan.problems else _rehearse(store, plan.after, want, foreign)
    return plan


def write(plan: Plan) -> Path:
    if plan.problems:
        raise LayerError("; ".join(plan.problems))
    path = plan.store / "schema.yaml"
    path.write_text(plan.after, encoding="utf-8", newline="\n")
    yamlio.clear()
    return path


# --- upgrading a layer: a plan, then its write -------------------------------------------------------------------

def _store_version(data: dict, name: str) -> int | None:
    """The version of layer ``name`` a schema records (its ``templates:``), None when it records none."""
    return next((v for n, v in _recorded(data) if n == name), None)


def _recorded_problem(la: Layer, recorded) -> str | None:
    """Why the version a store records for ``la`` cannot be upgraded from, or None: a version that is not a whole
    number (text, a float, a boolean: never compared nor rewritten), or one a later engine wrote."""
    if recorded is not None and (not isinstance(recorded, int) or isinstance(recorded, bool)):
        return (f"layer {la.name}: templates: records version {flow(recorded)}, not a whole number: write the version "
                "the store holds by hand (research_graph layers --json says it under store.versions)")
    if recorded is not None and recorded > la.version:
        return (f"layer {la.name}: v{recorded} in the store, written by a later engine (this one knows v{la.version}): "
                "upgrade the engine")
    return None


def _upgrade_one(data: dict, la: Layer, plan: Plan) -> dict | None:
    """What upgrading the store's layer ``la.name`` to the catalogue's adds, or None (up to date, or refused: said in
    ``plan``). The store's own types in that layer stay; nothing is removed or renamed."""
    mine = list((data.get("layers") or {}).get(la.name) or [])
    recorded = _store_version(data, la.name)
    if not mine and recorded is None:
        plan.problems.append(f"layer {la.name}: not in the store: research_graph layers add {la.name}")
        return None
    said = _recorded_problem(la, recorded)
    if said:
        plan.problems.append(said)
        return None
    new_types = [t for t in la.node_types if t not in mine]
    clash = [t for t in new_types if t in (data.get("node_types") or [])]
    if clash:
        plan.problems.append(f"layer {la.name}: type(s) {', '.join(clash)} already in the store under another "
                             "layer: move them by hand first (no node moves)")
        return None
    held = la.version_held(mine, _allowed(data))
    # a status the store left out of a version it holds is its choice: only those that joined since are added
    joined = {t: [s for s in names if s not in _allowed(data).get(t, ())]
              for t, names in la.joined(recorded or held or 0).items() if t not in new_types}
    joined = {t: names for t, names in joined.items() if names}
    if not new_types and not joined and recorded in (None, la.version) and \
            all(et in (data.get("edge_types") or []) for et in la.edges):
        plan.lines.append(f"layer {la.name}: up to date (v{la.version})")
        return None
    return {"types": mine + new_types, "new": new_types, "from": recorded, "held": held, "joined": joined}


def upgrade_plan(store: str | Path, names, foreign=None) -> Plan:
    """What upgrading the store's layers ``names`` to the catalogue's versions writes in its schema.yaml: the types,
    edges, statuses, statuses by type, required props, endpoints and edge prop rules the newer version adds (appended,
    the store's text kept; a rule the store holds for an edge is kept as it is), its entry of ``layers:`` grown (the
    store's own types in it kept) and its ``templates:`` version moved when it records one. A layer version only ever adds (the format rule): nothing is removed or renamed."""
    store = Path(store)
    try:
        before = (store / "schema.yaml").read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise LayerError(f"{store / 'schema.yaml'}: {exc}") from exc
    plan = Plan(store, before, after=before)
    data = yamlio.loads(before) or {}
    cat = catalogue()
    todo = []
    for n in names:
        if n not in cat:
            raise LayerError(f"layer {n!r}: not in the catalogue ({', '.join(sorted(cat))})")
        got = _upgrade_one(data, cat[n], plan)
        if got:
            todo.append((cat[n], got))
    if not todo or plan.problems:
        return plan
    new = [la for la, _ in todo]
    (ends_for, left), (props_for, left_props) = _edge_split(data, new), _props_split(data, new)
    want = merged({k: v for k, v in data.items() if k != "templates"}, new, ends_for, props_for)
    want.pop("templates", None)
    # a type (an edge) the store has keeps its own entry (never narrowed)
    for key in ("status_by_type", "required_props", "edge_props"):
        for t, v in (data.get(key) or {}).items():
            want[key][t] = v
    _only_what_joined(data, want, todo)
    for t, names in ((t, names) for _, got in todo for t, names in got["joined"].items()):
        if t in (data.get("status_by_type") or {}):
            want["status_by_type"][t] = [*data["status_by_type"][t], *names]
    want["layers"] = {**(data.get("layers") or {}), **{la.name: got["types"] for la, got in todo}}
    if "templates" in data:
        moved = {la.name for la in new}
        want["templates"] = [dict(t, version=cat[t["layer"]].version) if isinstance(t, dict)
                             and t.get("layer") in moved else t for t in data["templates"]]
    try:
        # the layers' entries and the templates' versions are moved in place below, never appended
        text = edited(before, {**data, "layers": want["layers"], "templates": want.get("templates")}, want)
        lines = text.splitlines()
        for la, got in todo:
            _grow_entry(lines, "layers", la.name, got["types"])
            for t in (t for t in got["joined"] if t in (data.get("status_by_type") or {})):
                _grow_entry(lines, "status_by_type", t, want["status_by_type"][t])
            if got["from"] is not None:
                _move_version(lines, la.name, got["from"], la.version)
        nl = "\r\n" if "\r\n" in before else "\n"
        plan.after = nl.join(lines) + (nl if before.endswith("\n") else "")
    except LayerError as exc:
        plan.problems.append(f"{exc}: edit schema.yaml by hand; the composition is:\n" + render(want))
        return plan
    plan.added = [la.name for la in new]
    for la, got in todo:
        said = [f"type {t}" for t in got["new"]] + [f"edge {et}" for et in la.edges
                                                     if et not in (data.get("edge_types") or [])] \
            + [f"status {t} {s}" for t, names in got["joined"].items() for s in names]
        was = f"v{got['from']}" if got["from"] is not None else \
            f"v{got['held']} by its types (no version recorded)" if got["held"] else "(no version recorded)"
        plan.lines.append(f"upgrade layer {la.name} {was} -> v{la.version}: {', '.join(said) or 'statuses'}")
    plan.lines += _left_lines(left, left_props)
    plan.problems += _rehearse(store, plan.after, want, foreign)
    return plan


def _only_what_joined(data: dict, want: dict, todo: list) -> None:
    """The statuses ``want`` adds to the store's: those that joined its types since, and those of the types it did not
    have. One the store left out stays out, and a type with no list of its own gets none: every status is its."""
    added = [s for la, got in todo for s in _union([*got["joined"].values(),
                                                    *(la.status_by_type.get(t, la.statuses) for t in got["new"])])]
    if "statuses" in want:
        want["statuses"] = _union([data.get("statuses") or [], added])
    listed, new = data.get("status_by_type") or {}, {t for _, got in todo for t in got["new"]}
    if "status_by_type" in want:
        want["status_by_type"] = {t: v for t, v in want["status_by_type"].items() if t in listed or t in new}
        if not want["status_by_type"] and "status_by_type" not in data:
            del want["status_by_type"]


def _move_version(lines: list[str], name: str, old: int, new: int) -> None:
    """The ``templates:`` entry of layer ``name`` moved from version ``old`` to ``new``, in place."""
    start, end = _block(lines, "templates") or (None, None)
    pat = re.compile(rf"(\blayer:\s*{re.escape(name)}\s*,\s*version:\s*){old}\b")
    for k in range(start + 1, end) if start is not None else ():
        if pat.search(lines[k]):
            lines[k] = pat.sub(rf"\g<1>{new}", lines[k])
            return
    raise LayerError(f"schema.yaml: templates: no {{layer: {name}, version: {old}}} line")
