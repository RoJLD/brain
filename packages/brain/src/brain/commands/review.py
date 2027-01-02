"""``brain review``: the review before the report, its zero-token part (brain.review, docs/review.md): the packet a
session's lens agents read, the stamp of a head once reviewed, the rounds of a PR and whether they converge, and the
check the merge gate asks.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from .. import config, review, reviewproof
from ..inventory import AuditError

ORDER = 57   # its place in brain --help's list of commands (brain.commands)
PHASE = "early"   # its handlers: early only, before any root is resolved (brain.commands)
USAGE_ORDER = 57   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain review prep [PR | BASE..HEAD] [--item ID] [--out DIR] [--no-scout] [--json]   the review packet at zero
                 token: the diff, the touched files at the head, brain audit --diff's output, the lenses the touched
                 surfaces call for, the invariants and failure modes to test (the item's brief section with --item)
                 and how to run them (default origin/main..HEAD, into <BRAIN_HOME>/reviews/<head>)
  brain review stamp HEAD (--findings N --fixed M [--contested K] | --note FILE) [--note FILE] [--pr N] [--item ID]
                 [--wave W] [--stream S] [--high H]   the review of that head ran: its counts (else the note's
                 finding lines: findings, fixed, contested, refuted, a refuted one never open), the note's finding
                 lines (an open low whose text starts with its follow-up item's id does not hold the
                 merge), its place, its high findings (--high, else the note's high lines). Refused while the
                 worktree holds a change HEAD lacks, and with --pr (a GitHub remote) unless the head is the PR's
                 pushed head;
                 the same note stamped on the PR's next head is a re-stamp of its round, not a new round. With --pr
                 in a GitHub repo, also posted on the head as the commit status brain/review (its counts only),
                 which the merge gate of another machine reads (exit 1 when gh cannot post it). With --pr, the
                 review's scratch folder ~/.cache/brain-tmp/review-<pr>/<owner>-<repo> is swept (what stays is said, and why)
  brain review rounds PR [--rounds N] [--json]   the review rounds of a PR from its stamps (one per head: findings,
                 high, fixed, contested, open) and the stop rule: not converging when the high findings have not halved
                 over the last N rounds (default 3): ask the owner a structural decision instead of another round; it
                 says, never refuses (exit 0)
  brain review check HEAD [--pr N | --body FILE] [--base REF]   exit 0 when that head was reviewed, 1 when not (the
                 merge gate's question, of this machine's stamps: the brain/review status is the gate's alone); with
                 the PR body, 1 also while a pinned decision the change touches (brain
                 adr pin, docs/pins.md) has no Keeps <ID or alias> line in it (a decision in force) or Overrides <ID
                 or alias>: why (one a later ADR supersedes; in a public repo's PR, its alias: brain adr pin --alias,
                 else pin-<8 hex>); without one, the pins touched are listed with their aliases and the stamp alone
                 decides
  brain review score [--wave W] [--json]   the error score: confirmed findings per PR by severity, lens and root
                 cause, the trend per wave, and the owner's rule: the reviews lighten once it falls over two waves
"""


def early(args) -> int:
    """Any repo, a brain or not: the review is of a PR, never of a brain's data."""
    return cmd_review(args)


def _plans(repo: Path) -> tuple[str, list]:
    """(the repo's registered project, the wave plans of its stores: brain.waves); a store that cannot be read is
    left out (the stamp is then unplaced, never unwritten)."""
    from .. import standards, waves
    proj = standards.project_of_repo(repo)
    out = []
    for store in (proj.stores if proj is not None else []):
        try:
            if waves.applies(store):
                out.append(waves.load(store))
        except Exception:  # noqa: BLE001 - a plan that cannot be read leaves the stamp unplaced, never unwritten
            continue
    return (getattr(proj, "name", "") or "", out)


def _wave_of(repo: Path, item: str, wave: str = "") -> tuple[str, str, str]:
    """(the release label, the wave id, its project) of the wave ``item`` is planned in, or of ``wave`` (a label or
    an id) when given; the id and the project are '' when no plan has it: they keep the stamp in its wave when the
    label moves."""
    name, plans = _plans(repo)
    for plan in plans:
        wid = plan.resolve(wave) if wave else plan.wave_of(item)
        if wid:
            return (plan.label(wid) if wave == wid else wave or plan.label(wid), wid, name)
    return (wave, "", "")


def _slug(repo: Path) -> str:
    """The repo's owner/name from its origin remote, else its folder's name (two repos' PR 7 stay apart)."""
    from .. import public
    try:
        slug = public.repo_slug(review._git(repo, "remote", "get-url", "origin").strip())
    except review.ReviewError:
        slug = ""
    if slug:
        return slug
    try:
        return Path(review._git(repo, "rev-parse", "--show-toplevel").strip()).name
    except review.ReviewError:
        return repo.name


def _counts(args, note: str) -> dict[str, int]:
    """The stamp's counts: --findings and --fixed (with --contested) when given, else the note's finding lines
    (brain.review.counts_of: a refuted line is never open)."""
    given = [x is not None for x in (args.findings, args.fixed)]
    if all(given):
        refuted = review.counts_of(note)["refuted"] if review.parse_note(note) else 0
        return {"findings": args.findings, "fixed": args.fixed, "contested": args.contested or 0, "refuted": refuted}
    if any(given) or args.contested is not None:
        raise review.ReviewError("--findings and --fixed go together (with --contested); without them, --note FILE's "
                                 "finding lines give the counts")
    if not args.note:
        raise review.ReviewError("the counts: --findings N --fixed M, or --note FILE whose finding lines give them")
    return review.counts_of(note)


def _github(repo: Path) -> bool:
    """Whether the checkout's origin is a GitHub repo (its PRs are GitHub's to read)."""
    from .. import public
    try:
        return bool(public.repo_slug(review._git(repo, "remote", "get-url", "origin").strip()))
    except review.ReviewError:
        return False


def _stamp(args, repo: Path) -> int:
    """brain review stamp: the counts (given, or the note's finding lines), the note, and where the review stands
    for the score; refused while the worktree holds a change HEAD lacks, or a PR's pushed head is another commit."""
    note = Path(args.note).read_text(encoding="utf-8") if args.note else ""
    c = _counts(args, note)
    head = review._git(repo, "rev-parse", "--verify", f"{args.head}^{{commit}}").strip()
    github = _github(repo)
    why = (reviewproof.refusal(config.load(), args.pr or "", note, github)
           or review.stamp_refusal(repo, head, args.pr or "", github=github))
    if why:
        raise review.ReviewError(f"review stamp refused: {why}")
    wave, wave_id, project = (_wave_of(repo, args.item or "", args.wave or "") if args.item or args.wave
                              else ("", "", ""))
    f = review.stamp(head, c["findings"], c["fixed"], c["contested"], note, repo, pr=args.pr or "",
                     item=args.item or "", stream=args.stream or "", wave=wave, wave_id=wave_id, project=project,
                     repo_slug=_slug(repo) if args.pr else "", high=args.high, refuted=c["refuted"])
    _said(args, c, f, wave, note)
    _swept(args, repo, head)
    return _posted(args, repo, head, f)


def _swept(args, repo: Path, head: str) -> None:
    """The PR's scratch folder, ~/.cache/brain-tmp/review-<pr>/<repo>, swept now that its review is recorded
    (brain.tempsweep.sweep_review: what it keeps is said); never a reason to fail the stamp."""
    if not args.pr:
        return
    from .. import tempsweep
    try:
        for line in tempsweep.sweep_review(args.pr, _slug(repo), head=head, note=args.note, checkout=repo):
            print(f"review: {line}")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"brain review: the review's scratch folder was not swept: {exc}", file=sys.stderr)


def _posted(args, repo: Path, head: str, f: Path) -> int:
    """With --pr in a GitHub repo, the stamp posted on the PR's head as the commit status brain/review (the counts
    only), so that a merger on another machine reads it (wi-brain-ship-stamps-across-machines); 1 when gh cannot:
    the stamp stays this machine's."""
    if not args.pr or not _github(repo):
        return 0
    slug, rec = _slug(repo), json.loads(f.read_text(encoding="utf-8"))
    sent = _signed(slug, head, rec)
    try:
        review.post_status(slug, head, rec, repo)
    except (review.ReviewError, OSError, ValueError) as exc:
        print(f"brain review: the stamp is written here but not on GitHub ({exc}): a merger on another machine "
              "does not see it (an earlier brain/review status of this head, if any, still says the earlier review); "
              "run brain review stamp again once gh can post", file=sys.stderr)
        return 1
    print(f"review: posted on {slug}@{head[:12]} as the status {review.STATUS_CONTEXT}")
    return 0 if sent else 1


def _signed(slug: str, head: str, rec: dict) -> bool:
    """Under config.json ``merge.review_proof: signed``, the review's line signed by this machine and sent on the stream
    (brain.reviewproof); whether nothing is missing."""
    cfg = config.load()
    if not reviewproof.signed(cfg):
        return True
    try:
        me = reviewproof.send(cfg, slug, head, rec)
    except review.ReviewError as exc:
        print(f"brain review: the stamp is written here but its signed line did not leave ({exc}): a merger on another "
              "machine does not see this review", file=sys.stderr)
        return False
    print(f"review: signed by {me} and sent on the stream for {slug}@{head[:12]}")
    return True


def _said(args, c: dict, f: Path, wave: str, note: str) -> None:
    """The stamp's line, and what the stamp's arguments leave unsaid (no --pr, a note that counts otherwise)."""
    rows = review.confirmed(review.parse_note(note))
    refuted = f", {c['refuted']} refuted" if c["refuted"] else ""
    print(f"review: {f.stem[:12]} stamped ({c['findings']} finding(s), {c['fixed']} fixed, {c['contested']} "
          f"contested{refuted}, {c['findings'] - c['fixed'] - c['contested']} open"
          f"{f', wave {wave}' if wave else ''}): {f}")
    _said_lows(json.loads(f.read_text(encoding="utf-8")))
    if args.item and not args.pr:
        print("review: --item without --pr: this stamp counts as one review of this head; pass --pr so that the PR "
              "counts once, by its latest stamp", file=sys.stderr)
    if note and len(rows) != c["findings"]:
        print(f"review: the note describes {len(rows)} confirmed finding line(s), --findings says {c['findings']} "
              "(docs/review.md, « The note's finding lines »: the score's lens and cause counts read the lines)",
              file=sys.stderr)


def _said_lows(rec: dict) -> None:
    """The open lows: those filed as items no longer hold the merge, the others do until they are."""
    filed, unfiled = review.standing(rec)[1], review.unfiled_lows(rec)
    for line in review.unread(rec["note"]):
        print(f"review: not read as a finding: {line[:100]}\n  write « - <severity> <lens> <outcome>: text » on one "
              "line (docs/review.md), or take the severity out of its first words", file=sys.stderr)
    why = review.doubt(rec) if rec["rows"] else ""
    if why:
        print(f"review: {why}: the counts decide, and no filed low is let go", file=sys.stderr)
    if filed:
        print(f"review: {filed} low finding(s) left open and filed as follow-up items: they do not hold the merge")
    for r in unfiled:
        print(f"review: an open low names no item: {r['text'][:100]}\n  file it (brain item add), write its wi- id "
              "first after the colon of that line, stamp again: it no longer holds the merge", file=sys.stderr)


def _rounds(args, repo: Path) -> int:
    """brain review rounds: the PR's rounds from its stamps and the stop rule's verdict; it says, never refuses."""
    if args.rounds < 2:
        raise review.ReviewError("--rounds is 2 or more")
    rep = review.rounds(args.pr, _slug(repo), n=args.rounds)
    print(json.dumps(rep, indent=2) if args.json else "\n".join(review.rounds_lines(rep)))
    return 0


def _modes(repo: Path, proj, item: str | None):
    """(the failure modes' builder, whether the repo is public) for brain review prep: with ``--item``, the brief's
    section of that item of the repo's project (brain.brief.failure_modes) plus the diff's; without, the diff's alone
    (brain.failuremodes), the public line when the repo is in config.json ``public.repos``."""
    from .. import config, public
    try:
        cfg = config.load(proj.root if proj is not None else None)
        pub = public.is_public(public.remote_of(repo, cfg)[1], cfg)
    except Exception:  # noqa: BLE001 - a remote or a config that cannot be read: no public line, never no packet
        pub = False
    if not item:
        return None, pub
    if proj is None:
        raise review.ReviewError(f"--item {item}: this repo belongs to no registered project (projects.yaml)")
    from .. import brief
    try:
        st, node, _ = brief._find(proj, item)
    except Exception as exc:  # noqa: BLE001 - no such item, or a store that cannot be read: exit 1, said
        raise review.ReviewError(f"--item {item}: {exc}") from None
    return (lambda files, changed: brief.failure_modes(proj, st, node, cfg, files, changed, public=pub)), pub


def cmd_review(args, root: Path | None = None) -> int:
    repo = Path(args.repo).resolve() if getattr(args, "repo", None) else Path.cwd()
    try:
        if args.review_cmd == "prep":
            from .. import standards
            proj, rows = standards.project_of_repo(repo), []
            try:
                rows = standards.lenses(proj) if proj is not None else []
            except standards.StandardsError as exc:   # the packet without the standards lens, said
                print(f"review: no standards lens: {exc}", file=sys.stderr)
            modes, pub = _modes(repo, proj, args.item)
            p = review.prep(repo, args.target or "", Path(args.out) if args.out else None, scout=not args.no_scout,
                            standards=rows, item=args.item or "", modes=modes, public=pub)
            if args.json:
                print(json.dumps(p.__dict__, indent=2))
            else:
                print(f"review: packet of {p.head[:12]} (base {p.base[:12]}): {len(p.files)} file(s), lenses "
                      f"{', '.join(p.lenses)}" + (f", scout exit {p.scout_rc}" if p.scout_rc is not None else "")
                      + f"\n  {p.folder}/README.md (docs/review.md: the agents, the skeptics, then brain review stamp)")
            return 0
        own = {"stamp": _stamp, "rounds": _rounds}.get(args.review_cmd)   # the subcommands with their own helper
        if own is not None:
            return own(args, repo)
        if args.review_cmd == "score":
            sc = review.score(labels=review.labels_now())
            wave = _wave_of(repo, "", args.wave)[0] if args.wave else ""   # a wave id read as its release now
            print(json.dumps(sc, indent=2) if args.json else "\n".join(review.score_lines(sc, wave)))
            return 0
        return _check(args, repo)
    except (review.ReviewError, OSError) as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1


def _check(args, repo: Path) -> int:
    """brain review check: the stamp of the head, then the pinned decisions the change touches (with the PR body,
    each kept or overridden)."""
    rec = review.check(args.head, repo)
    touched, blocks, note = _pins(args, repo)
    if rec is None:
        print(f"review: {args.head} not reviewed (brain review prep, docs/review.md, then brain review stamp)")
    else:
        print(f"review: {rec['head'][:12]} reviewed {rec['at']}: {rec['findings']} finding(s), {rec['fixed']} fixed, "
              f"{rec['contested']} contested, {rec['open']} open")
    for x in touched:
        print(f"  pinned: {x['id']} ({x['day'] or '?'}) holds {x['holds']} ({', '.join(x['hits'][:3])})"
              + (f"; alias {x['alias']}" if x.get("alias") else ""))
    for b in blocks:
        print(f"  BLOCK {b}")
    if note:
        print(f"  note: {note}")
    return 1 if rec is None or blocks else 0


def _pins(args, repo: Path) -> tuple[list[dict], list[str], str]:
    """(the pinned decisions the change touches, what blocks it, a note), from the PR body (--pr or --body). Without
    a body the pins are listed unjudged, and one that cannot be read is a note: the stamp alone decides then; with a
    body, it blocks."""
    body, base = None, args.base or ""
    try:
        if args.pr:
            r = subprocess.run(["gh", "pr", "view", str(args.pr), "--json", "body,baseRefName"], cwd=repo,
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
            if r.returncode:
                raise review.ReviewError(f"PR {args.pr}: {(r.stderr or r.stdout).strip()}")
            info = json.loads(r.stdout)
            body, base = str(info.get("body") or ""), base or f"origin/{info.get('baseRefName') or 'main'}"
        elif args.body:
            body = Path(args.body).read_text(encoding="utf-8")
        touched, blocks = review.pins_gate(repo, base or "origin/main", args.head, body)
    except (review.ReviewError, AuditError, OSError, ValueError, subprocess.SubprocessError) as exc:
        if body is None and not args.pr and not args.body:
            return [], [], f"the pins could not be read: {exc}"
        return [], [f"the pins could not be read: {exc}"], ""
    return touched, (blocks if body is not None else []), ""


def register(sub, ctx) -> None:
    rv = sub.add_parser("review", help="the review before the report: its packet at zero token, the stamp of a "
                                       "reviewed head, the merge gate's check").add_subparsers(dest="review_cmd",
                                                                                               required=True)
    pr = rv.add_parser("prep", help="the packet: diff, files at the head, the scout, the lenses (zero token)")
    pr.add_argument("target", nargs="?", help="a PR number (gh) or BASE..HEAD (default origin/main..HEAD)")
    pr.add_argument("--out", help="the packet's folder (default <BRAIN_HOME>/reviews/<head>)")
    pr.add_argument("--no-scout", action="store_true", help="leave brain audit --diff out")
    pr.add_argument("--item", help="the item the PR delivers: its brief's « Invariants and failure modes to test » "
                                   "join the diff's in the packet")
    pr.add_argument("--json", action="store_true")
    st = rv.add_parser("stamp", help="the review of HEAD ran: its counts (given, or the note's finding lines); with "
                                     "--pr in a GitHub repo, also posted on the head as the status brain/review")
    st.add_argument("head")
    st.add_argument("--findings", type=int, help="the confirmed findings (a refuted one is none); with --fixed, "
                                                 "else the note's finding lines count them")
    st.add_argument("--fixed", type=int, help="the findings fixed (with --findings)")
    st.add_argument("--contested", type=int, help="the findings contested with evidence (default 0)")
    st.add_argument("--note", help="the review note (a file), kept with the stamp; its finding lines "
                                   "(« - high correctness A.b fixed: ... ») are the error score's rows and, without "
                                   "--findings and --fixed, the counts: findings, fixed, contested, refuted (never "
                                   "open); the same note on the PR's next head is a re-stamp, not a new round")
    st.add_argument("--pr", help="the PR's number: a PR stamped on several heads counts once, its latest; in a "
                                 "GitHub repo the stamp is posted on its head as the commit status brain/review "
                                 "(its counts only; exit 1 when gh cannot post it); with config.json "
                                 "merge.review_proof signed, --note is needed and the review's line, signed by this "
                                 "machine, is sent on the stream")
    st.add_argument("--item", help="the item the PR delivers: its wave (brain.waves) places the stamp")
    st.add_argument("--wave", help="the wave, when no item says it (X.Y.Z)")
    st.add_argument("--stream", help="the stream or lot the PR belongs to")
    st.add_argument("--high", type=int, help="the round's confirmed high findings (else its note's high lines): what "
                                             "brain review rounds reads")
    rd = rv.add_parser("rounds", help="the review rounds of a PR from its stamps, and whether their high findings "
                                      "converge (it says, never refuses)")
    rd.add_argument("pr", help="the PR's number")
    rd.add_argument("--rounds", type=int, default=review.CONVERGE,
                    help=f"the rounds whose high findings must halve (default {review.CONVERGE})")
    rd.add_argument("--json", action="store_true")
    ck = rv.add_parser("check", help="exit 0 when HEAD was reviewed")
    ck.add_argument("head")
    ck.add_argument("--pr", type=int, help="the PR whose body must keep or override each pinned decision touched")
    ck.add_argument("--body", help="the PR body, a file (instead of --pr)")
    ck.add_argument("--base", help="the base the change is read from (default: the PR's, else origin/main)")
    sc = rv.add_parser("score", help="the error score: confirmed findings per PR, per wave, and whether the reviews "
                                     "may lighten")
    sc.add_argument("--wave", help="one wave's score (with the trend)")
    sc.add_argument("--json", action="store_true")
    for p in (pr, st, ck, rd):
        p.add_argument("--repo", help="the repo (default: here)")



