"""``brain review-owed``: the PRs merged without their review round, listed, marked and settled (brain.reviewowed)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .. import graph, reviewowed
from ._common import _store

ORDER = 58   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 58   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain review-owed [--json]   the PRs merged without their review round, still to review (brain next ends with them)
  brain review-owed add ITEM --pr "repo #N" --why W   mark one on the item it delivers (props.review_owed)
  brain review-owed settle ITEM --pr "repo #N" --evidence E   its review ran after the merge: the mark goes, its day and
                 evidence stay (props.review_settled)
"""


def cmd_review_owed(args, root: Path) -> int:
    store = _store(args, root)
    what = args.owed_cmd or "list"
    if what == "list":
        found = reviewowed.rows({nid: n for nid, (_, n) in graph.node_index(store, generated=False).items()})
        print(json.dumps(found, ensure_ascii=False, indent=1) if args.json
              else "\n".join(reviewowed.lines(found)) or "no PR merged without its review round")
        return 0
    try:
        out = (reviewowed.add(store, args.item, args.pr, args.why) if what == "add"
               else reviewowed.settle(store, args.item, args.pr, args.evidence))
    except (reviewowed.OwedError, graph.GraphError) as exc:
        print(f"brain review-owed: {exc}", file=sys.stderr)
        return 1
    said = {"add": "owes the review of", "settle": "settled the review of"}[what]
    print(f"{out['item']}: {said} {out['pr']}" + ("; then brain sync and brain check" if out["changed"]
                                                  else " already, nothing written"))
    return 0


def register(sub, ctx) -> None:
    ow = sub.add_parser("review-owed", help="the PRs merged without their review round, until one is recorded")
    ow.add_argument("--json", action="store_true", help="the open ones, as JSON")
    ow.add_argument("--project", default=argparse.SUPPRESS, help="a registered project (same as brain --project)")
    act = ow.add_subparsers(dest="owed_cmd")
    a = act.add_parser("add", help="mark a PR merged without its review round, on the item it delivers")
    a.add_argument("item")
    a.add_argument("--pr", required=True, help='the PR, "repo #N"')
    a.add_argument("--why", required=True, help="why it merged without its review")
    s = act.add_parser("settle", help="record the review run after the merge: the mark goes")
    s.add_argument("item")
    s.add_argument("--pr", required=True, help='the PR, "repo #N"')
    s.add_argument("--evidence", required=True, help="what proves it: the review's run, its findings, their fix")


run = cmd_review_owed
