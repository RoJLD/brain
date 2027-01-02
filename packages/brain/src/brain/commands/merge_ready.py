"""``brain merge-ready <pr>``: the merge gate's question at zero token: exit 0 (and a stamp for the head) or the list
of what blocks (brain.mergeready).
"""

from __future__ import annotations

import json
import sys
from functools import partial
from pathlib import Path

from ..inventory import AuditError

ORDER = 502   # its place in brain --help's list of commands (brain.commands), after merge-check
PHASE = "early"   # its handlers: early only, before any root is resolved (brain.commands)
USAGE_ORDER = 161
USAGE = """\
  brain merge-ready PR [--repo-dir D] [--slug OWNER/NAME] [--remote R] [--no-fetch] [--no-wait] [--json]
                        the merge gate: the PR open and not a draft; the base and its head fetched again, main not
                        moved under a file the PR touches; brain merge-check on the head against that merge base;
                        every CI check green on it (one failed blocks at once; one still running, when nothing else
                        blocks, is awaited: read again every config.json merge.ci_poll_seconds, default 20, for
                        merge.ci_wait_seconds at most, default 2700, then it blocks naming the checks still running; a
                        head that changes meanwhile blocks; --no-wait: it blocks at once; a repo whose config.json
                        merge.repos.<owner/name>.ci is false and whose head reports none: a local block, which only
                        brain ship's local checks answer); the review's stamp for the head (or, none here, its
                        commit status brain/review from a login of merge.review_signers, default the owner)
                        with no finding open but a low filed as an item (none for a PR whose every file
                        merge.repos.<owner/name>.review_exempt covers); for a public repo, the public check's
                        stamp (none valid here: the check run on the
                        head in a scratch worktree, its commits beyond the base, and stamped when green); nothing
                        private in the PR's title and
                        body (a private repo's: no secret); with claims on (config.json coordination.claims), no
                        earlier open PR naming an item its changelog fragments name (same-item; gh pr list, fail
                        closed). Exit 0, a stamp under
                        <BRAIN_HOME>/merge-ready and the head to merge (gh pr merge --match-head-commit), else exit 1
                        and what blocks (2: gh or git failed)
  brain merge-ready PR --test [--python P] [...]   and, once nothing blocks, the PR merged onto the base as it is now,
                        as GitHub merges it, and brain test --changed --strict run there in a scratch worktree
                        (merged-tree; a head that holds the base's tip: its own CI ran on that tree); red, or code with
                        no test chosen, blocks
  brain merge-ready PR --with PR... [--test] [--python P] [...]   the PRs merged together, in that order: each
                        through the gate alone, then integrated on the base by git merge-tree with the repo's merge
                        driver (nothing checked out; a head that conflicts left out), the merge order said, and each
                        PR GitHub will see conflicting once those before it merge (a new head needed: not ready, no
                        stamp); the tests brain impact chooses for the set, run by --test in a scratch worktree; a
                        stamp per head ready as it is; exit 0 when the whole set is ready
"""


def _ids(values) -> list[str]:
    return [v.strip() for x in values or [] for v in str(x).split(",") if v.strip()]


def _together(args, top: Path) -> int:
    from .. import mergeready, mergetogether
    prs = list(dict.fromkeys([str(args.pr), *_ids(args.with_)]))
    try:
        t = mergetogether.check(top, prs, args.slug or "", args.remote or "", fetch=not args.no_fetch,
                                test=args.test, python=args.python or "", project=getattr(args, "project", "") or "",
                                wait=_wait(args))
    except (AuditError, mergeready.GateError) as exc:
        print(f"brain merge-ready: {exc}", file=sys.stderr)
        return 2
    try:
        written = [str(f) for f in mergetogether.stamps(t)]
    except OSError as exc:
        print(f"brain merge-ready: a stamp was not written: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({**t.to_json(), "stamps": written}, ensure_ascii=False, indent=1))
    else:
        print("\n".join(mergetogether.lines(t)))
        for f in written:
            print(f"stamp: {f}")
    return 0 if t.ready else 1


def _wait(args):
    """The CI wait of config.json merge (brain.mergeready.ci_wait_of), its progress on stderr; None for --no-wait."""
    from .. import mergeready
    if args.no_wait:
        return None
    return mergeready.ci_wait_of(say=lambda line: print(line, file=sys.stderr, flush=True))


def _set(args) -> int:
    """--with's path: PRs merged together."""
    from .merge_check import git_top
    try:
        return _together(args, Path(git_top(Path(args.repo_dir or ".").resolve())))
    except AuditError as exc:
        print(f"brain merge-ready: {exc}", file=sys.stderr)
        return 2


def early(args) -> int:
    """Any checkout of the PR's repo (a worktree too); gh reads the PR."""
    from .. import mergeready
    from .merge_check import git_top
    if args.with_:
        return _set(args)
    if args.python and not args.test:
        print("brain merge-ready: --python goes with --test", file=sys.stderr)
        return 2
    try:
        top = Path(git_top(Path(args.repo_dir or ".").resolve()))
        gate = partial(mergeready.gate, top, args.pr, args.slug or "", args.remote or "", fetch=not args.no_fetch,
                       view=mergeready.gh_view)
        g = gate(wait=_wait(args))
        if args.test:
            from .. import mergetogether
            mergetogether.check_alone(g, top, args.remote or "", args.python or "",
                                      getattr(args, "project", "") or "", regate=gate)
    except (AuditError, mergeready.GateError) as exc:
        print(f"brain merge-ready: {exc}", file=sys.stderr)
        return 2
    out = g.to_json()
    from .. import merger
    elsewhere = merger.elsewhere(repo=g.slug)   # central mode: the READY is advice here, the merge the merger's
    if elsewhere:
        out["merger"] = elsewhere
        print(f"brain merge-ready: warning: {elsewhere}", file=sys.stderr)
    if g.ready:
        try:
            out["stamp"] = str(mergeready.stamp(g))
        except OSError as exc:
            print(f"brain merge-ready: ready, but the stamp was not written: {exc}", file=sys.stderr)
            return 2
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print("\n".join(mergeready.lines(g)))
        if g.ready:
            print(f"stamp: {out['stamp']}")
    return 0 if g.ready else 1


def register(sub, ctx) -> None:
    mr = sub.add_parser("merge-ready", help="the merge gate: exit 0 (and a stamp for the head) or what blocks the PR: "
                                            "open, fresh on its files, merge-check, CI green, reviewed, public "
                                            "stamp, body")
    mr.add_argument("pr", help="the PR's number (or its URL or branch, as gh pr view takes it)")
    mr.add_argument("--repo-dir", metavar="D", help="a checkout of the PR's repo (default: the current folder)")
    mr.add_argument("--slug", metavar="OWNER/NAME", help="the GitHub repo (default: the remote's)")
    mr.add_argument("--remote", help="the remote the base and the head are fetched from (default: origin)")
    mr.add_argument("--no-fetch", action="store_true", help="the base and the head as last fetched")
    mr.add_argument("--no-wait", action="store_true", help="a CI check still running on the head blocks at once "
                                                           "(default: awaited, config.json merge.ci_wait_seconds)")
    mr.add_argument("--with", dest="with_", action="append", metavar="PR",
                    help="another PR merged with it, in this order (repeatable, or comma-separated)")
    mr.add_argument("--test", action="store_true", help="run the tests of the PR's merge onto the base as it is now "
                                                        "(brain test --strict), or those brain impact chooses for the "
                                                        "set (--with), in a scratch worktree of the merged commit")
    mr.add_argument("--python", metavar="P", help="--test: the Python that runs pytest (default: this one)")
    mr.add_argument("--json", action="store_true")
