"""The lot policy of ``brain wave plan`` (wi-brain-wave-plan-convergence, wi-brain-starvation-slot;
spec-brain-lot-convergence §3 and §5, the owner's LC-3 and LC-4): the parameters brain.lots cuts and fills a wave
with, read from config.json ``wave_plan``, and the parts of the plan that are policy rather than the cutter.

- **The ceiling** (:class:`Ceiling`): a lot holds at most ``wave_plan.max_items`` items (:data:`MAX_ITEMS`) and
  ``wave_plan.max_points`` size points (:data:`MAX_POINTS`; :data:`POINTS`: S 1, M 2, L 4, XL 8, an unsized item as
  M). A lot's points give its brief's budget (:func:`budget_of`). :func:`params` reads the keys and says every value it
  leaves at its default (a wrong type, out of range, a key it does not know, a ``wave_plan`` that is no object, a
  config.json that does not read): a wrong value never changes the lots without a word.
- **Code files** (:func:`is_code`): the only files two items converge on; a log, graph YAML, a generated file, a
  registry or a doc is not (brain.waveretro.classify, the retro's classes). Its « registry » is narrow (a VERSION file,
  a test runner): a config file or a registry every command adds a line to is code to it, and joins items,
  unless the repos' history shows it hot (brain.lots.history_hot).
- **The surface by module history** (:func:`module_history`): the code files each module's last :data:`MODULE_PRS`
  merged PRs touched, for an item no strong entry describes. brain.lots lists what they meet as possible conflicts;
  they join no lot (a module is coarse: a guess, never a reason to converge).
- **Monolith candidates** (:func:`monoliths_of`): a code file :data:`MONOLITH` items or more say they edit; the plan
  proposes its split item (:func:`split_command`).
- **The starvation slot** (:func:`starvation_slot`): ``wave_plan.starvation_share`` of a wave's places
  (:data:`STARVATION_SHARE`) kept for the oldest startable items, beside the quick-win slot (brain.waves).
- **Age** (:func:`stale_age`): an item is stale when its ``props.created`` is more than :data:`CARRY_DAYS` days old
  (the retro's 14 days); carry-with (brain.lots.carry_with) and the slot both read it.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path, PurePosixPath

from . import closemerged, config, waveretro, waves

MAX_ITEMS = 3         # config.json wave_plan.max_items: the convergence ceiling, items a lot (LC-3)
MAX_POINTS = 4        # config.json wave_plan.max_points: the ceiling in size points a lot (:data:`POINTS`)
POINTS = {"S": 1, "M": 2, "L": 4, "XL": 8}   # the roadmap's size points; an unsized item counts as M
BUDGETS = ((2, "400k"), (4, "600k"), (8, "800k"))   # a lot's context budget by its points; above, 1M
STARVATION_SHARE = 0.1   # config.json wave_plan.starvation_share: the share of a wave's places for the oldest items
CARRY_DAYS = waveretro.STALE_DAYS   # an item older than this is stale: carried with a lot (S), or the slot's
MODULE_PRS = 5        # the last merged PRs of an item's module whose code files fill a surface no strong entry gives
MODULE_FILES = 20     # ... at most this many of them, the most touched first: a guess stays small (the pair scan
                     # is quadratic in items and files: wi-brain-wave-plan-pair-index)
MONOLITH = waveretro.MONOLITH_PRS   # a code file this many of the wave's items say they edit: a monolith candidate
KEYS = ("max_items", "max_points", "starvation_share")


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
    wrong (each such value left at its default; brain config --check refuses it, brain wave plan says it)."""
    ceiling: Ceiling = Ceiling()
    starvation: float = STARVATION_SHARE
    errors: tuple[str, ...] = ()


def _whole(raw: dict, key: str, default: int, errors: list[str]) -> int:
    v = raw.get(key, default)
    if type(v) is int and v >= 1:
        return v
    errors.append(f"wave_plan.{key} {v!r}: a whole number of 1 or more (default {default})")
    return default


def params(data, error: str = "") -> Params:
    """config.json's ``wave_plan`` (``data``: the whole config's data; ``error``: why the file did not read) over the
    defaults: ``max_items`` and ``max_points`` whole numbers of 1 or more, ``starvation_share`` a number from 0 to 0.5
    (0: no slot). Every value left at its default for a fault is said in ``errors``."""
    errors = []
    if error:   # a file that did not read has no data (the defaults); one behind its migrations is read as it is
        errors.append(f"not read cleanly ({error}): wave_plan "
                      + ("read as it stands" if isinstance(data, dict) and "wave_plan" in data else "at its defaults"))
    raw = data.get("wave_plan", {}) if isinstance(data, dict) else {}
    if not isinstance(raw, dict):
        errors.append(f"wave_plan {type(raw).__name__}: an object (its keys {', '.join(KEYS)}); the defaults used")
        raw = {}
    errors += [f"wave_plan.{k}: no such key (its keys: {', '.join(KEYS)})" for k in sorted(raw) if k not in KEYS]
    items, pts = _whole(raw, "max_items", MAX_ITEMS, errors), _whole(raw, "max_points", MAX_POINTS, errors)
    share = raw.get("starvation_share", STARVATION_SHARE)
    if type(share) not in (int, float) or not 0 <= share <= 0.5:
        errors.append(f"wave_plan.starvation_share {share!r}: a number from 0 to 0.5 (default {STARVATION_SHARE})")
        share = STARVATION_SHARE
    return Params(Ceiling(items, pts), float(share), tuple(errors))


def params_of(root: Path | None) -> Params:
    """:func:`params` of the config.json that ``root`` resolves (brain.config.load: BRAIN_CONFIG, the root, the
    pointer...); a file that does not read keeps the defaults, said."""
    cfg = config.load(root)
    return params(cfg.data, cfg.error)


def _path(entry: str) -> str:
    """A surface entry's path: a CodeRef's ``repo:`` left aside."""
    repo, sep, path = entry.partition(":")
    return path if sep else entry


def is_code(entry: str) -> bool:
    """Whether a surface entry is a code file, the only kind two items converge on (LC-3): not a log, graph YAML, a
    generated file, a registry or a doc (brain.waveretro.classify, the retro's classes)."""
    return waveretro.classify(_path(entry)) == "code"


# --- the surface by module history --------------------------------------------------------------------------------

def _instant(text: str) -> datetime:
    """A commit's ISO time, comparable across offsets; one git wrote otherwise sorts first."""
    try:
        t = datetime.fromisoformat(text)
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _module_log(name: str, path: Path, n: int, module: dict[str, str]) -> tuple[int, list[tuple]]:
    """(the commits read, [(merged at, PR ref, code files, modules)]) of one repo's last ``n`` first-parent commits:
    each merged PR mapped to its items (brain.closemerged.items_of), each item to its module; a PR with no code file
    or no item of a module left out. :class:`brain.closemerged.CloseError` when git cannot read it."""
    end = closemerged._default_end(path)
    log = closemerged._git(path, "log", "--first-parent", "--diff-merges=first-parent", "--no-renames",
                           "--name-only", f"-n{int(n)}",
                           f"--format={closemerged.END}%cI{closemerged.SEP}%B{closemerged.SEP}", end)
    records = [r for r in log.split(closemerged.END)[1:] if r.count(closemerged.SEP) >= 2]
    found = []
    for record in records:
        when, body, names = record.split(closemerged.SEP, 2)
        pr = closemerged._pr_of(body)
        files = [f.strip() for f in names.splitlines() if f.strip()]
        code = [f for f in files if is_code(f)]
        if pr is None or not code:   # a PR that touched no code file (records, docs) tells nothing of a surface
            continue
        mp = closemerged.MergedPR(name, pr[0], pr[1], "", when[:10], [f for f in files if closemerged.is_fragment(f)])
        mods = {module[i] for i in closemerged.items_of(mp, set(module))[0] if module.get(i)}
        if mods:
            found.append((when.strip(), mp.ref, code, mods))
    return len(records), found


def module_history(repos: list[tuple[str, Path]], nodes: dict[str, dict], n: int = 100,
                   per: int = MODULE_PRS) -> dict:
    """The code files each module's last merged PRs touched (spec-brain-lot-convergence §3, the surface by module
    history): in each repo, the last ``n`` first-parent commits of its default branch as last fetched (one ``git log
    --name-only``, a merge's files against its first parent: what its PR brought), each merged PR mapped to the items
    it delivers as brain wave close-merged maps them (its changelog fragments, an item id in its title), each work
    item to its ``props.module``; a module keeps its ``per`` most recent PRs that touched a code file, over every repo,
    and of their code files the :data:`MODULE_FILES` the most of them touched. {"modules": {module: {"files": [path],
    "touched": the files before that cap, "prs": [ref]}}, "read": {repo: commits}, "skipped": {repo: why}}; a repo git
    cannot read is skipped. Measured on a planning store of 461 startable items cut as one wave: before the cap, a
    module's 5 PRs gave up to 100+ files and the cut took 19 min (4 min without the guesses); a wave of about 20
    items, 17.5 s against 14.7 s."""
    module = {nid: str((node.get("props") or {}).get("module") or "") for nid, node in nodes.items()
              if node.get("type") == "WorkItem"}
    out: dict = {"modules": {}, "read": {}, "skipped": {}}
    found: list[tuple] = []
    for name, path in repos:
        try:
            out["read"][name], rows = _module_log(name, path, n, module)
        except closemerged.CloseError as exc:
            out["skipped"][name] = str(exc)
            continue
        found += rows
    rows_of: dict[str, dict] = {}
    for _, ref, files, mods in sorted(found, key=lambda x: _instant(x[0]), reverse=True):
        for m in sorted(mods):
            row = rows_of.setdefault(m, {"files": {}, "prs": []})
            if len(row["prs"]) < per:
                row["prs"].append(ref)
                for f in files:
                    row["files"][f] = row["files"].get(f, 0) + 1
    out["modules"] = {m: {"files": _most_touched(r["files"]), "touched": len(r["files"]), "prs": r["prs"]}
                      for m, r in sorted(rows_of.items())}
    return out


def _most_touched(count: dict[str, int], most: int | None = None) -> list[str]:
    """At most ``most`` files (default :data:`MODULE_FILES`), those the most PRs touched first (then by path), in path
    order."""
    return sorted(sorted(count, key=lambda f: (-count[f], f))[:MODULE_FILES if most is None else most])


def module_lines(units: dict, modules: dict) -> list[str]:
    """The plan's lines on the surfaces filled by module history (``units``: brain.lots' units, ``history`` and
    ``module`` read), and the repos not read."""
    filled = sorted(i for i, u in units.items() if u.history)
    mods = (modules or {}).get("modules") or {}
    out = []
    if filled:
        out.append(f"Surface from module history ({len(filled)}): no strong entry, the code files their module's last "
                   f"{MODULE_PRS} merged PRs touched (weak: possible conflicts, never a lot)")
        out += [f"  {i} ({units[i].module}: {', '.join(mods.get(units[i].module, {}).get('prs') or [])})"
                for i in filled]
    return out + [f"  module history not read in {r}: {why}" for r, why in ((modules or {}).get("skipped")
                                                                              or {}).items()]


# --- monolith candidates ------------------------------------------------------------------------------------------

def monoliths_of(said: dict[str, set[str]], least: int = MONOLITH) -> list[dict]:
    """The monolith candidates (spec-brain-lot-convergence §3): each code file that ``least`` items of the wave or more
    say they edit, in collisions (``said``: file -> the items whose strong entries name it, brain.lots'), more than a
    lot holds; its cure is a split of the module along its features, not a giant lot. [{file, items}], the most items
    first."""
    rows = [{"file": f, "items": sorted(v)} for f, v in said.items() if len(v) >= least]
    return sorted(rows, key=lambda r: (-len(r["items"]), r["file"]))


def split_command(project: str, path: str) -> str:
    """The brain item add that proposes a monolith candidate's split item: its id from the file's folder and name
    (``lots.py`` in ``brain/``: ``split-brain-lots``), so that two files of one name in two folders never share one."""
    p = PurePosixPath(_path(path).replace("\\", "/"))
    slug = re.sub(r"[^a-z0-9]+", "-", f"{p.parent.name} {p.stem}".lower()).strip("-") or "module"
    nid = f"wi-{project}-split-{slug}" if project else f"wi-split-{slug}"
    return (f'brain item add {nid} --title "Split {p.as_posix()} along its features" --size M '
            '--size-reason "a monolith candidate of brain wave plan"')


def monolith_lines(monoliths: list[dict]) -> list[str]:
    """The plan's lines on the monolith candidates: each file, its items, the split item proposed."""
    if not monoliths:
        return []
    out = [f"Monolith candidates ({len(monoliths)}), a code file {MONOLITH}+ items say they edit, more than a lot "
           "holds: split the module along its features rather than grow a lot"]
    for m in monoliths:
        out += [f"  {m['file']}: {', '.join(m['items'])}", f"    propose: {m['split']}"]
    return out


# --- age and the starvation slot ----------------------------------------------------------------------------------

def stale_age(pl: waves.Plan, nid: str, today: date, days: int = CARRY_DAYS) -> int | None:
    """The age of ``nid`` in days (props.created to ``today``) when it is over ``days``, else None (none without a
    readable day)."""
    made = waveretro._day(waves._props(pl.nodes.get(nid) or {}).get("created"))
    try:
        age = (today - date.fromisoformat(made)).days if made else None
    except ValueError:
        return None
    return age if age is not None and age > days else None


def outside(pl: waves.Plan, wid: str):
    """Whether an item is outside the wave ``wid`` and may join it: in no wave, or in a later one (the quick-win
    slot's rule: an earlier wave's item is never pulled forward past its own wave)."""
    order = {w: k for k, w in enumerate(pl.waves)}
    here = order.get(wid, -1)

    def test(i: str) -> bool:
        w = pl.wave_of(i)
        return w != wid and (w is None or order.get(w, -1) > here)
    return test


def stale_pool(pl: waves.Plan, wid: str, today: date, exclude=(), days: int = CARRY_DAYS,
               size: str = "") -> list[tuple[str, int]]:
    """[(item, age)] of the startable items outside the wave ``wid`` (:func:`outside`) older than ``days`` days, of
    ``size`` when given, the oldest first; ``exclude`` left out."""
    away = outside(pl, wid)
    pool = []
    for k in pl.nodes:
        if k in exclude or not pl.is_item(k) or not pl.startable(k) or not away(k):
            continue
        if size and str(waves._props(pl.nodes[k]).get("size") or "").upper() != size:
            continue
        age = stale_age(pl, k, today, days)
        if age is not None:
            pool.append((k, age))
    return sorted(pool, key=lambda x: (-x[1], x[0]))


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
    ages = {i: stale_age(pl, i, day, days) for i in items if pl.status(i) in waves.OPEN}
    filled = sorted((i for i, a in ages.items() if a is not None), key=lambda i: (-ages[i], i))
    free = 0 if pl.status(wid) in waves.CLOSED else max(0, slot - len(filled))
    cands = stale_pool(pl, wid, day, exclude, days)[:free] if free else []
    return {"share": share, "days": days, "places": places, "slot": slot, "filled": filled, "free": free,
            "candidates": [k for k, _ in cands], "ages": {**{i: ages[i] for i in filled}, **dict(cands)},
            "moves": {k: waves.move_command(pl, k, wid) for k, _ in cands}}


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
