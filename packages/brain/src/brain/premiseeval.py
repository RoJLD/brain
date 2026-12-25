"""The premises' evaluator (wi-brain-premise-evaluator; spec decision premises, PREM-2; TG-2): one token-free reader
of ``check`` v1 and of the premise edges, run by ``brain sync`` (so ``brain refresh``), the alerts pass and ``brain
decision premise eval``.

    brain decision premise eval [NODE] [--json] [--write] [--offline] [--today D]

**The checks** (:func:`evaluate`), an Assumption's ``check`` as research_graph.premises reads it, each to ``holds``,
``broken`` or ``unknown`` with its evidence:

- ``v1:node ID in S,S``: the node's status is one of them; a node no store of the registry holds here reads unknown;
- ``v1:config KEY OP V``: the value of config.json's KEY, read from its Setting node
  (``cfg:<project>:config:<key>``, brain.settingnodes), else from config.json itself (a store without the settings
  layer); a masked key reads unknown. V is JSON (``true``, ``3``, ``"x"``) or a bare word; ``<``, ``<=``, ``>``,
  ``>=`` compare numbers only;
- ``v1:measure NAME OP N``: a measure (:func:`measure`): ``probe:<name>`` (the age in seconds of the dependency
  probe's last run, brain.depprobes), ``ledger:cost.<N>d`` (the API-price cost of the last N days, the token ledger)
  and ``ledger:sessions.<N>d`` (the sessions of those days), ``node:<id>/<prop>`` (a node's numeric prop: a limit's
  measured ``value``); another source reads unknown, never broken;
- ``v1:date OP YYYY-MM-DD``: today against the day;
- ``v1:visibility OWNER/NAME == V``: the repository's visibility through ``gh repo view`` (``--offline``, a timeout,
  gh missing or refusing: unknown).

A check this engine cannot read (no version, a later version, a malformed body) reads unknown, never broken.

**Another store's node** (:func:`find`): a check or a trigger may name a node another store of the registry holds
(``brain decision premise add`` takes its id). It is read there, with that store's project: its config.json for a
Setting, its own check for an Assumption. A node no store on this machine holds reads unknown, and the evidence names
the projects that are not here: never holds, never broken. Nothing a node of the personal sphere says enters the
evidence of a project outside it (:func:`_told`): the state is kept, the evidence is ``<id>: read in its own store``.

**What it writes** (``--write``, and ``brain sync`` in a brain's own root; :func:`write`), never anything else:

- a checkable Assumption's status, when its check now says otherwise: ``status``, ``props.evaluated`` (the day of
  that change), ``props.evidence`` and one line appended to ``props.history`` (``YYYY-MM-DD was -> now: evidence``,
  the last :data:`HISTORY_MAX` kept). A check that reads unknown leaves the status as it is; a status unchanged
  writes nothing, so a daily sync leaves the file alone;
- a met trigger, a revisit question in the decision queue (a DDR, brain.decisions.ask, the recommended option to
  review the decision first): never a change of the decision itself. A trigger is met when
  - a ``revisit_when`` edge's ``when`` holds: ``done`` (the target done, reached, have, retired, answered, integrated,
    archived or dropped), ``wave-closed`` (reached), ``published`` (published, released or have), ``after:DATE``
    (the day reached), ``above:N`` and ``below:N`` (the target's number: an Assumption's measure check, read now,
    else a Setting's value or a node's ``props.value``), ``changed`` (a config.json Setting whose value differs from its value on the source's
    day, an ADR's or its ``props.created``, along git's first-parent history, brain.revisit.ConfigHistory);
    ``judgement`` and a ``when`` of a later engine are never evaluated;
  - a ``rests_on`` edge's target no longer holds: an Assumption now ``broken``, or a Setting whose value is not the
    edge's ``holds``.
  - an ``alternative_to`` edge's ``trigger`` written as a v1 check holds (brain.techtriggers: met when the check
    holds, both ends in force; its DDR's source is the choice in force).
  The source must still be in force (not superseded, retired, dropped, archived, done or reached). Each trigger is
  filed once: its DDR id carries a key of the edge (``ddr-<day>-revisit-<key>-<source>``, :func:`key`), and a DDR
  of that key in any state (answered and archived ones included) keeps it from being filed again. A new edge is a
  new key.

**What it lists** (the report, the digest): the judgement Assumptions by their ``review_by`` (due when the day is
reached), and the watchable ones with the technology watch's matches (brain.watch) on them or on the technologies
they limit (``limited_by``) since their last evaluation, as evidence for a person: never a status.

The alerts pass (brain.alerts, source ``premise``, level info unless ``levels: {premise: ...}``) shows what a sync
would write and has not: a status to record or a trigger to file, never written there (a main checkout stays clean).

The ``--json`` keys are a public contract (``v`` 1, keys only added): ``v, today, store, assumptions, triggers,
judgement, watchable, counts``; each assumption ``id, check, was, state, status, evidence, changed``; each trigger
``key, from, to, type, when, holds, then, state, evidence, filed``; each judgement ``id, statement, review_by,
due``; each watchable ``id, statement, since, matches``.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import graph, premises

V = 1
HISTORY_MAX = 20
TITLE_MAX = 100   # a revisit DDR's title: schemas/ddr.schema.json caps ``title`` at 100 (a test keeps them equal)
GH_TIMEOUT = 15.0
CLOSED = ("done", "reached", "have", "retired", "answered", "integrated", "archived", "dropped")
PUBLISHED = ("published", "released", "have")
INACTIVE = ("superseded", "retired", "dropped", "archived", "done", "reached")
WATCH_DAYS = 30   # a watchable Assumption never evaluated: the watch's matches of the last 30 days
_OP_RE = re.compile(r"(==|!=|<=|>=|<|>)")
_DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_SPAN_RE = re.compile(r"(cost|sessions)\.(\d{1,4})d")
_FILED_RE = re.compile(r"^ddr-\d{4}-\d{2}-\d{2}-revisit-([0-9a-f]{8})(?:-|$)")


@dataclass
class Result:
    state: str        # holds, broken, unknown
    evidence: str
    value: object = None


@dataclass
class Ctx:
    """What the checks read, loaded once per pass."""
    store: Path
    root: Path
    project: str
    today: str
    offline: bool = False
    runner: object = None     # (argv, timeout) -> CompletedProcess; gh's
    nodes: dict = field(default_factory=dict)
    veiled: bool = False     # another store, of the personal sphere, read for a project outside it: a state, no word
    _cache: dict = field(default_factory=dict)

    def once(self, key, make):
        if key not in self._cache:
            self._cache[key] = make()
        return self._cache[key]


def is_day(text: str) -> bool:
    """``text`` is a day as ``--today`` takes it, YYYY-MM-DD and a real date (brain decision premise eval, brain tech
    measure|triggers and brain adr revisit check it before anything is read: the day is written in props.measured and the DDRs)."""
    try:
        return bool(_DAY_RE.fullmatch(text)) and bool(date.fromisoformat(text))
    except ValueError:
        return False


def context(store: Path, root: Path, project: str, today: str = "", offline: bool = False, runner=None) -> Ctx:
    nodes = {nid: n for nid, (_, n) in graph.node_index(store).items()}
    return Ctx(store, Path(root), project, today or date.today().isoformat(), offline, runner, nodes)


# --- the registry's other stores ---------------------------------------------------------------------------------

def _pool(ctx: Ctx) -> tuple[list[Ctx], list[str]]:
    """(the pass's own store and every other store of the registry on this machine, each with its project's root and
    name, as brain.crossstore sees them; what could not be read: a project not here, a store that does not load).
    Read once per pass, the first time a check or a trigger names a node its own store does not hold. A store two
    projects list is the one's whose root holds it: its config.json and its history are that project's. A store of
    the personal sphere is veiled for a pass of a project outside it (:func:`_told`), and never named as unread."""
    from . import crossstore, projects
    failed = (*graph.unreadable(), graph.GraphError)

    def read():
        pool, unread, seen = [ctx], [], {crossstore._key(ctx.store)}
        try:
            reg = projects.seen_from(ctx.root, ctx.store)
            listed = [(p, s) for p in reg.values() for s in projects.stores_of(p)]
        except failed:
            return pool, ["the registry"]
        veiled = _veil(ctx, reg)
        for p, store in sorted(listed, key=lambda x: not projects._inside(x[1], x[0].root)):
            hidden = veiled(p.name, store)
            label = "a store of the personal sphere" if hidden else f"{p.name}:{crossstore._rel(store, p.root)}"
            try:
                _reached(store / "schema.yaml")
                if not (store / "schema.yaml").is_file():
                    unread += [] if p.root.is_dir() else [label]   # a project with no store is no gap
                elif crossstore._key(store) not in seen:
                    seen.add(crossstore._key(store))
                    pool.append(context(store, p.root, p.name, ctx.today, ctx.offline, ctx.runner))
                    pool[-1].veiled = hidden
            except failed:
                unread.append(label)
        for other in pool[1:]:
            other._cache["pool"] = (pool, unread)
        return pool, unread
    return ctx.once("pool", read)


def _veil(ctx: Ctx, reg: dict):
    """(project name, store) -> whether what that store says is kept out of this pass's evidence: a store of the
    personal sphere (brain.scopes.personal, the one rule of every read across projects), unless the pass's project is
    in that sphere for certain (brain.scopes.in_personal: ``personal`` says yes to a doubt because it hides, and here
    that yes would grant). Every other store when the sphere cannot be read (fail closed)."""
    from . import scopes
    try:
        sphere = scopes.personal_sphere(ctx.root, reg)
        if scopes.in_personal(scopes.load(ctx.root), ctx.project):
            return lambda name, store: False
    except (*graph.unreadable(), graph.GraphError):
        return lambda name, store: True
    return lambda name, store: name in sphere.names or sphere.holds(store)


def _apart(nid: str) -> str:
    """The evidence of a node of a veiled store: its id, which the premise names already, and nothing it says."""
    return f"{nid}: read in its own store"


def _told(r: Result, nid: str, held: Ctx) -> Result:
    """``r``, its evidence and value kept out when the store that holds ``nid`` is veiled: the evidence goes to this
    project's committed records (a DDR, props.evidence and history) and to its alerts."""
    return Result(r.state, _apart(nid)) if held.veiled else r


def find(nid: str, ctx: Ctx) -> tuple[dict | None, Ctx, str]:
    """(the node ``nid``, the context of the store that holds it, ''): the pass's own store first, else the one other
    store of the registry that does (an edge may name its nodes, brain.crossstore). (None, ``ctx``, why) when no store
    read here holds it, or when several do: what it says cannot be told, and never reads as fine."""
    n = ctx.nodes.get(nid)
    if n is not None:
        return n, ctx, ""
    pool, unread = _pool(ctx)
    held = [o for o in pool if o is not ctx and nid in o.nodes]
    if len(held) == 1:
        return held[0].nodes[nid], held[0], ""
    if held:
        return None, ctx, f"{nid}: held by {len(held)} other stores of the registry"
    gap = f" (not read: {', '.join(unread)})" if unread else ""
    return None, ctx, f"{nid}: not a node of this store nor of another store of the registry on this machine{gap}"


# --- values and comparison ---------------------------------------------------------------------------------------

def parse_value(text: str):
    """V as written in a check: JSON when it reads as JSON, else the bare text."""
    t = str(text).strip()
    try:
        return json.loads(t)
    except ValueError:
        return t[1:-1] if len(t) >= 2 and t[0] == t[-1] and t[0] in "'\"" else t


def _number(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip())
    except ValueError:
        return None


def compare(left, op: str, right) -> bool | None:
    """``left OP right``; None when it cannot be told (an order between values that are not both numbers)."""
    if op in ("==", "!="):
        a, b = _number(left), _number(right)
        same = a == b if a is not None and b is not None else \
            json.dumps(left, sort_keys=True, default=str) == json.dumps(right, sort_keys=True, default=str)
        return same if op == "==" else not same
    a, b = _number(left), _number(right)
    if a is None or b is None:
        return None
    return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]


def _show(v) -> str:
    return json.dumps(v, ensure_ascii=False, default=str) if not isinstance(v, str) else v


def _split(body: str) -> tuple[str, str, str]:
    """``LEFT OP RIGHT`` around the first operator."""
    m = _OP_RE.search(body)
    return body[:m.start()].strip(), m.group(1), body[m.end():].strip()


# --- the checks --------------------------------------------------------------------------------------------------

def evaluate(check: str, ctx: Ctx) -> Result:
    """An Assumption's check as holds, broken or unknown, with its evidence."""
    rp = premises.rp()
    v = rp.check_version(check)
    if v is None:
        return Result("unknown", f"check {check!r} states no version")
    if v != rp.CHECK_V:
        return Result("unknown", f"a v{v} check, of a later engine: not read")
    problem = rp.check_problem(check)
    if problem:
        return Result("unknown", problem)
    body = str(check).strip().split(":", 1)[1].strip()
    subject, _, rest = body.partition(" ")
    return {"node": _node_check, "config": _config_check, "measure": _measure_check, "date": _date_check,
            "visibility": _visibility_check}[subject](rest.strip(), ctx)


def _verdict(ok: bool | None, said: str, value=None) -> Result:
    if ok is None:
        return Result("unknown", said, value)
    return Result("holds" if ok else "broken", said, value)


def _node_check(rest: str, ctx: Ctx) -> Result:
    nid, _, wanted = rest.partition(" in ")
    nid = nid.strip()
    allowed = [s.strip().strip("\"'") for s in wanted.split(",") if s.strip()]
    n, held, why = find(nid, ctx)
    if n is None:
        return Result("unknown", why)
    status = str(n.get("status") or "")
    return _told(_verdict(status in allowed, f"{nid} is {status or 'without a status'} (holds in "
                          f"{', '.join(allowed)})", status), nid, held)


def setting(ctx: Ctx, key: str) -> tuple[object, str, bool]:
    """config.json's KEY: (value, where it was read, known). Its Setting node first, else the file."""
    from . import settingnodes
    nid = settingnodes.node_id(ctx.project, "config", key.split("."))
    n = ctx.nodes.get(nid)
    if n is not None:
        props = _props(n)
        if "value" not in props:
            return None, f"{nid} shows no value (an object or a long list)", False
        return props["value"], nid, True

    def from_file():
        try:
            data = settingnodes.read(ctx.root, "config")
        except ValueError as exc:
            return {"error": str(exc)}
        return {"keys": {k.dotted: k for k in settingnodes.keys_of("config", data)}} \
            if data is not settingnodes.MISSING else {"keys": {}}
    held = ctx.once("config-keys", from_file)
    if "error" in held:
        return None, f"config.json: {held['error']}", False
    k = held["keys"].get(key)
    if k is None:
        return None, f"{key}: not a key of config.json", False
    shown = settingnodes.shown("config", k)
    if "value" not in shown:
        return None, f"config.json {key} shows no value", False
    return shown["value"], f"config.json {key} (no Setting node)", True


def _config_check(rest: str, ctx: Ctx) -> Result:
    key, op, raw = _split(rest)
    value, where, known = setting(ctx, key)
    if not known:
        return Result("unknown", where)
    from . import configset
    if value == configset.MASK:
        return Result("unknown", f"{where}: masked")
    want = parse_value(raw)
    return _verdict(compare(value, op, want), f"{where} = {_show(value)} ({op} {_show(want)})", value)


def _probe(what: str, ctx: Ctx) -> tuple[float | None, str]:
    """The age in seconds of the dependency probe's last run on this machine."""
    from . import depprobes
    rows = ctx.once("probes", lambda: {r.get("name"): r for r in depprobes.last().get("probes") or []})
    r = rows.get(what)
    if r is None:
        return None, f"probe {what}: never run on this machine"
    if r.get("age_s") is None:
        return None, f"probe {what}: {r.get('state', '?')}, no age ({r.get('why', '')})"
    return float(r["age_s"]), f"probe {what}: {r.get('state', '?')}, {r['age_s']} s old (last run {r.get('at', '?')})"


def _ledger(what: str, ctx: Ctx) -> tuple[float | None, str]:
    """``cost.<N>d`` or ``sessions.<N>d`` of the token ledger, the N days to today."""
    m = _SPAN_RE.fullmatch(what)
    if not m:
        return None, f"ledger:{what}: cost.<N>d or sessions.<N>d"
    days = int(m.group(2))
    from . import usage
    rows = ctx.once("ledger", lambda: list(usage.load().values()))
    end = datetime.fromisoformat(ctx.today).replace(tzinfo=timezone.utc) + timedelta(days=1)
    start = end - timedelta(days=days)
    if m.group(1) == "cost":
        v = usage.cost_between(rows, start, end)
        return round(v, 2), f"ledger cost of the {days} day(s) to {ctx.today}: {v:.2f} USD (API prices)"
    since, until = start.date().isoformat(), end.date().isoformat()
    n = sum(1 for r in rows if isinstance(r, dict) and usage.in_window(r, since, until))
    return float(n), f"ledger: {n} session(s) in the {days} day(s) to {ctx.today}"


def _node_prop(what: str, ctx: Ctx) -> tuple[float | None, str]:
    """``<id>/<prop>``: a node's number. A prop that is no number is said so, its text never copied."""
    nid, _, prop = what.rpartition("/")
    n, held, why = find(nid, ctx) if nid else (None, ctx, f"{what}: names no node")
    if n is None:
        return None, f"{why} (node:ID/PROP)"
    raw = _props(n).get(prop)
    value = _number(raw)
    if held.veiled:
        return value, _apart(nid)
    said = f"= {raw}" if value is not None else "= unset" if raw is None else "is not a number"
    return value, f"{nid} {prop} {said}"


MEASURES = {"probe": _probe, "ledger": _ledger, "node": _node_prop}


def measure(name: str, ctx: Ctx) -> tuple[float | None, str]:
    """A measure's value now and where it comes from; None when it cannot be read (:data:`MEASURES`), or when it is a
    number of a veiled store: a caller may show or record it (brain.techtriggers)."""
    source, _, what = name.partition(":")
    nid = what.rpartition("/")[0]
    value, said = _measured(name, ctx)
    return (None if source == "node" and nid and find(nid, ctx)[1].veiled else value), said


def _measured(name: str, ctx: Ctx) -> tuple[float | None, str]:
    """:func:`measure`, the number of a veiled store included: for a state, never shown."""
    source, _, what = name.partition(":")
    if source not in MEASURES or not what:
        return None, f"measure {name!r}: not a source this engine reads (probe:, ledger:cost.Nd, " \
                     "ledger:sessions.Nd, node:ID/PROP)"
    return MEASURES[source](what, ctx)


def _measure_check(rest: str, ctx: Ctx) -> Result:
    name, op, raw = _split(rest)
    value, said = _measured(name, ctx)
    if value is None:
        return Result("unknown", said)
    return _verdict(compare(value, op, float(raw)), f"{said} ({op} {raw})", value)


def _date_check(rest: str, ctx: Ctx) -> Result:
    _, op, day = _split("date " + rest)
    return _verdict(compare(ctx.today.replace("-", ""), op, day.replace("-", "")), f"today {ctx.today} ({op} {day})")


def gh(argv: list[str], timeout: float) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")


def visibility(repo: str, ctx: Ctx) -> tuple[str, str]:
    """The repository's visibility (public, private, internal), '' with why when it cannot be read."""
    if ctx.offline:
        return "", f"{repo}: not read (offline)"

    def read():
        run = ctx.runner or gh
        try:
            p = run(["gh", "repo", "view", repo, "--json", "visibility", "-q", ".visibility"], GH_TIMEOUT)
        except (OSError, subprocess.SubprocessError) as exc:
            return "", f"{repo}: gh did not answer ({type(exc).__name__})"
        out = (p.stdout or "").strip().lower()
        if p.returncode != 0 or out not in ("public", "private", "internal"):
            return "", f"{repo}: gh said {' '.join((p.stderr or p.stdout or '').split())[:120] or p.returncode}"
        return out, f"{repo} is {out} (gh)"
    return ctx.once(("visibility", repo), read)


def _visibility_check(rest: str, ctx: Ctx) -> Result:
    repo, _, want = _split(rest)
    got, said = visibility(repo, ctx)
    if not got:
        return Result("unknown", said)
    return _verdict(got == want, f"{said} (== {want})", got)


# --- the pass ----------------------------------------------------------------------------------------------------

def _props(n: dict) -> dict:
    """A node's props; {} for one whose props are no mapping: its own store's check says so, and no pass stops on it."""
    p = n.get("props")
    return p if isinstance(p, dict) else {}


def assumptions(ctx: Ctx, only: str = "") -> list[dict]:
    """Each checkable Assumption with a check, evaluated: its status as written (``was``), what the check says
    (``state``), the status it gets (``status``: unknown keeps the one written) and whether that is a change."""
    out = []
    for nid, n in sorted(ctx.nodes.items()):
        p = _props(n)
        if n.get("type") != premises.ASSUMPTION or p.get("class") != "checkable" or not p.get("check"):
            continue
        if only and only != nid:
            continue
        was = premises.rp().assumption_status(n)
        r = evaluate(str(p["check"]), ctx)
        status = was if r.state == "unknown" else r.state
        out.append({"id": nid, "check": str(p["check"]), "was": was, "state": r.state, "status": status,
                    "evidence": r.evidence, "changed": status != was})
    return out


def key(edge: dict) -> str:
    """The trigger's key: the edge's type, ends and condition, hashed (the DDR that files it carries it)."""
    p = edge.get("props") or {}
    said = f"{edge['type']}|{edge['from']}|{edge['to']}|{p.get('when', '')}|{p.get('holds', '')}"
    return hashlib.sha1(said.encode("utf-8")).hexdigest()[:8]


def _source_day(nid: str, n: dict) -> str:
    m = re.match(r"(?:adr|sdr|ddr)-(\d{4}-\d{2}-\d{2})-", nid)
    if m:
        return m.group(1)
    created = str(_props(n).get("created") or "")[:10]
    return created if _DAY_RE.fullmatch(created) else ""


def _number_of(nid: str, ctx: Ctx) -> tuple[float | None, str]:
    """A target's number: an Assumption's measure, read now, else a Setting's value or a node's props.value. A
    measure check wins over props.value: ``brain tech measure --write`` records a limit's value there, a snapshot
    of its day that a live read must not take for the measure (review of #464); a measure that cannot be read now
    (a malformed check or a later engine's included) reads unknown, never the snapshot. ``ctx``: the store's that
    holds it."""
    p = _props(ctx.nodes.get(nid) or {})
    check, rp = str(p.get("check") or "").strip(), premises.rp()
    version = rp.check_version(check)
    body = check.split(":", 1)[1].strip() if version is not None else ""
    if body.split(None, 1)[:1] == ["measure"]:
        problem = rp.check_problem(check) if version == rp.CHECK_V else f"a v{version} check, of a later engine: not read"
        if problem:
            return None, f"{nid}: {problem}"
        return _measured(_split(body[len("measure"):])[0], ctx)
    if "value" in p and _number(p["value"]) is not None:
        return _number(p["value"]), f"{nid} = {p['value']}"
    return None, f"{nid}: no number (a Setting's value, props.value, or a measure check)"


def _revisit(e: dict, ctx: Ctx, statuses: dict[str, str]) -> Result:
    when = str((e.get("props") or {}).get("when") or "")
    to = e["to"]
    if not premises.rp().when_known(when):
        return Result("unknown", f"when {when!r}: not of v1, not evaluated")
    if when == "judgement":
        return Result("judgement", "a judgement: a person's dated review")
    if when.startswith("after:"):
        day = when[6:]
        return _verdict(ctx.today < day, f"today {ctx.today}, after {day}")
    n, held, why = find(to, ctx)
    if n is None:
        return Result("unknown", why)
    if when in STATUS_WHENS:
        status = statuses.get(to) or str(n.get("status") or "")
        r = _verdict(status not in STATUS_WHENS[when], f"{to} is {status or 'without a status'}")
    elif when.startswith(("above:", "below:")):
        r = _crossed(to, when, held)
    else:
        r = _changed(e, to, ctx, held)   # the last when of v1
    return _told(r, to, held)


STATUS_WHENS = {"done": CLOSED, "wave-closed": ("reached",), "published": PUBLISHED}


def _crossed(to: str, when: str, ctx: Ctx) -> Result:
    """``above:N`` or ``below:N``: met once the target's number crossed N."""
    value, said = _number_of(to, ctx)
    if value is None:
        return Result("unknown", said)
    bound = float(when.split(":", 1)[1])
    crossed = value > bound if when.startswith("above:") else value < bound
    return _verdict(not crossed, f"{said} ({when})", value)


def _changed(e: dict, to: str, ctx: Ctx, held: Ctx) -> Result:
    """``changed``: the Setting's value now against the one of the source's day, in the config.json of the project
    whose store holds it (``held``)."""
    from . import revisit, settingnodes
    sid = settingnodes.parse_id(to)
    if not sid or sid[1] != "config":
        return Result("unknown", f"changed: read for a config.json Setting only ({to} is not one)")
    if held is not ctx and sid[0] != held.project:   # never judged on another project's history
        return Result("unknown", f"changed: {to} is {sid[0]}'s setting, held by a store of {held.project}")
    day = _source_day(e["from"], ctx.nodes.get(e["from"]) or {})
    if not day:
        return Result("unknown", f"changed: {e['from']} has no day (an ADR's, or props.created)")
    hist = held.once("config-history", lambda: revisit.ConfigHistory(held.root))
    if not hist.versions:
        return Result("unknown", "changed: no git history of config.json here")
    t = hist.changed(".".join(sid[2]), day)
    return Result("broken", t.evidence) if t else Result("holds", f"{'.'.join(sid[2])}: unchanged since {day}")


def _rests(e: dict, ctx: Ctx, statuses: dict[str, str]) -> Result | None:
    """A rests_on edge's state, None when it is not one this engine reads (any node but an Assumption, or a Setting
    with ``holds``). One of these that no store read here holds, known by its id, is unknown with the reason. Another
    store's checkable Assumption is evaluated now with that store's own project, as that store's pass would."""
    from . import settingnodes
    to, p = e["to"], e.get("props") or {}
    read = settingnodes.parse_id(to) and "holds" in p
    n, held, why = find(to, ctx)
    if n is None:
        return Result("unknown", why) if read or to.startswith(premises.rp().ASM_PREFIX) else None
    if n.get("type") == premises.ASSUMPTION:
        if to not in statuses and held is not ctx:
            statuses = {a["id"]: a["status"] for a in held.once(("assumption", to), lambda: assumptions(held, to))}
        status = statuses.get(to) or premises.rp().assumption_status({**n, "props": _props(n)})
        return _told(_verdict(None if status == "unknown" else status != "broken", f"{to} is {status}"), to, held)
    return _told(_rests_setting(to, _props(n), str(p["holds"])), to, held) if read else None


def _rests_setting(to: str, props: dict, holds: str) -> Result:
    """A Setting's value against what the premise holds; a masked one, or one that shows no value, is unknown."""
    from . import configset
    if "value" not in props:
        return Result("unknown", f"{to} shows no value")
    v = props["value"]
    if v == configset.MASK:
        return Result("unknown", f"{to}: masked")
    return _verdict(compare(v, "==", parse_value(holds)), f"{to} = {_show(v)} (holds {holds})", v)


def triggers(ctx: Ctx, statuses: dict[str, str], only: str = "") -> list[dict]:
    """Every premise edge this engine evaluates, from a source still in force: its state (met, not met, unknown,
    judgement), evidence and the DDR that filed it."""
    filed = filed_keys(ctx.root)
    out = []
    for e in premises.edges(ctx.store):
        if e["type"] not in (premises.REST, premises.REVISIT) or (only and only not in (e["from"], e["to"])):
            continue
        src = ctx.nodes.get(e["from"]) or {}
        if str(src.get("status") or "") in INACTIVE:
            continue
        r = _revisit(e, ctx, statuses) if e["type"] == premises.REVISIT else _rests(e, ctx, statuses)
        if r is None:
            continue
        state = {"holds": "not met", "broken": "met"}.get(r.state, r.state)
        p = e.get("props") or {}
        k = key(e)
        out.append({"key": k, "from": e["from"], "to": e["to"], "type": e["type"], "when": str(p.get("when") or ""),
                    "holds": str(p.get("holds") or ""), "then": str(p.get("then") or ""), "state": state,
                    "evidence": r.evidence, "filed": filed.get(k, "")})
    from . import techtriggers
    return out + techtriggers.rows(ctx, filed, only)   # the alternatives' triggers written as a check


def filed_keys(root: Path) -> dict[str, str]:
    """{trigger key: the DDR that filed it}, in any state: the checkout's records, then the default branch's as git
    last fetched them (``origin/HEAD``; no network), so a branch cut before another one's revisit DDR merged does not
    file it again. Two branches that file the same trigger before either merges still write two DDRs: the second is
    archived by hand (docs/premises.md)."""
    from . import actions
    d = Path(root) / "records" / "ddr"
    names = [f.stem for f in sorted(d.glob("*.yaml"))] if d.is_dir() else []
    listed = actions.git(root, "ls-tree", "--name-only", "origin/HEAD", "records/ddr/", timeout=10)
    names += [Path(line).stem for line in listed.splitlines() if line.endswith(".yaml")]
    out: dict[str, str] = {}
    for name in names:
        m = _FILED_RE.match(name)
        if m:
            out.setdefault(m.group(1), name)
    return out


def judgement(ctx: Ctx) -> list[dict]:
    rows = []
    for nid, n in ctx.nodes.items():
        p = _props(n)
        if n.get("type") == premises.ASSUMPTION and p.get("class") == "judgement":
            rb = str(p.get("review_by") or "")
            rows.append({"id": nid, "statement": str(p.get("statement") or ""), "review_by": rb,
                         "due": bool(rb) and rb <= ctx.today})
    return sorted(rows, key=lambda r: (not r["review_by"], r["review_by"], r["id"]))


def watchable(ctx: Ctx) -> list[dict]:
    """The watchable Assumptions with the watch's matches on them, or on the technologies they limit, since their
    last evaluation (else the last :data:`WATCH_DAYS` days)."""
    rows = [(nid, n) for nid, n in sorted(ctx.nodes.items())
            if n.get("type") == premises.ASSUMPTION and _props(n).get("class") == "watchable"]
    limits = _limited(ctx.store) if rows else {}
    out = []
    for nid, n in rows:
        since = str(_props(n).get("evaluated") or "")[:10] or \
            (date.fromisoformat(ctx.today) - timedelta(days=WATCH_DAYS)).isoformat()
        window = ctx.once(("watch", since), lambda s=since: _watch(ctx.project, s, ctx.today))
        out.append({"id": nid, "statement": str(_props(n).get("statement") or ""), "since": since,
                    "matches": _matches(window, {nid, *limits.get(nid, set())})})
    return out


def _limited(store: Path) -> dict[str, set[str]]:
    """{Assumption: the technologies limited_by it}."""
    limits: dict[str, set[str]] = {}
    for f in [store / "edges.yaml", *sorted((store / "edges").glob("*.yaml"))]:
        for e in graph.load_yaml_list(f):
            if isinstance(e, dict) and e.get("type") == "limited_by":
                limits.setdefault(str(e.get("to")), set()).add(str(e.get("from")))
    return limits


def _matches(window: dict, reach: set[str]) -> list[dict]:
    """The watch window's entries matched to a node of ``reach``."""
    return [{"node": w["node"], **{k: x.get(k, "") for k in ("title", "url", "published", "signal")}}
            for w in window.get("nodes") or [] if w.get("node") in reach for x in w.get("entries") or []]


def _watch(project: str, since: str, until: str) -> dict:
    import sqlite3

    from . import watch
    try:
        return watch.window(project, since, until)
    except (watch.WatchError, OSError, ValueError, sqlite3.Error) as exc:
        return {"error": " ".join(str(exc).split())[:200]}


def report(store: Path, root: Path, project: str, today: str = "", *, offline: bool = False, runner=None,
           node: str = "") -> dict:
    """What the evaluator reads now (nothing written): the ``--json`` document."""
    doc = {"v": V, "today": "", "store": str(store), "assumptions": [], "triggers": [], "judgement": [],
           "watchable": [], "counts": {}}
    if not (store / "schema.yaml").is_file() or not premises.supported(store):
        doc["today"] = today or date.today().isoformat()
        doc["counts"] = _counts(doc)
        return doc
    ctx = context(store, root, project, today, offline, runner)
    doc["today"] = ctx.today
    every = assumptions(ctx)   # all of them: a trigger reads the status its Assumption gets now
    doc["triggers"] = triggers(ctx, {a["id"]: a["status"] for a in every}, node)
    ends = {x for t in doc["triggers"] for x in (t["from"], t["to"])} | {node}
    doc["assumptions"] = [a for a in every if not node or a["id"] in ends]
    if not node:
        doc["judgement"] = judgement(ctx)
        doc["watchable"] = watchable(ctx)
    doc["counts"] = _counts(doc)
    return doc


def _counts(doc: dict) -> dict:
    t = doc["triggers"]
    return {"assumptions": len(doc["assumptions"]), "changed": sum(1 for a in doc["assumptions"] if a["changed"]),
            "triggers": len(t), "met": sum(1 for x in t if x["state"] == "met"),
            "to_file": len(to_file(doc)), "due_reviews": sum(1 for j in doc["judgement"] if j["due"]),
            "watch_matches": sum(len(w["matches"]) for w in doc["watchable"])}


def to_file(doc: dict) -> list[dict]:
    return [t for t in doc["triggers"] if t["state"] == "met" and not t["filed"]]


# --- writing -----------------------------------------------------------------------------------------------------

def record_status(store: Path, a: dict, today: str) -> dict:
    """An Assumption's new status, dated, its history line appended (graph's own door, parse-back checked)."""
    def change(node: dict) -> None:
        props = node.setdefault("props", {})
        hist = props.get("history") if isinstance(props.get("history"), list) else []
        hist = [*hist, f"{today} {a['was']} -> {a['status']}: {a['evidence']}"][-HISTORY_MAX:]
        node["status"] = a["status"]
        props.update({"evaluated": today, "evidence": a["evidence"], "history": hist})
    return graph._edit(store, a["id"], change)


def _say(t: dict) -> str:
    if t["type"] == "alternative_to":
        from . import techtriggers
        return techtriggers.say(t)
    if t["type"] == premises.REVISIT:
        return f"revisit when {t['to']} {t['when']}"
    return f"rests on {t['to']}" + (f" holding {t['holds']}" if t["holds"] else "")


def file(root: Path, t: dict, project: str, today: str, at: str = "", store: Path | None = None) -> str:
    """A met trigger as a revisit DDR in the decision queue: its id (``ddr-<day asked>-revisit-<key>-<source>``; an
    alternative's trigger: brain.techtriggers.file, its source the choice in force)."""
    from . import actions, decisions
    if t["type"] == "alternative_to":
        from . import techtriggers
        return techtriggers.file(root, t, project, today, at, store)
    src = t["from"]
    options = [f"Review it:: a session reads {src} again and records what it decides: a new ADR, a reversal, or a "
               "line that it stands"]
    if t["then"]:
        then = " ".join(t["then"].replace("::", ":").split())[:80]
        options.append(f"Reconsider: {then}:: the option the premise named, put to a decision")
    options.append("Keep it as it is:: nothing changes; this trigger is not filed again (a new premise edge is)")
    title = f"Revisit {src}: {_say(t)}"
    if len(title) > TITLE_MAX:   # the full source and trigger stay in the question and the context
        title = title[:TITLE_MAX - 1].rstrip() + "…"
    ddr, _ = decisions.ask(
        root, title=title, at=at or f"{today}T00:00:00Z", slug=f"revisit-{t['key']}-{actions.slug(src, 30)}",
        question=f"{src} {_say(t)}, and that is now so: {t['evidence']}. Look at the decision again?",
        context=f"Filed by the premise evaluator (brain decision premise eval) on {today}: {t['type']} {src} -> "
                f"{t['to']}, key {t['key']}. Nothing changed by itself (PREM-2, TG-2).",
        options=options, why="what the decision rests on no longer holds, or what would reopen it is met: the queue "
                             "is where a decision waits on its owner, and nothing changes by itself (PREM-2)",
        adrs=[src] if re.match(r"(adr|sdr)-", src) else None, items=[src] if re.match(r"(wi|ms)-", src) else None,
        specs=[src] if src.startswith("spec-") else None, project=project)
    return ddr["id"]


def write(store: Path, root: Path, project: str, doc: dict, at: str = "") -> dict:
    """The statuses that changed recorded and the met triggers filed: {changed: [ids], filed: [DDR ids]}."""
    today = doc["today"]
    changed = [record_status(store, a, today)["id"] for a in doc["assumptions"] if a["changed"]]
    filed = []
    for t in to_file(doc):
        t["filed"] = file(root, t, project, today, at, store)
        filed.append(t["filed"])
    doc["counts"] = _counts(doc)
    return {"changed": changed, "filed": filed}


def sync(store: Path, root: Path, project: str, offline: bool = False) -> tuple[list[str], list[str]]:
    """brain sync's step: evaluated, then the changes written (lines to print, DDRs filed)."""
    if not (store / "schema.yaml").is_file() or not premises.supported(store):
        return [], []
    at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    doc = report(store, root, project, at[:10], offline=offline)   # the day of the stamps, UTC
    if not doc["assumptions"] and not doc["triggers"]:
        return [], []
    done = write(store, root, project, doc, at=at)
    c = doc["counts"]
    line = (f"premises: {c['assumptions']} checkable assumption(s), {len(done['changed'])} status change(s); "
            f"{c['triggers']} trigger(s), {c['met']} met, {len(done['filed'])} filed as revisit DDR(s)")
    return [line] + [f"  filed {d}" for d in done["filed"]], done["filed"]


# --- the alerts pass and the digest ------------------------------------------------------------------------------

def _reached(p: Path) -> None:
    """Raise the OSError of a path no one can tell of (a share that does not answer); nothing for one that is there or
    surely is not. Since Python 3.14 ``Path.is_file`` answers no for both, and the store would read as an empty one."""
    try:
        p.stat()
    except (FileNotFoundError, NotADirectoryError):
        pass


def alert_rows(stores: list[Path], root: Path, project: str) -> list[dict]:
    """What a sync would write and has not (the alerts pass reads it; nothing written, no network): {key, subject,
    message}; and what no one can tell now, a check or a trigger that was not evaluated: {key, subject, unknown}."""
    import yaml
    rows = []
    for store in stores:
        try:
            _reached(store / "schema.yaml")
            doc = report(store, root, project, offline=True)
        except (OSError, ValueError, graph.GraphError, yaml.YAMLError) as exc:   # said as an alert, never a crash
            rows.append({"key": "premise:unreadable", "subject": str(store), "message": f"not evaluated: {exc}"})
            continue
        for a in doc["assumptions"]:
            if a["changed"]:
                rows.append({"key": f"premise:{a['id']}", "subject": a["id"],
                             "message": f"{a['id']}: {a['was']} -> {a['status']}: {a['evidence']} (brain refresh "
                                        "records it)"})
            elif a["state"] == "unknown":
                rows.append({"key": f"premise:{a['id']}", "subject": a["id"],
                             "unknown": a["evidence"] or "not evaluated"})
        rows += [{"key": f"premise:{t['key']}", "subject": t["from"], "unknown": t["evidence"] or "not evaluated"}
                 for t in doc["triggers"] if t["state"] == "unknown" and not t["filed"]]
        for t in to_file(doc):
            rows.append({"key": f"premise:{t['key']}", "subject": t["from"],
                         "message": f"{t['from']} {_say(t)}: met: {t['evidence']} (brain refresh files the revisit "
                                    "DDR)"})
    return rows


def history_in(store: Path, since: str, until: str) -> list[dict]:
    """The Assumptions' status changes dated in [since, until] (props.history), newest first."""
    rows = []
    for nid, (_, n) in graph.node_index(store).items():
        if n.get("type") != premises.ASSUMPTION:
            continue
        for line in _props(n).get("history") or []:
            day = str(line)[:10]
            if _DAY_RE.fullmatch(day) and since <= day <= until:
                rows.append({"id": nid, "day": day, "change": str(line)[11:]})
    return sorted(rows, key=lambda r: (r["day"], r["id"]), reverse=True)


def digest_rows(store: Path | None, since: str, until: str) -> dict:
    """The digest's premises section: the status changes of the window, the judgement reviews due by its end and the
    alternatives' triggers without a metric due for a review (``triggers``, brain.techtriggers.reviews)."""
    if store is None or not (store / "schema.yaml").is_file() or not premises.supported(store):
        return {"changes": [], "reviews": [], "triggers": []}
    nodes = {nid: n for nid, (_, n) in graph.node_index(store).items()}
    reviews = [{"id": nid, "statement": str(_props(n).get("statement") or ""),
                "review_by": str(_props(n).get("review_by"))}
               for nid, n in nodes.items() if n.get("type") == premises.ASSUMPTION
               and _props(n).get("class") == "judgement" and _props(n).get("review_by")
               and str(_props(n)["review_by"]) <= until]
    from . import techtriggers
    return {"changes": history_in(store, since, until), "reviews": sorted(reviews, key=lambda r: r["review_by"]),
            "triggers": [{**r, "day": until} for r in techtriggers.reviews(store, until) if r["due"]]}


# --- rendering ---------------------------------------------------------------------------------------------------

def render(doc: dict, wrote: dict | None = None) -> list[str]:
    c = doc["counts"]
    out = [f"premises on {doc['today']}: {c['assumptions']} checkable assumption(s), {c['changed']} to change; "
           f"{c['triggers']} trigger(s), {c['met']} met, {c['to_file']} to file"]
    for a in doc["assumptions"]:
        mark = f"{a['was']} -> {a['status']}" if a["changed"] else a["status"]
        out.append(f"  {a['id']}  [{mark}]  {a['check']}: {a['evidence']}")
    for t in doc["triggers"]:
        filed = f"  (filed {t['filed']})" if t["filed"] else ""
        out.append(f"  {t['state']:<9} {t['from']} {_say(t)}: {t['evidence']}{filed}")
    return out + _render_lists(doc) + _render_end(c, wrote)


def _render_lists(doc: dict) -> list[str]:
    """The judgement reviews and the watch's matches."""
    out = []
    if doc["judgement"]:
        due = sum(1 for j in doc["judgement"] if j["due"])
        out.append(f"judgement: {len(doc['judgement'])} assumption(s), {due} review(s) due")
        out += [f"  {j['review_by'] or 'no review_by'}{' due' if j['due'] else ''}  {j['id']}  {j['statement'][:80]}"
                for j in doc["judgement"]]
    for w in doc["watchable"]:
        out.append(f"watchable {w['id']}: {len(w['matches'])} watch match(es) since {w['since']}")
        out += [f"  {m['published'][:10] or '-'}  {m['title'][:90]}  ({m['node']})" for m in w["matches"][:5]]
    return out


def _render_end(c: dict, wrote: dict | None) -> list[str]:
    if wrote is not None:
        return [f"written: {len(wrote['changed'])} status change(s), {len(wrote['filed'])} revisit DDR(s)"
                + (f": {', '.join(wrote['filed'])}" if wrote["filed"] else "")]
    if c["changed"] or c["to_file"]:
        return ["a plan: --write records the statuses and files the met triggers (brain sync does it)"]
    return []
