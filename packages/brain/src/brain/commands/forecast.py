"""``brain forecast``: when each milestone and the whole backlog will be done: p10-p90 from a Monte Carlo of futures,
under the honesty bar (zero token).
"""

from __future__ import annotations

import sys
from pathlib import Path

from .. import cost, forecast, forecast_joint, usage, whatif
from ._common import _scope, _whole

ORDER = 180   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 530   # its usage lines' place in brain --help's epilog
CHAINS = "\0every"   # --critical alone: every group's chain
USAGE = """\
  brain forecast [--project P | --all | --scope NODE] [--runs N] [--seed S] [--items] [--critical [M]] [--no-scan] [--json]
                 [--what-if CHANGE]... [--scenario NAME]
                 when each milestone
                 and the whole backlog will be done: a Monte Carlo of futures (a shared estimate error from the
                 backtests, a lognormal per item from its p25-p75, the capacity of past days, the proposals' keep rate,
                 the owner's answer and action delays, the gates written on the nodes (props.gate: calendar, count,
                 external, hardware, go_nogo; docs/gates.md), an event-queue scheduler by priority, order, then the
                 default score; an alert when an item's p80 passes its due date), p10-p90
                 under the honesty bar: uncalibrated until 5 reached milestones are judged, no date beyond 6 weeks,
                 none for a backlog that grows faster than it empties, the deferred items and the inflow apart; --items
                 per item p10 . p50 . p80 . p90; --critical each group's critical chain (the items whose ends set
                 its finish in the most futures, each with its criticality index: the share of futures in which it
                 lies on that chain; capacity- or dependency-bound), --critical M one milestone's (an id, its short
                 name, backlog or -) with its items' index, start and end; --json reproducible (seed, input digests,
                 code version; per item its start, hours and critical, per group its chain, the past of the done and
                 doing items); every run keeps <BRAIN_HOME>/forecast/<project>/latest.json (brain status --quick
                 reads it); --scope NODE (a scope-tree node that holds several projects, global included): its
                 projects simulated together in one run (one capacity, one order, an item that waits on another
                 project's open item dated after it), each project's range from the same futures, kept in
                 <BRAIN_HOME>/forecast/@scope/<node>/latest.json; --all stays each project alone;
                 --what-if CHANGE (repeatable): what a change of plan would move, the same 300 futures with and
                 without it, each milestone's difference (ITEM=P0, ITEM*0.5, drop ITEM or a milestone, capacity*1.5,
                 lanes+1); --scenario NAME one saved in the cockpit; no item is changed and latest.json is not written
"""


def cmd_forecast(args, root: Path) -> int:
    """brain forecast (brain.forecast): the project here or --project's, or each project with --all (each alone:
    --scope on a node that holds several simulates them together, brain.forecast_joint); each run keeps
    latest.json."""
    if args.runs < 1:
        raise SystemExit("brain forecast: --runs needs one future at least")
    projs = _scope(args, root)
    led = cost.load(projs, root, refresh=not args.no_scan)
    now = usage.now_utc()
    if args.what_if or args.scenario:   # one project's: refused on a node that holds several
        return _what_if(args, projs, led, now)
    if getattr(args, "scope", None) and len(projs) > 1:
        return _joint(args, projs, led, now)
    out = _each(args, projs, led, now)
    if args.json:
        print(forecast.as_json(out[0] if len(out) == 1 and not args.all else out))
    elif args.critical is not None and out:
        return _critical(out, None if args.critical == CHAINS else args.critical)
    else:
        print("\n\n".join("\n".join(forecast.render(res, args.items)) for res in out))
    return 0 if out else 1


def _what_if(args, projs, led, now) -> int:
    """--what-if, --scenario: one project's forecast with and without the changes over the same futures
    (brain.whatif); nothing is kept."""
    if len(projs) != 1:
        print("brain forecast: --what-if and --scenario take one project (--project P)", file=sys.stderr)
        return 2
    from .. import cockpit
    p = projs[0]
    try:
        saved = whatif.scenario(cockpit.settings().get("scenarios"), p.name, args.scenario) if args.scenario else []
        res = whatif.compare(forecast.gather(p, led, now), [*saved, *args.what_if],
                             args.runs if args.runs != forecast.RUNS else whatif.RUNS, args.seed)
    except (whatif.ChangeError, forecast.ForecastError) as exc:
        print(f"brain forecast {p.name}: {exc}", file=sys.stderr)
        return 2
    print(forecast.as_json(res) if args.json else "\n".join(whatif.lines(res)))
    return 0


def _joint(args, projs, led, now) -> int:
    """--scope on a node that holds several projects: one simulation of them all (brain.forecast_joint), kept in
    <BRAIN_HOME>/forecast/@scope/<node>/latest.json."""
    try:
        res = forecast_joint.run(forecast_joint.gather(args.scope_node, projs, led, now), args.runs, args.seed)
    except forecast.ForecastError as exc:
        print(f"brain forecast --scope {args.scope}: {exc}", file=sys.stderr)
        return 1
    forecast_joint.save(res)
    if args.json:
        print(forecast.as_json(res))
    elif args.critical is not None:
        code = _critical([res], None if args.critical == CHAINS else args.critical)
        if away := forecast_joint.away_lines(res):   # the chains are part of the scope's
            print("\n".join(away), file=sys.stderr)
        return code
    else:
        print("\n".join(forecast.render(res, args.items) + forecast_joint.lines(res)))
    return 0


def _each(args, projs, led, now) -> list[dict]:
    """Each project's forecast, alone, kept in its latest.json; one that cannot be forecast is said and left out."""
    out = []
    for p in projs:
        if not p.root.is_dir():
            print(f"brain forecast {p.name}: its folder is not on this machine", file=sys.stderr)
            continue
        try:
            res = forecast.forecast(p, cost.Ledger(led.rows, [p]) if len(projs) > 1 else led, now, runs=args.runs,
                                    seed=args.seed)
        except forecast.ForecastError as exc:
            print(f"brain forecast {p.name}: {exc}", file=sys.stderr)
            continue
        forecast.save(res)
        out.append(res)
    return out


def _critical(out: list[dict], ref: str | None) -> int:
    """--critical: each forecast's chains; with a milestone, the projects that have it (none of them: exit 2)."""
    text = []
    for res in out:
        try:
            text.append("\n".join(forecast.critical_lines(res, ref)))
        except forecast.ForecastError as exc:
            print(f"brain forecast {res['project']}: {exc}", file=sys.stderr)
    if not text:
        return 2
    print("\n\n".join(text))
    return 0


def register(sub, ctx) -> None:
    fo = sub.add_parser("forecast", help="when each milestone and the whole backlog will be done: p10-p90 from a Monte "
                                         "Carlo of futures, under the honesty bar (zero token)")
    fo.add_argument("--all", action="store_true", help="every registered project, each alone")
    fo.add_argument("--scope", help="the projects of a node's subtree in the scope tree (brain scopes), simulated "
                                     "together when it holds several: an id, a path of ids, global, . or ..")
    fo.add_argument("--runs", type=_whole, default=forecast.RUNS, help=f"futures (default {forecast.RUNS})")
    fo.add_argument("--seed", type=int, default=forecast.SEED, help=f"the draws' seed (default {forecast.SEED}): the "
                                                                    "same inputs and seed give the same numbers")
    fo.add_argument("--items", action="store_true", help="each item's p10 . p50 . p80 . p90, and why the others are "
                                                         "not dated")
    fo.add_argument("--critical", nargs="?", const=CHAINS, metavar="MILESTONE",
                    help="each group's critical chain and its items' criticality index (the share of futures in "
                         "which each lies on it); with a milestone (an id, its short name, backlog or -): its chain "
                         "and every item's index, start and end; --json keeps the whole result")
    fo.add_argument("--what-if", action="append", default=[], metavar="CHANGE",
                    help=f"what a change would move, over the same futures: {whatif.GRAMMAR} (repeatable); nothing is "
                         "written")
    fo.add_argument("--scenario", metavar="NAME", help="the changes saved under that name in the cockpit (w on its "
                                                       "Milestones tab)")
    fo.add_argument("--no-scan", action="store_true", help="read the token ledger as it is, without scanning the "
                                                          "transcripts that changed")
    fo.add_argument("--json", action="store_true", help="the result with its seed, input digests and code version")


run = cmd_forecast
