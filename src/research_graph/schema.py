from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import yamlio

ANY = "*"   # an edge end of any node type (schema endpoints)


@dataclass
class Schema:
    node_types: frozenset[str]
    edge_types: frozenset[str]
    statuses: frozenset[str]
    levels: frozenset[str] = frozenset()
    # node type -> layer name (research, decisions, work, data, risk, platform). Optional.
    layers: dict[str, str] = field(default_factory=dict)
    # node type -> statuses allowed for that type; types not listed accept every global status.
    status_by_type: dict[str, frozenset[str]] = field(default_factory=dict)
    # who decides for this store (a person or a team): `pending` lists the items blocked on them. Optional.
    owner: str | None = None
    # node type -> the props a node of that type must carry, non-empty (a Lesson's trigger, anti_pattern, check).
    required_props: dict[str, tuple[str, ...]] = field(default_factory=dict)
    # edge type -> its allowed (source types, target types) pairs, None for any type; an edge type not listed is not
    # checked (research_graph check, validate.endpoint_errors). A type the store lacks never matches: it is there for
    # when its layer joins. Optional (research-graph 0.3.3; an older engine ignores it).
    endpoints: dict[str, tuple[tuple[frozenset[str] | None, frozenset[str] | None], ...]] = field(default_factory=dict)
    # the catalogue's layers that composed this schema, [{layer, version}] (research_graph layers). Optional.
    templates: tuple[tuple[str, int], ...] = ()
    # edge type -> the rules on its props (EdgeProps): research_graph check refuses an edge that breaks one, brain item
    # link refuses to write it. An edge type not listed is not checked. Optional (the concept layer's; an older engine
    # ignores the key and checks none).
    edge_props: dict[str, EdgeProps] = field(default_factory=dict)

    def layer_of(self, node_type: str | None) -> str | None:
        return self.layers.get(node_type) if node_type else None

    def allowed_statuses(self, node_type: str | None) -> frozenset[str]:
        return self.status_by_type.get(node_type, self.statuses) if node_type else self.statuses

    def missing_props(self, node_type: str | None, props) -> list[str]:
        """The required props of ``node_type`` that ``props`` lacks or leaves empty, in the schema's order."""
        props = props if isinstance(props, dict) else {}
        return [k for k in self.required_props.get(node_type or "", ()) if props.get(k) in EMPTY]

    def edge_prop_errors(self, edge_type: str | None, props) -> list[str]:
        """What an edge of ``edge_type`` with ``props`` breaks of its type's rules (``edge_props``), each said; [] when
        its type has none."""
        rules = self.edge_props.get(edge_type or "")
        return rules.errors(props) if rules else []


EMPTY = (None, "", [], {})


@dataclass(frozen=True)
class EdgeProps:
    """The rules on an edge type's props, a schema's ``edge_props`` entry:

    - ``required``: props the edge carries, non-empty;
    - ``values``: {prop: the values it may take}, checked when the prop is there;
    - ``required_if``: {prop: {value: the props required when the prop has that value}}.

    A key of the entry this engine does not know is left out of the check (a later engine's rule is read, never
    refused), so an older engine loads a schema a newer one wrote."""
    required: tuple[str, ...] = ()
    values: dict[str, tuple[str, ...]] = field(default_factory=dict)
    required_if: dict[str, dict[str, tuple[str, ...]]] = field(default_factory=dict)

    def errors(self, props) -> list[str]:
        props = props if isinstance(props, dict) else {}
        out = [f"needs prop {k}" for k in self.required if props.get(k) in EMPTY]
        for k, allowed in self.values.items():
            v = props.get(k)
            if v not in EMPTY and str(v) not in allowed:
                out.append(f"prop {k} is {v!r}, not one of {', '.join(allowed)}")
        for k, by_value in self.required_if.items():
            v = props.get(k)
            for need in by_value.get(str(v), ()) if v not in EMPTY else ():
                if props.get(need) in EMPTY:
                    out.append(f"needs prop {need} when {k} is {v}")
        return out


def _layers(data: dict, node_types: frozenset[str]) -> dict[str, str]:
    layers: dict[str, str] = {}
    for layer, types in (data.get("layers") or {}).items():
        for t in types or []:
            if t not in node_types:
                raise ValueError(f"schema layers: {layer!r} lists unknown node type {t!r}")
            if t in layers:
                raise ValueError(f"schema layers: node type {t!r} is in {layers[t]!r} and {layer!r}")
            layers[t] = layer
    return layers


def _status_by_type(data: dict, node_types: frozenset[str], statuses: frozenset[str]) -> dict[str, frozenset[str]]:
    status_by_type: dict[str, frozenset[str]] = {}
    for t, allowed in (data.get("status_by_type") or {}).items():
        if t not in node_types:
            raise ValueError(f"schema status_by_type: unknown node type {t!r}")
        unknown = set(allowed) - statuses
        if unknown:
            raise ValueError(f"schema status_by_type[{t}]: statuses not in `statuses`: {sorted(unknown)}")
        status_by_type[t] = frozenset(allowed)
    return status_by_type


def _required_props(data: dict, node_types: frozenset[str]) -> dict[str, tuple[str, ...]]:
    required_props: dict[str, tuple[str, ...]] = {}
    for t, keys in (data.get("required_props") or {}).items():
        if t not in node_types:
            raise ValueError(f"schema required_props: unknown node type {t!r}")
        if not isinstance(keys, list) or not all(isinstance(k, str) and k for k in keys):
            raise ValueError(f"schema required_props[{t}]: expected a list of prop names")
        required_props[t] = tuple(keys)
    return required_props


def _end(value, where: str) -> frozenset[str] | None:
    if value == ANY:
        return None
    if isinstance(value, str) and value:
        return frozenset([value])
    if isinstance(value, list) and value and all(isinstance(t, str) and t for t in value):
        return frozenset(value)
    raise ValueError(f"{where}: a node type, a list of node types or \"*\"")


def parse_endpoints(raw, edge_types, where: str = "schema endpoints") -> dict:
    """``endpoints`` ({edge: a {from, to} mapping or a list of them}) as {edge: ((from, to), ...)}, None for "*"."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError(f"{where}: a mapping of edge type -> [{{from, to}}, ...]")
    out: dict = {}
    for et, rules in raw.items():
        if et not in edge_types:
            raise ValueError(f"{where}: unknown edge type {et!r}")
        rules = [rules] if isinstance(rules, dict) else rules
        if not isinstance(rules, list) or not rules:
            raise ValueError(f"{where}[{et}]: a {{from, to}} mapping or a list of them")
        pairs = []
        for i, r in enumerate(rules):
            if not isinstance(r, dict) or "from" not in r or "to" not in r:
                raise ValueError(f"{where}[{et}][{i}]: a mapping with from and to")
            pairs.append((_end(r["from"], f"{where}[{et}][{i}].from"), _end(r["to"], f"{where}[{et}][{i}].to")))
        out[et] = tuple(pairs)
    return out


def _names(value, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(k, str) and k for k in value):
        raise ValueError(f"{where}: a list of names")
    return tuple(value)


def _values(value, where: str) -> tuple[str, ...]:
    """A prop's allowed values: a list of scalars (names, numbers), compared as text with the prop's value, so a later
    layer that lists numbers is read, never refused."""
    if not isinstance(value, list) or not all(isinstance(k, (str, int, float)) and str(k) for k in value):
        raise ValueError(f"{where}: a list of values")
    return tuple(str(k) for k in value)


def _mapping(value, where: str) -> dict:
    if not isinstance(value, dict) or not all(isinstance(k, str) and k for k in value):
        raise ValueError(f"{where}: a mapping of names")
    return value


def parse_edge_props(raw, edge_types, where: str = "schema edge_props") -> dict[str, EdgeProps]:
    """``edge_props`` ({edge: {required, values, required_if}}) as {edge: EdgeProps}; a key of an entry this engine does
    not know is left out (a later engine's rule), a known one of the wrong shape refused."""
    if raw is None:
        return {}
    out: dict[str, EdgeProps] = {}
    for et, entry in _mapping(raw, where).items():
        if et not in edge_types:
            raise ValueError(f"{where}: unknown edge type {et!r}")
        here = f"{where}[{et}]"
        entry = _mapping(entry, here)
        values = {k: _values(v, f"{here}.values[{k}]")
                  for k, v in _mapping(entry.get("values") or {}, f"{here}.values").items()}
        required_if: dict[str, dict[str, tuple[str, ...]]] = {}
        for k, by in _mapping(entry.get("required_if") or {}, f"{here}.required_if").items():
            if not isinstance(by, dict):
                raise ValueError(f"{here}.required_if[{k}]: a mapping of value -> the props it requires")
            required_if[k] = {str(val): _names(need, f"{here}.required_if[{k}][{val}]") for val, need in by.items()}
        out[et] = EdgeProps(_names(entry.get("required") or [], f"{here}.required"), values, required_if)
    return out


def _templates(data: dict) -> tuple[tuple[str, int], ...]:
    raw = data.get("templates")
    if raw is None:
        return ()
    ok = isinstance(raw, list) and all(isinstance(t, dict) and isinstance(t.get("layer"), str) and
                                       isinstance(t.get("version"), int) and not isinstance(t.get("version"), bool)
                                       for t in raw)
    if not ok:
        raise ValueError("schema templates: a list of {layer: NAME, version: N}")
    return tuple((t["layer"], t["version"]) for t in raw)


def load_schema(path: str | Path) -> Schema:
    return parse_schema(yamlio.load(path) or {})


def parse_schema(data: dict) -> Schema:
    """A schema from its data (a schema.yaml's mapping)."""
    data = data or {}
    for key in ("node_types", "edge_types", "statuses"):
        if key not in data:
            raise ValueError(f"schema missing required key: {key}")
    node_types = frozenset(data["node_types"])
    statuses = frozenset(data["statuses"])
    return Schema(
        node_types=node_types,
        edge_types=frozenset(data["edge_types"]),
        statuses=statuses,
        levels=frozenset(data.get("levels", [])),
        layers=_layers(data, node_types),
        status_by_type=_status_by_type(data, node_types, statuses),
        owner=str(data["owner"]) if data.get("owner") else None,
        required_props=_required_props(data, node_types),
        endpoints=parse_endpoints(data.get("endpoints"), frozenset(data["edge_types"])),
        templates=_templates(data),
        edge_props=parse_edge_props(data.get("edge_props"), frozenset(data["edge_types"])),
    )
