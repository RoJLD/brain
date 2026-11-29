"""``brain branches``: the registry's branches beyond tidy (brain.branches): the unmerged idle ones, the code host's
delete-at-merge setting (a plan, then the owner's --apply), and the archives kept before a remote branch is deleted
(list, archive, prune, restore).
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from .. import branches, config
from ._common import _scope

ORDER = 294   # its place in brain --help's list of commands (brain.commands), after tidy
USAGE_ORDER = 143   # its usage lines' place in brain --help's epilog, after tidy's
USAGE = """\
  brain branches [--project P | --all] [--json]   at zero token, each repo's branches NOT merged into its default
                        branch and idle config.json branches.idle_days (14) days or more, with their last commit and
                        PR (git's refs as last fetched; one gh pr list per repo where some hang): work left hanging,
                        the signal the raw branch total hides (brain health branches and brain alerts say the same)
  brain branches settings [--project P | --all] [--apply] [--json]   the code host's delete_branch_on_merge per
                        config.json branches.delete_on_merge ({owner: bool, owner/name: bool}, a repo's entry over its
                        owner's): the plan (gh api, read only), then --apply sets each difference (gh api -X PATCH),
                        {owner}'s gesture: outside a Claude Code session only, where it prints the brain queue add
  brain branches archived [--project P | --all] [--repo R] [--json]   the archives kept before a deletion (config.json
                        branches.archive: refs/archive/<date>/<branch> on origin, or bundles in its store), each with
                        its class (merged, unmerged, memory), its retention and when it expires
  brain branches archive BRANCH... [--project P] [--repo R] [--delete]   archive origin's named branches per the
                        policy (merged or not); --delete then deletes them from origin in the same atomic push, the
                        tip leased ({owner}'s: outside a session only)
  brain branches prune [--project P | --all] [--repo R] [--apply]   the archives past their retention, then --apply
                        deletes them (--json: every archive with its expiry, nothing deleted)
                        (origin's refs, the bundles' files; {owner}'s: outside a session only)
  brain branches restore BRANCH [--project P] [--repo R] [--date YYYY-MM-DD]   put a branch back on origin from its
                        latest archive (or that day's); refused when origin has the branch already
"""


def _scope_args(args) -> list[str]:
    if getattr(args, "all", False):
        return ["--all"]
    p = getattr(args, "project_obj", None)
    return ["--project", p.name] if p is not None else []


def _repos(args, root: Path) -> list[branches.RepoRef]:
    refs = branches.repos(_scope(args, root))
    if getattr(args, "repo", None):
        refs = [r for r in refs if r.name == args.repo.lower()]
        if not refs:
            raise SystemExit(f"brain branches: no repo {args.repo} in this scope (brain branches lists them)")
    return refs


def _one(args, root: Path) -> branches.RepoRef:
    refs = _repos(args, root)
    if len(refs) != 1:
        raise SystemExit("brain branches: this project spans several repos: --repo NAME ("
                         + ", ".join(r.name for r in refs) + ")")
    return refs[0]


def _failed(lines: list[str]) -> int:
    return 1 if any(ln.startswith("failed") for ln in lines) else 0


def _health(args, root: Path, cfg) -> int:
    data = branches.rows(_scope(args, root), cfg, prs=True)
    print(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) if args.json
          else "\n".join(branches.render(data)))
    return 0


def _settings(args, root: Path, cfg) -> int:
    plan = branches.settings_plan(_scope(args, root), cfg)
    if args.json and not args.apply:
        print(json.dumps(plan, ensure_ascii=False, indent=1, sort_keys=True))
        return 0
    print("delete_branch_on_merge (config.json branches.delete_on_merge):")
    print("\n".join(branches.render_settings(plan)) or "  no GitHub repo in this scope")
    if args.apply:
        lines = branches.settings_apply(plan, _scope_args(args))
        print("\n".join(f"  {ln}" for ln in lines))
        return _failed(lines)
    n = sum(1 for d in plan if d["action"] == "set")
    print(f"settings: dry run, nothing changed: {n} to set; brain branches settings --apply sets them "
          f"({config.owner_of()}'s, from their terminal or the queue)")
    return 1 if any(d["action"] == "error" for d in plan) else 0


def _archived(args, root: Path, cfg) -> int:
    """archived, and prune: the expired ones, deleted with --apply."""
    prune, apply = args.branches_cmd == "prune", getattr(args, "apply", False)
    lines: list[str] = []
    out = []
    for r in _repos(args, root):
        items, note = branches.archived(r, cfg) if not r.error else ([], "")
        if args.json:
            out.append({"project": r.project, "repo": r.name, "slug": r.slug, "error": r.error, "note": note,
                        "archives": [asdict(a) for a in items]})
            continue
        items = [a for a in items if a.expired] if prune else items
        print("\n".join(branches.render_archived(r, items, note)))
        if prune and apply:
            done = branches.prune(r, items, scope_args=_scope_args(args), cfg=cfg)
            lines += done
            print("\n".join(f"  {ln}" for ln in done) or "  nothing to prune")
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True))
    elif prune and not apply:
        print("prune: dry run, nothing deleted; brain branches prune --apply deletes the expired archives "
              f"({config.owner_of()}'s, from their terminal or the queue)")
    return _failed(lines)


def _archive(args, root: Path, cfg) -> int:
    lines = branches.archive_command(_one(args, root), args.branch, delete=args.delete, scope_args=_scope_args(args))
    print("\n".join(lines))
    return _failed(lines)


def _restore(args, root: Path, cfg) -> int:
    ok, msg = branches.restore(_one(args, root), args.branch, args.date, cfg)
    print(msg, file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


HANDLERS = {None: _health, "settings": _settings, "archived": _archived, "prune": _archived, "archive": _archive,
            "restore": _restore}


def cmd_branches(args, root: Path) -> int:
    """``brain branches``: the unmerged idle branches, or one of its subcommands (brain.branches)."""
    return HANDLERS[args.branches_cmd](args, root, config.load(root))


def register(sub, ctx) -> None:
    who = ctx.who
    br = sub.add_parser("branches", help="each repo's unmerged idle branches; the code host's delete-at-merge "
                                         "setting (plan, then --apply); the archives kept before a deletion")
    br.add_argument("--project", default=argparse.SUPPRESS, help="a registered project (same as brain --project)")
    br.add_argument("--all", action="store_true", help="every project of the registry")
    br.add_argument("--json", action="store_true", help="the rows as JSON")
    bs = br.add_subparsers(dest="branches_cmd")
    st = bs.add_parser("settings", help="delete_branch_on_merge per config.json branches.delete_on_merge: the plan, "
                                        f"then --apply ({who}'s, outside a Claude Code session)")
    st.add_argument("--all", action="store_true", default=argparse.SUPPRESS, help="every project of the registry")
    st.add_argument("--apply", action="store_true", help=f"set each difference with gh api -X PATCH ({who}'s)")
    st.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="the plan as JSON (no --apply)")
    ad = bs.add_parser("archived", help="the archives (refs/archive/<date>/<branch> on origin, bundles) and when "
                                        "each expires")
    ad.add_argument("--all", action="store_true", default=argparse.SUPPRESS, help="every project of the registry")
    ad.add_argument("--repo", help="one repo of the project, by name")
    ad.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="the archives as JSON")
    ar = bs.add_parser("archive", help="archive origin's named branches per config.json branches.archive; --delete "
                                       f"then deletes them ({who}'s)")
    ar.add_argument("branch", nargs="+", metavar="BRANCH")
    ar.add_argument("--repo", help="the repo, by name, when the project spans several")
    ar.add_argument("--delete", action="store_true", help="then delete them from origin, their tips leased "
                                                          f"({who}'s, outside a Claude Code session)")
    pr = bs.add_parser("prune", help=f"the archives past their retention, then --apply deletes them ({who}'s)")
    pr.add_argument("--all", action="store_true", default=argparse.SUPPRESS, help="every project of the registry")
    pr.add_argument("--repo", help="one repo of the project, by name")
    pr.add_argument("--apply", action="store_true", help=f"delete them ({who}'s, outside a Claude Code session)")
    pr.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="the archives as JSON (no deletion)")
    rs = bs.add_parser("restore", help="put a branch back on origin from its latest archive")
    rs.add_argument("branch", metavar="BRANCH")
    rs.add_argument("--repo", help="the repo, by name, when the project spans several")
    rs.add_argument("--date", help="that day's archive (YYYY-MM-DD), not the latest")


run = cmd_branches
