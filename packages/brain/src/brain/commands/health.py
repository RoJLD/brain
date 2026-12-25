"""``brain health``: check the named stacks, else the watched ones (--all: every one); starts nothing; STALE: a Compose
stack's containers differ from its compose file; code-index (or --all): STALE when a repo's branch moved past its
indexed commit.
"""

from __future__ import annotations

import sys
from pathlib import Path

from .. import branches, codeindex, config, graphadapters, ipchealth, projects, sessionarchive, spool, stacks, vault
from ._common import root_of

ORDER = 340   # its place in brain --help's list of commands (brain.commands)
PHASE = "early"   # its handlers: early only, before any root is resolved (brain.commands)
USAGE_ORDER = 440   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain health [STACK]... [--all]   check the named stacks, the watched ones, or every one; starts nothing; a
                                  Compose stack whose containers differ from its compose file is STALE, one outside
                                  this machine's profile and not up is OFF (not a failure); the name
                                  code-index (or --all) checks the code index: STALE when a repo's branch moved
                                  past its indexed commit, it was never indexed or GitNexus lost it; --project P:
                                  every stack of P, then P's code index; a bundle's name (sovereign) stands for its
                                  components in up, down and health; the name vault (or --all): every canary sealed
                                  within 26 h and opened by this machine's device key, two recipients at least
                                  (brain.vault), OFF without a vault block or without age and gpg; the name
                                  spool (or --all): the last brain spool push's age and what waits to be sent
                                  (brain.spool), a warning past 7 days, FAIL when a waiting file no longer
                                  matches its sha256, OFF when never pushed; the name session-archive (or
                                  --all): the age of the last session archive run that sealed something
                                  (brain.sessionarchive), a warning past 7 days or without gitleaks, OFF while
                                  config.json session_archive.enabled is not true; the name ipc (or --all): the
                                  Brain's local services bind loopback and require the machine's token, their
                                  containers run as a user (brain.ipchealth): the token file, the MCP server's 401
                                  without it, each container's published ports (FAIL beyond loopback) and user (a
                                  warning as root), OFF where none runs; the name branches (or --all):
                                  each registry repo's branches not merged into its default branch and idle
                                  config.json branches.idle_days (14) days or more, with their last commit and PR
                                  (brain.branches; --project P: P's repos), a warning, never a failure; a
                                  graph adapter's id (or adapters: every one; --all: those that cannot run):
                                  its declaration against this machine (brain.graphadapters, docs/tiers.md):
                                  each requirement met, missing or unknown, its fallback when one is missing,
                                  its state folder; exit 1 when a named one lacks a requirement
  brain health [STACK]... [--all] --json   the stacks' states as one versioned document (docs/formats.md, « Out: the
                                  stacks' health »): a row per stack, its id, project, state (OK, DOWN, STALE, OFF),
                                  known (false: its check gave no verdict, no answer in time, one that cannot be
                                  read, a missing tool), why and at (when it was read, UTC); a check that does not
                                  pass is never OK. Stacks only: the code index and the machine's own checks (vault,
                                  spool, session-archive, ipc, branches, adapters) are not run and not in it, nor in
                                  its exit code: 0 every stack OK or OFF, 1 one DOWN or STALE, 2 no document. The
                                  personal sphere's stacks are never checked nor shown: their project is in left_out,
                                  by one fixed reason (brain health without --json, in the owner's own terminal,
                                  reads them)
"""

# The machine's own checks, each named by its CHECK and run with --all: health(cfg, named=...) -> exit code.
MACHINE_CHECKS = (vault, spool, sessionarchive, ipchealth)


def cmd_health(args, root: Path | None, project: str | None) -> int:
    """``brain health``: the stacks asked for (no name: the watched ones, every one with --all, every one of the
    project with --project), then the code index when code-index is named, with --all, or with --project alone, and
    the vault's canaries when vault is named or with --all, the spool's last push when spool is named or with
    --all, the session archive's last run when session-archive is named or with --all, the local services'
    loopback and token when ipc is named or with --all, the unmerged idle branches (brain.branches) when branches is
    named or with --all, the graph adapters' declarations (brain.graphadapters) when one is named, adapters is
    named, or with --all. ``--json``: the stacks alone, as one document (brain.stacks.reading); a name is read as an
    adapter's by the stacks the document reads, never by the personal sphere's."""
    read = stacks.load(root, stacks.hidden(root)) if args.json and args.stacks else None
    adapters = [n for n in args.stacks if n in graphadapters.names(root, read)] if args.stacks else []
    names = [n for n in args.stacks if n not in (codeindex.CHECK, branches.CHECK,
                                                 *(m.CHECK for m in MACHINE_CHECKS), *adapters)]
    if args.json:
        other = [n for n in args.stacks if n not in names]
        if other:
            print(f"brain health: --json gives the stacks' states only; {', '.join(other)}: without --json",
                  file=sys.stderr)
            return 2
        return stacks.main("health", names, args.all, root, project=project, as_json=True)
    rc = stacks.main("health", names, args.all, root, project=project) if names or not args.stacks else 0
    rc = max(rc, _machine(args, root, project))
    rc = max(rc, _adapters(args, root, adapters))
    if not (codeindex.CHECK in args.stacks or args.all or (project and not args.stacks)):
        return rc
    try:
        return max(rc, codeindex.health(root, named=codeindex.CHECK in args.stacks, project=project))
    except codeindex.CodeIndexError as exc:
        print(f"brain health: {exc}", file=sys.stderr)
        return 2


def _document(args, root: Path | None) -> int:
    """``--json``: whatever keeps the document from being printed (a registry that cannot be parsed, an unknown
    project) is said on stderr and exits 2, so that 1 always comes with a document. A project of the personal sphere
    is not looked up: whatever the registry says of it stays out (brain.stacks.hidden)."""
    try:
        if args.project and args.project not in stacks.hidden(root):
            projects.get(args.project, root)
        return cmd_health(args, root, args.project)
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - no document, whatever the reason: said, never a verdict
        why = " ".join(str(exc).split()).removeprefix("brain: ")
        print(f"brain health: no document: {why or type(exc).__name__}", file=sys.stderr)
        return 2


def _adapters(args, root: Path | None, adapters: list[str]) -> int:
    """The graph adapters named (brain.graphadapters), then, under --all, every other one, silent where it can run."""
    rc = graphadapters.health(root, adapters) if adapters else 0
    if args.all and graphadapters.CHECK not in adapters:
        rc = max(rc, graphadapters.health(root, [], named=False, but=tuple(adapters)))
    return rc


def _machine(args, root: Path | None, project: str | None) -> int:
    """The machine's own checks named or under --all, then the registry's unmerged idle branches (brain.branches,
    wi-brain-branch-health; --project: that project's): the worst exit code."""
    rc = 0
    for mod in MACHINE_CHECKS:
        if mod.CHECK in args.stacks or args.all:
            rc = max(rc, mod.health(config.load(root), named=mod.CHECK in args.stacks))
    if branches.CHECK in args.stacks or args.all:
        rc = max(rc, branches.health(root, project=project, named=branches.CHECK in args.stacks))
    return rc


def register(sub, ctx) -> None:
    sp = sub.add_parser("health", help="check the named stacks, else the watched ones (--all: every one); starts "
                                       "nothing; STALE: a Compose stack's containers differ from its compose file; "
                                       "code-index (or --all): STALE when a repo's branch moved past its indexed commit")
    sp.add_argument("stacks", nargs="*", metavar="STACK")
    sp.add_argument("--all", action="store_true", help="every declared stack, then the code index")
    sp.add_argument("--json", action="store_true", help="the stacks' states as one versioned document (stacks only)")
    sp.add_argument("--hook", action="store_true", help="SessionStart hook: hook JSON on stdin, the watched "
                    "stacks that are down as context, silent when all is well")


def early(args) -> int:
    if args.hook:  # a hook: never fails, silent when all is well
        return stacks.hook_main(["SessionStart"])
    root = root_of(args)
    if args.json:
        return _document(args, root)
    if args.project:  # stack and repo names are global: any project's registry
        projects.get(args.project, root)  # an unknown project stops here
    return cmd_health(args, root, args.project)
