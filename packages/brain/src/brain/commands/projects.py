"""``brain projects``: the project registry resolved (every project, or --project's)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .. import projects, status

ORDER = 190   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 220   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain projects [--keys] [--perimeter P] [--json]   the registry resolved: each project's stores, journals,
                 decision logs, ledgers, repos, stacks, code index and plugin, the project whose root it shares, then
                 the projects the brain reads and never writes (access: read), then the tombstones (a project that
                 ended: status merged, split, became-process or archived); each one's aliases, label and fate (its
                 lineage: where it went), its perimeter and distribution (its own, else inherited along the scope
                 tree; --json: perimeter, perimeter_effective, perimeter_from and the same for distribution);
                 --perimeter: only the entries whose perimeter, own or inherited, is P (life, career, enterprise,
                 institution, gov, foundation, or a value the registry carries; refused with --keys, --absent and
                 clone); --keys: every key an entry may hold
  brain projects --absent [--json]   the checkouts a second machine needs and this one lacks: each project whose
                 root and each repo (repos:) whose checkout is not here, relative to the registry's folder (the
                 installer's plan lists them; docs/partial-machine.md)
  brain projects clone [--apply] [--json]   the clone plan of this machine: each project's root and repo (or
                 --project's; when the machine's recipe names its projects, config.json hosts.<machine>.projects,
                 those and the registry's own alone), resolved against the machine's repos root (config.json
                 hosts.<machine>.repos_root, else the folder the registry's checkout is in), here (left alone), to
                 clone (its remote: the registry's origin with the folder's name) or skipped; production checkouts
                 are not planned;
                 --apply clones them, each a normal clone on its remote's default branch (exit 1 when one fails; 2
                 when the repos root is not usable or there is no registry, and with --apply when the registry's
                 checkout is not in the repos root)
"""
DECLARE = {   # what each form does (brain.commands._declare)
    "projects": {"kind": "read", "expose": "no: it names every project, the personal sphere's too"},
    "projects clone": {"kind": "read", "flags": {"--apply": "write"},
                       "expose": "no: it names every project, the personal sphere's too"},
}


def cmd_projects(args, root: Path) -> int:
    """The registry resolved: every project, or --project's; --keys: what an entry may hold."""
    other = ("projects clone" if getattr(args, "projects_cmd", None) == "clone" else "--keys" if args.keys
             else "--absent" if args.absent else "")
    if other and getattr(args, "perimeter", None) is not None:   # never ignored in silence: it filters the listing only
        raise SystemExit(f"brain: --perimeter filters the registry's listing: it does not go with {other}")
    if getattr(args, "projects_cmd", None) == "clone":
        return _clone(args, root)
    if args.keys:
        for k, text in projects.KEYS.items():
            print("\n".join(status._row(k, text)))
        return 0
    if args.absent:
        return _absent(args, root)
    one = getattr(args, "project_obj", None)
    projs = [one] if one else list(projects.load(root).values())
    read_only = [] if one else list(projects.readonly(root).values())
    ended = [] if one else projects.describe_tombstones(root)
    if not projs and not read_only and not ended:
        raise SystemExit(f"brain: no project registry ({projects.REGISTRY}; $BRAIN_PROJECTS or $CLAUDE_BRAIN_DIR)")
    data = [projects.describe(p) for p in projs] + [projects.describe_read_only(r, root) for r in read_only] + ended
    data = _with_facets(data, (one.registry_dir or root) if one else root, getattr(args, "perimeter", None))
    if args.json:
        print(json.dumps({"projects": data}, ensure_ascii=False, indent=1, sort_keys=True))
        return 0
    for d in data:
        if d["access"] in ("read", "none"):
            what = ("read only: the brain reads it and never writes it" if d["access"] == "read"
                    else f"tombstone, {d['status']}: the project ended, no command loads it")
            print(f"{d['name']} ({what})" + (f": {d['title']}" if d["title"] else ""))
            _names(d)
            _facets(d)
            continue
        print(f"{d['name']} ({d['root']}" + ("" if d["found"] else ", not found on this machine") + ")"
              + (f": {d['title']}" if d["title"] else ""))
        rows = [("shares_root_with", "shares root")] if d["shares_root_with"] else []
        for key, label in rows + [("stores", "stores"), ("overlays", "overlays"), ("journals", "journals"), ("decisions", "decisions"),
                                  ("ledgers", "ledgers"), ("repos", "repos"), ("production", "production"),
                                  ("code_index", "code index"), ("stacks", "stacks"), ("shared_ids", "shared ids"),
                                  ("plugin", "plugin")]:
            value = d[key]
            text = (", ".join(f"{k}: {v}" for k, v in value.items()) if isinstance(value, dict)
                    else ", ".join(map(str, value)) if isinstance(value, list) else str(value or ""))
            print("\n".join(status._row(label, text or "-")))
        _names(d)
        _facets(d)
    if not data:
        print(f"no project of perimeter {args.perimeter} (brain projects lists each one's)")
    return 0


def _with_facets(data: list[dict], base: Path, perimeter: str | None) -> list[dict]:
    """Each entry with its facets (brain.scopes.facets: its own perimeter and distribution, else the nearest along the
    scope tree), then only those whose perimeter is ``perimeter`` when given. A value neither of the list nor carried
    by any node of the registry's tree (--project narrows ``data`` first) is refused (a typo never reads as an empty perimeter); one the registry carries but this engine does
    not know (a later engine's) is kept."""
    from .. import scopes
    tree = scopes.load(base)
    for d in data:
        d.update(scopes.facets(tree, d["name"]))
    if perimeter is None:
        return data
    carried = {scopes.facet(tree, n, projects.PERIMETER)[0] for n in tree.nodes}   # the whole registry's, not data's
    if perimeter not in projects.PERIMETERS and perimeter not in carried:
        raise SystemExit(f"brain: --perimeter {perimeter!r} is not one of {', '.join(projects.PERIMETERS)}, and no "
                         "project carries it")
    return [d for d in data if d["perimeter_effective"] == perimeter]


def _absent(args, root: Path) -> int:
    """The checkouts this machine lacks for the registry (brain.partial.clones): one line each, or --json; exit 0."""
    from .. import partial
    found = partial.clones(root)
    if args.json:
        print(json.dumps({"absent": found}, ensure_ascii=False, indent=1, sort_keys=True))
        return 0
    if not found:
        print("clones   every project's root and repo of the registry is on this machine")
        return 0
    for c in found:
        what = f"project {c['project']}'s root" if c["kind"] == "root" else f"repo {c['name']} of project {c['project']}"
        print(f"clone    {c['shown']} ({what}: not on this machine)")
    print(f"clones   {len(found)} checkout(s) of the registry not on this machine: brain check and sync set their "
          "stores and links aside (docs/partial-machine.md); brain projects clone plans the roots and repos "
          "(not the production checkouts), --apply clones them")
    return 0


def _clone(args, root: Path) -> int:
    """The clone plan of this machine (brain.projectclone); --apply clones what it lists."""
    from .. import projectclone as pc
    one = getattr(args, "project_obj", None)
    # --project moved root to the project's own folder, which may hold a projects.yaml and config.json of its own:
    # the plan reads the registry the project came from, and its config
    base = (one.registry_dir or root) if one else root
    try:
        plan = pc.plan(base, one.name if one else None)
    except pc.RootError as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 2
    if plan.registry is None:
        print(f"brain: no project registry ({projects.REGISTRY}; $BRAIN_PROJECTS or $CLAUDE_BRAIN_DIR)", file=sys.stderr)
        return 2
    if args.apply and plan.misplaced:
        print(f"brain: {plan.misplaced}", file=sys.stderr)
        return 2
    results = pc.apply(plan) if args.apply else []
    if args.json:
        print(json.dumps({**pc.describe(plan), "applied": bool(args.apply), "results": results}, ensure_ascii=False,
                         indent=1, sort_keys=True))
        return 1 if any(not r["done"] for r in results) else 0
    _clone_text(pc, plan, results, args.apply)
    return 1 if any(not r["done"] for r in results) else 0


def _clone_text(pc, plan, results: list[dict], applied: bool) -> None:
    said = {r["rel"]: r for r in results}
    print(f"root     {plan.root.path.as_posix()} ({plan.root.source})")
    if not plan.root.declared:
        print(f"         declare it in config.json: {pc.declare_line(plan)}")
    print(f"registry {plan.registry.as_posix()}" + (f", origin {pc.redact(plan.origin)}" if plan.origin else ", no origin"))
    if plan.projects is not None:
        names = ", ".join(["the registry's own", *plan.projects])
        print(f"projects {names} (config.json hosts.{plan.machine}.projects)")
    if plan.misplaced:
        print(f"refused  {plan.misplaced}")
    for t in plan.targets:
        what = f"project {t.project}'s {t.kind}"
        r = said.get(t.rel)
        if r is not None:
            print(f"{'cloned' if r['done'] else 'failed':<8} {t.rel} ({what}): {r['line']}")
            continue
        extra = f" <- {t.remote}" if t.remote else ""
        print(f"{t.state:<8} {t.rel}{extra} ({what}" + (f": {t.note})" if t.note else ")"))
    todo = plan.count(pc.CLONE)
    if applied:
        failed = sum(1 for r in results if not r["done"])
        print(f"clones   {len(results) - failed} cloned, {failed} failed")
    elif todo:
        print(f"plan     {todo} to clone: brain projects clone --apply clones them (git clone, each on its remote's "
              "default branch)")
    else:
        print("plan     nothing to clone: every checkout of the plan is here")


def _facets(d: dict) -> None:
    """Its perimeter and distribution, each with the node it comes from when inherited."""
    for key in projects.FACETS:
        value, source = d.get(f"{key}_effective"), d.get(f"{key}_from")
        if value:
            print("\n".join(status._row(key, value + (f" (from {source})" if source != d["name"] else ""))))


def _names(d: dict) -> None:
    """Its label, aliases and fate (its lineage in a line), when it declares any (brain.projectids)."""
    for key in ("label", "aliases", "fate"):
        value = ", ".join(d[key]) if isinstance(d[key], list) else d[key]
        if value:
            print("\n".join(status._row(key, value)))


def register(sub, ctx) -> None:
    pj = sub.add_parser("projects", help="the project registry resolved (every project, or --project's)")
    pj.add_argument("--keys", action="store_true", help="every key a project's entry may hold, and what it holds")
    pj.add_argument("--json", action="store_true", help="stable keys")
    pj.add_argument("--perimeter", help="only the entries whose perimeter, own or inherited along the scope tree, is "
                                        f"this one ({', '.join(projects.PERIMETERS)})")
    pj.add_argument("--absent", action="store_true", help="the checkouts this machine lacks: each project whose root "
                                                          "and each repo whose checkout is not here, as the registry "
                                                          "names them (relative to its folder)")
    pj.add_argument("--project", default=argparse.SUPPRESS, help="a registered project (same as brain --project)")
    psub = pj.add_subparsers(dest="projects_cmd")
    cl = psub.add_parser("clone", help="the clone plan of this machine: the registry's roots and repos resolved "
                                       "against its repos root; --apply clones what is not here")
    cl.add_argument("--apply", action="store_true", help="clone what the plan lists (git clone, a normal clone on "
                                                         "the remote's default branch)")
    cl.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="stable keys: v, machine, repos_root, registry, origin, "
                                                        "misplaced, projects, targets, counts, applied, results")


run = cmd_projects
