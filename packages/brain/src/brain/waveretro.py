"""``brain wave retro WAVE``: the close of a wave, measured at zero token from git and the graph alone
(wi-brain-wave-retro; packages/brain/docs/wave-retro.md).

The wave's window is a span of days: from the day the wave before it was reached (its ``props.reached`` starts with
the day) to the day it was reached itself, or today while it is pending; a PR merged on the day a wave closes counts in
the next one. ``--since`` and ``--until`` (days, ``YYYY-MM-DD``) replace either end.

In each repo read (the project's, or ``--repo-dir``), the PRs merged on the default branch's first-parent line in the
window (a merge commit ``Merge pull request #N``, or a squash commit ``Title (#N)``, as brain.closemerged reads them):

- **rounds**: a commit of a PR's branch (``M^1..M^2``) that merges the default branch in (a parent on its first-parent
  line). The files a round **resolved** are those the merge of its two parents leaves conflicted when plain git
  replays it (``git merge-tree --write-tree``, each merge driver replaced by git's text merge): a person or a driver
  resolved them; a file git merged alone is not one. A git older than 2.38 cannot replay it: then the files
  ``git diff-tree --cc`` lists (which counts clean merges of one file's distinct hunks too). Each file is classed
  (:func:`classify`: log, graph, generated, registry, doc, code) and each round by what it resolved: ``source``
  (log, graph and generated files only: a hot file to remove at its source), ``doc`` (docs or a registry, no
  code), ``code``, ``nothing`` (a merge for freshness). A squash merge keeps no branch: its rounds are not known;
- **hot files**: the files resolved by the most PRs' rounds; a **monolith candidate** is a code file resolved in the
  rounds of :data:`MONOLITH_PRS` PRs or more;
- **ADR renumbers**: the commits of the window whose message renumbers an ADR (:func:`renumbers_adr`); the rounds that
  resolved a CHANGELOG;
- **surfaces**: each item a wave PR delivers (its ``props.pr`` names the PR, or the PR added its changelog fragment),
  its predicted surface (brain.collisions.weighted, as the graph reads now) against the files its PRs touched:
  precision (the predicted entries a touched file matches) and recall (the touched files, log, graph and generated
  ones left out, that an entry matches);
- **stale startable items**: the store's startable items created more than :data:`STALE_DAYS` days before the
  window's end, by priority;
- **decided but not applied**: the DDRs answered more than :data:`DECIDED_DAYS` days before the window's end whose
  linked items of this store are still todo;
- **stale placements**: the open items a reached wave up to this one left behind (brain.staleplacement), as the graph
  reads now.

Each threshold crossed (:data:`THRESHOLDS`) names the lessons of the store that watch it (``props.retro_check``, one
key or several, comma-separated); ``--seen`` marks each one seen again from the wave (brain.lessons.seen), which files
or raises its fix item when it recurs. Writes nothing else.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path, PurePosixPath

from . import closemerged, collisions, decisions, lessons, records, resume, staleplacement, waves
from .closemerged import END, SEP, CloseError, _git

FORMAT = "1"
STALE_DAYS = 14      # a startable item older than this, at the window's end, is stale
DECIDED_DAYS = 7     # a DDR answered this long ago whose items are still todo is decided but not applied
MONOLITH_PRS = 4     # a code file resolved in the rounds of this many PRs is a monolith candidate
HOT_SHOWN = 10       # the hot files the text names
SOURCE_SHARE = 0.25  # the share of rounds that resolved only log, graph or generated files, at most
ROUNDS_PER_PR = 1.0  # the rounds per PR read, at most
PRECISION = 0.2      # the predicted surfaces' precision, at least (over MIN_ITEMS items measured)
MIN_ITEMS = 3
CLASSES = ("log", "graph", "generated", "registry", "doc", "code")
KINDS = ("source", "doc", "code", "nothing")
THRESHOLDS = {   # key (a lesson's props.retro_check) -> what crossing it means
    "rounds-per-pr": f"more than {ROUNDS_PER_PR:g} round(s) of merging main per PR read",
    "source-rounds": f"{SOURCE_SHARE:.0%} or more of the rounds resolved only log, graph or generated files",
    "changelog-rounds": "a round resolved a CHANGELOG",
    "adr-renumbers": "a commit renumbered an ADR",
    "monolith": f"a code file resolved in the rounds of {MONOLITH_PRS} PRs or more",
    "surface-precision": f"the predicted surfaces' precision under {PRECISION:.0%} (over {MIN_ITEMS}+ items)",
    "stale-startable": f"a startable item older than {STALE_DAYS} days",
    "decided-not-applied": f"a DDR answered over {DECIDED_DAYS} days ago whose item is still todo",
    "stale-placement": "an open item a reached wave (this one or one before it) left behind",
}
DAY = re.compile(r"^\s*(\d{4}-\d{2}-\d{2})")
RENUMBER = re.compile(r"(?i)\brenumber")   # « Renumber: ADR-020 is ADR-023 », « the ADR renumbered 031 »
ADR_NUMBER = re.compile(r"(?i)\bADR[- ]?\d+\b")
RACE = re.compile(r"(?i)\b(?:took|taken|claims?|holds?|becomes)\s+(?:ADR[- ]?)?\d+\b|"   # « #12 took ADR-043 »
                  r",\s*not\s+(?:ADR[- ]?)?\d+\b")   # « the widget log is ADR-031, not ADR-029 »
LOG_NAMES = re.compile(r"(?i)^(changelog|decisions|journal|history)([._-].*)?\.(md|txt|ya?ml)$")
GENERATED = re.compile(r"(?i)(^|/)(_generated_[^/]*|[^/]*\.lock(\.json)?|[^/]*\.lock/.+|[^/]*-lock\.(json|ya?ml)|features\.md|"
                       r"agents\.md|[^/]*_graph\.md|decision_queue\.md)$")
REGISTRY = re.compile(r"(?i)(^|/)(version|run-tests\.(ps1|sh))$")


class RetroError(RuntimeError):
    """No such wave, a window that cannot be told, or a malformed day."""


def classify(path: str) -> str:
    """A file's class: ``log`` (a changelog, a decisions log, a journal, a changelog fragment), ``graph`` (a graph
    store's YAML), ``generated`` (a lock, a ``_generated_`` file, a generated view, ``docs/reference/``), ``registry``
    (``VERSION``, a test runner), ``doc`` (Markdown, ``docs/``), else ``code``."""
    p = PurePosixPath(path.replace("\\", "/"))
    parts, name = p.parts, p.name
    if LOG_NAMES.match(name) or "changes" in parts[:-1] or "journal" in parts[:-1]:
        return "log"
    if "graph" in parts[:-1] and p.suffix in (".yaml", ".yml"):
        return "graph"
    if GENERATED.search(p.as_posix()) or "/".join(parts[:2]) == "docs/reference":
        return "generated"
    if REGISTRY.search(p.as_posix()):
        return "registry"
    if p.suffix.lower() in (".md", ".rst", ".txt") or (parts and parts[0] == "docs"):
        return "doc"
    return "code"


def round_kind(files: list[str]) -> str:
    """What a round resolved: ``code`` (a code file), ``doc`` (a doc or a registry, no code), ``source`` (only log,
    graph and generated files), ``nothing``."""
    classes = {classify(f) for f in files}
    if not classes:
        return "nothing"
    if "code" in classes:
        return "code"
    return "doc" if classes & {"doc", "registry"} else "source"


@dataclass
class Round:
    sha: str
    files: list[str]

    @property
    def kind(self) -> str:
        return round_kind(self.files)


@dataclass
class PR:
    repo: str
    number: int
    title: str
    sha: str
    day: str
    files: list[str] = field(default_factory=list)       # what it brought (its diff against the first parent)
    fragments: list[str] = field(default_factory=list)   # the changelog fragments it added
    rounds: list[Round] = field(default_factory=list)
    squash: bool = False                                 # no branch kept: its rounds are not known

    @property
    def ref(self) -> str:
        return f"{self.repo} #{self.number}"


@dataclass
class Retro:
    wave: str
    release: str
    since: str
    until: str
    status: str
    previous: str = ""
    prs: list[PR] = field(default_factory=list)
    ranges: dict[str, str] = field(default_factory=dict)
    skipped: dict[str, str] = field(default_factory=dict)
    renumbers: list[str] = field(default_factory=list)          # "<repo> <sha7> <subject>"
    surfaces: list[dict] = field(default_factory=list)          # one per item measured
    stale: dict[str, list[dict]] = field(default_factory=dict)  # priority -> [{id, title, age}]
    decided: list[dict] = field(default_factory=list)           # {ddr, answered, items}
    placements: list[dict] = field(default_factory=list)        # brain.staleplacement's findings, up to the wave
    before: dict | None = None                                  # the wave before's summary, same measure
    crossed: list[dict] = field(default_factory=list)           # {key, value, means, lessons, seen, already}
    unknown: list[str] = field(default_factory=list)            # "<lesson>: <key>": a retro_check key of no threshold

    @property
    def summary(self) -> dict:
        return summarize(self.prs)

    def hot(self) -> list[dict]:
        return hot_files(self.prs)

    def as_dict(self) -> dict:
        return {"format": FORMAT, "wave": self.wave, "release": self.release, "status": self.status,
                "window": {"since": self.since, "until": self.until, "previous": self.previous},
                "ranges": self.ranges, "skipped": self.skipped, "summary": self.summary, "before": self.before,
                "prs": [{"pr": p.ref, "title": p.title, "merged": p.day, "squash": p.squash,
                         "rounds": [{"sha": r.sha, "kind": r.kind, "files": r.files} for r in p.rounds]}
                        for p in self.prs],
                "hot": self.hot(), "monoliths": monoliths(self.prs), "renumbers": self.renumbers,
                "changelog_rounds": changelog_rounds(self.prs), "surfaces": self.surfaces,
                "surface_totals": surface_totals(self.surfaces), "stale": self.stale, "decided": self.decided,
                "stale_placement": self.placements,
                "crossed": self.crossed, "unknown_checks": self.unknown}


def _day(text) -> str:
    m = DAY.match(str(text or ""))
    return m.group(1) if m else ""


def _check_day(text: str, flag: str) -> str:
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError as exc:
        raise RetroError(f"{flag} {text!r}: a day, YYYY-MM-DD") from exc


def window(plan: waves.Plan, wid: str, today: str, since: str = "", until: str = "") -> tuple[str, str, str]:
    """(since, until, the wave before): the days the wave ``wid`` spans, ``until`` exclusive."""
    order = plan.live   # a dropped wave was never closed: the wave after it counts from the one before it
    before = order[order.index(wid) - 1] if wid in order and order.index(wid) > 0 else ""
    start = _check_day(since, "--since") if since else _day((plan.nodes.get(before) or {}).get("props", {}).get(
        "reached") if before else "")
    if not start:
        raise RetroError(f"{wid}: no wave before it with a reached day (props.reached): --since YYYY-MM-DD")
    if until:
        end = _check_day(until, "--until")
    else:
        node = plan.nodes.get(wid) or {}
        end = _day((node.get("props") or {}).get("reached")) if node.get("status") == "reached" else ""
        end = end or (date.fromisoformat(today) + timedelta(days=1)).isoformat()
    if end <= start:
        raise RetroError(f"{wid}: its window {start}..{end} is empty")
    return start, end, before


def _first_parents(repo: Path, end: str) -> set[str]:
    return set(_git(repo, "rev-list", "--first-parent", end).split())


PLAIN = "git merge-file --marker-size=%L %A %O %B"   # git's own text merge as a driver: its exit, the conflicts


def _no_drivers(repo: Path) -> list[str]:
    """``-c merge.<name>.driver=<git's text merge>`` for each merge driver the repo's config names: the replay merges
    as plain git does, so a file a driver resolves on its own still counts as a conflict (the driver resolves it
    locally; a hosted merge that does not run it marks the PR conflicting), and a file both sides changed in distinct
    hunks merges cleanly, as git merges it. The names are read NUL-separated (``git config -z``)."""
    try:
        records = _git(repo, "config", "-z", "--get-regexp", r"^merge\..*\.driver$").split("\0")
    except CloseError:   # none configured: git config exits 1
        return []
    keys = [r.split("\n", 1)[0] for r in records if r.strip()]
    return [x for key in keys for x in ("-c", f"{key}={PLAIN}")]


def conflicts(repo: Path, ours: str, theirs: str, drivers: list[str] | None = None) -> list[str] | None:
    """The files a merge of ``theirs`` into ``ours`` leaves conflicted, as plain git merges them (``git merge-tree
    --write-tree``, git 2.38 or later); None when this git cannot tell (an older git). The objects that merge
    writes go to a temporary folder: the repo gains none."""
    cmd = ["git", "-C", str(repo), *(drivers or []), "merge-tree", "--write-tree", "--name-only", "--no-messages",
           ours, theirs]
    try:
        own = _git(repo, "rev-parse", "--path-format=absolute", "--git-path", "objects").strip()
        others = [own, *filter(None, [os.environ.get("GIT_ALTERNATE_OBJECT_DIRECTORIES")])]
        with tempfile.TemporaryDirectory(prefix="brain-retro-") as tmp:
            r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                               stdin=subprocess.DEVNULL, env={
                                   **os.environ, "GIT_OBJECT_DIRECTORY": tmp,
                                   "GIT_ALTERNATE_OBJECT_DIRECTORIES": os.pathsep.join(others)})
    except (OSError, subprocess.TimeoutExpired, CloseError):
        return None
    if r.returncode not in (0, 1):   # 1: conflicts; anything else: this git has no --write-tree, or it failed
        return None
    return sorted(dict.fromkeys(x for x in r.stdout.splitlines()[1:] if x.strip()))


def _rounds(repo: Path, base: str, tip: str, line: set[str], drivers: list[str] | None = None) -> list[Round]:
    """The merges of the default branch into a PR's branch (``base..tip``), each with the files it resolved: those
    the merge of its parents leaves conflicted (:func:`conflicts`; a file git merged alone is not one), else, with a
    git too old to tell, those ``git diff-tree --cc`` lists."""
    out = []
    for row in _git(repo, "rev-list", "--reverse", "--merges", "--parents", f"{base}..{tip}").splitlines():
        shas = row.split()
        if len(shas) < 3 or not any(p in line for p in shas[2:]):
            continue   # a merge of another branch, not of the default one
        main = next(p for p in shas[2:] if p in line)
        files = conflicts(repo, shas[1], main, drivers)
        if files is None:
            files = [f for f in _git(repo, "diff-tree", "--cc", "--no-commit-id", "--name-only", "-r",
                                     shas[0]).splitlines() if f.strip()]
        out.append(Round(shas[0], files))
    return out


def read_repo(repo: Path, name: str, since: str, until: str) -> tuple[list[PR], list[str], str]:
    """(the PRs merged in the window, its ADR renumbers, the range read) of one checkout."""
    end = closemerged._default_end(repo)
    span = [f"--since={since}T00:00:00Z", f"--until={until}T00:00:00Z"]
    log = _git(repo, "log", "--first-parent", "--reverse", "--diff-merges=first-parent", "--no-renames",
               "--name-status", f"--format={END}%H{SEP}%P{SEP}%cs{SEP}%B{SEP}", *span, end)
    line = _first_parents(repo, end)
    drivers = _no_drivers(repo)
    prs = []
    for record in log.split(END):
        if record.count(SEP) < 4:
            continue
        sha, parents, day, body, files = record.split(SEP, 4)
        pr = closemerged._pr_of(body)
        if pr is None:
            continue
        rows = [x.split("\t", 1) for x in files.splitlines() if "\t" in x]
        ps = parents.split()
        item = PR(name, pr[0], pr[1], sha.strip(), day, sorted({p for _, p in rows}),
                  [p for s, p in rows if s == "A" and closemerged.is_fragment(p)], squash=len(ps) < 2)
        if len(ps) >= 2:
            item.rounds = _rounds(repo, ps[0], ps[1], line, drivers)
        prs.append(item)
    renumbers = []
    for record in _git(repo, "log", "--no-merges", f"--format={END}%H{SEP}%B", *span, end).split(END):
        if SEP not in record:
            continue
        sha, body = record.split(SEP, 1)
        if renumbers_adr(body):
            renumbers.append(f"{name} {sha.strip()[:7]} {body.strip().splitlines()[0][:100]}")
    return prs, renumbers, f"{since}..{until} on {end}"


def renumbers_adr(message: str) -> bool:
    """A commit message that renumbers an ADR: it says so, or it names an ADR number and another one taken first."""
    return bool(RENUMBER.search(message) or (ADR_NUMBER.search(message) and RACE.search(message)))


def summarize(prs: list[PR]) -> dict:
    merged = [p for p in prs if not p.squash]
    rounds = [r for p in merged for r in p.rounds]
    files = Counter(classify(f) for r in rounds for f in r.files)
    kinds = Counter(r.kind for r in rounds)
    return {"prs": len(prs), "squash": len(prs) - len(merged), "with_round": sum(1 for p in merged if p.rounds),
            "rounds": len(rounds), "max_rounds": max((len(p.rounds) for p in merged), default=0),
            "rounds_per_pr": round(len(rounds) / len(merged), 2) if merged else 0.0,
            "kinds": {k: kinds.get(k, 0) for k in KINDS}, "files": {c: files.get(c, 0) for c in CLASSES}}


def _resolved_by(prs: list[PR]) -> dict[str, set[str]]:
    """``repo:path`` -> the PRs whose rounds resolved it."""
    out: dict[str, set[str]] = defaultdict(set)
    for p in prs:
        for r in p.rounds:
            for f in r.files:
                out[f"{p.repo}:{f}"].add(p.ref)
    return out


def hot_files(prs: list[PR]) -> list[dict]:
    by = _resolved_by(prs)
    rows = [{"file": f, "class": classify(f.split(":", 1)[1]), "prs": len(v)} for f, v in by.items()]
    return sorted(rows, key=lambda r: (-r["prs"], r["file"]))


def monoliths(prs: list[PR]) -> list[dict]:
    return [r for r in hot_files(prs) if r["class"] == "code" and r["prs"] >= MONOLITH_PRS]


def changelog_rounds(prs: list[PR]) -> int:
    return sum(1 for p in prs for r in p.rounds
               if any(PurePosixPath(f).name.lower().startswith("changelog") for f in r.files))


def _repo_of(ref: str) -> tuple[str, int] | None:
    """("<repo name>", N) from a PR ref as props.pr writes it: ``repo #N``, ``owner/repo #N`` or ``owner/repo#N``."""
    m = re.match(r"^\s*([\w./-]+?)\s*#(\d+)\s*$", ref)
    return (m.group(1).rsplit("/", 1)[-1].lower(), int(m.group(2))) if m else None


def _matches(entry: str, repo: str, path: str) -> bool:
    e = entry.replace("\\", "/").strip()
    head, sep, rest = e.partition(":")
    if sep and "/" not in head:
        return head.lower() == repo.lower() and rest == path
    return e == path or path.endswith("/" + e)


def surfaces(store: Path, prs: list[PR]) -> list[dict]:
    """Each item the PRs deliver (its props.pr names one, or one added its fragment), its predicted surface against
    the files its PRs touched."""
    st = resume.Store.load(store)
    ids = {n["id"] for n in st.of_type("WorkItem")}
    by_ref = {(p.repo.lower(), p.number): p for p in prs}
    delivered: dict[str, list[PR]] = defaultdict(list)
    for n in st.of_type("WorkItem"):
        for ref in str((n.get("props") or {}).get("pr") or "").split(","):
            key = _repo_of(ref)
            if key and key in by_ref and by_ref[key] not in delivered[n["id"]]:
                delivered[n["id"]].append(by_ref[key])
    for p in prs:
        for f in p.fragments:
            hit = closemerged.fragment_item(f, ids)
            if hit and p not in delivered[hit]:
                delivered[hit].append(p)
    code = collisions.coderefs(st)
    out = []
    for nid in sorted(delivered):
        strong, weak = collisions.weighted(st.nodes[nid], st, code=code)
        predicted = sorted(set(strong) | set(weak))
        touched = sorted({(p.repo, f) for p in delivered[nid] for f in p.files})
        work = [(r, f) for r, f in touched if classify(f) in ("registry", "doc", "code")]
        hits = [e for e in predicted if any(_matches(e, r, f) for r, f in touched)]
        found = [f"{r}:{f}" for r, f in work if any(_matches(e, r, f) for e in predicted)]
        out.append({"item": nid, "prs": [p.ref for p in delivered[nid]], "predicted": len(predicted),
                    "strong": len(strong), "touched": len(work), "hits": len(hits), "found": len(found),
                    "precision": round(len(hits) / len(predicted), 2) if predicted else None,
                    "recall": round(len(found) / len(work), 2) if work else None})
    return out


def surface_totals(rows: list[dict]) -> dict:
    measured = [r for r in rows if r["predicted"]]
    pred, hits = sum(r["predicted"] for r in measured), sum(r["hits"] for r in measured)
    work, found = sum(r["touched"] for r in measured), sum(r["found"] for r in measured)
    return {"items": len(rows), "measured": len(measured), "no_surface": len(rows) - len(measured),
            "precision": round(hits / pred, 2) if pred else None, "recall": round(found / work, 2) if work else None}


def stale_items(plan: waves.Plan, until: str, days: int = STALE_DAYS) -> dict[str, list[dict]]:
    """The startable items created more than ``days`` days before ``until``, by priority, the oldest first."""
    limit = date.fromisoformat(until) - timedelta(days=days)
    out: dict[str, list[dict]] = defaultdict(list)
    for nid, n in plan.nodes.items():
        if not plan.is_item(nid) or not plan.startable(nid):
            continue
        made = _day((n.get("props") or {}).get("created"))
        if not made or date.fromisoformat(made) >= limit:
            continue
        pri = str((n.get("props") or {}).get("priority") or "none")
        out[pri].append({"id": nid, "title": str(n.get("title") or ""),
                         "age": (date.fromisoformat(until) - date.fromisoformat(made)).days})
    return {k: sorted(v, key=lambda r: (-r["age"], r["id"])) for k, v in sorted(out.items())}


def decided_not_applied(root: Path | None, plan: waves.Plan, until: str, days: int = DECIDED_DAYS) -> list[dict]:
    """The DDRs answered more than ``days`` days before ``until`` whose linked items of this store are still todo
    (an item of another store is not counted)."""
    if not root or not (root / records.RECORDS_DIR / "ddr").is_dir():
        return []
    limit = (date.fromisoformat(until) - timedelta(days=days)).isoformat()
    out = []
    for _, d in decisions.load(root):
        answered = _day((d.get("answer") or {}).get("at"))
        if d.get("status") == "pending" or not answered or answered >= limit:
            continue
        todo = [str(i) for i in (d.get("links") or {}).get("items") or []
                if plan.is_item(str(i)) and plan.status(str(i)) == "todo"]
        if todo:
            out.append({"ddr": str(d.get("id")), "answered": answered, "items": todo})
    return sorted(out, key=lambda r: (r["answered"], r["ddr"]))


def _crossings(r: Retro) -> list[tuple[str, str]]:
    s, totals = r.summary, surface_totals(r.surfaces)
    out = []
    if s["rounds_per_pr"] > ROUNDS_PER_PR:
        out.append(("rounds-per-pr", f"{s['rounds_per_pr']:g}"))
    if s["rounds"] and s["kinds"]["source"] / s["rounds"] >= SOURCE_SHARE:
        out.append(("source-rounds", f"{s['kinds']['source']}/{s['rounds']}"))
    if changelog_rounds(r.prs):
        out.append(("changelog-rounds", str(changelog_rounds(r.prs))))
    if r.renumbers:
        out.append(("adr-renumbers", str(len(r.renumbers))))
    if monoliths(r.prs):
        out.append(("monolith", ", ".join(m["file"] for m in monoliths(r.prs))))
    if totals["measured"] >= MIN_ITEMS and totals["precision"] is not None and totals["precision"] < PRECISION:
        out.append(("surface-precision", f"{totals['precision']:.0%}"))
    if r.stale:
        out.append(("stale-startable", str(sum(len(v) for v in r.stale.values()))))
    if r.decided:
        out.append(("decided-not-applied", str(len(r.decided))))
    if r.placements:
        out.append(("stale-placement", str(_left_behind(r))))
    return out


def watching(store: Path) -> tuple[dict[str, list[str]], list[str]]:
    """(threshold key -> the lessons of the store that watch it (props.retro_check), archived ones left out; the
    ``<lesson>: <key>`` pairs whose key is no threshold of :data:`THRESHOLDS`)."""
    out: dict[str, list[str]] = defaultdict(list)
    unknown = []
    for n in resume.Store.load(store).of_type(lessons.LESSON):
        if n.get("status") == "archived":
            continue
        for key in str((n.get("props") or {}).get("retro_check") or "").split(","):
            if key.strip() in THRESHOLDS:
                out[key.strip()].append(n["id"])
            elif key.strip():
                unknown.append(f"{n['id']}: {key.strip()}")
    return out, unknown


def retro(store: Path, repos: list[tuple[str, Path]], ref: str, root: Path | None = None, since: str = "",
          until: str = "", today: str | None = None, seen: bool = False) -> Retro:
    """The retro of the wave ``ref`` (its id or release) over ``repos`` ((name, checkout)); ``seen`` marks the
    lessons of each threshold crossed seen again."""
    today = today or date.today().isoformat()
    if seen and (since or until):
        raise RetroError("--seen counts a lesson against the wave: not with --since or --until (a window of your "
                         "own is not the wave's)")
    plan = waves.load(store, root)
    wid = plan.resolve(ref)
    if not wid:
        raise RetroError(f"{ref}: no such wave")
    if plan.status(wid) == "dropped":
        raise RetroError(f"{wid} was dropped: nothing to measure")
    start, end, before = window(plan, wid, today, since, until)
    out = Retro(wid, plan.label(wid), start, end, plan.status(wid), before)
    for name, path in repos:
        try:
            prs, renumbers, rng = read_repo(path, name, start, end)
        except CloseError as exc:
            out.skipped[name] = str(exc)
            continue
        out.prs += prs
        out.renumbers += renumbers
        out.ranges[name] = rng
    if before and not since:
        try:
            b_start, b_end, _ = window(plan, before, today)
            prev = [p for name, path in repos if name not in out.skipped
                    for p in read_repo(path, name, b_start, b_end)[0]]
            out.before = {"wave": before, "since": b_start, "until": b_end, **summarize(prev)}
        except (RetroError, CloseError):
            out.before = None
    out.surfaces = surfaces(store, out.prs)
    out.stale = stale_items(plan, end)
    out.decided = decided_not_applied(root, plan, end)
    out.placements = [f.as_dict() for f in staleplacement.up_to(plan, staleplacement.findings(plan), wid)]
    watch, out.unknown = watching(store)
    st = resume.Store.load(store)
    done = {e["from"] for e in st.edges if e.get("to") == wid and e.get("type") == lessons.LEARNED}
    for key, value in _crossings(out):
        row = {"key": key, "value": value, "means": THRESHOLDS[key], "lessons": watch.get(key, []), "seen": [],
               "already": [lid for lid in watch.get(key, []) if lid in done]}
        if seen:
            for lid in row["lessons"]:
                if lid not in done:   # once per wave: a second run, or a second threshold, counts it no more
                    lessons.seen(store, lid, frm=[wid], today=today)
                    row["seen"].append(lid)
                    done.add(lid)
        out.crossed.append(row)
    return out


def _left_behind(r: Retro) -> int:
    """The items of the retro's stale placements (an item may hold several: each reached wave its props name)."""
    return len({p["item"] for p in r.placements})


def _placed(p: dict) -> str:
    """How a stale placement names its reached wave: « props.KEY names W » or « part_of W »."""
    return f"props.{p['key']} names {p['wave']}" if p["kind"] == staleplacement.PROP else f"part_of {p['wave']}"


def _pct(n: int, d: int) -> str:
    return f"{n} ({n / d:.0%})" if d else str(n)


def render(r: Retro, every: bool = False) -> list[str]:
    s = r.summary
    lines = [f"wave retro {r.wave} ({r.release}, {r.status}): {r.since}..{r.until} (until exclusive), "
             f"{s['prs']} merged PR(s) read"]
    lines += [f"  {repo}: {rng}" for repo, rng in r.ranges.items()]
    lines += [f"  {repo}: not read: {why}" for repo, why in r.skipped.items()]
    k = s["kinds"]
    lines.append(f"rounds: {s['rounds']} over {s['with_round']} PR(s) with a round ({s['rounds_per_pr']:g} per PR, "
                 f"at most {s['max_rounds']}); log/graph/generated only {_pct(k['source'], s['rounds'])}, "
                 f"doc/registry {_pct(k['doc'], s['rounds'])}, code {_pct(k['code'], s['rounds'])}, "
                 f"nothing {_pct(k['nothing'], s['rounds'])}" + (f"; {s['squash']} squash merge(s), rounds not known"
                                                                  if s["squash"] else ""))
    lines.append("  files resolved by class: " + ", ".join(f"{c} {n}" for c, n in s["files"].items()))
    if r.before:
        b = r.before
        lines.append(f"  the wave before ({b['wave']}, {b['since']}..{b['until']}): {b['rounds']} round(s) over "
                     f"{b['prs']} PR(s), {b['rounds_per_pr']:g} per PR; log/graph/generated only "
                     f"{_pct(b['kinds']['source'], b['rounds'])}, code {_pct(b['kinds']['code'], b['rounds'])}")
    hot = r.hot()
    if hot:
        lines.append("hot files (the PRs whose rounds resolved them):")
        lines += [f"  {h['prs']} {h['file']} ({h['class']})" for h in (hot if every else hot[:HOT_SHOWN])]
    for m in monoliths(r.prs):
        lines.append(f"monolith candidate: {m['file']}: resolved in the rounds of {m['prs']} PRs (split it, or "
                     f"converge its items into one lot)")
    lines.append(f"CHANGELOG rounds: {changelog_rounds(r.prs)}; ADR renumbers: {len(r.renumbers)}")
    lines += [f"  renumber: {x}" for x in r.renumbers]
    t = surface_totals(r.surfaces)

    def ratio(v):
        return "n/a" if v is None else f"{v:.0%}"
    lines.append(f"surfaces: {t['items']} item(s) delivered, {t['measured']} with a predicted surface "
                 f"({t['no_surface']} without); precision {ratio(t['precision'])}, recall {ratio(t['recall'])}")
    if every:
        lines += [f"  {x['item']}: {x['hits']}/{x['predicted']} predicted touched, {x['found']}/{x['touched']} "
                  f"touched predicted ({', '.join(x['prs'])})" for x in r.surfaces]
    n = sum(len(v) for v in r.stale.values())
    lines.append(f"stale startable items (over {STALE_DAYS} days): {n}"
                 + (" (" + ", ".join(f"{k} {len(v)}" for k, v in r.stale.items()) + ")" if n else ""))
    for pri, rows in r.stale.items():
        lines += [f"  {pri} {x['id']} ({x['age']} days) {x['title'][:80]}" for x in (rows if every else rows[:3])]
    lines.append(f"decided but not applied (DDRs answered over {DECIDED_DAYS} days ago, items still todo): "
                 f"{len(r.decided)}")
    lines += [f"  {d['ddr']} (answered {d['answered']}): {', '.join(d['items'])}"
              for d in (r.decided if every else r.decided[:HOT_SHOWN])]
    if len(r.decided) > HOT_SHOWN and not every:
        lines.append(f"  ... {len(r.decided) - HOT_SHOWN} more (--all)")
    lines.append("stale placements (open items left behind by a reached wave up to this one, as the graph reads "
                 f"now): {_left_behind(r)}")
    lines += [f"  {p['item']}: {_placed(p)}: {p['fix']}" for p in (r.placements if every else r.placements[:HOT_SHOWN])]
    if len(r.placements) > HOT_SHOWN and not every:
        lines.append(f"  ... {len(r.placements) - HOT_SHOWN} more (--all)")
    for c in r.crossed:
        if c["seen"] or c["already"]:
            tail = "seen again: " + ", ".join(c["seen"] + [f"{x} (already, from this wave)" for x in c["already"]
                                                          if x not in c["seen"]])
        elif c["lessons"]:
            tail = f"its lessons: {', '.join(c['lessons'])} (--seen marks them)"
        else:
            tail = f"no lesson watches it (a lesson's props.retro_check: {c['key']})"
        lines.append(f"threshold crossed: {c['key']} ({c['value']}): {c['means']}; {tail}")
    if not r.crossed:
        lines.append("no threshold crossed")
    lines += [f"unknown retro_check: {x} (no such threshold: {', '.join(THRESHOLDS)})" for x in r.unknown]
    return lines
