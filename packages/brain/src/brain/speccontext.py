"""``python -m brain.speccontext <item|words>``: what a brainstorm reads before it recommends anything, at zero token
(wi-brain-spec-build-path; spec-brain-brainstorm-context): the past, the future and the vision a session would
otherwise look for from memory, or not at all. ``brain brief`` writes it into the brief of an item that is a brainstorm
(:func:`is_brainstorm`).

It prints, each part capped (:data:`CAPS`), the whole under :data:`LINES` lines:

- **lessons**: the registry's lessons on the subject (brain.lessons), the ADRs whose « Revisit if » is met or lapsed
  that touch it (brain.revisit.related), the reversals (an ADR that supersedes another), the auto-memory's titles;
- **backlog**: its neighbours, the open ones first: linked to it (an edge, an id its props name), of the same spec, else
  close in words, each with its status, priority, milestone and what it still waits on;
- **features**: what exists and what is promised on it, with the open items that deliver a planned one;
- **vision**: what is data today (the era and the milestones its neighbours belong to with their triggers, its module
  and the documents that define it); a part that is not data yet is said as a **gap**, never left out in silence;
- **decisions**: the ADRs in force on it and its neighbours (none that a later one supersedes), the questions that wait
  on the owner;
- **its spec**: the four sections a brainstorm's spec has (:data:`SECTIONS`), and which one an existing spec of the item
  lacks. A line here and nowhere else: no finding, no refusal.

**Close in words**: the content words (brain.lint.words) two titles share, each weighted by how rare it is among the
store's titles; the row says the words, so a reader judges the match. Nothing is written and nothing is sent.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from . import graph, lint, paths, projects, resume, targets, waves

LINES = 190
CAPS = {"lessons": 6, "revisit": 5, "reversals": 3, "memory": 4, "backlog": 14, "done": 4, "features": 10,
        "milestones": 5, "decisions": 8, "ddrs": 4}
SECTIONS = ("Lessons applied",        # what past work taught on the subject, and what it changes here
            "Backlog convergences",   # the filed items it extends rather than doubles
            "Vision fit",             # the milestone or the intent it serves
            "Build path")             # the items it makes, in the order they can be built
BRAINSTORM = re.compile(r"^\W*brainstorm\b", re.I)   # an item's title (brain.governor's, a session's)
MIN_SHARED = 2     # the words two titles share before they are called close (one for a subject of one word)
SUBJECT_WORDS = 14   # the rarest words of a long title: the others only bring noise
LINKED, SAME_SPEC = "linked", "same spec"
WIDE_SPEC = 12     # the nodes past which a spec says a domain, not a subject: sharing it brings nobody closer
LIVE_FEATURES = ("have", "partial", "planned")
SHOWN = 130


def is_brainstorm(node: dict) -> bool:
    """Whether a work item is a brainstorm: its title starts with the word, or its id ends with it."""
    return bool(node.get("type") == "WorkItem" and (BRAINSTORM.match(_title(node))
                                                    or str(node.get("id") or "").endswith("-brainstorm")))


@dataclass
class Context:
    """A subject's context: (part, its lines) in order, each line ready to print."""
    subject: str
    parts: list[tuple[str, list[str]]] = field(default_factory=list)

    def lines(self) -> list[str]:
        out = [f"context of {self.subject}"]
        for name, rows in self.parts:
            out += ["", f"{name}:", *(rows or ["- nothing found"])]
        return out if len(out) <= LINES else [*out[:LINES - 1], f"- ... {len(out) - LINES + 1} more line(s) cut"]


def _props(node: dict) -> dict:
    p = node.get("props")
    return p if isinstance(p, dict) else {}


def _title(node: dict) -> str:
    return str(node.get("title") or "")   # YAML reads « 2026 » as a number


def _short(text: object, n: int = SHOWN) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n - 1] + "…"


class _Subject:
    """What a brainstorm is about: an item of the store, or words; how close a text is to it."""

    def __init__(self, st: resume.Store, ref: str):
        self.st, self.node = st, st.nodes.get(ref) or {}
        self.id = ref if self.node else ""
        text = _title(self.node) if self.node else ref
        self.label = f"{self.id}: {_short(text)}" if self.id else f"« {_short(text)} »"
        if not self.id and targets._ID_RE.fullmatch(ref):
            self.label += " (no node of that id here: read as words)"
        titles = [lint.words(_title(n)) for n in st.nodes.values()
                  if n.get("type") in ("WorkItem", "Feature", "Lesson", "ADR", "Spec")]
        seen = Counter(w for t in titles for w in t)
        said = lint.words(text) - {"brainstorm"}
        # a word no other title holds can match nothing: it would only take the place of one that can
        rare = {w: math.log((len(titles) + 1) / (seen[w] + 1)) + 0.1 for w in said if seen[w] > bool(self.id)}
        self.weight = dict(sorted(rare.items(), key=lambda x: (-x[1], x[0]))[:SUBJECT_WORDS])
        self.least = min(MIN_SHARED, len(said)) or 1
        self.links = self._links()

    def _links(self) -> dict[str, str]:
        """The nodes the item is tied to and how: « linked » by an edge or an id its props name, « same spec » by a
        spec they share, unless it is a wide one (:data:`WIDE_SPEC`)."""
        if not self.id:
            return {}
        ends = {str(e.get("to") if e.get("from") == self.id else e.get("from")) for e in self.st.edges
                if self.id in (e.get("from"), e.get("to")) and e.get("type") != "documented_in"}
        ends |= {m.group(1).rstrip(".") for v in _props(self.node).values() for m in targets._ID_RE.finditer(str(v))}
        of: dict[str, set[str]] = {}
        for e in self.st.edges:
            if e.get("type") == "specified_by" and e.get("to") in ends:
                of.setdefault(str(e["to"]), set()).add(str(e.get("from")))
        shared = {n for nodes in of.values() if len(nodes) <= WIDE_SPEC for n in nodes}
        found = {n: LINKED if n in ends else SAME_SPEC for n in ends | shared if n in self.st.nodes}
        found.pop(self.id, None)
        return found

    def shared(self, text: str) -> list[str]:
        """The subject's words ``text`` holds, the rarest first; [] when they are too few to call it close."""
        got = sorted(self.weight.keys() & lint.words(text), key=lambda w: (-self.weight[w], w))
        return got if len(got) >= self.least else []

    def close(self, text: str) -> float:
        return sum(self.weight[w] for w in self.shared(text))

    def rank(self, nodes: list[dict], cap: int, key=lambda n: ()) -> list[dict]:
        """The nodes linked to the subject or close to it, by ``key``, then the linked ones, those of its specs, then
        the closest in words."""
        kept = [n for n in nodes if n["id"] != self.id and (n["id"] in self.links or self.shared(_title(n)))]
        order = {LINKED: 0, SAME_SPEC: 1}
        return sorted(kept, key=lambda n: (*key(n), order.get(self.links.get(n["id"], ""), 2),
                                           -self.close(_title(n)), n["id"]))[:cap]

    def why(self, node: dict) -> str:
        """Why a node is here: how it is linked, else the words it shares."""
        return self.links.get(node["id"]) or "shares " + ", ".join(self.shared(_title(node))[:4])


def _guarded(read) -> list[str]:
    """A part's lines; one that cannot be read says so and takes no other part down."""
    try:
        return read()
    except Exception as exc:  # noqa: BLE001 - a hint of a brief: its own command says why
        return [f"- not read ({type(exc).__name__}: {_short(exc, 100)})"]


def _load(project: projects.Project, ref: str) -> tuple[resume.Store, Path]:
    """The store of ``project`` that holds the node ``ref``, else its first one, loaded; ValueError when it has none
    here: an empty context would say « nothing found » of what nobody read."""
    stores = [s for s in projects.stores_of(project) if (s / "schema.yaml").is_file()]
    if not stores:
        raise ValueError(f"{project.name} has no graph store here ({project.root.as_posix()})")
    first = resume.Store.load(stores[0])
    if ref not in first.nodes and targets._ID_RE.fullmatch(ref):
        for store in stores[1:]:
            st = resume.Store.load(store)
            if ref in st.nodes:
                return st, store
    return first, stores[0]


def build(project: projects.Project, ref: str, st: resume.Store | None = None, store: Path | None = None,
          today: str = "") -> Context:
    """The context of ``ref`` (an item's id, else words) in ``project``: read from ``store``, already loaded as ``st``,
    else from the store of the project that holds it."""
    if st is None or store is None:
        st, store = _load(project, ref)
    s = _Subject(st, ref)
    plan = _plan(st, store, project)
    near = s.rank([n for n in st.of_type("WorkItem") if n.get("status") in waves.OPEN], CAPS["backlog"])
    refs = {s.id, *s.links, *(n["id"] for n in near)} - {""}
    today = today or date.today().isoformat()
    return Context(s.label, [
        ("lessons (registry, met « Revisit if », reversals, memory)",
         _guarded(lambda: _lessons(s)) + _guarded(lambda: _revisit(s, project, store, refs, today))
         + _guarded(lambda: _reversals(s)) + _guarded(lambda: _memory(s, project))),
        ("backlog (its neighbours: the work already filed)", _guarded(lambda: _backlog(s, plan, near))),
        ("features (what exists, what is promised)", _guarded(lambda: _features(s))),
        ("vision", _guarded(lambda: _milestones(plan, [s.id, *(n["id"] for n in near)]))
         + _guarded(lambda: _module(s, store, project, near)) + _gaps(project)),
        ("decisions in force, and what waits on the owner", _guarded(lambda: _decisions(s, refs))
         + _guarded(lambda: _ddrs(project, refs))),
        ("its spec", _guarded(lambda: _spec(s, project)))])


def _plan(st: resume.Store, store: Path, project: projects.Project) -> waves.Plan:
    """The store's plan, its prerequisites read as brain next reads them (brain.ready.link) when they can be."""
    from . import ready
    try:
        return ready.link(waves.build(st.nodes, st.edges), project.root, store)
    except Exception:  # noqa: BLE001 - brain next says why: the store's own reading stands
        return waves.build(st.nodes, st.edges)


# --- the parts ---

def _lessons(s: _Subject) -> list[str]:
    from . import lessons
    live = [n for n in s.st.of_type(lessons.LESSON) if n.get("status") != "archived"]
    return [f"- {n['id']} [{n.get('status')}, seen {lessons.seen_of(n)}] {_short(_title(n))} ({s.why(n)})"
            for n in s.rank(live, CAPS["lessons"])] or ["- no lesson of the registry on it"]


def _revisit(s: _Subject, project: projects.Project, store: Path, refs: set[str], today: str) -> list[str]:
    """The ADRs to look at again that the subject touches: a met trigger that names it or a neighbour, else a title or
    a « Revisit if » close to it in words."""
    from . import reads, revisit
    rep = revisit.report(store, reads.logs(project), project.root, today)
    hit = revisit.related(rep, refs, None if s.id else sorted(s.weight))
    hit += [f for f in rep["flagged"] if f not in hit and s.shared(f"{f['title']} {f['revisit']}")]
    return [f"- {f['id']}: {_short(f['title'], 90)}: {_short(revisit.trigger_text(f['triggers'][0]), 110)}"
            for f in hit[:CAPS["revisit"]]]


def _superseded(s: _Subject) -> dict[str, str]:
    """{an ADR no longer in force: the one that supersedes it}: the edge says it, its node may still read active."""
    return {str(e["to"]): str(e.get("from")) for e in s.st.edges if e.get("type") == "supersedes" and e.get("to")}


def _reversals(s: _Subject) -> list[str]:
    gone = {by: old for old, by in _superseded(s).items()}
    found = s.rank([s.st.nodes[i] for i in gone if i in s.st.nodes], CAPS["reversals"])
    return [f"- {n['id']} reversed {gone[n['id']]}: {_short(_title(n))}" for n in found]


def _memory(s: _Subject, project: projects.Project) -> list[str]:
    """The auto-memory's notes on the subject, their titles and hooks only (the index's own lines)."""
    index = lint.memory_index(project.root)
    lines = index.read_text(encoding="utf-8").splitlines() if index.is_file() else []
    notes = [(s.close(x), x) for x in lines if x.startswith("- [") and s.shared(x)]
    return [f"- memory: {_short(x[2:])}" for _, x in sorted(notes, key=lambda p: (-p[0], p[1]))[:CAPS["memory"]]]


def _backlog(s: _Subject, plan: waves.Plan, near: list[dict]) -> list[str]:
    done = s.rank([n for n in s.st.of_type("WorkItem") if n.get("status") == "done"], CAPS["done"])
    return [_item(s, plan, n) for n in [*near, *done]]


def _item(s: _Subject, plan: waves.Plan, n: dict) -> str:
    p = _props(n)
    pri = str(p.get("priority") or "") or (f"{p['priority_proposed']}?" if p.get("priority_proposed") else "")
    homes = [m for m in plan.parents.get(n["id"], ()) if waves.kind(s.st.nodes.get(m) or {}) != waves.WAVE]
    head = ", ".join(x for x in (str(n.get("status") or ""), pri, *homes[:1]) if x)
    after = list(dict.fromkeys(plan.blockers(n["id"]))) if n.get("status") in waves.OPEN else []
    more = f"; after {', '.join(after[:3])}{', ...' if len(after) > 3 else ''}" if after else ""
    return f"- {n['id']} [{head}] {_short(_title(n))} ({s.why(n)}{more})"


def _features(s: _Subject) -> list[str]:
    feats = [n for n in s.st.of_type("Feature") if n.get("status") in LIVE_FEATURES]
    found = s.rank(feats, CAPS["features"], key=lambda n: (n["status"] == "planned",))   # what exists first
    by: dict[str, list[str]] = {}
    for e in s.st.edges:
        if e.get("type") == "delivers" and s.st.status(str(e.get("from"))) in waves.OPEN:
            by.setdefault(str(e.get("to")), []).append(str(e["from"]))
    return [f"- {n['id']} [{n['status']}] {_short(_title(n))} ({s.why(n)}"
            + (f"; delivered by {', '.join(by[n['id']][:3])}" if n["id"] in by else "") + ")" for n in found]


def _milestones(plan: waves.Plan, ids: list[str]) -> list[str]:
    """The pending milestones the subject and its neighbours belong to, the most shared first, with their era and
    trigger; when none is a thematic one, the pending waves and eras they are in, and the gap said."""
    homes = Counter(m for i in ids for m in {*plan.parents.get(i, ()), plan.wave_of(i)} - {None}
                    if plan.status(m) == "pending")
    ranked = sorted(homes.items(), key=lambda x: (-x[1], x[0]))
    themes = [(m, n) for m, n in ranked if waves.kind(plan.nodes.get(m) or {}) not in waves.KINDS]
    out = []
    for mid, n in (themes or ranked)[:CAPS["milestones"]]:
        era = next((e for e in plan.parents.get(mid, ()) if waves.kind(plan.nodes.get(e) or {}) == waves.ERA), "")
        trigger = _short(_props(plan.nodes[mid]).get("trigger"), 90)
        out.append(f"- {mid}{f' (in {era})' if era else ''}: {n} of them"
                   + (f"; its trigger: {trigger or 'none written'}" if themes else ""))
    if themes:
        return out
    return [*out, "- gap: no pending milestone but " + ("a wave or an era" if out else "none") + " holds it or its "
                  "neighbours: nothing says what the work serves"]


def _module(s: _Subject, store: Path, project: projects.Project, near: list[dict]) -> list[str]:
    """Its module (its own, else the one its neighbours carry the most) and the documents that define it, named."""
    from . import modules
    reg = {str(m["id"]): m for m in modules.registry(store, project.root) or []}
    if not reg:
        return ["- gap: no module registry for this store"]
    mid, whose = str(_props(s.node).get("module") or ""), "its module"
    if mid == modules.NONE:
        return [f"- outside the module tree: {_short(_props(s.node).get('module_reason')) or 'no reason written'}"]
    if mid not in reg:
        votes = Counter(m for m in (str(_props(n).get("module") or "") for n in near) if m in reg).most_common(1)
        if not votes:
            return ["- gap: no module placed, on it or its neighbours"]
        mid, whose = votes[0][0], f"the module of {votes[0][1]} of its {len(near)} open neighbours"
    m = reg[mid]
    said = ", ".join(f"{k} {m[k]}" for k in ("brick", "phase", "status") if m.get(k))
    row = f"- {whose}: {mid} {m.get('name') or ''}".rstrip() + (f" ({said})" if said else "")
    docs = [str(d.get("ref")) for d in m.get("source") or [] if isinstance(d, dict) and d.get("ref")]
    return [row + (f": {_short(m['definition'])}" if m.get("definition") else ""),
            *([f"- to read for it (names only): {_short('; '.join(docs), 200)}"] if docs else [])]


def _gaps(project: projects.Project) -> list[str]:
    """The parts of the vision no store holds as data yet: said, so that the brainstorm asks for them."""
    return [f"- gap: {project.name} has no vision block (its intent, vision and strategy) as data yet: ask its owner, "
            "or read the documents it names",
            "- gap: no target and no North Star metric as data yet: say in « Vision fit » what the work moves"]


def _decisions(s: _Subject, refs: set[str]) -> list[str]:
    """The ADRs in force, none a later one supersedes: those that decide the subject, those it names, those that decide
    a node it is linked to, those close to it in words, then those that decide another neighbour."""
    by: dict[str, set[str]] = {}
    for e in s.st.edges:
        if e.get("type") == "decided_by" and e.get("from") in refs:
            by.setdefault(str(e.get("to")), set()).add(str(e["from"]))
    tied = {n for n, how in s.links.items() if how == LINKED}
    gone = _superseded(s)
    ranked = []
    for n in s.st.of_type("ADR"):
        decides = sorted(by.get(n["id"], ()), key=lambda i: (i not in tied, i))
        level = (0 if s.id and s.id in decides else 1 if n["id"] in tied else 2 if tied & set(decides)
                 else 3 if s.shared(_title(n)) else 4 if decides else None)
        if n.get("status") == "active" and n["id"] not in gone and level is not None:
            why = "decides it" if level == 0 else s.why(n) if level in (1, 3) else f"decides {', '.join(decides[:2])}"
            ranked.append((level, -len(decides), -s.close(_title(n)), n["id"], f"{_short(_title(n))} ({why})"))
    return [f"- {nid}: {text}" for *_, nid, text in sorted(ranked)[:CAPS["decisions"]]]


def _ddrs(project: projects.Project, refs: set[str]) -> list[str]:
    from . import decisions
    if not (project.root / "records" / "ddr").is_dir():
        return []
    out = []
    for _, d in decisions.load(project.root):
        named = {str(i) for i in (d.get("links") or {}).get("items") or []} & refs
        if d.get("status") == "pending" and named:
            out.append(f"- pending: {d.get('id')}: {_short(d.get('title'))} (about {', '.join(sorted(named)[:2])})")
    return out[:CAPS["ddrs"]]


def _spec(s: _Subject, project: projects.Project) -> list[str]:
    """The four sections a brainstorm's spec has, and those each spec the item already has lacks: advice, on this line
    alone."""
    out = [f"- its sections, so that the reader finds them: {', '.join(SECTIONS)}"]
    for e in s.st.edges if s.id else []:
        node = s.st.nodes.get(str(e.get("to"))) or {}
        if e.get("from") == s.id and e.get("type") == "specified_by":
            missing = missing_sections(project.root, node)
            if missing is not None:
                said = f"no section for {', '.join(missing)}" if missing else "has the four"
                out.append(f"- {node['id']}: {said}")
    return out


def missing_sections(root: Path, node: dict) -> list[str] | None:
    """Those of :data:`SECTIONS` no heading of the spec's document names (one heading may name several), None when the
    document is not here. The words are looked for, not the exact title: « 7. Lessons applied, vision fit » has two."""
    from . import specs
    path = specs.doc_path(root, node)
    if path is None or not path.is_file():
        return None
    heads = re.findall(r"^#{1,6}\s+(.*)$", path.read_text(encoding="utf-8"), re.M)
    return [x for x in SECTIONS if x.lower() not in " ".join(heads).lower()]


def command(project: projects.Project, nid: str) -> str:
    """The command that prints an item's context, as the brief names it."""
    return f"python -m brain.speccontext {nid} --project {project.name}"


def brief_lines(project: projects.Project, node: dict, st: resume.Store, store: Path) -> list[str]:
    """The section ``brain brief`` adds for a brainstorm, [] for another item: never what stops a brief."""
    if not is_brainstorm(node):
        return []
    try:
        lines = build(project, node["id"], st, store).lines()[2:]
    except Exception as exc:  # noqa: BLE001 - the brief stands without it, and says so
        return [f"- not read ({type(exc).__name__}: {_short(exc, 100)}): {command(project, node['id'])}"]
    return [f"**{x[:-1]}**" if x and not x.startswith("- ") else x for x in lines]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m brain.speccontext", description="the context of a brainstorm: the "
                                 "lessons, the backlog, the features, the vision and the decisions on an item or words")
    ap.add_argument("subject", nargs="+", help="an item's id, or words")
    ap.add_argument("--project", help="a registered project (default: the one here)")
    ap.add_argument("--root", help="the repo that holds the store (default: the one here)")
    args = ap.parse_args(argv)
    root = paths.find_root(args.root)
    try:
        project = projects.get(args.project, args.root and root) if args.project else resume.project_for(root)
        print("\n".join(build(project, " ".join(args.subject)).lines()))
    except (graph.GraphError, graph._yaml().YAMLError, OSError, ValueError) as exc:
        print(f"speccontext: {_short(exc, 300)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")   # a Windows console's code page has no « nor …
    raise SystemExit(main())
