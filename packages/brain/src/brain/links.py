"""Docs, tests and CI in the graph (spec 2026-10-30 section 3.7, wi-brain-doc-test-links): Doc, Test and Workflow
nodes and their documented_in, tested_by, runs and part_of edges, derived from a repo's tree at zero token (paths, a
static pytest collection, workflow files and brain audit's test evidence; a repo's code is never imported or run).
``brain sync`` writes them into ``nodes/_generated_links.yaml`` and ``edges/_generated_links.yaml`` of a store whose
schema has the types, ``brain check`` warns when those files are stale, and ``brain audit`` measures its doc.links and
test.links checks from the same derivation.

Nodes:
- Doc: a section of a doc of the docs set (inventory.is_doc: READMEs, docs/** but specs and plans, runbooks; never
  a frozen store's files, tests/fixtures/stores/**), cut at its level-1 and level-2 headings, or of a spec (docs/specs/**.md), cut down to level 3; a doc with no heading is one
  node. Id ``doc:<repo>:<path>::<key>`` (a numbered heading's number, else its words in ASCII, 40 characters at
  most), anchor ``<path>#<GitHub slug>`` (``#user-content-<slug>`` for a slug that starts with a date);
  props.paths: the repo files the section names. A spec section is part_of the Spec node anchored at its file.
- Test: a test module (inventory.is_test), its cases from a static collection (pytest: the test* functions and the
  test* methods of Test* classes, by AST, parametrize not expanded; Pester: It blocks; JS: it and test calls), part_of
  the folder that holds it, itself a Test node (part_of its nearest parent folder node). props.covers: the repo's
  modules and scripts whose brain audit evidence names it ('indirect (unnamed)' left out).
- Workflow: a job of .github/workflows/*.yml|yaml; it runs the Test modules and folders its pytest (python -m pytest,
  uv or poetry run pytest) and Invoke-Pester steps name, or with no path pytest's testpaths, else every top test
  folder (Pester: every Pester test).

Edges from the store's other nodes (never from a Doc, Test or Workflow, nor from a CodeRef: research_graph refuses
any edge from a CodeRef, so the code of a CodeRef counts for the nodes implemented_by it, a Feature or an item):
- documented_in: to each Doc section that names the node's id, or the code it stands for: a Hook's scripts (the
  hooks.json commands of its event whose file name its title names, or whose stem is a part of its id), a Skill's
  SKILL.md or folder, a Plugin's folder or plugin.json, the files of the CodeRefs it is implemented_by (a folder
  from the repo's root or from the doc's own folder); every section of a doc inside a Plugin's or a Skill's folder
  documents it; never from a Spec to its own sections.
- tested_by: from a node with code (a Hook's scripts, the files of its CodeRefs) to each Test module that covers that
  code, with brain audit's evidence (so a hook's .sh that no test runs has none, as test.script says), and to each
  Python test that imports the module itself (``import``, ``from ... import``, ``-m``: the test's own statements, not
  their closure; wi-brain-test-links-auto). A CodeRef of a symbol (``path::name``) keeps, of its file's tests, those
  that name it (the symbol as a word, or each of its words, a cmd_ prefix left out: main(["record", "ddr"]) for
  cmd_record_ddr); when the store keeps a coverage summary of the repo (``coverage/<repo>.json``, brain coverage,
  brain.testcov), those its test contexts saw run the symbol, and those that name it outright. A whole file keeps
  every test of its file: a test that runs it only through another module (audit runs inventory) is not its test.

The project's other repos: a store's CodeRefs may name another registered repo of its project (code:<repo>:...), an
engine whose code the store describes, say. ``brain sync`` also derives that repo's Doc, Test and Workflow nodes,
from its committed state (the commit brain audit reads), into the same generated files; there a node stands for the
files of its CodeRefs of that repo and for a Hook's scripts found by their hooks/<name> (the store's repo renders them
from that repo); a Skill, a Plugin and the Spec anchors are the store's repo's alone. A Doc, Test or Workflow node of
that repo carries ``repo: <name>``: its anchor is a path of that repo, and brain check gives research_graph check
that repo's checkout (``--repo-path``, :func:`anchor_roots`), found as brain audit finds it (from the project's root,
else from its main checkout when the root is a worktree). A repo whose checkout is not on the machine is left out
(brain sync says so; brain check then warns that the files are stale). brain audit measures doc.links and test.links
of such a repo from the same derivation against the store.
"""

from __future__ import annotations

import ast
import contextlib
import json
import posixpath
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from research_graph import aliases

from . import graph, inventory, testcov

GENERATED = "_generated_links.yaml"
TYPES = ("Doc", "Test", "Workflow")
SPECS = "docs/specs/"
WORKFLOWS = ".github/workflows/"
WEAK = ("", "indirect (unnamed)")   # module evidence that does not make a test cover the module
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$")
NUMBER = re.compile(r"(\d+(?:\.\d+)*)\.?(?=\s|$)")
DATED = re.compile(r"\d{4}-\d{2}-\d{2}")
LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
PATH_REF = re.compile(r"(?<![\w./\\-])((?:[\w.-]+/)*[\w.-]*[\w-]\.(?:py|ps1|psm1|psd1|sh|bat|cmd|md|ya?ml|json|toml))"
                      r"(?![\w-])")
TOKEN = re.compile(r"[\w.:/-]+")
PYTEST = re.compile(r"(?m)(?:^|[;&|(]|\brun\b|-m)[ \t]*(?:py\.test|pytest)(?![\w.-])([^\n;&|)]*)")
PESTER = re.compile(r"(?<![\w-])Invoke-Pester(?![\w-])([^\n;&|]*)", re.I)
PESTER_IT = re.compile(r"(?m)^\s*It\s+['\"]")
JS_CASE = inventory.JS_CASE
TESTPATHS = re.compile(r"(?m)^\s*testpaths\s*=\s*(.+)$")
HEAD = ("# GENERATED by `brain sync` (brain.links): Doc, Test and Workflow nodes from the docs, the tests and the "
        "workflow files.\n# Do not edit: change those files or the nodes they name, then run brain sync.\n")


# --- docs ---

@dataclass
class Section:
    path: str
    title: str
    slug: str     # GitHub's anchor ('' for a doc with no heading)
    key: str      # the last part of the node id ('' for a doc with no heading)
    text: str


def is_spec(path: str) -> bool:
    return path.startswith(SPECS) and path.endswith(".md") and not inventory.skipped(path)


def gh_slug(title: str) -> str:
    """GitHub's anchor for a heading: lower case, punctuation dropped (letters of any script kept), spaces to -."""
    t = re.sub(r"<[^>]+>", "", LINK.sub(r"\1", title)).lower()
    return re.sub(r"[^\w\- ]", "", t).replace(" ", "-")


def anchor(path: str, sec: Section) -> str:
    """The node's anchor. research_graph checks a fragment that starts with a date against the file's '## <date>'
    headings (the ADR anchors), so such a slug takes GitHub's own id form, user-content-<slug>."""
    if not sec.slug:
        return f"{path}#top"
    return f"{path}#{'user-content-' if DATED.match(sec.slug) else ''}{sec.slug}"


def short_key(title: str) -> str:
    """A heading's number (3.7), else its words in ASCII joined by -, 40 characters at most."""
    m = NUMBER.match(title.strip())
    if m:
        return m.group(1)
    ascii_ = unicodedata.normalize("NFKD", LINK.sub(r"\1", title)).encode("ascii", "ignore").decode().lower()
    out = ""
    for w in re.findall(r"[a-z0-9]+", ascii_):
        if out and len(out) + 1 + len(w) > 40:
            break
        out = f"{out}-{w}" if out else w[:40]
    return out or "section"


def sections(path: str, text: str) -> list[Section]:
    """The sections of a doc: cut at its headings of level 1 and 2 (3 for a spec), outside code fences; what precedes
    the first heading belongs to the first section. GitHub's anchors count every heading for their -1, -2 suffixes."""
    depth = 3 if is_spec(path) else 2
    lines = text.splitlines()
    cut, slugs, keys, fence = [], {}, {}, False
    for i, line in enumerate(lines):
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
            continue
        m = None if fence else HEADING.match(line)
        if not m:
            continue
        title = m.group(2).strip()
        slug = gh_slug(title)
        n = slugs.get(slug, 0)
        slugs[slug] = n + 1
        if len(m.group(1)) <= depth:
            key = short_key(title)
            k = keys.get(key, 0)
            keys[key] = k + 1
            cut.append((i, title, f"{slug}-{n}" if n else slug, f"{key}-{k + 1}" if k else key))
    if not cut:
        return [Section(path, path, "", "", text)]
    out = []
    for j, (i, title, slug, key) in enumerate(cut):
        end = cut[j + 1][0] if j + 1 < len(cut) else len(lines)
        out.append(Section(path, title, slug, key, "\n".join(lines[0 if j == 0 else i:end])))
    return out


def resolve(tree: inventory.Tree, token: str, doc: str = "") -> list[str]:
    """The repo files a path written in a doc stands for: itself, the file next to the doc, else the files whose path
    ends with it (three at most); a bare file name only when one file has it (never __init__.py or conftest.py)."""
    tok = token.replace("\\", "/")
    tok = tok[2:] if tok.startswith("./") else tok
    if tree.has(tok):
        return [tok]
    if "/" in doc:
        here = inventory._norm(f"{posixpath.dirname(doc)}/{tok}")
        if tree.has(here):
            return [here]
    base = tok.rsplit("/", 1)[-1]
    if "/" in tok:
        cands = [p for p in tree.by_base(base) if p.endswith("/" + tok)]
        return cands if len(cands) <= 3 else []
    if base.startswith("__") or base == "conftest.py":   # a kind of file in prose (an __init__.py), not one file
        return []
    cands = tree.by_base(base)
    return cands if len(cands) == 1 and cands[0].rsplit("/", 1)[-1] == base else []


def _tokens(text: str) -> set[str]:
    out = set()
    for t in TOKEN.findall(text):
        t = t.rstrip(".:/-")
        out.add(t)
        out.update(x.rstrip(".:-") for x in t.split("/"))
    return out


def _folder_named(folder: str, text: str) -> bool:
    return re.search(rf"(?<![\w./-]){re.escape(folder)}/?(?![\w./-])", text) is not None


# --- what a graph node stands for in the repo ---

@dataclass
class Code:
    files: set = field(default_factory=set)
    folders: set = field(default_factory=set)
    symbols: dict = field(default_factory=dict)   # a file only symbol CodeRefs name -> those symbols
    names: set = field(default_factory=set)       # the node's aliases: a doc keeps a renamed node's old id


def _anchor_file(node: dict) -> str:
    return str(node.get("anchor") or "").split("#", 1)[0]


def hook_scripts(tree: inventory.Tree, node: dict) -> set[str]:
    """A Hook node's scripts: the commands of the hooks.json event its anchor names (hooks.json#<event>) whose file
    name its title names or whose stem is a part of its id; the event's one script when none is named."""
    path, _, event = str(node.get("anchor") or "").partition("#")
    if not path.endswith("hooks.json") or not tree.has(path):
        return set()
    try:
        data = json.loads(tree.text(path) or "{}")
    except ValueError:
        return set()
    root = posixpath.dirname(posixpath.dirname(path))
    scripts = set()
    for command in _hook_commands(data, event):
        for tok in inventory.FILE_REF.findall(command):
            tok = tok.replace("\\", "/")
            full = f"{root}/{tok}" if root else tok
            scripts.update([full] if tree.has(full) else resolve(tree, tok))
    return _named_scripts(scripts, node)


def _hook_commands(data, event: str):
    """The commands of a hooks.json's hooks for ``event`` (any case), '' for a hook that is not an object."""
    for ev, groups in ((data.get("hooks") or {}) if isinstance(data, dict) else {}).items():
        if ev.lower() != event.lower() or not isinstance(groups, list):
            continue
        for g in groups:
            for h in (g.get("hooks") or []) if isinstance(g, dict) else []:
                yield str(h.get("command", "")) if isinstance(h, dict) else ""


def _named_scripts(scripts: set[str], node: dict) -> set[str]:
    """The scripts a Hook node's title names by file name or whose stem is a part of its id; its one script when
    none is named."""
    title, nid = str(node.get("title", "")), f"-{node.get('id', '')}-"
    named = {s for s in scripts if re.search(rf"(?<![\w.-]){re.escape(s.rsplit('/', 1)[-1])}(?![\w-])", title)
             or f"-{s.rsplit('/', 1)[-1].rsplit('.', 1)[0]}-" in nid}
    return named or (scripts if len(scripts) == 1 else set())


def code_ref_target(tree: inventory.Tree, repo: str, cid: str) -> tuple[str, str]:
    """(file, symbol) of a CodeRef of this repo (src/<path>, else <path>; symbol '' for a whole file), ('', '') for
    another repo's or a malformed id."""
    try:
        r, path, sym = inventory.parse_code_ref(cid)
    except ValueError:
        return "", ""
    if r.lower() != repo.lower():
        return "", ""
    return (f"src/{path}" if tree.has(f"src/{path}") else path), sym


def code_ref_file(tree: inventory.Tree, repo: str, cid: str) -> str:
    """The file of a CodeRef of this repo (src/<path>, else <path>), '' for another repo's or a malformed id."""
    return code_ref_target(tree, repo, cid)[0]


def refs_code(tree: inventory.Tree, repo: str, refs: set[str]) -> Code:
    """The files of a node's CodeRefs of this repo; ``symbols``: a file only symbol CodeRefs name -> those symbols."""
    out, whole = Code(), set()
    for f, sym in (code_ref_target(tree, repo, r) for r in refs):
        if not f:
            continue
        out.files.add(f)
        if sym:
            out.symbols.setdefault(f, set()).add(sym)
        else:
            whole.add(f)
    out.symbols = {f: s for f, s in out.symbols.items() if f not in whole}
    return out


def node_code(tree: inventory.Tree, repo: str, node: dict, refs: set[str] = frozenset(),
              home: inventory.Tree | None = None) -> Code:
    """What a node stands for in the repo: a Hook's scripts, a Skill's or a Plugin's files and folder, and the files of
    the CodeRefs it is implemented_by (``refs``). A CodeRef stands for nothing itself: research_graph refuses any edge
    from it, and any edge into it but implemented_by. ``home``: the tree of the repo that holds the store, when
    ``tree`` is another repo's; an anchor names a file of ``home``, so a Hook's scripts are found in ``tree`` by their
    hooks/<name> (the store's repo renders them from that repo's sources), and a Skill or a Plugin stands for nothing
    there."""
    t, af = node.get("type"), _anchor_file(node)
    out = refs_code(tree, repo, refs)
    out.names = {a for a in aliases.of(node.get("props")) if "-" in a}
    if home is not None:
        if t == "Hook":
            out.files |= {f for s in hook_scripts(home, node) for f in resolve(tree, "hooks/" + s.rsplit("/", 1)[-1])}
        return out
    if t == "Hook":
        out.files |= hook_scripts(tree, node)
    elif t == "Skill" and af and tree.has(af):
        out.files.add(af)
        out.folders.add(posixpath.dirname(af))
    elif t == "Plugin" and af and tree.has(af):
        folder = posixpath.dirname(af)
        out.files.add(af)
        out.folders |= {posixpath.dirname(folder) if folder.endswith(".claude-plugin") else folder} - {""}
    return out


# --- tests ---

def cases(tree: inventory.Tree, path: str) -> tuple[str, int, str]:
    """(framework, cases, first docstring line) of a test module, read statically."""
    text = tree.text(path) or ""
    if path.endswith(".py"):
        mod = inventory._parse(tree.key(path) or f"{tree.repo}:{path}", text)
        if mod is None:
            return "pytest", 0, ""
        return "pytest", _pytest_cases(mod), (ast.get_docstring(mod) or "").strip().split("\n", 1)[0]
    if path.endswith(".ps1"):
        return ("pester" if path.endswith(".Tests.ps1") else "powershell"), len(PESTER_IT.findall(text)), ""
    if path.endswith(".sh"):
        return "shell", 0, ""
    return "js", len(JS_CASE.findall(text)), ""


def _is_test(x: ast.AST) -> bool:
    return isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef)) and x.name.startswith("test")


def _pytest_cases(mod: ast.Module) -> int:
    """A pytest module's cases: its test functions, and the test methods of its Test classes without __init__."""
    n = 0
    for s in mod.body:
        if _is_test(s):
            n += 1
        elif isinstance(s, ast.ClassDef) and s.name.startswith("Test") \
                and not any(isinstance(b, ast.FunctionDef) and b.name == "__init__" for b in s.body):
            n += sum(1 for b in s.body if _is_test(b))
    return n


def _pyproject_testpaths(tree: inventory.Tree):
    """[tool.pytest.ini_options] testpaths of pyproject.toml as written (None when it has none or does not parse)."""
    try:
        return (((inventory.tomllib.loads(tree.text("pyproject.toml") or "").get("tool") or {}).get("pytest")
                 or {}).get("ini_options") or {}).get("testpaths")
    except inventory.tomllib.TOMLDecodeError:
        return None


def testpaths(tree: inventory.Tree) -> list[str]:
    """pytest's testpaths: [tool.pytest.ini_options] of pyproject.toml, else pytest.ini, setup.cfg or tox.ini."""
    if tree.has("pyproject.toml") and inventory.tomllib is not None:
        got = _pyproject_testpaths(tree)
        if got:
            return [inventory._norm(x) for x in ([got] if isinstance(got, str) else got)]
    for f in ("pytest.ini", "setup.cfg", "tox.ini"):
        m = TESTPATHS.search(tree.text(f) or "") if tree.has(f) else None
        if m:
            return [inventory._norm(x) for x in m.group(1).split()]
    return []


RUN_M = re.compile(r"""(?:(?<![\w-])-m[ \t]+|["']-m["'][ \t]*,[ \t]*["']|run_module\([ \t]*["'])"""
                   r"([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)")


def _module(dotted: str, idx: inventory.Index) -> str:
    """The longest prefix of a dotted name that is a module of the index ('' when none)."""
    parts = dotted.split(".")
    return next((".".join(parts[:k]) for k in range(len(parts), 0, -1) if ".".join(parts[:k]) in idx.modules), "")


def imports_of(rf: inventory.RepoFacts, idx: inventory.Index | None) -> dict[str, set]:
    """Module path -> the Python tests that import it (their own import statements, fixtures left out: ``import
    p.m``, ``from p import m``, ``from p.m import x``) or run it (``-m p.m``, ``"-m", "p.m"``, ``run_module("p.m")``);
    not their closure, and not a dotted name a string or a comment holds."""
    out: dict[str, set] = {}
    if rf.evidence is None or idx is None:
        return out
    for t, (imps, _, _) in rf.evidence.per_test.items():
        mods = set()
        for mod, names in imps:
            explicit = [f"{mod}.{n}" for n in names if f"{mod}.{n}" in idx.modules]
            mods.update(explicit or [_module(mod, idx)])
        mods.update(_module(m, idx) for m in RUN_M.findall(inventory.without_fixtures(rf.tree.text(t) or "")))
        for d in mods - {""}:
            repo, path = idx.modules[d]
            if repo == rf.name:
                out.setdefault(path, set()).add(t)
    return out


def names_symbol(rf: inventory.RepoFacts, test: str, symbols: set[str], exact: bool = False) -> bool:
    """A test of a file counts for a CodeRef of one of its symbols when its text names the symbol (its last part, as
    a word, any case) or, unless ``exact``, each word of it, a cmd_ prefix (a subcommand's handler) left out:
    main(["record", "ddr"]) for cmd_record_ddr, a "production" path for check_production. A test that is not Python
    passes: what runs the file runs its symbols."""
    per = rf.evidence.per_test.get(test) if rf.evidence is not None else None
    if per is None:
        return True
    words = per[2] | {w for x in per[2] for w in re.split(r"[_-]+", x) if w}
    for sym in symbols:
        last = sym.rsplit(".", 1)[-1].lower()
        parts = [w for w in last.split("_") if w]
        if last in words or not exact and all(w in words for w in parts[parts[:1] == ["cmd"]:]):
            return True
    return False


def code_tests(rf: inventory.RepoFacts, c: Code, tests_of: dict, imported: dict, cov: dict | None) -> set[str]:
    """The test modules of a node's code: per file, brain audit's evidence and the tests that import it. A symbol
    CodeRef keeps those that name it; when the coverage summary knows the symbol (it measured it, with test contexts),
    those of its tests the contexts saw run it, those that name it outright, and those the summary never saw (added
    since), by the names rule. A symbol the summary does not know (added or renamed since) keeps the names rule."""
    got: set[str] = set()
    seen = set((cov or {}).get("test_modules") or ())
    for p in c.files:
        ts = tests_of.get(p, set()) | imported.get(p, set())
        if p not in c.symbols:
            got |= ts
            continue
        for sym in c.symbols[p]:
            if not testcov.known(cov, p, sym):
                got |= {t for t in ts if names_symbol(rf, t, {sym})}
                continue
            ran = testcov.ran(cov, p, sym)
            got |= {t for t in ts if t in ran or names_symbol(rf, t, {sym}, exact=True)
                    or (t not in seen and names_symbol(rf, t, {sym}))}
    return got


def script_tests(u: inventory.Unit, rf: inventory.RepoFacts, idx: inventory.Index, mod_ev: dict) -> set[str]:
    """The tests of a script, as brain audit's test.script finds them: those named after it or that run it, else
    those of the module it is a shim of (a .py of 20 lines or fewer)."""
    via, tests = inventory.script_evidence(u, rf.evidence)
    if via:
        return set(tests)
    shim = inventory.shim_target(u, rf, idx)
    if shim and shim[0] == rf.name and mod_ev.get(shim[1], ("", []))[0] not in WEAK:
        return set(mod_ev[shim[1]][1])
    return set()


# --- workflows ---

def _args(text: str) -> list[str]:
    return [a.strip("'\"") for a in text.split() if not a.startswith("-")]


# --- the derivation ---

@dataclass
class Links:
    nodes: list[dict]
    edges: list[dict]
    docs: dict[str, list[str]]       # doc or spec path -> its Doc node ids
    specs: dict[str, str]            # spec path -> the Spec node anchored at it ('' when none)
    tests: dict[str, str]            # test module path -> its Test node id
    covers: dict[str, list[str]]     # test module path -> the units it covers
    documented: set[str]             # the Doc ids some node is documented_in
    tested: set[str]                 # the Test ids some node is tested_by
    missing: list[str] = field(default_factory=list)   # the project's repos a CodeRef names, not on this machine
    kept: tuple[int, int] = (0, 0)   # their previous nodes and edges, kept from the generated files (brain.partial)
    behind: list[str] = field(default_factory=list)   # "<repo>: its main here is N behind origin's ...", said by sync


def store_nodes(tree: inventory.Tree, store: str) -> list[dict]:
    """The nodes of a store held in a tree (``store``: its folder in the repo), this generator's own left out."""
    pre = f"{store}/nodes/"
    files = sorted(p for p in tree.files if p.startswith(pre) and p.endswith(".yaml") and "/" not in p[len(pre):]
                   and p[len(pre):] != GENERATED)
    tree.prefetch(files)
    out = []
    for f in files:
        data = inventory._load_yaml(tree, f)
        out += [n for n in data if isinstance(n, dict) and n.get("id")] if isinstance(data, list) else []
    return out


def store_edges(tree: inventory.Tree, store: str) -> list[dict]:
    """The edges of a store held in a tree (edges.yaml and edges/*.yaml), this generator's own left out."""
    pre = f"{store}/edges/"
    files = [f"{store}/edges.yaml"] * tree.has(f"{store}/edges.yaml") + sorted(
        p for p in tree.files if p.startswith(pre) and p.endswith(".yaml") and "/" not in p[len(pre):]
        and p[len(pre):] != GENERATED)
    tree.prefetch(files)
    out = []
    for f in files:
        data = inventory._load_yaml(tree, f)
        out += [e for e in data if isinstance(e, dict)] if isinstance(data, list) else []
    return out


def _title(text: str, n: int = 100) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 1] + "…"


@dataclass
class _Draft:
    """What the derivation builds as it goes: the nodes and the edges of one repo, and the anchor fields of a node
    that stands in another repo (``at``)."""
    repo: str
    at: dict
    nodes: list[dict] = field(default_factory=list)
    edges: list[dict] = field(default_factory=list)

    def edge(self, src: str, dst: str, etype: str) -> None:
        self.edges.append({"from": src, "to": dst, "type": etype})


def _hand(tree: inventory.Tree, store: str, hand: list[dict] | None,
          hand_edges: list[dict] | None) -> tuple[list[dict], dict[str, set]]:
    """The store's nodes this generator does not write, and each one's implemented_by targets."""
    hand = store_nodes(tree, store) if hand is None else hand
    hand = [n for n in hand if n.get("type") not in TYPES]
    refs: dict[str, set] = {}
    for e in store_edges(tree, store) if hand_edges is None else hand_edges:
        if e.get("type") == "implemented_by":
            refs.setdefault(str(e.get("from")), set()).add(str(e.get("to")))
    return hand, refs


def _names_code(nid: str, c: Code, path: str, sec_text: str, toks: set[str], files: set[str], ids: set[str]) -> bool:
    """Whether a section of the doc at ``path`` documents the node ``nid`` (its code ``c``): it names the node's id,
    one of its files, or one of its folders (the doc sits in it, or the section names it, from the doc's folder
    too)."""
    if (nid in ids and nid in toks) or c.names & toks or c.files & files:
        return True
    here = posixpath.dirname(path)
    return any(path.startswith(f + "/") or _folder_named(f, sec_text)
               or (here and f.startswith(here + "/") and _folder_named(f[len(here) + 1:], sec_text))
               for f in c.folders)


def _doc_section(d: _Draft, tree: inventory.Tree, path: str, sec: Section, own: str, code: dict[str, Code],
                 ids: set[str], documented: set[str]) -> str:
    """One section's Doc node, its part_of edge to the spec anchored at the doc (``own``), and the documented_in
    edges of the nodes it documents; returns its id."""
    did = f"doc:{d.repo}:{path}" + (f"::{sec.key}" if sec.key else "")
    named = sorted({f for tok in PATH_REF.findall(sec.text) for f in resolve(tree, tok, path)})
    props = {"paths": named} if named else {}
    d.nodes.append({"id": did, "type": "Doc", "status": "active",
                    "title": _title(f"{path} § {sec.title}" if sec.key else path), **d.at,
                    "anchor": anchor(path, sec), **({"props": props} if props else {})})
    if own:
        d.edge(did, own, "part_of")
    toks, files = _tokens(sec.text), set(named)
    for nid, c in code.items():
        if nid != own and _names_code(nid, c, path, sec.text, toks, files, ids):
            d.edge(nid, did, "documented_in")
            documented.add(did)
    return did


def _specs(hand: list[dict], doc_paths: list[str]) -> dict[str, str]:
    """Spec path -> the Spec node anchored at it ('' when none)."""
    spec_of = {_anchor_file(n): str(n["id"]) for n in hand if n.get("type") == "Spec" and _anchor_file(n)}
    return {p: spec_of.get(p, "") for p in doc_paths if is_spec(p)}


def _docs(d: _Draft, tree: inventory.Tree, hand: list[dict], code: dict[str, Code],
          home: inventory.Tree | None) -> tuple[dict[str, list[str]], dict[str, str], set[str]]:
    """The Doc nodes of the repo's docs and specs, one per section: (doc path -> its Doc ids, spec path -> the Spec
    node anchored at it, the Doc ids some node is documented_in). In another repo (``home``) a spec is a doc."""
    doc_paths = sorted(p for p in tree.files if inventory.is_doc(p) or is_spec(p))
    tree.prefetch(doc_paths)
    docs: dict[str, list[str]] = {}
    specs = {} if home is not None else _specs(hand, doc_paths)
    ids = {str(n["id"]) for n in hand if "-" in str(n["id"]) or ":" in str(n["id"])}
    documented: set[str] = set()
    for path in doc_paths:
        for sec in sections(path, tree.text(path) or ""):
            docs.setdefault(path, []).append(
                _doc_section(d, tree, path, sec, specs.get(path, ""), code, ids, documented))
    return docs, specs, documented


def _unit_tests(rf: inventory.RepoFacts, idx: inventory.Index | None,
                mod_ev: dict) -> tuple[dict[str, set], dict[str, set]]:
    """(test module -> the units it covers, unit -> its tests): a module's by its evidence (a weak one counts
    none), a script's as brain audit's test.script finds them."""
    covers: dict[str, set] = {t: set() for t in rf.tests}
    tests_of: dict[str, set] = {}
    for u in rf.units:
        if u.kind == "module":
            via, ts = mod_ev.get(u.path, ("", []))
            got = set(ts) if via not in WEAK else set()
        elif u.kind == "script":
            got = script_tests(u, rf, idx, mod_ev) if rf.evidence is not None else set()
        else:
            continue
        tests_of.setdefault(u.path, set()).update(got)
        for t in got:
            covers.setdefault(t, set()).add(u.path)
    return covers, tests_of


def _named_files(rf: inventory.RepoFacts, idx: inventory.Index | None, mod_ev: dict, code: dict[str, Code],
                 covers: dict[str, set], tests_of: dict[str, set]) -> None:
    """The files a node's CodeRefs name that are no unit of the audit (a script under docs/, a saved workflow's
    JavaScript, a script outside scripts/ and hooks/): their tests as a script's, those named after it or that run it
    by its path (a process, runpy, a spec_from_file_location), added to ``tests_of`` and ``covers``. Never a test
    module, a module of the package roots or a unit (a module whose evidence is weak keeps none)."""
    if rf.evidence is None:
        return
    mods = set(rf.modules.values())
    for f in sorted({f for c in code.values() for f in c.files}):
        if f in tests_of or f in mods or f in rf.tests or not rf.tree.has(f):
            continue
        got = script_tests(inventory.Unit(rf.name, f, "script", f.rsplit("/", 1)[-1]), rf, idx, mod_ev)
        tests_of[f] = got
        for t in got:
            covers.setdefault(t, set()).add(f)


def _parent(folders: list[str], path: str) -> str:
    """The nearest folder above ``path`` that holds test modules ('' when none)."""
    d = posixpath.dirname(path)
    while d:
        if d in folders:
            return d
        d = posixpath.dirname(d)
    return ""


def _test_module(d: _Draft, tree: inventory.Tree, t: str, tid: str, covered: set[str] | None,
                 stats: dict[str, list]) -> None:
    """A test module's Test node and its part_of edge to its folder; its cases counted in every folder above."""
    fw, n, doc = cases(tree, t)
    props = {"framework": fw, "cases": n}
    if covered:
        props["covers"] = sorted(covered)
    d.nodes.append({"id": tid, "type": "Test", "status": "active",
                    "title": _title(f"{t}: {doc}" if doc else t), **d.at, "anchor": f"{t}#tests", "props": props})
    f = posixpath.dirname(t)
    if not f:
        return
    d.edge(tid, f"test:{d.repo}:{f}", "part_of")
    while f:
        if f in stats:
            stats[f][0] += 1
            stats[f][1] += n
        f = posixpath.dirname(f)


def _tests(d: _Draft, tree: inventory.Tree, rf: inventory.RepoFacts,
           covers: dict[str, set]) -> tuple[list[str], dict[str, str]]:
    """The Test nodes of the test modules and of the folders that hold them, with their part_of edges: (those
    folders, test module -> its Test id)."""
    folders = sorted({posixpath.dirname(t) for t in rf.tests} - {""})
    tests = {t: f"test:{d.repo}:{t}" for t in rf.tests}
    stats: dict[str, list] = {f: [0, 0] for f in folders}
    for t in rf.tests:
        _test_module(d, tree, t, tests[t], covers.get(t), stats)
    for f in folders:
        d.nodes.append({"id": f"test:{d.repo}:{f}", "type": "Test", "status": "active",
                        "title": f"{f}/: {stats[f][0]} test module(s), {stats[f][1]} test(s)", **d.at,
                        "anchor": f"{f}#tests", "props": {"modules": stats[f][0], "cases": stats[f][1]}})
        up = _parent(folders, f)
        if up:
            d.edge(f"test:{d.repo}:{f}", f"test:{d.repo}:{up}", "part_of")
    return folders, tests


def _tested_by(d: _Draft, rf: inventory.RepoFacts, code: dict[str, Code], tests: dict[str, str],
               tests_of: dict[str, set], imported: dict[str, set], cov: dict | None) -> set[str]:
    """The tested_by edges from the nodes that stand for code to the tests of that code; returns the Test ids."""
    tested: set[str] = set()
    for nid, c in code.items():
        for t in sorted(code_tests(rf, c, tests_of, imported, cov)):
            if t in tests:
                d.edge(nid, tests[t], "tested_by")
                tested.add(tests[t])
    return tested


@dataclass
class _Suite:
    """The repo's tests as a workflow's runner names them: test module -> Test id, the folders that hold them."""
    repo: str
    tests: dict[str, str]
    folders: list[str]

    def targets(self, args: list[str], wd: str, pester: bool) -> set[str]:
        """The Test ids a runner's arguments name, from the working directory ``wd``: a module, a folder, or the
        modules under a path (only the Pester ones for Invoke-Pester)."""
        out = set()
        for a in args:
            a = inventory._norm(posixpath.join(wd, a.split("::", 1)[0].split("[", 1)[0])) if a else ""
            if a in self.tests:
                out.add(self.tests[a])
            elif a in self.folders:
                out.add(f"test:{self.repo}:{a}")
            elif a:
                out.update(self.tests[t] for t in self.tests if t.startswith(a + "/")
                           and (t.endswith(".Tests.ps1") or not pester))
        return out

    def pytest_default(self, default: list[str]) -> set[str]:
        """What a bare pytest runs: the testpaths of the repo's config, else the top test folders and modules."""
        tops = [f for f in self.folders if not _parent(self.folders, f)] + [
            t for t in self.tests if "/" not in t and t.endswith(".py")]
        return self.targets(default, "", False) or {f"test:{self.repo}:{t}" if t in self.folders else self.tests[t]
                                                    for t in tops}


def _step_runs(suite: _Suite, step, wd1: str, default: list[str]) -> set[str]:
    """The Test ids one step of a job runs: its pytest and Invoke-Pester calls (bare, the default ones)."""
    run = step.get("run") if isinstance(step, dict) else None
    if not isinstance(run, str):
        return set()
    wd = inventory._norm(str(step.get("working-directory") or wd1))
    runs: set[str] = set()
    for m in PYTEST.finditer(run):
        runs |= suite.targets(_args(m.group(1)), wd, False) or suite.pytest_default(default)
    for m in PESTER.finditer(run):
        runs |= suite.targets(_args(m.group(1)), wd, True) or {
            tid for t, tid in suite.tests.items() if t.endswith(".Tests.ps1")}
    return runs


def _working_dir(block: dict, inherited: str = "") -> str:
    """A workflow's or a job's defaults.run.working-directory, else ``inherited``."""
    return str((((block.get("defaults") or {}).get("run") or {}).get("working-directory")) or inherited)


def _workflow(d: _Draft, wf: str, data: dict, suite: _Suite, default: list[str]) -> None:
    """One workflow's Workflow nodes, one per job, and the runs edges to the tests each job runs."""
    on = data.get("on", data.get(True))
    triggers = [on] if isinstance(on, str) else list(on) if isinstance(on, (list, dict)) else []
    name = str(data.get("name") or posixpath.basename(wf).rsplit(".", 1)[0])
    wd0 = _working_dir(data)
    for job_id, job in data["jobs"].items():
        if not isinstance(job, dict):
            continue
        wid = f"workflow:{d.repo}:{wf}::{job_id}"
        props = {k: v for k, v in (("triggers", ", ".join(map(str, triggers))),
                                   ("runs_on", str(job.get("runs-on") or ""))) if v}
        d.nodes.append({"id": wid, "type": "Workflow", "status": "active",
                        "title": _title(f"{name}: {job.get('name') or job_id}"), **d.at,
                        "anchor": f"{wf}#{job_id}", **({"props": props} if props else {})})
        wd1 = _working_dir(job, wd0)
        runs: set[str] = set()
        for step in job.get("steps") or []:
            runs |= _step_runs(suite, step, wd1, default)
        for t in sorted(runs):
            d.edge(wid, t, "runs")


def _workflows(d: _Draft, tree: inventory.Tree, suite: _Suite) -> None:
    """The Workflow nodes of the repo's GitHub workflows (one per job) and the tests each job runs."""
    default = testpaths(tree)
    for wf in sorted(p for p in tree.files if p.startswith(WORKFLOWS) and p.endswith((".yml", ".yaml"))
                     and "/" not in p[len(WORKFLOWS):]):
        data = inventory._load_yaml(tree, wf)
        if isinstance(data, dict) and isinstance(data.get("jobs"), dict):
            _workflow(d, wf, data, suite, default)


def _one_per_pair(edges: list[dict]) -> list[dict]:
    """The edges sorted, one per node pair (the first type in order wins)."""
    seen, unique = set(), []
    for e in sorted(edges, key=lambda e: (e["from"], e["to"], e["type"])):
        if (e["from"], e["to"]) not in seen:
            seen.add((e["from"], e["to"]))
            unique.append(e)
    return unique


def derive(tree: inventory.Tree, repo: str, store: str = "notes/graph", rf: inventory.RepoFacts | None = None,
           idx: inventory.Index | None = None, mod_ev: dict | None = None, cfg=None,
           hand: list[dict] | None = None, hand_edges: list[dict] | None = None,
           home: inventory.Tree | None = None) -> Links:
    """The Doc, Test and Workflow nodes of a repo and their edges. ``rf``, ``idx`` and ``mod_ev`` (module path ->
    (via, tests)) are brain audit's when it calls; else they are collected for this repo alone (``cfg``: its
    projects.Repo, for its package roots and waivers). ``hand`` and ``hand_edges``: the store's other nodes and
    edges (default: read from the tree). ``home``: the tree of another repo of the project that holds the store
    (``hand`` and ``hand_edges`` read from it): the nodes stand for this repo's code through their CodeRefs and a
    Hook's rendered scripts (node_code), and no Spec node anchors this repo's specs."""
    if rf is None:
        rf = inventory.collect(tree, repo, getattr(cfg, "lang", "py"), getattr(cfg, "roots", None),
                               getattr(cfg, "waive", None))
        idx = inventory.Index.build({repo: rf})
        mod_ev = inventory.unit_evidence(rf, idx, idx.top_packages())
    mod_ev = mod_ev or {}
    d = _Draft(repo, {} if home is None else {"repo": repo})   # another repo's node: its anchor is a path of that repo
    hand, refs = _hand(tree, store, hand, hand_edges)
    code = {str(n["id"]): node_code(tree, repo, n, refs.get(str(n["id"]), set()), home) for n in hand
            if n.get("type") != "CodeRef"}
    docs, specs, documented = _docs(d, tree, hand, code, home)
    covers, tests_of = _unit_tests(rf, idx, mod_ev)
    _named_files(rf, idx, mod_ev, code, covers, tests_of)
    folders, tests = _tests(d, tree, rf, covers)
    cov = testcov.load(home if home is not None else tree, store, repo)
    tested = _tested_by(d, rf, code, tests, tests_of, imports_of(rf, idx), cov)
    _workflows(d, tree, _Suite(repo, tests, folders))
    d.nodes.sort(key=lambda n: n["id"])
    return Links(d.nodes, _one_per_pair(d.edges), docs, specs, tests, {t: sorted(c) for t, c in covers.items()},
                 documented, tested)


# --- the store ---

def applies(store: Path) -> bool:
    """A store whose schema has a Doc, Test or Workflow type takes the generated links."""
    try:
        return bool(set(graph.load_schema(store).get("node_types") or []) & set(TYPES))
    except (OSError, ValueError):
        return False


def render(lk: Links) -> tuple[str, str]:
    nodes = HEAD + ("".join(graph.render_node(n) for n in lk.nodes) if lk.nodes else "[]\n")
    edges = HEAD + ("".join(graph.render_edge(e) for e in lk.edges) if lk.edges else "[]\n")
    return nodes, edges


def _where(root: Path, store: Path) -> tuple[Path, str]:
    """(the repo's top folder, the store's folder in it) for a store inside ``root``'s git checkout."""
    top = Path(inventory.git(root, "rev-parse", "--show-toplevel").strip()).resolve()
    try:
        rel = store.resolve().relative_to(top).as_posix()
    except ValueError as exc:
        raise inventory.AuditError(f"{store} is not inside the checkout {top}") from exc
    return top, rel


def coded_repos(hand: list[dict]) -> set[str]:
    """The repos the store's active CodeRefs name (lowercase)."""
    out = set()
    for n in hand:
        if n.get("type") == "CodeRef" and n.get("status", "active") == "active":
            try:
                out.add(inventory.parse_code_ref(str(n["id"]))[0].lower())
            except ValueError:
                continue
    return out


_HELD: dict[str, str] | None = None   # held(): another repo's checkout -> the commit its first reading found


@contextlib.contextmanager
def held():
    """Within it, each of the project's other repos is read at one commit, the one its first reading found: a sync and
    the check that follows it in one run judge the same links, though the clone is pulled meanwhile (the merger pulls
    it right after a merge; wi-brain-sync-render-before-links). The next run reads the new tip."""
    global _HELD
    was = _HELD
    _HELD = {} if was is None else was
    try:
        yield
    finally:
        _HELD = was


def _commit_read(path: Path, ref: str) -> str:
    """The revision another repo's ``ref`` is read at: the commit :func:`held` keeps for its checkout, else ``ref``."""
    if _HELD is None:
        return ref
    key = path.resolve().as_posix()
    if key not in _HELD:
        _HELD[key] = inventory.git(path, "rev-parse", "--verify", ref).strip()
    return _HELD[key]


def other_trees(cfgs: list, own: str, named: set[str],
                behind: list[str] | None = None) -> tuple[list[tuple[str, inventory.Tree, object]], list[str]]:
    """The project's other repos (``cfgs``: projects.Repo) that a CodeRef of the store names, each at the commit
    brain audit reads (its default branch's tip, HEAD in a linked worktree; a default branch behind origin's is said in
    ``behind``), and the names of those whose checkout is not on this machine (their links are kept from the generated
    files: :func:`for_store`)."""
    got, missing = [], []
    for c in cfgs:
        if c.name == own or c.name not in named:
            continue
        if not (c.path / ".git").exists():
            missing.append(c.name)
            continue
        ref, branch = inventory.reading_ref(c.path)
        if behind is not None:
            behind += _behind(c.path, ref, branch, c.name)
        got.append((c.name, inventory.git_tree(c.path, _commit_read(c.path, ref), branch), c))
    return got, missing


def _behind(path: Path, ref: str, branch: str, name: str) -> list[str]:
    """One line when the local default branch ``ref`` is behind ``origin/<branch>`` (a clone fetched, not pulled):
    the links derived from it drop what main holds since. Read as it is (research_graph check reads the anchors in that
    checkout), said so that the clone is pulled first; no fetch (origin's tip of the last one). [] otherwise, and for a
    linked worktree's HEAD (a branch's own work)."""
    if not ref.startswith("refs/heads/"):
        return []
    remote = f"refs/remotes/origin/{branch}"
    try:
        if not inventory.git(path, "rev-parse", "--verify", "-q", remote, allow=(0, 1)).strip():
            return []
        late = inventory.git(path, "rev-list", "--count", f"{ref}..{remote}").strip()
    except inventory.AuditError:
        return []
    if late.isdigit() and int(late):
        return [f"{name}: its {branch} here is {late} commit(s) behind origin/{branch}: its links are derived from it "
                f"and may drop what {branch} holds since (git pull in {path.name}, then brain sync)"]
    return []


def anchor_roots(cfgs: list, own: str) -> dict[str, Path]:
    """The checkouts of the project's other repos (``cfgs``: projects.Repo, their paths read from the root, else from
    its main checkout) that are on this machine: where research_graph check reads the anchors of their nodes."""
    return {c.name: c.path for c in cfgs if c.name != own and (c.path / ".git").exists()}


def merge(parts: list[Links]) -> Links:
    """The links of several repos as one (node ids carry their repo, so they never collide)."""
    seen, edges = set(), []
    for e in sorted((e for lk in parts for e in lk.edges), key=lambda e: (e["from"], e["to"], e["type"])):
        if (e["from"], e["to"]) not in seen:
            seen.add((e["from"], e["to"]))
            edges.append(e)
    out = Links(sorted((n for lk in parts for n in lk.nodes), key=lambda n: n["id"]), edges, {}, {}, {}, {}, set(),
                set())
    for lk in parts:
        out.docs.update(lk.docs)
        out.specs.update(lk.specs)
        out.tests.update(lk.tests)
        out.covers.update(lk.covers)
        out.documented |= lk.documented
        out.tested |= lk.tested
    return out


def for_store(root: Path, store: Path, repo: str, cfg=None, cfgs: list | None = None) -> Links:
    """The derivation from the working tree (tracked and untracked files, not ignored) of the checkout that holds
    ``store``; with ``cfgs`` (the project's repos), also of each other repo a CodeRef of the store names, at its
    committed state (their Doc, Test and Workflow nodes, the tested_by and documented_in edges from the nodes that
    stand for their code). A repo whose checkout is missing here is left out (``missing``)."""
    top, rel = _where(root, store)
    tree = inventory.work_tree(top)
    lk = derive(tree, repo, rel, cfg=cfg)
    if not cfgs:
        return lk
    hand, hand_edges = store_nodes(tree, rel), store_edges(tree, rel)
    behind: list[str] = []
    others, missing = other_trees(cfgs, repo, coded_repos(hand), behind)
    out = merge([lk] + [derive(t, name, rel, cfg=c, hand=hand, hand_edges=hand_edges, home=tree)
                        for name, t, c in others])
    if missing:   # a repo not on this machine keeps its previous links, never dropped (wi-brain-refresh-missing-repo)
        from . import partial
        previous = tuple(_generated(f) for f in files(store))
        nodes, edges = partial.keep_previous(previous, missing, {n["id"] for n in out.nodes},
                                             {str(n["id"]) for n in hand})
        if nodes or edges:
            out = merge([out, Links(nodes, edges, {}, {}, {}, {}, set(), set())])
            out.kept = (len(nodes), len(edges))
    out.missing, out.behind = missing, behind
    return out


def _generated(f: Path) -> list[dict]:
    """The entries of a generated links file as it stands ([] when it is absent or does not read)."""
    try:
        return [e for e in graph.load_yaml_list(f) if isinstance(e, dict)] if f.is_file() else []
    except (OSError, ValueError, graph._yaml().YAMLError):
        return []


def files(store: Path) -> tuple[Path, Path]:
    return store / "nodes" / GENERATED, store / "edges" / GENERATED


def inputs(root: Path, store: Path) -> dict[str, str]:
    """{path: sha256} of what the links graph of ``store`` reads and a sync may write after it: the docs in
    ``root``'s working tree (inventory.is_doc and the specs, tracked or not ignored; none when git cannot list them)
    and the store's other nodes and edges (an item, a Setting, a DDR). It also reads the files the render writes,
    which brain sync never writes after it."""
    from . import views
    try:
        listed = inventory.git(root, "-c", "core.quotePath=false", "ls-files", "-co", "--exclude-standard", "-z")
    except inventory.AuditError:
        listed = ""
    docs = [root / p for p in listed.split("\0") if p and (inventory.is_doc(p) or is_spec(p))]
    held = [store / "edges.yaml", *(store / "nodes").glob("*.yaml"), *(store / "edges").glob("*.yaml")]
    return {f.as_posix(): views._digest(f) for f in sorted({*docs, *held} - set(files(store)))}


def write(root: Path, store: Path, repo: str, cfg=None, cfgs: list | None = None) -> Links:
    """Write the generated files; the derivation written (its ``missing`` repos, their ``kept`` links, the repos whose
    main is behind origin's, ``behind``)."""
    lk = for_store(root, store, repo, cfg, cfgs)
    nf, ef = files(store)
    nodes, edges = render(lk)
    ef.parent.mkdir(exist_ok=True)
    for f, text in ((nf, nodes), (ef, edges)):
        if not f.is_file() or f.read_text(encoding="utf-8") != text:
            f.write_text(text, encoding="utf-8", newline="\n")
    return lk


def said(lk: Links) -> str:
    """What brain sync says after the links graph: the repos not on this machine (their previous links kept) and
    those whose main is behind origin's (pull them first)."""
    out = ""
    if lk.missing:
        out += (f"; not on this machine: {', '.join(lk.missing)}, its previous links kept ({lk.kept[0]} node(s), "
                f"{lk.kept[1]} edge(s))")
    return out + "".join(f"; {b}" for b in lk.behind)


def stale(root: Path, store: Path, repo: str, cfg=None, cfgs: list | None = None) -> list[str]:
    """The generated files that differ from a derivation now (brain check warns: brain sync)."""
    nodes, edges = render(for_store(root, store, repo, cfg, cfgs))
    out = []
    for f, text in zip(files(store), (nodes, edges)):
        if not f.is_file() or f.read_text(encoding="utf-8").replace("\r\n", "\n") != text:
            out.append(f.relative_to(store).as_posix())
    return out
