"""``brain modules``: the module map: each open item's module against the store's modules.yaml (or the registry
config.json modules.store names), the generated view notes/modules_graph.md, the import's checks and report.
"""

from __future__ import annotations

import json
from pathlib import Path

from .. import hubentries, modulemap, modules, presets, skew
from ._common import _project, _store, _store_label
from ._stores import _module_view

ORDER = 30   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 40   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain modules [--write] [--force] [--check] [--diff [REF]] [--personas] [--json]   the module map: each open item's
                 props.module (and props.modules_secondary) against the store's modules.yaml (a store without one
                 reads the registry config.json modules.store names); the view notes/modules_graph.md (beside the
                 store's board when it is not in notes/; per module its phase, status, items done and open, and
                 the gaps, and how many features and done items are placed; for an imported registry, the counts by
                 brick, the documents read and their divergences; for a map, the realisations and their gaps; the
                 placement: every node's organ by node type, by hand, derived from its links, split or unplaced, and
                 the hand placements its links contradict, brain.organ_placement; --json: placement),
                 written by brain sync; --check: the open items with no module, or a module the registry does not
                 know, the imported entries' fields and the map's (the modules, capabilities, projects and paths it
                 names; a wanted module with nothing that builds it; personas.yaml beside the registry: its
                 version, shape, and the bricks and modules it names) (exit 1),
                 then, as warnings, the features and done items with none and a dormant wanted module (brain check
                 warns of all of it);
                 --diff: what changed in the registry since its version at REF (default HEAD): modules added and
                 removed, document fields and hand fields changed;
                 --personas: the two checks of each preset of personas.yaml: its set closed under the map's hard
                 dependencies (open, incomplete while a module's are unclassified, or closed), and a preset without
                 AI pulling no AI module nor a distribution that ships one (exit 1 when one is open or violated;
                 from a store that reads another's registry, the file beside that registry; never with --check or
                 --diff; --json: {problems, presets});
                 --entries [--brick B] [--json]: the page a person opens, one line per realisation that names one by
                 its entry (a stack of projects.yaml, whose open is the URL, or a url), in the registry's order; one
                 with no address keeps its line, with its problem, never dropped (exit 0); --brick B: that brick's
                 modules only, an unknown brick refused; alone, like --personas; --json: {v: 1, entries: [{module,
                 name, brick, project, label, url, stack}]}, url null and a problem where there is no address;
                 under config.json views.strict, another engine than engine.pin writes nothing (--force)
"""
DECLARE = {   # what each form does (brain.commands._declare)
    "modules": {"kind": "read", "flags": {"--write": "write"}, "hide": ("--force", "--entries", "--brick"),
                "expose": "graph"},
}


def cmd_modules(args, root: Path) -> int:
    """brain modules (brain.modules): the view printed, written with --write; --check: the module map's problems;
    --diff: what changed in the registry since a git ref."""
    _options(args)
    store = _store(args, root)
    if not modules.applies(store, root):
        raise SystemExit(_no_registry(root, store))
    if args.entries:
        return _entries(args, root, store)
    if args.write and skew.refuse_view(root, "modules --write", args.force, f"the committed {modules.FILE}"):
        return 1
    if args.write:   # first, so --write --check writes the view and then checks the map
        view = _module_view(_project(args, root), root, store)
        print(f"view: {view} " + ("written" if modules.write(root, store, _store_label(root, store), view)
                                  else "unchanged"))
    if args.personas:
        return _personas(args, root, store)
    if args.diff is not None or args.check:
        return _report(args, root, store)
    if args.json:
        print(json.dumps(modules.data(store, root), indent=1, ensure_ascii=False, default=str))   # a YAML date
    elif not args.write:
        print(modules.render(store, _store_label(root, store), root), end="")
    return 0


def _options(args) -> None:
    """The options that do not go together are refused: never one silently dropped for the other."""
    report = args.check or args.diff is not None
    if args.personas and report:
        raise SystemExit("brain modules: --personas runs alone: run --check or --diff apart")
    if args.brick is not None and not args.entries:
        raise SystemExit("brain modules: --brick goes with --entries")
    if args.entries and (args.personas or report or args.write):
        raise SystemExit("brain modules: --entries runs alone: run --personas, --check, --diff or --write apart")


def _entries(args, root: Path, store: Path) -> int:
    """brain modules --entries: the realisations' pages (brain.hubentries), text or --json; an entry with no address
    is a line like another: exit 0."""
    doc = hubentries.document(store, root, args.brick)
    print(json.dumps(doc, indent=1, ensure_ascii=False) if args.json else "\n".join(hubentries.lines(doc)))
    return 0


def _personas(args, root: Path, store: Path) -> int:
    """brain modules --personas: the two checks of each preset (brain.presets), text or --json {problems, presets};
    exit 1 when personas.yaml is refused or a preset is open or violated. A store that reads another's registry
    (config.json modules.store) checks the file of the store that keeps it: brain check says its faults once, on
    that store, but an explicit run never passes on a file it skipped."""
    owner, read = store, ""
    if not (store / modules.REGISTRY).is_file():
        found_at = modules.lookup(store, root)
        if found_at is not None:
            read, owner = found_at
    found, wrong = presets.report(owner, root), presets.problems(owner, root)
    failed = bool(wrong) or any(presets.failed(r) for r in found)
    if args.json:
        print(json.dumps({"problems": wrong, "presets": found}, indent=1, ensure_ascii=False))
        return 1 if failed else 0
    head = [f"{presets.FILE} of {read} (the registry this store reads)"] if read else []
    print("\n".join(head + wrong + presets.lines(found)))
    return 1 if failed else 0


def _no_registry(root: Path, store: Path) -> str:
    wanted = modules.named(root, store)
    return (f"brain modules: no {modules.REGISTRY} in {store} (the registry of modules)"
            + (f", and config.json modules.store {wanted!r} names no store of the registry that keeps one"
               if wanted else ""))


def _report(args, root: Path, store: Path) -> int:
    """--diff, then --check; with both and --json, one JSON object (never text then JSON)."""
    if args.diff is not None and args.check and args.json:
        found = _problems(root, store)
        print(json.dumps({"diff": _diff_data(args, root, store), "problems": found}, indent=1, ensure_ascii=False))
        return 1 if found else 0
    if args.diff is not None:
        _diff(args, root, store)
    return _check(args, root, store) if args.check else 0


def _diff_data(args, root: Path, store: Path) -> dict:
    """brain.modules.diff of the registry against its version at --diff's ref, with its label and the ref; a ref
    that is no commit, or a registry there that does not parse, ends the command (never read as « all new »)."""
    try:
        old = modules.at_ref(modules.registry_file(store, root), args.diff)
    except ValueError as exc:
        raise SystemExit(f"brain modules --diff: {exc}") from exc
    return {"registry": modules.registry_label(store, _store_label(root, store), root), "ref": args.diff,
            **modules.diff(old, modules.registry(store, root) or [])}


def _diff(args, root: Path, store: Path) -> None:
    """brain modules --diff [REF]: what changed in the registry since its version at REF, text or --json."""
    d = _diff_data(args, root, store)
    if args.json:
        print(json.dumps(d, indent=1, ensure_ascii=False))
    else:
        print("\n".join(modules.diff_lines(d, d["registry"], args.diff)))


def _problems(root: Path, store: Path) -> list[str]:
    """What brain modules --check refuses: the imported entries', the map's (brain.modulemap), the open items'."""
    return (modules.registry_problems(store, root) + modulemap.problems(store, root) + presets.problems(store, root)
            + modules.problems(store, root))


def _check(args, root: Path, store: Path) -> int:
    """brain modules --check: the imported entries' and the open items' problems (exit 1), then the warnings."""
    found = _problems(root, store)
    if args.json:
        print(json.dumps(found, indent=1))
        return 1 if found else 0
    print("\n".join(found) or "module map: every open item placed")
    for line in modules.warnings(store, root) + modulemap.warnings(store, root) + presets.warnings(store, root):
        print(f"warning: {line}")
    return 1 if found else 0


def register(sub, ctx) -> None:
    mo = sub.add_parser("modules", help="the module map: each open item's module against the store's modules.yaml, "
                                        "the generated view notes/modules_graph.md")
    mo.add_argument("--write", action="store_true", help="write notes/modules_graph.md (brain sync does)")
    mo.add_argument("--force", action="store_true", help="--write even when the running engine is not config.json "
                                                         "engine.pin (refused under views.strict)")
    mo.add_argument("--check", action="store_true", help="the open items with no module or an unknown one, and the "
                                                         "imported entries' fields (exit 1)")
    mo.add_argument("--diff", nargs="?", const="HEAD", default=None, metavar="REF",
                    help="what changed in the registry since its version at the git ref REF (default HEAD): the "
                         "modules added and removed, the document fields and the hand fields changed")
    mo.add_argument("--personas", action="store_true",
                    help="the two checks of each preset of personas.yaml beside the registry: closed under the hard "
                         "dependencies, and no AI module for a preset without AI (exit 1 when one fails)")
    mo.add_argument("--entries", action="store_true",
                    help="the page a person opens for each realisation that names one (its entry: a stack's open, or "
                         "a url); one with no address keeps its line, with its problem")
    mo.add_argument("--brick", default=None, metavar="B", help="with --entries, the modules of that brick only")
    mo.add_argument("--json", action="store_true", help="the map as JSON (each module's counts, the problems); with "
                                                        "--check, the problems; with --diff, the changes; with both, "
                                                        "one object {diff, problems}; with --personas, "
                                                        "{problems, presets}; with --entries, {v: 1, entries}")


run = cmd_modules
