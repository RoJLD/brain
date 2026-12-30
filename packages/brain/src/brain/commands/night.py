"""``brain night``: the night queue v1, its queue, its plan, its run and its digest (brain.nightqueue,
wi-brain-night-queue-v1). Machine-wide: no root."""

from __future__ import annotations

import json
import sys

ORDER = 547   # its place in brain --help's list of commands (brain.commands): after leftovers
PHASE = "early"   # its handlers: early only, before any root is resolved (brain.commands)
USAGE_ORDER = 547   # its usage lines' place in brain --help's epilog, after leftovers'
USAGE = """\
  brain night add ID --cwd DIR --brief FILE [--kind lot|coordinator] [--budget N] [--model M] [--effort E]   queue
                 a lot prepared in the evening at the end of <BRAIN_HOME>/night/queue.json (an id queued again is
                 replaced in place): its worktree, its brief, its context budget (default 400000 tokens)
  brain night list [--json] | brain night remove ID   the queue, in its order; a lot taken out of it
  brain night plan [--json]   what a run would do now, nothing started: the claude CLI (found, logged in: claude
                 auth status, never a key), the weekly quota against config.json night.quota_stop (85), merges on or
                 off (night.merge, default off), each lot ready or not and its command; exit 1 when the run is blocked
  brain night run [--apply] [--json]   without --apply, the plan; with it ({owner}'s, or their scheduled task's;
                 the guard refuses it to a session, and it refuses itself while any session marker is set): each ready
                 lot in order, a headless session (claude -p) in its worktree, another turn while it reports continue
                 and its context stays under night.restart_at of its budget (a coordinator past it hands over to a
                 fresh successor, night.max_restarts), the lot's own PRs held (one-way door, merges off, a repo not in
                 night.repos, the gate's refusal, not the merger) or merged alone (brain merge-ready, then gh pr
                 merge --match-head-commit); it stops at the first failure or at the
                 quota stop (the reading plus the night's own spend; unknown stops it too); the digest written after
                 each lot; exit 1 when it stopped on a failure or was blocked (an empty queue
                 alone is nothing to do: exit 0), 130 on SIGTERM, SIGHUP or Ctrl+C (the
                 session's tree stopped, the digest written, then the lock released). In a night's session brain ship,
                 views --pr, decision answer and queue done refuse (BRAIN_AGENT_SESSION=night)
  brain night digest [--date YYYY-MM-DD] [--json]   the morning digest (<BRAIN_HOME>/night/digest-<run id>.json and
                 .md; --date: that UTC day's newest run): merged, waiting on {owner}, failed, each lot
"""


def _err(args, msg: str, rc: int = 2) -> int:
    print(f"brain night {args.night_cmd}: {msg}", file=sys.stderr)
    return rc


def _add(args) -> int:
    from .. import nightqueue as nq
    lot = nq.make_lot(args.id, args.cwd, args.brief, kind=args.kind, budget=args.budget, model=args.model or "",
                      effort=args.effort or "")
    place = nq.add(lot)
    print(f"{lot['id']} queued, place {place} ({nq.queue_file()})")
    return 0


def _list(args) -> int:
    from .. import nightqueue as nq
    lots = nq.lots_of(nq.load_queue(aside=False))
    if args.json:
        print(json.dumps(lots, indent=1, ensure_ascii=False))
        return 0
    for i, x in enumerate(lots, 1):
        print(f"{i}. {x.get('id')} [{x.get('kind', 'lot')}, {x.get('budget')}] {x.get('cwd')}  brief {x.get('brief')}")
    if not lots:
        print("the night queue is empty")
    return 0


def _remove(args) -> int:
    from .. import nightqueue as nq
    if not nq.remove(args.id):
        return _err(args, f"{args.id} is not queued", 1)
    print(f"{args.id} removed from the night queue")
    return 0


def _plan(args) -> int:
    from .. import nightqueue as nq
    st = nq.settings()
    now = nq._now()
    lots = nq.lots_of(nq.load_queue(aside=False))
    p = nq.plan(st, lots, nq.launcher(st), nq.effective_quota(nq.quota_now(now), [], now), origins=nq.read_origins(lots))
    print(json.dumps(p, indent=1, ensure_ascii=False) if args.json else "\n".join(nq.render_plan(p)))
    return 0 if p["ok"] else 1


def _run(args) -> int:
    if not args.apply:
        return _plan(args)
    from .. import filelock
    from .. import nightqueue as nq
    why = nq.refused()
    if why:
        return _err(args, why)
    st = nq.settings()
    say = (lambda line: print(line, file=sys.stderr, flush=True)) if args.json else (lambda line: print(line,
                                                                                                         flush=True))
    old = _trap_signals(nq.Interrupted)
    try:
        with filelock.Lock("night", ttl=3600, what="the night run") as _lock:
            d = nq.run(st, say=say)   # on an interrupt: the session's tree stopped, the crash digest written, then
            # the lock released by the with, in that order
    except filelock.Held as exc:
        return _err(args, f"another night run holds the lock: {filelock.describe(exc.holder)}", 1)
    except (KeyboardInterrupt, nq.Interrupted) as exc:
        return _err(args, f"interrupted ({type(exc).__name__}): the running session stopped, the digest written "
                          "with the stop crash", 130)
    finally:
        _restore_signals(old)
    print(json.dumps(d, indent=1, ensure_ascii=False) if args.json else "\n".join(nq.render_digest(d)))
    return 1 if (d.get("stop") or {}).get("reason") in ("failure", "blocked") and not nq.nothing_to_do(d) else 0


SIGNALS = ("SIGTERM", "SIGHUP", "SIGBREAK")   # those a scheduler or a closed terminal sends; Ctrl+C is SIGINT's own


def _trap_signals(exc_type) -> dict:
    """SIGTERM, SIGHUP (and Windows' SIGBREAK) raise ``exc_type`` in the run, as Ctrl+C raises KeyboardInterrupt;
    the handlers they had, to restore."""
    import signal

    def raise_it(signum, _frame):
        raise exc_type(signal.Signals(signum).name)
    old = {}
    for name in SIGNALS:
        sig = getattr(signal, name, None)
        if sig is not None:
            try:
                old[sig] = signal.signal(sig, raise_it)
            except (OSError, ValueError):   # not the main thread, or a signal this system does not let one catch
                pass
    return old


def _restore_signals(old: dict) -> None:
    import signal
    for sig, handler in old.items():
        try:
            signal.signal(sig, handler)
        except (OSError, ValueError, TypeError):
            pass


def _digest(args) -> int:
    from .. import nightqueue as nq
    f, d = nq.latest_digest(args.date or "")
    if not f:
        return _err(args, "no night digest" + (f" for {args.date}" if args.date else " yet"), 1)
    print(json.dumps(d, indent=1, ensure_ascii=False) if args.json else "\n".join(nq.render_digest(d)))
    return 0


def early(args) -> int:
    """Exit 2 on a refusal or what cannot be read or written (the queue, the lock, a digest)."""
    from .. import filelock
    from .. import nightqueue as nq
    try:
        return {"add": _add, "list": _list, "remove": _remove, "plan": _plan, "run": _run,
                "digest": _digest}[args.night_cmd](args)
    except (nq.NightError, nq.stateio.StateError, filelock.LockError, OSError) as exc:
        return _err(args, str(exc))


def register(sub, ctx) -> None:
    sp = sub.add_parser("night", help="the night queue: lots run one by one unattended, merged under the standing "
                                      "authorization, a morning digest (brain.nightqueue)").add_subparsers(
        dest="night_cmd", required=True)
    a = sp.add_parser("add", help="queue a lot prepared in the evening")
    a.add_argument("id", help="the lot's item id")
    a.add_argument("--cwd", required=True, metavar="DIR", help="the lot's worktree (absolute)")
    a.add_argument("--brief", required=True, metavar="FILE", help="the brief the session reads (absolute)")
    a.add_argument("--kind", choices=("lot", "coordinator"), default="lot",
                   help="a coordinator hands over to a fresh successor at its context threshold")
    a.add_argument("--budget", type=int, default=400_000, metavar="N", help="its context budget in tokens")
    a.add_argument("--model", help="the session's model (default the CLI's)")
    a.add_argument("--effort", help="the session's effort (default the CLI's)")
    ls = sp.add_parser("list", help="the queue, in its order")
    ls.add_argument("--json", action="store_true")
    rm = sp.add_parser("remove", help="take a lot out of the queue")
    rm.add_argument("id")
    p = sp.add_parser("plan", help="what a run would do now, nothing started")
    p.add_argument("--json", action="store_true")
    r = sp.add_parser("run", help=f"the plan; with --apply ({ctx.who}'s or their scheduled task's) the night itself")
    r.add_argument("--apply", action="store_true", help="run the lots (refused in a Claude Code session's shell)")
    r.add_argument("--json", action="store_true")
    d = sp.add_parser("digest", help="the morning digest: merged, waiting on the owner, failed")
    d.add_argument("--date", metavar="YYYY-MM-DD", help="that night's digest (default the newest)")
    d.add_argument("--json", action="store_true")
