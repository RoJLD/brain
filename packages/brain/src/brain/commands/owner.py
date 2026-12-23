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
                 own projects; everywhere: an employer's too), the known fields left out named; then, at own and
                 personal only, the dossier's sections (notes/owner/dossier/ at the repo's root: --project for
                 another's) by state; --section: one section's lines, never a confidential one's; exit 1 on a file
                 that breaks its format, 2 on --section at everywhere
  brain owner check [--json]   the card and the dossier against their formats: an error (exit 1) on a schema, a
                 person members.yaml does not hold, an amount of money in a constraint, a class under its section's
                 floor, a confidential section tracked by git in clear, another file in the dossier's folder, a
                 secret; a warning on a priority older than 14 days or a source that changed since it was read
  brain owner sections [--json]   the dossier's 14 frozen section ids, each with its floor class and its Anthropos
                 extension, the card's fields with their class and reach, and the dossier's reach (docs/owner.md); no
                 personal data
"""


def register(sub, ctx) -> None:
    from .. import owner
    sp = sub.add_parser("owner", help=f"{ctx.who}'s card and dossier: show, check, sections (brain.owner)"
                        ).add_subparsers(dest="owner_cmd", required=True)
    s = sp.add_parser("show", help="the card as a session receives it, and the dossier's sections by state")
    s.add_argument("--reach", choices=owner.REACHES, default=owner.OWN,
                   help="where the session runs: everywhere (an employer's project included: the level and the way of "
                        "working, no dossier), own (the default), personal (the personal sphere: the keys this engine "
                        "does not know too)")
    s.add_argument("--section", metavar="ID", help="one section of the dossier, its lines when its class allows it; "
                                                   "refused at the reach everywhere")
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
    print(f"\nthe dossier's reach: {owner.DOSSIER_REACH}")
    return 0


def run(args, root: Path) -> int:
    if args.owner_cmd == "check":
        return _check(args, root)
    return _section(args, root) if args.section else _show(args, root)


def _show(args, root: Path) -> int:
    """The card at the reach asked, then the sections by state where the dossier is received. Exit 1 when a file
    breaks its format."""
    from .. import owner
    card = owner.read_card(root)
    entries = owner.read_dossier(root) if owner.reaches(owner.DOSSIER_REACH, args.reach) else None
    got, left = owner.received(card, args.reach)
    broken = [k for k in card.data if k in owner.FIELDS and k not in got and k not in left]   # received, but unread
    bad = _said(args.reach, card, *(e.doc for e in entries or []))
    if args.json:
        print(json.dumps({"reach": args.reach, "present": card.present, "card": got, "left_out": left,
                          "invalid": broken,
                          "dossier": None if entries is None else [_row(e) for e in entries]},
                         indent=2, ensure_ascii=False))
        return bad
    _print_card(card, got, left, args.reach)
    if broken:
        print(f"not shown, its value breaks the format: {', '.join(broken)}")
    _print_dossier(entries, args.reach)
    return bad


def _print_card(card, got: dict, left: list[str], reach: str) -> None:
    from .. import owner
    if not card.present:
        print(f"no card: {owner.CARD} is not in this brain (docs/owner.md)")
    elif not card.data:
        print(f"{owner.CARD}: not read, its error is on stderr")
    else:
        print(f"{owner.CARD}: {got.get('person', '?')}, updated {got.get('updated', '?')}, as a session at reach "
              f"{reach} receives it")
        for line in owner.render(got):
            print(f"  {line}")
        if left:
            print(f"left out at this reach: {', '.join(left)}")


def _print_dossier(entries, reach: str) -> None:
    """The sections by state; ``entries`` None: a reach that does not receive the dossier."""
    from .. import owner
    if entries is None:
        print(f"dossier: not received at reach {reach} (its reach: {owner.DOSSIER_REACH})")
        return
    if owner.unread(entries):
        print(f"{owner.DOSSIER}/: not read, its error is on stderr")
        return
    held = [e for e in entries if e.state != "empty"]
    print(f"dossier: {len(held)} of {len(entries)} section(s) hold something in {owner.DOSSIER}")
    for e in held:
        print(f"  {e.id}: {e.cls}, {e.state}" + (f", {len(e.lines)} line(s)" if e.lines else ""))


def _said(reach: str, *docs) -> int:
    """Each file's errors on stderr, as a session at ``reach`` may read them; 1 when there is one."""
    from .. import owner
    errors = list(dict.fromkeys(e for d in docs for e in owner.errors_at(d, reach)))   # an unread folder: one for all
    for e in errors:
        print(f"brain owner: {e}", file=sys.stderr)
    return 1 if errors else 0


def _row(e) -> dict:
    return {"id": e.id, "class": e.cls, "state": e.state, "home": e.home, "updated": e.updated, "lines": len(e.lines)}


def _section(args, root: Path) -> int:
    """--section: its state, and its lines when its class lets them be printed. Exit 2 at a reach that does not
    receive the dossier, before any file is read."""
    from .. import owner
    if not owner.reaches(owner.DOSSIER_REACH, args.reach):
        print(f"brain owner: no section at reach {args.reach}: the dossier's reach is {owner.DOSSIER_REACH}",
              file=sys.stderr)
        return 2
    entry = next((e for e in owner.read_dossier(root) if e.id == args.section), None)
    if entry is None:
        print(f"brain owner: no section {args.section!r}: one of {', '.join(owner.BY_ID)}", file=sys.stderr)
        return 2
    shown, rows = owner.printable(entry.cls), owner.content(entry, args.reach)
    bad = _said(args.reach, entry.doc)
    if args.json:
        print(json.dumps({**_row(entry), **({"content": rows} if shown else {})}, indent=2, ensure_ascii=False))
        return bad
    print(f"{entry.id}: {entry.cls}, {entry.state}")
    if not shown and entry.state != "empty":
        print(f"  its lines are not printed, a cloud model may read this output: open {entry.doc.file.name} yourself")
    for row in rows:
        print("  - " + " -> ".join(str(row[k]) for k in ("text", "ref") if row.get(k)))
    return bad


def _check(args, root: Path) -> int:
    from .. import faults, owner
    card, entries, strays = owner.check(root, faults.now().date())
    docs = [card, *(e.doc for e in entries)]
    errors = list(dict.fromkeys(e for d in docs for e in d.errors)) + strays   # an unread folder: one for all
    warnings = [w for d in docs for w in d.warnings]
    files = sum([card.present, *(e.doc.present or e.state == "sealed" for e in entries)])
    if args.json:
        print(json.dumps({"files": files, "errors": errors, "warnings": warnings}, indent=2, ensure_ascii=False))
        return int(bool(errors))
    for line in [f"error: {e}" for e in errors] + [f"warning: {w}" for w in warnings]:
        print(line)
    nothing = not (files or errors or "sealed" in {e.state for e in entries})
    print(f"brain owner check: {files} file(s), {len(errors)} error(s), {len(warnings)} warning(s)"
          + (f"; no {owner.CARD} nor {owner.DOSSIER}/ here (docs/owner.md)" if nothing else ""))
    return int(bool(errors))
