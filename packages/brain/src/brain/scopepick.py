"""The cockpit's scope selector as data (wi-brain-tui-scope-selector, SCOPE-7; docs/cockpit.md): the scope tree with
Global at its root, each node's type and its counts in words, aggregated over what it holds; ``brain scopes --counts``
prints the same. And what a scope remembered by id shows once its node is archived or renamed.

Each project counts once, under its own place; a shortcut (``also_under``) is shown with an arrow and counts nothing. In an
agent's session, a project of the personal sphere is not named here, nor counted (brain.agenda.unseen).
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import agenda, boards, resume, scopes, status

WORDS = (("p0", "P0"), ("p1", "P1"), ("decisions", "to decide"), ("alerts", "alerts"))
COST_DAYS = 7
TITLE = 44       # a title longer is cut: the counts after it stay in sight (i says it whole)


def count(st: resume.Store) -> Counter:
    """A project's open items, its P0 and P1 ones, and the decisions that wait for the owner."""
    from . import cockpit
    open_ = [n for n in st.of_type("WorkItem") if n.get("status") in resume.WORK_OPEN]
    by = Counter(cockpit._priority(n) for n in open_)
    waits = [n for n in st.of_type("DDR") if n.get("status") == "pending"]
    return Counter(open=len(open_), p0=by["P0"], p1=by["P1"], decisions=len(waits))


def costs(projs: list, root: Path | None, now: datetime | None = None) -> dict[str, float]:
    """{project: what its sessions of the last 7 days cost at API prices}, from the ledger as it is (nothing scanned)."""
    from . import cost
    today = (now or datetime.now(timezone.utc)).date()
    out: Counter = Counter()
    for r in cost.load(projs, root, refresh=False).window((today - timedelta(days=COST_DAYS)).isoformat(),
                                                         (today + timedelta(days=1)).isoformat()):
        out[r["project"]] += r.get("cost") or 0.0
    return dict(out)


def counts(cp) -> dict[str, Counter]:
    """{project: its counts}, for every project of the registry on this machine; a graph is read again only when its files
    changed (``cp.kept``), an unreadable one has no count."""
    from . import cockpit
    kept = cp.kept.setdefault("scope_counts", {})
    hidden = agenda.unseen(cp.root).names
    here = {n: p for n, p in cp.choices.items() if p is not None and n not in hidden and p.root.is_dir()}
    out = {}
    for n, p in here.items():
        key = cockpit.signature([f for s in p.stores for f in cockpit._files(s / "nodes")])
        if kept.get(n, (None,))[0] != key:
            try:
                kept[n] = (key, count(cp.stores.get(n) or status._store(p)))
            except (OSError, ValueError):
                continue
        c = Counter(kept[n][1])
        c["alerts"] = ((cp.probes.get(n) or {}).get("alerts") or {}).get("open") or 0
        out[n] = c
    try:
        for n, usd in costs(list(here.values()), cp.root).items():
            if n in out:
                out[n]["usd"] = usd
    except Exception:  # noqa: BLE001 - a ledger that cannot be read: no cost is said, the tree stays
        pass
    return out


def said(c: Counter) -> str:
    """The counts in words: « 41 open, 2 P0, 5 P1, 3 to decide, 1 alerts, $12 in 7 days »; nothing for a zero."""
    words = [f"{c['open']} open"] if c["open"] else []
    words += [f"{c[k]} {w}" for k, w in WORDS if c[k]]
    return ", ".join(words + ([f"${c['usd']:,.0f} in {COST_DAYS} days"] if round(c["usd"]) else []))


def nodes(tree: scopes.Tree, per: dict[str, Counter], choices: dict, lang: str = "en", archived: bool = False,
          hidden: set[str] = frozenset()) -> list[dict]:
    """The selector's tree: Global over each node (brain.boards' nodes); ``archived`` shows those put away too. A node
    with nothing this brain can show under it (a mount, a project read elsewhere) is dim and cannot be chosen."""
    shortcuts: dict[str, list[str]] = {}
    for n in tree.nodes.values():
        for a in (n.data.get("also_under") or []) if n.kind == "container" else []:
            shortcuts.setdefault(str(a), []).append(n.id)

    def total(ids) -> Counter:
        return sum((per[i] for i in ids if i in per), Counter())

    def one(nid: str) -> dict | None:
        n = tree.nodes[nid]
        if nid in hidden:
            return None
        under = [x for x in tree.projects_under(nid, archived) if x in choices and x not in hidden]
        kids = [x for c in tree.children(nid, archived) if (x := one(c))]
        kids += [boards.node(f"scope:{nid}>{x}", "shortcut", f"-> {x}  (shortcut; its place is {tree.path(x)})", id=x,
                             style="dim") for x in shortcuts.get(nid, []) if x in tree.nodes]
        title = n.title if len(n.title or "") <= TITLE else n.title[:TITLE - 3].rstrip(" ,:;(") + "..."
        name = f"{nid}  {title}" if title and title != nid else nid
        words = [name, tree.label(n.type, lang) if n.type else "",
                 str((n.data.get("lifecycle") or {}).get("stage") or "") if isinstance(n.data.get("lifecycle"), dict) else "",
                 f"{len(under)} project{'s' if len(under) != 1 else ''}" if not n.is_project or len(under) > 1 else "",
                 said(total(under)), "archived" if n.status == "archived" else ""]
        return boards.node(f"scope:{nid}", "project" if n.is_project else "container", "  ".join(w for w in words if w), kids,
                           style="dim" if not under else "" if n.is_project else "head", id=nid, chosen=bool(under))
    tops = [x for c in tree.children(scopes.GLOBAL, archived) if (x := one(c))]
    loose = [n for n in choices if n not in tree.nodes and n not in hidden]   # a folder not registered
    tops += [boards.node(f"scope:{n}", "project", "  ".join(w for w in (n, said(total([n]))) if w), id=n, chosen=True)
             for n in loose]
    seen = [n for n in choices if n not in hidden]
    return [boards.node("scope:global", "global", f"Global  {len(seen)} project{'s' if len(seen) != 1 else ''}  "
                        f"{said(total(seen))}".rstrip(), tops, style="head", id=scopes.GLOBAL, chosen=True)]


def crumbs(tree: scopes.Tree, scope: str) -> list[tuple[str, str]]:
    """The header's breadcrumb: (node id, its words), Global first; a scope that is no node is its own only crumb."""
    if scope in ("", "all", scopes.GLOBAL):
        return [(scopes.GLOBAL, "Global")]
    if scope not in tree.nodes:
        return [(scopes.GLOBAL, "Global"), (scope, scope)]
    return [(scopes.GLOBAL, "Global"), *((x, x) for x in [*reversed(tree.chain(scope)), scope])]


def living(tree: scopes.Tree, ref: str) -> tuple[str, str]:
    """(the node a remembered scope shows now, what to say of it): itself, the id its alias names, or, once it is
    archived, its nearest ancestor that is not. An id the tree no longer has: ('', why)."""
    nid = tree.canonical(ref)
    if nid not in tree.nodes:
        return "", f"{ref} is no node of the scope tree any more"
    if tree.nodes[nid].status != "archived":
        return nid, "" if nid == ref else f"{ref} is now {nid}"
    up = next((a for a in tree.chain(nid) if a in tree.nodes and tree.nodes[a].status != "archived"), scopes.GLOBAL)
    return up, f"{nid} is archived: {'every project' if up == scopes.GLOBAL else up} is shown"


def new_node(tree: scopes.Tree, nid: str, type_: str, title: str, parent: str) -> tuple[str, list[str]]:
    """(the lines scopes.yaml takes for a new container, why it cannot be: [] when it can)."""
    why = []
    if not scopes.ID.match(nid or ""):
        why.append(f"{nid!r}: an id of lower-case letters, digits and dashes")
    if nid in tree.nodes or nid in tree.aliases or nid == scopes.GLOBAL:
        why.append(f"{nid} is taken (an id is never used twice)")
    if type_ not in tree.types:
        why.append(f"{type_!r}: one of {', '.join(tree.types)}")
    if parent != scopes.GLOBAL and (parent not in tree.nodes or tree.nodes[parent].is_project):
        why.append(f"{parent!r} holds no node: choose a container, or Global")
    parts = [f"type: {type_}"] + ([f'title: "{title}"'] if title else []) + (
        [f"parent: {parent}"] if parent != scopes.GLOBAL else [])
    return f"  {nid}: {{{', '.join(parts)}}}", why


def about(tree: scopes.Tree, nid: str, per: dict[str, Counter], lang: str = "en") -> list[str]:
    """What ``i`` says of a node: its place, type, status, class floor, facets, and its counts."""
    if nid == scopes.GLOBAL:
        return ["Global: the brain itself, every project"]
    n = tree.nodes.get(nid)
    if n is None:
        return [f"{nid}: a folder no registry names"]
    d = next(x for x in scopes.describe(tree, lang, True, top=nid)["nodes"] if x["id"] == nid)
    out = [f"{d['path']}: {n.title or nid}, {d['label'] or n.kind}, {d['status']}"]
    if d["floor_effective"]:
        out.append(f"class floor {d['floor_effective']}, set by {d['floor_from']}")
    out += [f"{k} {d[f'{k}_effective']}, set by {d[f'{k}_from']}" for k in ("perimeter", "distribution")
            if d.get(f"{k}_effective")]
    out.append(said(sum((per[x] for x in tree.projects_under(nid, False) if x in per), Counter())) or "nothing open")
    return out
