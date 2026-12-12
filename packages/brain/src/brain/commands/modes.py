"""``brain modes``: the run modes and their standing authorizations, config.json ``run_modes`` (brain.runmodes,
wi-brain-run-modes-settings). Machine-wide: no root."""

from __future__ import annotations

import json
import sys

ORDER = 548   # its place in brain --help's list of commands (brain.commands): after night
PHASE = "early"   # its handlers: early only, before any root is resolved (brain.commands)
USAGE_ORDER = 548   # its usage lines' place in brain --help's epilog, after night's
USAGE = """\
  brain modes show [MODE] [--json]   the run modes (auto, night, objective) of config.json run_modes, the one in force
                 marked (run_modes.current, default auto): each one's session cap (never above usage.guard.sessions),
                 quota stop (default 85 %), hand-over threshold (default 80 % of the context budget) and the merges
                 made without {owner}'s per-PR word, repo by repo with their conditions; each value says where it
                 comes from (the key, or default); read only, nothing granted here
"""


def early(args) -> int:
    """Exit 2 on a mode this engine does not know or a config.json it cannot read."""
    from .. import config, runmodes
    cfg = config.load()
    if cfg.error and cfg.file:
        print(f"brain modes show: {cfg.error}", file=sys.stderr)
        return 2
    try:
        ms = [runmodes.mode(cfg, args.mode)] if args.mode else runmodes.modes(cfg)
    except ValueError as exc:
        print(f"brain modes show: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"current": runmodes.current(cfg), "modes": ms}, indent=2, ensure_ascii=False))
        return 0
    print("\n".join(runmodes.render(ms)))
    for m in ms:
        unknown = runmodes.unknown_conditions(m)
        if unknown:
            print(f"note: {m['name']}: condition(s) not known to this engine: {', '.join(unknown)}")
    return 0


def register(sub, ctx) -> None:
    sp = sub.add_parser("modes", help="the run modes (auto, night, objective) and their standing authorizations "
                                      "(config.json run_modes)").add_subparsers(dest="modes_cmd", required=True)
    s = sp.add_parser("show", help="each mode's session cap, quota stop, hand-over threshold and merges")
    s.add_argument("mode", nargs="?", help="one mode: auto, night or objective (default every one)")
    s.add_argument("--json", action="store_true")
