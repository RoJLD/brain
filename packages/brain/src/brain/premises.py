"""Decision premises, written and read (wi-brain-decision-premises; spec decision premises, PREM-1, PREM-5, PREM-7).

Any decision-bearing node (an ADR, a DDR, a spec, a rule, a hook, an item's placement, a milestone, a feature, a
lesson...) may carry premises, as edges of the decisions layer v2 (the vocabulary and the loader's rule are
``research_graph.premises``'s):

    brain decision premise add NODE --rests-on ID [--kind K] [--holds V] [--since D]
    brain decision premise add NODE --revisit-when ID --when W [--kind K] [--then T]
    brain decision premise add ADR --affects ID --effect E [--via V]
    brain decision premise add NODE --assume STATEMENT [--slug S] [--class C] [--check v1:...] [--kind K] ...
    brain decision premise list [NODE] [--json]
    brain decision premise rm NODE ID [--type T]
    brain decision premises NODE [--json]
    brain adr new ... --rests-on ID[=HOLDS]... --revisit-when ID=WHEN...

The edges go to the store's ``edges/decisions.yaml`` (:data:`FILE`), the Assumption nodes to
``nodes/assumptions.yaml`` (:data:`NODES_FILE`), written by these commands only. The ADR's text is never edited:
premises are graph data. **Writing is strict**: an unknown kind, when, effect or class, a checkable Assumption without
a check, a check this engine cannot read, are refused before anything is written. **Reading is tolerant**: what a
later engine wrote is kept and shown as ``other`` (:func:`entry`).

A store whose schema does not declare the v2 types (a store made before 0.8.0) reads as one with no premise; a write
is refused with the way: ``research_graph --store S layers upgrade decisions`` (a plan, then ``--write``).

The ``--json`` keys are a public contract (``v`` 1, keys only added): ``brain decision premises`` prints ``v, node,
rests_on, revisit_when, affects, rested_on_by, revisited_by, affected_by``; ``brain decision premise list`` prints
``v, node, premises, counts``. Each premise: ``from, to, type, props, shown, end``, and ``assumption`` (``id,
statement, class, kind, status, check, evaluated, review_by``) when its other end is an Assumption; ``shown`` holds
``kind``, ``when`` and ``effect`` as this engine reads them (``other`` for a value it does not know); ``end`` the other
end's ``id, type, status, title`` (empty strings for another store's node).
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from . import graph

V = 1
FILE = "edges/decisions.yaml"
NODES_FILE = "nodes/assumptions.yaml"
REST, REVISIT, AFFECTS = graph.PREMISE_EDGES
BACK = {REST: "rested_on_by", REVISIT: "revisited_by", AFFECTS: "affected_by"}
ASSUMPTION = "Assumption"
PENDING_ADR = "adr-pending"   # brain adr new checks its premises before the log gives the new ADR its id
UPGRADE = "research_graph --store {store} layers upgrade decisions (a plan, then --write)"
_DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


class PremiseError(Exception):
    """A premise that cannot be written or removed: nothing is written."""


def rp():
    """The engine's vocabulary (research_graph.premises), imported when a premise is read or written."""
    from research_graph import premises
    return premises


def supported(store: Path) -> bool:
    """The store's schema declares the decisions layer v2's edge types."""
    return set(graph.PREMISE_EDGES) <= set(graph.load_schema(store).get("edge_types") or [])


def ready(store: Path, assumption: bool = False) -> None:
    if not (store / "schema.yaml").is_file():
        raise PremiseError(f"{store}: no graph store here (no schema.yaml): brain init, or --store")
    schema = graph.load_schema(store)
    lacks = [t for t in graph.PREMISE_EDGES if t not in (schema.get("edge_types") or [])]
    if assumption and ASSUMPTION not in (schema.get("node_types") or []):
        lacks.append(ASSUMPTION)
    if lacks:
        raise PremiseError(f"{', '.join(lacks)}: not in {store / 'schema.yaml'} (the decisions layer v2): "
                           + UPGRADE.format(store=store))


# --- reading -------------------------------------------------------------------------------------------------------

def edges(store: Path) -> list[dict]:
    """Every premise edge of the store, in file order, each with its ``file`` (relative to the store)."""
    files = [store / "edges.yaml", *sorted((store / "edges").glob("*.yaml"))]
    return [{**e, "file": f.relative_to(store).as_posix()} for f in files for e in graph.load_yaml_list(f)
            if isinstance(e, dict) and e.get("type") in graph.PREMISE_EDGES and e.get("from") and e.get("to")]


def _end(nodes: dict, nid: str) -> dict:
    n = nodes.get(nid) or {}
    return {"id": nid, "type": str(n.get("type") or ""), "status": str(n.get("status") or ""),
            "title": str(n.get("title") or "")}


def assumption(node: dict) -> dict:
    props = node.get("props") or {}
    return {"id": node.get("id"), "statement": str(props.get("statement") or ""),
            "class": rp().shown("class", props.get("class")), "kind": rp().shown("kind", props.get("kind")),
            "status": rp().assumption_status(node), "check": str(props.get("check") or ""),
            "evaluated": str(props.get("evaluated") or ""), "review_by": str(props.get("review_by") or "")}


def entry(e: dict, nodes: dict, other: str) -> dict:
    """One premise as the readers show it; ``other``: the end that is not the node asked about."""
    props = dict(e.get("props") or {})
    out = {"from": e["from"], "to": e["to"], "type": e["type"], "props": props,
           "shown": {k: rp().shown(k, props.get(k)) for k in ("kind", "when", "effect") if props.get(k)},
           "end": _end(nodes, other)}
    if (nodes.get(other) or {}).get("type") == ASSUMPTION:
        out["assumption"] = assumption(nodes[other])
    return out


def _nodes(store: Path) -> dict:
    return {nid: n for nid, (_, n) in graph.node_index(store).items()}


def of(store: Path, nid: str) -> dict:
    """What bears on ``nid`` as premises (the ``brain decision premises`` document)."""
    nodes = _nodes(store)
    if nid not in nodes:
        raise PremiseError(f"{nid}: unknown node")
    out = {"v": V, "node": _end(nodes, nid), REST: [], REVISIT: [], AFFECTS: [], "rested_on_by": [],
           "revisited_by": [], "affected_by": []}
    if nodes[nid].get("type") == ASSUMPTION:
        out["node"]["assumption"] = assumption(nodes[nid])
    for e in edges(store):
        if e["from"] == nid:
            out[e["type"]].append(entry(e, nodes, e["to"]))
        if e["to"] == nid:
            out[BACK[e["type"]]].append(entry(e, nodes, e["from"]))
    return out


def listing(store: Path, nid: str = "") -> dict:
    nodes = _nodes(store)
    if nid and nid not in nodes:
        raise PremiseError(f"{nid}: unknown node")
    found = [entry(e, nodes, e["to"]) for e in edges(store) if not nid or nid in (e["from"], e["to"])]
    counts = {t: sum(1 for e in found if e["type"] == t) for t in graph.PREMISE_EDGES}
    counts["assumptions"] = sum(1 for n in nodes.values() if n.get("type") == ASSUMPTION)
    return {"v": V, "node": nid, "premises": found, "counts": counts}


def _line(e: dict, here: str) -> str:
    """One premise in a line: its type, the other end, its props as shown."""
    p, shown = e["props"], e["shown"]
    bits = [f"{k} {shown.get(k, p[k])}" for k in ("kind", "when", "effect") if p.get(k)]
    bits += [f"{k} {p[k]!r}" for k in ("holds", "then", "via") if p.get(k)]
    bits += [f"since {p['since']}"] if p.get("since") else []
    end = e["end"]
    said = f"{end['id']} [{end['type'] or 'another store'}{' ' + end['status'] if end['status'] else ''}]"
    a = e.get("assumption")
    if a:
        said += f" {a['statement']!r} ({a['class']}, {a['status']}{', ' + a['check'] if a['check'] else ''})"
    elif end["title"]:
        said += f" {end['title'][:70]}"
    arrow = f"{e['type']} ->" if e["from"] == here else f"<- {e['type']}"
    return f"  {arrow:<16} {said}" + (f"  ({', '.join(bits)})" if bits else "")


def render(doc: dict) -> list[str]:
    n = doc["node"]
    out = [f"{n['id']}  [{n['type']} {n['status']}]  {n['title']}"]
    if n.get("assumption"):
        a = n["assumption"]
        out.append(f"  assumption: {a['statement']!r} ({a['class']}, {a['status']}"
                   f"{', check ' + a['check'] if a['check'] else ''}"
                   f"{', review by ' + a['review_by'] if a['review_by'] else ''})")
    heads = ((REST, "rests on"), (REVISIT, "revisit when"), (AFFECTS, "affects"), ("rested_on_by", "rested on by"),
             ("revisited_by", "revisited when it changes, by"), ("affected_by", "affected by"))
    for key, head in heads:
        if doc[key]:
            out.append(f"{head}:")
            out += [_line(e, n["id"]) for e in doc[key]]
    if len(out) == 1 + bool(n.get("assumption")):
        out.append("no premise: brain decision premise add " + n["id"] + " --rests-on ID | --revisit-when ID --when W"
                   " | --assume STATEMENT")
    return out


def render_list(doc: dict) -> list[str]:
    c = doc["counts"]
    out = [f"{len(doc['premises'])} premise(s){' of ' + doc['node'] if doc['node'] else ''}: {c[REST]} rests_on, "
           f"{c[REVISIT]} revisit_when, {c[AFFECTS]} affects; {c['assumptions']} Assumption node(s) in the store"]
    return out + [f"{e['from']}{_line(e, e['from'])[1:]}" for e in doc["premises"]]


# --- writing (strict) ----------------------------------------------------------------------------------------------

def _strict_props(etype: str, props: dict) -> dict:
    """The props of a new premise, refused when this engine would not read them: an unknown kind, when or effect, a
    day that is not YYYY-MM-DD; a revisit_when needs its when, an affects its effect."""
    v = rp()
    props = {k: str(val) for k, val in props.items() if val not in (None, "")}
    if "kind" in props and props["kind"] not in v.KINDS:
        raise PremiseError(f"--kind {props['kind']!r}: one of {', '.join(v.KINDS)}")
    if etype == REVISIT and not v.when_known(props.get("when", "")):
        raise PremiseError(f"--when {props.get('when', '')!r}: one of {', '.join(v.WHENS)} (N a number, DATE "
                           "YYYY-MM-DD)")
    if etype == AFFECTS and props.get("effect") not in v.EFFECTS:
        raise PremiseError(f"--effect {props.get('effect', '')!r}: one of {', '.join(v.EFFECTS)}")
    if "since" in props and not _DAY_RE.fullmatch(props["since"]):
        raise PremiseError(f"--since {props['since']!r}: YYYY-MM-DD")
    allowed = {REST: ("kind", "holds", "since"), REVISIT: ("kind", "when", "then"), AFFECTS: ("effect", "via")}[etype]
    stray = sorted(set(props) - set(allowed))
    if stray:
        raise PremiseError(f"{etype} takes {', '.join(allowed)}, not {', '.join(stray)}")
    return props


def check_add(store: Path, src: str, etype: str, dst: str, props: dict, *, pending=frozenset(),
              foreign=frozenset()) -> dict:
    """The edge ``add`` would write, checked against the store (nothing written): PremiseError when it cannot."""
    if etype not in graph.PREMISE_EDGES:
        raise PremiseError(f"{etype}: a premise is one of {', '.join(graph.PREMISE_EDGES)}")
    ready(store)
    index = graph.node_index(store)
    try:
        graph._check_ends(index, src, dst, pending, foreign)
    except graph.GraphError as exc:
        raise PremiseError(str(exc)) from exc
    if src == dst:
        raise PremiseError(f"{src}: a premise of itself")
    if etype == AFFECTS:
        stype = (index.get(src) or (None, {}))[1].get("type") or ("ADR" if src in pending else "")
        if stype != "ADR":
            raise PremiseError(f"{src}: affects goes from an ADR (this is a {stype or 'node of another store'})")
    edge = {"from": src, "to": dst, "type": etype}
    clean = _strict_props(etype, props)
    if clean:
        edge["props"] = clean
    for e in edges(store):
        if (e["from"], e["to"], e["type"]) == (src, dst, etype):
            raise PremiseError(f"{src} -{etype}-> {dst}: already written in {e['file']} (brain decision premise rm "
                               "first to change it)")
    said = graph.endpoint_problems(store, [edge], dict.fromkeys(pending, "ADR"))   # the writers' endpoints door
    if said:
        raise PremiseError("; ".join(said))
    return edge


def add(store: Path, src: str, etype: str, dst: str, props: dict, *, today: str = "", via: str =
        "brain decision premise add", pending=frozenset(), foreign=frozenset()) -> dict:
    edge = check_add(store, src, etype, dst, props, pending=pending, foreign=foreign)
    graph.append_edges(store, [edge], FILE, f"{today or date.today().isoformat()}: {src} ({via})",
                       types=dict.fromkeys(pending, "ADR"))
    return edge


def slugify(text: str, width: int = 48) -> str:
    words = re.findall(r"[a-z0-9]+", text.lower())
    out = ""
    for w in words:
        if len(out) + len(w) + 1 > width and out:
            break
        out = f"{out}-{w}" if out else w
    return out


def assume(store: Path, project: str, statement: str, *, slug: str = "", cls: str = "judgement", kind: str = "",
           check: str = "", review_by: str = "", status: str = "unknown", today: str = "") -> tuple[dict, bool]:
    """The Assumption ``asm-<project>-<slug>``: the one the store holds already (its statement must match), else a
    new one, checked strictly before it is written. (node, created)."""
    v = rp()
    ready(store, assumption=True)
    statement = " ".join((statement or "").split())
    if not statement:
        raise PremiseError("--assume: the statement it assumes, in a sentence")
    slug = slug or slugify(statement)
    if not v.slug_ok(slug):
        raise PremiseError(f"--slug {slug!r}: lower case letters, digits and '-'")
    nid = v.assumption_id(slugify(project, 64) or "project", slug)   # my_lab -> asm-my-lab-<slug>
    if nid in graph.node_index(store) and (cls != "judgement" or kind or check or review_by or status != "unknown"):
        raise PremiseError(f"{nid}: already made; --class, --kind, --check, --review-by and --status describe a new "
                           "Assumption only (edit its node to change them)")
    index = graph.node_index(store)
    if nid in index:
        node = index[nid][1]
        if node.get("type") != ASSUMPTION:
            raise PremiseError(f"{nid}: already a {node.get('type')} node")
        said = " ".join(str((node.get("props") or {}).get("statement") or "").split())
        if said != statement:
            raise PremiseError(f"{nid}: already states {said!r} (an Assumption's id is frozen at birth: another "
                               "--slug for another statement)")
        return node, False
    if cls not in v.CLASSES:
        raise PremiseError(f"--class {cls!r}: one of {', '.join(v.CLASSES)}")
    if kind and kind not in v.KINDS:
        raise PremiseError(f"--kind {kind!r}: one of {', '.join(v.KINDS)}")
    if status not in v.STATUSES:
        raise PremiseError(f"--status {status!r}: one of {', '.join(v.STATUSES)}")
    if cls == "checkable" and not check:
        raise PremiseError("--class checkable needs --check v1:... (what tells it holds, at zero token)")
    if check and (v.check_problem(check) or v.check_version(check) != v.CHECK_V):
        raise PremiseError(f"--check: {v.check_problem(check) or 'this engine writes v1 checks'} (v1 subjects: "
                           f"{', '.join(v.CHECK_SUBJECTS)})")
    if review_by and not _DAY_RE.fullmatch(review_by):
        raise PremiseError(f"--review-by {review_by!r}: YYYY-MM-DD")
    props = {"statement": statement, "class": cls}
    props.update({k: val for k, val in (("kind", kind), ("check", check), ("review_by", review_by)) if val})
    title = statement if len(statement) <= 100 else statement[:99] + "…"
    try:
        node = graph.add_item(store, nid, title, node_type=ASSUMPTION, status=status, props=props, file=NODES_FILE,
                              edges_file=FILE, today=today or None)
    except graph.GraphError as exc:
        raise PremiseError(str(exc)) from exc
    return node, True


def remove(store: Path, src: str, dst: str, etype: str = "") -> tuple[dict, Path]:
    """The premise ``src -> dst`` removed (its type when the pair has several); an Assumption node is kept."""
    found = [e for e in edges(store) if (e["from"], e["to"]) == (src, dst) and (not etype or e["type"] == etype)
             and not Path(e["file"]).name.startswith(graph.GENERATED_PREFIX)]
    if not found:
        raise PremiseError(f"{src} -> {dst}: no premise{' ' + etype if etype else ''}")
    if len({e["type"] for e in found}) > 1:
        raise PremiseError(f"{src} -> {dst}: {', '.join(sorted({e['type'] for e in found}))}: say which (--type)")
    try:
        return graph.unlink(store, src, dst, found[0]["type"])
    except graph.GraphError as exc:
        raise PremiseError(str(exc)) from exc


# --- brain adr new --rests-on --revisit-when ------------------------------------------------------------------------

def parse_rests(values) -> list[tuple[str, dict]]:
    """``--rests-on ID[=HOLDS]`` values as (id, props)."""
    out = []
    for raw in values or []:
        nid, _, holds = str(raw).partition("=")
        if not nid.strip():
            raise PremiseError(f"--rests-on {raw!r}: ID or ID=HOLDS")
        out.append((nid.strip(), {"holds": holds.strip()} if holds.strip() else {}))
    return out


def parse_revisits(values) -> list[tuple[str, dict]]:
    """``--revisit-when ID=WHEN`` values as (id, props)."""
    out = []
    for raw in values or []:
        nid, eq, when = str(raw).partition("=")
        if not nid.strip() or not eq:
            raise PremiseError(f"--revisit-when {raw!r}: ID=WHEN ({', '.join(rp().WHENS)})")
        out.append((nid.strip(), {"when": when.strip()}))
    return out


# --- the advisory of brain check and brain adr target ----------------------------------------------------------------

def bare_doors(store: Path, logs: list[Path], root: Path | None = None) -> list[dict]:
    """The one-way-door ADRs in force (a Scope or a Target compatibility) with no premise out of them (no rests_on,
    no revisit_when): [] when the store has no decisions layer v2."""
    if not (store / "schema.yaml").is_file() or not supported(store):
        return []
    from . import targets
    carried = {e["from"] for e in edges(store) if e["type"] in (REST, REVISIT)}
    return [d for d in targets.decisions(store, logs, root) if d["id"] not in carried]


def check_lines(store: Path, logs: list[Path], root: Path | None = None) -> list[str]:
    """brain check's advisory: one line, the one-way-door ADRs that rest on no premise."""
    bare = bare_doors(store, logs, root)
    if not bare:
        return []
    shown = ", ".join(d["id"] for d in bare[:3]) + (f" (+{len(bare) - 3})" if len(bare) > 3 else "")
    return [f"warning: {len(bare)} one-way-door ADR(s) rest on no premise: {shown} (advisory: brain decision premise "
            "add ADR --rests-on ID | --revisit-when ID --when W; brain adr target lists them)"]
