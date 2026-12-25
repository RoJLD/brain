"""``brain graph``: a graph store through an adapter (wi-brain-graph-adapters); ``export --format jsonld``, the first
slice (brain.jsonld, docs/graph-export.md), ``--format lens`` a gateway's lens document (brain.lensgraph), ``--to
ADAPTER`` through a declared export adapter; ``import ADAPTER``, an import adapter's records into a generated store
of its own (brain.mdrecords, docs/graph-import.md); ``split``, the store's work nodes to their own files
(brain.graphsplit, wi-brain-graph-file-per-item)."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from .. import __version__, config, jsonld, lensgraph, projects, stateio
from ._common import _personal_refused, _print_json, _project, _store, _store_label

ORDER = 195   # its place in brain --help's list of commands (brain.commands), after brain graphs and workspace
USAGE_ORDER = 225   # its usage lines' place in brain --help's epilog, after brain graphs and workspace
USAGE = """\
  brain graph export --format jsonld [--store S] [--select TERM...] [--hops N] [--out FILE] [--ceiling public|private]
                 the store as one JSON-LD document (brain-graph-jsonld v 1, docs/graph-export.md), the standard
                 library only: its own context (brain: and node:, local, never a public address; schema.org, SKOS,
                 PROV-O), each node once with its @type, fields and props, each edge a property of its source pointing
                 at an @id (an edge's props left out, counted); --select ids, aliases or type:T (comma separated or
                 repeated) and the nodes --hops edges away; --out writes the file whole (else stdout). A store above
                 the ceiling (private by default; never confidential, sealed or secret) is refused (exit 2), and one of
                 the personal sphere too, unless --personal in the owner's own terminal
  brain graph export --format lens | --to ADAPTER [--ttl-hours H] [...]   --format lens: the store as one lens
                 document (brain-graph-lens v 1, docs/graph-export.md): {lens, nodes, relationships, meta}, the shape a
                 graph gateway serves (GitNexus' web view reads it), meta.freshness the store's declared age (its last
                 commit, the export's time, --ttl-hours); --to ADAPTER: through a declared export adapter (tiers.yaml
                 adapters, config.json knowledge.adapters): its format, its ceiling, and its state folder for the file
                 ($BRAIN_HOME/adapters/<id>/<store>.<ext> when its state is adapters/<id>, else --out)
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
    """The store's file name under an adapter's state folder: ``<project>--<label>`` made a name, then a short hash of
    the label when that changed it, so two labels never share a file (``notes/graph`` and ``notes_graph``)."""
    import hashlib
    import re
    text = f"{project}--{label}" if project and not label.startswith(f"{project}:") else label
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("._-") or "store"
    return name if name == text else f"{name}.{hashlib.sha256(text.encode('utf-8')).hexdigest()[:8]}"


def _refusal(cls: str, why: str, ceiling: str, args) -> str:
    """jsonld.refusal, its hint naming the adapter when --to's class_ceiling, not --ceiling, set the ceiling."""
    said = jsonld.refusal(cls, why, ceiling)
    if said and args.to and ceiling != args.ceiling:
        said = said.split(" (--ceiling", 1)[0] + f" (adapter {args.to}'s class_ceiling sets it)"
    return said


def _target(args, root: Path, project: str, label: str) -> tuple[str, str | Path | None, str]:
    """(the format, the file to write or None for stdout, the ceiling) the command line asks, through ``--to``'s
    declaration when it names one; jsonld.ExportError when they cannot be followed."""
    from .. import graphadapters
    fmt, out, ceiling = args.format or "jsonld", args.out, args.ceiling
    if args.to:
        a, fmt = _export_adapter(root, args.to)
        if args.format and args.format != fmt:
            raise jsonld.ExportError(f"--to {args.to} writes {fmt}, not --format {args.format}")
        ceiling = _stricter(args.ceiling, a.get("class_ceiling"))
        if not out and a.get("state") != f"{graphadapters.STATE_DIR}/{a.id}":
            raise jsonld.ExportError(f"--to {a.id}: state none: --out names the file to write")
        out = out or graphadapters.state_dir(a.id) / (_slug(project, label) + EXTENSIONS[fmt])
    if args.ttl_hours is not None and (fmt != "lens" or not 0 <= args.ttl_hours < float("inf")):
        raise jsonld.ExportError("--ttl-hours is a finite number, 0 or more, and only with the lens format")
    return fmt, out, ceiling


def _write(fmt: str, doc: dict, out) -> int:
    """The document to ``out`` whole (a temporary file then a rename), or to stdout when ``out`` is None."""
    mod = WRITERS[fmt]
    text = mod.dumps(doc)
    if not out:
        sys.stdout.write(text)
        return 0
    out = Path(out).resolve()
    try:
        stateio.write_atomic(out, text)
    except OSError as exc:   # a full disk, a folder it cannot write: the file is left as it was
        print(f"brain graph export: {out} not written: {exc}", file=sys.stderr)
        return 1
    n, e = ((doc["meta"]["node_count"], doc["meta"]["edge_count"]) if fmt == "lens"
            else (doc["@graph"][0]["brain:nodes"], doc["@graph"][0]["brain:edges"]))
    print(f"graph export: {out} written ({n} node(s), {e} edge(s), {mod.FORMAT} v {mod.V})")
    return 0


def _outside_sphere(args, root: Path, store: Path, project: str) -> set[str]:
    """The personal sphere's node ids a written graph leaves out (FE-3, as brain serve); :class:`jsonld.Refused` when
    the store itself is of that sphere. Nothing with --personal. A registry that cannot be read refuses (fail
    closed)."""
    from .. import scopes
    if args.personal:
        return set()
    try:
        reg = projects.load(root)
        sphere = scopes.personal_sphere(root, reg)
        tree = scopes.load(root) if sphere.stores else None
        # the main checkout's copies and the worktree's (brain.projects.seen_from, which the foreign nodes are read
        # from): an id only the tip holds is left out too (fail closed)
        ids = (scopes.personal_ids(reg, tree) | scopes.personal_ids(projects.seen_from(root, store), tree)
               if tree is not None else set())
    except Exception as exc:   # noqa: BLE001 - whatever stops the rule from being read stops the export
        raise jsonld.Refused(f"the personal sphere cannot be read ({exc}): the store is not exported") from None
    if project in sphere.names or sphere.holds(store):
        raise jsonld.Refused("a store of the personal sphere is not written out (--personal writes it, in the owner's "
                             "own terminal)")
    return ids


def _without_ids(g, ids: set[str]) -> int:
    """``g`` without the other stores' nodes of ``ids``, their edges and the props that name one; how many nodes."""
    from research_graph.model import store_of

    from .. import scopes
    gone = [n for n in g if n in ids and store_of(g, n)] if ids else []
    g.remove_nodes_from(gone)
    for n in g if ids else ():
        g.nodes[n]["props"] = scopes.scrub(g.nodes[n].get("props"), ids)
    return len(gone)


def cmd_export(args, root: Path) -> int:
    from research_graph.loader import ValidationError, load_store

    from .. import crossstore
    if args.personal and _personal_refused("brain graph export --personal"):
        return 2
    store = _store(args, root)
    project = _project(args, root)
    label = _store_label(root, store)
    try:
        fmt, out, ceiling = _target(args, root, project.name if project else "", label)
        if not (store / "schema.yaml").is_file():
            raise jsonld.ExportError(f"{label}: no graph store here (no schema.yaml)")
        if (getattr(args, "store", None) and not getattr(args, "project_obj", None)
                and not store.is_relative_to(root.resolve()) and not _owner(root, store)):
            raise jsonld.Refused(f"{label}: no registered project lists this store, so its class floor is unknown: "
                                 "name its project (--project P)")
        private = _outside_sphere(args, root, store, project.name if project else "")
        cfg = config.load(root)
        cls, why = jsonld.store_class(cfg, store, project.name if project else "")
        said = _refusal(cls, why, ceiling, args)
        if said:
            raise jsonld.Refused(f"{label}: {said}")
        for other, path in crossstore.holders(root, store):   # the ids an edge names leave too: their store's class
            ocls, owhy = jsonld.store_class(cfg, Path(path), other.split(":", 1)[0])
            said = _refusal(ocls, owhy, ceiling, args)
            if said:
                raise jsonld.Refused(f"{label}: its edges name nodes of {other}: {said}")
        try:
            # strict, unlike a read (brain.reads): a document has no key to say an edge was left out of it
            g = load_store(store, foreign=crossstore.foreign_nodes(root, store))
        except ValidationError as exc:
            raise jsonld.ExportError(f"{label}: does not load: {'; '.join(exc.errors[:3])} (brain check says why)") \
                from None
        masked = _without_ids(g, private)
        if masked:
            print(f"brain graph export: {masked} node(s) of the personal sphere left out, with their edges",
                  file=sys.stderr)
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
    if left_out:
        mod = WRITERS[fmt]
        where = "brain:edge_props_left_out" if fmt == "jsonld" else "meta.edge_props_left_out"
        print(f"brain graph export: {left_out} edge(s) carry props a {mod.FORMAT} v {mod.V} document leaves "
              f"out (no reification; {where})", file=sys.stderr)
    return _write(fmt, doc, out)


def register(sub, ctx) -> None:
    gr = sub.add_parser("graph", help="a graph store through an adapter: export (JSON-LD), import (records "
                                      "into a generated store), split (its work nodes to their own files)"
                        ).add_subparsers(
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
    ex.add_argument("--personal", action="store_true",
                    help="write a store of the personal sphere, and the nodes of it the edges name (the owner's own "
                         "terminal; refused in an agent's session)")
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
