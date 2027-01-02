"""``brain workspace explain``: what a session of a project gets, each part with where it came from, at zero token
(brain.workspace, wi-brain-workspace-explain, spec-brain-workspaces 4.2)."""

from __future__ import annotations

import json
from pathlib import Path

from .. import graph, typologies, typology_packs, workspace
from ._common import _project

ORDER = 194   # its place in brain --help's list of commands (brain.commands), after brain graphs
USAGE_ORDER = 224   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain workspace explain [--project P] [--item I] [--agent A] [--machine M] [--refresh] [--json]   what a session
                 of the project gets, computed and never written (WS-1): its typologies (the item's props.typology
                 narrows the node's lifecycle.typologies, WS-2), stage (none declared reads as build), profile, the
                 active packs of source/packs.yaml and their rules, guards, procedures, MCP servers and gates, its
                 standards, its definition of done, its data class floor, folder, machine and agent, each with its
                 provenance; first cut: the node's own axes, no ancestors' merge (after 1.0); an undeclared project
                 resolves to today's session; cached in <BRAIN_HOME>/cache/workspace/<project>[--<item>].json by
                 its inputs' hash (--refresh rebuilds it); --json prints the workspace/v1 document
"""
DECLARE = {   # what each form does (brain.commands._declare)
    "workspace explain": {"kind": "read", "expose": "graph"},
}


def cmd_workspace(args, root: Path) -> int:
    project = _project(args, root)
    try:
        doc, source = workspace.cached(root, project, args.item, args.machine, args.agent, refresh=args.refresh)
    except (typologies.CatalogError, typology_packs.PackError) as exc:   # a broken install, said in one line
        exc = f"{exc} (reinstall the engine)"
        if args.json:
            print(json.dumps({"error": exc}, ensure_ascii=False))
        else:
            print(f"brain workspace explain: {exc}")
        return 2
    except (workspace.WorkspaceError, graph.GraphError) as exc:
        if args.json:
            print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        else:
            print(f"brain workspace explain: {exc}")
        return 2
    if args.json:
        print(json.dumps(doc, ensure_ascii=False, indent=1, sort_keys=True))
        return 0
    print("\n".join(workspace.explain_lines(doc)))
    print(f"({source}: {workspace.cache_file(doc.get('project') or '', args.item).as_posix()})")
    return 0


def register(sub, ctx) -> None:
    ws = sub.add_parser("workspace", help="what a session of a project gets, with each part's provenance "
                                          "(brain.workspace)")
    wsub = ws.add_subparsers(dest="ws_cmd", required=True)
    ex = wsub.add_parser("explain", help="the resolved workspace of a project (and an item), each part with where "
                                         "it came from")
    ex.add_argument("--item", help="the item the session works on: its props.typology narrows the node's (WS-2)")
    ex.add_argument("--agent", help=f"the agent it is for (default {workspace.DEFAULT_AGENT}; known: "
                                    f"{', '.join(workspace.AGENTS)}): picks the renderer, never the content")
    ex.add_argument("--machine", help="the machine it is for (default $BRAIN_MACHINE, else the host name)")
    ex.add_argument("--refresh", action="store_true", help="resolve again and rewrite the cache whatever its hash")
    ex.add_argument("--json", action="store_true", help="the workspace/v1 document (schemas/workspace.schema.json)")


run = cmd_workspace
