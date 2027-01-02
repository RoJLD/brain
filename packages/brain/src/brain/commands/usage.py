"""``brain usage``: the token ledger: what the sessions cost, by project, item, class, phase, tool, command, day...;
distributions and script candidates; --kind: the usage counters of every kind of tooling (brain.tooling); quota: the
plan's quota readings and forecast (zero token).
"""

from __future__ import annotations

from pathlib import Path

from .. import config, cost, governor, projects, quota, spend, toolids, tooling, usage
from ._common import _scope, _when, _whole

ORDER = 160   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 510   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain usage [--project P | --all] [--since WHEN] [--until WHEN] [--by DIM | --report daily|weekly] [--top N]
                 [--handover-usd USD] [--no-scan | --rescan] [--json]   the token ledger at zero token
                 ($BRAIN_HOME/usage/sessions.json, scanned from the transcripts that changed): the sessions' tokens
                 and cost at API prices by project,
                 item, pr, class, kind, theme, milestone, model, provider, harness, account (where a session ran:
                 the model's provider, the tool that ran it and the account's alias, config.json usage.accounts),
                 phase, tool, command, skill, session, family (a session and its sub-sessions), tree (each session with
                 its own cost, its sub-agents' and its children's, at every level), wave and version (the items of a
                 wave and the sessions that serve it without one: coordination, reviews; a version adds the waves that
                 ship as it; an item counts in the wave that holds it now; what cannot be attributed is a row of its
                 own; --all for the sessions other projects ran for a wave), workflow (each
                 workflow run: its agents, phases and launching session), agent (the subagents' and workflow agents'
                 labels), day or week, with the distribution per
                 unit (median, p25-p75, p90), whose the cost is (main threads, subagents, workflows: their
                 transcripts are read with the session that launched them, counted once), and the script candidates
                 (3-step sequences repeated across sessions), and a « where » line (each provider, harness and
                 account's cost; --json: sources); WHEN: Nd, Nw, today, yesterday, last-week, last-month
                 or YYYY-MM-DD (default 7d); --scope REF: the sessions of the projects of a node's subtree in the
                 scope tree (brain scopes: an id, a path of ids, global, . or ..); where the tokens go (brain.spend):
                 --by context, the cost by token kind (read, write, output, input) and the reloads, the base (the
                 first message's context) of the sessions and their agents, the messages and their cost by the
                 context they were sent with per role (coordinator, sub-session, session; the agents apart), and the
                 hand-over simulation (past 300k, 400k, 500k a fresh session restarts at 120k, --handover-usd
                 charged per hand-over, default 3: the ceiling that saves the most); --by output, each kind of
                 output put into the context (a tool's result, a command's, prompts, attachments, hooks' context):
                 its count, estimated tokens and downstream cost (written once, re-read by every later message)
  brain usage --kind all|skill|rule|command|script|mcp|tool|hook|guard|plugin|scheduled [--project P | --all]
                 [--since WHEN] [--until WHEN] [--top N] [--no-scan] [--json]   the usage counters by tool id
                 (brain.tooling, default window 30d): per skill (a Skill call, a slash command, a Read of its SKILL.md,
                 an Agent's prompt naming it), rule (a Rule node cited, an instruction file loaded or read), brain
                 command (program and the registry's subcommand, never an argument), script, MCP tool, Claude Code tool, hook,
                 guard refusal (the guards ledger joined to the transcripts), plugin and scheduled task: its calls,
                 sessions and projects, the token cost that can be attributed, its last use; the OpenTelemetry export
                 adds hook and tool durations and rejected calls when the collector runs; a skill, rule, brain
                 command, MCP tool, hook, plugin or schedule unused for 30 days is marked "retire or merge"
  brain usage quota [--observe PCT [--resets TIME] [--at TIME]] [--window week|5h] [--no-scan] [--json]
                 the plan's quota (brain.quota): --observe notes a get_usage reading (percent used, read at --at,
                 default now; the window resets at --resets, get_usage's resetsAt, default the last reading's moved
                 by whole weeks) in $BRAIN_HOME/usage/quota.jsonl; then the conversion of the ledger's API-price cost
                 into a share of the window, the percent now, at the reset at the last 24 h's pace, what the live
                 sessions have left, how many startable P0/P1 items fit, and the advice (open waves, only P0/P1,
                 none); written to $BRAIN_HOME/usage/quota.json for the cockpit. The conversion uses the readings of
                 the plan in force only (config.json usage.plans); until it has 3 converted readings it says
                 "uncalibrated", leaves the week unconverted and estimates the 5h window from its latest reading. With
                 several accounts named on the machine, it reads the session's own: another's readings and spending
                 are left out, spending that names no account counts, and an "account" line says both
  brain usage guard [--json]   the usage governor (brain.governor, the PreToolUse hook on start_session, Agent and
                 Workflow): the quota windows it reads, the sessions running and the brainstorms open on this
                 machine, the two memory measures (committed memory, available RAM), the caps (config.json usage.guard, lowered by the project's usage:)
                 and what a new session, a brainstorm, a subagent and a workflow would get now (ask at WARN, refuse at
                 CRITICAL, past a cap or while the newest reading is stale); with usage.guard.wave_quota, the wave
                 quota gate's line: the streams that fit now (this session's live streams under max_streams, the
                 week's forecast at its reset under ask_over_pct)
  brain usage allow [--check NAME]... [--hours H] [--reason TEXT]   {owner}'s override of the usage governor for H
                 hours (default 2; 0 ends it), run in their own terminal (the guards refuse it to a session): it lifts
                 the memory and session caps (memory, sessions, brainstorms), or each --check named (critical, warn
                 too; the wave quota gate's streams, wave_quota), never a stale quota reading; each allow and its end
                 are written to the guards ledger. It holds on this machine; with config.json usage.guard.allow_scope
                 "account", its quota checks (critical, warn, wave_quota) and --hours 0 hold on the brain's other
                 machines too (brain.accountlift: a signed line of the seat stream, 24 hours at most), and it says
                 which machines will see it, or why it could not be sent
"""
DECLARE = {   # what each form does (brain.commands._declare); the ledger is a derived store.
    # usage quota also rewrites usage/quota.json, which the governor and the wave quota gate read: another
    # --window would replace the week's forecast there, so it counts as a write
    "usage": {"kind": "read", "flags": {"--rescan": "read", "--observe": "write"}, "hide": ("--all", "--scope"),
              "expose": "machine", "long": True},
    "usage quota": {"kind": "read", "flags": {"--observe": "write", "--window": "write"},
                    "expose": "machine", "long": True},
    "usage guard": {"kind": "read", "expose": "machine", "long": True},
    "usage allow": {"kind": "owner"},
}


def cmd_usage(args, root: Path) -> int:
    """The token ledger read back (brain.usage, brain.cost): the project here or --project's sessions, or every one."""
    projs = _scope(args, root)
    if args.rescan:
        usage.update(rescan=True)
    if args.what == "quota":
        return _quota(args, root, projs)
    if args.what in ("guard", "allow"):
        return _governor(args, root)
    if args.kind:
        return _tooling(args, root, projs)
    led = cost.scoped(cost.load(projs, root, refresh=not (args.no_scan or args.rescan)), projs, args.all)
    by = {"daily": "day", "weekly": "week"}.get(args.report or "", args.by)
    if args.handover_usd is not None and (by != "context" or args.handover_usd < 0):
        raise SystemExit("brain: --handover-usd goes with --by context, 0 or more")
    rep = cost.report(led, _when(args.since, "7d"), _when(args.until), by,
                      usage.plans_from(config.load(root).get("usage")),
                      handover_usd=spend.HANDOVER_USD if args.handover_usd is None else args.handover_usd)
    print(cost.as_json(rep) if args.json else "\n".join(cost.render_report(rep, args.top)))
    return 0


def _tooling(args, root: Path, projs: list[projects.Project]) -> int:
    """brain usage --kind (brain.tooling): the usage counters by tool id, the unused marked."""
    led = cost.scoped(cost.load(projs, root, refresh=not (args.no_scan or args.rescan)), projs, args.all)
    try:
        registry = projects.load(root)
    except (OSError, ValueError):
        registry = {}
    rep = tooling.report(led, projs, _when(args.since, "30d"), _when(args.until), args.kind, registry=registry)
    print(cost.as_json(rep) if args.json else "\n".join(tooling.render(rep, args.top)))
    return 0


def _quota(args, root: Path, projs: list[projects.Project]) -> int:
    """brain usage quota (brain.quota): note a reading, then the forecast of the window."""
    now = usage.now_utc()
    try:
        if args.observe is not None:
            rec = quota.observe(args.observe, args.window, quota.parse_time(args.at, now) if args.at else None,
                                quota.parse_time(args.resets, now) if args.resets else None,
                                usage.plans_from(config.load(root).get("usage")))
            if not args.json:
                print(f"noted: {rec['window']} {rec['pct']:g} % at {rec['at']}, resets {rec['resets']} "
                      f"({quota.readings_file()})")
        elif args.at or args.resets:
            raise quota.QuotaError("--at and --resets go with --observe")
        fc = quota.run(cost.load(projs, root, refresh=not (args.no_scan or args.rescan)), projs, now, args.window,
                       plans=usage.plans_from(config.load(root).get("usage")))
    except quota.QuotaError as exc:
        raise SystemExit(f"brain: {exc}") from None
    print(cost.as_json(fc) if args.json else "\n".join(quota.render(fc)))
    return 0


def _governor(args, root: Path) -> int:
    """brain usage guard | allow (brain.governor): what the usage hook would decide now; the owner's override."""
    if args.what == "allow":
        if args.hours is not None and args.hours < 0:
            raise SystemExit("brain: --hours is 0 or more")
        hours, said = args.hours if args.hours is not None else governor.ALLOW_HOURS, None
        try:
            if _allow_scope() == "account":
                from .. import accountlift
                rec, said = accountlift.allow(str(Path.cwd()), hours, args.reason or "", args.check)
            else:
                rec = governor.allow(hours, args.reason or "", checks=args.check)
        except (ValueError, OSError) as exc:   # a check it does not lift, --check with --hours 0, a locked file
            raise SystemExit(f"brain: {exc}") from None
        if said and args.json:
            print(cost.as_json({**rec, "account": said}))
            return 0
        # with the account's scope, its checks are said on a line of their own, with the end that is applied
        held = [c for c in rec.get("checks", []) if not (said and c in governor.ACCOUNT)]
        if held or not said or not rec:
            print(cost.as_json(rec) if args.json else f"usage guard lifted for {', '.join(held)} until "
                  f"{rec['until']} ({governor.allow_file()})" if rec else "usage guard override ended")
        if said:
            print(accountlift.told(said, hours))
        return 0
    rep = governor.report(str(Path.cwd()))
    print(cost.as_json(rep) if args.json else "\n".join(governor.render(rep)))
    return 0


def _allow_scope() -> str:
    """config.json's usage.guard.allow_scope; the default when it cannot be read: nothing holds the owner's allow."""
    try:
        return governor.settings(str(Path.cwd()))["limits"]["allow_scope"]
    except (Exception, SystemExit):
        return governor.DEFAULTS["allow_scope"]


def register(sub, ctx) -> None:
    us = sub.add_parser("usage", help="the token ledger: what the sessions cost, by project, item, class, phase, "
                                      "tool, command, day...; distributions and script candidates; quota: the plan's "
                                      "quota readings and forecast (zero token)")
    us.add_argument("what", nargs="?", choices=("quota", "guard", "allow"),
                    help="quota: note a get_usage reading (--observe) and forecast the plan's quota window; guard: what "
                         "the usage governor would decide now; allow: the owner's override of it (their own terminal)")
    us.add_argument("--observe", type=float, metavar="PCT",
                    help="quota: the percent used get_usage reads for --window, noted with its time")
    us.add_argument("--window", choices=tuple(quota.WINDOWS), default="week", help="quota: the window (default week)")
    us.add_argument("--resets", metavar="TIME", help="quota: when the window resets (get_usage's resetsAt, ISO; "
                                                     "default the last reading's, moved by whole weeks)")
    us.add_argument("--at", metavar="TIME", help="quota: when the reading was taken (ISO; default now)")
    us.add_argument("--hours", type=float, help="allow: how long the override holds (default 2; 0 ends it)")
    us.add_argument("--reason", help="allow: why, kept with the override")
    us.add_argument("--check", action="append", choices=governor.LIFTABLE, metavar="NAME",
                    help="allow: the check it lifts, repeatable: " + ", ".join(governor.LIFTABLE) + " (default: "
                         + ", ".join(governor.DEFAULT_LIFT) + "; never stale: one get_usage call refreshes it)")
    us.add_argument("--all", action="store_true", help="every session on this machine, whatever its project")
    us.add_argument("--scope", help="the sessions of the projects of a node's subtree in the scope tree (brain "
                                    "scopes): an id, a path of ids, global, . or ..")
    us.add_argument("--since", help="Nd, Nw, today, yesterday, last-week, last-month or YYYY-MM-DD (default 7d)")
    us.add_argument("--until", help="the same, excluded (default: now)")
    us.add_argument("--by", choices=(*cost.DIMS, *spend.DIMS), default="summary",
                    help="one breakdown (default: a summary of project, item, class, phase, tool, command, the "
                         "workflow runs when there are any, and the script candidates; tree: each session's own cost, "
                         "its sub-agents' and its children's, at every level (--top N: the N costliest under each); wave, "
                         "version: a wave's items and the sessions that serve it without one, a version's waves, what "
                         "cannot be attributed apart; workflow: each workflow run; "
                         "agent: each subagent's or workflow agent's label; role: the agents by role (a workflow agent's label "
                         "before its colon, else its phase; a subagent's type) with each model's count and those off "
                         "config.json brief.agent_models; provider, harness, account: where the "
                         "sessions ran; context: the messages by context size per role, the base, the cost by token "
                         "kind and the hand-over simulation; output: the downstream cost of each kind of output)")
    us.add_argument("--report", choices=("daily", "weekly"), help="the same as --by day or --by week")
    us.add_argument("--handover-usd", type=float, metavar="USD",
                    help=f"--by context: a hand-over's price in the simulation (default {spend.HANDOVER_USD:g}: the "
                         "note, the restart, the cache written again)")
    us.add_argument("--kind", choices=("all", *toolids.KINDS),
                    help="the usage counters of a kind of tooling by tool id (all: every kind), the unused for 30 days "
                         "marked retire or merge; the window defaults to 30d")
    us.add_argument("--top", type=_whole, default=cost.TOP, help=f"rows per table (default {cost.TOP}; 0: all)")
    us.add_argument("--no-scan", action="store_true", help="read the ledger as it is, without scanning the "
                                                          "transcripts that changed")
    us.add_argument("--rescan", action="store_true", help="scan every transcript again (after a scanner change)")
    us.add_argument("--json", action="store_true")


run = cmd_usage
