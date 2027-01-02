"""``brain graphs``: every graph layer and external graph of a project, or of every project, in one list, assembled at
zero token from what the stores, the registry and the code index's records already hold (brain.graphs;
docs/graphs.md); ``--atlas`` says what each graph is (brain.atlas); ``brain graphs search`` searches inside them
(brain.graphsearch), by words or, with ``--meaning``, by what a question asks (brain.meaning, which ``brain graphs
meaning`` sets up); ``brain graphs pin`` pins a read project's graph and lens registries (brain.atlaspin)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .. import atlas, atlaspin, graphs, graphsearch, projectids, scopes
from ._common import _personal_refused, _scope, _whole

ORDER = 193   # its place in brain --help's list of commands (brain.commands), after brain projects
USAGE_ORDER = 223   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain graphs [--project P | --all [--personal]] [--json]   every graph of the project (--all: of every project,
                 then those the brain only reads; the personal sphere's left out, as brain serve does, unless --personal
                 in the owner's own terminal) in one list, at zero token, writing nothing (docs/graphs.md): each store's layers
                 grouped by speciality (development, decisions, operations, research, knowledge; a word outside
                 them as written, then the layers that say none), each with its version, written or generated,
                 node and edge counts, the last commit of their files, query and impact entries, what reads them,
                 and the catalogue's layers it lacks, grouped the same way; its overlays; its code index
                 per backend against the branch head (records and git only); its docgraph documents; the source
                 files beside them (decision logs, journals, records, stacks, schedules, memory, rules and
                 procedures, config.json); --json: stable keys, v 1
  brain graphs --atlas [--project P | --all] [--json]   the graph atlas (docs/graphs.md, « The atlas »): one entry per
                 graph, id graph:<project>/<local>, with its typology, role, specialities, backend, freshness and its
                 reason, writer and readers; a store's layers and, per edge type, its measured shape (chain, forest,
                 dag, general; bipartite; depth) and its components; the relations between graphs (joins); --json:
                 the v 1 document plus the additive keys atlas (1), relations and each project's graphs
  brain graphs search WORDS [--layer L] [--project P | --all] [--confidential] [--limit N] [--json]   every word
                 (a prefix each) in the nodes of every graph layer of the scope's stores: their ids, types, titles
                 and props' text, ranked by bm25 (SQLite FTS5; a plain scan where the interpreter's SQLite lacks it,
                 said once); one local index under <BRAIN_HOME>/cache/graphs-search, a store's rows rebuilt only
                 when its files changed; a sealed store never indexed, a confidential one searched only with
                 --confidential; the hits grouped by layer, each with the command that opens it; --layer L: one
                 layer (- for the nodes no layer holds); --json: stable keys, v 1 (docs/graphs.md, « Searching
                 the graphs »)
  brain graphs search --meaning QUESTION... [--layer L] [--project P | --all] [--confidential] [--limit N] [--json]   « do we
                 already have something that does X? », a sentence in French or English: the features, specs, ADRs and
                 DDRs nearest to it, 5 of each kind (--limit), by their words and by a small multilingual model run
                 on this machine, the two fused; the words alone, said so, until brain graphs meaning has set it up
  brain graphs meaning [--apply] [--project P | --all]   what the search by meaning needs on this machine: the extra
                 meaning, the pinned model, the passages encoded; --apply fetches the model (the only thing
                 that uses the network, each file checked against its sha256) and encodes what is missing
  brain graphs pin PROJECT --from CLONE --ref REF [--graphs PATH] [--lenses PATH]   an access: read project's graph
                 registry (a graphs list) and lens registry (a lenses list) read from a local clone at a commit with
                 git show only, their shape checked, pinned to $BRAIN_HOME/atlas/PROJECT.json (atomic; nothing
                 written on an error); brain graphs --atlas --all reads them as the project's entries, kinds
                 registry and lens, with the relations projects and derives (docs/graphs.md, « A read project's
                 registries »)
"""


def _without(args, root: Path) -> scopes.Sphere:
    """What a read of every project leaves out: the personal sphere (the rule of brain serve, FE-3) unless --personal;
    nothing for one project, which the caller named or stands in."""
    if not getattr(args, "all", False) or args.personal:
        return scopes.NO_SPHERE
    return scopes.personal_sphere(root)


def cmd_graphs(args, root: Path) -> int:
    if args.personal and _personal_refused("brain graphs --personal"):
        return 2
    if getattr(args, "graphs_cmd", None) == "search":
        return cmd_search(args, root)
    if getattr(args, "graphs_cmd", None) == "meaning":
        return cmd_meaning(args, root)
    if getattr(args, "graphs_cmd", None) == "pin":
        return cmd_pin(args, root)
    scope = _scope(args, root)
    without = _without(args, root)
    if without.names:
        print(f"brain graphs: {len(without.names)} project(s) of the personal sphere left out: "
              f"{', '.join(sorted(without.names))} (--personal lists them, in the owner's own terminal)", file=sys.stderr)
    if getattr(args, "atlas", False):
        reg = atlas.build(root, scope, bool(args.all), without)
        text = atlas.lines
    else:
        reg = graphs.registry(root, scope, bool(args.all), without=without)
        text = graphs.lines
    if args.json:
        print(json.dumps(reg, ensure_ascii=False, indent=1, sort_keys=True))
        return 0
    print("\n".join(text(reg)))
    return 0


def cmd_pin(args, root: Path) -> int:
    """``brain graphs pin``: the read project's registries pinned at a commit (brain.atlaspin); exit 1 on a refusal."""
    if getattr(args, "atlas", False):
        raise SystemExit("brain graphs pin: --atlas lists the graphs; a pin takes no --atlas")
    project = projectids.canonical(args.project_name, root, what="brain graphs pin")
    before, _ = atlaspin.load(project)
    out, errors = atlaspin.pin(root, project, Path(args.source).resolve(), args.ref, args.graphs, args.lenses)
    for e in errors:
        print(f"error: {e}", file=sys.stderr)
    if out is None:
        return 1
    for which, given in (("graphs", args.graphs), ("lenses", args.lenses)):
        if not given and (before or {}).get(which):   # a pin replaces the whole copy: say what it dropped
            print(f"note: the {which} registry pinned before is dropped (give --{which} to keep it)")
    doc, _ = atlaspin.load(project)
    found, _ = atlaspin.entries(project)
    kinds = {k: sum(1 for g in found if g["kind"] == k) for k in atlaspin.KINDS}
    print(f"$BRAIN_HOME/{atlaspin.DIR}/{out.name}: pinned at {doc['pinned']['ref'][:12]}, {kinds['registry']} "
          f"graph(s), {kinds['lens']} lens(es); brain graphs --atlas --all reads them")
    return 0


def cmd_search(args, root: Path) -> int:
    """``brain graphs search``: the hits as text grouped by layer, or the v 1 document (brain.graphsearch)."""
    if getattr(args, "atlas", False):
        raise SystemExit("brain graphs search: --atlas lists the graphs; a search takes no --atlas")
    scope = _scope(args, root)
    if args.meaning:
        from .. import meaning as engine  # brain.meaning: loaded for this search only
    else:
        engine = graphsearch
    try:
        doc = engine.search(root, scope, " ".join(args.words), every=bool(getattr(args, "all", False)),
                            layer=args.layer, confidential=args.confidential, limit=args.limit or engine.LIMIT,
                            without=_without(args, root))
    except graphsearch.SearchError as exc:
        raise SystemExit(str(exc)) from None
    if doc["notice"]:   # once per call, whatever the output
        print(f"brain graphs search: {doc['notice']}", file=sys.stderr)
    if getattr(args, "json", False):
        print(json.dumps(doc, ensure_ascii=False, indent=1, sort_keys=True))
        return 0
    print("\n".join(graphsearch.lines(doc)))
    return 0


def cmd_meaning(args, root: Path) -> int:
    """``brain graphs meaning``: the search by meaning set up on this machine, a plan then ``--apply`` (brain.meaning)."""
    if getattr(args, "atlas", False) or getattr(args, "json", False):
        raise SystemExit("brain graphs meaning: it takes --apply, --project or --all, no --atlas and no --json")
    from .. import meaning
    try:
        return meaning.setup(root, _scope(args, root), apply=args.apply, without=_without(args, root))
    except graphsearch.SearchError as exc:
        raise SystemExit(str(exc)) from None


def register(sub, ctx) -> None:
    gr = sub.add_parser("graphs", help="every graph layer and external graph of the project (or --all) in one list, "
                                       "at zero token")
    gr.add_argument("--all", action="store_true", help="every registered project, then the projects the brain only "
                                                       "reads")
    gr.add_argument("--atlas", action="store_true", help="the graph atlas: what each graph is, its freshness, the "
                                                         "shape of its edge types and the relations between graphs")
    gr.add_argument("--json", action="store_true", help="stable keys (v 1; with --atlas, plus atlas 1; "
                                                        "docs/graphs.md)")
    gr.add_argument("--personal", action="store_true", help="with --all: the projects of the personal sphere too (the "
                                                            "owner's own terminal; refused in an agent's session)")
    # its search subcommand makes graphs a parent: --project after it is declared here (brain.cli adds it to leaves)
    gr.add_argument("--project", default=argparse.SUPPRESS, help="a registered project (same as brain --project)")
    gsub = gr.add_subparsers(dest="graphs_cmd", required=False, metavar="{search,meaning,pin}")
    gs = gsub.add_parser(
        "search", help="search inside every graph layer of the scope's stores: node ids, types, titles and props' "
                       "text, ranked by bm25 (one local SQLite FTS5 index, rebuilt when a store changes)")
    gs.add_argument("words", nargs="+", help="the words (each a prefix; every one must match), or with --meaning a "
                                             "question")
    gs.add_argument("--meaning", action="store_true", help="the features, specs, ADRs and DDRs nearest to a question "
                                                           "asked as a sentence (docs/graphs.md)")
    gs.add_argument("--layer", help="one layer only (- for the nodes no layer holds)")
    gs.add_argument("--confidential", action="store_true", help="search the confidential stores too (indexed on "
                                                                "this machine, left out by default)")
    gs.add_argument("--limit", type=_whole, default=None,
                    help=f"the most hits (default {graphsearch.LIMIT}; with --meaning, of each kind, default 5)")
    # SUPPRESS: given before the subcommand (brain graphs --json search x), the parent's value stays
    gs.add_argument("--all", action="store_true", default=argparse.SUPPRESS, help="every registered project's stores")
    gs.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="stable keys (v 1; docs/graphs.md)")
    gs.add_argument("--personal", action="store_true", default=argparse.SUPPRESS,
                    help="with --all: the personal sphere's stores too (the owner's own terminal)")
    gm = gsub.add_parser("meaning", help="what the search by meaning needs on this machine (the extra, the model, the "
                                         "passages encoded): a plan, then --apply")
    gm.add_argument("--apply", action="store_true", help="fetch the pinned model and encode what is missing")
    gm.add_argument("--all", action="store_true", default=argparse.SUPPRESS, help="every registered project's stores")
    gm.add_argument("--personal", action="store_true", default=argparse.SUPPRESS,
                    help="with --all: the personal sphere's stores too (the owner's own terminal)")
    gp = gsub.add_parser("pin", help="pin an access: read project's graph and lens registries from a local clone at a "
                                     "commit (git show only) to $BRAIN_HOME/atlas/<project>.json (brain.atlaspin)")
    gp.add_argument("project_name", metavar="PROJECT", help="an access: read project of the registry")
    gp.add_argument("--from", dest="source", required=True, help="a local clone of it (read with git show only)")
    gp.add_argument("--ref", required=True, help="the commit or tag to read the registries at")
    gp.add_argument("--graphs", default="", help="the graph registry's path in that repository (a graphs list)")
    gp.add_argument("--lenses", default="", help="the lens registry's path in that repository (a lenses list)")


run = cmd_graphs
