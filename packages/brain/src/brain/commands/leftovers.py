"""``brain leftovers``: what a lot's note leaves to whoever continues, each point named by a node of the graph
(brain.leftovers, wi-brain-lot-leftovers-harvest): check a note, a folder or a session's notes, print a report's
first line, sweep a coordinator's notes folder. Machine-wide: no root."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from .. import leftovers

ORDER = 546   # its place in brain --help's list of commands (brain.commands): after brain handover
PHASE = "early"   # its handlers: early only, before any root is resolved (brain.commands)
USAGE_ORDER = 546   # its usage lines' place in brain --help's epilog, after brain handover's
RUNS_VIA = {   # brain perf --usage: how a subcommand that may never run from the CLI is reached (brain.adoption)
    "leftovers check": "wired: the close-item procedure, before a lot's report; the archive gate runs its library in "
                       "the guard (config.json guards.archive_leftovers)",
    "leftovers line": "wired: the close-item procedure, a lot's report's first line",
    "leftovers sweep": "on demand: a coordinator before archiving its lots",
}
USAGE = """\
  brain leftovers check [PATH...] [--session ID] [--archive] [--draft] [--store DIR]... [--json]   every point of
                 a note's Left, Not done, Follow-up and For whoever continues sections names an existing node (an
                 item, a DDR, a lesson; <id> props.<key>: the prop set on it), is now (ticked [x] once handled) or
                 none (format leftovers/v1); PATH a note or a folder of notes, --session the notes an app session
                 wrote (its transcript's Write calls in a shared notes folder); --archive counts a now point not
                 ticked as the archive gate does; --draft prints a brain item add to review per unresolved point,
                 never run; --store reads these stores instead of the registered projects'; exit 1 on a point left
                 to no item, 2 when nothing can be read
  brain leftovers line NOTE [--store DIR]...   a lot's report's first line: the ids its Left section names, its now
                 points, or none (fits the 400 characters a coordinator is relayed)
  brain leftovers sweep [--coordinator ID] [--draft] [--store DIR]... [--json]   the check over a coordinator's
                 shared notes folder (default: this session's, CLAUDE_CODE_HOST_SESSION_ID), now points counted:
                 what to file before archiving its lots
"""


def _known(args) -> leftovers.Known:
    stores = [Path(s) for s in (args.store or [])]
    return leftovers.known_ids(stores) if stores else leftovers.known_ids()


def _out(args, notes: list, now_open: bool) -> int:
    rep = leftovers.report(notes, now_open=now_open)
    if args.json:
        print(json.dumps(rep, indent=1, ensure_ascii=False))
    else:
        print("\n".join(leftovers.text_lines(notes, now_open=now_open)) or "no note")
        if getattr(args, "draft", False):
            drafts = [d for n in notes for d in leftovers.draft(n)]
            if drafts:
                print("\ndrafts to review (never run by this command): edit each id and title, then name the id in "
                      "its point")
                print("\n".join(drafts))
    return 0 if rep["ok"] else 1


def _check(args) -> int:
    paths = [Path(p) for p in args.paths]
    missing = [str(p) for p in paths if not p.exists()]
    if missing:
        raise leftovers.LeftoversError(f"not found: {', '.join(missing)}")
    if args.session:
        found = leftovers.notes_of_session(args.session)
        if not found and not paths:
            print(f"{args.session} wrote no note in a shared notes folder (or its transcript is not on this machine)")
            return 0
        paths += found
    if not paths:
        raise leftovers.LeftoversError("give a note, a folder of notes or --session ID")
    return _out(args, leftovers.check(paths, _known(args)), args.archive)


def _line(args) -> int:
    path = Path(args.note)
    if not path.is_file():
        raise leftovers.LeftoversError(f"not a file: {path}")
    note = leftovers.read(path, _known(args))
    if note.error:
        raise leftovers.LeftoversError(f"{path}: {note.error}")
    print(leftovers.line(note))
    return 0


def _sweep(args) -> int:
    who = args.coordinator or os.environ.get("CLAUDE_CODE_HOST_SESSION_ID", "")
    if not who:
        raise leftovers.LeftoversError("no --coordinator and no CLAUDE_CODE_HOST_SESSION_ID: whose notes folder?")
    folder = leftovers.group_folder(who)
    if folder is None:
        print(f"no shared notes folder for {who}")
        return 0
    return _out(args, leftovers.check([folder], _known(args)), True)


def early(args) -> int:
    """Exit 2 on what cannot be read: a path, a note, no session."""
    try:
        return {"check": _check, "line": _line, "sweep": _sweep}[args.leftovers_cmd](args)
    except (leftovers.LeftoversError, OSError) as exc:
        print(f"brain leftovers {args.leftovers_cmd}: {exc}", file=sys.stderr)
        return 2


def register(sub, ctx) -> None:
    sp = sub.add_parser("leftovers", help="what a lot's note leaves to whoever continues, each point an item "
                                          "(brain.leftovers)").add_subparsers(dest="leftovers_cmd", required=True)
    c = sp.add_parser("check", help="every point of a note's left sections names an existing node, now or none")
    c.add_argument("paths", nargs="*", metavar="PATH", help="a note, or a folder of notes (its *.md)")
    c.add_argument("--session", metavar="ID", help="the notes an app session (local_<uuid>) wrote")
    c.add_argument("--archive", action="store_true", help="a now point not ticked [x] counts, as at the archive gate")
    c.add_argument("--draft", action="store_true", help="print a brain item add per unresolved point, to review")
    c.add_argument("--store", action="append", metavar="DIR", help="a graph store (or a repo with notes/graph) "
                                                                    "to read instead of the registered projects'")
    c.add_argument("--json", action="store_true", help="the report (format leftovers/v1)")
    ln = sp.add_parser("line", help="a lot's report's first line: its Left ids, now points or none")
    ln.add_argument("note", metavar="NOTE")
    ln.add_argument("--store", action="append", metavar="DIR", help="a graph store to read instead")
    sw = sp.add_parser("sweep", help="the check over a coordinator's shared notes folder, now points counted")
    sw.add_argument("--coordinator", metavar="ID", help="the coordinator's app id (default this session's)")
    sw.add_argument("--draft", action="store_true", help="print a brain item add per unresolved point, to review")
    sw.add_argument("--store", action="append", metavar="DIR", help="a graph store to read instead")
    sw.add_argument("--json", action="store_true", help="the report (format leftovers/v1)")
