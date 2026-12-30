"""``brain machines``: the machines the projects the brain only reads declare, by a closed list of fields, from a copy
pinned at a commit (brain.machines; docs/machines.md). ``pin`` reads them from a local clone; nothing else is reached.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .. import config, machines

ORDER = 273   # its place in brain --help's list of commands (brain.commands): after sample
USAGE_ORDER = 259   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain machines [--json]   the machines the read projects declare (config.json inventory.providers: which project,
                 which file, which field means what), from the copies pinned on this machine, at zero token, reaching
                 no machine: each provider with its state and its commit, then per machine its names, family, roles,
                 model, hardware, system, lifecycle, zone, what is planned for it and what can be asked of it from
                 afar; a closed list: an address, a MAC, a serial number, a port, a token, an account or a path never
                 comes out; --json: the machines/v1 document (schemas/machines.schema.json, docs/machines.md);
                 exit 1 when config.json cannot be read (what it declares is then unknown)
  brain machines pin PROVIDER --from CLONE --ref REF   read that provider's file from a local clone of its project at
                 a commit (git show only) and keep the closed list of it in $BRAIN_HOME/inventory/PROVIDER.json
                 (atomic; nothing written on an error); says how many values it left out, never which, and
                 the mapped fields no machine declares
"""


def _pin(args, root: Path) -> int:
    copy, errors, notes = machines.pin(root, args.provider, Path(args.source).resolve(), args.ref)
    for e in errors:
        print(f"error: {e}", file=sys.stderr)
    for n in notes:
        print(f"note: {n}")
    if copy is None:
        return 1
    left = sum(copy["dropped"].values())
    print(f"$BRAIN_HOME/{machines.DIR}/{args.provider}.json: pinned at {copy['pinned']['ref'][:12]}, "
          f"{len(copy['nodes'])} machine(s)"
          + (f", {left} value(s) left out ({', '.join(f'{k} {n}' for k, n in copy['dropped'].items())})" if left else "")
          + "; brain machines reads it")
    return 0


def run(args, root: Path) -> int:
    if getattr(args, "machines_cmd", None) == "pin":
        return _pin(args, root)
    cfg = config.load(root)
    why = machines.unread(cfg)
    if why:   # never « no provider »: what is declared is not known
        print(f"brain machines: {why}", file=sys.stderr)
        return 1
    doc = machines.document(cfg.data)
    print(json.dumps(doc, ensure_ascii=False, indent=1) if args.json else "\n".join(machines.lines(doc)))
    return 0


def register(sub, ctx) -> None:
    ma = sub.add_parser("machines", help="the machines the read projects declare, by a closed list of fields, from "
                                         "copies pinned at a commit")
    ma.add_argument("--json", action="store_true", help="the machines/v1 document (docs/machines.md)")
    # its subcommand makes machines a parent: --project after it is declared here (brain.cli adds it to leaves)
    ma.add_argument("--project", default=argparse.SUPPRESS, help="a registered project (same as brain --project)")
    ms = ma.add_subparsers(dest="machines_cmd", required=False, metavar="{pin}")
    mp = ms.add_parser("pin", help="read a provider's file from a local clone at a commit (git show only) and keep the "
                                   "closed list of its machines (brain.machines)")
    mp.add_argument("provider", metavar="PROVIDER", help="an id of config.json inventory.providers")
    mp.add_argument("--from", dest="source", required=True, help="a local clone of its project")
    mp.add_argument("--ref", required=True, help="the commit or tag to read the file at")
