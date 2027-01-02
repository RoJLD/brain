"""The review before the report (wi-brain-review-step; the owner's RETRO-1, RETRO-2 and RETRO-9 of 2026-11-03).

A session that opens a PR carrying code, a procedure, a hook, the installer, a schema or the engine's docs reviews it
before it reports, with three or four lens agents and two skeptics per distinct finding (docs/review.md). What can be
gathered without a model is gathered here, at zero token:

- ``brain review prep [PR | BASE..HEAD] [--item ID]`` writes the packet: the diff, the touched files at the head, the
  scout's output (``brain audit --diff``), the lenses chosen from the touched surfaces, the invariants and failure
  modes to test (brain.failuremodes: the brief's section, from the diff and the item's), and a README that says how
  to run them; with the procedure lens, the pairs of texts at or above ``overlap.warn`` that a touched file takes
  part in (brain.overlap, read from the checkout's files), so that lens sees a rule or a note restated elsewhere;
- ``brain review stamp HEAD --findings N --fixed M [--contested K] [--note FILE]`` records that the review ran on that
  head, with its counts (the error score's record, wi-brain-review-error-score); with ``--note FILE`` alone, the
  counts are the note's finding lines' (:func:`counts_of`: a refuted line never open). It refuses
  (:func:`stamp_refusal`) while the worktree holds a change HEAD lacks, and with ``--pr`` a head that is not the
  PR's pushed one (wi-brain-review-stamp-from-note);
- ``brain review rounds PR`` lists the review rounds of a PR from its stamps (one stamp per head reviewed) and says
  when they do not converge: the high findings not halved over ``CONVERGE`` rounds, the next step being a structural
  decision of the owner rather than another round (wi-brain-review-convergence); the same note stamped again on the
  PR's next head is a re-stamp of its round, not a new one; it says, never refuses;
- ``brain review check HEAD`` says whether that head was reviewed: the merge gate's question (wi-brain-merge-gate);
  with ``--pr N`` (or ``--body FILE``), it also refuses while a pinned decision the change touches is neither kept
  nor overridden in the PR body (``pins_gate``, brain.pins, wi-brain-decision-pins).

A stamp is keyed by the head's full sha: a push after the review is a new head, reviewed again.

What holds a merge (:func:`standing`, wi-brain-mergeready-low-follow-up): an open high or medium finding, never an open
**low** one whose text starts with the follow-up item it was filed as (``- low tests open: wi-x, no test reads it``).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import failuremodes, overlap, paths

FOLDER = "reviews"
MAX_FILE = 400_000   # a touched file larger than this is listed, not copied

# The error score (wi-brain-review-error-score): a review note's finding lines, « - high correctness A.b fixed: ... »
FINDING = re.compile(r"^[-*]\s+([^:]+?):\s+(.*)$")   # a bullet at the line's start: a nested one is prose
BULLET = re.compile(r"^[-*]\s+(.*)$")   # the same bullet, whatever it says
SEVERITIES = ("high", "medium", "low")
VOCABULARY = {"severity": SEVERITIES, "outcome": ("fixed", "contested", "open", "refuted"),
              "when": ("before", "after"), "covered": ("covered", "uncovered")}
# The root-cause families of the waves retro of 2026-11-03: A (the brief: a. data from before, b. failure and
# degraded paths, c. an invariant held in one path only, d. a contract assumed, e. text against code), B shared append
# points, C the environment, D the child-coordinator blind spots, E unsafe write defaults, F hand-typed facts.
CAUSE = re.compile(r"A(\.[a-e])?|[B-F]", re.I)
ROW = {"severity": "", "lens": "", "cause": "", "outcome": "", "when": "before", "covered": ""}   # a row's fields
# where a stamp is placed for the score: wave is the release label when stamped, wave_id the wave's stable id in the
# registered project ``project`` (a label moves when an earlier wave ships as a higher version: a wave id is a store's)
PLACES = ("pr", "item", "stream", "wave", "wave_id", "project", "repo_slug")
FALLS = 2   # the reviews lighten once the findings per PR fall over this many waves in a row
CONVERGE = 3   # the rounds whose high findings must halve (the latest at most half the first), else not converging

# The lenses, each chosen by the surfaces a diff touches: (name, what it asks, path patterns).
# "correctness" and "scope" always.
LENSES = [
    ("correctness", "what input, state or timing makes a changed line wrong; what the diff removes and where the "
                    "invariant it kept is held now; every caller of a changed function", ()),
    # wi-brain-review-scope-lens (the owner's TR-3 of 2026-11-11): always, like correctness; what it finds leaves the
    # PR as a follow-up item.
    ("scope", "a changed line the item does not need, a refactor, a rename or a flag beyond it: each becomes a "
              "follow-up item (brain item add) and leaves this PR, unless the item cannot be done without it", ()),
    ("security", "what a guard lets through that it refused, a secret or a private name that could leave, a command "
                 "built from data", (r"guards?\.py$", r"(^|/)hooks/", r"secret", r"public", r"permissions")),
    ("compatibility", "what an older engine reading the new data does, what a newer file does to this engine, a "
                      "format or schema that moves without its fixture, an upgrade step not said",
     (r"(^|/)schemas/", r"formats", r"stateio", r"projects\.py$", r"config\.py$", r"(^|/)templates/", r"fixtures/formats")),
    ("install and upgrade", "a step the installer, brain update or the version PR now needs, a machine on the older "
                            "engine, a rollback", (r"(^|/)installer/", r"update\.py$", r"install", r"release")),
    ("procedure", "an optional step written as a required one, a step that cannot fail safe, a rule a script could "
                  "hold instead", (r"(^|/)procedures/", r"rules", r"SKILL\.md$")),
    ("tests", "a test that cannot fail on what it claims, a test that reads the owner's data or the network, a "
              "behaviour changed with no test", (r"(^|/)tests/", r"conftest")),
    ("docs", "a doc that says what the code no longer does, a command or option undocumented, the CHANGELOG's "
             "fragment missing or in the wrong section", (r"\.md$", r"(^|/)docs/", r"(^|/)changes/")),
]


class ReviewError(Exception):
    """The target cannot be resolved (no such PR, no such commit)."""


@dataclass
class Packet:
    base: str
    head: str
    files: list[str]
    lenses: list[str]
    folder: str
    scout_rc: int | None = None
    notes: list[str] = field(default_factory=list)
    standards: list[str] = field(default_factory=list)   # the standards lens: the project's review-lens rows
    item: str = ""                                        # the item the PR delivers (--item), when given
    failure_modes: list[str] = field(default_factory=list)   # the brief's section (wi-brain-brief-failure-modes)


def _git(repo: Path, *args: str) -> str:
    r = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise ReviewError(f"git {' '.join(args)}: {(r.stderr or r.stdout).strip()}")
    return r.stdout


def resolve(repo: Path, target: str) -> tuple[str, str]:
    """(base sha, head sha) of ``target``: a PR number (gh), ``BASE..HEAD``, or '' for origin/main..HEAD."""
    if target.isdigit():
        r = subprocess.run(["gh", "pr", "view", target, "--json", "baseRefName,headRefOid"], cwd=repo,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode:
            raise ReviewError(f"PR {target}: {(r.stderr or r.stdout).strip()}")
        info = json.loads(r.stdout)
        base, head = f"origin/{info['baseRefName']}", info["headRefOid"]
    else:
        base, _, head = (target or "origin/main..HEAD").partition("..")
        head = head or "HEAD"
    try:
        head_sha = _git(repo, "rev-parse", "--verify", f"{head}^{{commit}}").strip()
        base_sha = _git(repo, "merge-base", base, head_sha).strip()
    except ReviewError as exc:
        raise ReviewError(f"{target or 'origin/main..HEAD'}: {exc} (git fetch first)") from None
    return base_sha, head_sha


def lenses_for(files: list[str]) -> list[str]:
    """The lenses the touched ``files`` call for, in LENSES' order; correctness and scope always."""
    out = []
    for name, _, patterns in LENSES:
        if not patterns or any(re.search(p, f) for p in patterns for f in files):
            out.append(name)
    return out


def folder_for(head: str) -> Path:
    return paths.brain_home() / FOLDER / head[:12]


def _scout(repo: Path, base: str, head: str) -> tuple[int | None, str]:
    """``brain audit --diff BASE..HEAD``'s output, run from the repo (its rc; None when it could not run)."""
    try:
        r = subprocess.run([sys.executable, "-m", "brain", "--root", str(repo), "audit", "--diff", f"{base}..{head}"],
                           cwd=repo, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, f"the scout could not run: {exc}"
    return r.returncode, (r.stdout + r.stderr).strip()


def _readme(p: Packet) -> str:
    asks = {name: ask for name, ask, _ in LENSES}
    lines = [f"# Review packet: {p.head[:12]} (base {p.base[:12]})", "",
             "Written by `brain review prep` at zero token. The procedure is the engine's docs/review.md:", "",
             "1. One agent per lens below, in parallel, each given `diff.patch`, `files/` and `scout.txt`, asked "
             "for findings with a file, a line and a concrete failure scenario. Copies and mutants go under "
             "`~/.cache/brain-tmp/review-<pr>/<owner>-<repo>/`, never in the scratchpad: the stamp with `--pr` sweeps that folder.",
             "2. Deduplicate the findings (same defect, same place).",
             "3. Two skeptics per distinct finding, each asked to refute it; keep what neither refutes. The "
             "evidence rule: a negative claim (nothing calls it, untested, no other reader, never reached) stands "
             "only with the query that shows it and that query's coverage (what it searched, what it could not "
             "see); a claim without them is unproven, neither kept nor refuted on its word.",
             "4. Fix each kept finding with a test that fails before the fix, or contest it with evidence in the PR; "
             "a scope finding is fixed by taking the change out of the PR into a follow-up item. A low one may be filed "
             "instead (brain item add), its line left open and starting with the item's id.",
             f"5. `brain review stamp {p.head} --findings N --fixed M --contested K --note review.md`.", "",
             f"## Lenses ({len(p.lenses)})", ""]
    lines += [f"- **{name}**: {asks[name]}" for name in p.lenses if name in asks]
    if p.standards:   # wi-brain-standards-registry-consumers: brain standards lenses
        lines += [f"- **standards**: does the change keep each of the project's review-lens standards "
                  f"({len(p.standards)}, brain standards lenses)?"] + [f"  - {s}" for s in p.standards]
    if p.failure_modes:   # the brief's section: the same questions the author's tests were asked
        lines += ["", f"## {failuremodes.TITLE}" + (f" ({p.item})" if p.item else ""), "",
                  "Each lens checks that the PR's tests hold these; a missing one is a finding.", ""]
        lines += p.failure_modes
    lines += ["", f"## Files ({len(p.files)})", ""] + [f"- `{f}`" for f in p.files]
    if p.scout_rc is not None:
        lines += ["", f"## Scout: exit {p.scout_rc} (`scout.txt`)"]
    lines += [f"- {n}" for n in p.notes]
    return "\n".join(lines) + "\n"


def prep(repo: Path, target: str = "", out: Path | None = None, scout: bool = True,
         standards: list[str] | None = None, item: str = "", modes=None, public: bool = False) -> Packet:
    """Write the packet of ``target`` into ``out`` (default: <BRAIN_HOME>/reviews/<head>); ``standards``, the
    project's review-lens rows (brain.standards.lenses), make the standards lens. ``modes(files, changed lines)``, when
    given, returns the item's section of failure modes (brain.brief.failure_modes); else the section comes from the
    diff alone, ``public`` adding the public engine's line."""
    base, head = resolve(repo, target)
    files = [f for f in _git(repo, "diff", "--name-only", f"{base}..{head}").splitlines() if f]
    folder = out or folder_for(head)
    if (folder / "files").is_dir():   # a packet prepared again: no file left from a diff it no longer holds
        shutil.rmtree(folder / "files")
    (folder / "files").mkdir(parents=True, exist_ok=True)
    patch = _git(repo, "diff", f"{base}..{head}")
    (folder / "diff.patch").write_text(patch, encoding="utf-8", newline="\n")
    changed = failuremodes.changed_lines(patch)
    section = (modes(files, changed) if modes is not None
               else failuremodes.lines(failuremodes.match(files, diff=changed), public=public))
    p = Packet(base, head, files, lenses_for(files), str(folder), standards=list(standards or []), item=item,
               failure_modes=section)
    if p.standards:
        p.lenses.append("standards")
    if "procedure" in p.lenses:   # the texts a touched rule, procedure or note restates (wi-brain-rule-overlap)
        p.notes += overlap.review_notes(repo, files)
    for f in files:
        r = subprocess.run(["git", "show", f"{head}:{f}"], cwd=repo, capture_output=True)
        if r.returncode:   # deleted at the head
            continue
        if len(r.stdout) > MAX_FILE or b"\0" in r.stdout[:8000]:
            p.notes.append(f"`{f}`: not copied (binary or over {MAX_FILE} bytes)")
            continue
        dest = folder / "files" / f
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(r.stdout)
    if scout:
        p.scout_rc, text = _scout(repo, base, head)
        (folder / "scout.txt").write_text(text + "\n", encoding="utf-8", newline="\n")
    (folder / "packet.json").write_text(json.dumps(asdict(p), indent=2), encoding="utf-8", newline="\n")
    (folder / "README.md").write_text(_readme(p), encoding="utf-8", newline="\n")
    return p


def stamp_file(head: str) -> Path:
    return paths.brain_home() / FOLDER / "stamps" / f"{head}.json"


def stamp(head: str, findings: int, fixed: int, contested: int = 0, note: str = "", repo: Path | None = None,
          high: int | None = None, refuted: int = 0, **where: str) -> Path:
    """Record that the review of ``head`` ran, with its counts; a full sha only (a short one could name two).
    ``where`` (pr, item, stream, wave, wave_id, project, repo_slug) places it for the error score; the note's finding
    lines (:func:`parse_note`) are kept as its rows; ``high``, the confirmed high findings of the round (else its
    rows'); ``refuted``, the findings a skeptic refuted: recorded, outside ``findings``, never open."""
    if not re.fullmatch(r"[0-9a-f]{40}", head):
        if repo is None:
            raise ReviewError(f"{head}: a stamp is keyed by a full commit sha")
        head = _git(repo, "rev-parse", "--verify", f"{head}^{{commit}}").strip()
    if min(findings, fixed, contested) < 0 or fixed + contested > findings:
        raise ReviewError(f"findings {findings}, fixed {fixed}, contested {contested}: fixed and contested are among "
                          "the findings")
    if high is not None and not 0 <= high <= findings:
        raise ReviewError(f"high {high}: the high findings are among the {findings} finding(s)")
    if refuted < 0:
        raise ReviewError(f"refuted {refuted}: a count, 0 or more")
    f = stamp_file(head)
    f.parent.mkdir(parents=True, exist_ok=True)
    seq = 1 + max((r["seq"] for r in stamps() if _seq(r)), default=0)   # the stamping order within a second
    rec = {"v": 1, "head": head, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "seq": seq,
           "findings": findings, "fixed": fixed, "contested": contested, "open": findings - fixed - contested,
           "note": note, **{k: str(v) for k, v in where.items() if k in PLACES and v}, "rows": parse_note(note),
           **({"high": high} if high is not None else {}), **({"refuted": refuted} if refuted else {})}
    f.write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8", newline="\n")
    return f


def _open_rows(rec: dict) -> list[dict]:
    """The stamp's finding lines left open (no outcome, or ``open``); [] when it has none."""
    rows = rec.get("rows") if isinstance(rec.get("rows"), list) else []
    return [r for r in rows if isinstance(r, dict) and r.get("outcome") in ("", "open")]


def follow_up(row: dict) -> str:
    """The item an open low finding was filed as: the ``wi-`` id its text starts with, a comma, a colon or the text's
    end after it; else '' (an item the finding speaks of, « wi-x's fragment... », is part of what it says)."""
    from .sameitem import ITEM
    m = re.match(rf"({ITEM.pattern})\s*(?:[,:]|$)", str(row.get("text") or "").strip())
    return m.group(1) if m else ""


def unread(note: str) -> list[str]:
    """The note's bullets that name a severity before their colon (or begin with one, without a colon) and that
    :func:`parse_note` reads as prose: each may be a finding no count holds."""
    out = []
    for line in (note or "").splitlines():
        m = BULLET.match(line)
        if not m or parse_note(line):
            continue
        head, colon, _ = m.group(1).partition(":")
        words = [w.partition("=")[2] or w for w in re.split(r"[\s*_`,()\[\]]+", head.lower()) if w]
        if any(w in SEVERITIES for w in (words if colon else words[:1])):
            out.append(line.strip())
    return out


def doubt(rec: dict) -> str:
    """Why a stamp's filed lows let nothing go, '' when they may: the note and the counts do not tell the same open
    findings, or a finding of a higher severity may be among them."""
    rows, left = _open_rows(rec), int(rec.get("open") or 0)
    if len(rows) != left:
        return f"the note leaves {len(rows)} finding line(s) open, the counts {left}"
    prose = unread(str(rec.get("note") or ""))
    if prose:
        return f"{len(prose)} line(s) of the note name a severity and are not read as findings"
    filed = sum(1 for r in rows if r.get("severity") == "low" and follow_up(r))
    high = rec.get("high")
    if isinstance(high, int) and high > int(rec.get("findings") or 0) - filed:
        return f"the stamp says {high} high finding(s), more than the filed lows leave"
    return ""


def standing(rec: dict | None) -> tuple[int, int]:
    """(the findings left open that hold the merge, the low ones filed as follow-up items, which do not) of a stamp or
    of a status read back (wi-brain-mergeready-low-follow-up). A low is let go only by its own line in the note: it
    says low, is left open and names its item; and only when nothing leaves a :func:`doubt`. A status has no lines:
    its ``open`` is already what holds, and the findings its counts leave over are the filed ones
    (:func:`status_description`)."""
    rec = rec or {}
    left = int(rec.get("open") or 0)
    if "rows" not in rec:
        over = int(rec.get("findings") or 0) - int(rec.get("fixed") or 0) - int(rec.get("contested") or 0) - left
        return left, max(over, 0)
    if doubt(rec):
        return left, 0
    filed = sum(1 for r in _open_rows(rec) if r.get("severity") == "low" and follow_up(r))
    return left - filed, filed


def unfiled_lows(rec: dict) -> list[dict]:
    """The open low finding lines that name no item: filed and named, they would no longer hold the merge. [] when the
    open lines are not the stamp's open findings: filing one would change nothing."""
    rows = _open_rows(rec)
    if len(rows) != int(rec.get("open") or 0):
        return []
    return [r for r in rows if r.get("severity") == "low" and not follow_up(r)]


def said(rec: dict) -> str:
    """A passing review in a few words: its findings, the fixed ones, the lows filed as follow-up items."""
    filed = standing(rec)[1]
    return (f"reviewed: {rec.get('findings', 0)} finding(s), {rec.get('fixed', 0)} fixed"
            + (f", {filed} low filed as follow-up" if filed else ""))


def counts_of(note: str) -> dict[str, int]:
    """The counts of the note's finding lines (:func:`parse_note`): findings (the confirmed ones: a refuted line is
    no finding, never open), fixed, contested and refuted; a line without an outcome, or ``open``, stays open.
    :class:`ReviewError` when the note has no finding line: a review that found nothing says so with --findings 0."""
    rows = parse_note(note)
    if not rows:
        raise ReviewError("the note has no finding line (« - high correctness fixed: ... », docs/review.md): write "
                          "them, or give --findings N --fixed M (--findings 0 --fixed 0 for a review that found "
                          "nothing)")
    kept = confirmed(rows)
    return {"findings": len(kept), "fixed": sum(1 for r in kept if r.get("outcome") == "fixed"),
            "contested": sum(1 for r in kept if r.get("outcome") == "contested"), "refuted": len(rows) - len(kept)}


def pr_head(repo: Path, pr: str) -> str:
    """The head GitHub reads for PR ``pr`` of the checkout's repo (gh pr view); :class:`ReviewError` when gh cannot
    say it."""
    try:
        r = subprocess.run(["gh", "pr", "view", str(pr), "--json", "headRefOid"], cwd=repo, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ReviewError(f"PR {pr}'s head cannot be read: {exc}") from None
    try:
        head = str(json.loads(r.stdout).get("headRefOid") or "") if r.returncode == 0 else ""
    except (ValueError, AttributeError):
        head = ""
    if not re.fullmatch(r"[0-9a-f]{40}", head):
        raise ReviewError(f"PR {pr}'s head cannot be read: {(r.stderr or r.stdout).strip()[:200] or 'no head'}")
    return head


def stamp_refusal(repo: Path, head: str, pr: str = "", github: bool = True, read_head=None) -> str:
    """Why ``head`` (a full sha) may not be stamped from the checkout ``repo``, '' when it may: when it is the
    checkout's HEAD, the worktree holds no uncommitted or untracked change (a fix not yet committed is not what
    the stamp names); with ``pr`` in a repo of a GitHub remote (``github``), it is the PR's pushed head
    (``read_head(repo, pr)``, default :func:`pr_head`; one gh cannot read refuses too)."""
    if _git(repo, "rev-parse", "HEAD").strip() == head:
        dirty = [x for x in _git(repo, "status", "--porcelain", "--untracked-files=normal").splitlines() if x.strip()]
        if dirty:
            return (f"the worktree holds {len(dirty)} change(s) HEAD lacks ({', '.join(x[3:] for x in dirty[:3])}): "
                    "commit and push the fix, then stamp the head it makes")
    if pr and github:
        try:
            pushed = (read_head or pr_head)(repo, pr)
        except ReviewError as exc:
            return f"{exc}: the stamp names the PR's pushed head, run it once gh can read the PR"
        if pushed != head:
            return f"{head[:12]} is not PR {pr}'s pushed head ({pushed[:12]}): push it, then stamp"
    return ""


def _show(repo: Path, rev: str, rel: str) -> str | None:
    """A file's text at ``rev`` (None when it is not there)."""
    r = subprocess.run(["git", "show", f"{rev}:{rel}"], cwd=repo, capture_output=True, timeout=60)
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None


def _rel(path: Path, top: Path) -> str | None:
    try:
        return path.resolve().relative_to(top.resolve()).as_posix()
    except ValueError:
        return None


def _by_decision(rows: list[dict]) -> dict[str, list]:
    out: dict[str, list] = {}
    for r in rows:
        out.setdefault(str(r.get("decision") or ""), []).append(r)
    return out


def _pins_at(repo: Path, mb: str, head: str, rel: str):
    """(the pins of the base, with the head's new ones; the decisions whose row the change edits or removes), from
    the pins file at ``rel`` in the changed repo; (None, set()) when neither side has one."""
    from . import pins
    at_base, at_head = _show(repo, mb, rel), _show(repo, head, rel)
    if at_base is None and at_head is None:
        return None, set()
    try:
        old, _ = pins.parse(at_base or "", rel)
        new, _ = pins.parse(at_head or "", rel)
    except pins.PinError as exc:
        raise ReviewError(str(exc)) from None
    a, b = _by_decision(old), _by_decision(new)
    changed = {d for d in set(a) | set(b) if d and a.get(d) != b.get(d)}
    return old + [r for r in new if str(r.get("decision") or "") not in a], changed


def _project_of(repo: Path):
    """(project, repo entry, checkout) of a registered project's repo, else None (scout.resolve, quiet)."""
    import contextlib
    import io
    from types import SimpleNamespace

    from . import projects, scout
    from .inventory import AuditError
    try:
        with contextlib.redirect_stderr(io.StringIO()):   # scout's "in no registered project" is not this gate's
            p, _, c, top, registered = scout.resolve(SimpleNamespace(repo_dir=str(repo), project=None), None)
    except (AuditError, OSError, ValueError, projects.RepoError):
        return None
    return (p, c, top) if registered else None


def _logs_at(repo: Path, head: str, p, top: Path) -> list[tuple[str, str]]:
    """The project's decision logs as the head holds them, with their kind: each the whole log, its fragments
    composed after it (brain.notes.compose)."""
    from . import notes
    out = []
    for log in p.decision_logs or [p.decisions]:
        lr = _rel(Path(log), top) if log else None
        text = notes.compose(_show(repo, head, lr) or "", _fragments_at(repo, head, lr)) if lr else ""
        out.append((text, "sdr" if Path(log).name == "scientific_decisions.md" else "adr"))
    return out


def _fragments_at(repo: Path, head: str, log: str) -> list:
    """The fragments of the log ``log`` (relative to the repo) as the head holds them, in reading order
    (research_graph.fragments)."""
    from research_graph import fragments as frags
    r = subprocess.run(["git", "ls-tree", "--name-only", head, f"{Path(log).with_suffix('').as_posix()}/"], cwd=repo,
                       capture_output=True, timeout=60)
    names = [n for n in r.stdout.decode("utf-8", "replace").splitlines() if n.endswith(".md")] if not r.returncode else []
    got = [frags.from_text(Path(n), _show(repo, head, n) or "") for n in names]
    return frags.order([f for f in got if f is not None])


def pins_gate(repo: Path, base: str, head: str, body: str | None) -> tuple[list[dict], list[str]]:
    """(the pinned decisions the change base..head touches, what blocks it: brain.pins.verdict on the PR body), at the
    file level; ([], []) for a repo in no registered project or a project without pins. When the pins live in the
    changed repo, they are read at the merge base (the head adds its new ones, and a row the change edits or removes
    counts as touched) and the decision logs at the head: a PR can neither drop its own pin nor hide its REVERSAL."""
    from . import pins, scout
    found = _project_of(repo)
    if found is None:
        return [], []
    p, c, top = found
    f = pins.path_of(p)
    rel = _rel(f, top)
    if rel is None and not f.is_file():
        return [], []
    mb = _git(repo, "merge-base", base, head).strip()
    rows, edited, decided = None, set(), None
    if rel is not None:
        rows, edited = _pins_at(repo, mb, head, rel)
        if rows is None:
            return [], []
        decided = pins.decisions_of(p, logs=_logs_at(repo, head, p, top))
    files = {x for _, old, new in scout.changed(top, mb, head) for x in (old, new) if x}
    touched = pins.touched(p, files, {c.name, top.name, (paths.main_checkout(top) or top).name}, pins=rows,
                           decided=decided, changed_rows=edited)
    return touched, pins.verdict(p, touched, body)


def _lens_words() -> dict[str, str]:
    """A lens by its first word (``install`` for « install and upgrade »), the standards and scope lenses too."""
    words = {name.split()[0]: name for name, _, _ in LENSES}
    return {**words, "scope": words.get("scope", "scope"), "standards": "standards"}


def _token(tok: str, lenses: dict[str, str]) -> tuple[str, str] | None:
    """(field, value) of one token of a finding line, None when it is no known token; ``key=value`` is read as its
    value alone and must name that field (``lens=install`` is « install and upgrade », ``when=soon`` nothing)."""
    if "=" in tok:
        k, _, v = tok.partition("=")
        got = _token(v, lenses) if "=" not in v else None
        return got if got and got[0] == k else None
    low = tok.lower()
    for name, words in VOCABULARY.items():
        if low in words:
            return name, low
    if CAUSE.fullmatch(tok):
        return "cause", tok[0].upper() + tok[1:].lower()   # a.b is A.b
    return ("lens", lenses[low]) if low in lenses else None


def parse_note(note: str) -> list[dict]:
    """The note's finding lines: ``- <severity> <lens|cause|outcome|...>...: text`` at the line's start, the tokens in
    any order (``key=value`` too), the severity and at least one other token required; a nested bullet, a lone
    severity word or a line with a word that is no token is prose, not a finding. Each row: severity, lens, cause,
    outcome, when (default before), covered, text."""
    lenses, rows = _lens_words(), []
    for line in (note or "").splitlines():
        m = FINDING.match(line)
        got = [_token(t, lenses) for t in m.group(1).split()] if m else [None]
        row = dict(x for x in got if x)
        if None in got or len(got) < 2 or row.get("severity") not in SEVERITIES:
            continue
        rows.append({**ROW, **row, "text": m.group(2).strip()})
    return rows


def _normal(rec: dict) -> dict | None:
    """A stamp as the score reads it, whatever engine or hand wrote it: None without a head or an integer count;
    its rows a list of complete rows, its place strings, its open an integer."""
    if not isinstance(rec, dict) or not rec.get("head") or not isinstance(rec.get("findings"), int):
        return None
    rows = rec.get("rows") if isinstance(rec.get("rows"), list) else []
    rows = [{**ROW, **{k: str(v) for k, v in r.items() if k in ROW}} for r in rows if isinstance(r, dict)]
    opened = rec.get("open")
    return {**rec, "head": str(rec["head"]), "rows": rows, "open": opened if isinstance(opened, int) else 0,
            **{k: str(rec[k]) for k in PLACES if rec.get(k) not in (None, "")}}


def confirmed(rows: list[dict]) -> list[dict]:
    """The rows a skeptic did not refute: the confirmed findings, the error score's unit."""
    return [r for r in rows if r.get("outcome") != "refuted"]


def _seq(rec: dict) -> bool:
    return isinstance(rec.get("seq"), int) and not isinstance(rec.get("seq"), bool)


def _order(rec: dict) -> tuple[str, int]:
    """A stamp's place in the stamping order: its ``at`` (to the second), then its ``seq`` (the stamps of one second;
    a stamp written before ``seq`` counts 0)."""
    return str(rec.get("at") or ""), rec["seq"] if _seq(rec) else 0


def stamps() -> list[dict]:
    """Every stamp recorded, oldest first (in the stamping order, :func:`_order`)."""
    folder = paths.brain_home() / FOLDER / "stamps"
    out = []
    for f in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            rec = _normal(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
        if rec:
            out.append(rec)
    return sorted(out, key=_order)


def _pr_key(rec: dict) -> str:
    """A PR's key: its repo (owner/name, else its folder) and number; without --pr, its head: a stamp without a PR
    is one review of one head, never merged with another PR's of the same item."""
    if rec.get("pr"):
        return f"{rec.get('repo_slug') or ''}#{rec['pr']}"
    return rec["head"]


def per_pr(recs: list[dict]) -> list[dict]:
    """The latest stamp of each PR: a head stamped again after a fix carries the PR's whole review (its counts are
    the review's, not what is left of it: docs/review.md). A head stamped once without --pr and again with it counts
    once, as the PR."""
    with_pr = {r["head"] for r in recs if r.get("pr")}
    latest: dict[str, dict] = {}
    for r in recs:
        if r.get("pr") or r["head"] not in with_pr:
            latest[_pr_key(r)] = r
    return list(latest.values())


def _tally(recs: list[dict]) -> dict:
    rows = [x for r in recs for x in confirmed(r.get("rows") or [])]
    n, found = len(recs), sum(r["findings"] for r in recs)
    return {"prs": n, "findings": found, "per_pr": round(found / n, 2) if n else None,
            "open": sum(r.get("open", 0) for r in recs), "rows": len(rows),
            **{k: dict(Counter(x[k] or "-" for x in rows).most_common()) for k in ("severity", "lens", "cause")},
            "after": sum(1 for x in rows if x["when"] == "after"),
            "covered": sum(1 for x in rows if x["covered"] == "covered")}


def _wave_order(wave: str) -> tuple:
    nums = re.findall(r"\d+", wave)
    return (0, tuple(int(x) for x in nums), wave) if nums else (1, (), wave)


def labels_now(root: Path | None = None) -> dict[tuple[str, str], str]:
    """(a registered project, a wave id of its stores) -> the wave's release now (brain.waves), for :func:`score`; a
    store or a registry that cannot be read is left out."""
    from . import projects, waves
    out: dict[tuple[str, str], str] = {}
    try:
        projs = projects.load(root)
    except Exception:  # noqa: BLE001 - no registry: the stamps keep the labels they were stamped with
        return out
    for name, proj in projs.items():
        for store in proj.stores:
            try:
                if waves.applies(store):
                    plan = waves.load(store)
                    out.update({(name, w): plan.label(w) for w in plan.waves})
            except Exception:  # noqa: BLE001 - a plan that cannot be read leaves its stamps as stamped
                continue
    return out


def score(recs: list[dict] | None = None, labels: dict[tuple[str, str], str] | None = None) -> dict:
    """The error score (wi-brain-review-error-score): each PR's latest stamp, the totals and, per wave in order, the
    PRs, confirmed findings, findings per PR and the rows' severity, lens, root-cause family, found after the merge
    and covered by a script; then the owner's rule: the reviews lighten only once the findings per PR fall over two
    waves in a row. ``labels`` (:func:`labels_now`: a project and a wave id -> its release now): a stamp that names
    its project and wave_id counts in that wave's current release, not the label it was stamped with."""
    prs = per_pr(stamps() if recs is None else [x for x in map(_normal, recs) if x])
    waves: dict[str, list[dict]] = {}
    for r in prs:
        now = (labels or {}).get((r.get("project") or "", r.get("wave_id") or ""))
        waves.setdefault(now or r.get("wave") or "", []).append(r)
    trend = [{"wave": w, **_tally(waves[w])} for w in sorted((w for w in waves if w), key=_wave_order)]
    return {"total": _tally(prs), "waves": trend, "unplaced": len(waves.get("", [])), "lighten": lighten(trend)}


def lighten(trend: list[dict]) -> dict:
    """The owner's rule of 2026-11-03: the reviews stay complete until the findings per PR fall over two waves in a
    row (the last three scored waves, each lower than the one before, or at zero: a clean wave after a clean one is
    no rise). Every scored wave counts, the one in progress too: the coordinator reads the verdict at a wave's retro."""
    last = [t for t in trend if t["per_pr"] is not None][-(FALLS + 1):]
    if len(last) <= FALLS:
        return {"ok": False, "why": f"{len(last)} wave(s) scored, {FALLS + 1} needed"}
    ok = all(b["per_pr"] < a["per_pr"] or b["per_pr"] == 0 for a, b in zip(last, last[1:]))
    seq = " -> ".join(f"{t['wave']} {t['per_pr']}" for t in last)
    return {"ok": ok, "why": f"findings per PR {seq}: {'fell' if ok else 'did not fall'} over two waves"}


def _tally_lines(t: dict) -> list[str]:
    lines = [f"{t['prs']} PR(s) reviewed, {t['findings']} confirmed finding(s), {t['per_pr']} per PR, {t['open']} open"
             + (f"; {t['rows']} described: " + ", ".join(f"{k} {v}" for k, v in t["severity"].items())
                if t["rows"] else "")]
    if t["rows"]:
        lines += ["  by lens: " + ", ".join(f"{k} {v}" for k, v in t["lens"].items()),
                  "  by root cause: " + ", ".join(f"{k} {v}" for k, v in t["cause"].items())
                  + f"; {t['after']} found after the merge, {t['covered']} a script now covers"]
    return lines


def score_lines(sc: dict, wave: str = "") -> list[str]:
    """The error score as text: the totals (or one wave's), the trend per wave, the rule's verdict."""
    name = wave.removeprefix("wave-")   # a wave named by its id or its release, either way
    t = next((w for w in sc["waves"] if w["wave"].removeprefix("wave-") == name), None) if wave else sc["total"]
    head = f"review error score{f', wave {wave}' if wave else ''}: "
    if t and t["prs"]:
        body = _tally_lines(t)
        lines = [head + body[0], *body[1:]]
    else:
        lines = [head + "no reviewed PR recorded" + (" for it (brain review stamp --item or --wave)" if wave else "")]
    if sc["waves"]:
        lines.append("  per wave: " + ", ".join(f"{w['wave']} {w['per_pr']} ({w['prs']} PR)" for w in sc["waves"]))
    if sc["unplaced"]:
        lines.append(f"  {sc['unplaced']} stamp(s) placed in no wave (stamped without --item or --wave); the totals "
                     "count a stamp without --pr once per head, so a PR reviewed on several heads counts several times")
    verdict = "the reviews may lighten" if sc["lighten"]["ok"] else "the reviews stay complete"
    return lines + [f"  {verdict}: {sc['lighten']['why']}"]


def high_of(rec: dict) -> int | None:
    """A round's high findings: the stamp's ``high``; else 0 for a round of no finding; else its confirmed high rows
    when its note has finding lines (0 when none is a confirmed high, all refuted included); else None (not said)."""
    if isinstance(rec.get("high"), int) and not isinstance(rec.get("high"), bool):
        return rec["high"]
    if rec.get("findings") == 0:
        return 0
    rows = rec.get("rows") or []
    return sum(1 for r in confirmed(rows) if r.get("severity") == "high") if rows else None


def converging(highs: list[int | None], n: int = CONVERGE) -> dict:
    """The stop rule (the owner's TOK-3, 2026-11-17): over the last ``n`` rounds, the latest round's high findings are
    at most half the first's; else the rounds do not converge and the next step is a structural decision, not another
    round. Fewer than ``n`` rounds, or a round whose high findings were not said: no verdict."""
    last = highs[-n:]
    if len(last) < n:
        return {"state": "early", "why": f"{len(highs)} round(s), {n} needed"}
    if any(h is None for h in last):
        return {"state": "unknown", "why": "a round of the last " + str(n) + " does not say its high findings: stamp "
                "with --high, or a note whose finding lines give the severity"}
    seq = " > ".join(str(h) for h in last)
    if last[-1] <= last[0] / 2:
        return {"state": "converging", "why": f"high findings {seq}: halved over {n} rounds"}
    return {"state": "not converging", "why": f"high findings {seq}: not halved over {n} rounds; ask the owner a "
            "structural decision (a DDR) instead of another round"}


def _restamps(recs: list[dict]) -> list[tuple[dict, int]]:
    """(the round's latest stamp, how many times it was re-stamped) of stamps in order: a stamp whose non-empty note is
    the one before's same note re-stamps that round."""
    out: list[tuple[dict, int]] = []
    for r in recs:
        note = str(r.get("note") or "").strip()
        if out and note and note == str(out[-1][0].get("note") or "").strip():
            out[-1] = (r, out[-1][1] + 1)
        else:
            out.append((r, 0))
    return out


def rounds(pr: str, slug: str = "", recs: list[dict] | None = None, n: int = CONVERGE) -> dict:
    """The review rounds of PR ``pr`` (of the repo ``slug``, when both the stamp and the call name one): one per head
    stamped, in the stamping order (:func:`_order`), with its counts and high findings, and :func:`converging`'s
    verdict. A stamp whose note is the round before's same note is a re-stamp of that round on a new head (a catch-up,
    a pushed fix), not a new round: the round takes its head and counts, ``restamped`` counts them."""
    pool = stamps() if recs is None else [x for x in map(_normal, recs) if x]
    mine = [r for r in pool if str(r.get("pr") or "") == str(pr)
            and (not slug or not r.get("repo_slug") or r["repo_slug"] == slug)]
    rows = [{"round": i + 1, "head": r["head"], "at": str(r.get("at") or ""), "findings": r["findings"],
             "fixed": r.get("fixed", 0), "contested": r.get("contested", 0), "open": r.get("open", 0),
             "high": high_of(r), **({"restamped": n} if n else {})}
            for i, (r, n) in enumerate(_restamps(sorted(mine, key=_order)))]
    return {"pr": str(pr), "repo": slug, "rounds": rows, "verdict": converging([r["high"] for r in rows], n)}


def rounds_lines(rep: dict) -> list[str]:
    name = f"{rep['repo']}#{rep['pr']}" if rep["repo"] else f"#{rep['pr']}"
    if not rep["rounds"]:
        return [f"review rounds of {name}: no stamp names this PR (brain review stamp --pr)"]
    lines = [f"review rounds of {name}: {len(rep['rounds'])} round(s)"]
    lines += [f"  {r['round']:>2}  {r['head'][:12]}  {r['at'][:16]}  findings {r['findings']} (high "
              f"{'-' if r['high'] is None else r['high']}), fixed {r['fixed']}, contested {r['contested']}, open "
              f"{r['open']}" + (f"; re-stamped {r['restamped']} time(s), the same note" if r.get("restamped") else "")
              for r in rep["rounds"]]
    return lines + [f"  {rep['verdict']['state']}: {rep['verdict']['why']}"]


def check(head: str, repo: Path | None = None) -> dict | None:
    """The stamp of ``head`` (a sha or a ref when ``repo`` is given), None when it was not reviewed."""
    if repo is not None and not re.fullmatch(r"[0-9a-f]{40}", head):
        head = _git(repo, "rev-parse", "--verify", f"{head}^{{commit}}").strip()
    f = stamp_file(head)
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None


# --- the stamp on GitHub: a commit status a merger on another machine reads (wi-brain-ship-stamps-across-machines)

STATUS_CONTEXT = "brain/review"   # the commit status's context; never a CI check (brain.mergeready.ci_checks)
STATUS_TIMEOUT = 120
_STATUS_DESC = re.compile(r"^reviewed: (\d+) finding\(s\), (\d+) fixed, (\d+) contested, (\d+) open$")


def status_description(rec: dict) -> str:
    """The status's description: the counts only (on a public repo the note, the lenses and the items stay local). Its
    ``open`` is what holds the merge (:func:`standing`), so that an engine from before the follow-ups reads the same
    answer; the lows filed as items are the findings the other counts leave over."""
    return (f"reviewed: {int(rec.get('findings') or 0)} finding(s), {int(rec.get('fixed') or 0)} fixed, "
            f"{int(rec.get('contested') or 0)} contested, {standing(rec)[0]} open")


def _gh_api(args: list[str], cwd: Path | None, what: str) -> str:
    exe = shutil.which("gh")
    if not exe:
        raise ReviewError(f"{what}: gh is not on the PATH")
    try:
        r = subprocess.run([exe, "api", *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           cwd=cwd, timeout=STATUS_TIMEOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ReviewError(f"{what}: {exc}") from None
    if r.returncode != 0:
        raise ReviewError(f"{what}: {(r.stderr or r.stdout).strip()[:200] or f'exit {r.returncode}'}")
    return r.stdout


def post_status(slug: str, head: str, rec: dict, cwd: Path | None = None) -> None:
    """The stamp ``rec`` of ``head`` posted on GitHub as the commit status :data:`STATUS_CONTEXT` of the repo
    ``slug`` (gh api): success when no finding left open holds the merge, else failure;
    :class:`ReviewError` when gh cannot.
    GitHub lets only a user with write access to the repo post one: the merger trusts the poster's login
    (merge.review_signers), not the text."""
    state = "failure" if standing(rec)[0] else "success"
    _gh_api(["-X", "POST", f"repos/{slug}/statuses/{head}", "-f", f"state={state}", "-f",
             f"context={STATUS_CONTEXT}", "-f", f"description={status_description(rec)}"], cwd,
            f"the review status of {head[:12]} on {slug}")


def review_statuses(slug: str, head: str, cwd: Path | None = None) -> list[dict]:
    """The commit statuses of ``head`` in ``slug`` whose context is :data:`STATUS_CONTEXT`, each {state, description,
    created_at, creator: the poster's login}; :class:`ReviewError` when gh cannot read them."""
    out = _gh_api(["--paginate", f"repos/{slug}/commits/{head}/statuses", "--jq",
                   f'.[] | select(.context == "{STATUS_CONTEXT}") | '
                   '{state, description, created_at, creator: (.creator.login // "")}'], cwd,
                  f"the review statuses of {head[:12]} on {slug}")
    rows = []
    for line in out.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            raise ReviewError(f"the review statuses of {head[:12]} on {slug}: not JSON: {line[:120]}") from None
        if isinstance(row, dict):
            rows.append(row)
    return rows


def status_review(slug: str, head: str, signers, cwd: Path | None = None, read=None) -> tuple[dict | None, str]:
    """(the review GitHub records for ``head``, how; or None, why not): the latest :data:`STATUS_CONTEXT` status
    posted by a login of ``signers`` (any case), its counts read back from its description. A status by anyone else
    is not trusted (only users with write access to the repo can post one, but the merger trusts its signers only);
    one whose description does not parse is unreadable. ``read`` (default :func:`review_statuses`) is injectable.
    Never raises: statuses that cannot be read is a why."""
    want = {str(s).lower() for s in signers if str(s).strip()}
    try:
        rows = (read or review_statuses)(slug, head, cwd)
    except ReviewError as exc:
        return None, f"GitHub's review status could not be read ({exc})"
    if not rows:
        return None, ""
    top, why = _latest_signed(rows, want)
    return _status_counts(top, head) if top else (None, why)


def _latest_signed(rows: list[dict], want: set[str]) -> tuple[dict | None, str]:
    """(the latest status posted by a login of ``want``, '') or (None, who posted the others)."""
    mine = sorted((r for r in rows if str(r.get("creator") or "").lower() in want),
                  key=lambda r: str(r.get("created_at") or ""), reverse=True)
    if mine:
        return mine[0], ""
    who = sorted({str(r.get("creator") or "?") for r in rows})
    return None, (f"a {STATUS_CONTEXT} status by {', '.join(who)}, not a signer (config.json "
                  f"merge.review_signers: {', '.join(sorted(want)) or 'none'})")


def _status_counts(top: dict, head: str) -> tuple[dict | None, str]:
    """A signer's status read back as a stamp: its counts from its description, its state agreeing with them."""
    m = _STATUS_DESC.match(str(top.get("description") or ""))
    if not m:
        return None, f"the {STATUS_CONTEXT} status by {top.get('creator')} does not say its counts"
    findings, fixed, contested, left = (int(x) for x in m.groups())
    if str(top.get("state") or "") not in ("success", "failure") or (top.get("state") == "success") != (left == 0):
        return None, f"the {STATUS_CONTEXT} status by {top.get('creator')} says {top.get('state')} with {left} open"
    return ({"head": head, "findings": findings, "fixed": fixed, "contested": contested, "open": left,
             "by": str(top.get("creator") or "")},
            f"GitHub's {STATUS_CONTEXT} status by {top.get('creator')}")
