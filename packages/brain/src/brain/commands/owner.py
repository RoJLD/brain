"""``brain owner``: the owner's card and dossier (brain.owner, wi-brain-owner-format; docs/owner.md), read only: what a
session receives (``show``), the formats' check (``check``) and the frozen vocabulary (``sections``)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ORDER = 265   # its place in brain --help's list of commands (brain.commands)
PHASE = "both"   # sections before any root is resolved: the vocabulary is the engine's
USAGE_ORDER = 304   # its usage lines' place in brain --help's epilog
RUNS_VIA = {   # brain perf --usage: how a subcommand that may never run from the CLI is reached (brain.adoption)
    "owner show": "on demand: the owner or a session reads the card (docs/owner.md)",
    "owner check": "on demand: after an edit of the card or of a section (docs/owner.md)",
    "owner sections": "on demand: a program outside the engine reads it, a hub's facets (the contract owner-sections)",
}
USAGE = """\
  brain owner show [--reach everywhere|own|personal] [--section ID] [--json]   {owner}'s card (notes/owner/card.yaml
                 of the personal brain) as a session at that reach receives it (default own: a session of {owner}'s
                 own projects; everywhere: an employer's too), the fields left out named; then the dossier's sections
                 (notes/owner/dossier/ at the repo's root: --project for another's) by state; --section: one
                 section's lines, never a confidential one's
  brain owner check [--json]   the card and the dossier against their formats: an error (exit 1) on a schema, a
                 person members.yaml does not hold, an amount in a constraint, a class under its section's floor, a
                 confidential section tracked by git in clear, a secret; a warning on a priority older than 14 days or
                 a source that changed since it was read
  brain owner sections [--json]   the dossier's 14 frozen section ids, each with its floor class and its Anthropos
                 extension, and the card's fields with their class and reach (docs/owner.md); no personal data
"""


def register(sub, ctx) -> None:
    from .. import owner
    sp = sub.add_parser("owner", help=f"{ctx.who}'s card and dossier: show, check, sections (brain.owner)"
                        ).add_subparsers(dest="owner_cmd", required=True)
    s = sp.add_parser("show", help="the card as a session receives it, and the dossier's sections by state")
    s.add_argument("--reach", choices=owner.REACHES, default=owner.OWN,
                   help="where the session runs: everywhere (an employer's project included), own (the default), "
                        "personal (the personal sphere)")
    s.add_argument("--section", metavar="ID", help="one section of the dossier, its lines when its class allows it")
    s.add_argument("--json", action="store_true")
    c = sp.add_parser("check", help="the card and the dossier against their formats (exit 1 on an error)")
    c.add_argument("--json", action="store_true")
    v = sp.add_parser("sections", help="the frozen section ids, floors and reaches: the engine's vocabulary")
    v.add_argument("--json", action="store_true")


def early(args) -> int | None:
    """``sections``, which reads no brain; None for the rest."""
    if args.owner_cmd != "sections":
        return None
    from .. import owner
    if args.json:
        print(json.dumps(owner.vocabulary(), indent=2, ensure_ascii=False))
        return 0
    print(f"{'section':<14} {'floor':<13} {'Anthropos':<20} title")
    for s in owner.SECTIONS:
        print(f"{s.id:<14} {s.floor:<13} {s.anthropos or '-':<20} {s.title}")
    print(f"\n{'field':<14} {'class':<13} reach")
    for name, (cls, reach) in owner.FIELDS.items():
        print(f"{name:<14} {cls:<13} {reach}")
    return 0


def run(args, root: Path) -> int:
    if args.owner_cmd == "check":
        return _check(args, root)
    return _section(args, root) if args.section else _show(args, root)


def _show(args, root: Path) -> int:
    """The card at the reach asked, then the sections by state. Exit 1 when a file breaks its format."""
    from .. import owner
    card, entries = owner.read_card(root), owner.read_dossier(root)
    got, left = owner.received(card, args.reach)
    bad = _said(card, *(e.doc for e in entries))
    if args.json:
        print(json.dumps({"reach": args.reach, "present": card.present, "card": got, "left_out": left,
                          "dossier": [_row(e) for e in entries]}, indent=2, ensure_ascii=False))
        return bad
    if not card.present:
        print(f"no card: {owner.CARD} is not in this brain (docs/owner.md)")
    elif card.data:
        print(f"{owner.CARD}: {got.get('person', '?')}, updated {got.get('updated', '?')}, as a session at reach "
              f"{args.reach} receives it")
        for line in owner.render(got):
            print(f"  {line}")
        if left:
            print(f"left out at this reach: {', '.join(left)}")
    held = [e for e in entries if e.state != "empty"]
    print(f"dossier: {len(held)} of {len(entries)} section(s) hold something in {owner.DOSSIER}")
    for e in held:
        print(f"  {e.id}: {e.cls}, {e.state}" + (f", {len(e.lines)} line(s)" if e.lines else ""))
    return bad


def _said(*docs) -> int:
    """Each file's errors on stderr; 1 when there is one."""
    errors = [e for d in docs for e in d.errors]
    for e in errors:
        print(f"brain owner: {e}", file=sys.stderr)
    return 1 if errors else 0


def _row(e) -> dict:
    return {"id": e.id, "class": e.cls, "state": e.state, "home": e.doc.data.get("home", "local"),
            "updated": e.doc.data.get("updated"), "lines": len(e.lines)}


def _section(args, root: Path) -> int:
    """--section: its state, and its lines when its class lets them be printed."""
    from .. import owner
    entry = next((e for e in owner.read_dossier(root) if e.id == args.section), None)
    if entry is None:
        print(f"brain owner: no section {args.section!r}: one of {', '.join(owner.BY_ID)}", file=sys.stderr)
        return 2
    shown = owner.printable(entry.cls)
    bad = _said(entry.doc)
    if args.json:
        print(json.dumps({**_row(entry), **({"content": entry.lines} if shown else {})}, indent=2,
                         ensure_ascii=False))
        return bad
    print(f"{entry.id}: {entry.cls}, {entry.state}")
    if not shown and entry.state != "empty":
        print(f"  its lines are not printed, a cloud model may read this output: open {entry.doc.file.name} yourself")
    for row in entry.lines if shown else []:
        print("  - " + " -> ".join(str(row[k]) for k in ("text", "ref") if row.get(k)))
    return bad


def _check(args, root: Path) -> int:
    from .. import faults, owner
    card, entries = owner.check(root, faults.now().date())
    docs = [card, *(e.doc for e in entries)]
    errors, warnings = [e for d in docs for e in d.errors], [w for d in docs for w in d.warnings]
    files = sum(d.present for d in docs)
    if args.json:
        print(json.dumps({"files": files, "errors": errors, "warnings": warnings}, indent=2, ensure_ascii=False))
        return 1 if errors else 0
    for line in [f"error: {e}" for e in errors] + [f"warning: {w}" for w in warnings]:
        print(line)
    print(f"brain owner check: {files} file(s), {len(errors)} error(s), {len(warnings)} warning(s)"
          + ("" if files else f"; no {owner.CARD} nor {owner.DOSSIER}/ here (docs/owner.md)"))
    return 1 if errors else 0
