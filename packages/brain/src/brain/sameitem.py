"""One item, one open PR (wi-brain-no-double-work, the third layer; spec-brain-multi-seat § 3.2): ``gh pr create``
(the guard's check ``merges:same-item``, brain.guards) and ``brain merge-ready`` (its check ``same-item``,
brain.mergeready) refuse a PR when another open PR of the same repo names the same item. Zero token: git and gh.

**What names an item.** A changelog fragment the PR adds (``changes/<item>.md`` or ``packages/<name>/changes/...``,
brain.closemerged.is_fragment), the mapping brain.closemerged trusts when it closes a wave's items: its name, a
``wi-`` id, or that id with a fragment's suffix (``-upgrade``, ``-added``, ``-fixes``, ``-changes``, ``-<n>``: one
PR's second fragment). Neither the title nor the body counts: they mention the items around the work (« after
wi-x »), and a records PR, which adds no fragment, names none. With the project's graph at hand (``brain merge-ready``
reads it when it finds the project of the repo), a stem that is an item names that item only, else the item before
its suffix, as brain.closemerged.fragment_item maps it. Without it (the guard), a stem names itself, and the id before
a suffix only as a guess: two PRs clash on an exact name, or on one PR's exact name that is the other's guess
(``wi-a.md`` and ``wi-a-2.md``), never on two guesses (``wi-a-2.md`` and ``wi-a-3.md``: two items). A fragment named by
a slug (``tokenguard-gaps.md``), or no fragment, names no item: those PRs are not seen.

**Which PR is refused.** ``gh pr create`` (or ``gh pr new``, or gh api's POST on .../pulls) is refused when any open PR of the repo names an item its branch's
fragments name (the new PR would be the later one); ``brain merge-ready`` blocks a PR when an open PR with a lower
number (opened earlier) names one of its items, so of two PRs two machines opened at once the earlier merges and the
later waits for it (once it merges, the later's fragment collides with main's and ``fresh`` asks for the merge of
main: the recombination). A PR whose base is the other PR's branch (stacked on it: the same work continued) and a PR
of the same head branch are never counted.

**On or off.** With claims (config.json ``coordination.claims``, brain.claims.mode): no new key, and off by default
(unset, claims are on only from two seats declared on one machine). Off, nothing is read and nothing changes.

**When GitHub cannot be read** (gh missing, failing, slow past its bound, answering garbage, or a list cut at
:data:`LIMIT`): ``brain merge-ready`` blocks (fail closed, the reason said); the guard lets ``gh pr create`` through
(gh itself is the call: the gate still stands before the merge).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from . import closemerged

ITEM = re.compile(r"wi-[a-z0-9]+(?:-[a-z0-9]+)*")
LIMIT = 100       # open PRs read at most (gh pr list --limit): a list that long is not known whole
GH_TIMEOUT = 20.0
FIELDS = "number,title,url,headRefName,baseRefName,files"
ADDED = ("ADDED", "RENAMED", "COPIED")   # gh's changeType of a file the PR adds (git diff --no-renames: A)


class SameItemError(Exception):
    """The open PRs could not be read (gh missing, failing, slow, garbage, a list cut)."""


def on(cfg_data: dict | None) -> bool:
    """Whether the check runs: claims on (brain.claims.mode)."""
    from . import claims
    return claims.mode(cfg_data if isinstance(cfg_data, dict) else {})[0] == "on"


def names(path: str, ids: set[str] | None = None) -> list[tuple[str, bool]]:
    """The items a fragment at ``path`` names (lowercase), each with whether it is sure (False: a guess); none for a
    file that is no fragment or names no ``wi-`` id. ``ids``: the project's item ids, when known."""
    if not closemerged.is_fragment(path):
        return []
    stem = PurePosixPath(path).stem.lower()
    if not ITEM.fullmatch(stem):
        return []
    head, _, tail = stem.rpartition("-")
    suffixed = bool(head) and bool(ITEM.fullmatch(head)) and bool(closemerged.SUFFIX.match(tail))
    if ids is not None:
        return [(head if suffixed and stem not in ids and head in ids else stem, True)]
    return [(stem, True), *([(head, False)] if suffixed else [])]


def graph_ids(repo: Path) -> set[str] | None:
    """The ``wi-`` ids (an idea's left out: one that was an item keeps its id, and no PR builds it) of the graph of the project of the checkout ``repo`` (brain.standards.project_of_repo: the
    registered project at its root or the one that lists it), None when no project or graph is found or it cannot be
    read: the names stay guesses."""
    import yaml

    from . import graph, projects, standards
    try:
        p = standards.project_of_repo(Path(repo))
        stores = [s for s in projects.stores_of(p) if s.is_dir()] if p is not None else []
        ids = {i.lower() for s in stores for i, (_, n) in graph.node_index(s).items()
               if ITEM.fullmatch(str(i).lower()) and n.get("type") != "Idea"}
    except (OSError, ValueError, LookupError, yaml.YAMLError):
        return None
    return ids or None


def items(added: list[str], ids: set[str] | None = None) -> dict[str, tuple[str, bool]]:
    """{item: (the fragment that names it, sure)} of the files a PR adds; a name sure by one fragment is sure."""
    out: dict[str, tuple[str, bool]] = {}
    for f in sorted(added):
        for i, sure in names(f, ids):
            if i not in out or (sure and not out[i][1]):
                out[i] = (f, sure)
    return out


@dataclass
class OpenPR:
    number: int
    title: str = ""
    url: str = ""
    head: str = ""
    base: str = ""
    added: list[str] = field(default_factory=list)   # the files it adds (gh's changeType: ADDED)

    @property
    def items(self) -> dict[str, tuple[str, bool]]:
        return items(self.added)


def parse(text: str) -> list[OpenPR]:
    """The open PRs of ``gh pr list --json`` :data:`FIELDS`; SameItemError for anything else."""
    try:
        rows = json.loads(text)
    except ValueError:
        raise SameItemError(f"gh pr list: not JSON: {str(text).strip()[:120]}") from None
    if not isinstance(rows, list):
        raise SameItemError("gh pr list: not a list")
    return [_row(r) for r in rows]


def _row(r) -> OpenPR:
    """One row of gh pr list's JSON; SameItemError for one without a number or whose files are not a list."""
    if not isinstance(r, dict) or type(r.get("number")) is not int:
        raise SameItemError("gh pr list: a row without a number")
    files = r.get("files")
    if files is not None and not isinstance(files, list):
        raise SameItemError(f"gh pr list: #{r['number']}'s files are not a list")
    added = [str(f.get("path") or "") for f in files or []
             if isinstance(f, dict) and str(f.get("changeType") or "").upper() in ADDED]
    text = {k: str(r.get(k) or "") for k in ("title", "url", "headRefName", "baseRefName")}
    return OpenPR(r["number"], text["title"], text["url"], text["headRefName"], text["baseRefName"], added)


def gh_list(slug: str, cwd: Path | None = None, timeout: float = GH_TIMEOUT) -> list[OpenPR]:
    """The open PRs of ``slug`` (owner/name), gh run in ``cwd``; SameItemError when they cannot be read whole."""
    exe = shutil.which("gh")
    if not exe:
        raise SameItemError("gh is not on the PATH")
    try:
        r = subprocess.run([exe, "pr", "list", *(["--repo", slug] if slug else []), "--state", "open", "--json",
                            FIELDS, "--limit", str(LIMIT)], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", cwd=cwd, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise SameItemError(f"gh pr list did not answer in {timeout:.0f} s") from None
    except OSError as exc:
        raise SameItemError(f"gh pr list: {exc}") from None
    if r.returncode != 0:
        raise SameItemError(f"gh pr list: {(r.stderr or r.stdout).strip()[:200] or f'exit {r.returncode}'}")
    prs = parse(r.stdout)
    if len(prs) >= LIMIT:
        raise SameItemError(f"gh pr list: {LIMIT} open PRs or more, not read whole")
    return prs


def clashes(mine: dict[str, tuple[str, bool]], prs: list[OpenPR], *, number: int = 0, head: str = "",
            base: str = "", earlier_only: bool = False, ids: set[str] | None = None) -> list[tuple[OpenPR, str, str]]:
    """(the other open PR, the item, its fragment) for each open PR of ``prs`` that names an item of ``mine``, sure
    on one side at least: never the PR ``number`` itself, one of the same ``head`` branch, nor the one whose branch
    is ``base`` (this PR is stacked on it); ``earlier_only``: only PRs with a lower number than ``number``
    (merge-ready: the earlier one merges)."""
    out = []
    for pr in sorted(prs, key=lambda p: p.number):
        if pr.number == number or (head and pr.head == head) or (base and pr.head == base):
            continue
        if earlier_only and number and pr.number > number:
            continue
        theirs = items(pr.added, ids)
        hit = next((i for i in sorted(mine) if i in theirs and (mine[i][1] or theirs[i][1])), "")
        if hit:
            out.append((pr, hit, theirs[hit][0]))
    return out


def say(hits: list[tuple[OpenPR, str, str]], mine: dict[str, tuple[str, bool]]) -> str:
    """The reason both doors give."""
    parts = [f"#{pr.number} ({pr.url or pr.head}) names {item} too (its fragment {frag}, this one's "
             f"{mine[item][0]})" for pr, item, frag in hits[:3]]
    return ("; ".join(parts) + ": two PRs build the same item (wi-brain-no-double-work). Coordinate first: `brain "
            "claims` names who holds it; this one waits for the other to merge or close, or is stacked on its branch "
            "(--base <its branch>)")


def added_on(repo: Path, base_ref: str, head_ref: str, timeout: float = 10.0) -> list[str]:
    """The files the branch ``head_ref`` adds since its merge base with ``base_ref``; SameItemError when git cannot
    say."""
    def run(*args):
        try:
            r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=timeout,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise SameItemError(f"git {args[0]}: {exc}") from None
        if r.returncode != 0:
            raise SameItemError(f"git {args[0]}: {(r.stderr or r.stdout).strip()[:200]}")
        return r.stdout
    mb = run("merge-base", base_ref, head_ref).strip()
    return [f for f in run("diff", "--name-only", "--no-renames", "--diff-filter=A", "-z", mb, head_ref).split("\0")
            if f]
