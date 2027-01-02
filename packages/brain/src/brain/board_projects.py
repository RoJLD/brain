"""The Projects tab (wi-brain-tui-projects-tab, PT-2; wi-brain-workspace-cockpit, WS-1 and WS-5): the scope tree with each
project's open counts and links, the links one row per pair of projects, and the portfolio by stage with each project's
packs, gates and records. Read from the scope tree (brain.scopes), the stores' edges whose other end another store holds
(brain.crossstore), the registry's lineage (brain.projectids) and the workspaces (brain.workspace); ``brain tui --once
--tab projects --view tree|links|portfolio`` prints them.

A link has a **tier**: ``declared`` (an edge a person or a command wrote, a lineage event of the registry) or ``derived``
(an edge of a generated file, ``edges/_generated_*.yaml``). Nothing is guessed from a name.

In an agent's session, a project of the personal sphere is not named here, nor counted (brain.agenda.unseen).
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from . import agenda, boards, config, crossstore, graph, projectids, projects, resume, scopes, status, typologies, workspace

TIERS = ("declared", "derived")
SHOWN = 12          # the edges a pair's evidence lists, and a tree's links
CORE_TYPES = {"WorkItem", "Milestone", "ADR", "Decision", "Feature", "Test", "CodeRef", "Doc", "Spec", "Rule", "Lesson",
              "Plugin", "Skill", "Hook", "McpServer", "Module", "DDR", "Action",
              "Setting", "Project", "Session", "Technology", "Workflow", "Concept", "Repo", "Idea"}   # what every project's graph holds


def _edges(store: Path) -> list[tuple[dict, str]]:
    out = []
    for f in [store / "edges.yaml", *graph.listing(store / "edges", "*.yaml")]:
        try:
            tier = "derived" if f.name.startswith("_generated") else "declared"
            out += [(e, tier) for e in graph.load_yaml_list(f) if isinstance(e, dict)]
        except (OSError, ValueError):   # a file another reader reports (brain check)
            continue
    return out


def links(projs: dict, scope: set[str], lineage: dict | None = None) -> list[dict]:
    """The links between two projects of ``projs`` one of which is in ``scope``: ``[{id, a, b, total, declared, derived,
    kinds: {type: n}, evidence: [line]}]``, the most linked pair first. ``lineage``: {project: its registry entry}."""
    ids = {n: {i for s in p.stores for i in crossstore._ids(s)} for n, p in projs.items()}
    holder: dict[str, str] = {}
    for n, held in ids.items():
        for i in held:
            holder.setdefault(i, n)
    pairs: dict[tuple, dict] = {}

    def add(a: str, b: str, kind: str, tier: str, line: str) -> None:
        if a == b or not {a, b} & scope:
            return
        row = pairs.setdefault(tuple(sorted((a, b))), {"kinds": Counter(), "tiers": Counter(), "evidence": []})
        row["kinds"][kind] += 1
        row["tiers"][tier] += 1
        row["evidence"].append((tier, line))
    for n, p in projs.items():
        for s in p.stores:
            for e, tier in _edges(s):
                ends = [str(e.get(k)) for k in ("from", "to") if e.get(k) is not None]
                far = next((x for x in ends if x not in ids[n] and x in holder), None)
                if far is not None:
                    add(n, holder[far], str(e.get("type") or "?"), tier, f"{e.get('from')} {e.get('type')} {e.get('to')}")
        for ev in projectids.lineage((lineage or {}).get(n)):
            kind = projectids.kind_of(ev)
            for other in projectids.targets(ev, kind):
                if other in projs:
                    add(n, other, kind, "declared", f"{n} {kind.replace('_', ' ')} {other} ({ev.get('at') or 'no date'})")
    rows = [{"id": f"{a}~{b}", "a": a, "b": b, "total": sum(r["tiers"].values()),
             **{t: r["tiers"].get(t, 0) for t in TIERS}, "kinds": dict(r["kinds"].most_common()),
             "evidence": [f"{line} [{tier}]" for tier, line in sorted(r["evidence"])]} for (a, b), r in pairs.items()]
    return sorted(rows, key=lambda r: (-r["total"], r["id"]))


def _seen(cp) -> dict:
    """The registry's projects this caller may name, on this machine."""
    without = agenda.unseen(cp.root)
    return {n: agenda.seen(p, without) for n, p in cp.choices.items() if n not in without.names and p.root.is_dir()}


def _scope(cp, hidden: frozenset[str]) -> str:
    return cp.scope if cp.every else ",".join(p.name for p in cp.projs if p.name not in hidden)


def _store(cp, p) -> resume.Store | None:
    """A project's graph as the caller may see it (``p`` from :func:`_seen`): the one the cockpit read, or read again when a
    store of its is left out."""
    whole = cp.choices.get(p.name)
    if p.name not in cp.stores or whole is None or list(p.stores) == list(projects.stores_of(whole)):
        return cp.stores.get(p.name)
    return status._store(p)


def _links(cp, projs: dict) -> list[dict]:
    """The links of the scope, kept while no store of the registry changed: the Tree and the Links share them."""
    from . import cockpit
    scope = {p.name for p in cp.found} & set(projs)
    files = [f for p in projs.values() for s in p.stores for sub in ("nodes", "edges") for f in cockpit._files(s / sub)]
    files += [s / "edges.yaml" for p in projs.values() for s in p.stores]
    files += [f for f in (projects.registry_file(cp.root),) if f]
    key = (tuple(sorted(scope)), cockpit.signature(files))
    if (cp.kept.get("links") or (None,))[0] != key:
        entries = {n: x.data for n, x in scopes.load(cp.root).nodes.items()}
        cp.kept["links"] = (key, links(projs, scope, entries))
    return cp.kept["links"][1]


def _counts(st: resume.Store | None) -> str:
    if st is None:
        return ""
    from . import cockpit
    open_ = [n for n in st.of_type("WorkItem") if n.get("status") in resume.WORK_OPEN]
    words = [f"{len(open_)} open"] if open_ else []
    urgent = sum(cockpit._priority(n) in ("P0", "P1") for n in open_)
    words += [f"{urgent} P0/P1"] if urgent else []
    pending = len(status.milestones(st)["pending"])
    words += [f"{pending} milestone{'s' if pending > 1 else ''}"] if pending else []
    return ", ".join(words)


def _link_node(row: dict, mine: str, key: str) -> dict:
    other = row["b"] if row["a"] == mine else row["a"]
    kinds = ", ".join(f"{n} {k}" for k, n in row["kinds"].items())
    return boards.node(f"{key}~{other}", "link", f"linked to {other}: {kinds}", tags=["declared"] if row["declared"] else [],
                       style="" if row["declared"] else "dim", id=row["id"],
                       detail=[["Link", [f"{row['a']} and {row['b']}", f"{row['declared']} declared, {row['derived']} "
                                         "derived"]], ["Edges", _cut(row["evidence"])]])


def _cut(lines: list[str]) -> list[str]:
    return lines[:SHOWN] + ([f"... {len(lines) - SHOWN} more"] if len(lines) > SHOWN else [])


def read_tree(cp) -> dict:
    """The scope tree: each container over what it holds, each project with its stage, its open counts (when its graph is
    in the scope) and its links under it, each link shown once, under the first of its two projects."""
    from . import cockpit
    projs, tree = _seen(cp), scopes.load(cp.root)
    hidden = agenda.unseen(cp.root).names
    rows, lang, drawn = _links(cp, projs), cockpit.lang(), set()
    scope = {p.name for p in cp.found}

    def one(nid: str) -> dict | None:
        n = tree.nodes[nid]
        if nid in hidden:
            return None
        kids = [x for c in tree.children(nid, archived=False) if (x := one(c))]
        if not n.is_project:
            held = [x for x in tree.projects_under(nid, False) if x in scope - hidden]
            return boards.node(f"scope:{nid}", "container", f"{nid}  {tree.label(n.type, lang)}  {len(held)} project"
                               f"{'s' if len(held) != 1 else ''}", kids, style="head", id=nid) if kids else None
        if nid not in scope:
            return None
        mine = [r for r in rows if nid in (r["a"], r["b"])]
        fresh = [r for r in mine if r["id"] not in drawn]
        drawn.update(r["id"] for r in fresh)
        p = projs.get(nid)
        words = [nid, tree.label(n.type, lang) if n.type else "", str((p.lifecycle or {}).get("stage") or "") if p else "",
                 _counts(_store(cp, p) if p else None), f"{len(mine)} link{'s' if len(mine) > 1 else ''}" if mine else ""]
        return boards.node(f"scope:{nid}", "project", "  ".join(w for w in words if w),
                           [*kids, *(_link_node(r, nid, f"scope:{nid}") for r in fresh)], id=nid, fold=not kids,
                           tags=["declared"] if any(r["declared"] for r in mine) else [], detail=_portfolio_detail(
                               portfolio_row(cp, p)) if p else None)
    nodes = [x for c in tree.children(scopes.GLOBAL, archived=False) if (x := one(c))]
    known = {n["id"] for top in nodes for n, _ in boards.walk([top]) if n["kind"] == "project"}
    nodes += [boards.node(f"scope:{n}", "project", f"{n}  {_counts(_store(cp, projs[n]) if n in projs else cp.stores.get(n))}", id=n)   # a folder not registered
              for n in sorted(scope - known - hidden)]
    return {"projects": [{"project": _scope(cp, hidden), "trees": {"tree": nodes}}], "count": len(scope - hidden), "links": len(rows)}


def read_links(cp) -> dict:
    return {"projects": [{"project": _scope(cp, agenda.unseen(cp.root).names), "rows": _links(cp, _seen(cp))}]}


# --- the portfolio ---

def portfolio_row(cp, p) -> dict:
    """A project's row: its stage and kinds as declared, its packs as its workspace takes them, its counts, what gates its
    open items, and the records its graph holds beyond every project's own types."""
    st = _store(cp, p)
    row = {"id": p.name, "project": p.name, "stage": str((p.lifecycle or {}).get("stage") or ""),
           "kinds": [str(k) for k in (p.lifecycle or {}).get("typologies") or []], "packs": [], "banner": "", "why": "",
           "open": None, "pending": None, "gates": [], "records": {}}
    try:
        doc, _ = workspace.cached(cp.root, p, keep=False)
        row.update(packs=[{"id": x["id"], "why": x["why"]} for x in doc.get("packs") or []], banner=workspace.banner(doc),
                   notes=list(doc.get("notes") or []))
    except Exception as exc:  # noqa: BLE001 - a workspace that cannot be resolved is said on its row, the others stay
        row["why"] = f"workspace not read: {type(exc).__name__}: {exc}"
    if st is None:
        return row
    open_ = {n["id"] for n in st.of_type("WorkItem") if n.get("status") in resume.WORK_OPEN}
    gates: dict[str, int] = {}
    for e in st.edges:
        if e.get("type") == "gated_by" and e.get("from") in open_ and not _settled(st, str(e.get("to"))):
            gates[str(e["to"])] = gates.get(str(e["to"]), 0) + 1
    types = Counter(str(n.get("type")) for n in st.nodes.values() if n.get("type") not in CORE_TYPES)
    row.update(open=len(open_), pending=len(status.milestones(st)["pending"]), records=dict(types.most_common()),
               gates=[f"{g}: holds {n} open item{'s' if n > 1 else ''}"
                      for g, n in sorted(gates.items(), key=lambda x: (-x[1], x[0]))])
    return row


def _settled(st: resume.Store, nid: str) -> bool:
    from . import chain
    return not chain.unmet([nid], st.status, st.type)


def read_portfolio(cp) -> dict:
    """{projects: [{project, rows}], stages}: one row per project of the scope, by the catalogue's order of stages."""
    without = agenda.unseen(cp.root)
    stages = list(typologies.load(config.load(cp.root)).stages)
    return {"projects": [{"project": p.name, "rows": [{**portfolio_row(cp, p), "rank": stages.index(s) if (
        s := str((p.lifecycle or {}).get("stage") or "")) in stages else len(stages)}]}
        for p in (agenda.seen(x, without) for x in cp.found if x.name not in without.names)], "stages": stages}


def _portfolio_cells(r: dict) -> tuple:
    return tuple(map(boards.cell, (r["stage"], r["project"], r["kinds"], r["open"], r["pending"], len(r["gates"]),
                                   sum(r["records"].values()), [x["id"] for x in r["packs"]])))


def _portfolio_detail(r: dict) -> list:
    return [["Workspace", [r["banner"] or r["why"]]], ["Packs", [f"{x['id']}: {x['why']}" for x in r["packs"]]],
            ["Gates: what holds its open items", _cut(r["gates"])],
            ["Records beyond the common types", [f"{n} {t}" for t, n in r["records"].items()]],
            ["Notes", r.get("notes") or []]]


def _portfolio_heading(d: dict) -> str:
    rows = [r for g in d["projects"] for r in g["rows"]]
    by = Counter(r["stage"] or "no stage" for r in rows)
    order = [*d["stages"], "no stage"]
    return ", ".join([str(len(rows))] + [f"{by[s]} {s}" for s in sorted(by, key=lambda s: order.index(s) if s in order
                                                                        else len(order))])


BOARDS = (
    boards.Tree("ptree", {"en": "Projects", "fr": "Projets"}, read_tree, "graph",
                {"what": "The scope tree: each container over what it holds, each project with its type, its stage, its open "
                         "items, pending milestones and links; under it, its links to other projects, each pair shown once. A "
                         "link derived by a command is dim. Keys: f the declared links, ←/→ fold, Enter the project's "
                         "workspace or the link's edges.",
                 "from": "brain.scopes, the edges between stores, the registry's lineage",
                 "read": "when a graph file changes, while this view is shown",
                 "detail": "brain scopes; brain tui --once --tab projects --view tree"},
                "No project in {scope}", axes={"tree": "container > project > link"}, only=("declared",),
                heading=lambda d: f"{d.get('count', 0)}, {d.get('links', 0)} linked pairs"),
    boards.Table("plinks", {"en": "Links", "fr": "Liens"}, read_links, "graph",
                 ("Links", "Declared", "Derived", "From", "To", "Kinds"),
                 lambda r: (str(r["total"]), str(r["declared"]), str(r["derived"]), r["a"], r["b"],
                            ", ".join(f"{n} {k}" for k, n in r["kinds"].items())),
                 {"links": lambda r: (-r["total"], r["id"]), "declared": lambda r: (-r["declared"], -r["total"]),
                  "name": lambda r: r["id"]},
                 {"what": "One row per pair of projects that are linked: how many edges between their graphs, declared (written "
                          "by a person or a command) or derived (a generated file), and of which kinds. Enter: the edges.",
                  "from": "the stores' edges whose other end another project's store holds, and the registry's lineage",
                  "read": "when a graph file changes, while this view is shown",
                  "detail": "brain tui --once --tab projects --view links"},
                 "No link between two projects of {scope}", "Kinds",
                 filters={"tier": (boards.ALL, *TIERS)}, keep={"tier": lambda r, v: bool(r[v])},
                 sort_columns={"Links": "links", "Declared": "declared", "From": "name"},
                 detail=lambda r: [["Link", [f"{r['a']} and {r['b']}"]], ["Edges", r["evidence"]]]),
    boards.Table("portfolio", {"en": "Portfolio", "fr": "Portefeuille"}, read_portfolio, "graph",
                 ("Stage", "Project", "Kinds", "Open", "Milestones", "Gates", "Records", "Packs"), _portfolio_cells,
                 {"stage": lambda r: (r["rank"], r["project"]), "open": lambda r: -(r["open"] or 0),
                  "gates": lambda r: -len(r["gates"]), "project": lambda r: r["project"]},
                 {"what": "The scope's projects by stage: kinds, open items, pending milestones, gates (what holds an open "
                          "item: a decision, another item), the records its graph holds beyond the types every project "
                          "has (requirements, claims, assumptions...), and the packs its workspace takes. Enter: each "
                          "pack with why, each gate, the records by type.",
                  "from": "projects.yaml's lifecycle, the workspaces (brain.workspace) and the graphs",
                  "read": "when a graph file changes, while this view is shown", "detail": "brain workspace --explain"},
                 "No project in {scope}", "Packs", sort_columns={"Stage": "stage", "Open": "open", "Gates": "gates",
                                                                 "Project": "project"},
                 heading=_portfolio_heading, detail=_portfolio_detail),
)
