"""Ageing in ``brain next``'s rank (wi-brain-next-ageing, LC-4 of spec-brain-lot-convergence), at zero token.

An open P2 or P3 item (its priority confirmed or proposed) climbs ``PER_WEEK`` of a priority band for each full week
of its age beyond ``GRACE_DAYS``, capped at ``CAP``: a P3 climbs at most one band, to its P2s, and a P2 at most to the
band of the P1s, where it still ranks after every P1 (never past a fresh P1). A P0 or a P1 is never aged (a P1 would
reach a P0's band, which is only inherited), nor an item with no priority. ``brain.ranking.Ranker.key`` applies it;
``brain next --explain`` says it under the item (``aged 30 d (created 2026-11-11): P3 -> band 2.5``).

**An item's age** runs from its birth day: its ``props.created`` (``brain item add`` stamps it), else the day of the
first commit that added its node to the store (``git log`` over the store's folder, one pass, cached under
``<BRAIN_HOME>/cache/ageing/`` for the repository's worktrees and extended from the head it read), else none: an
item whose birth cannot be read is not aged. A store git cannot read, a shallow clone (its oldest commit, a graft,
would show every node as added that day) or a ``git log`` that fails or outlasts ``LOG_TIMEOUT`` gives no birth from
git and caches nothing, said by :attr:`Ages.skipped` (``brain next --explain``: a line; ``--json``: ``ageing``, with
the settings and the count of the births read from git). Days are local calendar days: ``today`` is the machine's
date, a commit's day its author's (``%as``, in the author's offset), a day off at most around midnight.

Every number here is a written setting, like ``brain.ranking``'s (spec-brain-psychohistory 4.3).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from . import paths

GRACE_DAYS = 14         # no ageing before an item is this old
PER_WEEK = 0.25         # a band climbed per full week beyond GRACE_DAYS
CAP = 1.0               # at most one band
LEVELS = ("P2", "P3")   # the priorities that age (P0 and P1 never do)
FLOOR = 1               # an aged item's band never goes below P1's, where it ranks after every P1
CACHE = "ageing"        # <BRAIN_HOME>/cache/ageing/<store>.json
CACHE_V = 2             # 2: never written from a shallow clone (a v1 may hold a graft's days: read again)
GIT_TIMEOUT = 60        # a rev-parse, a cat-file
LOG_TIMEOUT = 300       # the first read of a store's whole history (10 to 60 s on 3 000 commits)
END = "\x1e"            # a commit's first line in the log: END + its author day
# a node added, `- id: x` or `- {id: x, ...}`, after a commit's `+` or a merge's combined columns (`++`, ` +`, `+ `)
ID_LINE = re.compile(r"""^[+ ]*\+[+ ]*-\s*\{?\s*id:\s*["']?([^\s,}"']+)""")


def bonus(born: date | None, today: date) -> float:
    """The bands an item born on ``born`` climbs on ``today``: ``PER_WEEK`` per full week beyond ``GRACE_DAYS``,
    ``CAP`` at most; 0 without a birth day or before the grace ends."""
    if born is None:
        return 0.0
    weeks = ((today - born).days - GRACE_DAYS) // 7
    return min(CAP, PER_WEEK * weeks) if weeks > 0 else 0.0


@dataclass(frozen=True)
class Ages:
    """The day the rank is taken on and each item's birth: {id: (day, source)}, source ``created`` or ``git``."""
    today: date
    born: dict = field(default_factory=dict)
    skipped: str = ""   # why git gave no birth day (outside git, a shallow clone, git failing), "" when it was read

    def of(self, nid: str, props: dict) -> tuple[date | None, str]:
        """An item's birth day and its source: its ``props.created``, else git's first commit, else (None, "")."""
        day = _day(props.get("created"))
        if day:
            return day, "created"
        return self.born.get(nid, (None, ""))

    def as_dict(self) -> dict:
        return {"today": self.today.isoformat(), "grace_days": GRACE_DAYS, "per_week": PER_WEEK, "cap": CAP,
                "levels": list(LEVELS), "from_git": sum(1 for _, s in self.born.values() if s == "git"),
                "skipped": self.skipped}


def today() -> date:
    """The day brain next ranks on (a seam the tests pin)."""
    return date.today()


def read(store: Path, nodes: dict, on: date | None = None) -> Ages:
    """The ages of ``store``'s open work items: git's first commit for those without a ``props.created`` (none read
    when every one has it)."""
    wanted = {nid for nid, n in nodes.items() if n.get("type") == "WorkItem"
              and n.get("status") in ("todo", "doing", "blocked") and not _day(_props(n).get("created"))}
    born, skipped = {}, ""
    if wanted:
        seen, skipped = first_seen(store)
        born = {nid: (d, "git") for nid in wanted if (d := _day(seen.get(nid)))}
    return Ages(on or today(), born, skipped)


def first_seen(store: Path) -> tuple[dict[str, str], str]:
    """({node id: the author day of the first commit that added it under ``store``}, why nothing was read or "").

    One cache per repository and store folder, shared by the repository's worktrees (keyed by git's common dir): it
    holds the days seen up to the last head read, and a later read takes only the commits that head lacks
    (``old..new``, a branch apart included), the earlier day kept for a node seen twice. A first commit's day is a fact
    of the history, the same from any head that holds it. A merge counts by its combined diff (``--cc``): a node a
    conflict's resolution wrote is born there."""
    found = _checkout(store)
    if isinstance(found, str):
        return {}, found
    top, head, rel, where = found
    f = paths.brain_home() / "cache" / CACHE / f"{hashlib.sha1(where.encode()).hexdigest()[:16]}.json"
    doc = _read_cache(f, where)
    if doc and doc["head"] == head:
        return dict(doc["seen"]), ""
    known = bool(doc) and _git(store, "cat-file", "-e", f"{doc['head']}^{{commit}}") is not None
    seen: dict[str, str] = dict(doc["seen"]) if known else {}   # its head gone (a rewrite, a gc): read it all
    log, why = _run(Path(top), "log", "--reverse", "--no-renames", "--no-color", "-U0", "-p", "--cc",
                    f"--format={END}%as", f"{doc['head']}..{head}" if known else head, "--", rel or ".",
                    timeout=LOG_TIMEOUT)
    if log is None:
        return seen, f"git log on the store's history {why}"   # the cache's days kept, nothing new cached
    _born_in(log, seen)
    _write_cache(f, {"v": CACHE_V, "store": where, "head": head, "seen": seen})
    return seen, ""


def _checkout(store: Path) -> tuple[str, str, str, str] | str:
    """(the checkout's folder, its head, the store's folder in it, the cache's key: git's common dir and that folder),
    or why git cannot say. One ``git rev-parse`` asks the four (a git run is ~0.1 s on Windows): it fails when one of
    them does, as the git that knows ``--path-format`` knows ``--is-shallow-repository``."""
    out = _git(store, "rev-parse", "--show-toplevel", "HEAD", "--path-format=absolute", "--git-common-dir",
               "--is-shallow-repository")
    lines = out.split("\n") if out is not None else []
    if len(lines) < 4:
        return "the store is not in a git checkout git can read"
    top, head, common, shallow = lines[:4]
    if shallow.strip() == "true":
        return "the store's checkout is a shallow clone (its oldest commit is a graft): no first commit to date by"
    try:
        rel = Path(store).resolve().relative_to(Path(top.strip()).resolve()).as_posix()
    except ValueError:
        return "the store lies outside its git checkout's folder"
    return top.strip(), head.strip(), rel, f"{Path(common.strip()).resolve()}::{rel}"


def _born_in(log: str, seen: dict[str, str]) -> None:
    """Each node id an added line of ``log`` names, with its commit's day (the earlier one kept)."""
    day = ""
    for line in log.split("\n"):   # not splitlines(): it splits on END (\x1e) too
        if line.startswith(END):
            day = line[1:].strip()
        elif day and (m := ID_LINE.match(line)):
            nid = m.group(1)
            seen[nid] = min(seen.get(nid, day), day)


def _write_cache(f: Path, doc: dict) -> None:
    """Written whole and swapped in (two sessions writing at once leave one whole file); a cache that cannot be
    written is read again next time, the ages staying right."""
    tmp = f.with_name(f"{f.name}.{os.getpid()}.tmp")
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(doc), encoding="utf-8")
        os.replace(tmp, f)
    except OSError:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)


def _read_cache(f: Path, where: str) -> dict | None:
    """The cache of ``where`` (its key), None when missing, unreadable, of another version or another key, or of a
    wrong shape (a head that is not a sha, a day that is not a date): it is then read again from git."""
    try:
        doc = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not (isinstance(doc, dict) and doc.get("v") == CACHE_V and doc.get("store") == where):
        return None
    head, seen = doc.get("head"), doc.get("seen")
    ok = isinstance(head, str) and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", head) is not None \
        and isinstance(seen, dict) and all(isinstance(k, str) and isinstance(v, str) and _day(v) is not None
                                           for k, v in seen.items())
    return doc if ok else None


def _git(cwd: Path, *args: str) -> str | None:
    """git's output, None when it fails (not a checkout, no git, a timeout, a non-zero exit)."""
    return _run(cwd, *args)[0]


def _run(cwd: Path, *args: str, timeout: int = GIT_TIMEOUT) -> tuple[str | None, str]:
    """(git's output, "") or (None, how it failed)."""
    try:
        r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)
    except OSError as exc:
        return None, f"could not run ({exc.strerror or exc})"
    except subprocess.TimeoutExpired:
        return None, f"timed out after {timeout} s"
    return (r.stdout, "") if r.returncode == 0 else (None, f"failed (exit {r.returncode})")


def _day(raw) -> date | None:
    try:
        return date.fromisoformat(str(raw)[:10]) if raw else None
    except ValueError:
        return None


def _props(node: dict) -> dict:
    p = node.get("props")
    return p if isinstance(p, dict) else {}
