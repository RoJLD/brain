"""``brain claim ITEM...``: claim items for this seat, as create-only refs on the planning repo's remote
(brain.claims, wi-brain-claims; spec-brain-multi-seat § 3.2); ``--renew``, ``--release``, ``--break``."""

from __future__ import annotations

import json
import os
import sys
from datetime import timedelta
from pathlib import Path

from .. import claims
from ._common import _project, _store

ORDER = 258   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 298   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain claim ITEM... [--lot NAME] [--branch B] [--note TEXT] [--remote R] [--lease-hours H] [--json]   claim the
                 items for this session's seat (brain seat): refs/claims/<project>/<item> on the planning repo's
                 remote, created only if absent (claim/v1: project, item, lot, seat, session, branch, at,
                 lease_until, note); all or none: an item another seat or session holds releases what the call
                 created (exit 1), one this session held stays; a 6 h lease (--lease-hours, more than zero),
                 renewed by the Stop hook once half of it has gone; a note holding a secret is refused. Off at one
                 seat (config.json coordination.claims, else on from two seats declared here): nothing claimed,
                 said; on, no seat, an unreachable or refusing remote, or a public one (config.json public.repos) is
                 exit 2 (fail closed)
  brain claim [ITEM...] --renew [--lease-hours H] | --release [--json]   push the lease forward (the lease each was
                 taken with unless H), or release; each from the sha the ref holds, each this seat's, its session
                 kept; no ITEM: this session's own claims of the project (a session id is needed)
  brain claim ITEM... --break [--json]   take down a claim whose lease has run out (any seat's)
"""


def _branch() -> str:
    r = claims.git(Path.cwd(), "rev-parse", "--abbrev-ref", "HEAD")
    b = r.stdout.strip() if r.returncode == 0 else ""
    return "" if b == "HEAD" else b


def _print(args, verb: str, done: list[claims.Claim], why: str) -> None:
    if args.json:
        print(json.dumps({"mode": "on", "why": why, "action": verb, "claims": [c.as_dict() for c in done]},
                         ensure_ascii=False, indent=1))
        return
    if not done:
        print(f"brain claim: nothing to {verb}")
    for c in done:
        past = {"claim": "claimed", "renew": "renewed", "release": "released", "break": "broken"}[verb]
        print(f"{past}  {c.project}/{c.item}  {c.seat}"
              + (f"  until {c.lease_until}" if verb in ("claim", "renew") else ""))


def _act(action: str, args, root: Path) -> list[claims.Claim]:
    """The operation ``action`` on the project's claims (ClaimError as brain.claims gives it)."""
    from .. import sessions
    if action in ("claim", "break") and not args.items:
        raise claims.ClaimError(f"brain claim{'' if action == 'claim' else ' --break'} needs an ITEM")
    project = _project(args, root).name
    st = claims.planning_store(_store(args, root), args.remote, root)
    lease = None if args.lease_hours is None else timedelta(hours=args.lease_hours)
    if action == "break":
        return claims.break_(st, project, args.items)
    seat, session = claims.my_seat(), sessions.here(os.environ)["session"]
    if action == "renew":   # no ITEM: this session's own claims; each with the lease it was taken with
        return claims.renew(st, project, args.items or None, seat=seat, lease=lease, session=session)
    if action == "release":
        return claims.release(st, project, args.items or None, seat=seat, session=session)
    _known(args.items, args, root)
    return claims.take(st, project, args.items, seat=seat, lot=args.lot or "", session=session,
                       branch=_branch() if args.branch is None else args.branch, note=args.note or "",
                       lease=lease or claims.LEASE)


def cmd_claim(args, root: Path) -> int:
    from .. import config
    action = "renew" if args.renew else "release" if args.release else "break" if args.break_ else "claim"
    on, why = claims.mode(config.load(root).data)
    if on == "off":
        if args.json:
            print(json.dumps({"mode": "off", "why": why, "action": action, "claims": []}, indent=1))
        else:
            print(f"brain claim: claims are off ({why}): nothing to {action}")
        return 0
    try:
        done = _act(action, args, root)
    except claims.ClaimError as exc:
        print(f"brain claim: {exc}", file=sys.stderr)
        return exc.code
    _print(args, action, done, why)
    return 0


def _known(items: list[str], args, root: Path) -> None:
    """ClaimError (1) for an item the project's graph does not hold (a typo claims nothing)."""
    from .. import graph
    index = graph.node_index(_store(args, root))
    missing = [i for i in items if i not in index]
    if missing:
        raise claims.ClaimError(f"not in the project's graph: {', '.join(missing)}")


def register(sub, ctx) -> None:
    cl = sub.add_parser("claim", help="claim items for this seat (refs/claims/<project>/<item>, create-only); "
                                      "--renew, --release, --break")
    cl.add_argument("items", nargs="*", metavar="ITEM", help="the items' ids")
    act = cl.add_mutually_exclusive_group()
    act.add_argument("--renew", action="store_true", help="push the lease forward (this seat's claims)")
    act.add_argument("--release", action="store_true", help="release them (this seat's claims)")
    act.add_argument("--break", dest="break_", action="store_true",
                     help="take down a claim whose lease has run out (any seat's)")
    cl.add_argument("--lot", help="the lot that claims them")
    cl.add_argument("--branch", help="the branch the work goes on (default: the current folder's)")
    cl.add_argument("--note", help="a short note (200 characters at most)")
    cl.add_argument("--remote", default="origin", help="the planning repo's remote (default origin)")
    cl.add_argument("--lease-hours", type=float,
                    help="the lease, more than zero (a claim: 6 h by default; a renew: the lease it was taken with)")
    cl.add_argument("--json", action="store_true", help="stable keys: mode, why, action, claims")


run = cmd_claim
