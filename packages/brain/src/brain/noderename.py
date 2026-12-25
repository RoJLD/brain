"""``brain item rename ID NEW`` (wi-brain-project-ops): a hand-written node of any type but a wave given another id, a
plan then ``--write``. The old id is never lost nor reused: it goes to the node's ``props.aliases``
(wi-brain-node-aliases), where every reader still finds it with a notice, and where the check keeps another node from
taking it: the name's tombstone. A name taken back (A to B, then B to A) leaves the aliases.

What it rewrites, in every store of the registry that sits in the same checkout (brain.crossstore):

- the node's ``id``, and each edge's ``from`` and ``to`` (the generated files' too, so the store loads before the next
  brain sync rebuilds them);
- the props of the hand-written nodes that hold ids and nothing else (``related: wi-a, wi-b``, ``parent: wi-a``, a list
  of ids);
- the node's own files (``nodes/<id>.yaml``, ``edges/<id>.yaml``), which take its new name.

What it leaves, and why: a title, a sentence, a comment, a doc, the append-only logs and the records keep the old id as
written, since the alias resolves it (brain sync's Doc and record edges read it as the node's id). A store in another
checkout that names it is listed (:attr:`Plan.elsewhere`): its edges are to be written there, by its own PR.

Every file's new text is read back and compared with what the rename should give before the first one is written: a
file it cannot rewrite exactly refuses the whole rename. brain.projectrename reads :func:`references` for the generated
ids that carry a project's key.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from . import claims, crossstore, graph, notes

ID_LIST = re.compile(r"[a-z]+-[\w.-]+(?:[\s,;]+[a-z]+-[\w.-]+)*\Z")   # a prop that holds ids and nothing else
TOKEN = re.compile(r"[\w.-]+")
NEW_ID = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)+\Z")
#: An id, from or to key of a node or an edge (at a line's start or in a flow mapping), its value, and its end.
END = re.compile(r"((?:^[ \t]*(?:-[ \t]+)?|[{,][ \t]*)(?:id|from|to)[ \t]*:[ \t]*)([\"']?)([^\s\"',{}#]+)\2"
                 r"(?=[ \t]*(?:[,}#]|$))", re.M)


class RenameError(graph.GraphError):
    """A rename that cannot be done as asked: nothing is written."""


@dataclass
class Plan:
    texts: dict[Path, tuple[str, str]] = field(default_factory=dict)   # file -> (its new text, its line ending)
    counts: dict[str, int] = field(default_factory=dict)          # "<store label>/<file>" -> entries rewritten
    moves: list[tuple[Path, Path]] = field(default_factory=list)  # the node's own files: from, to
    elsewhere: list[str] = field(default_factory=list)            # another checkout's stores whose edges name it
    old: str = ""
    new: str = ""


def _checkout(folder: Path) -> Path | None:
    """The nearest folder at or above ``folder`` that holds a ``.git``: a main checkout or a linked worktree."""
    here = folder.resolve()
    return next((d for d in (here, *here.parents) if (d / ".git").exists()), None)


def _files(store: Path) -> list[Path]:
    return [f for f in [store / "edges.yaml", *sorted((store / "nodes").glob("*.yaml")),
                        *sorted((store / "edges").glob("*.yaml"))] if f.is_file()]


def _value(value, names: Mapping[str, str]):
    """A prop's value, each id of ``names`` replaced when it holds ids only (a text of ids, or a list); itself
    otherwise."""
    if isinstance(value, str) and ID_LIST.match(value.strip()):
        return TOKEN.sub(lambda m: names.get(m.group(), m.group()), value)
    if isinstance(value, list):
        return [names.get(v, v) if isinstance(v, str) else v for v in value]
    return value


def _node_after(node: dict, names: Mapping[str, str], generated: bool) -> dict:
    """A node as the rename leaves it: a renamed one's id and aliases, any hand-written one's props of ids."""
    from research_graph import aliases
    out = dict(node)
    old = str(node.get("id"))
    new = names.get(old)
    if new:
        out["id"] = new
    props = node.get("props")
    if generated or not (new or isinstance(props, dict)):   # a generated node's props are its generator's
        return out
    after = {k: v if k == aliases.KEY else _value(v, names) for k, v in (props or {}).items()}
    if new:
        kept = [a for a in aliases.of(props) if aliases.fold(a) != aliases.fold(new)]
        if aliases.fold(old) != aliases.fold(new):
            kept.append(old)
        after = {k: v for k, v in after.items() if k != aliases.KEY} | ({aliases.KEY: kept} if kept else {})
    out["props"] = after
    if new and not after:
        out.pop("props")
    return out


def _edge_after(edge: dict, names: Mapping[str, str]) -> dict:
    return {**edge, **{k: names[str(edge[k])] for k in ("from", "to") if str(edge.get(k)) in names}}


def rewritten(path: Path, names: Mapping[str, str]) -> tuple[str, str, int] | None:
    """(the file's new text, its line ending, how many entries change) with each id of ``names`` ({old: new})
    replaced, None when nothing in it changes; RenameError when the text cannot be rewritten to exactly that (a
    block-style node to edit)."""
    text, nl = notes.read(path)
    if not any(old in text for old in names):
        return None
    nodes, generated = path.parent.name == "nodes", path.name.startswith(graph.GENERATED_PREFIX)
    before = graph.load_yaml_list(path)
    after = [e if not isinstance(e, dict) else _node_after(e, names, generated) if nodes else _edge_after(e, names)
             for e in before]
    changed = [(b, a) for b, a in zip(before, after, strict=True) if a != b]
    if not changed:
        return None
    if nodes and not generated:
        for b, a in changed:
            lines = text.splitlines(keepends=True)
            start, end = graph._block([ln.rstrip("\r\n") for ln in lines], str(b["id"]))
            text = "".join(lines[:start]) + graph.render_node(a) + "".join(lines[end:])
    else:
        text = END.sub(lambda m: f"{m.group(1)}{m.group(2)}{names.get(m.group(3), m.group(3))}{m.group(2)}", text)
    if graph.load_yaml(text) != after:
        raise RenameError(f"{path}: it cannot be rewritten to the new id and change nothing else: nothing written")
    return text, nl, len(changed)


def references(root: Path | None, store: Path, names: Mapping[str, str]) -> Plan:
    """The rewriting of ``names`` ({old id: new id}) in ``store`` and in the registry's other stores of the same
    checkout; the names themselves are the caller's to check."""
    p = Plan()
    top = _checkout(store)
    for label, s in [("", store), *crossstore._others(root, store)]:
        if label and _checkout(s) != top:
            n = sum(1 for e in crossstore.edges(s) if str(e.get("from")) in names or str(e.get("to")) in names)
            if n:
                p.elsewhere.append(f"{label} ({n} edge(s))")
            continue
        for f in _files(s):
            got = rewritten(f, names)
            if got:
                p.texts[f] = got[:2]
                p.counts[f"{label + '/' if label else ''}{f.relative_to(s).as_posix()}"] = got[2]
    return p


def _check_new(store: Path, index: dict, old: str, new: str, others: list[tuple[str, Path]]) -> None:
    if not NEW_ID.match(new):
        raise RenameError(f"{new}: an id is lower-case letters, digits and single dashes, its kind first (wi-..., "
                          "spec-...)")
    if new.split("-")[0] != old.split("-")[0]:
        raise RenameError(f"{new}: a node keeps the prefix that says its kind ({old.split('-')[0]}-...)")
    for name, why in ((new, "a name is never reused"), (old, "it could not stay as the renamed node's alias")):
        taken = graph.answering(index, name) - {old}
        if taken:
            raise RenameError(f"{name}: {sorted(taken)[0]} answers to this name already (its id or an alias, case "
                              f"and separators folded): {why}")
    for label, s in others:
        found = graph.answering(graph.node_index(s), new)
        if found:
            raise RenameError(f"{new}: {sorted(found)[0]} of {label} answers to this name already")
    why = graph.own_name_problem(store, new)
    if why:
        raise RenameError(f"{new}: {why}")


def plan(root: Path | None, store: Path, ref: str, new: str) -> Plan:
    """What renaming ``ref`` (an id or an alias) to ``new`` rewrites; RenameError when it may not be."""
    index = graph.node_index(store)
    old = graph.canonical(store, ref, index, doing="renaming")
    if old not in index:
        raise RenameError(f"{ref}: unknown node")
    if old == new:
        raise RenameError(f"{new}: its id already")
    if index[old][0].name.startswith(graph.GENERATED_PREFIX):
        raise RenameError(f"{old}: a generated node ({index[old][0].name}): its id comes from its source")
    if old.startswith("wave-"):
        raise RenameError(f"{old}: a wave is renamed by brain wave rename")
    _check_new(store, index, old, new, crossstore._others(root, store))
    if any(isinstance(r, dict) and r.get("item") == old for r in claims.held().values()):
        raise RenameError(f"{old}: claimed on this machine, and a claim is kept by its id: rename it once the claim is "
                          "released (brain claim release)")
    p = references(root, store, {old: new})
    p.old, p.new = old, new
    for layer in graph.LAYERS:
        own = store / layer / f"{old}.yaml"
        if graph.is_own_file(own, old):
            p.moves.append((own, store / layer / f"{new}.yaml"))
    return p


def write(p: Plan) -> None:
    """The plan written: each file's text, then the node's own files under its new name."""
    for f, (text, nl) in p.texts.items():
        notes.write(f, text, nl)
    for src, dst in p.moves:
        src.rename(dst)
