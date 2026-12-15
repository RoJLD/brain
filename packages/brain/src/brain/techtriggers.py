"""Measured limits and machine-checkable triggers of the technology layer (wi-brain-tech-triggers; TG-2; spec
decision premises §3.2: one evaluator; packages/brain/docs/tech.md).

    brain tech measure [TECH|LIMIT] [--json] [--write] [--today D]
    brain tech triggers [TECH] [--json] [--write] [--offline] [--today D]

**A limit's value** (:func:`measure`): a Limit is an Assumption a Technology reaches by ``limited_by``. When its
``measured_by`` names a measure of the premises' evaluator (``probe:<name>``, ``ledger:cost.<N>d``,
``ledger:sessions.<N>d``, ``node:<id>/<prop>``: a bench's result, brain.premiseeval.MEASURES), the value is read
there, never typed. ``--write`` records it on the Limit: ``props.value``, ``props.measured`` (the day) and
``props.measure_evidence``; a value read again on the day it was recorded writes nothing. A ``measured_by`` that names
no such measure (free text) is listed, never written. ``measure node:<limit>/value`` reads the value it writes, and so
do ``above:N``/``below:N`` on a limit without a measure check (a checkable limit's is measured now, brain.premiseeval).

**An alternative's trigger** (:func:`rows`): the ``trigger`` of an ``alternative_to`` edge (what would reopen the
choice in force). Written as a v1 check (``v1:measure ledger:cost.30d > 200``, ``v1:node asm-x in broken``), it is
read by the premises' evaluator (brain.premiseeval.evaluate, the one evaluator): **met when the check holds** (the
trigger names the condition that reopens the choice). Its rows join the evaluator's triggers (type
``alternative_to``), so ``brain sync`` files a met one and the alerts pass shows one not filed yet. A met trigger
becomes a revisit question in the decision queue (:func:`file`: three options, the review first), never a switch:
the ring, the edges and the ADRs stay as they are. Each is filed once, by the key of its edge and trigger (a new
trigger is a new key).

**A trigger without a metric** (free text, or none; :func:`reviews`) is a dated review line in the weekly digest's
premises section, every week, until the edge's ``review_by`` (YYYY-MM-DD) is later than the week's end.

Either end retired, superseded, dropped, archived, done or reached: neither evaluated nor listed.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import graph, premiseeval, premises

V = 1
TYPE = "alternative_to"
_DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


class MeasureError(ValueError):
    """A reference that does not name a technology or a limit: nothing is read."""


def _props(n: dict) -> dict:
    p = n.get("props")
    return p if isinstance(p, dict) else {}


def _edges(store: Path, etype: str) -> list[dict]:
    files = [store / "edges.yaml", *sorted((store / "edges").glob("*.yaml"))]
    return [e for f in files for e in graph.load_yaml_list(f)
            if isinstance(e, dict) and e.get("type") == etype and e.get("from") and e.get("to")]


def _active(nodes: dict, *ids: str) -> bool:
    return all(str((nodes.get(i) or {}).get("status") or "") not in premiseeval.INACTIVE for i in ids)


def is_check(trigger: str) -> bool:
    """The trigger is written as a check (``v<N>:...``): the evaluator reads it; else it is a person's review."""
    return premises.rp().check_version(str(trigger or "").strip()) is not None


def trigger_problem(trigger: str) -> str:
    """Why a trigger written as a check cannot be written by this engine ('' when it can, or when it is text)."""
    t = str(trigger or "").strip()
    if not is_check(t):
        return ""
    v = premises.rp()
    if v.check_version(t) != v.CHECK_V:
        return "this engine writes v1 checks"
    return v.check_problem(t) or ""


# --- brain tech measure --------------------------------------------------------------------------------------------

def _only(store: Path, nodes: dict, ref: str) -> str:
    if not ref:
        return ""
    from . import techgraph
    try:
        return techgraph.resolve(store, ref, nodes, node_type="")
    except techgraph.TechError as exc:
        raise MeasureError(str(exc)) from exc


def measure(store: Path, root: Path, project: str, today: str = "", only: str = "") -> dict:
    """Each limit's value now from its ``measured_by`` (nothing written): {v, today, store, limits, counts}; each
    limit ``id, tech, metric, threshold, measured_by, state (measured, unknown, by hand), value, evidence, was,
    was_day, write``."""
    ctx = premiseeval.context(store, root, project, today)
    nid = _only(store, ctx.nodes, only)
    rows = [_limit_row(str(e["from"]), str(e["to"]), ctx)
            for e in sorted(_edges(store, "limited_by"), key=lambda e: (str(e["to"]), str(e["from"])))
            if (ctx.nodes.get(str(e["to"])) or {}).get("type") == premises.ASSUMPTION
            and (not nid or nid in (str(e["from"]), str(e["to"])))]
    counts = {"limits": len(rows), "measured": sum(1 for r in rows if r["state"] == "measured"),
              "by_hand": sum(1 for r in rows if r["state"] == "by hand"),
              "to_write": sum(1 for r in rows if r["write"])}
    return {"v": V, "today": ctx.today, "store": str(store), "limits": rows, "counts": counts}


def _read(by: str, ctx: premiseeval.Ctx) -> tuple[object, str, str]:
    """``measured_by`` read: (value, state, evidence); a text that names no measure is ``by hand``."""
    source, _, what = by.partition(":")
    if source not in premiseeval.MEASURES or not what:
        said = (f"measured_by {by!r}: not a measure this engine reads (probe:NAME, ledger:cost.Nd, "
                "ledger:sessions.Nd, node:ID/PROP)") if by else "no measured_by"
        return None, "by hand", said
    value, said = premiseeval.measure(by, ctx)
    return value, "unknown" if value is None else "measured", said


def _limit_row(tech: str, lid: str, ctx: premiseeval.Ctx) -> dict:
    p = _props(ctx.nodes.get(lid) or {})
    by = " ".join(str(p.get("measured_by") or "").split())
    value, state, said = _read(by, ctx)
    was, was_day = p.get("value"), str(p.get("measured") or "")
    write = value is not None and (was_day != ctx.today or premiseeval._number(was) != value)
    return {"id": lid, "tech": tech, "metric": str(p.get("metric") or ""), "threshold": str(p.get("threshold") or ""),
            "measured_by": by, "state": state, "value": value, "evidence": said, "was": was, "was_day": was_day,
            "write": write}


def _value(v: float):
    return int(v) if float(v).is_integer() else v


def write_measures(store: Path, doc: dict) -> list[str]:
    """Record each value read (``write``): props.value, props.measured, props.measure_evidence. The ids written."""
    out = []
    for r in doc["limits"]:
        if not r["write"]:
            continue

        def change(node: dict, r=r) -> None:
            node.setdefault("props", {}).update({"value": _value(r["value"]), "measured": doc["today"],
                                                 "measure_evidence": r["evidence"]})
        out.append(graph._edit(store, r["id"], change)["id"])
        r["write"] = False
    doc["counts"]["to_write"] = 0
    return out


# --- brain tech triggers -------------------------------------------------------------------------------------------

def _trigger_edges(store: Path) -> list[dict]:
    return [e for e in _edges(store, TYPE) if isinstance(e.get("props") or {}, dict)]


def rows(ctx: premiseeval.Ctx, filed: dict[str, str], only: str = "") -> list[dict]:
    """The alternatives' triggers written as a check, evaluated: rows of the evaluator's triggers (its keys; type
    ``alternative_to``, ``when`` the trigger, ``then`` the alternative)."""
    out = []
    for e in _trigger_edges(ctx.store):
        trig = " ".join(str((e.get("props") or {}).get("trigger") or "").split())
        alt, tech = str(e["from"]), str(e["to"])
        if not is_check(trig) or (only and only not in (alt, tech)) or not _active(ctx.nodes, alt, tech):
            continue
        r = premiseeval.evaluate(trig, ctx)
        k = premiseeval.key({"type": TYPE, "from": alt, "to": tech, "props": {"when": trig}})
        out.append({"key": k, "from": alt, "to": tech, "type": TYPE, "when": trig, "holds": "", "then": alt,
                    "state": {"holds": "met", "broken": "not met"}.get(r.state, r.state), "evidence": r.evidence,
                    "filed": filed.get(k, "")})
    return out


def reviews(store: Path, until: str, only: str = "") -> list[dict]:
    """The alternatives' triggers without a metric, due for a person's review by ``until``: {from, to, trigger,
    review_by, due}; every one, ``due`` False when its edge's review_by is later."""
    nodes = {nid: n for nid, (_, n) in graph.node_index(store).items()}
    out = []
    for e in _trigger_edges(store):
        p = e.get("props") or {}
        trig = " ".join(str(p.get("trigger") or "").split())
        alt, tech = str(e["from"]), str(e["to"])
        if is_check(trig) or (only and only not in (alt, tech)) or not _active(nodes, alt, tech):
            continue
        rb = str(p.get("review_by") or "")[:10]
        rb = rb if _DAY_RE.fullmatch(rb) else ""
        out.append({"from": alt, "to": tech, "trigger": trig, "review_by": rb, "due": not rb or rb <= until})
    return sorted(out, key=lambda r: (r["to"], r["from"]))


def triggers(store: Path, root: Path, project: str, today: str = "", *, offline: bool = False, runner=None,
             only: str = "") -> dict:
    """``brain tech triggers``' document (nothing written): {v, today, store, triggers, reviews, counts}."""
    ctx = premiseeval.context(store, root, project, today, offline, runner)
    nid = _only(store, ctx.nodes, only)
    t = rows(ctx, premiseeval.filed_keys(root), nid)
    doc = {"v": V, "today": ctx.today, "store": str(store), "triggers": t, "reviews": reviews(store, ctx.today, nid)}
    doc["counts"] = _counts(doc)
    return doc


def _counts(doc: dict) -> dict:
    t = doc["triggers"]
    return {"triggers": len(t), "met": sum(1 for x in t if x["state"] == "met"),
            "to_file": sum(1 for x in t if x["state"] == "met" and not x["filed"]),
            "reviews": len(doc["reviews"]), "due": sum(1 for r in doc["reviews"] if r["due"])}


def write_triggers(store: Path, root: Path, project: str, doc: dict) -> list[str]:
    """File each met trigger not filed yet as a revisit DDR; the DDR ids."""
    out = []
    for t in doc["triggers"]:
        if t["state"] == "met" and not t["filed"]:
            t["filed"] = premiseeval.file(root, t, project, doc["today"], store=store)
            out.append(t["filed"])
    doc["counts"] = _counts(doc)
    return out


def say(t: dict) -> str:
    """After the alternative's id (the evaluator's lines start with the trigger's source)."""
    return f"(an alternative to {t['to']}) is reopened by {t['when']}"


def file(root: Path, t: dict, project: str, today: str, at: str = "", store: Path | None = None) -> str:
    """A met trigger as a revisit question: review the choice in force first, trial the alternative, or keep it;
    linked to the ADRs that decided the choice. Never a change of the ring or of an edge."""
    from . import actions, decisions
    tech, alt = t["to"], t["from"]
    adrs = sorted({str(e["to"]) for e in _edges(store, "decided_by") if e["from"] == tech}) if store else []
    title = f"Revisit {tech}: {alt}'s trigger is met"
    if len(title) > premiseeval.TITLE_MAX:
        title = title[:premiseeval.TITLE_MAX - 1].rstrip() + "…"
    options = [f"Review {tech}:: a session reads its ADRs, its limits and {alt}'s bench again and records what it "
               "decides: a new ADR, or a line that it stands",
               f"Trial {alt}:: {alt} moves to the trial ring and its bench runs; {tech} stays in force until an ADR "
               "decides otherwise",
               f"Keep {tech}:: nothing changes; this trigger is not filed again (a new trigger is)"]
    ddr, _ = decisions.ask(
        root, title=title, at=at or f"{today}T00:00:00Z", slug=f"revisit-{t['key']}-{actions.slug(tech, 30)}",
        question=f"{alt} is an alternative to {tech}, reopened when {t['when']}, and that is now so: {t['evidence']}. "
                 f"Look at the choice of {tech} again?",
        context=f"Filed by the premise evaluator (brain tech triggers, brain sync) on {today}: alternative_to {alt} "
                f"-> {tech}, key {t['key']}. Nothing switched by itself (TG-2).",
        options=options, why="what would reopen the choice is met: the queue is where a choice waits on its owner, "
                             "and nothing switches by itself (TG-2)",
        adrs=adrs or None, project=project)
    return ddr["id"]


# --- text ----------------------------------------------------------------------------------------------------------

def render_measure(doc: dict, wrote: list[str] | None = None) -> list[str]:
    c = doc["counts"]
    out = [f"limits on {doc['today']}: {c['limits']}, {c['measured']} measured, {c['by_hand']} by hand, "
           f"{c['to_write']} to write"]
    for r in doc["limits"]:
        value = "-" if r["value"] is None else _value(r["value"])
        was = f" (was {r['was']} on {r['was_day']})" if r["was_day"] else ""
        out.append(f"  {r['id']}  [{r['state']}]  {r['tech']}: {r['metric'] or '-'} = {value}"
                   + (f", threshold {r['threshold']}" if r["threshold"] else "") + f"{was}: {r['evidence']}")
    if wrote is not None:
        out.append(f"written: {len(wrote)} limit value(s)" + (f": {', '.join(wrote)}" if wrote else ""))
    elif c["to_write"]:
        out.append("a plan: --write records each value with its day")
    return out


def render_triggers(doc: dict, wrote: list[str] | None = None) -> list[str]:
    c = doc["counts"]
    out = [f"triggers on {doc['today']}: {c['triggers']} with a check, {c['met']} met, {c['to_file']} to file; "
           f"{c['reviews']} without a metric, {c['due']} due for review"]
    for t in doc["triggers"]:
        filed = f"  (filed {t['filed']})" if t["filed"] else ""
        out.append(f"  {t['state']:<9} {t['from']} -> {t['to']}  {t['when']}: {t['evidence']}{filed}")
    for r in doc["reviews"]:
        when = f"review by {r['review_by']}" if r["review_by"] else "no review_by"
        out.append(f"  review    {r['from']} -> {r['to']}  {r['trigger'] or '(no trigger written)'}  ({when}"
                   + (", due" if r["due"] else "") + ")")
    if wrote is not None:
        out.append(f"written: {len(wrote)} revisit DDR(s)" + (f": {', '.join(wrote)}" if wrote else ""))
    elif c["to_file"]:
        out.append("a plan: --write files the met triggers as revisit DDRs (brain sync does it)")
    return out
