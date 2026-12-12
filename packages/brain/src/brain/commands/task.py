"""``brain task``: the owner's short form for a task (wi-brain-task-fields, spec-brain-career-life 5.3): add one with
its task fields, mark one done (its next occurrence written when it recurs), or move its dates. The owner's own
gestures, in their own terminal: each refuses itself in an agent's session (brain.gestures), which proposes a task
by a pull request instead (brain item add on a branch).
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

from .. import config, gestures, graph, milestones, projects, tasks, typologies
from ._common import _print_json, _project, _store

ORDER = 25   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 25   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain task add TITLE [--id ID] [--due D] [--scheduled DAY] [--start D] [--every R] [--area A] [--context @C]
                 [--waiting-for TEXT] [--priority P0-P3] [--milestone M] [--json]   a task of {owner}'s, a WorkItem
                 with its task fields (docs/formats.md, « Task fields »): D a day or a day and a time with its zone,
                 R a recurrence (daily, weekly:mon, monthly:1, every 3 days); a due is written with due_source owner;
                 the id is the title's (wi-<words>) unless --id; props.typology life unless the project's kinds take
                 the owner's clause already
  brain task done ID [--outcome TEXT] [--json]   mark it done with the owner's evidence (brain item close --evidence
                 owner); a task that recurs gets its next occurrence, a new item recurs_from it, its dates moved
  brain task defer ID [--to DAY] [--start D] [--due D] [--json]   move its scheduled day, its start or its due
                 All three are {owner}'s gestures, refused in an agent's session: an agent proposes a task by a pull
                 request (brain item add on a branch), never ticks, moves or drops one
"""


def run(args, root: Path) -> int:
    marker = gestures.agent_session()
    if marker:
        print(f"brain: brain task {args.task_cmd} is {config.name_of()}'s, in their own terminal: refused in an "
              f"agent's session ({marker} is set); an agent proposes a task by a pull request (brain item add on a "
              "branch), never ticks, moves or drops one", file=sys.stderr)
        return 2
    store = _store(args, root)
    try:
        out = {"add": _add, "done": _done, "defer": _defer}[args.task_cmd](args, root, store)
    except (tasks.TaskError, graph.GraphError, typologies.CatalogError) as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 2 if isinstance(exc, tasks.TaskError) else 1
    if args.json:
        _print_json(out)
    else:
        for line in out["lines"]:
            print(line)
    return 0


def _lifecycle(args, root: Path, store: Path) -> dict | None:
    """The project's lifecycle when ``store`` is its own (an item of another project's store reads its own props)."""
    project = _project(args, root)
    mine = store.resolve() in {s.resolve() for s in projects.stores_of(project)}
    return project.lifecycle if mine else None


def _catalog(root: Path) -> typologies.Catalog:
    return typologies.load(config.load(root))


def _add(args, root: Path, store: Path) -> dict:
    title = " ".join(args.title.split())
    if not title:
        raise tasks.TaskError("a task has a title")
    props = tasks.given(due=args.due, scheduled=args.scheduled, start=args.start, every=args.every, area=args.area,
                        context=args.context, waiting_for=args.waiting_for)
    lifecycle = _lifecycle(args, root, store)
    if not tasks.owned({}, _catalog(root), lifecycle):   # the owner's task: the owner's clause and no PR clause
        props = {"typology": "life", **props}
    if args.priority:
        props["priority"] = args.priority
    index = graph.node_index(store)
    nid = args.id or tasks.free_id(index, tasks.slug(title))
    node = graph.add_item(store, nid, title, props=props, milestone=args.milestone or "")
    return {"id": node["id"], "props": node.get("props") or {},
            "lines": [f"task: {node['id']} [{node['status']}] {title}"
                      + "".join(f"; {k} {v}" for k, v in props.items() if k in tasks.FIELDS),
                      "then brain sync and brain check"]}


def _open_task(store: Path, nid: str) -> dict:
    nid = graph.canonical(store, nid)
    found = graph.node_index(store).get(nid)
    if found is None:
        raise graph.GraphError(f"{nid}: unknown node")
    node = found[1]
    if node.get("type") != "WorkItem":
        raise tasks.TaskError(f"{nid}: a {node.get('type')}, not a task brain task closes or moves (a milestone is "
                              "reached by its trigger: brain milestone)")
    if node.get("status") not in tasks.OPEN:
        raise tasks.TaskError(f"{nid}: {node.get('status')}, not open ({', '.join(tasks.OPEN)})")
    return node


def _done(args, root: Path, store: Path) -> dict:
    node = _open_task(store, args.id)
    props = node.get("props") if isinstance(node.get("props"), dict) else {}
    cat = _catalog(root)
    typs, _ = typologies.item_typologies(props, _lifecycle(args, root, store))
    need = [c for c in typologies.item_clauses(cat, typs) if c.evidence and c.evidence != typologies.OWNER]
    if need:   # a PR or a later engine's evidence proves it, not the owner's word alone
        raise tasks.TaskError(f"{node['id']}: its kind takes {need[0].typology}'s clause « {need[0].text} »: brain "
                              "item close (brain item clauses lists them)")
    index = graph.node_index(store)
    nxt = tasks.occurrence(node, index, date.today())   # read before the close: a recurrence it cannot read refuses
    # its part_of parents, resolved before anything is written: this store's own (curated or generated), each once;
    # another store's is named, not copied (the close never leaves a recurrence half-written)
    edges = [str(e["to"]) for e in milestones.load(store)[1] if e.get("from") == node["id"]
             and e.get("type") == "part_of"]
    parents = [t for t in dict.fromkeys(edges) if t in index]
    elsewhere = [t for t in dict.fromkeys(edges) if t not in index]
    if nxt is not None:   # the next occurrence's part_of edges through the endpoints' door, before the close
        graph.check_edges(store, [{"from": nxt.id, "to": ms, "type": "part_of"} for ms in parents],
                          {nxt.id: "WorkItem"})
    closed = graph.close_item(store, node["id"], "", args.outcome or "", evidence=[typologies.OWNER])
    lines = [f"done: {closed['id']}", f"journal line (brain journal add): {graph.close_line(closed)}"]
    out = {"id": closed["id"], "status": closed["status"], "next": None}
    if nxt is not None:
        new = graph.add_item(store, nxt.id, node.get("title") or nxt.id, props=nxt.props,
                             milestone=parents[0] if parents else "")
        for ms in parents[1:]:
            graph.link(store, new["id"], "part_of", ms)
        out["next"] = {"id": new["id"], "anchor": nxt.anchor, "day": nxt.day.isoformat(), "props": nxt.props}
        lines.append(f"next: {new['id']} ({nxt.anchor} {nxt.props[nxt.anchor]}), recurs_from {closed['id']}")
        lines += [f"next: not part_of {t} (another store's: brain item link {new['id']} part_of {t})"
                  for t in elsewhere]
    lines.append("then brain sync and brain check")
    return {**out, "lines": lines}


def _defer(args, root: Path, store: Path) -> dict:
    node = _open_task(store, args.id)
    moved = tasks.given(scheduled=args.to, start=args.start, due=args.due)
    if not moved:
        raise tasks.TaskError(f"{node['id']}: --to DAY, --start or --due: the date it moves to")
    graph.set_item(store, node["id"], [f"{k}={v}" for k, v in moved.items()])
    shown = "; ".join(f"{k} {v}" for k, v in moved.items() if k in tasks.FIELDS)
    return {"id": node["id"], "props": moved, "lines": [f"deferred: {node['id']}: {shown}",
                                                        "then brain sync and brain check"]}


def register(sub, ctx) -> None:
    tk = sub.add_parser("task", help=f"{ctx.who}'s short form for a task: add, done, defer (their own terminal; "
                                     "refused in an agent's session)").add_subparsers(dest="task_cmd", required=True)
    add = tk.add_parser("add", help="a task with its fields (docs/formats.md, « Task fields »)")
    add.add_argument("title")
    add.add_argument("--id", help="its id (default: wi- and the title's words)")
    _dates(add, "due", "when it is due: a day (YYYY-MM-DD) or a day and a time with its zone (written with "
                       "due_source owner)")
    _dates(add, "scheduled", "the day it is planned for (YYYY-MM-DD)")
    _dates(add, "start", "not before: a day or a day and a time with its zone")
    add.add_argument("--every", help="a recurrence: daily, weekly, monthly, yearly, weekly:mon[,thu], monthly:N, "
                                     "every N days|weeks|months|years")
    add.add_argument("--area", help="an area id (the project's lifecycle.areas when it lists them)")
    add.add_argument("--context", help="@words: where or with what (@phone @home)")
    add.add_argument("--waiting-for", help="a person or an event it waits on, one line")
    add.add_argument("--priority", type=str.upper, choices=["P0", "P1", "P2", "P3"])
    add.add_argument("--milestone", help="the goal it serves (part_of edge)")
    add.add_argument("--json", action="store_true", help="the task written, as JSON")
    done = tk.add_parser("done", help="mark it done (evidence owner); a recurring task gets its next occurrence")
    done.add_argument("id")
    done.add_argument("--outcome", help="one line: what was done")
    done.add_argument("--json", action="store_true", help="the task closed and its next occurrence, as JSON")
    defer = tk.add_parser("defer", help="move its scheduled day (--to), its start or its due")
    defer.add_argument("id")
    _dates(defer, "to", "the day it is planned for now (its scheduled)")
    _dates(defer, "start", "not before, now")
    _dates(defer, "due", "when it is due now (written with due_source owner)")
    defer.add_argument("--json", action="store_true", help="the fields moved, as JSON")


def _dates(parser, name: str, help: str) -> None:
    parser.add_argument(f"--{name}", help=help)
