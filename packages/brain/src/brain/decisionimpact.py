"""``brain decision impact <node | adr | setting | ddr | --diff>`` (wi-brain-decision-impact; spec decision premises
3 and 7.4): what a change does to the decisions in force, grouped by effect, at zero token. Read-only.

**The entries** (:class:`Changed`, one per changed node):

- a node, an ADR or a setting named on the command line: « if it changes » (``--as V``: if its value or status
  becomes V); a setting is named by its id (``cfg:<project>:<file>:<dotted.path>``) or by its key (``guards.x``,
  ``permissions:allow``), resolved to the project's Setting (brain.settingnodes);
- a DDR: each option's ``touches`` (``brain decision ask --touches``), one walk per option;
- ``--diff [BASE|A..B]``: the entry adapters by file kind, run on brain impact's report (brain.impact):
  code -> the touched CodeRefs (GitNexus, codebase-memory-mcp or the file level, as brain impact says); the
  settings files -> the Settings whose value changes; docs -> the Doc sections of a changed file; the decision logs
  -> the ADRs the change appends; ``records/ddr`` -> the DDRs it changes; the store's node files -> the nodes it
  adds, changes or removes, with their status before and after; locks -> the Package nodes anchored in a changed
  lock (none until wi-brain-dependency-watch writes them).

**The reverse traversal** (:func:`walk`), from each changed node, follows the edges that make a choice depend on it:
the premises into it (``rests_on``, ``revisit_when``, from the store's premise table: research_graph.premises), the
``decided_by`` and ``implemented_by`` edges into it, an ``affects`` into it; out of a changed ADR its recorded
``affects`` and the ADR it ``supersedes``; out of a changed Setting the ADRs that decided it. A choice reached as
invalidated, weakened or enabled is itself at stake: the walk goes on from it, ``--depth`` levels in all (default
:data:`DEPTH`), what rests on it weakened, what was decided by it or is revisited with it to review. The other stores
of the registry whose edges name a node reached are walked the same way (cross-store edges, brain.crossstore).

**The effects** (spec 3; :data:`GROUPS`), one per node reached, the strongest kept:

- ``invalidates``: a premise no longer holds: it rests on a node removed, retired, dropped or superseded, or its
  ``holds`` differs from the new value or status; an ADR the change supersedes;
- ``weakens``: a premise holds less: it rests on what changes with no ``holds`` to compare (or with one and no new
  value known), on a choice itself at stake, or it was decided by a node now gone;
- ``enables``: a revisit condition is met: ``when: changed`` on what changes, ``done`` (``wave-closed``,
  ``published``) on a node now done, reached, published..., ``above:N`` / ``below:N`` on a new value past N,
  ``after:DATE`` past; the better option of the old decision (its ``then``) may now be taken;
- ``confirms``: a premise is newly measured true: its ``holds`` equals the new value or status;
- ``review``: related, its effect not computable: decided by or built from a changed node, a trigger not met or of
  judgement, an ``affects`` of an unknown effect (``other``).

An ``affects`` an ADR recorded gives its own effect (an unknown one is ``review``, its value kept in ``recorded``).

**Criticality** (spec 9): a WorkItem reached carries its criticality index from the project's last saved forecast
(brain forecast, ``critical``: the share of futures in which it lies on a group's critical chain, the highest of its
groups), None when no forecast was saved or it is in none. Never computed here (zero token, read-only).

The ``--json`` keys are a public contract (``v`` 1, keys only added): ``v, entry, changed, at_stake, counts, notes``,
and ``options`` for a DDR (each ``label, touches, changed, at_stake, counts``). A row of ``at_stake``: ``id, type,
status, title, effect, edge, via, why, depth, store, critical``, and ``holds``, ``when``, ``then``, ``recorded`` when
its edge says them. ``changed``: ``id, how, before, after, source``.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

V = 1
EFFECTS = ("invalidates", "weakens", "enables", "confirms")
REVIEW = "review"
GROUPS = (*EFFECTS, REVIEW)
RANK = {e: i for i, e in enumerate(GROUPS)}
DEPTH = 2
SHOWN = 12   # changed nodes listed in the text view
#: statuses that end a premise's node: what rests on it no longer holds
GONE = frozenset({"retired", "dropped", "superseded", "removed", "rejected", "abandoned", "broken", "no"})
#: statuses that meet a ``done``, ``wave-closed`` or ``published`` trigger
MET = frozenset({"done", "reached", "have", "closed", "resolved", "answered", "integrated", "archived", "published",
                 "public"})
#: what goes on from a choice at stake: those three; a confirmed or reviewed one stops the walk
ONWARD = frozenset({"invalidates", "weakens", "enables"})
LOCKS = re.compile(r"(?:^|/)(?:[^/]*\.lock|requirements[^/]*\.txt|package-lock\.json|pnpm-lock\.yaml|"
                   r"go\.sum|Cargo\.lock|poetry\.lock|uv\.lock|Pipfile\.lock)$")
_NUM = re.compile(r"-?\d+(?:\.\d+)?")


@dataclass
class Changed:
    """A node an entry changes: ``how`` added, changed, removed, asked (« if it changes »), at-stake (a choice the
    walk reached); ``after`` the new value or status when known (None: unknown)."""
    id: str
    how: str = "changed"
    before: object = None
    after: object = None
    source: str = ""


class ImpactError(Exception):
    """An entry that cannot be read (an unknown node, a setting no store holds): nothing printed but the reason."""


# --- the effect of one edge -------------------------------------------------------------------------------------------

def canon(value) -> str:
    """A value as compared: a string stripped and lower-cased, anything else as JSON (``true``, ``3``, ``[...]``)."""
    if isinstance(value, str):
        return value.strip().strip("'\"").strip().lower()
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).lower()


def _num(value) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    m = _NUM.fullmatch(str(value or "").strip())
    return float(m.group(0)) if m else None


def _state(g, ch: Changed):
    """The changed node's state as a trigger reads it: its new value or status, else (asked) its status now."""
    if ch.after is not None:
        return ch.after
    if ch.how == "asked" and g is not None and ch.id in g:
        n = g.nodes[ch.id]
        return (n.get("props") or {}).get("value", n.get("status")) if n.get("type") == "Setting" else n.get("status")
    return None


def rest_effect(props: dict, ch: Changed) -> tuple[str, str]:
    """(effect, why) of a ``rests_on`` into the changed node."""
    holds, after = props.get("holds"), ch.after
    if ch.how == "removed" or (isinstance(after, str) and after.strip().lower() in GONE):
        return "invalidates", f"rests on {ch.id}, now {after or 'removed'}"
    if ch.how == "at-stake":
        return "weakens", f"rests on {ch.id}, itself at stake ({ch.source})"
    if holds not in (None, "") and after is not None:
        if canon(holds) == canon(after):
            return "confirms", f"holds {holds!s} on {ch.id}: still so"
        return "invalidates", f"holds {holds!s} on {ch.id}, now {after!s}"
    if holds not in (None, ""):
        return "weakens", f"holds {holds!s} on {ch.id}, which changes: check it still holds"
    return "weakens", f"rests on {ch.id}, which changes"


def _met(head: str, state) -> tuple[str, str]:
    """A ``done``, ``wave-closed`` or ``published`` trigger: met when the state is done, reached, published..."""
    if isinstance(state, str) and state.strip().lower() in MET:
        return "enables", f"{head}: now {state}"
    return REVIEW, f"{head}: not met (now {state})"


def _past(head: str, state, kind: str, arg: str) -> tuple[str, str]:
    """An ``above:N`` or ``below:N`` trigger against the new value."""
    v, n = _num(state), _num(arg)
    if v is None:
        return REVIEW, f"{head}: no value to compare"
    if (v > n) if kind == "above" else (v < n):
        return "enables", f"{head}: now {state}"
    return REVIEW, f"{head}: not met (now {state})"


def _trigger(head: str, when: str, state, today: str) -> tuple[str, str]:
    """The v1 trigger ``when`` against the state, for a node that changes."""
    kind, _, arg = when.partition(":")
    if when in ("done", "wave-closed", "published"):
        return _met(head, state)
    if kind in ("above", "below") and _num(arg) is not None:
        return _past(head, state, kind, arg)
    if kind == "after" and arg:
        return ("enables", f"{head}: past") if today >= arg else (REVIEW, f"{head}: not yet")
    return REVIEW, head + (": a judgement" if when == "judgement" else "")


def revisit_effect(props: dict, ch: Changed, state, today: str) -> tuple[str, str]:
    """(effect, why) of a ``revisit_when`` into the changed node: ``enables`` when its trigger is met."""
    when = str(props.get("when") or "").strip()
    head = f"revisit when {ch.id} {when or '(no when)'}"
    if ch.how == "at-stake":
        return REVIEW, f"{head}; {ch.id} is itself at stake ({ch.source})"
    if ch.how == "removed":
        return REVIEW, f"{head}; {ch.id} is removed: the trigger names a node gone"
    if when == "changed":
        return "enables", f"{head}: {'it would' if ch.how == 'asked' else 'it does'}"
    return _trigger(head, when, state, today)


# --- the walk ---------------------------------------------------------------------------------------------------------

def _title(g, n: str) -> str:
    return " ".join(str(g.nodes[n].get("title") or "").split()) if n in g else ""


def _row(g, nid: str, effect: str, edge: str, via: str, why: str, depth: int, store: str, props=None) -> dict:
    node = g.nodes[nid] if nid in g else {}
    row = {"id": nid, "type": str(node.get("type") or ""), "status": str(node.get("status") or ""),
           "title": _title(g, nid), "effect": effect, "edge": edge, "via": via, "why": why, "depth": depth,
           "store": store, "critical": None}
    row.update({k: (props or {})[k] for k in ("holds", "when", "then") if (props or {}).get(k) not in (None, "")})
    return row


def _premise_rows(g, ch: Changed, into: list[dict], depth: int, store: str, today: str) -> list[dict]:
    from research_graph import premises as rp
    out, state = [], _state(g, ch)
    for e in into:
        props = e.get("props") or {}
        if e["type"] == rp.REST:
            eff, why = rest_effect(props, ch)
        elif e["type"] == rp.REVISIT:
            eff, why = revisit_effect(props, ch, state, today)
        else:   # an ADR that affects the changed node: related
            eff, why = REVIEW, f"affects {ch.id} ({rp.shown('effect', props.get('effect')) or 'no effect'})"
        out.append(_row(g, e["from"], eff, e["type"], ch.id, why, depth, store, props))
    return out


def _gone(ch: Changed) -> bool:
    return ch.how == "removed" or (isinstance(ch.after, str) and ch.after.strip().lower() in GONE)


def _edge_rows(g, ch: Changed, depth: int, store: str) -> list[dict]:
    """The ``decided_by`` and ``implemented_by`` into the changed node; out of a Setting, the ADRs that decided it."""
    gone, words = _gone(ch), {"decided_by": "decided by", "implemented_by": "implemented by"}
    out = [_row(g, s, "weakens" if gone else REVIEW, a.get("type"), ch.id,
                f"{words[a.get('type')]} {ch.id}" + (", now gone" if gone else ""), depth, store)
           for s, _, a in g.in_edges(ch.id, data=True) if a.get("type") in words]
    if g.nodes[ch.id].get("type") == "Setting" and ch.how != "at-stake":
        out += _decider_rows(g, ch, depth, store)
    return out


def _decider_rows(g, ch: Changed, depth: int, store: str) -> list[dict]:
    """Out of a changed Setting: the ADRs that decided its value, weakened when it moves (asked: to review)."""
    asked = ch.how == "asked"
    move = "" if asked else f": {ch.before!s} -> {ch.after!s}"
    return [_row(g, d, REVIEW if asked else "weakens", "decided_by", ch.id, f"decided {ch.id}{move}", depth, store)
            for _, d, a in g.out_edges(ch.id, data=True) if a.get("type") == "decided_by"]


def _adr_rows(g, ch: Changed, out_affects: list[dict], depth: int, store: str) -> list[dict]:
    """Out of a changed ADR: its recorded ``affects`` (their own effect) and the ADR it supersedes."""
    from research_graph import premises as rp
    if ch.how in ("removed", "at-stake"):
        return []
    out = []
    for e in out_affects:
        props = e.get("props") or {}
        shown = rp.shown("effect", props.get("effect"))
        row = _row(g, e["to"], shown if shown in EFFECTS else REVIEW, rp.AFFECTS, ch.id,
                   f"{ch.id} affects it ({shown or 'no effect'})" + (f" via {props['via']}" if props.get("via") else ""),
                   depth, store)
        if shown not in EFFECTS:
            row["recorded"] = str(props.get("effect") or "")
        out.append(row)
    if ch.how in ("added", "changed"):
        for _, d, a in g.out_edges(ch.id, data=True):
            if a.get("type") == "supersedes":
                out.append(_row(g, d, "invalidates", "supersedes", ch.id, f"superseded by {ch.id}", depth, store))
    return out


def _tables(g) -> tuple[dict, dict]:
    """({to: the premise edges into it}, {ADR: the affects out of it}) of the store's premise table."""
    from research_graph import premises as rp
    into, affects = defaultdict(list), defaultdict(list)
    for e in rp.table(g):
        into[e["to"]].append(e)
        if e["type"] == rp.AFFECTS:
            affects[e["from"]].append(e)
    return into, affects


def _stronger(row: dict, kept: dict | None) -> bool:
    return kept is None or (RANK[row["effect"]], row["depth"]) < (RANK[kept["effect"]], kept["depth"])


def _step(g, ch: Changed, d: int, into: dict, affects: dict, store: str, today: str) -> list[dict]:
    """The rows one changed node gives, itself left out."""
    rows = _premise_rows(g, ch, into.get(ch.id, []), d, store, today)
    if ch.id in g:
        rows += _edge_rows(g, ch, d, store) + _adr_rows(g, ch, affects.get(ch.id, []), d, store)
    return [r for r in rows if r["id"] != ch.id]


def walk(g, changed: list[Changed], depth: int = DEPTH, store: str = "", today: str = "") -> list[dict]:
    """The decision-bearing nodes the ``changed`` nodes put at stake in graph ``g``, one row each (the strongest
    effect, then the nearest), by effect, then depth, then id."""
    today = today or date.today().isoformat()
    into, affects = _tables(g)
    found: dict[str, dict] = {}
    seen = {c.id for c in changed}
    frontier = [(c, 1) for c in changed]
    while frontier:
        ch, d = frontier.pop(0)
        for row in _step(g, ch, d, into, affects, store, today):
            if _stronger(row, found.get(row["id"])):
                found[row["id"]] = row
            if d < depth and row["effect"] in ONWARD and row["id"] not in seen:
                seen.add(row["id"])
                frontier.append((Changed(row["id"], "at-stake", source=row["effect"]), d + 1))
    return sorted(found.values(), key=lambda r: (RANK[r["effect"]], r["depth"], r["id"]))


def counts(rows: list[dict]) -> dict:
    return {e: sum(1 for r in rows if r["effect"] == e) for e in GROUPS}


def critical(rows: list[dict], project: str) -> bool:
    """Each WorkItem row's criticality index from the project's last saved forecast; False when none was saved."""
    from . import forecast
    res = forecast.load_latest(project)
    if not res:
        return False
    by = {str(i.get("id")): i.get("critical") or {} for i in res.get("items") or [] if isinstance(i, dict)}
    for r in rows:
        idx = [v for v in (by.get(r["id"]) or {}).values() if isinstance(v, (int, float))]
        if r["type"] == "WorkItem" and idx:
            r["critical"] = max(idx)
    return True


# --- the stores -------------------------------------------------------------------------------------------------------

def load(store: Path, root: Path | None):
    """The store's graph as brain impact reads it (the other stores' nodes an edge names); (None, why) when it does
    not load."""
    from . import impact
    return impact._load(store, root)


def across(root: Path | None, store: Path, changed: list[Changed], rows: list[dict], depth: int,
           today: str = "") -> tuple[list[dict], list[str]]:
    """The other stores of the registry whose edges name a changed or reached node, walked from those nodes: their
    rows (``store`` their label), and the stores that did not load."""
    from . import crossstore
    wanted = {c.id for c in changed} | {r["id"] for r in rows}
    out, problems = [], []
    for label, other in crossstore._others(root, store):
        if not wanted & {str(e.get("to")) for e in crossstore.edges(other)}:
            continue
        g, why = load(other, root)
        if g is None:
            problems.append(why)
            continue
        start = [c for c in changed if c.id in wanted] + [Changed(r["id"], "at-stake", source=r["effect"])
                                                          for r in rows if r["effect"] in ONWARD]
        out += walk(g, start, depth, label, today)
    return out, problems


def merge(rows: list[dict]) -> list[dict]:
    """One row per (store, id): the strongest effect, then the nearest."""
    best: dict[tuple, dict] = {}
    for r in rows:
        k = (r["store"], r["id"])
        if k not in best or (RANK[r["effect"]], r["depth"]) < (RANK[best[k]["effect"]], best[k]["depth"]):
            best[k] = r
    return sorted(best.values(), key=lambda r: (RANK[r["effect"]], r["depth"], r["store"], r["id"]))


# --- the entries ------------------------------------------------------------------------------------------------------

def parse_as(text) -> object:
    """``--as V``: JSON when it reads as JSON (``true``, ``3``, ``[...]``), else the text."""
    if text is None:
        return None
    try:
        return json.loads(text)
    except ValueError:
        return str(text)


def resolve(g, project: str, ref: str) -> str:
    """The node ``ref`` names: an id the store holds; else a setting's key (``guards.x``, ``permissions:allow``,
    ``config:guards.x``) as the project's Setting id. ImpactError when none."""
    from . import settingnodes
    if g is not None and ref in g:
        return ref
    token, sep, key = ref.partition(":")
    if not sep or token not in settingnodes.FILES:
        token, key = "config", ref
    if key and not ref.startswith(settingnodes.PREFIX):
        nid = settingnodes.node_id(project, token, key.split("."))
        if g is not None and nid in g:
            return nid
    raise ImpactError(f"{ref}: no such node in the store (an id, or a setting's key: guards.x, permissions:allow; "
                      "brain sync writes the Settings)")


def for_node(g, nid: str, as_value=None) -> list[Changed]:
    """The node asked about: « if it changes », or (``as_value``) « if it becomes that », its state now before."""
    return [Changed(nid, "asked", before=_state(g, Changed(nid, "asked")), after=as_value, source="node")]


def touches_of(ddr: dict) -> list[dict]:
    """A DDR's options with what each touches: [{label, touches}]."""
    return [{"label": str(o.get("label") or ""), "touches": [str(t) for t in o.get("touches") or []]}
            for o in ddr.get("options") or [] if isinstance(o, dict)]


# --- the diff's entry adapters ----------------------------------------------------------------------------------------

def _yaml_nodes(text: str | None) -> dict[str, dict]:
    """{id: node} of a node file's text (a list of nodes, or one node per file); {} when absent or unreadable."""
    from . import graph
    if not text:
        return {}
    try:
        data = graph.load_yaml(text)
    except (graph._yaml().YAMLError, ValueError):   # another side's file: its own check says why, never here
        return {}
    items = data if isinstance(data, list) else [data] if isinstance(data, dict) else []
    return {str(n["id"]): n for n in items if isinstance(n, dict) and n.get("id")}


def graph_nodes(top: Path, base: str, new: str, paths: list[str]) -> list[Changed]:
    """The nodes the change adds, changes or removes in the store's hand node files ``paths`` (relative to ``top``):
    each with its status before and after."""
    from . import impact
    out = []
    for path in paths:
        a = _yaml_nodes(impact._show(top, base, path))
        b = _yaml_nodes(impact._show(top, new, path))
        for nid in sorted(set(a) | set(b)):
            if nid not in b:
                out.append(Changed(nid, "removed", a[nid].get("status"), None, "graph"))
            elif nid not in a:
                out.append(Changed(nid, "added", None, b[nid].get("status"), "graph"))
            elif a[nid] != b[nid]:   # its status before and after when it moves, else neither (its props changed)
                sa, sb = a[nid].get("status"), b[nid].get("status")
                out.append(Changed(nid, "changed", *((sa, sb) if sa != sb else (None, None)), "graph"))
    return out


def appended_adrs(top: Path, base: str, new: str, logs: list[str]) -> list[Changed]:
    """The ADRs the change appends to the decision ``logs`` (their headings, brain.settingnodes's parser)."""
    from . import settingnodes
    from .inventory import git
    if not logs:
        return []
    from . import diffs  # the user's config that reshapes a patch (diff.noprefix...) neutralised
    text = git(top, *diffs.argv("diff", "-p", "-U0", base, *([new] if new else []), "--", *logs))
    found = settingnodes.parse_patch(text, set(logs), set())
    return [Changed(a, "added", None, "active", "decisions") for _, ch in found for a, _ in ch.adrs]


def ddr_records(top: Path, new: str, paths: list[str]) -> list[Changed]:
    """The DDRs whose record the change adds, changes or removes: their status after."""
    from . import impact
    out = []
    for path in paths:
        text = impact._show(top, new, path)
        nodes = _yaml_nodes(text)
        nid = Path(path).stem
        if text is None:
            out.append(Changed(nid, "removed", None, None, "records"))
        else:
            out.append(Changed(nid, "changed", None, (nodes.get(nid) or {}).get("status"), "records"))
    return out


def _report_entries(rep) -> list[Changed]:
    """The CodeRefs, Settings and Doc sections brain impact's report already names."""
    out = [Changed(t["ref"], "removed" if t["via"].startswith("removed") else "changed", source="code")
           for t in rep.coderefs]
    out += [Changed(s["id"], "changed", s["from"], s["to"], "config") for s in rep.settings]
    return out + [Changed(d["id"], "removed" if d["why"] == "removed by this change" else "changed", source="doc")
                  for d in rep.docs if d["id"] and d["why"] in ("changed here", "removed by this change")]


def _store_entries(store: Path | None, top: Path, base: str, new: str, paths: list[str]) -> list[Changed]:
    """The ADRs the decision log gains and the nodes of the store's hand node files, when the store is in the
    changed repo."""
    from . import settingnodes
    if store is None:
        return []
    try:
        rel = store.resolve().relative_to(top.resolve()).as_posix()
    except ValueError:
        return []
    _, logs = settingnodes._adrs(store)
    prefix = "nodes/" if rel == "." else f"{rel}/nodes/"
    nodes = [p for p in paths if p.startswith(prefix) and p.endswith(".yaml")
             and not Path(p).name.startswith("_generated")]
    return appended_adrs(top, base, new, [p for p in logs if p in paths]) + graph_nodes(top, base, new, nodes)


def _lock_entries(paths: list[str], g) -> list[Changed]:
    """The Package nodes anchored in a changed lock."""
    locks = {p for p in paths if LOCKS.search(p)}
    if not locks or g is None:
        return []
    return [Changed(n, "changed", source="lock") for n, a in g.nodes(data=True)
            if a.get("type") == "Package" and str(a.get("anchor") or "").split("#", 1)[0] in locks]


def from_report(rep, store: Path | None, top: Path, base: str, new: str, changes, g) -> list[Changed]:
    """The changed nodes of brain impact's report ``rep`` and its ``changes``, by the entry adapters (one per id, the
    first adapter's)."""
    paths = sorted({x for ch in changes for x in (ch.old, ch.new) if x})
    out = _report_entries(rep) + _store_entries(store, top, base, new, paths)
    out += ddr_records(top, new, [p for p in paths if p.startswith("records/ddr/") and p.endswith(".yaml")])
    out += _lock_entries(paths, g)
    seen: set[str] = set()
    return [c for c in out if not (c.id in seen or seen.add(c.id))]


# --- the text view ----------------------------------------------------------------------------------------------------

def row_line(r: dict, indent: str = "  ") -> str:
    crit = f"; critical {r['critical']:.0%}" if isinstance(r.get("critical"), (int, float)) else ""
    then = f"; then {r['then']}" if r.get("then") else ""
    where = f"{r['store']}: " if r.get("store") else ""
    kind = f"[{r['type'] or 'another store'}{' ' + r['status'] if r['status'] else ''}]"
    return f"{indent}{where}{r['id']} {kind} {r['title'][:70]}  ({r['why']}{then}{crit})"


def group_lines(rows: list[dict], indent: str = "  ") -> list[str]:
    out = []
    for eff in GROUPS:
        mine = [r for r in rows if r["effect"] == eff]
        if mine:
            out.append(f"{indent}{eff} ({len(mine)}):")
            out += [row_line(r, indent + "  ") for r in mine]
    return out


def changed_line(c: dict) -> str:
    move = ""
    if c["how"] in ("changed", "asked") and (c["before"] is not None or c["after"] is not None):
        move = f": {json.dumps(c['before'], ensure_ascii=False)} -> " + \
               ("?" if c["after"] is None else json.dumps(c["after"], ensure_ascii=False))
    return f"  {c['id']} ({c['source']}, {c['how']}{move})"


def render(doc: dict) -> list[str]:
    e = doc["entry"]
    head = {"diff": f"the change {e.get('range', '')}", "ddr": f"the options of {e.get('id', '')}"}.get(
        e["kind"], f"{e.get('id', '')}" + (f" becoming {json.dumps(e['as'], ensure_ascii=False)}"
                                           if e.get("as") is not None else ": if it changes"))
    out = [f"== decision impact of {head}"]
    if e["kind"] == "ddr":
        for o in doc["options"]:
            out.append(f"option {o['label']!r}: touches {', '.join(o['touches']) or 'nothing said (--touches)'}")
            out += group_lines(o["at_stake"]) or (["  no decision at stake"] if o["touches"] else [])
    else:
        out.append(f"changed ({len(doc['changed'])}):")
        out += [changed_line(c) for c in doc["changed"][:SHOWN]]
        out += [f"  and {len(doc['changed']) - SHOWN} more (--json: changed)"] if len(doc["changed"]) > SHOWN else []
        out += group_lines(doc["at_stake"]) or ["no decision at stake (nothing rests on, is revisited with, or was "
                                                "decided by what changes)"]
    return out + [f"note: {n}" for n in doc["notes"]]


def as_doc(kind: str, entry: dict, changed: list, rows: list[dict], notes: list[str],
           options: list[dict] | None = None) -> dict:
    doc = {"v": V, "entry": {"kind": kind, **entry},
           "changed": [c if isinstance(c, dict) else asdict(c) for c in changed], "at_stake": rows,
           "counts": counts(rows), "notes": notes}
    if options is not None:
        doc["options"] = options
    return doc


# --- the command ------------------------------------------------------------------------------------------------------

def stake(g, store: Path, root: Path | None, project: str, changed: list[Changed], depth: int,
          notes: list[str]) -> list[dict]:
    """The rows of ``changed`` in the store's graph ``g`` and across the registry, merged, their criticality read."""
    rows = walk(g, changed, depth, "")
    more, problems = across(root, store, changed, rows, depth)
    notes += problems
    rows = merge(rows + more)
    if not critical(rows, project) and any(r["type"] == "WorkItem" for r in rows):
        notes.append(f"no saved forecast of {project}: no criticality (brain forecast --project {project})")
    return rows


def _premised(store: Path, notes: list[str]) -> None:
    from . import premises
    if not premises.supported(store):
        notes.append(f"{store.as_posix()} has no decisions layer v2: no premise read ("
                     + premises.UPGRADE.format(store=store) + ")")


def node_doc(store: Path, root: Path | None, project: str, ref: str, as_text=None, depth: int = DEPTH) -> dict:
    """``brain decision impact NODE|ADR|SETTING|DDR [--as V]``."""
    g, why = load(store, root)
    if g is None:
        raise ImpactError(why)
    notes: list[str] = []
    _premised(store, notes)
    if ref.startswith("ddr-") and ref not in g or (ref in g and g.nodes[ref].get("type") == "DDR"):
        if as_text is not None:
            raise ImpactError(f"{ref}: a DDR walks its options' touches; --as is for a node or a setting")
        return ddr_doc(g, store, root, project, ref, depth, notes)
    nid = resolve(g, project, ref)
    changed = for_node(g, nid, parse_as(as_text))
    kind = {"Setting": "setting", "ADR": "adr"}.get(str(g.nodes[nid].get("type")), "node")
    entry = {"id": nid, "type": str(g.nodes[nid].get("type") or ""), "as": changed[0].after}
    return as_doc(kind, entry, changed, stake(g, store, root, project, changed, depth, notes), notes)


def ddr_doc(g, store: Path, root: Path | None, project: str, ref: str, depth: int, notes: list[str]) -> dict:
    """Each option of the DDR ``ref``: what its ``touches`` put at stake, read from its record."""
    from . import decisions
    try:
        _, ddr = decisions.find(root, ref)
    except decisions.QueueError as exc:
        raise ImpactError(str(exc)) from exc
    options = []
    for o in touches_of(ddr):
        changed = [Changed(t, "asked", source="option") for t in o["touches"]]
        unknown = [t for t in o["touches"] if t not in g]
        if unknown:
            notes.append(f"option {o['label']!r}: in another store or none: {', '.join(unknown)} (walked across the "
                         "registry)")
        rows = stake(g, store, root, project, changed, depth, notes) if changed else []
        options.append({**o, "changed": [asdict(c) for c in changed], "at_stake": rows, "counts": counts(rows)})
    if not any(o["touches"] for o in options):
        notes.append(f"{ddr['id']}: no option says what it touches (brain decision ask --touches N=ID,...)")
    return as_doc("ddr", {"id": ddr["id"]}, [], [], notes, options)


def diff_doc(args, root: Path | None) -> dict:
    """``brain decision impact --diff [BASE|A..B]``: brain impact's entry adapters and walk, its decisions part."""
    from . import impact
    rep = impact.run(args, root)
    notes = list(rep.stores)
    if rep.mode == "files" and rep.files:
        notes.append(f"code at the file level: {rep.why_files}")
    new = rep.new if rep.new == "worktree" else rep.new[:7]
    entry = {"range": f"{rep.base_ref}@{rep.base[:7]}..{new}", "files": len(rep.files)}
    return as_doc("diff", entry, rep.changed_nodes, rep.at_stake, notes)
