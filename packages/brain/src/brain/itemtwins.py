"""What already says it (wi-brain-report-followups): the nodes a new item could double, and how close each one is, at
zero token. ``brain leftovers file`` (brain.followups) reads it before it writes anything.

**What is read** (:func:`load`): every node of the store the item would go to, as the checkout has it; the nodes
origin's default branch holds and this checkout lacks (origin is asked first, :data:`FETCH_S` seconds at most); the
nodes a branch not merged here adds in files of their own (a records branch whose pull request is still open), local or
as last fetched; the ids of the registry's other stores (never their titles). Not seen: a branch nobody pushed from
another machine, what another worktree has not committed, a stash, an alias given on a branch, and in a store that keeps
its items in one file, any branch but origin's default one (the plan says so).

**The measure.** An id is taken when a node answers to it (its id or an alias, case and separators folded). Two items
are said to be twins when their ids are a letter or an order apart (:func:`close_id`), or when their titles share
enough words (:meth:`Index.near`: Dice's index, each word weighed by how rare it is among the items, at :data:`CLOSE`
or more). Measured on 24 items a real triage had folded into another: no measure of words separates twins from
neighbours (the bar stops one new item in eight and 6 of the 24), but the item it was folded into is among the
:data:`SHOWN` closest 16 times out of 24. So the bar makes a point wait, and the closest are always shown:
the reader judges. Two texts in two languages share no word: their ids and the names of code are all there is.
"""

from __future__ import annotations

import collections
import difflib
import math
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from . import graph, lint

CLOSE = 0.40    # Dice's index of two items' weighed words from which one waits for a choice
SHOWN = 3       # the closest items shown beside a point, whatever their score
FETCH_S = 10    # the seconds origin gets to answer
SAME_ID = 0.93  # difflib's ratio of two ids from which one is the other misspelt
CLOSED = ("done", "dropped")


@dataclass(frozen=True)
class Item:
    id: str
    type: str = ""
    status: str = ""
    title: str = ""
    where: str = ""       # '' : this checkout; else the branch or the store that holds it
    pending: bool = False   # on a branch that is not merged: it may never be
    props: frozenset | None = None   # its props' keys, None when they were not read

    def shown(self) -> str:
        there = f", on {self.where}{' (not merged here)' if self.pending else ''}" if self.where else ""
        return f"{self.id} [{self.status or self.type or '?'}]{there}" + (f": {self.title}" if self.title else "")


@dataclass(frozen=True)
class Twin:
    item: Item
    score: float
    why: str = ""   # '' : among the closest only, no reason to wait


def plain(text: str) -> str:
    """``text`` in lower case, its accents dropped, each separator of an id or a file name a space."""
    flat = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return re.sub(r"[-_./'’]", " ", flat.lower())


def words(text: str) -> frozenset:
    return lint.words(plain(text))


def close_id(a: str, b: str) -> bool:
    """Whether two ids are one misspelt: the same words in another order, or a letter or two apart (never a number
    apart: ``wi-x-2`` and ``wi-x-3`` are two items)."""
    if a == b or abs(len(a) - len(b)) > 4 or re.findall(r"\d+", a) != re.findall(r"\d+", b):
        return False
    return sorted(a.split("-")) == sorted(b.split("-")) or difflib.SequenceMatcher(None, a, b).ratio() >= SAME_ID


@dataclass
class Index:
    """The nodes a new item is compared with; :meth:`near` reads its WorkItems, :meth:`get` every node."""
    items: list[Item]
    aliases: dict[str, str] = field(default_factory=dict)   # an alias -> its node's id
    notes: list[str] = field(default_factory=list)          # what could not be read, said with the plan

    def __post_init__(self):
        from research_graph.aliases import fold
        self._fold = fold
        self._by: dict[str, Item] = {}
        for item in self.items:   # the first one wins: load() gives this checkout's first
            self._by.setdefault(fold(item.id), item)
        for alias, nid in self.aliases.items():
            if fold(nid) in self._by:
                self._by.setdefault(fold(alias), self._by[fold(nid)])
        self._work = {i.id: i for i in reversed(self.items) if i.type == "WorkItem"}
        self._words = {nid: words(i.title) for nid, i in self._work.items()}
        self._holders: dict[str, list[str]] = collections.defaultdict(list)
        for nid, ws in self._words.items():
            for w in ws:
                self._holders[w].append(nid)
        self._mass = {nid: sum(map(self._weight, ws)) for nid, ws in self._words.items()}

    def get(self, nid: str) -> Item | None:
        return self._by.get(self._fold(nid))

    def _weight(self, word: str) -> float:
        return math.log((len(self._work) + 1.5) / (len(self._holders.get(word, ())) + 0.5))

    def score(self, a: frozenset, b: frozenset) -> float:
        """Dice's index of two sets of words, each weighed by its rarity: 1 for the same words."""
        mass = sum(map(self._weight, a)) + sum(map(self._weight, b))
        return round(2 * sum(map(self._weight, a & b)) / mass, 3) if mass else 0.0

    def near(self, title: str, nid: str) -> list[Twin]:
        """The items a new one named ``nid`` and titled ``title`` could double: each with a reason to wait, then the
        closest ones, :data:`SHOWN` at least when as many share a word."""
        mine, shared = words(title), collections.Counter()
        for w in mine:
            for other in self._holders.get(w, ()):
                shared[other] += self._weight(w)
        mass = sum(map(self._weight, mine))
        close = {o for o in self._work if close_id(nid, o)}
        rows = []
        for other in (shared.keys() | close) - {nid}:
            score = round(2 * shared[other] / ((mass + self._mass[other]) or 1), 3)   # :meth:`score`, its sums kept
            why = "an id all but the same" if other in close else "says nearly the same" if score >= CLOSE else ""
            rows.append(Twin(self._work[other], score, why))
        rows.sort(key=lambda t: (not t.why, -t.score, t.item.id))
        return [t for i, t in enumerate(rows) if t.why or i < SHOWN]


def _item(node: dict, where: str = "", pending: bool = False) -> Item:
    props = node.get("props")
    return Item(str(node["id"]), str(node.get("type") or ""), str(node.get("status") or ""),
                str(node.get("title") or ""), where, pending, frozenset(props if isinstance(props, dict) else ()))


def load(store: Path, root: Path | None) -> Index:
    """Everything a new item of ``store`` is compared with (module docstring), this checkout's nodes first."""
    from research_graph import aliases

    from . import crossstore
    index = graph.node_index(store)
    items = [_item(n) for _, n in index.values()]
    names = {a: nid for nid, (_, n) in index.items() for a in aliases.of(n.get("props"))}
    there, notes = _unmerged(store, set(index))
    if not graph.owns_files(index) and not notes:
        notes = ["this store keeps its items in one file: those a branch not merged yet adds are not compared"]
    foreign = [Item(nid, where=label) for nid, label in sorted(crossstore.registry_ids(root, store).items())
               if nid not in index]
    return Index([*items, *there, *foreign], names, notes)


# --- the branches ------------------------------------------------------------------------------------------------

def _top(store: Path) -> Path | None:
    from .inventory import AuditError, git
    try:
        return Path(git(store, "rev-parse", "--show-toplevel").strip()).resolve()
    except AuditError:
        return None


def main_checkout(store: Path) -> bool:
    """Whether ``store`` is in its repo's main checkout, not a linked worktree; False outside git."""
    from .inventory import AuditError, git
    try:
        own, common = git(store, "rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir").splitlines()
    except (AuditError, ValueError):
        return False
    return own == common


def _blobs(top: Path, names: list[str]) -> dict[str, bytes]:
    """The content of each ``<rev>:<path>`` that exists, by one ``git cat-file --batch``."""
    from .inventory import AuditError, _run_git
    if not names:
        return {}
    code, out, err = _run_git(top, ["cat-file", "--batch"], ("\n".join(names) + "\n").encode())
    if code:
        raise AuditError(f"git cat-file: {err.decode('utf-8', 'replace').strip()[:200]}")
    got, pos = {}, 0
    for name in names:
        end = out.index(b"\n", pos)
        head = out[pos:end].split()
        pos = end + 1
        if len(head) == 3 and head[1] == b"blob":   # else « <name> missing »: the branch took it away since
            got[name] = out[pos:pos + int(head[2])]
            pos += int(head[2]) + 1
    return got


def _nodes(blob: bytes, path: str) -> list[dict]:
    """The nodes of a node file's bytes; one that does not parse gives its name alone (never dropped unsaid)."""
    try:
        data = graph.load_yaml(blob.decode("utf-8"))
    except (UnicodeDecodeError, *graph.unreadable()):
        return [{"id": Path(path).stem, "type": "WorkItem", "title": "(its file cannot be read)"}]
    return [n for n in data if isinstance(n, dict) and n.get("id")] if isinstance(data, list) else []


def _fetch(top: Path) -> str:
    """origin's branches, asked once; why they were not ('' when they were, or with no origin)."""
    from . import ship
    from .inventory import git
    if "origin" not in git(top, "remote").split():
        return ""
    got = ship.run(["git", "-C", str(top), "fetch", "--quiet", "origin"], top, FETCH_S)
    return "" if got.ok else " ".join(got.why().split())[:120]


def _base(top: Path) -> str:
    """origin's default branch as fetched, '' when there is none."""
    from . import mergecheck
    return next((b for b in (mergecheck.default_base(top), "origin/master") if mergecheck._rev(top, b)), "")


def _on_base(top: Path, base: str, place: str) -> list[tuple[str, str, str]]:
    """(ref, commit, path) of each node file origin's default branch holds otherwise than HEAD."""
    from .inventory import git
    files = git(top, "diff", "--name-only", "--no-renames", "--diff-filter=AM", "-z", "HEAD", base, "--", place)
    return [(f"refs/remotes/{base}", "", f) for f in files.split("\0") if _curated(f)]


def _curated(path: str) -> bool:
    return path.endswith(".yaml") and "/_generated" not in path


def _on_branches(top: Path, base: str, place: str) -> list[tuple[str, str, str]]:
    """(ref, commit, path) of each node file a commit of a branch adds that neither HEAD nor ``base`` holds. A later
    commit that takes it away may be another branch's: the item is read at the commit then."""
    from .inventory import git
    log = git(top, "log", "--branches", "--remotes", "--not", "HEAD", *([base] if base else []), "--diff-filter=A",
              "--no-renames", "--name-only", "-z", "--format=%x01%H %S%x01", "--", place)
    out, commit, ref = [], "", ""
    for i, part in enumerate(log.split("\x01")):
        if i % 2:
            commit, _, ref = part.partition(" ")
            continue
        out += [(ref, commit, f) for f in part.replace("\n", "\0").split("\0") if _curated(f)]
    return out


def _unmerged(store: Path, known: set[str]) -> tuple[list[Item], list[str]]:
    """(the nodes other branches hold and this checkout does not, origin's default branch first; what to say)."""
    from .inventory import AuditError
    top = _top(store)
    if top is None or not store.resolve().is_relative_to(top):
        return [], ["not in a git repo: no other branch was read"]
    place = f"{store.resolve().relative_to(top).as_posix()}/nodes"
    notes = []
    try:
        why = _fetch(top)
        if why:
            notes.append(f"origin did not answer ({why}): its branches are read as last fetched")
        base = _base(top)
        rows = [*(_on_base(top, base, place) if base else []), *_on_branches(top, base, place)]
        names = dict.fromkeys(f"{rev}:{f}" for ref, commit, f in rows for rev in (ref, commit) if rev)
        blobs = _blobs(top, list(names))
    except (AuditError, OSError, ValueError) as exc:
        return [], [*notes, f"the other branches could not be read ({str(exc)[:160]}): their items are not compared"]
    out, seen = [], set(known)
    for ref, commit, path in rows:
        blob = blobs.get(f"{ref}:{path}", blobs.get(f"{commit}:{path}"))
        where = ref.removeprefix("refs/heads/").removeprefix("refs/remotes/")
        for node in _nodes(blob, path) if blob is not None else []:
            if str(node["id"]) not in seen:
                seen.add(str(node["id"]))
                out.append(_item(node, where, bool(commit)))
    return out, notes
