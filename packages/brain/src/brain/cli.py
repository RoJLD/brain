"""``brain``: one command for {owner}'s records and backlogs, at zero token (Q3, 2026-10-30).

The repo acted on is --root, else the registered project --project NAME (projects.yaml of the Brain repo), else
$BRAIN_ROOT, else the nearest folder above with notes/graph/schema.yaml (a worktree of a registered project keeps its
name). --project with --root: that project's layout at that root (a worktree). --project goes before or after the
subcommand; an alias of a project (its aliases: in projects.yaml) runs as its id, with a notice. Every view takes --project NAME or --all (every registered project), not both: status, projects, resume,
digest, queue, decision pending, batch and view, milestone suggest, spec activate, notify status, alerts, lint rules,
audit, sync, check, refresh, tui, usage, forecast (cost takes --project); status, resume, digest, queue, tui, usage,
cost, audit and permissions take --scope REF too, a node of the scope tree and its subtree (brain scopes);
health, index, up and down take --project to narrow them to that project's stacks and repos (their names are global);
perf reads every project unless --project; timed and memory are machine-wide. A text value written @FILE is read from
FILE; a journal line '-' reads stdin.
brain <project> <subcommand> runs the subcommands of the project's command plugin, named under its plugin: in
projects.yaml (brain.plugins); the plugged projects are listed at the end.
The local ledger the hooks write is $BRAIN_HOME (default ~/.brain). The stacks are declared under each project's
stacks: in projects.yaml (brain.stacks); up, down and health print one line per stack, exit 1 on a failure. The repos
GitNexus indexes are declared under each project's code_index:, the stack that indexes them under its index:
(brain.codeindex). The notification channels and each project's routes per level are declared under notify:
(brain.notify); a secret is named by its environment variable only, and $BRAIN_NOTIFY=off sends nothing. Where
each project's alerts come from (scheduler folders, tasks and their cadences, stacks, alert files, event folders,
levels) is declared under alerts: (brain.alerts).
{owner}: config.json's identity.owner (brain config), filled in by build_parser.
The owner's gestures (brain.gestures) that the command line gates are refused, exit 2, in an agent's session under
config.json guards.owner_strict.
"""

from __future__ import annotations

import argparse
import codecs
import contextlib
import importlib
import os
import sys

from . import __version__, nowindow, plugins
from .commands import _registry as registry

# What brain --version and a command's start import is kept to the few modules above (wi-brain-cli-lazy-imports,
# docs/performance.md): the others are imported in the function that needs them, and a command line loads its own
# command module alone (_modules). tests/test_perf_imports.py fails when a heavy module comes back.

# brain.cli stays the facade of the commands (brain.commands): the names its callers and tests reach through it,
# imported when first reached (__getattr__)
_FACADE_MODULES = ("features", "graph", "links")
_FACADE_STORES = ("_bundle_problems", "_bundles_check", "_check_session_ids", "_check_store", "_merge_marks",
                  "_sync_store", "check_registry")


def __getattr__(name: str):
    if name in _FACADE_MODULES:
        return importlib.import_module(f"{__package__}.{name}")
    if name in _FACADE_STORES:
        return getattr(importlib.import_module(f"{__package__}.commands._stores"), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def build_parser(argv: list[str] | None = None) -> argparse.ArgumentParser:
    """brain's parser: every command's, or with ``argv`` the parsers that command line needs (:func:`_modules`)."""
    mods = registry.load() if argv is None else _modules(argv)
    # the help names the owner by their display name (identity.display_name) and --by defaults to their id
    # (identity.owner): a record never changes for display; a bare --version names no one, so reads no config
    ctx = _context() if mods else registry.Context("", "")
    # the docstring holds the first line and the closing paragraph; each command module's USAGE goes between them
    doc = __doc__.split("\n")
    usage_ = "\n".join(doc[:2] + registry.usage(mods) + [""] + doc[2:]).replace("{owner}", ctx.who).split("\n")
    p = argparse.ArgumentParser(prog="brain", description=usage_[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog="\n".join(usage_[2:-2]))
    p.add_argument("--version", action="version", version=f"brain {__version__}")
    p.add_argument("--root", help="repo to act on (default: $BRAIN_ROOT, else the nearest notes/graph above)")
    p.add_argument("--project", help="a project of the registry (projects.yaml): brain, demo...")
    p.add_argument("--store", help="graph store (default: the project's first store, <root>/notes/graph)")
    sub = p.add_subparsers(dest="cmd", required=True)
    registry.register_all(sub, ctx, mods)   # in ORDER: a new command is a new module of brain.commands
    _project_after(p, registry.no_project(mods))
    return p


def _modules(argv: list[str]) -> tuple:
    """The command modules ``brain ARGV`` needs (wi-brain-cli-lazy-imports): its command word's module alone when a
    module has that name (``brain item show X``, ``brain item --help``); none for brain --version without a command
    word or a help; every one otherwise: brain --help (its epilog lists every command), an alias, a project's plugin
    (brain.plugins tells it from a command by the full list), a typo (argparse's error names every choice)."""
    parts = plugins.split(argv)
    if parts is None:
        return () if "--version" in argv and not _asks_help(argv) else registry.load()
    before, word, _after = parts
    # a bare '-' before the word is argparse's command word, not an option as split reads it
    mod = None if _asks_help(before) or "-" in before else registry.module_of(word)
    return (mod,) if mod is not None else registry.load()


def _asks_help(words: list[str]) -> bool:
    """Whether ``words`` hold -h or --help, or an abbreviation of it argparse accepts (--he)."""
    return any(w == "-h" or (w.startswith("--") and len(w) > 2 and "--help".startswith(w)) for w in words)


def _project_after(parser: argparse.ArgumentParser, skip: set[str]) -> None:
    """--project after the subcommand too (brain status --project acme), on every leaf subcommand but those of
    ``skip`` (the commands' NO_PROJECT: the hooks', memory and sessions, machine-wide)."""
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, sp in action.choices.items():
                if name in skip:
                    continue
                if any(isinstance(a, argparse._SubParsersAction) for a in sp._actions):
                    _project_after(sp, skip)
                elif "--project" not in sp._option_string_actions:
                    sp.add_argument("--project", default=argparse.SUPPRESS,
                                    help="a registered project (same as brain --project)")


def _utf8(stream) -> None:
    """Records and logs are UTF-8; a pipe or a file on Windows defaults to cp1252, and so does NUL, which reports
    isatty() true (wi-brain-nul-stdout-encoding): any stream that is not a tty, or whose encoding is not UTF-8, writes
    UTF-8 with errors=replace. A real console (UTF-8 since Python 3.6) is left alone."""
    if not hasattr(stream, "reconfigure"):
        return
    try:
        utf8 = codecs.lookup(stream.encoding or "ascii").name == "utf-8"
    except LookupError:
        utf8 = False
    if not utf8 or not stream.isatty():
        stream.reconfigure(encoding="utf-8", errors="replace")


def main(argv: list[str] | None = None) -> int:
    """Run ``brain ARGV`` and return its exit code. A projects.yaml that does not parse is one line and exit 2, whatever
    read it first: the owner's name in the help, --project, a plugged project, the command (:func:`_registry_fault`)."""
    try:
        return _main(argv)
    except Exception as exc:
        why = _registry_fault(exc, list(sys.argv[1:] if argv is None else argv))
        if not why:
            raise
        print(f"brain: {why}", file=sys.stderr)
        return 2


def _registry_fault(exc: Exception, argv: list[str]) -> str:
    """What is wrong in the registry when ``exc`` is its own failure to parse, '' for any other error: the registries
    this command line may read (the default one, --root's) are parsed again, and one that fails in the same words is
    the cause. Read on a failure alone."""
    from pathlib import Path

    from . import graph, projects
    fault = (ValueError, graph._yaml().YAMLError)   # ValueError: not UTF-8, or a date that does not exist
    if not isinstance(exc, fault):
        return ""
    roots: list = [None]
    with contextlib.suppress(Exception, SystemExit):
        parts = plugins.split(argv)
        root = plugins._prefix(parts[0]).root if parts else None
        roots += [Path(root).resolve()] if root else []
    for root in roots:
        try:
            projects.raw(root)
        except fault as again:
            if (type(again), str(again)) == (type(exc), str(exc)):
                return f"{projects.registry_file(root)} does not parse: {_where(again)}; fix it, then run again"
        except Exception:  # noqa: BLE001 - another failure than the one to explain
            continue
    return ""


def _where(exc: Exception) -> str:
    """The line and what is wrong there, on one line, none of the file's text: YAML's mark, a byte that is not UTF-8."""
    mark = getattr(exc, "problem_mark", None) or getattr(exc, "context_mark", None)
    if mark is not None:
        what = ", ".join(t for t in (getattr(exc, "context", None), getattr(exc, "problem", None)) if t)
        began = getattr(exc, "context_mark", None)
        since = f" (begun line {began.line + 1})" if began is not None and began.line != mark.line else ""
        return f"line {mark.line + 1}: {' '.join(what.split())}{since}"
    if isinstance(exc, UnicodeDecodeError):
        line = exc.object[:exc.start].count(b"\n") + 1
        return f"line {line}: a byte that is not UTF-8"
    return " ".join(str(exc).split())


def _main(argv: list[str] | None) -> int:
    nowindow.install()  # under pythonw.exe, a scheduled task's: each git or gh would otherwise open a window
    if sys.stdout is None:  # pythonw.exe has no console: argparse's help writes to a stream, so give it one
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    for stream in (sys.stdout, sys.stderr):
        _utf8(stream)
    real_run = argv is None
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser(argv)   # the parsers this command line needs alone: brain --version reads no command module
    commands = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction)).choices
    code = _plugged(argv, commands)   # brain <project> ...: its plugin's subcommands (brain.plugins)
    if code is not None:
        return code
    if plugins.split(argv) is None and {"-h", "--help"} & set(argv):   # brain --help lists the plugged projects
        lines = plugins.help_lines()
        if lines:
            parser.epilog = "\n".join([parser.epilog or "", "", *lines])
    args = _canonical(parser.parse_args(argv))
    why = _refusal(argv)
    if why:
        print(f"brain: {why}", file=sys.stderr)
        return 2
    from . import selftime, shutdown
    try:
        # a signal stops the command once its current write is whole, its locks released (brain.shutdown)
        with shutdown.graceful(), selftime.run(selftime.command_task(args)), _yaml_cache(args):  # exec, error events
            return _dispatch(args)
    except Exception as exc:
        from .tiers import TierError   # here: read on a failure alone
        if not isinstance(exc, TierError):
            raise
        print(f"brain: {exc}", file=sys.stderr)   # a profile config.json declares wrong, whatever command reads it
        return 2
    except shutdown.Stopped as exc:
        print(f"brain: stopped by {exc.name}; the write in progress was finished or rolled back", file=sys.stderr)
        if real_run:   # the brain command itself, not a caller of main(): on POSIX it dies by the signal
            sys.stderr.flush()
            shutdown.die(exc)
        return exc.exit_code


def _yaml_cache(args):
    """The YAML memo kept on disk for the command's run, in <BRAIN_HOME>/cache/yaml (research_graph.yamlio's
    disk_cache, wi-brain-perf-budgets): a read command parses only the store files changed since a command last read
    them; and the snapshots of what a read builds (a store's graph, the other stores' nodes, the records), in
    <BRAIN_HOME>/cache/index (research_graph.snapshots): a read of unchanged stores opens one file per result. The
    YAML cache takes files of class private or below, the index results of class confidential or below while its
    folder is sealed (brain.yamlcache, fail closed). A research_graph without them (a pinned one older than this
    engine) or a home that cannot be named: none."""
    try:
        from research_graph import yamlio

        from . import paths, yamlcache
        from .commands._common import root_of
        home = paths.brain_home() / "cache"
        allow, allow_index = yamlcache.gates(root_of(args), home / "index")
        stack = contextlib.ExitStack()
        stack.enter_context(yamlio.disk_cache(home / "yaml", allow))
    except Exception:  # noqa: BLE001 - no cache is a slower run, never a failed one
        return contextlib.nullcontext()
    try:   # the snapshots of what a read builds (research_graph.snapshots), up to confidential in a sealed folder
        from research_graph import snapshots
        stack.enter_context(snapshots.disk_index(home / "index", allow_index))
    except Exception:  # noqa: BLE001 - a research_graph without it: the YAML cache alone
        pass
    return stack


def _canonical(args):
    """``args`` with --project's alias read as its project's id, said once on stderr (brain.projectids)."""
    from . import projectids
    from .commands._common import root_of
    if getattr(args, "project", None):
        args.project = projectids.canonical(args.project, root_of(args))
    return args


def _plugged(argv: list[str], commands) -> int | None:
    """A plugin's subcommand run (``brain <project> ...``, brain.plugins): its exit code; None when ``argv`` names
    none. A BRAIN_NOW or BRAIN_FAULT this engine cannot read refuses it as it refuses a command (exit 2)."""
    plugged = plugins.target(argv, commands)
    if plugged is None:
        return None
    from . import faults
    try:
        faults.check()
    except faults.FaultError as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 2
    before, name, ref, after = plugged
    return plugins.run(before, name, ref, after, _context(), _project_root)


def _refusal(argv: list[str]) -> str:
    """Why the command must not run ('' when it may): an owner's gesture an agent's session runs past the hook
    (brain.gestures), or a BRAIN_NOW or BRAIN_FAULT this engine cannot read (brain.faults: a value not understood
    never plays another failure than the one asked)."""
    from . import faults, gestures
    why = gestures.cli_refusal(argv)
    if why:
        return why
    try:
        faults.check()
    except faults.FaultError as exc:
        return str(exc)
    return ""


def _context() -> registry.Context:
    from . import config
    return registry.Context(who=config.name_of(), by=config.owner_of())


def _dispatch(args) -> int:
    """The command's module runs it: its early handler first, before any root is resolved (a hook, a machine-wide
    command, a repo that may hold no graph store), then its run with the project's root."""
    command = registry.owner(args.cmd)
    early = getattr(command, "early", None)
    if early is not None:
        code = early(args)
        if code is not None or not hasattr(command, "run"):
            return code
    return command.run(args, _project_root(args))


def _project_root(args):
    """The root a command runs at: --root, else --project's root (the worktree of it run from), else $BRAIN_ROOT or
    the nearest notes/graph above; sets ``args.project_obj`` for --project (a plugin's run too, brain.plugins)."""
    from . import paths, projects
    from .commands._common import root_of
    root = root_of(args)
    if args.project:
        args.project_obj = projects.get(args.project, root)
        root = args.project_obj.root
        if not args.root:  # run from a worktree of the project's repo: that worktree is the root (wi-brain-root-from-cwd)
            wt = projects.cwd_worktree(args.project_obj)
            if wt is not None:
                args.project_obj = projects.get(args.project, wt)
                root = wt
    return root or paths.find_root()


if __name__ == "__main__":
    sys.exit(main())
