"""``brain features``: the feature matrix: Feature nodes, FEATURES.md and a SQLite index with full-text search
(brain.features).
"""

from __future__ import annotations

import sys
from pathlib import Path

from .. import config, features, graph, projects, skew
from ._common import _kv, _on_main, _project, _repos, _root_repo, _store, _whole

ORDER = 40   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 30   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain features list [--status S] [--domain D] [--repo R] [--module M] [--value V] [--json]
  brain features search TEXT... [--limit N] [--json] | show ID [--json]   the feature matrix through its SQLite
                 index (full-text search, FTS5), a cache in <BRAIN_HOME>/features rebuilt when the store changes;
                 show adds its organ (brain.organ_placement: by hand, or derived from its links; --json: organ)
  brain features add ID --title T --domain D [--status planned] [--value medium] [--repo R] [--module M]
                 [--code PATH[::SYMBOL]]... [--test T]... [--doc D]... [--spec S]... [--adr A]... [--parent F]
                 [--item WI]... [--prop k=v]...   | link ID [the same edges] | set ID key=value...
  brain features render [--write [--force]] [--repo R --out PATH]   FEATURES.md, the matrix by domain of the
                 repo's features (no --write: exit 1 when the file is not the render; under config.json views.strict,
                 another engine than engine.pin writes nothing); into a clone of a public repo (config.json
                 public.repos), the public render: props public_title and public_id, the repo's own code, tests and
                 docs, no spec, ADR or item (its check accepts the full render too unless config.json
                 features.public_strict); sync [--offline]: statuses named by merged PRs
                 ("feat-brain-x: have"; on the default branch only, brain views --pr writes them there), then
                 FEATURES.md
"""
DECLARE = {   # what each form does (brain.commands._declare)
    "features list": {"kind": "read", "expose": "graph"},
    "features search": {"kind": "read", "expose": "graph"},
    "features show": {"kind": "read", "expose": "graph"},
    "features render": {"kind": "read", "flags": {"--write": "write", "--out": "write"},
                        "hide": ("--repo", "--force"), "expose": "graph"},
    "features sync": {"kind": "write", "expose": "graph"},
    "features add": {"kind": "write", "expose": "graph"},
    "features link": {"kind": "write", "expose": "graph"},
    "features set": {"kind": "write", "expose": "graph"},
}


def _render_for(args, root: Path, store: Path, repo: str, target: Path) -> tuple[str, bool, str | None]:
    """(the render of ``repo``'s FEATURES.md for ``target``, whether it is the public render, the render the check
    accepts too): public when the target's checkout is a clone of a public repo, then the full render passes the
    check too unless config.json features.public_strict, and each line brain check --public would refuse is a
    warning."""
    label = store.relative_to(root).as_posix() if store.is_relative_to(root) else store.as_posix()
    cfg = config.load(root)
    public = features.public_checkout(target.parent, cfg)
    m = features.load_store(store, _root_repo(args, root))
    text = features.render(m, repo, label, public=public)
    for line in features.denied_lines(text, cfg) if public else []:
        print(f"brain: warning: the public {features.VIEW} of {repo}: {line} (brain features set <feature> "
              f"{features.PUBLIC_TITLE}=... or {features.PUBLIC_ID}=...)", file=sys.stderr)
    return text, public, features.also_accepted(m, repo, label, public, features.public_strict(cfg))


def _check_view(repo: str, public: bool, old: str | None, text: str, also: str | None) -> int:
    """brain features render without --write: 1 when ``old`` is neither ``text`` nor ``also`` (a public clone's full
    render, accepted unless config.json features.public_strict), with why."""
    why = features.check_view(old, text, also)
    full = not why and old is not None and old.replace("\r\n", "\n") != text
    print(f"{features.VIEW} of {repo}{' (public)' if public else ''}: "
          + (f"{why}: brain features render --write" if why else "up to date")
          + (f" (the full render: config.json features.{features.PUBLIC_STRICT} would ask for the public one)"
             if full else ""))
    return 1 if why else 0


def _features_view(args, root: Path, store: Path, write: bool, repo: str = "", out: str = "") -> int:
    """FEATURES.md of ``repo`` (default: the root's), written to the root (or ``out``) with ``write``, else checked:
    exit 1 when the file is not the render."""
    repo = (repo or _root_repo(args, root)).lower()
    if repo != _root_repo(args, root) and not out:
        print(f"brain: {repo} is not the repo at {root}: give --out <a worktree of {repo}>/{features.VIEW}",
              file=sys.stderr)
        return 1
    target = Path(out).resolve() if out else root / features.VIEW
    text, public, also = _render_for(args, root, store, repo, target)
    old = target.read_text(encoding="utf-8") if target.is_file() else None
    if not write:
        return _check_view(repo, public, old, text, also)
    if old is not None and old.replace("\r\n", "\n") == text:
        print(f"view: {features.VIEW} unchanged")
        return 0
    if old is not None and features.MARKER not in old:
        print(f"brain: {target} exists and is not generated (no '{features.MARKER}'): not overwritten",
              file=sys.stderr)
        return 1
    target.write_text(text, encoding="utf-8", newline="\n")
    print(f"view: {features.VIEW} written ({repo}{', public render' if public else ''})")
    return 0


def _features_sync(args, root: Path, store: Path) -> int:
    """brain sync's feature step: the merged PRs' statuses (unless --offline, or on a branch: features.stamps_held),
    then FEATURES.md."""
    held = "" if getattr(args, "offline", False) else features.stamps_held(store)
    if held:
        print(held)
    elif not getattr(args, "offline", False):
        features.sync_prs(store, [(c.name, c.path) for c in _repos(args, root) if c.path.is_dir()],
                          default_repo=_root_repo(args, root))
    return _features_view(args, root, store, write=True)


def _checkouts(args, root: Path) -> list[tuple[str, Path]]:
    """(name, folder) of the project's repos that are here; none when they cannot be resolved (one on another drive)."""
    try:
        return [(c.name, c.path) for c in _repos(args, root) if c.path.is_dir()]
    except ValueError:
        return []


def _listing_repo(args, root: Path) -> str:
    """The root's repo, by its folder when the project's repos cannot be resolved."""
    try:
        return _root_repo(args, root)
    except ValueError:
        return projects._repo_folder(root).lower()


def _organ(root: Path, store: Path, fid: str) -> tuple[dict | None, str]:
    """(the feature's placement as JSON, its organ line) (brain.organ_placement); (None, '') for a store that reads no
    registry of modules or whose graph does not load."""
    from .. import organ_placement, reads
    g = organ_placement.load(store, root)
    if g is None or fid not in g:
        return None, ""
    return reads.organ(root, store, g, fid)


def cmd_features(args, root: Path) -> int:
    store = _store(args, root)
    sub = args.features_cmd
    try:
        if sub in ("list", "search", "show"):
            db = features.open_index(store, _project(args, root).name, _root_repo(args, root))
            try:
                if sub == "list":
                    features.print_list(features.query_list(db, args.status or "", args.domain or "", args.repo or "",
                                                            args.module or "", args.value or ""), args.json)
                elif sub == "search":
                    rows = features.query_search(db, " ".join(args.text), args.limit)
                    features.print_list(rows, args.json) if rows or args.json else print("no feature matches")
                else:
                    f = features.query_show(db, args.id)
                    if f is None:
                        print(f"brain: {args.id}: unknown feature", file=sys.stderr)
                        return 1
                    f["organ"], line = _organ(root, store, args.id)
                    features.print_show(f, args.json, line)
            finally:
                db.close()
            return 0
        if sub == "render":
            if args.write and not args.out and _on_main(root):
                raise SystemExit(f"brain: {root} is a main checkout on {_on_main(root)}: render from a worktree")
            if args.write and skew.refuse_view(root, "features render --write", args.force,
                                               f"the committed {features.VIEW}"):
                return 1
            return _features_view(args, root, store, args.write, args.repo or "", args.out or "")
        if sub == "sync":
            return _features_sync(args, root, store)
        if sub == "set":
            node = features.set_feature(store, args.id, args.assign)
        else:
            links = {"code": args.code or [], "tests": args.test or [], "docs": args.doc or [],
                     "specs": args.spec or [], "adrs": args.adr or [], "parent": args.parent or "",
                     "items": args.item or []}
            if any(not ref.startswith("code:") for ref in links["code"]):   # else no checkout is looked at
                links["code"], said = features.place_code(store, args.id, links["code"], _checkouts(args, root),
                                                          getattr(args, "repo", None) or _listing_repo(args, root))
                for line in said:
                    print(f"brain: warning: {line}", file=sys.stderr)
            if sub == "link":
                new = features.link(store, args.id, **links)
                print(f"link: {args.id}: {len(new)} edge(s) added; then brain sync")
                return 0
            node = features.add(store, args.id, args.title, args.domain, args.repo or _listing_repo(args, root),
                                status=args.status, value=args.value, module=args.module or "",
                                props=_kv(args.prop), **links)
    except (features.FeatureError, graph.GraphError, ValueError) as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    print(f"{sub}: {node['id']} [{node['status']}]; then brain sync (FEATURES.md) and brain check")
    return 0


def register(sub, ctx) -> None:
    fe = sub.add_parser("features", help="the feature matrix: Feature nodes, FEATURES.md and a SQLite index with "
                                         "full-text search (brain.features)").add_subparsers(dest="features_cmd",
                                                                                            required=True)
    fl = fe.add_parser("list", help="the features, by domain (filters combine)")
    fl.add_argument("--status", choices=list(features.STATUSES))
    fl.add_argument("--domain")
    fl.add_argument("--repo")
    fl.add_argument("--module", help="a module of the owner's platform (props.module)")
    fl.add_argument("--value", choices=list(features.VALUES))
    fl.add_argument("--json", action="store_true")
    fs = fe.add_parser("search", help="full-text search: any word (a prefix each, accents folded), best first: "
                                      "the id or title named, those with every word, then by "
                                      "rank")
    fs.add_argument("text", nargs="+")
    fs.add_argument("--limit", type=_whole, default=20)
    fs.add_argument("--json", action="store_true")
    fw = fe.add_parser("show", help="one feature: its props and links both ways")
    fw.add_argument("id")
    fw.add_argument("--json", action="store_true")
    fr = fe.add_parser("render", help=f"{features.VIEW}, the matrix by domain: checked, or --write")
    fr.add_argument("--write", action="store_true", help=f"write {features.VIEW} at the root (from a worktree)")
    fr.add_argument("--repo", help="the repo whose features (default: the root's)")
    fr.add_argument("--out", help=f"where to write another repo's {features.VIEW} (its worktree; a clone of a public "
                                  "repo of config.json public.repos gets the public render)")
    fr.add_argument("--force", action="store_true", help="--write even when the running engine is not config.json "
                                                         "engine.pin (refused under views.strict)")
    fy = fe.add_parser("sync", help="the statuses named by merged PRs (feat-brain-x: have), on the default "
                                      f"branch only, then {features.VIEW}")
    fy.add_argument("--offline", action="store_true", help="no gh call: only the render")
    for name in ("add", "link"):
        fp = fe.add_parser(name, help="a new feature and its edges" if name == "add" else
                           "append edges to a feature (an existing pair is skipped)")
        fp.add_argument("id", help="feat-<words>, e.g. feat-brain-records" if name == "add" else "the feature")
        if name == "add":
            fp.add_argument("--title", required=True)
            fp.add_argument("--domain", required=True, help=f"its section of {features.VIEW}")
            fp.add_argument("--status", default="planned", choices=list(features.STATUSES))
            fp.add_argument("--value", default="medium", choices=list(features.VALUES), help="strategic value")
            fp.add_argument("--repo", help="the owner repo (default: the root's)")
            fp.add_argument("--module", help="the platform's module, when known")
            fp.add_argument("--prop", action="append", help="key=value prop (repeatable)")
        fp.add_argument("--code", action="append", help="implemented_by: <path>[::<symbol>] in the repo that has the "
                                                        "file (the one of the feature's code first), or "
                                                        "code:<repo>:<path>[::<symbol>] (CodeRef made if missing)")
        fp.add_argument("--test", action="append", help="tested_by: a Test node")
        fp.add_argument("--doc", action="append", help="documented_in: a Doc node")
        fp.add_argument("--spec", action="append", help="specified_by: a Spec node")
        fp.add_argument("--adr", action="append", help="decided_by: an ADR node")
        fp.add_argument("--parent", help="part_of: the parent Feature")
        fp.add_argument("--item", action="append", help="a WorkItem that delivers it")
    fx = fe.add_parser("set", help="key=value, as brain item set (status have|partial|planned|no checked)")
    fx.add_argument("id")
    fx.add_argument("assign", nargs="+")


run = cmd_features
