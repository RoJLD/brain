"""``brain check``: records check, no conflict marker in the store, journals, decision logs and records, then
research_graph check (--all: every project's, then the registry and the ids across every store; in a brain's own
root, that registry check too).
"""

from __future__ import annotations

import sys
from pathlib import Path

from .. import docjoin, neutral, overlap, public
from ._common import _project, _scope, _store, root_of
from ._stores import (_check_store, _each_store, _merge_marks, _registry_scope, _registry_too, check_registry,
                      say_absent)

ORDER = 120   # its place in brain --help's list of commands (brain.commands)
PHASE = "both"   # its handlers: early first, then run with the root (brain.commands)
USAGE_ORDER = 120   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain check [--all]   the records (schema, ids, secret scan), the open items attached to no milestone (a warning),
                        the open items in no wave whose placement names a reached wave (a warning with its fix,
                        docs/placements.md « Stale placements »; one still in a reached wave: the waves' line),
                        the proposed specs ready to turn active (a warning), the hard-rule ratio (Rule nodes with an enforced_by edge; a soft rule is a warning), the
                        generated views (a stale one: a warning on the default branch, an error under config.json
                        views.strict; one views: line on another branch; a warning outside git; brain views,
                        docs/views.md), members.yaml and the owner-decides answers' signatures (brain identity:
                        warnings, errors under config.json identity.require_signed; nothing without members.yaml,
                        docs/identity.md), a text of the brain restating another (config.json overlap: a warning,
                        docs/overlap.md), a priority of the owner's card set more than 14 days ago, in the brain that
                        holds the card (a warning, docs/owner.md), then research_graph check (given
                        the project's other repos' checkouts, where the anchors of their Doc, Test and Workflow nodes are read); --all: every
                        project's, then the registry
                        (its keys, repos, stacks, code_index), the tier registry (every capability and stack declares
                        its class, profile, requirements, cost and fallback) and the ids, unique across every store of
                        every project (an id shared on purpose is waived under shared_ids:), and the edges between
                        stores (an edge may name another store's id: one whose end is in no store is an error with
                        --all, a warning in a brain's own root without it); at a root several projects share, each
                        one's stores (the root's own checks are its owner's). The registry's check judges the
                        projects' formats: and migrations: declarations; --formats then runs their check: commands
                        (brain formats check, opt-in: never on a plain brain check). The stale worktrees and merged
                        branches line (brain tidy) is read from the last measure, cached with its age by brain tidy,
                        refresh's tidy, the alerts pass (one project per pass, a line 6 h old) and --hygiene, which measures it now; older
                        than a day it says stale, never measured it says so: a plain check runs no git scan for it
  brain check --public [--repo DIR] [--remote NAME] [--history] [--engine] [--json]   before a push to a public repo
                        (config.json public.repos), at zero token: no denied term (public.deny, and the names derived
                        from the brain's registries: public.derive, brain.denylist), secret, e-mail or home
                        folder, data or sealed file, nor a domain's patterns (public.patterns, public.refuse), nor the
                        personal graph's decision ids and titles or another project's ids (brain.privateids) in the
                        tracked files, nor in a changelog fragment an ADR a records worktree holds and the store not
                        yet (brain.fragmenttitles), and with --history in the commits beyond the remote's default
                        branch, pushed or not (gitleaks too when on the PATH); green with --history, it stamps HEAD
                        for the public guard on git push and the merge gate, with the base it read beyond, keyed by
                        the engine version, the rules' hash and gitleaks (a change of any: rerun it); --engine:
                        the files brain boundary sends to the engine, in this checkout (a dry run)
  brain check --public --history [--pr-body FILE]   also, in what those commits add, in their messages and in the
                        branch's open PR (its title and body, by gh), no passage copied from a private repo of the
                        registry on this machine: 8 words of a commit subject, 12 of a document (brain.privatecopy);
                        --pr-body reads a PR's text from FILE (- for stdin) before the PR is opened
  brain check --history [--repo DIR] [--since DAY]   without --public: the audit of the default branch's history
                        (origin/HEAD, else main or master), run on the merger: each first-parent commit since DAY
                        (30 days back by default) is a pull request's merge (« Merge pull request #N ») or a squash
                        naming its PR (« ... (#N) »); any other is an error, exit 1: a push that went around the
                        pre-push hook (brain prepush install, git push --no-verify)
  brain check --public --private-text   the same, and the tracked files against the personal brain's rules and
                        notes by windows of 8 words (a sentence copied from a rule or a note): before each tag; it
                        never stamps
  brain check --public --refresh   the same with --history in every local checkout of a public repo (the
                        registry's repos whose remote is in public.repos), by this engine: what the installer's -Apply
                        and brain update run after an install, so that no stamp is left of the old engine; a HEAD
                        already stamped is left, a checkout with uncommitted work skipped and named
"""
DECLARE = {   # what each form does (brain.commands._declare); hidden: --formats, which starts the commands
    # that projects declare, the options that only serve --public or --history, and --json, which only --public reads
    "check": {"kind": "read", "flags": {"--public": "write"}, "output": "text", "expose": "core", "long": True,
              "hide": ("--all", "--formats", "--repo", "--remote", "--history", "--since", "--engine", "--pr-body",
                       "--json", "--private-text", "--refresh")},
}


def cmd_check(args, root: Path) -> int:
    rc = _cmd_check(args, root)
    if getattr(args, "formats", False):   # opt-in (PF-1): the projects' format checks, after the rest
        from .formats import run_scope
        print("== formats")
        rc = run_scope(_scope(args, root, root_shared=True)) or rc
    return rc


def _cmd_check(args, root: Path) -> int:
    _merge_marks(root, "brain refresh regenerates them")
    scope = [] if args.all else _scope(args, root, root_shared=True)
    if args.all or len(scope) > 1:   # every project, or the projects that share this root
        rc = _each_store(args, root, sync=False, check=True, **({"scope": scope} if scope else {}))
    else:
        say_absent(root)   # the projects not on this machine, once (brain.partial)
        rc = _check_store(args, root, _store(args, root))
        if _registry_too(args, root):   # a brain's own root: its own data too, as refresh checks it
            print("== registry")
            rc = check_registry(root, _registry_scope(root)) or rc
            for line in docjoin.check_lines(root, _project(args, root).name):   # a document under docgraph/ the join leaves out (wi-brain-docgraph-read)
                print(f"warning: {line}")
    if neutral.applies(root):   # a text of the brain restated in another, whatever the branch (wi-brain-rule-overlap)
        for line in overlap.check_lines(root):
            print(f"warning: {line}")
    from .. import owner
    if owner.is_home(root):   # the owner's priority of the moment, too old to push back on (wi-brain-owner-commands)
        for line in owner.check_lines(root, owner.today()):
            print(f"warning: {line}")
    return rc


def register(sub, ctx) -> None:
    ck = sub.add_parser("check", help="records check, no conflict marker in the store, journals, decision logs and "
                                      "records, then research_graph check (--all: every project's, then the "
                                      "registry and the ids across every store; in a brain's own root, that "
                                      "registry check too)")
    ck.add_argument("--all", action="store_true", help="every project of the registry, then the registry's keys, "
                                                       "repos, stacks and code_index, the ids across every store and "
                                                       "the edges between stores (one to an id in no store: an error)")
    ck.add_argument("--formats", action="store_true", help="then run the projects' format checks (projects.yaml "
                                                           "formats: check:, as brain formats check does): opt-in")
    ck.add_argument("--hygiene", action="store_true", help="measure the stale worktrees and merged branches line "
                                                           "now (brain tidy's git scan) and cache it; without it, "
                                                           "the line cached by brain tidy, refresh, a check "
                                                           "--hygiene or the alerts pass, with its age")
    ck.add_argument("--public", action="store_true", help="before a push to a public repo: no private term, secret, "
                                                          "personal data, data file or domain pattern (brain.public)")
    ck.add_argument("--repo", help="--public, --history: the checkout to check (default: --root, else the current "
                                   "folder)")
    ck.add_argument("--remote", help="--public: the remote the push goes to (default: the one of public.repos, "
                                     "else origin)")
    ck.add_argument("--history", action="store_true", help="--public: the commits beyond the remote's default "
                                                           "branch too, pushed or not; a green check stamps "
                                                           "HEAD for the public guard; alone: the audit that every first-parent commit of main came "
                                                           "from a pull request (brain.prepush)")
    ck.add_argument("--since", metavar="DAY", help="--history alone: the audit from DAY (YYYY-MM-DD; default 30 "
                                                   "days back)")
    ck.add_argument("--engine", action="store_true", help="--public: the engine side of this checkout "
                                                          "(boundary.yaml), the extraction's dry run")
    ck.add_argument("--pr-body", metavar="FILE", help="--public --history: the PR's text to check with the commits, a "
                                                      "file ('-' for stdin), before the PR is opened (default: the "
                                                      "branch's open PR, read by gh)")
    ck.add_argument("--json", action="store_true", help="--public: stable keys")
    ck.add_argument("--private-text", action="store_true",
                    help="--public: also the tracked files against the personal brain's rules and notes, by windows "
                         "of 8 words (brain.privatetext), before a tag; never stamps")
    ck.add_argument("--refresh", action="store_true", help="--public: --history in every local checkout of a public "
                                                           "repo (the registry's), by this engine; a checkout with "
                                                           "uncommitted work is skipped and named")


def _pr_text(spec: str | None) -> str | None:
    """The text of --pr-body: a file, '-' for stdin, None when it is not given."""
    if not spec:
        return None
    raw = sys.stdin.buffer.read() if spec == "-" else Path(spec).read_bytes()   # never the console's code page
    return raw.decode("utf-8-sig", "replace")


def _public(args) -> int:
    """brain check --public, in the checkout --repo names, else the root's."""
    try:
        body = _pr_text(args.pr_body)
    except OSError as exc:
        print(f"brain check --public: --pr-body {args.pr_body}: {exc}")
        return 2
    return public.main(Path(args.repo).resolve() if args.repo else root_of(args) or Path.cwd(), history=args.history,
                       remote=args.remote or "", engine=args.engine, as_json=args.json, text=args.private_text,
                       pr_body=body)


def early(args) -> int | None:
    if args.since and not (args.history and not args.public):
        print("brain check: --since goes with --history alone (the audit of main's history)")
        return 2
    if args.history and not args.public:   # the audit of main's first-parent history (wi-brain-main-prepush-guard)
        from .. import prepush
        root = root_of(args)
        code, lines = prepush.audit_lines(Path(args.repo).resolve() if args.repo else root or Path.cwd(),
                                          args.since or "")
        print("\n".join(lines))
        return code
    if args.public and args.refresh:   # the installer's -Apply and brain update, after an install
        code, lines = public.refresh(root=root_of(args))
        print("\n".join(lines))
        return code
    if args.public:  # a public repo has no graph store: before find_root
        return _public(args)
    if args.pr_body:
        print("brain check: --pr-body goes with --public --history")
        return 2
    return None


run = cmd_check
