"""``brain prepush``: the pre-push hook that refuses a push to main or master and a force push outside refs/claims/,
for every harness (brain.prepush, wi-brain-main-prepush-guard)."""

from __future__ import annotations

from pathlib import Path

ORDER = 491   # its place in brain --help's list of commands (brain.commands)
PHASE = "early"   # its handlers: early only, before any root is resolved (brain.commands)
USAGE_ORDER = 152   # its usage lines' place in brain --help's epilog
NO_PROJECT = ("prepush",)
USAGE = """\
  brain prepush install [--repo R]... [--apply] [--json]   the pre-push hook in each repo's hooks folder (shared by
                        its worktrees; default the current repo): git runs it before every push, whatever the
                        harness, and it refuses a push to main or master and a non-fast-forward push outside
                        refs/claims/; the plan, --apply writes it; a pre-push hook that is not the brain's is never
                        overwritten (exit 1). The installer runs it on every clone the brain writes. The audit of
                        what goes around it (git push --no-verify): brain check --history
"""


def early(args) -> int:
    from .. import prepush
    return prepush.install([Path(r).resolve() for r in (args.repo or ["."])], args.apply, args.json)


def register(sub, ctx) -> None:
    pp = sub.add_parser("prepush", help="the pre-push hook refusing a push to main or master and a force push "
                                        "outside refs/claims/, for every harness: install")
    psub = pp.add_subparsers(dest="prepush_cmd", required=True)
    ins = psub.add_parser("install", help="the plan of writing the hook in each repo's hooks folder; --apply writes "
                                          "it (another pre-push hook is never overwritten)")
    ins.add_argument("--repo", action="append", metavar="R", help="a repo's checkout (repeat it; default the "
                                                                   "current folder's)")
    ins.add_argument("--apply", action="store_true", help="write the hook")
    ins.add_argument("--json", action="store_true", help="stable keys per repo: repo, file, state, error, applied")
