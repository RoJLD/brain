"""``brain today``: the owner's tasks overdue, due and scheduled today, then the next actions by area, per store and
sphere, at zero token (brain.agenda; brain.commands.agenda prints it)."""

from __future__ import annotations

from pathlib import Path

from .agenda import options, show

ORDER = 26   # its place in brain --help's list of commands (brain.commands), after brain task
USAGE_ORDER = 26   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain today [--project P | --scope REF | --all] [--json]   {owner}'s open tasks (docs/formats.md, « Task fields »),
                 zero token: overdue, due today, scheduled today (or before, and still open), then the next actions by
                 area; those that wait on someone, are blocked or come later are counted. Of the folder's project, or
                 of the scope given, per sphere and project; an agent's session reads no task of the personal sphere
                 but its own project's. brain queue stays the decisions: a task is not one
"""


def register(sub, ctx) -> None:
    p = sub.add_parser("today", help=f"{ctx.who}'s tasks overdue, due and scheduled today, then the next actions by "
                                     "area")
    options(p)


def run(args, root: Path) -> int:
    return show("brain today", args, root, 1)
