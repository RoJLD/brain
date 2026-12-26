"""``brain sync``: research_graph sync --write, records graph, queue view, the features' statuses from merged PRs and
FEATURES.md, kanban --write.
"""

from __future__ import annotations

from pathlib import Path

from .. import skew
from ._common import _scope, _store
from ._stores import _each_store, _sync_store, say_absent

ORDER = 110   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 110   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain sync [--all] [--offline]   an earlier engine's merge-driver line brought to this one (brain.mergedriver),
                        the ready proposed specs turned active (brain spec activate --write), then
                        research_graph sync --write, the records' graph view, the decision queue view,
                        the links graph (Doc, Test and Workflow nodes, documented_in, tested_by and runs, brain.links),
                        the features' statuses from merged PRs (gh; not with --offline) and FEATURES.md, kanban --write;
                        at a root several projects share, each one's stores (the root's own passes are its owner's);
                        on a machine with only some of the registry's projects, one line names those not on this
                        machine, and a store whose graph does not load because an edge names an id no store here
                        holds has none of its graph's views rewritten (not a failure when each such id bears an
                        absent project's name; docs/partial-machine.md)
"""


def cmd_sync(args, root: Path) -> int:
    if skew.refuse(root, "sync", args.force):   # another engine than config.json engine.pin: nothing written
        return 1
    from .. import hooktiming, mergedriver
    hooktiming.remeasure()   # the guard's deadlines from this machine's own run times, once a day
    note = mergedriver.upgrade(root)   # an earlier engine's driver line, so an upgrade needs no merge-driver step
    if note:
        print(note)
    if args.all:
        return _each_store(args, root, sync=True, check=False)
    scope = _scope(args, root, root_shared=True)
    if len(scope) > 1:   # projects that share this root: each one's views kept current
        return _each_store(args, root, sync=True, check=False, written_on_main=True, scope=scope)
    say_absent(root)   # the projects not on this machine, once (brain.partial)
    return _sync_store(args, root, _store(args, root))


def register(sub, ctx) -> None:
    sy = sub.add_parser("sync", help="research_graph sync --write, records graph, queue view, the features' "
                                     "statuses from merged PRs and FEATURES.md, kanban --write")
    sy.add_argument("--offline", action="store_true", help="no gh call (the features' statuses are not read)")
    sy.add_argument("--all", action="store_true", help="every project of the registry (a main checkout on main or "
                                                       "master is not written)")
    sy.add_argument("--force", action="store_true", help="write even when the running engine is not config.json "
                                                         "engine.pin (brain check says how they differ)")


run = cmd_sync
