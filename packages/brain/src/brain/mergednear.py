"""After a run of the merger, the open items close to each merged pull request that it does not name
(wi-brain-train-closes-items): work delivered under another item's name stays open when nobody looks for it.

:func:`lines` is called once by ``brain ship --run``, when the run is over and its lock released: it slows no train (the
command itself ends a few seconds later), and whatever fails here is silent, the merges stand. For each pull request the
run merged, read from the queue, but a revert, which delivers nothing:

- **the store** is the planning store of the registered project whose repo it is, its host's for a hosted project
  (brain.hosted), the registering brain's for one that has no store; no such project or store on this machine, or a
  pull request of the planning repo itself (it records what others delivered): nothing;
- **who reads it**: in an agent's session, no store nor item of the personal sphere (brain.neighbours.shown), and
  nothing at all when that cannot be told;
- **what it names**: the items of its changelog fragments and its title (brain.closemerged.items_of). They are left out,
  and their titles count with its own as what it delivers;
- **the neighbours** are brain.neighbours.closest's first three. Close is not delivered: a reader says which, and
  nothing is closed.
"""

from __future__ import annotations

from pathlib import Path

from . import closemerged, graph, hosted, neighbours, paths, projects


def _stores() -> dict[Path, Path]:
    """The main checkout of each registered project's repos -> the planning store its items live in, that of the brain
    that registers it when it has none; the first project that holds a repo stands, one that cannot be resolved is
    left out."""
    out: dict[Path, Path] = {}
    loaded = projects.load()
    for p in loaded.values():
        try:
            store = hosted.scope_of(p).store
            tops = [paths.main_checkout(r.path) for r in projects.repos_of(p)]
        except (ValueError, OSError):   # a HostedError and a RepoError are one
            continue
        if not store.is_dir():
            home = Path(p.registry_dir).resolve() if p.registry_dir else None
            store = next((s for h in loaded.values() if h.root.resolve() == home
                          for s in projects.stores_of(h) if s.is_dir()), None)
        if store is not None:
            for top in tops:
                if top is not None and top != paths.main_checkout(store):   # the planning repo's own only record
                    out.setdefault(top, store)
    return out


def _named(e: dict, top: Path, ids: set[str]) -> list[str]:
    """The items the merged pull request names, by its fragments and its title; by its title alone when git cannot
    read its merge commit."""
    commit, repo, pr = str(e.get("merged") or ""), str(e["repo"]).split("/")[-1], int(e["pr"])
    asked = closemerged.MergedPR(repo, pr, str(e.get("title") or ""), commit, "")
    try:
        found = closemerged.merged_prs(top, repo, f"{commit}^1", commit) if commit else []
    except closemerged.CloseError:
        found = []
    return list(dict.fromkeys(i for p in [asked, *found] for i in closemerged.items_of(p, ids)[0]))


def of(e: dict, top: Path, nodes: dict[str, dict]) -> list[str]:
    """The lines for one merged queue entry, [] when no open item is close to it, or when it reverts another: it
    delivers nothing."""
    if closemerged.REVERT.match(str(e.get("title") or "").strip()):
        return []
    named = _named(e, top, set(nodes))
    said = " ".join([str(e.get("title") or ""), *(str(nodes[i].get("title") or "") for i in named)])
    found = neighbours.closest(nodes.values(), said, named)
    if not found:
        return []
    return [f"{e['repo']}#{e['pr']}: open items close to it that it does not name (delivered too? close each once "
            "checked):", *neighbours.rows(found)]


def lines(done: list[dict]) -> list[str]:
    """What ``brain ship --run`` says once its run is over; ``done`` is its report's (brain.ship.Report.done)."""
    from . import ship
    merged = {ship._key(d["repo"], d["pr"]) for d in done if d.get("status") == "merged"}
    if not merged:
        return []
    out: list[str] = []
    try:
        stores, read = _stores(), {}
        for e in ship.entries():
            top = paths.main_checkout(Path(str(e.get("dir") or "."))) if ship._key(e["repo"], e["pr"]) in merged \
                else None
            store = stores.get(top) if top is not None else None
            if store is None:
                continue
            if store not in read:
                may = neighbours.shown(store)   # None: a store this caller does not see
                read[store] = {i: n for i, (_, n) in graph.node_index(store).items() if may(n)} if may else {}
            out += of(e, top, read[store])
    except Exception:  # noqa: BLE001 - a hint after the merges: they stand, and the run's own report says them
        return out
    return out
