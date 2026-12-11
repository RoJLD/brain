"""The cockpit's Graphs tab (wi-brain-tui-graphs-tab; its name and place by PREM-6, ADR of 2026-11-22: « brain graphs
and a Graphs tab after Features »): one row per graph layer or external graph that ``brain graphs --json`` lists, a
row's detail with its counts, freshness, the commands that write and regenerate it and what reads it. The standard
library only: brain.cockpit reads the registry and keeps the rows, brain.tui draws them, brain.detail shows a row.

The rows come from the registry's JSON (``brain graphs --json``, v 1, docs/graphs.md; brain.graphs ``registry``), read
as a reader of a public contract: a key it does not know is kept, a kind, mode or state it does not know is shown as
it is. Per project in scope (``--all`` when the cockpit's scope is every project, so the projects the brain only reads
come with their pinned documentation graphs):

- **layer**: each layer of each store and overlay (``<store> · <layer>``), its nodes, edges, mode, the last commit of
  its files and its readers;
- **store**: a store that cannot be read or is not there (its error), which holds no layer to show, or one read in
  part (a file left out, its schema), beside its layers;
- **code index**: each repo and backend of the project's ``code_index:``, with its state as ``brain index`` says it;
- **docgraph**: each documentation graph under the project's ``docgraph/`` (a pinned copy under its read project);
  one of the project's own that names the commit it describes is read against its checkout's head (``read``, as the
  atlas does): ``stale`` behind it.

A row's state, in the atlas's words where the registry gives no state of its own (``STATES``, spec graph atlas
§3.4): a layer is ``current`` when its files are committed (with ``uncommitted`` changes noted), ``unknown`` when they
are not in git or never committed; a store that cannot be read is ``unreadable``, one not there ``missing``; a code
index keeps ``brain index``'s word (OK, STALE, NOT INDEXED, ERROR); a documentation graph is ``ok`` when it reads,
``unreadable`` when not. A ``state`` the JSON gives itself (a ``freshness.state``, as the atlas writes it) wins and is
shown as it is. ``level`` maps a state to the cockpit's colours: a stale one in the warning colour, an error in the
critical one, a state this module does not know in the neutral one (no colour).

Searching inside the graphs (their nodes' ids, types, titles and props' text) is the tab's query line, PREM-8 (spec
decision premises §8.4): ``brain graphs search`` (wi-brain-graphs-search, brain.graphsearch). ``query_line`` says the
command a query runs; ``hits`` runs it in this process for the cockpit's scope (its v 1 document, as ``--json``
prints it), ``HIT_COLUMNS``, ``hit_cells`` and ``hits_heading`` draw its hits as a table (brain.tui_graphsearch, the
tab's ``n`` or Enter in the bar's search); the tab's ``/`` still filters the rows.
"""

from __future__ import annotations

V = 1   # the registry's JSON this module reads (brain graphs --json v 1); a later v is read as far as its keys go
KINDS = ("layer", "store", "code index", "docgraph")
# the states a row may show, in the order the state sort puts them: what needs a look first (the atlas's STATES, then
# brain index's words, then a documentation graph's)
STATES = ("unreadable", "ERROR", "stale", "STALE", "NOT INDEXED", "missing", "unknown", "current", "OK", "ok")
LEVELS = {"unreadable": "critical", "ERROR": "critical", "stale": "warn", "STALE": "warn", "NOT INDEXED": "warn",
          "missing": "unknown", "unknown": "unknown", "current": "ok", "OK": "ok", "ok": "ok"}
NOT_A_STORE = "no schema.yaml or no nodes/"   # the start of brain.graphs' error for a store that is not there
QUERY_LINE = {"command": "brain graphs search", "item": "wi-brain-graphs-search",
              "usage": "brain graphs search WORDS [--layer L] [--project P | --all] [--json] (PREM-8)"}
HIT_COLUMNS = ("Score", "Project", "Layer", "Type", "Id", "Title")
COCKPIT_WAIT = 5.0   # seconds the query line waits for another search's lock on the index: never holds up a quit
BUSY_ROW = "busy: another search holds the index; try again"
SEP = " · "


def _list(value) -> list:
    return list(value) if isinstance(value, (list, tuple)) else []


def _dicts(value) -> list[dict]:
    """The mappings of a list, anything else left out (a later or broken registry: no row, no crash)."""
    return [x for x in _list(value) if isinstance(x, dict)]


def _int(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def one(text) -> str:
    """A value on one line: its newlines and runs of spaces made one space."""
    return " ".join(str(text if text is not None else "").split())


def level(state: str) -> str:
    """The colour class of a state: ``ok``, ``warn`` (stale), ``critical`` (an error), ``unknown``; '' for a state this
    module does not know (shown as it is, in the neutral colour)."""
    return LEVELS.get(state, "")


def attention(state: str) -> bool:
    """A state that wants a look: stale or an error."""
    return level(state) in ("warn", "critical")


# --- the rows ---------------------------------------------------------------------------------------------------------

def layer_state(la: dict) -> tuple[str, str]:
    """A layer's state and why, from its freshness (``{commit, day, uncommitted}``; a ``state`` of its own wins)."""
    f = la.get("freshness")
    if isinstance(f, dict) and isinstance(f.get("state"), str) and f["state"]:
        return f["state"], one(f.get("reason") or "")
    if not isinstance(f, dict):
        return "unknown", "not in a git checkout"
    note = "; uncommitted changes" if f.get("uncommitted") else ""
    if not f.get("commit"):
        return "unknown", "never committed" + note
    said = {"generated": "last regenerated", "mixed": "last written or regenerated"}.get(str(la.get("mode")),
                                                                                        "last written")
    return "current", f"{said} {f.get('day') or '?'} ({f['commit']}){note}"


def store_state(s: dict, found: bool) -> tuple[str, str]:
    """A store that holds no layer to show: missing (no root, not a store) or unreadable (its error)."""
    error = one(s.get("error") or "")
    if not found:
        return "missing", "the project's root is not on this machine"
    if error.startswith(NOT_A_STORE):
        return "missing", error
    if error:
        return "unreadable", error
    return "unknown", "holds no node or edge file"


def _changed(f) -> tuple[str, str, bool]:
    if not isinstance(f, dict):
        return "", "", False
    return str(f.get("day") or ""), str(f.get("commit") or ""), bool(f.get("uncommitted"))


def _layer_row(p: dict, s: dict, la: dict, sources: list) -> dict:
    store, name = str(s.get("path") or ""), la.get("name")
    state, why = layer_state(la)
    day, commit, dirty = _changed(la.get("freshness"))
    gen = one(la.get("generator") or "")
    return {"id": f"{store}#{name or '-'}", "kind": "layer", "graph": f"{store}{SEP}{name or '(no layer)'}",
            "store": store, "layer": name, "title": one(la.get("title") or ""), "state": state, "why": why,
            "nodes": _int(la.get("nodes")), "edges": _int(la.get("edge_count")), "mode": str(la.get("mode") or ""),
            "day": day, "commit": commit, "uncommitted": dirty, "read_only": bool(s.get("read_only")),
            "version": la.get("version"), "catalogue_version": la.get("catalogue_version"),
            "catalogue": bool(la.get("catalogue")),
            "types": dict(la["types"]) if isinstance(la.get("types"), dict) else {},
            "edge_types": dict(la.get("edges") or {}) if isinstance(la.get("edges"), dict) else {},
            "files": len(_list(la.get("files"))), "writes": _list(la.get("query")),
            "regenerate": [gen] if gen else [], "impact": _list(la.get("impact")), "read_by": _list(la.get("read_by")),
            "planned": _dicts(s.get("planned")), "sources": sources}


def _store_row(p: dict, s: dict) -> dict:
    store = str(s.get("path") or "")
    state, why = store_state(s, bool(p.get("found")))
    return {"id": f"{store}#", "kind": "store", "graph": store, "store": store, "layer": None, "title": "",
            "state": state, "why": why, "nodes": _int(s.get("nodes")), "edges": _int(s.get("edges")), "mode": "",
            "day": "", "commit": "", "uncommitted": False, "read_only": bool(s.get("read_only")), "writes": [],
            "regenerate": [], "impact": [], "read_by": [], "planned": [], "sources": []}


def _code_row(c: dict) -> dict:
    repo, backend = str(c.get("repo") or ""), str(c.get("backend") or "")
    flag = f" --backend {backend}" if backend and backend != "gitnexus" else ""
    return {"id": f"code:{repo or '-'}@{backend or '-'}", "kind": "code index",
            "graph": f"{repo or '(declarations)'}{SEP}{backend or '-'}", "repo": repo, "backend": backend,
            "title": "", "state": str(c.get("state") or "unknown"), "why": one(c.get("why") or ""), "nodes": None,
            "edges": None, "mode": str(c.get("kind") or "federated"), "day": "", "commit": "", "uncommitted": False,
            "read_only": False, "writes": [], "regenerate": [f"brain index {repo}{flag}"] if repo else [],
            "impact": _list(c.get("impact")), "query": _list(c.get("query")), "read_by": _list(c.get("read_by")),
            "planned": [], "sources": []}


def docgraph_state(d: dict) -> tuple[str, str]:
    """A documentation graph's state and why: ``unreadable`` with its error; its ``freshness.state`` when it has one
    (``read`` sets it against its head); else ``ok``, pinned or describing its commit."""
    if not d.get("ok"):
        return "unreadable", one(d.get("error") or "")
    ref, f = str(d.get("ref") or ""), d.get("freshness")
    why = f"pinned at {ref[:12]}" if d.get("read_only") and ref else f"describes {ref[:12]}" if ref else ""
    if isinstance(f, dict) and isinstance(f.get("state"), str) and f["state"]:
        return f["state"], one(f.get("reason") or why)
    return "ok", why


def _docgraph_regen(name: str, path: str, pinned: bool) -> list[str]:
    if pinned:
        return [f"brain docgraph pin {name} --from CLONE --ref REF --file PATH"]
    return [f"brain docgraph validate {path}"] if path else []


def _docgraph_row(d: dict) -> dict:
    name, path = str(d.get("name") or ""), str(d.get("path") or "")
    ro, ref = bool(d.get("read_only")), str(d.get("ref") or "")
    state, why = docgraph_state(d)
    regen = _docgraph_regen(name, path, ro)
    return {"id": f"docgraph:{name or path}", "kind": "docgraph", "graph": name or path, "path": path, "title": "",
            "state": state, "why": why, "nodes": _int(d.get("nodes")), "edges": _int(d.get("edges")),
            "mode": str(d.get("kind") or "federated"), "day": "", "commit": ref[:12], "uncommitted": False,
            "read_only": ro, "writes": [], "regenerate": regen, "impact": [], "read_by": _list(d.get("read_by")),
            "planned": [], "sources": []}


def project_rows(p: dict) -> list[dict]:
    """One project's rows, in the registry's order: its stores' layers (a store with none: the store), its code index,
    its documentation graphs."""
    sources = _dicts(p.get("sources"))
    out = []
    for s in _dicts(p.get("stores")):
        layers = _dicts(s.get("layers"))
        out += [_layer_row(p, s, la, sources) for la in layers]
        if not layers or s.get("error"):   # a store read in part (a file left out, its schema): its error on a row
            out.append(_store_row(p, s))
    out += [_code_row(c) for c in _dicts(p.get("code_index"))] + [_docgraph_row(d) for d in _dicts(p.get("docgraph"))]
    access = str(p.get("access") or "write")
    return [{**r, "access": access} for r in out]


def panel(reg: dict) -> dict:
    """The cockpit's graphs panel from the registry's JSON: ``{v, scope, projects: [{project, title, access, found,
    rows}]}``, every project in it, those with no row too (the heading counts them)."""
    groups = _dicts(reg.get("projects"))
    return {"v": reg.get("v"), "scope": reg.get("scope"),
            "projects": [{"project": str(p.get("name") or ""), "title": one(p.get("title") or ""),
                          "access": str(p.get("access") or "write"), "found": bool(p.get("found")),
                          "rows": project_rows(p)} for p in groups]}


def read(root, projs: list, every: bool) -> dict:
    """The graphs panel of ``projs`` (every registered project, then those the brain only reads, with ``every``), as
    ``brain graphs --json`` lists them (brain.graphs ``registry``: zero token, git read only, nothing written)."""
    from . import graphs
    reg = graphs.registry(root, list(projs), every)
    for p in _dicts(reg.get("projects")):
        for d in _dicts(p.get("docgraph")):
            _docgraph_fresh(d, p.get("root"))
    return panel(reg)


def _docgraph_fresh(d: dict, root) -> None:
    """A project's own documentation graph that names the commit it describes, against its checkout's head (the
    atlas's reading, brain.atlas): ``current`` at the head, ``stale`` behind it, ``unknown`` off its history; its
    ``freshness`` set in place. A pinned copy, one that names no commit or does not read is left as it is."""
    ref = str(d.get("ref") or "")
    if not (d.get("ok") and ref and root) or d.get("read_only") or "freshness" in d:
        return
    from pathlib import Path

    from . import atlas
    state, reason = atlas._against_head(Path(root), ref)
    d["freshness"] = {"state": state, "reason": reason, "commit": ref}


# --- the cells and the text -----------------------------------------------------------------------------------------

COLUMNS = ("State", "Project", "Kind", "Graph", "Nodes", "Edges", "Changed", "Read by")
EXTRA_COLUMNS = ("Mode", "Version", "Why")
SORTS = ("project", "state", "kind", "nodes", "changed")
FILTERS = {"kind": ("all", *KINDS), "state": ("all", "attention")}
SORT_COLUMNS = {"State": "state", "Project": "project", "Kind": "kind", "Nodes": "nodes", "Changed": "changed"}


def _rank(seq: tuple, value: str) -> int:
    return seq.index(value) if value in seq else len(seq)


SORT_KEYS = {
    "project": lambda r: (r["project"], _rank(KINDS, r["kind"])),   # the registry's order within a project
    "state": lambda r: (_rank(STATES, r["state"]), r["project"]),
    "kind": lambda r: (_rank(KINDS, r["kind"]), r["project"]),
    "nodes": lambda r: (r.get("nodes") is None, -(r.get("nodes") or 0)),
    "changed": lambda r: (not r.get("day"), r.get("day") or "", r["project"]),   # the oldest first, no day last
}


def keep(r: dict, view: dict) -> bool:
    """The view's filters: the row's kind; ``attention``: stale or an error."""
    return (view.get("kind", "all") in ("all", r["kind"])
            and (view.get("state", "all") == "all" or attention(r["state"])))


def haystack(r: dict) -> str:
    """What the cockpit's search looks in: the row's project, kind, graph, title, state, why and readers."""
    return " ".join([r["project"], r["kind"], r["graph"], r.get("title") or "", r["state"], r.get("why") or "",
                     *map(str, r.get("read_by") or ())]).lower()


def _count(n) -> str:
    return f"{n:,}".replace(",", " ") if isinstance(n, int) else "-"


def changed_text(r: dict) -> str:
    """The last commit's day (a documentation graph: the commit it describes), ``*`` for uncommitted changes."""
    text = r.get("day") or (r.get("commit") if r["kind"] == "docgraph" else "") or "-"
    return text + (" *" if r.get("uncommitted") else "")


def readers_text(r: dict, most: int = 2) -> str:
    rb = [str(x) for x in r.get("read_by") or ()]
    return ", ".join(rb[:most]) + (f" +{len(rb) - most}" if len(rb) > most else "") if rb else "-"


def _version_text(r: dict) -> str:
    if r["kind"] != "layer":
        return "-"
    if r.get("version") is not None:
        return f"v{r['version']}"
    return f"(catalogue v{r['catalogue_version']})" if r.get("catalogue_version") is not None else "-"


def cells(r: dict) -> tuple[str, ...]:
    """A row's cells, ``COLUMNS`` then ``EXTRA_COLUMNS``."""
    graph = r["graph"] + (" (read only)" if r.get("read_only") else "")
    return (r["state"], r["project"], r["kind"], graph, _count(r.get("nodes")), _count(r.get("edges")),
            changed_text(r), readers_text(r), r.get("mode") or "-", _version_text(r), r.get("why") or "")


def heading(panel_: dict | None, title: str = "Graphs") -> str:
    """The panel's title: rows, projects, and how many want a look."""
    if panel_ is None:
        return f"{title}: not probed yet"
    groups = panel_.get("projects") or []
    rows = [r for g in groups for r in g.get("rows") or []]
    look = sum(1 for r in rows if attention(r["state"]))
    scope = " (--all)" if panel_.get("scope") == "all" else ""
    return (f"{title}: {len(rows)} graph(s) in {len(groups)} project(s){scope}"
            + (f", {look} to look at" if look else ""))


# --- a row's detail ---------------------------------------------------------------------------------------------------

def _types(d: dict, most: int = 12) -> str:
    items = sorted(((str(k), v) for k, v in d.items() if isinstance(v, int)), key=lambda kv: (-kv[1], kv[0]))
    text = ", ".join(f"{k} {_count(v)}" for k, v in items[:most])
    return text + (f", +{len(items) - most} more" if len(items) > most else "")


def _what(r: dict) -> list[str]:
    out = [f"{r['kind']} of {r['project']}" + (" (read only)" if r.get("read_only") else "")
           + (f": {r['title']}" if r.get("title") else "")]
    if r["kind"] == "layer":
        out.append(f"mode {r.get('mode') or '-'}, version {_version_text(r)}"
                   + (", a catalogue layer" if r.get("catalogue") else ", the store's own"))
    return out


def _counts(r: dict) -> list[str]:
    out = [f"{_count(r.get('nodes'))} node(s), {_count(r.get('edges'))} edge(s)"]
    out += [f"node types: {_types(r['types'])}"] if r.get("types") else []
    out += [f"edge types: {_types(r['edge_types'])}"] if r.get("edge_types") else []
    return out + ([f"{r['files']} file(s)"] if r.get("files") else [])


def _freshness(r: dict) -> list[str]:
    return [r["state"] + (f": {r['why']}" if r.get("why") else "")] + (
        ["uncommitted changes in its files"] if r.get("uncommitted") else [])


def _planned(r: dict) -> list[str]:
    """The catalogue's layers the row's store lacks, and the command that adds one."""
    if not r.get("planned"):
        return []
    add = str(r["planned"][0].get("add") or "")
    return [", ".join(str(x.get("name")) for x in r["planned"])] + (
        [f"added by {add.rsplit(' ', 1)[0]} NAME"] if add else [])


def _sources(r: dict) -> list[str]:
    """A generated layer's project sources (what brain sync reads beside the graph)."""
    if r.get("mode") not in ("generated", "mixed"):
        return []
    return [f"{s.get('name')}: {', '.join(map(str, _list(s.get('paths')))) or 'inline'}"
            + ("" if s.get("exists") else " (missing)") for s in r.get("sources") or []]


def detail(r: dict) -> tuple[str, list[tuple[str, list[str]]]]:
    """A row's detail: its title and sections (heading, lines), as brain.detail shows them (a section with no line
    left out there)."""
    return f"{r['project']}{SEP}{r['graph']}", [
        ("What", _what(r)), ("Counts", _counts(r)), ("Freshness", _freshness(r)),
        ("Written by", list(r.get("writes") or []) or ["-"]),
        ("Regenerated by", list(r.get("regenerate") or []) or ["- (written by commands only)"]),
        ("Queried by", list(r.get("query") or [])), ("Impact", list(r.get("impact") or [])),
        ("Read by", list(r.get("read_by") or []) or ["- (no engine command reads it yet)"]),
        ("In the catalogue, not in this store", _planned(r)),
        ("The project's sources beside the graph", _sources(r)),
        ("From", [_source_command(r)])]


def _source_command(r: dict) -> str:
    """The command that lists the row: a project the brain only reads has no --project of its own, --all holds it."""
    scope = "--all" if r.get("access") == "read" else f"--project {r['project']}"
    return f"brain graphs {scope} --json (docs/graphs.md)"


def query_line(words: str, every: bool = False, project: str = "") -> list[str] | None:
    """The tab's query line (PREM-8): the command that searches inside every graph of the scope for ``words``
    (``QUERY_LINE``: ``brain graphs search``, wi-brain-graphs-search), ``--all`` or ``--project`` as the scope says;
    None for a line with no word."""
    command = QUERY_LINE["command"]
    if not (command and words.strip()):
        return None
    scope = ["--all"] if every else ["--project", project] if project else []
    return [*command.split(), *words.split(), *scope]


def hits(root, projs: list, every: bool, words: str, limit: int | None = None) -> dict:
    """The query line's hits for ``words`` in the stores of ``projs`` (``every``: the scope is every project), as
    ``brain graphs search --json`` prints them (brain.graphsearch, v 1: zero token, its local index refreshed for the
    stores that changed). Raises ValueError for a line with no word."""
    from . import graphsearch
    return graphsearch.search(root, list(projs), words, every=every,
                              limit=limit if limit is not None else graphsearch.LIMIT, wait=COCKPIT_WAIT)


def hit_cells(h: dict) -> tuple[str, ...]:
    """A hit's cells, ``HIT_COLUMNS``; a key the v 1 document lacks is shown as -."""
    score = h.get("score")
    return (f"{score:.2f}" if isinstance(score, (int, float)) and not isinstance(score, bool) else "-",
            one(h.get("project") or "-"), one(h.get("layer") or "(no layer)"), one(h.get("type") or "-"),
            one(h.get("id") or "-"), one(h.get("title") or ""))


def hits_heading(doc: dict | None) -> str:
    """The hits table's title: how many, for what, how ranked, and the notice when the search is a plain scan."""
    if doc is None:
        return "Search inside the graphs: type words, Enter"
    stores = len(_dicts(doc.get("stores")))
    rank = "bm25" if doc.get("engine") == "fts5" else "plain scan"
    head = f"{len(_dicts(doc.get('hits')))} hit(s) for « {one(doc.get('query'))} » in {stores} store(s) ({rank})"
    left = len(_dicts(doc.get("skipped")))
    return head + (f", {left} store(s) left out" if left else "")


def hit_detail(h: dict) -> list[str]:
    """What the line under the hits says of the one selected: its store, snippet and the command that opens it."""
    out = [f"{one(h.get('project'))} {one(h.get('store'))} · {one(h.get('layer') or '(no layer)')}"]
    if h.get("snippet"):
        out.append(one(h["snippet"]))
    return out + ([one(h["open"])] if h.get("open") else [])

