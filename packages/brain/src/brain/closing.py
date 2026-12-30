"""``brain close ITEM --pr "repo #N"``: an item's definition of done in one command, at zero token (the shipping
process's third step: what a session ran by hand after each merge, item close, journal, features set, the fragment's
check, the milestones, tidy).

From the merged PR (``gh pr view``: its title, body, merge date, head branch and files) and the graph:

- the item closed done with the PR (after the refs its ``props.pr`` holds already) and the merge's date, its outcome
  the PR's title unless ``--outcome``; an item already closed is left as it is;
- a journal line, :func:`brain.graph.close_line`'s, at the end of today's entry (a new entry when today has none);
- the features the PR's title or body names with a status (``feat-x: have``, brain.features.named; a feature's
  ``public_id`` names it too), set as ``brain features sync-prs`` sets them: its status, ``status_pr`` and
  ``status_merged``, a PR already applied (its merge not after ``status_merged``) left out, and so is a PR of another
  repo than the ones that deliver the feature, a feature with no delivering repo known, or a status below its own
  (brain.features.refusal: a records PR quoting an engine feature's declaration sets nothing), each listed as left;
- its changelog fragment checked: a fragment the PR carries (brain.closemerged.is_fragment) named after the item
  (``<item>.md``, ``<item>-<section>.md``); none is said, never refused;
- the milestones it moves checked: each milestone the item is ``part_of`` with no open member left is listed with its
  trigger, for a judgement (a trigger is prose: reaching it stays a ``brain item set``);
- the item's claim released (brain.claims.release_on_merge, wi-brain-claims-release-on-merge), when claims are on and
  the item is closed on origin's default branch as last fetched (a close still in its PR keeps it until a later run):
  any seat's, whatever its lease; a claim taken after the merge stays; a remote that cannot be read is said and stops
  nothing; the step runs whatever the item's status here, so a run again after a failure or after the close's PR
  merged releases it;
- its worktree and branch removed by brain tidy's own plan, narrowed to the PR's head branch (never an unmerged branch,
  a dirty or locked worktree, one an open session holds or the shell stands in: the plan says to cd out of it); the
  PR's merge stands for tidy's idle rule (wi-brain-tidy-at-close), so a worktree no session is known to hold goes at
  once, not 24 hours later, unless it holds what git ignores and would delete with it (a ``.env``, data, outputs:
  named, kept). The head branch counts as merged when its tip is on the head commit the PR merged (``headRefOid``):
  a squash or rebase merge leaves no ancestry; a tip with commits the PR did not merge is kept.

The plan first; ``--write`` applies it, refused while the PR is not merged or the item is unknown.

**Where it is recorded** (wi-brain-close-write-stale-checkout): ``--write`` edits the store and the journal of the
checkout it runs from. In the main checkout, or in one behind origin's default branch, those edits stay uncommitted in
a folder others pull, or miss what main brought: the plan opens with a WARNING that says which it is and the commands
of the way out, as typed: the close in a fresh worktree, or, in a linked worktree that is only behind, the merge that
comes first (:func:`checkout_of`; origin is fetched before, within :data:`FETCH_S` seconds). It refuses nothing, and
says nothing when nothing would be recorded: tidying is left alone.
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Callable

from . import claims, closemerged, drawings, features, graph, milestones, notes, tidy, typologies

REF = re.compile(r"^\s*(?:(?P<repo>[\w.-]+)\s+)?#?(?P<n>\d+)\s*$")
OPEN = ("todo", "doing", "blocked", "pending")   # an open member keeps its milestone from being reached
FIELDS = "number,title,body,state,mergedAt,headRefName,headRefOid,files"
FETCH_S = 10   # the time origin gets to answer: past it, its default branch is compared as last fetched


class CloseError(RuntimeError):
    """The PR could not be read, or its reference is not one."""


@dataclass
class PR:
    repo: str
    number: int
    title: str = ""
    body: str = ""
    state: str = ""          # OPEN, CLOSED, MERGED (gh's)
    merged_at: str = ""      # ISO timestamp, '' when not merged
    head: str = ""           # its head branch
    files: list[str] = field(default_factory=list)
    head_oid: str = ""       # the head commit it merged ('' when gh did not say)

    @property
    def ref(self) -> str:
        return f"{self.repo} #{self.number}"

    @property
    def day(self) -> str:
        return self.merged_at[:10]


@dataclass
class Milestone:
    id: str
    title: str
    trigger: str
    open: list[str]          # its members still open once the item is closed


@dataclass
class Checkout:
    """The checkout a close would be recorded in, when it is not the place for it (:func:`checkout_of`)."""
    top: str
    main: bool               # the repo's main checkout, not a linked worktree
    behind: int              # the commits of base it lacks
    base: str                # origin's default branch
    unread: str              # why origin was not fetched ('': fetched), so base is as last fetched
    way: str                 # the way out: a fresh worktree, a merge into this one, or none: base lacks the item
    commands: list[str]      # what takes it, as typed

    def lines(self, written: bool) -> list[str]:
        """What the plan (``written``: what --write) says of it, the commands four spaces in."""
        unknown = f"origin did not answer ({self.unread}): whether it is behind {self.base} is not known"
        if not self.main and not self.behind:
            return [f"note: {self.top}: {unknown}"]
        where = ["the main checkout"] if self.main else []
        left = ["its edits stay there uncommitted and can block the next git pull"] if self.main else []
        if self.behind:
            asof = f" as last fetched ({self.unread})" if self.unread else ""
            where.append(f"{self.behind} commit(s) behind {self.base}{asof}")
            left.append(f"it lacks what {self.base} brought since")
        elif self.unread:
            left.append(unknown)
        said = "this close was recorded in" if written else "--write would record this close in"
        then = {(FRESH, False): "record it in a fresh worktree instead:",
                (FRESH, True): "record it again in a fresh worktree, then drop these edits:",
                (MERGE, False): f"merge {self.base} into it first:",
                (MERGE, True): f"commit these edits, then merge {self.base} into it:",
                (ABSENT, False): f"{self.base} does not hold the item yet: merge the pull request that adds it first",
                (ABSENT, True): f"{self.base} does not hold the item yet: commit these edits with the item itself",
                }[self.way, written]
        todo = self.commands[:1] if self.way == MERGE and written else self.commands
        return [f"WARNING: {said} {self.top}, {', '.join(where)}: {'; '.join(left)}", f"  {then}",
                *(f"    {c}" for c in todo)]


@dataclass
class Plan:
    item: str
    status: str              # the item's status before the close ('' when unknown)
    pr: PR
    refs: str = ""           # props.pr once closed
    outcome: str = ""
    line: str = ""           # the journal's line
    features: list[tuple[str, str, str]] = field(default_factory=list)   # (feature, its status, the new one)
    features_done: list[str] = field(default_factory=list)   # named, already applied
    features_unknown: list[str] = field(default_factory=list)   # named, not a feature
    features_left: list[tuple[str, str]] = field(default_factory=list)   # (feature, why the PR does not set it)
    fragments: list[str] = field(default_factory=list)       # the PR's fragments named after the item
    other_fragments: list[str] = field(default_factory=list)
    milestones: list[Milestone] = field(default_factory=list)
    tidy: tidy.RepoPlan | None = None
    tidy_note: str = ""
    problems: list[str] = field(default_factory=list)        # what refuses --write
    owner: str = ""          # why a PR does not close it: the owner's clause (a life item), '' when none
    project: str = ""        # the project whose claim of the item the merge releases ('' : none looked for)
    root: Path | None = None   # the brain whose config.json says whether claims are on
    claims: list[str] = field(default_factory=list)          # the claim step's lines (brain.claims.release_on_merge)
    drawing: str = ""        # the item's mockup nobody compared (brain.drawings.close_note), '' when none
    checkout: Checkout | None = None   # where --write would record it, when that is not the place (checkout_of)

    @property
    def closes(self) -> bool:
        return self.status in OPEN and not self.owner

    @property
    def records(self) -> bool:
        """Whether --write would edit the store or the journal (the rest is the claim's and tidy's)."""
        return not self.problems and (self.closes or bool(self.features))

    def as_dict(self) -> dict:
        steps = [{"kind": s.kind, "target": s.target, "remove": s.remove, "why": s.why}
                 for s in (self.tidy.steps if self.tidy else [])]
        return {"item": self.item, "status": self.status, "close": self.closes, "owner": self.owner,
                "pr": {"ref": self.pr.ref, "title": self.pr.title, "state": self.pr.state,
                       "merged": self.pr.merged_at, "head": self.pr.head},
                "refs": self.refs, "outcome": self.outcome, "journal": self.line,
                "features": [{"id": f, "from": old, "to": new} for f, old, new in self.features],
                "features_applied": self.features_done, "features_unknown": self.features_unknown,
                "features_left": [{"id": f, "why": why} for f, why in self.features_left],
                "fragments": self.fragments, "other_fragments": self.other_fragments,
                "milestones": [{"id": m.id, "title": m.title, "trigger": m.trigger, "open": m.open}
                               for m in self.milestones],
                "drawing": self.drawing, "tidy": steps, "tidy_note": self.tidy_note, "claims": self.claims, "problems": self.problems,
                "checkout": asdict(self.checkout) if self.checkout else None}


FRESH, MERGE, ABSENT = "fresh", "merge", "absent"   # the ways out of a checkout that is not the place (Checkout.way)


def checkout_of(store: Path, root: Path, item: str, again: Callable[[str, str], list[str]]) -> Checkout | None:
    """The checkout that holds ``store`` when a close recorded there would go astray: the repo's main checkout, one
    behind origin's default branch (fetched first, within FETCH_S seconds), or one origin did not answer for. None for
    a linked worktree that holds a fresh base, and where there is nothing to compare with: no git repo, no origin, a
    default branch git cannot name (no origin/HEAD, nor origin/main or origin/master fetched). ``again`` gives the
    words of the command that records the close, for the places of ``root`` and ``store`` in the checkout it goes to."""
    from . import mergecheck, paths, ship
    from .inventory import AuditError, git
    try:
        top = Path(git(store, "rev-parse", "--show-toplevel").strip()).resolve()
        names = (mergecheck.default_base(top), "origin/master")
        base = next((b for b in names if mergecheck._rev(top, b)), "")
        if "origin" not in git(top, "remote").split() or not base:
            return None
        name = base.partition("/")[2]
        got = ship.run(["git", "-C", str(top), "fetch", "--quiet", "origin",
                        f"+refs/heads/{name}:refs/remotes/{base}"], top, FETCH_S)   # its helpers stopped with it
        behind = int(git(top, "rev-list", "--count", f"HEAD..{base}").strip())
        # git's own word: a worktree of a bare repo, a submodule and a --separate-git-dir checkout read right too
        own, common = git(top, "rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir").splitlines()
        held = _held(top, base, _inside(store, top), item)
    except (AuditError, OSError, ValueError):   # no git, no repo, no commit yet: nothing to compare
        return None
    main, unread = own == common, "" if got.ok else " ".join(got.why().split())[:120]
    if not main and not behind and not unread:
        return None

    def typed(checkout: str) -> str:
        """The close in ``checkout``: the root and the store at their places there."""
        return shlex.join(again(checkout + _inside(root, top), checkout + _inside(store, top)))
    here = (paths.linked_main(paths.worktree_top(top)) or top).as_posix()
    slug = re.sub(r"[^\w.-]+", "-", item.removeprefix("wi-"))
    fresh = f"{here}-close-{slug}"
    if not main:
        way, commands = MERGE, [shlex.join(["git", "-C", top.as_posix(), "merge", base]), typed(top.as_posix())]
    elif not held:
        way, commands = ABSENT, []
    else:
        way, commands = FRESH, [shlex.join(["git", "-C", here, "fetch", "origin"]),
                                shlex.join(["git", "-C", here, "worktree", "add", "--no-track", "-b",
                                            f"claude/close-{slug}", fresh, base]), typed(fresh)]
    return Checkout(top.as_posix(), main, behind, base, unread, way, commands)


def _inside(path: Path, top: Path) -> str:
    """``path``'s place in the checkout ``top``: ``/sub/folder``, '' at its top or outside it."""
    path = Path(path).resolve()
    return f"/{path.relative_to(top).as_posix()}" if path != top and path.is_relative_to(top) else ""


def _held(top: Path, base: str, store: str, item: str) -> bool:
    """Whether ``base`` holds the node ``item`` in the store at ``store`` (its place in the repo)."""
    from .inventory import git
    written = r'id"?:[[:space:]]*"?' + item.replace(".", r"\.") + r'("|,|}|[[:space:]]|$)'
    return bool(git(top, "grep", "-l", "-E", "-e", written, base, "--", f"{store}/nodes"[1:], allow=(0, 1)))


def parse_ref(text: str, repo: str = "") -> tuple[str, int]:
    """(repo, number) from ``"repo #N"``, ``"#N"`` or ``"N"``; the repo given apart when the text names none."""
    m = REF.match(text or "")
    if not m:
        raise CloseError(f"--pr {text!r}: \"repo #N\" or N")
    return (m.group("repo") or repo), int(m.group("n"))


def fetch_pr(repo_dir: Path, number: int) -> dict:
    """The PR as ``gh pr view N --json`` gives it, run in the repo's checkout (gh finds its remote)."""
    cmd = ["gh", "pr", "view", str(number), "--json", FIELDS]
    try:
        r = subprocess.run(cmd, cwd=repo_dir, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=60, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        raise CloseError(f"gh pr view {number}: {exc}") from exc
    if r.returncode:
        raise CloseError(f"gh pr view {number} in {repo_dir}: {r.stderr.strip() or r.returncode}")
    try:
        data = json.loads(r.stdout or "{}")
    except ValueError as exc:
        raise CloseError(f"gh pr view {number}: not JSON") from exc
    if not isinstance(data, dict):
        raise CloseError(f"gh pr view {number}: not a PR")
    return data


def read_pr(repo: str, repo_dir: Path, number: int, fetch=None) -> PR:
    data = (fetch or fetch_pr)(repo_dir, number)
    files = [str(f.get("path") if isinstance(f, dict) else f) for f in data.get("files") or []]
    return PR(repo, int(data.get("number") or number), str(data.get("title") or ""), str(data.get("body") or ""),
              str(data.get("state") or "").upper(), str(data.get("mergedAt") or ""), str(data.get("headRefName") or ""),
              [f for f in files if f], str(data.get("headRefOid") or ""))


def plan(store: Path, item: str, pr: PR, repo_dir: Path | None, *, outcome: str = "",
         do_tidy: bool = True, lifecycle=None, cat: typologies.Catalog | None = None, project: str = "",
         root: Path | None = None, look: bool = True, default_repo: str = "") -> Plan:
    """What ``brain close`` does for ``item`` closed by ``pr`` (merged), the graph at ``store``; ``lifecycle``, its
    project's when the store is that project's own, and ``cat`` the brain's typology catalog (config.json's ids
    too). An item that takes the owner's clause (a life item) is left open with a note: the rest (features, tidy)
    still runs. ``project`` (its name) has :func:`write` release the claim of the item (brain.claims, when claims are
    on: any seat's, taken before the merge), and the plan list it unless ``look`` is false (``--write``: one read of
    the remote, not two). ``default_repo`` (the repo that holds the store) stands for a feature's missing ``repo``
    prop."""
    index = graph.node_index(store, generated=False)
    node = index.get(item, (None, {}))[1] or {}
    p = Plan(item, str(node.get("status") or ""), pr, project=project, root=root)
    p.problems = _problems(item, node, pr)
    props = node.get("props") or {}
    mark = typologies.owner_clause(props, lifecycle, cat) if node and p.status in OPEN else None
    p.owner = typologies.owner_note(item, mark) if mark else ""
    have = [x.strip() for x in str(props.get("pr") or "").split(",") if x.strip()]
    p.refs = ", ".join(dict.fromkeys([*have, pr.ref]))
    p.outcome = " ".join((outcome or pr.title).split())
    closed = {**node, "status": "done", "props": {**props, "pr": p.refs, "done": f"{pr.day} {p.outcome}".strip()}}
    p.line = graph.close_line(closed if p.closes else node)
    p.drawing = drawings.close_note(node) if p.closes else ""
    _features(p, index, store, default_repo)
    _fragments(p)
    _milestones(p, store)
    p.claims = _claims_plan(p, store, look)
    if do_tidy and repo_dir is not None:
        _tidy(p, repo_dir)
    elif do_tidy:
        p.tidy_note = f"no checkout of {pr.repo} here: nothing to tidy"
    return p


def _problems(item: str, node: dict, pr: PR) -> list[str]:
    """What refuses --write: an unknown item, a node that is no WorkItem, a PR not merged."""
    out = []
    if not node:
        out.append(f"{item}: unknown node")
    elif node.get("type") not in (None, "WorkItem"):
        out.append(f"{item}: a {node.get('type')}, not a WorkItem")
    if pr.state != "MERGED" or not pr.merged_at:
        out.append(f"{pr.ref} is not merged ({pr.state.lower() or 'state unknown'}): close it after the merge")
    return out


def _features(p: Plan, index: dict, store: Path, default_repo: str = "") -> None:
    feats = {nid: n for nid, (_, n) in index.items() if n.get("type") == features.TYPE}
    delivers = features.delivering(store, feats, default_repo) if feats else {}
    alias = {str((n.get("props") or {}).get(features.PUBLIC_ID) or ""): nid for nid, n in feats.items()}
    alias.pop("", None)
    seen = set()
    for named, status in features.named(f"{p.pr.title}\n{p.pr.body}"):
        fid = named if named in feats else alias.get(named, "")
        if not fid:
            p.features_unknown.append(named)
        elif fid not in seen:
            seen.add(fid)
            _feature(p, delivers[fid], fid, feats[fid], status)


def _feature(p: Plan, repos: set[str], fid: str, node: dict, status: str) -> None:
    """The feature named by the PR with ``status``: already applied, left (brain.features.refusal: another repo's PR,
    a lower status) or to set."""
    current = str(node.get("status") or "")
    if features.applied(repos, node, p.pr.merged_at):
        p.features_done.append(fid)
    elif why := features.refusal(repos, current, p.pr.repo, status):
        p.features_left.append((fid, why))
    else:
        p.features.append((fid, current, status))


def _fragments(p: Plan) -> None:
    for f in (x for x in p.pr.files if closemerged.is_fragment(x)):
        (p.fragments if closemerged.fragment_item(f, {p.item}) else p.other_fragments).append(f)


def _milestones(p: Plan, store: Path) -> None:
    """Each milestone the item is part_of, with its members still open once the item is closed."""
    nodes, edges = milestones.load(store)
    members: dict[str, list[str]] = {}
    for e in edges:
        if e.get("type") == "part_of" and (nodes.get(str(e.get("to"))) or {}).get("type") == "Milestone":
            members.setdefault(str(e.get("to")), []).append(str(e.get("from")))
    for mid, ids in members.items():
        node = nodes[mid]
        if p.item not in ids or node.get("status") in ("reached", "dropped"):
            continue
        left = sorted(i for i in dict.fromkeys(ids) if (i != p.item or not p.closes)   # left to its owner: open
                      and (nodes.get(i) or {}).get("status") in OPEN)
        trigger = " ".join(str((node.get("props") or {}).get("trigger") or "").split())
        p.milestones.append(Milestone(mid, str(node.get("title") or ""), trigger, left))


def _claims_plan(p: Plan, store: Path, look: bool) -> list[str]:
    """The claim the merge would release, for the plan (none looked for without a project, with --write or a
    refused plan)."""
    if not p.project or not look or p.problems:
        return []
    return claims.release_on_merge(store, p.project, merged_at=p.pr.merged_at, items=[p.item], write=False,
                                   root=p.root)


def _tidy(p: Plan, repo_dir: Path) -> None:
    """brain tidy's plan of the PR's repo, narrowed to its head branch and the worktrees that hold it."""
    if not p.pr.head:
        p.tidy_note = "the PR names no head branch: nothing to tidy"
        return
    try:
        # its merge ended the work; no one is asked, so ignored files keep a worktree; a squash merge leaves no ancestry
        rp = tidy.plan_repo("", p.pr.repo, repo_dir, False, state=[], recent=False, keep_ignored=True,
                            pr_heads={p.pr.head: p.pr.head_oid} if p.pr.head_oid else None)
        holders = {tidy._norm(w.path) for w in tidy.worktrees(repo_dir) if w.branch == p.pr.head and not w.main}
    except (OSError, subprocess.SubprocessError) as exc:
        p.tidy_note = f"tidy: {exc}"
        return
    if rp.error:
        p.tidy_note = f"tidy: {rp.error}"
        return
    rp.steps = [s for s in rp.steps if (s.kind == "branch" and s.target == p.pr.head)
                or (s.kind == "worktree" and tidy._norm(s.target) in holders)]
    p.tidy = rp
    if not rp.steps:
        p.tidy_note = _nothing_to_tidy(p.pr.head, rp.default, repo_dir, bool(holders), p.pr.head_oid)


def _nothing_to_tidy(head: str, default: str, repo_dir: Path, held: bool, oid: str = "") -> str:
    """Why tidy's narrowed plan is empty: no such branch, or one git does not see merged, or worktrees that stay."""
    if not tidy._git_ok(repo_dir, "rev-parse", "--verify", "--quiet", f"refs/heads/{head}"):
        return f"no local branch {head} nor worktree on it: nothing to tidy"
    if held:
        return f"the worktrees on {head} stay (see brain tidy): nothing removed"
    if oid:
        return (f"{head} holds commits its PR did not merge (its tip is not on the PR's head {oid[:8]}, or that commit "
                "is not fetched here): kept, brain tidy keeps it too")
    return (f"{head} is not merged into {default} as git sees it here, and gh gave no head commit to compare its tip "
            "with (a squash or rebase merge, or the default branch not fetched): kept, brain tidy keeps it too")


def write(store: Path, journal: Path, p: Plan, today: str | None = None, title: str = "") -> list[str]:
    """Apply the plan: the item closed, the features set, the journal's line, the item's claim released, then tidy.
    One line each. The journal is checked first: a close it could not historise would leave a re-run nothing to
    finish. The claim's step never stops the others: a remote it cannot reach is said, and tidy still runs; tidy runs
    after it, so the planning repo's checkout is still there when the claim goes."""
    out: list[str] = []
    day = today or date.today().isoformat()
    if p.closes and not (journal.is_file() or notes.fragmented(journal)):
        raise notes.NotesError(f"{journal}: no journal here: nothing written")
    if p.closes:
        graph.close_item(store, p.item, p.refs, p.outcome, today=p.pr.day)
        out.append(f"closed: {p.item} --pr \"{p.refs}\" ({p.pr.day})")
    for fid, _, status in p.features:
        features.set_feature(store, fid, [f"status={status}", f"status_pr={p.pr.ref}",
                                          f"status_merged={p.pr.merged_at}"])
        out.append(f"feature: {fid} {status} ({p.pr.ref})")
    if p.closes:
        # both forms; with fragments, the line is a fragment of its own, never in an entry another stream merged
        new = not notes.own_entry(journal, day) if notes.fragmented(journal) else notes.last_day_of(journal) != day
        notes.journal_add(journal, [p.line], title=(title or f"{p.item} closed") if new else "", day=day)
        out.append(f"journal: {p.line}")
    if p.project:
        out += claims.release_on_merge(store, p.project, merged_at=p.pr.merged_at, items=[p.item], root=p.root)
    if p.tidy is not None and p.tidy.steps:
        done = tidy.apply_repo(p.tidy)
        out += [f"tidy: {x}" for x in done] + _kept(p.tidy) + _sweep(p, done)
    return out


def _sweep(p: Plan, done: list[str]) -> list[str]:
    """The temp folders of the PR's sessions, those of the worktrees tidy's ``done`` lines removed, with no idle rule
    (the worktree's removal ended them), then its lot's copy, by brain tidy's own rule: only once no worktree on the
    PR's head stays (one kept for a live session, a dirty tree or the shell keeps the lot's copy too), and only when
    nothing in it was written for IDLE_HOURS, as the lot may still be working in another repo (its records PR);
    a folder a process holds stays (brain.tempsweep). Never raises: the close is written."""
    from . import tempsweep
    removed = [x.removeprefix("removed worktree ") for x in done if x.startswith("removed worktree ")]
    try:
        sweeps = tempsweep.plan(slugs={tempsweep.slug(w) for w in removed}, lots=set(), idle=False)
        if p.pr.head and not _worktree_stays(p, removed):
            sweeps += tempsweep.plan(slugs=set(), lots=tempsweep.lot_names(p.pr.head))
        return [f"tidy: {x}" for x in tempsweep.apply(sweeps)]
    except (OSError, ValueError) as exc:   # an optional step never undoes a written close
        return [f"tidy: warning: the temp folders were not swept: {exc}"]


def _idle_hours() -> int:
    from . import tempsweep
    return tempsweep.IDLE_HOURS


def _worktree_stays(p: Plan, removed: list[str]) -> bool:
    """Whether a worktree on the PR's head stays after tidy's ``removed`` ones: one its plan keeps, or one it meant to
    remove and did not (refused or failed at apply)."""
    gone = {tidy._norm(w) for w in removed}
    steps = p.tidy.steps if p.tidy else []
    return any(s.kind == "worktree" and tidy._norm(s.target) not in gone for s in steps)


def _kept(rp: tidy.RepoPlan) -> list[str]:
    """The PR's worktrees tidy keeps, with why; the one the shell stands in names the way out."""
    out = []
    for s in rp.of("worktree", False):
        out.append(f"tidy: kept worktree {s.target} ({s.why})")
        if s.why == tidy.CURRENT:
            out.append(f"tidy: the shell stands in it: cd {Path(rp.path).as_posix()} (out of it), then brain close "
                       "again removes it; a session started in it holds it until it is closed: then from another one")
    return out


def _plan_lines(p: Plan) -> list[str]:
    """What --write would do: the close and its journal line, the features, tidy's steps."""
    lines = []
    if p.closes:
        lines.append(f"to close: {p.item} --pr \"{p.refs}\" --outcome \"{p.outcome}\" ({p.pr.day or 'not merged'})")
        lines.append(f"journal: {p.line}")
    elif p.owner:
        lines.append(f"left to its owner: {p.owner}")
    elif p.status:
        lines.append(f"already {p.status}: {p.item} (left as it is; no journal line)")
    lines += [f"feature: {f} {old} -> {new}" for f, old, new in p.features]
    lines += p.claims
    if p.tidy is not None:
        lines += [f"tidy: remove {s.kind} {s.target} ({s.why})" for s in p.tidy.steps if s.remove]
        lines += [f"tidy: keep branch {s.target} ({s.why})" for s in p.tidy.of("branch", False)]
        lines += _kept(p.tidy)
        if p.tidy.of("worktree", True):
            lines.append("tidy: then the temp folders of the sessions of the worktrees it removes, those no process "
                         "holds")
        if p.tidy.steps and not p.tidy.of("worktree", False):
            lines.append(f"tidy: then its lot's copy, once no process holds it and nothing in it was written in the "
                         f"last {_idle_hours()} h (the lot may still work in another repo)")
        elif p.tidy.of("worktree", False):
            lines.append("tidy: its lot's copy stays while a worktree on its head stays")
    return lines


def _fragment_line(p: Plan) -> str:
    if p.fragments:
        return f"fragment: {', '.join(p.fragments)}"
    carries = f" (it carries {', '.join(p.other_fragments)})" if p.other_fragments else ""
    return f"fragment: none of the PR's names {p.item}{carries}"


def _milestone_line(p: Plan, m: Milestone) -> str:
    if m.open:
        more = ", ..." if len(m.open) > 5 else ""
        return f"milestone {m.id}: {len(m.open)} open left ({', '.join(m.open[:5])}{more})"
    return (f"milestone {m.id}: no open item left; its trigger: « {m.trigger or 'none written'} »; when met: brain "
            f"item set {m.id} status=reached reached=\"{p.pr.day or date.today()} <evidence>\"")


def render(p: Plan, written: list[str] | None = None) -> list[str]:
    lines = [f"close {p.item} by {p.pr.ref}: {p.pr.title}" + (f" (merged {p.pr.day})" if p.pr.day else "")]
    lines += [f"refused: {x}" for x in p.problems]
    lines += p.checkout.lines(written is not None) if p.checkout else []
    lines += written if written is not None else _plan_lines(p)
    lines += [f"feature already applied: {f}" for f in p.features_done]
    lines += [f"feature named, unknown: {f}" for f in p.features_unknown]
    lines += [f"feature left: {f} ({why})" for f, why in p.features_left]
    lines.append(_fragment_line(p))
    lines += [p.drawing] if p.drawing else []
    lines += [_milestone_line(p, m) for m in p.milestones]
    lines += [p.tidy_note] if p.tidy_note else []
    tail = ("written; then brain sync and brain check" if written is not None
            else "not written: --write" if not p.problems else "nothing written")
    lines.append(f"close {p.item}: {tail}")
    return lines
