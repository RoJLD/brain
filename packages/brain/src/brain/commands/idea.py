"""``brain idea``: an idea filed, then promoted, merged, put away or given up (brain.ideas)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .. import graph, hosted, ideas, projects
from ._common import _kv, _plan_scope, _project

ORDER = 23   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 23   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain idea add "TITLE" --words W --by B [--source KIND[:REF]] [--theme T] [--module M] [--feature F]
                 [--prop k=v]... [--slug S] [--scope PROJECT]   an idea, a thesis, the first lines of anything that is
                 not yet a task nor a project: an Idea node in the project's own store (a hosted project's: its
                 host's), its words as they were said; --scope files it here for a project that keeps no store, never
                 one of a stricter class; a public repository's store is refused (docs/ideas.md)
  brain idea add --from ID... [--by B] [--words W] [--write]   work items that are ideas change type in place: a plan,
                 then --write; what an idea does not have (its priority, size, milestone, what it waited on) is kept
                 in props.was; refused in a public repository, and for one doing, claimed, in a wave, with a PR, or that
                 something open waits on
  brain idea promote ID (--new wi-ID [--title T] | --to ID) [--dependents ID]   it became a work item made here, or a
                 node that exists (an item, a spec, an experiment, another store's too); what waited on the idea now
                 waits on the item (--dependents: the item, when the idea became a spec)
  brain idea promote ID --back   an idea that was an item is that item again
  brain idea merge ID --into ID   folded into another node, its words added there
  brain idea defer ID --why W [--by B] [--since DATE] [--thaw-when ID|DATE] [--until DATE]   put away
  brain idea drop ID --why W [--by B]   given up; both are refused while something open waits on the idea
"""


def _at(args, root: Path):
    """(the store the project's ideas live in, the project they are named after, the slice: its host, its filter)."""
    sc = _plan_scope(args, root)
    return sc.store, sc.project or _project(args, root).name, sc


def _misplaced(args, root: Path, store: Path, project: str, sc, scope: str = "") -> None:
    """IdeaError when the store may not take the idea (brain.ideas.misplaced): read from the store itself, which
    --store may name in another project's repository."""
    owner, other = sc.owner or project, False
    if getattr(args, "store", None) and not sc.host:
        reg = projects.load(root)
        mine = projects.stores_of(_project(args, root))
        if store.resolve() not in {s.resolve() for s in mine}:
            other = True
            owner = next((p.name for p in reg.values() if hosted.declared(p) is None
                          and store.resolve() in {s.resolve() for s in projects.stores_of(p)}), "")
    refused = ideas.misplaced(store, owner, scope or (project if sc.host or other else ""), name=project,
                              host=bool(sc.host) and not scope)
    if refused:
        raise ideas.IdeaError(refused)


def _mine(sc, store: Path, nid: str) -> None:
    """A hosted project decides on its own ideas only."""
    if sc.where is not None:
        found = graph.node_index(store).get(graph.canonical(store, nid))
        if found and not sc.keep(found[1]):
            raise ideas.IdeaError(f"{nid}: {sc.owner}'s, not {sc.project}'s ({sc.line()})")


def cmd_idea(args, root: Path) -> int:
    try:
        store, project, sc = _at(args, root)
        if args.idea_cmd == "add":
            return _from(args, root, store, project, sc) if args.frm else _add(args, root, store, project, sc)
        _mine(sc, store, args.id)
        return {"promote": _promote, "merge": _merge, "defer": _defer, "drop": _drop}[args.idea_cmd](args, root, store)
    except graph.GraphError as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1


def _add(args, root: Path, store: Path, project: str, sc) -> int:
    if not args.title or args.write:
        print("brain: brain idea add \"TITLE\" --words W --by B, or --from ID... [--write]", file=sys.stderr)
        return 2
    ideas.ready(store)
    scope = ideas.scoped(root, args.scope, sc.owner) if args.scope else ""
    _misplaced(args, root, store, project, sc, scope)
    props = {**_kv(args.prop), **{k: v for k in ideas.LINKS if (v := getattr(args, k))}}
    node = ideas.add(store, scope or project, args.title, words=args.words or "", by=args.by or "",
                     source=args.source, scope=scope, props=props, where=sc.where, slug=args.slug or "")
    print(f"added {node['id']} [open]; then brain sync and brain check")
    return 0


def _claimed(root: Path, store: Path, sc, ids: list[str]) -> dict[str, str]:
    """{item: who holds its claim}, with claims on; a claim that cannot be read refuses the change."""
    from .. import planclaims
    view = planclaims.read(sc.root or root, store, sc.owner, fresh=True)
    if view.on and view.error:
        raise ideas.IdeaError(f"the claims are on and cannot be read ({view.error}): nothing changes type")
    return {c.item: c.seat for c in view.rows if c.item in ids}


def _from(args, root: Path, store: Path, project: str, sc) -> int:
    if args.title or args.scope:
        print("brain: --from takes the items' own titles and place: without TITLE nor --scope", file=sys.stderr)
        return 2
    ideas.ready(store)
    _misplaced(args, root, store, project, sc)
    ids = [graph.canonical(store, i) for i in args.frm]
    changes = ideas.plan_from(root, store, ids, by=args.by or "", words=args.words or "",
                              claimed=_claimed(root, store, sc, ids), keep=sc.keep)
    refused = [c for c in changes if c.refused]
    if args.write and not refused:
        ideas.apply_from(store, changes)
    for c in changes:
        if c.refused:
            print(f"refused {c.nid}: {'; '.join(c.refused)}")
            continue
        was, p = c.node["props"]["was"], c.node["props"]
        kept = [*was.get("props", {}), *(f"{e['type']} {e['to']}" for e in was.get("edges", []))]
        done = "changed" if args.write and not refused else "would change"
        print(f"{done} {c.nid}: an open idea of {p['by']}; kept in was: " + (", ".join(kept) or "its status"))
    if refused:
        print(f"brain: {len(refused)} item(s) refused: nothing written", file=sys.stderr)
        return 1
    if args.write:
        print("then brain sync and brain check")
    else:
        print("nothing written: --write applies it")
    return 0


def _say_moved(out: ideas.Moved, verb: str) -> None:
    print(f"{out.idea} {verb} {out.target}")
    for line in out.edges:
        print(f"  edge: {line}")
    if out.left:
        print("  another store still names the idea; run, in its project:")
        for line in out.left:
            print(f"    {line}")
    print("then brain sync and brain check")


def _promote(args, root: Path, store: Path) -> int:
    if sum(map(bool, (args.new, args.to, args.back))) != 1:
        print("brain: brain idea promote ID with one of --new wi-ID, --to ID, --back", file=sys.stderr)
        return 2
    if args.back:
        node = ideas.give_back(store, args.id)
        print(f"{node['id']} is a {node['type']} again [{node['status']}]; then brain sync and brain check")
        return 0
    out = ideas.promote(root, store, args.id, new=args.new or "", to=args.to or "", title=args.title or "",
                        dependents=args.dependents or "")
    _say_moved(out, "became")
    if out.made:   # the hints of brain item add: its closest items, its size, the proposals
        from .item import _after_add
        _after_add(argparse.Namespace(milestone=""), root, store, out.made)
    return 0


def _merge(args, root: Path, store: Path) -> int:
    _say_moved(ideas.merge(root, store, args.id, args.into, dependents=args.dependents or ""), "folded into")
    return 0


def _defer(args, root: Path, store: Path) -> int:
    node = ideas.defer(root, store, args.id, why=args.why, by=args.by or "", since=args.since or "",
                       thaw_when=args.thaw_when or "", until=args.until or "")
    print(f"{node['id']} [deferred]; then brain sync and brain check")
    return 0


def _drop(args, root: Path, store: Path) -> int:
    node = ideas.drop(root, store, args.id, why=args.why, by=args.by or "")
    print(f"{node['id']} [dropped]; then brain sync and brain check")
    return 0


def register(sub, ctx) -> None:
    top = sub.add_parser("idea", help="an idea before any task or project: add, promote, merge, defer, drop "
                                      "(docs/ideas.md)")
    subs = top.add_subparsers(dest="idea_cmd", required=True)
    ad = subs.add_parser("add", help="a new idea, or --from: work items that are ideas change type")
    ad.add_argument("title", nargs="?", help="what it is, in a few words")
    ad.add_argument("--words", help="the words as they were said")
    ad.add_argument("--by", help="who said it")
    ad.add_argument("--source", default="chat", help="where: chat (the default), session, note, lesson, watch..., "
                                                     "with :REF")
    ad.add_argument("--slug", help="the id's last part (default: from the title)")
    for name, what in (("theme", "its theme"), ("module", "the module it bears on"),
                       ("feature", "the feature it bears on"), ("outcome", "the outcome it serves")):
        ad.add_argument(f"--{name}", help=what)
    ad.add_argument("--prop", action="append", metavar="K=V", help="another prop; open=... is a question, shown in "
                                                                   "the decision queue (repeatable)")
    ad.add_argument("--scope", metavar="PROJECT", help="the project it is for, when that one keeps no store")
    ad.add_argument("--from", dest="frm", nargs="+", metavar="ID", help="work items that become ideas, in place")
    ad.add_argument("--write", action="store_true", help="with --from: apply the plan")
    pr = subs.add_parser("promote", help="it became an item, a spec or an experiment")
    pr.add_argument("id")
    pr.add_argument("--new", metavar="wi-ID", help="a work item made here with its words")
    pr.add_argument("--title", help="with --new: the item's title (default: the idea's)")
    pr.add_argument("--to", metavar="ID", help="the node it became")
    pr.add_argument("--back", action="store_true", help="the item it was, again")
    me = subs.add_parser("merge", help="folded into another node")
    me.add_argument("id")
    me.add_argument("--into", required=True, metavar="ID")
    for p in (pr, me):
        p.add_argument("--dependents", metavar="ID", help="the item that what waited on the idea now waits on (when "
                                                          "the idea became no item)")
    de = subs.add_parser("defer", help="put away, with the reason")
    de.add_argument("--since", metavar="DATE", help="default: today")
    de.add_argument("--thaw-when", metavar="ID|DATE", help="what brings it back: a node done, or a day")
    de.add_argument("--until", metavar="DATE", help="the day to look at it again")
    dr = subs.add_parser("drop", help="given up, with the reason")
    for p in (de, dr):
        p.add_argument("id")
        p.add_argument("--why", required=True)
        p.add_argument("--by", help="who decided")


run = cmd_idea
