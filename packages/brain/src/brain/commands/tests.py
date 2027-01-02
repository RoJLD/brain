"""``brain tests``: the tests by module, the features each covers, what the last measured run ran, and the features no test
is tied to (brain.board_learn; the cockpit's Tests view in text).
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from .. import board_learn, status
from ._common import _print_json, _project

ORDER = 531   # its place in brain --help's list of commands (brain.commands), after coverage
USAGE_ORDER = 190
USAGE = """\
  brain tests [--project P] [--untested] [--json]
                        the tests of the project's graph: by category (read from each module's path), cases, how many
                        features they cover, each repo's measured coverage and its day, the modules the last measured
                        run did not run, and how many features of status have no test is tied to; --untested lists
                        those features. brain coverage measures, brain test --changed runs
"""
DECLARE = {"tests": {"kind": "read", "expose": "records"}}


def cmd_tests(args, root: Path) -> int:
    p = _project(args, root)
    doc = board_learn.tests_of(status._store(p), next(iter(p.stores), None))
    if args.json:
        _print_json({"v": 1, "project": p.name, **doc})
        return 0
    if args.untested:
        print("\n".join([f"{p.name}: {len(doc['untested'])} feature(s) of status have without a test",
                         *(f"  {f['id']}: {f['title']}" for f in doc["untested"])]))
        return 0
    rows, cats = doc["rows"], Counter(r["category"] for r in doc["rows"])
    print(f"{p.name}: {len(rows)} test modules, {sum(r['cases'] or 0 for r in rows)} cases")
    for c in board_learn.CATEGORIES:
        if cats[c]:
            mine = [r for r in rows if r["category"] == c]
            print(f"  {c}: {len(mine)} modules, {sum(r['cases'] or 0 for r in mine)} cases, "
                  f"{len({f for r in mine for f in r['features']})} features")
    for repo, c in sorted(doc["repos"].items()):
        idle = [r["path"] for r in rows if r["repo"] == repo and r["measured"] is False]
        print(f"  {repo}: {c['percent']:g} % covered, measured {c['measured'][:10] or '?'} at {c['commit'] or '?'}"
              if c["percent"] is not None else f"  {repo}: coverage not measured")
        if idle:
            print(f"    not run by that measure: {', '.join(idle[:8])}" + (f" and {len(idle) - 8} more" if idle[8:] else ""))
    alone = sum(not r["features"] for r in rows)
    print(f"  {alone} modules cover no feature; {len(doc['untested'])} features of status have no test (--untested)")
    return 0


def register(sub, ctx) -> None:
    te = sub.add_parser("tests", help="the tests by module: category, cases, the features they cover, what is untested")
    te.add_argument("--untested", action="store_true", help="the features of status have that no test is tied to")
    te.add_argument("--json", action="store_true")


run = cmd_tests
