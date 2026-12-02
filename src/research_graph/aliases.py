"""Node aliases (wi-brain-node-aliases): the other names a node of a store answers to.

A node's id is frozen once written: records, edges, other nodes' props and prose name it for ever. The names it had,
or that people type, go to ``props.aliases``, a list of strings, on a node of any type::

    - {id: wi-graph-export, type: WorkItem, status: todo, title: "...", props: {aliases: [wi-export-graph]}}

- **The fold** (:func:`fold`), for uniqueness and lookup: case folded; each run of spaces, ``-``, ``_`` or ``.`` is
  one ``-``; a leading or trailing ``-`` dropped; ``:`` and ``/`` kept (they structure generated ids such as
  ``doc:<repo>:<path>``). ``Wave_0.3.4`` and ``wave-0-3-4`` are one name.
- **The check** (:func:`problems`, run by ``check``): each alias is one line of text, no surrounding space, at most
  :data:`MAX` characters; it folds neither to its own node's id, nor to another node's id (a generated one included),
  nor to another alias of the store, and is not listed twice. Ids are never checked against each other: they are
  frozen as they are. One store at a time: another store's or an overlay's nodes are not this store's names.
- **Resolution** (:func:`resolve`): an id names its node; otherwise the one node whose folded id or folded alias is
  the folded name; two candidates resolve to none (never a guess). The node queries resolve with a notice on stderr
  (:func:`notice`) naming the id to write.
- **Edges name ids**: an edge naming an alias is refused at load like any unknown id, its message giving the id
  (:func:`hint`). Resolving edges through aliases would make a store unreadable by an older engine.

The prop is read leniently everywhere but the check: a value that is not a list of strings resolves nothing.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import TYPE_CHECKING

if TYPE_CHECKING:   # the standard library only at import: brain.waves reads aliases where networkx is absent
    import networkx as nx

# model.FOREIGN, the attribute of another store's node (model imports networkx; a test holds the two equal)
FOREIGN = "foreign"

KEY = "aliases"
MAX = 120
_SEP = re.compile(r"[\s_.\-]+")


def fold(name: str) -> str:
    """``name`` folded for comparison: case folded, each run of spaces, ``-``, ``_`` and ``.`` one ``-``, a leading or
    trailing ``-`` dropped."""
    return _SEP.sub("-", str(name).casefold()).strip("-")


def of(props) -> list[str]:
    """The aliases a node's props declare, as non-empty strings (another shape: none; :func:`problems` says why)."""
    value = props.get(KEY) if isinstance(props, Mapping) else None
    return [a for a in value if isinstance(a, str) and a.strip()] if isinstance(value, list) else []


def _own(g: nx.DiGraph) -> list[str]:
    """The store's own nodes: neither another store's (FOREIGN) nor an overlay's."""
    return [n for n, a in g.nodes(data=True) if not a.get(FOREIGN) and not a.get("overlay")]


def holders(g: nx.DiGraph) -> dict[str, set[str]]:
    """{folded name: the ids of the store's nodes answering to it}, by their id or an alias."""
    out: dict[str, set[str]] = {}
    for nid in _own(g):
        out.setdefault(fold(nid), set()).add(nid)
        for a in of(g.nodes[nid].get("props")):
            out.setdefault(fold(a), set()).add(nid)
    out.pop("", None)
    return out


def answering(g: nx.DiGraph, ref: str, index: Mapping[str, set[str]] | None = None) -> str | None:
    """The one node of the store whose folded id or alias is ``ref`` folded; None when none or two are. ``index``:
    :func:`holders` of ``g`` when the caller has it (asked once per name otherwise)."""
    found = (holders(g) if index is None else index).get(fold(ref)) or set()
    return next(iter(found)) if len(found) == 1 else None


def resolve(g: nx.DiGraph, ref: str) -> str | None:
    """The id ``ref`` names: itself when it is a node of ``g``, else :func:`answering`'s."""
    return ref if ref in g else answering(g, ref)


def notice(ref: str, nid: str, doing: str = "read as") -> str:
    return f"note: {ref!r} is an alias of {nid!r}, the node's id (frozen): {doing} {nid}"


def hint(g: nx.DiGraph, ref: str, memo: dict | None = None) -> str:
    """For an unknown id an edge names: `` (an alias of X: an edge names the id)`` when ``ref`` resolves, else ''.
    ``memo``: a dict the caller keeps for one load, where :func:`holders` is built once for all its unknown ends."""
    if ref in g:
        return ""
    index = None
    if memo is not None:
        if "holders" not in memo:
            memo["holders"] = holders(g)
        index = memo["holders"]
    nid = answering(g, ref, index)
    return f" (an alias of {nid!r}: an edge names the id)" if nid else ""


def malformed(value) -> str:
    """Why ``value`` is not a valid ``props.aliases`` list, '' when it is (its names' collisions aside)."""
    if not isinstance(value, list) or not all(isinstance(a, str) for a in value):
        return "props.aliases is a list of names (strings)"
    bad = [a for a in value if not a.strip() or a != a.strip() or "\n" in a or len(a) > MAX or not fold(a)]
    if bad:
        return (f"alias {bad[0]!r} is one line of text, no surrounding space, at most {MAX} characters, with a "
                "letter or a digit")
    return ""


def problems(g: nx.DiGraph) -> list[str]:
    """The check's errors: a malformed ``props.aliases``; an alias that folds to its own id, to another node's id, to
    another node's alias (reported on the later node, in the store's order), or that the node lists twice."""
    own = _own(g)
    ids: dict[str, list[str]] = {}
    for nid in own:
        ids.setdefault(fold(nid), []).append(nid)
    taken: dict[str, str] = {}   # folded alias -> the node that declared it first
    out: list[str] = []
    for nid in own:
        props = g.nodes[nid].get("props")
        if not isinstance(props, Mapping) or KEY not in props:
            continue
        why = malformed(props[KEY])
        if why:
            out.append(f"node {nid}: {why}")
            continue
        mine: set[str] = set()
        for a in props[KEY]:
            f = fold(a)
            other = [i for i in ids.get(f, []) if i != nid]
            if f == fold(nid):
                out.append(f"node {nid}: alias {a!r} is its own id (case and separators folded)")
            elif f in mine:
                out.append(f"node {nid}: alias {a!r} is listed twice (case and separators folded)")
            elif other:
                out.append(f"node {nid}: alias {a!r} is the id of {other[0]} (case and separators folded): an id or "
                           "an alias names one node")
            elif f in taken:
                out.append(f"node {nid}: alias {a!r} is an alias of {taken[f]} already (case and separators "
                           "folded): an id or an alias names one node")
            else:
                taken[f] = nid
            mine.add(f)
    return out
