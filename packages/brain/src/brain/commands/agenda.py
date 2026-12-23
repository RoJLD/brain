"""``brain agenda``: the owner's tasks of the day, or of seven days with ``--week``, per store and sphere, at zero token
(brain.agenda). ``brain today`` (brain.commands.today) is the day's."""

from __future__ import annotations

import sys
from pathlib import Path

from .. import agenda, config, graph, typologies
from ._common import _print_json, _scope

ORDER = 27   # its place in brain --help's list of commands (brain.commands), after brain today
USAGE_ORDER = 27   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain agenda [--week] [--project P | --scope REF | --all] [--json]   what brain today prints; --week: over seven days,
                 today first (what falls due or is scheduled in them)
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
                                      "--week: over seven days")
    p.add_argument("--week", action="store_true", help="seven days, today first (default: today)")
    options(p)


def run(args, root: Path) -> int:
    return show("brain agenda", args, root, agenda.WEEK if args.week else 1)


def show(what: str, args, root: Path, days: int) -> int:
    """The agenda of the scope over ``days``, for the command ``what``. In an agent's session the personal sphere's
    projects are left out, their number said and never their names; a scope that holds nothing else is refused
    (exit 2)."""
    projs = _scope(args, root)
    try:
        doc = agenda.collect(projs, root, days)
    except (typologies.CatalogError, graph.GraphError) as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    if doc["left_out"] and not doc["projects"]:
        print(f"{what}: the personal sphere's tasks are {config.name_of()}'s, in their own terminal: an agent's session "
              "reads its own project's only", file=sys.stderr)
        return 2
    if doc["left_out"]:
        print(f"{what}: {agenda.left_out(doc['left_out'])} (an agent's session does not read them)", file=sys.stderr)
    if args.json:
        _print_json(doc)
    else:
        print("\n".join(agenda.lines(doc)))
    return 0
