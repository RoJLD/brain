"""``brain ideas``: the ideas of a project, by status (brain.ideas)."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

from .. import graph, hosted, ideas
from ._common import _plan_scope, _print_json, _project, _read_stores, _store_label

ORDER = 24   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 24   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain ideas [--status S]... [--prop K[=TEXT]]... [--json] [--write]   the project's ideas (a hosted
                 project's: those of its slice of its host's store), by status: the open, active and put-away ones,
                 with who said them, their words and their question (--status all: the decided ones too, with what they
                 became or why they were given up); one to look at again is marked; --json: ideas v1
                 (schemas/ideas.schema.json); --write: the page ideas_graph.md, over the stores of this root (not one of a
                 stricter class, nor of the personal sphere), that brain sync writes too
"""


def _rows(args, root: Path) -> tuple[str, list[dict]]:
    """(the project, its ideas): every store of a project that keeps its own, else its slice of its host's."""
    if getattr(args, "store", None) is None and hosted.declared(_project(args, root)) is not None:
        sc = _plan_scope(args, root)
        stores, name, keep = [sc.store], sc.project, sc.keep
    else:
        stores, name, keep = _read_stores(args, root), _project(args, root).name, None
    if not any(ideas.supported(s) for s in stores):
        ideas.ready(stores[0])
    return name, [r for s in stores for r in ideas.rows(s, name, keep, root)]


def cmd_ideas(args, root: Path) -> int:
    try:
        if args.write:
            if args.status or args.prop or args.json:
                print("brain: --write writes the whole page: alone", file=sys.stderr)
                return 2
            stores = ideas.stores_at(root)
            if not stores:
                raise ideas.IdeaError(f"{root}: no store here with the ideas layer")
            changed = ideas.write(root)
            print(f"view: {_store_label(root, ideas.view(root, stores))} {'written' if changed else 'unchanged'}")
            return 0
        name, found = _rows(args, root)
    except graph.GraphError as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    props = {k: v if sep else None for k, sep, v in (p.partition("=") for p in args.prop or [])}
    shown, today = ideas.select(found, args.status, props), date.today().isoformat()
    shown.sort(key=lambda r: (ideas._rank(r["status"]), r["status"], r["id"]))
    if args.json:
        _print_json(ideas.as_json(name, shown, ideas.count(found), today))
    else:
        print("\n".join(ideas.render(shown, ideas.count(found), today)))
    return 0


def register(sub, ctx) -> None:
    p = sub.add_parser("ideas", help="a project's ideas by status: their words, their question, what they became")
    p.add_argument("--status", action="append", help="open, active, deferred, promoted, superseded, validated, "
                                                     "dropped, or all (repeatable; default: the first three)")
    p.add_argument("--prop", action="append", metavar="KEY[=TEXT]", help="ideas with this prop (whose value contains "
                                                                         "TEXT); repeatable, all must match")
    p.add_argument("--json", action="store_true", help="ideas v1 (schemas/ideas.schema.json)")
    p.add_argument("--write", action="store_true", help="write the page of this root (brain sync writes it too)")


run = cmd_ideas
