#!/usr/bin/env python3
"""The engine's dependency lock (wi-brain-dependency-lock, threat T27; brain.depslock says what it holds and why).

    python packages/brain/installer/deps_lock.py --check      # the CI's supply-chain job: stdlib, exit 1 on a finding
    python packages/brain/installer/deps_lock.py --refresh    # rewrite locks/*.in and locks/*.txt (needs uv)
    python packages/brain/installer/deps_lock.py --refresh --upgrade   # and move every pin to its latest release

--check refuses a lock that drifted from the pyproject files (a dependency not locked, a pin outside its specifier, an
entry with no sha256, two versions of a package) and a workflow that runs an action by a moving tag or installs with
pip outside a lock. --refresh keeps the pins already locked unless --upgrade: a new dependency is resolved, the others
stay. Either way the diff is reviewed in the PR that carries it.

--refresh runs ``uv pip compile --universal --generate-hashes`` (uv on the PATH, or --uv PATH): pip-compile resolves for
one platform and one Python, and the lock must hold Windows and Linux, Python 3.10 and later (tomli below 3.11,
colorama on Windows). uv is needed only here, by the maintainer; an install needs pip alone.
"""

from __future__ import annotations

import argparse
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
REFRESH = "python packages/brain/installer/deps_lock.py --refresh"


def depslock():
    """brain.depslock loaded alone (no import of the brain package, nothing installed)."""
    path = ROOT / "packages" / "brain" / "src" / "brain" / "depslock.py"
    spec = importlib.util.spec_from_file_location("brain_depslock", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def refresh(root: Path, uv: str, upgrade: bool) -> int:
    dl = depslock()
    locks = root / dl.LOCKS
    want = dl.inputs(root)
    for group, reqs in want.items():
        (locks / f"{group}.in").write_text(dl.render_in(group, reqs), encoding="utf-8", newline="\n")
    # ci first, the superset; every other group is compiled against it, so a package has one version everywhere
    order = ["ci", *sorted(g for g in want if g != "ci")]
    for group in order:
        cmd = [uv, "pip", "compile", f"{group}.in", "-o", f"{group}.txt", "--universal", "--python-version", "3.10",
               "--generate-hashes", "--custom-compile-command", REFRESH, "--quiet", "-c", "bounds.txt"]
        if group != "ci":
            cmd += ["-c", "ci.txt"]
        if upgrade and group == "ci":
            cmd.append("--upgrade")
        print("refresh  " + " ".join(cmd[1:]))
        done = subprocess.run(cmd, cwd=locks, timeout=1800)
        if done.returncode != 0:
            print(f"refresh  uv pip compile {group} failed (exit {done.returncode})", file=sys.stderr)
            return 1
        text = (locks / f"{group}.txt").read_text(encoding="utf-8")
        (locks / f"{group}.txt").write_text(text.replace("\r\n", "\n"), encoding="utf-8", newline="\n")
    found = dl.check_locks(root)
    for f in found:
        print(f"lock     {f}", file=sys.stderr)
    return 1 if found else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--check", action="store_true", help="the locks and the workflows (stdlib; exit 1 on a finding)")
    what.add_argument("--refresh", action="store_true", help="rewrite locks/*.in and locks/*.txt with uv")
    ap.add_argument("--upgrade", action="store_true", help="with --refresh: every pin to its latest release")
    ap.add_argument("--uv", default=None, help="the uv executable (default: uv on the PATH)")
    ap.add_argument("--root", type=Path, default=ROOT, help="the engine's checkout (default: this one)")
    args = ap.parse_args(argv)
    if args.refresh:
        uv = args.uv or shutil.which("uv")
        if not uv:
            print("refresh  needs uv (pip install uv, or --uv PATH): it resolves one lock for every platform",
                  file=sys.stderr)
            return 2
        return refresh(args.root, uv, args.upgrade)
    found = depslock().check(args.root)
    for f in found:
        print(f"refused  {f}")
    if not found:
        print("ok       every dependency locked by hash, every action pinned by commit (T27)")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
