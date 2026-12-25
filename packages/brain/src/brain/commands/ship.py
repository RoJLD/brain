"""``brain ship <pr>``: a local merge queue. The session queues its PR and stops; ``brain ship --run``, the merger,
catches each PR up with main, checks it and merges it under one lock (brain.ship, brain.filelock).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ORDER = 503   # its place in brain --help's list of commands (brain.commands), after merge-ready
PHASE = "early"   # its handlers: early only, before any root is resolved (brain.commands)
USAGE_ORDER = 162
USAGE = """\
  brain ship PR [--repo-dir D] [--slug OWNER/NAME] [--remote R] [--json]   the local merge queue: the PR queued
                        once under <BRAIN_HOME>/ship/queue.json (its repo's main checkout, its title and branch as gh
                        reads them; gh down, it is queued all the same; a PR of another repo than the checkout's
                        remote refused), its place said, exit 0; the session stops. No --project nor --root: the
                        checkout is --repo-dir or here. With config.json naming another machine the PR's repo's
                        merger (central mode: merge.repos.<owner/name>.merger, else merge.merger): a ship request
                        instead, the label brain-ship on the PR, which that merger's run reads
  brain ship --list [--json]   the queue as a Markdown table (or JSON), the red bases, the merger's lock when held
  brain ship --run [--batch N] [--train [N]] [--force] [--no-wait] [--dry-run] [--json]   the merger: the lock
                        <BRAIN_HOME>/locks/ship.lock
                        (exit 1 and its holder when another merger holds it; a stale one broken), then each queued PR
                        in order: the merge gate (its fresh check answered by the catch-up, a no-CI repo's ci by the
                        local checks below; a CI check still running on the head, nothing else blocking, awaited for
                        config.json merge.ci_wait_seconds at most, default 2700, then refused naming it; --no-wait:
                        refused at once; a fork PR or a branch that is the base refused), main merged in, the
                        views regenerated once and brain check (then put back as main has them: the PR carries
                        none), merge-check, the targeted tests (--strict); a
                        caught-up head gets the public check before its push, its CI awaited (none for a no-CI repo)
                        and the gate again with nothing waived; gh pr merge --match-head-commit, the PR read back. A
                        PR that fails is marked and the next goes on; every N merged per repo and base (5), the full
                        suite once, a confirmed bisection naming the culprit when it fails, the base marked red (its
                        PRs wait; --force ships them) and the run stops. Once its merges are done, brain views --pr
                        once per repo with a graph store it merged into (the one writer of main's views). With
                        merge.merger: refused on any other machine that no merge.repos.<owner/name>.merger names; on
                        a merger, a queued PR of a repo whose merger is another machine refused, and the ship
                        requests (label brain-ship) of the registry's repos it merges queued first. --dry-run: the
                        plan, nothing run. Exit 1 when a PR failed or waits, or the views were not written.
                        --train [N] (8): the merge train first, per repo and
                        base: the queued PRs gated (fresh left to the proof; a CI with no success, skipped or neutral
                        only, goes one by one), integrated on the base's tip as GitHub merges them (a conflicting one
                        goes one by one), proved once on the train's head (the views and the store, the targeted
                        tests --strict) and merged together at their own heads, no push and no CI run per PR, the tip
                        and each merged tree checked; a red proof bisects to the guilty PR (failed), the prefix before
                        it merged, the rest the next train; then one by one what no train took. The full suite is not
                        run again on a tree whose proof ran the whole of it. Each test run goes on several
                        processes when pytest-xdist is there (half the logical processors, 8 at most); a run
                        red on several runs once more on one process, which decides (it stays red when that
                        one finds no test slot or does not answer). When the run is over, each merged PR's three
                        closest open items that it does not name, from its project's planning store (delivered too? a
                        reader says; nothing is closed: brain.mergednear), silent without one
"""


def _out(args, data: dict, lines: list[str]) -> None:
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=1))
    else:
        print("\n".join(lines))


def _fail(args, msg: str, rc: int = 1) -> int:
    """A refusal: on stderr, and as ``{"ok": false, "error"}`` on stdout under --json."""
    print(f"brain ship: {msg}", file=sys.stderr)
    if getattr(args, "json", False):
        print(json.dumps({"ok": False, "error": msg}, ensure_ascii=False))
    return rc


def _errors():
    from .. import filelock, ship
    return ship.ShipError, filelock.Held, filelock.LockError, ship.stateio.StateError, OSError


def _list(args) -> int:
    from .. import filelock, ship
    rows = ship.entries()
    held = ship.lock_holder()
    reds = ship.red()
    lines = ship.table(rows) if rows else [f"brain ship: the queue is empty ({ship.queue_path()})"]
    lines += [f"red: {k}: {ship.cell(v.get('detail'))} (its PRs wait; brain ship --run --force ships them)"
              for k, v in reds.items()]
    if held:
        lines.append(f"the merger runs: {filelock.describe(held)}")
    _out(args, {"queue": str(ship.queue_path()), "entries": rows, "red": reds, "lock": held or None}, lines)
    return 0


def _to_nowhere(out) -> None:
    """``out``'s file descriptor pointed at the null device: what is said next, and Python's flush at its exit, no
    longer meet the reader that left."""
    import contextlib
    import os
    with contextlib.suppress(OSError, ValueError, AttributeError):
        fd = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(fd, out.fileno())
        finally:
            os.close(fd)


def _run(args) -> int:
    from .. import filelock, ship
    if args.dry_run:
        lines = ship.plan(args.batch, args.train)
        _out(args, {"dry_run": True, "plan": lines}, lines)
        return 0
    from .. import merger, nightmark

    def say(line: str) -> None:
        """A progress line, flushed: a run read through a file or a pipe shows each step as it ends. A reader that is
        gone (``| head``) never stops the merger between a merge and its record, nor does a disk full for a moment (the
        queue file holds the results)."""
        out = sys.stderr if args.json else sys.stdout
        try:
            print(line, file=out, flush=True)
        except (BrokenPipeError, ValueError):
            _to_nowhere(out)
        except OSError:
            pass
    night = nightmark.refusal("brain ship --run")   # before the ship requests are read and queued
    if night:
        return _fail(args, night)
    elsewhere = merger.merges_nothing()   # central mode (wi-brain-ship-lock-repo): the merger alone runs
    if elsewhere:
        return _fail(args, f"the merger does not run here: {elsewhere}")
    try:
        if merger.central():   # a merger: its repos' ship requests queued first, from GitHub; the others' refused
            for e, why in merger.foreign(ship.entries()):
                ship.update(e["repo"], e["pr"], status="refused", reason=f"not this machine's: {why}")
                say(f"brain ship: {e['repo']}#{e['pr']}: REFUSED: {why}")
            n = merger.requests(ship.run, merger.mine(merger.registry_repos(say)), say)
            if n:
                say(f"brain ship: {n} ship request(s) queued ({merger.LABEL})")
        rep = ship.merge_queue(args.batch, say=say, force=args.force, train=args.train,
                               **({"gate_wait": 0} if args.no_wait else {}))
    except filelock.Held as exc:
        return _fail(args, f"another merger runs: {filelock.describe(exc.holder)}")
    except _errors() as exc:
        return _fail(args, str(exc))
    if args.json:
        print(json.dumps(rep.to_json(), ensure_ascii=False, indent=1))
    elif not rep.done and not rep.waiting:
        print("brain ship: nothing queued")
    if rep.stopped:
        print(f"brain ship: {rep.stopped}", file=sys.stderr)
    try:   # the lock released, the report given: it slows no train, and nothing here changes the run's answer
        from .. import mergednear
        for line in mergednear.lines(rep.done):
            say(line)
    except Exception:  # noqa: BLE001 - a hint after the merges, its import too (a run may update its own checkout)
        pass
    return 0 if rep.ok else 1


def _ask(args) -> int:
    from .. import merger
    try:
        e = merger.ask(args.pr, Path(args.repo_dir or ".").resolve(), args.slug or "", args.remote or "origin")
    except _errors() as exc:
        return _fail(args, str(exc))
    _out(args, e, [f"ship request: {e['repo']}#{e['pr']} labelled {e['label']}; the merger ({e['merger']}) queues "
                   "it at its next run (brain ship --run there); nothing is queued on this machine"])
    return 0


def _queue(args) -> int:
    from .. import merger, ship
    repo = ""
    if merger.central():   # the PR's repo, by git alone: its own merger (merge.repos.<repo>.merger) first
        try:
            repo = merger.repo_of(args.pr, Path(args.repo_dir or ".").resolve(), args.slug or "",
                                  args.remote or "origin")
        except _errors():
            pass   # the brain-wide merger's answer; the request or the queue below says what is wrong
    if merger.elsewhere(repo=repo):   # central mode on another machine: a ship request, nothing queued here
        return _ask(args)
    try:
        e, added, (at, total), warnings = ship.queue_pr(args.pr, Path(args.repo_dir or ".").resolve(),
                                                        args.slug or "", args.remote or "origin")
    except _errors() as exc:
        return _fail(args, str(exc))
    for w in warnings:
        print(f"brain ship: warning: {w}", file=sys.stderr)
    status = e.get("status")
    if status == "merged":
        line = f"{e['repo']}#{e['pr']} is already merged by the queue"
    else:
        line = (f"{'queued' if added else 'already queued'}: {e['repo']}#{e['pr']} {ship.cell(e.get('title'))}"
                f" (place {at} of {total} for {e['repo']}); the merger takes it at its next run (brain ship --run)")
    _out(args, {**e, "added": added, "place": at, "of": total}, [line])
    return 0


def early(args) -> int:
    """A machine-wide queue: no project root needed."""
    if getattr(args, "project", None) or getattr(args, "root", None):
        return _fail(args, "--project and --root do not name a PR's repo here: run it from a checkout of the PR's "
                           "repo, or give --repo-dir D", 2)
    modes = [bool(args.pr), args.list, args.run]
    if sum(modes) != 1:
        return _fail(args, "give one of PR, --list or --run", 2)
    if (args.batch is not None or args.dry_run or args.force or args.no_wait or args.train is not None) and \
            not args.run:
        return _fail(args, "--batch, --train, --force, --no-wait and --dry-run go with --run", 2)
    if args.train is not None and args.train < 1:
        return _fail(args, "--train is 1 or more", 2)
    args.train = args.train or 0
    if args.batch is not None and args.batch < 1:
        return _fail(args, "--batch is 1 or more", 2)
    if args.batch is None:
        from ..ship import BATCH
        args.batch = BATCH
    if args.list:
        return _list(args)
    return _run(args) if args.run else _queue(args)


def register(sub, ctx) -> None:
    s = sub.add_parser("ship", help="the local merge queue: queue a PR and stop; --run, the merger, catches each PR "
                                    "up with main, checks it and merges it under one lock",
                       description="The local merge queue. brain ship PR queues the PR once "
                                   "(BRAIN_HOME/ship/queue.json) and says its place; brain ship --run, the merger, "
                                   "takes BRAIN_HOME/locks/ship.lock and ships each queued PR in order: the merge gate "
                                   "(its fresh check answered by the catch-up), main merged in with the merge driver, "
                                   "the views and brain check, merge-check, the targeted tests; a caught-up head is "
                                   "stamped by the public check, pushed, its CI awaited and gated again; then gh pr "
                                   "merge --match-head-commit. A PR that fails is marked and the next goes on; every "
                                   "N PRs merged per repo and base the full suite runs once, and a confirmed "
                                   "bisection names the culprit. Starting the merger as a service is the owner's "
                                   "decision.")
    s.add_argument("pr", nargs="?", default="", help="the PR to queue: its number or URL")
    s.add_argument("--repo-dir", metavar="D", help="a checkout (or worktree) of the PR's repo (default: here)")
    s.add_argument("--slug", metavar="OWNER/NAME", help="the GitHub repo (default: the remote's; another is refused)")
    s.add_argument("--remote", help="the remote the merger fetches and pushes (default: origin)")
    s.add_argument("--list", action="store_true", help="the queue, the red bases, and the merger's lock when held")
    s.add_argument("--run", action="store_true", help="the merger: take the lock and ship the queued PRs in order")
    s.add_argument("--batch", type=int, metavar="N", help="--run: the full suite once every N PRs merged per repo "
                                                          "and base (default 5)")
    s.add_argument("--train", type=int, nargs="?", const=8, metavar="N",
                   help="--run: the merge train first: independent queued PRs proved once on the train's head and "
                        "merged together, N cars at most (default 8); a red proof bisects to the guilty PR")
    s.add_argument("--force", action="store_true", help="--run: ship the PRs of a base whose last full suite was red")
    s.add_argument("--no-wait", action="store_true", help="--run: a CI check still running on a PR's head refuses it "
                                                          "at once (default: awaited, merge.ci_wait_seconds)")
    s.add_argument("--dry-run", action="store_true", help="--run: say what it would do, run nothing")
    s.add_argument("--json", action="store_true")
