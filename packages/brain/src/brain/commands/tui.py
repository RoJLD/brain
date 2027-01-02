"""``brain tui``: the cockpit: sessions and their steps, the owner's queue, alerts, milestones, frontier, audit, stacks
and index, digest; read-only, zero token.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .. import cockpit, cockpitroots, cockpitviews, detail, panelquery, scopepick, scopes, shutdown
from ._common import _scope

ORDER = 140   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 540   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain tui [--project P | --all | --scope REF] [--refresh 2s] [--probe 5m] [--hours 24] [--plain]
            [--sort PANEL:KEY]... [--filter PANEL:FIELD=VALUE]... [--search [PANEL:]TEXT]...
            [--tab NAME] [--tz local|utc] [--lang en|fr] [--brain PATH[=PERSON]]... [--changes]
            [--view NAME] [--axis milestones|waves] [--zoom MILESTONE] [--reset]
            [--once [--quick]] [--json [--boards]]
                 the cockpit, read-only and at zero token: sessions (project, task, step n/m of its plan, state,
                 model, effort, context and tokens), {owner}'s queue, alerts, milestones, the frontier by priority,
                 audit debt, stacks and code index, the digest; the panels re-read when their files change (checked
                 every --refresh, default 2 s; + and - change it), the probes (alerts, audit, health, digest, denied
                 calls) every --probe and on the r key; the Textual app with the tui extra (pip install brain[tui]),
                 else (--plain) the same text redrawn in place, or (--changes, for a screen reader) printed once then
                 only what changed, added under it; --once prints it once (--quick: no probe), --json its
                 data (unfiltered). One tab per question, each on its key: 0 overview (its views, v: one card per tab,
                 which Enter or a click opens already filtered, the grid, the digest), 1 {owner}'s queue (v: its tree, what
                 waits under each entry; g by band or project), 2 sessions (v: the families, each master's children
                 and the workflows they launched, agents done, tokens, what they wrote), 3 frontier (v: what each
                 item frees, three steps deep), 4 milestones, 6 lessons (the list, and the tree of what each came
                 from and led to), P projects (the tree, the links between projects with the edges behind each, the
                 portfolio by stage), T agenda ({owner}'s open tasks by sphere, as brain today lists them: overdue,
                 due, scheduled, the next actions by area; the project selector says each project's tasks overdue or
                 due today, global's being every project's), G graphs (every graph layer and external graph of the scope, as brain
                 graphs --json lists them, --all for every project, read at each probe: state, nodes, edges, last
                 commit, readers; a stale one in yellow, an error in red, a state it does not know as it is; Enter its
                 counts, freshness, the commands that write and regenerate it and every reader), 8 health (alerts,
                 audit, stacks and index, exec times; its views impact, and tests: each module, what it covers), 9
                 resources (the machine's day: CPU and memory from the samples kept, the sessions and runs beside
                 them; 9 again: the live detail), the comma settings
                 (its pages: Cockpit, the screen's own settings in tui.json, edited there with Enter: theme,
                 timezone, language, refresh and probe intervals, each panel's free title; Identity, Brain,
                 Permissions, each brain setting with its file and the command that changes it, never edited there;
                 Modules, each module of the catalogue with its state, cost and needs, turned on or off by
                 brain mod's plan then its apply on y;
                 Setup, the setup wizards: a choice, the plan run, then the apply on y, each command logged as
                 {owner}'s), then a plugged project's tabs and panels, as its plugin declares them (COCKPIT,
                 brain.plugin_panels: a tab by its name, no number, before the settings; its tables sorted, filtered,
                 searched and saved as the others, read at the first read and at each probe), ctrl+pageup and
                 ctrl+pagedown the previous and next, Escape back to the overview; the header's right end, the
                 resources band (brain resources' sampler every 3 s: CPU, committed memory, disk, network, tokens
                 today, quota and pace; WARN 85 % yellow, CRITICAL 95 % red), whose click opens the detail;
                 Escape first clears the search and closes a full view; the bar shows the queue's band now, the
                 sessions asking and the open alerts, and is reduced to its
                 numbers under 120 columns or 30 rows, where the cards take one column and the grid is not offered;
                 --tab NAME starts there, and with --once or --plain prints that tab's panels alone (the overview:
                 its cards; the settings: its pages); --view NAME that view of it (4 milestones: list, tree: the
                 WBS from the graph and the last brain forecast's latest.json, never recomputed, trajectories: the
                 Gantt as p10-p90 bands of the same forecast, with the median and the 6-week horizon; [ ] its scale
                 and left/right its pan in the app; z or Enter a row's items as Gantt lanes, a wave's by lot, each
                 with its past bar from its first session to its done day, its start-to-finish band, est. h and
                 crit., its criticality index, c marking the critical chain, Z or Escape back; --zoom MILESTONE
                 prints that item level, the chain marked; path: the order of the milestones from their items' live
                 dependencies, ranks in lanes, mutual waits as knots, as brain milestone path draws it; left/right
                 its milestone of a row in the app; pert: the items of a milestone as a network, its chain marked),
                 w (or S) what a change of plan would move and its saved scenarios, --axis the tree's
                 (milestones: era > milestone > item, waves: era > wave > lot > item, a pending wave's lots by round
                 as brain wave plan cuts them, each item's PR and live session; g in the app, f its P0 and P1 items
                 alone). The project selector
                 (p: the scope tree, a project or all a node holds, with its counts; the other brains of --brain
                 beside yours, each shown to read; docs/cockpit.md), the sessions', queue's and frontier's filters and sorts (f, s, o), a
                 table's columns (C: shown or hidden, their order, the longest a title may be; the sessions also
                 offer Cost, App id, Id and Branch), the palette (ctrl+p: every tab, view, project, sort, filter
                 and table's columns, and reset the views), the saved views and « Save this view »; --view NAME without --tab opens one, icebox
                 among them), the search (/: the focused panel's own, words and tokens as kind:decision age:>7), a panel's
                 help (i), a full view where a tab shows several panels (m, Escape back), the pause (space) and ? for
                 every key; a refresh keeps the scroll and the cursor; an empty
                 table says why (a filter, nothing in the scope, a project not on this machine), a panel not probed
                 yet its countdown then its progress, a failed read keeps the last content and its time (--all
                 without a registry: this folder's project); the
                 interactive views remember the scope, views, last tab, columns, theme and timezone (--tz, t; default local) in
                 $BRAIN_HOME/tui.json (--reset forgets them; --project, --all, --sort, --filter, --tab and --tz win;
                 a newer brain's tui.json is shown, never written); one interactive cockpit per machine (a second
                 is refused, exit 1; --once, --json and --detail read beside it).
                 Enter: the row's detail (a DDR's options, an item's spec, ADRs and PR, a session's plan): from 140
                 columns, on a tab of one list, it sits right of the list and follows the cursor (Enter gives it the
                 focus, Escape gives it back; a, d and A work from the list too), else it opens over the panels; in it, o
                 opens a link in the editor or the browser, a answers a decision, d marks an action or a permission
                 done, A applies an action's command, each run as {owner}'s after a confirmation of the exact brain
                 command and logged in $BRAIN_HOME/ledger/cockpit-<month>.jsonl (refused in a Claude Code session).
                 Each command of a detail is a block: c copies it, T opens a terminal in its folder, Enter runs it
                 after the same confirmation, where t runs it in a terminal, d in the cockpit's own (the terminal
                 extra) and c copies it. What an action prints shows as it comes in the drawer under the panels (e). A session's own
                 command and one a guard refused are only copied (a refusal queued as an action runs, confirmed). F6 to F8 show the favourite themes; --lang speaks
                 French (docs/cockpit-terminal.md).
                 The title bar: the installed version, « pin v0.2.3: -Apply » when it lags config.json engine.pin and
                 the brain declares its installer (engine.installer), « 0.2.4 available » for a newer tag; u then
                 shows that installer's plan (else brain update's) and, on y, the cockpit exits and a new window
                 installs (-Apply, or brain update --yes) and relaunches brain tui with the same arguments
  brain tui --detail ID [--quick] [--json]   one row's detail printed: a DDR, an item (and the sessions that worked on
                 it), a milestone, a session (the start of its id, its app id or its name, an archived one included:
                 the items it worked on), an alert's key; its links and its actions with their exact commands
"""


def _speak(args) -> None:
    """--lang: kept in tui.json before anything is drawn by an interactive cockpit, else for this command alone."""
    os.environ.pop("BRAIN_LANG", None)
    if not (args.once or args.json or args.detail or cockpitroots.away() or cockpit.state_refusal()):
        state = cockpit.load_state()
        if cockpit.save_state({**state, "settings": {**(state.get("settings") or {}), "lang": args.lang}}):
            return
    os.environ["BRAIN_LANG"] = args.lang


def cmd_tui(args, root: Path) -> int:
    """The cockpit (brain.cockpit): the Textual app with the tui extra, else its text redrawn in place; --once or
    --json: one read. The interactive views start from the scope, the views, the tab and the columns they last showed
    (<BRAIN_HOME>/tui.json; --project or --all, --sort, --filter and --tab win, --reset forgets them) and remember
    them."""
    if args.lang:
        _speak(args)
    notes = cockpit.plug_registry(root)   # the plugged projects' panels and tabs, before their views are read
    if args.tab and args.tab not in cockpit.built_tabs():
        raise SystemExit(f"brain tui: --tab {args.tab}: one of {', '.join(cockpit.built_tabs())}")
    named = _saved_view(args, root)
    _check_view(args)
    try:
        flags = cockpit.parse_view(args.sort, args.filter)
    except ValueError as exc:
        raise SystemExit(f"brain tui: {exc}") from None
    args.search = panelquery.of_flags(args.search)   # as it is when one's own cockpit opens again (_brains)
    interactive = not (args.once or args.json or args.detail)
    if not interactive:   # the cockpit notifies them; a one-shot read says them on stderr
        for text in notes:
            print(f"brain tui: plugin: {text}", file=sys.stderr)
    saved = cockpit.load_state() if interactive and not args.reset else {}
    if named:   # over what was remembered; a flag still wins
        saved = cockpitviews.over(saved, named)
        args.tab = args.tab or (named.get("tab") if not interactive else None)
        args.axis = args.axis or (named.get("axis") if not interactive else None)
        args.view = named.get("view") if not interactive else None
        if not args.search and not interactive:
            args.search = saved["queries"]
    views = {n: {**(saved.get("panels") or {}).get(n, {}), **flags.get(n, {})} for n in cockpit.SORTS}
    settings = {"tz": "local", **(saved.get("settings") or {}), **({"tz": args.tz} if args.tz else {}), **({"lang": args.lang} if args.lang else {})}
    if args.brain:
        given = cockpitroots.of_flags(args.brain)   # a path named again: its member as named now
        settings["brains"] = [*given, *(x for x in cockpitroots.saved(settings.get("brains"))
                                        if x["path"] not in [g["path"] for g in given])]
    args.brains = cockpitroots.saved(settings.get("brains"))
    # --refresh and --probe win for one launch; else the Settings tab's (tui.json), else the defaults
    args.refresh = args.refresh or settings.get("refresh") or cockpit.REFRESH_S
    args.probe = args.probe or settings.get("probe") or cockpit.PROBE_S
    projs = _projects(args, root)
    cp = cockpit.Cockpit(projs, every=args.all, root=root, hours=args.hours)   # --scope: its projects, no more
    if not (args.all or args.scope or getattr(args, "project", None)) and (interactive or named) and saved.get("scope"):
        _saved_scope(cp, saved["scope"], root)
    if not interactive and args.tab:   # a board is read only where it is printed
        cp.want(cockpit.tab_panels(args.tab, args.view) if args.json else cockpit.printed(args.tab, args.view))
    elif not interactive and args.json and args.boards:
        cp.want(cockpit.BOARDS)
    if args.detail:  # the files first; the probes only when the row is not found in them (an alert, a denial)
        cp.refresh(probe=False)
        d = detail.lookup(cp, args.detail)
        if d is None and not args.quick:
            cp.refresh(probe=True)
            d = detail.lookup(cp, args.detail)
        if d is None:
            print(f"brain tui: {args.detail}: no row, DDR, item, milestone or session of that id in {cp.scope}",
                  file=sys.stderr)
            _failed_reads(cp.snapshot())
            return 1
        print(detail.as_json(d) if args.json else "\n".join(detail.lines(d)))
        return 0
    if not interactive:
        cp.refresh(probe=not args.quick and (args.tab != "settings" or args.view == "requests"))   # the settings read no probe
        snap = cp.snapshot()
        print(json.dumps(snap, ensure_ascii=False, indent=1, sort_keys=True) if args.json
              else "\n".join(cockpit.render(snap, views=views, search=args.search, tz=args.tz, tab=args.tab,
                                                 root=root, view=args.view, axis=args.axis, zoom=args.zoom)))
        return 1 if _failed_reads(snap) else 0
    try:   # one interactive cockpit per machine (brain.shutdown); --once, --json and --detail read beside it
        with shutdown.single_instance("cockpit", "brain tui"):
            cp.sessions.awaits = cockpit.AWAITED_A_TICK   # the first content first
            left = _interactive(args, cp, saved, views, settings)
    except shutdown.Busy as exc:
        print(f"brain tui: {exc}; brain tui --once reads beside it", file=sys.stderr)
        return 1
    return left if isinstance(left, int) else _brains(args, root, left)


def _brains(args, root: Path, path: str) -> int:
    """The brains picked in the selector, one after the other (brain.cockpitroots): in another brain's cockpit, what was
    picked goes to the one that started it; picking one's own opens it again."""
    if cockpitroots.away():
        cockpitroots.leave(path)
        return 0
    flags = [x for b in args.brains for x in ("--brain", b["path"] + (f"={b['person']}" if b.get("person") else ""))]
    while path:
        code, nxt = cockpitroots.show(path, flags)
        if nxt is None:
            return code
        path = nxt
    args.tab = args.view = args.axis = None
    return cmd_tui(args, root)


def _interactive(args, cp, saved: dict, views: dict, settings: dict) -> int:
    tab, tabs, columns = args.tab or saved.get("tab"), _asked_view(args, saved.get("tabs")), saved.get("columns") or {}
    kept = (saved.get("scope") or cp.scope) if args.scope else cp.scope   # --scope keeps the one remembered
    if not cockpitroots.away() and not cockpit.save_state({"scope": kept, "panels": views, "settings": settings, "tab": tab, "tabs": tabs,
                               "columns": columns, "queries": saved.get("queries") or {}}):
        why = cockpit.state_refusal()   # a newer brain's tui.json: shown, never written (before the screen draws)
        if why:
            print(f"brain tui: {why}; the views are not remembered", file=sys.stderr)
    cp.restore()   # what the last cockpit measured, with its age, until this one's first probe ends
    if not (args.plain or args.changes):
        try:
            from .. import tui
        except ModuleNotFoundError as exc:
            if (exc.name or "").split(".")[0] not in ("textual", "rich"):
                raise
            print("brain tui: the Textual app needs the tui extra (pip install -e <brain checkout>[tui] in brain's "
                  "venv); the text view meanwhile (Ctrl-C quits)", file=sys.stderr)
        else:
            return tui.run(cp, refresh=args.refresh, probe=args.probe, views=views, search=args.search,
                           settings=settings, tab=tab, tabs=tabs, columns=columns, queries=saved.get("queries"))
    return cockpit.watch(cp, args.refresh, args.probe, views=views, search=args.search, tz=settings["tz"], tab=args.tab,
                         view=args.view, axis=args.axis, zoom=args.zoom, append=args.changes)


def _saved_view(args, root: Path) -> dict | None:
    """--view NAME without --tab: a saved view (brain.cockpitviews), which stderr says what was left out of."""
    if not args.view or args.tab or args.axis or args.zoom:
        return None
    try:
        v = cockpitviews.get(args.view, root)
    except cockpitviews.ViewError as exc:
        raise SystemExit(f"brain tui: --view {args.view}: {exc}; with --tab, a view of that tab") from None
    for note in cockpitviews.load(root)[1]:
        print(f"brain tui: {note}", file=sys.stderr)
    args.view = None
    return v


def _saved_scope(cp, ref: str, root: Path) -> None:
    """The last scope shown: still registered, or the living node it became (brain.scopepick), which stderr says."""
    said = ""
    if ref not in (cockpit.ALL, *cp.choices):
        ref, said = scopepick.living(scopes.load(root), ref)
    try:
        cp.select(ref)
    except KeyError:   # nothing of it on this machine: the folder's project, as on a first launch
        said = said or f"{ref}: nothing to show on this machine"
    if said:
        print(f"brain tui: {said}", file=sys.stderr)


def _check_view(args) -> None:
    """--view names a view of --tab; --axis is the milestones tab's tree's, and alone it asks for that tree (--tab
    milestones --view tree); --zoom the trajectories' item level, in the text view (--once or --plain), and alone it
    asks for that view. Refused otherwise (exit 2)."""
    if args.zoom:
        _check_zoom(args)
    if args.axis:
        if args.axis not in cockpit.tab_axes(args.tab or "milestones"):
            offered = cockpit.tab_axes(args.tab or "milestones")
            raise SystemExit(f"brain tui: --axis {args.axis}: "
                             + (f"one of {', '.join(offered)}" if offered else f"the {args.tab} tab has no tree with axes"))
        args.tab, args.view = args.tab or "milestones", args.view or "tree"
    if args.view and (not args.tab or args.view not in cockpit.TABS[args.tab]["views"]):
        raise SystemExit(f"brain tui: --view {args.view}: needs --tab, and one of its views "
                         f"({', '.join(cockpit.TABS[args.tab]['views']) if args.tab else 'none without --tab'})")


def _check_zoom(args) -> None:
    """--zoom: the milestones tab's trajectories, in the text view; it sets that tab and view."""
    if args.axis or (args.tab or "milestones") != "milestones" or (args.view or "trajectories") != "trajectories":
        raise SystemExit("brain tui: --zoom: the milestones tab's trajectories only (--tab milestones --view "
                         "trajectories)")
    if not (args.once or args.plain or args.changes):
        raise SystemExit("brain tui: --zoom: the text view's (--once or --plain); z or Enter on a row in the app")
    args.tab, args.view = "milestones", "trajectories"


def _asked_view(args, saved: dict | None) -> dict:
    """Each tab's view remembered, --view and --axis winning as --tab does (--axis alone: the milestones' tree)."""
    tabs = dict(saved or {})
    if args.view or args.axis:
        t = args.tab or "milestones"
        tabs[t] = {**(tabs.get(t) or {}), **({"view": args.view} if args.view else {}),
                   **({"axis": args.axis} if args.axis else {})}
        tabs[t].setdefault("view", "tree")
    return tabs


def _projects(args, root: Path) -> list:
    """The scope's projects; --all without a registry: this folder's project, which stderr says (args.all goes off)."""
    try:
        return _scope(args, root)
    except SystemExit as exc:
        if not args.all or getattr(args, "project", None):
            raise
        print(f"{exc}; brain tui shows this folder's project", file=sys.stderr)
        args.all = False
        return _scope(args, root)


def _failed_reads(snap: dict) -> bool:
    """A one-shot read (--once, --json, --detail) that failed: each error on stderr, once per error; True if any."""
    by_error: dict[str, list[str]] = {}
    for name, e in (snap.get("errors") or {}).items():
        by_error.setdefault(e["error"], []).append(name)
    for error, names in by_error.items():
        print(f"brain tui: reading {', '.join(names)} failed: {error}", file=sys.stderr)
    return bool(by_error)


def _duration(text: str) -> float:
    """argparse type: 500ms, 2s, 5m, 1h or seconds, at least 0.25 s."""
    try:
        s = cockpit.duration(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None
    if s < 0.25:
        raise argparse.ArgumentTypeError(f"{text!r}: 250ms at least")
    return s


def register(sub, ctx) -> None:
    who = ctx.who
    tu = sub.add_parser("tui", help=f"the cockpit: sessions and their steps, {who}'s queue, alerts, milestones, "
                                    "frontier, audit, stacks and index, digest; read-only, zero token")
    tu.add_argument("--all", action="store_true", help="every registered project, and every session")
    tu.add_argument("--scope", help="the projects of a node's subtree in the scope tree (brain scopes): an "
                    "id, a path of ids, global (= --all), . or ..")
    tu.add_argument("--refresh", type=_duration, metavar="DURATION",
                    help="how often the panels' files are checked, re-read when changed: 500ms, 1s, 2s, 5s... "
                         "(for this launch; default: the Settings tab's, else 2s)")
    tu.add_argument("--probe", type=_duration, metavar="DURATION",
                    help="how often alerts, audit, stacks and index, digest and the denied calls are read again "
                         "(for this launch; default: the Settings tab's, else 5m; the r key: now)")
    tu.add_argument("--hours", type=float, default=cockpit.HOURS,
                    help=f"the sessions whose transcript was written in the last N hours (default {cockpit.HOURS:g})")
    tu.add_argument("--plain", action="store_true", help="the text view redrawn in place, even with the tui extra")
    tu.add_argument("--changes", action="store_true",
                    help="for a screen reader: the text view once, then only what changed, added under it with the time")
    tu.add_argument("--sort", action="append", default=[], metavar="PANEL:KEY",
                    help="a panel's sort, -KEY reversed: "
                         + ", ".join(f"{n}:{'|'.join(keys)}" for n, keys in cockpit.SORTS.items())
                         + " (the first: the default; repeatable)")
    tu.add_argument("--filter", action="append", default=[], metavar="PANEL:FIELD=VALUE",
                    help="a panel's filter: sessions:state=open|all|asking|running|stale|idle|waiting|ended, "
                         "queue:kind=all|decision|action|permission, frontier:priority=all|P0-P1|P0-P2|none, "
                         "frontier:milestone=all|none|<id>, "
                         "agenda:bucket=listed|all|overdue|due|scheduled|next|waiting|held|later, "
                         "agenda:sphere=all|<node> (repeatable)")
    tu.add_argument("--search", action="append", default=[], metavar="[PANEL:]TEXT",
                    help="the rows holding every word of TEXT (ids, titles, projects; case ignored) and meeting its tokens, "
                         "as the cockpit's bar reads them: kind:decision, -cat:keys, 'age:>7', p:P0-P1, is:blocking; "
                         "PANEL: that panel's alone (repeatable)")
    tu.add_argument("--brain", action="append", default=[], metavar="PATH[=PERSON]",
                    help="another brain you belong to, beside yours in the selector (p), shown to read: its folder and your "
                         "id in its members.yaml (repeatable; kept in tui.json)")
    tu.add_argument("--tab", metavar="NAME",
                    help="start on that tab: " + ", ".join(cockpit.built_tabs()) + ", or a plugged project's tab "
                         "(default: the last one shown, else the overview); with --once or --plain, print its panels "
                         "alone (the overview: its cards)")
    tu.add_argument("--view", metavar="NAME",
                    help="with --tab, that view of it (the milestones tab: list, tree, trajectories, path); with "
                         "--once or --plain, print that view's panels alone; without --tab, a saved view by its name "
                         "(cockpit-views.yaml beside config.json, and icebox): its scope, tab, filters and queries")
    tu.add_argument("--axis", choices=sorted({a for t in cockpit.TABS for a in cockpit.tab_axes(t)}),
                    help="a tab's tree: the queue's band or project, the sessions' master or project, the milestones tab's: era > milestone > item (default) or era > wave > lot > item (a "
                         "pending wave's lots by round as brain wave plan cuts them, each item's PR and live session; "
                         "f in the app: its P0 and P1 items alone); alone, it means --tab milestones --view tree")
    tu.add_argument("--zoom", metavar="MILESTONE",
                    help="with --once or --plain, the milestones tab's trajectories at the item level of a milestone, "
                         "an era or a wave (its id, its short name or its name in the chart): each item's past bar, "
                         "start-to-finish band, est. h and criticality index, the critical chain marked; alone, it "
                         "means --tab milestones --view trajectories")
    tu.add_argument("--tz", choices=cockpit.TZS,
                    help="the times shown: this machine's timezone (local, the interactive default) or UTC; --once "
                         "and --json keep the recorded UTC times unless it is given")
    tu.add_argument("--lang", choices=cockpit.LANGS,
                    help="the cockpit's own words in English or French (kept in tui.json; default en): titles, columns, keys, "
                         "help; what the brain holds is never translated")
    tu.add_argument("--reset", action="store_true",
                    help="start from the defaults: forget the scope, views, tab and columns remembered in "
                         "<BRAIN_HOME>/tui.json")
    tu.add_argument("--detail", metavar="ID",
                    help="print a row's detail and exit, as Enter shows it: a DDR (its options, its answer), an item "
                         "(props, spec sections, ADRs, PR, code), a milestone, a session (its plan; the start of its "
                         "id), an alert's key; its links and its actions with their exact commands (--json: the data)")
    tu.add_argument("--once", action="store_true", help="print the text view once and exit")
    tu.add_argument("--quick", action="store_true", help="with --once or --json: the files only, no probe")
    tu.add_argument("--json", action="store_true",
                    help="the panels' data, once; with --tab, its boards too (those of --view alone when given)")
    tu.add_argument("--boards", action="store_true", help="with --json, every board of every tab (slower: each is read)")


run = cmd_tui
