"""``brain agenda``: the owner's tasks of the day, or of seven days with ``--week``, per store and sphere, at zero token
(brain.agenda); the weekly review with ``--review`` (brain.lifereview); the tasks as an iCalendar file with ``--ics``
(brain.vtodo). ``brain today`` (brain.commands.today) is the day's."""

from __future__ import annotations

import sys
from pathlib import Path

from .. import agenda, config, gestures, graph, typologies
from ._common import _print_json, _scope

ORDER = 27   # its place in brain --help's list of commands (brain.commands), after brain today
USAGE_ORDER = 27   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain agenda [--week | --review] [--project P | --scope REF | --all] [--json]   what brain today prints; --week: over
                 seven days, today first (what falls due or is scheduled in them); --review: the weekly review, zero
                 token: the notes inbox, what is overdue, the goals with no next action, what has waited on someone for
                 more than seven days, the icebox in the first week of a month
  brain agenda --ics FILE [--project P | --scope REF | --all]   the tasks as an iCalendar file (VTODO, docs/formats.md,
                 « Task fields ») for a calendar application to read; - prints it. What is confidential or stricter (a
                 project's floor, its items in another project's store, a store's class) is left out
"""


def options(p) -> None:
    """The scope and the output, brain today's too."""
    p.add_argument("--all", action="store_true", help="every registered project (an agent's session: without the "
                                                      "personal sphere's)")
    p.add_argument("--scope", help="the projects of a node's subtree in the scope tree (brain scopes): an id, a path of "
                                   "ids, global (= --all), . or ..")
    p.add_argument("--json", action="store_true", help="the document (v 1): the window, each project's sphere and rows")


def register(sub, ctx) -> None:
    p = sub.add_parser("agenda", help=f"{ctx.who}'s tasks: overdue, due, scheduled, then the next actions by area; "
                                      "--week: over seven days; --review: the weekly review; --ics: a calendar file")
    what = p.add_mutually_exclusive_group()
    what.add_argument("--week", action="store_true", help="seven days, today first (default: today)")
    what.add_argument("--review", action="store_true", help="the weekly review: inbox, overdue, goals with no next "
                                                            "action, long waits, the icebox's monthly turn")
    what.add_argument("--ics", metavar="FILE", help="write the tasks to FILE as iCalendar VTODOs (- prints them): read "
                                                    "by an application, never read back")
    options(p)


def run(args, root: Path) -> int:
    if args.ics is not None:
        return _ics(args, root)
    if args.review:
        from .. import lifereview
        return show("brain agenda", args, root, lifereview.collect, lifereview.lines)
    return show("brain agenda", args, root, _over(agenda.WEEK if args.week else 1))


def _over(days: int):
    return lambda projs, root: agenda.collect(projs, root, days)


def _refused(what: str) -> int:
    print(f"{what}: the personal sphere's tasks are {config.name_of()}'s, in their own terminal: an agent's session "
          "reads its own project's only", file=sys.stderr)
    return 2


def show(what: str, args, root: Path, collect=None, lines=agenda.lines) -> int:
    """What ``collect`` (the day's agenda) reads of the scope, printed by ``lines``, for the command ``what``. In an
    agent's session the personal sphere's projects are left out, their number said and never their names; a scope that
    holds nothing else is refused (exit 2)."""
    projs = _scope(args, root)
    try:
        doc = (collect or _over(1))(projs, root)
    except (typologies.CatalogError, graph.GraphError) as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    if doc["left_out"] and not doc["projects"]:
        return _refused(what)
    if doc["left_out"]:
        print(f"{what}: {agenda.left_out(doc['left_out'])} (an agent's session does not read them)", file=sys.stderr)
    if args.json:
        _print_json(doc)
    else:
        print("\n".join(lines(doc)))
    return 0


def _ics(args, root: Path) -> int:
    """The scope's tasks into a file: exit 1 when nothing was written (no task, a store that does not parse, one that is
    not here and whose tasks the export before holds, a doubt on what is confidential, a scope or a registry that is not
    read), 2 when refused."""
    import yaml
    from .. import classes, vtodo
    if args.json:
        print("brain agenda: --ics writes a calendar file: it has no --json", file=sys.stderr)
        return 2
    path = None if args.ics == "-" else Path(args.ics)
    if path and not vtodo.replaceable(path):
        print(f"brain agenda: {args.ics!r} exists and is no export of this command: not replaced", file=sys.stderr)
        return 2
    try:
        doc = vtodo.collect(_scope(args, root), root)
    except (typologies.CatalogError, graph.GraphError, classes.ClassError, yaml.YAMLError, OSError, ValueError) as exc:
        return _nothing(" ".join(str(exc).split()), path)
    except SystemExit as exc:   # a scope that names nothing
        if not isinstance(exc.code, str):
            raise
        return _nothing(exc.code.removeprefix("brain: "), path)
    if doc["left_out"] and not doc["seen"] and not doc["kept"]:
        return _refused("brain agenda")
    for note in vtodo.notes(doc):
        print(f"brain agenda: {note}", file=sys.stderr)
    if doc["broken"]:
        return _nothing("a store does not parse, the file would be partial", path)
    lost = vtodo.lost(doc, path, root) if path else []
    if lost:
        named = "" if gestures.agent_session() else f" ({', '.join(lost[:5])}{', ...' if len(lost) > 5 else ''})"
        return _nothing(f"{len(lost)} task(s) of the export before are in no store of this machine{named}, where a "
                        f"project or a store of the scope is missing: the file may be partial (delete {path} to write it "
                        "without them)", path)
    return _written(doc["tasks"], path) if doc["tasks"] else _nothing("no task to export", path)


def _nothing(why: str, path: Path | None) -> int:
    print(f"brain agenda: {why}, nothing written{_before(path)}", file=sys.stderr)
    return 1


def _before(path: Path | None) -> str:
    """What the export before still holds when none replaced it; '' without one."""
    if path is None or not path.exists():
        return ""
    return f"; {path} still holds the export before, its titles in clear: delete it if they must not stay there"


def _written(found: list[dict], path: Path | None) -> int:
    """The calendar of the tasks ``found`` in ``path``, or on the terminal without one."""
    from .. import stateio, vtodo
    text = vtodo.render(found)
    if path is None:
        sys.stdout.write(text.replace("\r\n", "\n"))   # a terminal's line ends; the file has RFC 5545's
        return 0
    try:
        stateio.write_atomic(path, text, vtodo.mode(path))
    except OSError as exc:
        print(f"brain agenda: {path} not written: {exc}{_before(path)}", file=sys.stderr)
        return 1
    print(f"{len(found)} task(s) written to {path} (their titles in clear: keep it out of a public folder)")
    return 0
