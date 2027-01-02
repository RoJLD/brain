"""``brain wave``: the waves, milestones of kind wave whose id carries no version (wave-sN) and whose release is a
computed label: a new one, the closure its version PR makes (props.shipped_as), the closure check, the rename of a
legacy wave-X.Y.Z, the import of the items' free-text props.wave (brain.waves), the plan of its lots (brain.lots).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .. import (
    closemerged,
    config,
    graph,
    hosted,
    lessons,
    lots,
    nextrelease,
    placement,
    planclaims,
    projects,
    propose,
    typologies,
    update,
    waveclose,
    waveimport,
    waverename,
    waveretro,
    waves,
)
from ._common import _hosted_refused, _kinds, _plan_scope, _project, _store
from ._common import _repos as _project_repos

PLANNING = ("plan", "propose", "placements")   # the subcommands that read a project's slice (brain.hosted)

ORDER = 55   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 55   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain wave add [X.Y.Z] [--parent MS] [--week W] [--title T]   a new wave wave-sN (a Milestone of kind wave; its id
                 is its place and carries no version), part of a milestone or an era; its release is computed, the
                 next patch after the last wave's (X.Y.Z, when given, must be it; a store's first wave names it); its
                 items join it by part_of (brain item link)
  brain wave close X.Y.Z [--carry-to X.Y.Z] [--drop ID]... [--write]   the version PR closes its wave (the wave of
                 that release, or the current one when the release jumped to the next minor or major): each open item
                 carried by name to a later wave (props.carried_to; a new wave-sN when none) or dropped, then the wave
                 reached with props.shipped_as X.Y.Z, from which the later waves' releases are computed; without
                 --write, the plan; refused while an open item is neither
  brain wave rename WAVE [NEW] [--write]   a legacy wave-X.Y.Z renamed once to an id without a version (default
                 wave-sN, its place): the YAML values that name it (its id, the edges' from and to, carried_to,
                 carried_via) rewritten in the store's node and edge files, the generated ones too (comments and free
                 text left), a default title « Wave X.Y.Z » made « Wave sN », a pending wave's props.release dropped
                 (its release computed from then on), the old id kept in props.renamed_from (it still resolves; a NEW
                 that is another wave's former id is refused); without --write, what it would rewrite
  brain wave close-merged X.Y.Z [--repo NAME]... [--repo-dir D]... [--since REF] [--until REF] [--write] [--json]
                 the items the PRs merged since the last release tag finish (each by the changelog fragment it added,
                 changes/<item>.md), closed done with --pr "<repo> #N" and their titles as the outcome; without
                 --write, the plan; left open and said: an item with work left (props.left, open, external_blocker, a
                 progress that says « left: », a standing one), one that a PR's title alone names; the wave's open
                 items no merged PR names listed; a revert takes its PR out; the repos of the projects the store hosts
                 read too, from the day the wave before was reached; --write
                 refused while a repo is not read (zero token, git only, as last fetched)
  brain wave check X.Y.Z [--tag vX.Y.Z]   the closure rule alone (release_check.py --store runs it on a version PR,
                 with its last tag): exit 1 while the wave holds an open item neither carried nor dropped, or is not
                 reached yet, or while the wave before it, reached without props.shipped_as (by hand, or by an engine
                 up to 0.5.0), could have shipped as X.Y.Z (record it); --tag, the last release tag, tells it: the
                 wave labelled so shipped as itself, one reached after it ships as X.Y.Z; the line names the wave
                 checked, and how when it ships under another number; then the release
                 forecast of a wave planned as the next patch or minor (from a tag 1.0.0 on, or major): which of
                 them it ships as, the first PR that tipped
                 it and why (release_check --preview of the engine checkout's origin/main; advisory, the exit is the
                 closure rule's)
  brain wave retro WAVE [--repo NAME]... [--repo-dir D]... [--since DAY] [--until DAY] [--seen] [--all] [--json]
                 the close of a wave measured at zero token (brain.waveretro, docs/wave-retro.md): over the PRs merged
                 in its window (from the day the wave before it was reached to its own, or today), the rounds of
                 merging the default branch into each PR's branch and what each resolved (log, graph, generated,
                 registry, doc, code), against the wave before; the hot files and the monolith candidates (a code file
                 resolved in 4+ PRs' rounds); the CHANGELOG rounds and the ADR renumbers; the predicted surfaces of the
                 items delivered against the files their PRs touched (precision, recall); the stale startable items
                 (over 14 days) by priority; the DDRs answered over 7 days ago whose items are still todo; each
                 threshold crossed with the lessons that watch it (props.retro_check), marked seen once per wave with
                 --seen (brain lesson seen); writes nothing else
  brain wave import [--from X.Y.Z] [--write]   the items' free-text props.wave: a wave proposed per release it names
                 (X.Y.Z; --from: the first one, the earlier ones already tagged are listed and left out), the other
                 values listed to place by {owner}; --write creates the waves and their items' part_of edges
  brain wave plan [X.Y.Z | --open] [--where K=V]... [--at-once N] [--workers N] [--hot NAME]... [--include-merged |
                 --no-merged] [--json]   the wave's
                 lots (default: the current wave; --open: the open items in no wave, no release label and no slot;
                 --where repo|module=NAME[,NAME]: only the items whose props name one, exact, every --where holding;
                 a hosted project, backlog: in the registry, planned from its host's store, filtered), at zero token: the items merged but not closed (close-merged's
                 mapping over the repos with a changelog fragment folder, git only) counted done and listed apart,
                 those still holding work (standing, props.left, open, external_blocker) and the life items, left to their
                 owner, kept open (--include-merged keeps them all in the lots, --no-merged reads no PR), then the
                 open items grouped by the files their predicted surface shares (brain collisions', weighted: a
                 strong entry, what the item says it edits, on one side at least; two weak ones, a spec or a
                 module's files, are a possible conflict only), hot files (READMEs, CHANGELOGs,
                 formats.md, FEATURES.md, config.schema.json, changes/, and those the
                 repos' last 100 commits add to most) counted apart, only a code file joining two items (a log,
                 graph YAML, a generated file or a doc counted with the hot files), a lot over the ceiling
                 (config.json wave_plan.max_items 3 and max_points 4: S 1, M 2, L 4, XL 8) or a chain over 3
                 split at its most shared file, each lot with its points and its brief's budget (400k up to
                 2 points, 600k up to 4), the monolith candidates (a code file 4+ items edit) with a split
                 item proposed, an item with no strong entry given its module's last 5 merged PRs' code
                 files (possible conflicts only), a stale S item (over 14 days) carried with a lot that
                 holds its surface, a starvation slot beside the quick-win slot
                 (wave_plan.starvation_share, 0.1) for the oldest startable items, a broad item (over 30 files, a standing debt item) alone and last,
                 in rounds by their depends_on, the lots that unblock the most first, at most a round of: the smaller
                 of the app's working sessions (usage.guard.app_working, 5) and the guard's sessions cap, less the
                 master's; the machine's test-worker pool (usage.guard.test_workers, default the logical processors)
                 over the workers a lot uses (--workers, 4), or N PRs verified at once (--at-once); the starts of one
                 owner message (usage.guard.app_starts_per_message, 10); the cap that binds named, and each lot that
                 waits and why (its prerequisites' lots, a round's cap, the guards or the test workers free now);
                 the predicted conflicts, the hot files shared, the
                 items with no known surface, what the memory guard and the quota forecast say now (with
                 usage.guard.wave_quota: at most max_streams lots a round, and the streams that fit now), the wave's
                 quick-win slot (a fifth of its places for size S and high value: what fills it, the candidates);
                 with claims on (config.json coordination.claims), an item another worker holds in no lot, listed
                 with its seat and lease, a stale claim with its --break line, claims that cannot be read said (the
                 plan degraded); refuses nothing
  brain wave placements [ID]... [--all] [--json]   where each open item may go among the waves, at zero token
                 (brain.placement, docs/placements.md): its props.place (« wave s11; after ID; with ID; own-lot »,
                 format v1), else the placement words of its free text (props.wave_planned, planned_wave, wave_fit,
                 wave, after_1_0, the decided_* answers, track), resolved to wave places: composed (in a pending wave
                 now), pinned, a choice, constrained (earliest, latest, before or after an era's stage, after or with
                 items, its own lot), free, out (owner, later, a trigger), unparsed (listed with its text), none
                 (--all names them); then the questions: a choice, a conflict, a wave or an item named that is not
                 there; each line ends with its props.place form; writes nothing
  brain wave propose [--waves N] [--from WAVE] [--items N] [--points N] [--at-once N] [--no-merged]
                 [--against FILE] [--all] [--json]   the wave composer, at zero token (brain.propose): the N waves
                 (default 3) after WAVE (default the last pending one) drafted from the open items' rank, depends_on,
                 placements (brain wave placements), sizes in points and the capacity (--items, --points, else what
                 the last reached waves closed); the items merged but not closed counted done, a life item left open
                 to its owner (--no-merged: not read); each wave's items, standing batches, lots and rounds (brain
                 wave plan's cutter), doors, size against the capacity and what waits on {owner}; then the eras'
                 due items, the items left out with their reason, the questions (choices, conflicts, pins over capacity
                 or before a prerequisite), the checks and the risks; --against an earlier --json says
                 what moved; writes nothing; a store with no wave drafted from the first place
  A hosted project (its backlog: in the registry, brain.hosted): plan, propose and placements read its slice of its
                 host's store, the host's items its context (propose at the default capacity); --store PATH reads that
                 store instead, the slice's filter kept; the other wave commands, which act on whole waves, refuse it
                 (exit 2) and name the last host of its chain, whose waves they are
"""
DECLARE = {   # what each form does (brain.commands._declare)
    "wave add": {"kind": "write", "expose": "graph"},
    "wave close": {"kind": "read", "flags": {"--write": "write"}, "expose": "graph"},
    "wave rename": {"kind": "read", "flags": {"--write": "write"}, "expose": "graph"},
    "wave close-merged": {"kind": "read", "flags": {"--write": "write"}, "hide": ("--repo-dir",), "expose": "graph"},
    "wave import": {"kind": "read", "flags": {"--write": "write"}, "expose": "graph"},
    "wave check": {"kind": "read", "expose": "graph"},
    "wave plan": {"kind": "read", "expose": "graph"},
    "wave placements": {"kind": "read", "flags": {"--all": "read"}, "expose": "graph"},
    "wave propose": {"kind": "read", "flags": {"--all": "read"}, "hide": ("--against",), "expose": "graph"},
    "wave retro": {"kind": "read", "flags": {"--seen": "write", "--all": "read"}, "hide": ("--repo-dir",),
                   "expose": "graph"},
}


def _ids(values: list[str] | None) -> list[str]:
    return [v.strip() for x in values or [] for v in x.split(",") if v.strip()]


def _close(args, root: Path, store: Path) -> int:
    c = waveclose.close(store, args.version, args.carry_to or "", _ids(args.drop), write=args.write, root=root)
    for i in c.carried:
        print(f"{i}: carried to {args.carry_to} ({c.carry_to})")
    for i in c.dropped:
        print(f"{i}: dropped")
    if c.left:
        print(f"wave {c.release}: not closed, {len(c.left)} open item(s) neither carried nor dropped: "
              f"{', '.join(c.left)} (--carry-to X.Y.Z, or --drop ID)", file=sys.stderr)
        return 1
    if c.created:
        print(f"{c.carry_to}: {'created' if args.write else 'to create'}, beside {c.wave}")
    tail = "written; then brain sync and brain check" if args.write else "not written: --write"
    shipped = f", shipped as {c.shipped_as}" if c.shipped_as and c.shipped_as != c.release else ""
    print(f"wave {c.release} ({c.wave}{shipped}): closes with {c.done} done, {len(c.carried)} carried, "
          f"{len(c.dropped)} dropped; {tail}")
    return 0


def _rename(args, store: Path) -> int:
    r = waverename.rename(store, args.wave, args.new or "", write=args.write)
    for rel, n in r.files.items():
        print(f"{rel}: {n} reference(s) to {r.old}")
    for rel, n in r.generated.items():
        print(f"{rel}: {n} reference(s) to {r.old} (generated: rewritten too, so the store loads before brain sync)")
    if r.title:
        print(f"title: {r.title} (its default title named the old release)")
    tail = (f"renamed, its release {r.release or '(computed at the next brain sync)'}; then brain sync and brain "
            f"check" if args.write else "not written: --write")
    n, k = sum(r.files.values()) + sum(r.generated.values()), len(r.files) + len(r.generated)
    print(f"{r.old} -> {r.new} (seq {r.seq}): {n} reference(s) in {k} file(s); {tail}")
    return 0


def _placements(args, root: Path, scope) -> int:
    plan = scope.narrow(waves.load(scope.store, root))
    unknown = [i for i in args.ids or [] if not plan.is_item(i)]
    if unknown:
        print(f"brain wave placements: not a work item: {', '.join(unknown)}", file=sys.stderr)
        return 1
    rep = placement.report(plan, args.ids or None)
    print(json.dumps(rep, indent=2, ensure_ascii=False) if args.json else "\n".join(placement.render(rep, args.all)))
    return 0


def _slice_repos(args, root: Path, scope) -> list[tuple[str, Path]]:
    """The (name, checkout) pairs a plan reads the merges and the history of: a hosted slice's, its own repos then its
    hosts' (brain.hosted.Scope.repos), else the project's (a bad ``repos:`` entry said once, by
    :func:`brain.commands._common._repos`); then those of the projects the store hosts (brain.hosted.with_guests). What
    is not resolved is said on stderr, once."""
    own = scope.repos if scope.hosted else _project_repos(args, root)
    repos, unread = hosted.with_guests(own, scope.store, root, sliced=scope.hosted)
    for why in dict.fromkeys([*(scope.unread if scope.hosted else []), *unread]):
        print(f"brain: {why}", file=sys.stderr)
    return [(r.name, r.path) for r in repos]


def _propose(args, root: Path, scope) -> int:
    try:
        repos = _slice_repos(args, root, scope) if not args.no_merged else []
        prop = propose.propose(scope.store, root, args.waves, args.start or "", repos, args.items, args.points,
                               args.at_once, scope.project, read_merged=not args.no_merged,
                               kinds=_kinds(scope, root) if repos else None, scope=scope)   # none with --no-merged
        if args.against:
            prop.diff = propose.against(prop, Path(args.against))
    except (ValueError, OSError) as exc:
        print(f"brain wave propose: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(prop.as_dict(), indent=2, ensure_ascii=False) if args.json
          else "\n".join(propose.render(prop, args.all)))
    return 0


def _import(args, store: Path) -> int:
    imp = waveimport.do_import(store, write=args.write, start=args.start or "")
    for rel, items in imp.before.items():
        print(f"{rel}: before --from {args.start}, not imported: {', '.join(items)}")
    for rel, items in imp.waves.items():
        where = f"into {imp.existing[rel]}" if rel in imp.existing else "a new wave (wave-sN, its release pinned)"
        print(f"{rel}: {where}, {len(items)} item(s): {', '.join(items)}")
    for value, items in imp.to_place.items():
        print(f"to place by {config.name_of()} (names no release): {value!r}: {', '.join(items)}")
    if not imp.waves and not imp.to_place and not imp.before:
        print("import: no item with a free-text props.wave outside a wave")
        return 0
    if args.write:
        print("import: written; place each new wave under a milestone or an era (brain item link wave-X.Y.Z part_of "
              "MS), then brain sync and brain check")
    else:
        print("import: not written: --write")
    return 0


def _positive(text: str) -> int:
    try:
        n = int(text)
    except ValueError:
        n = 0
    if n < 1:
        raise argparse.ArgumentTypeError(f"{text!r}: a whole number of 1 or more")
    return n


def _tag(text: str) -> str:
    if waves.release_key(text.strip().removeprefix("v")) is None:
        raise argparse.ArgumentTypeError(f"{text!r}: a release tag, vX.Y.Z")
    return text.strip()


def _plan(args, root: Path, scope) -> int:
    if args.open and args.version:
        print("brain wave plan: a wave or --open, not both", file=sys.stderr)
        return 2
    try:
        repos = _slice_repos(args, root, scope)
        # off at one seat: nothing read (wi-brain-claims-planner); a hosted slice's claims are its host's
        view = planclaims.read(root, scope.store, scope.owner)
        wp = lots.plan(scope.store, root, args.version or "", scope.project, args.at_once, tuple(args.hot or ()),
                       repos, args.include_merged, read_merged=not args.no_merged, workers=args.workers, claims=view,
                       kinds=_kinds(scope, root) if repos and not args.no_merged else None, scope=scope,
                       open_=args.open)
    except ValueError as exc:
        print(f"brain wave plan: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(wp.as_dict(), indent=2, ensure_ascii=False) if args.json else "\n".join(lots.render(wp)))
    return 0


def _check(args, root: Path, store: Path) -> int:
    """The closure rule (its exit), then the release forecast of that wave (advisory, brain.nextrelease)."""
    plan = waves.load(store, root)
    if args.tag:   # what a wave reached without props.shipped_as shipped as, as the last tag tells it
        plan = waveclose.as_tagged(plan, args.version, args.tag)
    found = waves.closure_problems(plan, args.version)
    for line in found:
        print(f"error: {line}")
    if not found:
        closing = waveclose.closing(plan, args.version)   # the wave it closes when it ships under another number
        print(f"wave {args.version}: " + (f"{closing} closed" if closing else "no wave of that release")
              + " (its version PR may go)")
    wid = plan.resolve(args.version)
    release = plan.label(wid) if wid else args.version
    if waves.release_key(release):
        fc = nextrelease.forecast([r.path for r in _project_repos(args, root)], engine=update.engine(root)[0])
        for line in nextrelease.lines(fc, release):
            print(line)
    return 1 if found else 0


def _repos(args, root: Path, store: Path | None = None, unread: list[str] | None = None) -> list[tuple[str, Path]]:
    """The (name, checkout) pairs close-merged and retro read: --repo-dir's, else the project's repos (--repo's alone
    when given), with ``store`` (close-merged's) those of the projects it hosts too (brain.hosted.with_guests: what it
    leaves out goes to ``unread``). The --repo-dirs are named by --repo, one name each in the same order, else as the
    registry names their main checkout (a worktree's main checkout counts), else by that main checkout's folder; a
    hosted project's stays one (brain.hosted.GuestName), whatever names it."""
    try:
        found = projects.repos_of(_project(args, root))
        if store is not None:
            found, why = hosted.with_guests(found, store, root)
            unread += why
        declared = [(r.name, r.path) for r in found]
    except (projects.RepoError, SystemExit):
        declared = []
    if args.repo_dir:
        names = {projects._repo_folder(Path(p)).lower(): n for n, p in declared}
        if args.repo and len(args.repo) == len(args.repo_dir):
            by_name = {str(n): n for n, _ in declared}

            def named(n: str, d: Path) -> str:
                known = names.get(projects._repo_folder(d).lower(), by_name.get(n))
                return hosted.GuestName(n) if isinstance(known, hosted.GuestName) else n
            return [(named(n.lower(), Path(d).resolve()), Path(d).resolve())
                    for n, d in zip(args.repo, args.repo_dir, strict=True)]
        out = []
        for d in args.repo_dir:
            folder = projects._repo_folder(Path(d).resolve()).lower()
            out.append((names.get(folder, folder), Path(d).resolve()))
        return out
    wanted = {n.lower() for n in args.repo or []}
    return [(n, p) for n, p in declared if not wanted or n in wanted]


def _close_merged(args, root: Path, store: Path) -> int:
    unread: list[str] = []   # a hosted project's repos left out: its items would read « no merged PR »
    repos = _repos(args, root, store, unread)
    if args.repo_dir:   # the repos to read are named: nothing else is missed
        unread = []
    elif args.repo:   # but one of the names
        missed = sorted({n.lower() for n in args.repo} - {str(n) for n, _ in repos})
        unread = [f"--repo {n}: not a repo read here" for n in missed] + (unread if missed else [])
    for why in unread:
        print(f"brain wave close-merged: {why}" + ("; nothing written (--repo names those to read)" if args.write
                                                    else ""), file=sys.stderr)
    if unread and args.write:
        return 1
    if not repos:
        print("brain wave close-merged: no repo to read (--repo-dir D, or the project's repos)", file=sys.stderr)
        return 1
    try:
        project = _project(args, root)
        own = store.resolve() in {s.resolve() for s in projects.stores_of(project)}
        p = closemerged.plan(store, repos, args.version, args.since or "", args.until or "", root,
                             lifecycle=project.lifecycle if own else None, cat=typologies.load(config.load(root)))
    except (closemerged.CloseError, typologies.CatalogError) as exc:
        print(f"brain wave close-merged: {exc}", file=sys.stderr)
        return 1
    if p.skipped:   # a repo not read: its items would read « no merged PR » and be carried or dropped next
        for name, why in p.skipped.items():
            print(f"brain wave close-merged: {name}: {why}"
                  + ("; nothing written (--repo leaves it out)" if args.write else ""), file=sys.stderr)
        if args.write or not p.ranges:
            return 1
    done: list[str] = []
    if args.write:
        try:
            closemerged.write(store, p, done)
        except graph.GraphError as exc:
            print(f"brain wave close-merged: {exc}; closed before it: {', '.join(done) or 'none'}", file=sys.stderr)
            return 1
    print(json.dumps(p.as_dict(), indent=2, ensure_ascii=False) if args.json
          else "\n".join(closemerged.render(p, args.write)))
    return 0


def _retro(args, root: Path, store: Path) -> int:
    repos = _repos(args, root)
    if not repos:
        print("brain wave retro: no repo to read (--repo-dir D, or the project's repos)", file=sys.stderr)
        return 1
    try:
        r = waveretro.retro(store, repos, args.wave, root, args.since or "", args.until or "", seen=args.seen)
    except (waveretro.RetroError, lessons.LessonError) as exc:
        print(f"brain wave retro: {exc}", file=sys.stderr)
        return 1
    text = waveretro.render(r, args.all)
    print(json.dumps(r.as_dict(), indent=2, ensure_ascii=False) if args.json else "\n".join(text))
    if r.skipped and not r.ranges:
        return 1
    return 0


def cmd_wave(args, root: Path) -> int:
    if args.wave_cmd in PLANNING:   # the project's slice: its own store, or its host's filtered (brain.hosted)
        scope = _plan_scope(args, root)
        try:
            at = scope.root if scope.hosted and scope.root else root   # a hosted slice reads its host's records
            if args.wave_cmd == "plan":
                return _plan(args, at, scope)
            if args.wave_cmd == "propose":
                return _propose(args, at, scope)
            return _placements(args, at, scope)
        except graph.GraphError as exc:
            print(f"brain: {exc}", file=sys.stderr)
            return 1
    if _hosted_refused(args, root, f"brain wave {args.wave_cmd}"):
        return 2
    store = _store(args, root)
    try:
        if args.wave_cmd == "add":
            node = waves.add(store, args.version or "", parent=args.parent or "", week=args.week or "",
                             title=args.title or "")
            label = waves.load(store).label(node["id"])
            print(f"{node['id']}: added, release {label}" + (f", part of {args.parent}" if args.parent else "")
                  + "; then brain sync and brain check")
            return 0
        if args.wave_cmd == "rename":
            return _rename(args, store)
        if args.wave_cmd == "close":
            return _close(args, root, store)
        if args.wave_cmd == "close-merged":
            return _close_merged(args, root, store)
        if args.wave_cmd == "check":
            return _check(args, root, store)
        if args.wave_cmd == "retro":
            return _retro(args, root, store)
        return _import(args, store)
    except graph.GraphError as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1


def register(sub, ctx) -> None:
    wv = sub.add_parser("wave", help="the waves (milestones of kind wave: ids without a version, a computed release): "
                                     "add, the closure of the version PR, its check, rename, the import of "
                                     "props.wave").add_subparsers(dest="wave_cmd", required=True)
    wa = wv.add_parser("add", help="a new wave wave-sN, part of a milestone or an era; its release computed")
    wa.add_argument("version", nargs="?", help="its release, X.Y.Z: must be the computed one (a store's first wave "
                                               "names it)")
    wa.add_argument("--parent", help="the milestone or era it is part of")
    wa.add_argument("--week", help="props.week: the week it is planned for")
    wa.add_argument("--title", help="its title (default: Wave X.Y.Z)")
    wc = wv.add_parser("close", help="close a wave: its open items carried to a later wave or dropped, then reached")
    wc.add_argument("version", help="the wave's release (or its id)")
    wc.add_argument("--carry-to", help="the later wave the open items go to (its release or id)")
    wc.add_argument("--drop", action="append", help="an open item dropped instead (repeatable, or comma-separated)")
    wc.add_argument("--write", action="store_true", help="write it (without: the plan)")
    wr = wv.add_parser("rename", help="a legacy wave-X.Y.Z renamed once to an id without a version (default wave-sN)")
    wr.add_argument("wave", help="the wave (its id, its release or a former id)")
    wr.add_argument("new", nargs="?", help="the new id (default wave-sN, its place)")
    wr.add_argument("--write", action="store_true", help="write it (without: what it would rewrite)")
    wm = wv.add_parser("close-merged", help="close the items the PRs merged since the last release tag finish (by "
                                            "their changelog fragment; those a title alone names, or with work left, "
                                            "said and left open): the plan, or --write")
    wm.add_argument("version", help="the wave's release (or its id)")
    wm.add_argument("--repo", action="append", help="only this repo of the project (repeatable); with as many "
                                                     "--repo-dir, their names, in order")
    wm.add_argument("--repo-dir", action="append", help="a checkout to read instead of the project's repos "
                                                         "(repeatable)")
    wm.add_argument("--since", help="the ref to read from (default: the last release tag before X.Y.Z; in a "
                                       "hosted project's repo, the day the wave before was reached)")
    wm.add_argument("--until", help="the ref to read to (default: vX.Y.Z when tagged, else origin's default branch "
                                       "as last fetched, else HEAD)")
    wm.add_argument("--write", action="store_true", help="close them (without: the plan)")
    wm.add_argument("--json", action="store_true", help="the plan, as JSON")
    wk = wv.add_parser("check", help="the closure rule: exit 1 while the wave holds an open item not carried or "
                                     "dropped, or is not reached yet, or while a wave before it reached without "
                                     "props.shipped_as may be the one it ships (record it, or --tag); the line names "
                                     "the wave checked")
    wk.add_argument("version", help="the wave's release (or its id)")
    wk.add_argument("--tag", type=_tag, metavar="vX.Y.Z", help="the last release tag: the wave labelled so, reached "
                                                              "without props.shipped_as, shipped as itself; one "
                                                              "reached after it ships as the version")
    wi = wv.add_parser("import", help=f"waves from the items' free-text props.wave; the rest listed for {ctx.who}")
    wi.add_argument("--from", dest="start", metavar="X.Y.Z", help="the first release to import: the earlier ones, "
                                                                    "already tagged, are listed and left out")
    wi.add_argument("--write", action="store_true", help="create the waves and the part_of edges")
    wp = wv.add_parser("plan", help="the wave's lots: items that share no file but hot ones, in rounds by their "
                                    "depends_on, sized by the caps in force (zero token, refuses nothing)")
    wp.add_argument("version", nargs="?", help="the wave's release (or its id); default: the current wave")
    wp.add_argument("--open", action="store_true", help="the lots of the open items that sit in no wave, in place of "
                                                        "a wave's (no release label, no slot to fill)")
    wp.add_argument("--where", action="append", metavar="K=V",
                    help=f"only the items whose props match, K one of {', '.join(hosted.WHERE_KEYS)} (an exact "
                         "match on props.repo/repos or props.module; V may list names, comma-separated; repeatable, "
                         "every one holds), within the project's own slice")
    wp.add_argument("--at-once", type=_positive, help="the PRs one machine verifies at once, in place of the test-worker "
                                                      "pool's count (usage.guard.test_workers over --workers)")
    wp.add_argument("--workers", type=_positive, help=f"the test workers one lot's suite uses, over the machine's pool "
                                                      f"(default {lots.LOT_WORKERS})")
    wp.add_argument("--hot", action="append", help="a hot file more, counted apart (a name, or a folder ending in /; "
                                                   "repeatable)")
    merged = wp.add_mutually_exclusive_group()
    merged.add_argument("--include-merged", action="store_true",
                        help="keep the items merged but not closed in the lots, said merged (default: counted done, "
                             "listed apart)")
    merged.add_argument("--no-merged", action="store_true",
                        help="read no merged PR: every item not closed counts open (the plan before close-merged's "
                             "mapping)")
    wp.add_argument("--json", action="store_true", help="the data, as JSON")
    wl = wv.add_parser("placements", help="where each open item may go among the waves: its props.place, else the "
                                          "placement words of its free text, resolved; the questions it leaves "
                                          "(zero token, writes nothing)")
    wl.add_argument("ids", nargs="*", metavar="ID", help="these work items only (default: every open one)")
    wl.add_argument("--all", action="store_true", help="name the items with no placement text too")
    wl.add_argument("--json", action="store_true", help=f"the data, as JSON (format {placement.FORMAT})")
    wt = wv.add_parser("retro", help="the close of a wave measured at zero token: rounds per PR by class, hot files "
                                     "and monoliths, ADR renumbers, predicted surfaces against touched files, stale "
                                     "startable items, DDRs decided but not applied, the thresholds crossed")
    wt.add_argument("wave", help="the wave (its id or its release)")
    wt.add_argument("--repo", action="append", help="only this repo of the project (repeatable); with as many "
                                                     "--repo-dir, their names, in order")
    wt.add_argument("--repo-dir", action="append", help="a checkout to read instead of the project's repos "
                                                         "(repeatable)")
    wt.add_argument("--since", metavar="DAY", help="the window's first day, YYYY-MM-DD (default: the day the wave "
                                                   "before it was reached)")
    wt.add_argument("--until", metavar="DAY", help="the day after its last, YYYY-MM-DD (default: the day it was "
                                                   "reached, or tomorrow while it is pending)")
    wt.add_argument("--seen", action="store_true", help="mark the lessons that watch each threshold crossed seen "
                                                        "again, once per wave (brain lesson seen)")
    wt.add_argument("--all", action="store_true", help="every hot file, stale item and item's surface")
    wt.add_argument("--json", action="store_true", help=f"the data, as JSON (format {waveretro.FORMAT})")
    wo = wv.add_parser("propose", help="the wave composer: the next waves drafted from rank, depends_on, placements, "
                                       "sizes and capacity, cut into lots; the out list and the questions (zero "
                                       "token, writes nothing)")
    wo.add_argument("--waves", type=_positive, default=3, help="the waves to draft (default 3)")
    wo.add_argument("--from", dest="start", metavar="WAVE", help="the wave after which to draft (its id or release; "
                                                                "default: the last pending wave)")
    wo.add_argument("--items", type=_positive, help="a wave's items at most (default: what the last reached waves "
                                                    "closed)")
    wo.add_argument("--points", type=_positive, help="a wave's points at most (S 1, M 2, L 4, XL 8)")
    wo.add_argument("--at-once", type=_positive, help=f"the PRs one machine verifies at once (default {lots.AT_ONCE})")
    wo.add_argument("--no-merged", action="store_true", help="do not read the merged PRs (their items stay open)")
    wo.add_argument("--against", metavar="FILE", help="an earlier --json proposal: what moved since")
    wo.add_argument("--all", action="store_true", help="every item left out, not the first 20")
    wo.add_argument("--json", action="store_true", help=f"the data, as JSON (format {propose.FORMAT})")


run = cmd_wave
