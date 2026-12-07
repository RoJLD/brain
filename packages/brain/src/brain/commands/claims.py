"""``brain claims``: who holds which item, from the planning repo's remote (brain.claims, wi-brain-claims;
spec-brain-multi-seat § 3.2)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .. import claims
from ._common import _project, _store

ORDER = 259   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 299   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain claims [--all] [--fresh] [--remote R] [--json]   the project's claims (--all: every project's on that
                 remote): item, seat, lot, branch, lease (stale once it has run out); one git fetch of
                 refs/claims/*, cached a minute (--fresh reads again); exit 2 when the remote cannot be read with
                 claims on (fail closed); off, said and nothing read
"""


def cmd_claims(args, root: Path) -> int:
    from .. import config
    on, why = claims.mode(config.load(root).data)
    if on == "off":
        if args.json:
            print(json.dumps({"mode": "off", "why": why, "claims": []}, indent=1))
        else:
            print(f"claims are off ({why})")
        return 0
    try:
        project = _project(args, root).name
        st = claims.planning_store(_store(args, root), args.remote)
        rows, at = claims.listing(st, fresh=args.fresh)
    except claims.ClaimError as exc:
        print(f"brain claims: {exc}", file=sys.stderr)
        return exc.code
    rows = rows if args.all else [c for c in rows if c.project == project]
    from .. import faults
    now = faults.now()
    if args.json:
        print(json.dumps({"mode": "on", "why": why, "remote": args.remote, "read_at": at,
                          "claims": [c.as_dict(now) for c in rows]}, ensure_ascii=False, indent=1))
        return 0
    print(f"claims on {args.remote} (read {at}; {why})")
    for c in rows:
        name = c.item if not args.all else f"{c.project}/{c.item}"
        facts = "  ".join(x for x in (f"lot {c.lot}" if c.lot else "", c.branch) if x)
        print(f"  {name}  {c.seat or '?'}  until {c.lease_until or '?'}" + ("  STALE" if c.stale(now) else "")
              + (f"  {facts}" if facts else "") + (f"  unknown fields: {', '.join(c.unknown)}" if c.extra else ""))
    if not rows:
        print("  none")
    return 0


def register(sub, ctx) -> None:
    cs = sub.add_parser("claims", help="who holds which item (refs/claims on the planning repo's remote), cached a "
                                       "minute")
    cs.add_argument("--all", action="store_true", help="every project's claims on that remote")
    cs.add_argument("--fresh", action="store_true", help="read the remote again, not the minute's cache")
    cs.add_argument("--remote", default="origin", help="the planning repo's remote (default origin)")
    cs.add_argument("--json", action="store_true", help="stable keys: mode, why, remote, read_at, claims")


run = cmd_claims
