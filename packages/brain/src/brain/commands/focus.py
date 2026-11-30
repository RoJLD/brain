"""``brain focus record``: append a focus timer's session outcome once to the owner's focus ledger (brain.focus)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .. import focus

ORDER = 442   # its place in brain --help's list of commands (brain.commands), after brain timed
PHASE = "early"   # its handlers: early only, before any root is resolved (brain.commands)
NO_PROJECT = {"focus"}   # its parsers that take no --project after them: the ledger is the machine's
USAGE_ORDER = 495   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain focus record [- | @FILE] [--at T] [--json]   a focus timer's session outcome (one JSON object with its
                 event_id; stdin by default, @FILE a file) appended once to $BRAIN_HOME/ledger/focus/<yyyy-mm>.jsonl
                 with v and recorded_at, its other keys kept: a replay of the same event_id appends nothing (duplicate,
                 exit 0); exit 1 on an outcome that is not valid (brain.focus, docs/formats.md)
"""


def _read(source: str) -> str:
    if source in ("", "-"):
        return sys.stdin.read()
    if source.startswith("@"):
        try:
            return Path(source[1:]).read_text(encoding="utf-8-sig")
        except OSError as exc:
            raise focus.FocusError(f"{source[1:]}: {exc.strerror or exc}") from None
    raise focus.FocusError(f"{source!r}: give - (stdin) or @FILE")


def early(args) -> int:
    """Machine-wide ledger: no project, no registry."""
    if getattr(args, "focus_cmd", None) != "record":
        print("brain: brain focus record [- | @FILE]: see brain focus --help", file=sys.stderr)
        return 2
    try:
        out = focus.record(focus.parse(_read(args.source)), at=args.at or "")
    except focus.FocusError as exc:
        print(f"brain: focus record: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:   # the ledger's folder not writable, a full disk: the timer retries; a replay is safe
        print(f"brain: focus record: {exc.filename or ''} {exc.strerror or exc}".replace("  ", " "), file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(out, ensure_ascii=False))
    elif out["status"] == focus.DUPLICATE:
        print(f"already recorded {out['event_id']} ({out['file']}): nothing appended")
    else:
        print(f"recorded {out['event_id']} in {out['file']}")
    return 0


def register(sub, ctx) -> None:
    fo = sub.add_parser("focus", help=f"{ctx.who}'s focus ledger: a focus timer's session outcomes, each recorded once")
    fs = fo.add_subparsers(dest="focus_cmd")
    fr = fs.add_parser("record", help="append one session outcome (JSON, with its event_id) once to the focus ledger: "
                                      "a replay of the same event_id appends nothing")
    fr.add_argument("source", nargs="?", default="-", help="- (stdin, the default) or @FILE: the outcome's JSON")
    fr.add_argument("--at", help="recorded_at (default: now, UTC)")
    fr.add_argument("--json", action="store_true", help="the result as JSON: v, event_id, status (recorded or "
                                                        "duplicate), file")
