"""``brain collisions``: which startable items can start now without touching a file another live branch edits, and
which wait on whom, at zero token (wi-brain-collisions; the scale study's gap 20). The coordinator reads it before a
wave, and ``brain brief`` embeds an item's line.

**What the branches touch.** For each repo of the project (its ``repos:``, each git repository once, as brain tidy
reads them): every linked worktree and every local branch the default branch does not hold, with the files it changes
against the default branch (``git diff --name-only <default>...<branch>``: since their merge base), and for a
worktree its uncommitted changes too (``git status --porcelain``, untracked files included). A main checkout counts
when it is on another branch or has uncommitted changes. The session of a worktree is the desktop app's
(brain.tidy's reading of its leases and session files): live, archived, gone or unknown. A file the merge driver
resolves (``git check-attr merge`` says ``brain``: the views, the logs, the graph's YAML) is listed apart and never
counts as a collision: two branches meet there at no cost (wi-brain-generated-merge). In a repo whose git config
defines no such driver, git merges these files as text: they count as any other. A renamed file counts by both its
names, since a branch that edits it under the old one meets the rename.

**Stale branches.** A branch or worktree idle :data:`STALE_DAYS` days (no commit on its tip, no uncommitted file
written since) with no live session behind it is stale: it is hidden from the collisions, the overlaps and the items'
waits behind one count (``brain collisions --stale`` shows it again; ``brain tidy --app`` proposes the removals). A
live session keeps its branch shown however old it is.

**The projects the store hosts** (``backlog:`` in the registry, brain.hosted): their repos' branches are read too, since
they deliver this store's items. One meets an item by a CodeRef of its repo, or by its name; by a file the item only
names (``cli.py``), when the item is of that project's slice.

**What an item will touch** (its predicted surface), from the graph:

- the CodeRefs of the features it ``delivers`` (``implemented_by``), as ``code:<repo>:<path>``;
- its module (``props.module``, ``props.modules_secondary``): the CodeRefs of the features of that module
  (``props.module`` on a Feature);
- the file names its title and props name (``cli.py``, ``install.ps1``, ``adapters/claude/hooks/guard.sh``): a
  branch's file whose path ends with one of them;
- each function of :data:`SURFACE_HOOKS` (``(node, store) -> [(repo or '', path)]``): where wi-brain-touched-surface
  will plug the files that similar finished items touched.

:func:`weighted` reads the same surface weighted, strong or weak, for brain wave plan's lots (brain.lots).

An item whose id (without its ``wi-`` and project prefix) is in a branch's name is on that branch already. An item
with no surface at all is listed apart: it can start, unchecked.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from . import hosted, mergedriver, paths, projects, resume, tidy

FILE_NAME = re.compile(r"(?<![\w/.-])((?:\w[\w.-]*/)*\w[\w-]*\.(?:py|md|ps1|psm1|sh|ya?ml|json|jsonl|toml|txt|ts|js|cfg|ini))"
                       r"(?![\w-])")
MODULE_REF = re.compile(r"(?<![\w./-])(brain(?:\.[a-z_][a-z0-9_]*)+)(?![\w(-])")   # brain.lots: brain/lots.py
STRONG_PROPS = ("where", "size_reason", "files")   # the props that say what an item edits (brain.collisions.weighted)
NOT_MODULES = {"py", "md", "json", "jsonl", "yaml", "yml", "toml", "txt", "sh", "ps1", "exe", "cfg", "ini", "js", "ts"}
FEATURE_FILES = 6   # a delivered feature with more CodeRefs than this stands for its area, not the change: weak
GIT_TEMP = ".merge_file_"   # git's temporary files while a merge driver runs
STALE_DAYS = 7   # idle this long, with no live session: hidden behind brain collisions --stale's count
DIRTY_MTIMES = 200   # the uncommitted files whose time a worktree's last activity reads, at most
SURFACE_HOOKS: list[Callable[[dict, "resume.Store"], list[tuple[str, str]]]] = []


@dataclass
class Branch:
    project: str
    repo: str                  # the repo's name (its CodeRef token is ``folder``)
    folder: str
    branch: str                # '' for a detached worktree
    worktree: str = ""         # '' when not checked out
    session: str = ""
    state: str = ""            # the app's: live, archived, gone, unknown; '' without a worktree
    files: list[str] = field(default_factory=list)       # changed, repo-relative, the driver's excluded
    shared: list[str] = field(default_factory=list)      # changed, resolved by the merge driver
    uncommitted: int = 0
    active: float = 0.0        # its last activity (epoch seconds): its tip's commit, an uncommitted file written; 0
                               # when unknown
    stale: bool = False        # idle STALE_DAYS days with no live session (:func:`mark_stale`)

    @property
    def label(self) -> str:
        return self.branch or f"(detached) {Path(self.worktree).name}"


@dataclass
class Item:
    id: str
    title: str
    priority: str
    paths: list[tuple[str, str]] = field(default_factory=list)   # (repo token, path) from CodeRefs
    names: list[str] = field(default_factory=list)               # file names the item names
    on: list[str] = field(default_factory=list)                  # branches named after it
    waits: list[dict] = field(default_factory=list)              # {branch, repo, worktree, session, state, files}

    @property
    def known(self) -> bool:
        return bool(self.paths or self.names)


@dataclass
class Report:
    projects: list[str]
    generated: str
    branches: list[Branch] = field(default_factory=list)
    items: list[Item] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    stale: list[Branch] = field(default_factory=list)   # hidden: idle STALE_DAYS days, no live session

    def overlaps(self) -> dict[tuple[str, str], list[Branch]]:
        """(repo, file) -> the branches that change it, two or more."""
        by: dict[tuple[str, str], list[Branch]] = {}
        for b in self.branches:
            for f in b.files:
                by.setdefault((b.repo, f), []).append(b)
        return {k: v for k, v in sorted(by.items()) if len(v) > 1}

    def as_dict(self) -> dict:
        return {"projects": self.projects, "generated": self.generated, "errors": self.errors,
                "branches": [asdict(b) | {"label": b.label} for b in self.branches],
                "overlaps": [{"repo": r, "file": f, "branches": [b.label for b in bs]}
                             for (r, f), bs in self.overlaps().items()],
                "items": [asdict(i) | {"known": i.known} for i in self.items],
                "stale": [asdict(b) | {"label": b.label} for b in self.stale], "stale_days": STALE_DAYS}


# --- git --------------------------------------------------------------------------------------------------------

def _lines(repo, *args: str) -> list[str]:
    return [x for x in tidy._out(repo, *args).splitlines() if x.strip()]


def _changed(repo, base: str, tip: str) -> list[str]:
    """The files ``tip`` changes since its merge base with ``base``, a renamed one by both its names."""
    return [x for x in tidy._out(repo, "diff", "--name-only", "--no-renames", "-z", f"{base}...{tip}").split("\0") if x]


def _status_paths(worktree: str) -> list[str]:
    """The uncommitted files of a worktree, a renamed one by both its names."""
    rows = tidy._out(worktree, "status", "--porcelain", "--no-renames", "-z", "--untracked-files=all").split("\0")
    return [x[3:] for x in rows if len(x) > 3]


def _tip_time(repo, ref: str) -> float:
    """The commit time of ``ref``'s tip (epoch seconds), 0 when git cannot say."""
    try:
        return float(tidy._out(repo, "log", "-1", "--format=%ct", ref).strip() or 0)
    except ValueError:
        return 0.0


def _dirty_time(worktree: str, paths: list[str]) -> float:
    """The latest time an uncommitted file of ``worktree`` was written (the first :data:`DIRTY_MTIMES`), 0 if none."""
    out = 0.0
    for rel in paths[:DIRTY_MTIMES]:
        try:
            out = max(out, (Path(worktree) / rel).stat().st_mtime)
        except OSError:
            continue
    return out


def mark_stale(branches: list[Branch], now: float, days: int = STALE_DAYS) -> list[Branch]:
    """Mark and return the branches idle ``days`` days (their last activity known and older) with no live session."""
    out = []
    for b in branches:
        b.stale = b.state != "live" and 0 < b.active <= now - days * 86400
        if b.stale:
            out.append(b)
    return out


def _driver_paths(repo, paths: list[str]) -> set[str]:
    """The paths whose merge attribute is the brain driver's; none where the repo's git config defines no such driver
    (git then merges them as text, whatever the attribute says)."""
    if not paths or not tidy._out(repo, "config", "--get", f"merge.{mergedriver.NAME}.driver").strip():
        return set()
    try:
        r = subprocess.run(["git", "-C", str(repo), "check-attr", "-z", "--stdin", "merge"],
                           input="".join(f"{x}\0" for x in paths).encode("utf-8"), capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return set()
    said = r.stdout.decode("utf-8", "replace").split("\0")   # path, attribute, value
    return {path for path, value in zip(said[::3], said[2::3], strict=False) if value == mergedriver.NAME}


def branches_of(p: projects.Project, state: list | None = None) -> tuple[list[Branch], list[str]]:
    """The open branches and worktrees of ``p``'s repos, with the files each changes."""
    folders = {}
    try:
        folders = {r.name: r.folder for r in projects.repos_of(p)}
    except projects.RepoError:
        pass
    out: list[Branch] = []
    errors: list[str] = []
    state = [] if state is None else state
    for name, path, _prod in tidy._repos(p):
        default, refs = tidy.default_branch(path)
        if not refs:
            errors.append(f"{p.name}/{name}: no default branch (origin/HEAD, main or master)")
            continue
        base = refs[0]
        seen: set[str] = set()
        for wt in tidy.worktrees(path):
            if wt.prunable or not Path(wt.path).is_dir():
                continue
            dirty = _status_paths(wt.path)
            if wt.main and wt.branch == default and not dirty:
                continue
            committed = _changed(path, base, wt.head) if wt.head else []
            if not state:
                state.append(tidy.app_state())
            known, sid = tidy.session_state(wt.path, state[0])
            active = max(_tip_time(path, wt.head) if wt.head else 0.0, _dirty_time(wt.path, dirty))
            out.append(_branch(p.name, name, folders.get(name, Path(path).name), wt.branch, path, committed, dirty,
                               worktree=wt.path, session=sid, state=known, active=active))
            if wt.branch:
                seen.add(wt.branch)
        for b in _lines(path, "for-each-ref", f"--no-merged={base}", "--format=%(refname:short)", "refs/heads"):
            if b in seen or b == default:
                continue
            out.append(_branch(p.name, name, folders.get(name, Path(path).name), b, path,
                               _changed(path, base, b), [],
                               active=_tip_time(path, f"refs/heads/{b}")))
    return out, errors


def _branch(project: str, repo: str, folder: str, branch: str, path, committed: list[str], dirty: list[str],
            **kw) -> Branch:
    files = sorted(f for f in set(committed) | set(dirty) if not Path(f).name.startswith(GIT_TEMP))
    shared = _driver_paths(path, files)
    return Branch(project, repo, folder, branch, files=[f for f in files if f not in shared], shared=sorted(shared),
                  uncommitted=len(dirty), **kw)


# --- the items' surface ------------------------------------------------------------------------------------------

def _code(cid: str) -> tuple[str, str] | None:
    parts = cid.split(":", 2)
    if len(parts) != 3 or parts[0] != "code":
        return None
    return parts[1], parts[2].split("::", 1)[0]


def _texts(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [t for v in value.values() for t in _texts(v)]
    if isinstance(value, list):
        return [t for v in value for t in _texts(v)]
    return []


def surface(node: dict, st: resume.Store) -> tuple[list[tuple[str, str]], list[str]]:
    """(the (repo token, path) of its CodeRefs, the file names it names) of an item."""
    props = node.get("props") or {}
    feats = _delivered(node, st) | _of_modules(props, st)
    paths = {c for e in st.edges if e["from"] in feats and e.get("type") == "implemented_by"
             for c in [_code(e["to"])] if c}
    paths |= _hooked(node, st)
    names = {m.group(1) for t in [node.get("title") or "", *_texts(props)] for m in FILE_NAME.finditer(t)}
    return sorted(paths), sorted(names)


def weighted(node: dict, st: resume.Store, feature_files: int = FEATURE_FILES,
             code: dict[str, set[tuple[str, str]]] | None = None) -> tuple[list[str], list[str]]:
    """(strong, weak): an item's predicted surface weighted by how surely it says what the item will edit
    (wi-brain-wave-plan-surfaces; brain wave plan joins a lot on a strong entry only), each entry ``repo:path`` for a
    CodeRef, a name or path as written otherwise.

    - **Strong**: a file its title, its ``props.where``, ``props.size_reason`` or ``props.files`` name, or a module
      they name as ``brain.x.y`` (read as ``brain/x/y.py``); the CodeRefs of a feature it delivers that has
      ``feature_files`` CodeRefs or fewer; what :data:`SURFACE_HOOKS` add (the files similar finished items touched).
    - **Weak**: a file its other props name (its idea, its context, the spec it comes from), a spec document
      (``specs/`` in its path) wherever it is named, the CodeRefs of a broader feature, its module's features'.

    An entry both strong and weak is strong. ``code``: :func:`coderefs` of ``st``, read once for a whole wave."""
    props = node.get("props") or {}
    strong, weak = _feature_entries(node, st, coderefs(st) if code is None else code, feature_files)
    strong |= {f"{r}:{p}" if r else p for r, p in _hooked(node, st)}
    strong |= _named([str(node.get("title") or ""), *(t for k in STRONG_PROPS for t in _texts(props.get(k)))])
    weak |= _named([t for k, v in props.items() if k not in STRONG_PROPS for t in _texts(v)])
    specs = {e for e in strong if "specs/" in e.replace("\\", "/")}
    return sorted(strong - specs), sorted((weak | specs) - (strong - specs))


def _delivered(node: dict, st: resume.Store) -> set[str]:
    """The features an item delivers."""
    return {e["to"] for e in st.edges if e["from"] == node["id"] and e.get("type") == "delivers"
            and (st.nodes.get(e["to"]) or {}).get("type") == "Feature"}


def _of_modules(props: dict, st: resume.Store) -> set[str]:
    """The features of an item's modules (props.module, props.modules_secondary)."""
    modules = {str(m) for m in [props.get("module"), *(_texts(props.get("modules_secondary")))]
               if m and str(m).strip() and str(m).strip().lower() != "none"}
    if not modules:
        return set()
    return {n["id"] for n in st.of_type("Feature") if str((n.get("props") or {}).get("module") or "") in modules}


def _hooked(node: dict, st: resume.Store) -> set[tuple[str, str]]:
    """What :data:`SURFACE_HOOKS` add for an item; a hook that fails adds nothing."""
    out: set[tuple[str, str]] = set()
    for hook in SURFACE_HOOKS:
        try:
            out |= set(hook(node, st))
        except Exception:  # noqa: BLE001 - a predictor never breaks the report
            continue
    return out


def _feature_entries(node: dict, st: resume.Store, code: dict, feature_files: int) -> tuple[set[str], set[str]]:
    """(strong, weak) CodeRefs: a delivered feature's with ``feature_files`` of them or fewer strong, the others and
    the modules' features' weak."""
    delivered = _delivered(node, st)
    strong: set[str] = set()
    weak: set[str] = set()
    for f in delivered | _of_modules(node.get("props") or {}, st):
        refs = {f"{r}:{p}" for r, p in code.get(f, ())}
        (strong if f in delivered and len(refs) <= feature_files else weak).update(refs)
    return strong, weak


def _named(texts: list[str]) -> set[str]:
    """The file names the texts name, and the ``brain.x.y`` modules as ``brain/x/y.py``."""
    out: set[str] = set()
    for t in texts:
        out.update(m.group(1) for m in FILE_NAME.finditer(t))
        out.update(m.group(1).replace(".", "/") + ".py" for m in MODULE_REF.finditer(t)
                   if m.group(1).rsplit(".", 1)[1] not in NOT_MODULES)
    return out


def coderefs(st: resume.Store) -> dict[str, set[tuple[str, str]]]:
    """Feature -> its CodeRefs ((repo token, path))."""
    out: dict[str, set[tuple[str, str]]] = {}
    for e in st.edges:
        c = _code(str(e.get("to") or "")) if e.get("type") == "implemented_by" else None
        if c:
            out.setdefault(str(e["from"]), set()).add(c)
    return out


def _named_after(nid: str, project: str, branch: str) -> bool:
    """Whether the branch's last part is the item's id, without ``wi-`` (and its project), or starts with it then a
    dash (claude/tui-update-check-b89f23 for wi-brain-tui-update-check)."""
    tail = branch.rsplit("/", 1)[-1]
    short = nid.removeprefix("wi-")
    return any(c and (tail == c or tail.startswith(c + "-")) for c in {short, short.removeprefix(f"{project}-")})


def _touches(item: Item, b: Branch, named: bool = True) -> list[str]:
    """The files of ``b`` the item will touch; without ``named`` (a hosted project's branch, an item outside its slice),
    those a CodeRef of its repo says alone: a bare name is the host's own file."""
    hit = []
    for f in b.files:
        if any(repo in (("", b.folder, b.repo) if named else (b.folder, b.repo)) and f == path
               for repo, path in item.paths):
            hit.append(f)
        elif named and any(f == n or f.endswith("/" + n) for n in item.names):
            hit.append(f)
    return hit


def items_of(p: projects.Project, branches: list[Branch], frontier: bool = False,
             guests: dict[str, hosted.Scope] | None = None) -> list[Item]:
    """The startable items of ``p`` (todo, nothing they depend on open; P0/P1 unless ``frontier``), each with its
    surface and the branches it would meet: ``p``'s and those of the projects its stores host (``guests``, by name)."""
    guests = guests or {}
    out: list[Item] = []
    for store in p.stores or [p.root / "notes" / "graph"]:
        if not (store / "schema.yaml").is_file():
            continue
        st = resume.Store.load(store)
        todo = [n for n in st.of_type("WorkItem") if n.get("status") == "todo" and not st.blockers(n["id"])
                and (frontier or resume._priority(n) in resume.PRIORITIES)]
        for n in sorted(todo, key=resume._sort_key):
            paths, names = surface(n, st)
            it = Item(n["id"], str(n.get("title") or ""), resume._priority(n), paths, names)
            for b in branches:
                guest = guests.get(b.project)
                if b.project != p.name and (guest is None or projects._norm(guest.store) != projects._norm(store)):
                    continue
                if b.branch and any(_named_after(n["id"], name, b.branch) for name in {p.name, b.project}):
                    it.on.append(b.label)
                hit = _touches(it, b, guest is None or guest.keep(n))
                if hit:
                    it.waits.append({"branch": b.label, "repo": b.repo, "worktree": b.worktree, "session": b.session,
                                     "state": b.state, "files": hit})
            out.append(it)
    return out


def _guests_of(p: projects.Project) -> dict[str, tuple[projects.Project, hosted.Scope]]:
    """The projects ``p``'s stores host, by name (brain.hosted.guests); none for a project hosted itself."""
    if hosted.declared(p) is not None:
        return {}
    return {g.name: (g, sc) for store in projects.stores_of(p)
            for g, sc in hosted.guests(store, p.registry_dir or p.root)}


def report(projs: list[projects.Project], frontier: bool = False, stale: bool = False,
           now: float | None = None) -> Report:
    """The collisions of ``projs``, their items crossed with the branches of the projects they host too; the stale
    branches (:func:`mark_stale`) hidden behind ``Report.stale`` unless ``stale``."""
    at = datetime.now(timezone.utc) if now is None else datetime.fromtimestamp(now, timezone.utc)
    rep = Report([p.name for p in projs], at.strftime("%Y-%m-%d %H:%M UTC"))
    state: list = []
    read: dict[str, tuple[list[Branch], list[str]]] = {}
    asked = {p.name for p in projs}

    def told(p: projects.Project, bs: list[Branch], errs: list[str]) -> list[Branch]:
        """Report ``bs``; the ones shown."""
        idle = [b for b in bs if b.stale]
        if not stale:
            rep.stale += idle
            bs = [b for b in bs if not b.stale]
        rep.branches += bs
        rep.errors += errs
        return bs

    def branches(p: projects.Project) -> tuple[list[Branch], list[str]]:
        """``p``'s branches and what could not be read, read once, whether asked for itself or as a host's guest."""
        if p.name not in read:
            read[p.name] = branches_of(p, state) if p.root.is_dir() else ([], [f"{p.name}: {p.root} not found"])
            mark_stale(read[p.name][0], at.timestamp())
        return read[p.name]
    for p in projs:
        mine = told(p, *branches(p))
        if not p.root.is_dir():
            continue
        guests, met = _guests_of(p), list(mine)
        have = _places(p) if guests else {}
        for g, _ in guests.values():
            theirs, errs = branches(g)
            both = {name for place, name in _places(g).items() if place in have}   # a repo already read here
            have = {**_places(g), **have}
            theirs = [b for b in theirs if b.repo not in both]
            met += [b for b in theirs if stale or not b.stale] if g.name in asked else told(g, theirs, errs)
        rep.items += items_of(p, met, frontier, {name: sc for name, (_, sc) in guests.items()})
    return rep


def _places(p: projects.Project) -> dict[str, str]:
    """Each git repository of ``p`` by its main checkout -> its name."""
    return {projects._norm(paths.main_checkout(path) or path): name for name, path, _ in tidy._repos(p)}


def item_line(rep: Report, nid: str) -> list[str]:
    """What brain brief embeds for one item: its surface and whom it waits on."""
    it = next((i for i in rep.items if i.id == nid), None)
    if it is None:
        return [f"{nid} is not a startable item (not todo, or something it depends on is open): no collision read"]
    lines = [f"Predicted surface: {_surface_text(it)}"]
    if it.on:
        lines.append(f"Already on branch(es): {', '.join(it.on)}")
    for w in it.waits:
        lines.append(f"Waits on {w['branch']} ({_who(w)}): {', '.join(w['files'])}")
    if it.known and not it.waits and not it.on:
        lines.append("No live branch touches it: it can start now.")
    return lines


def _surface_text(it: Item) -> str:
    parts = [f"{r}:{p}" if r else p for r, p in it.paths] + it.names
    return ", ".join(parts) if parts else "unknown (no feature CodeRef, module or file named; wi-brain-touched-surface)"


def _who(w: dict) -> str:
    if w.get("session"):
        return f"session {w['session']}, {w['state']}"
    if w.get("worktree"):
        return f"worktree {w['worktree']}, no session known"
    return "a branch without a worktree"


def render(rep: Report) -> list[str]:
    lines = [f"# Collisions — {', '.join(rep.projects)} (zero token, {rep.generated})", ""]
    lines.append(f"## Open branches and worktrees ({len(rep.branches)}), against each repo's default branch")
    lines.append("The files the merge driver resolves (merge=brain: views, logs, graph YAML) are counted apart.")
    quiet = [b for b in rep.branches if not b.files and not b.shared and b.state != "live"]
    for b in rep.branches:
        if b in quiet:
            continue
        where = f"{b.repo} {b.label}"
        who = (f"worktree {b.worktree}, " if b.worktree else "no worktree, ") + (
            f"session {b.session} {b.state}" if b.session else (b.state or "no session") if b.worktree else "")
        extra = f", {b.uncommitted} uncommitted" if b.uncommitted else ""
        shared = f" (+{len(b.shared)} the driver merges)" if b.shared else ""
        files = ", ".join(b.files[:8]) + (f", ... {len(b.files) - 8} more" if len(b.files) > 8 else "")
        lines.append(f"- {where} [{who.rstrip(', ')}]: {len(b.files)} file(s){extra}{shared}"
                     + (f": {files}" if files else ""))
    if quiet:
        lines.append(f"- and {len(quiet)} that change nothing, no live session (brain tidy lists the stale ones): "
                     + ", ".join(b.label for b in quiet))
    if rep.stale:
        lines.append(f"- and {len(rep.stale)} stale, hidden (idle {STALE_DAYS} days, no live session; brain "
                     "collisions --stale shows them, brain tidy --app proposes their removal)")
    ov = rep.overlaps()
    lines += ["", f"## Files two branches change ({len(ov)})"]
    lines += [f"- {r} {f}: {', '.join(b.label for b in bs)}" for (r, f), bs in ov.items()] or ["- none"]
    now = [i for i in rep.items if i.known and not i.waits and not i.on]
    wait = [i for i in rep.items if i.waits or i.on]
    unknown = [i for i in rep.items if not i.known and not i.on]
    lines += ["", f"## Startable items ({len(rep.items)}): {len(now)} can start now, {len(wait)} wait, "
                  f"{len(unknown)} with no known surface"]
    lines.append(f"Can start now ({len(now)}):")
    lines += [f"- {i.id} [{i.priority or '-'}]: {_surface_text(i)}" for i in now] or ["- none"]
    lines.append(f"Wait ({len(wait)}):")
    for i in wait:
        why = [f"on {', '.join(i.on)}"] if i.on else []
        why += [f"{', '.join(w['files'])} with {w['branch']} ({_who(w)})" for w in i.waits]
        lines.append(f"- {i.id} [{i.priority or '-'}]: " + "; ".join(why))
    lines.append(f"No known surface ({len(unknown)}): they can start, unchecked")
    lines += [f"- {', '.join(i.id for i in unknown)}"] if unknown else ["- none"]
    if rep.errors:
        lines += ["", "## Not read"] + [f"- {e}" for e in rep.errors]
    return lines
