"""``brain graph``: a graph store through an adapter (wi-brain-graph-adapters); ``export --format jsonld``, the first
slice (brain.jsonld, docs/graph-export.md), ``--format lens`` a gateway's lens document (brain.lensgraph), ``--to
ADAPTER`` through a declared export adapter; ``split``, the store's work nodes to their own files (brain.graphsplit,
wi-brain-graph-file-per-item)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .. import __version__, config, jsonld, lensgraph, projects, stateio
from ._common import _print_json, _project, _store, _store_label

ORDER = 195   # its place in brain --help's list of commands (brain.commands), after brain graphs and workspace
USAGE_ORDER = 225   # its usage lines' place in brain --help's epilog, after brain graphs and workspace
USAGE = """\
  brain graph export --format jsonld [--store S] [--select TERM...] [--hops N] [--out FILE] [--ceiling public|private]
                 the store as one JSON-LD document (brain-graph-jsonld v 1, docs/graph-export.md), the standard
                 library only: its own context (brain: and node:, local, never a public address; schema.org, SKOS,
                 PROV-O), each node once with its @type, fields and props, each edge a property of its source pointing
                 at an @id (an edge's props left out, counted); --select ids, aliases or type:T (comma separated or
                 repeated) and the nodes --hops edges away; --out writes the file whole (else stdout). A store above
                 the ceiling (private by default; never confidential, sealed or secret) is refused (exit 2)
  brain graph export --format lens | --to ADAPTER [--ttl-hours H] [...]   --format lens: the store as one lens
                 document (brain-graph-lens v 1, docs/graph-export.md): {lens, nodes, relationships, meta}, the shape a
                 graph gateway serves (GitNexus' web view reads it), meta.freshness the store's declared age (its last
                 commit, the export's time, --ttl-hours); --to ADAPTER: through a declared export adapter (tiers.yaml
                 adapters, config.json knowledge.adapters): its format, its ceiling, and its state folder for the file
                 ($BRAIN_HOME/adapters/<id>/<store>.<ext> when its state is adapters/<id>, else --out)
  brain graph split [--store S] [--write] [--json]   the store's work nodes (WorkItem, Spec, Milestone) to their own
                 files, nodes/<id>.yaml, and the edges of edges/work.yaml they are the source of to edges/<id>.yaml
                 (docs/formats.md, « A node's own files »): a plan, then --write; the same nodes and edges after, else
                 nothing is written (exit 1); a run cut midway is resumed by running it again
"""


def _owner(root: Path, store: Path) -> str:
    """The registered project that lists ``store`` (crossstore's labels are ``<project>:<store>``), else ''."""
    from .. import crossstore
    try:
        regs = crossstore.stores(list(projects.load(root).values()))
    except Exception:   # noqa: BLE001 - an unreadable registry: no owner, so the export refuses (fail closed)
        return ""
    want = store.resolve()
    return next((label.split(":", 1)[0] for label, s in regs if Path(s).resolve() == want), "")


WRITERS = {"jsonld": jsonld, "lens": lensgraph}   # an export format's name -> its module (FORMAT, V, document, dumps)
EXTENSIONS = {"jsonld": ".jsonld", "lens": ".json"}


def _export_adapter(root: Path, aid: str):
    """(the declaration ``aid``, its format's name in :data:`WRITERS`), or its refusal (jsonld.ExportError)."""
    from .. import graphadapters
    reg, _ = graphadapters.declared(root)
    a = reg.get(aid)
    if a is None:
        raise jsonld.ExportError(f"--to {aid}: no graph adapter of this id is declared (tiers.yaml adapters, "
                                 "config.json knowledge.adapters; brain health adapters lists them)")
    refused = graphadapters.shape(aid, a.data, aid)
    if refused:
        raise jsonld.ExportError(f"--to {aid}: its declaration is refused: {refused[0].split(': ', 1)[-1]} "
                                 "(brain check)")
    if a.get("direction") != "export":
        raise jsonld.ExportError(f"--to {aid}: direction {a.get('direction')}, not export")
    if a.status == "planned":
        raise jsonld.ExportError(f"--to {aid}: planned ({a.get('item') or 'no item'}), not built")
    fmt = a.get("format") or {}
    name = next((n for n, m in WRITERS.items() if m.FORMAT == fmt.get("id") and m.V == fmt.get("v")), None)
    if name is None:
        known = ", ".join(f"{m.FORMAT} v {m.V}" for m in WRITERS.values())
        raise jsonld.ExportError(f"--to {aid}: format {fmt.get('id')} v {fmt.get('v')}: this engine writes {known}")
    return a, name


def _stricter(asked: str, declared) -> str:
    """The export's ceiling: the stricter of --ceiling and the adapter's class_ceiling (an export never goes above
    private, whatever an adapter declares)."""
    from .. import classes
    top = max(jsonld.CEILINGS, key=classes.RANK.__getitem__)
    d = declared if declared in classes.RANK and classes.RANK[declared] <= classes.RANK[top] else top
    return min(asked, d, key=classes.RANK.__getitem__)


def _slug(project: str, label: str) -> str:
    import re
    text = f"{project}--{label}" if project and not label.startswith(f"{project}:") else label
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("._-") or "store"


def cmd_export(args, root: Path) -> int:
    from research_graph.loader import ValidationError, load_store

    from .. import crossstore, graphadapters
    store = _store(args, root)
    project = _project(args, root)
    label = _store_label(root, store)
    fmt, out, ceiling = args.format or "jsonld", args.out, args.ceiling
    try:
        if args.to:
            a, fmt = _export_adapter(root, args.to)
            if args.format and args.format != fmt:
                raise jsonld.ExportError(f"--to {args.to} writes {fmt}, not --format {args.format}")
            ceiling = _stricter(args.ceiling, a.get("class_ceiling"))
            if not out:
                if a.get("state") != f"{graphadapters.STATE_DIR}/{a.id}":
                    raise jsonld.ExportError(f"--to {a.id}: state none: --out names the file to write")
                out = graphadapters.state_dir(a.id) / (_slug(project.name if project else "", label)
                                                       + EXTENSIONS[fmt])
        if args.ttl_hours is not None and (fmt != "lens" or args.ttl_hours < 0):
            raise jsonld.ExportError("--ttl-hours is 0 or more, and only with the lens format")
        if not (store / "schema.yaml").is_file():
            raise jsonld.ExportError(f"{label}: no graph store here (no schema.yaml)")
        if (getattr(args, "store", None) and not getattr(args, "project_obj", None)
                and not store.is_relative_to(root.resolve()) and not _owner(root, store)):
            raise jsonld.Refused(f"{label}: no registered project lists this store, so its class floor is unknown: "
                                 "name its project (--project P)")
        cfg = config.load(root)
        cls, why = jsonld.store_class(cfg, store, project.name if project else "")
        said = jsonld.refusal(cls, why, ceiling)
        if said:
            raise jsonld.Refused(f"{label}: {said}")
        for other, path in crossstore.holders(root, store):   # the ids an edge names leave too: their store's class
            ocls, owhy = jsonld.store_class(cfg, Path(path), other.split(":", 1)[0])
            said = jsonld.refusal(ocls, owhy, ceiling)
            if said:
                raise jsonld.Refused(f"{label}: its edges name nodes of {other}: {said}")
        try:
            g = load_store(store, foreign=crossstore.foreign_nodes(root, store))
        except ValidationError as exc:
            raise jsonld.ExportError(f"{label}: does not load: {'; '.join(exc.errors[:3])} (brain check says why)") \
                from None
        header = {"engine": __version__, "project": project.name if project else "", "store": label, "class": cls}
        if fmt == "lens":
            doc, left_out = lensgraph.document(g, store, select_terms=args.select, hops=args.hops, header=header,
                                               ttl_hours=args.ttl_hours)
        else:
            doc, left_out = jsonld.document(g, store, select_terms=args.select, hops=args.hops, header=header)
    except jsonld.Refused as exc:
        print(f"brain graph export: refused: {exc}", file=sys.stderr)
        return 2
    except jsonld.ExportError as exc:
        print(f"brain graph export: {exc}", file=sys.stderr)
        return 1
    mod = WRITERS[fmt]
    if left_out:
        where = "brain:edge_props_left_out" if fmt == "jsonld" else "meta.edge_props_left_out"
        print(f"brain graph export: {left_out} edge(s) carry props a {mod.FORMAT} v {mod.V} document leaves "
              f"out (no reification; {where})", file=sys.stderr)
    text = mod.dumps(doc)
    if out:
        out = Path(out).resolve()
        try:
            stateio.write_atomic(out, text)
        except OSError as exc:   # a full disk, a folder it cannot write: the file is left as it was
            print(f"brain graph export: {out} not written: {exc}", file=sys.stderr)
            return 1
        if fmt == "lens":
            n, e = doc["meta"]["node_count"], doc["meta"]["edge_count"]
        else:
            n, e = doc["@graph"][0]["brain:nodes"], doc["@graph"][0]["brain:edges"]
        print(f"graph export: {out} written ({n} node(s), {e} edge(s), {mod.FORMAT} v {mod.V})")
        return 0
    sys.stdout.write(text)
    return 0


def register(sub, ctx) -> None:
    gr = sub.add_parser("graph", help="a graph store through an adapter: export (JSON-LD), split (its "
                                                                "work nodes to their own files)").add_subparsers(
        dest="graph_cmd", required=True)
    ex = gr.add_parser("export", help="the store as one JSON-LD document (brain-graph-jsonld v 1, "
                                      "docs/graph-export.md)")
    ex.add_argument("--format", choices=list(WRITERS), default=None,
                    help="the document's format: jsonld (the default) or lens (a gateway's lens document)")
    ex.add_argument("--to", metavar="ADAPTER", default=None,
                    help="export through this declared export adapter (tiers.yaml adapters, config.json "
                         "knowledge.adapters): its format, its ceiling and its state folder")
    ex.add_argument("--ttl-hours", type=float, default=None, metavar="H",
                    help="lens: the store's declared refresh, meta.freshness.ttl_hours (default none)")
    ex.add_argument("--store", default=argparse.SUPPRESS,
                    help="the graph store (default: the project's first store; same as brain --store)")
    ex.add_argument("--select", action="append", metavar="TERM", nargs="+",
                    help="the nodes to export: an id, an alias or type:<Type>, comma separated or repeated "
                         "(default: every node of the store)")
    ex.add_argument("--hops", type=int, default=0, metavar="N",
                    help="with --select: the store's nodes up to N edges away too, either way (default 0)")
    ex.add_argument("--out", metavar="FILE", help="write the document there, whole (a temporary file then a rename); "
                                                  "default: stdout")
    ex.add_argument("--ceiling", choices=list(jsonld.CEILINGS), default=jsonld.DEFAULT_CEILING,
                    help="the highest class of a store this export lets out (default private; never above)")
    sp = gr.add_parser("split", help="the store's work nodes to their own files, nodes/<id>.yaml and edges/<id>.yaml "
                                     "(a plan, then --write)")
    sp.add_argument("--store", default=argparse.SUPPRESS,
                    help="the graph store (default: the project's first store; same as brain --store)")
    sp.add_argument("--write", action="store_true", help="write the files (default: the plan only)")
    sp.add_argument("--json", action="store_true", help="the plan as JSON")


def cmd_split(args, root: Path) -> int:
    from .. import graphsplit
    store = _store(args, root)
    label = _store_label(root, store)
    if not (store / "schema.yaml").is_file() or not (store / "nodes").is_dir():
        print(f"brain graph split: {label}: no graph store here (no schema.yaml or no nodes/)", file=sys.stderr)
        return 1
    try:
        plan = graphsplit.plan(store)
    except graphsplit.SplitError as exc:
        print(f"brain graph split: {label}: {exc}", file=sys.stderr)
        return 1
    if not args.json:
        moved = ", ".join(f"{f} {len(ids)}" for f, ids in plan.moved.items()) or "none"
        print(f"graph split: {label}: {plan.nodes} node(s) to their own files (from {moved}; {len(plan.resumed)} "
              f"already there), {plan.edges} edge(s) to their source's ({plan.edges_resumed} already there); "
              f"{len(plan.own)} own file(s), {len(plan.shared)} shared file(s) rewritten")
        for nid, why in plan.kept:
            print(f"  kept in its shared file: {nid}: {why}")
    written, code = False, 0
    if plan.writes and args.write:
        try:
            graphsplit.write(plan)
            written = True
        except OSError as exc:   # a full disk, a file it cannot replace: what is written is resumed by a new run
            print(f"brain graph split: {label}: stopped: {exc}; run it again to resume", file=sys.stderr)
            code = 1
    if args.json:
        _print_json({**plan.as_dict(), "store": label, "written": written})
    elif written:
        print("graph split: written; then brain sync and brain check")
    elif plan.writes and not args.write:
        print("plan only: --write writes it")
    return code


def run(args, root: Path) -> int:
    if args.graph_cmd == "split":
        return cmd_split(args, root)
    if args.select:
        args.select = [t for group in args.select for t in group]
    if args.hops < 0 or (args.hops and not args.select):
        print("brain graph export: --hops is 0 or more, and only with --select", file=sys.stderr)
        return 1
    return cmd_export(args, root)
