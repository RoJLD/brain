"""The governor's usage-enforce hook (wi-brain-usage-enforce; ADRs on Remote Control and ultracode
and SCALE-1 to SCALE-3 of the scale study, 2026-11-03): a PreToolUse check on what spends the plan's quota by the
session-hour, at zero token, before the call.

It runs on three tools: a new session (``mcp__<server>__start_session``, the desktop app's), a subagent (``Agent``,
``Task``) and a workflow (``Workflow``). It reads only cached state: the quota readings the sessions note
(``brain usage quota --observe``: ``<BRAIN_HOME>/usage/quota.jsonl``) and the last forecast (``usage/quota.json``),
the desktop app's session files (``%LOCALAPPDATA%/Claude-Data/*/claude-code-sessions``, read only, as brain.tidy),
the session records the Stop hook writes (``<BRAIN_HOME>/sessions/<id>.json``), the machine's committed memory and
available RAM, and
its configuration resolved once and cached in ``<BRAIN_HOME>/cache/governor.json`` while config.json and the
registry keep their mtime and size. Its decision takes under 50 ms (tests/test_governor.py checks it) for a subagent,
a workflow, and a new session with the wave quota gate off; with it on, a start_session reads the app's sessions and
its children's transcripts too (~40-70 ms measured, bounded at 2 s: brain.wavegate, tests/test_hook_latency.py).

The checks, in order; the first that holds decides:

- ``critical``: a window in force (the week, and the 5-hour one when get_usage shows it and a reading of it is noted)
  at ``critical`` % used or more: deny, for every tool (SCALE-1: ST-4 covers only the master's context threshold).
- ``stale``: a new session or a workflow while the newest reading is older than ``fresh_minutes``, on a machine that
  noted one in the last 7 days: deny, with the commands that note both windows (get_usage, then brain usage quota
  --observe): every start reads the quota first. A machine that never notes a reading is not checked.
- ``memory``: a new session or a workflow while the machine's committed memory (Windows: what it promised, RAM plus
  page file, in % of its commit limit; elsewhere the memory in use) is at ``memory`` % or more, or its available RAM
  (what is free now) is under ``memory_available_gb`` GB (default 0: no floor; the owner opts in): deny, naming both measures and the one that refused
  (wi-brain-memory-guard-two-measures: committed memory alone sat at 93-96 % with 24 GB of RAM free). With
  ``memory_free_gb`` set (default 0: the percent), the committed measure is read in GB of commit left instead
  (wi-brain-governor-memory-headroom: Windows' commit limit minus its commit charge; elsewhere MemAvailable plus
  SwapFree): a start is refused under that many GB, whatever the percent (a fixed page file sat at 91-94 % with 25 GB
  of RAM free, 6 GB of commit left being a session's worth and a margin).
- ``sessions``: a new session while the sessions running in parallel (the app's sessions not archived and active in
  the last ``live_minutes``; without the app, the session records written in that time) reach the cap: the smaller of
  ``sessions`` and what the week's room pays for, ``(100 - pct) x $ per % / (wave_hours x session_hour_usd)`` minus
  the master (scale study gap 1). With ``session_hour_measured`` true (default false), the session-hour is the
  measured one (brain.quota's, its subagents and workflow agents included, in ``usage/quota.json``) when it is above
  ``session_hour_usd``; by default the measured value is shown, never applied. The headless sessions running now
  (``claude -p``, an SDK run, the lot of a night) are said beside that count and are not part of it;
- ``brainstorms``: a new brainstorm while ``brainstorms`` are open on the machine (every project; SCALE-2/3): the cap
  is config.json's, which a project's ``usage: {brainstorms: N}`` in projects.yaml may lower for itself, never raise,
  and so may a node of the scope tree for every project under it (scopes.yaml ``v: 2``), here as for ``sessions``,
  ``warn`` and ``critical`` (brain.inherit; ``brain scope explain usage`` says whose holds).
  A session is a brainstorm when its brief says ``Task class: brainstorm`` or carries ``#brainstorm`` (the session
  record's ``task_class``), or its title matches ``brainstorm_title`` (default: it starts with "Brainstorm"); an
  open brainstorm is one not archived and active in the last ``brainstorm_hours``. A brainstorm start this hook lets
  through is noted in ``usage/starts.jsonl``, so the next start counts it before its first turn ends (a log rotated
  monthly, two months kept, brain.stateio: the hook reads the live file and the newest monthly one, so a start just
  before the month turned still counts; the quota readings likewise).
- ``streams`` and ``wave_quota``, the wave quota gate (brain.wavegate, wi-brain-wave-quota-gate), only with config.json
  ``usage.guard.wave_quota`` (absent: off) and for a start_session call that starts a session now: deny a stream when
  its master already has ``max_streams`` live ones, ask when the week's forecast at its reset plus the stream's
  estimate goes over ``ask_over_pct``; what it cannot read lets the call through with a note in the hook's context.
- ``warn``: a window at ``warn`` % or more: ask the owner, for every tool.

The thresholds and caps are config.json's ``usage.guard`` (:data:`DEFAULTS`), never rule text. A refusal names the
reason and the allow that lifts it (wi-brain-governor-override-scope, RETRO-8): ``brain usage allow [--check NAME]
[--hours H]`` in the owner's own terminal (refused to a session, as is a write that names its file) lifts checks,
not the governor: by default the memory and session caps (:data:`DEFAULT_LIFT`), a quota threshold or a check of the
wave quota gate (streams, wave_quota) only when named (critical lifts warn too), a stale reading never (reading it
again is one call); a lifted check lets the next one decide. ``BRAIN_GUARD_ALLOW=usage`` in Claude Code's environment lifts every check, ``usage:CHECK`` one. Refusals,
asks and overrides go to the guards ledger (``guard: usage``, the check that decided, ``by`` the allow or the
variable), and so does each allow and its end (``check: allow``, ``decision`` allowed or ended: ended or expired);
an allow adds to the one in force. It holds on this machine; with ``allow_scope`` ``account`` (default ``machine``)
its checks that measure the account's quota (:data:`ACCOUNT`) hold on the brain's other machines too
(brain.accountlift, read only when one of them holds: ~0.2 s more, 5 s at most with a fetch, locked ledgers apart).
Any error lets the call through and goes to ``ledger/errors.log``: the hook never breaks a session.

Not applied here: ``CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS`` (the workflow agents running at once, ~8 from the
scale study) is Claude Code's own setting, the owner's to apply through their installer, never a session's.
"""

from __future__ import annotations

import functools
import json
import math
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import faults, midsession, paths, stateio, timing

GUARD = "usage"
DEFAULTS = {"enabled": True, "warn": 80.0, "critical": 95.0, "sessions": 8, "brainstorms": 2, "memory": 97.0,
            "memory_available_gb": 0.0, "memory_free_gb": 0.0, "wave_hours": 4.0, "session_hour_usd": 14.0, "session_hour_measured": False,
            "fresh_minutes": 60, "live_minutes": 30,
            "brainstorm_hours": 12, "brainstorm_title": r"^\W*brainstorm\b", "wave_quota": None,
            "test_workers": None, "app_working": 5, "app_starts_per_message": 10, "allow_scope": "machine"}
WHOLE = ("test_workers", "app_working", "app_starts_per_message")   # read by brain test and brain wave plan only
# what a node's usage: may lower for what is under it, never raise (brain.inherit: a container's from scopes.yaml v: 2
# on, a project's own always); WARNS: percents, the others whole numbers
WARNS = ("warn", "critical")
LOWER_ONLY = ("sessions", "brainstorms", *WARNS)
SESSION_TOOL = re.compile(r"^mcp__.+__start_session$")
AGENT_TOOLS = ("Agent", "Task")
WORKFLOW_TOOLS = ("Workflow",)
BRAINSTORM_BRIEF = re.compile(r"task class\W{0,8}brainstorm\b|#brainstorm\b", re.I)
WINDOWS = {"week": timedelta(days=7), "5h": timedelta(hours=5)}
OPTED_IN = timedelta(days=7)        # a machine with a reading this recent is checked for stale readings
PENDING = timedelta(minutes=10)     # a brainstorm start counts this long before the app shows its session
ALLOW_HOURS = 2.0
# verdict's checks, in its order; the ones brain usage allow lifts (never stale: one get_usage call refreshes it);
# what it lifts without --check (RETRO-8): the machine's caps; a quota threshold and the wave quota gate's opt-in
# checks (streams, wave_quota) only when named
CHECKS = ("critical", "stale", "memory", "sessions", "brainstorms", "streams", "wave_quota", "warn")
LIFTABLE = ("critical", "memory", "sessions", "brainstorms", "streams", "wave_quota", "warn")
DEFAULT_LIFT = ("memory", "sessions", "brainstorms")
SCOPES = ("machine", "account")   # where an allow holds (usage.guard.allow_scope)
# the checks that measure the account's quota, whichever machine asks: the windows' percent (critical, warn) and the
# week's forecast at its reset (wave_quota). memory, sessions and brainstorms count this machine; streams, one master's
# children on it
ACCOUNT = ("critical", "wave_quota", "warn")


def kind(tool: str) -> str:
    """session, agent, workflow, or '' for a tool the governor does not check."""
    if SESSION_TOOL.match(tool or ""):
        return "session"
    return "agent" if tool in AGENT_TOOLS else "workflow" if tool in WORKFLOW_TOOLS else ""


def _now() -> datetime:
    return faults.now()


def _dt(text) -> datetime | None:
    if not isinstance(text, str) or not text:
        return None
    try:
        dt = datetime.fromisoformat(re.sub(r"Z$", "+00:00", text.strip()))
    except ValueError:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_json(f: Path):
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _stat(f: Path):
    try:
        st = os.stat(f)
        return [st.st_mtime_ns, st.st_size]
    except OSError:
        return None


# --- configuration, cached ---------------------------------------------------------------------------------------

def _whole(key: str, value) -> str:
    """What is wrong with a :data:`WHOLE` key ('' when nothing): a whole number of 0 or more, test_workers null too."""
    null = key == "test_workers"
    ok = (value is None and null) or (isinstance(value, int) and not isinstance(value, bool) and value >= 0)
    return "" if ok else f"usage.guard.{key}: a whole number of 0 or more" + (" (or null: the logical processors)"
                                                                             if null else "")


def limits_of(data: dict | None) -> tuple[dict, list[str]]:
    """config.json's usage.guard over :data:`DEFAULTS`, and what is wrong in it (a value of the wrong type is left at
    its default)."""
    out, errors = dict(DEFAULTS), []
    given = data if isinstance(data, dict) else {}
    for key, value in given.items():
        if key not in DEFAULTS:
            errors.append(f"usage.guard.{key}: unknown (known: {', '.join(DEFAULTS)})")
            continue
        if key == "wave_quota":   # the wave quota gate's mapping (brain.wavegate)
            from . import wavegate
            out[key], errs = wavegate.config_of(value)
            errors += errs
            continue
        if key == "allow_scope":
            if value in SCOPES:
                out[key] = value
            else:
                errors.append(f"usage.guard.allow_scope: {' or '.join(SCOPES)}")
            continue
        if key in WHOLE:
            err = _whole(key, value)
            if err:
                errors.append(err)
            else:
                out[key] = value
            continue
        want = type(DEFAULTS[key])
        ok = isinstance(value, bool) if want is bool else isinstance(value, str) if want is str else \
            isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0
        if not ok:
            errors.append(f"usage.guard.{key}: {'true or false' if want is bool else 'a string' if want is str else 'a number of 0 or more'}")
            continue
        out[key] = value
    try:
        re.compile(out["brainstorm_title"])
    except re.error as exc:
        errors.append(f"usage.guard.brainstorm_title: not a regular expression ({exc})")
        out["brainstorm_title"] = DEFAULTS["brainstorm_title"]
    return out, errors


def project_limits(entry) -> tuple[dict, list[str]]:
    """A node's usage: {sessions, brainstorms} whole numbers of 0 or more, {warn, critical} percents, and what is wrong
    in it."""
    usage = entry.get("usage") if isinstance(entry, dict) else None
    if usage is None:
        return {}, []
    if not isinstance(usage, dict):
        return {}, [f"usage is a mapping of {', '.join(LOWER_ONLY)}"]
    out, errors = {}, []
    for key, value in usage.items():
        if key not in LOWER_ONLY:
            errors.append(f"usage.{key}: unknown (known: {', '.join(LOWER_ONLY)})")
        elif not isinstance(value, (int, float) if key in WARNS else int) or isinstance(value, bool) or value < 0:
            errors.append(f"usage.{key}: a {'' if key in WARNS else 'whole '}number of 0 or more")
        else:
            out[key] = value
    return out, errors


CACHE_V = 2   # the cache's shape: another engine's is built again


def _sources(base: Path | str | None) -> list:
    env = [os.environ.get(k) for k in ("BRAIN_CONFIG", "BRAIN_PROJECTS", "BRAIN_SCOPES", "CLAUDE_BRAIN_DIR",
                                       "BRAIN_PERSONAL")]
    files = [Path(e).expanduser() for e in env[:3] if e]
    for folder in paths.bases(base):
        files += [folder / name for name in ("config.json", "projects.yaml", "scopes.yaml")]
    # the defaults are part of the key: an engine with other defaults never reads the limits an older one cached
    return [CACHE_V, env, json.dumps(DEFAULTS, sort_keys=True), *[[str(f), _stat(f)] for f in files]]


def _fresh(kept, key: list) -> bool:
    """Whether the cache still answers: the same sources, and the tree's file unchanged where config.json names it."""
    if not isinstance(kept, dict) or kept.get("key") != key or not isinstance(kept.get("settings"), dict):
        return False
    tree = kept.get("tree")
    return tree is None or (isinstance(tree, list) and len(tree) == 2 and _stat(Path(str(tree[0]))) == tree[1])


def _last_good(kept, base) -> tuple[dict, dict, dict]:
    """(limits, projects, when each was last read whole) of the cache's settings for the same brain, each {} without
    one: what holds while a file that gave them cannot be read."""
    kept = kept if isinstance(kept, dict) and kept.get("base") == str(base) else {}
    st = kept.get("settings") if isinstance(kept.get("settings"), dict) else {}
    lim, found, read = (x if isinstance(x, dict) else {} for x in (st.get("limits"), st.get("projects"), kept.get("read")))
    return (lim, {n: p for n, p in found.items() if isinstance(p, dict) and isinstance(p.get("own"), dict)
                  and isinstance(p.get("above"), dict) and isinstance(p.get("roots"), list)}, read)


def _held(what: str, at) -> str:
    return f" (the last {what} read hold" + (f", of {at[:16].replace('T', ' ')} UTC)" if isinstance(at, str) and at else ")")


def _tighter(now: dict, before: dict, least) -> dict:
    """``now``, and each cap of ``before`` that it lacks or has looser; ``least``: the number in a value."""
    return {**now, **{k: v for k, v in before.items() if k in LOWER_ONLY and (k not in now or least(v) < least(now[k]))}}


def _registry_fault(root, good: dict) -> str:
    """Why the registry gives no project: it is no mapping, or none is left where one was read before."""
    from . import graph, projects
    f = projects.registry_file(root)
    data = graph.load_yaml(f.read_text(encoding="utf-8")) if f is not None and f.is_file() else None
    if isinstance(data, dict) or (data is None and not good):
        return ""
    return f"{projects.REGISTRY} is " + ("not a mapping" if data is not None else "missing or empty") + \
        "; {} is a registry with no project"


def _tree_faults(cfg, src, good: dict) -> list[str]:
    """Why what the groups hand down is not known for any project: config.json or the tree's file cannot be read, its v
    is not one this engine reads, or the file that handed a cap down is gone."""
    from . import scopes
    out = [f for f in (cfg.error, *src.tree.problems, src.wrong) if f]
    if not out and any(p["above"] for p in good.values()) and not scopes.raw(cfg)[0]:
        out = [f"{scopes.FILE} is missing or empty; v: 1 alone hands nothing down"]
    return out


def _projects(cfg, good: dict, at=None) -> tuple[dict, list[str]]:
    """({name: {roots, limits, from, own, above}}, what is wrong): each project's caps, ``from`` naming the node of each:
    the tighter of its ``own`` and of what its ancestors in the scope tree hand down (``above``, {cap: [value, node]},
    brain.inherit). What cannot be read keeps the last good caps (``good``, read ``at``), never looser for a broken file:
    all of them for the registry, those from above for the tree or a chain, a project's own for its entry. What can be
    read counts as it is written, looser included."""
    from . import inherit, projects
    held = _held("caps", at) if good else ""
    try:
        if fault := _registry_fault(cfg.root, good):
            return good, [f"registry: {fault}{held}"]
        raw = projects.raw(cfg.root)
        src = inherit.source_of(cfg)
        loaded = projects.guarded(cfg.root)   # a project not loaded yet keeps its caps
    except (Exception, SystemExit) as exc:   # a registry that does not load leaves the last good caps
        return good, [f"registry: {exc}{held}"]
    faults = _tree_faults(cfg, src, good)
    errors, out = [f + held for f in faults if f != cfg.error], {}   # config.json's is said with the limits
    for p in loaded:
        before = good.get(p.name) or {"own": {}, "above": {}}
        own, wrong = project_limits(raw.get(p.name))
        errors += [f"project {p.name}: {e}" + (held if before["own"] else "") for e in wrong]
        if wrong:
            own = _tighter(own, before["own"], lambda v: v)
        down, broken = inherit.handed([f"usage.{k}" for k in LOWER_ONLY], p.name, src)
        above = {k: list(down[f"usage.{k}"]) for k in LOWER_ONLY if f"usage.{k}" in down}
        if faults or (broken and src.v >= inherit.SETTINGS_V):   # at v: 1 a group hands nothing down, broken or not
            errors += [] if faults else [e + held for e in broken]
            above = _tighter(above, before["above"], lambda v: v[0])
        best = {k: min(c, key=lambda v: v[0]) for k in LOWER_ONLY
                if (c := [*([above[k]] if k in above else []), *([[own[k], p.name]] if k in own else [])])}
        out[p.name] = {"roots": [os.path.normcase(os.path.abspath(r)) for r in (str(p.root), *map(str, p.production))],
                       "limits": {k: v for k, (v, _) in best.items()}, "from": {k: node for k, (_, node) in best.items()},
                       "own": own, "above": above}
    return out, list(dict.fromkeys(errors))


def _limits(cfg, over, good: dict, at=None) -> tuple[dict, list[str]]:
    """(the limits of the brain's own config.json ``cfg``, each cap lowered by the file ``$BRAIN_CONFIG`` names, ``over``,
    what is wrong). A config.json that cannot be read, or is gone, keeps the last good limits (``good``, read ``at``)."""
    usage = _usage(cfg)
    lim, errors = limits_of(usage.get("guard"))
    fault = cfg.error or ("config.json is gone" if cfg.file is None and at else "")
    if fault:
        lim.update({k: v for k, v in good.items() if k in DEFAULTS})
        errors.append(fault + (_held("limits", at) if good else ""))
    if over is None:
        return lim, errors
    guard = _usage(over).get("guard")
    lower, wrong = project_limits({"usage": {k: v for k, v in guard.items() if k in LOWER_ONLY}}
                                  if isinstance(guard, dict) else None)
    lim.update({k: min(lim[k], v) for k, v in lower.items()})
    return lim, errors + [f"$BRAIN_CONFIG: {e}" for e in ([over.error] if over.error else []) + wrong]


def _owner(cfg) -> str:
    """Whose allow a refusal names; a registry that cannot be read never stops the guard for it."""
    from . import config
    try:
        return config.owner(cfg)
    except Exception:  # noqa: BLE001 - its stores are found through the registry, whose fault is said already
        return config.NO_OWNER


def _usage(cfg) -> dict:
    return cfg.data["usage"] if isinstance(cfg.data.get("usage"), dict) else {}


def _tree_file(cfg) -> list | None:
    """[the scope tree's file, its stat] when config.json names it, where :func:`_sources` does not look."""
    named = cfg.data.get("scopes")
    if not isinstance(named, str) or not named:
        return None
    f = cfg.root / named
    return [str(f), _stat(f)]


def settings(cwd: str) -> dict:
    """{limits, errors, projects: {name: {roots, limits, from, own, above}}, owner, plugin, master_budget}: built from the
    personal brain's config.json, registry and scope tree (brain.paths.brain_dir, whatever the folder ``cwd`` holds;
    PyYAML: ~100 ms), kept in <BRAIN_HOME>/cache/governor.json under the key of their files' mtimes and sizes (~1 ms).
    A config.json that ``$BRAIN_CONFIG`` names elsewhere only lowers the caps (:data:`LOWER_ONLY`); the rest, the registry
    and the tree stay the brain's own (brain.config.anchored)."""
    base = paths.brain_dir(cwd or None, worktree=False) or cwd or None
    key = _sources(base)
    cache = paths.brain_home() / "cache" / "governor.json"
    kept = _read_json(cache)
    if _fresh(kept, key):
        return kept["settings"]
    from . import config   # the slow path: only when a source changed

    named = config.load(Path(base) if base else None)
    cfg = config.anchored(named) or named
    good, known, read = _last_good(kept, base)
    lim, errors = _limits(cfg, named if cfg is not named else None, good, read.get("limits"))
    projs, errs = _projects(cfg, known, read.get("projects"))
    now = _iso(_now())
    read = {"limits": now if cfg.file is not None and not cfg.error else read.get("limits"),
            "projects": now if not errs and not cfg.error else read.get("projects")}
    mb = _usage(cfg).get("master_budget")   # a master's budget without a brief (brain.sessions, brain.budget)
    out = {"limits": lim, "errors": errors + errs, "projects": projs, "owner": _owner(cfg),
           "plugin": config.claude(cfg)["plugin"],
           "master_budget": mb if isinstance(mb, int) and not isinstance(mb, bool) and mb > 0 else None}
    try:
        _write_whole(cache, {"key": key, "base": str(base), "tree": _tree_file(cfg), "read": read, "settings": out})
    except OSError:
        pass
    return out


def project_of(folder: str, st: dict) -> str:
    """The registered project whose root (or production checkout) holds ``folder``, the deepest; '' for none."""
    f = os.path.normcase(os.path.abspath(folder or "."))
    best, depth = "", -1
    for name, p in st["projects"].items():
        for r in p["roots"]:
            if _under(f, r) and len(r) > depth:
                best, depth = name, len(r)
    return best


def project_here(folder: str, st: dict) -> str:
    """The project whose caps hold in ``folder`` (:func:`place`)."""
    return place(folder, [(r, name) for name, p in st["projects"].items() for r in p["roots"]])


def place(folder: str | Path, roots: list[tuple[str, str]]) -> str:
    """The project of ``roots``, [(its root or production checkout, its name)], that ``folder`` belongs to: the deepest
    that holds it; '' for none. A linked worktree is its main checkout's wherever it is kept, another project's folder
    included: the work goes to worktrees, whose place says nothing of the project. One registered at or under the
    worktree's own top is itself."""
    def holds(d) -> tuple[str, str]:
        f = os.path.normcase(os.path.abspath(d))
        return max((rn for rn in roots if _under(f, rn[0])), key=lambda rn: len(rn[0]), default=("", ""))
    root, name = holds(folder or ".")
    here = Path(folder or ".").resolve()
    twin = paths.main_twin(here)
    if twin == here or (name and _under(os.path.normcase(os.path.realpath(root)),
                                        os.path.normcase(str(paths.worktree_top(here))))):
        return name
    return holds(twin)[1] or name


def _under(f: str, root: str) -> bool:
    return f == root or f.startswith(root.rstrip("\\/") + os.sep)


def cap_from(st: dict, project: str, key: str) -> str:
    """The node that lowers ``key`` for ``project`` under config.json's, '' when config.json's holds."""
    p = st["projects"].get(project) or {}
    value = (p.get("limits") or {}).get(key)
    return str((p.get("from") or {}).get(key) or project) if value is not None and value < st["limits"][key] else ""


def caps(st: dict, project: str) -> dict:
    """The caps in force for ``project``: config.json's, each lowered by what its chain hands down and its own, never
    raised."""
    lim = dict(st["limits"])
    own = (st["projects"].get(project) or {}).get("limits") or {}
    for k in LOWER_ONLY:
        if k in own:
            lim[k] = min(lim[k], own[k])
    return lim


# --- the quota -----------------------------------------------------------------------------------------------------

def _tail_lines(f: Path, size: int = 65536) -> list[str]:
    try:
        with open(f, "rb") as fh:
            fh.seek(0, 2)
            n = fh.tell()
            fh.seek(max(0, n - size))
            return fh.read().decode("utf-8", "replace").splitlines()[1 if n > size else 0:]
    except OSError:
        return []


def _tail_log(f: Path, size: int = 65536) -> list[str]:
    """The last lines of a rotated log (brain.stateio.rotate_log): the tail of its newest monthly file, then of the live
    one, so that the month's turn hides nothing recent."""
    return [line for p in stateio.log_files(f)[-2:] for line in _tail_lines(p, size)]


def _stands_in(status: dict, r: dict) -> bool:
    """Whether the last forecast's percent stands in for the reading ``r`` (wi-brain-quota-pools): the same account's
    does, another's never; when either names no account, only a percent that is not lower, so that an account not known
    never loosens a threshold."""
    of, on = status.get("account"), r.get("account")
    return of == on if of and on else status["pct_now"] >= r["pct"]


def _figures(status: dict, r: dict) -> tuple[dict | None, bool]:
    """({usd_per_pct, pct_h}, None when not known; whether they are the strictest known) for the reading ``r`` when the
    last forecast's machine names several accounts (its ``guard`` figures, brain.quota): a weekly forecast's own for a
    reading of its account, or those with the unnamed readings that reset with it when that account has too few; for
    any other reading the strictest known, so that neither another account's forecast nor one of no known account
    loosens a cap. (None, False) with one account: the forecast is read as is."""
    guard = status.get("guard")
    if not isinstance(guard, dict):
        return None, False
    own = {"usd_per_pct": (status.get("conversion") or {}).get("usd_per_pct"),
           "pct_h": (status.get("pace") or {}).get("pct_h")}
    strict = not (status.get("account") and status["account"] == r.get("account"))
    if strict:
        own = guard.get("strict")
    elif status.get("window") != "week" or not own["usd_per_pct"]:
        own = guard.get("near")
    own = own if isinstance(own, dict) else {}
    return {k: float(v) if isinstance(v := own.get(k), (int, float)) and not isinstance(v, bool) and v >= least
            else None for k, least in (("usd_per_pct", 1e-9), ("pct_h", 0))}, strict


def strict_hint(q: dict) -> str:
    """What clears a refusal made on the strictest account's rate (:func:`_figures`), '' when it was not."""
    return ("; counted at the strictest account's rate, the last forecast not being of the account last read: "
            "a session of this account that notes its own reading (brain usage quota --observe) replaces it"
            ) if q.get("strict") else ""


def quota_now(now: datetime, lim: dict) -> dict:
    """The windows in force, {window: {pct, at, how}} (how: read, the reading as noted; forecast, the last brain
    usage quota's percent now, for a reading it stands in for, :func:`_stands_in`; plus the week's last pace up to
    fresh_minutes past it), the newest reading's time, whether the machine notes readings, and the $ per % of the
    week; with several accounts, ``figures``: the $ per % and the pace :func:`_figures` gives."""
    home = paths.brain_home() / "usage"
    readings = []
    for line in _tail_log(home / "quota.jsonl"):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get("window") in WINDOWS and isinstance(r.get("pct"), (int, float)) \
                and _dt(r.get("at")) and _dt(r.get("resets")):
            readings.append(r)
    status = _read_json(home / "quota.json")
    status = status if isinstance(status, dict) else {}
    newest = max((_dt(r["at"]) for r in readings), default=None)
    out: dict = {"windows": {}, "newest": _iso(newest) if newest else None,
                 "opted_in": bool(newest and newest >= now - OPTED_IN), "usd_per_pct": None}
    conv = status.get("conversion") if isinstance(status.get("conversion"), dict) else {}
    if isinstance(conv.get("usd_per_pct"), (int, float)) and not isinstance(conv["usd_per_pct"], bool) \
            and conv["usd_per_pct"] > 0:
        out["usd_per_pct"] = float(conv["usd_per_pct"])
    sh = status.get("session_hour") if isinstance(status.get("session_hour"), dict) else {}
    out["session_hour_usd"] = float(sh["usd"]) if isinstance(sh.get("usd"), (int, float)) and sh["usd"] > 0 else None
    for w in WINDOWS:
        live = [r for r in readings if r["window"] == w and _dt(r["resets"]) > now >= _dt(r["at"]) - timedelta(minutes=5)]
        if not live:
            continue
        r = max(live, key=lambda x: _dt(x["at"]))
        pct, at, how = float(r["pct"]), _dt(r["at"]), "read"
        if w == "week" and status.get("window") == "week" and isinstance(status.get("pct_now"), (int, float)):
            s_at, s_resets = _dt(status.get("now")), _dt(status.get("resets"))
            if s_at and s_resets and s_resets > now and s_at > at and abs(s_resets - _dt(r["resets"])) < \
                    timedelta(minutes=5) and _stands_in(status, r):
                if isinstance(status.get("guard"), dict) and not status.get("conversion"):
                    pct = max(pct, float(status["pct_now"]))   # nothing converted since: the pace runs from the reading
                else:
                    pct, at, how = float(status["pct_now"]), s_at, "forecast"
        base = pct   # as read at ``at``, before the pace: brain.wavegate projects from it
        pace = (status.get("pace") or {}).get("pct_h") if w == "week" else None
        figures, strict = _figures(status, r) if w == "week" else (None, False)
        if figures:
            out["strict"] = strict
            pooled = status["guard"].get("pooled")
            out["pooled"] = float(pooled) if isinstance(pooled, (int, float)) and pooled > 0 else None
            out["figures"], out["usd_per_pct"], pace = figures, figures["usd_per_pct"], figures["pct_h"]
        if isinstance(pace, (int, float)) and pace > 0:
            hours = min(max(0.0, (now - at).total_seconds() / 3600), lim["fresh_minutes"] / 60)
            pct += pace * hours
            how += f" + {pace:.2f} %/h x {hours:.1f} h"
        out["windows"][w] = {"pct": round(min(pct, 100.0), 1), "at": _iso(at), "how": how,
                             "resets": r["resets"], "base_pct": round(base, 2)}
    return out


# --- the sessions --------------------------------------------------------------------------------------------------

def app_sessions(now: datetime, horizon: timedelta) -> list[dict] | None:
    """The desktop app's sessions whose file changed within ``horizon``: {id, cli, title, archived, active (its last
    activity), created}; None when the app is not on this machine. Each file is parsed once per change (a cache in
    <BRAIN_HOME>/cache/governor-app.json)."""
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return None
    root = Path(base) / "Claude-Data"
    files = [*root.glob("*/claude-code-sessions/*/*/local_*.json")]
    if not files:
        return None if not any(root.glob("*/claude-code-sessions")) else []
    cache_f = paths.brain_home() / "cache" / "governor-app.json"
    cache = _read_json(cache_f)
    cache = cache if isinstance(cache, dict) else {}
    out, fresh, changed = [], {}, False
    floor = (now - horizon).timestamp()
    for f in files:
        st = _stat(f)
        if not st or st[0] / 1e9 < floor:
            continue
        key = str(f)
        hit = cache.get(key)
        if not (isinstance(hit, dict) and hit.get("stat") == st):
            data = _read_json(f)
            if not isinstance(data, dict) or not data.get("sessionId"):
                continue
            hit = {"stat": st, "id": str(data["sessionId"]), "cli": str(data.get("cliSessionId") or ""),
                   "title": str(data.get("title") or ""), "archived": bool(data.get("isArchived")),
                   "active": data.get("lastActivityAt"), "created": data.get("createdAt")}
            changed = True
        fresh[key] = hit
        out.append(hit)
    if changed or set(fresh) != set(cache):
        try:
            cache_f.parent.mkdir(parents=True, exist_ok=True)
            cache_f.write_text(json.dumps(fresh, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return out


def _ms(dt: datetime) -> float:
    return dt.timestamp() * 1000


def _record_class(cli: str) -> str:
    """The task class the session record of ``cli`` holds (its brief's), else ''."""
    if not cli:
        return ""
    sr = _read_json(paths.sessions_dir() / f"{cli}.json")
    return str(sr.get("task_class") or "") if isinstance(sr, dict) else ""


def _starts(now: datetime) -> list[dict]:
    """The brainstorm starts this hook let through in the last :data:`PENDING`."""
    out = []
    for line in _tail_log(paths.brain_home() / "usage" / "starts.jsonl", 16384):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        at = _dt(r.get("at")) if isinstance(r, dict) else None
        if at and now - PENDING <= at <= now + timedelta(minutes=1) and r.get("brainstorm"):
            out.append(r)
    return out


def _records(since: float) -> list[tuple[str, float]]:
    """(session id, when it changed) of each session record written after ``since``."""
    try:
        entries = list(os.scandir(paths.sessions_dir()))
    except OSError:
        return []
    out = []
    for e in entries:
        if e.name.endswith(".json") and e.name.count(".") == 1:
            m = e.stat().st_mtime
            if m >= since:
                out.append((e.name[:-5], m))
    return out


EVENTS_TAIL = 131072    # bytes of a month's session events read back: some hundred starts and ends
STARTED = timedelta(hours=24)   # a program's session started before that is not looked for: a lot's longest bound
ENTRYPOINT = re.compile(rb'"entrypoint"\s*:\s*"([^"]+)"')


def _open_sessions(now: datetime) -> dict[str, str]:
    """{session: its transcript} of those started in the last :data:`STARTED` and not ended, from the ledger's session
    events."""
    begun: dict[str, str] = {}
    for line in _tail_log(paths.ledger_dir() / "events.jsonl", EVENTS_TAIL):
        try:
            ev = json.loads(line) if '"session_' in line else None
        except ValueError:
            continue
        sid = str(ev.get("session_id") or "") if isinstance(ev, dict) else ""
        if sid and ev.get("event") == "session_start":
            at = _dt(ev.get("at"))
            if at and at >= now - STARTED:
                begun[sid] = str(ev.get("transcript") or "")
        elif sid and ev.get("event") == "session_end":
            begun.pop(sid, None)
    return begun


def _headless(begun: dict[str, str], since: float, shown: set[str]) -> set[str]:
    """The sessions a program runs now (``claude -p``, an SDK run) and that the app does not show (``shown``, its
    ids): of those ``begun`` and not ended, the ones whose transcript was written after ``since`` (a killed one leaves
    no end) and is a program's by the entrypoint Claude Code writes in it (``sdk-cli``, ``sdk-py``, ``sdk-ts``). Their
    session record says nothing in time: it is written when a turn ends."""
    return {sid for sid, rel in begun.items() if rel and sid not in shown and _writes_as_program(rel, since)}


def _writes_as_program(rel: str, since: float) -> bool:
    f = paths.projects_dir() / rel
    st = _stat(f)
    if not st or st[0] / 1e9 < since:
        return False
    try:
        with open(f, "rb") as fh:   # each message carries it: the first ones, else the last (a long prompt first)
            found = ENTRYPOINT.search(fh.read(65536))
            if not found and st[1] > 65536:
                fh.seek(max(0, st[1] - 65536))
                found = ENTRYPOINT.search(fh.read())
    except OSError:
        return False
    return bool(found) and found.group(1).startswith(b"sdk")


def _night_sessions() -> set[str] | None:
    """The sessions of the night's run in progress; None when none runs."""
    from . import shutdown
    if not (shutdown.locks_dir() / "night.lock").exists():   # the usual case, in a hook: nothing more is imported
        return None
    from . import nightqueue
    return nightqueue.running()


def _with_night(ids: set[str], night: set[str] | None) -> int:
    """How many headless sessions ``ids`` and the night's run (:func:`_night_sessions`) make: the run is one session, its
    lot in flight, whatever its lots left."""
    return len(ids) if night is None else len(ids - night) + 1


def sessions_now(now: datetime, lim: dict) -> dict:
    """{running, headless, brainstorms, source, brainstorm_titles}: the sessions running in parallel and the open
    brainstorms, from the app's session files (else the session records), plus the brainstorm starts not shown yet.
    ``headless``: the ones no one of these shows, a program's running now (:func:`_headless`) and the night's lot in
    flight; said, never counted in the cap."""
    live = timedelta(minutes=lim["live_minutes"])
    bs_horizon = timedelta(hours=lim["brainstorm_hours"])
    title_re = re.compile(lim["brainstorm_title"], re.I)
    app = app_sessions(now, max(live, bs_horizon))
    running, brainstorms, titles = 0, 0, []
    pending, night = _starts(now), _night_sessions()
    if app is not None:
        source = "app"
        shown = {s["cli"] for s in app}
        for s in app:
            if s["archived"]:
                continue
            active = s["active"] if isinstance(s["active"], (int, float)) else 0
            if active >= _ms(now - live):
                running += 1
            if active < _ms(now - bs_horizon):
                continue
            started = [p for p in pending if p.get("title") == s["title"] and isinstance(s["created"], (int, float))
                       and s["created"] >= _ms(_dt(p["at"])) - 60_000]
            for p in started:
                pending.remove(p)
            if started or title_re.search(s["title"]) or _record_class(s["cli"]) == "brainstorm":
                brainstorms += 1
                titles.append(s["title"])
    else:
        source = "records"
        records = _records((now - max(live, bs_horizon)).timestamp())
        records = [r for r in records if r[0] not in (night or ())]   # the night is said beside, never here too
        shown = {cli for cli, m in records if m >= (now - live).timestamp()}
        running = len(shown)
        for cli, m in records:
            if m >= (now - bs_horizon).timestamp() and _record_class(cli) == "brainstorm":
                brainstorms += 1
                titles.append(cli)
    brainstorms += len(pending)
    titles += [str(p.get("title") or "") for p in pending]
    headless = _with_night(_headless(_open_sessions(now), (now - live).timestamp(), shown), night)
    return {"running": running, "headless": headless, "brainstorms": brainstorms, "source": source,
            "brainstorm_titles": titles}


def is_brainstorm(inp: dict, lim: dict) -> bool:
    """Whether a start_session call starts a brainstorm: its brief's class or tag, or its title."""
    brief = "\n".join(str(inp.get(k) or "") for k in ("prompt", "background"))
    title = str(inp.get("title") or "")
    return bool(BRAINSTORM_BRIEF.search(brief) or BRAINSTORM_BRIEF.search(title)
                or re.search(lim["brainstorm_title"], title, re.I))


# --- the machine ---------------------------------------------------------------------------------------------------

def performance_info() -> dict | None:
    """Windows' GetPerformanceInfo in bytes: {commit_total, commit_limit, physical_total, physical_available,
    kernel_nonpaged, processes}; None elsewhere or when it cannot be read (brain.resources reads it too)."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class Info(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("CommitTotal", ctypes.c_size_t),
                        ("CommitLimit", ctypes.c_size_t), ("CommitPeak", ctypes.c_size_t),
                        ("PhysicalTotal", ctypes.c_size_t), ("PhysicalAvailable", ctypes.c_size_t),
                        ("SystemCache", ctypes.c_size_t), ("KernelTotal", ctypes.c_size_t),
                        ("KernelPaged", ctypes.c_size_t), ("KernelNonpaged", ctypes.c_size_t),
                        ("PageSize", ctypes.c_size_t), ("HandleCount", wintypes.DWORD),
                        ("ProcessCount", wintypes.DWORD), ("ThreadCount", wintypes.DWORD)]
        info = Info()
        info.cb = ctypes.sizeof(Info)
        if not ctypes.windll.psapi.GetPerformanceInfo(ctypes.byref(info), info.cb):
            return None
    except (OSError, AttributeError, ValueError):
        return None
    page = info.PageSize or 4096   # the counts are in pages
    return {"commit_total": info.CommitTotal * page, "commit_limit": info.CommitLimit * page,
            "physical_total": info.PhysicalTotal * page, "physical_available": info.PhysicalAvailable * page,
            "kernel_nonpaged": info.KernelNonpaged * page, "processes": int(info.ProcessCount)}


def memory_info() -> dict:
    """The machine's memory measures: {committed, available_gb, commit_free_gb}. ``committed``: Windows' commit charge
    in % of its commit limit (what it promised, RAM plus page file), elsewhere the memory in use in % (/proc/meminfo);
    ``available_gb``: the RAM available now, in GB; ``commit_free_gb``: what can still be promised, in GB (Windows: the
    commit limit minus the commit charge; elsewhere MemAvailable plus SwapFree). A measure that cannot be read is
    None."""
    if os.name == "nt":
        return performance_memory(performance_info())
    try:
        text = Path("/proc/meminfo").read_text(encoding="ascii")
    except OSError:
        return {"committed": None, "available_gb": None, "commit_free_gb": None}
    return meminfo(text)


def performance_memory(perf: dict | None) -> dict:
    """The three measures from GetPerformanceInfo's numbers (:func:`performance_info`, in bytes)."""
    if not perf:
        return {"committed": None, "available_gb": None, "commit_free_gb": None}
    limit, total = perf.get("commit_limit"), perf.get("commit_total")
    ok = isinstance(limit, int) and isinstance(total, int) and limit > 0 and total >= 0
    return {"committed": round(100.0 * total / limit, 1) if ok else None,
            "available_gb": round(perf["physical_available"] / 2 ** 30, 1)
            if isinstance(perf.get("physical_available"), int) else None,
            "commit_free_gb": round(max(0, limit - total) / 2 ** 30, 2) if ok else None}


def meminfo(text: str) -> dict:
    """The three measures from /proc/meminfo's text (kB): the memory in use in %, MemAvailable in GB, MemAvailable
    plus SwapFree in GB (what can still be given without the kernel's overcommit)."""
    kb = {m.group(1): int(m.group(2)) for m in re.finditer(r"^(\w+):\s+(\d+)", text, re.M)}
    avail = kb.get("MemAvailable")
    return {"committed": round(100.0 * (1 - avail / kb["MemTotal"]), 1) if kb.get("MemTotal") and avail is not None
            else None, "available_gb": round(avail / 2 ** 20, 1) if avail is not None else None,
            "commit_free_gb": round((avail + kb.get("SwapFree", 0)) / 2 ** 20, 2) if avail is not None else None}


def memory_pct() -> float | None:
    """The committed measure alone (:func:`memory_info`), None when it cannot be read."""
    return memory_info().get("committed")


def memory_text(committed: float | None, available_gb: float | None, lim: dict,
                free_gb: float | None = None) -> str:
    """The measures and their thresholds, in words: brain usage guard, a refusal, brain status. With
    ``memory_free_gb`` set, the committed measure's threshold is the GB of commit left (``free_gb``)."""
    c = f"{committed:.1f} % committed" if committed is not None else "committed unknown"
    a = f"{available_gb:.1f} GB of RAM available" if available_gb is not None else "available RAM unknown"
    floor, headroom = lim["memory_available_gb"], lim.get("memory_free_gb") or 0
    if headroom:
        f = f"{free_gb:.2f} GB of commit left" if free_gb is not None else "commit left unknown"
        c = f"{c}, {f} (refused under {headroom:g} GB)"
    else:
        c = f"{c} (refused from {lim['memory']:g} %)"
    return f"{c}, {a}" + (f" (refused under {floor:g} GB)" if floor else " (no floor)")


def memory_refusal(committed: float | None, available_gb: float | None, lim: dict,
                   free_gb: float | None = None) -> str:
    """'' when the measures let a start through, else the one that refuses ('committed', 'available'), or 'both'.
    The committed measure is its percent, or with ``memory_free_gb`` set its GB of commit left (``free_gb``): the
    percent is then not read."""
    headroom = lim.get("memory_free_gb") or 0
    over = (free_gb is not None and free_gb < headroom) if headroom else \
        (committed is not None and committed >= lim["memory"])
    low = available_gb is not None and available_gb < lim["memory_available_gb"]
    return "both" if over and low else "committed" if over else "available" if low else ""


# --- the override --------------------------------------------------------------------------------------------------

def allow_file() -> Path:
    return paths.brain_home() / "usage" / "allow.json"


def ended_file() -> Path:
    """The ends of the account's lift this machine knows (brain.accountlift)."""
    return allow_file().with_name("allow-ended.jsonl")


def owners_file(target) -> bool:
    """Whether ``target`` says what is lifted here, so that a session's write that names it is refused (brain.guards):
    the override, the ends of the account's lift, and in the seat stream's store its derived newest line and its repo.
    The path as it is written: not a folder that holds them, a glob nor a link (docs/guards.md says what passes)."""
    here = [os.path.normcase(os.path.abspath(str(p))) for p in (target, allow_file(), ended_file(), paths.brain_home())]
    if here[0] in here[1:3]:
        return True
    parts = here[0].removeprefix(here[3].rstrip("\\/") + os.sep).split(os.sep)
    return len(parts) >= 3 and parts[0] == "stream" and (parts[2:] == ["allow.json"] or parts[2] == "repo.git")


def override_until(now: datetime) -> dict | None:
    """The owner's override (brain usage allow) while it holds: {until, reason, at, checks}, else None. One whose
    time has passed is ended (:func:`_expire`)."""
    f = allow_file()
    data = _read_json(f)
    until = _dt(data.get("until")) if isinstance(data, dict) else None
    if until and until > now:
        return data
    if until:
        return _expire(f, now)
    return None


def _expire(f: Path, now: datetime) -> dict | None:
    """End the override file ``f`` whose time has passed, its end written once to the guards ledger: the file is
    claimed first (renamed), so that two hooks never both write it, then read again: an allow the owner wrote since
    (it holds) is put back, never deleted. Returns the override that holds after it, else None."""
    claim = f.with_name(f".{f.name}.{os.getpid()}.ending")
    try:
        os.replace(f, claim)
    except OSError:   # another process claimed it, or it is gone
        return None
    data = _read_json(claim)
    until = _dt(data.get("until")) if isinstance(data, dict) else None
    if until and until > now:   # the owner's new allow, written between the read and the claim: it stays
        try:
            if not f.exists():
                os.replace(claim, f)
                return data
        except OSError:
            pass
        _unlink(claim)
        return override_until(now)
    _unlink(claim)
    if until:
        _ledger(_ended(data, "expired"))
    return None


def _unlink(f: Path) -> None:
    try:
        f.unlink()
    except OSError:
        pass


def lifted_checks(override: dict | None) -> tuple[str, ...]:
    """The checks an override lifts: its ``checks`` (the liftable ones, critical with warn); an override written
    before 0.5.1 has no ``checks`` key and lifts every liftable check (a stale reading is none: that override lifted
    it under 0.5.0, and no longer does); any other value lifts none."""
    if not override:
        return ()
    if "checks" not in override:
        return LIFTABLE
    checks = override["checks"]
    if not isinstance(checks, list):
        return ()
    return tuple(c for c in LIFTABLE if c in checks or (c == "warn" and "critical" in checks))


def implied(check: str) -> tuple[str, ...]:
    """The checks lifting ``check`` lifts: critical lifts warn too (the same windows, past the higher threshold)."""
    return (check, "warn") if check == "critical" else (check,)


def _ledger(rec: dict) -> None:
    """A line of the guards ledger (when it exists), the usage guard's: an allow, its end, a decision."""
    d = paths.ledger_dir()
    if os.environ.get("BRAIN_CAPTURE", "1") == "0" or not d.is_dir():
        return
    rec = {"at": _iso(_now()), "event": "guard", "guard": GUARD, **rec}
    timing.append(d / f"guards-{rec['at'][:7]}.jsonl", rec)  # the guards ledger's lock (brain.timing)


def _ended(data: dict, why: str) -> dict:
    """The ledger line of an override's end (``why``: ended, expired)."""
    return {"check": "allow", "decision": "ended", "why": why, "checks": list(lifted_checks(data)),
            "since": data.get("at"), "until": data.get("until"), "reason": data.get("reason", "")}


def _names(checks, hours: float) -> list[str]:
    """The checks an allow names (default :data:`DEFAULT_LIFT`), each once; ValueError for one it never lifts, or
    for checks named with --hours 0 (which ends the whole override)."""
    if checks and hours <= 0:
        raise ValueError("--hours 0 ends the whole override: give no --check with it")
    names = list(DEFAULT_LIFT if not checks else dict.fromkeys(checks))
    bad = [c for c in names if c not in LIFTABLE]
    if bad:
        raise ValueError(f"{', '.join(bad)}: not a check brain usage allow lifts (one of {', '.join(LIFTABLE)}; "
                         "a stale reading is refreshed by one get_usage call, never lifted)")
    return names


def _write_whole(f: Path, rec: dict) -> None:
    """Whole or absent, never deleted first: a hook never reads half of it, nor none."""
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f".{f.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, f)
    finally:
        _unlink(tmp)


def allow(hours: float = ALLOW_HOURS, reason: str = "", now: datetime | None = None,
          checks: list[str] | tuple[str, ...] | None = None, account=None) -> dict:
    """``brain usage allow``: lift ``checks`` (default :data:`DEFAULT_LIFT`, the memory and session caps; never
    ``stale``) for ``hours``; the owner's, in their own terminal (brain.guards refuses it to a session). An allow
    adds to the one in force (its checks kept, the later end kept), so following the hint of one refusal never undoes
    the allow of another; ``hours`` 0 ends the override, whatever it lifts. Each allow and each end are written to the
    guards ledger (an end once: an override found past its time is ended as expired). ``account``, with the
    ``account`` scope: the account's lift (brain.accountlift.Account), which leaves out of the override in force the
    checks it says are over, and gives the record its ``account``, each of the account's checks with its own end, and
    ``account_of``, the account they are for."""
    now = now or _now()
    names = _names(checks, hours)
    f = allow_file()
    old = override_until(now)   # an override past its time is ended here, as expired
    if hours <= 0:
        if f.exists():
            _unlink(f)
            if old:
                _ledger(_ended(old, "ended"))
        return {}
    if account:
        old = account.still(old)
    until = now + timedelta(hours=hours)
    kept = [c for c in lifted_checks(old) if c not in names] if old else []
    if old and (_dt(old.get("until")) or until) > until:
        until = _dt(old["until"])
    rec = {"v": 1, "at": _iso(now), "until": _iso(until), "reason": reason, "checks": names + kept}
    part = {"account": account.part(names, now + timedelta(hours=hours)), "account_of": account.account} \
        if account else {}
    rec.update(part)
    _write_whole(f, rec)
    _ledger({"check": "allow", "decision": "allowed", "checks": rec["checks"], "added": names, "since": rec["at"],
             "until": rec["until"], "reason": reason, **part})
    return rec


def _env_allowed(check: str) -> bool:
    """BRAIN_GUARD_ALLOW in Claude Code's environment: usage (or all) lifts every check, usage:CHECK that one."""
    names = {w.strip().lower() for w in os.environ.get("BRAIN_GUARD_ALLOW", "").split(",") if w.strip()}
    return bool(names & {"usage", "all"} or any(check in implied(n[6:]) for n in names if n.startswith("usage:")))


# --- the decision --------------------------------------------------------------------------------------------------

def _session_hour(lim: dict, q: dict) -> tuple[float, bool]:
    """The session-hour the sessions cap divides by, and whether it is the measured one. The measured session-hour
    (its agents' included, brain.quota) counts only when usage.guard.session_hour_measured is true, and then only
    above the configured one: by default the cap is the configured session_hour_usd's."""
    measured = q.get("session_hour_usd")
    applied = bool(lim["session_hour_measured"] and measured and measured > lim["session_hour_usd"])
    return (measured if applied else lim["session_hour_usd"]), applied


def quota_cap(lim: dict, q: dict, hour_usd: float) -> int | None:
    """The parallel sessions the week's room pays for, the master's share kept; None without a week or a $ per %. On a
    machine of several accounts, one account's rate alone never brings it to 0: 1 at least, unless every account
    pooled (``pooled``, the rate of a machine that tells none apart) gives 0 too."""
    week = q["windows"].get("week")

    def paid(rate: float) -> int:
        return max(0, math.floor((100 - week["pct"]) * rate / max(1e-9, lim["wave_hours"] * hour_usd)) - 1)

    if not week or not q["usd_per_pct"]:
        return None
    cap = paid(q["usd_per_pct"])
    if cap == 0 and q.get("figures") and not (q.get("pooled") and paid(q["pooled"]) == 0):
        return 1
    return cap


def state(payload: dict, now: datetime | None = None) -> dict:
    """What the governor sees for ``payload``: the tool's kind, the project, the caps, the quota, the sessions, the
    memory, the override."""
    now = now or _now()
    tool = payload.get("tool_name") or ""
    inp = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    cwd = str(inp.get("cwd") or payload.get("cwd") or os.getcwd()) if kind(tool) == "session" else \
        str(payload.get("cwd") or os.getcwd())
    st = settings(str(payload.get("cwd") or os.getcwd()))
    project = project_here(cwd, st)
    lim = caps(st, project)
    k = kind(tool)
    out = {"now": _iso(now), "tool": tool, "kind": k, "project": project, "caps": lim, "owner": st["owner"],
           "plugin": st["plugin"], "errors": st["errors"], "quota": quota_now(now, lim),
           "caps_from": {k: node for k in LOWER_ONLY if (node := cap_from(st, project, k))}}
    if k == "session":
        out["sessions"] = sessions_now(now, lim)
        out["brainstorm"] = is_brainstorm(inp, lim)
    if k in ("session", "workflow"):
        mem = memory_info()
        out["memory"], out["ram_available_gb"] = mem.get("committed"), mem.get("available_gb")
        out["commit_free_gb"] = mem.get("commit_free_gb")
    q = out["quota"]
    out["session_hour_usd"], out["session_hour_applied"] = _session_hour(lim, q)
    if (paid := quota_cap(lim, q, out["session_hour_usd"])) is not None:
        out["quota_cap"] = paid
    out["override"] = override_until(now)
    if lim.get("wave_quota"):   # the wave quota gate (brain.wavegate): a start_session that starts a stream now
        from . import wavegate
        out["wave"] = wavegate.for_start(k, lim, inp, str(payload.get("session_id") or ""), now, q)
    return out


def _how_to_note() -> str:
    return ("call get_usage, then note each window it shows: brain usage quota --observe PCT --resets RESETS_AT "
            "(and --window 5h for the 5-hour one)")


def verdict(s: dict, skip=()) -> tuple[str, str, str] | None:
    """(decision, check, reason) for the state ``s`` (:func:`state`): deny or ask; None to let the call through. The
    checks in ``skip`` (an override's) are passed over, so the next one that holds still decides."""
    lim, q, k = s["caps"], s["quota"], s["kind"]
    if not k or not lim["enabled"]:
        return None
    return next((v for v in _verdicts(s, lim, q, k) if v[1] not in skip), None)


def _verdicts(s: dict, lim: dict, q: dict, k: str):
    """Each check that holds, as (decision, check, reason), in :data:`CHECKS`' order, computed as it is asked for."""
    what = {"session": "a new session", "agent": "a subagent", "workflow": "a workflow"}[k]
    wins = sorted(q["windows"].items(), key=lambda kv: -kv[1]["pct"])
    top = wins[0] if wins else None
    if top and top[1]["pct"] >= lim["critical"]:
        yield ("deny", "critical", f"{what} refused: the {top[0]} quota is at {top[1]['pct']:.0f} % "
                f"(CRITICAL from {lim['critical']:g} %{_of(s, 'critical')}, {top[1]['how']} at {top[1]['at'][11:16]} UTC; resets "
                f"{top[1]['resets'][:16].replace('T', ' ')} UTC): finish the live work, start nothing new"
                + (strict_hint(q) if top[0] == "week" and "+" in top[1]["how"] else ""))
    if k in ("session", "workflow") and q["opted_in"] and lim["fresh_minutes"]:
        yield from _stale(s, lim, q, what)
    mem, ram, free = s.get("memory"), s.get("ram_available_gb"), s.get("commit_free_gb")
    which = memory_refusal(mem, ram, lim, free)
    if which:
        by = {"both": "both memory measures", "committed": "the committed memory",
              "available": "the available RAM"}[which]
        yield ("deny", "memory", f"{what} refused by {by}: the machine is at {memory_text(mem, ram, lim, free)}; close "
                "or archive a session first")
    if k == "session":
        yield from _session_caps(s, lim, q, what)
    if top and top[1]["pct"] >= lim["warn"]:
        yield ("ask", "warn", f"{what}: the {top[0]} quota is at {top[1]['pct']:.0f} % (WARN from "
                f"{lim['warn']:g} %{_of(s, 'warn')}, CRITICAL from {lim['critical']:g} %{_of(s, 'critical')}); start it anyway?")


def _of(s: dict, cap: str) -> str:
    """Whose ``cap`` is, for a refusal: the group or the project that lowers it; '' when config.json's holds."""
    node = (s.get("caps_from") or {}).get(cap)
    return f" of {node}" if node else ""


def _stale(s: dict, lim: dict, q: dict, what: str):
    """The stale check: the newest quota reading older than fresh_minutes."""
    newest = _dt(q["newest"])
    age = (_dt(s["now"]) - newest).total_seconds() / 60 if newest else None
    if age is not None and age > lim["fresh_minutes"]:
        yield ("deny", "stale", f"{what} refused until the quota is read: the newest reading is {age:.0f} min "
                f"old (more than {lim['fresh_minutes']:g}); {_how_to_note()}, then start it again")


def _beside(ss: dict) -> str:
    """The headless sessions running beside those the cap counts, for a line of the guard; '' when none."""
    return f" ({ss['headless']} headless one(s) run beside them, not counted in the cap)" if ss.get("headless") else ""


def _session_caps(s: dict, lim: dict, q: dict, what: str):
    """A new session's caps, in order: the parallel sessions, the brainstorms, then the wave quota gate's."""
    ss = s["sessions"]
    cap, why = int(lim["sessions"]), (f"usage.sessions {lim['sessions']:g}{of}" if (of := _of(s, "sessions")) else
                                      f"usage.guard.sessions {lim['sessions']:g}")
    if s.get("quota_cap") is not None and s["quota_cap"] < cap:
        cap, why = s["quota_cap"], (f"what the week's room pays for: {100 - q['windows']['week']['pct']:.0f} % "
                                    f"left, {lim['wave_hours']:g} h at "
                                    f"${s.get('session_hour_usd') or lim['session_hour_usd']:g} per "
                                    "session-hour" + (" measured" if s.get("session_hour_applied") else "")
                                    + ", the master's share kept" + strict_hint(q))
    if ss["running"] >= cap:
        yield ("deny", "sessions", f"{what} refused: {ss['running']} session(s) running in parallel, the cap is "
                f"{cap} ({why}); finish or archive one first" + _beside(ss))
    if s["brainstorm"] and ss["brainstorms"] >= lim["brainstorms"]:
        names = ", ".join(t for t in ss["brainstorm_titles"][:4] if t)
        yield ("deny", "brainstorms", f"a new brainstorm refused: {ss['brainstorms']} brainstorm(s) open on this "
                f"machine ({names or 'not named'}), the cap is {lim['brainstorms']:g}"
                + (f" for {s['project']}" if s["project"] else "")
                + (f", usage.brainstorms{of}" if (of := _of(s, "brainstorms")) else "") + "; finish or archive one first")
    if s.get("wave"):   # the wave quota gate (brain.wavegate): streams, then wave_quota
        from . import wavegate
        yield from wavegate.verdicts(s["wave"])


def override_hint(owner: str, check: str = "") -> str:
    """The allow that lifts ``check``, named in its refusal: none for a stale reading (one call refreshes it)."""
    if check == "stale":
        return (f"No allow lifts a stale reading: reading the quota is one call ({owner} only: BRAIN_GUARD_ALLOW=usage "
                "in Claude Code's environment)")
    aim = "" if not check or check in DEFAULT_LIFT else f" --check {check}"
    return (f"Override ({owner} only): brain usage allow{aim} --hours {ALLOW_HOURS:g} in their own terminal (refused "
            f"to sessions), or BRAIN_GUARD_ALLOW=usage{':' + check if check else ''} in Claude Code's environment")


def _record(payload: dict, check: str, decision: str, reason: str, **by) -> None:
    """A decision's ledger line; ``by``: what lifted the check, and the other machine's ``lift`` it came from."""
    rec = {"check": check, "decision": decision, "reason": reason, "tool": payload.get("tool_name"),
           "session_id": payload.get("session_id"), "tool_use_id": payload.get("tool_use_id"), "cwd": payload.get("cwd")}
    _ledger({**rec, **by})


def _account(s: dict, cwd: str):
    """The account's lift as this machine reads it (brain.accountlift.Account), None with the ``machine`` scope."""
    if s["caps"]["allow_scope"] != "account":
        return None
    from . import accountlift
    return accountlift.Account(cwd, s["override"], _dt(s["now"]))


def _lifted_by(s: dict, check: str, account) -> dict | None:
    """What lifts ``check`` for the hook, as its ledger line says it: an allow, else BRAIN_GUARD_ALLOW, else None.
    ``account``: gives the account's lift (:func:`_account`), asked for one of its checks only."""
    env = _env_allowed(check)
    if check in ACCOUNT and (shared := account()):
        by = shared.lifted_by(check, wait=not env)
    else:
        by = {"by": "allow"} if check in lifted_checks(s["override"]) else None
    return by or ({"by": "BRAIN_GUARD_ALLOW"} if env else None)


def _note_start(payload: dict, s: dict, asked: bool = False) -> None:
    """A start let through, noted so the next start counts it before the app shows it: a brainstorm (not a proposal's
    start: its title is not in the call), and a stream while the wave quota gate is on (``stream``). A start the hook
    asks the owner about (``asked``) is noted as a stream too, so that parallel starts in one message see each other:
    brain.wavegate counts a start no child matches for a minute only, so one the owner declined holds no slot longer.
    The line goes through brain.timing's lock: hooks at once neither lose nor mix one."""
    inp = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    brainstorm = bool(s.get("brainstorm") and inp.get("initiation") in ("user_asked", None)
                      and not inp.get("proposal_id") and not asked)
    stream = bool((s.get("wave") or {}).get("max_streams"))
    if not brainstorm and not stream:
        return
    f = paths.brain_home() / "usage" / "starts.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    stateio.rotate_log(f, keep=stateio.LOG_RETENTION["starts"])
    rec = {"at": s["now"], "brainstorm": brainstorm, "title": str(inp.get("title") or ""), "project": s["project"],
           "by": payload.get("session_id")}
    if stream:
        rec.update(stream=True, name=str(inp.get("name") or ""), asked=asked)
    timing.append(f, rec)


def master_note(session: str) -> str:
    """The master's watch at a start_session call (wi-brain-master-watch, ST-3, ST-4): past 80 % of its budget, the
    reminder that a master starts no new child; '' below it. It never refuses: no guard blocks start_session."""
    from . import budget
    m = budget.master_of(session)
    if not m or m.get("pct", 0) < 80:
        return ""
    return (f"Master's watch (ST-3): this master is at {m['pct']:.0f} % of its budget with {m.get('live', 0)} live "
            f"child(ren): past 80 % a master starts no new child; it hands over to a fresh master and drains its own. "
            "You decide; the call goes on (ST-4).")


def decide(payload: dict, now: datetime | None = None) -> dict | None:
    """The hook's output for ``payload`` (hookSpecificOutput with deny or ask), else None; records what it decided."""
    if not kind(payload.get("tool_name") or ""):
        return None
    s = state(payload, now)
    account, skip = functools.cache(lambda: _account(s, str(payload.get("cwd") or os.getcwd()))), []
    v = verdict(s)
    while v and (by := _lifted_by(s, v[1], account)):   # each lifted check written, then the next that holds
        _record(payload, v[1], "overridden", v[2], **by)
        skip.append(v[1])
        v = verdict(s, skip)
    if s["kind"] == "session":
        from . import budget
        budget.expire(str(payload.get("session_id") or ""))   # the budget watch checks at the next call: a master
    if v is None:
        return _let_through(payload, s) if s["kind"] == "session" else None
    decision, check, reason = v
    _record(payload, check, "denied" if decision == "deny" else "asked", reason)
    if decision == "ask" and s["kind"] == "session":
        _note_asked(payload, s)
    text = f"{s['plugin']} usage guard: {reason}."
    if decision == "deny":
        text += f" {override_hint(s['owner'], check)}."
    if check in ACCOUNT and (shared := account()):
        text += shared.note()
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                   "permissionDecisionReason": text}}


def _note_asked(payload: dict, s: dict) -> None:
    """A start the hook asks about, noted (the owner may say yes: a parallel start must count it); a starts log it
    cannot write never drops the ask: the failure goes to errors.log."""
    try:
        _note_start(payload, s, asked=True)
    except OSError as exc:
        from .capture import _log_error
        _log_error("governor note_start", exc)


def _let_through(payload: dict, s: dict) -> dict | None:
    """A start_session let through: the start noted, and the hook's context when there is something to say (what the
    wave quota gate could not read; the master's watch, ST-4: a reminder with the call, never a refusal)."""
    _note_start(payload, s)
    notes = []
    if s.get("wave"):
        from . import wavegate
        notes = wavegate.notes(s["wave"])
    note = master_note(str(payload.get("session_id") or ""))
    notes += [note] if note else []
    if not notes:
        return None
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": "\n".join(notes)}}


def main(stdin=None, stdout=None) -> int:
    try:
        payload = midsession.read_payload(stdin)   # UTF-8 bytes, whatever the console's codepage
        out = decide(payload)
        if out:
            (stdout or sys.stdout).write(json.dumps(out) + "\n")
    except Exception as exc:   # never break the session
        try:
            from .capture import _log_error
            _log_error("governor", exc)
        except Exception:
            pass
    return 0


# --- brain usage guard -------------------------------------------------------------------------------------------

def report(cwd: str, now: datetime | None = None) -> dict:
    """``brain usage guard``: what each tool would get now, from the same state the hook reads."""
    now = now or _now()
    out = {}
    from . import sessions  # the session ids from the environment
    me = sessions.here()
    master = me["host_id"] or me["session"]
    for tool, inp in (("mcp__ccd_session__start_session", {"title": "a session"}),
                      ("mcp__ccd_session__start_session", {"title": "Brainstorm"}), ("Agent", {}), ("Workflow", {})):
        s = state({"tool_name": tool, "tool_input": inp, "cwd": cwd, "session_id": master}, now)
        lifted, account = lifted_checks(s["override"]), _account(s, cwd)
        if account:   # as the hook reads it, without a fetch
            lifted = tuple(c for c in LIFTABLE if (account.lifted_by(c, fetch=False) if c in ACCOUNT else c in lifted))
            s["account"] = {"lifted": lifted, "line": account.line()}
        v = verdict(s, lifted)   # what the hook decides: the override's checks passed over
        name = "brainstorm" if inp.get("title") == "Brainstorm" else kind(tool)
        out[name] = {"decision": v[0] if v else "allow", "check": v[1] if v else "", "reason": v[2] if v else ""}
        out.setdefault("state", s)
    out["waves"] = None
    wq = out["state"]["caps"].get("wave_quota")
    if wq:   # how many streams fit now, each at the median session's cost (brain.wavegate)
        from . import wavegate
        out["waves"] = wavegate.room(cwd, master, [None] * (int(wq["max_streams"]) or 10), now)
    return out


def _session_lines(s: dict, lim: dict, q: dict) -> list[str]:
    """``brain usage guard``'s sessions line (and what the week's room pays for) and its session-hour line."""
    ss = s.get("sessions") or {}
    sessions = (f"  sessions  {ss.get('running', 0)} running, {ss.get('brainstorms', 0)} brainstorm(s) open "
                f"(from {ss.get('source', '-')})"
                + (f"; {ss['headless']} headless beside, not counted in the cap" if ss.get("headless") else "")
                + (f"; the week's room pays for {s['quota_cap']} at ${s['session_hour_usd']:g} per session-hour"
                   + (" measured" if s.get("session_hour_applied") else "") if s.get("quota_cap") is not None else ""))
    measured = q.get("session_hour_usd")
    how = ("" if not measured else ", applied" if s.get("session_hour_applied") else
           ", not applied (not above the configured)" if lim["session_hour_measured"] else
           ", not applied (usage.guard.session_hour_measured false)")
    hour = (f"  session-h ${lim['session_hour_usd']:g} configured; measured "
            + (f"${measured:g}" if measured else "none") + how)
    return [sessions, hour]


def render(rep: dict) -> list[str]:
    s = rep["state"]
    lim, q = s["caps"], s["quota"]
    out = [f"usage guard ({'on' if lim['enabled'] else 'off'}; project {s['project'] or '-'}): warn {lim['warn']:g} %, "
           f"critical {lim['critical']:g} %, sessions {lim['sessions']:g}, brainstorms {lim['brainstorms']:g}, " +
           (f"memory under {lim['memory_free_gb']:g} GB of commit left" if lim.get("memory_free_gb") else
            f"memory {lim['memory']:g} % committed") + (f" or under {lim['memory_available_gb']:g} GB of RAM"
                                              if lim["memory_available_gb"] else "") + f", fresh {lim['fresh_minutes']:g} min"]
    for w, v in q["windows"].items():
        out.append(f"  {w:<9} {v['pct']:.0f} % ({v['how']} at {v['at'][11:16]} UTC, resets "
                   f"{v['resets'][:16].replace('T', ' ')} UTC)")
    if not q["windows"]:
        out.append(f"  quota     no reading in force; {_how_to_note()}")
    out.append(f"  newest    {q['newest'] or 'none'}" + ("" if q["opted_in"] else " (not checked: no reading in 7 d)"))
    out += _session_lines(s, lim, q)
    out.append(f"  memory    {memory_text(s.get('memory'), s.get('ram_available_gb'), lim, s.get('commit_free_gb'))}")
    from . import wavegate
    shared = s.get("account")
    out.append(wavegate.guard_line(lim, rep.get("waves"),
                                   shared["lifted"] if shared else lifted_checks(s.get("override"))))
    ov = s.get("override")   # the account's checks are on the account line, each with the end that is applied
    held = [c for c in lifted_checks(ov) if not (shared and c in ACCOUNT)]
    out.append(f"  override  {', '.join(held)} until {ov['until']}"
               + (f" ({ov['reason']})" if ov.get("reason") else "") if ov and (held or not shared) else
               "  override  none")
    out += [f"  account   {shared['line']}"] if shared else []
    for name in ("session", "brainstorm", "agent", "workflow"):
        r = rep[name]
        out.append(f"  {name:<10} {r['decision']}" + (f" ({r['check']}): {r['reason']}" if r["check"] else ""))
    out += [f"  error     {e}" for e in s["errors"]]
    return out
