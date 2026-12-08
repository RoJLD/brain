"""``brain rules``: the owner's rules across their sources. ``diff``: compared across this machine's CLAUDE.md, the
brain's global rules, the project's CLAUDE.md and the feedback memory notes, read only (brain.rulesdiff);
``compile`` and ``explain``: the compiled content the session start injects, its levels and its budget
(brain.compiled)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .. import compiled, config, projects, rulesdiff

ORDER = 401   # its place in brain --help's list of commands (brain.commands), after brain lint
PHASE = "early"   # its handlers: early only, before any root is resolved (brain.commands)
USAGE_ORDER = 321   # its usage lines' place in brain --help's epilog, after brain lint's
USAGE = """\
  brain rules diff [--project P] [--json] [--subjects FILE] [--machine-rules FILE] [--global FILE]...
                 [--project-rules FILE]... [--notes DIR]... [--restricted-notes DIR]...
                 read only, at zero token: the rule units of ~/.claude/CLAUDE.md, the brain's global rules
                 (config.json rules), the project's CLAUDE.md and the machine's feedback memory notes, classed
                 identical, near (brain lint rules' measure), one side, and, with a subject list (config.json
                 rules_diff.subjects or --subjects), contradictory (one subject and scope, two values) and to check;
                 the restricted notes (rules_diff.restricted) by name and subjects only; exit 2 when a file named
                 by a flag cannot be read
  brain rules compile [--no-fetch] [--clear] [--json]
                 the compiled content's job, now (the SessionEnd hook starts it detached under config.json
                 compiled.on): main's rules as committed (fetched, then <BRAIN_HOME>/content/current), each level
                 within its cap and the session's total in <BRAIN_HOME>/compiled, the preferences over it held out
                 to an index, and this machine's heartbeat; --clear removes the compiled content instead (the
                 session start then reads the rules as before); exit 2 when no snapshot could be written
  brain rules explain [--project P] [--json] [--check]
                 read only: what the session start injects here and why: the ref and sha, the fetch, each level's
                 size against its cap, its locks, guardrails and preferences, the total against the budget, what a
                 subagent gets and what was held out; --check exits 1 when a lock or a guardrail is over the budget
"""


def early(args) -> int:
    """``brain rules diff|compile|explain``: before any root is resolved (a repo with no graph store has rules too)."""
    if args.rules_cmd == "compile":
        return _compile(args)
    if args.rules_cmd == "explain":
        return _explain(args)
    cfg = config.load()
    project = projects.get(args.project) if getattr(args, "project", None) else None
    if args.root:
        project_dir = Path(args.root).resolve()
    else:
        project_dir = rulesdiff.project_root(project, Path.cwd())

    def paths(values):
        return [Path(v).expanduser() for v in values] if values else None

    try:
        report = rulesdiff.build(cfg, project_dir, machine=Path(args.machine_rules).expanduser()
                                 if args.machine_rules else None,
                                 global_rules=paths(args.global_rules), project_rules=paths(args.project_rules),
                                 notes=paths(args.notes), subjects=Path(args.subjects).expanduser()
                                 if args.subjects else None,
                                 restricted=paths(args.restricted_notes))
    except rulesdiff.RulesDiffError as exc:
        print(f"brain rules diff: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(rulesdiff.to_json(report), ensure_ascii=False, indent=1))
    else:
        print("\n".join(rulesdiff.render(report)))
    return 0


def _compile(args) -> int:
    if args.clear:
        done = compiled.clear()
        print(json.dumps({"cleared": done}) if args.json else
              "brain rules compile: compiled content removed" if done else "brain rules compile: nothing compiled")
        return 0
    try:
        state = compiled.run(config.load(), fetch=not args.no_fetch)
    except (compiled.CompileError, OSError) as exc:
        print(f"brain rules compile: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(state, indent=1))
        return 0
    print(f"compiled {state['ref']}@{state['sha'][:7]} (fetch {state['fetch']}) for "
          f"{len(state['projects'])} folder(s): {', '.join(state['projects'])}")
    if state["over"]:
        print(f"over the budget (a lock or a guardrail is never cut): {', '.join(state['over'])}")
    if not compiled.settings(config.load()).on:
        print("config.json compiled.on is off: the session start reads the rules as before")
    return 0


def _explain(args) -> int:
    x = compiled.explain(config.load(), getattr(args, "project", None))
    print(json.dumps(x, indent=1, ensure_ascii=False) if args.json else "\n".join(compiled.render_explain(x)))
    return 1 if args.check and x["meta"] and x["meta"].get("over") else 0


def register(sub, ctx) -> None:
    ru = sub.add_parser("rules", help=f"{ctx.who}'s rules across their sources: diff (read only), the compiled "
                                      "content: compile, explain")
    rus = ru.add_subparsers(dest="rules_cmd", required=True)
    d = rus.add_parser("diff", help="the rule units of each source classed identical, near, one side, "
                                    "contradictory, to check (read only)")
    d.add_argument("--json", action="store_true", help="each unit's source, line, class, subject and value")
    d.add_argument("--subjects", metavar="FILE",
                   help="the subject list, YAML (default: config.json rules_diff.subjects)")
    d.add_argument("--machine-rules", metavar="FILE", help="instead of ~/.claude/CLAUDE.md")
    d.add_argument("--global", dest="global_rules", metavar="FILE", action="append",
                   help="instead of the brain's global rules (config.json rules); repeatable")
    d.add_argument("--project-rules", metavar="FILE", action="append",
                   help="instead of the project's CLAUDE.md files; repeatable")
    d.add_argument("--notes", metavar="DIR", action="append",
                   help="a memory folder instead of every project's on this machine; repeatable")
    d.add_argument("--restricted-notes", metavar="DIR", action="append",
                   help="a restricted memory folder, read for note names and subjects only, instead of "
                        "config.json rules_diff.restricted; repeatable")
    c = rus.add_parser("compile", help="the compiled content's job, now: main's rules, each level within its cap "
                                       "and the session's total, the heartbeat")
    c.add_argument("--no-fetch", action="store_true", help="the ref as it is here, no fetch")
    c.add_argument("--clear", action="store_true", help="remove the compiled content instead")
    c.add_argument("--json", action="store_true", help="the state written (compiled/state.json)")
    e = rus.add_parser("explain", help="what the session start injects here and why (read only)")
    e.add_argument("--json", action="store_true", help="the settings, the job's state and the folder's meta.json")
    e.add_argument("--check", action="store_true", help="exit 1 when a lock or a guardrail is over the budget")
