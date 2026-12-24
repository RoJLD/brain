"""``brain leftovers``: what a lot's note leaves to whoever continues, each point named by a node of the graph
(brain.leftovers, wi-brain-lot-leftovers-harvest): check a note, a folder or a session's notes, print a report's
first line, sweep a coordinator's notes folder; machine-wide, no root. ``brain leftovers file`` (brain.followups,
wi-brain-report-followups) writes what a note leaves to no node as proposed items, in the store of the root."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .. import followups, graph, itemtwins, leftovers, modules
from . import item
from ._common import _store

ORDER = 546   # its place in brain --help's list of commands (brain.commands): after brain handover
PHASE = "both"   # its handlers: early for the checks (no root), then run with the root for file (brain.commands)
USAGE_ORDER = 546   # its usage lines' place in brain --help's epilog, after brain handover's
RUNS_VIA = {   # brain perf --usage: how a subcommand that may never run from the CLI is reached (brain.adoption)
    "leftovers check": "wired: the close-item procedure, before a lot's report; the archive gate runs its library in "
                       "the guard (config.json guards.archive_leftovers)",
    "leftovers line": "wired: the close-item procedure, a lot's report's first line",
    "leftovers sweep": "on demand: a coordinator before archiving its lots",
    "leftovers file": "on demand: a coordinator given a lot's report",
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
  brain leftovers file NOTE... [--write] [--take [NAME:]LINE[=ID]]... [--skip [NAME:]LINE]... [--lot NAME] [--pr REF]
                 [--prop k=v]...   each point a note leaves to no node, as one proposed item: its id (or a slug), its
                 first sentence as title, the priority proposed (never validated), the size, the module and where it
                 comes from, what the point does not give said missing; a point that an open or closed item, a branch
                 not merged yet or another point says already waits for --take; the plan writes nothing, --write writes
                 through brain item add; exit 1 while a point still waits, 2 on a choice or a note that cannot be read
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


def early(args) -> int | None:
    """Exit 2 on what cannot be read: a path, a note, no session. ``file`` goes on to :func:`run`, with the root."""
    if args.leftovers_cmd == "file":
        return None
    try:
        return {"check": _check, "line": _line, "sweep": _sweep}[args.leftovers_cmd](args)
    except (leftovers.LeftoversError, OSError) as exc:
        print(f"brain leftovers {args.leftovers_cmd}: {exc}", file=sys.stderr)
        return 2


def _notes(paths: list[str]) -> list[tuple[str, str]]:
    """(the name the plan gives it, its text) of each note, once; two notes of one name keep their paths."""
    files = {Path(p).resolve(): p for p in reversed(paths)}
    names = [f.name for f in files]
    out = []
    for f, typed in reversed(files.items()):
        if not f.is_file():
            raise followups.FollowupError(f"not a file: {typed}")
        if f.stat().st_size > leftovers.MAX_NOTE_BYTES:
            raise followups.FollowupError(f"{typed}: over {leftovers.MAX_NOTE_BYTES // 1024 // 1024} MiB: not read")
        out.append((f.name if names.count(f.name) == 1 else typed, f.read_text(encoding="utf-8-sig", errors="replace")))
    return out


def _given(pairs: list[str] | None) -> dict:
    """--prop's pairs: never one the point alone gives, nor the owner's priority."""
    out = {}
    for pair in pairs or []:
        k, eq, v = pair.partition("=")
        k = k.strip()
        if not eq or not k:
            raise followups.FollowupError(f"--prop {pair}: expected key=value")
        if followups.OWNERS_PROPS.fullmatch(k):
            raise followups.FollowupError(f"--prop {k}: the owner's to give (brain item priority)")
        if k in followups.OWN_PROPS:
            raise followups.FollowupError(f"--prop {k}: read from the point alone (brain item set changes it)")
        out[k] = v
    return out


def _add(args, root: Path, p: followups.Point, given: dict) -> int:
    """One item written by ``brain item add`` itself: its parser and its handler, so its checks and its proposals."""
    parser = argparse.ArgumentParser(prog="brain")
    item.register(parser.add_subparsers(dest="cmd"), None)
    props = [f"--prop={k}={v}" for k, v in followups.props(p, args.lot or "", args.pr or "", given).items()]
    add = parser.parse_args(["item", "add", p.id, f"--title={p.title}", *props])
    for k in ("store", "project", "project_obj", "root"):
        setattr(add, k, getattr(args, k, None))
    return item.run(add, root)


def _write(args, root: Path, store: Path, new: list, given: dict) -> int:
    """Each new item, in order; the first one refused stops the rest, and what is on the disk is said."""
    for p in new:
        try:
            refused = _add(args, root, p, given)
        except (graph.GraphError, OSError, ValueError, *graph.unreadable()) as exc:
            print(f"brain leftovers file: {type(exc).__name__}: {str(exc)[:300]}", file=sys.stderr)
            refused = 1
        if refused:
            held = leftovers.known_ids([store])   # read from the bytes: a file cut half-way is named, not parsed
            print(f"brain leftovers file: stopped at {p.id} ({p.ref}); written: "
                  f"{', '.join(o.id for o in new if o.id in held) or 'none'}; not written: "
                  f"{', '.join(o.id for o in new if o.id not in held) or 'none'}", file=sys.stderr)
            return 1
    print(f"{len(new)} item(s) written, each a proposal; name in its note the id of a point that had none")
    return 0


def run(args, root: Path) -> int:
    """``brain leftovers file``: the plan, then with --write each new item."""
    try:
        given, notes, store = _given(args.prop), _notes(args.notes), _store(args, root)
        registry = modules.registry(store, root)
        known = None if registry is None else {str(m["id"]) for m in registry}
        plan = followups.plan(notes, itemtwins.load(store, root), known, args.take or [], args.skip or [])
    except (followups.FollowupError, OSError, *graph.unreadable()) as exc:
        print(f"brain leftovers file: {exc}", file=sys.stderr)
        return 2
    if itemtwins.main_checkout(store):
        print(f"note: {store} is in the main checkout: what --write leaves there, uncommitted, can block its next pull "
              "(a worktree on a branch of its own is the place)")
    print("\n".join(followups.lines(plan, args.write)))
    new = plan.of("new")
    if args.write and new and _write(args, root, store, new, given):
        return 1
    return 1 if plan.left else 0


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
    fi = sp.add_parser("file", help="what a note leaves to no node, as proposed items: the plan, --write to write them")
    fi.add_argument("notes", nargs="+", metavar="NOTE", help="a lot's report or note (Markdown)")
    fi.add_argument("--write", action="store_true", help="write the new items (brain item add); without it, the plan")
    fi.add_argument("--take", action="append", metavar="[NAME:]LINE[=ID]",
                    help="file the point at that line though it waits for a choice, under ID when given (repeatable)")
    fi.add_argument("--skip", action="append", metavar="[NAME:]LINE", help="leave that point out (repeatable)")
    fi.add_argument("--lot", metavar="NAME", help="who left the points (default: each note's name, its date out)")
    fi.add_argument("--pr", metavar="REF", help="the pull request that left them, said in each item's origin")
    fi.add_argument("--prop", action="append", metavar="K=V", help="a prop for each item written, e.g. repo=lab "
                                                                   "(repeatable; the point's own module wins)")
