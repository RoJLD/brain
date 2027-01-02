"""``brain tech``: the technology layer of a store (brain.techgraph; packages/brain/docs/tech.md): add a technology or
a limit, read why it was chosen, its alternatives, what it needs and what needs it, and the rings; measure the limits
and evaluate the alternatives' triggers (brain.techtriggers).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .. import graph, techgraph, techtriggers
from ._common import _project, _store

ORDER = 412   # its place in brain --help's list of commands (brain.commands): after brain lesson
USAGE_ORDER = 332   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain tech add tech-ID --title T --ring adopt|trial|assess|hold|superseded --kind K [--licence L] [--vendor V]
                 [--local|--no-local] [--switching-cost low|medium|high] [--url U] [--since DATE] [--module M]...
                 [--expertise E]... [--alias NAME]... [--adr ADR]... [--used-by NODE]... [--depends-on TECH]...
                 [--alternative-to TECH --why-not-now W [--trigger T]]   a Technology node and its edges
                 (nodes/tech.yaml, edges/tech.yaml); every target checked before anything is written
  brain tech limit TECH --statement S --metric M [--threshold X] [--failure-mode F] [--measured-by Q]
                 [--check v1:...] [--slug S]   a ceiling of it: an Assumption (watchable, checkable with a check)
                 reached by limited_by
  brain tech why|alternatives|deps|dependents TECH [--json]   why it was chosen (ADRs, limits, users), its
                 alternatives (why not now, what would reopen them, bench, blockers), what it needs, what needs it
  brain tech rings [--module M] [--expertise E] [--json] [--write]   the technologies by ring; --write: the view
                 (tech_rings.md beside the store's board; brain sync writes it too)
  brain tech measure [TECH|LIMIT] [--json] [--write] [--today D]   each limit's value from its measured_by (probe:,
                 ledger:, node:); --write records props.value and props.measured (the day)
  brain tech triggers [TECH] [--json] [--write] [--offline] [--today D]   each alternative's trigger: a v1 check read
                 by the premises' evaluator (met when it holds; --write files a revisit DDR, as brain sync does), else
                 a dated review in the weekly digest
"""
DECLARE = {   # what each form does (brain.commands._declare)
    "tech": {"kind": "read", "flags": {"--write": "write"}, "expose": "graph"},
    "tech add": {"kind": "write", "expose": "graph"},
    "tech limit": {"kind": "write", "expose": "graph"},
    "tech why": {"kind": "read", "expose": "graph"},
    "tech alternatives": {"kind": "read", "expose": "graph"},
    "tech deps": {"kind": "read", "expose": "graph"},
    "tech dependents": {"kind": "read", "expose": "graph"},
    "tech measure": {"kind": "read", "flags": {"--write": "write"}, "expose": "graph"},
    "tech triggers": {"kind": "read", "flags": {"--write": "write"}, "expose": "graph"},
    "tech rings": {"kind": "read", "flags": {"--write": "write"}, "expose": "graph"},
}


def cmd_tech(args, root: Path) -> int:
    sub_cmd = getattr(args, "tech_cmd", None) or "rings"
    store = _store(args, root)
    try:
        if sub_cmd == "add":
            return _add(args, store)
        if sub_cmd == "limit":
            return _limit(args, root, store)
        if sub_cmd == "rings":
            return _rings(args, root, store)
        if sub_cmd in ("measure", "triggers"):
            techgraph.ready(store)
            return _watch(args, root, store, sub_cmd)
        techgraph.ready(store)
        doc = {"why": techgraph.why, "alternatives": techgraph.alternatives, "deps": techgraph.deps,
               "dependents": techgraph.dependents}[sub_cmd](store, args.tech)
    except (techgraph.TechError, techtriggers.MeasureError, graph.GraphError) as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    render = {"why": techgraph.render_why, "alternatives": techgraph.render_alternatives,
              "deps": techgraph.render_deps, "dependents": techgraph.render_dependents}[sub_cmd]
    print(json.dumps(doc, ensure_ascii=False, indent=1) if args.json else "\n".join(render(doc)))
    return 0


def _add(args, store: Path) -> int:
    out = techgraph.add(store, args.id, args.title, ring=args.ring, kind=args.kind, licence=args.licence or "",
                        vendor=args.vendor or "", local=args.local, switching_cost=args.switching_cost or "",
                        url=args.url or "", since=args.since or "", modules=args.module, expertise=args.expertise,
                        aliases=args.alias, adrs=args.adr, used_by=args.used_by, depends_on=args.depends_on,
                        alternative_to=args.alternative_to or "", why_not_now=args.why_not_now or "",
                        trigger=args.trigger or "")
    node = out["node"]
    print(f"added {node['id']} [{node['props']['ring']}] to {techgraph.NODES_FILE}, {len(out['edges'])} edge(s) to "
          f"{techgraph.EDGES_FILE}; then brain sync and brain check")
    return 0


def _limit(args, root: Path, store: Path) -> int:
    out = techgraph.limit(store, _project(args, root).name, args.tech, args.statement, metric=args.metric,
                          threshold=args.threshold or "", failure_mode=args.failure_mode or "",
                          measured_by=args.measured_by or "", check=args.check or "", slug=args.slug or "")
    node = out["node"]
    print(f"added {node['id']} ({node['props']['class']}), {out['edge']['from']} limited_by it; then brain sync and "
          "brain check")
    return 0


def _rings(args, root: Path, store: Path) -> int:
    techgraph.ready(store)
    if args.write:
        from .. import projects
        from ._common import _store_label
        project = _project(args, root)
        view = projects.views_dir(project, store) / techgraph.FILE
        label = _store_label(root, view)
        if args.module or args.expertise:
            print("brain: --write writes every ring: drop --module and --expertise", file=sys.stderr)
            return 2
        changed = techgraph.write(root, store, _store_label(root, store), label)
        print(f"view: {label} {'written' if changed else 'unchanged'}")
        return 0
    doc = techgraph.rings(store, args.module or "", args.expertise or "")
    print(json.dumps(doc, ensure_ascii=False, indent=1) if args.json else "\n".join(techgraph.render_rings(doc)))
    return 0


def _watch(args, root: Path, store: Path, sub_cmd: str) -> int:
    """brain tech measure|triggers (brain.techtriggers): a plan, then --write; a malformed --today is refused before
    anything is read (brain decision premise eval's rule)."""
    from .. import premiseeval
    if args.today and not premiseeval.is_day(args.today):
        print(f"brain: --today {args.today!r}: YYYY-MM-DD", file=sys.stderr)
        return 1
    project = _project(args, root).name
    if sub_cmd == "measure":
        doc = techtriggers.measure(store, root, project, args.today or "", args.tech or "")
        wrote = techtriggers.write_measures(store, doc) if args.write else None
        lines = techtriggers.render_measure(doc, wrote)
    else:
        doc = techtriggers.triggers(store, root, project, args.today or "", offline=args.offline,
                                    only=args.tech or "")
        wrote = techtriggers.write_triggers(store, root, project, doc) if args.write else None
        lines = techtriggers.render_triggers(doc, wrote)
    print(json.dumps(doc, ensure_ascii=False, indent=1) if args.json else "\n".join(lines))
    return 0


def _read(sub, name: str, help_: str) -> None:
    p = sub.add_parser(name, help=help_)
    p.add_argument("tech", help="the technology: its id or an alias")
    p.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="stable keys")


def register(sub, ctx) -> None:
    te = sub.add_parser("tech", help="the technology layer: add a technology or a limit; why, alternatives, deps, "
                                     "dependents; the rings (bare)")
    te.add_argument("--project", default=argparse.SUPPRESS, help="a registered project (same as brain --project)")
    tes = te.add_subparsers(dest="tech_cmd")
    ad = tes.add_parser("add", help="a Technology node and its edges")
    ad.add_argument("id", help="tech-<slug>: frozen once written; other names go to --alias")
    ad.add_argument("--title", required=True)
    ad.add_argument("--ring", required=True, choices=techgraph.RINGS)
    ad.add_argument("--kind", required=True, help="library, format, service, protocol, model, hardware...")
    ad.add_argument("--licence")
    ad.add_argument("--vendor")
    ad.add_argument("--local", action=argparse.BooleanOptionalAction, default=None,
                    help="runs on the owner's machines (--no-local: a cloud or a vendor's service)")
    ad.add_argument("--switching-cost", choices=techgraph.SWITCHING)
    ad.add_argument("--url")
    ad.add_argument("--since", help="YYYY, YYYY-MM or YYYY-MM-DD")
    ad.add_argument("--module", action="append", help="a module that rests on it (repeatable; props.modules)")
    ad.add_argument("--expertise", action="append", help="an expertise of the tooling scopes (repeatable)")
    ad.add_argument("--alias", action="append", help="another name it answers to (repeatable; torch, PyTorch)")
    ad.add_argument("--adr", action="append", help="decided_by: the ADR that chose it (repeatable)")
    ad.add_argument("--used-by", action="append", help="used_by: a feature, a project or a code ref (repeatable)")
    ad.add_argument("--depends-on", action="append", help="depends_on: a technology it needs (repeatable)")
    ad.add_argument("--alternative-to", help="alternative_to: the choice in force this one is an alternative to")
    ad.add_argument("--why-not-now", help="with --alternative-to: why the choice in force stays")
    ad.add_argument("--trigger", help="with --alternative-to: what would reopen it")
    li = tes.add_parser("limit", help="a ceiling of a technology: an Assumption reached by limited_by")
    li.add_argument("tech", help="the technology: its id or an alias")
    li.add_argument("--statement", required=True, help="the ceiling, in a sentence")
    li.add_argument("--metric", required=True, help="what is measured")
    li.add_argument("--threshold", help="the value past which it fails")
    li.add_argument("--failure-mode", help="what happens past it")
    li.add_argument("--measured-by", help="the probe, ledger query or bench that measures it")
    li.add_argument("--check", help="v1:measure ... < N: makes it checkable (else watchable)")
    li.add_argument("--slug", help="the Assumption's slug (default: from the statement)")
    _read(tes, "why", "the technology: ring, ADRs, limits, what uses it, what it needs")
    _read(tes, "alternatives", "each alternative: why not now, what would reopen it, bench, blockers")
    _read(tes, "deps", "what it needs: declared technologies (depends_on), then packages")
    _read(tes, "dependents", "what needs it: technologies, then what uses them, and their modules")
    me = tes.add_parser("measure", help="each limit's value from its measured_by, a plan; --write records it dated")
    tr = tes.add_parser("triggers", help="each alternative's trigger: a check evaluated (met: a revisit DDR), else a "
                                         "dated review")
    for p in (me, tr):
        p.add_argument("tech", nargs="?", help="one technology (its id or an alias)" + (", or one limit"
                                                                                       if p is me else ""))
        p.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="stable keys (v 1)")
        p.add_argument("--write", action="store_true",
                       help="record the values" if p is me else "file the met triggers as revisit DDRs")
        p.add_argument("--today", help="the day read as today (YYYY-MM-DD)")
    tr.add_argument("--offline", action="store_true", help="no network: a visibility check reads unknown")
    ra = tes.add_parser("rings", help="the technologies by ring (the same as bare brain tech)")
    for p in (te, ra):
        p.add_argument("--module", default=argparse.SUPPRESS if p is ra else None, help="one module's")
        p.add_argument("--expertise", default=argparse.SUPPRESS if p is ra else None, help="one expertise's")
        p.add_argument("--json", action="store_true", default=argparse.SUPPRESS if p is ra else False)
        p.add_argument("--write", action="store_true", default=argparse.SUPPRESS if p is ra else False,
                       help="write the rings view (tech_rings.md beside the store's board)")


run = cmd_tech
