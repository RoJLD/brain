"""``brain item move``: work nodes moved from one store of the registry to another, their ids kept.

A store that held several projects' items hands each project its own: a node of :data:`brain.graph.OWN_TYPES`
(WorkItem, Spec, Milestone) leaves the command's store for the store of another registered project. Its id does not
change (an id is frozen once written, and is unique across the registry's stores), nor does a key of the node: what
names it, in any store, a record or a journal, still names it.

Its edges follow the rule the stores already live by (brain.crossstore: an edge belongs to the store of one of its
ends):

- an edge whose source moves goes with it, whatever its target (another moved node, one that stays, another store's);
- an edge from a node that stays to a moved node stays, and names the other store's node from then on;
- an edge from another store's node to a moved node goes with it (neither end would be the first store's);
- a generated edge is left to ``brain sync``, which writes it again from its source (counted in the plan).

The node keeps the layout it had: one in its own file (``nodes/<id>.yaml``) arrives in its own file, its text and the
text of its own edges file kept as they were, so the files are moved and git follows them; one of a shared file
arrives in the other store's ``nodes/work.yaml`` (in its own file when that store already keeps its work nodes so).

A plan first (nothing written), then ``--write``. Everything is refused before anything is written: an id the store
does not hold, a generated node, another type, an id or an alias the other store already answers to, a type, a status
or an edge the other store's schema does not allow. The result is parsed again whole: the same nodes and the same
edges over the two stores, else nothing is written. The other store is written first, then the first one: a run cut
between two writes leaves a node in both, which ``brain check --all`` refuses (ids are unique across the registry),
and running the move again resumes it: a node or an edge the other store holds already, equal, is only taken out of
the first; one that differs is refused, both copies kept.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

from . import crossstore, graph, notes, projects, stateio

_NOTE_RE = re.compile(r"^# \d{4}-\d{2}-\d{2}\b")   # a writer's dated note above the edges it appended
_EDGE_RE = re.compile(r"^- \{")


class MoveError(Exception):
    pass


@dataclass
class Plan:
    src: Path
    dst: Path
    src_label: str
    dst_label: str
    nodes: list[str] = field(default_factory=list)       # the ids that move, as given
    resumed: list[str] = field(default_factory=list)     # of them, already in dst and equal: taken out of src only
    edges: int = 0                                        # curated edges that go to dst
    edges_resumed: int = 0                                # of them, already in dst and equal
    cross: int = 0                                        # curated edges whose ends are in the two stores afterwards
    generated: int = 0                                    # generated edges of src that name a moved node
    writes: dict[Path, tuple[str, str]] = field(default_factory=dict)   # path -> (text with LF, newline)
    order: list[Path] = field(default_factory=list)      # the files written: dst's, then src's
    removes: list[Path] = field(default_factory=list)    # src's files that go (a moved node's own files)

    def as_dict(self) -> dict:
        return {"from": self.src_label, "to": self.dst_label, "nodes": self.nodes, "resumed": self.resumed,
                "edges": self.edges, "edges_resumed": self.edges_resumed, "cross": self.cross,
                "generated": self.generated,
                "written": [_rel(f, self) for f in self.order], "removed": [_rel(f, self) for f in self.removes]}


def _rel(f: Path, p: Plan) -> str:
    for label, store in ((p.dst_label, p.dst), (p.src_label, p.src)):
        if f.is_relative_to(store):
            return f"{label}/{f.relative_to(store).as_posix()}"
    return f.as_posix()


def _canon(entry) -> str:
    return json.dumps(entry, sort_keys=True, ensure_ascii=False, default=str)


def label_of(root: Path | None, store: Path) -> str:
    """``<project>:<store relative to its root>`` as the registry labels ``store`` (brain.crossstore), its path when
    no registered project lists it."""
    for label, s in crossstore._registry(root, store):
        if crossstore._key(s) == crossstore._key(store):
            return label
    return store.as_posix()


def destination(root: Path | None, src: Path, name: str, store: str | None = None) -> Path:
    """The store of the registered project ``name`` that takes the nodes: its one store that holds a schema, or the
    one ``store`` names (relative to its root) when it has several. MoveError for a name the registry does not load,
    a project whose backlog is a slice of another's store, a store without a schema, or ``src`` itself."""
    from . import projectids
    name = projectids.canonical(name, root) or name
    reg = projects.seen_from(root, src)
    if name not in reg:
        why = projects.unloaded(name, root)
        raise MoveError(why or f"{name}: not a project of the registry (brain projects lists them)")
    p = reg[name]
    if p.backlog:
        raise MoveError(f"{name}: its backlog is a slice of another project's store (projects.yaml backlog:), it has "
                        "no store of its own to move a node to")
    held = [s for s in projects.stores_of(p) if (s / "schema.yaml").is_file()]
    if store:
        wanted = (p.root / store).resolve()
        found = [s for s in held if s.resolve() == wanted]
        if not found:
            raise MoveError(f"{store}: not a store of {name} that holds a schema.yaml "
                            f"({', '.join(crossstore._rel(s, p.root) for s in held) or 'it has none'})")
        dst = found[0]
    elif len(held) == 1:
        dst = held[0]
    elif not held:
        raise MoveError(f"{name}: no store with a schema.yaml on this machine")
    else:
        raise MoveError(f"{name}: several stores, name one with --to-store "
                        f"({', '.join(crossstore._rel(s, p.root) for s in held)})")
    if crossstore._key(dst) == crossstore._key(src):
        raise MoveError(f"{name}: the nodes are in that store already")
    return dst


def _hand_files(store: Path, layer: str) -> list[Path]:
    files = [store / "edges.yaml"] if layer == "edges" and (store / "edges.yaml").is_file() else []
    return files + [f for f in sorted((store / layer).glob("*.yaml"))
                    if not f.name.startswith(graph.GENERATED_PREFIX)]


def _generated_edges(store: Path) -> list[dict]:
    return [e for f in sorted((store / "edges").glob(f"{graph.GENERATED_PREFIX}*.yaml"))
            for e in graph.load_yaml_list(f) if isinstance(e, dict)]


def _tidy(lines: list[str], drop: set[int] = frozenset()) -> str:
    """A file once entries are taken out: the lines at ``drop`` go (the dated notes left with no edge, with the blank
    line above each), runs of blank lines become one, and the trailing ones go."""
    out: list[str] = []
    for i, line in enumerate(lines):
        if i in drop:
            if out and not out[-1].strip():
                out.pop()
            continue
        if not line.strip() and out and not out[-1].strip():
            continue
        out.append(line)
    while out and not out[-1].strip():
        out.pop()
    return "\n".join(out) + "\n" if out else ""


def _append(text: str, block: list[str], note: str = "") -> str:
    """``text``, a list file's, with ``block``'s lines at its end, under ``# note`` when given."""
    text = graph._open_list(text)
    lead = [f"# {note}"] if note else []
    if text.strip() and note:
        lead.insert(0, "")
    return text + "\n".join(lead + block) + "\n"


class _Texts:
    """The files of the two stores as the plan leaves them: read once, changed in memory, written by :func:`write`."""

    def __init__(self):
        self.before: dict[Path, str] = {}
        self.after: dict[Path, str] = {}
        self.nl: dict[Path, str] = {}
        self.gone: list[Path] = []

    def read(self, f: Path, nl: str = "\n") -> str:
        if f in self.after:
            return self.after[f]
        if f not in self.before:
            self.before[f], self.nl[f] = notes.read(f) if f.is_file() else ("", nl)
        return self.before[f]

    def put(self, f: Path, text: str) -> None:
        self.read(f)
        self.after[f] = text

    def remove(self, f: Path) -> None:
        self.read(f)
        self.after[f] = ""
        self.gone.append(f)


def _check_nodes(src: Path, dst: Path, ids: list[str], p: Plan) -> tuple[dict, dict, dict]:
    """(src's index, its hand-written part, dst's index), every refusal of a node said together (MoveError)."""
    index, hand, there = graph.node_index(src), graph.node_index(src, generated=False), graph.node_index(dst)
    schema = graph.load_schema(dst)
    said: list[str] = []
    for ref in ids:
        nid = graph.canonical(src, ref, index, doing="moved from")
        if nid in p.nodes:
            continue
        if nid not in index:
            said.append(f"{nid}: unknown node of {p.src_label}")
            continue
        if nid not in hand:
            said.append(f"{nid}: a generated node ({index[nid][0].name}): its source moves, brain sync writes it")
            continue
        node = hand[nid][1]
        if node.get("type") not in graph.OWN_TYPES:
            said.append(f"{nid}: a {node.get('type')}, not a {', '.join(graph.OWN_TYPES[:-1])} or "
                        f"{graph.OWN_TYPES[-1]}")
            continue
        if nid in there:
            if _canon(there[nid][1]) != _canon(node):
                said.append(f"{nid}: {p.dst_label} holds another node of that id ({there[nid][0].name}): keep one by "
                            "hand, then move again")
                continue
            p.resumed.append(nid)
        else:
            taken = graph.answering(there, nid)
            if taken:
                said.append(f"{nid}: {sorted(taken)[0]} of {p.dst_label} answers to this name already (an alias)")
                continue
            if node.get("type") not in (schema.get("node_types") or []):
                said.append(f"{nid}: {node.get('type')} is not a node type of {p.dst_label}'s schema.yaml")
                continue
            if node.get("status") not in graph._statuses(dst, str(node.get("type"))):
                said.append(f"{nid}: status {node.get('status')!r} is not allowed for {node.get('type')} in "
                            f"{p.dst_label}'s schema.yaml")
                continue
        p.nodes.append(nid)
    if said:
        raise MoveError("; ".join(said))
    if not p.nodes:
        raise MoveError("no node to move")
    return index, hand, there


def _plan_nodes(p: Plan, t: _Texts, hand: dict, there: dict) -> set[str]:
    """The nodes' texts moved; the ids that have their own node file in dst afterwards."""
    own_there = graph.owns_files(there)
    own: set[str] = {nid for nid in p.resumed if graph.is_own_file(p.dst / "nodes" / f"{nid}.yaml", nid)}
    shared = p.dst / graph.WORK_NODES
    blocks: list[str] = []
    for nid in p.nodes:
        f = hand[nid][0]
        alone = graph.is_own_file(f, nid)
        if alone:
            block = t.read(f)
            t.remove(f)
        else:
            lines = t.read(f).split("\n")
            try:
                start, end = graph._block(lines, nid)
            except graph.GraphError as exc:
                raise MoveError(str(exc)) from None
            block = "\n".join(lines[start:end]) + "\n"
            del lines[start:end]
            t.put(f, _tidy(lines))
        if nid in p.resumed:
            continue
        target = p.dst / "nodes" / f"{nid}.yaml"
        if (alone or own_there) and not graph.own_name_problem(p.dst, nid):
            t.nl.setdefault(target, t.nl[f])
            t.put(target, block)
            own.add(nid)
        else:
            blocks.append(block.rstrip("\n"))
    if blocks:
        t.read(shared, _nl_of(p.dst))
        t.put(shared, _append(t.read(shared), blocks))
    return own


def _nl_of(store: Path) -> str:
    f = store / graph.WORK_EDGES
    return notes.read(f)[1] if f.is_file() else "\n"


def _goes(e: dict, moved: set[str], stays: set[str]) -> bool:
    """Whether a curated edge of the first store goes to the other: its source moves, or its target does while its
    source is no node of the first store."""
    a, b = str(e.get("from")), str(e.get("to"))
    return a in moved or (b in moved and a not in stays)


def _plan_edges(p: Plan, t: _Texts, index: dict, own: set[str], today: str) -> list[dict]:
    """The curated edges of src that go to dst, taken out of their files and appended to dst's; the edges moved."""
    moved = set(p.nodes)
    stays = set(index) - moved
    held = {(str(e.get("from")), str(e.get("to"))): e for f in _hand_files(p.dst, "edges")
            for e in graph.load_yaml_list(f) if isinstance(e, dict)}
    out: list[dict] = []
    added: dict[Path, list[str]] = {}
    for f in _hand_files(p.src, "edges"):
        entries = [e for e in graph.load_yaml_list(f) if isinstance(e, dict)]
        going = [e for e in entries if _goes(e, moved, stays)]
        p.cross += sum(1 for e in entries if _across(e, moved, stays))
        if not going:
            continue
        for e in going:
            pair = (str(e.get("from")), str(e.get("to")))
            if pair in held and _canon(held[pair]) != _canon(e):
                raise MoveError(f"{pair[0]} -> {pair[1]}: {p.dst_label} holds another edge of that pair "
                                f"({held[pair].get('type')}): keep one by hand, then move again")
        new = [e for e in going if (str(e.get("from")), str(e.get("to"))) not in held]
        p.edges += len(going)
        p.edges_resumed += len(going) - len(new)
        out += new
        target = p.dst / "edges" / f.name
        whole = (len(going) == len(entries) == len(new) and f.stem in own and graph.is_own_file(f, f.stem)
                 and not target.exists())
        if whole:   # a moved node's own edges file, as it is
            t.nl.setdefault(target, notes.read(f)[1])
            t.put(target, t.read(f))
            t.remove(f)
            continue
        text, taken = _take(t.read(f).split("\n"), going)
        if len(taken) != len(going):
            raise MoveError(f"{f.name}: an edge that moves is not written on one line (- {{from: ...}}): rewrite it "
                            "so first")
        for edge, line in taken:
            if edge in new:
                src = str(edge.get("from"))
                name = f"{src}.yaml" if src in own and _own_edges_ok(p.dst, src) else Path(graph.WORK_EDGES).name
                added.setdefault(p.dst / "edges" / name, []).append(line)
        if not (graph.load_yaml(text) or []) and f.stem in moved and f.parent.name == "edges":
            t.remove(f)   # a moved node's own edges file, emptied
        else:
            t.put(f, text)
    for target, lines in added.items():
        t.read(target, _nl_of(p.dst))
        t.put(target, _append(t.read(target), lines, f"{today}: moved from {p.src_label} (brain item move)"))
    return out


def _take(lines: list[str], going: list[dict]) -> tuple[str, list[tuple[dict, str]]]:
    """(the file's text once the lines of ``going``'s edges are taken out, those edges with their lines). A dated
    note's group (the note and the edges right under it) ends at a blank line or another comment; a note whose edges
    all went goes too."""
    kept: list[str] = []
    taken: list[tuple[dict, str]] = []
    drop: set[int] = set()
    left = [_canon(e) for e in going]
    group = [-1, 0, 0]   # the dated note's line in kept, its edges kept, its edges gone
    for line in [*lines, ""]:   # the last group closed by the blank line added
        if _NOTE_RE.match(line) or not line.strip() or line.startswith("#"):
            if group[0] >= 0 and group[2] and not group[1]:
                drop.add(group[0])
            group = [len(kept), 0, 0] if _NOTE_RE.match(line) else [-1, 0, 0]
        edge = _one(line)
        if edge is None or _canon(edge) not in left:
            group[1] += 1 if _EDGE_RE.match(line) else 0
            kept.append(line)
            continue
        left.remove(_canon(edge))
        group[2] += 1
        taken.append((edge, line))
    return _tidy(kept, drop), taken


def _across(e: dict, moved: set[str], stays: set[str]) -> bool:
    """Whether a curated edge of the first store links the two stores afterwards: one end moves, the other stays."""
    a, b = str(e.get("from")), str(e.get("to"))
    return (a in moved and b in stays) or (b in moved and a in stays)


def _own_edges_ok(store: Path, src: str) -> bool:
    f = store / "edges" / f"{src}.yaml"
    return not f.exists() or graph.is_own_file(f, src)


def _one(line: str) -> dict | None:
    if not _EDGE_RE.match(line):
        return None
    try:
        got = graph.load_yaml(line)
    except yaml.YAMLError:   # a hand-written entry over several lines: kept as it is
        return None
    return got[0] if isinstance(got, list) and len(got) == 1 and isinstance(got[0], dict) else None


def _entries(texts: dict[Path, str], store: Path, layer: str) -> list:
    out: list = []
    for f, text in texts.items():
        if f.is_relative_to(store) and (f.parent.name == layer or (layer == "edges" and f.name == "edges.yaml")):
            data = graph.load_yaml(text) if text.strip() else []
            out.extend(data if isinstance(data, list) else [])
    return out


def _verify(p: Plan, t: _Texts) -> None:
    """MoveError unless, once the plan is applied, the two stores' hand files hold the same nodes (each once, the
    moved ones in dst only) and the same edges, each in a store that holds one of its ends."""
    for store in (p.src, p.dst):   # the files the plan does not touch count too
        for layer in graph.LAYERS:
            for f in _hand_files(store, layer):
                t.read(f)
    whole = {**t.before, **t.after}
    try:
        nodes = {s: (_entries(t.before, s, "nodes"), _entries(whole, s, "nodes")) for s in (p.src, p.dst)}
        edges = {s: (_entries(t.before, s, "edges"), _entries(whole, s, "edges")) for s in (p.src, p.dst)}
    except yaml.YAMLError as exc:
        raise MoveError(f"the move would leave a file that does not parse ({exc}); nothing written") from None
    by_id = {s: [{str(n.get("id")): _canon(n) for n in side if isinstance(n, dict)} for side in nodes[s]]
             for s in nodes}
    moved = set(p.nodes)
    src0, src1 = by_id[p.src]
    dst0, dst1 = by_id[p.dst]
    if any(len(side) != len(by_id[s][i]) for s in nodes for i, side in enumerate(nodes[s])):
        raise MoveError("the move would leave a node in two files; nothing written")
    if src1 != {k: v for k, v in src0.items() if k not in moved} or dst1 != dst0 | {k: src0[k] for k in moved}:
        raise MoveError("the move would change a node it does not move; nothing written")
    e0 = {_canon(e) for s in edges for e in edges[s][0]}
    e1 = {_canon(e) for s in edges for e in edges[s][1]}
    if e0 != e1:
        raise MoveError("the move would lose or add an edge; nothing written")
    stays = set(graph.node_index(p.src)) - moved
    for e in edges[p.src][1]:   # an edge left behind that names a moved node: its other end stays
        ends = {str(e.get("from")), str(e.get("to"))} if isinstance(e, dict) else set()
        if ends & moved and not ends & stays:
            raise MoveError(f"{e.get('from')} -> {e.get('to')}: the move would leave this edge in a store that "
                            "holds neither end; nothing written")


def plan(root: Path | None, src: Path, dst: Path, ids: list[str], today: str | None = None) -> Plan:
    """What :func:`write` would do for the nodes ``ids`` of ``src`` (an alias is its node's id), moved to ``dst``.
    MoveError when a node, an edge or the result is refused (the module's docstring): nothing is written then."""
    src, dst = Path(src), Path(dst)
    p = Plan(src, dst, label_of(root, src), label_of(root, dst))
    index, hand, there = _check_nodes(src, dst, ids, p)
    t = _Texts()
    try:
        own = _plan_nodes(p, t, hand, there)
        new = _plan_edges(p, t, index, own, today or date.today().isoformat())
        known = set(graph.load_schema(dst).get("edge_types") or [])
        strange = sorted({str(e.get("type")) for e in new} - known)
        if strange:
            raise MoveError(f"{', '.join(strange)}: not an edge type of {p.dst_label}'s schema.yaml")
        graph.check_edges(dst, new, {nid: str(n.get("type")) for nid, (_, n) in index.items()})
    except graph.GraphError as exc:
        raise MoveError(str(exc)) from None
    moved = set(p.nodes)
    p.generated = sum(1 for e in _generated_edges(src) if {str(e.get("from")), str(e.get("to"))} & moved)
    _verify(p, t)
    p.removes = list(dict.fromkeys(t.gone))
    changed = [f for f in t.after if f not in p.removes and t.after[f] != t.before[f]]
    p.order = [f for f in changed if f.is_relative_to(dst)] + [f for f in changed if not f.is_relative_to(dst)]
    p.writes = {f: (t.after[f], t.nl.get(f, "\n")) for f in p.order}
    return p


def write(p: Plan) -> list[Path]:
    """Apply a plan: the other store's files first, then the first store's, each through a temporary file then a
    rename, then the moved nodes' own files of the first store removed. The paths written, in order."""
    done = []
    for f in p.order:
        text, nl = p.writes[f]
        f.parent.mkdir(exist_ok=True)   # the store's own nodes/ or edges/ folder
        stateio.write_atomic(f, text.replace("\n", nl))
        done.append(f)
    for f in p.removes:
        f.unlink(missing_ok=True)
    return done
