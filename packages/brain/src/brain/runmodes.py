"""Run modes as settings (wi-brain-run-modes-settings): config.json ``run_modes``, the owner's standing authorizations
of each way the Brain runs, read by the engine instead of rule prose.

Three modes: ``auto`` (the day's coordinators and their lots), ``night`` (the night queue, brain.nightqueue) and
``objective`` (a loop that runs toward an objective). ``run_modes.current`` names the mode in force (default
``auto``). Each mode holds, every key optional:

- ``sessions``: the coordinators' session cap in that mode, read by the coordinators (``brain modes show``), not
  enforced: the usage guard's hook (brain.governor) enforces ``usage.guard.sessions`` (and a project's own lower
  ``usage:``); a mode's cap is never above the guard's (brain check refuses it); absent: the guard's.
- ``quota_stop``: the weekly quota's percent from which no new lot starts (default :data:`QUOTA_STOP`, the standing
  ADR's stop); for ``night``, absent: ``night.quota_stop``, else 85. ``brain usage quota`` opens no new wave once the
  week's percent now reaches a stop a mode sets; with none set its advice is as before (only P0/P1 waves from 85 % at
  the reset).
- ``handover_at``: the share of a session's context budget at which it checkpoints and hands over (default
  :data:`HANDOVER_AT`, the owner's sub-session rule); for ``night``, absent: ``night.restart_at``, else the night
  queue's own default (:data:`NIGHT_HANDOVER_AT`).
- ``merge`` (not for ``night``, whose merges are the night queue's own ``night.merge`` and ``night.repos``, shown
  as merge rules under its gate; brain check refuses ``run_modes.night.merge``, which nothing reads):
  ``{OWNER/NAME: {conditions, hold, adr}}``, the merges a coordinator makes without a per-PR word from the
  owner in that mode: the conditions that must all hold (ids of :data:`CONDITIONS`; one this engine does not know is
  shown as such, never an error, so a newer brain may add one), the globs of the paths that leave a PR to the owner,
  and the ADR that grants it. A repo not named: every merge waits on the owner.
- ``description``: a line on what the mode is for.

The values copy what the owner's ADRs grant; this module reads them, it never grants. Readers: ``brain modes show``,
``brain usage quota``'s advice (the quota stop of the mode in force), ``brain brief``'s checkpoint line (its
hand-over threshold) and the night queue (``run_modes.night``'s quota_stop and handover_at, over ``night``'s).
"""

from __future__ import annotations

import re

from . import config

MODES = ("auto", "night", "objective")
CURRENT = "auto"
QUOTA_STOP = 85.0    # the owner's standing quota stop: no new lot from 85 % of the week
HANDOVER_AT = 0.8    # the owner's sub-session rule: checkpoint at about 80 % of the context budget
NIGHT_HANDOVER_AT = 0.6   # the night queue's own default (brain.nightqueue.DEFAULTS restart_at)
KEYS = ("description", "sessions", "quota_stop", "handover_at", "merge")
REPO_RE = re.compile(r"^[\w.-]+/[\w.-]+$")
CONDITION_RE = re.compile(r"^[a-z][a-z0-9_]*$")
# The merge conditions this engine knows, in the words of the owner's standing merge authorizations
CONDITIONS = {
    "review_no_high": "the review-pr workflow leaves 0 HIGH confirmed after its last round",
    "ci_green_at_head": "every CI check green at the head merged (gh pr merge --match-head-commit)",
    "public_check": "brain check --public --history green",
    "no_one_way_door": "no one-way door touched (a persisted format or schema, a public contract, a CLI or config "
                       "key, the licence, a security invariant, an identity or key, the graph schema)",
    "suite_green": "the repo's suite and its tool tests green but for failures already on main",
    "ui_checked_headless": "a UI change checked in a headless browser",
    "diff_read": "the coordinator that merges read the whole diff (review-pr for a PR that adds code or tests)",
    "records_check": "brain check and brain record check green on the head",
    "clean": "GitHub reads it CLEAN",
    "at_head_read": "merged at the head read (gh pr merge --match-head-commit)",
    "review_stamp": "brain merge-ready's review stamp, with no finding open (but a low filed as an item)",
}
# What the night queue's gate checks before it merges (brain.nightqueue, brain merge-ready)
NIGHT_CONDITIONS = ("review_stamp", "ci_green_at_head", "public_check", "no_one_way_door", "at_head_read")
BOUNDS = {"quota_stop": (1.0, 100.0), "handover_at": (0.1, 0.95)}


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _raw(cfg: config.Config) -> dict:
    raw = cfg.data.get("run_modes")
    return raw if isinstance(raw, dict) else {}


def _guard_sessions(cfg: config.Config) -> int:
    from . import governor  # its limits over its defaults, as the hook reads them
    usage = cfg.data.get("usage") if isinstance(cfg.data.get("usage"), dict) else {}
    try:
        return int(governor.limits_of(usage.get("guard"))[0]["sessions"])
    except (OverflowError, ValueError):   # 1e999 reads as inf, which the guard's check lets through
        return int(governor.DEFAULTS["sessions"])


def _bounded(v, key: str):
    lo, hi = BOUNDS[key]
    return float(v) if _num(v) and lo <= v <= hi else None


def current(cfg: config.Config | None = None) -> str:
    """The mode in force: ``run_modes.current`` when it names a mode, else :data:`CURRENT`."""
    name = _raw(cfg or config.load()).get("current")
    return name if name in MODES else CURRENT


def mode(cfg: config.Config | None, name: str | None = None) -> dict:
    """Mode ``name`` (default the one in force) resolved: {name, current, description, sessions, quota_stop,
    handover_at, merge, sources}; ``sources`` says where each value comes from (the config key, or ``default``). A
    value of the wrong type or out of its bounds is left at its fallback (:func:`check` names it)."""
    cfg = cfg or config.load()
    name = name or current(cfg)
    if name not in MODES:
        raise ValueError(f"run mode {name!r}: one of {', '.join(MODES)}")
    raw = _raw(cfg).get(name)
    raw = raw if isinstance(raw, dict) else {}
    night = cfg.data.get("night") if isinstance(cfg.data.get("night"), dict) else {}
    key = f"run_modes.{name}"
    src: dict[str, str] = {}
    out = {"name": name, "current": name == current(cfg),
           "description": raw.get("description") if isinstance(raw.get("description"), str) else ""}
    out["sessions"], src["sessions"] = _sessions(raw.get("sessions"), _guard_sessions(cfg), key)
    handover = NIGHT_HANDOVER_AT if name == "night" else HANDOVER_AT
    for k, default, legacy in (("quota_stop", QUOTA_STOP, "quota_stop"), ("handover_at", handover, "restart_at")):
        out[k], src[k] = _threshold(raw, night if name == "night" else {}, key, k, default, legacy)
    if name == "night":   # the night queue merges under night.merge and night.repos: show what it runs on
        out["merge"], src["merge"] = _night_merge(night)
    else:
        out["merge"] = _merge_of(raw.get("merge"))
        src["merge"] = f"{key}.merge" if out["merge"] else "none"
    out["sources"] = src
    return out


def _sessions(s, guard: int, key: str) -> tuple[int, str]:
    """A mode's session cap and its source: its own, at the guard's cap at most; else the guard's."""
    if isinstance(s, int) and not isinstance(s, bool) and 0 <= s:
        return min(s, guard), f"{key}.sessions"
    return guard, "usage.guard.sessions"


def _threshold(raw: dict, night: dict, key: str, k: str, default: float, legacy: str) -> tuple[float, str]:
    """A mode's quota_stop or handover_at and its source: its own, else the night queue's key (``night`` is {} for
    another mode), else the default."""
    own, old = _bounded(raw.get(k), k), _bounded(night.get(legacy), k)
    if own is not None:
        return own, f"{key}.{k}"
    return (old, f"night.{legacy}") if old is not None else (default, "default")


def _night_merge(night: dict) -> tuple[dict, str]:
    """The night queue's merges as merge rules, and their source: with ``night.merge`` on, each repo of
    ``night.repos`` under the night's gate (brain.nightqueue: brain merge-ready, then gh pr merge
    --match-head-commit; a one-way door or a ``night.hold`` path held for the morning); off: none."""
    repos = night.get("repos") if isinstance(night.get("repos"), list) else []
    repos = [r for r in repos if isinstance(r, str) and REPO_RE.match(r)]
    if night.get("merge") is not True or not repos:
        return {}, "night.merge off" if night.get("merge") is not True else "night.repos empty"
    hold = night.get("hold") if isinstance(night.get("hold"), list) else []
    rule = {"conditions": list(NIGHT_CONDITIONS), "hold": [g for g in hold if isinstance(g, str) and g.strip()],
            "adr": ""}
    return {r: dict(rule) for r in repos}, "night.merge, night.repos"


def _merge_of(raw) -> dict:
    out = {}
    for repo, rule in (raw.items() if isinstance(raw, dict) else ()):
        if not (isinstance(repo, str) and REPO_RE.match(repo) and isinstance(rule, dict)):
            continue
        conds, hold = (v if isinstance(v, list) else [] for v in (rule.get("conditions"), rule.get("hold")))
        conds = [c for c in conds if isinstance(c, str) and CONDITION_RE.match(c)]
        hold = [g for g in hold if isinstance(g, str) and g.strip()]
        out[repo] = {"conditions": conds, "hold": hold,
                     "adr": rule.get("adr") if isinstance(rule.get("adr"), str) else ""}
    return out


def modes(cfg: config.Config | None = None) -> list[dict]:
    """Every mode, resolved, in :data:`MODES`' order."""
    cfg = cfg or config.load()
    return [mode(cfg, n) for n in MODES]


def quota_stop(cfg: config.Config | None = None) -> float:
    """The quota stop of the mode in force: what ``brain usage quota``'s advice reads."""
    return mode(cfg)["quota_stop"]


def handover_at(cfg: config.Config | None = None) -> float:
    """The hand-over threshold of the mode in force (a share of the context budget): what ``brain brief`` reads."""
    return mode(cfg)["handover_at"]


def night_overrides(cfg: config.Config) -> dict:
    """``run_modes.night``'s quota_stop and handover_at in the night queue's names (quota_stop, restart_at), only those
    set and in bounds: brain.nightqueue.settings lays them over ``night``'s."""
    raw = _raw(cfg).get("night")
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for k, theirs in (("quota_stop", "quota_stop"), ("handover_at", "restart_at")):
        v = _bounded(raw.get(k), k)
        if v is not None:
            out[theirs] = v
    return out


def check(cfg: config.Config) -> list[str]:
    """What the schema cannot say of ``run_modes``: a merge rule's repo that is not OWNER/NAME, a mode's session cap
    above the usage guard's (a mode lowers it, never raises it). The types and bounds are the schema's (brain
    check)."""
    errors = []
    raw = _raw(cfg)
    if not raw:
        return errors
    guard = _guard_sessions(cfg)
    for name in MODES:
        m = raw.get(name)
        merge = m.get("merge") if isinstance(m, dict) else None
        if name == "night" and merge is not None:
            errors.append(f"{config.FILE}: run_modes.night.merge is not read: the night queue merges under "
                          "night.merge and night.repos (brain modes show night shows them); set them there")
        for repo in merge if isinstance(merge, dict) else ():
            if not REPO_RE.match(str(repo)):
                errors.append(f"{config.FILE}: run_modes.{name}.merge {repo!r}: a repo is OWNER/NAME")
        s = m.get("sessions") if isinstance(m, dict) else None
        if isinstance(s, int) and not isinstance(s, bool) and s > guard:
            errors.append(f"{config.FILE}: run_modes.{name}.sessions {s} is above usage.guard.sessions {guard}: a "
                          "mode lowers the guard's cap, never raises it")
    return errors


def unknown_conditions(m: dict) -> list[str]:
    """The conditions of a mode's merge rules this engine does not know (a newer brain's, or a typo)."""
    return sorted({c for rule in m["merge"].values() for c in rule["conditions"] if c not in CONDITIONS})


def _pct(x: float) -> str:
    return f"{x * 100:g} %"


def render(ms: list[dict]) -> list[str]:
    """``brain modes show``'s text."""
    out = []
    for m in ms:
        src = m["sources"]
        out.append(f"{m['name']}{' (current)' if m['current'] else ''}" +
                   (f": {m['description']}" if m["description"] else ""))
        out.append(f"  sessions     {m['sessions']} ({src['sessions']})")
        out.append(f"  quota stop   {m['quota_stop']:g} % ({src['quota_stop']})")
        out.append(f"  hand-over    at {_pct(m['handover_at'])} of the context budget ({src['handover_at']})")
        if not m["merge"]:
            out.append(f"  merges       none without the owner's word ({src['merge']})")
        elif src["merge"].startswith("night."):
            out.append(f"  merges       {src['merge']}: the night queue's gate")
        for repo, rule in m["merge"].items():
            out.append(f"  merge        {repo}" + (f" (adr {rule['adr']})" if rule["adr"] else ""))
            for c in rule["conditions"]:
                out.append(f"    - {CONDITIONS.get(c, c + ' (not known to this engine)')}")
            if rule["hold"]:
                out.append(f"    held for the owner: {', '.join(rule['hold'])}")
    return out
