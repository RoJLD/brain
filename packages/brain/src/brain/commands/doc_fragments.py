"""``brain doc-fragments``: a Markdown document's lists kept as folders of one file per entry (brain.docfragments,
wi-brain-engine-hot-files): the check that each region is what its fragments assemble, and ``--write``, which
assembles it.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from .. import docfragments

ORDER = 48   # its place in brain --help's list of commands (brain.commands)
PHASE = "early"   # its handlers: early only, before any root is resolved (brain.commands)
USAGE_ORDER = 35   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain doc-fragments [FILE]... [--repo-dir D] [--write] [--json]   the regions of a repo's Markdown documents kept
                 as fragments (<!-- fragments: DIR --> ... <!-- /fragments -->: DIR's _head.md, its other *.md in
                 the order of their names, its _tail.md; docs/formats.md, « Doc fragments »): exit 1 when one is not
                 what its fragments assemble or a marker is wrong (no end, an unknown word, a missing or empty
                 folder); --write assembles the stale ones. FILE: those documents only (default: every tracked or
                 untracked *.md of the repo that holds a region)
"""


def _top(repo_dir: str) -> Path:
    d = Path(repo_dir).resolve() if repo_dir else Path.cwd()
    try:
        out = subprocess.run(["git", "-C", str(d), "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                             timeout=30)
    except (OSError, subprocess.SubprocessError):
        return d
    return Path(out.stdout.strip()).resolve() if out.returncode == 0 and out.stdout.strip() else d


def _rel(path: Path, top: Path) -> str:
    try:
        return path.resolve().relative_to(top).as_posix()
    except ValueError:
        return str(path)


def _json(top: Path, found, errors: list[str], written: list[Path]) -> None:
    print(json.dumps({"format": docfragments.FORMAT, "errors": errors, "written": [_rel(d, top) for d in written],
                      "regions": [{"doc": _rel(r.doc, top), "line": r.line, "folder": _rel(r.folder, top),
                                   "fragments": r.fragments, "stale": r.stale and r.doc not in written}
                                  for r in found]}, ensure_ascii=False, indent=1, sort_keys=True))


def _text(top: Path, found, errors: list[str], written: list[Path], wrote: bool) -> None:
    for r in found:
        state = "written" if r.doc in written and r.stale else "stale" if r.stale else "up to date"
        print(f"{_rel(r.doc, top)}:{r.line}  {_rel(r.folder, top)} ({r.fragments} fragments): {state}")
    for e in errors:
        print(f"error: {e}", file=sys.stderr)
    stale = [r for r in found if r.stale and r.doc not in written]
    if stale:
        print(f"brain doc-fragments: {len(stale)} region(s) stale: brain doc-fragments --write", file=sys.stderr)
    if errors and wrote:
        print("brain doc-fragments: nothing written while a marker or a folder is wrong", file=sys.stderr)
    if not found and not errors:
        print("brain doc-fragments: no region in this repository")


def early(args) -> int:
    """Any folder, a brain or not (CI's checkout of the engine holds no graph store)."""
    top = _top(args.repo_dir)
    docs = [Path(f).resolve() for f in args.files] if args.files else None
    missing = [str(f) for f in docs or [] if not f.is_file()]
    if missing:
        print(f"brain doc-fragments: no such file: {', '.join(missing)}", file=sys.stderr)
        return 2
    found, errors = docfragments.scan(top, docs)
    written = docfragments.write(found) if args.write and not errors else []
    if args.json:
        _json(top, found, errors, written)
    else:
        _text(top, found, errors, written, args.write)
    return 1 if errors or any(r.stale and r.doc not in written for r in found) else 0


def register(sub, ctx) -> None:
    p = sub.add_parser("doc-fragments", help="a Markdown document's regions assembled from a folder of fragments, "
                                             "one file per entry: the check, and --write (brain.docfragments)")
    p.add_argument("files", nargs="*", metavar="FILE", help="these documents only (default: every *.md of the repo "
                                                             "that holds a region)")
    p.add_argument("--repo-dir", default="", help="the repository (default: the current folder's)")
    p.add_argument("--write", action="store_true", help="assemble the stale regions in place")
    p.add_argument("--json", action="store_true", help="stable keys")
