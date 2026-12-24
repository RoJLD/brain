"""``brain seat``: this machine's seats and the session's (brain.seat, wi-brain-seat-identity); ``brain seat set``:
the plan of a change to machine.json's ``seats``, ``--apply`` the owner's gesture."""

from __future__ import annotations

import json
import os
import shlex
import sys

from .. import machine, seat

ORDER = 257   # its place in brain --help's list of commands (brain.commands)
PHASE = "early"   # its handlers: early only, before any root is resolved (brain.commands)
USAGE_ORDER = 297   # its usage lines' place in brain --help's epilog
NO_PROJECT = ("seat",)
USAGE = """\
  brain seat [--json]   this machine's seats (<machine>/<harness>/<account>, from machine.json seats: the accounts
                 that work here, the default marked) and the session's: the one BRAIN_SEAT picks (an account alias,
                 <harness>/<account> or the whole seat), else the one that keeps the Claude account it runs on, else
                 the default; session records and quota readings carry it. An account in use that no seat keeps is said,
                 with the owner's line that gives it to one
  brain seat set ACCOUNT [--harness H] [--provider P] [--plan LABEL] [--login cli|DIGEST] [--default] [--remove]
                 [--apply] [--json]   the plan of a change to this machine's seats (an alias, never an e-mail address;
                 harness claude-code by default; the first seat is the default); --login: the Claude account it keeps, as
                 a digest: cli, the claude CLI's login here, or the one brain seat prints in a session; --apply writes
                 machine.json: the owner's, outside an agent's shell
"""


def _show(args) -> int:
    seats = seat.declared()
    mine, why = seat.current(os.environ, seats=seats)
    f = machine.machine_file().as_posix()
    use = seat.in_use(os.environ, seats)
    if args.json:
        print(json.dumps({"machine": machine.name(), "file": f,
                          "seats": [{"seat": str(s), **s.entry(), "default": s.default} for s in seats],
                          "session": {"seat": str(mine) if mine else None, "from": why},
                          # the Claude account in use: whose it is, the seat that keeps it (null: none does)
                          "in_use": {"of": "session" if use.session else "cli", "seat": str(use.seat) if use.seat
                                     else None} if use else None}, ensure_ascii=False, indent=1))
        return 0
    print(f"machine  {machine.name()} ({f})")
    for s in seats:
        facts = ", ".join(x for x in ("default" if s.default else "", s.provider, s.plan,
                                      "its Claude account kept" if s.login else "") if x)
        print(f"seat     {s}" + (f" ({facts})" if facts else ""))
    if not seats:
        print(f"seat     none declared: brain seat set '{seat.ANY_ACCOUNT}', an alias of yours in place of "
              f"{seat.ANY_ACCOUNT} (as printed, it is refused), prints the plan")
    print(f"session  {mine} ({'its Claude account' if why == 'account' else why})" if mine else f"session  none: {why}")
    if use and use.seat is None:
        print(f"account  {use.nobody()}\n         {use.line()}")
    elif use and use.said():
        print(f"account  {use.said()}")
    return 0


def _command(args) -> list[str]:
    """The brain seat set line the owner runs: the same options, with --apply."""
    named = [(f"--{k}", getattr(args, k)) for k in ("harness", "provider", "plan", "login") if getattr(args, k)]
    flags = [f"--{k}" for k in ("default", "remove") if getattr(args, k)]
    return ["brain", "seat", "set", args.account, *(w for pair in named for w in pair), *flags, "--apply"]


def _set(args) -> int:
    from .. import config, detail

    change = seat.plan(args.account, args.harness or "", args.provider or "", args.plan or "", args.default,
                       args.remove, args.login or "")
    if args.apply and change.before != change.after:
        why = detail.refused()
        if why:
            raise seat.SeatError(f"{why}; {config.owner_of()} runs it in their own terminal: "
                                 f"{shlex.join(_command(args))}")
        seat.apply(change)
    if args.json:
        print(json.dumps({**change.as_dict(), "applied": bool(args.apply and change.before != change.after)},
                         ensure_ascii=False, indent=1))
        return 0
    print(change.line() + ("" if args.apply or change.before == change.after else " (the plan: --apply writes it)"))
    for e in change.after:
        facts = ", ".join(x for x in ("default" if e.get("default") else "",
                                      "its Claude account kept" if e.get("login") else "") if x)
        print(f"  {machine.name()}/{e['harness']}/{e['account']}" + (f" ({facts})" if facts else ""))
    if change.login:
        print(f"  its Claude account: {change.login}")
    return 0


def early(args) -> int:
    try:
        return _set(args) if args.seat_cmd == "set" else _show(args)
    except seat.SeatError as exc:
        print(f"brain seat: {exc}", file=sys.stderr)
        return 1


def register(sub, ctx) -> None:
    st = sub.add_parser("seat", help="this machine's seats (machine, harness, account) and the session's; set: a "
                                     "plan of a change, --apply the owner's")
    st.add_argument("--json", action="store_true", help="stable keys: machine, file, seats, session, in_use")
    ssub = st.add_subparsers(dest="seat_cmd")
    se = ssub.add_parser("set", help="the plan of adding, updating or removing one of this machine's seats; --apply "
                                     "writes machine.json (the owner's, outside an agent's shell)")
    se.add_argument("account", help="the account's alias (letters, digits, '.', '-', '_'; never an e-mail address)")
    se.add_argument("--harness", help="the harness (default claude-code)")
    se.add_argument("--provider", help="the model's provider on this account (anthropic, bedrock...)")
    se.add_argument("--plan", help="the account's plan, a label")
    se.add_argument("--login", metavar="cli|DIGEST", help="the Claude account it keeps: cli, the claude CLI's login "
                                                          "here, or the digest brain seat prints in a session")
    se.add_argument("--default", action="store_true", help="make it this machine's default seat")
    se.add_argument("--remove", action="store_true", help="remove the seat")
    se.add_argument("--apply", action="store_true", help="write machine.json (outside an agent's shell)")
    se.add_argument("--json", action="store_true", help="stable keys: file, what, before, after, changed, applied")
