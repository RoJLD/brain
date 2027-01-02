"""``brain next``: what comes next, from the graph's waves at zero token (brain.waves): the current wave, its
quick wins, its carried items first, then its startable items, each group ranked (brain.ranking), what waits on the
owner, the first round of its lots (brain.lots, brain wave plan), then the next wave, then the items that just became
free to start (brain.ready). ``--all`` and ``--scope REF``: every project in one table and the open items of all of
them in one order (brain.backlog).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .. import (ageing, deaditems, faults, hosted, lots, nextrelease, ownerwaits, planclaims, priorities, projects,
                queue, ready, releasedeps, reviewowed, typologies, waves)
from ._common import _kinds, _plan_scope, _project, _whole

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
                 git only) count done, said in one line, those still holding work kept open, as are the life
                 items, left to their owner (an unreadable typology catalog or a bad repos: entry: every merged item
                 counts open, said on stderr; --json: errors); the lots without the hot files by history (brain wave
                 plan reads them);
                 last, the lane of the priorities proposed and not validated (by level, the first ones: brain
                 item priority validates them; --json: proposals);
                 with claims on (config.json coordination.claims, brain claims), an item another worker holds is
                 skipped and listed as claimed (seat, lot, until when), a stale claim named with its --break line,
                 claims that cannot be read said (the plan degraded; --json: claims); the PRs merged without their
                 review round (brain review-owed; --json: review_owed); the open items, in a wave or in none, that look
                 finished, shown and never closed here: delivered, to close (the release their blocker waits for,
                 its start shown, is pinned and holds the PR they record, or that PR is merged and they wait on
                 nothing; one doubt keeps an item out), then to look at (a brainstorm whose answers are recorded, a
                 parent whose props.lots are all closed: as often wrong as right; none with props.left)
                 (brain.deaditems; --json: delivered, look_at);
                 last, the questions sessions
                 asked {owner} in the last 7 days, live or archived, still unanswered (brain.asks; --json:
                 session_asks); the items, in a wave or in none, whose last prerequisite was met in the last 3 days
                 (brain.ready; --json: ready). A prerequisite another store holds is read there, and one merged in the
                 engine is met only once the release the brain pins holds it (brain.releasedeps; --json: gate), but
                 for an item of the engine itself. A hosted project (backlog: in the registry, brain.hosted): its
                 slice of its host's store, its waves the host's (it points at brain --project <host> next), the
                 scope its first line (--json: scope, host); its lots those of its open items in no wave (brain wave
                 plan --open, its merges read the same way) when the current wave holds none of them; its priority
                 lane and its review debts its own; a bad repos: entry of a project of its chain: what merged in that
                 project's repos alone counts open
  brain next --all | --scope REF [--top N] [--explain] [--json]   every project of the registry (or of a node's
                 subtree in the scope tree, brain scopes) in one table: its open wave, its open items startable,
                 doing, blocked, waiting on {owner} or claimed, and its next ones; a project whose items live in
                 another store counts those and says where, a read-only one says so. Then the waves by scope:
                 each project plans its own (brain --project P wave add, plan, close), and every node of the tree
                 with projects below it adds up their open waves, an item once, computed and never a second plan
                 (--json: scopes). Then the whole backlog, a wave or
                 none, in four groups, the first N (5) items to take of each: small with a large effect, medium with a
                 large effect, large ones (one at a time), everything else. A large effect: P0 or P1, or P2 that frees
                 5 open items or more in every store, directly or through others; an item without a size counts as M,
                 marked unsized; what waits on {owner} is marked, never hidden. --explain: each part of an item's
                 place; --json: the whole order (next-all/v1, docs/next-all.md)
"""


def _unread(exc: Exception) -> str:
    return f"the merged items could not be read ({exc}): they count open"


def _unread_repo(why: str) -> str:
    return f"the merges of a project's repos could not be read ({why}): what merged there counts open"


def _repos(args, root: Path, pl: waves.Plan, errors: list[str]) -> list[projects.Repo]:
    """The project's repos, for the current wave's merges and forecast: none, and nothing said, without a pending wave;
    none when they cannot be resolved (a bad ``repos:`` entry, a production checkout on another drive), said in
    ``errors``."""
    if not waves.pending_waves(pl):
        return []
    try:
        return projects.repos_of(_project(args, root))
    except ValueError as exc:   # a RepoError is one
        errors.append(_unread(exc))
        return []


def _every_repo(args, root: Path, scope) -> list[tuple[str, Path]]:
    """The repos (name, path) an open item's pull request may name: the project's, a wave pending or not, then every
    registered project's (a store holds the items of the projects it hosts); one whose repos cannot be resolved is
    left out, what merged there is not said."""
    def of(read) -> list[tuple[str, Path]]:
        try:
            return [(r.name, r.path) for r in read()]
        except (ValueError, OSError, SystemExit):
            return []
    own = of(lambda: scope.repos if scope.hosted else projects.repos_of(_project(args, root)))
    return own + [r for p in projects.load(root).values() for r in of(lambda p=p: projects.repos_of(p))]


def _may_show(groups: list[list[dict]], nodes: dict[str, dict], store: Path, root: Path) -> list[list[dict]]:
    """The rows of each group this caller may be shown (brain.neighbours.shown: no item of the personal sphere in an
    agent's session); none when that cannot be told. Nothing is loaded for no row."""
    if not any(groups):
        return groups
    from .. import neighbours
    try:
        may = neighbours.shown(store, root)
    except Exception:  # noqa: BLE001 - a doubt shows nothing, and never fails the command
        may = None
    return [[r for r in rows if may and may(nodes[r["id"]])] for rows in groups]


def _typed(scope, root: Path, repos: list, errors: list[str]) -> tuple[list, object]:
    """(the repos whose merges are read, what the items' typologies are read with): a typology catalog that cannot be
    read (a broken install) reads no merge, said in ``errors``: no telling which are their owner's to close."""
    if not repos:
        return [], None
    try:
        return repos, _kinds(scope, root)
    except ValueError as exc:
        errors.append(_unread(exc))
        return [], None


def _merged(pl: waves.Plan, repos: list, kinds) -> tuple[dict, dict]:
    """The current wave's items merged but not closed (brain.lots.merged_of): counted done in brain next too."""
    pend = waves.pending_waves(pl)
    if not pend or not repos:
        return {}, {}
    return lots.merged_of(pl, pend[0], repos, kinds)   # a repo git cannot read is skipped there, its items open


def _lots(scope, root: Path, rep: dict, merged: tuple[dict, dict], view: planclaims.View, gate, pl, repos, kinds):
    """The current wave's plan (brain.lots, with the merged items and the claims already read), None without a
    current wave or when it cannot be cut; for a hosted slice whose items the current wave does not hold, the plan of
    its open items in no wave (brain wave plan --open, its merges read as that command reads them). No repo is passed:
    the hot files by history (brain.lots.history_hot, one ``git log --numstat`` a repo, tens of seconds on a planning
    repo) are brain wave plan's, not this summary's."""
    open_ = scope.hosted and not (rep["current"] or {}).get("open")
    if rep["current"] is None and not open_:
        return None
    try:
        return lots.plan(scope.store, root, "" if open_ else rep["current"]["id"], scope.project,
                         merged=lots.open_merged(pl, repos, kinds) if open_ else merged, claims=view, gate=gate,
                         scope=scope, open_=open_)
    except Exception:   # noqa: BLE001 - the lots are a summary: brain next prints the waves whatever they say
        return None


def cmd_all(args, root: Path) -> int:
    """``brain next --all`` and ``--scope REF`` (brain.backlog)."""
    from .. import backlog, scopes
    from .scopes import here
    if args.all and args.scope or getattr(args, "project", None) or getattr(args, "store", None):
        raise SystemExit("brain: --scope, --project, --store or --all: one of them")
    if not projects.load(root):
        raise SystemExit(f"brain: --all and --scope need the project registry ({projects.REGISTRY}; $BRAIN_PROJECTS "
                         "or $CLAUDE_BRAIN_DIR)")
    try:   # a node that holds read-only projects alone has its rows too: not brain.scopes.select
        node = scopes.resolve(scopes.load(root), args.scope or scopes.GLOBAL, here(root))
    except scopes.ScopeError as exc:
        raise SystemExit(f"brain: {exc}") from None
    data = backlog.read(root, node).as_dict(faults.now().date())
    if args.json:
        print(json.dumps(data, indent=1, ensure_ascii=False))
    else:
        print("\n".join(backlog.render(data, args.top, args.explain)))
    return 0


def cmd_next(args, root: Path) -> int:
    if args.all or args.scope:
        return cmd_all(args, root)
    scope = _plan_scope(args, root)   # the project's slice: its own store, or its host's filtered (brain.hosted)
    if scope.hosted and scope.root:   # a hosted slice reads its host's records
        root = scope.root
    store = scope.store
    # off at one seat: nothing read (wi-brain-claims-planner); a hosted slice's claims are its host's
    view = planclaims.read(root, store, scope.owner)
    gate = releasedeps.read(root)
    pl = ready.link(planclaims.mark(waves.load(store, root), view), root, store, gate)
    scope.narrow(pl)
    # why the merged items were not read, on stderr and in --json (as brain next --all's)
    errors = [_unread_repo(why) for why in scope.unread] if scope.hosted else []   # its other repos are read
    # a hosted slice's repos with no wave pending too: its open items' merges are read then
    own = scope.repos if scope.hosted else _repos(args, root, pl, errors)
    repos = [(r.name, r.path) for r in own]
    # the merges are read in the repos of the projects the store hosts too, as brain wave plan reads them
    every, unread = hosted.with_guests(own, store, root, sliced=scope.hosted) \
        if scope.hosted or waves.pending_waves(pl) else (own, [])
    errors += [_unread_repo(why) for why in unread if why not in scope.unread]
    read, kinds = _typed(scope, root, [(r.name, r.path) for r in every], errors)
    merged = _merged(pl, read, kinds)
    for line in errors:
        print(f"brain next: {line}", file=sys.stderr)
    # the priorities proposed, to validate (wi-brain-priority-proposal): unaged, read before the ageing below, which
    # ``as_done`` may apply to this same plan
    mine = hosted.own_nodes(pl)   # a hosted slice's own items: its lane and its review debts
    lane = priorities.rows(mine, pl.ranker)
    counted = lots.as_done(pl, merged[1])
    free = ready.rows(counted, faults.now().date())
    ages = ageing.read(store, counted.nodes)   # its P2 and P3 items climb by their age (wi-brain-next-ageing)
    rep = waves.next_report(counted.aged(ages)) | {"host": scope.owner if scope.hosted else ""}
    wp = _lots(scope, root, rep, merged, view, gate, pl, read, kinds)
    fc = nextrelease.forecast([path for _, path in repos]) if rep["current"] is not None else None
    owed = reviewowed.rows(mine)   # merged without their review round (wi-brain-post-merge-review-queue)
    named = set(merged[0].get("items") or {})  # « merged, to close », under the wave's head, says those already
    whose = kinds or typologies.Kinds(scope.lifecycle)   # kinds is None when no merge was read
    done = deaditems.delivered(mine, gate, lambda: _every_repo(args, root, scope), whose, pl.nodes,
                               named | deaditems.waiting(pl, root), rep["owner"], ownerwaits.names(root))
    maybe = deaditems.look_at(mine, named | {r["id"] for r in done} | {i for i in mine if pl.held(i)}, whose, pl.nodes)
    done, maybe = _may_show([done, maybe], mine, store, root)
    asked = queue.session_asks(queue.DAYS)   # the sessions' unanswered questions (wi-brain-queue-session-asks)
    if args.json:
        print(json.dumps(rep | {"lots": wp.as_dict() if wp else None, "forecast": fc, "merged": merged[0] or None,
                                "proposals": lane, "claims": view.as_dict(), "session_asks": asked,
                                "ageing": ages.as_dict(), "review_owed": owed, "ready": free,
                                "delivered": done, "look_at": maybe, "gate": gate.as_dict(), "errors": errors,
                                "scope": scope.as_dict()}, indent=2, ensure_ascii=False))
    else:
        out = waves.render_next(rep, explain=args.explain)
        if rep["current"] is not None:   # under the current wave's head
            out[1:1] = [f"  {line}" for line in nextrelease.lines(fc, rep["current"]["release"])
                        + _merged_line(merged[0]) + view.lines(lots.open_of(counted, rep["current"]["id"]))]
        out[:0] = [scope.line()] if scope.line() else []
        at = next((k for k, line in enumerate(out) if line.startswith("Next:")), len(out))
        line = priorities.lane_line(lane, rep["owner"])
        skipped = [f"ageing: no birth day from git ({ages.skipped}); the items without props.created do not age"] \
            if args.explain and ages.skipped else []
        print("\n".join(out[:at] + (lots.summary(wp) if wp else []) + out[at:] + ([line] if line else [])
                        + skipped + reviewowed.lines(owed) + deaditems.lines(done, maybe, gate.pin)
                        + asks_lines(asked, rep["owner"]) + ready.lines(free) + gate.lines()))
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
           f"({lots.advice_of(m)})"] if items else []
    return out + lots.kept_lines(m)


def register(sub, ctx) -> None:
    nx = sub.add_parser("next", help=f"the current wave: carried items first, then startable ones, what waits on "
                                     f"{ctx.who}, then the next wave (zero token)")
    nx.add_argument("--all", action="store_true", help="every project of the registry in one table, then the first "
                                                       "items to take of all of them, by size and effect")
    nx.add_argument("--scope", help="the same for a node's subtree in the scope tree (brain scopes): an id, a path of "
                                    "ids, global (= --all), . or ..")
    nx.add_argument("--top", type=_whole, default=5, metavar="N", help="with --all or --scope: how many items of "
                                                                         "each group the text lists (default 5; "
                                                                         "--json: all)")
    nx.add_argument("--json", action="store_true", help="the data, as JSON")
    nx.add_argument("--explain", action="store_true", help="each carried and startable item's score: value (its "
                                                           "parts, or the owner's props.value) over effort (its size), "
                                                           "and the band its age lifts it (brain.ageing)")


run = cmd_next
