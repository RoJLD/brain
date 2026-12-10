"""``brain graph``: a graph store through an adapter (wi-brain-graph-adapters); ``export --format jsonld``, the first
slice (brain.jsonld, docs/graph-export.md); ``import ADAPTER``, an import adapter's records into a generated store
of its own (brain.mdrecords, docs/graph-import.md); ``split``, the store's work nodes to their own files
(brain.graphsplit, wi-brain-graph-file-per-item)."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from .. import __version__, config, jsonld, projects, stateio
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
  brain graph import ADAPTER [--from DIR] [--out DIR] [--dry-run] [--json]   an import adapter's records into a
                 generated store of its own (docs/graph-import.md): the adapter declared in config.json
                 knowledge.adapters (direction import, format md-records v 1: Markdown records with a YAML front
                 matter, their ids and typed links); the source is only read; the store, replaced whole at each run,
                 goes to $BRAIN_HOME/adapters/<id>/graph (state adapters/<id>) or --out; import.json says what was
                 read (the commit) and what was left out (no id, a duplicate id, a link to an absent record)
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


def cmd_export(args, root: Path) -> int:
    from research_graph.loader import ValidationError, load_store

    from .. import crossstore
    store = _store(args, root)
    project = _project(args, root)
    label = _store_label(root, store)
    try:
        if not (store / "schema.yaml").is_file():
            raise jsonld.ExportError(f"{label}: no graph store here (no schema.yaml)")
        if (getattr(args, "store", None) and not getattr(args, "project_obj", None)
                and not store.is_relative_to(root.resolve()) and not _owner(root, store)):
            raise jsonld.Refused(f"{label}: no registered project lists this store, so its class floor is unknown: "
                                 "name its project (--project P)")
        cfg = config.load(root)
        cls, why = jsonld.store_class(cfg, store, project.name if project else "")
        said = jsonld.refusal(cls, why, args.ceiling)
        if said:
            raise jsonld.Refused(f"{label}: {said}")
        for other, path in crossstore.holders(root, store):   # the ids an edge names leave too: their store's class
            ocls, owhy = jsonld.store_class(cfg, Path(path), other.split(":", 1)[0])
            said = jsonld.refusal(ocls, owhy, args.ceiling)
            if said:
                raise jsonld.Refused(f"{label}: its edges name nodes of {other}: {said}")
        try:
            g = load_store(store, foreign=crossstore.foreign_nodes(root, store))
        except ValidationError as exc:
            raise jsonld.ExportError(f"{label}: does not load: {'; '.join(exc.errors[:3])} (brain check says why)") \
                from None
        doc, left_out = jsonld.document(g, store, select_terms=args.select, hops=args.hops,
                                        header={"engine": __version__, "project": project.name if project else "",
                                                "store": label, "class": cls})
    except jsonld.Refused as exc:
        print(f"brain graph export: refused: {exc}", file=sys.stderr)
        return 2
    except jsonld.ExportError as exc:
        print(f"brain graph export: {exc}", file=sys.stderr)
        return 1
    if left_out:
        print(f"brain graph export: {left_out} edge(s) carry props a {jsonld.FORMAT} v {jsonld.V} document leaves "
              f"out (no reification; brain:edge_props_left_out)", file=sys.stderr)
    text = jsonld.dumps(doc)
    if args.out:
        out = Path(args.out).resolve()
        try:
            stateio.write_atomic(out, text)
        except OSError as exc:   # a full disk, a folder it cannot write: the file is left as it was
            print(f"brain graph export: {out} not written: {exc}", file=sys.stderr)
            return 1
        head = doc["@graph"][0]
        print(f"graph export: {out} written ({head['brain:nodes']} node(s), {head['brain:edges']} edge(s), "
              f"{jsonld.FORMAT} v {jsonld.V})")
        return 0
    sys.stdout.write(text)
    return 0


def register(sub, ctx) -> None:
    gr = sub.add_parser("graph", help="a graph store through an adapter: export (JSON-LD), import (records "
                                      "into a generated store), split (its work nodes to their own files)"
                        ).add_subparsers(
        dest="graph_cmd", required=True)
    ex = gr.add_parser("export", help="the store as one JSON-LD document (brain-graph-jsonld v 1, "
                                      "docs/graph-export.md)")
    ex.add_argument("--format", choices=["jsonld"], default="jsonld", help="the document's format (jsonld, the one "
                                                                          "this release writes)")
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
    im = gr.add_parser("import", help="an import adapter's records into a generated store of its own "
                                      "(docs/graph-import.md)")
    im.add_argument("adapter", metavar="ADAPTER", help="the import adapter's id (config.json knowledge.adapters)")
    im.add_argument("--from", dest="source", metavar="DIR",
                    help="the records' root (default: the declaration's select.from, relative to the brain's root)")
    im.add_argument("--out", metavar="DIR", help="the store to write (default: $BRAIN_HOME/adapters/<id>/graph when "
                                                 "its state is adapters/<id>)")
    im.add_argument("--dry-run", action="store_true", help="read and report; write nothing")
    im.add_argument("--json", action="store_true", help="the report as JSON")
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


IMPORTERS = {"md-records": "mdrecords"}   # an import format's id -> the module of brain that reads it


def _import_adapter(root: Path, aid: str):
    """The declaration ``aid`` and its importer module, or graphadapters/mdrecords' refusal (RecordsError)."""
    import importlib

    from .. import graphadapters, mdrecords
    reg, _ = graphadapters.declared(root)
    a = reg.get(aid)
    if a is None:
        raise mdrecords.RecordsError(f"no graph adapter {aid!r} declared (tiers.yaml adapters, config.json "
                                     "knowledge.adapters; brain health adapters lists them)")
    refused = graphadapters.shape(aid, a.data, aid)
    if refused:
        raise mdrecords.RecordsError(f"{aid}: its declaration is refused: {refused[0].split(': ', 1)[-1]} "
                                     "(brain check)")
    if a.get("direction") != "import":
        raise mdrecords.RecordsError(f"{aid}: direction {a.get('direction')}, not import")
    if a.status == "planned":
        raise mdrecords.RecordsError(f"{aid}: planned ({a.get('item') or 'no item'}), not built")
    fmt = a.get("format") or {}
    name = IMPORTERS.get(fmt.get("id"))
    mod = importlib.import_module(f"brain.{name}") if name else None
    if mod is None or fmt.get("v") != mod.V:
        known = ", ".join(f"{k} v {importlib.import_module(f'brain.{n}').V}" for k, n in IMPORTERS.items())
        raise mdrecords.RecordsError(f"{aid}: format {fmt.get('id')} v {fmt.get('v')}: this engine imports {known}")
    return a, mod


def _import_out(args, a) -> Path:
    from .. import graphadapters, mdrecords
    if args.out:
        return Path(args.out).resolve()
    if a.get("state") == f"{graphadapters.STATE_DIR}/{a.id}":
        return graphadapters.state_dir(a.id) / "graph"
    raise mdrecords.RecordsError(f"{a.id}: state none: --out names the store to write")


def _import_lines(aid: str, res, out: Path | None, written: bool) -> list[str]:
    c = res.counts()
    at = (f" @ {res.commit[:12]}" + (" (uncommitted changes)" if res.dirty else "")) if res.commit else ""
    to = (f" -> {out.as_posix()}" + ("" if written else " (dry run, nothing written)")) if out else ""
    lines = [f"graph import {aid}: {c['records']} record(s), {c['edges']} edge(s) from {res.root.as_posix()}{at}{to}"]
    left = [(c["no_id"], "file(s) without a front-matter id"), (c["unreadable"], "front matter(s) that do not parse"),
            (c["duplicates"], "duplicate id(s), the first file kept"),
            (c["dropped_links"], "link(s) to an id no record has"), (c["unresolved"], "resolve(s) with several records"),
            (c["collapsed"], "second key(s) between two records (one edge per pair)"),
            (c["missing_dirs"], "declared folder(s) missing")]
    said = [f"{n} {what}" for n, what in left if n]
    if said:
        lines.append(f"  left out: {'; '.join(said)} (import.json, or --json, lists them)")
    return lines


def cmd_import(args, root: Path) -> int:
    from .. import mdrecords
    try:
        a, mod = _import_adapter(root, args.adapter)
        sel = mod.select(a.get("select"), root, args.source)
        out = _import_out(args, a) if args.out or not args.dry_run else None
        if out is not None:
            mod.guard(out, sel.root)
        res = mod.read(sel)
        if not res.files:
            raise mod.RecordsError(f"no record under {sel.root.as_posix()} ({', '.join(sel.dirs)})")
        written = False
        if not args.dry_run:
            mod.write(res, out, {"adapter": a.id, "engine": __version__,
                                 "imported_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
            written = True
    except mdrecords.RecordsError as exc:
        print(f"brain graph import: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:   # a full disk, a folder it cannot replace: the previous store stays (mdrecords.write)
        print(f"brain graph import: not written: {exc}", file=sys.stderr)
        return 1
    if args.json:
        _print_json({**res.as_dict(), "adapter": a.id, "out": str(out) if out else None, "written": written})
    else:
        print("\n".join(_import_lines(a.id, res, out, written)))
    return 0


def run(args, root: Path) -> int:
    if args.graph_cmd == "split":
        return cmd_split(args, root)
    if args.graph_cmd == "import":
        return cmd_import(args, root)
    if args.select:
        args.select = [t for group in args.select for t in group]
    if args.hops < 0 or (args.hops and not args.select):
        print("brain graph export: --hops is 0 or more, and only with --select", file=sys.stderr)
        return 1
    return cmd_export(args, root)
