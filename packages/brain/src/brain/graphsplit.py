"""``brain graph split``: a store's work nodes moved to their own files (wi-brain-graph-file-per-item).

Each node of :data:`brain.graph.OWN_TYPES` (WorkItem, Spec, Milestone) of a hand-written node file goes to
``nodes/<id>.yaml``, its block's text kept; each curated edge of ``edges/work.yaml`` whose source has (or gets) its own
file goes to ``edges/<id>.yaml``, under the dated note it was written under. Every engine reads both layouts (the loader
globs nodes/*.yaml and edges/*.yaml), so nothing else changes; once a type has its own files, the writers put that
type's new nodes in theirs (brain.graph.add_item).

A plan first (nothing written), then ``--write``. The whole result is parsed again before anything is written: the
same nodes and the same edges, else nothing is. The own files are written first, each through a temporary file then a
rename, then the shared files: a run cut between two writes leaves a node in both, which the loader refuses as a
duplicate (never a half state a command trusts), and running the split again resumes it: a node or an edge already in
its own file, equal, is only taken out of the shared file; a node that differs is refused, both copies kept.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import graph, notes, stateio

_NOTE_RE = re.compile(r"^# \d{4}-\d{2}-\d{2}\b")   # a writer's dated note above the edges it appended
_EDGE_RE = re.compile(r"^- \{")


class SplitError(Exception):
    pass


@dataclass
class Plan:
    store: Path
    moved: dict[str, list[str]] = field(default_factory=dict)      # shared node file -> ids taken out of it
    resumed: list[str] = field(default_factory=list)                # ids already in their own file, equal
    kept: list[tuple[str, str]] = field(default_factory=list)       # (id, why) left in the shared file
    edges: int = 0                                                   # edges moved to their source's own file
    edges_resumed: int = 0                                           # edges already there, taken out only
    shared: list[Path] = field(default_factory=list)                 # the shared files rewritten
    own: list[Path] = field(default_factory=list)                    # the own files written
    writes: dict[Path, tuple[str, str]] = field(default_factory=dict)   # path -> (text with LF, newline)

    @property
    def nodes(self) -> int:
        return sum(len(v) for v in self.moved.values())

    def as_dict(self) -> dict:
        rel = lambda f: f.relative_to(self.store).as_posix()   # noqa: E731
        return {"store": str(self.store), "nodes": self.nodes, "moved": self.moved, "resumed": self.resumed,
                "kept": [{"id": i, "why": w} for i, w in self.kept], "edges": self.edges,
                "edges_resumed": self.edges_resumed, "shared": [rel(f) for f in self.shared], "own": len(self.own)}


def _hand_files(store: Path, layer: str) -> list[Path]:
    return [f for f in sorted((store / layer).glob("*.yaml")) if not f.name.startswith(graph.GENERATED_PREFIX)]


def _canon(entry) -> str:
    return json.dumps(entry, sort_keys=True, ensure_ascii=False, default=str)


def _entries(texts: dict[Path, str], layer: str) -> list:
    out: list = []
    for f, text in texts.items():
        if f.parent.name == layer:
            data = graph.load_yaml(text) if text.strip() else []
            out.extend(data if isinstance(data, list) else [])
    return out


def _tidy(lines: list[str], drop: set[int] = frozenset()) -> str:
    """A shared file once entries are taken out: the lines at ``drop`` go (the dated notes whose edges all moved, with
    the blank line above each), runs of blank lines become one, and the trailing ones go."""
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


def _try_load(text: str):
    try:
        return graph.load_yaml(text)
    except yaml.YAMLError:   # a line that is not YAML alone (a hand-written entry over lines): kept as it is
        return None


def plan(store: Path) -> Plan:
    """What :func:`write` would do. SplitError when a node in its own file differs from its copy in a shared file, or
    when the result would not hold the same nodes and edges."""
    store = Path(store)
    p = Plan(store)
    before: dict[Path, str] = {}
    after: dict[Path, str] = {}
    nls: dict[Path, str] = {}
    own: set[str] = set()   # the ids that have, or get, their own node file
    for f in _hand_files(store, "nodes"):
        text, nl = notes.read(f)
        before[f], nls[f] = text, nl
        if graph.is_own_file(f, f.stem):
            own.add(f.stem)
            continue
        entries = graph.load_yaml(text) or []
        if not isinstance(entries, list):
            raise SplitError(f"{f.relative_to(store).as_posix()}: not a YAML list")
        lines = text.split("\n")
        for n in entries:
            if not isinstance(n, dict) or n.get("type") not in graph.OWN_TYPES or n.get("id") is None:
                continue
            nid = str(n["id"])
            why = graph.own_name_problem(store, nid)
            if why:
                p.kept.append((nid, why))
                continue
            try:
                start, end = graph._block(lines, nid)
            except graph.GraphError:
                p.kept.append((nid, "not a flow-style block (- {id: ...}): rewrite it so first"))
                continue
            target = store / "nodes" / f"{nid}.yaml"
            if target.exists():   # a split cut midway, or an older engine's copy: equal, or refused
                held = graph.load_yaml_list(target)
                if _canon(held[0]) != _canon(n):
                    raise SplitError(f"{nid}: nodes/{nid}.yaml and {f.name} hold two different copies: keep one by "
                                     "hand, then split again")
                p.resumed.append(nid)
            else:
                after[target], nls[target] = "\n".join(lines[start:end]) + "\n", nl
                p.own.append(target)
            del lines[start:end]
            p.moved.setdefault(f.relative_to(store).as_posix(), []).append(nid)
            own.add(nid)
        if f.relative_to(store).as_posix() in p.moved:
            after[f] = _tidy(lines)
            p.shared.append(f)
    _plan_edges(store, p, own, before, after, nls)
    _verify(before, after)
    p.writes = {f: (after[f], nls.get(f, "\n")) for f in p.own + p.shared}
    return p


class _EdgeMoves:
    """The shared edges file walked line by line: each line kept, or its edge moved to its source's own file under
    the dated note it was written under. A note's group (the note and the edges right under it) ends at a blank line,
    another comment or another note; a note whose edges all moved is dropped from the shared file."""

    def __init__(self, store: Path, own: set[str], before: dict[Path, str]):
        self.store, self.own, self.before = store, own, before
        self.kept: list[str] = []
        self.added: dict[Path, list[str]] = {}
        self.last_note: dict[Path, int] = {}   # each own file's last note copied, by its group's line in kept
        self.drop: set[int] = set()            # the kept lines of the notes whose edges all moved
        self.note, self.group = "", [-1, 0, 0]  # the note, and its group: [its line in kept, edges kept, moved]
        self.moved = self.resumed = 0

    def _close(self) -> None:
        if self.group[0] >= 0 and self.group[2] and not self.group[1]:
            self.drop.add(self.group[0])

    def _target(self, line: str) -> tuple[dict, Path] | None:
        """(the edge, its source's own edges file) when the line's edge moves, else None."""
        edge = (_try_load(line) or [None])[0] if _EDGE_RE.match(line) else None
        src = str(edge.get("from")) if isinstance(edge, dict) else ""
        target = self.store / "edges" / f"{src}.yaml"
        if src not in self.own or (target.exists() and not graph.is_own_file(target, src)):
            return None
        return edge, target

    def _held(self, target: Path, edge: dict) -> bool:
        """True when the own file already holds the edge (a split cut midway)."""
        return target in self.before and _canon(edge) in {_canon(e) for e in
                                                          (graph.load_yaml(self.before[target]) or [])}

    def take(self, line: str) -> None:
        if _NOTE_RE.match(line) or not line.strip() or line.startswith("#"):
            self._close()
            self.note, self.group = (line, [len(self.kept), 0, 0]) if _NOTE_RE.match(line) else ("", [-1, 0, 0])
        found = self._target(line)
        if found is None:
            self.group[1] += 1 if _EDGE_RE.match(line) else 0
            self.kept.append(line)
            return
        edge, target = found
        self.group[2] += 1
        if self._held(target, edge):
            self.resumed += 1
            return
        if target not in self.added:
            have = self.before.get(target, "").rstrip("\n")
            self.added[target] = [have] if have.strip() else []
        lines = self.added[target]
        if self.note and self.last_note.get(target) != self.group[0]:   # by group, not text: alike notes stay two
            lines += ["", self.note] if lines else [self.note]
            self.last_note[target] = self.group[0]
        lines.append(line)
        self.moved += 1

    def shared_text(self) -> str:
        self._close()
        return _tidy(self.kept, self.drop)


def _plan_edges(store: Path, p: Plan, own: set[str], before: dict, after: dict, nls: dict) -> None:
    """The edges of ``edges/work.yaml`` whose source is in ``own``, to that source's own edges file."""
    shared = store / graph.WORK_EDGES
    if not shared.is_file():
        return
    text, nl = notes.read(shared)
    before[shared], nls[shared] = text, nl
    for f in _hand_files(store, "edges"):
        if f != shared and f.stem in own and graph.is_own_file(f, f.stem):
            before[f] = notes.read(f)[0]
    moves = _EdgeMoves(store, own, before)
    for line in text.split("\n"):
        moves.take(line)
    p.edges, p.edges_resumed = moves.moved, moves.resumed
    if p.edges or p.edges_resumed:
        after[shared] = moves.shared_text()
        p.shared.append(shared)
    for target, lines in moves.added.items():
        after[target], nls[target] = "\n".join(lines) + "\n", nls.get(target, nl)
        p.own.append(target)


def _verify(before: dict[Path, str], after: dict[Path, str]) -> None:
    """SplitError unless the hand files hold the same nodes (by id, each once) and the same edges once the plan is
    applied."""
    whole = {**before, **after}
    try:
        n0, n1 = _entries(before, "nodes"), _entries(whole, "nodes")
        e0, e1 = _entries(before, "edges"), _entries(whole, "edges")
    except yaml.YAMLError as exc:   # a text the plan made that does not parse: refused, nothing written
        raise SplitError(f"the split would leave a file that does not parse ({exc}); nothing written") from None
    ids1 = [str(n.get("id")) for n in n1 if isinstance(n, dict)]
    if len(ids1) != len(set(ids1)):
        raise SplitError("the split would leave a node in two files; nothing written")
    by_id0 = {str(n.get("id")): _canon(n) for n in n0 if isinstance(n, dict)}
    by_id1 = {str(n.get("id")): _canon(n) for n in n1 if isinstance(n, dict)}
    if by_id0 != by_id1 or {_canon(e) for e in e0} != {_canon(e) for e in e1}:
        raise SplitError("the split would change the store's nodes or edges; nothing written")


def write(p: Plan) -> list[Path]:
    """Apply a plan: the own files first, then the shared ones, each through a temporary file then a rename. The paths
    written, in order."""
    done = []
    for f in p.own + p.shared:
        text, nl = p.writes[f]
        stateio.write_atomic(f, text.replace("\n", nl))
        done.append(f)
    return done
