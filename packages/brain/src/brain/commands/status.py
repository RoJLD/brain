"""``brain status``: each project's indicators at zero token: items, frontier, decisions, milestones, audit, stacks,
code index, journals, records, ledgers.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .. import scopes, status
from ._common import _scope, scope_every

ORDER = 130   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 210   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain status [--all | --scope REF] [--quick] [--json]   each project's indicators at zero token: items by status
                 and priority, the frontier, decisions waiting on {owner}, milestones, audit debt, stacks, code index,
                 its open alerts (brain alerts), journals, records and ledgers (the token ledger's last 7 days by
                 provider, harness and account too); --all adds the totals and the ids
                 shared across stores; --scope: the projects of a node's subtree in the scope tree (brain scopes: an
                 id, a path pro/acme, global = --all, . the project here, .. its parent), with the totals when it
                 holds several; --quick reads the files only (no audit, stack, code index or scheduler probe)
  brain status --machines [--json]   each machine, its engine's version, the one wanted and the date of its last
                 news (brain.fleet): published on its branch of the seat stream by brain msg fetch once config.json
                 declares coordination.stream, read as of the last fetch; a declared machine that never wrote says no
                 news yet; beside them its heartbeat, in counts only (brain.compiled; brain rules compile writes this
                 machine's): engine.min, the rules' sha and fetch, the last memory sync; one alert for a machine
                 silent for more than 7 days
"""
DECLARE = {   # what each form does (brain.commands._declare)
    "status": {"kind": "read", "hide": ("--all", "--scope"), "expose": "machine", "runs": True},
}


def _reports(cfg, root: Path):
    """The versions the machines published, as the last fetch left them; None when the stream cannot be opened. What
    was refused or could not be read is said on stderr."""
    from .. import stream
    try:
        st = stream.open_store(cfg.file.parent if cfg.file is not None else root, cfg.data, create=False)
        if not (st.repo / "HEAD").is_file():
            return None
        got = stream.reports(st)
    except (stream.StreamError, OSError) as exc:
        print(f"brain status: the machines' versions could not be read: {exc}", file=sys.stderr)
        return None
    for why in got.refused + got.unread:
        print(f"brain status: {why}", file=sys.stderr)
    return got


def cmd_status(args, root: Path) -> int:
    """Each project's indicators (brain.status): the project here or --project's, or every one with --all; with
    --machines, each machine's version and heartbeat instead (brain.fleet, brain.compiled)."""
    if getattr(args, "machines", False):
        from .. import compiled, config, fleet

        cfg = config.load(root)
        rows = fleet.rows(compiled.machines(cfg), _reports(cfg, root), cfg.data)
        print(json.dumps(rows, indent=1) if args.json else "\n".join(compiled.render_machines(rows)))
        return 0
    scope = _scope(args, root)
    data = status.run(scope, every=scope_every(args, scope), quick=args.quick, root=root)
    node = getattr(args, "scope_node", "")
    if node:
        data["scope"] = node
    head = [f"scope: {scopes.load(root).path(node)} ({len(scope)} project(s))"] if node and not args.json else []
    print(status.render_json(data) if args.json else "\n".join(head + status.render(data)))
    return 0


def register(sub, ctx) -> None:
    stt = sub.add_parser("status", help="each project's indicators at zero token: items, frontier, decisions, "
                                        "milestones, audit, stacks, code index, journals, records, ledgers")
    stt.add_argument("--all", action="store_true", help="every registered project, the totals and the ids shared "
                                                        "across stores")
    stt.add_argument("--scope", help="the projects of a node's subtree in the scope tree: an id, a path of ids "
                                     "(pro/acme), global (= --all), . (the project here) or .. (its parent)")
    stt.add_argument("--quick", action="store_true", help="the files only: no audit, stack or code index probe")
    stt.add_argument("--json", action="store_true", help="stable keys, no timestamp")
    stt.add_argument("--machines", action="store_true", help="each machine's engine version, the one wanted and "
                                                             "the date of its last news, with its heartbeat")


run = cmd_status
