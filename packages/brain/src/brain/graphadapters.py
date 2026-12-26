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


def _one_of(values: tuple, what: str = ""):
    return lambda v, aid: None if v in values else f"{{v!r}} is not one of {', '.join(values)}{what}"


def _format_ok(v) -> bool:
    return (isinstance(v, dict) and set(v) == {"id", "v"} and _text(v.get("id")) and isinstance(v.get("v"), int)
            and not isinstance(v.get("v"), bool))


def _resources_ok(v) -> bool:
    return isinstance(v, dict) and all(k in tiers.RESOURCES and isinstance(n, (int, float)) for k, n in v.items())


def _rule(ok, message: str):
    return lambda v, aid: None if ok(v) else message


_LIST = _rule(lambda v: isinstance(v, list) and (not v or _strs(v)), "is a list of strings")
# Each key's own rule, given its value and the adapter's id: None when it holds, else what is wrong ({v!r}: the value).
# fallback and class_ceiling are the first refusal's (:func:`_refusals`), never a type error of their own.
RULES = {
    "genre": _one_of(GENRES, " (this engine's)"),
    "direction": _one_of(DIRECTIONS),
    "exit": _one_of(EXITS),
    "source": _rule(_text, "is a text"),
    "key": _rule(_text, "is a text"),
    "select": _rule(lambda v: isinstance(v, dict), "is a mapping ({}: what the command selects)"),
    "class_ceiling": lambda v, aid: None if not _text(v) or v in CEILINGS else
    f"{{v!r}} is not one of {', '.join(CEILINGS)}",
    "state": lambda v, aid: None if v in (STATE_NONE, f"{STATE_DIR}/{aid}") else
    f"is {STATE_NONE} or {STATE_DIR}/{aid} (under $BRAIN_HOME), never another path",
    "format": _rule(_format_ok, "is {id: NAME, v: N} (docs/formats.md)"),
    "command": _rule(lambda v: _text(v) and v.startswith("brain "), "is the brain command line that runs it"),
    "class": _one_of(tiers.CLASSES),
    "profile": _one_of(tiers.PROFILES),
    "provides": _LIST, "requires": _LIST, "recommend_when": _LIST, "owns": _LIST, "narrow_return": _LIST,
    "resources": _rule(_resources_ok, f"is a mapping of {', '.join(tiers.RESOURCES)} to numbers"),
    "title": _rule(_text, "is a text"),
    "status": _one_of(("built", "planned")),
    "install": _rule(lambda v: isinstance(v, dict) and not set(v) - {"pip"}, "is {pip: EXTRA}"),
}


def _key_errors(aid: str, d: dict, where: str) -> list[str]:
    """Each key's own rule (:data:`RULES`), each requirement's and recommend_when clause's form."""
    errs = []
    for k, rule in RULES.items():
        why = rule(d[k], aid) if k in d else None
        if why:
            errs.append(f"{where}: {k} {why.replace('{v!r}', repr(d[k]))}")
    reqs = d.get("requires") if isinstance(d.get("requires"), list) else []
    errs += [f"{where}: requirement {r!r} is a fact name (git, docker, textual...) or env:NAME"
             for r in reqs if isinstance(r, str) and not tiers.REQUIREMENT.match(r)]
    clauses = d.get("recommend_when") if isinstance(d.get("recommend_when"), list) else []
    errs += [f"{where}: recommend_when clause {c!r} is FACT, not FACT or FACT OP VALUE"
             for c in clauses if isinstance(c, str) and not tiers.CLAUSE.match(c.strip())]
    return errs


def _tier_errors(d: dict, where: str) -> list[str]:
    """The tier keys' rules across keys, as brain.tiers checks a capability's, except that every adapter has a
    fallback (core too)."""
    checks = (
        (d.get("class") == "core" and "profile" in d and d["profile"] != "lite",
         "a core entry is in every profile (profile: lite)"),
        (d.get("profile") == "recommended" and "recommend_when" not in d,
         "missing recommend_when (profile recommended)"),
        ("recommend_when" in d and d.get("profile") != "recommended", "recommend_when is for profile recommended only"),
        (d.get("status") == "planned" and not _text(d.get("item")), "a planned adapter names the item that builds it"),
    )
    return [f"{where}: {msg}" for bad, msg in checks if bad]


def _ceiling_errors(d: dict, where: str) -> list[str]:
    """The third refusal: a ceiling above what the exit admits; an opt-in exit with nothing selected."""
    ceiling, exit_ = d.get("class_ceiling"), d.get("exit")
    if ceiling not in CEILINGS or exit_ not in EXITS:
        return []
    top = admits(exit_)
    if not top or classes.RANK[ceiling] > classes.RANK[top]:
        return [f"{where}: class_ceiling {ceiling} is above what the exit {exit_} admits ({top or 'nothing'}; "
                "brain.classes.POLICY)"]
    if opt_in(ceiling, exit_) and not d.get("select"):
        return [f"{where}: a {ceiling} store reaches {exit_} only on opt-in: select names what is marked to leave"]
    return []


def _refusals(d: dict, where: str) -> list[str]:
    """The contract's refusals: (1) no fallback or class ceiling, (2) owns without sync or a narrow return, (3) a
    ceiling above its exit; and a built two-way sync (none before a view and a narrow return have worked,
    spec-brain-second-brain 3.3.3)."""
    direction = d.get("direction")
    owns = d.get("owns") if isinstance(d.get("owns"), list) else []
    back = d.get("narrow_return") if isinstance(d.get("narrow_return"), list) else []
    errs = [f"{where}: no {k} (a graph adapter without a fallback or a class ceiling is refused: the fallback says "
            "what replaces it, the ceiling the highest class it moves)"
            for k in ("fallback", "class_ceiling") if not _text(d.get(k))]
    checks = (
        (owns and direction != "sync" and not back,
         f"owns {', '.join(map(str, owns))} without direction sync or a declared narrow_return (the target owns a "
         "field only where something comes back)"),
        (back and direction != "export",
         f"narrow_return is an export's (what comes back from its view), not a {direction}'s"),
        (owns and direction == "query", "a query copies nothing, so it owns nothing"),
        (direction == "sync" and d.get("status", "built") == "built",
         "a built two-way sync is refused until a view and a narrow return have worked (declare it planned, with "
         "its item)"),
    )
    return errs + [f"{where}: {msg}" for bad, msg in checks if bad] + _ceiling_errors(d, where)


def shape(aid: str, d, where: str) -> list[str]:
    """What is wrong with one declaration: its keys and their types, then the contract's refusals (no fallback or
    ceiling; owns without sync or a narrow return; a ceiling above its exit; a built two-way sync)."""
    if not isinstance(d, dict):
        return [f"{where}: a declaration is a mapping"]
    errs = []
    unknown = set(d) - KEYS
    if unknown:
        errs.append(f"{where}: unknown key(s) {', '.join(sorted(unknown))} (a graph adapter declares "
                    f"{', '.join(REQUIRED)}; optional {', '.join(OPTIONAL)})")
    missing = [k for k in REQUIRED if k not in d and k not in ("fallback", "class_ceiling")]
    if missing:
        errs.append(f"{where}: missing {', '.join(missing)}")
    return errs + _key_errors(aid, d, where) + _tier_errors(d, where) + _refusals(d, where)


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


def _taken(root: Path | None, reg: dict | None = None) -> dict[str, str]:
    """{name: what holds it}: the capabilities, the stacks (``reg``'s when given, else the registry's), the bundles and
    brain health's own check names."""
    from . import branches, bundles, codeindex, ipchealth, sessionarchive, spool, stacks, vault
    taken = {c: "a capability" for c in tiers.capabilities()[0]}
    taken.update({b: "a bundle" for b in bundles.names()})
    try:
        taken.update({s: "a stack" for s in (stacks.load(root) if reg is None else reg)})
    except stacks.StackError:
        pass
    for mod in (codeindex, branches, vault, spool, sessionarchive, ipchealth):
        taken[mod.CHECK] = "a brain health check"
    taken[CHECK] = "brain health's name for every adapter"
    return taken


def declared(root: Path | None, stacks_read: dict | None = None) -> tuple[dict[str, Adapter], list[str]]:
    """Every declaration, the engine's then the owner's, and the errors: their shapes, an owner's id that is an
    engine adapter's, and an id that is a capability's, a stack's (``stacks_read``'s when given: :func:`names`) or a
    brain health check's."""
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
    taken = _taken(root, stacks_read)
    for aid, a in out.items():
        if aid in taken:
            where = "tiers.yaml: adapters" if a.origin == ENGINE else f"{config.FILE}: knowledge.adapters"
            errs.append(f"{where}.{aid}: the name of {taken[aid]} (brain health reads one name one way)")
    return out, errs


def check(root: Path | None) -> list[str]:
    """brain check's errors for the declarations (brain.commands._stores.check_registry)."""
    return declared(root)[1]


def names(root: Path | None, stacks_read: dict | None = None) -> set[str]:
    """The ids brain health takes as adapters, with :data:`CHECK`: never one another entry or check holds (brain
    check refuses that id; brain health keeps reading the name as before). ``stacks_read``: the stacks that hold a
    name, when not the whole registry's (brain health --json, without the personal sphere). Never raises: a broken
    file names none."""
    try:
        reg, _ = declared(root, stacks_read)
        taken = _taken(root, stacks_read)
    except Exception:  # noqa: BLE001 - health never breaks on a declaration it cannot read; brain check says why
        return {CHECK}
    return {i for i in reg if i not in taken} | {CHECK}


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


def _requirement_text(reqs: dict) -> str:
    if not reqs:
        return "  requires nothing"
    word = {True: "yes", False: "no", None: "unknown"}
    return "  requires " + ", ".join(f"{k} {word[v]}" for k, v in reqs.items())


def render(r: dict) -> list[str]:
    head = {"ok": "OK", "fallback": "FALLBACK", "unknown": "UNKNOWN", "planned": "PLANNED"}[r["verdict"]]
    what = (f"{r['direction']}, exit {r['exit']}, ceiling {r['class_ceiling']}, profile {r['profile']}"
            + (f", {r['origin']}" if r["origin"] != ENGINE else ""))
    planned = f": {r['item']}" if r["verdict"] == "planned" and r["item"] else ""
    st = r["state"]
    tail = [(r["missing"], f"  fallback {r['fallback']}"),
            (st, f"  state    {st['path']}" + ("" if st and st["exists"] else " (not created yet)") if st else ""),
            (r["command"], f"  command  {r['command']}")]
    return [f"{r['id']} {head} ({what}){planned}", _requirement_text(r["requires"])] + [line for on, line in tail if on]


def _one(a: Adapter, facts: dict | None, named: bool) -> tuple[list[str], bool]:
    """One adapter's lines (none under --all when it can run and its declaration passes) and whether it fails."""
    r = report(a, facts)
    own = shape(a.id, a.data, a.id)
    if not named and r["verdict"] in ("ok", "planned") and not own:
        return [], False   # --all, not named: silent when it can run, as the machine's other checks
    lines = render(r) + [f"  refused  {e.split(': ', 1)[-1]} (brain check)" for e in own]
    return lines, named and (r["verdict"] == "fallback" or bool(own))


def health(root: Path | None, wanted: list[str], *, named: bool = True, facts: dict | None = None, out=None,
           but: tuple = ()) -> int:
    """``brain health ID...`` (``adapters``: every one): each declaration's report, and what brain check refuses in
    it. Exit 1 when a named adapter lacks a requirement (its fallback holds) or its declaration is refused (with
    ``adapters``: any declaration); 0 otherwise, and always under --all (an indicator: a fallback is not a failure of
    the machine). ``but``: the ids left out (--all, after the named ones were reported)."""
    got = _read(root, out)
    if got is None:
        return 1 if named else 0
    reg, errs = got
    chosen, errs = _pick(reg, errs, wanted, named, but)
    known = _facts_for(chosen, facts)
    results = [_one(a, known, named) for a in chosen]
    for line in _lines(bool(reg) or not named, results, errs):
        print(line, file=out or sys.stdout, flush=True)
    return 1 if any(bad for _, bad in results) or (named and errs) else 0


def _pick(reg: dict, errs: list[str], wanted: list[str], named: bool, but: tuple) -> tuple[list[Adapter], list[str]]:
    """The adapters to report and the registry's errors to say: every declaration's (with ``adapters`` or --all, what
    brain check refuses beyond their shapes: an id taken twice), else none."""
    every = CHECK in wanted or not named
    ids = reg if every else wanted
    return [reg[i] for i in ids if i in reg and i not in but], (errs if every else [])


def _lines(any_declared: bool, results: list[tuple[list[str], bool]], errs: list[str]) -> list[str]:
    head = [] if any_declared else [f"{CHECK} OFF (no graph adapter declared)"]
    return head + [line for mine, _ in results for line in mine] + [f"{CHECK} error: {e} (brain check)" for e in errs]


def _read(root: Path | None, out) -> tuple[dict[str, Adapter], list[str]] | None:
    """The declarations, or None once said why they cannot be read (brain health never breaks on one)."""
    try:
        return declared(root)
    except Exception as exc:  # noqa: BLE001 - brain health never breaks on a declaration; brain check says why
        print(f"{CHECK} error: the declarations cannot be read ({type(exc).__name__}: {exc})", file=out or sys.stdout)
        return None


def _facts_for(chosen: list[Adapter], facts: dict | None) -> dict | None:
    """The facts given, else the probe's (only when a requirement of theirs is a fact, not an env:NAME)."""
    if facts is not None or not any(not r.startswith("env:") for a in chosen for r in a.requires):
        return facts
    return _facts()
