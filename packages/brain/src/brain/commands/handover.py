"""``brain handover``: the coordinators' hand-over note, its one successor (brain.handoverclaim) and the guard's
conditions checked before the Remote Control calls; the chain root, the owner's mark (brain.succession,
wi-brain-handover-command). Machine-wide: no root."""

from __future__ import annotations

import json
import sys

from .. import handoverclaim, handoverdraft, sessions, succession

ORDER = 545   # its place in brain --help's list of commands (brain.commands): after sessions
PHASE = "early"   # its handlers: early only, before any root is resolved (brain.commands)
USAGE_ORDER = 545   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain handover write [--from FILE|-] [--successor NAME] [--successor-task ID] [--id ID]   the coordinator's
                 hand-over note in
                 <BRAIN_HOME>/handover/coordinator-<date>-<name>.md, its first line its own app id (From <id> (<name>),
                 <date> UTC), then the successor's name and the body (FILE, - for stdin); with --successor, the
                 successor's brief beside it (<note>.brief.txt), its first line carrying ultracode (on at every
                 hand-over), to start the successor with; with --successor-task, the note is offered to the run of the
                 app's scheduled task ID, which the coordinator fires next (refused, exit 2, once a session took over
                 from this one; written again without it, the offer is withdrawn, and a note already taken or a record
                 that cannot be read is said: exit 2, the note written)
  brain handover claim [--note FILE] [--id ID] [--json]   the successor's first command: this session takes the newest
                 note offered in the last 6 hours and no other session can (the same one when it asks again); exit 0
                 with the note and the next steps, 3 when none waits (stop there), 1 when the one --note names, offered
                 or not, is another session's, 2 when the record cannot be read; --list: each note offered or taken,
                 by whom, nothing taken
  brain handover task-prompt   the fixed prompt {owner} pastes once into the Manual scheduled task they create in the
                 app: run brain handover claim, follow what it prints, stop when no note waits
  brain handover draft [--id ID] [--chain FILE] [--updates N] [--json]   the hand-over note drafted, to complete
                 and pass to brain handover write --from FILE: the run mode's threshold (else the owner's 60 %
                 mandate), the context now, the chain log and its last UPDATE lines, the live and stalled children
                 with both ids, their PRs and what waits on the owner (the session tree: the app's files, else the
                 ledger and the briefs), then TODO sections; the successor is proposed as a card (an unattended start
                 is the app's limit)
  brain handover wait --successor ID [--id ID] [--timeout S] [--json]   wait, bounded (default 120 s, at most 600),
                 for the successor's first turn before Remote Control on for it; exit 0 once it is live, 1 when the
                 bound passed with it still starting or when it is no successor of this session (archived, another's,
                 not a coordinator), 2 when the app's files cannot be read or an id is malformed
  brain handover check [--id ID] [--successor ID] [--json]   the guard's conditions before Remote Control: a
                 coordinator by name (or a chain root), started by one (or by a root), its note under 6 h old, its
                 successors live and detached; its children (each session it started: archived, detached or
                 blocking, which it detaches before its archive: only it can); and its predecessor, which the
                 incoming coordinator archives first, once none of the predecessor's children blocks; exit 1 when this
                 session may not hand over (with --successor: or Remote Control on for it would be refused; a
                 blocking child changes no exit code), 2 when the app's files cannot be read (where they are on another
                 machine, its children and its predecessor's are still listed, from the ledger and the briefs)
  brain handover root [ID] [--reason TEXT] [--clear]   {owner}'s, in their own terminal: mark the session they started
                 as a coordinators' chain root (it hands over without a name; the coordinators it starts pass the
                 parent condition), until --clear; no ID: the marked roots
"""


def _withdraw(host: str | None) -> str:
    """A note written without a task: its earlier offer withdrawn (said), or why another successor may still come, or
    came ('' when none can)."""
    try:
        if handoverclaim.withdraw(host):
            print("the earlier offer to a scheduled task withdrawn (no --successor-task this time)")
        done = handoverclaim.taken(host)
    except succession.SuccessionError as exc:
        return f"an earlier offer to a scheduled task may still stand: {exc}"
    return f"{done}: start no second successor" if done else ""


def _write(args) -> int:
    body = sys.stdin.read() if args.from_ == "-" else succession.read_body(args.from_) if args.from_ else ""
    task = args.successor_task
    if task is not None:
        f = handoverclaim.offer(body, task, host=args.id, successor=args.successor or "")
    else:
        f = succession.write_note(body, host=args.id, successor=args.successor or "")
    print(f"hand-over note written: {f}")
    left = "" if task is not None else _withdraw(args.id)
    if task is not None:
        print(f"offered to the scheduled task {task}: fire it once (run_scheduled_task), then brain handover claim "
              "--list until a session took the note; a refused or silent run: propose the successor as a card")
    if args.successor:   # the successor's brief, its first line with ultracode (on at every hand-over)
        b = succession.write_brief(f, host=args.id, successor=args.successor,
                                   offered=task is not None or bool(left))
        print(f"successor's brief written: {b}" + (
            "" if left else " (the card's, should the run fail)" if task is not None else
            " (its first line carries ultracode: start the successor with it)"))
    elif succession.drop_brief(f):
        print("the earlier successor's brief beside it removed (no --successor this time)")
    if task is None and not left:   # offered: said above; taken already: no second start
        print("next: brain handover check, then the start (its brief first), brain handover wait --successor <its id>, "
              "Remote Control on for it, the children told, Remote Control off on yourself (the coordinator-handover "
              "procedure)")
    if left:
        print(f"brain handover write: the note is written, but {left}", file=sys.stderr)
    return 2 if left else 0


def _claim(args) -> int:
    if args.list:
        notes = handoverclaim.rows()
        print(json.dumps(notes, indent=1, sort_keys=True) if args.json else "\n".join(handoverclaim.listing(notes)))
        return 0
    try:
        r = handoverclaim.claim(args.note, host=args.id)
    except handoverclaim.Taken as exc:
        print(f"brain handover claim: {exc}: stop here", file=sys.stderr)
        return 1
    print(json.dumps(r, indent=1, sort_keys=True) if args.json else "\n".join(handoverclaim.lines(r)))
    return 0 if r["claimed"] else handoverclaim.NONE


def _task_prompt(args) -> int:
    print(handoverclaim.task_prompt(), end="")
    return 0


def _wait(args) -> int:
    r = succession.wait(args.successor, args.id, timeout=args.timeout)
    if args.json:
        print(json.dumps(r, indent=1, sort_keys=True))
    elif r["ok"]:
        print(f"{r['successor']} is {r['state']} after {r['waited_s']} s: turn Remote Control on for it now"
              + ("" if r["detached"] else "; detach it (detach_session) before Remote Control off on yourself"))
    else:
        print(f"{r['successor']} ({r['state']}): {r['why']}" + (
            "; Remote Control on still passes while it starts (engine 0.4.0 and later): on a refusal that says it "
            "is unknown, wait again and retry once" if r["why"].startswith("no first turn") else ""))
    return 0 if r["ok"] else 1


def _draft(args) -> int:
    d = handoverdraft.draft(args.id, chain=args.chain, n=args.updates)
    print(json.dumps(d, indent=1, sort_keys=True) if args.json else handoverdraft.render(d), end="\n" * args.json)
    return 0


def _check(args) -> int:
    if sessions.app_index() is None:   # the app runs on another machine: its children from the ledger and the briefs
        r = handoverdraft.remote_check(args.id)
        print(json.dumps(r, indent=1, sort_keys=True) if args.json else "\n".join(handoverdraft.remote_lines(r)))
        return 2
    r = succession.check(args.id, successor=args.successor or "")
    print(json.dumps(r, indent=1, sort_keys=True) if args.json else "\n".join(succession.lines(r)))
    return 0 if r["ok"] and (r["on"] or not args.successor) else 1


def _root(args) -> int:
    if not args.host and args.clear:
        raise succession.SuccessionError("--clear needs the root's ID")
    if not args.host:
        rows = succession.roots()
        for h, r in sorted(rows.items()):
            print(f"{h}  {r.get('at', '')}  {r.get('title', '')}  {r.get('reason', '')}".rstrip())
        print("" if rows else "no chain root marked", end="\n" if not rows else "")
        return 0
    if args.clear:
        print(f"{args.host}: " + ("mark removed" if succession.clear_root(args.host) else "was not marked"))
        return 0
    succession.mark_root(args.host, args.reason or "")
    print(f"{args.host}: marked a coordinators' chain root (it may hand over; the coordinators it starts pass "
          "the parent condition)")
    return 0


def early(args) -> int:
    """Exit 2 on a refusal or what cannot be read: the app's files, an id, the owner's mark from a session (a claim's
    own exits beside it: 1 another session's note, 3 none waits)."""
    try:
        return {"write": _write, "draft": _draft, "check": _check, "wait": _wait, "root": _root, "claim": _claim,
                "task-prompt": _task_prompt}[args.ho_cmd](args)
    except (succession.SuccessionError, OSError) as exc:
        print(f"brain handover {args.ho_cmd}: {exc}", file=sys.stderr)
        return 2


def register(sub, ctx) -> None:
    sp = sub.add_parser("handover", help="the coordinators' hand-over: the note and its draft, the guard's "
                                         "conditions, the chain "
                                         "root (brain.succession)").add_subparsers(dest="ho_cmd", required=True)
    w = sp.add_parser("write", help="write this coordinator's hand-over note, its own app id first")
    w.add_argument("--from", dest="from_", metavar="FILE", help="the note's body (- for stdin)")
    w.add_argument("--successor", metavar="NAME", help="the successor's name, e.g. coordinator-034")
    w.add_argument("--successor-task", metavar="ID", help="offer the note to the run of this scheduled task of the "
                   "app, which you fire next (its id: list_scheduled_tasks)")
    w.add_argument("--id", metavar="ID", help="the session's app id (default CLAUDE_CODE_HOST_SESSION_ID)")
    d = sp.add_parser("draft", help="the hand-over note drafted from the chain log, the children, the PRs and the "
                                    "waits, to complete")
    d.add_argument("--id", metavar="ID", help="the session's app id (default CLAUDE_CODE_HOST_SESSION_ID)")
    d.add_argument("--chain", metavar="FILE", help="the chain log (default: of the notes this session and its "
                   "ancestors wrote, the last written with UPDATE lines)")
    d.add_argument("--updates", type=int, default=handoverdraft.UPDATES, metavar="N",
                   help=f"the chain log's last N UPDATE lines (default {handoverdraft.UPDATES})")
    d.add_argument("--json", action="store_true", help="stable keys")
    cl = sp.add_parser("claim", help="this session takes one offered hand-over note, that no other session can then")
    cl.add_argument("--note", metavar="FILE", help="this note, offered or not (default the newest offered)")
    cl.add_argument("--id", metavar="ID", help="the session's app id (default CLAUDE_CODE_HOST_SESSION_ID)")
    cl.add_argument("--list", action="store_true", help="the notes offered and who took them; nothing taken")
    cl.add_argument("--json", action="store_true", help="stable keys")
    sp.add_parser("task-prompt", help="the fixed prompt of the Manual scheduled task that starts a successor")
    c = sp.add_parser("check", help="the guard's hand-over conditions for this session, and its predecessor")
    c.add_argument("--id", metavar="ID", help="the session's app id (default CLAUDE_CODE_HOST_SESSION_ID)")
    c.add_argument("--successor", metavar="ID", help="the successor to check (default the first one found)")
    c.add_argument("--json", action="store_true", help="stable keys")
    wt = sp.add_parser("wait", help="wait, bounded, for the successor's first turn before Remote Control on for it")
    wt.add_argument("--successor", metavar="ID", required=True, help="the successor's app id (local_<uuid>)")
    wt.add_argument("--id", metavar="ID", help="this session's app id (default CLAUDE_CODE_HOST_SESSION_ID)")
    wt.add_argument("--timeout", type=float, default=succession.WAIT_S,
                    help=f"seconds, default {succession.WAIT_S}, at most {succession.WAIT_MAX_S}")
    wt.add_argument("--json", action="store_true", help="stable keys")
    r = sp.add_parser("root", help=f"{ctx.who}'s, in their own terminal: mark a coordinators' chain root")
    r.add_argument("host", nargs="?", metavar="ID", help="the root session's app id (local_<uuid>)")
    r.add_argument("--reason", metavar="TEXT", help="why, kept with the mark")
    r.add_argument("--clear", action="store_true", help="remove the mark")
