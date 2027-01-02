"""``brain serve``: the brain's resident read API on loopback, brain-api/v1 (brain.readapi; docs/serve.md)."""

from __future__ import annotations

import sys
from pathlib import Path

from .. import ipcauth, readapi

ORDER = 449   # its place in brain --help's list of commands (brain.commands), after brain public
USAGE_ORDER = 409   # its usage lines' place in brain --help's epilog, after brain public's
USAGE = f"""\
  brain serve [--host H] [--port N] [--watch S] [--parent-pid PID]   the brain's read API, in the foreground
                                  (brain.readapi, {readapi.API}): GET /v1/health, /v1/projects, /v1/items,
                                  /v1/items/<id>, /v1/queue, /v1/decisions/pending, /v1/structure, /v1/status,
                                  /v1/next, /v1/milestones, /v1/forecast, /v1/features, /v1/journal, /v1/adr/<id>,
                                  /v1/specs/<id>, /v1/cockpit, each ?project=<id>
                                  (default: the project it runs in), as JSON in an envelope; each project's graph loaded once and its
                                  answers kept until its files change (looked at every S seconds, default
                                  {readapi.WATCH_S:g}); a loopback address only (default 127.0.0.1:{readapi.DEFAULT_PORT}; 0: any free
                                  port), the machine's token on every path but /v1/health (brain ipc token), a
                                  foreign Host, Origin or Sec-Fetch-Site refused, no CORS, read only; the personal
                                  sphere's projects answered on /v1/structure alone, in counts; one JSON line {{v, url, pid}} on stdout once bound;
                                  --parent-pid: exit when that process does (the hub page's bridge starts it as its
                                  child); starts no service
"""


def cmd_serve(args, root: Path) -> int:
    if not ipcauth.is_loopback(args.host):   # before anything is read
        print(f"brain serve: binds a loopback address only, not {args.host}", file=sys.stderr)
        return 2
    if args.watch <= 0:
        print("brain serve: --watch is a number of seconds above 0", file=sys.stderr)
        return 2
    try:
        return readapi.serve(root, args.host, args.port, args.watch, args.parent_pid)
    except (ValueError, ipcauth.TokenError, OSError) as exc:
        print(f"brain serve: {exc}", file=sys.stderr)
        return 2


def register(sub, ctx) -> None:
    sv = sub.add_parser("serve", help=f"the brain's read API on loopback ({readapi.API}): GET only, the machine's "
                                      "token, each project's graph kept loaded; in the foreground")
    sv.add_argument("--host", default="127.0.0.1", help="the loopback address to bind (default 127.0.0.1)")
    sv.add_argument("--port", type=int, default=readapi.DEFAULT_PORT,
                    help=f"the port (default {readapi.DEFAULT_PORT}; 0: any free one, named on stdout)")
    sv.add_argument("--watch", type=float, default=readapi.WATCH_S,
                    help=f"seconds between two looks at the projects' files (default {readapi.WATCH_S:g})")
    sv.add_argument("--parent-pid", type=int, default=0, help="exit when this process exits (its parent's pid)")


run = cmd_serve
