"""``brain shift check``: a shift's data and its sheet say the same thing (brain.shiftsheet, docs/shift.md)."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path

ORDER = 443   # its place in brain --help's list of commands (brain.commands), after brain focus
PHASE = "early"   # its handlers: early only, before any root is resolved (brain.commands)
NO_PROJECT = {"shift"}   # its parsers that take no --project after them: it reads the files it is given
USAGE_ORDER = 496   # its usage lines' place in brain --help's epilog, after brain focus record's
USAGE = """\
  brain shift check FILE... [--json]   a shift's data (the front matter of its sheet, or a .yaml file beside a frozen
                 one: docs/shift.md) against the sheet: each step has its heading, each block its step, each SHA-256 is
                 the file's; exit 1 when one is refused. It reads only, and says nothing of whether the shift may start
"""


def early(args) -> int:
    """The files given, wherever they are: no project, no registry."""
    from .. import shiftsheet, termtext
    if getattr(args, "shift_cmd", None) != "check":
        print("brain: brain shift check FILE...: see brain shift --help", file=sys.stderr)
        return 2
    reports = [shiftsheet.check(Path(f)) for f in args.files]
    if args.json:
        print(json.dumps([asdict(r) for r in reports], indent=2, ensure_ascii=False))
    else:
        print(termtext.visible("\n".join(line for r in reports for line in _lines(r))))   # a file's text moves no terminal
    return 1 if any(r.errors for r in reports) else 0


def _lines(r) -> list[str]:
    notes = [f"  note: {n}" for n in r.notes]
    if r.errors:
        return [f"{r.file}: refused", *(f"  - {e}" for e in r.errors), *notes]
    unknown = f", duration not known: {', '.join(r.unknown_min)}" if r.unknown_min else ""
    return [f"{r.file}: the sheet and its data agree ({r.id}, {r.steps} step(s){unknown})", *notes]


def register(sub, ctx) -> None:
    sh = sub.add_parser("shift", help="a shift's sheet and its data (docs/shift.md): check that they say the same thing")
    ss = sh.add_subparsers(dest="shift_cmd")
    ck = ss.add_parser("check", help="each step has its heading, each block its step, each SHA-256 is the file's "
                                     "(exit 1 when refused)")
    ck.add_argument("files", nargs="+", metavar="FILE", help="a sheet with its front matter (.md), or the data file "
                                                             "beside a frozen sheet (.yaml, .yml)")
    ck.add_argument("--json", action="store_true", help="the reports: file, id, steps, unknown_min, errors, notes")
