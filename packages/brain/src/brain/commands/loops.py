"""``brain loops``: the brain's loops as data, from its root's loops.yaml (brain.loops, docs/loops.md): the list, the
macro loops past two periods, ``--check`` (the rules, exit 1 on an error) and ``--write`` (notes/loops_graph.md).
"""

from __future__ import annotations

import json
from pathlib import Path

from ._common import _project

ORDER = 549   # its place in brain --help's list of commands (brain.commands): after modes (548)
USAGE_ORDER = 549   # its usage lines' place in brain --help's epilog, after modes'
USAGE = """\
  brain loops [--check | --write] [--json] [--force]   the brain's loops as data (the root's loops.yaml,
                        docs/loops.md): each loop's scale (micro, meso, macro, era, stage), trigger or period, owner,
                        budget, stop condition, what it may do (propose, or a gesture an ADR decided) and last run;
                        then the macro loops two periods past their last run (also an alert, source loop); --check:
                        the rules (a loop without a stop condition or a budget is an error, exit 1; brain check runs
                        them too); --write: notes/loops_graph.md (brain sync writes it too); --json: the loops, the
                        missed ones, the errors and warnings. It runs no loop: the loops stay code
"""
DECLARE = {   # what each form does (brain.commands._declare)
    "loops": {"kind": "read", "flags": {"--write": "write"}, "hide": ("--force",), "expose": "graph"},
}


def register(sub, ctx) -> None:
    lp = sub.add_parser("loops", help="the brain's loops as data (loops.yaml): list, --check the rules, --write "
                                      "notes/loops_graph.md (brain.loops)")
    mode = lp.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="the rules: a loop without a stop condition or a budget, "
                                                           "a trigger or a period, ... is an error (exit 1)")
    mode.add_argument("--write", action="store_true", help="write notes/loops_graph.md (brain sync writes it too)")
    lp.add_argument("--json", action="store_true", help="the loops, the missed macro loops, the errors and warnings")
    lp.add_argument("--force", action="store_true", help="--write: under config.json views.strict, write with an "
                                                         "engine older than the store's pin")


def run(args, root: Path) -> int:
    from .. import loops
    here = _project(args, root)
    rep = loops.read(root)
    late = loops.missed(rep.loops)
    if args.json:
        return _json(args, loops, rep, late)
    if not rep.present:
        print(f"no {loops.FILE} at {root}: no loop declared (docs/loops.md)")
        return 0
    for line in [f"error: {e}" for e in rep.errors] + [f"warning: {w}" for w in rep.warnings] + \
            [f"warning: {r['message']}" for r in late]:
        print(line)
    if args.write:
        return _write(args, root, here.shares_root_with or here.name) or (1 if rep.errors else 0)
    if args.check:
        print(f"{loops.FILE}: {len(rep.loops)} loop(s), {len(rep.errors)} error(s), {len(rep.warnings)} warning(s), "
              f"{len(late)} macro loop(s) past {loops.MISSED} periods")
    else:
        print("\n".join(_line(loops, lp) for lp in sorted(rep.loops, key=lambda x: _rank(loops, x))))
    return 1 if rep.errors else 0


def _write(args, root: Path, name: str) -> int:
    """--write: notes/loops_graph.md, unless the file is a newer brain's (its view is left as that brain wrote it, as
    brain sync and brain check leave it) or the engine is not the pin under views.strict; 1 when refused."""
    from .. import loops, skew
    if not loops.owned(root):
        print(f"brain loops --write: {loops.FILE} is written by a newer brain: {loops.VIEW} is left as it wrote it "
              "(brain update)")
        return 1
    if skew.refuse_view(root, "loops --write", args.force, f"the committed {loops.VIEW}"):
        return 1
    print(f"view: {loops.VIEW} {'written' if loops.write_view(root, name) else 'unchanged'}")
    return 0


def _json(args, loops, rep, late: list[dict]) -> int:
    """--json: the loops, the missed ones, the errors and warnings; 1 on an error, 2 with --write (one or the other)."""
    if args.write:
        print("brain loops: --json or --write, not both")
        return 2
    print(json.dumps(_keys({"file": loops.FILE, "present": rep.present, "loops": rep.loops, "missed": late,
                            "errors": rep.errors, "warnings": rep.warnings}), indent=2, ensure_ascii=False,
                     default=str))
    return 1 if rep.errors else 0


def _keys(v):
    """``v`` with every mapping's keys as text (YAML reads ``2026-01-01:`` as a date key, which JSON refuses)."""
    if isinstance(v, dict):
        return {str(k): _keys(x) for k, x in v.items()}
    return [_keys(x) for x in v] if isinstance(v, list) else v


def _rank(loops, lp: dict) -> tuple[int, str]:
    """A loop's place in the list: by scale, micro first, then by id."""
    scale = lp.get("scale")
    return (loops.SCALES.index(scale) if scale in loops.SCALES else len(loops.SCALES), str(lp.get("id")))


def _line(loops, lp: dict) -> str:
    return (f"{str(lp.get('scale') or '?'):<6} {str(lp.get('id') or '?'):<28} {loops._start(lp) or '-'}"
            f"  may {loops._may(lp) or '?'}  last run {loops._day(lp.get('last_run')) or '-'}")
