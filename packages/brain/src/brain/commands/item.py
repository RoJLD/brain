"""``brain item``: show, add, set or close a backlog node."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

from .. import (config, crossstore, drawings, gestures, graph, milestones, neighbours, priorities, projects, ranking,
                reads, schema, typologies)
from ._common import _kv, _print_json, _project, _read_stores, _store

ORDER = 20   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 20   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain item show ID [--history] [--json]   one node and all that bears on it, instead of reading the store's YAML:
                 its organ (brain.organ_placement: its props.module, else derived from its links; --json: organ),
                 its props in full, its edges both ways, the ids its props name, its blockers, the ADRs that decide it
                 (direct and inherited) and its specs, the DDRs that name it; --history: its changes from git (a
                 replay of the store's history: a minute on a store of thousands of nodes and commits)
  brain item add ID --title T [--priority P1 [--reason R]] [--size S|M|L|XL --size-reason R] [--spec S]
                 [--after ID]... [--milestone M] [--adr A] [--prop k=v]...   without --milestone, the
                 milestone the signals suggest is written as a proposal, not validated (props.milestone_proposed and
                 its reason: brain milestone apply); a WorkItem is stamped props.created (today) and should carry a
                 size, the writing session's judgement (S under ~0.3 h of active time, M ~0.8 h, L ~2 h, XL beyond: to
                 split); brain check warns on an open item written without one (brain.sizing); without --priority
                 (nor a priority_proposed prop), a WorkItem gets its priority proposed at zero token, not validated:
                 props.priority_proposed, its reason and priority_proposed_by score (brain.ranking.propose); an open
                 WorkItem's three closest open items, by the rare words their titles share, are printed: a double is
                 seen, never refused (brain.neighbours)
  brain item set ID key=value...   size=S|M|L|XL size_reason=... sizes an item (any case)
  brain item priority [ID... (--accept | --set P) | --all --accept | --recompute [--write] | --backfill [--write]]
                 [--by WHO] [--json]   the priorities proposed and not validated, ranked as brain next ranks (with
                 their reasons: the value, the wave, a deadline, {owner}'s words, the size, a validated priority waiting
                 on it); --accept validates each as proposed, --set P at another level (props.priority and
                 props.priority_validated, the proposal kept beside it); --recompute: the score's proposals that
                 moved (brain sync writes them; a validated priority is never touched); --backfill: what the score
                 would propose for the open items whose priority carries no validation, counted; with --write, its
                 proposal written beside each priority it disagrees with (priority_proposed_by backfill, shown P2->P3?
                 in the lane), props.priority never changed, a backfill's proposal the score now agrees with taken away
  brain item close ID (--pr "repo #N" | --evidence TEXT...) [--outcome TEXT] [--status done|dropped]   --pr
                 is required for an item that takes a clause whose evidence is a PR (a software item: its
                 props.typology, else its project's lifecycle.typologies, else no typology declared); --evidence
                 owner, the owner's own mark (refused in an agent's session), for one that takes an owner clause (a
                 life item: wi-brain-life-typology); any other closes with --evidence (a render id, a document's
                 version, a DDR...) (wi-brain-done-by-typology); a done
                 item that takes a clause whose evidence this engine does not know (a later engine's) is refused;
                 it prints the journal's line for brain journal add, its PR or its evidence; with --pr, the brain
                 close line that removes the PR's merged worktree and branch (it closes the rest in one command); an
                 item with a mockup nobody compared (props.mockup, no mockup_compared nor mockup_gaps) gets a line
  brain item clauses ID [--json]   the item's definition of done: the generic sentence, then the clauses of its
                 typologies (the software pack's: a PR, a test, the docs in the same PR, the scout, the
                 validated drawing, the worktree); a clause whose evidence this engine does not know is listed with a
                 note (strict mode, CI: an error)
  brain item link FROM TYPE TO [--prop k=v]...   an edge (with props: enforced_by's scope); one end may be another
                 store's id (a store of the registry: research_graph shows it with its store's label)
  brain item unlink FROM TO   remove the curated edge between two nodes (re-typing one: unlink, then link)
  brain item move [ID...] [--prop KEY[=TEXT]]... --to PROJECT [--to-store STORE] [--write] [--json]   work items,
                 specs or milestones moved from this store to another registered project's, their ids and their keys
                 kept (brain.itemmove): a plan first, nothing written without --write; --prop: the work items of every
                 status that brain items --prop lists; an edge whose source moves goes with it, an edge from a node
                 that stays to a moved one stays and names the other store's node (brain.crossstore), a generated
                 edge is left to brain sync; a node in its own file arrives in its own file, text kept; refused whole:
                 an unknown or generated node, an id or an alias the other store answers to, a type, a status or an
                 edge its schema does not allow; a run cut midway is resumed by running it again
  brain item alias add ID NAME... | rm ID NAME   the other names a node answers to (props.aliases): a node's id is
                 frozen once written (brain item set ID id=... is refused), so a changed name becomes an alias; add
                 refuses a name another node answers to (its id or an alias, case and separators folded), rm one that
                 a node, an edge or a DDR still names. Every brain item command, brain adr show and brain spec show
                 read an alias as its node's id, with a notice; an edge names the id (brain check refuses an alias)
"""


def cmd_item(args, root: Path) -> int:
    store = _store(args, root)
    if args.item_cmd == "close":   # its clauses read by its id (set, link and unlink resolve an alias themselves)
        args.id = graph.canonical(store, args.id)
    try:
        if args.item_cmd == "add":
            node = graph.add_item(store, args.id, args.title, node_type=args.type, status=args.status,
                                  props=_add_props(args),
                                  spec=args.spec, after=args.after, milestone=args.milestone, adr=args.adr,
                                  anchor=args.anchor, file=args.file, edges_file=args.edges_file,
                                  foreign=_foreign(root, store, [args.spec, *(args.after or []), args.milestone,
                                                                 args.adr]))
        elif args.item_cmd == "set":
            node = graph.set_item(store, args.id, milestones.given(store, args.id, args.assign))
        elif args.item_cmd == "unlink":
            edge, f = graph.unlink(store, args.id, args.to)
            print(f"unlink: {edge['from']} -{edge['type']}-> {edge['to']} removed from {f.name}; then brain sync and "
                  "brain check")
            return 0
        elif args.item_cmd == "link":
            edge = graph.link(store, args.id, args.type, args.to, args.edges_file, props=_kv(args.prop),
                              foreign=_foreign(root, store, [args.id, args.to]))
            print(f"link: {edge['from']} -{edge['type']}-> {edge['to']}; then brain sync and brain check")
            return 0
        else:
            refused = _close_refused(args, root, store)
            if refused:
                print(f"brain: {refused}", file=sys.stderr)
                return 2
            node = graph.close_item(store, args.id, args.pr, args.outcome or "", status=args.status,
                                    evidence=_evidence(args))
    except (graph.GraphError, typologies.CatalogError) as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    print(f"{args.item_cmd}: {node['id']} [{node['status']}]; then brain sync and brain check")
    if args.item_cmd == "close":   # the journal's line, its proof a PR or the evidence (wi-brain-evidence-views)
        print(f"journal line (brain journal add): {graph.close_line(node)}")
        if args.status == "done" and (note := drawings.close_note(node)):
            print(note)
        if args.pr and args.status == "done":   # the worktree clause (wi-brain-tidy-at-close): brain close removes it
            last = args.pr.split(",")[-1].strip()
            print(f"worktree: brain close {node['id']} --pr \"{last}\" --write removes the PR's merged worktree and "
                  "branch once it is merged (the item stays closed; cd out of the worktree first)")
    if args.item_cmd == "add" and args.type == "WorkItem":
        _after_add(args, root, store, node)
    return 0


def _evidence(args) -> list[str]:
    """--evidence's values, blanks left out (a blank proves nothing)."""
    return [e.strip() for e in args.evidence or [] if e.strip()]


def _clauses_of(args, root: Path, store: Path) -> tuple[list[typologies.Clause], list[str], str, str]:
    """(the item's clauses of done, its typologies, where they come from, why the rule before the catalog applies)
    (brain.typologies.item_typologies, effective). The project's lifecycle counts only when the store is its own: a
    --store of another project's reads the item's own props.typology alone."""
    found = graph.node_index(store).get(args.id)
    if found is None:
        raise graph.GraphError(f"{args.id}: unknown node")
    project = _project(args, root)
    mine = store.resolve() in {s.resolve() for s in projects.stores_of(project)}
    typs, source = typologies.item_typologies(found[1].get("props"), project.lifecycle if mine else None)
    cat = typologies.load(config.load(root))
    return typologies.item_clauses(cat, typs), typs, source, typologies.effective(cat, typs)[1]


def _close_refused(args, root: Path, store: Path) -> str:
    """Why ``brain item close`` refuses: neither --pr nor --evidence; ``--evidence owner`` in an agent's session (the
    owner's own mark, wi-brain-life-typology); an item that takes an owner clause dropped in an agent's session; a done
    item that takes a clause whose evidence this engine does not know
    (a writer stays strict, GP-1: --pr or --evidence may not prove it); a done item that takes an owner clause without
    ``--evidence owner`` (a PR does not prove it), or a PR clause without --pr. "" when it closes."""
    if not args.pr and not _evidence(args):
        return f"{args.id}: --pr \"repo #N\" or --evidence TEXT (what proves it is {args.status})"
    owned = typologies.OWNER in (e.lower() for e in _evidence(args))
    marker = gestures.agent_session() if owned else ""
    if marker:
        return (f"{args.id}: --evidence {typologies.OWNER} is the owner's own mark, given in their own terminal: "
                f"refused in an agent's session ({marker} is set); an agent proposes, the owner closes")
    if args.status != "done":   # dropped: an agent's session never drops the owner's item (a life goal, a task)
        var = gestures.agent_session()
        mine = [c for c in _clauses_of(args, root, store)[0] if c.evidence == typologies.OWNER] if var else []
        return (f"{args.id}: its {mine[0].typology} clause « {mine[0].text} »: an agent's session does not drop it "
                f"({var} is set); an agent proposes, the owner drops it in their own terminal") if mine else ""
    clauses, typs, source, why = _clauses_of(args, root, store)
    later = [c for c in clauses if not c.known()]
    if later:
        return (f"{args.id}: its {later[0].typology or 'generic'} clause « {later[0].text} » asks for evidence "
                f"{later[0].evidence!r}, which this engine does not know (it knows {', '.join(typologies.EVIDENCE)}): "
                "brain update, then close it")
    by = why or f"{', '.join(typs)} ({source})"
    mine = [c for c in clauses if c.evidence == typologies.OWNER]
    if mine and not owned:
        return (f"{args.id}: its kind, {by}, takes {mine[0].typology}'s clause « {mine[0].text} »: --evidence "
                f"{typologies.OWNER}, in the owner's own terminal (a pull request does not prove it)")
    need = [c for c in clauses if c.evidence == "pr"]
    if not need or args.pr:
        return ""
    return (f"{args.id}: its kind, {by}, takes {need[0].typology}'s clause « {need[0].text} »: --pr \"repo #N\" "
            "(brain item clauses lists them; another kind closes with --evidence)")


def cmd_clauses(args, root: Path) -> int:
    """``brain item clauses``: the item's definition of done, generic then by typology. A clause whose evidence this
    engine does not know (a later engine's, GP-1) is listed with a note in read mode, an error in strict mode."""
    try:
        clauses, typs, source, why = _clauses_of(args, root, _store(args, root))
    except (graph.GraphError, typologies.CatalogError) as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    refused = [e for c in clauses if not c.known() for e in schema.tolerate(
        f"{args.id}: clause {c.id!r} asks for evidence {c.evidence!r}, which this engine does not know (brain item "
        "close refuses the item: brain update)")]
    if refused:
        print("\n".join(f"brain: {e}" for e in refused), file=sys.stderr)
        return 1
    if args.json:
        _print_json({"id": args.id, "typologies": typs, "source": source, "fallback": why,
                     "requires": sorted({c.evidence for c in clauses if c.evidence and c.known()}),
                     "clauses": [{"id": c.id, "text": c.text, "typology": c.typology, "evidence": c.evidence}
                                 for c in clauses]})
        return 0
    head = f"{', '.join(typs)} ({source})" if typs else "no typology declared (props.typology, the project's " \
                                                        "lifecycle.typologies)"
    print(f"{args.id}: {head}" + (f"; {why}: software's clauses" if why else ""))
    for c in clauses:
        mark = ("" if not c.evidence else "  (brain item close --pr)" if c.evidence == "pr"
                else f"  (brain item close --evidence {c.evidence}, the owner's)" if c.evidence == typologies.OWNER
                else f"  (evidence {c.evidence}: not known to this engine)")
        print(f"  [{c.typology or 'generic'}] {c.id}: {c.text}{mark}")
    return 0


def _after_add(args, root: Path, store: Path, node: dict) -> None:
    """A new WorkItem's hints: the open items closest to it (brain.neighbours: is it already there?); the line that
    sizes it when it has no size; then the milestone the signals suggest and its priority, each written as a proposal
    when it was given none (brain.milestones.suggest, brain.priorities.propose_new), after its edges are written."""
    for line in neighbours.of_new(store, node["id"], root):
        print(line)
    props = node.get("props") or {}
    if not props.get("size"):
        print(f"size: none; give one (brain item set {node['id']} size=S|M|L|XL size_reason=...): S under ~0.3 h of "
              "active time, M ~0.8 h, L ~2 h, XL beyond (to split)")
    if not args.milestone and milestones.PROPOSED not in props:
        _propose_milestone(store, node["id"])
    pr = priorities.propose_new(store, node["id"])
    if pr is not None:
        print(f"priority: none given; proposed {pr.priority}? ({pr.reason()}); not validated: {config.name_of()} "
              f"validates it with brain item priority {node['id']} --accept (or --set P)")


def cmd_priority(args, root: Path) -> int:
    """``brain item priority``: the proposals' lane, their validation, the recompute, the backfill's report."""
    store = _store(args, root)
    refused = ("--write needs --recompute or --backfill" if args.write and not (args.recompute or args.backfill)
               else "--recompute and --backfill are apart" if args.recompute and args.backfill
               else "--accept and --set validate; --recompute and --backfill are apart"
               if (args.accept or args.set) and (args.recompute or args.backfill)
               else "ID... and --all need --accept or --set" if (args.ids or args.all) and not (args.accept or args.set)
               else "")
    if refused:
        print(f"brain: {refused}", file=sys.stderr)
        return 2
    try:
        if args.accept or args.set:
            ids = [r["id"] for r in priorities.lane(store)] if args.all else list(args.ids)
            if not ids and args.all:
                print(f"no priority proposed waits on {config.name_of()}: nothing to validate")
                return 0
            if not ids:
                print("brain: no item named (ID... or --all)", file=sys.stderr)
                return 2
            done = priorities.validate(store, ids, by=args.by or config.owner_of(), level=args.set or "")
            for nid, pri, stamp in done:
                print(f"validated: {nid} {pri} ({stamp})")
            print(f"{len(done)} validated; then brain sync and brain check")
            return 0
        if args.recompute:
            moved = priorities.recompute(store, write=args.write)
            if args.json:
                _print_json([{"id": nid, "was": was, **pr.as_dict()} for nid, was, pr in moved])
                return 0
            for nid, was, pr in moved:
                print(f"{nid}: {was or '-'}? -> {pr.priority}? ({pr.reason()})")
            print(f"{len(moved)} proposal(s) moved" + ("; written" if args.write and moved
                                                       else "; --write writes them" if moved else ""))
            return 0
        if args.backfill:
            rep = priorities.backfill(store, write=args.write)
            if args.json:
                _print_json(rep)
                return 0
            print(f"backfill ({'written' if args.write else 'nothing written'}): {rep['items']} open item(s) whose "
                  f"priority carries no validation; the score agrees on {rep['same']}; it would propose "
                  + (", ".join(f"{k} {v}" for k, v in rep["proposed"].items()) or "nothing"))
            for pair, n in rep["pairs"].items():
                print(f"  {pair}: {n}")
            verb = ("" if args.write else "would be ")
            print(f"proposals beside the priority held: {len(rep['written'])} {verb}written, {len(rep['removed'])} "
                  f"{verb}taken away (the score agrees now)" + ("" if args.write else "; --write writes them")
                  + ("; brain item priority lists them for --accept or --set P" if args.write and rep["written"]
                     else ""))
            return 0
    except priorities.PriorityError as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    rows = priorities.lane(store)
    if args.json:
        _print_json(rows)
        return 0
    print(f"{len(rows)} priorit{'y' if len(rows) == 1 else 'ies'} proposed, to validate by {config.name_of()}, in "
          "brain next's order" if rows else f"no priority proposed waits on {config.name_of()}")
    for r in rows:
        print(f"  {priorities.mark(r)} {r['id']} [{r['status']}] {r['title'][:70]}")
        if r["reason"]:
            print(f"        {r['reason']}")
    if rows:
        print("  validate: brain item priority ID... --accept (as proposed) | ID --set P | --all --accept")
    return 0


def _add_props(args) -> dict:
    """brain item add's props: priority and its reason, theme, idea, the size and its reason (both or neither), a
    WorkItem's created stamp (since the size rule: brain.sizing), then the --prop pairs."""
    props = {k: v for k, v in {"priority": args.priority, "priority_reason": args.reason, "theme": args.theme,
                               "idea": args.idea}.items() if v}
    if args.type == "WorkItem":
        props["created"] = date.today().isoformat()
    props.update(_kv(args.prop))
    props.update({k: v for k, v in {"size": args.size, "size_reason": args.size_reason}.items() if v})
    size = str(props.pop("size", "") or "").strip().upper()   # --prop size=m as --size m
    if size:
        props["size"] = size
    if not props.get("size_reason"):
        props.pop("size_reason", None)
    if bool(size) != bool(props.get("size_reason")):
        raise graph.GraphError("--size needs its --size-reason (one line: why this size), and the reverse")
    return props


def cmd_show(args, root: Path) -> int:
    """``brain item show``: research_graph's item, its decisions and DDRs, its history (brain.reads)."""
    try:
        detail, events = reads.item(root, _read_stores(args, root), args.id, git=args.history)
    except reads.ReadError as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    if args.json:
        _print_json({**detail, "history": None if events is None else [e.to_json() for e in events]})
    else:
        print("\n".join(reads.render_item(detail, events)))
    return 0


def _foreign(root: Path, store: Path, ends: list) -> dict[str, str]:
    """{id: its store's label} of the ends the store does not hold that another store of the registry does
    (brain.crossstore); the registry is read only when an end is not the store's."""
    index = graph.node_index(store)
    if all(not e or e in index for e in ends):
        return {}
    return crossstore.registry_ids(root, store)


def _propose_milestone(store: Path, nid: str) -> None:
    """The milestone the signals suggest for a new open item, written as its proposal and said (ADR 2026-11-01:
    proposed, never attached alone); nothing in a store with no milestone. A proposal that cannot be written is said:
    the item is in the graph already."""
    ix = milestones.index(store)
    rows = milestones.suggest(store, only=[nid], ix=ix) if ix.milestones else []
    if not rows:   # closed from the start: no orphan
        return
    s = rows[0].suggestion
    if s is None:
        print("milestone: none, and no signal suggests one; brain milestone add when no milestone fits")
        return
    try:
        milestones.suggest(store, only=[nid], write=True, ix=ix)
    except (graph.GraphError, OSError) as exc:
        print(f"milestone: none; suggested {s.milestone}? ({s.reason}), not written: {exc} (brain milestone suggest "
              f"--write --only {nid})")
        return
    print(f"milestone: none given; proposed {s.milestone}? ({s.reason}); not validated: {config.name_of()} validates "
          f"it with brain milestone apply --only {nid} --write (another: --set {nid}=MS)")


def register(sub, ctx) -> None:
    it = sub.add_parser("item", help="show, add, set or close a backlog node").add_subparsers(dest="item_cmd",
                                                                                            required=True)
    sh = it.add_parser("show", help="one node and all that bears on it: props in full, edges both ways, the ADRs and "
                                    "specs behind it, the DDRs that name it (--history: its changes from git)")
    sh.add_argument("id")
    sh.add_argument("--history", action="store_true", help="its changes from git, replayed from the store's history "
                                                           "(slow on a large store)")
    sh.add_argument("--json", action="store_true", help="research_graph's item with decisions, ddrs and history")
    cs = it.add_parser("clauses", help="the item's definition of done: the generic sentence, then the clauses of its "
                                       "typologies (wi-brain-done-by-typology)")
    cs.add_argument("id")
    cs.add_argument("--json", action="store_true", help="stable keys")
    add = it.add_parser("add", help="a new node and its edges; a WorkItem without a priority or a milestone gets the "
                                    "one its signals suggest, as a proposal")
    add.add_argument("id", help="the new node's id, frozen once written: refused when a node answers to it already")
    add.add_argument("--title", required=True, help="the node's title, one line")
    add.add_argument("--type", default="WorkItem", help="a node type of the store's schema.yaml (default: WorkItem)")
    add.add_argument("--status", default="todo", help="a status the store's schema.yaml allows for the type (default: "
                                                      "todo)")
    add.add_argument("--priority", help="props.priority, e.g. P1")
    add.add_argument("--reason", help="props.priority_reason: why this priority")
    add.add_argument("--size", type=str.upper, choices=graph.SIZES,
                     help="props.size, the writing session's judgement: S under ~0.3 h of active time, M ~0.8 h, "
                          "L ~2 h, XL beyond (to split)")
    add.add_argument("--size-reason", help="props.size_reason: one line, why this size (required with --size)")
    add.add_argument("--theme", help="props.theme: its theme, or several separated by commas (brain milestone suggest "
                                     "and brain cost read it)")
    add.add_argument("--idea", help="props.idea: where it comes from, in free text")
    add.add_argument("--spec", help="specified_by edge")
    add.add_argument("--after", action="append", help="depends_on edge (repeatable)")
    add.add_argument("--milestone", help="part_of edge")
    add.add_argument("--adr", help="decided_by edge")
    add.add_argument("--prop", action="append", help="key=value prop (repeatable)")
    add.add_argument("--anchor", default="", help="file#fragment the node points to")
    add.add_argument("--file", default="nodes/work.yaml",
                     help="the store's file the node is written to, nodes/<name>.yaml (default: nodes/work.yaml, or "
                          "nodes/<id>.yaml in a store that keeps one file per item)")
    add.add_argument("--edges-file", default="edges/work.yaml",
                     help="the store's file its edges are written to, edges/<name>.yaml (default: edges/work.yaml, or "
                          "edges/<id>.yaml for a node in its own file)")
    st = it.add_parser("set", help="change a node in place: its status, title, anchor or type, any other key a prop")
    st.add_argument("id", help="the node's id, or one of its aliases")
    st.add_argument("assign", nargs="+", help="status=doing, title=..., props.<k>=... or <k>=... (empty removes)")
    pr = it.add_parser("priority", help="the priorities proposed and not validated, for a batch validation "
                                        "(--accept, --set P), the recompute and the backfill's report "
                                        "(wi-brain-priority-proposal)")
    pr.add_argument("ids", nargs="*", metavar="ID")
    pr.add_argument("--accept", action="store_true", help="validate each item's proposal as it stands")
    pr.add_argument("--set", type=str.upper, choices=list(ranking.PRIORITY), help="validate at this level instead")
    pr.add_argument("--all", action="store_true", help="with --accept: every proposal the list shows")
    pr.add_argument("--recompute", action="store_true", help="the score's proposals whose signals moved")
    pr.add_argument("--write", action="store_true", help="with --recompute: write them (brain sync does); with "
                                                         "--backfill: the proposals beside the priorities the score "
                                                         "disagrees with (props.priority never changed)")
    pr.add_argument("--backfill", action="store_true", help="what the score would propose for the open items whose "
                                                            "priority carries no validation; written only with --write")
    pr.add_argument("--by", help="who validates (default: the owner, config.json identity.owner)")
    pr.add_argument("--json", action="store_true", help="the rows, the moves or the report, as JSON")
    ln = it.add_parser("link", help="append an edge: brain item link FROM TYPE TO")
    ln.add_argument("id", metavar="from")
    ln.add_argument("type", help="edge type: depends_on, part_of, specified_by, decided_by, delivers...")
    ln.add_argument("to")
    ln.add_argument("--edges-file", default="edges/work.yaml")
    ln.add_argument("--prop", action="append", help="key=value edge prop, e.g. scope=... on enforced_by (repeatable)")
    un = it.add_parser("unlink", help="remove the curated edge between two nodes: brain item unlink FROM TO")
    un.add_argument("id", metavar="from")
    un.add_argument("to")
    mv = it.add_parser("move", help="move work items, specs or milestones to another registered project's store, "
                                    "ids kept: a plan, then --write")
    mv.add_argument("ids", nargs="*", metavar="ID", help="the nodes' ids, or aliases")
    mv.add_argument("--prop", action="append", metavar="KEY[=TEXT]", help="the work items of every status with this "
                    "prop (whose value contains TEXT), as brain items --prop; repeatable, all must match")
    mv.add_argument("--to", required=True, metavar="PROJECT", help="the registered project whose store takes them")
    mv.add_argument("--to-store", metavar="STORE", help="that project's store, relative to its root, when it has "
                                                        "several")
    mv.add_argument("--write", action="store_true", help="apply the plan (default: print it, write nothing)")
    mv.add_argument("--json", action="store_true", help="the plan as JSON")
    al = it.add_parser("alias", help="the other names a node answers to (props.aliases; its id is frozen): add one, "
                                     "or remove one nothing names any more").add_subparsers(dest="alias_cmd",
                                                                                            required=True)
    aa = al.add_parser("add", help="give the node other names: refused when another node answers to one")
    aa.add_argument("id")
    aa.add_argument("names", nargs="+", metavar="NAME")
    ar = al.add_parser("rm", help="take a name away: refused while a node, an edge or a DDR still names it")
    ar.add_argument("id")
    ar.add_argument("name", metavar="NAME")
    cl = it.add_parser("close", help="close a node as done or dropped, with what proves it: --pr or --evidence")
    cl.add_argument("id", help="the node's id, or one of its aliases")
    cl.add_argument("--pr", help='e.g. "brain #13": required to close as done an item that takes a PR clause (brain '
                                 'item clauses)')
    cl.add_argument("--evidence", action="append", help="what proves it when not a PR: a render id, a document's "
                                                        "version, a DDR... (repeatable)")
    cl.add_argument("--outcome", help="one line: what was done and checked")
    cl.add_argument("--status", default="done", choices=["done", "dropped"],
                    help="done (the default): checked against its definition of done (brain item clauses); dropped: "
                         "closed without being done")


def cmd_alias(args, root: Path) -> int:
    """``brain item alias add|rm``: the other names a node answers to (props.aliases, wi-brain-node-aliases)."""
    store = _store(args, root)
    try:
        if args.alias_cmd == "add":
            node = graph.add_aliases(store, args.id, args.names)
        else:
            node = graph.remove_alias(store, args.id, args.name,   # the DDRs naming the alias as the node spells it
                                      lambda alias: [f"{d['id']} (its links)" for d in reads.ddrs_naming(root, alias)])
    except graph.GraphError as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    names = (node.get("props") or {}).get("aliases") or []
    print(f"alias {args.alias_cmd}: {node['id']} answers to {', '.join(names) or 'its id only'}; then brain sync and "
          "brain check")
    return 0


def cmd_move(args, root: Path) -> int:
    from .. import itemmove, reads
    store = _store(args, root)
    ids = list(args.ids)
    try:
        if args.prop:
            props = {k: (v if sep else None) for k, sep, v in (p.partition("=") for p in args.prop)}
            ids += [r["id"] for r in reads.items(root, store, every=True, props=props) if r["id"] not in ids]
        if not ids:
            print("brain: item move: no node named (ID..., or --prop that matches a work item)", file=sys.stderr)
            return 2
        dst = itemmove.destination(root, store, args.to, args.to_store)
        plan = itemmove.plan(root, store, dst, ids)
    except (itemmove.MoveError, reads.ReadError) as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    if args.write:
        itemmove.write(plan)
    if args.json:
        _print_json({**plan.as_dict(), "write": bool(args.write)})
        return 0
    print(f"move: {len(plan.nodes)} node(s) from {plan.src_label} to {plan.dst_label}"
          + ("" if args.write else " (plan: nothing written; --write moves them)"))
    if plan.resumed:
        print(f"  resumed: {len(plan.resumed)} of them already there, equal: only taken out of {plan.src_label}")
    print(f"  edges: {plan.edges} go with them, {plan.cross} link the two stores from then on"
          + (f", {plan.generated} generated one(s) left to brain sync" if plan.generated else ""))
    print(f"  files: {len(plan.order)} written, {len(plan.removes)} removed from {plan.src_label}")
    if args.write:
        print("then brain sync --all and brain check --all (the two stores' views and the registry's edges)")
    return 0


def run(args, root: Path) -> int:
    return {"show": cmd_show, "clauses": cmd_clauses, "priority": cmd_priority, "move": cmd_move,
            "alias": cmd_alias}.get(args.item_cmd, cmd_item)(args, root)
