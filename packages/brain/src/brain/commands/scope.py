"""``brain scope explain``: a setting's value on a node of the scope tree, and what each level asked (brain.inherit,
wi-brain-scope-inheritance). ``brain scopes`` prints the tree itself."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .. import config, inherit, paths, projects, scopes, status

ORDER = 196   # its place in brain --help's list of commands (brain.commands), after brain scopes
USAGE_ORDER = 226   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain scope explain [KEY] [--scope REF] [--at PATH] [--json]   a setting's value on a node of the scope tree and
                 what each level asked, from the engine's default through config.json and the node's ancestors to its
                 own entry, and why a level was not followed: a guard only tightens going down, a preference takes the
                 nearest. KEY: a name (usage.sessions, classes.floor) or the start of several (usage); without one,
                 every setting the brain's files give a value, and the engine's own but for those
                 set one by one (automation.levels, brief.classes, brief.agent_models: ask for them). --scope: an id, a path pro/acme, global, . or .. (default: the
                 project here, else global). It says which levels this engine does not read yet
"""


def _row(e: inherit.Effective) -> list[str]:
    """One line for a setting: its value and the level that set it."""
    src = e.source
    by = f"  ({src.node}, {src.where})" if src is not None else ""
    return status._row(e.name, f"{inherit.text_of(e)}{by}")


def _full(e: inherit.Effective) -> list[str]:
    how = e.key.merge + (f", {e.key.order}" if e.key.order else "")
    out = [f"{e.name} on {e.scope}: {inherit.text_of(e)}  ({how})"]
    for s in e.steps:
        value = inherit.text(inherit.shown(e.key, s.value))
        out.append(f"  {s.node} ({s.where}): {value}  {s.effect}" + (f": {s.why}" if s.why else ""))
    out += [f"  stale: {e.stale}"] if e.stale else []
    out += [f"  problem: {p}" for p in e.problems]
    out += [f"  unknown key, kept: {u}" for u in e.unknown]
    return out + [f"  note: {n}" for n in e.notes]


def _leaf(text: str) -> bool:
    return inherit.key_of(text) is not None and "*" not in text


def _checkout(at: Path) -> Path:
    """The folder at or above ``at`` that holds a brain's files, ``at`` itself when none does: a folder inside a brain,
    or inside a worktree of it, is read as its top is."""
    return next((d for d in (at, *at.parents) if (d / projects.REGISTRY).is_file()
                 or (d / config.FILE).is_file() and (d / "notes" / "graph" / "schema.yaml").is_file()), at)


def _project_at(at: Path, src: inherit.Source) -> str:
    """The project of ``src``'s own registry whose root or production checkout holds the folder ``at``, the deepest, as
    the usage guard places it; a linked worktree is read as the same folder of its main checkout; '' for none."""
    held = [(projects._norm(Path(r).resolve()), p.name) for p in projects.guarded(src.base)
            for r in (p.root, *p.production) if p.name in src.tree.nodes]

    def holds(folder: Path) -> str:
        above = [projects._norm(d) for d in (folder, *folder.parents)]
        return next((name for d in above for root, name in held if root == d), "")
    top = None if (found := holds(at)) else paths.worktree_top(at)
    main = paths.main_checkout(top) if top is not None else None
    return found if main is None else holds(main.resolve() / at.relative_to(top))


def _asked(text: str, src: inherit.Source, scope: str) -> list[str]:
    """The leaf names KEY asks for: itself, or every leaf that starts with it, those the engine alone sets included."""
    if _leaf(text):
        return [text]
    return [n for n in inherit.names(src, scope, engine=True) if n.startswith(f"{text}.")]


def cmd_scope(args, root: Path) -> int:
    at = Path(args.at).expanduser().resolve() if args.at else root
    src = inherit.source(_checkout(at))
    here = _project_at(at, src)
    if not here and not args.scope:
        print(f"brain: note: no registered project holds {at}: the values are {scopes.GLOBAL}'s", file=sys.stderr)
    try:
        nid = scopes.resolve(src.tree, args.scope, here) if args.scope else here or scopes.GLOBAL
    except scopes.ScopeError as exc:
        raise SystemExit(f"brain: {exc}") from None
    if args.key in inherit.ELSEWHERE:
        merge, command = inherit.ELSEWHERE[args.key]
        if args.json:
            print(json.dumps({"v": 1, "key": args.key, "merge": merge, "explained_by": command}, sort_keys=True))
        else:
            print(f"{args.key} ({merge} along the tree) is explained by `{command}`")
        return 0
    asked = _asked(args.key, src, nid) if args.key else inherit.names(src, nid)
    if args.key and not asked:
        known = ", ".join(dict.fromkeys(k.name for k in inherit.KEYS))
        raise SystemExit(f"brain: scope explain {args.key}: no setting of the tree by that name, or none is set "
                         f"(known: {known}, {', '.join(inherit.ELSEWHERE)})")
    found = [inherit.effective(n, nid, src) for n in asked]
    if not args.key:
        found = [e for e in found if e.steps or e.problems]
    if args.json:
        doc = found[0].as_dict() if args.key and _leaf(args.key) else {"v": 1, "scope": nid, "keys": [e.as_dict() for e in found]}
        print(json.dumps(doc, ensure_ascii=False, indent=1))
        return 0
    if len(found) == 1 and args.key:
        print("\n".join(_full(found[0])))
        return 0
    print(f"{nid}: {len(found)} settings (brain scope explain KEY says what each level asked)")
    print("\n".join(line for e in found for line in _row(e)))
    print("\n".join(f"problem: {p}" for p in dict.fromkeys(p for e in found for p in e.problems)) or "no problem")
    return 0


def register(sub, ctx) -> None:
    sc = sub.add_parser("scope", help="a setting's value on a node of the scope tree, and what each level asked "
                                      "(brain.inherit)")
    ssub = sc.add_subparsers(dest="scope_cmd", required=True)
    ex = ssub.add_parser("explain", help="the value of a setting on a node, level by level (read only)")
    ex.add_argument("key", nargs="?", metavar="KEY", help="a setting (usage.sessions), or the start of several (usage)")
    ex.add_argument("--scope", help="the node: an id, a path of ids (pro/acme), global, . (the project here) or .. "
                                    "(default: the project here, else global)")
    ex.add_argument("--at", metavar="PATH", help="the folder to answer for (default: the repo acted on)")
    ex.add_argument("--json", action="store_true", help="every step, for a program; the engine's own document, which "
                                                        "may change")


run = cmd_scope
