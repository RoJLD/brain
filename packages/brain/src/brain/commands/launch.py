"""``brain launch``: the machine it runs on settled from its recipe (brain.launch, docs/launch.md): the plan, and the
owner's ``--apply``."""

from __future__ import annotations

from ._common import root_of

ORDER = 264   # its place in brain --help's list of commands (brain.commands)
PHASE = "early"   # its handlers: early only, before any root is resolved (brain.commands)
USAGE_ORDER = 303   # its usage lines' place in brain --help's epilog
NO_PROJECT = {"launch"}   # its parsers that take no --project after them: the recipe is the machine's
USAGE = """\
  brain launch [--apply] [--json]   settle the machine it runs on from its recipe (config.json hosts.<machine>: its
                 profile, projects, harnesses, schedules, GitHub credential, the projects' own install commands), step
                 by step, each read from the machine: {owner}'s gestures with their exact commands (the lingering
                 session, the GitHub token typed into gh, the Claude login, the engine and its plugin, git's identity,
                 the seat, the notification topic), what the brain does (the profile, the clones, the schedules, the
                 install commands) and the checks (the rules a session starts with, brain doctor). The plan changes nothing;
                 --apply, {owner}'s in their own terminal, does the brain's steps, then reads everything again; what
                 is left of {owner}'s goes to brain queue. --json: a lifecycle.report/v1 document. Exit 1 when a step
                 failed, 2 when refused (docs/launch.md)
"""


def early(args) -> int:
    """``brain launch``: the machine's own, whatever the folder it is typed in."""
    from .. import launch
    return launch.main(root_of(args), do=args.apply, as_json=args.json)


def register(sub, ctx) -> None:
    la = sub.add_parser("launch", help="settle the machine it runs on from its recipe (config.json hosts): the plan; "
                                       f"--apply, {ctx.who}'s, does the brain's steps")
    la.add_argument("--apply", action="store_true", help="do the brain's steps (clones, schedules, the projects' "
                                                         "install commands), outside an agent's shell")
    la.add_argument("--json", action="store_true", help="a lifecycle.report/v1 document, each step with its state, "
                                                        "who does it and the commands")
