"""``brain next``: what comes next, from the graph's waves at zero token (brain.waves): the current wave, its
quick wins, its carried items first, then its startable items, each group ranked (brain.ranking), what waits on the
owner, the first round of its lots (brain.lots, brain wave plan), then the next wave.
"""

from __future__ import annotations

import json
from pathlib import Path

from .. import ageing, lots, nextrelease, planclaims, priorities, queue, reviewowed, waves
from ._common import _project, _repos, _store

ORDER = 56   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 56   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain next [--explain] [--json]   the current wave (the lowest release not closed): its quick wins (size S, high
                 value) first, its quick-win slot (a fifth of its places: what fills it, the candidates outside the
                 wave while a place is free), its items carried from an earlier wave, then those that can start, what waits on {owner}
                 (props.open, external_blocker, pending DDRs), the other open ones, the first round of its lots (brain
                 wave plan), then the next wave; zero token, from the graph (its view: plan_graph.md). Each group is
                 ranked by {owner}'s priority (confirmed before proposed), then {owner}'s order (props.order), then
                 value over effort (WSJF: the value derived from the features delivered, a milestone moved and the
                 items unblocked, or props.value high|medium|low with props.value_reason; the effort from
                 props.size); an open P2 or P3 climbs a quarter of a band per full week of age beyond 14 days, one
                 band at most and never past a P1 (its age from props.created, else its node's first commit; the
                 planner's lots stay unaged: brain.ageing; --json: ageing); --explain: each score's parts, its
                 ageing (aged 30 d (created 2026-11-11): P3 -> band 2.5) and the values {owner} set (brain.ranking); the
                 release forecast: whether the current wave ships as the patch it is named for or as a minor (from a
                 tag 1.0.0 on, or a major), the
                 first PR that tipped it and why (release_check --preview of the engine checkout's origin/main,
                 brain.nextrelease; advisory); the items merged but not closed (brain wave close-merged's mapping,
                 git only) count done, said in one line, those still holding work kept open; the lots without the
                 hot files by history (brain wave plan reads them); last, the lane of the priorities proposed and
                 not validated (by level, the first ones: brain item priority validates them; --json: proposals);
                 with claims on (config.json coordination.claims, brain claims), an item another worker holds is
                 skipped and listed as claimed (seat, lot, until when), a stale claim named with its --break line,
                 claims that cannot be read said (the plan degraded; --json: claims); the PRs merged without their
                 review round (brain review-owed; --json: review_owed); last, the questions sessions
                 asked {owner} in the last 7 days, live or archived, still unanswered (brain.asks; --json:
                 session_asks)
"""


def _merged(pl: waves.Plan, repos: list) -> tuple[dict, dict]:
    """The current wave's items merged but not closed (brain.lots.merged_of): counted done in brain next too."""
    pend = waves.pending_waves(pl)
    if not pend or not repos:
        return {}, {}
    return lots.merged_of(pl, pend[0], repos)   # a repo git cannot read is skipped there, its items open


def _lots(args, root: Path, store: Path, rep: dict, merged: tuple[dict, dict], view: planclaims.View):
    """The current wave's plan (brain.lots, with the merged items and the claims already read), None without a
    current wave or when it cannot be cut. No repo is passed: the hot files by history (brain.lots.history_hot, one
    ``git log --numstat`` a repo, tens of seconds on a planning repo) are brain wave plan's, not this summary's."""
    if rep["current"] is None:
        return None
    try:
        return lots.plan(store, root, rep["current"]["id"], _name(args, root), merged=merged, claims=view)
    except Exception:   # noqa: BLE001 - the lots are a summary: brain next prints the waves whatever they say
        return None


def _name(args, root: Path) -> str:
    try:
        return _project(args, root).name
    except SystemExit:
        return ""


def cmd_next(args, root: Path) -> int:
    store = _store(args, root)
    repos = [(r.name, r.path) for r in _repos(args, root)]
    view = planclaims.read(root, store, _name(args, root))   # off at one seat: nothing read (wi-brain-claims-planner)
    pl = planclaims.mark(waves.load(store, root), view)
    merged = _merged(pl, repos)
    # the priorities proposed, to validate (wi-brain-priority-proposal): unaged, read before the ageing below, which
    # ``as_done`` may apply to this same plan
    lane = priorities.rows(pl.nodes, pl.ranker)
    counted = lots.as_done(pl, merged[1])
    ages = ageing.read(store, counted.nodes)   # its P2 and P3 items climb by their age (wi-brain-next-ageing)
    rep = waves.next_report(counted.aged(ages))
    wp = _lots(args, root, store, rep, merged, view)
    fc = nextrelease.forecast([path for _, path in repos]) if rep["current"] is not None else None
    owed = reviewowed.rows(pl.nodes)   # merged without their review round (wi-brain-post-merge-review-queue)
    asked = queue.session_asks(queue.DAYS)   # the sessions' unanswered questions (wi-brain-queue-session-asks)
    if args.json:
        print(json.dumps(rep | {"lots": wp.as_dict() if wp else None, "forecast": fc, "merged": merged[0] or None,
                                "proposals": lane, "claims": view.as_dict(), "session_asks": asked,
                                "ageing": ages.as_dict(), "review_owed": owed}, indent=2,
                         ensure_ascii=False))
    else:
        out = waves.render_next(rep, explain=args.explain)
        if rep["current"] is not None:   # under the current wave's head
            out[1:1] = [f"  {line}" for line in nextrelease.lines(fc, rep["current"]["release"])
                        + _merged_line(merged[0]) + view.lines(lots.open_of(counted, rep["current"]["id"]))]
        at = next((k for k, line in enumerate(out) if line.startswith("Next:")), len(out))
        line = priorities.lane_line(lane, rep["owner"])
        skipped = [f"ageing: no birth day from git ({ages.skipped}); the items without props.created do not age"] \
            if args.explain and ages.skipped else []
        print("\n".join(out[:at] + (lots.summary(wp) if wp else []) + out[at:] + ([line] if line else [])
                        + skipped + reviewowed.lines(owed) + asks_lines(asked, rep["owner"])))
    return 0


def asks_lines(asked: list[dict], owner: str, first: int = 3) -> list[str]:
    """The sessions' questions to the owner still unanswered, counted, the oldest ``first`` named ([] when none)."""
    if not asked:
        return []
    out = [f"Sessions waiting on {owner}'s answer ({len(asked)}, last {queue.DAYS} d; brain queue lists them):"]
    for a in asked[:first]:
        who = a.get("title") or a.get("host_id") or a["session"][:8]
        out.append(f"  {a['id']} {a.get('at', '')[:10]} {who}{' (archived)' if a.get('archived') else ''}: "
                   f"{' '.join(str(a.get('text') or '').split())[:120]}")
    return out


def _merged_line(m: dict) -> list[str]:
    m = m or {}
    items = m.get("items") or {}
    out = [f"merged, to close ({len(items)}), counted done: {', '.join(items)} "
           f"({lots.close_advice(m['release'], lots.all_kept(m))})"] if items else []
    return out + lots.kept_lines(m)


def register(sub, ctx) -> None:
    nx = sub.add_parser("next", help=f"the current wave: carried items first, then startable ones, what waits on "
                                     f"{ctx.who}, then the next wave (zero token)")
    nx.add_argument("--json", action="store_true", help="the data, as JSON")
    nx.add_argument("--explain", action="store_true", help="each carried and startable item's score: value (its "
                                                           "parts, or the owner's props.value) over effort (its size), "
                                                           "and the band its age lifts it (brain.ageing)")


run = cmd_next
