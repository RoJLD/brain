"""What several command modules share: the text options, the project, its store and scope, the root of an early
command (brain.commands)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .. import projects   # every command's; the others are imported where used (wi-brain-cli-lazy-imports)


def _now() -> str:
    from .. import faults, transcript
    return transcript.iso(faults.now())


def _text(value: str | None) -> str:
    """A text option: @FILE reads the file, '-' reads stdin, else the value itself."""
    if not value:
        return value or ""
    if value == "-":
        return sys.stdin.read()
    if value.startswith("@") and Path(value[1:]).is_file():
        return Path(value[1:]).read_text(encoding="utf-8")
    return value


def _kv(pairs: list[str]) -> dict:
    out = {}
    for p in pairs or []:
        if "=" not in p:
            raise SystemExit(f"brain: {p!r}: expected key=value")
        k, v = p.split("=", 1)
        out[k.strip()] = v
    return out


def _project(args, root: Path) -> projects.Project:
    """--project's; else, with --store, the project registered at ``root`` that lists that store (one that shares the
    root runs its store with its own layout, never the owner's); else the registered project at ``root`` (a worktree
    of its checkout keeps its name)."""
    obj = getattr(args, "project_obj", None)
    if obj:
        return obj
    from .. import resume
    store = getattr(args, "store", None)
    return (store and projects.lister(Path(store).resolve(), root)) or resume.project_for(root)


def _personal_refused(what: str) -> bool:
    """Whether ``what``, which lets the personal sphere out, is refused here: said on stderr in an agent's session
    (brain.gestures.agent_session), allowed in the owner's own terminal."""
    from .. import config, gestures
    marker = gestures.agent_session()
    if marker:
        print(f"{what} is {config.name_of()}'s, in their own terminal: refused in an agent's session ({marker} is "
              "set)", file=sys.stderr)
    return bool(marker)


def _given_store(args, root: Path) -> Path:
    """--store's path: a relative one is the named project's (``--project``: under its root) when that holds a store
    there, else the working folder's. Every project may hold ``notes/graph``: read from the working folder, it would be
    another project's store under the named one's id, class and floor."""
    own = root / args.store
    if getattr(args, "project_obj", None) and (own / "schema.yaml").is_file():
        return own.resolve()
    return Path(args.store).resolve()


def _store(args, root: Path) -> Path:
    if getattr(args, "store", None):
        return _given_store(args, root)
    return projects.stores_of(_project(args, root))[0]


def _plan_scope(args, root: Path):
    """The slice of a store a planning command reads (brain.hosted.Scope: brain wave plan, propose, placements, next):
    the project's own store, or its host's with its filter when it declares a backlog (any depth); ``--store``'s path
    in place of the store, the project's filter kept; ``--where K=V`` narrows either. Exit 2, with the reason, when it
    cannot be resolved (no store and no backlog, a host that is not loaded, a clause this engine does not know)."""
    from .. import hosted
    try:
        clause = hosted.where_of(getattr(args, "where", None))
        p = _project(args, root)
        if getattr(args, "store", None):
            sc = hosted.scope_of(p, p.registry_dir or root) if hosted.declared(p) is not None else None
            scope = hosted.Scope(p.name, _given_store(args, root), sc.where if sc else None, "", [p.name],
                                 hosted._repos(p), root)
        else:
            scope = hosted.scope_of(p, p.registry_dir or root)
    except hosted.HostedError as exc:
        print(f"brain: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    return scope.narrowed(clause)


def _hosted_refused(args, root: Path, what: str) -> bool:
    """Whether ``what`` (a command that writes a store, or reads one whole) is refused for a hosted project named
    without --store: said on stderr, the caller exits 2. Its items live in the host's store, whose waves are the
    host's (a hosted project's own waves: wi-brain-waves-per-project)."""
    from .. import hosted
    if getattr(args, "store", None):
        return False
    try:
        p = _project(args, root)
    except SystemExit:
        return False
    entry = hosted.declared(p)
    if entry is None:
        return False
    host = str(entry.get("in") or "?") if isinstance(entry, dict) else "?"
    print(f"brain: {what}: project {p.name} is hosted in {host}'s store (backlog: in the registry): its waves are "
          f"{host}'s; run it there (--project {host.split(':')[0]}), or plan the slice (brain wave plan --open, "
          "propose, placements, next)", file=sys.stderr)
    return True


def _read_stores(args, root: Path) -> list[Path]:
    """The stores a read command searches (brain.reads): --store, else the project's stores that hold a schema."""
    if getattr(args, "store", None):
        return [_given_store(args, root)]
    return [s for s in projects.stores_of(_project(args, root)) if (s / "schema.yaml").is_file()]


def _print_json(data) -> None:
    import json
    print(json.dumps(data, indent=2, ensure_ascii=False, default=str))


def _repos(args, root: Path) -> list[projects.Repo]:
    try:
        return projects.repos_of(_project(args, root))
    except projects.RepoError as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return []


def _root_repo(args, root: Path) -> str:
    """The name of the repo at the project's root (the one that holds the store): a feature's default repo."""
    for c in _repos(args, root):
        if c.path.resolve() == root.resolve():
            return c.name
    return projects._repo_folder(root).lower()


def _store_label(root: Path, store: Path) -> str:
    return store.relative_to(root).as_posix() if store.is_relative_to(root) else store.as_posix()


def _queue_changed(root: Path, args) -> None:
    """The decision queue of the root's records written again: it is the root's owner's, whichever of the projects
    that share the root acted."""
    from .. import decisions
    p = _project(args, root)
    out = decisions.write_view(root, p.shares_root_with or p.name)
    print(f"view: {out.relative_to(root).as_posix()}")


def _scope(args, root: Path, *, root_shared: bool = False) -> list[projects.Project]:
    """--all: every registered project; else the one --project names or the one at ``root``. ``root_shared`` (sync,
    check, refresh): every project registered at ``root`` when several share it and neither --project nor --store
    names one, so the views of the next ones are kept as current as the owner's. ``--scope REF`` (a view that takes
    it): the projects of that node's subtree in the scope tree (brain.scopes; global is every one, as --all); the node
    is left in ``args.scope_node``."""
    if getattr(args, "scope", None):
        return _scope_projects(args, root)
    if getattr(args, "all", False):
        if getattr(args, "project", None):
            raise SystemExit("brain: --project or --all, not both")
        reg = projects.load(root)
        if not reg:
            raise SystemExit(f"brain: --all needs the project registry ({projects.REGISTRY}; $BRAIN_PROJECTS or "
                             "$CLAUDE_BRAIN_DIR)")
        return list(reg.values())
    if root_shared and not getattr(args, "project_obj", None) and not getattr(args, "store", None):
        here = projects.at_root(root)
        if len(here) > 1:
            return here
    return [_project(args, root)]


def _scope_projects(args, root: Path) -> list[projects.Project]:
    """--scope REF resolved to the loaded projects under that node, depth first; one of --scope, --project, --all."""
    from .. import scopes
    from .scopes import here
    if getattr(args, "all", False) or getattr(args, "project", None):
        raise SystemExit("brain: --scope, --project or --all: one of them")
    try:
        args.scope_node, names = scopes.select(args.scope, root, here(root))
    except scopes.ScopeError as exc:
        raise SystemExit(f"brain: {exc}") from None
    if args.scope_node == "global":   # global is --all, whatever the view does with it
        args.all = True
    if not names:
        raise SystemExit(f"brain: --scope {args.scope}: no registered project the brain loads under "
                         f"{args.scope_node} (brain scopes shows the tree)")
    reg = projects.load(root)
    return [reg[n] for n in names]


def scope_every(args, scope: list[projects.Project]) -> bool:
    """A view's --all behaviour (the totals, the ids shared across stores): --all, or --scope on Global or on a node
    that holds several projects."""
    if getattr(args, "all", False):
        return True
    node = getattr(args, "scope_node", "")
    return bool(node) and (node == "global" or len(scope) > 1)


def _notify_project(args, root: Path) -> projects.Project:
    """--project, else the registered project at root; a worktree of a registered checkout gets that project's routes
    (a blocking question asked from a worktree of that project is still sent)."""
    from .. import resume
    return getattr(args, "project_obj", None) or resume.project_for(root)


def _on_main(root: Path) -> str:
    """The branch when ``root`` is a main checkout on main or master (the checkout services run from), else ''."""
    from .. import actions, paths
    branch = actions.git(root, "rev-parse", "--abbrev-ref", "HEAD")
    main = paths.main_checkout(root)
    return branch if branch in ("main", "master") and main and main.resolve() == root.resolve() else ""


def _when(text: str | None, default: str = "") -> str:
    from .. import usage
    try:
        return usage.parse_when(text or default, usage.now_utc())
    except ValueError as exc:
        raise SystemExit(f"brain: {exc}") from None


def _whole(text: str) -> int:
    """argparse type: a whole number (0 or more)."""
    try:
        n = int(text)
    except ValueError:
        n = -1
    if n < 0:
        raise argparse.ArgumentTypeError(f"a whole number, 0 or more ({text!r})")
    return n


def root_of(args) -> Path | None:
    """--root resolved, else None: what a command that runs before the project's root is resolved (early) gets."""
    return Path(args.root).resolve() if args.root else None
