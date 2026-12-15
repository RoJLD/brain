"""Coverage measured (wi-brain-test-coverage): a repo's Python tests run under pytest-cov with test contexts, reduced
to a summary the store keeps, ``<store>/coverage/<repo>.json``. ``brain coverage`` writes it; ``brain sync`` reads it
for the tested_by links of a CodeRef's symbol (brain.links: the test modules that ran that function), ``brain audit``
for test.coverage and FEATURES.md for each feature's coverage. Zero token: the run is the repo's own pytest, the
reading is SQLite and JSON.

A run (``--run``) groups the repo's test modules by the folder of their nearest pytest configuration (a pyproject.toml
with [tool.pytest.ini_options], a pytest.ini, a tox.ini or setup.cfg with a pytest section) and runs pytest there, the
repo's package roots under ``--cov`` with ``--cov-context=test``; pytest-cov (and pytest-xdist for ``-n``) must be in
that Python. ``--from`` reads a coverage data file made elsewhere (the CI's ``.coverage``), with ``--cwd`` the folder
pytest ran in. The statements of each file come from ``coverage json`` (without its contexts: with them, the report of
this engine's suite is gigabytes); which test ran which line, from the data file's own tables. The repo's code is
never imported by the brain: pytest runs it in its own process.

The summary (sorted keys, so a run that changes nothing writes the same file): the repo, the commit measured (and
whether the tree was dirty), the day, the totals, ``test_modules`` (every test module a context names), and per
source file its statements, covered lines and percent, ``functions`` (every function of the file then) and ``tests``:
each test module that ran a line of one of its functions' bodies -> those functions' qualified names (a method
``Class.method``; a nested function counts for the function that holds it; a function under a module-level if, try or
with counts; the def and decorator lines and the module and class bodies run at import and count for no test). A
data file with no test context (made without --cov-context=test, or from another machine without coverage's
relative_files) is refused: its summary would say no test ran anything.

``--from`` is read against the checkout that holds ``--cwd`` (a worktree of the repo, say, at the commit the data file
measured), not the registered one, so its paths are that checkout's own; ``--from-ci`` downloads the data file of the
CI's successful push run of that checkout's HEAD on the default branch (``gh``, the workflow ``ci.yml``, the artifact
``coverage-data``; never a pull_request run, which measured another tree), the step that refreshes the map after each
merge of the repo's main (wi-brain-coverage-map-refresh).
"""

from __future__ import annotations

import ast
import json
import os
import posixpath
import re
import sqlite3
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

from . import inventory

FOLDER = "coverage"
CI_ARTIFACT = "coverage-data"   # the CI's artifact that holds the data file (.github/workflows/ci.yml)
CI_WORKFLOW = "ci.yml"          # the workflow whose push runs to the default branch measure the data file
CI_TIMEOUT = 300               # seconds a gh call may take (a download of tens of megabytes)
VERSION = 2   # 2: functions and test_modules, so a reader tells "no test ran it" from "the summary never saw it"
CONFIGS = ("pyproject.toml", "pytest.ini", "tox.ini", "setup.cfg")


class CoverageError(Exception):
    pass


def path_of(store_rel: str, repo: str) -> str:
    """The summary's path in the store's repo (``store_rel``: the store's folder there)."""
    return f"{store_rel}/{FOLDER}/{repo.lower()}.json"


def load(tree: inventory.Tree, store_rel: str, repo: str) -> dict | None:
    """The summary of ``repo`` kept in the store held by ``tree``; None when there is none or it is unreadable."""
    p = path_of(store_rel, repo)
    if not tree.has(p):
        return None
    try:
        data = json.loads(tree.text(p) or "")
    except ValueError:
        return None
    ok = isinstance(data, dict) and data.get("version") == VERSION and isinstance(data.get("files"), dict)
    return data if ok else None


def known(summary: dict | None, path: str, symbol: str) -> bool:
    """Whether the summary measured ``symbol`` of ``path`` (a function, or a class of it): a symbol added or renamed
    since, a file it did not measure, a summary with no test context, are not known."""
    if not (summary or {}).get("test_modules"):
        return False
    fns = (((summary.get("files") or {}).get(path)) or {}).get("functions") or []
    return any(f == symbol or f.startswith(symbol + ".") for f in fns)


def ran(summary: dict | None, path: str, symbol: str) -> set[str]:
    """The test modules that ran ``symbol`` of ``path`` (or a method of it, for a class), by the summary."""
    out: set[str] = set()
    for t, syms in ((((summary or {}).get("files") or {}).get(path) or {}).get("tests") or {}).items():
        if any(s == symbol or s.startswith(symbol + ".") for s in syms):
            out.add(t)
    return out


# --- symbols ---

def functions(text: str) -> dict[int, str]:
    """Line -> the qualified name of the outermost function (or method) whose body holds it: ``f``, ``Class.method``;
    the def and decorator lines, and the lines of a module or class body, are left out (they run at import). A
    function under a module- or class-level if, try, with, for or while counts."""
    try:
        mod = ast.parse(text)
    except (SyntaxError, ValueError):
        return {}
    out: dict[int, str] = {}

    def walk(body, prefix: str) -> None:
        for s in body:
            if isinstance(s, ast.ClassDef):
                walk(s.body, f"{prefix}{s.name}.")
            elif isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for n in range(s.body[0].lineno, (s.end_lineno or s.lineno) + 1):
                    out[n] = f"{prefix}{s.name}"
            else:   # if, try, with, for, while: their bodies are still the module's or the class's
                for sub in ("body", "orelse", "finalbody"):
                    walk(getattr(s, sub, None) or [], prefix)
                for h in getattr(s, "handlers", None) or []:
                    walk(h.body, prefix)
    walk(mod.body, "")
    return out


# --- reports ---

def _rel(path: str, root: Path, cwd: Path) -> str | None:
    """A path a report names, relative to the repo's root (posix); None outside it."""
    p = Path(path)
    p = p if p.is_absolute() else cwd / p
    try:
        return p.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return None


def _nums(numbits: bytes) -> list[int]:
    """The line numbers a coverage numbits blob holds (bit i of byte j: line 8j + i)."""
    return [j * 8 + i for j, byte in enumerate(numbits) for i in range(8) if byte & (1 << i)]


def contexts(data: Path, root: Path, cwd: Path) -> tuple[dict[str, dict[int, set]], str]:
    """(source file -> line -> the test modules that ran it, the coverage version) from a coverage data file (its
    SQLite tables, read without the coverage package): a context ``<test file>::<case>|run`` stands for that test
    module; the empty context (imports, collection) for none."""
    try:
        db = sqlite3.connect(data.resolve().as_uri() + "?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise CoverageError(f"{data}: {exc}") from exc
    try:
        meta = dict(db.execute("select key, value from meta").fetchall())
        files = {i: _rel(p, root, cwd) for i, p in db.execute("select id, path from file")}
        tests: dict[int, str | None] = {}
        for i, ctx in db.execute("select id, context from context"):
            name = str(ctx or "").split("|", 1)[0].split("::", 1)[0]
            tests[i] = _rel(name, root, cwd) if name else None
        out: dict[str, dict[int, set]] = {}

        def add(fid, cid, nums) -> None:
            f, t = files.get(fid), tests.get(cid)
            if f and t:
                lines = out.setdefault(f, {})
                for n in nums:
                    lines.setdefault(n, set()).add(t)
        for fid, cid, bits in db.execute("select file_id, context_id, numbits from line_bits"):
            add(fid, cid, _nums(bits))
        # branch coverage (branch = true) records arcs instead of lines: a line is either end of an arc
        for fid, cid, a, b in db.execute("select file_id, context_id, fromno, tono from arc"):
            add(fid, cid, [n for n in (a, b) if n > 0])
    except sqlite3.Error as exc:
        raise CoverageError(f"{data}: not a coverage data file ({exc})") from exc
    finally:
        db.close()
    return out, str(meta.get("version") or "")


def _merge(reports: list[tuple[dict, dict, Path]], root: Path) -> dict[str, dict]:
    """Source file -> its statements, executed lines and contexts (line -> test modules), over every run."""
    files: dict[str, dict] = {}
    for rep, ctxs, cwd in reports:
        for name, f in (rep.get("files") or {}).items():
            rel = _rel(name, root, cwd)
            if rel is None:
                continue
            cur = files.setdefault(rel, {"statements": 0, "executed": set(), "contexts": {}})
            cur["statements"] = max(cur["statements"], int((f.get("summary") or {}).get("num_statements") or 0))
            cur["executed"] |= set(f.get("executed_lines") or [])
        for rel, lines in ctxs.items():
            for n, ts in (lines.items() if rel in files else ()):
                files[rel]["contexts"].setdefault(n, set()).update(ts)
    return files


def _entry(root: Path, rel: str, cur: dict) -> dict:
    """One file of the summary: its numbers, and each test module -> the functions of the file it ran."""
    src = root / rel
    fn = functions(src.read_text(encoding="utf-8", errors="replace")) if src.is_file() else {}
    tests: dict[str, set] = {}
    for line, ts in cur["contexts"].items():
        for t in ts if fn.get(line) else ():
            tests.setdefault(t, set()).add(fn[line])
    s, c = cur["statements"], min(len(cur["executed"]), cur["statements"])
    return {"statements": s, "covered": c, "percent": _pct(c, s), "functions": sorted(set(fn.values())),
            **({"tests": {t: sorted(q) for t, q in sorted(tests.items())}} if tests else {})}


def summarize(reports: list[tuple[dict, dict, Path]], root: Path, repo: str, commit: str = "", dirty: bool = False,
              day: str = "", tool: str = "") -> dict:
    """The summary of runs, each (its ``coverage json`` report: the statements and executed lines of each file, its
    contexts: file -> line -> test modules, the folder pytest ran in); the files' executed lines unioned."""
    merged = _merge(reports, root)
    seen = sorted({t for cur in merged.values() for ts in cur["contexts"].values() for t in ts})
    if not seen:
        raise CoverageError("no test context in the coverage data: run pytest with --cov-context=test (and, for a data "
                            "file from another machine, coverage's relative_files = true)")
    files = {rel: _entry(root, rel, cur) for rel, cur in sorted(merged.items())}
    total_s, total_c = sum(f["statements"] for f in files.values()), sum(f["covered"] for f in files.values())
    return {"version": VERSION, "repo": repo.lower(), "commit": commit, "dirty": dirty, "measured": day,
            "tool": f"coverage {tool}".strip(), "statements": total_s, "covered": total_c,
            "percent": _pct(total_c, total_s), "test_modules": seen, "files": files}


def _pct(c: int, s: int) -> float:
    return round(100.0 * c / s, 1) if s else 100.0


def render(summary: dict) -> str:
    return json.dumps(summary, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


# --- a run ---

def _has_pytest_config(folder: Path) -> bool:
    for name in CONFIGS:
        f = folder / name
        if not f.is_file():
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        if name == "pytest.ini" or "[tool.pytest.ini_options]" in text or "[pytest]" in text \
                or "[tool:pytest]" in text:
            return True
    return False


def suites(root: Path, tests: list[str]) -> list[tuple[str, list[str]]]:
    """(the folder pytest runs in, its test folders relative to it) for the repo's Python test modules, grouped by
    their nearest pytest configuration (the repo's root when none)."""
    groups: dict[str, set] = {}
    for t in tests:
        if not t.endswith(".py"):
            continue
        d = posixpath.dirname(t)
        cfg = d
        while cfg and not _has_pytest_config(root / cfg):
            cfg = posixpath.dirname(cfg)
        top = d[len(cfg) + 1:] if cfg else d
        groups.setdefault(cfg, set()).add(top.split("/", 1)[0] if top else posixpath.basename(t))
    return [(cfg, sorted(g)) for cfg, g in sorted(groups.items())]


def _git(root: Path, *args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def _report(python: str, data: Path, where: Path, out: Path) -> dict:
    """``coverage json`` of a data file, without its contexts: the statements and executed lines of each file."""
    js = subprocess.run([python, "-m", "coverage", "json", f"--data-file={data}", "-o", str(out), "--fail-under=0"],
                        cwd=where, capture_output=True, text=True)   # the repo's fail_under is not this report's
    if js.returncode != 0 or not out.is_file():
        raise CoverageError(f"coverage json failed in {where} (coverage installed in {python}?): "
                            f"{(js.stderr or js.stdout).strip()[:300]}")
    return json.loads(out.read_text(encoding="utf-8"))


def run(root: Path, repo: str, tests: list[str], sources: list[str], python: str = "", workers: str = "",
        extra: list[str] | None = None, echo=print) -> tuple[dict, int]:
    """Run each pytest suite of the repo under pytest-cov with test contexts; (the summary, pytest's worst exit
    code). ``sources``: the package roots measured, relative to the root."""
    from .tempsweep import pytest_env
    python = python or sys.executable
    reports: list[tuple[dict, dict, Path]] = []
    worst, tool = 0, ""
    covs = [f"--cov={(root / s).resolve()}" for s in sources] or [f"--cov={root.resolve()}"]
    with tempfile.TemporaryDirectory(prefix="brain-cov-") as tmp:
        for i, (cwd, folders) in enumerate(suites(root, tests)):
            where = root / cwd if cwd else root
            data = Path(tmp) / f".coverage.{i}"
            # the checkout's own code first, before what the Python has installed (an editable install elsewhere)
            cmd = [python, "-m", "pytest", *folders, *covs, "--cov-context=test", "--cov-report=", "--cov-fail-under=0",
                   *(["-n", workers] if workers else []), *(extra or [])]
            # pytest's temp root out of a shared /tmp, as brain test's (brain.tempsweep.pytest_env; review of #465)
            env = dict(pytest_env(os.environ, cmd), COVERAGE_FILE=str(data), PYTHONPATH=os.pathsep.join(
                [str((root / s).resolve()) for s in sources] + [os.environ.get("PYTHONPATH", "")]).rstrip(os.pathsep))
            echo(f"brain coverage: {cwd or '.'}: {' '.join(cmd[1:])}")
            rc = subprocess.run(cmd, cwd=where, env=env).returncode
            if rc not in (0, 1):   # 1: some test failed, the coverage is still read
                raise CoverageError(f"pytest exited {rc} in {where} (pytest-cov installed in {python}?)")
            worst = max(worst, rc)
            ctxs, tool = contexts(data, root, where)
            reports.append((_report(python, data, where, Path(tmp) / f"coverage.{i}.json"), ctxs, where))
    head = _git(root, "rev-parse", "HEAD")
    dirty = bool(_git(root, "status", "--porcelain", "--untracked-files=no"))
    return summarize(reports, root, repo, head, dirty, date.today().isoformat(), tool), worst


def checkout_of(cwd: Path, root: Path) -> Path:
    """The checkout of ``root``'s repo that holds ``cwd``: a worktree of it (or its main checkout) when ``cwd`` is in
    one, else ``root``. A data file read in a worktree is that worktree's, its paths relative to it."""
    from . import paths
    top = _git(cwd, "rev-parse", "--show-toplevel") if cwd.is_dir() else ""
    if not top:
        return root
    mine, theirs = paths.main_checkout(Path(top)), paths.main_checkout(root)
    same = mine is not None and theirs is not None and os.path.normcase(str(mine.resolve())) == \
        os.path.normcase(str(theirs.resolve()))
    return Path(top) if same else root


def _under(data: Path, root: Path, cwd: Path) -> None:
    """:class:`CoverageError` when the data file names files and none of them is under ``root``: read against the
    wrong checkout (another clone, say), every path would be dropped and the summary refused for another cause."""
    try:
        db = sqlite3.connect(data.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            names = [p for (p,) in db.execute("select path from file")]
        finally:
            db.close()
    except sqlite3.Error:
        return   # contexts() says what is wrong with it
    if names and all(_rel(p, root, cwd) is None for p in names):
        first = Path(names[0]) if Path(names[0]).is_absolute() else cwd / names[0]
        raise CoverageError(f"{data}: none of its {len(names)} files is under the checkout {root} (the first: "
                            f"{first}): --cwd names the folder pytest ran in, in a checkout of the repo")


def from_data(data: Path, cwd: Path, root: Path, repo: str, python: str = "") -> dict:
    """The summary of a coverage data file made elsewhere (the CI's ``.coverage``, run with --cov-context=test and
    coverage's relative_files = true), pytest having run in ``cwd`` of this checkout: ``coverage json`` reads its
    sources for the statements, the functions come from them, and its HEAD is the commit recorded, so read it in a
    checkout at the commit the data file measured. ``root`` becomes the checkout that holds ``cwd``
    (:func:`checkout_of`)."""
    if not data.is_file():
        raise CoverageError(f"{data}: no such file")
    root = checkout_of(cwd, root)
    _under(data, root, cwd)
    ctxs, tool = contexts(data, root, cwd)
    with tempfile.TemporaryDirectory(prefix="brain-cov-") as tmp:
        rep = _report(python or sys.executable, data.resolve(), cwd, Path(tmp) / "coverage.json")
    head = _git(root, "rev-parse", "HEAD")
    return summarize([(rep, ctxs, cwd)], root, repo, head, False, date.today().isoformat(), tool)


def _gh(args: list[str], cwd: Path, runner=None) -> str:
    """gh's output, CI_TIMEOUT at most; :class:`CoverageError` when gh is missing, slow or failing."""
    run_ = runner or subprocess.run
    try:
        r = run_(["gh", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                 timeout=CI_TIMEOUT, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise CoverageError(f"gh {args[0]} {args[1]}: no answer within {CI_TIMEOUT} s") from None
    except OSError as exc:
        raise CoverageError(f"gh: {type(exc).__name__} (the GitHub CLI, installed and signed in?)") from None
    if r.returncode != 0:
        raise CoverageError(f"gh {args[0]} {args[1]}: {(r.stderr or r.stdout or '').strip()[:300]}")
    return r.stdout or ""


GITHUB = re.compile(r"github\.com[:/]+([\w.-]+/[\w.-]+?)(?:\.git)?/?$")


def _github(root: Path) -> list[str]:
    """``-R owner/name`` from the checkout's ``origin`` remote on GitHub ([] otherwise: gh picks), so that a clone
    with a fork's remote too never asks which repo is meant."""
    m = GITHUB.search(_git(root, "remote", "get-url", "origin"))
    return ["-R", m.group(1)] if m else []


def _default_branch(root: Path) -> str:
    """The branch the CI's push runs measure: origin's HEAD (``main`` when the clone does not know it)."""
    ref = _git(root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    return ref.split("/", 1)[1] if ref.startswith("origin/") else "main"


def ci_run(root: Path, runner=None) -> tuple[str, str]:
    """(the id of the CI's last successful run of ``root``'s HEAD, that commit): the run whose artifact holds the
    data file. Only a push run of the default branch by CI_WORKFLOW counts: a pull_request run measured
    ``refs/pull/N/merge``, another tree than HEAD's. :class:`CoverageError` without one, saying whether a run is in
    progress or failed (the CI of a merge runs on the push to main: wait for it)."""
    head = _git(root, "rev-parse", "HEAD")
    if not head:
        raise CoverageError(f"{root}: not a git checkout")
    branch = _default_branch(root)
    out = _gh(["run", "list", *_github(root), "--commit", head, "--workflow", CI_WORKFLOW, "--event", "push",
               "--branch", branch, "--limit", "20", "--json", "databaseId,headSha,headBranch,event,status,conclusion"],
              root, runner)
    try:
        runs = json.loads(out or "[]")
    except ValueError:
        raise CoverageError(f"gh run list: not JSON ({out.strip()[:80]!r})") from None
    return _green(runs, head, branch), head


def _green(runs, head: str, branch: str) -> str:
    """The id of the first successful push run of ``head`` on ``branch`` in gh's list (another event, branch or commit
    left out); :class:`CoverageError` saying whether one is in progress, failed, or none ran yet."""
    runs = [r for r in runs if isinstance(r, dict) and r.get("databaseId") and r.get("headSha") == head
            and r.get("event") == "push" and r.get("headBranch") == branch]
    green = [str(r["databaseId"]) for r in runs if r.get("conclusion") == "success"]
    if green:
        return green[0]
    going = [str(r["databaseId"]) for r in runs if r.get("status") != "completed"]
    if going:
        raise CoverageError(f"the CI run {going[0]} of {head[:12]} (push to {branch}) is in progress: read it once "
                            "it is green")
    if runs:
        rid = runs[0]["databaseId"]
        raise CoverageError(f"the CI run {rid} of {head[:12]} (push to {branch}) ended "
                            f"{runs[0].get('conclusion') or 'without success'}: re-run it, or, when its artifact "
                            f"{CI_ARTIFACT} is there, gh run download {rid} -n {CI_ARTIFACT} then --from")
    raise CoverageError(f"no CI run of {head[:12]} on the push to {branch} yet: the CI of a merge runs on the push to "
                        f"{branch}; read it once it is green, in a checkout at that commit")


def from_ci(root: Path, cwd: Path, repo: str, python: str = "", runner=None) -> dict:
    """The summary of the CI's data file for the HEAD of the checkout that holds ``cwd`` (the folder pytest ran in;
    :func:`checkout_of`, ``root`` being the registered one), its run (:func:`ci_run`) downloaded to a temporary
    folder and read with :func:`from_data`: one checkout is checked clean, gives the commit and reads the data."""
    root = checkout_of(cwd, root)
    if _git(root, "status", "--porcelain", "--untracked-files=no"):
        raise CoverageError(f"{root}: tracked files are modified: the data file is read against the commit it measured")
    run_id, _ = ci_run(root, runner)
    with tempfile.TemporaryDirectory(prefix="brain-cov-ci-") as tmp:
        _gh(["run", "download", run_id, *_github(root), "-n", CI_ARTIFACT, "-D", tmp], root, runner)
        found = sorted(Path(tmp).rglob("*.data")) or sorted(Path(tmp).rglob(".coverage*"))
        if not found:
            raise CoverageError(f"the CI run {run_id}'s artifact {CI_ARTIFACT} holds no coverage data file")
        return from_data(found[0], cwd, root, repo, python)


def measure(repo, run_tests: bool, data: str = "", cwd: str = "", python: str = "",
            workers: str = "", ci: bool = False) -> tuple[dict, int]:
    """brain coverage's measure of a registered repo (``repo``: its projects.Repo): its suites run (``run_tests``), or
    a data file read (``data``, pytest having run in ``cwd``, default the repo's root), or the CI's data file of this
    checkout's HEAD (``ci``); (the summary, pytest's exit). For both, a relative ``cwd`` is read from the top of the
    current folder's checkout of the repo (a worktree's, else the registered root), as is the default; the checkout
    that holds ``cwd`` is the one read (its HEAD and sources, and with ``ci`` its run and its clean state)."""
    if ci or data:
        here = checkout_of(Path.cwd(), repo.path)
        where = (Path(cwd) if Path(cwd).is_absolute() else here / (cwd or ".")).resolve()
        if ci:
            return from_ci(repo.path, where, repo.name, python), 0
        return from_data(Path(data), where, repo.path, repo.name, python), 0
    if not run_tests:
        raise CoverageError("--run (run the repo's tests), --from DATA (a .coverage file) or --from-ci (the CI's)")
    rf = inventory.collect(inventory.work_tree(repo.path), repo.name, repo.lang, repo.roots, repo.waive)
    return run(repo.path, repo.name, rf.tests, sorted(set(rf.root_of.values())) or (repo.roots or []), python,
               workers)


def lines(summary: dict, top: int = 10) -> list[str]:
    """The summary in text: the totals, then the least covered files."""
    files = summary.get("files") or {}
    at = str(summary.get("commit") or "?")[:7] + (" (dirty)" if summary.get("dirty") else "")
    out = [f"{summary.get('repo')}: {summary.get('percent')} % of {summary.get('statements')} statements "
           f"({len(files)} files) at {at}"]
    for p, f in sorted(files.items(), key=lambda kv: (kv[1]["percent"], kv[0]))[:top]:
        out.append(f"  {f['percent']:5.1f} %  {f['covered']}/{f['statements']}  {p}")
    return out
