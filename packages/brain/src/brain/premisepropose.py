"""The premises the prose already names, proposed as edges: ``brain decision premise list --propose`` (the backfill of
the past decisions; spec decision premises, PREM-3 and section 10).

Before the decisions layer v2, a decision's premises were prose: an ADR's « Revisit if », an item's
``priority_reason``, its ``decided_*`` props, a milestone's ``trigger``. This module reads that prose at zero token
and proposes the premise edges it names by id; it writes nothing. A session reviews each proposal against its text and
records the ones that hold with the line given (``brain decision premise add``): the ADR's text is never edited.

Two sources:

- **revisit**: the « Revisit if » of each ADR in force (the reader of ``brain adr revisit``, brain.revisit) gives one
  ``revisit_when`` per node it names by id (an item, a milestone, a DDR, a spec...), per wave it names (``wave s9``,
  ``(s9)``, the release it shipped as) and per dotted config key that has a Setting node
  (``cfg:<project>:config:<key>``). The ``when`` follows the target: ``wave-closed`` for a wave, ``changed`` for a
  Setting, ``done`` for a node whose status closes as the evaluator reads ``done`` (WorkItem, Milestone, DDR,
  Feature), else ``judgement`` (a spec, an ADR, a rule, a lesson: none of their statuses says « done »);
- **props**: a node's reason props, ``priority_reason``, ``decided_*`` and a milestone's ``trigger``, give one
  ``rests_on`` per node they name by id: the choice the prop explains rests on it.

The ``kind`` follows the target's type: ``item`` (WorkItem, Milestone, Spec, Feature), ``decision`` (ADR, DDR),
``doctrine`` (Rule, Lesson), ``config`` (Setting).

Each proposal says what writing it would do now (``state``): ``open`` (a ``revisit_when`` not met yet: the evaluator
files it once its target closes), ``met`` (met already: the next ``brain sync`` would file it at once as a revisit
DDR; ``brain adr revisit`` already lists it), ``known`` (the target closed on or before the ADR's day: the ADR was
written knowing it, the trigger can never mean anything), ``judgement`` (never evaluated), or ``-`` for a
``rests_on`` to a node (the evaluator reads only an Assumption's or a Setting's). It says whether its source is
**live**: an ADR that still decides a node not closed (a ``decided_by`` edge from a node whose status is not done,
reached, have, retired, answered, integrated, archived, dropped or superseded), a node not closed itself. Left out and
counted, each once: a premise already recorded (``recorded``), a reason prop's target the node is already
``decided_by`` (``decided``), an ADR of the log the store has no node for yet (``no_node``: ``brain sync`` writes
it); the node itself. These three count every source, ``--live`` or not.

The ``--json`` keys are a public contract (``v`` 1, keys only added): ``v, node, proposals, counts``; each proposal
``from, to, type, props, source, said, state, live, day, end, linked, command``; ``end`` the target's ``id, type,
status, title``; ``linked`` the other edge types already between the two nodes; ``counts`` ``proposals,
revisit_when, rests_on, live, open, met, known, judgement, recorded, decided, no_node`` and ``by_source``.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from . import graph, premises, revisit, settingnodes, targets, waves

V = 1
REASONS = ("priority_reason",)          # the reason props read whole; plus decided_* and a milestone's trigger
CLOSING = ("WorkItem", "Milestone", "DDR", "Feature")   # types whose status closes (the evaluator's done): when done
KIND_OF = {"WorkItem": "item", "Milestone": "item", "Spec": "item", "Feature": "item", "ADR": "decision",
           "DDR": "decision", "Rule": "doctrine", "Lesson": "doctrine", "Setting": "config"}
CLOSED = ("done", "reached", "have", "retired", "answered", "integrated", "archived", "dropped", "superseded")
STATES = ("open", "met", "known", "judgement", "-")
SAID_MAX = 240


def _reason_props(node: dict) -> list[tuple[str, str]]:
    """(prop, text) of the reason props of ``node`` this module reads."""
    out = []
    for k, v in sorted(targets._props(node).items()):
        if not isinstance(v, str):
            continue
        if k in REASONS or k.startswith("decided_") or (k == "trigger" and node.get("type") == "Milestone"):
            out.append((k, v))
    return out


def said(text: str, ref: str) -> str:
    """The clause of ``text`` that names ``ref`` (split on « ; »), whitespace folded, cut at :data:`SAID_MAX`."""
    parts = [p for p in re.split(r";\s+", text) if ref in p] or [text]
    s = " ".join(parts[0].split())
    return s if len(s) <= SAID_MAX else s[:SAID_MAX - 1].rstrip() + "…"


def _when(nid: str, node: dict) -> str:
    if waves.kind(node) == waves.WAVE:
        return "wave-closed"
    t = node.get("type")
    if t == "Setting":
        return "changed"
    return "done" if t in CLOSING else "judgement"


def _named(text: str, own: str, ctx: revisit.Context, project: str) -> list[tuple[str, str]]:
    """(node id, how the text names it) for each node a « Revisit if » names: an id, a wave, a release, a config
    key with a Setting node; in the order of the text, each once."""
    found: list[tuple[int, str, str]] = []
    for m in targets._ID_RE.finditer(text):
        nid = m.group(1).rstrip(".")
        if nid != own and nid in ctx.nodes:
            found.append((m.start(), nid, nid))
    for m in revisit._WAVE_RE.finditer(text):
        wid = f"wave-{(m.group(1) or m.group(2)).lower()}"
        if waves.kind(ctx.nodes.get(wid) or {}) == waves.WAVE:
            found.append((m.start(), wid, m.group(0).strip()))
    if ctx.plan is not None:
        for m in revisit._VERSION_RE.finditer(text):
            wid = ctx.plan.resolve(m.group(1))
            if wid:
                found.append((m.start(), wid, m.group(1)))
    for m in revisit._KEY_RE.finditer(text):
        key = m.group(1)
        if key in ctx.nodes:
            continue
        sid = settingnodes.node_id(project, "config", key.split("."))
        if sid in ctx.nodes:
            found.append((m.start(), sid, key))
    seen, out = set(), []
    for _, nid, how in sorted(found, key=lambda x: x[0]):
        if nid not in seen:
            seen.add(nid)
            out.append((nid, how))
    return out


def _state(when: str, to: str, day: str, ctx: revisit.Context) -> str:
    """What a ``revisit_when`` edge would be now: open, met, known (closed on or before ``day``) or judgement."""
    if when == "judgement":
        return "judgement"
    if when == "changed":
        sid = settingnodes.parse_id(to)
        if not ctx.root or not sid or sid[1] != "config":   # the evaluator reads changed for config.json only
            return "open"
        return "met" if ctx.config().changed(".".join(sid[2]), day) else "open"
    status = str((ctx.nodes.get(to) or {}).get("status") or "")
    met = status == "reached" if when == "wave-closed" else status in revisit.STATES
    if not met:
        return "open"
    closed = ctx.closed_day(to)
    return "known" if closed and day and closed <= day else "met"


def _command(src: str, etype: str, to: str, props: dict, project: str) -> str:
    flag = "--revisit-when" if etype == premises.REVISIT else "--rests-on"
    parts = ["brain", "decision", "premise", "add", src, flag, to]
    for k in ("when", "kind"):
        if props.get(k):
            parts += [f"--{k}", props[k]]
    if project:
        parts += ["--project", project]
    return " ".join(parts)


def _end(ctx: revisit.Context, nid: str) -> dict:
    n = ctx.nodes.get(nid) or {}
    return {"id": nid, "type": str(n.get("type") or ""), "status": str(n.get("status") or ""),
            "title": str(n.get("title") or "")}


def propose(store: Path, logs: list[Path], root: Path | None = None, project: str = "brain", node: str = "",
            today: str = "", flag_project: str = "") -> dict:
    """The premise edges the prose names and the store does not hold yet (nothing written); ``node``: only the
    proposals from or to it; ``project``: the Setting nodes' project; ``flag_project``: the ``--project`` each
    command carries ('' none)."""
    today = today or date.today().isoformat()
    premises.ready(store)
    ctx, gone = revisit.context(store, root, today)
    if node and node not in ctx.nodes:
        raise premises.PremiseError(f"{node}: unknown node")
    edges = targets._edges(store)
    recorded = {(e["from"], e["to"], e["type"]) for e in premises.edges(store)}
    between: dict[tuple[str, str], set[str]] = {}
    deciders: dict[str, list[str]] = {}
    for e in edges:
        a, b, t = str(e.get("from")), str(e.get("to")), str(e.get("type"))
        if t in graph.PREMISE_EDGES:
            continue
        between.setdefault((a, b), set()).add(t)
        between.setdefault((b, a), set()).add(t)
        if t == "decided_by":
            deciders.setdefault(b, []).append(a)
    open_node = {nid for nid, n in ctx.nodes.items() if str(n.get("status") or "") not in CLOSED}
    skipped: dict[str, set] = {"recorded": set(), "decided": set(), "no_node": set()}
    out: list[dict] = []

    def offer(src: str, etype: str, to: str, props: dict, source: str, text: str, how: str, state: str,
              live: bool, day: str) -> None:
        if node and node not in (src, to):
            return
        if (src, to, etype) in recorded:
            skipped["recorded"].add((src, to, etype))
            return
        out.append({"from": src, "to": to, "type": etype, "props": props, "source": source,
                    "said": said(text, how), "state": state, "live": live, "day": day,
                    "end": _end(ctx, to), "linked": sorted(between.get((src, to), ())),
                    "command": _command(src, etype, to, props, flag_project)})

    _, entries = revisit._entries(logs, root)
    for _rel, a, text in revisit._revisits([(f, a) for f, a in entries if a["id"] not in gone]):
        src = a["id"]
        if src not in ctx.nodes:   # a log's ADR the store has no node for yet (brain sync): no edge can start there
            if not node:
                skipped["no_node"].add(src)
            continue
        live = any(d in open_node for d in deciders.get(src, ()))
        for to, how in _named(text, src, ctx, project):
            n = ctx.nodes[to]
            when = _when(to, n)
            props = {"kind": KIND_OF.get(str(n.get("type")), "item" if when == "wave-closed" else ""), "when": when}
            props = {k: v for k, v in props.items() if v}
            offer(src, premises.REVISIT, to, props, "revisit", text, how, _state(when, to, a["day"], ctx), live,
                  a["day"])
    for src, n in sorted(ctx.nodes.items()):
        if src in gone or n.get("type") in ("ADR", premises.ASSUMPTION):
            continue
        for prop, text in _reason_props(n):
            for m in targets._ID_RE.finditer(text):
                to = m.group(1).rstrip(".")
                if to == src or to not in ctx.nodes or ctx.nodes[to].get("type") == premises.ASSUMPTION:
                    continue
                if prop.startswith("decided_") and "decided_by" in between.get((src, to), ()):
                    if not node or node in (src, to):
                        skipped["decided"].add((src, to))
                    continue
                kind = KIND_OF.get(str(ctx.nodes[to].get("type")), "")
                source = "decided_*" if prop.startswith("decided_") else prop
                offer(src, premises.REST, to, {"kind": kind} if kind else {}, source, text, to, "-",
                      src in open_node, str(targets._props(n).get("created") or ""))
    out = _dedup(out)
    out.sort(key=lambda p: (not p["live"], p["source"] != "revisit", p["from"], p["type"], p["to"]))
    return {"v": V, "node": node, "proposals": out, "counts": _counts(out, {k: len(v) for k, v in skipped.items()})}


def _dedup(rows: list[dict]) -> list[dict]:
    """One proposal per (from, type, to): two props of a node naming one target give one, from the first."""
    seen, out = set(), []
    for p in rows:
        k = (p["from"], p["type"], p["to"])
        if k not in seen:
            seen.add(k)
            out.append(p)
    return out


def _counts(rows: list[dict], skipped: dict) -> dict:
    c = {"proposals": len(rows),
         premises.REVISIT: sum(1 for p in rows if p["type"] == premises.REVISIT),
         premises.REST: sum(1 for p in rows if p["type"] == premises.REST),
         "live": sum(1 for p in rows if p["live"])}
    c |= {s: sum(1 for p in rows if p["state"] == s) for s in STATES if s != "-"}
    c |= skipped
    by: dict[str, int] = {}
    for p in rows:
        by[p["source"]] = by.get(p["source"], 0) + 1
    c["by_source"] = dict(sorted(by.items()))
    return c


def summary(doc: dict) -> str:
    c = doc["counts"]
    src = ", ".join(f"{k} {n}" for k, n in c["by_source"].items()) or "none"
    return (f"{c['proposals']} premise(s) proposed ({c[premises.REVISIT]} revisit_when, {c[premises.REST]} rests_on; "
            f"{c['live']} from a live source; by source: {src}); revisit_when states: open {c['open']}, met "
            f"{c['met']}, known {c['known']}, judgement {c['judgement']}; left out: {c['recorded']} recorded, "
            f"{c['decided']} decided_by already" + (f", {c['no_node']} ADR(s) with no node yet (brain sync)"
                                                     if c.get("no_node") else ""))


def render(doc: dict) -> list[str]:
    lines = [summary(doc)]
    for p in doc["proposals"]:
        props = ", ".join(f"{k} {v}" for k, v in p["props"].items())
        flags = [p["source"], p["state"]] + (["live"] if p["live"] else []) \
            + ([f"linked {'/'.join(p['linked'])}"] if p["linked"] else [])
        lines.append(f"- {p['from']} {p['type']} -> {p['to']} [{p['end']['type'] or '?'} {p['end']['status']}]"
                     f" ({props}) [{'; '.join(flags)}]")
        lines.append(f"    « {p['said']} »")
    lines.append("a proposal: review each against its text, then record it with its line (--json: command); "
                 "nothing is written here")
    return lines
