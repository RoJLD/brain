"""Decision premises: the facet any decision-bearing node may carry (the decisions layer v2; spec decision premises,
PREM-1, PREM-5 and PREM-7).

Three edge types, from any node type (``affects`` from an ADR only):

- ``rests_on``: what the choice assumes, to any node; props ``kind``, ``holds`` (the value or state assumed),
  ``since`` (YYYY-MM-DD);
- ``revisit_when``: what would reopen it, to any node; props ``kind``, ``when`` (:data:`WHENS`), ``then`` (the option
  to reconsider);
- ``affects``: what a decision does to a node, from an ADR; props ``effect`` (:data:`EFFECTS`), ``via``.

One node type, **Assumption** (``asm-<project>-<slug>``, frozen at birth): a premise with no node of its own, shared
by every choice that rests on it. Its status is ``unknown``, ``holds``, ``weakened`` or ``broken``; its props
``statement`` and ``class`` (:data:`CLASSES`) are required, ``kind``, ``check`` (a versioned expression, ``v1:...``),
``evaluated`` and ``review_by`` optional.

**The vocabularies are v1 and kept open.** An unknown ``kind``, ``when`` or ``effect`` is kept as written, shown as
``other`` and never evaluated (:func:`shown`). A ``check`` carries its version: one this engine does not know reads
``unknown``, never ``broken`` (:func:`check_version`). An engine at decisions v1 ignores the v2 types: they are
additive, declared in the store's ``schema.yaml``.

**One edge per node pair, premises aside.** The graph is a DiGraph: one edge per (source, target) pair. A premise
often shares its pair with another edge (an item ``decided_by`` an ADR that also ``rests_on`` it; a choice that
``rests_on`` an item and is revisited when it is done), so the loader keeps every premise edge in the graph's
:data:`KEY` table, and puts it in the DiGraph only when its pair is free: a premise never replaces another edge, and
another edge that comes later replaces the premise in the DiGraph only, never in the table. A premise edge whose end
the store does not hold (a regenerated node gone) is set aside in :data:`DANGLING`, so the store still loads and
``check`` refuses it by name (:func:`problems`).
"""

from __future__ import annotations

import re

import networkx as nx

REST, REVISIT, AFFECTS = "rests_on", "revisit_when", "affects"
EDGES = (REST, REVISIT, AFFECTS)
ASSUMPTION = "Assumption"
KEY = "premises"              # graph.graph[KEY]: every premise edge, {from, to, type, props}
DANGLING = "dangling_premises"   # graph.graph[DANGLING]: those with an end the store does not hold
OTHER = "other"

# v1 vocabularies (one-way door: values are only added; an unknown one is kept and shown as ``other``)
KINDS = ("item", "people", "measure", "outcome", "dependency", "technology", "decision", "config", "calendar",
         "doctrine")
WHENS = ("done", "changed", "above:N", "below:N", "after:DATE", "wave-closed", "published", "judgement")
EFFECTS = ("invalidates", "weakens", "enables", "confirms")
CLASSES = ("checkable", "watchable", "judgement")
STATUSES = ("unknown", "holds", "weakened", "broken")
CHECK_SUBJECTS = ("node", "config", "measure", "date", "visibility")
CHECK_V = 1

ASM_PREFIX = "asm-"
_DAY = r"\d{4}-\d{2}-\d{2}"
_NUM = r"-?\d+(?:\.\d+)?"
_WHEN_RE = re.compile(rf"(?:done|changed|wave-closed|published|judgement|(?:above|below):{_NUM}|after:{_DAY})")
_VERSION_RE = re.compile(r"v(\d+):(.*)", re.S)
_CMP = r"(?:==|!=|<=|>=|<|>)"
# check v1: the condition under which the assumption holds
_CHECK_V1 = {
    "node": re.compile(r"node\s+\S+\s+in\s+[A-Za-z_\"-]+(?:\s*,\s*[A-Za-z_\"-]+)*"),   # node wi-x in todo,doing
    "config": re.compile(rf"config\s+[A-Za-z0-9_.\-]+\s*{_CMP}\s*\S.*"),                 # config guards.x == true
    "measure": re.compile(rf"measure\s+[A-Za-z0-9_.:/\-]+\s*{_CMP}\s*{_NUM}"),            # measure ledger:x < 3
    "date": re.compile(rf"date\s*{_CMP}\s*{_DAY}"),                                      # date < 2027-01-01
    "visibility": re.compile(r"visibility\s+\S+\s*==\s*(?:public|private|internal)"),   # visibility repo == private
}
_SLUG_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def is_premise(edge_type) -> bool:
    return edge_type in EDGES


def when_known(when) -> bool:
    """A ``when`` of the v1 vocabulary (``above:3``, ``after:2027-01-01``... its argument checked)."""
    return isinstance(when, str) and bool(_WHEN_RE.fullmatch(when.strip()))


def shown(field: str, value) -> str:
    """The value as a reader shows it: a known one as it is, an unknown one ``other`` (kept in the file)."""
    if value in (None, ""):
        return ""
    known = {"kind": KINDS, "effect": EFFECTS, "class": CLASSES}.get(field)
    if field == "when":
        return str(value) if when_known(value) else OTHER
    return str(value) if known is None or value in known else OTHER


def check_version(check) -> int | None:
    """The version a check states (``v1:...`` -> 1), None when it states none."""
    m = _VERSION_RE.fullmatch(str(check).strip()) if check else None
    return int(m.group(1)) if m else None


def check_problem(check) -> str:
    """Why a check cannot be read by this engine, '' when it can (or is of a version it does not know: unknown)."""
    v = check_version(check)
    if v is None:
        return f"check {check!r} states no version (v1:...)"
    if v != CHECK_V:
        return ""   # a later engine's: read unknown, never broken
    body = _VERSION_RE.fullmatch(str(check).strip()).group(2).strip()
    subject = body.split(None, 1)[0] if body else ""
    if subject not in _CHECK_V1:
        return f"check {check!r}: v1 subject is one of {', '.join(CHECK_SUBJECTS)}"
    if not _CHECK_V1[subject].fullmatch(body):
        return f"check {check!r}: not a v1 {subject} check"
    return ""


def assumption_status(node: dict) -> str:
    """An Assumption's status as this engine reads it: its own, ``unknown`` when its check's version is later than
    this engine's (it cannot tell; never ``broken``)."""
    props = node.get("props") or {}
    v = check_version(props.get("check"))
    if v is not None and v > CHECK_V:
        return "unknown"
    return str(node.get("status") or "unknown")


def assumption_id(project: str, slug: str) -> str:
    return f"{ASM_PREFIX}{project}-{slug}"


def slug_ok(slug: str) -> bool:
    return bool(_SLUG_RE.fullmatch(slug or ""))


# --- the side table ---------------------------------------------------------------------------------------------------

def table(g: nx.DiGraph) -> list[dict]:
    """Every premise edge of the store, {from, to, type, props}, in file order (the DiGraph may hold fewer: one edge
    per pair)."""
    return list(g.graph.get(KEY, []))


def dangling(g: nx.DiGraph) -> list[dict]:
    return list(g.graph.get(DANGLING, []))


def record(g: nx.DiGraph, s: str, d: str, et: str, props) -> None:
    """A premise edge into the table, and into the DiGraph when its pair is free (the loader's door)."""
    g.graph.setdefault(KEY, []).append({"from": s, "to": d, "type": et, "props": dict(props or {})})
    if not g.has_edge(s, d):
        g.add_edge(s, d, type=et, props=dict(props or {}))


def set_aside(g: nx.DiGraph, s, d, et: str, props, missing: list[str]) -> None:
    g.graph.setdefault(DANGLING, []).append({"from": s, "to": d, "type": et, "props": dict(props or {}),
                                             "missing": missing})


def of(g: nx.DiGraph, nid: str) -> dict:
    """What bears on ``nid`` as premises: ``rests_on``, ``revisit_when`` and ``affects`` (its own edges out), and
    ``rested_on_by``, ``revisited_by`` and ``affected_by`` (the edges in)."""
    out = {REST: [], REVISIT: [], AFFECTS: [], "rested_on_by": [], "revisited_by": [], "affected_by": []}
    back = {REST: "rested_on_by", REVISIT: "revisited_by", AFFECTS: "affected_by"}
    for e in table(g):
        if e["from"] == nid:
            out[e["type"]].append(e)
        if e["to"] == nid:
            out[back[e["type"]]].append(e)
    return out


# --- the checks ------------------------------------------------------------------------------------------------------

def problems(g: nx.DiGraph, schema=None) -> list[str]:
    """BLOCKING: a premise edge whose end the store does not hold (dangling, after a regeneration), a checkable
    Assumption without a check, an ``affects`` edge from a node that is not an ADR (when the schema declares its
    endpoints), the same premise written twice."""
    out = [f"premise {e['type']} {e['from']} -> {e['to']}: unknown {', '.join(e['missing'])} (a dangling premise: "
           "brain decision premise rm, or point it at the node that replaced it)" for e in dangling(g)]
    for nid, data in g.nodes(data=True):
        if data.get("type") == ASSUMPTION and (data.get("props") or {}).get("class") == "checkable" \
                and not (data.get("props") or {}).get("check"):
            out.append(f"node {nid}: a checkable Assumption without a check (props.check, v1:...)")
    rules = (getattr(schema, "endpoints", None) or {}).get(AFFECTS) if schema is not None else None
    seen: set[tuple] = set()
    for e in table(g):
        key = (e["from"], e["to"], e["type"])
        if key in seen:
            out.append(f"premise {e['type']} {e['from']} -> {e['to']}: written twice")
        seen.add(key)
        st = g.nodes[e["from"]].get("type") if e["from"] in g else None
        if rules and e["type"] == AFFECTS and st and not any(f is None or st in f for f, _ in rules):
            out.append(f"premise affects {e['from']} -> {e['to']}: from a {st}, not an ADR (schema.yaml endpoints)")
    return out


def advisories(g: nx.DiGraph) -> list[str]:
    """Kept, shown as ``other``, never evaluated: an unknown kind, when or effect; a v1 check this engine cannot
    read; a revisit_when without a when, an affects without an effect."""
    out = []
    for e in table(g):
        p, where = e.get("props") or {}, f"premise {e['type']} {e['from']} -> {e['to']}"
        if p.get("kind") and shown("kind", p["kind"]) == OTHER:
            out.append(f"{where}: kind {p['kind']!r} is not of v1 ({', '.join(KINDS)}): shown as other")
        if e["type"] == REVISIT:
            if not p.get("when"):
                out.append(f"{where}: no when ({', '.join(WHENS)})")
            elif not when_known(p["when"]):
                out.append(f"{where}: when {p['when']!r} is not of v1 ({', '.join(WHENS)}): shown as other")
        if e["type"] == AFFECTS:
            if not p.get("effect"):
                out.append(f"{where}: no effect ({', '.join(EFFECTS)})")
            elif p["effect"] not in EFFECTS:
                out.append(f"{where}: effect {p['effect']!r} is not of v1 ({', '.join(EFFECTS)}): shown as other")
    for nid, data in g.nodes(data=True):
        if data.get("type") != ASSUMPTION:
            continue
        props = data.get("props") or {}
        if props.get("class") and props["class"] not in CLASSES:
            out.append(f"node {nid}: class {props['class']!r} is not of v1 ({', '.join(CLASSES)}): shown as other")
        if props.get("kind") and shown("kind", props["kind"]) == OTHER:
            out.append(f"node {nid}: kind {props['kind']!r} is not of v1: shown as other")
        said = check_problem(props["check"]) if props.get("check") else ""
        if said:
            out.append(f"node {nid}: {said}")
        if check_version(props.get("check")) not in (None, CHECK_V):
            out.append(f"node {nid}: check of v{check_version(props['check'])}, written by a later engine: read "
                       "unknown")
    return out
