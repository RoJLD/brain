"""Token-free edits of a research_graph store (the graph engine's YAML format): ``brain item add|set|close``, and
the runner of the ``research_graph`` engine for ``sync``, ``check`` and ``kanban``.

Edits are textual and local: a new node is appended at the end of its file, a changed node's block is re-rendered
in place, an edge is appended at the end of its edges file. Nothing else moves, so comments and order survive, and a
file keeps its line endings (CRLF checkouts). Each edit re-parses the file and refuses to write when anything but the
target node would change.
"""

from __future__ import annotations

import contextlib
import contextvars
import io
import json
import os
import re
import subprocess
import sys
import traceback
from datetime import date
from pathlib import Path

GENERATED_PREFIX = "_generated_"
# the decision premises (the decisions layer v2, research_graph.premises): they do not take a node pair's one edge
PREMISE_EDGES = ("rests_on", "revisit_when", "affects")
GENERATED_EDGES = ("overlaps",)   # the ideas layer's, from the triage: they do not take it either
NODE_KEYS = ("id", "type", "status", "title", "level", "repo", "anchor", "props")
_PLAIN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.\-/]*$")
_RESERVED = {"true", "false", "yes", "no", "on", "off", "null", "y", "n"}
_NODE_START_RE = re.compile(r"""^- \{id:\s*(?:"([^"\\]+)"|'([^']+)'|([^,\s}"']+))""")   # quoted: a CodeRef's
_EMPTY_FLOW_RE = re.compile(r"(?m)^\[\][ \t]*\n?")


class GraphError(Exception):
    pass


# props.size of an item, the session's judgement when it writes it (wi-brain-item-size; brain.sizing has the scale)
SIZES = ("S", "M", "L", "XL")


def _check_size(node: dict) -> None:
    """GraphError when the node's props.size is not one of SIZES."""
    size = (node.get("props") or {}).get("size")
    if size is not None and size not in SIZES:
        raise GraphError(f"{node['id']}: size {size!r} is not one of {', '.join(SIZES)}")


def _yaml():
    try:
        import yaml
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise SystemExit("brain: this command needs PyYAML (pip install pyyaml)") from exc
    return yaml


def load_yaml(text: str, bad_dates_as_text: bool = False):
    """The data of a YAML text, through libyaml when PyYAML has it (research_graph.yamlio: the one helper of every
    load, wi-brain-yaml-fast-load); ``bad_dates_as_text``: a date that does not exist is its text, not an error."""
    _yaml()
    from research_graph import yamlio

    # the argument only when asked: a research_graph older than the engine lacks it, and still loads
    return yamlio.loads(text, True) if bad_dates_as_text else yamlio.loads(text)


def load_yaml_file(path: Path):
    """The data of the YAML file ``path``, through libyaml and the per-process memo keyed by (path, size, mtime_ns):
    a fresh copy on each read, so the caller may change it (research_graph.yamlio)."""
    _yaml()
    from research_graph import yamlio

    return yamlio.load(path)


def unreadable() -> tuple[type[BaseException], ...]:
    """What :func:`load_yaml_file` raises for a file that does not load: not there or locked, not UTF-8, not YAML, an
    impossible date or a tag that does not hold (``!!bool x``, ``!!timestamp x``), nested without end."""
    return (OSError, ValueError, LookupError, TypeError, AttributeError, OverflowError, RecursionError,
            _yaml().YAMLError)


def load_yaml_all(text: str) -> list:
    """The documents of a multi-document YAML text, through libyaml."""
    y = _yaml()
    from research_graph import yamlio

    return list(y.load_all(text, Loader=yamlio.LOADER))


class Written(float):
    """A number with a point, and the text its file writes it by: the version 24.10 is not 24.1."""
    written = ""


class WrittenInt(int):
    """A whole number, and the text its file writes it by: 010 is not 8, nor 24:04 1444."""
    written = ""


def load_yaml_written(text: str):
    """The data of a YAML text as :func:`load_yaml` gives it, but as the file writes it where YAML would read more
    into it: a number keeps its text (:class:`Written`, :class:`WrittenInt`), and a key is its text (``no``, ``~`` and
    ``24.10`` are names, not a boolean, nothing and 24.1)."""
    y = _yaml()
    from research_graph import yamlio
    text_tag, merge_tag = "tag:yaml.org,2002:str", "tag:yaml.org,2002:merge"

    class Loader(yamlio.LOADER):
        def flatten_mapping(self, node):
            """The merges, resolved here and not by PyYAML, whose versions differ (6.0.4 lets the last of a list win,
            6.0.5 reads one ``<<`` of two): the mapping's own keys win, then the first of a list, as YAML says, and
            the later of two ``<<``."""
            merges = [v for k, v in node.value if k.tag == merge_tag]
            if merges:
                own, kept = [(k, v) for k, v in node.value if k.tag != merge_tag], {}
                node.value = own   # before the others are read: a mapping may merge itself
                every = [x for v in reversed(merges) for x in (v.value if isinstance(v, y.SequenceNode) else [v])]
                for one in reversed(every):   # the one that wins is written last
                    if not isinstance(one, y.MappingNode):
                        raise y.constructor.ConstructorError("while constructing a mapping", node.start_mark,
                                                             f"expected a mapping for merging, but found {one.id}",
                                                             one.start_mark)
                    self.flatten_mapping(one)
                    kept.update({k.value if isinstance(k, y.ScalarNode) else id(k): (k, v) for k, v in one.value})
                node.value = [*kept.values(), *own]
            super().flatten_mapping(node)

        def construct_mapping(self, node, deep=False):
            if isinstance(node, y.MappingNode):
                self.flatten_mapping(node)   # the merges first: << is no name
                node.value = [(y.ScalarNode(text_tag, k.value, k.start_mark, k.end_mark)
                               if isinstance(k, y.ScalarNode) else k, v) for k, v in node.value]
            return super().construct_mapping(node, deep=deep)

    def keep(kind, read):
        def number(loader, node):
            out = kind(getattr(loader, read)(node))
            out.written = node.value
            return out
        return number
    Loader.add_constructor("tag:yaml.org,2002:float", keep(Written, "construct_yaml_float"))
    Loader.add_constructor("tag:yaml.org,2002:int", keep(WrittenInt, "construct_yaml_int"))
    return y.load(text, Loader=Loader)


def repeated_keys(text: str) -> list[str]:
    """The keys a YAML text writes twice in one mapping, quoted or not, each with its path (``shop.parent``): a load
    keeps the last one in silence, or the readers, who take a key's text, do (7 and '7')."""
    y = _yaml()
    from research_graph import yamlio

    out, seen, todo = [], set(), [(y.compose(text, Loader=yamlio.LOADER), "")]
    while todo:
        node, at = todo.pop()
        if id(node) in seen:   # an alias
            continue
        seen.add(id(node))
        if isinstance(node, y.SequenceNode):
            todo += [(v, at) for v in node.value]
        elif isinstance(node, y.MappingNode):
            keys = [k.value for k, _ in node.value if isinstance(k, y.ScalarNode)]   # as written: 7 and '7' are one
            out += [f"{at}{k}" for k in dict.fromkeys(keys) if keys.count(k) > 1 and k != "<<"]
            todo += [(v, f"{at}{k.value if isinstance(k, y.ScalarNode) else '?'}.") for k, v in node.value]
    return sorted(out)


def fmt(value) -> str:
    """A YAML flow scalar, list or mapping: plain when unambiguous, else double-quoted (JSON escapes)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if value is None:
        return "null"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(fmt(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{fmt(k)}: {fmt(v)}" for k, v in value.items()) + "}"
    s = str(value)
    if _PLAIN_RE.match(s) and s.lower() not in _RESERVED:
        return s
    return json.dumps(s, ensure_ascii=False)


def render_node(node: dict, width: int = 118) -> str:
    """The node as the stores write it: id, type and status first, then title, repo, anchor and props on their
    lines."""
    head = [f"{k}: {fmt(node[k])}" for k in ("id", "type", "status") if k in node]
    rest = [k for k in NODE_KEYS[3:] if k in node] + [k for k in node if k not in NODE_KEYS]
    if not rest:
        return "- {" + ", ".join(head) + "}\n"
    lines = ["- {" + ", ".join(head) + ","]
    for i, k in enumerate(rest):
        end = "}" if i == len(rest) - 1 else ","
        v = node[k]
        if k == "props" and isinstance(v, dict) and v:
            parts = [f"{fmt(pk)}: {fmt(pv)}" for pk, pv in v.items()]
            line, indent = "   props: {", " " * 11
            out = []
            for j, p in enumerate(parts):
                piece = p + ("}" if j == len(parts) - 1 else ", ")
                if len(line) + len(piece) > width and line.strip() not in ("props: {",):
                    out.append(line.rstrip())
                    line = indent
                line += piece
            out.append(line + end)
            lines.extend(out)
        else:
            lines.append(f"   {k}: {fmt(v)}{end}")
    return "\n".join(lines) + "\n"


def render_edge(edge: dict) -> str:
    return "- {" + ", ".join(f"{k}: {fmt(edge[k])}" for k in ("from", "to", "type", "props") if edge.get(k)) + "}\n"


def load_yaml_list(path: Path) -> list:
    data = load_yaml_file(path) if path.exists() else None
    return data if isinstance(data, list) else []


def listing(folder: Path, pattern: str) -> list[Path]:
    """``sorted(folder.glob(pattern))``, a folder that cannot be listed noted, so that no snapshot keeps what was built
    without it (research_graph.snapshots.listing)."""
    try:
        from research_graph.snapshots import listing as listed
    except ImportError:   # a pinned research-graph older than this engine
        return sorted(folder.glob(pattern))
    return listed(folder, pattern)


def load_schema(store: Path) -> dict:
    return load_yaml_file(store / "schema.yaml") or {}


def node_index(store: Path, generated: bool = True) -> dict[str, tuple[Path, dict]]:
    out: dict[str, tuple[Path, dict]] = {}
    for f in sorted((store / "nodes").glob("*.yaml")):
        if not generated and f.name.startswith(GENERATED_PREFIX):
            continue
        for n in load_yaml_list(f):
            if isinstance(n, dict) and n.get("id"):
                out[str(n["id"])] = (f, n)
    return out


def answering(index: dict, name: str) -> set[str]:
    """The ids of ``index`` (:func:`node_index`) that answer to ``name``, by their id or an alias (props.aliases), case
    and separators folded (research_graph.aliases)."""
    from research_graph import aliases
    key = aliases.fold(name)
    if not key:
        return set()
    return {nid for nid, (_, node) in index.items()
            if aliases.fold(nid) == key or key in {aliases.fold(a) for a in aliases.of(node.get("props"))}}


def canonical(store: Path, ref: str, index: dict | None = None, doing: str = "written to") -> str:
    """The id ``ref`` names in ``store``: itself when a node holds it, or when no node or two answer to it (the caller
    says it is unknown); else the one node whose id or alias it is, case and separators folded, with a notice on stderr
    (wi-brain-node-aliases: an id is frozen, the other names resolve to it)."""
    if not ref:
        return ref
    index = node_index(store) if index is None else index
    if ref in index:
        return ref
    found = answering(index, ref)
    if len(found) != 1:
        return ref
    from research_graph import aliases
    nid = next(iter(found))
    print(f"brain: {aliases.notice(ref, nid, doing)}", file=sys.stderr)
    return nid


def _block(lines: list[str], nid: str) -> tuple[int, int]:
    """Line span [start, end) of a node's block: its ``- {id: <nid>`` line and the indented lines after it."""
    for i, line in enumerate(lines):
        m = _NODE_START_RE.match(line)
        if m and next(g for g in m.groups() if g) == nid:
            j = i + 1
            while j < len(lines) and lines[j].startswith(" ") and lines[j].strip():
                j += 1
            return i, j
    raise GraphError(f"{nid}: no '- {{id: {nid}, ...' block found (only flow-style nodes can be edited)")


def _read(path: Path) -> tuple[str, str]:
    from . import notes   # here, not at the top: a guard hook reads graphs on every call and writes none
    return notes.read(path) if path.exists() else ("", "\n")


def _open_list(text: str) -> str:
    """A list file's text, ready for one more block entry: an empty flow list (``[]`` on its own line, as research_graph
    init writes an empty layer) is taken out, the comments kept."""
    if _EMPTY_FLOW_RE.search(text) and (load_yaml(text) or []) == []:
        text = _EMPTY_FLOW_RE.sub("", text, count=1)
    if text and not text.endswith("\n"):
        text += "\n"
    return text


def _write_checked(path: Path, text: str, expect: list, nl: str = "\n") -> None:
    got = load_yaml(text)
    if got is None and expect == []:   # the last entry removed: a file of comments only reads as an empty list
        got = []
    if got != expect:
        raise GraphError(f"{path}: the edit would change more than the target node; nothing written")
    from . import notes
    log = _WRITTEN.get()
    old = path.read_bytes() if log is not None and path.is_file() else None
    notes.write(path, text, nl)
    if log is not None:
        log.append((path, old, text.replace("\n", nl).encode("utf-8")))


# What the writers of this context wrote, in order, while :func:`recorded` runs: (file, its bytes before, those written).
_WRITTEN: contextvars.ContextVar[list | None] = contextvars.ContextVar("written", default=None)


@contextlib.contextmanager
def recorded():
    """The list of the block's writes to node and edge files, for a command that undoes its own (brain.ideas.whole)."""
    token = _WRITTEN.set([])
    try:
        yield _WRITTEN.get()
    finally:
        _WRITTEN.reset(token)


def _statuses(store: Path, node_type: str) -> set[str]:
    schema = load_schema(store)
    by_type = schema.get("status_by_type") or {}
    return set(by_type.get(node_type) or schema.get("statuses") or [])


def _check_status(store: Path, node: dict) -> None:
    allowed = _statuses(store, node.get("type", ""))
    if node.get("status") not in allowed:
        raise GraphError(f"{node['id']}: status {node.get('status')!r} not allowed for {node.get('type')} "
                         f"({', '.join(sorted(allowed))})")


LAYERS = ("nodes", "edges")

# The file-per-item store (wi-brain-graph-file-per-item, docs/formats.md « A node's own files »): a node of the work
# layer may live in nodes/<id>.yaml, a list holding that one node, and the curated edges it is the source of in
# edges/<id>.yaml. Every engine reads both (the loader globs nodes/*.yaml and edges/*.yaml), so no key or version
# says so: the writers route to them once the store holds one (brain graph split makes them, brain.graphsplit).
WORK_NODES = "nodes/work.yaml"
WORK_EDGES = "edges/work.yaml"
OWN_TYPES = ("WorkItem", "Spec", "Milestone", "Idea")
OWN_ID_MAX = 120
_OWN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_WINDOWS_NAMES = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(10)), *(f"lpt{i}" for i in range(10))}


def own_name_problem(store: Path, nid: str) -> str:
    """Why ``nid`` cannot have its own files in ``store`` ('' when it can): a character outside A-Z, a-z, 0-9, ``.``,
    ``-`` and ``_``, a leading ``_`` or ``.``, a trailing ``.``, more than :data:`OWN_ID_MAX` characters, a Windows
    device name, or another file of that name in nodes/ or edges/ (a layer's, never written into)."""
    if not _OWN_ID_RE.match(nid) or nid.endswith("."):
        return "not a file name (A-Z, a-z, 0-9, '.', '-' and '_' only, no leading '_' or '.', no trailing '.')"
    if len(nid) > OWN_ID_MAX:
        return f"longer than {OWN_ID_MAX} characters"
    if nid.split(".")[0].lower() in _WINDOWS_NAMES:
        return "a Windows device name"
    for layer in LAYERS:
        f = store / layer / f"{nid}.yaml"
        if f.exists() and not is_own_file(f, nid):
            return f"{layer}/{nid}.yaml is another file (a layer's)"
    return ""


def is_own_file(f: Path, nid: str) -> bool:
    """True when ``f`` is ``nid``'s own file: named after it and holding nothing but its node (in nodes/), or nothing
    but edges whose source it is (in edges/; an empty one too)."""
    if f.stem != nid or not f.is_file():
        return False
    entries = load_yaml_list(f)
    if f.parent.name == "nodes":
        return len(entries) == 1 and isinstance(entries[0], dict) and str(entries[0].get("id")) == nid
    return all(isinstance(e, dict) and str(e.get("from")) == nid for e in entries)


def owns_files(index: dict) -> bool:
    """True when the store holds a node of :data:`OWN_TYPES` in its own file (``index``: :func:`node_index`'s): the
    new nodes of every one of these types go to theirs (a type the split found no node of included)."""
    return any(f.stem == nid and f.parent.name == "nodes" and n.get("type") in OWN_TYPES
               for nid, (f, n) in index.items())


def _own_node_file(store: Path, file: str, node_type: str, nid: str, index: dict) -> tuple[Path, str] | None:
    """(``nodes/<nid>.yaml``, its text: none yet) when a new node given to :data:`WORK_NODES` goes to its own file,
    else None."""
    if file != WORK_NODES or node_type not in OWN_TYPES or not owns_files(index) or own_name_problem(store, nid):
        return None
    return store / "nodes" / f"{nid}.yaml", ""


def _own_edges_file(store: Path, src) -> str:
    """``edges/<src>.yaml`` when ``src`` lives in its own node file and nothing else holds that name, else ''."""
    src = str(src)
    if not _OWN_ID_RE.match(src) or len(src) > OWN_ID_MAX or not is_own_file(store / "nodes" / f"{src}.yaml", src):
        return ""
    edges = store / "edges" / f"{src}.yaml"
    return f"edges/{src}.yaml" if not edges.exists() or is_own_file(edges, src) else ""


def layer_file(store: Path, file: str) -> Path:
    """A layer file of the store, ``nodes/<name>.yaml`` or ``edges/<name>.yaml``, relative to it. Anything else is
    refused before a command writes anything: a store path given twice (``notes/graph/edges/x.yaml``) or a folder of
    its own would write a stray tree, or fail after the command's first write. The layer's folder is made when a
    store has none yet."""
    rel = Path(file)
    if rel.is_absolute() or len(rel.parts) != 2 or rel.parts[0] not in LAYERS or rel.suffix != ".yaml":
        raise GraphError(f"{file}: a layer file is nodes/<name>.yaml or edges/<name>.yaml, relative to the store "
                         f"{store}")
    return store / rel


def _layer_ready(f: Path) -> Path:
    f.parent.mkdir(exist_ok=True)   # the store's own nodes/ or edges/ folder, never deeper (layer_file)
    return f


def check_edge_props(store: Path, edges: list[dict]) -> None:
    """GraphError when an edge breaks its type's prop rules (schema.yaml ``edge_props``: the concept layer's
    analogous_to needs its strength, a formal one its mapping): the writers' door, the rules research_graph check
    applies to the store. Nothing is checked when the schema has none."""
    schema = load_schema(store)
    if not schema.get("edge_props"):
        return
    from research_graph.schema import parse_edge_props
    try:
        rules = parse_edge_props(schema["edge_props"], frozenset(schema.get("edge_types") or []))
    except ValueError as exc:
        raise GraphError(f"{store / 'schema.yaml'}: {exc}") from exc
    said = [f"{e.get('from')} -> {e.get('to')}: {e.get('type')} {s}" for e in edges if e.get("type") in rules
            for s in rules[e["type"]].errors(e.get("props"))]
    if said:
        raise GraphError("; ".join(said) + " (schema.yaml edge_props)")


def _ends_text(allowed) -> str:
    return "any type" if allowed is None else "|".join(sorted(allowed))


def _endpoint_rules(store: Path) -> dict:
    """The store's schema ``endpoints`` as {edge type: ((from, to), ...)} (research_graph's reading, None for "*"),
    {} when it declares none."""
    schema = load_schema(store)
    if not schema.get("endpoints"):
        return {}
    from research_graph.schema import parse_endpoints
    try:
        return parse_endpoints(schema["endpoints"], frozenset(schema.get("edge_types") or []))
    except ValueError as exc:
        raise GraphError(f"{store / 'schema.yaml'}: {exc}") from exc


def _outside(e: dict, pairs, st, dt) -> str:
    """The edge said outside its endpoints, or "" when an end's type is unknown or a pair allows it."""
    if not (st and dt) or any((f is None or st in f) and (t is None or dt in t) for f, t in pairs):
        return ""
    allowed = ", ".join(f"{_ends_text(f)} -> {_ends_text(t)}" for f, t in pairs)
    return (f"{e.get('from')} -> {e.get('to')}: {e.get('type')} from {st} to {dt} is outside its endpoints "
            f"({allowed}; schema.yaml endpoints)")


def endpoint_problems(store: Path, edges: list[dict], types: dict[str, str] | None = None) -> list[str]:
    """The edges whose source or target type is outside every (from, to) pair the store's schema ``endpoints`` allow
    their type: what research_graph check refuses (validate.endpoint_errors), said before the write. ``types``: the
    type of an end the store does not hold yet (an ADR just appended to its log, a feature or CodeRef about to be
    written), over the store's own. An edge type without endpoints, or an end of unknown type (another store's
    node), is not checked; a schema without endpoints checks nothing."""
    rules = _endpoint_rules(store) if edges else {}
    checked = [(e, rules[e.get("type")]) for e in edges if e.get("type") in rules]
    if not checked:
        return []
    known = {nid: n.get("type") for nid, (_, n) in node_index(store).items()} | dict(types or {})
    said = (_outside(e, pairs, known.get(e.get("from")), known.get(e.get("to"))) for e, pairs in checked)
    return [s for s in said if s]


def check_edges(store: Path, edges: list[dict], types: dict[str, str] | None = None) -> None:
    """GraphError when an edge breaks its type's prop rules (:func:`check_edge_props`) or falls outside its type's
    endpoints (:func:`endpoint_problems`): the writers' one door, run by :func:`append_edges` and, before anything
    is written, by a writer that writes a node or a log ahead of its edges."""
    check_edge_props(store, edges)
    said = endpoint_problems(store, edges, types)
    if said:
        raise GraphError("; ".join(said))


def append_edges(store: Path, edges: list[dict], file: str = WORK_EDGES, note: str = "",
                 types: dict[str, str] | None = None) -> None:
    """Append ``edges`` at the end of ``file``, under a ``# <note>`` line, refused whole (nothing written) when one
    breaks its type's prop rules or endpoints (:func:`check_edges`; ``types``: ends the store does not hold yet).
    Edges given to the work layer's file (:data:`WORK_EDGES`) whose source lives in its own node file go to that
    source's own edges file instead."""
    if not edges:
        return
    check_edges(store, edges, types)
    groups: dict[str, list[dict]] = {}
    for e in edges:
        groups.setdefault((_own_edges_file(store, e.get("from")) if file == WORK_EDGES else "") or file, []).append(e)
    for name, group in groups.items():
        _append_edges(store, group, name, note)


def _append_edges(store: Path, edges: list[dict], file: str, note: str) -> None:
    f = _layer_ready(layer_file(store, file))
    text, nl = _read(f) if f.exists() else ("", _read(store / WORK_EDGES)[1])
    before = load_yaml_list(f)
    text = _open_list(text)
    block = (f"\n# {note}\n" if note else "\n") + "".join(render_edge(e) for e in edges)
    _write_checked(f, text + (block if text else block.lstrip("\n")), before + edges, nl)


def _new_edges(store: Path, nid: str, wanted: list[tuple[str, str]], index: dict, foreign) -> list[dict]:
    """The edges of a new node, from its (target, type) pairs: an empty target skipped, an alias resolved to its id,
    an unknown target refused (GraphError); ``foreign``'s ids taken as they are."""
    edges = []
    for target, etype in wanted:
        if not target:
            continue
        if target not in foreign:
            target = canonical(store, target, index)
        if target not in index and target not in foreign:
            raise GraphError(f"{target}: unknown node (edge {etype} from {nid})")
        edges.append({"from": nid, "to": target, "type": etype})
    return edges


def add_item(store: Path, nid: str, title: str, *, node_type: str = "WorkItem", status: str = "todo",
             props: dict | None = None, spec: str = "", after: list[str] | None = None, milestone: str = "",
             adr: str = "", anchor: str = "", file: str = WORK_NODES, edges_file: str = WORK_EDGES,
             today: str | None = None, foreign: dict | frozenset = frozenset()) -> dict:
    """A new node and its edges (spec, after, milestone, adr); an edge's target may be another store's id of
    ``foreign`` (brain.crossstore.registry_ids). A node of :data:`OWN_TYPES` given the work layer's file
    (:data:`WORK_NODES`, the default or named) goes to its own file, ``nodes/<id>.yaml``, once the store holds a node
    of these types in its own file (:func:`owns_files`) and its id can name one (:func:`own_name_problem`); its edges
    then go to ``edges/<id>.yaml``."""
    f, _ = layer_file(store, file), layer_file(store, edges_file)   # both checked before the node is written
    index = node_index(store)
    if nid in index:
        raise GraphError(f"{nid}: already exists in {index[nid][0].name}")
    taken = answering(index, nid)
    if taken:
        raise GraphError(f"{nid}: {sorted(taken)[0]} answers to this name already (its id or an alias, case and "
                         "separators folded): a name names one node")
    schema = load_schema(store)
    if node_type not in (schema.get("node_types") or []):
        raise GraphError(f"{node_type}: not a node type of {store / 'schema.yaml'}")
    node: dict = {"id": nid, "type": node_type, "status": status, "title": title}
    if anchor:
        node["anchor"] = anchor
    if props:
        node["props"] = props
    _check_status(store, node)
    _check_size(node)
    edges = _new_edges(store, nid, [(spec, "specified_by")] + [(a, "depends_on") for a in after or []]
                       + [(milestone, "part_of"), (adr, "decided_by")], index, foreign)
    check_edges(store, edges, {nid: node_type})   # before the node, so a refused edge leaves no node behind
    f = _layer_ready(f)
    text, nl = _read(f)
    f, text = _own_node_file(store, file, node_type, nid, index) or (f, text)   # a new own file: the shared nl
    f = _layer_ready(f)
    before = load_yaml_list(f)
    text = _open_list(text)
    _write_checked(f, text + render_node(node), before + [node], nl)
    append_edges(store, edges, edges_file, f"{today or date.today().isoformat()}: {nid} (brain item add)")
    return node


def _edit(store: Path, nid: str, change) -> dict:
    index = node_index(store, generated=False)
    if nid not in index:   # an alias: its node's id (the whole store read only then)
        nid = canonical(store, nid)
    if nid not in index:
        raise GraphError(f"{nid}: unknown node")
    f, node = index[nid]
    new = json.loads(json.dumps(node))
    change(new)
    _check_status(store, new)
    text, nl = _read(f)
    lines = text.splitlines(keepends=True)
    start, end = _block([ln.rstrip("\r\n") for ln in lines], nid)
    before = load_yaml_list(f)
    expect = [new if isinstance(n, dict) and n.get("id") == nid else n for n in before]
    _write_checked(f, "".join(lines[:start]) + render_node(new) + "".join(lines[end:]), expect, nl)
    return new


def _check_ends(index: dict, src: str, dst: str, pending, foreign) -> None:
    """GraphError when an end is in neither the store, ``pending`` nor ``foreign``, or when both are other stores'."""
    here = set(index) | set(pending)
    for nid in (src, dst):
        if nid not in here and nid not in foreign:
            raise GraphError(f"{nid}: unknown node")
    if src not in here and dst not in here:
        raise GraphError(f"{src} -> {dst}: neither end is a node of this store (an edge belongs to the store of one)")


def link(store: Path, src: str, etype: str, dst: str, edges_file: str = "edges/work.yaml",
         today: str | None = None, pending: set[str] | frozenset = frozenset(), via: str = "brain item link",
         props: dict | None = None, foreign: dict | frozenset = frozenset()) -> dict:
    """Append one edge between two existing nodes, unless the pair is already linked (one edge per pair; a premise
    edge, :data:`PREMISE_EDGES`, neither takes the pair nor is refused by another type on it: brain.premises).
    ``pending``: ids the next sync generates (an ADR just appended to its log), accepted as endpoints and typed ADR
    for the schema's endpoints (:func:`check_edges`, refused there like brain check refuses it). ``props``: the
    edge's props (an enforced_by edge's scope). ``foreign``: other stores' ids (brain.crossstore.registry_ids),
    accepted as one end, the other being the store's own."""
    if etype in PREMISE_EDGES and via == "brain item link":   # the strict writer is brain.premises'
        raise GraphError(f"{etype}: a premise, written by brain decision premise add (its vocabulary checked)")
    if etype in GENERATED_EDGES and via == "brain item link":
        raise GraphError(f"{etype}: a generated edge (the triage of the ideas), never written by hand")
    index = node_index(store)
    src, dst = (end if end in pending or end in foreign else canonical(store, end, index) for end in (src, dst))
    _check_ends(index, src, dst, pending, foreign)
    if etype not in (load_schema(store).get("edge_types") or []):
        raise GraphError(f"{etype}: not an edge type of {store / 'schema.yaml'}")
    files = [store / "edges.yaml", *sorted((store / "edges").glob("*.yaml"))]
    for f in files:
        for e in load_yaml_list(f):
            if isinstance(e, dict) and (e.get("from"), e.get("to")) == (src, dst) and _same_slot(e.get("type"), etype):
                raise GraphError(f"{src} -> {dst}: already linked ({e.get('type')}) in {f.name}")
    edge = {"from": src, "to": dst, "type": etype}
    if props:
        edge["props"] = dict(props)
    append_edges(store, [edge], edges_file, f"{today or date.today().isoformat()}: {src} ({via})",
                 types=dict.fromkeys(pending, "ADR"))
    return edge


def _same_slot(have, want) -> bool:
    """Two edge types that compete for a node pair's one edge: two types that take it, or the same type of those
    that do not (:data:`PREMISE_EDGES`, :data:`GENERATED_EDGES`)."""
    beside = PREMISE_EDGES + GENERATED_EDGES
    if have in beside or want in beside:
        return have == want
    return True


def unlink(store: Path, src: str, dst: str, etype: str | None = None) -> tuple[dict, Path]:
    """Remove the curated edge between two nodes (one edge per pair; a generated file is never edited), and the
    ``# <day>: <id> (<command>)`` line above it when nothing else is left under that line. (edge, its file).
    ``etype``: that type's edge only; without it, the pair's one edge (never a premise: brain decision premise rm).
    An end given by an alias is its node's id (the store's nodes read only when no edge has the ends as given)."""
    try:
        return _unlink(store, src, dst, etype)
    except GraphError:
        index = node_index(store)
        ends = canonical(store, src, index), canonical(store, dst, index)
        if ends == (src, dst):
            raise
        return _unlink(store, *ends, etype)


def _unlink(store: Path, src: str, dst: str, etype: str | None) -> tuple[dict, Path]:
    files = [store / "edges.yaml", *sorted(f for f in (store / "edges").glob("*.yaml")
                                           if not f.name.startswith("_generated"))]
    for f in files:
        before = load_yaml_list(f)
        found = [e for e in before if isinstance(e, dict) and (e.get("from"), e.get("to")) == (src, dst)
                 and (e.get("type") == etype if etype else e.get("type") not in PREMISE_EDGES)]
        if not found:
            continue
        text, nl = _read(f)
        lines = text.split("\n")
        hit = next(i for i, line in enumerate(lines) if line.lstrip().startswith("- {")
                   and (load_yaml(line) or [{}])[0] in found)
        start, end = hit, hit + 1
        if hit and lines[hit - 1].startswith("# ") and (end >= len(lines) or not lines[end].lstrip().startswith("- ")):
            start = hit - 1  # its note, left alone
            if start and not lines[start - 1].strip():
                start -= 1
        _write_checked(f, "\n".join(lines[:start] + lines[end:]), [e for e in before if e is not found[0]], nl)
        return found[0], f
    raise GraphError(f"{src} -> {dst}: no curated {etype + ' ' if etype else ''}edge")


def set_item(store: Path, nid: str, assignments: list[str]) -> dict:
    """``key=value`` pairs: status, title, anchor and type set the node; ``props.<k>`` or any other key sets a
    prop; an empty value removes the prop. A size assigned is one of SIZES (given in any case); a size already on the
    node is not checked by an edit that leaves it alone."""
    sized = False

    def change(node: dict) -> None:
        nonlocal sized
        for a in assignments:
            if "=" not in a:
                raise GraphError(f"{a!r}: expected key=value")
            key, value = a.split("=", 1)
            key = key.strip()
            if key == "id":
                raise GraphError(f"{node['id']}: an id is frozen once written (wi-brain-node-aliases): keep it, and "
                                 f"give the new name as an alias: brain item alias add {node['id']} NAME")
            if key in ("aliases", "props.aliases"):
                raise GraphError(f"{node['id']}: props.aliases is a list, written by brain item alias add|rm")
            if key in ("status", "title", "anchor", "type"):
                node[key] = value
                continue
            key = key[6:] if key.startswith("props.") else key
            if key == "size":
                value, sized = value.strip().upper(), True
            props = node.setdefault("props", {})
            if value == "":
                props.pop(key, None)
            else:
                props[key] = value
            if not props:
                node.pop("props")
        if sized:
            _check_size(node)
    return _edit(store, nid, change)


def add_aliases(store: Path, nid: str, names: list[str]) -> dict:
    """``names`` appended to the node's props.aliases (wi-brain-node-aliases), each refused when it is malformed, its
    own id, already its alias, or a name another node answers to (its id or an alias), case and separators folded."""
    from research_graph import aliases
    index = node_index(store)
    nid = canonical(store, nid, index)
    if nid not in index:
        raise GraphError(f"{nid}: unknown node")

    def change(node: dict) -> None:
        props = node.setdefault("props", {})
        have = props.get(aliases.KEY, [])
        why = aliases.malformed(have)
        if why:
            raise GraphError(f"{nid}: {why}: fix it by hand first")
        have = list(have)
        for name in names:
            why = aliases.malformed([name])
            if why:
                raise GraphError(f"{nid}: {why}")
            key = aliases.fold(name)
            if key == aliases.fold(nid):
                raise GraphError(f"{nid}: alias {name!r} is its own id (case and separators folded)")
            if key in {aliases.fold(a) for a in have}:
                raise GraphError(f"{nid}: {name!r} is its alias already (case and separators folded)")
            other = answering(index, name) - {nid}
            if other:
                raise GraphError(f"{name}: {sorted(other)[0]} answers to this name already (its id or an alias, case "
                                 "and separators folded): a name names one node")
            have.append(name)
        props[aliases.KEY] = have
    return _edit(store, nid, change)


def alias_references(store: Path, name: str, skip: str = "") -> list[str]:
    """Where the store still names ``name`` in any spelling that resolves to it (case and separators folded, as a
    whole token), but on node ``skip``: a hand-written node's title or prop value (``<id> props.<key>``; a generated
    node's text is its source's, prose), an edge's end (``<file>: <from> -> <to>``). A longer name that starts with it
    counts too (``wi-first-two`` for ``wi-first``): a refusal too many, never a dangling reference."""
    from research_graph import aliases
    key = aliases.fold(name)
    rx = re.compile(rf"(?<![^\W_]){re.escape(key)}(?![^\W_])")   # bounded by what is no letter or digit

    def names_it(value) -> bool:
        return value is not None and bool(rx.search(aliases.fold(str(value))))
    out = []
    for nid, (_, node) in node_index(store, generated=False).items():
        if nid == skip:
            continue
        props = node.get("props") if isinstance(node.get("props"), dict) else {}
        out += [f"{nid} {where}" for where, value in [("title", node.get("title")),
                                                      *((f"props.{k}", v) for k, v in props.items())]
                if names_it(value)]
    for f in [store / "edges.yaml", *sorted((store / "edges").glob("*.yaml"))]:
        out += [f"{f.name}: {e.get('from')} -> {e.get('to')}" for e in load_yaml_list(f)
                if isinstance(e, dict) and key in (aliases.fold(str(e.get("from"))), aliases.fold(str(e.get("to"))))]
    return out


def remove_alias(store: Path, nid: str, name: str, elsewhere=None) -> dict:
    """``name`` taken out of the node's props.aliases (any case and separators), refused while a reference still
    resolves through it: the store's other nodes and edges (:func:`alias_references`) and ``elsewhere(alias)``, the
    alias as the node spells it (what the caller finds outside the store: the DDRs that name it): a removed alias
    would break the links it protected."""
    from research_graph import aliases
    index = node_index(store)
    nid = canonical(store, nid, index)
    if nid not in index:
        raise GraphError(f"{nid}: unknown node")
    have = aliases.of(index[nid][1].get("props"))
    match = [a for a in have if a == name] or [a for a in have if aliases.fold(a) == aliases.fold(name)]
    if not match:
        raise GraphError(f"{name}: not an alias of {nid}")
    refs = alias_references(store, match[0], skip=nid) + (list(elsewhere(match[0])) if elsewhere else [])
    if refs:
        more = f" and {len(refs) - 5} more" if len(refs) > 5 else ""
        raise GraphError(f"{match[0]}: still names {nid} in {len(refs)} place(s) ({'; '.join(refs[:5])}{more}): "
                         "write the id there first, then remove the alias")

    def change(node: dict) -> None:
        props = node["props"]
        rest = [a for a in props[aliases.KEY] if a != match[0]]
        if rest:
            props[aliases.KEY] = rest
        else:
            props.pop(aliases.KEY)
        if not props:
            node.pop("props")
    return _edit(store, nid, change)


def close_item(store: Path, nid: str, pr: str, outcome: str = "", today: str | None = None,
               status: str = "done", evidence: list[str] | None = None) -> dict:
    """Close a node: its status, ``props.pr`` (a PR) and ``props.evidence`` (what else proves it: a render id, a
    document's version, a DDR...; wi-brain-done-by-typology), the date and outcome under ``props.done``."""
    def change(node: dict) -> None:
        node["status"] = status
        props = node.setdefault("props", {})
        if pr:
            props["pr"] = pr
        proofs = [e.strip() for e in evidence or [] if e.strip()]
        if proofs:
            props["evidence"] = "; ".join(proofs)
        props["done" if status == "done" else status] = f"{today or date.today().isoformat()} {outcome}".strip()
    return _edit(store, nid, change)


def proof(props) -> str:
    """What proves a closed node, on one line: its ``props.pr`` and its ``props.evidence`` (wi-brain-evidence-views:
    an item closed with --evidence has no PR, and its proof is shown where a PR is); "" when it has neither."""
    props = props if isinstance(props, dict) else {}
    parts = [(label, one_line(props.get(key))) for key, label in (("pr", ""), ("evidence", "evidence "))]
    return "; ".join(f"{label}{text}" for label, text in parts if text)


def one_line(value) -> str:
    """A prop's value on one line: a list joined by "; " (an evidence written by hand as a YAML list), whitespace
    collapsed; "" for None or an empty value."""
    if isinstance(value, (list, tuple)):
        value = "; ".join(str(x) for x in value if x not in (None, ""))
    return " ".join(str(value if value is not None else "").split())


def close_line(node: dict) -> str:
    """The journal's line for a node just closed: its id, its status, what proves it (:func:`proof`) and the outcome
    of ``props.done`` (or ``props.dropped``), for ``brain journal add``."""
    props = node.get("props") if isinstance(node.get("props"), dict) else {}
    status = str(node.get("status") or "")
    outcome = " ".join(str(props.get("done" if status == "done" else status) or "").split())
    outcome = re.sub(r"^\d{4}-\d{2}-\d{2}(?:T[\d:.]+Z?)?", "", outcome).lstrip(" :-")   # as research_graph closed
    shown = proof(props)
    return f"- {node.get('id')} {status}" + (f" ({shown})" if shown else "") + (f": {outcome}" if outcome else "")


# --- research_graph, the graph engine ---
# brain imports the research_graph package (installed into its venv from the pin in pyproject.toml) and runs its CLI
# in this process. When $BRAIN_GRAPH_PYTHON is set, or the package is missing from this Python, it runs
# ``python -m research_graph`` in that Python (else this one) instead: there is no other copy of the engine to look for.

MODULE = "research_graph"
_hinted = False


def engine():
    """The engine's CLI module when this Python has it and $BRAIN_GRAPH_PYTHON is not set, else None."""
    if os.environ.get("BRAIN_GRAPH_PYTHON"):
        return None
    try:
        from research_graph import cli
    except ImportError:
        return None
    return cli


@contextlib.contextmanager
def _cwd(path: Path):
    old = os.getcwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(old)


def _run_engine(cli, root: Path, argv: list[str]) -> int:
    """The CLI's exit code, run from ``root`` as the subprocess was; a crash is printed and counts as 1."""
    try:
        with _cwd(root):
            return cli.main(argv) or 0
    except SystemExit as exc:  # argparse
        return exc.code if isinstance(exc.code, int) else 1
    except Exception:
        traceback.print_exc()
        return 1


def _external_cmd() -> list[str]:
    """``python -m research_graph`` in $BRAIN_GRAPH_PYTHON, else in this Python (the package missing: it says so)."""
    global _hinted
    env = os.environ.get("BRAIN_GRAPH_PYTHON")
    if not _hinted and not env:
        print("brain: the research_graph package is not in brain's venv: brain update (or install.ps1 -Apply) "
              "installs it", file=sys.stderr)
        _hinted = True
    return [env or sys.executable, "-m", MODULE]


def _foreign(root: Path, store: Path) -> list[str]:
    """The other stores of the registry that hold an id an edge of ``store`` names, as research_graph's options
    (brain.crossstore; none for a store whose edges name only its own ids)."""
    from . import crossstore  # here: it imports brain.projects, which imports this module
    return crossstore.engine_args(root, store)


def research_graph_json(root: Path, store: Path, *args: str):
    """The parsed ``--json`` output of a research_graph subcommand, or None when it cannot run (its error on
    stderr)."""
    argv = ["--store", str(store), "--repo-root", str(root), *_foreign(root, store), *args, "--json"]
    cli = engine()
    if cli is not None:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = _run_engine(cli, root, argv)
        stdout, stderr = out.getvalue(), err.getvalue()
    else:
        try:
            res = subprocess.run(_external_cmd() + argv, cwd=root, capture_output=True, text=True,
                                 encoding="utf-8", timeout=120, env=dict(os.environ, PYTHONIOENCODING="utf-8"),
                                 stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"brain: research_graph {' '.join(args)}: {exc}", file=sys.stderr)
            return None
        code, stdout, stderr = res.returncode, res.stdout, res.stderr
    if code:
        print(f"brain: research_graph {' '.join(args)} failed: {stderr.strip()[-300:]}", file=sys.stderr)
        return None
    for line in stderr.splitlines():   # what the read left out is said, the rest of a success's stderr is not
        if "edge(s) left out" in line:
            print(f"brain: {line}", file=sys.stderr)
    try:
        return json.loads(stdout)
    except ValueError:
        print(f"brain: research_graph {' '.join(args)}: no JSON in its output", file=sys.stderr)
        return None


def research_graph(root: Path, store: Path, *args: str) -> int:
    """research_graph's exit code for ``args`` on ``store``, run from ``root``. ``args`` may start with the store's
    layout options, before the subcommand (brain.projects.layout: ``--views``, ``--decisions``, ``--no-decisions``); the
    other stores an edge of ``store`` names are given too (``--foreign-store``, brain.crossstore)."""
    argv = ["--store", str(store), "--repo-root", str(root), *_foreign(root, store), *args]
    print("$ research_graph " + " ".join(args), flush=True)
    cli = engine()
    if cli is not None:
        return _run_engine(cli, root, argv)
    return subprocess.run(_external_cmd() + argv, cwd=root).returncode


def board_stale(root: Path, store: Path, views: str) -> list[str]:
    """The board and the roadmap of ``store`` (in the folder ``views``, relative to ``root``) that exist and no longer
    match the graph, relative to ``root``; [] when the engine is not in this Python (research_graph check's own
    advisory still says it) or the store does not load (its check says why). brain.views on the default branch."""
    if engine() is None:
        return []
    import yaml

    from research_graph import kanban, roadmap
    from research_graph.loader import ValidationError, load_store

    from . import crossstore
    try:
        g = load_store(store, foreign=crossstore.foreign_nodes(root, store))
    except (ValidationError, yaml.YAMLError, OSError, ValueError):   # research_graph check says why it does not load
        return []
    out = []
    for stale, file in ((kanban.kanban_stale, kanban.FILE), (roadmap.roadmap_stale, roadmap.FILE)):
        if stale(g, root, views):
            out.append(kanban.view_path(file, views))
    return out
