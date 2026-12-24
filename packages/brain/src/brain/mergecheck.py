"""``brain merge-check``: after a merge of main into a branch, check against a fresh main that the resolution lost
nothing, at zero token (wi-brain-merge-stale-main; the lesson les-brain-merge-stale-main: a resolution made against
a stale local main dropped a just-merged PR's item and journal line, #185 against #194).

It fetches a remote base again (``origin/main``; ``--no-fetch``: as last fetched; a local branch is used as it is),
then compares three sides: the base (main), the branch before the merge (ours: the newest merge's first parent, or
HEAD while a merge is not committed yet) and their merge base, against the result (HEAD, or the working tree with
``--worktree``). What main brought since the merge base must be in the result:

- **behind**: the base is not in the result's history (not in HEAD, nor in MERGE_HEAD while a merge is uncommitted):
  merge it again first;
- **lost**: in the files that only grow (the journals, the decision logs, the graph's curated edge files, the
  CHANGELOGs), each line main added that the result lacks, compared as content (a multiset of lines), so a line the
  merge driver moved (a reordered edge, a CHANGELOG section) is not lost; in a curated node file, each field or prop
  main alone changed on a node whose value the result does not keep;
- **both changed** (wi-brain-merge-check-both-changed): such a field the branch changed too. The resolution had to
  choose, so it is a group of its own, « check it by eye », and fails nothing, here, in ``brain gate`` and in ``brain
  merge-ready`` (:func:`both_changed`, :func:`loses`); ``--json`` lists it with the lost ones, its row marked ``both``.
  What main alone added or changed inside it, a list's entry or a mapping's key, is lost when the result does not hold
  it (its row marked ``mains`` too: :func:`_own`), and so is the field when a side shows nothing of the node (the
  branch removed it, a file that does not parse), or when the merge commit holds the merge base's value again
  (:func:`_neither`);
- **changed after the merge**: a field main alone changed that the merge commit held as main has it, moved on to a new
  value by a later commit of the branch, is in that same group: the merge lost nothing. One that went back to what it
  was before main's change (an old copy written over it) is lost;
- **lost ids**: a node main has that the result lacks, unless the branch removed it on purpose (it was in the merge
  base and is not in ours).

The files are the registered project's stores (``nodes/*.yaml`` and ``edges/*.yaml``, the generated ones left out),
its journals and decision logs (with their fragments' folder: ``notes/journal/`` beside ``notes/journal.md``) and every
``CHANGELOG*.md``, in the base or in the result (a whole file the resolution dropped counts); ``--path`` adds others.
A node or an edge line moved to another file of its store (a store split into one file per node) is followed there:
not lost, main's changes to the node compared where it went (wi-brain-merge-stale-main-3). Exit 1 when the branch is
behind or lost something, 2 on a git error.

**At the push** (wi-brain-merge-stale-main-2: the lesson regressed after brain merge-check shipped, since nothing ran
it): the guard ``merges:stale`` runs :func:`stale` on each branch a ``git push`` sends that carries a merge of the
base. It fetches the base again (bounded), then refuses the push when the resolution lost what it merged (the check
against the base as merged; a field both sides changed excepted, whatever its row is marked), when it lost what a fresh
base holds, or when the base has moved since the merge on a watched file the branch changes too (a resolution made
against a stale main: merge the fresh base again first).
"""

from __future__ import annotations

import re
import time
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Callable

import yaml
from research_graph import fragments

from . import graph, projects
from .inventory import AuditError, _run_git, git

GENERATED = "_generated_"
_ID = re.compile(r"^-\s*\{\s*id:\s*\"?([^\",}\s]+)")


def default_base(repo: Path) -> str:
    """origin's default branch (refs/remotes/origin/HEAD), else origin/main."""
    try:
        ref = git(repo, "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD").strip()
    except AuditError:
        ref = ""
    return ref.removeprefix("refs/remotes/") or "origin/main"


def _files(repo: Path, rev: str) -> set[str]:
    return set(git(repo, "ls-tree", "-r", "-z", "--name-only", rev).split("\0")) - {""} if rev else set()


def watched(repo: Path, project: projects.Project | None, extra: list[str] | None = None,
            revs: tuple[str, ...] = (), blobs: _Blobs | None = None) -> dict[str, str]:
    """Path (repo-relative, posix) -> kind: append (journals, decision logs, edge files, CHANGELOGs) or nodes (a
    store's curated node files), among the index's files and those of ``revs`` (the base: a file the resolution
    dropped)."""
    tracked = set(git(repo, "ls-files", "-z").split("\0")) - {""}
    for rev in revs:
        tracked |= set(blobs.tree(rev)) if blobs else _files(repo, rev)
    out: dict[str, str] = {}
    for store in (project.stores if project else []):
        s = _rel(repo, store)
        if s is not None:
            out.update(_store_files(tracked, s))
    out.update(_log_files(repo, project, tracked))
    out.update({t: "append" for t in tracked if re.fullmatch(r"(?:.*/)?CHANGELOG[^/]*\.md", t)})
    out.update({p.replace("\\", "/"): "append" for p in extra or []})
    return out


def _log_files(repo: Path, project: projects.Project | None, tracked: set[str]) -> dict[str, str]:
    """The journals and decision logs, with the fragments of a log kept one file an entry (research_graph.fragments:
    notes/journal/ beside notes/journal.md): each only grows, and one the resolution dropped is a whole entry lost
    (wi-brain-merge-stale-main-3)."""
    paths = [*project.journals, *project.decision_logs] if project else []
    logs = [r for r in (_rel(repo, p) for p in paths) if r]
    folders = tuple(f"{fragments.folder(r).as_posix()}/" for r in logs if r.endswith(".md"))
    return {t: "append" for t in tracked if t in logs or (folders and t.endswith(".md") and t.startswith(folders))}


def _rel(repo: Path, p: Path) -> str | None:
    try:
        return p.resolve().relative_to(repo.resolve()).as_posix()
    except ValueError:
        return None


def _store_files(tracked: set[str], s: str) -> dict[str, str]:
    """A store's curated files: its nodes (kind nodes) and edges (append), the generated ones left out."""
    out = {}
    for t in tracked:
        if not t.endswith(".yaml") or t.rsplit("/", 1)[-1].startswith(GENERATED):
            continue
        if t.startswith(f"{s}/nodes/"):
            out[t] = "nodes"
        elif t.startswith(f"{s}/edges/") or t == f"{s}/edges.yaml":
            out[t] = "append"
    return out


def _rev(repo: Path, ref: str) -> str:
    return git(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", allow=(0, 1)).strip()


def _contains(repo: Path, ancestor: str, rev: str) -> bool:
    return bool(rev) and git(repo, "merge-base", ancestor, rev, allow=(0, 1)).strip() == ancestor


MERGES_READ = 50   # the merges of a branch's first-parent chain the checks walk, newest first


def _brought_by(repo: Path, base_sha: str, head: str) -> tuple[str, str]:
    """(the newest merge on ``head``'s first-parent chain that brought ``base_sha`` in, its first parent, which lacks
    it), else ('', ''). The walk stops at that merge: one git call for the chain (--parents names each merge's
    first parent) and one per merge read, not two per merge of the branch (each of them was read, and a branch that
    merged main often ran the push guard past its deadline, wi-brain-push-guard-merge-timeout)."""
    for row in git(repo, "rev-list", "--first-parent", "--merges", "--parents", "-n", str(MERGES_READ), head,
                   f"^{base_sha}").splitlines():
        shas = row.split()
        if len(shas) > 1 and not _contains(repo, base_sha, shas[1]):
            return shas[0], shas[1]
    return "", ""


def sides(repo: Path, base_sha: str, worktree: bool, head: str = "HEAD") -> dict[str, str]:
    """{"ours": the branch before the merge, "mb": its merge base with the base, "merge": MERGE_HEAD or '',
    "commit": the merge commit or ''}: while a merge is uncommitted, ours is HEAD; else the newest merge commit since
    the base's history (its first parent), else ``head`` (no merge: nothing of main to lose)."""
    merge = _rev(repo, "MERGE_HEAD") if worktree else ""
    commit, before = _brought_by(repo, base_sha, head) if not merge else ("", "")
    ours_sha = _rev(repo, before or head)
    mb = git(repo, "merge-base", ours_sha, base_sha, allow=(0, 1)).strip()
    return {"ours": ours_sha, "mb": mb, "merge": merge, "commit": commit}


def _load(text: str):
    """The data of a YAML text; yaml.YAMLError when it is no YAML. A date that does not exist is its text; a tag that
    does not hold (``!!int x``) is an AuditError: never a file read as holding nothing."""
    try:
        return graph.load_yaml(text, bad_dates_as_text=True)
    except yaml.YAMLError:
        raise
    except graph.unreadable() as exc:
        raise AuditError(f"a file of the graph does not load ({type(exc).__name__}: {exc}): fix it, then check "
                         "again") from exc


def _nodes(text: str) -> dict[str, dict]:
    """id -> the node's fields flattened (status, title, props.<k>...), from a node file's text."""
    try:
        data = _load(text) if text else []
    except yaml.YAMLError:
        return {m.group(1): {} for m in (_ID.match(ln) for ln in text.splitlines()) if m}
    return _flatten(data)


def _flatten(data) -> dict[str, dict]:
    """id -> its fields, the props one level down (a props that is no mapping is one field, whole)."""
    out = {}
    for n in data if isinstance(data, list) else []:
        if isinstance(n, dict) and n.get("id"):
            flat = {k: _plain(v) for k, v in n.items() if k not in ("id", "props")}
            props = n.get("props") or {}
            flat.update({f"props.{k}": _plain(v) for k, v in props.items()} if isinstance(props, dict)
                        else {"props": _plain(props)})
            out[str(n["id"])] = flat
    return out


def _plain(v):
    """A value with each date as the text the engine writes for it (graph.fmt): the merge driver writes a date without
    quotes again with them, the same value."""
    if isinstance(v, date):   # a datetime is one
        return str(v)
    if isinstance(v, list):
        return [_plain(x) for x in v]
    return {_plain(k): _plain(x) for k, x in v.items()} if isinstance(v, dict) else v


# --- a node file read node by node (wi-brain-push-guard-merge-timeout) --------------------------------------------
# A store's node file is one YAML list, a node per item, its id on the item's first line. Parsed whole, a personal
# brain's work.yaml (2.5 MB) cost 0.3 s a time on a quiet Linux machine, four to six times a check and twice a push:
# the push guard ran past its deadline on a loaded Windows machine. Cut into its items, only the nodes main changed are parsed;
# a file of any other shape is parsed whole, as before.

_ITEM = re.compile(r"^-(?:[ \t]|$)")   # a top-level item starts at column 0
# an item's id, read only when it is a plain word followed by what ends it there (a comma or the brace in the flow
# style, the line's end or a comment in the block style): « wi-x y » or a quoted id is not read, the file read whole
# (review of wi-brain-push-guard-merge-timeout: a regex cut « wi-x y » to « wi-x » and missed its loss)
_WORD = r"([A-Za-z](?:[\w.:/-]*[\w./-])?)"   # never ending on a colon (a mapping's)
_FLOW_ID = re.compile(rf"^-[ \t]*\{{[ \t]*id:[ \t]+{_WORD}[ \t]*[,}}]")
_BLOCK_ID = re.compile(rf"^-[ \t]+id:[ \t]+{_WORD}(?:[ \t]+#.*)?[ \t]*$")
# the line after a block id that is not the item's next key nor a comment: the id's plain scalar may go on there
_CONTINUED = re.compile(r"^[ \t]+(?![ \t]|[\w.-]+:(?:[ \t]|$)|#|$)")
_YAML_WORDS = {"y", "n", "yes", "no", "on", "off", "true", "false", "null"}   # a plain word YAML reads otherwise
_REFERENCE = re.compile(r"(?:^|[\s:,\[{])[&*!][\w-]")   # an anchor, an alias or a tag: a node may read another's


class _Whole(Exception):
    """A node file that the item by item reading cannot take: it is read whole."""


def _blocks(text: str) -> dict[str, str] | None:
    """id -> the text of its item, for a node file of one top-level list whose items each name their id on their
    first line (``- {id: x, ...}`` or ``- id: x``); None for any other shape: something at column 0 that is neither an
    item nor a comment, an item whose id is not on its first line or is not a plain word, an id twice, an anchor, an
    alias or a tag anywhere (a node could read another's value)."""
    if not text:
        return {}
    if _REFERENCE.search(text):
        return None
    items: list[list[str]] = []
    for line in text.splitlines():
        if _ITEM.match(line):
            items.append([line])
        elif items:
            items[-1].append(line)
        elif line.strip() and not line.lstrip().startswith("#"):
            return None   # a preamble that is not a comment: not a plain list of nodes
    if any(_BLOCK_ID.match(item[0]) and len(item) > 1 and _CONTINUED.match(item[1]) for item in items):
        return None   # a block id continued on the next line (« wi-x » then « y »: YAML reads « wi-x y »)
    out = {_item_id(item[0]): "\n".join(item) for item in items}
    return out if len(out) == len(items) and "" not in out else None   # an id twice, or one not plain


def _item_id(line: str) -> str:
    """The id an item's first line names, when YAML reads it back as the same plain word; else ''."""
    m = _FLOW_ID.match(line) or _BLOCK_ID.match(line)
    nid = m.group(1) if m else ""
    return nid if nid.lower() not in _YAML_WORDS else ""


def _block_fields(blocks: dict[str, str], nid: str) -> dict:
    """The fields of the node ``nid`` parsed from its item alone ({} when the file has none); _Whole when the item
    does not parse alone into that one node."""
    text = blocks.get(nid)
    if text is None:
        return {}
    try:
        got = _flatten(_load(text + "\n"))   # an item's last line ends: a block scalar's value
    except yaml.YAMLError as exc:
        raise _Whole from exc
    if list(got) != [nid]:
        raise _Whole
    return got[nid]


def _lost_by_items(base: str, mb: str, ours: str, result: str) -> tuple[list[tuple[str, str, object]], list[str]]:
    """lost_nodes read item by item: a node whose item main did not change (base's text is the merge base's), or that
    the result keeps as main has it (the same text), is not parsed. _Whole when a file is not of that shape."""
    b, m, o, r = (_blocks(t) for t in (base, mb, ours, result))
    if b is None or m is None or o is None or r is None:
        raise _Whole
    changed, gone = [], []
    for nid, text in b.items():
        if nid not in r:
            if nid not in m or nid in o:
                gone.append(nid)
            continue
        if text == m.get(nid) or text == r[nid]:
            continue
        fields, old, res = _block_fields(b, nid), _block_fields(m, nid), _block_fields(r, nid)
        changed += [(nid, k, v) for k, v in fields.items() if old.get(k) != v and res.get(k) != v]
    return changed, sorted(gone)


def _fields(text: str, ids: list[str]) -> dict[str, dict]:
    """id -> the fields of each node of ``ids`` in a node file's text ({} for one it lacks), only their items parsed
    when the file allows it."""
    blocks = _blocks(text)
    if blocks is not None:
        try:
            return {nid: _block_fields(blocks, nid) for nid in ids}
        except _Whole:
            pass
    whole = _nodes(text)
    return {nid: whole.get(nid, {}) for nid in ids}


def lost_lines(base: str, mb: str, result: str) -> list[tuple[int, str]]:
    """(base line number, text) of each line main added since the merge base (base's lines less the merge base's,
    as a multiset) that the result lacks."""
    want = Counter(base.splitlines()) - Counter(mb.splitlines())
    missing = want - Counter(result.splitlines())
    out = []
    for n, line in enumerate(base.splitlines(), 1):
        if missing[line] > 0:
            missing[line] -= 1
            out.append((n, line))
    return out


def lost_nodes(base: str, mb: str, ours: str, result: str) -> tuple[list[tuple[str, str, object]], list[str]]:
    """(id, field, main's value) of each field main changed on a node that the result does not keep, and the ids of
    the nodes main has that the result lacks, unless the branch removed them (in the merge base, not in ours). Read
    item by item when the files allow it (_lost_by_items: only the nodes main changed are parsed), else whole."""
    try:
        return _lost_by_items(base, mb, ours, result)
    except _Whole:
        pass
    b, m, o, r = _nodes(base), _nodes(mb), _nodes(ours), _nodes(result)
    changed, gone = [], []
    for nid, fields in b.items():
        if nid not in r:
            if nid not in m or nid in o:
                gone.append(nid)
            continue
        old = m.get(nid, {})
        changed += [(nid, k, v) for k, v in fields.items() if old.get(k) != v and r[nid].get(k) != v]
    return changed, sorted(gone)


def check(repo: Path, project: projects.Project | None = None, base: str = "", fetch: bool = True,
          worktree: bool = False, extra: list[str] | None = None, head: str = "HEAD",
          blobs: _Blobs | None = None) -> dict:
    """The check of ``head`` (a commit of the repo, HEAD by default: brain merge-ready passes a PR's head) against a
    fresh ``base``; ``blobs``: what an earlier check of the same push read."""
    base = base or default_base(repo)
    remotes = set(git(repo, "remote").split())
    if fetch and base.split("/", 1)[0] in remotes and "/" in base:
        git(repo, "fetch", "--quiet", base.split("/", 1)[0])
    base_sha = git(repo, "rev-parse", "--verify", f"{base}^{{commit}}").strip()
    s = sides(repo, base_sha, worktree, head)
    behind = not (_contains(repo, base_sha, _rev(repo, head)) or _contains(repo, base_sha, s["merge"]))
    blobs = blobs or _Blobs(repo)
    files = watched(repo, project, extra, revs=(base_sha, head), blobs=blobs)
    out = {"base": base, "base_sha": base_sha, "behind": behind, "files": len(files), "lost": [], "lost_ids": [],
           "merge_base": s["mb"]}
    if behind or not files or not s["mb"]:
        return out
    by_main = _changed(repo, s["mb"], base_sha)   # one call: only the files main changed are read, in one batch
    moved = sorted(p for p in files if p in by_main)
    sides_ = _Sides(repo, {"base": base_sha, "mb": s["mb"], "ours": s["ours"], "result": "" if worktree else head},
                    blobs, _merged_apart(repo, s["commit"], worktree, head))
    sides_.load(moved)
    for path in moved:
        lost, gone = _check_file(sides_, path, files[path])
        out["lost"] += lost
        out["lost_ids"] += gone
    return out


def _merged_apart(repo: Path, commit: str, worktree: bool, head: str) -> str:
    """The merge commit when the result is not it, a side of its own: a later commit of the branch, or the working tree
    is the result; else ''."""
    return commit if worktree or commit != _rev(repo, head) else ""


def _check_file(sides_: _Sides, path: str, kind: str) -> tuple[list[dict], list[dict]]:
    """(the lost lines, edges or fields, the lost ids) of one watched file main changed."""
    if kind == "nodes":
        return _check_nodes(sides_, path)
    if path.endswith(".yaml") and _store_of(path):
        return _check_edges(sides_, path), []
    texts = (sides_.text(side, path) for side in ("base", "mb", "result"))
    return [{"path": path, "line": n, "text": t} for n, t in lost_lines(*texts)], []


# --- a node or an edge moved to another file of its store (wi-brain-merge-stale-main-3) ----------------------------
# A store split into one file per node (nodes/work.yaml -> nodes/<id>.yaml, edges/<id>.yaml), by the branch or by main,
# moves every node and edge. Compared file by file, a moved node read as lost, or its changed fields were never
# compared. So before a node file is compared, the merge base's, the branch's and the result's text of that file are
# completed with each node of main's that the side holds in another file of the store: the comparison then is the one
# of an unsplit store. An edge is compared whole (its item, then its parsed fields), against every edge file of the
# store. Blobs are read in batches, and a side's whole store only when a node or an edge is not where main has it.

def _ids(text: str) -> set[str]:
    blocks = _blocks(text)
    return set(blocks) if blocks is not None else set(_nodes(text))


def _store_of(path: str) -> str:
    """The store folder of a store's node or edge file (``notes/graph/nodes/x.yaml`` -> ``notes/graph``), else ''."""
    for part in ("/nodes/", "/edges/"):
        if part in f"/{path}":
            return f"/{path}".rsplit(part, 1)[0].lstrip("/")
    return path.rsplit("/", 1)[0] if path.endswith("/edges.yaml") else ""


def _units(text: str) -> list[tuple[int, str]]:
    """(line number, text) of each item of an edge file, whole (a block or a folded flow edge is one unit), and of
    each other line (a comment); blank lines are none."""
    out: list[tuple[int, list[str]]] = []
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        if line[0] in " \t" and out and out[-1][1][0].startswith("-"):
            out[-1][1].append(line.rstrip())
        else:
            out.append((n, [line.rstrip()]))
    return [(n, "\n".join(lines)) for n, lines in out]


def _edge(unit: str) -> dict | None:
    """The edge an item holds, None for a comment or an item that is not one edge."""
    try:
        data = _load(unit) if unit.startswith("-") else None
    except yaml.YAMLError:
        return None
    edge = data[0] if isinstance(data, list) and len(data) == 1 else None
    return edge if isinstance(edge, dict) and edge.get("from") and edge.get("to") else None


def _holds(units: set[str], unit: str) -> bool:
    """Whether ``units`` hold ``unit``: the same text, or the same edge written otherwise; an edge that may carry a
    comment (« # ») by its text only, as parsing drops the comment."""
    if unit in units:
        return True
    edge = _edge(unit) if " #" not in unit else None
    if edge is None:
        return False
    ends = (str(edge["from"]), str(edge["to"]))
    return any(_edge(u) == edge for u in units if all(e in u for e in ends))


def _has_version(units: set[str], unit: str) -> bool:
    """Whether ``units`` hold a version of the edge of ``unit``, its props and its style aside (its ends and its type
    name it); a comment, its text."""
    edge = _edge(unit)
    if edge is None:
        return unit in units
    ends = (str(edge["from"]), str(edge["to"]))
    found = (_edge(u) for u in units if all(e in u for e in ends))
    return any(e is not None and all(e.get(k) == edge.get(k) for k in ("from", "to", "type")) for e in found)


class _Blobs:
    """The repo's blobs as text, read in batches (one git cat-file --batch for all those asked at once), each once, and
    the commits' file lists."""

    def __init__(self, repo: Path):
        self.repo = repo
        self.texts: dict[str, str] = {}
        self._known: dict[str, set[str]] = {}
        self._trees: dict[str, dict[str, str]] = {}

    def tree(self, rev: str) -> dict[str, str]:
        """path -> blob id of a commit's files, listed once."""
        if rev not in self._trees:
            rows = (row.partition("\t") for row in git(self.repo, "ls-tree", "-r", "-z", rev).split("\0"))
            self._trees[rev] = {name: meta.split()[2] for meta, _, name in rows if meta.split()[1:2] == ["blob"]}
        return self._trees[rev]

    def read(self, shas) -> None:
        want = sorted({s for s in shas if s} - set(self.texts))
        if not want:
            return
        code, raw, err = _run_git(self.repo, ["cat-file", "--batch"], ("\n".join(want) + "\n").encode())
        if code:
            raise AuditError(f"git cat-file --batch in {self.repo} failed: {err.decode('utf-8', 'replace')[-300:]}")
        pos = 0
        for sha in want:
            end = raw.index(b"\n", pos)
            head = raw[pos:end].split()
            if len(head) != 3:
                raise AuditError(f"git cat-file in {self.repo}: {raw[pos:end].decode('utf-8', 'replace')}")
            size = int(head[2])
            self.texts[sha] = raw[end + 1:end + 1 + size].decode("utf-8", "replace")
            pos = end + size + 2

    def ids(self, sha: str) -> set[str]:
        if sha not in self._known:
            self._known[sha] = _ids(self.texts[sha])
        return self._known[sha]


class _Sides:
    """The files of each side of a check (base, mb, ours, result), a commit or the working tree (''); ``merged``: the
    merge commit when the result is not it, a side read only for a field the result does not keep."""

    def __init__(self, repo: Path, revs: dict[str, str], blobs: _Blobs, merged: str = ""):
        self.repo, self.revs, self.blobs, self.merged = repo, {**revs, "merged": merged}, blobs, merged
        self._homes: dict[tuple[str, str], dict[str, list[str]]] = {}
        self._edges: dict[tuple[str, str], set[str]] = {}

    def tree(self, side: str) -> dict[str, str]:
        """path -> blob id of a commit's files."""
        return self.blobs.tree(self.revs[side])

    def load(self, paths: list[str]) -> None:
        """``paths`` on every side that is a commit, in one batch (``merged`` is read when it is asked)."""
        self.blobs.read(self.tree(side).get(p, "") for side, rev in self.revs.items() if rev and side != "merged"
                        for p in paths)

    def text(self, side: str, path: str) -> str:
        if not self.revs[side]:
            f = self.repo / path
            return f.read_text(encoding="utf-8", errors="replace") if f.is_file() else ""
        sha = self.tree(side).get(path, "")
        self.blobs.read([sha])
        return self.blobs.texts.get(sha, "")

    def store_files(self, side: str, store: str, kind: str) -> list[str]:
        """The curated files of the store's ``kind`` folder (nodes, edges with edges.yaml) on a side, read."""
        if self.revs[side]:
            names = list(self.tree(side))
        else:
            names = [f.relative_to(self.repo).as_posix() for f in (self.repo / store / kind).rglob("*.yaml")]
            names += [f"{store}/{kind}.yaml"]
        found = sorted(p for p, k in _store_files(set(names), store).items()
                       if k == {"nodes": "nodes", "edges": "append"}[kind])
        if self.revs[side]:
            self.blobs.read(self.tree(side)[p] for p in found)
        return found

    def home(self, side: str, store: str, nid: str, skip: str) -> str:
        """The node file of the store, other than ``skip``, that holds the node on a side, ''."""
        key = (side, store)
        if key not in self._homes:
            homes: dict[str, list[str]] = {}
            for path in self.store_files(side, store, "nodes"):
                ids = self.blobs.ids(self.tree(side)[path]) if self.revs[side] else _ids(self.text(side, path))
                for i in ids:
                    homes.setdefault(i, []).append(path)
            self._homes[key] = homes
        return next((p for p in self._homes[key].get(nid, []) if p != skip), "")

    def complete(self, side: str, path: str, ids: set[str]) -> tuple[str, dict[str, str]]:
        """(the side's text of the node file ``path`` with each node of ``ids`` it lacks there and holds in another
        file of the store, where each of these is)."""
        text = self.text(side, path)
        there = _ids(text)
        homes = {nid: self.home(side, _store_of(path), nid, path) for nid in sorted(ids - there)}
        homes = {nid: p for nid, p in homes.items() if p}
        by_file: dict[str, list[str]] = {}
        for nid, p in homes.items():
            by_file.setdefault(p, []).append(nid)
        items = [item for p, nids in by_file.items() for item in _items(self.text(side, p), nids)]
        if not items:
            return text, homes
        # its own items first, dumped again when the file is of another shape (a flow list: nothing can follow it); the
        # final newline is part of a block scalar's value
        own = [text.rstrip("\n")] if there and _blocks(text) is not None else _items(text, sorted(there))
        return "\n".join([*own, *items]) + "\n", homes

    def edges(self, side: str, store: str) -> set[str]:
        """The units of every edge file of the store on a side."""
        key = (side, store)
        if key not in self._edges:
            self._edges[key] = {u for p in self.store_files(side, store, "edges") for _, u in _units(self.text(side, p))}
        return self._edges[key]


def _items(text: str, ids: list[str]) -> list[str]:
    """The items of ``ids`` in a node file's text: as written when the file is read item by item, else dumped again."""
    blocks = _blocks(text)
    if blocks is not None:
        return [blocks[nid] for nid in ids]
    try:
        data = _load(text)
    except yaml.YAMLError:
        return []   # not read: the node stays lost, said
    nodes = {str(n["id"]): n for n in data if isinstance(n, dict) and n.get("id")} if isinstance(data, list) else {}
    return [yaml.safe_dump([nodes[nid]], allow_unicode=True, sort_keys=False).rstrip("\n") for nid in ids if nid in nodes]


def _check_nodes(sides_: _Sides, path: str) -> tuple[list[dict], list[dict]]:
    """A node file's lost fields and ids, each side's text completed with the nodes it holds elsewhere; a node the
    result keeps in place as main has it needs nothing."""
    base = sides_.text("base", path)
    ours_b, kept = _blocks(base), _blocks(sides_.text("result", path))
    ids = _ids(base) if ours_b is None or kept is None else {n for n, item in ours_b.items() if kept.get(n) != item}
    mb, ours, result = (sides_.complete(side, path, ids) for side in ("mb", "ours", "result"))
    merged = (lambda: sides_.complete("merged", path, ids)[0]) if sides_.merged else None
    lost, gone = _node_losses(path, [base, mb[0]], ours[0], result[0], merged)
    for x in lost:
        where = result[1].get(x["text"].split(" ", 1)[0])
        x["text"] += f" (moved to {where})" if where else ""
    return lost, gone


def _check_edges(sides_: _Sides, path: str) -> list[dict]:
    """The edges (and comments) of main's, in an edge file it changed, that the result lost, whatever file of the store
    holds them: one main brought or changed that the result does not hold as main has it; one main only moved (the
    merge base's store held it) that the result holds no version of though the branch did (else the branch removed it
    on purpose; a version the branch changed is its own work)."""
    before = {u for _, u in _units(sides_.text("mb", path))}
    kept = {u for _, u in _units(sides_.text("result", path))}
    left = [(n, u) for n, u in _units(sides_.text("base", path)) if u not in before and u not in kept]
    if not left:
        return []
    mb, ours, result = (sides_.edges(side, _store_of(path)) for side in ("mb", "ours", "result"))
    return [{"path": path, "line": n, "text": " ".join(u.split())} for n, u in left if not _holds(result, u)
            and (not _holds(mb, u) or (_has_version(ours, u) and not _has_version(result, u)))]


def _node_losses(path: str, texts: list[str], ours: str, result: str,
                 merged: Callable[[], str] | None = None) -> tuple[list[dict], list[dict]]:
    """A node file's lost fields and lost ids. ``both``: the branch changed the field too (before the merge, or after
    it: :func:`_moved_on`), a « check it by eye »; ``mains`` beside it: main alone changed what the row says, a side
    shows nothing of the node, or the merge kept neither side's value, so it is lost. ``merged``: the text of the merge
    commit, when the result is a later state (None: the result is the merge)."""
    changed, gone = lost_nodes(*texts, ours, result)
    ids = list(dict.fromkeys(nid for nid, _, _ in changed))   # nothing changed: nothing parsed again
    if not ids:
        return [], [{"path": path, "id": nid} for nid in gone]
    o, m, r = [_fields(t, ids) for t in (ours, texts[1], result)]
    at = _fields(merged(), ids) if merged else r
    lost = []
    for nid, k, v in changed:
        was, branch, now, then = (side[nid].get(k) for side in (m, o, r, at))
        row = {"path": path, "line": 0, "text": f"{nid} {k}: {v}", "both": branch != was}
        lost.append(row)
        if not row["both"]:
            row["both"] = bool(r[nid]) and _moved_on(was, v, then, now)
            continue
        # a side that shows nothing of the node (removed, a file that does not parse): no choice of the branch's is read
        read = all((o[nid], r[nid], m[nid] or nid not in _ids(texts[1])))
        own, why = _lost_in(was, branch, v, then, now, bool(at[nid])) if read else ([v], UNREAD)
        if own:
            row.update(text=f"{nid} {k}: {'; '.join(str(x) for x in own)}{why}", mains=True)
    return lost, [{"path": path, "id": nid} for nid in gone]


ALONE = " (main alone, in a field both sides changed)"
UNREAD = " (the node cannot be read on one side)"
NEITHER = " (both sides changed it, the merge holds the merge base's value again)"


def _lost_in(was, branch, mains, then, now, read: bool) -> tuple[list, str]:
    """(what is lost of a field both sides changed, why): what main alone added in it, else main's value when the merge
    commit (``read``: it shows the node) kept neither side's; ([], '') for a choice, to check by eye."""
    own = _own(was, branch, mains, now, then)
    if own:
        return own, ALONE   # what a later commit wrote joins nothing: _own reads the merge commit too
    return ([mains], NEITHER) if read and _neither(was, then, now) else ([], "")


def _moved_on(was, mains, then, now) -> bool:
    """Whether a commit after the merge moved on a field main alone changed: the merge commit held main's value, and
    the result holds a new one, not the merge base's again (an old copy written over main's work reads so). Of a list
    or a mapping, the result must hold each of main's entries or keys as main has it, and none that main took out."""
    return then == mains and now not in (mains, was) and _keeps(was, mains, now)


def _keeps(was, mains, now) -> bool:
    """Whether a new value holds main's list or mapping whole, and nothing main took out of it; a text, part by part
    (:func:`_keeps_text`); any other value, yes."""
    if isinstance(mains, list):
        return isinstance(now, list) and all(x in now for x in mains) \
            and not any(x in now for x in _entries(was) if x not in mains)
    if isinstance(mains, dict):
        return isinstance(now, dict) and all(k in now and now[k] == v for k, v in mains.items()) \
            and not (isinstance(was, dict) and any(k in now for k in was if k not in mains))
    return not isinstance(mains, str) or _keeps_text(was, mains, now)


def _keeps_text(was, mains: str, now) -> bool:
    """:func:`_keeps` for a text, whose parts « ; » separates (« q1; q2 », as brain decision apply writes answers): the
    new value names each part main added, none main took out of several is back. A text main wrote where there was none
    or a list, or around the old one, is main's too; one single value for another was moved on."""
    had = _parts(was)
    if len(had) > 1 and any(_names(now, x) for x in had if not _names(mains, x)):
        return False
    parts = _parts(mains)
    single = len(had) == len(parts) == 1 and not isinstance(was, list) and not _names(mains, was)
    return single or _names(now, mains) or all(_names(now, x) for x in parts if not _names(was, x))


def _parts(value) -> list:
    """The parts of a text that « ; » separates; a list's entries."""
    return [x.strip(" ,") for x in value.split(";") if x.strip(" ,")] if isinstance(value, str) else _entries(value)


def _neither(was, then, now) -> bool:
    """Whether the merge commit holds the merge base's value again in a field both sides changed, no side's work kept.
    A value a later commit moved was chosen there; a third value may join the two sides' (one count on each side,
    added up): by eye."""
    return now == then == was


def _own(was, branch, mains, kept, then=None) -> list:
    """What main alone added or changed inside a value both sides changed, and the result does not hold: a list's
    entries (:func:`_own_entries`), a mapping's keys, read key by key. [] for any other value, or a mapping (or a list)
    the branch wrote as another type (as a mapping): it was chosen whole. ``then``: the merge commit's value."""
    if isinstance(mains, list) and not isinstance(branch, dict):
        return _own_entries(was, branch, mains, kept, then)
    if not isinstance(mains, dict) or not isinstance(branch, (dict, type(None))):
        return []
    was, branch, kept, then = (side if isinstance(side, dict) else {} for side in (was, branch, kept, then))
    out = []
    for k, v in mains.items():
        if v != was.get(k) and v != kept.get(k):
            own = [v] if branch.get(k) == was.get(k) else _own(was.get(k), branch.get(k), v, kept.get(k), then.get(k))
            out += [f"{k}: {x}" for x in own]
    return out


def _own_entries(was, branch, mains: list, kept, then) -> list:
    """The entries of main's list that neither the merge base, nor the branch, nor the result holds. A text beside a
    list (the form brain item set writes) holds itself and each entry it names. An entry both sides reworded may be
    joined in one the merge commit wrote (``then``), which the result still holds: when main's missing entries are no
    more than the base's that both dropped, than the branch's wordings that are gone too and than those of no side,
    none is lost, the field stays to check by eye."""
    missing = [x for x in mains if not any(_names(side, x) for side in (was, branch, kept))]
    dropped = [x for x in _entries(was) if x not in mains and not _names(branch, x)]
    reworded = [x for x in _entries(branch) if not _names(was, x) and not _names(kept, x)]
    joined = [x for x in _entries(kept) if x in _entries(then) and not any(_names(s, x) for s in (was, branch, mains))]
    return [] if len(missing) <= min(len(dropped), len(reworded), len(joined)) else missing


def _entries(value) -> list:
    return value if isinstance(value, list) else [] if value is None else [value]


def _names(value, entry) -> bool:
    """Whether a field's value holds an entry: in its list, or in its text, whole words."""
    if entry in _entries(value):
        return True
    return isinstance(value, str) and isinstance(entry, str) and bool(entry.strip()) \
        and bool(re.search(rf"(?<![\w-]){re.escape(entry.strip())}(?![\w-]|\.\w)", value))


FETCH_TIMEOUT = 20   # seconds the push guard gives git fetch at most; past it, not refreshed: refused (stale)
FETCH_STEP = "merges:fetch"   # the fetch's own step of the push guard's exec event (brain perf --categories)


def merged_base(repo: Path, base_sha: str, head: str, pushed: str = "") -> tuple[str, str]:
    """(the merge, the commit of the base it brought in) for the newest merge on ``head``'s first-parent chain whose
    second parent is an ancestor of the base (a merge of main, or of a branch since merged into it), not yet in
    ``pushed`` (the remote branch the push updates: a merge already there was checked when it went); ('', '')
    otherwise. Each merge's second parent comes with the chain (--parents): one git call per merge read, not two."""
    for row in git(repo, "rev-list", "--first-parent", "--merges", "--parents", "-n", str(MERGES_READ), head,
                   f"^{base_sha}", *([f"^{pushed}"] if pushed else [])).splitlines():
        shas = row.split()
        p2 = shas[2] if len(shas) > 2 else ""
        if p2 and _contains(repo, p2, base_sha):
            return shas[0], p2
    return "", ""


def _fetch(repo: Path, base: str, timeout: float = FETCH_TIMEOUT) -> str:
    """Fetch the remote base (``origin/main``) within ``timeout`` seconds (FETCH_TIMEOUT; the push guard gives the
    time its deadline leaves); '' when done or not a remote ref, else why not."""
    remote, _, branch = base.partition("/")
    if not branch or remote not in set(git(repo, "remote").split()):
        return ""
    from .inventory import _run_git
    try:
        code, _, err = _run_git(repo, ["fetch", "--quiet", remote,
                                       f"+refs/heads/{branch}:refs/remotes/{remote}/{branch}"], timeout=timeout)
    except AuditError as exc:   # a timeout, git missing
        return str(exc)
    return "" if code == 0 else (err.decode("utf-8", "replace").strip().splitlines() or [f"exit {code}"])[-1]


FRESH_S = 60   # a fetch the push guard cannot run is not needed when this checkout fetched that recently (_fresh)


def _fresh(repo: Path, base: str) -> bool:
    """Whether this checkout ran ``git fetch <remote> <branch>`` for ``base`` (origin/main) less than FRESH_S seconds
    ago: its FETCH_HEAD (one per worktree) was written between FRESH_SKEW_S in the future and FRESH_S in the past, and
    holds that one ref and nothing else but tags: one for-merge line, the branch from the remote's URL (as git writes
    it, _fetch_head_url) at the commit the remote-tracking ref holds. An appended file, a fetch of several refs, a
    future time beyond the skew, anything unreadable: not fresh (review of wi-brain-push-guard-merge-timeout, round 2:
    each was a false ok)."""
    remote, _, branch = base.partition("/")
    if not branch or remote not in set(git(repo, "remote").split()):
        return False
    url = _fetch_head_url(git(repo, "remote", "get-url", remote, allow=(0, 2)).strip())
    name = git(repo, "rev-parse", "--git-path", "FETCH_HEAD").strip()
    path = Path(name) if Path(name).is_absolute() else repo / name
    try:
        age = time.time() - path.stat().st_mtime
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return False
    refs = [ln.split("\t") for ln in lines if ln.strip() and "\tnot-for-merge\ttag '" not in ln]
    sha = _rev(repo, base)
    return (bool(url and sha) and -FRESH_SKEW_S <= age <= FRESH_S and len(refs) == 1 and len(refs[0]) == 3
            and refs[0] == [sha, "", f"branch '{branch}' of {url}"])


FRESH_SKEW_S = 2   # a FETCH_HEAD this far in the future still counts (two clocks' skew); further, never fresh


def _fetch_head_url(url: str) -> str:
    """A remote's URL as git fetch writes it in FETCH_HEAD (transport_anonymize_url, then its display): the userinfo
    taken out (an https URL's user and token before ``@``: ``https://host/p``; ``ssh://git@host/p`` -> ``ssh://host/p``,
    ``git@host:p`` -> ``host:p``), then trailing slashes and one ``.git``. A local path stays as it is."""
    at, sep = url.find("@"), url.find("://")
    if at > 0 and sep < 0 and ":" in url[at + 1:] and "/" not in url[:at]:   # scp-like user@host:path
        url = url[at + 1:]
    elif at > 0 and 0 < sep < at and "/" not in url[sep + 3:at]:   # the userinfo of scheme://user@host/path
        url = url[:sep + 3] + url[at + 1:]
    url = url.rstrip("/")
    return url[:-4] if url.endswith(".git") and len(url) > 4 else url


def _fetch_base(repo: Path, base: str, timeout: float) -> str:
    """The base fetched again within ``timeout`` seconds (none: no fetch); '' when it is fresh, else why not (stale
    refuses then). A fetch that could not run or failed still counts as fresh when this checkout fetched the base
    moments ago (_fresh): the way out of the refusal, « fetch in a call of its own, then push again ». Never instead of
    a fetch that can run: a PR lands in seconds. Its time is the exec event's step FETCH_STEP."""
    from . import selftime
    t0 = time.perf_counter()
    try:
        if timeout > 0:
            err = _fetch(repo, base, timeout)
            if not err:
                return ""
            why = f"git fetch failed: {err}"
        else:
            why = "no git fetch: the push guard's deadline left no time for it"
        return "" if _fresh(repo, base) else why
    finally:
        selftime.step(FETCH_STEP, time.perf_counter() - t0)


def _changed(repo: Path, a: str, b: str) -> set[str]:
    return set(git(repo, "diff", "--name-only", "--no-renames", "-z", a, b).split("\0")) - {""}


def _lost(r: dict) -> list[str]:
    """What a check lost that the push guard refuses: a node id, a line of an append-only file, a node field only
    main changed. A field both sides changed stays brain merge-check's, one marked ``mains`` included: merge-check and
    merge-ready fail on that, the guard refuses no push it let through."""
    return [x["id"] for x in r["lost_ids"]] + [f"{x['path']}: {str(x['text'])[:60]}" for x in r["lost"]
                                               if x["line"] or not x.get("both")]


def stale(repo: Path, head: str, project: projects.Project | None = None, base: str = "",
          fetch: bool = True, pushed: str = "", fetched: list | None = None,
          fetch_timeout: float = FETCH_TIMEOUT) -> str:
    """Why a push of ``head`` would carry a merge resolution made against a stale base, or '' (no merge of the base
    on the branch that ``pushed``, the remote branch, lacks; or nothing lost or moved under it). In order: the
    resolution lost a line or a node of what it merged; it lost one of a fresh base (when not behind); the base has
    moved since the merge on a watched file the merge itself resolved (changed against both its parents). The fetch
    gets ``fetch_timeout`` seconds (the push guard: what its deadline leaves). A base that could not be refreshed (no
    time left, the fetch failed), unless this checkout fetched it less than FRESH_S seconds ago (_fresh), never
    passes: the check still says what it finds against the base as last fetched, else refuses, « fetch, then retry »
    (review of wi-brain-push-guard-merge-timeout: an unrefreshed base read as fresh was a false ok)."""
    base = base or default_base(repo)
    if not _rev(repo, base) or not merged_base(repo, _rev(repo, base), head, pushed)[0]:
        return ""   # no merge of the base as last fetched: none of a fresher one either, and no fetch paid
    why_fetch = _fetch_base(repo, base, fetch_timeout) if fetch else ""
    if fetch and fetched is not None:
        fetched.append(base)   # the caller's other refs need no fetch (a first ref not refreshed is refused)
    why = _stale_against(repo, head, project, base, pushed, why_fetch)
    if why or not why_fetch:
        return why
    remote = base.partition("/")[0]
    return (f"{base} could not be refreshed ({why_fetch}), so the merge cannot be checked against a fresh {base}: "
            f"git fetch {remote} {base.partition('/')[2]} (in a call of its own), then push again within "
            f"{FRESH_S} s (the guard reads that fetch when it cannot run its own)")


def _stale_against(repo: Path, head: str, project: projects.Project | None, base: str, pushed: str,
                   why_fetch: str) -> str:
    """stale's three checks against ``base`` as it stands (fetched or not: ``why_fetch`` says why not, in a refusal's
    note)."""
    base_sha = _rev(repo, base)
    m, p2 = merged_base(repo, base_sha, head, pushed)
    if not m:
        return ""
    note = f" ({why_fetch}; {base} as last fetched)" if why_fetch else ""
    sides_ = [(p2, f"the commit of {base} it merged ({p2[:8]})")]
    sides_ += [(base_sha, f"a fresh {base}")] if p2 != base_sha else []   # the merge took the fresh base: once
    blobs = _Blobs(repo)   # the second check reads only what the first did not
    for against, what in sides_:
        r = check(repo, project, against, fetch=False, head=head, blobs=blobs)
        lost = [] if r["behind"] else _lost(r)
        if lost:
            return (f"the merge {m[:8]} lost {len(lost)} line(s) or node(s) of {what}, first {lost[0]}; put them "
                    f"back (git show {base}:<path>), then brain merge-check{note}")
    resolved = _changed(repo, f"{m}^1", m) & _changed(repo, p2, m)
    moved = sorted(resolved & _changed(repo, p2, base_sha) & set(watched(repo, project, revs=(base_sha, head), blobs=blobs)))
    if moved:
        more = f" and {len(moved) - 3} more" if len(moved) > 3 else ""
        return (f"the merge {m[:8]} resolved {', '.join(moved[:3])}{more} against a commit of {base} ({p2[:8]}), and "
                f"{base} has moved since on those files: a resolution against a stale {base}. git merge {base} again "
                f"(fresh), resolve, run brain merge-check, then push{note}")
    return ""


def both_changed(r: dict) -> list[dict]:
    """The node fields main and the branch both changed whose main value the result does not keep, less those marked
    ``mains`` (what main alone added or changed inside one is lost: :func:`only_lost`): the resolution chose,
    or a later commit of the branch did, so it is checked by eye, never a loss. « The branch changed it » is read from
    its value before the newest merge: a field an earlier merge had dropped (its own check said it lost) reads so
    too once main changes it again, one more reason to look."""
    return [x for x in r["lost"] if not x.get("line") and x.get("both") and not x.get("mains")]


def only_lost(r: dict) -> list[dict]:
    """What the result lost for sure: a line of a file that only grows, an edge, a field main alone changed, what
    it alone added or changed inside one both changed."""
    return [x for x in r["lost"] if x.get("line") or not x.get("both") or x.get("mains")]


def loses(r: dict) -> bool:
    """What brain merge-check, brain gate and brain merge-ready fail on: behind, or something lost (a field both sides
    changed is none, but for what main alone added or changed inside it)."""
    return r["behind"] or bool(only_lost(r)) or bool(r["lost_ids"])


def by_eye(r: dict) -> str:
    """The fields both sides changed as a clause (« ; 1 field(s) ... (wi-a status) »), '' without any."""
    names = [str(x.get("text") or "").split(": ", 1)[0] for x in both_changed(r)]   # an id may hold a colon
    if not names:
        return ""
    shown = ", ".join(names[:3]) + (", ..." if len(names) > 3 else "")
    return f"; {len(names)} field(s) both sides changed, to check by eye ({shown})"


SHOWN = 40   # the rows of a group render prints
OK = "ok: nothing main brought since the merge base is lost"   # render's last line, by_eye's clause after it


def _rows(label: str, rows: list[dict]) -> list[str]:
    out = [f"  {label:<8} {x['path']}" + (f":{x['line']}" if x["line"] else "") + f": {str(x['text'])[:100]}"
           for x in rows[:SHOWN]]
    return out + ([f"  ... {len(rows) - SHOWN} more"] if len(rows) > SHOWN else [])


def render(r: dict) -> list[str]:
    head = f"merge-check against {r['base']} ({r['base_sha'][:8]}), {r['files']} file(s) watched"
    if r["behind"]:
        return [head, f"behind: {r['base']} is not merged into this branch; git merge {r['base']}, resolve, then run "
                      "brain merge-check again"]
    lost, both = only_lost(r), both_changed(r)
    lines = [head + f": {len(lost)} of main's line(s) or node change(s) lost, {len(r['lost_ids'])} node id(s) lost"
             + (f"; {len(both)} field(s) both sides changed" if both else "")]
    if both:   # before the lost ones: who keeps the last lines of a failure (brain ship) keeps what was lost
        lines += ["both sides changed, main's value not kept (check it by eye; it fails nothing here):",
                  *_rows("both", both)]
    lines += [f"  lost id  {x['path']}: {x['id']}" for x in r["lost_ids"]] + _rows("lost", lost)
    if loses(r):
        lines.append(f"put each lost line or value back from {r['base']} (git show {r['base']}:<path>), unless the "
                     "branch changes it on purpose; then run it again")
    else:
        lines.append(OK + by_eye(r))
    return lines
