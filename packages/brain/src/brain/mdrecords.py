"""Markdown decision records into a generated graph store (the import format ``md-records`` v 1; docs/graph-import.md).

A folder of Markdown records, each opening with a YAML front matter that gives its id, its type, its status, its title
and typed links to other records (lists of ids under keys such as ``motivates`` or ``tests``), becomes a research_graph
store of its own: one node per record, one edge per link. The records stay the truth: the importer only reads them
(their files, and ``git rev-parse`` / ``git status`` for the commit it read), and the store it writes is generated,
replaced whole at each run, never edited by hand and never a second source.

- **What it reads** (:class:`Select`, the declaration's ``select``): ``dirs``, the record folders under the source
  root (``*.md`` directly in each, in the order given); ``links``, the front-matter keys whose values are record ids
  (an edge of the key's name each); ``resolve``, scalar keys whose value names the one record of a given type that
  carries the same value under the same key (``{gate: SDR}``: a record's ``gate: G1`` is an edge ``gate`` to the SDR
  whose own ``gate`` is ``G1``); ``names``, the id a file without a front-matter id takes from its name
  (``{pattern: '^(\\d{3})_', id: 'EDR-{:03d}', type: EDR}``: the pattern's first group, a number when it is digits,
  into the id; such a record has no links, its title is the rest of its name, and ``props.named`` is true);
  ``from``, the source root, relative to the brain's root.
- **A node**: ``id`` (the record's), ``type`` (its ``type``, else ``Record``), ``status`` (its ``status`` as text,
  else ``unknown``), ``title``, and ``props``: every other front-matter key (a date as ISO text), and ``file``, the
  record's path under the source root.
- **What it leaves out, and says** (:class:`Result`): a file with no front-matter id; a front matter that does not
  parse; an id a previous file already gave (the first file keeps it); a link to an id no record has; a resolve with
  several records; a second key between the same two records (research_graph holds one edge per pair: the first key,
  in the order of ``links`` then ``resolve``, keeps it). The store loads whatever the records' own state: the source's problems are reported, never
  fixed.
- **The store** (:func:`write`): ``schema.yaml`` (its node and edge types and statuses, the ones met), ``nodes/
  records.yaml``, ``edges/records.yaml``, an empty ``edges.yaml`` and ``import.json`` (the format, the source, its
  commit, the counts and what was left out). It is written beside the target, loaded by research_graph, then moved
  into place: a run cut midway leaves the previous store or none, never half of one. A folder that is not a store
  this importer wrote is never replaced.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import graph

FORMAT = "md-records"
V = 1
META = "import.json"                        # the store's own header: what was read, when, and what was left out
NODES = "records.yaml"
SELECT_KEYS = ("from", "dirs", "links", "resolve", "names")
CORE = ("id", "type", "status", "title")    # the node's own fields; every other front-matter key is a prop
DEFAULT_TYPE = "Record"
UNKNOWN = "unknown"
NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")   # a type or an edge type: a YAML key, a word
CLOSE = re.compile(r"\n---[ \t]*(?:\n|$)")        # the front matter's closing line


class RecordsError(Exception):
    """The import cannot run (a select it does not understand, a source that is not there, a target it must not
    replace): nothing is written."""


@dataclass
class Names:
    pattern: re.Pattern
    id: str
    type: str

    def of(self, name: str) -> tuple[str, str] | None:
        """(id, title) of a file name the pattern matches, else None."""
        m = self.pattern.match(name)
        if not m:
            return None
        g = m.group(1) or ""
        try:
            rid = self.id.format(int(g) if g.isdigit() else g)
        except (ValueError, IndexError, KeyError):
            return None
        rest = name[m.end():].removesuffix(".md")
        return rid, rest.replace("_", " ").strip() or rid


@dataclass
class Select:
    root: Path
    dirs: list[str]
    links: list[str]
    resolve: dict[str, str]
    names: Names | None = None


def _words(v, what: str) -> list[str]:
    if v is None:
        return []
    if not isinstance(v, list) or not all(isinstance(x, str) and NAME.match(x) for x in v):
        raise RecordsError(f"select.{what} is a list of front-matter keys (words)")
    return list(v)


def _names(v) -> Names | None:
    if v is None:
        return None
    if (not isinstance(v, dict) or set(v) != {"pattern", "id", "type"}
            or not all(isinstance(x, str) and x for x in v.values())):
        raise RecordsError("select.names is {pattern: REGEX with a group, id: TEMPLATE with {}, type: TYPE}")
    try:
        pat = re.compile(v["pattern"])
    except re.error as exc:
        raise RecordsError(f"select.names.pattern does not compile: {exc}") from None
    if pat.groups < 1 or "{" not in v["id"] or not NAME.match(v["type"]):
        raise RecordsError("select.names: a pattern with a group, an id template with {}, a type that is a word")
    return Names(pat, v["id"], v["type"])


def select(sel, base: Path, source: str | Path | None = None) -> Select:
    """The declaration's ``select`` read (an unknown key refused: a select never narrows silently); ``source``, when
    given, replaces ``select.from``; a relative root is taken from ``base`` (the brain's root)."""
    if not isinstance(sel, dict):
        raise RecordsError("select is a mapping")
    unknown = set(sel) - set(SELECT_KEYS)
    if unknown:
        raise RecordsError(f"select: unknown key(s) {', '.join(sorted(unknown))} ({FORMAT} v {V} reads "
                           f"{', '.join(SELECT_KEYS)})")
    where = source if source is not None else sel.get("from")
    if not isinstance(where, (str, Path)) or not str(where).strip():
        raise RecordsError("no source: select.from (relative to the brain's root) or --from names the records' root")
    root = Path(where)
    root = (root if root.is_absolute() else Path(base) / root).resolve()
    dirs = sel.get("dirs")
    if not isinstance(dirs, list) or not dirs or not all(isinstance(d, str) and d.strip() for d in dirs):
        raise RecordsError("select.dirs is a non-empty list of record folders under the source root")
    for d in dirs:
        p = Path(d)
        if p.is_absolute() or ".." in p.parts:
            raise RecordsError(f"select.dirs: {d!r} is a folder under the source root, never outside it")
    resolve = sel.get("resolve") or {}
    if not isinstance(resolve, dict) or not all(isinstance(k, str) and NAME.match(k) and isinstance(t, str)
                                                and t.strip() for k, t in resolve.items()):
        raise RecordsError("select.resolve is a mapping {key: record type} (gate: SDR)")
    links = _words(sel.get("links"), "links")
    both = set(links) & set(resolve)
    if both:
        raise RecordsError(f"select: {', '.join(sorted(both))} both a link and a resolve")
    return Select(root, list(dirs), links, dict(resolve), _names(sel.get("names")))


@dataclass
class Result:
    root: Path
    nodes: list[dict] = field(default_factory=list)
    edges: list[dict] = field(default_factory=list)
    files: int = 0
    no_id: list[str] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)
    missing_dirs: list[str] = field(default_factory=list)
    duplicates: list[dict] = field(default_factory=list)
    dropped: list[dict] = field(default_factory=list)
    unresolved: list[dict] = field(default_factory=list)
    collapsed: list[dict] = field(default_factory=list)
    edge_types: list[str] = field(default_factory=list)
    commit: str | None = None
    dirty: bool | None = None

    def counts(self) -> dict:
        return {"files": self.files, "records": len(self.nodes), "edges": len(self.edges),
                "no_id": len(self.no_id), "unreadable": len(self.unreadable), "duplicates": len(self.duplicates),
                "dropped_links": len(self.dropped), "unresolved": len(self.unresolved),
                "collapsed": len(self.collapsed), "missing_dirs": len(self.missing_dirs)}

    def as_dict(self) -> dict:
        return {"format": FORMAT, "v": V, "source": str(self.root), "commit": self.commit, "dirty": self.dirty,
                "counts": self.counts(), "no_id": self.no_id, "unreadable": self.unreadable,
                "missing_dirs": self.missing_dirs, "duplicates": self.duplicates, "dropped_links": self.dropped,
                "unresolved": self.unresolved, "collapsed": self.collapsed}


def front_matter(text: str) -> dict | None:
    """The YAML mapping between a first line ``---`` and the next ``---`` line; None when the file has none;
    yaml.YAMLError when it does not parse; RecordsError when it is not a mapping."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("﻿")
    if not text.startswith("---\n"):
        return None
    close = CLOSE.search(text, 3)   # a line that is --- alone: never ---- or ---text inside the YAML
    if close is None:
        return None
    data = graph.load_yaml(text[4:close.start() + 1])
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise RecordsError("the front matter is not a mapping")
    return data


def plain(v):
    """A front-matter value as plain YAML data: a date as ISO text, keys as text, sets and tuples as lists."""
    if isinstance(v, (dt.date, dt.datetime, dt.time)):
        return v.isoformat()
    if isinstance(v, dict):
        return {str(k): plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)):
        return [plain(x) for x in v]
    return v


def _text(v) -> str:
    return "" if v is None else str(plain(v)).strip()


def _ids(v) -> list[str]:
    """A link's targets: a list of ids, or one id."""
    if v is None:
        return []
    items = v if isinstance(v, list) else [v]
    return [_text(x) for x in items if _text(x)]


def _git(root: Path, *argv: str) -> str | None:
    try:
        p = subprocess.run(["git", "-C", str(root), *argv], capture_output=True, text=True, timeout=20,
                           encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def read(sel: Select) -> Result:
    """The records under ``sel`` as nodes and edges, and what was left out. Reads only: the files, and the commit."""
    root = sel.root
    if not root.is_dir():
        raise RecordsError(f"{root}: the records' root is not a folder here")
    res = Result(root)
    by_id: dict[str, dict] = {}
    links: list[tuple[str, str, str]] = []      # (from, key, to)
    scalars: list[tuple[str, str, str]] = []    # (from, key, value) for resolve
    for d in sel.dirs:
        folder = root / d
        if not folder.is_dir():
            res.missing_dirs.append(d)
            continue
        if not folder.resolve().is_relative_to(root.resolve()):   # a link or a junction out of the root
            raise RecordsError(f"select.dirs: {d!r} leads out of the records' root {root} (a link): never followed")
        for f in sorted(folder.glob("*.md")):
            if f.is_symlink() or not f.is_file():   # a link may lead out of the records' root: never followed
                continue
            res.files += 1
            rel = f.relative_to(root).as_posix()
            unreadable = False
            try:
                meta = front_matter(f.read_text(encoding="utf-8", errors="replace"))
            except (yaml.YAMLError, RecordsError) as exc:   # reported; its name may still give it an id (names)
                res.unreadable.append(f"{rel}: {type(exc).__name__}")
                meta, unreadable = None, True
            rid = _text((meta or {}).get("id"))
            named = None if rid or sel.names is None else sel.names.of(f.name)
            if named:
                rid, title = named
                meta = {"type": sel.names.type, "title": title, "named": True}
            elif not rid:
                if not unreadable:
                    res.no_id.append(rel)
                continue
            if rid in by_id:
                dup = next((x for x in res.duplicates if x["id"] == rid), None)
                if dup is None:
                    res.duplicates.append({"id": rid, "kept": by_id[rid]["props"]["file"], "left_out": [rel]})
                else:
                    dup["left_out"].append(rel)
                continue
            props = {str(k): plain(v) for k, v in meta.items()
                     if str(k) not in CORE and str(k) not in sel.links}
            props["file"] = rel
            ntype = _text(meta.get("type"))
            node = {"id": rid, "type": ntype if NAME.match(ntype) else DEFAULT_TYPE,
                    "status": _text(meta.get("status")) or UNKNOWN, "title": _text(meta.get("title")),
                    "props": props}
            by_id[rid] = node
            res.nodes.append(node)
            for key in sel.links:
                links += [(rid, key, t) for t in _ids(meta.get(key))]
            for key in sel.resolve:
                value = _text(meta.get(key))
                if value:
                    scalars.append((rid, key, value))
    pairs: dict[tuple[str, str], str] = {}   # research_graph holds one edge per pair: the first key keeps it

    def edge(src: str, key: str, dst: str) -> None:
        kept = pairs.get((src, dst))
        if kept is None:
            pairs[(src, dst)] = key
            res.edges.append({"from": src, "to": dst, "type": key})
        elif kept != key and not any(c["from"] == src and c["to"] == dst and c["key"] == key for c in res.collapsed):
            res.collapsed.append({"from": src, "to": dst, "key": key, "kept": kept})

    for src, key, dst in links:
        if dst in by_id:
            edge(src, key, dst)
        else:
            res.dropped.append({"from": src, "key": key, "to": dst})
    for key, rtype in sel.resolve.items():
        owners: dict[str, list[str]] = {}
        for n in res.nodes:
            if n["type"] == rtype and _text(n["props"].get(key)):
                owners.setdefault(_text(n["props"][key]), []).append(n["id"])
        for src, k, value in scalars:
            if k != key:
                continue
            got = owners.get(value, [])
            if len(got) == 1 and got[0] != src:
                edge(src, key, got[0])
            elif len(got) > 1:
                res.unresolved.append({"from": src, "key": key, "value": value, "candidates": sorted(got)})
    res.edge_types = sorted({e["type"] for e in res.edges} | set(sel.links) | set(sel.resolve))
    res.commit = _git(root, "rev-parse", "HEAD")
    status = _git(root, "status", "--porcelain", "--", *sel.dirs) if res.commit else None
    res.dirty = None if status is None else bool(status)
    return res


def _dump(data) -> str:
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=120, default_flow_style=False)


def files(res: Result, header: dict) -> dict[str, str]:
    """The store's files (relative path -> text) for ``res``; ``header`` joins import.json (the adapter, the engine,
    when)."""
    types = sorted({n["type"] for n in res.nodes} or {DEFAULT_TYPE})
    statuses = sorted({n["status"] for n in res.nodes} | {UNKNOWN})
    head = (f"# Generated by `brain graph import` ({FORMAT} v {V}) from {res.root.as_posix()}: never edited by hand; "
            "the next import replaces the whole store.\n")
    schema = {"node_types": types, "edge_types": res.edge_types, "statuses": statuses}
    meta = {**header, **res.as_dict()}
    return {
        "schema.yaml": head + _dump(schema),
        "edges.yaml": head + "[]\n",
        f"nodes/{NODES}": head + (_dump(res.nodes) if res.nodes else "[]\n"),
        f"edges/{NODES}": head + (_dump(res.edges) if res.edges else "[]\n"),
        META: json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
    }


def generated(folder: Path) -> bool:
    """True when ``folder`` holds a store this importer wrote (its import.json names this format)."""
    try:
        return json.loads((folder / META).read_text(encoding="utf-8")).get("format") == FORMAT
    except (OSError, ValueError, AttributeError):
        return False


OWN_FILES = {"schema.yaml", "edges.yaml", f"nodes/{NODES}", f"edges/{NODES}", META}


def ours(folder: Path) -> bool:
    """True when ``folder`` is absent, empty, a store this importer wrote, or a cut write of one (only its files)."""
    if not folder.exists():
        return True
    if not folder.is_dir() or folder.is_symlink():
        return False
    if generated(folder):
        return True
    return all(p.relative_to(folder).as_posix() in OWN_FILES for p in folder.rglob("*") if p.is_file())


def siblings(out: Path) -> tuple[Path, Path]:
    return out.with_name(out.name + ".new"), out.with_name(out.name + ".old")


def guard(out: Path, root: Path) -> None:
    """Refuse a target inside the records' root (the source is only read), or a target or one of its two siblings
    (``<out>.new``, ``<out>.old``) that this importer did not write."""
    out, root = Path(out).resolve(), Path(root).resolve()
    if out == root or out.is_relative_to(root):
        raise RecordsError(f"{out}: inside the records' root {root}: the source is only read, never written")
    target_ok = not out.exists() or (out.is_dir() and (generated(out) or not any(out.iterdir())))
    for p, ok in ((out, target_ok), *((s, ours(s)) for s in siblings(out))):   # a cut write: its .new only
        if not ok:
            raise RecordsError(f"{p}: not a store this importer wrote ({META} with format {FORMAT}): never replaced")


def write(res: Result, out: Path, header: dict) -> None:
    """The store into ``out``, whole: written beside it (``<out>.new``), loaded by research_graph, then moved into
    place (the previous store to ``<out>.old``, then removed). A load that fails leaves ``out`` as it was."""
    from research_graph.loader import ValidationError, load_store
    out = Path(out).resolve()
    guard(out, res.root)
    new, old = siblings(out)
    if old.is_dir() and not out.exists() and generated(old):   # a run killed between its two moves: put it back
        os.replace(old, out)
    for stale in (new, old):
        if stale.exists():
            shutil.rmtree(stale)
    for rel, text in files(res, header).items():
        p = new / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
    try:
        load_store(new)
    except ValidationError as exc:
        shutil.rmtree(new, ignore_errors=True)
        raise RecordsError(f"the generated store does not load: {'; '.join(exc.errors[:3])}") from None
    try:
        if out.exists():
            os.replace(out, old)
        os.replace(new, out)
    except OSError:   # a move failed (a file held open, a full disk): the previous store stays or goes back
        if old.exists() and not out.exists():
            os.replace(old, out)
        shutil.rmtree(new, ignore_errors=True)
        raise
    shutil.rmtree(old, ignore_errors=True)
