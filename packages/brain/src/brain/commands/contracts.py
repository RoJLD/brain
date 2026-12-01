"""``brain contracts``: the public-contract registry (brain.contracts, wi-brain-contract-registry): every contract a
program or an older engine reads, with its version; its lock, written by ``--write``; and ``check``, which holds every
change to one since a commit to a Contract: line naming its version and its ADR.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .. import contracts, scout, structure
from ..inventory import AuditError, git

ORDER = 536   # its place in brain --help's list of commands (brain.commands)
PHASE = "early"   # its handlers: early only, before any root is resolved (brain.commands)
USAGE_ORDER = 536   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain contracts [--json] [--write]   the public contracts (brain.contracts): each persisted format, each --json
                 output a program reads (brain queue, brain doctor), the CLI's commands and flags, the hook files;
                 its kind, its version (its schema's v, its id's /v<N>, its format line; none: its surface is its
                 version) and whether the lock (contracts.lock.json) still matches the code; --write rewrites the lock
  brain contracts check --against REF [--repo-dir D] [--pr-body FILE|-] [--json]   each contract the change since
                 REF adds, changes or removes (the engine repo's lock at REF against the working tree's), and the
                 Contract: line that resolves it, in --pr-body or a commit message since REF: 'Contract: <id> v<N>
                 adr-<id>' (the version it carries after the change), 'Contract: <id> adr-<id>' for one without a
                 version. Exit 1 on an unresolved change, a version that went down or a lock the running engine's
                 code no longer matches, 2 when REF or the repo cannot be
                 read; a REF with no lock passes (docs/formats.md, « The contract registry »)
"""


def _list(args) -> int:
    if args.write:
        contracts.LOCK.write_text(contracts.lock_text(), encoding="utf-8", newline="\n")
        print(f"brain contracts: {contracts.LOCK.name} written, {len(contracts.registry())} contracts")
        return 0
    rows = contracts.lock()["contracts"]
    stale = contracts.stale() if contracts.LOCK.is_file() else None
    if args.json:
        print(json.dumps({"v": contracts.LOCK_V, "contracts": rows, "stale": stale}, ensure_ascii=False, indent=1,
                         sort_keys=True))
        return 0
    for cid, r in rows.items():
        v = f"v{r['v']}" if r["v"] is not None else "-"
        print(f"{cid:<22}{r['kind']:<10}{v:<5}{r['where']}")
    if stale is None:
        print(f"{len(rows)} contracts; no lock beside the engine (an installed copy: the lock lives in its repo)")
    else:
        print(f"{len(rows)} contracts; the lock " + (f"is stale for {', '.join(stale)}: brain contracts --write"
                                                      if stale else "matches the code"))
    return 0


def _check(args) -> int:
    try:
        d = Path(args.repo_dir).resolve() if args.repo_dir else Path.cwd()
        top = Path(git(d, "rev-parse", "--show-toplevel").strip()).resolve()
        base = git(top, "rev-parse", "--verify", f"{args.against}^{{commit}}").strip()
        before = contracts.read_lock(git(top, "show", f"{base}:{contracts.LOCK_PATH}", allow=(0, 128)))
        body = structure.body_of(top, base, "", scout._pr_body(args.pr_body or ""))
    except AuditError as exc:
        print(f"brain contracts check: {exc}", file=sys.stderr)
        return 2
    path = top / contracts.LOCK_PATH
    after = contracts.read_lock(path.read_text(encoding="utf-8")) if path.is_file() else None
    if before is not None and after is None:
        print(f"brain contracts check: no lock at {contracts.LOCK_PATH} in the working tree", file=sys.stderr)
        return 2
    # the engine running is this tree's (CI's editable install): its code must match the tree's lock, or a contract
    # changed without its lock moving would pass unseen
    stale = contracts.stale(path) if path.is_file() and path.resolve() == contracts.LOCK else []
    found = contracts.check(before, after, body)
    bad = [c for c in found if not c.resolved]
    if args.json:
        print(json.dumps({"against": args.against, "base": base, "lock_at_base": before is not None,
                          "stale": stale, "changes": [c.row() for c in found]}, ensure_ascii=False, indent=1,
                         sort_keys=True))
        return 1 if bad or stale else 0
    if stale:
        print(f"brain contracts check: the lock is stale for {', '.join(stale)}: brain contracts --write, then a "
              f"Contract: line for each", file=sys.stderr)
        return 1
    if before is None:
        print(f"contracts {args.against}..worktree: no lock at {args.against} (before the registry): nothing to judge")
        return 0
    for c in found:
        v = f"  (v{c.v[0]} -> v{c.v[1]})" if c.v[0] != c.v[1] else ""
        print(f"{c.change:<9}{c.id}{v}")
        for line in c.detail:
            print(f"           {line}")
        print(f"           -> {c.resolved or c.need}")
    print(f"contracts {args.against}..worktree: {len(found)} changed, "
          + (f"{len(bad)} unresolved" if bad else "none unresolved"))
    return 1 if bad else 0


def early(args) -> int:
    """Any folder, a brain or not (CI's checkout of the engine holds no graph store)."""
    return _check(args) if getattr(args, "contracts_cmd", None) == "check" else _list(args)


def register(sub, ctx) -> None:
    sc = sub.add_parser("contracts", help="the public contracts and their versions, the lock, and the check of a "
                                          "change to one (brain.contracts)")
    sc.add_argument("--json", action="store_true", help="stable keys")
    sc.add_argument("--write", action="store_true", help="rewrite contracts.lock.json beside the engine from its code")
    ss = sc.add_subparsers(dest="contracts_cmd")
    ch = ss.add_parser("check", help="each contract changed since --against, and the Contract: line naming its "
                                     "version and its ADR")
    ch.add_argument("--against", required=True, metavar="REF", help="the tag or commit compared with")
    ch.add_argument("--repo-dir", help="the engine's repo (default: the current folder's)")
    ch.add_argument("--pr-body", metavar="FILE", help="the PR body ('-' for stdin), where the Contract: lines are read "
                                                      "(the commit messages since REF are read too)")
    ch.add_argument("--json", action="store_true", help="stable keys")
