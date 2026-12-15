"""The performance bench (wi-brain-perf-budgets): ``python -m brain.perfbench`` times brain's hot paths against their
budgets, each case a fresh process run N times, as a session runs them.

The budgets (docs/performance.md, « Budgets »): the guard hook under 100 ms p95 per tool call, a read command under
300 ms p95. The cases:

- ``floor``: ``python -c pass``, the interpreter's own start, which every other case pays;
- ``version``: ``brain --version``, the command line's start (no command module is imported);
- ``help``: ``brain --help``, every command module imported and every parser built (no budget: read once);
- ``guard-prefilter``, ``guard-shell``, ``guard-edit``: the PreToolUse hook as Claude Code runs it, ``bash -p
  guard.sh KIND`` on a tool call's JSON: a shell command the prefilter lets through without Python (``ls``), a shell
  command that writes (``rm``: the Python guards judge it) and an Edit;
- ``item-show``, ``items``, ``next``, ``queue``: the read commands, at ``--root`` (``item-show`` with ``--item``);
  left out without ``--root``;
- ``sample-tick``: ``brain sample --tick`` as a scheduled task runs it every minute, at most 2 % of a core (the
  observatory's ADR): 1,200 ms of wall time, which a tick's CPU time, one thread's, never passes. Its cold run is the
  day's first tick, with the sizes.

Each case runs with ``HOME`` in a temporary folder and ``BRAIN_HOME`` unset, a fresh user's (no ledger line written
to the real ``~/.brain``, no config.json: the defaults; not a scratch ``BRAIN_HOME``, which the guards treat apart),
unless ``--home``; ``PYTHONDONTWRITEBYTECODE`` is dropped. A first run, timed as ``cold``, writes the bytecode and
YAML caches; the N runs after it are the summary. ``--imports`` adds each command case's import time and module
count, from one more run under ``python -X importtime``. Exit 0, or 1 when a case breaks its budget (``--check``).
The figures are a machine's: compare a before and an after on the same machine and load, never two machines (the
observatory, wi-brain-perf-observatory, will keep them over time).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

GUARD_MS = 100   # the guard hook's budget, p95 per tool call
READ_MS = 300    # a read command's budget, p95
TICK_MS = 1200   # the machine sampler's, p95: 2 % of a core at one tick a minute
BUDGETS = {"version": READ_MS, "guard-prefilter": GUARD_MS, "guard-shell": GUARD_MS, "guard-edit": GUARD_MS,
           "item-show": READ_MS, "items": READ_MS, "next": READ_MS, "queue": READ_MS, "sample-tick": TICK_MS}
HOOKS = Path(__file__).resolve().parent / "adapters" / "claude" / "hooks"
CLI = "import sys; from brain.cli import main; sys.exit(main())"   # the console script's body (brain = brain.cli:main)


def cases(root: Path | None, item: str | None, work: Path) -> dict[str, tuple[list[str], str | None]]:
    """{case: (its argv, its stdin or None)}, in the order they run."""
    py = sys.executable
    brain = [py, "-c", CLI]
    edit = {"tool_name": "Edit", "cwd": str(work), "session_id": "perfbench",
            "tool_input": {"file_path": str(work / "notes.txt"), "old_string": "a", "new_string": "b"}}
    out: dict[str, tuple[list[str], str | None]] = {
        "floor": ([py, "-c", "pass"], None),
        "version": ([*brain, "--version"], None),
        "help": ([*brain, "--help"], None),
        "guard-prefilter": (["bash", "-p", str(HOOKS / "guard.sh"), "shell"], _shell("ls -la", work)),
        "guard-shell": (["bash", "-p", str(HOOKS / "guard.sh"), "shell"], _shell("rm -f build/out.txt", work)),
        "guard-edit": (["bash", "-p", str(HOOKS / "guard.sh"), "edit"], json.dumps(edit)),
    }
    if root is not None:
        if item:
            out["item-show"] = ([*brain, "--root", str(root), "item", "show", item], None)
        out["items"] = ([*brain, "--root", str(root), "items"], None)
        out["next"] = ([*brain, "--root", str(root), "next"], None)
        out["queue"] = ([*brain, "--root", str(root), "queue"], None)
    out["sample-tick"] = ([*brain, "sample", "--tick"], None)
    return out


def _shell(command: str, work: Path) -> str:
    return json.dumps({"tool_name": "Bash", "cwd": str(work), "session_id": "perfbench",
                       "tool_input": {"command": command}})


def run_once(argv: list[str], stdin: str | None, env: dict[str, str], cwd: Path) -> tuple[float, int]:
    """One run's wall time in ms and its exit code."""
    t0 = time.perf_counter()
    proc = subprocess.run(argv, input=stdin, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=env, cwd=cwd)   # utf-8: a command's output in the console's code page is no error
    return (time.perf_counter() - t0) * 1000, proc.returncode


def summary(times: list[float]) -> dict[str, float]:
    """n, p50, p95 and max of ``times`` (ms); p95 by the inclusive method, the max for fewer than 2 runs."""
    ordered = sorted(times)
    p95 = statistics.quantiles(ordered, n=20, method="inclusive")[18] if len(ordered) > 1 else ordered[-1]
    return {"n": len(ordered), "p50": round(statistics.median(ordered), 1), "p95": round(p95, 1),
            "max": round(ordered[-1], 1)}


def imports(argv: list[str], stdin: str | None, env: dict[str, str], cwd: Path) -> dict[str, float]:
    """The import time (ms, the top-level modules' cumulative times) and the brain modules a Python case imports."""
    if not argv or argv[0] != sys.executable:
        return {}
    proc = subprocess.run([argv[0], "-X", "importtime", *argv[1:]], input=stdin, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env, cwd=cwd)
    total, brain = 0, 0
    for m in re.finditer(r"^import time:\s+\d+ \|\s+(\d+) \|( *)(\S+)", proc.stderr, re.M):
        if len(m.group(2)) == 1:   # a top-level import: its cumulative time holds its children's
            total += int(m.group(1))
        brain += m.group(3) == "brain" or m.group(3).startswith("brain.")
    return {"import_ms": round(total / 1000, 1), "brain_modules": brain}


def bench(runs: int, root: Path | None, item: str | None, home: bool, with_imports: bool,
          only: list[str] | None = None) -> list[dict]:
    """Each case's summary, its budget and whether it holds."""
    rows = []
    with tempfile.TemporaryDirectory(prefix="brain-perfbench-") as tmp:
        work = Path(tmp) / "work"
        work.mkdir()
        (work / "notes.txt").write_text("a\n", encoding="utf-8")
        env = dict(os.environ, BRAIN_PYTHON=sys.executable)
        env.pop("PYTHONDONTWRITEBYTECODE", None)   # an installed engine has its bytecode: the warm-up writes it
        if not home:   # a fresh user's home, ~/.brain in it: not a scratch BRAIN_HOME, which the guards treat apart
            env.pop("BRAIN_HOME", None)
            env["HOME"] = env["USERPROFILE"] = str(Path(tmp) / "home")
            (Path(tmp) / "home").mkdir()
        for name, (argv, stdin) in cases(root, item, work).items():
            if only and name not in only:
                continue
            if argv[0] == "bash" and shutil.which("bash") is None:
                rows.append({"case": name, "skipped": "no bash on PATH"})
                continue
            # a warm-up, timed as cold: the bytecode caches and the YAML cache written, the files in the page cache
            cold, _ = run_once(argv, stdin, env, work)
            results = [run_once(argv, stdin, env, work) for _ in range(runs)]
            failed = next((code for _, code in results if code), 0)   # a run that failed was not measured
            row = {"case": name, **summary([t for t, _ in results]), "cold": round(cold, 1), "exit": failed}
            budget = BUDGETS.get(name)
            if budget is not None:
                row.update(budget=budget, ok=not failed and row["p95"] <= budget)
            if with_imports:
                row.update(imports(argv, stdin, env, work))
            rows.append(row)
    return rows


def render(rows: list[dict]) -> str:
    lines = [f"{'case':16} {'n':>3} {'cold':>8} {'p50':>8} {'p95':>8} {'max':>8} {'budget':>7}  verdict  (ms)"]
    for r in rows:
        if "skipped" in r:
            lines.append(f"{r['case']:16} skipped: {r['skipped']}")
            continue
        budget = f"{r['budget']}" if "budget" in r else "-"
        verdict = f"exit {r['exit']}" if r["exit"] else ("ok" if r["ok"] else "OVER") if "budget" in r else ""
        extra = f"  imports {r['import_ms']} ms, {r['brain_modules']} brain modules" if "import_ms" in r else ""
        lines.append(f"{r['case']:16} {r['n']:>3} {r['cold']:>8} {r['p50']:>8} {r['p95']:>8} {r['max']:>8} "
                     f"{budget:>7}  {verdict:7}{extra}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m brain.perfbench", description=__doc__.split("\n\n")[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--runs", type=int, default=20, help="runs per case, after one warm-up (default 20)")
    p.add_argument("--root", type=Path, help="a repo with a graph store: adds the read commands (next, queue)")
    p.add_argument("--item", help="an item of --root's store: adds item show")
    p.add_argument("--case", action="append", dest="only", metavar="NAME", help="only this case (repeatable)")
    p.add_argument("--home", action="store_true", help="the real BRAIN_HOME (default: a temporary one)")
    p.add_argument("--imports", action="store_true", help="each command case's import time and brain modules")
    p.add_argument("--check", action="store_true", help="exit 1 when a case breaks its budget")
    p.add_argument("--json", action="store_true", help="one JSON object: the cases' rows")
    args = p.parse_args(argv)
    if args.runs < 1:
        p.error("--runs must be at least 1")
    rows = bench(args.runs, args.root, args.item, args.home, args.imports, args.only)
    print(json.dumps({"python": sys.version.split()[0], "platform": sys.platform, "rows": rows}, indent=1)
          if args.json else render(rows))
    return 1 if args.check and any(r.get("ok") is False for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
