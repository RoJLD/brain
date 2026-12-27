"""Targeted tests (wi-brain-targeted-tests): the test modules a change touches, from the coverage summary's test ->
code map (brain.testcov, ``<store>/coverage/<repo>.json``), run first; fail-safe: missing, stale or incomplete
evidence widens the answer to the whole suite, and static reachability only ever adds a test, never drops one.

The change: from merge-base(BASE, HEAD) (the scout's base, brain.scout.base_of) to the working tree, untracked files
included, and also from the commit the map measured (what changed since the evidence was taken has to be re-run too).
Each changed path:

- a test module of the suite: itself; a ``conftest.py``: every test module under its folder;
- a Python module the map measured: the test modules that ran one of its functions or import it, and the same for
  every module that imports it, transitively (a call made at import time runs in no test's context); the conftests
  that import one of those modules select their folder (a fixture's lines count for the one test that set it up);
- a Python file the map never measured (a new module, a script, a test helper), one outside the package roots, or a
  deleted one: the test modules that import or name it, and the answer widens (a module loaded by name, a fixture
  read by path, are invisible to both);
- any other file (docs, data, configuration, a shell or PowerShell test): the test modules whose text names it, and
  the answer widens: coverage sees no file a test reads (``--inert GLOB`` declares the paths no test reads).

The answer also widens with no map, a map measured on a dirty tree, one whose commit this checkout lacks or that
shares no history with HEAD, or package roots that cannot be read. When the change touches a Python file, the test
modules the map never saw, those that start a Python process (``sys.executable``, ``-m brain``: a child's lines
carry no test context) and those that read the package's sources as text (SCANS: a glob of ``*.py``, ``*.sh`` or
``*.ps1``, a walk or a listing of a folder, or a ``# brain: scans-sources`` line; no coverage context links them to the
module they read) are selected too.

Shadow mode, report-only (the default, spec-brain-three-repos 1.2): the selection runs, a widened answer is reported
and left to the CI's whole suite, the merge gate; each run is a line of ``<BRAIN_HOME>/ledger/targeted-tests.jsonl``
(head, base, map, selection, widened, pytest's exit) for the comparison with the CI's failures that will let the
selection gate. ``--strict`` applies the fail-safe for real: a widened answer runs the whole suite.
"""

from __future__ import annotations

import fnmatch
import json
import os
import posixpath
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import inventory, paths, testcov
from .inventory import git

LEDGER = "targeted-tests.jsonl"


class TargetError(Exception):
    pass


@dataclass
class Selection:
    repo: str
    head: str = ""
    base: str = ""            # the ref the change is measured from
    base_rev: str = ""        # merge-base(base, HEAD)
    map_commit: str = ""      # the commit the coverage map measured ('' with no map)
    changed: list[str] = field(default_factory=list)
    tests: dict[str, str] = field(default_factory=dict)    # test module -> why (the first reason)
    widen: list[str] = field(default_factory=list)         # why the evidence cannot answer: the whole suite is
    inert: list[str] = field(default_factory=list)         # changed paths --inert declared no test reads
    suite: list[str] = field(default_factory=list)         # every test module of the repo

    @property
    def complete(self) -> bool:
        return not self.widen

    def add(self, test: str, why: str) -> None:
        if test in self.suite:
            self.tests.setdefault(test, why)

    def to_json(self) -> dict:
        return {"repo": self.repo, "head": self.head, "base": self.base, "base_rev": self.base_rev,
                "map_commit": self.map_commit, "changed": self.changed, "complete": self.complete,
                "widen": self.widen, "inert": self.inert,
                "tests": [{"path": t, "why": w} for t, w in sorted(self.tests.items())],
                "suite_size": len(self.suite)}


# --- the evidence ---

def load_map(path: Path) -> dict | None:
    """A coverage summary (brain.testcov) read from ``path``; None when there is none, it is unreadable, or of
    another version."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    ok = isinstance(data, dict) and data.get("version") == testcov.VERSION and isinstance(data.get("files"), dict)
    return data if ok else None


def map_path(store: Path, repo: str) -> Path:
    return store / testcov.FOLDER / f"{repo.lower()}.json"


def _imports(text: str, dotted: str, is_pkg: bool) -> set[str]:
    """The dotted names a module imports (each ``from M import n`` as M and M.n), relative imports resolved."""
    out: set[str] = set()
    pkg = dotted.split(".") if is_pkg else dotted.split(".")[:-1]
    for mod, level, names in inventory.text_imports(text):
        if level:
            base = pkg[:len(pkg) - (level - 1)] if level - 1 <= len(pkg) else []
            mod = ".".join([*base, *([mod] if mod else [])])
        if not mod:
            continue
        out.add(mod)
        out.update(f"{mod}.{n}" for n in names)
    return out


def importers(tree: inventory.Tree, mods: dict[str, str]) -> dict[str, set[str]]:
    """Source path -> the source paths that import it (``mods``: dotted -> path)."""
    out: dict[str, set[str]] = {}
    for d, p in mods.items():
        for name in _imports(tree.text(p) or "", d, p.endswith("/__init__.py")):
            target = mods.get(name)
            if target and target != p:
                out.setdefault(target, set()).add(p)
    return out


def closure(start: set[str], users: dict[str, set[str]]) -> set[str]:
    """``start`` and every source path that imports one of them, transitively."""
    seen, todo = set(start), list(start)
    while todo:
        for u in users.get(todo.pop(), ()):
            if u not in seen:
                seen.add(u)
                todo.append(u)
    return seen


# --- the change ---

def changed_paths(top: Path, rev: str) -> set[str]:
    """Every path a change from ``rev`` to the working tree touches: both ends of a rename, untracked files."""
    from .scout import changed
    out: set[str] = set()
    for _, old, new in changed(top, rev):
        out.update(p for p in (old, new) if p)
    return out


def _related(top: Path, rev: str) -> bool:
    """``rev`` is a commit this checkout has, sharing history with HEAD (the diff from it to the working tree is then
    every path the evidence may be wrong about, whichever side moved)."""
    return inventory._run_git(top, ["cat-file", "-e", f"{rev}^{{commit}}"])[0] == 0 \
        and bool(git(top, "merge-base", rev, "HEAD", allow=(0, 1)).strip())


def suite_of(tree: inventory.Tree) -> list[str]:
    """The repo's Python test modules pytest collects: ``test_*.py`` anywhere, ``*_test.py`` under a test folder (an
    installer's ``stranger_test.py`` is a script)."""
    return sorted(p for p in tree.files if p.endswith(".py") and inventory.is_test(p)
                  and (posixpath.basename(p).startswith("test_") or inventory.in_tests(p)))


def _map_revs(top: Path, summary: dict | None, sel: Selection) -> list[str]:
    """[the map's commit] when its evidence can be read against HEAD, else [] and why the answer widens."""
    if not summary or not summary.get("test_modules"):
        sel.widen.append("no coverage map (brain coverage --write, or --map FILE)")
        return []
    sel.map_commit = str(summary.get("commit") or "")
    if summary.get("dirty"):
        sel.widen.append(f"the map was measured on a dirty tree at {sel.map_commit[:7]}")
        return []
    if not sel.map_commit or not _related(top, sel.map_commit):
        sel.widen.append(f"the map's commit {sel.map_commit[:7] or '?'} is unknown here or shares no history with "
                         "HEAD")
        return []
    return [sel.map_commit]


SPAWNS = re.compile(r"sys\.executable|[\"']-m[\"'],\s*[\"']brain[\"']|brain\.exe")
# A contract test that reads the package's sources as text (every module scanned for a store, a variable, a walk): no
# coverage context links it to the module it reads, a new module included (test_classes_home missed a new store)
# (a glob whose pattern ends in .py, .sh or .ps1, glob.glob(os.path.join(..., "*.py")), os.walk / scandir / listdir,
# Path.walk(); a text match, strings included: a false hit costs one module; a scanner it misses carries the mark)
SCANS = re.compile(r"\.i?r?glob\(\s*f?[\"'][^\"'\n]*\*\.(?:py|sh|ps1)[\"']|\bglob\.i?glob\(.*\*\.(?:py|sh|ps1)"
                   r"|\bos\.(?:walk|scandir|listdir)\(|\.walk\(\s*\)|#\s*brain:\s*scans-sources\b")


class _Selector:
    """One selection's evidence, and its rule for each kind of changed path."""

    def __init__(self, top: Path, tree: inventory.Tree, sel: Selection, summary: dict | None, revs: list[str],
                 roots: list[str] | None):
        self.top, self.tree, self.sel, self.roots = top, tree, sel, roots
        self.files = (summary or {}).get("files") or {}
        self.mapped = set((summary or {}).get("test_modules") or [])
        lay = inventory.layout(tree, roots)
        self.no_roots = lay.roots is None
        self.mods = inventory.module_index(tree, lay)[0] if lay.roots is not None else {}
        self.dotted = {p: d for d, p in self.mods.items()}
        self.ev = inventory.evidence(tree, sel.suite)
        self.base_rev = revs[0]
        self.measured: set[str] = set()   # the changed modules the map measured, still here
        self.touched_py = False

    def by_import(self, path: str, why: str, dotted: str = "") -> None:
        for t in self.ev.imports.get(dotted or self.dotted.get(path, ""), ()):
            self.sel.add(t, why)

    def by_name(self, path: str) -> int:
        """The test modules whose text names the file (its whole name); how many."""
        name = posixpath.basename(path)
        named = re.compile(r"(?<![\w.-])" + re.escape(name) + r"(?![\w-])")
        hits = [t for t in self.sel.suite if named.search(self.tree.text(t) or "")]
        for t in hits:
            self.sel.add(t, f"names {name}")
        return len(hits)

    def path(self, p: str) -> None:
        here = p in self.tree.files
        if p in self.sel.suite or (not here and p.endswith(".py") and inventory.is_test(p)):
            if here:
                self.sel.add(p, "changed here")   # a deleted test module: nothing left to run
        elif posixpath.basename(p) == "conftest.py":
            self.under(p, f"under {p}")
        elif not p.endswith(".py"):
            n = self.by_name(p)
            self.sel.widen.append(f"{p}: a file coverage cannot see ({n} test module(s) name it)")
        else:
            self.touched_py = True
            self.python(p, here)

    def python(self, p: str, here: bool) -> None:
        """A Python file: a measured module's tests, its importers' (brain.targeted's docstring); else it widens."""
        if not here:
            self.gone(p)
        elif p not in self.files:
            self.by_import(p, f"imports {p}")
            self.by_name(p)
            self.sel.widen.append(f"{p}: never measured by the map")
        elif p not in self.dotted:
            self.sel.widen.append(f"{p}: outside the package roots, its importers unknown")
        else:
            for t in (self.files[p].get("tests") or {}):
                self.sel.add(t, f"ran {p}")
            self.by_import(p, f"imports {p}")
            self.measured.add(p)

    def gone(self, p: str) -> None:
        """A deleted Python file: the tests that ran it, and those that import or name its old module, run; its
        importers are no longer measured, so the answer widens."""
        for t in ((self.files.get(p) or {}).get("tests") or {}):
            self.sel.add(t, f"ran {p}")
        old = inventory.git_tree(self.top, self.base_rev)
        lay = inventory.layout(old, self.roots)
        mods = inventory.module_index(old, lay)[0] if lay.roots is not None else {}
        dotted = next((d for d, q in mods.items() if q == p), "")
        if dotted:
            self.by_import(p, f"imports the deleted {dotted}", dotted)
        self.by_name(p)
        self.sel.widen.append(f"{p}: deleted, what still imports it is not mapped")

    def under(self, conftest: str, why: str) -> None:
        d = posixpath.dirname(conftest)
        for t in self.sel.suite:
            if not d or t.startswith(d + "/"):
                self.sel.add(t, why)

    def reach(self) -> None:
        """The changed modules' importers, transitively: the tests that ran or import them, and the conftests that
        import one of them select their folder."""
        why = "(imports a changed module)"
        reach = closure(self.measured, importers(self.tree, self.mods))
        for q in sorted(reach - self.measured):
            for t in ((self.files.get(q) or {}).get("tests") or {}):
                self.sel.add(t, f"ran {q} {why}")
            self.by_import(q, f"imports {q} {why}")
        names = {self.dotted[q] for q in reach if q in self.dotted}
        for c in sorted(p for p in self.tree.files if posixpath.basename(p) == "conftest.py"):
            if _imports(self.tree.text(c) or "", "", False) & names:
                self.under(c, f"under {c}, which imports a changed module")

    def finish(self) -> None:
        """What runs a changed module without the map knowing: its importers, transitively (a call at import time
        carries no test context), the conftests that import one of them (a fixture's lines count for one test
        only), the test modules that start Python processes (a child's lines carry no test context), those that
        read the package's sources as text (:data:`SCANS`: a glob of ``*.py``, ``*.sh`` or ``*.ps1``, a walk or a
        listing of a folder, or a ``# brain: scans-sources`` line), and those the map never saw."""
        if self.measured:
            self.reach()
        if not self.touched_py:
            return
        if self.no_roots:
            self.sel.widen.append("the repo's package roots are unknown: no importer can be read")
        for t in self.sel.suite:
            text = self.tree.text(t) or ""
            if self.mapped and t not in self.mapped:
                self.sel.add(t, "not in the map")
            elif SPAWNS.search(text):
                self.sel.add(t, "starts a Python process")
            elif SCANS.search(text):
                self.sel.add(t, "scans the package's sources")


def select(top: Path, repo: str, base: str, base_rev: str, summary: dict | None, roots: list[str] | None = None,
           inert: list[str] | None = None) -> Selection:
    """The test modules the change from ``base_rev`` to the working tree of ``top`` touches, by the coverage map
    ``summary`` (None: there is none); ``widen`` says why the evidence cannot answer."""
    tree = inventory.work_tree(top)
    sel = Selection(repo=repo, head=git(top, "rev-parse", "HEAD").strip(), base=base, base_rev=base_rev,
                    suite=suite_of(tree))
    revs = [base_rev, *_map_revs(top, summary, sel)]
    changed = set().union(*(changed_paths(top, rev) for rev in revs))
    sel.inert = sorted(p for p in changed if any(fnmatch.fnmatchcase(p, g) for g in inert or ()))
    sel.changed = sorted(changed - set(sel.inert))
    s = _Selector(top, tree, sel, summary, revs, roots)
    for p in sorted(sel.changed, key=lambda q: not inventory.is_test(q)):   # a changed test says so first
        s.path(p)
    s.finish()
    return sel


# --- the run ---

def _config_dir(top: Path, test: str) -> str:
    d = posixpath.dirname(test)
    while d and not testcov._has_pytest_config(top / d):
        d = posixpath.dirname(d)
    return d


def commands(top: Path, tests: list[str], python: str = "", workers: str = "",
             extra: list[str] | None = None) -> list[tuple[Path, list[str]]]:
    """(the folder pytest runs in, its command) per pytest configuration the test modules fall under."""
    groups: dict[str, list[str]] = {}
    for t in sorted(tests):
        cfg = _config_dir(top, t)
        groups.setdefault(cfg, []).append(t[len(cfg) + 1:] if cfg else t)
    py = python or sys.executable
    return [(top / cfg if cfg else top, [py, "-m", "pytest", *mods, *(["-n", workers] if workers else []),
                                         *(extra or [])]) for cfg, mods in sorted(groups.items())]


def _handle(stream):
    """The stream's file descriptor, flushed, for a child to write to: without one, a child started with no window
    (brain.nowindow, a session's shell) writes pytest's report nowhere. None when the stream has none (a capture)."""
    try:
        stream.flush()
        return stream.fileno()
    except (AttributeError, OSError, ValueError):
        return None


def _env(extra: list[str] | None) -> dict:
    """pytest's environment: this one, its temp root out of a shared /tmp (brain.tempsweep.pytest_env,
    wi-brain-pytest-basetemp) unless the run chose its own."""
    from .tempsweep import pytest_env
    return pytest_env(os.environ, extra)


def run(top: Path, tests: list[str], python: str = "", workers: str = "", extra: list[str] | None = None,
        echo=print, quiet_stdout: bool = False) -> int:
    """pytest on ``tests``; the worst exit code (5, nothing collected, counts as 0; a signal, 128 + it:
    :func:`exit_code`). ``quiet_stdout``: pytest's report
    on stderr (stdout is JSON)."""
    worst = 0
    out = sys.stderr if quiet_stdout else sys.stdout

    def say(line: str) -> None:
        if quiet_stdout:
            print(line, file=sys.stderr)
        else:
            echo(line)
    for cwd, cmd in commands(top, tests, python, workers, extra):
        shown = " ".join(cmd[3:])
        line = (f"brain test: {posixpath.relpath(cwd.as_posix(), top.as_posix())}: pytest "
                f"{shown if len(shown) < 300 else shown[:300] + '...'}")
        say(line)
        rc = subprocess.run(cmd, cwd=cwd, env=_env(extra), stdout=_handle(out),
                            stderr=_handle(sys.stderr)).returncode
        worst = max(worst, exit_code(rc))
    if worst == 1 and (why := no_pytest(python)):
        print(f"brain test: {why}", file=sys.stderr, flush=True)   # last: what brain gate and the merger quote
    return worst


def no_pytest(python: str = "") -> str:
    """Why no test ran, and how to go on, when the interpreter has no pytest: an ordinary install of the brain leaves
    it out, and so does the new environment of an update. '' when it has it. Asked only after a red run."""
    py = python or sys.executable
    try:
        done = subprocess.run([py, "-c", "import pytest"], capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""   # the run's own failure says it
    if b"No module named 'pytest'" not in done.stderr:
        return ""
    return f"no test ran: pytest is not installed there; {py} -m pip install pytest pytest-xdist, then again"


REAP_S = 30.0   # how long a stopped pytest is waited for


def run_logged(top: Path, tests: list[str], log: Path, deadline: float, python: str = "", workers: str = "",
               extra: list[str] | None = None, said: float | None = None) -> tuple[int, bool]:
    """pytest on ``tests``, its whole output (stdout and stderr) appended to ``log``, every pytest configuration's run
    within ``deadline`` seconds in all: (the worst exit code, :func:`exit_code`; whether the deadline stopped it). At
    the deadline the running pytest's process tree is stopped (its xdist workers too) and 124 is the exit code.
    ``said``: the deadline the log names (the run's whole one, when a wait for a test slot spent part of it)."""
    import time

    from . import proctree
    end = time.monotonic() + max(1.0, float(deadline))
    group = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {}
    worst = 0
    with log.open("a", encoding="utf-8", newline="\n") as out:
        for cwd, cmd in commands(top, tests, python, workers, extra):
            out.write(f"\n$ (in {posixpath.relpath(cwd.as_posix(), top.as_posix())}) {' '.join(cmd)}\n")
            out.flush()
            left = end - time.monotonic()
            if left <= 0:
                out.write("--- not run: the deadline was reached ---\n")
                return 124, True
            try:
                tree = proctree.Tree(cmd, cwd=cwd, env=_env(extra), stdout=out, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, **group)
            except (OSError, ValueError) as exc:
                out.write(f"--- pytest did not start: {exc} ---\n")
                return 127, False
            with tree:
                try:
                    rc = tree.child.wait(timeout=left)
                except subprocess.TimeoutExpired:
                    tree.kill(REAP_S)
                    out.write(f"\n--- stopped at the deadline ({int(deadline if said is None else said)} s): its "
                              "process tree killed ---\n")
                    return 124, True
                except BaseException:   # an interrupt (Ctrl+C, a kill of brain): pytest in its own group outlives it
                    tree.kill(REAP_S)
                    out.write("\n--- interrupted: its process tree killed ---\n")
                    raise
            worst = max(worst, exit_code(rc))
        if worst == 1 and (why := no_pytest(python)):
            out.write(f"\nbrain test: {why}\n")
    return worst, False


def exit_code(rc: int) -> int:
    """pytest's exit code as brain test's: 5 (nothing collected) is 0; a run killed by a signal (a negative code on
    POSIX) is 128 + the signal, never a pass."""
    return 0 if rc in (0, 5) else rc if rc > 0 else 128 - rc


def record(sel: Selection, mode: str, ran: int, rc: int | None) -> Path:
    """The run's line in the shadow ledger: what a later comparison with the CI's whole suite reads."""
    f = paths.ledger_dir() / LEDGER
    f.parent.mkdir(parents=True, exist_ok=True)
    line = {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "mode": mode, "repo": sel.repo,
            "head": sel.head, "base": sel.base, "base_rev": sel.base_rev, "map_commit": sel.map_commit, "complete": sel.complete,
            "widen": sel.widen, "selected": sorted(sel.tests), "suite_size": len(sel.suite), "ran": ran, "rc": rc}
    with f.open("a", encoding="utf-8", newline="\n") as out:
        out.write(json.dumps(line, ensure_ascii=False, sort_keys=True) + "\n")
    return f


def lines(sel: Selection, limit: int = 40) -> list[str]:
    """The selection in text."""
    out = [f"brain test: {sel.repo}: {len(sel.changed)} changed path(s) since {sel.base} ({sel.base_rev[:7]})"
           + (f" and the map's {sel.map_commit[:7]}" if sel.map_commit and not any(
               "map" in w for w in sel.widen) else "")
           + f"; {len(sel.tests)} of {len(sel.suite)} test module(s) selected"]
    for t, why in sorted(sel.tests.items())[:limit]:
        out.append(f"  {t}  ({why})")
    if len(sel.tests) > limit:
        out.append(f"  ... and {len(sel.tests) - limit} more (--json lists them all)")
    if sel.inert:
        out.append(f"inert (--inert): {', '.join(sel.inert)}")
    if sel.widen:
        out.append("widened to the whole suite: the evidence cannot answer for")
        out.extend(f"  - {w}" for w in sel.widen[:limit])
        if len(sel.widen) > limit:
            out.append(f"  ... and {len(sel.widen) - limit} more")
    else:
        out.append("complete: the map answers for every changed path")
    return out
