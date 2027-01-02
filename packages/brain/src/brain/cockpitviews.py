"""Named views of the cockpit (wi-brain-tui-saved-views, UX-5; docs/cockpit.md): a scope, a tab and its view, and each
panel's sort, filters, query and columns, under one name; picked in the palette or with ``brain tui --view NAME``.

They live in ``cockpit-views.yaml`` beside the personal brain's config.json, reviewed by PR and shared by the owner's
machines; one saved from the cockpit is a **draft** in ``<BRAIN_HOME>/cockpit-views.yaml``, used at once on this machine and
marked so, until its lines are moved to the brain's file::

    v: 1
    views:
      triage:
        title: What to decide first
        scope: acme                  # a node of the scope tree, a project, or global
        tab: queue
        view: tree
        axis: band
        panels:  {queue: {sort: score, kind: decision}}
        queries: {queue: "is:blocking age:>7"}
        columns: {queue: {shown: [Band, What], width: 60}}

Every key may be left out: what a view does not name stays as it is, except the query of a panel whose sort or filters it
sets. A key, a tab or a filter this engine does not know is left out and said. The name ``icebox`` is the engine's own, and
a brain's file may redefine it.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import config, graph, paths, stateio

V = 1
FILE = "cockpit-views.yaml"
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
KEYS = ("title", "scope", "tab", "view", "axis", "panels", "queries", "columns")
OWN = {"icebox": {"title": "What was put aside, the closest to come back first", "tab": "frontier", "view": "icebox",
                  "panels": {"icebox": {"sort": "push"}}}}


class ViewError(ValueError):
    """A name no view has, or a file that cannot be read."""


def files(root: Path | None) -> list[tuple[Path, str]]:
    """Where views are read, the last word first: the brain's file, then this machine's drafts."""
    return [(config.load(root).root / FILE, "brain"), (paths.brain_home() / FILE, "draft")]


def _read(f: Path) -> tuple[dict, list[str]]:
    if not f.is_file():
        return {}, []
    try:
        data = graph.load_yaml_file(f) or {}
    except Exception as exc:  # noqa: BLE001 - said, never raised: the cockpit opens without them
        return {}, [f"{f}: not readable YAML ({exc})"]
    views = data.get("views") if isinstance(data, dict) else None
    if not isinstance(views, dict):
        return {}, [f"{f}: a mapping with v and views"]
    newer = [f"{f}: v {data.get('v')}, written by a newer brain: what this one knows of it"] if (
        isinstance(data.get("v"), int) and data["v"] > V) else []
    return views, newer


def load(root: Path | None = None) -> tuple[dict[str, dict], list[str]]:
    """({name: the view, with its ``source``: brain, draft or engine}, what was left out and why)."""
    out, notes = {n: {**v, "source": "engine"} for n, v in OWN.items()}, []
    for f, source in reversed(files(root)):
        views, said = _read(f)
        notes += said
        for name, v in views.items():
            clean, why = _checked(str(name), v)
            notes += [f"{f.name}: {w}" for w in why]
            if clean is not None:
                out[str(name)] = {**clean, "source": source}
    return out, notes


def _checked(name: str, v) -> tuple[dict | None, list[str]]:
    from . import cockpit, panelquery
    if not NAME.match(name) or not isinstance(v, dict):
        return None, [f"{name!r}: a name of lower-case letters, digits and dashes, over a mapping"]
    why = [f"{name}: {k} is no key of a view" for k in v if k not in KEYS]
    out = {k: str(v[k]) for k in ("title", "scope") if v.get(k)}
    tab = v.get("tab")
    if tab in cockpit.built_tabs():
        out["tab"] = tab
        if v.get("view") in cockpit.TABS[tab]["views"]:
            out["view"] = v["view"]
        elif v.get("view"):
            why.append(f"{name}: the {tab} tab has no view {v['view']!r}")
        if v.get("axis") in cockpit.tab_axes(tab):
            out["axis"] = v["axis"]
    elif tab:
        why.append(f"{name}: no tab {tab!r}")
    for key, known in (("panels", cockpit.SORTS), ("queries", (*cockpit.COLUMNS, *cockpit.TREE_BOARDS)),
                       ("columns", cockpit.COLUMNS)):
        given = v.get(key) if isinstance(v.get(key), dict) else {}
        why += [f"{name}: {key}: no panel {n!r}" for n in given if n not in known]
        kept = {n: x for n, x in given.items() if n in known}
        if key == "panels":
            kept = {n: cockpit.view_of(n, x) for n, x in kept.items() if isinstance(x, dict)}
        elif key == "queries":
            kept = {n: str(x) for n, x in kept.items()}
            why += [f"{name}: {n}: {p}" for n, x in kept.items() for p in panelquery.parse(n, x).problems]
        else:
            kept = cockpit._saved_columns({"columns": kept}).get("columns") or {}
        if kept:
            out[key] = kept
    return out, why


def get(name: str, root: Path | None = None) -> dict:
    views, notes = load(root)
    if name not in views:
        raise ViewError("; ".join([f"no view {name!r} ({', '.join(sorted(views))})", *notes]))
    return views[name]


def over(state: dict, v: dict) -> dict:
    """tui.json's state as the view sets it: what it names replaces, the rest stays."""
    out = {**state, **({"scope": "all" if v["scope"] == "global" else v["scope"]} if v.get("scope") else {})}
    if v.get("tab"):
        out["tab"] = v["tab"]
        tabs = dict(state.get("tabs") or {})
        if v.get("view"):
            tabs[v["tab"]] = {"view": v["view"], **({"axis": v["axis"]} if v.get("axis") else {})}
        out["tabs"] = tabs
    out["panels"] = {**(state.get("panels") or {}), **(v.get("panels") or {})}
    queries = {n: q for n, q in (state.get("queries") or {}).items() if n not in (v.get("panels") or {})}
    out["queries"] = {**queries, **(v.get("queries") or {})}
    out["columns"] = {**(state.get("columns") or {}), **(v.get("columns") or {})}
    return out


def of_state(state: dict) -> dict:
    """The view the cockpit shows now, as its file holds it: the panels of its tab alone, only what is not a default."""
    from . import cockpit
    tab = state.get("tab") or "overview"
    shown = cockpit.tab_panels(tab)
    at = (state.get("tabs") or {}).get(tab) or {}
    out: dict = {"scope": "global" if state.get("scope") == cockpit.ALL else state.get("scope"), "tab": tab}
    out.update({k: at[k] for k in ("view", "axis") if at.get(k)})
    panels = {}
    for n, v in (state.get("panels") or {}).items():
        mine = {k: x for k, x in v.items() if x != cockpit.view_of(n)[k]}
        if n in shown and mine:
            panels[n] = mine
    queries = {n: q for n, q in (state.get("queries") or {}).items() if n in shown and q.strip()}
    columns = {n: c for n, c in (state.get("columns") or {}).items() if n in shown}
    return {**out, **{k: x for k, x in (("panels", panels), ("queries", queries), ("columns", columns)) if x}}


def text(name: str, v: dict) -> str:
    """The lines of one view, as the file takes them under ``views:``."""
    import yaml
    body = yaml.safe_dump({name: {k: v[k] for k in KEYS if v.get(k)}}, sort_keys=False, allow_unicode=True, width=110)
    return "".join(f"  {line}\n" for line in body.splitlines())


def save_draft(name: str, v: dict) -> Path:
    """The view kept on this machine under ``name`` (a draft of that name is replaced); ViewError when it cannot be."""
    import yaml
    if not NAME.match(name):
        raise ViewError(f"{name!r}: a name of lower-case letters, digits and dashes")
    f = paths.brain_home() / FILE
    views, notes = _read(f)
    if notes:
        raise ViewError("; ".join(notes))
    views = {**views, name: {k: v[k] for k in KEYS if v.get(k)}}
    stateio.write_atomic(f, yaml.safe_dump({"v": V, "views": views}, sort_keys=False, allow_unicode=True, width=110))
    return f


def label(name: str, v: dict) -> str:
    where = {"draft": " (draft, this machine only)", "engine": ""}.get(v.get("source"), "")
    return f"{name}{': ' + v['title'] if v.get('title') else ''}{where}"
