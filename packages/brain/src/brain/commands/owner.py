"""``brain owner``: the owner's card and dossier (brain.owner, wi-brain-owner-format; docs/owner.md): what a session
receives (``show``), the formats' check (``check``), the frozen vocabulary (``sections``), and three commands that write
(wi-brain-owner-commands): ``set`` a field of the card and ``pushback``, the owner's gestures, each refused in an
agent's session (brain.gestures), and ``propose``, a decision asked in the owner's queue: what a session may do."""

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
    "owner set": "on demand: the owner changes a field of the card or confirms the priority, in their own terminal",
    "owner pushback": "on demand: the owner's switch, in their own terminal, for the machine it is run on",
    "owner propose": "on demand: a session asks the owner for a change of the card or of a section (docs/owner.md)",
}
USAGE = """\
  brain owner show [--reach everywhere|own|personal] [--section ID] [--json]   {owner}'s card (notes/owner/card.yaml
                 of the personal brain) as a session at that reach receives it (default own: a session of {owner}'s
                 own projects; everywhere: an employer's too), the known fields left out named; then, at own and
                 personal, the push-back's state on this machine and, at personal only, the dossier's sections
                 (notes/owner/dossier/ at the repo's root: --project for another's) by state; --section: one
                 section's lines, never a confidential one's; exit 1 on a file read at that reach that breaks its
                 format, 2 on --section below personal
  brain owner check [--json]   the card and the dossier against their formats: an error (exit 1) on a schema, a
                 person members.yaml does not hold, an amount of money in a constraint, a class under its section's
                 floor, a confidential section tracked by git in clear, another file in the dossier's folder, a
                 secret; a warning on a priority older than 14 days or set in the future, or a source that changed since
                 it was read
  brain owner sections [--json]   the dossier's 14 frozen section ids, each with its floor class and its Anthropos
                 extension, the card's fields with their class and reach, and the dossier's reach (docs/owner.md); no
                 personal data
  brain owner set FIELD VALUE... [--add] [--dry-run] [--json]   one field of {owner}'s card changed in place
                 (priority.now, level.masters, goals.short, constraints...; a list takes several values, --add keeps
                 those it has), refused when the card would break its format; updated becomes today, and priority.set
                 too with priority.now; priority.set today confirms a priority; pushback.state on|off is the tracked
                 default. Then commit the card
  brain owner pushback on|off|snooze [DURATION] [--json]   whether a session pushes back on a detour, on this machine
                 only and without a commit ($BRAIN_HOME/owner/pushback.json): snooze holds today, or 3d, 2 weeks,
                 today counted; on returns to the card's default when that is on
                 set and pushback are {owner}'s gestures, refused in an agent's session, which proposes instead:
  brain owner propose FIELD|SECTION VALUE... --why W [--add] [--item ID]... [--dry-run]   the same change of the card,
                 or a line for a section of the dossier, asked as a decision in {owner}'s queue (accept, edit,
                 reject: brain decision); the card is not touched; refused for a confidential section, for the
                 push-back's switch, for a change set would refuse and for a value, a W or an ID with a character a
                 terminal does not show (a control character, a bidirectional mark; a line break but in W)
"""


def register(sub, ctx) -> None:
    from .. import owner
    sp = sub.add_parser("owner", help=f"{ctx.who}'s card and dossier: show, check, sections, set, pushback, propose "
                                      "(brain.owner)").add_subparsers(dest="owner_cmd", required=True)
    s = sp.add_parser("show", help="the card as a session receives it, and the dossier's sections by state")
    s.add_argument("--reach", choices=owner.REACHES, default=owner.OWN,
                   help="where the session runs: everywhere (an employer's project included: the level and the way of "
                        "working), own (the default: the whole card), personal (the personal sphere: the dossier too, "
                        "and the keys this engine does not know)")
    s.add_argument("--section", metavar="ID", help="one section of the dossier, its lines when its class allows it; "
                                                   "refused below the reach personal")
    s.add_argument("--json", action="store_true")
    c = sp.add_parser("check", help="the card and the dossier against their formats (exit 1 on an error)")
    c.add_argument("--json", action="store_true")
    v = sp.add_parser("sections", help="the frozen section ids, floors and reaches: the engine's vocabulary")
    v.add_argument("--json", action="store_true")
    _register_writes(sp, ctx)


def _register_writes(sp, ctx) -> None:
    w = sp.add_parser("set", help=f"{ctx.who}'s gesture: one field of the card changed in place (their own terminal)")
    w.add_argument("field", metavar="FIELD", help="its path in the card: priority.now, level.masters, constraints...")
    w.add_argument("value", metavar="VALUE", nargs="+", help="the new value; a list takes several, each one quoted")
    w.add_argument("--add", action="store_true", help="a list: after the values it has, instead of them")
    w.add_argument("--dry-run", action="store_true", help="judge the change and write nothing")
    w.add_argument("--json", action="store_true")
    b = sp.add_parser("pushback", help=f"{ctx.who}'s gesture: the push-back on, off or snoozed on this machine")
    b.add_argument("state", choices=("on", "off", "snooze"))
    b.add_argument("duration", nargs="*", metavar="DURATION", help="snooze: 1d (the default), 3 days, 2w; today is "
                                                                   "the first day")
    b.add_argument("--json", action="store_true")
    p = sp.add_parser("propose", help="ask for a change of the card, or for a section's line, as a queued decision")
    p.add_argument("field", metavar="FIELD|SECTION", help="a field of the card, as set takes it, or a section's id")
    p.add_argument("value", metavar="VALUE", nargs="+", help="the value proposed, as set takes it")
    p.add_argument("--why", required=True, help="why the owner should accept it (@FILE, or - for stdin)")
    p.add_argument("--add", action="store_true", help="a list: after the values it has, instead of them")
    p.add_argument("--item", action="append", metavar="ID", help="a backlog item the proposal is about (repeatable)")
    p.add_argument("--dry-run", action="store_true", help="print the decision and write nothing")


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
    if args.owner_cmd in ("set", "pushback"):
        return _gesture(args, root)
    if args.owner_cmd == "propose":
        return _propose(args, root)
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
    switch = _switch(card, args.reach)
    if args.json:
        print(json.dumps({"reach": args.reach, "present": card.present, "card": got, "left_out": left,
                          "invalid": broken, "pushback": _switch_row(switch) if switch else None,
                          "dossier": None if entries is None else [_row(e) for e in entries]},
                         indent=2, ensure_ascii=False))
        return bad
    _print_card(card, got, left, args.reach)
    if broken:
        print(f"not shown, its value breaks the format: {', '.join(broken)}")
    if switch:
        print(f"push-back on this machine: {_switch_said(switch)}")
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
    from .. import owner
    card, entries, strays = owner.check(root, owner.today())
    # the card's in full; a section's without a quote of its file, this command taking no reach; an unread folder: one
    # error for all
    said = [x for e in entries for x in owner.unquoted(e.doc, e.doc.errors)]
    errors = list(dict.fromkeys(card.errors + said)) + strays
    warnings = card.warnings + [x for e in entries for x in owner.unquoted(e.doc, e.doc.warnings)]
    files = card.present + sum(map(owner.is_there, entries))
    if args.json:
        print(json.dumps({"files": files, "errors": errors, "warnings": warnings}, indent=2, ensure_ascii=False))
        return int(bool(errors))
    for line in [f"error: {e}" for e in errors] + [f"warning: {w}" for w in warnings]:
        print(line)
    nothing = not (files or errors or "sealed" in {e.state for e in entries})
    print(f"brain owner check: {files} file(s), {len(errors)} error(s), {len(warnings)} warning(s)"
          + (f"; no {owner.CARD} nor {owner.DOSSIER}/ here (docs/owner.md)" if nothing else ""))
    return int(bool(errors))


# --- the push-back's switch ---------------------------------------------------------------------------------------

def _switch(card, reach: str):
    """The push-back's state on this machine, for a session whose reach receives the card's (brain.pushback); None
    elsewhere, or without a card: there is nothing to push back on."""
    from .. import owner, pushback
    if not card.data or not owner.reaches(owner.reach_of("pushback"), reach):
        return None
    return pushback.current(_valid(card), owner.today())


def _valid(card) -> dict:
    """The card without the values its schema refuses: such a push-back says no default."""
    from .. import owner
    return owner.received(card, owner.OWN)[0]


def _card_or_none(doc) -> dict | None:
    """:func:`_valid`, None when there is a card and the default it says cannot be read: it may say off."""
    from .. import pushback
    card = _valid(doc)
    hidden = not doc.data or ("pushback" in doc.data and not pushback.legible(card.get("pushback")))
    return None if doc.present and hidden else card


def _switch_row(s) -> dict:
    return {"state": s.state, "until": s.until or None, "from": s.source, "note": s.note or None}


def _switch_said(s) -> str:
    origin = {"machine": "set on this machine", "card": "the card's default", "default": "the default"}[s.source]
    return f"{_state_said(s)} ({origin})" + (f"; {s.note}" if s.note else "")


def _state_said(s) -> str:
    return s.state + (f" until the end of {s.until}" if s.until else "")


# --- what writes --------------------------------------------------------------------------------------------------

def _gesture(args, root: Path) -> int:
    """``set`` and ``pushback``: refused in an agent's session before any file is read. Exit 2 on a refusal."""
    from .. import config, gestures, owneredit, pushback
    marker = gestures.agent_session()
    if marker:
        instead = "; a session asks for a change of the card: brain owner propose" if args.owner_cmd == "set" else ""
        print(f"brain: brain owner {args.owner_cmd} is {config.name_of()}'s, in their own terminal: refused in an "
              f"agent's session ({marker} is set){instead}", file=sys.stderr)
        return 2
    try:
        return (_set if args.owner_cmd == "set" else _pushback)(args, root)
    except (owneredit.EditError, pushback.PushbackError) as exc:
        print(f"brain owner: {exc}; nothing written", file=sys.stderr)
        return 2


def _set(args, root: Path) -> int:
    from .. import owner, owneredit, termtext
    done = owneredit.edit(root, args.field, args.value, owner.today(), args.add)
    if not args.dry_run:
        owneredit.write(done)
    if args.json:
        print(json.dumps({"field": done.field, "old": done.old, "new": done.new, "file": str(done.file),
                          "written": not args.dry_run}, indent=2, ensure_ascii=False))
        return 0
    was = f" (it was: {termtext.visible(owneredit.said(done.old))})" if done.old not in (None, done.new) else ""
    print(f"{done.field}: {owneredit.said(done.new)}{was}")
    print("dry run: nothing written" if args.dry_run else f"written in {done.file}: commit it")
    return 0


def _pushback(args, root: Path) -> int:
    from .. import owner, pushback
    if args.duration and args.state != "snooze":
        raise pushback.PushbackError(f"{args.state} takes no duration: it holds until the next brain owner pushback")
    card = _card_or_none(owner.read_card(root))
    now = pushback.switch(args.state, pushback.days_of(args.duration), card, owner.today())
    if args.json:
        print(json.dumps(_switch_row(now), indent=2, ensure_ascii=False))
        return 0
    then = pushback.after(card, now) if card is not None else None   # None: now's note says the default is not known
    print(f"push-back on this machine: {_switch_said(now)}"
          + (f"; then {_state_said(then)}, the default" if then else ""))
    return 0


def _propose(args, root: Path) -> int:
    """The change asked as a pending decision, beside the card or the dossier it is about. Exit 2 on a refusal."""
    from .. import config, decisions, owner, owneredit, records, termtext
    from ._common import _now, _project, _queue_changed, _text
    try:
        asked, why = owneredit.propose(root, args.field, args.value, owner.today(), args.add), _text(args.why)
        why = why.removeprefix("\ufeff")   # a file that Windows PowerShell or an editor wrote starts with a BOM
        owneredit.beside("--why", why, termtext.LAYOUT)
        for item in args.item or []:
            owneredit.beside("--item", item)
        known = [d for _, d in decisions.load(root)]
        waits = next((d["id"] for d in known if d.get("status") == "pending" and d.get("question") == asked.question),
                     "")
        if waits:
            raise owneredit.EditError(f"already asked: {waits} waits for {config.name_of()}'s answer")
        now = _now()
        ddr, out = decisions.ask(root, title=asked.title, question=asked.question, options=asked.options,
                                 why=why, at=now, items=args.item, project=_project(args, root).name,
                                 slug=_free({d.get("id") for d in known}, asked.slug, now[:10]), dry_run=args.dry_run)
    except (owneredit.EditError, decisions.QueueError) as exc:
        print(f"brain owner: {exc}; nothing written", file=sys.stderr)
        return 2
    if out is None:
        print(termtext.visible(records._dump_yaml(ddr)), end="")
        return 0
    print(f"asked {ddr['id']} ({out.relative_to(root).as_posix()}): {config.name_of()} accepts, edits or rejects it "
          f"(brain decision answer {ddr['id']} <option>); the card is not touched")
    _queue_changed(root, args)
    return 0


def _free(taken: set, slug: str, day: str) -> str:
    """``slug``, numbered when a decision of the day has it already: another value was proposed for the same field."""
    from .. import actions
    names = (slug if n == 1 else f"{slug}-{n}" for n in range(1, len(taken) + 2))
    return next(s for s in names if f"ddr-{day}-{actions.slug(s, 48)}" not in taken)
