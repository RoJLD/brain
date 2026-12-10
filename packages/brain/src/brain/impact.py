"""``brain impact --diff [BASE|A..B]`` (wi-brain-impact-diff, ms-brain-impact): before merge, what a change's code
carries in the graph, as a checklist. Zero token, read-only.

The chain:
1. The change: the files from the base to the working tree (untracked files included) and their hunks, read as brain
   audit --diff reads them (brain.scout): from merge-base(BASE, HEAD), the newer merge base of the default branch and
   origin's when no BASE is given, or the commits A..B.
2. The symbols touched, from GitNexus's code index (brain.codeindex): the hunks of the diff from the indexed commit,
   on the files the change touches, matched to the indexed symbols whose lines they overlap. It is the query
   GitNexus's detect_changes runs, sent through its MCP cypher tool: detect_changes itself diffs GitNexus's own clone
   (in its container, at the default branch), never this checkout or its branch. Then the callers of those symbols
   along the CALLS edges GitNexus resolved (a call guessed from a name alone is left out), --depth levels up.
3. The CodeRefs: the code map (brain.codemap) names the CodeRefs of each touched symbol and caller; a file's CodeRef
   is touched by any change to the file; a symbol the index cannot place is looked up by the AST of both sides.
4. The graph: the nodes that rely on those CodeRefs (research_graph's reliance: implemented_by, part_of, depends_on,
   ...: Features, WorkItems, the domain layers), and around them the Doc sections that document them or name a changed
   file, the Test modules that test them (tested_by: brain sync's links, later wi-brain-test-links-auto's) or cover
   the touched code and the CI jobs that run those, the ADRs and SDRs linked to them (the current one of a superseded
   chain), their specs, the open items that deliver them and the DDRs pending on those.

The settings entry adapter (wi-brain-config-key-nodes, brain.settingnodes): a change to a settings file of the brain's
own repo (``config.json``, ``permissions.yaml``) is read as the Setting nodes whose value it changes, compared key by
key from the base to the change (the values shown as the nodes show them), each with the ADRs it is ``decided_by``
(added to the ADRs to re-read) and the choices that rest on it or are revisited when it changes (the premises).

The decisions at stake (wi-brain-decision-impact, brain.decisionimpact): the entry adapters turn the change into
changed nodes (the touched CodeRefs, the Settings, the Doc sections of a changed file, the ADRs the decision log gains,
the DDRs and the store's nodes it changes, the Package nodes of a changed lock), then one reverse traversal over the
premises, decided_by, implemented_by, affects and cross-store edges lists the decision-bearing nodes they put at stake,
grouped by effect (invalidates, weakens, enables, confirms, review); a WorkItem reached carries its criticality index
from the last saved forecast. ``brain decision impact --diff`` prints this part alone.

The checklist: the features whose status may change, the docs to update, the ADRs and specs to re-read, the settings
changed, the decisions at stake, the tests to run (one pytest line), the open items and the pending decisions.
``--json`` prints all of it.

On a worktree, or when GitNexus cannot say, codebase-memory-mcp answers step 2 when it is installed
(brain.codebackends): it indexes this checkout in place under a temporary name, its ``detect_changes`` against the base
gives the touched symbols and their callers (CALLS, --depth levels up), and the index is deleted after; a CodeRef is
placed by its qualified name (the file's path and the symbol, dotted). ``--backend gitnexus|cbm`` asks for one.

Without a code index (no backend, GitNexus down, the repo not indexed, its indexed commit not in this checkout, CBM
failing) the impact is at the file level, and its second line says so and why: every CodeRef of a changed file is
touched, a Python symbol's narrowed by the AST of both sides (research_graph code-check's lookup), and no caller is
followed.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import codebackends, codeindex, codemap, diffs, inventory, paths, pins, projects, scout, settingnodes
from .inventory import AuditError, git

DEPTH = 2
MIN_CONFIDENCE = 0.8   # GitNexus's CALLS guessed from a name alone (scope-resolution) score 0.5-0.55: left out
OPEN_ITEMS = ("todo", "doing", "blocked")
OPEN_DDRS = ("pending", "answered")
DECISIONS = ("ADR", "SDR")
SHOWN = 12   # touched symbols with no CodeRef listed in the text view
HINT = {"planned": "this change may make it partial or have", "partial": "this change may complete it (have)",
        "have": "check it still holds", "no": "it was dropped: is this code still wanted?"}


@dataclass
class Change:
    status: str                                          # A, M, D, R..., as git diff --name-status says
    old: str = ""                                        # '' when added
    new: str = ""                                        # '' when deleted
    old_lines: list = field(default_factory=list)       # (first, last) on the base side
    new_lines: list = field(default_factory=list)       # (first, last) on the change's side


@dataclass
class Touched:
    ref: str           # the CodeRef id
    how: str           # symbol, caller, file, ast, file (no index)
    via: str = ""      # the touched symbol a caller reaches, or what the AST found
    path: str = ""


@dataclass
class Report:
    project: str
    repo: str
    base: str
    base_ref: str
    new: str
    mode: str = "gitnexus"     # gitnexus, cbm, else files
    why_files: str = ""        # why the file level
    index: str = ""            # the indexed commit
    note: str = ""
    files: list = field(default_factory=list)
    symbols: list = field(default_factory=list)          # touched symbols: {id, name, label, path, lines}
    callers: list = field(default_factory=list)          # {id, name, label, path, callee, level}
    unmapped: list = field(default_factory=list)         # touched symbols no CodeRef names
    coderefs: list = field(default_factory=list)         # Touched
    nodes: dict = field(default_factory=dict)            # type -> ids relying on the touched code
    features: list = field(default_factory=list)
    docs: list = field(default_factory=list)
    decisions: list = field(default_factory=list)
    specs: list = field(default_factory=list)
    tests: list = field(default_factory=list)
    wider_tests: list = field(default_factory=list)      # tested_by tests whose modules cover none of the touched code
    workflows: list = field(default_factory=list)
    items: list = field(default_factory=list)
    ddrs: list = field(default_factory=list)
    stores: list = field(default_factory=list)           # problems loading a store
    malformed: list = field(default_factory=list)        # active CodeRef ids the grammar refuses: left out
    pins: list = field(default_factory=list)             # pinned decisions the change touches (brain.pins)
    settings: list = field(default_factory=list)         # Setting nodes whose value changes: {id, key, file, from, to,
                                                         # decided_by, resting}
    changed_nodes: list = field(default_factory=list)    # the entry adapters' changed nodes (brain.decisionimpact)
    at_stake: list = field(default_factory=list)         # the decision-bearing nodes they put at stake, by effect

    def as_dict(self) -> dict:
        d = asdict(self)
        d["impact"] = 1
        d["pytest"] = pytest_line(self.tests)
        return d

    def add(self, key: str, row: dict) -> None:
        """Append ``row`` to the list ``key`` unless a row with its id is there (several stores)."""
        rows = getattr(self, key)
        if row["id"] not in {r["id"] for r in rows}:
            rows.append(row)


# --- 1. the change ---

def hunks(top: Path, a: str, b: str = "", files=None) -> dict[str, Change]:
    """{path: its Change} of ``git diff -U0`` from ``a`` to ``b`` (the working tree when ''), renames found; keyed by
    the new path, the old one for a deletion. ``files``: only the changes with one of these paths (filtered here,
    never given to git: a large change would pass the Windows command line's limit). Read by the engine's one diff
    parser (brain.diffs), the user's git config that reshapes a patch neutralised."""
    out = git(top, *diffs.argv("diff", "-U0", "-M", a, *([b] if b else []), "--"))
    keep = None if files is None else set(files)
    found: dict[str, Change] = {}
    for f in diffs.parse(out):
        if not f.path or (keep is not None and not {f.old, f.new} & keep):
            continue
        c = Change("M", f.old, f.new, [s for h in f.hunks if (s := h.old_span())],
                   [s for h in f.hunks if (s := h.new_span())])
        found[f.path] = _status(c)
    return found


def _status(c: Change) -> Change:
    c.status = "A" if not c.old else "D" if not c.new else "R" if c.old != c.new else "M"
    return c


def _lines(path: Path) -> int:
    try:
        return len(path.read_text(encoding="utf-8", errors="replace").splitlines())
    except OSError:
        return 0


def changes_of(top: Path, base: str, new: str = "") -> list[Change]:
    """Every change from ``base`` to ``new`` (the working tree when ''): brain.scout's file list (untracked files as
    added), each with its hunks; an untracked file's lines are all new."""
    hk = hunks(top, base, new)
    out = []
    for st, old, path in scout.changed(top, base, new):
        old = old or ("" if st[0] == "A" else path)   # scout names the old path of a deletion or a rename only
        c = hk.get(path or old) or Change(st[0], old, path)
        c.status, c.old, c.new = st[0], old, path
        if st[0] == "A" and not c.new_lines and not new:
            n = _lines(top / path)
            c.new_lines = [(1, n)] if n else []
        out.append(c)
    return out


def _overlaps(ranges, first: int, last: int) -> bool:
    return any(a <= last and first <= b for a, b in ranges)


# --- 2. the symbols touched, from GitNexus ---

def index_state(top: Path, folder: str, root: Path | None) -> tuple[codeindex.Indexer | None, list, str, str]:
    """(the indexer, GitNexus's registry, the indexed commit, '') when ``folder`` is indexed at a commit this
    checkout has; else (.., .., '', why the impact falls back to the file level)."""
    try:
        ix, _ = codeindex.load(root)
    except codeindex.CodeIndexError as exc:
        return None, [], "", f"the code index's declaration: {exc}"
    if ix is None:
        return None, [], "", "no stack declares index: (the GitNexus stack)"
    entries = codeindex.registry(ix)
    if entries is None:
        return ix, [], "", (f"{ix.stack.name} does not answer at {ix.api}: brain up {ix.stack.name}, then brain "
                            f"index {folder}")
    sha = str((codeindex._entry(entries, ix, folder) or {}).get("lastCommit") or "")
    if not sha:
        return ix, entries, "", f"{folder} is not indexed: brain index {folder}"
    if not git(top, "rev-parse", "--verify", "-q", f"{sha}^{{commit}}", allow=(0, 1)).strip():
        return ix, entries, "", f"the indexed commit {sha[:7]} is not in this checkout: git fetch"
    return ix, entries, sha, ""


def touched_symbols(ix: codeindex.Indexer, folder: str, at_index: dict[str, Change]) -> tuple[list[dict], str]:
    """The indexed symbols whose lines the old side of ``at_index`` (the diff from the indexed commit) overlaps."""
    olds = {c.old: c.old_lines for c in at_index.values() if c.old and c.old_lines}
    if not olds:
        return [], ""
    rows, why = codemap.nodes_of(ix, folder, olds)
    hit = [{"id": str(r["id"]), "name": str(r.get("name") or ""), "label": str(r.get("label") or ""),
            "path": str(r["path"]), "lines": [r["startLine"], r["endLine"]]} for r in rows
           if r.get("label") != "File" and isinstance(r.get("startLine"), int) and isinstance(r.get("endLine"), int)
           and _overlaps(olds.get(r.get("path"), ()), r["startLine"], r["endLine"])]
    return sorted(hit, key=lambda r: (r["path"], r["lines"][0], r["id"])), why


def callers(ix: codeindex.Indexer, folder: str, ids, depth: int) -> tuple[list[dict], str]:
    """The callers of ``ids`` (CALLS edges GitNexus resolved, not guessed by name), ``depth`` levels up, each with the
    callee it reaches and its level."""
    seen, frontier, out = set(ids), set(ids), []
    for level in range(1, depth + 1):
        if not frontier:
            break
        rows, why = codemap.cypher(ix, folder, "MATCH (c)-[r:CodeRelation]->(n) WHERE r.type = 'CALLS' AND "
                                               f"r.confidence >= {MIN_CONFIDENCE} AND n.id IN "
                                               f"{codemap.in_list(frontier)} RETURN c.id AS id, c.name AS name, "
                                               "label(c) AS label, c.filePath AS path, n.id AS callee")
        if why:
            return out, why
        frontier = set()
        for r in sorted(rows, key=lambda r: (str(r.get("id")), str(r.get("callee")))):
            if str(r.get("id")) not in seen:
                seen.add(str(r.get("id")))
                frontier.add(str(r.get("id")))
                out.append({"id": str(r.get("id")), "name": str(r.get("name") or ""),
                            "label": str(r.get("label") or ""), "path": str(r.get("path") or ""),
                            "callee": str(r.get("callee")), "level": level})
    return out, ""


# --- 3. the CodeRefs ---

def _show(top: Path, rev: str, path: str) -> str | None:
    """A file's text at ``rev`` (the working tree when ''), None when it is not there."""
    if not rev:
        f = top / path
        return f.read_text(encoding="utf-8", errors="replace") if f.is_file() else None
    code, out, _ = inventory._run_git(top, ["show", f"{rev}:{path}"])
    return out.decode("utf-8", "replace") if code == 0 else None


def _ast_span(text: str | None, symbol: str):
    from research_graph import code_layer
    if text is None:
        return None
    try:
        return code_layer.symbol_span(ast.parse(text), symbol) or None
    except (SyntaxError, ValueError):
        return "unparsable"


def ast_touch(top: Path, base: str, new: str, c: Change, symbol: str) -> str:
    """How a change touches ``symbol`` of its Python file by the AST of both sides: '' when it does not."""
    old = _ast_span(_show(top, base, c.old), symbol) if c.old else None
    now = _ast_span(_show(top, new, c.new), symbol) if c.new else None
    if "unparsable" in (old, now):
        return "unparsable, counted as touched"
    if old is None or now is None:
        return "" if old == now else "removed" if now is None else "added"
    return "modified" if _overlaps(c.old_lines, old[1], old[2]) or _overlaps(c.new_lines, now[1], now[2]) else ""


def ref_file(path: str, present) -> str:
    """The repo file a CodeRef's path names: src/<path> when it is there (``present``: the paths of both sides),
    else <path> (code-check's order)."""
    return f"src/{path}" if f"src/{path}" in present else path


def _touch(r: codemap.Ref, by_path: dict[str, Change], syms: set[str], calls: dict[str, dict], top: Path,
           base: str, new: str, indexed: bool) -> Touched | None:
    """How the change touches CodeRef ``r``, None when it does not. A CodeRef whose file the change deletes or moves
    away is touched whatever the index holds: it now names a path that is gone."""
    _, path, symbol = inventory.parse_code_ref(r.id)
    f = r.path or ref_file(path, by_path)
    c, level = by_path.get(f), "file" if indexed else "file (no index)"
    placed = bool(indexed and r.node and not r.why)      # the index holds its symbol or file
    hit = _gone(r, f, c, level) or (_indexed(r, f, syms, calls) if placed else None)
    if hit or c is None or (placed and symbol):
        return hit
    if symbol and f.endswith(".py"):
        how = ast_touch(top, base, new, c, symbol)
        return Touched(r.id, "ast", how, f) if how else None
    return Touched(r.id, level, path=f)


def _gone(r: codemap.Ref, f: str, c: Change | None, level: str) -> Touched | None:
    """``r`` touched because the change deletes or moves away its file ``f``."""
    if c is None or f != c.old or c.status not in ("D", "R"):
        return None
    return Touched(r.id, level, "removed with its file" if c.status == "D" else f"its file moved to {c.new}", f)


def _indexed(r: codemap.Ref, f: str, syms: set[str], calls: dict[str, dict]) -> Touched | None:
    """``r`` touched as the index says: its symbol touched, or a caller of one."""
    if r.node in syms:
        return Touched(r.id, "symbol", path=f)
    if r.node in calls:
        return Touched(r.id, "caller", f"{calls[r.node]['callee']} (depth {calls[r.node]['level']})", f)
    return None


def touched_refs(refs: list[codemap.Ref], changes: list[Change], symbols: list[dict], calls: list[dict], top: Path,
                 base: str, new: str, indexed: bool) -> list[Touched]:
    """The CodeRefs of the changed repo (``refs``, resolved by the code map when ``indexed``) the change touches."""
    by_path = {p: c for c in changes for p in (c.old, c.new) if p}
    syms, by_id = {s["id"] for s in symbols}, {k["id"]: k for k in calls}
    hit = (_touch(r, by_path, syms, by_id, top, base, new, indexed) for r in refs)
    return sorted((t for t in hit if t), key=lambda t: t.ref)


# --- 4. the graph ---

def _load(store: Path, root: Path | None = None):
    from research_graph.loader import ValidationError, load_store

    from . import crossstore
    try:   # an edge may name another store's node (brain.crossstore)
        return load_store(store, foreign=crossstore.foreign_nodes(root, store)), ""
    except ValidationError as exc:
        more = f" (and {len(exc.errors) - 3} more)" if len(exc.errors) > 3 else ""
        return None, f"{store.as_posix()} does not load: {'; '.join(exc.errors[:3])}{more}"


def _overlaid(g, p: projects.Project) -> tuple[object, list[str]]:
    """``g`` (the project's first store) with its overlays applied, read-only (research_graph's apply_overlay; the
    registry's ``overlays``), and why each that could not be read was left out: an overlay that fails leaves ``g``
    as it was, never half applied."""
    import yaml
    from research_graph.loader import ValidationError, apply_overlay
    problems = []
    for o in p.overlays:
        if not (o / "schema.yaml").is_file():
            problems.append(f"overlay {o.as_posix()}: no graph store there (no schema.yaml); left out")
            continue
        h = g.copy()
        try:
            apply_overlay(h, o, p.root)
        except (ValidationError, OSError, ValueError, yaml.YAMLError, TypeError, AttributeError, KeyError,
                IndexError) as exc:   # another repo's files: a malformed one is said, never a crash
            errors = getattr(exc, "errors", None) or [str(exc)]
            more = f" (and {len(errors) - 3} more)" if len(errors) > 3 else ""
            problems.append(f"overlay {o.as_posix()} does not load: {'; '.join(map(str, errors[:3]))}{more}; left out")
            continue
        g = h
    return g, problems


class Walk:
    """One store's graph around the touched CodeRefs."""

    def __init__(self, g, touched: set[str]):
        import networkx as nx
        from research_graph.model import LayeredGraph
        self.g, self.lg = g, LayeredGraph(g)
        rel = self.lg._reliance()
        self.here = [t for t in sorted(touched) if t in g]
        self.deps = set().union(*(nx.ancestors(rel, t) for t in self.here)) if self.here else set()

    def type(self, n: str):
        return self.g.nodes[n].get("type")

    def status(self, n: str):
        return self.g.nodes[n].get("status")

    def title(self, n: str) -> str:
        return " ".join(str(self.g.nodes[n].get("title") or "").split())

    def anchor(self, n: str) -> str:
        return str(self.g.nodes[n].get("anchor") or "").split("#", 1)[0]

    def edges(self, n: str, etype: str, out: bool = True) -> list[str]:
        es = self.g.out_edges(n, data=True) if out else self.g.in_edges(n, data=True)
        return sorted((d if out else s) for s, d, a in es if a.get("type") == etype)

    def row(self, n: str, **extra) -> dict:
        return {"id": n, "status": self.status(n), "title": self.title(n), **extra}

    def features(self, rep: Report) -> None:
        direct = {s for t in self.here for s in self.edges(t, "implemented_by", out=False)}
        for n in sorted(x for x in self.deps if self.type(x) == "Feature"):
            code = [d for d in self.edges(n, "implemented_by") if d in self.here]
            rep.add("features", self.row(n, how="implemented by " + ", ".join(code) if code else
                                         "part of a touched feature", direct=n in direct))

    def items(self, rep: Report) -> set[str]:
        """The open items relying on the code or delivering a feature that does."""
        found = {n for n in self.deps if self.type(n) == "WorkItem"}
        found |= {s for f in self.deps if self.type(f) == "Feature" for s in self.edges(f, "delivers", out=False)}
        found = {n for n in found if self.type(n) == "WorkItem" and self.status(n) in OPEN_ITEMS}
        for n in sorted(found):
            rep.add("items", self.row(n))
        return found

    def decisions(self, rep: Report, around: set[str]) -> None:
        """The decisions linked to ``around`` either way (a superseded one gives the current one), the specs they are
        specified_by, the DDRs pending on them."""
        for n in sorted(around):
            for m in sorted({d for _, d in self.g.out_edges(n)} | {s for s, _ in self.g.in_edges(n)}):
                if self.type(m) in DECISIONS:
                    cur = self.lg.current_decision(m)
                    rep.add("decisions", self.row(cur, type=self.type(cur), via=n,
                                                  **({"supersedes": m} if cur != m else {})))
            for m in self.edges(n, "specified_by"):
                rep.add("specs", self.row(m, via=n))
            for m in self.edges(n, "about", out=False):
                if self.type(m) == "DDR" and self.status(m) in OPEN_DDRS:
                    rep.add("ddrs", self.row(m, via=n))

    def props(self, n: str) -> dict:
        return self.g.nodes[n].get("props") or {}

    def linked(self, files: set[str]) -> tuple[dict, dict, set]:
        """({doc: why}, {test: why}, wider tests) linked to the relying nodes (documented_in, tested_by). A tested_by
        test covering none of ``files`` is one of the nodes' wider tests."""
        docs, tests, wider = {}, {}, set()
        for n in sorted(self.deps):
            for d in self.edges(n, "documented_in"):
                docs.setdefault(d, f"documents {n}")
            for t in self.edges(n, "tested_by"):
                covers = set(self.props(t).get("covers") or [])
                if covers and not covers & files:
                    wider.add(t)
                else:
                    tests.setdefault(t, f"tests {n}")
        return docs, tests, wider

    def named(self, kind: str, key: str, among: set[str], changed: set[str], repo_match) -> dict:
        """{node: why} of the changed repo's ``kind`` nodes (Doc, Test) edited by the change, or whose props
        ``key`` (paths, covers) meet ``among``."""
        out = {}
        for n, a in self.g.nodes(data=True):
            if a.get("type") != kind or not repo_match(a.get("repo")):
                continue
            hit = sorted(set(self.props(n).get(key) or []) & among)
            if self.anchor(n) in changed or hit:
                out[n] = "changed here" if self.anchor(n) in changed else \
                    ("names " if kind == "Doc" else "covers ") + ", ".join(hit)
        return out

    def docs_tests(self, rep: Report, changed: set[str], files: set[str], repo_match, gone: set[str]) -> None:
        """The docs and tests of the relying nodes, then those of the changed repo that name a changed file or
        cover the touched code. A doc whose file the change deletes or moves away says so; such a test is left out
        (the pytest line must run)."""
        docs, tests, wider = self.linked(files)
        docs = _first_why(self.named("Doc", "paths", changed, changed, repo_match), docs)
        docs = {d: "removed by this change" if self.anchor(d) in gone else why for d, why in docs.items()}
        tests = _first_why(self.named("Test", "covers", files, changed, repo_match), tests)
        tests = {t: why for t, why in tests.items() if self.anchor(t) not in gone}
        for d, why in sorted(docs.items()):
            rep.add("docs", {"id": d, "path": self.anchor(d), "title": self.title(d), "why": why,
                             "repo": self.g.nodes[d].get("repo") or ""})
        for t, why in sorted(tests.items()):
            rep.add("tests", {"id": t, "path": self.anchor(t), "why": why, "repo": self.g.nodes[t].get("repo") or "",
                              "framework": self.props(t).get("framework") or ""})
        rep.wider_tests = sorted((set(rep.wider_tests) | wider) - {t["id"] for t in rep.tests})

    def workflows(self, rep: Report) -> None:
        """The CI jobs that run a chosen test or a folder above it."""
        up = {t["id"] for t in rep.tests if t["id"] in self.g}
        stack = list(up)
        while stack:
            for d in self.edges(stack.pop(), "part_of"):
                if self.type(d) == "Test" and d not in up:
                    up.add(d)
                    stack.append(d)
        for w, a in sorted(self.g.nodes(data=True)):
            if a.get("type") == "Workflow" and set(self.edges(w, "runs")) & up:
                rep.add("workflows", {"id": w, "title": self.title(w)})


def _first_why(named: dict, linked: dict) -> dict:
    """One reason per node: a doc or test the change edits says so, else its link to a relying node, else what it
    names or covers."""
    return {**named, **linked, **{n: why for n, why in named.items() if why == "changed here"}}


def walk(rep: Report, g, touched: set[str], changed: set[str], files: set[str], repo_match,
         gone: set[str] = frozenset()) -> None:
    """Add to ``rep`` what in graph ``g`` relies on the ``touched`` CodeRefs, and the docs and tests of the
    ``changed`` files of the changed repo (``repo_match``: whether a Doc or Test node's repo is it). A test is to run
    when the modules it covers meet ``files`` (the changed files and the touched CodeRefs', a caller's included), or
    when it tests a node relying on the touched code and says nothing of what it covers; the other tests of those
    nodes are their wider tests. ``gone``: the paths the change deletes or moves away."""
    w = Walk(g, touched)
    for n in sorted(w.deps):
        rep.nodes.setdefault(str(w.type(n)), []).append(n)
    w.features(rep)
    w.decisions(rep, w.deps | w.items(rep))
    w.docs_tests(rep, changed, files, repo_match, gone)
    w.workflows(rep)


def pytest_line(tests: list[dict]) -> str:
    mods = sorted({t["path"] for t in tests if t.get("framework") == "pytest" and t["path"].endswith(".py")})
    return "pytest " + " ".join(mods) if mods else ""


# --- the command ---

def _range(top: Path, spec: str) -> tuple[str, str, str]:
    """(base ref, base commit, new commit or '' for the working tree) of --diff's ``spec``."""
    if ".." not in spec:
        return (*scout.base_of(top, spec), "")
    a, b = spec.split("..", 1)
    return (a, git(top, "rev-parse", "--verify", f"{a}^{{commit}}").strip(),
            git(top, "rev-parse", "--verify", f"{b or 'HEAD'}^{{commit}}").strip())


def _at_index(rep: Report, top: Path, changes: list[Change]) -> dict[str, Change]:
    """The changes as seen from the indexed commit: their old side holds the index's lines."""
    if rep.index == rep.base:
        return {ch.new or ch.old: ch for ch in changes}
    return hunks(top, rep.index, "" if rep.new == "worktree" else rep.new,
                 {x for ch in changes for x in (ch.old, ch.new) if x})


def _by_index(rep: Report, p: projects.Project, folder: str, top: Path, changes: list[Change], depth: int,
              ix: codeindex.Indexer, entries: list) -> tuple[list[codemap.Ref], str]:
    """The changed repo's CodeRefs resolved by the code map, and the touched symbols and their callers into ``rep``;
    '' when GitNexus answered, else why not."""
    cm = codemap.build(p, ix, entries, only={folder.lower()})
    refs = [r for r in cm.refs.values() if r.repo.lower() == folder.lower()]
    if cm.repos.get(folder) is not None and cm.repos[folder].why:   # the map failed: nothing placed, say so
        return refs, f"the code map of {folder}: {cm.repos[folder].why}"
    rep.symbols, why = touched_symbols(ix, folder, _at_index(rep, top, changes))
    if not why and rep.symbols:
        rep.callers, why = callers(ix, folder, [s["id"] for s in rep.symbols], depth)
    if why:
        rep.symbols, rep.callers = [], []
        return refs, f"GitNexus: {why}"
    if rep.index != rep.base:
        rep.note = (f"the index is at {rep.index[:7]}, the base at {rep.base[:7]}: in the changed files, symbols that "
                    f"differ between the two count as touched too (brain index {folder})")
    return refs, ""


def _repo_of(cid: str) -> str:
    """The repo of a CodeRef id, '' when the id is malformed."""
    try:
        return inventory.parse_code_ref(cid)[0]
    except ValueError:
        return ""


def _bare_refs(p: projects.Project, folder: str) -> list[codemap.Ref]:
    """The changed repo's well-formed active CodeRefs, unresolved (the file level)."""
    return [codemap.Ref(cid, folder) for cid, _ in codemap.active_refs(p) if _repo_of(cid).lower() == folder.lower()]


def _by_gitnexus(rep: Report, root: Path | None, p: projects.Project, folder: str, top: Path,
                 changes: list[Change], depth: int) -> tuple[list[codemap.Ref], str]:
    ix, entries, rep.index, why = index_state(top, folder, root)
    return ([], why) if why else _by_index(rep, p, folder, top, changes, depth, ix, entries)


def _by_cbm(rep: Report, p: projects.Project, folder: str, top: Path, changes: list[Change],
            depth: int) -> tuple[list[codemap.Ref], str]:
    """The touched symbols and their callers from codebase-memory-mcp's detect_changes on this checkout, and the
    changed repo's CodeRefs placed by their qualified names; '' when it answered, else why not."""
    if rep.new != "worktree":
        return [], "codebase-memory-mcp reads a checkout's working tree, not a commit range"
    name, answer, why = codebackends.cbm_changes(top, folder, rep.base, depth)
    if why:
        return [], why
    rep.symbols, rep.callers = codebackends.symbols_of(answer)
    ids = {s["id"] for s in rep.symbols} | {c["id"] for c in rep.callers}
    present = {x for ch in changes for x in (ch.old, ch.new) if x} | {s["path"] for s in rep.symbols + rep.callers}
    refs = _bare_refs(p, folder)
    for r in refs:
        _, path, symbol = inventory.parse_code_ref(r.id)
        f = ref_file(path, present)
        qn = codebackends.qualified(name, f, symbol) if symbol else ""
        if qn in ids:
            r.node, r.path = qn, f
    if codebackends.truncated(answer):
        rep.note = "codebase-memory-mcp left part of its answer out (truncated): the lists may be short"
    return refs, ""


def _coderefs(rep: Report, root: Path | None, p: projects.Project, registered: bool, folder: str, top: Path,
              changes: list[Change], depth: int, backend: str | None = None) -> list[Touched]:
    """Steps 2 and 3: the touched symbols and their callers from the first code index that can say (GitNexus, or
    codebase-memory-mcp first on a worktree), else the file level; then the CodeRefs the change touches."""
    rep.malformed = sorted(cid for cid, _ in codemap.active_refs(p) if not _repo_of(cid)) if registered else []
    refs: list[codemap.Ref] = []
    whys: list[str] = []
    rep.mode = "files"
    if not registered:
        whys.append("the repo is in no registered project: no CodeRef, no graph")
    else:
        worktree = (paths.main_checkout(top) or top).resolve() != top.resolve()
        try:
            order = codebackends.choose("impact", backend, root, worktree)
        except codeindex.CodeIndexError as exc:
            order, whys = [], [str(exc)]
        for b in order:
            refs, why = (_by_gitnexus(rep, root, p, folder, top, changes, depth) if b == "gitnexus"
                         else _by_cbm(rep, p, folder, top, changes, depth))
            if not why:
                rep.mode = b
                if whys:   # an earlier backend failed: said, so its fix is known
                    rep.note = "; ".join([*whys, rep.note] if rep.note else whys)
                break
            rep.symbols, rep.callers, rep.note, rep.index, refs = [], [], "", "", []
            whys.append(why)
        whys = whys or [codebackends.why_not("gitnexus", root)]
    if rep.mode == "files":
        rep.why_files, rep.index = "; ".join(whys), ""
        refs = _bare_refs(p, folder) if registered else []
    new = "" if rep.new == "worktree" else rep.new
    hit = touched_refs(refs, changes, rep.symbols, rep.callers, top, rep.base, new, rep.mode != "files")
    rep.coderefs = [asdict(t) for t in hit]
    rep.unmapped = _unmapped(refs, rep.symbols)
    return hit


def _unmapped(refs: list[codemap.Ref], symbols: list[dict]) -> list[dict]:
    """The touched symbols (Class, Function, Method) no resolved CodeRef names."""
    named = {r.node for r in refs if r.node and not r.why}
    return [s for s in symbols if s["id"] not in named and s["label"] in codemap.SYMBOLS]


def _graph(rep: Report, p: projects.Project, repo_match, hit: list[Touched], changes: list[Change],
           root: Path | None) -> tuple[Path | None, object]:
    """Step 4 in each store of the project, then the test files the change adds or edits that no store names yet
    (never a path it deletes or moves away: the pytest line must run). The other stores an edge names are read from
    the registry of the brain at ``root``, the one that found the project (never ``p.root``: no projects.yaml).
    Returns the first store and its graph as read (overlays applied), (None, None) when none loads."""
    first: tuple[Path | None, object] = (None, None)
    now = {ch.new for ch in changes if ch.new}
    changed = now | {ch.old for ch in changes if ch.old}
    for i, store in enumerate(s for s in p.stores if (s / "schema.yaml").is_file()):
        g, problem = _load(store, root)
        if g is None:
            rep.stores.append(problem)
            continue
        if i == 0 and p.overlays:   # another repo's store, read over the first (its external.yaml names its ids)
            g, problems = _overlaid(g, p)
            rep.stores += problems
        first = first if first[0] is not None else (store, g)
        walk(rep, g, {t.ref for t in hit}, changed, changed | {t.path for t in hit}, repo_match, changed - now)
    _new_tests(rep, now)
    return first


def _new_tests(rep: Report, now: set[str]) -> None:
    """The test modules the change adds or edits that no store names yet."""
    known = {t["path"] for t in rep.tests}
    rep.tests += [{"id": "", "path": f, "framework": "pytest" if f.endswith(".py") else "", "why": "changed here",
                   "repo": ""} for f in sorted(now) if inventory.is_test(f) and f not in known]


def run(args, root: Path | None, warn=None) -> Report:
    """The impact of the change ``args`` names; ``warn`` takes the warnings (stderr by default, brain.scout)."""
    p, _, c, top, registered = scout.resolve(args, root, warn) if warn else scout.resolve(args, root)
    base_ref, base, new = _range(top, args.diff or "")
    main = (paths.main_checkout(top) or top).resolve()
    folder = c.folder or main.name
    rep = Report(p.name, c.name, base, base_ref, new or "worktree")
    changes = changes_of(top, base, new)
    rep.files = [{"status": ch.status, "old": ch.old, "new": ch.new} for ch in changes]
    if not changes:
        return rep
    hit = _coderefs(rep, root, p, registered, folder, top, changes, DEPTH if args.depth is None else args.depth,
                    getattr(args, "backend", None))
    own = main == (paths.main_checkout(p.root) or p.root).resolve()

    def repo_match(repo) -> bool:
        """A Doc or Test node of the changed repo: no repo: prop in the store's own repo, else its name."""
        return not repo if own else str(repo or "").lower() in (c.name.lower(), folder.lower())

    if registered:
        store, g = _graph(rep, p, repo_match, hit, changes, root)
        rep.pins = _pinned(rep, p, changes, hit, {c.name, folder})
        if own:
            _settings(rep, p, top, base, new, changes, root)
        if getattr(args, "stakes", True):   # the cockpit's probe and the merge gate's test choice leave it out
            try:
                _at_stake(rep, p, top, base, new, changes, root, store, g, getattr(args, "stake_depth", None))
            except Exception as exc:  # noqa: BLE001 - the decisions part never fails the impact: said, left empty
                rep.changed_nodes, rep.at_stake = [], []
                rep.stores.append(f"decisions at stake not read: {type(exc).__name__}: {exc}")
    return rep


def _at_stake(rep: Report, p: projects.Project, top: Path, base: str, new: str, changes: list[Change],
              root: Path | None, store: Path | None, g, depth: int | None = None) -> None:
    """The decisions at stake (brain.decisionimpact): the changed nodes of the entry adapters, walked in the project's
    first store, then in the other stores whose edges name one."""
    from . import decisionimpact as di
    if g is None:
        return
    found = di.from_report(rep, store, top, base, new, changes, g)
    rep.changed_nodes = [asdict(c) for c in found]
    if not found:
        return
    depth = di.DEPTH if depth is None else depth
    rows = di.walk(g, found, depth, "")
    more, problems = di.across(root, store, found, rows, depth)
    rep.stores += problems
    rep.at_stake = di.merge(rows + more)
    di.critical(rep.at_stake, p.name)
    if rep.at_stake and rep.new != "worktree":
        rep.stores.append("decisions at stake: the premises walked are the checkout's, not those at "
                          f"{rep.new[:7]}")


def _settings_side(top: Path, rev: str) -> dict:
    """{token: the settings file's data at ``rev`` (the working tree when ''), MISSING when absent}."""
    out = {}
    for token, (fname, _) in settingnodes.FILES.items():
        text = _show(top, rev, fname)
        out[token] = settingnodes.MISSING if text is None else settingnodes.parse(token, text)
    return out


def _settings(rep: Report, p: projects.Project, top: Path, base: str, new: str, changes: list[Change],
              root: Path | None) -> None:
    """The settings entry adapter: the Setting nodes whose value the change sets, with the ADRs they are decided_by
    (added to the ADRs to re-read, via the setting) and the premises that name them (brain.settingnodes)."""
    touched = {ch.new for ch in changes} | {ch.old for ch in changes}
    if not touched & {f for f, _ in settingnodes.FILES.values()}:
        return
    store = next((s for s in p.stores if (s / "schema.yaml").is_file() and settingnodes.applies(p, s)), None)
    if store is None:
        return
    try:
        rows = settingnodes.changes(p.name, _settings_side(top, base), _settings_side(top, new))
    except ValueError as exc:   # a side that cannot be read: said, never a crash
        rep.stores.append(f"settings not compared: {exc}")
        return
    g, problem = _load(store, root)
    if g is None:
        rep.stores.append(problem)
    for row in rows:
        _setting_row(rep, g, row)


def _setting_row(rep: Report, g, row: dict) -> None:
    """``row`` (a changed setting) with its decided_by ADRs and the premises naming it, from the graph ``g`` (None:
    the store did not load), added to the report; its ADRs added to the ADRs to re-read."""
    from research_graph import premises
    nid = row["id"]
    held = g is not None and nid in g
    row["decided_by"] = sorted(d for d in (g.successors(nid) if held else ())
                               if g.edges[nid, d].get("type") == "decided_by")
    row["resting"] = [{"id": e["from"], "type": e["type"],
                       **{k: v for k, v in (e.get("props") or {}).items() if k in ("holds", "when", "then")}}
                      for e in (premises.table(g) if g is not None else [])
                      if e["to"] == nid and e["type"] in (premises.REST, premises.REVISIT)]
    rep.settings.append(row)
    for d in row["decided_by"]:
        rep.add("decisions", {"id": d, "status": g.nodes[d].get("status"), "type": "ADR", "via": nid,
                              "title": " ".join(str(g.nodes[d].get("title") or "").split())})


def _pinned(rep: Report, p: projects.Project, changes: list[Change], hit: list[Touched], repos: set[str]) -> list:
    """The pinned decisions the change touches (brain.pins); a pinned symbol counts only once a code index says it."""
    changed = {ch.new for ch in changes if ch.new} | {ch.old for ch in changes if ch.old}
    refs = {t.ref for t in hit} if rep.mode != "files" else None
    known = {cid for cid, _ in codemap.active_refs(p)} if refs is not None else set()
    return pins.touched(p, changed, repos, refs, known)


# --- the text view ---

def _head_lines(rep: Report) -> list[str]:
    new = rep.new if rep.new == "worktree" else rep.new[:7]
    out = [f"== impact {rep.project}/{rep.repo}: {rep.base_ref}@{rep.base[:7]}..{new}, "
           f"{len(rep.files)} file(s) changed"]
    if not rep.files:
        return out + ["no file changed"]
    if rep.mode == "files":
        out.append(f"FILE LEVEL (no symbol, no caller): {rep.why_files}")
    elif rep.mode == "cbm":
        out.append(f"symbols (codebase-memory-mcp, this checkout indexed in place): {len(rep.symbols)} touched in "
                   f"{len({s['path'] for s in rep.symbols})} file(s), {len(rep.callers)} caller(s)")
    else:
        out.append(f"symbols (GitNexus, index at {rep.index[:7]}): {len(rep.symbols)} touched in "
                   f"{len({s['path'] for s in rep.symbols})} file(s), {len(rep.callers)} caller(s)")
    out += [f"note: {rep.note}"] if rep.note else []
    out.append(f"CodeRefs touched ({len(rep.coderefs)}):")
    return out + [f"  {t['ref']}  {t['how']}" + (f": {t['via']}" if t["via"] else "") for t in rep.coderefs]


def _doc_lines(rep: Report) -> list[str]:
    by_file: dict[str, list[dict]] = {}
    for d in rep.docs:
        by_file.setdefault((f"{d['repo']}:" if d["repo"] else "") + d["path"], []).append(d)
    out = [f"[ ] docs to update ({len(rep.docs)} section(s) in {len(by_file)} file(s)):"]
    for path, ds in sorted(by_file.items()):
        rest = [d for d in ds if d["why"] != "changed here"]
        edited = "edited by this change" + ("; still " if rest else "") if len(rest) < len(ds) else ""
        more = f"; and {len(rest) - 6} more" if len(rest) > 6 else ""
        out.append(f"    {path}: {edited}"
                   + "; ".join(f"{d['title'].split(' § ', 1)[-1]} ({d['why']})" for d in rest[:6]) + more)
    return out


def _test_lines(rep: Report) -> list[str]:
    out = [f"[ ] tests to run ({len(rep.tests)}):"]
    out += [f"    {pytest_line(rep.tests)}"] if pytest_line(rep.tests) else []
    out += [f"    {t['path']} ({t['framework'] or 'test'})" for t in rep.tests
            if not (t.get("framework") == "pytest" and t["path"].endswith(".py"))]
    out += ["    CI: " + ", ".join(w["id"].split(":", 2)[-1] for w in rep.workflows)] if rep.workflows else []
    if rep.wider_tests:
        out.append(f"    and {len(rep.wider_tests)} wider test module(s) of these features, covering none of the "
                   "touched code (--json: wider_tests)")
    return out


def _setting_lines(rep: Report) -> list[str]:
    if not rep.settings:
        return []
    out = [f"[ ] settings changed ({len(rep.settings)}): the decisions behind them, the choices resting on them"]
    for s in rep.settings:
        out.append(f"    {s['id']}: {json.dumps(s['from'], ensure_ascii=False)} -> "
                   f"{json.dumps(s['to'], ensure_ascii=False)}"
                   + (f"; decided by {', '.join(s['decided_by'])}" if s["decided_by"] else "; no ADR decided it"))
        out += [f"      {r['type']} by {r['id']}" + (f" (holds {r['holds']})" if r.get("holds") is not None else "")
                + (f" (when {r['when']})" if r.get("when") else "") for r in s["resting"]]
    return out


def _stake_lines(rep: Report) -> list[str]:
    from . import decisionimpact as di
    if not rep.at_stake:
        return []
    c = di.counts(rep.at_stake)
    return [f"[ ] decisions at stake ({len(rep.at_stake)}: " + ", ".join(f"{n} {e}" for e, n in c.items() if n)
            + "): re-read each; brain decision impact --diff"] + di.group_lines(rep.at_stake, "    ")


def _pin_lines(rep: Report) -> list[str]:
    if not rep.pins:
        return []
    return [f"[ ] pinned decisions this change touches ({len(rep.pins)}): the PR body says Keeps <id> or "
            "Overrides <id>: why (an override is a new ADR); a public repo's PR says the alias in place of the id"] + [
        f"    {x['id']} ({x['day'] or '?'}): holds {x['holds']} ({', '.join(x['hits'][:3])})"
        + (f"; alias {x['alias']}" if x.get("alias") else "") for x in rep.pins]


def render(rep: Report) -> list[str]:
    out = _head_lines(rep)
    if not rep.files:
        return out
    out.append("checklist:")
    out.append(f"[ ] features whose status may change ({len(rep.features)}):")
    out += [f"    {f['id']} ({f['status']}): {f['how']}; {HINT.get(f['status'], 'check its status')}"
            + ("" if f["direct"] else " (through its part)") for f in rep.features]
    out += _doc_lines(rep)
    out.append(f"[ ] ADRs and specs to re-read ({len(rep.decisions) + len(rep.specs)}):")
    out += [f"    {d['id']} ({d['status']}): {d['title'][:90]} (via {d['via']})" for d in rep.decisions + rep.specs]
    out += _setting_lines(rep)
    out += _stake_lines(rep)
    out += _test_lines(rep)
    out.append(f"[ ] open items that deliver these features ({len(rep.items)}):")
    out += [f"    {i['id']} ({i['status']}): {i['title'][:90]}" for i in rep.items]
    out += _pin_lines(rep)
    if rep.ddrs:
        out.append(f"[ ] decisions pending on them ({len(rep.ddrs)}):")
        out += [f"    {d['id']} ({d['status']}): {d['title'][:90]}" for d in rep.ddrs]
    if rep.unmapped:
        shown = ", ".join(f"{s['path']}::{s['name']}" for s in rep.unmapped[:SHOWN])
        out.append(f"touched symbols no CodeRef names ({len(rep.unmapped)}; the graph does not see them): {shown}"
                   + (", ..." if len(rep.unmapped) > SHOWN else ""))
    out += [f"malformed CodeRef(s) left out ({len(rep.malformed)}): {', '.join(rep.malformed)}"] if rep.malformed else []
    return out + [f"store: {s}" for s in rep.stores]


# --- the Markdown view: the checklist as a PR body's section (close-item, wi-brain-impact-surfaces) ---

MD_HEADING = "### Impact (brain impact --diff)"
_MD_SPECIAL = frozenset("\\`*_[]<>|~$&")   # what GitHub's Markdown would read as markup, math or an entity
_MD_JOINED = frozenset("@#")   # a mention (@name), an issue (#12) or a commit (owner/repo@sha) GitHub would link
_WORD_JOINER = "⁠"        # invisible: it keeps the character, breaks the link
_LIST_START = re.compile(r"^(?:[-+]|\d+[.)])(?=\s|$)")   # a list marker at the start of an item: a nested list


def md(text: str) -> str:
    """``text`` as one line of literal Markdown: every character GitHub would read as markup, math (``$``) or an
    HTML entity or tag (``&``, ``<``) escaped with a backslash, ``@`` and ``#`` followed by a word joiner (no mention,
    no issue or commit link), a list marker at its start escaped (no nested list), the line breaks folded into spaces
    (a newline would end the list item)."""
    flat = " ".join(str(text).split())
    out = "".join(f"\\{c}" if c in _MD_SPECIAL else f"{c}{_WORD_JOINER}" if c in _MD_JOINED else c for c in flat)
    m = _LIST_START.match(out)
    return f"{out[:m.end() - 1]}\\{out[m.end() - 1:]}" if m else out


def markdown(rep: Report) -> list[str]:
    """The text view (:func:`render`) as a Markdown section for a PR body: its heading, then each line as a list item,
    each checklist entry a task (``- [ ]``), its details nested under it; every text escaped (:func:`md`)."""
    lines = render(rep)
    out = [MD_HEADING, "", f"**{md(lines[0].removeprefix('== impact').strip())}**", ""]
    for line in lines[1:]:
        if line == "checklist:":
            out.append("")
        elif line.startswith("[ ] "):
            out.append(f"- [ ] {md(line[4:])}")
        elif line.startswith("  "):
            out.append(f"  - {md(line)}")
        else:
            out.append(f"- {md(line)}")
    return out


def main(args, root: Path | None) -> int:
    try:
        rep = run(args, root)
    except (AuditError, projects.RepoError) as exc:
        print(f"brain impact: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(rep.as_dict(), ensure_ascii=False, indent=1, sort_keys=True))
    elif getattr(args, "markdown", False):
        print("\n".join(markdown(rep)))
    else:
        print("\n".join(render(rep)))
    return 0
