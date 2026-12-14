"""``brain test --changed``: the test modules a change touches, by the coverage map, run first; fail-safe, in shadow
mode (brain.targeted).
"""

from __future__ import annotations

import sys
from pathlib import Path

from ..inventory import AuditError
from ._common import _print_json, root_of

ORDER = 532   # its place in brain --help's list of commands (brain.commands), after coverage
PHASE = "early"   # its handlers: early only, before any root is resolved (brain.commands)
USAGE_ORDER = 191
USAGE = """\
  brain test --changed [BASE] [--repo-dir D] [--map FILE] [--inert GLOB]... [--list] [--json] [--strict]
             [--python PY] [-n N] [--slot-wait S] [--verdict [--deadline S] [--log FILE]] [-- PYTEST ARGS]
                        the targeted tests: the test modules the change from merge-base(HEAD, BASE or the default
                        branch) to the working tree touches, by the coverage map (<store>/coverage/<repo>.json, brain
                        coverage --write), run first; missing, stale or incomplete evidence (no map, a file coverage
                        cannot see, a module it never measured) widens the answer to the whole suite, and a static
                        import or mention only adds a test. Shadow mode (the default): the selection runs, a widened
                        answer is left to the CI's whole suite, each run is a line of the targeted-tests ledger;
                        --strict runs the whole suite when the answer widens; --list prints the selection only.
                        --verdict: the selection and pytest's whole output go to a log (<temp>/brain-test/<run>/
                        pytest.log, or --log), the run blocks until it ends or its deadline (--deadline seconds, 540
                        by default: under a shell tool's ten minutes; its process tree stopped then, exit 124), and
                        three lines come out: PASSED, FAILED or TIMEOUT with pytest's counts and the log, the failed
                        tests' ids, the next command. The machine's test-worker pool (config.json
                        usage.guard.test_workers, default the logical processors; brain.testpool): the run takes its
                        -n workers (none: one) from <BRAIN_HOME>/locks/tests before pytest starts, starts with half of
                        them or more when fewer are free (its -n lowered), else waits and says who holds each slot
                        (session, pid, start); a holder whose pid is gone is reclaimed. --slot-wait: the wait at most
                        (1800 s by default; with --verdict the wait counts in the deadline), then exit 124. pytest's
                        temp root is ~/.cache/brain-tmp/pytest when it would be the shared /tmp (brain.tempsweep;
                        --basetemp, PYTEST_DEBUG_TEMPROOT or BRAIN_TEST_ROOT win)
  brain test --slots [--json]
                        the pool and who holds each slot (session, pid, start, workers, what), the stale ones reclaimed
"""
DEADLINE = 540.0   # --verdict's default deadline, in seconds: under the ten minutes a session's shell tool waits
SLOT_WAIT = 1800.0  # the wait for a test slot at most, in seconds: half of brain gate's and brain ship's test step


def _map(args, p, c, registered) -> dict | None:
    """--map's coverage summary, else the project's store's (--store's) for the repo, else None."""
    from .. import projects, targeted
    if args.map:
        return targeted.load_map(Path(args.map))
    stores = [Path(args.store).resolve()] if args.store else projects.stores_of(p) if registered else []
    return targeted.load_map(targeted.map_path(stores[0], c.name)) if stores else None


def _selection(args):
    """(the selection, the checkout): the repo resolved like the scout's (a worktree of a registered one too)."""
    from .. import scout, targeted
    try:
        p, _, c, top, registered = scout.resolve(args, root_of(args))
        base, base_rev = scout.base_of(top, args.changed or "")
    except AuditError as exc:
        raise SystemExit(f"brain test: {exc}") from None
    return targeted.select(top, c.name, base, base_rev, _map(args, p, c, registered), c.roots, args.inert), top


def early(args) -> int:
    """brain test --changed (brain.targeted): the selection printed, then run (shadow mode, or --strict)."""
    from .. import targeted
    if args.slots:
        return _slots(args)
    _flags(args)
    sel, top = _selection(args)
    if args.verdict:
        return _verdict(args, sel, top)
    if not args.json:
        print("\n".join(targeted.lines(sel)))
    if args.list:
        if args.json:
            _print_json(sel.to_json())
        return 0
    tests = sel.suite if args.strict and not sel.complete else sorted(sel.tests)
    extra = _extra(args)
    if not tests:
        _report(args, sel, tests, 0)
        return 0
    try:
        slot = _take(args, top, SLOT_WAIT if args.slot_wait is None else args.slot_wait, _say)
    except _NoSlot as exc:
        print(f"brain test: {exc}", file=sys.stderr)
        targeted.record(sel, "strict" if args.strict else "shadow", 0, 124)
        if args.json:
            _print_json({**sel.to_json(), "ran": 0, "rc": 124, "slot": None, "error": str(exc)})
        return 124
    with slot:
        rc = targeted.run(top, tests, args.python, _workers(args, slot), extra, quiet_stdout=args.json)
    _report(args, sel, tests, rc, slot)
    return rc


def _extra(args) -> list[str]:
    """pytest's own arguments, a -n among them (-n N, -nN, --numprocesses N or =N) taken out into ``args.workers``
    (the last one wins, as in pytest): the pool counts the workers pytest really starts."""
    out, given, items, i = [], None, [a for a in (args.pytest_args or []) if a != "--"], 0
    while i < len(items):
        a = items[i]
        if a in ("-n", "--numprocesses") and i + 1 < len(items):
            given, i = items[i + 1], i + 2
            continue
        if a.startswith("--numprocesses="):
            given = a.split("=", 1)[1]
        elif a.startswith("-n") and len(a) > 2 and not a.startswith("--"):
            given = a[2:]
        else:
            out.append(a)
        i += 1
    if given is not None:
        args.workers, args.pytest_args = given, out
    return out


class _NoSlot(Exception):
    """No test slot freed before the wait ended (brain.testpool.Timeout, said with who holds the pool)."""


def _say(line: str) -> None:
    print(f"brain test: {line}", file=sys.stderr, flush=True)


def _take(args, top: Path, wait: float, say):
    """The run's workers taken from the machine's pool (brain.testpool), the slot said; :class:`_NoSlot` when none
    freed in ``wait`` seconds."""
    from .. import testpool
    size = testpool.configured(str(top))
    try:
        slot = testpool.take(testpool.wanted(args.workers), size, wait=wait, say=say,
                             what=f"brain test in {top.name}")
    except testpool.Timeout as exc:
        raise _NoSlot("; ".join([str(exc), *(testpool.describe(h) for h in exc.holders)])
                      + " (brain test --slots; --slot-wait waits longer)") from None
    if slot.note:
        say(slot.note)
    else:
        say(f"{slot.workers} test worker(s) of the pool's {slot.total} taken"
            + (f" (asked {slot.wanted}: -n {slot.workers})" if slot.workers != slot.wanted else "")
            + (f" after {int(slot.waited)} s" if slot.waited >= 1 else "")
            + (f"; {len(slot.reclaimed)} stale holder(s) reclaimed" if slot.reclaimed else ""))
    return slot


def _workers(args, slot) -> str:
    """The -n pytest gets: the one asked, or the slot's when the pool gave fewer (or capped it)."""
    if slot.path is None or slot.workers == slot.wanted:
        return args.workers
    return str(slot.workers)


def _slots(args) -> int:
    """brain test --slots: the pool and who holds each slot."""
    from .. import testpool
    size = testpool.configured(str(Path(args.repo_dir or ".").resolve()))
    reclaimed: list[dict] = []
    hs = testpool.holders(reclaimed=reclaimed)
    if args.json:
        _print_json({"total": size, "held": testpool.held(hs), "free": max(size - testpool.held(hs), 0),
                     "holders": hs, "reclaimed": len(reclaimed), "folder": testpool.folder().as_posix()})
        return 0
    print("\n".join(testpool.lines(size, hs)))
    if reclaimed:
        print(f"  {len(reclaimed)} stale holder(s) reclaimed (their pid gone)")
    return 0


def _flags(args) -> None:
    """The flags that go together, or a SystemExit that says which."""
    if args.changed is None:
        raise SystemExit("brain test: --changed (the only selection there is), or --slots")
    if args.deadline is not None and not args.verdict:
        raise SystemExit("brain test: --deadline goes with --verdict")
    if args.log and not args.verdict:
        raise SystemExit("brain test: --log goes with --verdict")
    if args.verdict and args.list:
        raise SystemExit("brain test: --verdict runs the tests; --list runs nothing")


def _logged_in_slot(args, top: Path, tests: list[str], log: Path, deadline: float, extra: list[str]):
    """--verdict's run: its workers taken from the pool within the deadline (the messages in the log), then pytest
    within what is left of it: (rc, stopped, the slot or None, why it never ran: '' when it did)."""
    from .. import targeted

    def say(line: str) -> None:
        with log.open("a", encoding="utf-8", newline="\n") as f:
            f.write(f"brain test: {line}\n")
    try:
        slot = _take(args, top, deadline if args.slot_wait is None else min(args.slot_wait, deadline), say)
    except _NoSlot as exc:
        say(str(exc))
        return 124, True, None, f"waited for a test slot: {exc}"
    with slot:
        rc, stopped = targeted.run_logged(top, tests, log, max(1.0, deadline - slot.took), args.python,
                                          _workers(args, slot), extra, said=deadline)
    return rc, stopped, slot, ""


def _verdict(args, sel, top: Path) -> int:
    """--verdict: the selection and pytest's whole output in a log file, the run blocking until the deadline, three
    lines out (brain.verdict.test_lines)."""
    from .. import targeted, verdict
    tests = sel.suite if args.strict and not sel.complete else sorted(sel.tests)
    extra = _extra(args)
    deadline = DEADLINE if args.deadline is None else args.deadline
    log = Path(args.log).resolve() if args.log else \
        verdict.run_folder("test", f"{top.name}-{sel.head[:8]}") / "pytest.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("\n".join(targeted.lines(sel, limit=10 ** 6)) + "\n", encoding="utf-8", newline="\n")
    rc, stopped, slot, waited = _logged_in_slot(args, top, tests, log, deadline, extra) if tests \
        else (0, False, None, "")
    led = targeted.record(sel, "strict" if args.strict else "shadow", len(tests), rc)
    widened = not sel.complete and not args.strict
    with log.open("a", encoding="utf-8", newline="\n") as f:
        f.write(f"\nrecorded in {led}" + ("; shadow mode: the selection widened, the CI runs the whole suite"
                                          if widened else "") + "\n")
    summary = verdict.pytest_summary(log.read_text(encoding="utf-8", errors="replace"))
    again, rerun = _next(args, top, tests, summary)
    slept = int(slot.waited) if slot is not None else 0
    notes = [n for n in ("widened: the CI runs the whole suite" if widened else "",
                         waited or (f"{slept} s waited for a test slot" if slept else "")) if n]
    lines = verdict.test_lines(rc, stopped, deadline, summary, log, len(tests),
                               again if stopped else rerun, "brain gate (or git push)", "; ".join(notes))
    if args.json:
        _print_json({**sel.to_json(), "ran": len(tests), "rc": rc, "stopped": stopped, "log": log.as_posix(),
                     "counts": summary.counts, "failed": summary.failed, "verdict": lines,
                     "slot": slot.to_json() if slot is not None else None})
    else:
        print("\n".join(lines))
    return rc


def _next(args, top: Path, tests: list[str], summary) -> tuple[str, str]:
    """(the command that runs the selection again, the one that runs the failed tests again)."""
    import posixpath

    from .. import targeted
    runs = targeted.commands(top, tests, args.python, args.workers) if tests else []
    where = f" (in {posixpath.relpath(runs[0][0].as_posix(), top.as_posix())})" if len(runs) == 1 else \
        " (in the folder of the pytest run that names it in the log)" if runs else ""
    again = _again(args)
    if not summary.failed:
        return again, f"read the log, fix, then {again}"
    return again, f"python -m pytest {' '.join(summary.failed[:3])}{where}, fix, then {again}"


def _again(args) -> str:
    """This run's own command line (its repo, map, scope, interpreter, workers and pytest arguments), to run it
    again; --deadline and --log left out (the next run picks its own)."""
    import shlex

    def q(value: str) -> str:
        return shlex.quote(str(value).replace("\\", "/"))
    parts = ["brain test --changed", *([q(args.changed)] if args.changed else [])]
    parts += [f"--repo-dir {q(args.repo_dir)}"] if args.repo_dir else []
    parts += [f"--map {q(args.map)}"] if args.map else []
    parts += [f"--inert {q(g)}" for g in args.inert or ()]
    parts += ["--strict"] if args.strict else []
    parts += [f"--python {q(args.python)}"] if args.python else []
    parts += [f"-n {q(args.workers)}"] if args.workers else []
    parts.append("--verdict")
    extra = _extra(args)
    parts += ["--", *map(q, extra)] if extra else []
    return " ".join(parts)


def _report(args, sel, tests: list[str], rc: int, slot=None) -> None:
    """The run's line in the shadow ledger, and what it means."""
    from .. import targeted
    led = targeted.record(sel, "strict" if args.strict else "shadow", len(tests), rc)
    if not tests:
        print("brain test: no test module to run", file=sys.stderr)
    if not sel.complete and not args.strict:
        print(f"brain test: shadow mode: the whole suite is the answer; the CI runs it before the merge "
              f"(--strict runs it here); recorded in {led}", file=sys.stderr)
    if args.json:
        _print_json({**sel.to_json(), "ran": len(tests), "rc": rc,
                     "slot": slot.to_json() if slot is not None else None})


def register(sub, ctx) -> None:
    t = sub.add_parser("test", help="the targeted tests: the test modules a change touches, by the coverage map, run "
                                    "first; missing or stale evidence widens to the whole suite (shadow mode)")
    t.add_argument("--changed", nargs="?", const="", default=None, metavar="BASE",
                   help="the change from merge-base(HEAD, BASE or the default branch) to the working tree")
    t.add_argument("--repo-dir", metavar="D", help="the repo changed (default: the current folder)")
    t.add_argument("--map", metavar="FILE", help="a coverage summary (brain coverage --json) instead of the store's")
    t.add_argument("--inert", action="append", default=[], metavar="GLOB",
                   help="changed paths no test reads (repeatable): left out of the selection")
    t.add_argument("--list", action="store_true", help="print the selection, run nothing")
    t.add_argument("--json", action="store_true", help="the selection (and the run) as JSON")
    t.add_argument("--strict", action="store_true", help="run the whole suite when the answer widens")
    t.add_argument("--python", default="", help="the Python that runs the tests (default: this one)")
    t.add_argument("-n", dest="workers", default="", help="pytest-xdist workers (auto, 8...)")
    t.add_argument("--verdict", action="store_true",
                   help="pytest's whole output to a log file, the run blocking until its deadline, three lines out "
                        "(passed, the failed test ids, the next command)")
    t.add_argument("--deadline", type=_seconds, metavar="S",
                   help=f"--verdict: stop the run after S seconds (default {int(DEADLINE)}), exit 124")
    t.add_argument("--log", metavar="FILE", help="--verdict: the log file (default: <temp>/brain-test/<run>/pytest.log)")
    t.add_argument("--slot-wait", type=_seconds, metavar="S",
                   help=f"the wait for the machine's test workers at most (default {int(SLOT_WAIT)} s; with --verdict "
                        "it counts in the deadline), then exit 124")
    t.add_argument("--slots", action="store_true",
                   help="the machine's test-worker pool and who holds each slot (session, pid, start), run nothing")
    t.add_argument("pytest_args", nargs="*", metavar="-- PYTEST ARGS", help="passed to pytest")


def _seconds(text: str) -> float:
    import argparse
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r}: a number of seconds") from None
    if not value > 0 or value != value or value == float("inf"):
        raise argparse.ArgumentTypeError(f"{text!r}: a positive number of seconds")
    return value

