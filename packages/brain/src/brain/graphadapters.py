"""The graph adapters' contract (wi-brain-graph-adapters): one declaration per adapter, in the tier registry as its
genre ``graph``, checked by brain check and reported by brain health (docs/tiers.md, « Graph adapters »).

research_graph's model is the pivot (a node: an id, a type, a status, a title, props and an anchor; an edge: a source,
a type and a target): every adapter translates to it or from it, never from one tool to another. Each adapter declares
what it moves, which way, through which exit, under which class ceiling, what replaces it, and what it needs:

- **Where.** The engine's own adapters in ``tiers.yaml`` (``adapters:``, beside ``capabilities:``); the owner's own in
  ``config.json`` ``knowledge.adapters`` as a mapping (the list of names it held before stays valid: names, no
  declaration). An owner's declaration never takes an engine adapter's id, a capability's, a stack's or a health
  check's.
- **The fields** (:data:`REQUIRED`, :data:`OPTIONAL`; the shape ``graph-adapter`` v 1, adr in the planning repo): the
  graph keys (``genre``, ``direction``, ``exit``, ``source``, ``key``, ``owns``, ``narrow_return``, ``select``,
  ``class_ceiling``, ``format``, ``command``, ``state``) and the tier keys every registry entry has (``title``,
  ``class``, ``profile``, ``provides``, ``requires``, ``resources``, ``fallback``, ``recommend_when``, ``status``,
  ``item``, ``install``). A key this engine does not know is refused: a declaration never narrows silently.
- **What brain check refuses** (:func:`shape`): a declaration without a fallback or a class ceiling; a non-empty
  ``owns`` (fields the target is the authority for) without ``direction: sync`` or a declared narrow return; a ceiling
  above what its exit admits (brain.classes.POLICY: the highest class that may reach the exit in clear or on opt-in;
  ``machine``, a file or a database on this machine, admits all but ``secret``); and, while no view and narrow return
  have worked (spec-brain-second-brain 3.3.3), a built two-way sync. An exit a class reaches only on opt-in needs a
  non-empty ``select``.
- **Its state** lives under ``$BRAIN_HOME/adapters/<id>/`` (``state: adapters/<id>``) or nowhere (``state: none``):
  a target's id table, rebuilt when lost, never a second source.

brain health ID (or ``adapters``: every one) reports a declaration against this machine (:func:`report`): each
requirement met, missing or unknown (an ``env:NAME`` read from the environment, a fact from brain.probe), the fallback
when one is missing, its state folder. Nothing here runs an adapter: each one is its own command (``command``).
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import classes, config, graph, paths, probe, tiers

CHECK = "adapters"                        # brain health adapters: every declared adapter
GENRES = ("graph",)                       # the genres this engine knows; another is refused (a later one is its own)
DIRECTIONS = ("query", "export", "import", "sync")
MACHINE = "machine"                       # a file, a folder or a database on this machine: nothing leaves it
EXITS = (MACHINE, *classes.EXITS)
CEILINGS = tuple(c for c in classes.CLASSES if c != "secret")   # a secret is never in the brain, so never moved
STATE_DIR = "adapters"                    # $BRAIN_HOME/adapters/<id>/
STATE_NONE = "none"
SHAPE = "graph-adapter"                   # the declaration's shape and its version (docs/formats.md)
SHAPE_V = 1
GRAPH_KEYS = ("genre", "direction", "exit", "source", "key", "owns", "select", "class_ceiling", "state")
TIER_KEYS = ("title", "class", "profile", "provides", "requires", "resources", "fallback")
REQUIRED = GRAPH_KEYS + TIER_KEYS
OPTIONAL = ("narrow_return", "format", "command", "recommend_when", "status", "item", "install")
KEYS = set(REQUIRED) | set(OPTIONAL)
ENGINE = "engine"                         # where a declaration comes from: tiers.yaml
OWNER = "config"                          # config.json knowledge.adapters


@dataclass
class Adapter:
    id: str
    origin: str                           # engine (tiers.yaml) or config (config.json knowledge.adapters)
    data: dict = field(default_factory=dict)

    def get(self, key: str, default=None):
        return self.data.get(key, default)

    @property
    def requires(self) -> list[str]:
        r = self.data.get("requires")
        return [str(x) for x in r] if isinstance(r, list) else []

    @property
    def status(self) -> str:
        return str(self.data.get("status") or "built")


# --- what an exit admits ------------------------------------------------------------------------------------------

def admits(exit_: str) -> str:
    """The highest class a graph adapter may move through ``exit_`` in clear, on opt-in included (brain.classes.POLICY;
    ``sealed`` does not count: an adapter writes its target in clear); ``machine`` admits all but secret; '' when the
    exit admits nothing."""
    if exit_ == MACHINE:
        return CEILINGS[-1]
    ok = [c for c in CEILINGS if classes.POLICY.get(c, {}).get(exit_) in ("clear", "opt-in")]
    return max(ok, key=classes.RANK.__getitem__, default="")


def opt_in(cls: str, exit_: str) -> bool:
    """True when ``cls`` reaches ``exit_`` only on opt-in (a non-empty ``select``)."""
    return exit_ != MACHINE and classes.POLICY.get(cls, {}).get(exit_) == "opt-in"


# --- the shape ----------------------------------------------------------------------------------------------------

def _strs(v) -> bool:
    return isinstance(v, list) and all(isinstance(x, str) and x.strip() for x in v)


def _text(v) -> bool:
    return isinstance(v, str) and bool(v.strip())


def _tier_errors(d: dict, where: str) -> list[str]:
    """The tier keys, as brain.tiers checks a capability's, except that every adapter has a fallback (core too)."""
    errs = []
    if "class" in d and d["class"] not in tiers.CLASSES:
        errs.append(f"{where}: class {d['class']!r} is not one of {', '.join(tiers.CLASSES)}")
    if "profile" in d and d["profile"] not in tiers.PROFILES:
        errs.append(f"{where}: profile {d['profile']!r} is not one of {', '.join(tiers.PROFILES)}")
    if d.get("class") == "core" and "profile" in d and d["profile"] != "lite":
        errs.append(f"{where}: a core entry is in every profile (profile: lite)")
    if d.get("profile") == "recommended" and "recommend_when" not in d:
        errs.append(f"{where}: missing recommend_when (profile recommended)")
    if "recommend_when" in d and d.get("profile") != "recommended":
        errs.append(f"{where}: recommend_when is for profile recommended only")
    for k in ("provides", "requires", "recommend_when", "owns", "narrow_return"):
        if k in d and not (isinstance(d[k], list) and (not d[k] or _strs(d[k]))):
            errs.append(f"{where}: {k} is a list of strings")
    for r in d.get("requires") if isinstance(d.get("requires"), list) else []:
        if isinstance(r, str) and not tiers.REQUIREMENT.match(r):
            errs.append(f"{where}: requirement {r!r} is a fact name (git, docker, textual...) or env:NAME")
    for c in d.get("recommend_when") if isinstance(d.get("recommend_when"), list) else []:
        if isinstance(c, str) and not tiers.CLAUSE.match(c.strip()):
            errs.append(f"{where}: recommend_when clause {c!r} is FACT, not FACT or FACT OP VALUE")
    res = d.get("resources")
    if "resources" in d and not (isinstance(res, dict) and all(k in tiers.RESOURCES and isinstance(v, (int, float))
                                                               for k, v in res.items())):
        errs.append(f"{where}: resources is a mapping of {', '.join(tiers.RESOURCES)} to numbers")
    if "title" in d and not _text(d["title"]):
        errs.append(f"{where}: title is a text")
    if d.get("status", "built") not in ("built", "planned"):
        errs.append(f"{where}: status is built or planned")
    if d.get("status") == "planned" and not _text(d.get("item")):
        errs.append(f"{where}: a planned adapter names the item that builds it")
    inst = d.get("install", {})
    if not isinstance(inst, dict) or set(inst) - {"pip"}:
        errs.append(f"{where}: install is {{pip: EXTRA}}")
    return errs


def shape(aid: str, d, where: str) -> list[str]:
    """What is wrong with one declaration: its keys and types, then the contract's refusals (no fallback or ceiling;
    owns without sync or a narrow return; a ceiling above its exit; a built two-way sync)."""
    if not isinstance(d, dict):
        return [f"{where}: a declaration is a mapping"]
    errs = []
    unknown = set(d) - KEYS
    if unknown:
        errs.append(f"{where}: unknown key(s) {', '.join(sorted(unknown))} (a graph adapter declares "
                    f"{', '.join(REQUIRED)}; optional {', '.join(OPTIONAL)})")
    # 1. a declaration without a fallback or a class ceiling
    for k in ("fallback", "class_ceiling"):
        if not _text(d.get(k)):
            errs.append(f"{where}: no {k} (a graph adapter without a fallback or a class ceiling is refused: "
                        "the fallback says what replaces it, the ceiling the highest class it moves)")
    missing = [k for k in REQUIRED if k not in d and k not in ("fallback", "class_ceiling")]
    if missing:
        errs.append(f"{where}: missing {', '.join(missing)}")
    if "genre" in d and d["genre"] not in GENRES:
        errs.append(f"{where}: genre {d['genre']!r} is not one of {', '.join(GENRES)} (this engine's)")
    direction = d.get("direction")
    if "direction" in d and direction not in DIRECTIONS:
        errs.append(f"{where}: direction {direction!r} is not one of {', '.join(DIRECTIONS)}")
    exit_ = d.get("exit")
    if "exit" in d and exit_ not in EXITS:
        errs.append(f"{where}: exit {exit_!r} is not one of {', '.join(EXITS)}")
    for k in ("source", "key"):
        if k in d and not _text(d[k]):
            errs.append(f"{where}: {k} is a text")
    if "select" in d and not isinstance(d["select"], dict):
        errs.append(f"{where}: select is a mapping ({{}}: what the command selects)")
    ceiling = d.get("class_ceiling")
    if _text(ceiling) and ceiling not in CEILINGS:
        errs.append(f"{where}: class_ceiling {ceiling!r} is not one of {', '.join(CEILINGS)}")
    state = d.get("state")
    if "state" in d and state not in (STATE_NONE, f"{STATE_DIR}/{aid}"):
        errs.append(f"{where}: state is {STATE_NONE} or {STATE_DIR}/{aid} (under $BRAIN_HOME), never another path")
    fmt = d.get("format")
    if "format" in d and not (isinstance(fmt, dict) and set(fmt) == {"id", "v"} and _text(fmt.get("id"))
                              and isinstance(fmt.get("v"), int) and not isinstance(fmt.get("v"), bool)):
        errs.append(f"{where}: format is {{id: NAME, v: N}} (docs/formats.md)")
    if "command" in d and not (_text(d["command"]) and d["command"].startswith("brain ")):
        errs.append(f"{where}: command is the brain command line that runs it")
    errs += _tier_errors(d, where)
    # 2. a non-empty owns without sync or a declared narrow return
    owns = d.get("owns") if isinstance(d.get("owns"), list) else []
    back = d.get("narrow_return") if isinstance(d.get("narrow_return"), list) else []
    if owns and direction != "sync" and not back:
        errs.append(f"{where}: owns {', '.join(map(str, owns))} without direction sync or a declared narrow_return "
                    "(the target owns a field only where something comes back)")
    if back and direction != "export":
        errs.append(f"{where}: narrow_return is an export's (what comes back from its view), not a {direction}'s")
    if owns and direction == "query":
        errs.append(f"{where}: a query copies nothing, so it owns nothing")
    # 3. a ceiling above what the exit admits
    if ceiling in CEILINGS and exit_ in EXITS:
        top = admits(exit_)
        if not top or classes.RANK[ceiling] > classes.RANK[top]:
            errs.append(f"{where}: class_ceiling {ceiling} is above what the exit {exit_} admits "
                        f"({top or 'nothing'}; brain.classes.POLICY)")
        elif opt_in(ceiling, exit_) and not d.get("select"):
            errs.append(f"{where}: a {ceiling} store reaches {exit_} only on opt-in: select names what is marked "
                        "to leave")
    # no two-way sync before a view and a narrow return have worked (spec-brain-second-brain 3.3.3)
    if direction == "sync" and d.get("status", "built") == "built":
        errs.append(f"{where}: a built two-way sync is refused until a view and a narrow return have worked "
                    "(declare it planned, with its item)")
    return errs


# --- the declarations ---------------------------------------------------------------------------------------------

def engine(path: Path = tiers.FILE) -> tuple[dict[str, Adapter], list[str]]:
    """The engine's declarations: tiers.yaml's ``adapters`` mapping, and what is wrong in it."""
    data = graph.load_yaml_file(path) or {}
    raw = data.get("adapters") if isinstance(data, dict) else None
    if raw is None:
        return {}, []
    if not isinstance(raw, dict):
        return {}, [f"{path.name}: adapters is a mapping of declarations"]
    out, errs = {}, []
    for aid, d in raw.items():
        errs += shape(str(aid), d, f"{path.name}: adapters.{aid}")
        out[str(aid)] = Adapter(str(aid), ENGINE, d if isinstance(d, dict) else {})
    return out, errs


def owner(root: Path | None) -> tuple[dict[str, Adapter], list[str]]:
    """The owner's declarations: config.json ``knowledge.adapters`` when it is a mapping (a list holds names only)."""
    k = config.load(root).data.get("knowledge")
    raw = k.get("adapters") if isinstance(k, dict) else None
    if not isinstance(raw, dict):
        return {}, []
    out, errs = {}, []
    for aid, d in raw.items():
        errs += shape(str(aid), d, f"{config.FILE}: knowledge.adapters.{aid}")
        out[str(aid)] = Adapter(str(aid), OWNER, d if isinstance(d, dict) else {})
    return out, errs


def _taken(root: Path | None) -> dict[str, str]:
    """{name: what holds it}: the capabilities, the stacks and brain health's own check names."""
    from . import branches, codeindex, ipchealth, sessionarchive, spool, stacks, vault
    taken = {c: "a capability" for c in tiers.capabilities()[0]}
    try:
        taken.update({s: "a stack" for s in stacks.load(root)})
    except stacks.StackError:
        pass
    for mod in (codeindex, branches, vault, spool, sessionarchive, ipchealth):
        taken[mod.CHECK] = "a brain health check"
    taken[CHECK] = "brain health's name for every adapter"
    return taken


def declared(root: Path | None) -> tuple[dict[str, Adapter], list[str]]:
    """Every declaration, the engine's then the owner's, and the errors: their shapes, an owner's id that is an
    engine adapter's, and an id that is a capability's, a stack's or a brain health check's."""
    eng, errs = engine()
    own, own_errs = owner(root)
    errs += own_errs
    out = dict(eng)
    for aid, a in own.items():
        if aid in eng:
            errs.append(f"{config.FILE}: knowledge.adapters.{aid}: the id of an engine adapter (tiers.yaml); an owner's "
                        "declaration never replaces the engine's")
            continue
        out[aid] = a
    taken = _taken(root)
    for aid, a in out.items():
        if aid in taken:
            where = "tiers.yaml: adapters" if a.origin == ENGINE else f"{config.FILE}: knowledge.adapters"
            errs.append(f"{where}.{aid}: the name of {taken[aid]} (brain health reads one name one way)")
    return out, errs


def check(root: Path | None) -> list[str]:
    """brain check's errors for the declarations (brain.commands._stores.check_registry)."""
    return declared(root)[1]


def names(root: Path | None) -> set[str]:
    """The ids brain health takes as adapters, with :data:`CHECK`; never raises (a broken file names none)."""
    try:
        return set(declared(root)[0]) | {CHECK}
    except Exception:  # noqa: BLE001 - health never breaks on a declaration it cannot read; brain check says why
        return {CHECK}


# --- brain health -------------------------------------------------------------------------------------------------

def state_dir(aid: str) -> Path:
    return paths.brain_home() / STATE_DIR / aid


def _facts() -> dict:
    return probe.facts(probe.collect(quick=True))


def requirement(r: str, facts: dict | None) -> bool | None:
    """True, False, or None when unknown (a fact the probe does not report, or no facts read)."""
    if r.startswith("env:"):
        return bool(os.environ.get(r[4:]))
    if facts is None or r not in facts:
        return None
    v = facts[r]
    return None if v is None else bool(v)


def report(a: Adapter, facts: dict | None = None) -> dict:
    """One declaration against this machine: its requirements met, missing or unknown, its state folder, and the
    verdict: planned, OK, fallback (a requirement missing: its fallback holds) or unknown."""
    reqs = {r: requirement(r, facts) for r in a.requires}
    lack = [r for r, ok in reqs.items() if ok is False]
    unknown = [r for r, ok in reqs.items() if ok is None]
    st = a.get("state", STATE_NONE)
    folder = None
    if st != STATE_NONE:
        d = state_dir(a.id)
        folder = {"path": str(d), "exists": d.is_dir()}
    verdict = ("planned" if a.status == "planned" else "fallback" if lack else "unknown" if unknown else "ok")
    return {"id": a.id, "origin": a.origin, "genre": a.get("genre"), "direction": a.get("direction"),
            "exit": a.get("exit"), "class_ceiling": a.get("class_ceiling"), "profile": a.get("profile"),
            "status": a.status, "item": a.get("item"), "command": a.get("command"), "format": a.get("format"),
            "requires": reqs, "missing": lack, "unknown": unknown, "fallback": a.get("fallback"),
            "state": folder, "verdict": verdict}


def render(r: dict) -> list[str]:
    head = {"ok": "OK", "fallback": "FALLBACK", "unknown": "UNKNOWN", "planned": "PLANNED"}[r["verdict"]]
    what = (f"{r['direction']}, exit {r['exit']}, ceiling {r['class_ceiling']}, profile {r['profile']}"
            + (f", {r['origin']}" if r["origin"] != ENGINE else ""))
    lines = [f"{r['id']} {head} ({what})" + (f": {r['item']}" if r["verdict"] == "planned" and r["item"] else "")]
    if r["requires"]:
        lines.append("  requires " + ", ".join(
            f"{k} {'yes' if v else 'no' if v is False else 'unknown'}" for k, v in r["requires"].items()))
    else:
        lines.append("  requires nothing")
    if r["missing"]:
        lines.append(f"  fallback {r['fallback']}")
    if r["state"]:
        lines.append(f"  state    {r['state']['path']}" + ("" if r["state"]["exists"] else " (not created yet)"))
    if r["command"]:
        lines.append(f"  command  {r['command']}")
    return lines


def health(root: Path | None, wanted: list[str], *, named: bool = True, facts: dict | None = None, out=None) -> int:
    """``brain health ID...`` (``adapters``: every one): each declaration's report, and what brain check refuses in
    it. Exit 1 when a named adapter lacks a requirement (its fallback holds) or its declaration is refused (with
    ``adapters``: any declaration); 0 otherwise, and always under --all (an indicator: a fallback is not a failure of
    the machine)."""
    def say(line: str) -> None:
        print(line, file=out or sys.stdout, flush=True)

    reg, errs = declared(root)
    ids = list(reg) if (CHECK in wanted or not named) else [w for w in wanted if w in reg]
    if not reg and named:
        say(f"{CHECK} OFF (no graph adapter declared)")
    if facts is None and any(not r.startswith("env:") for i in ids for r in reg[i].requires):
        facts = _facts()
    rc = 0
    for i in ids:
        r = report(reg[i], facts)
        own = shape(i, reg[i].data, i)
        if not named and r["verdict"] in ("ok", "planned") and not own:
            continue   # --all, not named: silent when it can run, as the machine's other checks
        for line in render(r) + [f"  refused  {e.split(': ', 1)[-1]} (brain check)" for e in own]:
            say(line)
        if named and (r["verdict"] == "fallback" or own):
            rc = 1
    if CHECK in wanted or not named:   # every declaration: what brain check refuses besides their shapes too
        for e in errs:
            say(f"{CHECK} error: {e} (brain check)")
        rc = max(rc, 1 if errs and named else 0)
    return rc
