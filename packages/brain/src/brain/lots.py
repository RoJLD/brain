"""``brain wave plan``: a wave's lots at zero token (wi-brain-wave-lot-planner; the owner's idea of 2026-11-10, lots
that never touch the same file, computed instead of composed by hand: les-brain-lots-composed-by-hand).

**The surface.** Each open item of the wave (brain.waves: part_of it or carried to it) gets its predicted surface from
brain.collisions, weighted (:func:`brain.collisions.weighted`, wi-brain-wave-plan-surfaces): **strong** what says what
it edits (a file or a ``brain.x`` module its title, ``where``, ``size_reason`` or ``files`` name; the CodeRefs of a
narrow feature it delivers; what :data:`brain.collisions.SURFACE_HOOKS` add, where wi-brain-touched-surface will plug
the files similar finished items touched), **weak** what only stands near it (a file its other props name, a spec
document, a broad feature's or its module's CodeRefs). Two entries meet on a file when one's path is the other's, or
ends with ``/`` and the other's name (``cli.py`` meets ``packages/brain/src/brain/cli.py``).

**Hot files.** Some files nearly every PR touches and only adds to: the READMEs, CHANGELOGs, ``formats.md``,
``FEATURES.md``, ``config.schema.json`` (an optional key) and the changelog fragments of ``changes/`` (:data:`HOT`;
``--hot NAME`` adds more), and the files the repos' history shows so (:func:`history_hot`: touched by
:data:`HISTORY_SHARE` of the last :data:`HISTORY_PRS` first-parent commits or more, at least :data:`HISTORY_MIN`,
mostly by additions: the registries every command adds a line to). They never put two items in one lot; the plan lists
who shares them in the lots' order, to add and never rewrite, and to merge origin/main before the push.

**The lots** (convergence: wi-brain-wave-plan-convergence, spec-brain-lot-convergence §3, the owner's LC-3). Items
that meet on a **code** file that is not hot, a strong entry on one side at least, go into one lot (transitively: a
lot is a connected group), one session and one PR, run in the order of their ``depends_on`` edges, then priority; a
strong entry that is no code (:func:`is_code`, brain.waveretro.classify: a log, graph YAML, a generated file, a
registry, a doc) counts with the hot files and joins nothing; two weak entries that meet are listed as possible
conflicts and join nothing. A lot over the **convergence ceiling** (config.json ``wave_plan.max_items``, default
:data:`MAX_ITEMS`, and ``wave_plan.max_points``, default :data:`MAX_POINTS`, in size points :data:`POINTS`: two L
items never converge), or whose longest ``depends_on`` chain is over :data:`CHAIN_CAP`, is split: the links through
its most shared file are cut first (as edge betweenness would), until it fits or nothing links it; each cut file
becomes a merge-order note. A lot's points give its brief's budget (:func:`budget_of`: 400k up to 2, 600k up to 4).
A code file :data:`MONOLITH` items or more collide on is a **monolith candidate** (:func:`monoliths_of`): the plan
proposes a split item, the module cut along its features. An item with no strong entry gets the code files its
module's last :data:`MODULE_PRS` merged PRs touched as weak entries (:func:`module_history`, the surface by module
history, read from the project's repos). **Carry-with** (LC-4, :func:`carry_with`): a startable item of size S older
than :data:`CARRY_DAYS` days, outside the wave, whose strong code entries lie inside a lot's files is carried with
that lot, within the ceiling. A broad item (a surface over :data:`BROAD_FILES` files, or a repo's standing debt item:
``props.audit_repo`` or ``props.standing``) joins no lot: a lot of its own, in the last round when nothing waits on
it. An item with no known surface is a lot of its own, said unchecked. A lot that holds a prerequisite of another
comes in an earlier round; lots that depend on each other both ways are merged. Within a round, the lots that unblock
the most items come first.

**The size** (wi-brain-wave-plan-app-caps; spec-brain-parallel-lots G8, the owner's PL-3). A round holds at most the
lots that may run at once: the smaller of the desktop app's working sessions (config.json ``usage.guard.app_working``,
5: the engine cannot read the app's limits) and the sessions cap in force (brain.governor's, the project's own if
lower), minus the master's session; the lots the machine's test-worker pool holds at once (``usage.guard.test_workers``,
brain.testpool, over :data:`LOT_WORKERS` workers a lot, ``--workers N``; ``--at-once N`` the PRs verified at once
instead, :data:`AT_ONCE` without a pool); the sessions one owner message starts
(``usage.guard.app_starts_per_message``, 10). The plan names the cap that binds, and each lot that waits and why: the
lots holding its prerequisites, the cap of a round, or, in the first round, what lets fewer start now (the guards
below, the test workers free now). The plan also says what the guards would answer now: the
memory guard's two measures (brain.governor) and the last quota forecast's advice (brain.quota's ``quota.json``,
read through its reader: this module never opens the quota readings itself). While config.json
``usage.guard.wave_quota`` is set (wi-brain-wave-quota-gate; RETRO-5), a round holds at most its ``max_streams`` lots,
and the plan says how many streams fit now (brain.wavegate.room): this session's live streams under
``max_streams``, and the first round's lots, each at the sum of its items' recorded estimates (props.cost_estimate;
none recorded: the median session's), that keep the week's forecast at its reset under ``ask_over_pct``. It prints
and refuses nothing; ``brain next`` shows the current wave's plan in short.

**The quick-win slot.** The plan's head says the wave's quick-win slot (brain.waves.quickwin_slot,
wi-brain-wave-quickwin-slot): about a fifth of its places kept for items of size S with a high value, what fills it
and, while a place is free, the startable quick wins outside the wave that would. Beside it, **the starvation slot**
(:func:`starvation_slot`, wi-brain-starvation-slot, LC-4): config.json ``wave_plan.starvation_share`` of its places
(default :data:`STARVATION_SHARE`, 0 none) kept for the oldest startable items (over :data:`CARRY_DAYS` days), what
fills it and the candidates outside the wave that would.
"""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

from . import closemerged, collisions, config, governor, planclaims, quota, resume, wavegate, waveretro, waves

HOT = ("README.md", "CHANGELOG.md", "FEATURES.md", "formats.md", "config.schema.json", "changes/")
HISTORY_PRS = 100     # the last first-parent commits of each repo's default branch read for hot files
HISTORY_SHARE = 0.10  # a file touched by this share of them or more ...
HISTORY_MIN = 5       # ... and by this many at least ...
ADDITIVE = 0.5        # ... with this many lines deleted at most per line added: hot by history
MAX_ITEMS = 3         # config.json wave_plan.max_items: the convergence ceiling, items a lot (LC-3)
MAX_POINTS = 4        # config.json wave_plan.max_points: the ceiling in size points a lot (:data:`POINTS`)
POINTS = {"S": 1, "M": 2, "L": 4, "XL": 8}   # the roadmap's size points; an unsized item counts as M
BUDGETS = ((2, "400k"), (4, "600k"), (8, "800k"))   # a lot's context budget by its points; above, 1M
STARVATION_SHARE = 0.1   # config.json wave_plan.starvation_share: the share of a wave's places for the oldest items
CARRY_DAYS = waveretro.STALE_DAYS   # an S item older than this is carried with a lot whose surface holds its own
MODULE_PRS = 5        # the last merged PRs of an item's module whose files fill a surface no strong entry gives
MONOLITH = waveretro.MONOLITH_PRS   # a code file this many of the wave's items collide on: a monolith candidate
LOT_CAP = 8           # brain wave propose's joins: the most items one session runs in turn (lots that share no file)
CHAIN_CAP = 3         # a lot whose longest depends_on chain is over this many items is split
BROAD_FILES = 30      # an item with more strong entries than this is broad: a lot of its own, last
AT_ONCE = 3   # the PRs one machine verifies at once when there is no test-worker pool (usage.guard.test_workers 0)
LOT_WORKERS = 4   # the test workers one lot's suite uses (-n 4: spec-brain-parallel-lots), over the machine's pool
PRIORITY = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}


@dataclass
class Unit:
    id: str
    title: str
    status: str
    priority: str
    files: list[str] = field(default_factory=list)      # the predicted surface: paths and names, not hot
    hot: list[str] = field(default_factory=list)        # the hot files it touches
    after: list[str] = field(default_factory=list)      # its open prerequisites in the wave
    outside: list[str] = field(default_factory=list)    # its open prerequisites outside the wave
    claimed: list[str] = field(default_factory=list)    # its open prerequisites another worker holds (in no lot)
    usd: float | None = None                             # its recorded estimate (props.cost_estimate's usd=)
    merged: list[str] = field(default_factory=list)      # its merged PRs, when --include-merged keeps it
    strong: list[str] = field(default_factory=list)      # the entries of ``files`` that say what it edits
    broad: bool = False                                  # a lot of its own, last (BROAD_FILES, a standing debt item)
    size: str = ""                                       # props.size ('' unsized: counts as M)
    created: str = ""                                    # props.created's day, '' when none
    module: str = ""                                     # props.module
    history: list[str] = field(default_factory=list)     # the files its module's last merged PRs touched (weak)

    @property
    def known(self) -> bool:
        return bool(self.files or self.hot)

    @property
    def points(self) -> int:
        return points_of(self.size)


def points_of(size: str) -> int:
    """An item's size points (:data:`POINTS`): S 1, M 2, L 4, XL 8; unsized or off the scale, M's."""
    return POINTS.get(str(size or "").upper(), POINTS["M"])


def budget_of(points: int) -> str:
    """The context budget a lot of ``points`` size points starts under (:data:`BUDGETS`): 400k up to 2, 600k up to
    4, 800k up to 8, else 1M."""
    return next((b for top, b in BUDGETS if points <= top), "1M")


@dataclass(frozen=True)
class Ceiling:
    """The convergence ceiling (LC-3): a lot holds at most ``items`` items and ``points`` size points."""
    items: int = MAX_ITEMS
    points: int = MAX_POINTS

    def fits(self, n: int, pts: int) -> bool:
        return n <= self.items and pts <= self.points


@dataclass(frozen=True)
class Params:
    """config.json ``wave_plan`` read (:func:`params`): the ceiling, the starvation slot's share, and what was set
    wrong (each such value left at its default; brain config --check refuses it)."""
    ceiling: Ceiling = Ceiling()
    starvation: float = STARVATION_SHARE
    errors: tuple[str, ...] = ()


def params(data: dict | None) -> Params:
    """config.json's ``wave_plan`` (``data``: the whole config's data) over the defaults: ``max_items`` and
    ``max_points`` whole numbers of 1 or more, ``starvation_share`` a number from 0 to 0.5 (0: no slot)."""
    raw = (data or {}).get("wave_plan") if isinstance(data, dict) else None
    raw = raw if isinstance(raw, dict) else {}
    errors = []

    def whole(key: str, default: int) -> int:
        v = raw.get(key, default)
        if type(v) is int and v >= 1:
            return v
        errors.append(f"wave_plan.{key} {v!r}: a whole number of 1 or more (default {default})")
        return default

    items, pts = whole("max_items", MAX_ITEMS), whole("max_points", MAX_POINTS)
    share = raw.get("starvation_share", STARVATION_SHARE)
    if type(share) not in (int, float) or not 0 <= share <= 0.5:
        errors.append(f"wave_plan.starvation_share {share!r}: a number from 0 to 0.5 (default {STARVATION_SHARE})")
        share = STARVATION_SHARE
    return Params(Ceiling(items, pts), float(share), tuple(errors))


def params_of(root: Path | None) -> Params:
    """:func:`params` of the config.json that ``root`` resolves (brain.config.load); a config that does not load:
    the defaults."""
    try:
        return params(config.load(root).data)
    except Exception:   # noqa: BLE001 - a config that does not load leaves the defaults; the plan still prints
        return Params()


@dataclass
class Lot:
    n: int
    items: list[str]
    files: list[str]
    hot: list[str]
    unblocks: int
    checked: bool
    round: int = 0
    broad: bool = False
    waits: str = ""    # why it does not start with the first lots: its prerequisites' lots, or the cap that binds
    points: int = 0    # its items' size points, the carried ones included (:data:`POINTS`)
    budget: str = ""   # the context budget its brief starts under, from its points (:func:`budget_of`)
    carried: list[str] = field(default_factory=list)   # stale S items carried with it (:func:`carry_with`, LC-4)

    def weigh(self, units: dict[str, "Unit"], extra: int = 0) -> None:
        """Its points (its items' and ``extra`` more: the carried ones') and its budget."""
        self.points = sum(units[i].points for i in self.items) + extra
        self.budget = budget_of(self.points)


@dataclass
class WavePlan:
    wave: str
    wid: str
    units: dict[str, Unit]
    lots: list[Lot]
    rounds: list[list[int]]
    conflicts: list[dict]
    hot: dict[str, list[str]]
    caps: dict
    slot: dict = field(default_factory=dict)   # the wave's quick-win slot (brain.waves.quickwin_slot)
    merged: dict = field(default_factory=dict)  # merged but not closed (:func:`merged_of`)
    possible: list[dict] = field(default_factory=list)   # weak-weak meetings: listed, never a lot
    cuts: list[dict] = field(default_factory=list)       # the files a split cut: merge-order notes
    history: dict = field(default_factory=dict)          # hot by history (:func:`history_hot`)
    claims: dict = field(default_factory=dict)           # the claims read (brain.planclaims.View.as_dict)
    claim_lines: list[str] = field(default_factory=list)  # what the plan says of them (none when claims are off)
    params: Params = field(default_factory=Params)       # config.json wave_plan read (the ceiling, the slot's share)
    starvation: dict = field(default_factory=dict)       # the wave's starvation slot (:func:`starvation_slot`)
    carried: dict = field(default_factory=dict)          # item carried with a lot -> {lot, age, move} (:func:`carry_with`)
    monoliths: list[dict] = field(default_factory=list)  # code files 4+ items collide on (:func:`monoliths_of`)
    modules: dict = field(default_factory=dict)          # the modules' merged PRs read (:func:`module_history`)

    def as_dict(self) -> dict:
        return {"wave": self.wave, "id": self.wid, "caps": self.caps, "slot": self.slot, "merged": self.merged,
                "ceiling": {"items": self.params.ceiling.items, "points": self.params.ceiling.points},
                "starvation": self.starvation, "carried": self.carried, "monoliths": self.monoliths,
                "module_history": self.modules,
                "config_errors": list(self.params.errors),
                "claims": self.claims,
                "rounds": [[asdict(self.lots[n - 1]) for n in r] for r in self.rounds],
                "conflicts": self.conflicts, "possible": self.possible, "cuts": self.cuts,
                "history": self.history, "hot": self.hot,
                "unknown": sorted(u.id for u in self.units.values() if not u.known),
                "outside": {u.id: u.outside for u in self.units.values() if u.outside},
                "claimed_after": {u.id: u.claimed for u in self.units.values() if u.claimed}}


def history_hot(repos: list[tuple[str, Path]], n: int = HISTORY_PRS) -> dict:
    """The files hot by history: in each repo, the last ``n`` first-parent commits of its default branch as last fetched
    (one ``git log --numstat``), each file touched by :data:`HISTORY_SHARE` of them or more (:data:`HISTORY_MIN` at
    least) with :data:`ADDITIVE` lines deleted at most per line added. {"files": {path: {repo, share, prs, added,
    deleted}}, "read": {repo: commits read}, "skipped": {repo: why}}; a repo git cannot read is skipped."""
    out: dict = {"files": {}, "read": {}, "skipped": {}}
    for name, path in repos:
        try:
            end = closemerged._default_end(path)
            log = closemerged._git(path, "log", "--first-parent", "--diff-merges=first-parent", "--no-renames",
                                   "--numstat", f"-n{int(n)}", "--format=%x1e", end)   # %x1e: closemerged.END
        except closemerged.CloseError as exc:
            out["skipped"][name] = str(exc)
            continue
        commits = [c for c in log.split(closemerged.END)[1:]]
        touched: dict[str, list[int]] = {}
        for c in commits:
            for line in c.splitlines():
                parts = line.split("\t")
                if len(parts) != 3:
                    continue
                t = touched.setdefault(parts[2], [0, 0, 0])
                t[0] += 1
                if parts[0].isdigit() and parts[1].isdigit():
                    t[1] += int(parts[0])
                    t[2] += int(parts[1])
        out["read"][name] = len(commits)
        for f, (prs, added, deleted) in sorted(touched.items()):
            if commits and prs >= HISTORY_MIN and prs / len(commits) >= HISTORY_SHARE and deleted <= ADDITIVE * added:
                out["files"].setdefault(f, {"repo": name, "share": round(prs / len(commits), 2), "prs": prs,
                                            "added": added, "deleted": deleted})
    return out


def module_history(repos: list[tuple[str, Path]], nodes: dict[str, dict], n: int = HISTORY_PRS,
                   per: int = MODULE_PRS) -> dict:
    """The files each module's last merged PRs touched (spec-brain-lot-convergence §3, the surface by module
    history): in each repo, the last ``n`` first-parent commits of its default branch as last fetched (one ``git log
    --name-only``, a merge's files against its first parent: what its PR brought), each merged PR mapped to the items
    it delivers as brain wave close-merged maps them (its changelog fragments, an item id in its title:
    brain.closemerged.items_of), each item to its ``props.module``; a module keeps its ``per`` most recent PRs that
    touched a code file (:func:`is_code`: a records or docs PR tells nothing of a surface), over every repo, and their
    code files. {"modules": {module: {"files": [path], "prs": [ref]}}, "read": {repo: commits}, "skipped": {repo:
    why}}; a repo git cannot read is skipped."""
    module = {nid: str((node.get("props") or {}).get("module") or "") for nid, node in nodes.items()
              if node.get("type") == "WorkItem"}
    ids = set(module)
    out: dict = {"modules": {}, "read": {}, "skipped": {}}
    found: list[tuple[str, str, list[str], set[str]]] = []   # (merged at, PR ref, files, modules)
    for name, path in repos:
        try:
            end = closemerged._default_end(path)
            log = closemerged._git(path, "log", "--first-parent", "--diff-merges=first-parent", "--no-renames",
                                   "--name-only", f"-n{int(n)}",
                                   f"--format={closemerged.END}%cI{closemerged.SEP}%B{closemerged.SEP}", end)
        except closemerged.CloseError as exc:
            out["skipped"][name] = str(exc)
            continue
        records = [r for r in log.split(closemerged.END)[1:] if r.count(closemerged.SEP) >= 2]
        out["read"][name] = len(records)
        for record in records:
            when, body, names = record.split(closemerged.SEP, 2)
            pr = closemerged._pr_of(body)
            if pr is None:
                continue
            files = [f.strip() for f in names.splitlines() if f.strip()]
            mp = closemerged.MergedPR(name, pr[0], pr[1], "", when[:10],
                                      [f for f in files if closemerged.is_fragment(f)])
            mods = {module[i] for i in closemerged.items_of(mp, ids)[0] if module.get(i)}
            code = [f for f in files if is_code(f)]
            if mods and code:   # a PR that touched no code file (records, docs) tells nothing of a surface
                found.append((when.strip(), mp.ref, code, mods))
    for _, ref, files, mods in sorted(found, key=lambda x: _instant(x[0]), reverse=True):
        for m in sorted(mods):
            row = out["modules"].setdefault(m, {"files": set(), "prs": []})
            if len(row["prs"]) < per:
                row["prs"].append(ref)
                row["files"] |= set(files)
    out["modules"] = {m: {"files": sorted(r["files"]), "prs": r["prs"]} for m, r in sorted(out["modules"].items())}
    return out


def _instant(text: str) -> datetime:
    """A commit's ISO time, comparable across offsets; one git wrote otherwise sorts first."""
    try:
        t = datetime.fromisoformat(text)
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def is_code(entry: str) -> bool:
    """Whether a surface entry is a code file, the only kind two items converge on (LC-3): not a log, graph YAML, a
    generated file, a registry or a doc (brain.waveretro.classify, the retro's classes)."""
    return waveretro.classify(_split(entry)[1]) == "code"


def _hot_by(entry: str, extra: tuple[str, ...], history: tuple[str, ...]) -> bool:
    """Hot: :func:`is_hot` with ``extra``, or one file with a path hot by history (a name meets the path it ends)."""
    return is_hot(entry, extra) or any(meet(entry, h) for h in history)


def is_hot(path: str, extra: tuple[str, ...] = ()) -> bool:
    """Whether ``path`` is a hot file: its name is one of :data:`HOT` (or ``extra``), or it lies in a folder that one
    ending in ``/`` names (``changes/``). A CodeRef's ``repo:`` before the path is left aside."""
    p = "/" + _split(path)[1].replace("\\", "/").lstrip("/")
    for h in (*HOT, *extra):
        if h.endswith("/") and f"/{h}" in p:
            return True
        if not h.endswith("/") and (p.endswith("/" + h) or p == "/" + h):
            return True
    return False


def _split(entry: str) -> tuple[str, str]:
    """(repo, path) of a surface entry: ``repo:path`` for a CodeRef's, a bare name or path otherwise ('' repo)."""
    repo, sep, path = entry.partition(":")
    return (repo, path) if sep else ("", entry)


def meet(a: str, b: str) -> bool:
    """Whether two surface entries are one file: equal, or one a path that ends with ``/`` and the other; two
    CodeRefs of different repos never meet."""
    (ra, pa), (rb, pb) = _split(a), _split(b)
    if ra and rb and ra != rb:
        return False
    return pa == pb or pa.endswith("/" + pb) or pb.endswith("/" + pa)


def shared(a: Unit, b: Unit) -> list[str]:
    """The files two items both touch, hot ones aside, a strong entry on one side at least: the reason they share a
    lot; the longer spelling of each."""
    sa, sb = set(a.strong), set(b.strong)
    return sorted({max(x, y, key=len) for x in a.files for y in b.files if meet(x, y) and (x in sa or y in sb)})


def possible(a: Unit, b: Unit) -> list[str]:
    """The files two items meet on through weak entries alone: a possible conflict, listed, never a lot."""
    sa, sb = set(a.strong), set(b.strong)
    return sorted({max(x, y, key=len) for x in a.files if x not in sa for y in b.files if y not in sb
                   and meet(x, y)} - set(shared(a, b)))


def _rank(u: Unit) -> tuple:
    return PRIORITY.get(u.priority, 9), u.id


def _unit(plan: waves.Plan, st: resume.Store, nid: str, extra_hot: tuple[str, ...], history: tuple[str, ...] = (),
          code: dict | None = None, modules: dict | None = None) -> Unit:
    """One item with its weighted surface (a CodeRef as ``repo:path``, a name as it is), split into files (its strong
    ones said) and hot files, every strong entry that is no code (:func:`is_code`) counted with the hot ones (a weak
    one stays: it only ever meets another weak one, a possible conflict); broad when it is over :data:`BROAD_FILES` files or a standing debt item. With no strong entry, the code files its module's last
    merged PRs touched (``modules``: :func:`module_history`'s) join its files as weak entries (``history``)."""
    node = st.nodes.get(nid) or plan.nodes.get(nid) or {"id": nid}
    strong, weak = collisions.weighted(node, st, code=code)
    entries = sorted(set(strong) | set(weak))
    hot = [e for e in entries if _hot_by(e, extra_hot, history) or (e in set(strong) and not is_code(e))]
    props = node.get("props") or {}
    priority = str(props.get("priority") or "")
    files = [e for e in entries if e not in hot]
    sure = [e for e in files if e in set(strong)]
    mod = str(props.get("module") or "")
    added: list[str] = []
    if not sure and mod and modules:
        added = [f for f in (modules.get(mod) or {}).get("files") or []
                 if is_code(f) and not _hot_by(f, extra_hot, history) and not any(meet(f, e) for e in entries)]
    return Unit(nid, str(node.get("title") or ""), plan.status(nid), priority, sorted(files + added), hot,
                usd=wavegate.estimate_usd(str(props.get("cost_estimate") or "")),
                strong=sure, broad=standing(props) or len(sure) > BROAD_FILES, size=str(props.get("size") or ""),
                created=waveretro._day(props.get("created")), module=mod, history=added)


standing = closemerged.standing   # a repo's standing debt item: one test, the lots' and the merged overlay's


def units_of(plan: waves.Plan, st: resume.Store, wid: str, extra_hot: tuple[str, ...] = (),
             history: tuple[str, ...] = (), modules: dict | None = None) -> dict[str, Unit]:
    """The wave's open items, each with its surface split into files and hot files (``history``: the paths hot by
    history; ``modules``: the files each module's last merged PRs touched, :func:`module_history`'s ``modules``), and
    its open prerequisites; an item another worker holds (brain.planclaims) is in no lot: it counts as an open
    prerequisite outside the lots."""
    code = collisions.coderefs(st)
    out = {i: _unit(plan, st, i, extra_hot, history, code, modules) for i in plan.items_of(wid)
           if plan.status(i) in waves.OPEN and not plan.held(i)}
    for i, u in out.items():
        u.claimed = sorted(d for d in plan.blockers(i) if plan.held(d))
        u.outside = sorted(d for d in plan.blockers(i) if d not in out and d not in u.claimed)
        u.after = sorted(_inside(plan, i, set(out)))
    return out


def _inside(plan: waves.Plan, nid: str, wave: set[str]) -> set[str]:
    """The wave's open items ``nid`` waits on: its open prerequisites in the wave, and those it reaches through open
    items outside the wave (A after B outside, B after C inside: A comes after C)."""
    found, seen, stack = set(), {nid}, list(plan.blockers(nid))
    while stack:
        d = stack.pop()
        if d in seen:
            continue
        seen.add(d)
        if d in wave:
            found.add(d)
        else:
            stack += plan.blockers(d)
    return found


class _Union:
    def __init__(self, ids):
        self.up = {i: i for i in ids}

    def find(self, i: str) -> str:
        while self.up[i] != i:
            self.up[i] = self.up[self.up[i]]
            i = self.up[i]
        return i

    def join(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.up[max(ra, rb)] = min(ra, rb)

    def groups(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for i in self.up:
            out.setdefault(self.find(i), []).append(i)
        return out


def _cycles(groups: dict[str, list[str]], units: dict[str, Unit]) -> list[tuple[str, str]]:
    """The pairs of groups to merge: those that depend on each other, directly or through others (each strongly
    connected set of the groups' dependency graph, by Tarjan's algorithm)."""
    of = {i: g for g, ids in groups.items() for i in ids}
    edges = {g: sorted({of[d] for i in ids for d in units[i].after} - {g}) for g, ids in groups.items()}
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on: set[str] = set()
    merges: list[tuple[str, str]] = []

    def visit(g: str) -> None:   # the wave's lots are few: recursion depth is no concern
        index[g] = low[g] = len(index)
        stack.append(g)
        on.add(g)
        for h in edges[g]:
            if h not in index:
                visit(h)
                low[g] = min(low[g], low[h])
            elif h in on:
                low[g] = min(low[g], index[h])
        if low[g] == index[g]:
            comp = []
            while True:
                h = stack.pop()
                on.discard(h)
                comp.append(h)
                if h == g:
                    break
            merges.extend((comp[0], h) for h in comp[1:])

    for g in sorted(edges):
        if g not in index:
            visit(g)
    return merges


def _order(ids: list[str], units: dict[str, Unit]) -> list[str]:
    """A lot's items in the order its depends_on edges ask, then by priority; a cycle by priority alone."""
    left, done, out = set(ids), set(), []
    while left:
        ready = sorted((i for i in left if not (set(units[i].after) & left)), key=lambda i: _rank(units[i]))
        pick = ready[0] if ready else min(left, key=lambda i: _rank(units[i]))
        out.append(pick)
        left.discard(pick)
        done.add(pick)
    return out


@dataclass
class Cut:
    """The lot cutter's answer: the lots (unnumbered rounds), the predicted conflicts left (each pair of items that
    share a file not hot, a strong entry on one side), the possible ones (weak entries alone), the files a split cut."""
    lots: list[Lot]
    conflicts: list[dict]
    possible: list[dict]
    cuts: list[dict]
    monoliths: list[dict] = field(default_factory=list)


def lots_of(units: dict[str, Unit], ceiling: Ceiling = Ceiling()) -> tuple[list[Lot], list[dict]]:
    """The lots (unnumbered rounds) and the predicted conflicts (:func:`cut`'s, under ``ceiling``)."""
    c = cut(units, ceiling)
    return c.lots, c.conflicts


def chain(ids, units: dict[str, Unit]) -> int:
    """The longest depends_on chain among ``ids``, in items (a cycle counted once through)."""
    ids = set(ids)
    memo: dict[str, int] = {}

    def depth(i: str, seen: frozenset) -> int:
        if i in memo:
            return memo[i]
        d = 1 + max((depth(j, seen | {i}) for j in units[i].after if j in ids and j not in seen), default=0)
        memo[i] = d
        return d
    return max((depth(i, frozenset()) for i in ids), default=0)


def _components(ids: list[str], links: dict[tuple[str, str], list[str]]) -> list[list[str]]:
    u = _Union(sorted(ids))
    for a, b in links:
        u.join(a, b)
    return [sorted(g) for g in u.groups().values()]


def _split_lot(ids: list[str], links: dict[tuple[str, str], list[str]], units: dict[str, Unit],
               cuts: list[dict], ceiling: Ceiling = Ceiling()) -> list[list[str]]:
    """``ids`` (one component) in components that fit the convergence ``ceiling`` (its items and size points, LC-3)
    and :data:`CHAIN_CAP`: while one does not, the links through its most shared file are cut (the file noted in
    ``cuts`` with the items that touch it). Two L items never fit 4 points: they never converge."""
    out, todo = [], [ids]
    while todo:
        comp = todo.pop()
        inner = _inner(links, comp)
        if not inner or (ceiling.fits(len(comp), sum(units[i].points for i in comp))
                         and chain(comp, units) <= CHAIN_CAP):
            out.append(comp)
            continue
        top = _most_shared(inner)
        cuts.append({"file": top, "items": sorted({i for k, v in inner.items() if top in v for i in k})})
        for k in inner:
            links[k] = [f for f in links[k] if f != top]
        todo += _components(comp, _inner(links, comp))
    return out


def _inner(links: dict[tuple[str, str], list[str]], comp: list[str]) -> dict[tuple[str, str], list[str]]:
    """The links left between two items of ``comp``."""
    ids = set(comp)
    return {k: v for k, v in links.items() if v and k[0] in ids and k[1] in ids}


def _most_shared(inner: dict[tuple[str, str], list[str]]) -> str:
    """The file the most links go through (then the first by name): the one a split cuts first."""
    count: dict[str, int] = {}
    for files in inner.values():
        for f in files:
            count[f] = count.get(f, 0) + 1
    return min(count, key=lambda f: (-count[f], f))


def cut(units: dict[str, Unit], ceiling: Ceiling = Ceiling()) -> Cut:
    """The lots: the items linked by a shared code file (:func:`shared`) in connected groups, a broad item alone,
    each group over the convergence ``ceiling`` or :data:`CHAIN_CAP` split (:func:`_split_lot`), the groups that
    depend on each other both ways merged; and the monolith candidates (:func:`monoliths_of`)."""
    ids = sorted(units)
    links, maybe = _pairs(units)
    mono = monoliths_of(links)
    cuts: list[dict] = []
    groups = [g for comp in _components(ids, links) for g in _split_lot(comp, links, units, cuts, ceiling)]
    u = _Union(ids)
    for g in groups:
        for i in g[1:]:
            u.join(g[0], i)
    for a, b in _cycles(u.groups(), units):
        u.join(a, b)
    lots = [_lot(ids_, units) for ids_ in u.groups().values()]
    conflicts = [{"items": list(k), "files": v} for k, v in sorted(links.items()) if v]
    return Cut(lots, conflicts, maybe, cuts, mono)


def monoliths_of(links: dict[tuple[str, str], list[str]], least: int = MONOLITH) -> list[dict]:
    """The monolith candidates (spec-brain-lot-convergence §3): each code file ``least`` items of the wave or more
    collide on (the retro's 4 PRs, brain.waveretro.MONOLITH_PRS), more than a lot holds; its cure is a split of the
    module along its features, not a giant lot. [{file, items}], the most items first."""
    by: dict[str, set[str]] = {}
    for pair, files in links.items():
        for f in files:
            by.setdefault(f, set()).update(pair)
    rows = [{"file": f, "items": sorted(v)} for f, v in by.items() if len(v) >= least]
    return sorted(rows, key=lambda r: (-len(r["items"]), r["file"]))


def split_command(project: str, path: str) -> str:
    """The brain item add that proposes a monolith candidate's split item."""
    name = Path(_split(path)[1]).name
    stem = re.sub(r"[^a-z0-9]+", "-", Path(name).stem.lower()).strip("-") or "module"
    nid = f"wi-{project}-split-{stem}" if project else f"wi-split-{stem}"
    return (f'brain item add {nid} --title "Split {name} along its features" --size M '
            '--size-reason "a monolith candidate of brain wave plan"')


def _pairs(units: dict[str, Unit]) -> tuple[dict[tuple[str, str], list[str]], list[dict]]:
    """(the links: each pair of items a shared file joins, the possible conflicts: the pairs weak entries alone meet,
    and the pairs with a broad item, which joins nothing)."""
    ids = sorted(units)
    links: dict[tuple[str, str], list[str]] = {}
    maybe = []
    for k, a in enumerate(ids):
        for b in ids[k + 1:]:
            files, weak = shared(units[a], units[b]), possible(units[a], units[b])
            if units[a].broad or units[b].broad:
                if files or weak:
                    maybe.append({"items": [a, b], "files": sorted(set(files + weak)), "broad": True})
                continue
            if files:
                links[(a, b)] = files
            if weak:
                maybe.append({"items": [a, b], "files": weak})
    return links, maybe


def _lot(ids: list[str], units: dict[str, Unit]) -> Lot:
    """A lot of ``ids`` (unnumbered): its items in their order, its files, its hot files, what it unblocks."""
    order = _order(ids, units)
    unblocks = sum(1 for o in units.values() if o.id not in ids and set(o.after) & set(ids))
    lot = Lot(0, order, sorted({f for i in order for f in units[i].files}),
              sorted({f for i in order for f in units[i].hot}), unblocks, all(units[i].known for i in order),
              broad=all(units[i].broad for i in order))
    lot.weigh(units)
    return lot


def rounds_of(lots: list[Lot], units: dict[str, Unit], at_once: int) -> list[list[Lot]]:
    """The lots in rounds: a lot after the lots that hold its prerequisites, at most ``at_once`` lots a round, the
    lots that unblock the most first, then the checked ones, then by their best priority."""
    of = {i: k for k, lot in enumerate(lots) for i in lot.items}
    needs = {k: {of[d] for i in lot.items for d in units[i].after} - {k} for k, lot in enumerate(lots)}
    level: dict[int, int] = {}

    def depth(k: int) -> int:   # no cycle is left between lots (lots_of merged them)
        if k not in level:
            level[k] = 1 + max((depth(m) for m in needs[k]), default=-1)
        return level[k]

    by: dict[int, list[Lot]] = {}
    last = 1 + max((depth(k) for k in range(len(lots)) if not lots[k].broad), default=-1)
    for k in range(len(lots)):   # a broad lot nothing waits on: after every other round
        tail = lots[k].broad and not any(k in needs[m] for m in needs)
        by.setdefault(max(depth(k), last) if tail else depth(k), []).append(lots[k])
    out: list[list[Lot]] = []
    step = max(int(at_once), 1)
    for d in sorted(by):
        ranked = sorted(by[d], key=lambda lot: (-lot.unblocks, not lot.checked,
                                                min(_rank(units[i]) for i in lot.items), -len(lot.items)))
        out += [ranked[s:s + step] for s in range(0, len(ranked), step)]
    return out


def _test_caps(lim: dict, workers: int | None) -> tuple[int, int, int | None, int | None, int]:
    """(the pool's workers, a lot's workers, the lots the pool holds at once, the lots that can start now, the workers
    free now): None for both counts when there is no pool (usage.guard.test_workers 0)."""
    from . import testpool
    pool = testpool.total(lim)
    per = max(int(workers), 1) if workers is not None else LOT_WORKERS
    if pool <= 0:
        return pool, per, None, None, 0
    try:
        free = max(pool - testpool.held(testpool.holders()), 0)
    except Exception:   # noqa: BLE001 - a lock folder that cannot be read: the pool counts free
        free = pool
    eff = min(per, pool)   # a lot asking more than the pool is capped to it (brain.testpool.take)
    start = math.ceil(eff / 2)   # a lot starts with half its workers or more (take's shrink rule)
    now = free // eff + (1 if free % eff >= start else 0)
    return pool, per, max(pool // eff, 1), now, free


def _binding(sessions: int, app: int, guard: int, verify: int, verified: str, starts: int,
             streams: int | None) -> tuple[int, str]:
    """(the lots a round holds, the cap that binds, in words): the smallest of the caps."""
    named = [(sessions, f"the {'app' if app <= guard else 'guard'}'s {min(app, guard)} working sessions less the "
                        "master's"), (verify, verified), (max(starts, 1), f"the {starts} sessions one owner message starts")]
    named += [(streams, "the streams of one master (usage.guard.wave_quota)")] if streams else []
    return min(named, key=lambda x: x[0])


def caps_in_force(root: Path | None, project: str, at_once: int | None = None, workers: int | None = None) -> dict:
    """What sizes a round, and what the guards would answer now: {at_once, sessions, verify, memory, quota, now,
    by, why_now, ...}. A round holds at most: the smaller of the app's working sessions (usage.guard.app_working)
    and the guard's sessions cap, less the master's own session; the lots the machine's test-worker pool holds at
    once (usage.guard.test_workers over ``workers`` a lot, :data:`LOT_WORKERS`; ``at_once`` given instead, the PRs
    verified at once); the sessions one owner message starts (usage.guard.app_starts_per_message); while the wave
    quota gate is on, its max_streams. ``by`` names the cap that binds, ``why_now`` why fewer can start now."""
    try:
        lim = governor.caps(governor.settings(str(root or "")), project)
    except Exception:   # noqa: BLE001 - a config that does not load leaves the defaults; the plan still prints
        lim = dict(governor.DEFAULTS)
    guard = int(lim["sessions"])
    app = int(lim.get("app_working", governor.DEFAULTS["app_working"]))
    starts = int(lim.get("app_starts_per_message", governor.DEFAULTS["app_starts_per_message"]))
    children = min(guard, app) - 1        # the master's own session counts in the cap
    sessions = max(children, 1)           # a plan still has a round of one; ``now`` says none can start
    pool, per, by_pool, free_now, free = _test_caps(lim, workers)
    verify = max(int(at_once), 1) if at_once is not None else by_pool if by_pool is not None else AT_ONCE
    try:
        mem = governor.memory_info()
        refused = governor.memory_refusal(mem.get("committed"), mem.get("available_gb"), lim,
                                          mem.get("commit_free_gb"))
        memory = ("refuses a new session now: " if refused else "lets a start through: ") + governor.memory_text(
            mem.get("committed"), mem.get("available_gb"), lim, mem.get("commit_free_gb"))
    except Exception:   # noqa: BLE001 - a machine whose memory cannot be read
        refused, memory = "", "not read on this machine"
    level, advice = quota_answer(quota.load_status(), datetime.now(timezone.utc))
    wq = lim.get("wave_quota") if lim.get("enabled", True) else None
    streams = int(wq["max_streams"]) if wq and wq.get("max_streams") else None
    verified = ("the PRs verified at once (--at-once)" if at_once is not None else
                f"the test-worker pool, {pool} workers at {per} a lot" if by_pool is not None else
                "the PRs verified at once")
    lots, by = _binding(sessions, app, guard, verify, verified, starts, streams)
    why_now = ("the memory guard refuses a new session" if refused else "the quota forecast says none" if
               level == "none" else "no session beside the master's" if children < 1 else "")
    now = 0 if why_now else lots
    if free_now is not None and at_once is None and free_now < now:
        now, why_now = free_now, f"the test-worker pool has {free} of {pool} workers free now"
    return {"at_once": lots, "sessions": sessions, "verify": verify, "memory": memory, "memory_refuses": bool(refused),
            "sessions_left": max(children, 0), "quota": level, "quota_advice": advice, "now": now,
            "max_streams": streams, "streams": None, "by": by, "why_now": why_now, "app_working": app,
            "guard_sessions": guard, "starts": starts, "test_workers": pool, "lot_workers": per,
            "by_pool": by_pool}


def lot_usd(lot: Lot, units: dict[str, Unit]) -> float | None:
    """A lot's cost: the sum of its items' recorded estimates; None when none of them has one."""
    known = [units[i].usd for i in lot.items if units[i].usd is not None]
    return round(sum(known), 2) if known else None


def streams_now(root: Path | None, caps: dict, first: list[Lot], units: dict[str, Unit]) -> None:
    """While the wave quota gate is on, ``caps["streams"]`` (brain.wavegate.room for this session, the first
    round's lots at their cost) and ``now`` lowered to the streams that fit."""
    try:
        from . import sessions
        me = sessions.here()
        room = wavegate.room(str(root or ""), me["host_id"] or me["session"],
                                  [lot_usd(lot, units) for lot in first] or [None])
    except Exception as exc:   # noqa: BLE001 - a hint: a plan always prints
        caps["streams"] = {"fit": None, "line": f"not known ({type(exc).__name__})"}
        return
    if room is None:
        return
    caps["streams"] = {k: room.get(k) for k in ("fit", "by_quota", "by_streams", "line")}
    if room["fit"] is not None and room["fit"] < caps["now"]:
        caps["now"], caps["why_now"] = room["fit"], f"the wave quota gate fits {room['fit']} stream(s) now"


def quota_answer(fc: dict, now: datetime) -> tuple[str, str]:
    """(level, words) of the last quota forecast (brain.quota's quota.json, through its reader), said as the last
    forecast with its time; a forecast whose window has reset since, or that cannot be read, answers nothing
    ("unknown")."""
    if not fc:
        return "unknown", "no forecast yet (brain usage quota)"
    try:
        resets = quota._dt(fc.get("resets"))
        if resets is not None and resets <= now:
            return "unknown", f"the last forecast ({fc.get('now')}) is from before the window's reset (brain usage quota)"
        level, words = quota.advice(fc)
    except Exception:   # noqa: BLE001 - a quota.json written by hand or by another engine never breaks a plan
        return "unknown", "the last forecast cannot be read (brain usage quota)"
    return level, f"{words} (the last forecast, {fc.get('now') or 'undated'})"


def merged_of(pl: waves.Plan, wid: str, repos: list[tuple[str, Path]]) -> tuple[dict, dict[str, list[str]]]:
    """(what the plan says of them, item -> its merged PRs): the items merged but not closed (brain.closemerged's
    mapping, git only: the PRs merged in ``repos`` since the last tag before the wave's release, by changelog fragment
    or an item id in the title), the wave's and the others (a prerequisite outside the wave), with the ranges read and
    the repos not read (their items stay open); the items merged that still hold work (a standing item, a step left,
    a gesture awaited: closemerged.kept_open) stay open, said ``kept`` (the wave's) and ``kept_outside`` (another
    wave's: close-merged --write would close them too, so the close advice weighs both, :func:`all_kept`)."""
    ov = closemerged.overlay(pl, repos, pl.label(wid))
    found = {i: [p.ref for p in prs] for i, prs in ov.to_close.items()}
    members = set(pl.items_of(wid))
    return {"release": ov.version, "items": {i: v for i, v in found.items() if i in members},
            "outside": {i: v for i, v in found.items() if i not in members}, "ranges": ov.ranges,
            "skipped": ov.skipped, "kept": {i: why for i, why in ov.kept.items() if i in members},
            "kept_outside": {i: why for i, why in ov.kept.items() if i not in members},
            "counted": "done"}, found


def as_done(pl: waves.Plan, ids) -> waves.Plan:
    """The plan with ``ids`` counted done: out of the open items, the lots and the quick-win slot's candidates, and
    satisfied as a prerequisite."""
    ids = set(ids)
    if not ids:
        return pl
    nodes = {k: ({**n, "status": "done"} if k in ids else n) for k, n in pl.nodes.items()}
    out = waves.build(nodes, pl.edges, pl.ddrs)
    out.claims = pl.claims   # the claims read stay on the plan
    return out


def plan(store: Path, root: Path | None, wave: str = "", project: str = "", at_once: int | None = None,
         hot: tuple[str, ...] = (), repos: list[tuple[str, Path]] | None = None,
         include_merged: bool = False, merged: tuple[dict, dict] | None = None,
         read_merged: bool = True, workers: int | None = None, claims=None, today: date | None = None,
         settings: Params | None = None) -> WavePlan:
    """The plan of ``wave`` (its release or id; default the current wave, brain next's) in ``store``. With ``repos``
    ((name, checkout)), the items their merged PRs deliver and not closed yet count as done (:func:`merged_of`; or
    ``merged``, that pair already read; none read when ``read_merged`` is false), unless ``include_merged`` keeps them
    in the lots, said merged; the files hot by their history count hot (:func:`history_hot`); and an item with no
    strong entry gets the files its module's last merged PRs touched (:func:`module_history`). ``claims``
    (brain.planclaims.View): the items another worker holds are in no lot, listed apart. ``settings``: config.json
    ``wave_plan`` (default read from ``root``, :func:`params_of`): the convergence ceiling and the starvation slot's
    share. ``today`` (default the UTC day): the day items' ages count to (carry-with, the starvation slot).
    :class:`ValueError` when the store holds no such wave."""
    pl = planclaims.mark(waves.load(store, root), claims)
    wid = _wave_id(pl, wave, store)
    prm = settings if settings is not None else params_of(root)
    day = today or datetime.now(timezone.utc).date()
    if merged is None and repos and read_merged:
        merged = merged_of(pl, wid, repos)
    pl, said = _overlaid(pl, merged, include_merged)
    history = history_hot(repos) if repos else {}
    st = resume.Store.load(store)
    mods = module_history(repos, st.nodes) if repos else {}
    hot_hist = tuple((history.get("files") or {}))
    units = units_of(pl, st, wid, tuple(hot), hot_hist, mods.get("modules"))
    for i, u in units.items():
        u.merged = (said.get("items") or {}).get(i, [])
    caps = caps_in_force(root, project, at_once, workers)
    c = cut(units, prm.ceiling)
    rounds = rounds_of(c.lots, units, caps["at_once"])
    if caps["max_streams"] is not None:
        streams_now(root, caps, rounds[0] if rounds else [], units)
    numbered = _numbered(rounds)
    waiting(numbered, units, caps)
    slot = waves.quickwin_slot(pl, wid)
    carried = carry_with(pl, st, wid, numbered, units, prm.ceiling, tuple(hot), hot_hist, day)
    hungry = starvation_slot(pl, wid, prm.starvation, day, exclude={*carried, *slot.get("candidates", ())})
    monos = [{**m, "split": split_command(project, m["file"])} for m in c.monoliths]
    return WavePlan(pl.label(wid), wid, units, numbered, [[lot.n for lot in g] for g in rounds], c.conflicts,
                    _hot_shared(units, numbered), caps, slot, said, c.possible, c.cuts,
                    _history_of(history, units), *_claims_of(pl, wid, claims), params=prm, starvation=hungry,
                    carried=carried, monoliths=monos, modules=mods)


def _age(created: str, today: date) -> int | None:
    """Days from ``created`` (YYYY-MM-DD) to ``today``; None without a day."""
    try:
        return (today - date.fromisoformat(created)).days if created else None
    except ValueError:
        return None


def _outside(pl: waves.Plan, wid: str):
    """Whether an item is outside the wave ``wid`` and may join it: in no wave, or in a later one (the quick-win
    slot's rule: an earlier wave's item is never pulled forward past its own wave)."""
    order = {w: k for k, w in enumerate(pl.waves)}
    here = order.get(wid, -1)

    def test(i: str) -> bool:
        w = pl.wave_of(i)
        return w != wid and (w is None or order.get(w, -1) > here)
    return test


def _stale(pl: waves.Plan, nid: str, today: date, days: int) -> int | None:
    """The age of ``nid`` in days when it is older than ``days`` (props.created), else None."""
    age = _age(waveretro._day(waves._props(pl.nodes.get(nid) or {}).get("created")), today)
    return age if age is not None and age > days else None


def carry_with(pl: waves.Plan, st: resume.Store, wid: str, lots: list[Lot], units: dict[str, Unit],
               ceiling: Ceiling, extra_hot: tuple[str, ...] = (), history: tuple[str, ...] = (),
               today: date | None = None, days: int = CARRY_DAYS) -> dict[str, dict]:
    """Carry-with (LC-4; spec-brain-lot-convergence §5): a startable item of size S older than ``days`` days
    (props.created), outside the wave (in no wave or a later one), whose strong code entries all lie inside a lot's
    strong ones (what its items say they edit; a weak entry, a module's CodeRef or its history, is no evidence) joins
    that lot's ``carried``, the first lot in the plan's order it fits under the ``ceiling`` (its items,
    the carried ones included, and their points); a broad or unchecked lot carries nothing, an item with no strong
    entry is never carried. {item: {lot, age, move}}: the lot's brief lists it « carried with », ``move`` the command
    that puts it in the wave."""
    day = today or datetime.now(timezone.utc).date()
    outside = _outside(pl, wid)
    pool = []
    for nid, node in pl.nodes.items():
        if not pl.is_item(nid) or nid in units or not pl.startable(nid) or not outside(nid):
            continue
        if str(waves._props(node).get("size") or "").upper() != "S":
            continue
        age = _stale(pl, nid, day, days)
        if age is not None:
            pool.append((-age, nid))
    out: dict[str, dict] = {}
    if not pool:
        return out
    code = collisions.coderefs(st)
    for neg, nid in sorted(pool):
        u = _unit(pl, st, nid, extra_hot, history, code)
        if not u.strong or u.broad:
            continue
        for lot in lots:
            sure = [f for i in lot.items for f in units[i].strong]   # what the lot's items say they edit
            if lot.broad or not lot.checked or not sure:
                continue
            if not ceiling.fits(len(lot.items) + len(lot.carried) + 1, lot.points + u.points):
                continue
            if all(any(meet(e, f) for f in sure) for e in u.strong):
                lot.carried.append(nid)
                lot.weigh(units, extra=POINTS["S"] * len(lot.carried))
                out[nid] = {"lot": lot.n, "age": -neg, "move": waves.move_command(pl, nid, wid)}
                break
    return out


def starvation_slot(pl: waves.Plan, wid: str, share: float = STARVATION_SHARE, today: date | None = None,
                    exclude=(), days: int = CARRY_DAYS) -> dict:
    """A wave's starvation slot (LC-4, wi-brain-starvation-slot), beside its quick-win slot (brain.waves.quickwin_slot):
    about ``share`` of its places (its items, closed ones included, at least one place once it has an item and the
    share is above 0) kept for the oldest startable items. ``filled``: the wave's open items older than ``days``
    days (props.created), the oldest first; ``free``: the places still free; ``candidates``: the startable items
    outside the wave (in no wave, or in a later one) older than ``days`` days, the oldest first, as many as the free
    places, ``exclude`` left out (those carried with a lot, the quick-win slot's candidates), each with its age and the
    command that moves it (``moves``). A closed wave has no free place; a share of 0 keeps no slot."""
    day = today or datetime.now(timezone.utc).date()
    items = pl.items_of(wid)
    places = len(items)
    slot = max(1, math.floor(places * share + 0.5)) if places and share > 0 else 0
    ages = {}
    filled = []
    for i in items:
        age = _stale(pl, i, day, days) if pl.status(i) in waves.OPEN else None
        if age is not None:
            filled.append(i)
            ages[i] = age
    filled.sort(key=lambda i: (-ages[i], i))
    free = 0 if pl.status(wid) in waves.CLOSED else max(0, slot - len(filled))
    outside = _outside(pl, wid)
    pool = []
    if free:
        for k in pl.nodes:
            if k in exclude or not pl.is_item(k) or not pl.startable(k) or not outside(k):
                continue
            age = _stale(pl, k, day, days)
            if age is not None:
                pool.append((-age, k))
                ages[k] = age
    cands = [k for _, k in sorted(pool)][:free]
    return {"share": share, "days": days, "places": places, "slot": slot, "filled": filled, "free": free,
            "candidates": cands, "ages": {k: ages[k] for k in [*filled, *cands]},
            "moves": {k: waves.move_command(pl, k, wid) for k in cands}}


def starvation_line(slot: dict) -> str:
    """'Starvation slot: 1 of 7 place(s) (10 %, the oldest startable items, over 14 days); filled by none; 1 free:
    candidate(s) x (23 d) (brain item link x part_of W)'."""
    if not slot or not slot.get("slot"):
        return ""
    ages = slot.get("ages") or {}
    text = (f"Starvation slot: {slot['slot']} of {slot['places']} place(s) ({slot['share']:.0%}, the oldest "
            f"startable items, over {slot['days']} days); filled by "
            + (", ".join(f"{i} ({ages.get(i)} d)" for i in slot["filled"]) or "none"))
    if not slot["free"]:
        return text
    text += f"; {slot['free']} free"
    if not slot["candidates"]:
        return text + f": no startable item over {slot['days']} days outside the wave"
    first = slot["candidates"][0]
    return text + (": candidate(s) " + ", ".join(f"{i} ({ages.get(i)} d)" for i in slot["candidates"])
                   + f" ({slot['moves'][first]})")


def _claims_of(pl: waves.Plan, wid: str, view) -> tuple[dict, list[str]]:
    """(the plan's ``claims``, its lines): the view's data and lines, the lines kept to this wave's held and stale
    items; nothing without a view."""
    if view is None:
        return {}, []
    return view.as_dict(), view.lines(open_of(pl, wid))


def open_of(pl: waves.Plan, wid: str) -> set[str]:
    """The wave's open items (merged ones counted done already): those whose claims the plan's line counts."""
    return {i for i in pl.items_of(wid) if pl.status(i) in waves.OPEN}


def _numbered(rounds: list[list[Lot]]) -> list[Lot]:
    """The lots in the rounds' order, each numbered and given its round."""
    numbered = [lot for group in rounds for lot in group]
    for n, lot in enumerate(numbered, 1):
        lot.n = n
    for r, group in enumerate(rounds, 1):
        for lot in group:
            lot.round = r
    return numbered


def _history_of(history: dict, units: dict[str, Unit]) -> dict:
    """What the plan says of the history read: the hot-by-history files this wave's items touch, the repos read and
    those skipped."""
    if not history:
        return {}
    touched = {h: v for h, v in (history.get("files") or {}).items()
               if any(meet(e, h) for u in units.values() for e in u.hot)}
    return {"files": touched, "read": history.get("read") or {}, "skipped": history.get("skipped") or {}}


def _overlaid(pl: waves.Plan, merged: tuple[dict, dict] | None, include_merged: bool) -> tuple[waves.Plan, dict]:
    """(the plan the lots are cut from, what the plan says of the merged items): them counted done, or kept open and
    said so with ``include_merged``."""
    if not merged:
        return pl, {}
    said, found = dict(merged[0]), merged[1]
    if include_merged:
        said["counted"] = "open"
        return pl, said
    return as_done(pl, found), said


def _wave_id(pl: waves.Plan, wave: str, store: Path) -> str:
    """The wave named (its release or id), else the current one; :class:`ValueError` without one."""
    if wave:
        wid = pl.resolve(wave) or pl.resolve(wave.removeprefix("wave-"))
        if not wid:
            raise ValueError(f"{wave}: no wave of that release or id in {store}")
        return wid
    pend = waves.pending_waves(pl)
    if not pend:
        raise ValueError(f"no open wave in {store} (brain wave add)")
    return pend[0]


def waiting(lots: list[Lot], units: dict[str, Unit], caps: dict) -> None:
    """Each lot's ``waits``: the lots that hold its prerequisites, and those another worker holds (brain.planclaims);
    else, in a later round, the cap that binds; else, in the first round past the lots that can start now, why fewer
    can."""
    of = {i: lot.n for lot in lots for i in lot.items}
    for k, lot in enumerate(lots):
        after = _prerequisites(lot, units, of)
        if after:
            lot.waits = after
        elif lot.broad and lot.round > 1:
            lot.waits = "a broad lot: alone and last"
        elif lot.round > 1:
            lot.waits = f"{caps['at_once']} lot(s) a round: {caps.get('by') or 'the caps in force'}"
        elif k >= caps["now"]:
            lot.waits = f"not now: {caps.get('why_now') or 'the caps in force'}"


def _prerequisites(lot: Lot, units: dict[str, Unit], of: dict[str, int]) -> str:
    """What a lot waits on: the lots that hold its items' prerequisites, then those another worker holds; ''."""
    before = sorted({of[d] for i in lot.items for d in units[i].after if d in of and of[d] != lot.n})
    held = sorted({d for i in lot.items for d in units[i].claimed})
    parts = [f"after lot {', '.join(map(str, before))}"] if before else []
    return "; ".join(parts + ([f"after {', '.join(held)}, claimed by another worker"] if held else []))


def _hot_shared(units: dict[str, Unit], lots: list[Lot]) -> dict[str, list[str]]:
    """Each hot file that items of two lots or more touch, with those items."""
    lot_of = {i: lot.n for lot in lots for i in lot.items}
    by: dict[str, set[str]] = {}
    for u in units.values():
        for f in u.hot:
            by.setdefault(f, set()).add(u.id)
    return {f: sorted(ids, key=lambda i: (lot_of[i], i)) for f, ids in sorted(by.items())
            if len({lot_of[i] for i in ids}) > 1}   # in the lots' order: the merge order


def _item(u: Unit) -> str:
    notes = [u.priority] if u.priority else []
    if u.status != "todo":
        notes.append(u.status)
    if u.merged:
        notes.append(f"merged: {', '.join(u.merged)}")
    if u.after:
        notes.append(f"after {', '.join(u.after)}")
    if u.outside:
        notes.append(f"waits on {', '.join(u.outside)} outside the wave")
    if u.claimed:
        notes.append(f"waits on {', '.join(u.claimed)}, claimed by another worker")
    if u.history:
        notes.append(f"surface from {u.module}'s last merged PRs")
    return u.id + (f" [{', '.join(notes)}]" if notes else "")


def _files(files: list[str], n: int = 6) -> str:
    return ", ".join(files[:n]) + (f", ... {len(files) - n} more" if len(files) > n else "")


def _lot_lines(wp: WavePlan, lot: Lot) -> list[str]:
    """A lot's lines: its items in their order, with its size points and its brief's budget; its files; the items
    carried with it."""
    if not lot.checked:
        what = "unchecked: no known surface"
    else:
        what = f"files: {_files(lot.files)}" if lot.files else "no file but hot ones"
    extra = f"; hot: {_files(lot.hot)}" if lot.hot else ""
    unb = f", {lot.points} point(s), budget {lot.budget}" if lot.points else ""
    over = not lot.broad and not wp.params.ceiling.fits(len(lot.items) + len(lot.carried), lot.points)
    unb += ", over the ceiling" if over else ""
    unb += f", unblocks {lot.unblocks}" if lot.unblocks else ""
    unb += ", broad: alone" if lot.broad else ""
    out = [f"  Lot {lot.n} ({len(lot.items)} item(s){unb}): " + " -> ".join(_item(wp.units[i]) for i in lot.items),
           f"    {what}{extra}"]
    if lot.carried:
        out.append("    carried with (S, over " + f"{CARRY_DAYS} days, its surface inside the lot's): " + ", ".join(
            f"{i} ({wp.carried[i]['age']} d; {wp.carried[i]['move']})" for i in lot.carried))
    return out


def merged_lines(wp: WavePlan) -> list[str]:
    """The plan's lines on what merged and is not closed yet: the wave's items (out of the lots, or in them with
    --include-merged), the ones kept open for the work they still hold, the prerequisites outside the wave counted
    satisfied, the repos not read."""
    m = wp.merged
    if not m:
        return []
    items = m.get("items") or {}
    how = ("still in the lots (--include-merged)" if m.get("counted") == "open"
           else "out of the lots, counted done")
    advice = close_advice(m["release"], all_kept(m))
    head = f"Merged, to close ({len(items)}): " + (
        ", ".join(f"{i} ({', '.join(v)})" for i, v in items.items()) + f"; {how}; {advice}" if items else "none")
    return [head] + _merged_tail(m)


def _merged_tail(m: dict) -> list[str]:
    """Under the plan's merged head: the items kept open (the wave's, then another wave's), those outside the wave,
    the repos not read."""
    outside = m.get("outside") or {}
    lines = [f"  merged, work left, kept open{where} ({len(ids)}): "
             + ", ".join(f"{i} ({why})" for i, why in ids.items()) for where, ids in _kept_groups(m)]
    if outside:
        what = "counted open" if m.get("counted") == "open" else "satisfied as prerequisites"
        lines.append(f"  merged outside the wave, {what} ({len(outside)}): " + ", ".join(sorted(outside)))
    return lines + [f"  merged PRs not read in {repo}: {why} (its items stay open)"
                    for repo, why in (m.get("skipped") or {}).items()]


def _kept_groups(m: dict) -> list[tuple[str, dict]]:
    """(where said, item -> why) of the merged items kept open: the wave's, then another wave's; empty ones left out."""
    groups = (("", m.get("kept") or {}), (" outside the wave", m.get("kept_outside") or {}))
    return [(where, ids) for where, ids in groups if ids]


def all_kept(m: dict) -> dict:
    """The merged items kept open, the wave's and another wave's: close-merged --write would close them all."""
    return (m.get("kept") or {}) | (m.get("kept_outside") or {})


def kept_lines(m: dict) -> list[str]:
    """brain next's short lines on the merged items kept open: the wave's, then another wave's, ids only."""
    return [f"merged, work left, kept open{where} ({len(ids)}): {', '.join(ids)}" for where, ids in _kept_groups(m)]


def close_advice(release: str, kept: dict) -> str:
    """The command that closes the merged items: close-merged's --write, or, while some are kept open (it would close
    them too), each closed by hand."""
    if not kept:
        return f"brain wave close-merged {release} --write"
    return (f"brain item close each (brain wave close-merged {release} --write would close the kept ones too, with "
            "their work left)")


def render(wp: WavePlan) -> list[str]:
    c = wp.caps
    ce = wp.params.ceiling
    lines = [f"Wave {wp.wave} ({wp.wid}): {len(wp.units)} open item(s) in {len(wp.lots)} lot(s) over "
             f"{len(wp.rounds)} round(s) (zero token; brain wave plan)",
             f"Convergence: items share a lot on a code file, at most {ce.items} item(s) and {ce.points} size "
             f"point(s) a lot (S 1, M 2, L 4; config.json wave_plan.max_items, max_points); a lot's budget from its "
             "points: 400k up to 2, 600k up to 4", *_caps_lines(c)]
    lines += [f"config.json {e}" for e in wp.params.errors]
    if c.get("streams"):
        lines.append(f"Streams that fit now: {c['streams']['line']}")
    return _render_tail(wp, lines)


def _caps_lines(c: dict) -> list[str]:
    """The plan's two lines on its caps: what sizes a round (the cap that binds first), what the guards say now."""
    return [f"At most {c['at_once']} lot(s) a round, by {c.get('by') or 'the caps in force'}: the smaller of the "
             f"app's working sessions ({c.get('app_working', '?')}, usage.guard.app_working) and the guard's sessions "
             f"cap ({c.get('guard_sessions', '?')}) less the master's ({c['sessions']}), "
             + (f"the test-worker pool ({c['test_workers']} workers, usage.guard.test_workers, at {c['lot_workers']} "
                f"a lot: {c['by_pool']})" if c.get("by_pool") is not None else "no test-worker pool")
             + (f", the PRs verified at once ({c['verify']}, --at-once)" if c.get("verify") != c.get("by_pool") else "")
             + f", the starts of one owner message ({c.get('starts', '?')}, usage.guard.app_starts_per_message)"
             + (f", the streams of one master ({c['max_streams']}, usage.guard.wave_quota)"
                if c.get("max_streams") else ""), _now_line(c)]


def _now_line(c: dict) -> str:
    """What the guards and the test workers free let start now."""
    return (f"Now: memory guard {c['memory']}; quota: {c['quota_advice']}"
            + ("; the sessions cap leaves no session beside the master's" if not c["sessions_left"] else "")
            + ("; no lot can start now" if not c["now"] else f"; {c['now']} lot(s) can start now"
               if c["now"] < c["at_once"] else ""))


def _render_tail(wp: WavePlan, lines: list[str]) -> list[str]:
    """The plan after its head: merged items, the quick-win slot, the rounds, the lots that wait, the conflicts."""
    lines += merged_lines(wp) + wp.claim_lines
    line = waves.slot_line(wp.slot, wp.wid)
    if line:
        lines.append(line[:1].upper() + line[1:])
    line = starvation_line(wp.starvation)
    if line:
        lines.append(line)
    for r, group in enumerate(wp.rounds, 1):
        lines.append(f"Round {r} ({len(group)} lot(s)):")
        for n in group:
            lines += _lot_lines(wp, wp.lots[n - 1])
    waits = [lot for lot in wp.lots if lot.waits]
    lines += _list(f"Lots that wait ({len(waits)})", [f"  Lot {lot.n}: {lot.waits}" for lot in waits])
    lines.append(f"Predicted conflicts ({len(wp.conflicts)}), the reason two items share a lot:")
    lines += [f"  {' + '.join(x['items'])}: {_files(x['files'])}" for x in wp.conflicts] or ["  none"]
    lines += _list(f"Possible conflicts ({len(wp.possible)}), weak entries alone (a spec, a broad feature, a module, "
                   "context props; or a broad item): no lot joined", [
                       f"  {' + '.join(x['items'])}: {_files(x['files'], 3)}" for x in wp.possible])
    lines += _cut_lines(wp) + _monolith_lines(wp) + _hot_lines(wp)
    lines += _module_lines(wp)
    unknown = sorted(u.id for u in wp.units.values() if not u.known)
    lines.append(f"No known surface ({len(unknown)}): each a lot of its own, unchecked (a feature's CodeRef, a "
                 f"module or a file named in its title or props gives one; wi-brain-touched-surface)")
    lines += [f"  {', '.join(unknown)}"] if unknown else ["  none"]
    return lines


def _cut_lines(wp: WavePlan) -> list[str]:
    """The lots split: each file cut, with the items that touch it in the lots' order (the merge order)."""
    if not wp.cuts:
        return []
    of = {i: lot.n for lot in wp.lots for i in lot.items}
    ce = wp.params.ceiling
    return [f"Lots split ({len(wp.cuts)} file(s) cut, over the ceiling of {ce.items} item(s) and {ce.points} "
            f"point(s) or a chain over {CHAIN_CAP}): merge in the lots' order, origin/main merged before each push"] + [
        f"  {x['file']}: " + ", ".join(f"{i} (lot {of[i]})" for i in sorted(x["items"], key=lambda i: (of[i], i)))
        for x in wp.cuts]


def _monolith_lines(wp: WavePlan) -> list[str]:
    """The monolith candidates: each code file 4+ items collide on, its items, and the split item proposed."""
    if not wp.monoliths:
        return []
    out = [f"Monolith candidates ({len(wp.monoliths)}), a code file {MONOLITH}+ items collide on, more than a lot "
           "holds: split the module along its features rather than grow a lot"]
    for m in wp.monoliths:
        out += [f"  {m['file']}: {', '.join(m['items'])}", f"    propose: {m['split']}"]
    return out


def _module_lines(wp: WavePlan) -> list[str]:
    """The surfaces filled by module history: the items, their module, the PRs read; the repos not read."""
    filled = sorted(u.id for u in wp.units.values() if u.history)
    mods = (wp.modules or {}).get("modules") or {}
    out = []
    if filled:
        out.append(f"Surface from module history ({len(filled)}): no strong entry, the code files their module's "
                   f"last {MODULE_PRS} merged PRs touched (weak entries)")
        out += [f"  {i} ({wp.units[i].module}: {', '.join(mods.get(wp.units[i].module, {}).get('prs') or [])})"
                for i in filled]
    return out + [f"  module history not read in {r}: {why}" for r, why in ((wp.modules or {}).get("skipped")
                                                                              or {}).items()]


def _hot_lines(wp: WavePlan) -> list[str]:
    """The hot files shared across lots, in the lots' order; the files hot by history; the repos not read."""
    lines = [f"Hot files shared across lots ({len(wp.hot)}): add, never rewrite; merge origin/main before the push, "
             "in the lots' order"]
    lines += [f"  {f}: {', '.join(ids)}" for f, ids in wp.hot.items()] or ["  none"]
    h = wp.history or {}
    if h.get("files"):
        lines.append(f"Hot by history ({len(h['files'])} the wave touches; {HISTORY_SHARE:.0%} of the last "
                     f"{HISTORY_PRS} commits or more, mostly added): "
                     + ", ".join(f"{f} ({v['share']:.0%})" for f, v in h["files"].items()))
    return lines + [f"  history not read in {r}: {why}" for r, why in (h.get("skipped") or {}).items()]


def _list(head: str, rows: list[str], n: int = 12) -> list[str]:
    """A section: its head, at most ``n`` rows and the count of the rest, or « none »."""
    return [head] + (rows[:n] + ([f"  ... {len(rows) - n} more (--json)"] if len(rows) > n else []) or ["  none"])


def summary(wp: WavePlan) -> list[str]:
    """brain next's lines: the first round's lots and the count of the rest."""
    if not wp.rounds:
        return [f"Lots (brain wave plan {wp.wave}): nothing open"]
    first = wp.rounds[0]
    n_merged = len((wp.merged or {}).get("items") or {})
    merged = f", {n_merged} merged to close apart" if n_merged and wp.merged.get("counted") == "done" else ""
    out = [f"Lots (brain wave plan {wp.wave}): {len(wp.lots)} lot(s) over {len(wp.rounds)} round(s){merged}; "
           "round 1:"]
    out += [f"  Lot {n}: {', '.join(wp.lots[n - 1].items)}" + ("" if wp.lots[n - 1].checked else " (unchecked)")
            + (f" (waits, {wp.lots[n - 1].waits})" if wp.lots[n - 1].waits else "") for n in first]
    if wp.caps.get("streams"):
        out.append(f"  streams that fit now: {wp.caps['streams']['line']}")
    return out
