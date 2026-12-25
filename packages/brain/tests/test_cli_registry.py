"""wi-brain-cli-registry: each top-level command is a module of brain.commands; brain.cli builds the parser from them
and dispatches; brain audit flags a command outside the registry (check cmd.registry)."""

import argparse
import re
import types
from pathlib import Path

import pytest

import help_dump
from brain import audit, audit_measure, cli, commands, inventory
from brain.commands import _registry
from brain.commands import (bundle, capture, check, code_map, collisions, decision, formats, ipc, lint, memory,
                            merge_check, merge_driver, merge_ready, milestone, probes, profile, quiet, refresh, release,
                            resume, retro, sessions, spec)
from test_audit import README, _measure

MODULES = _registry.load()


def test_every_command_module_keeps_the_contract():
    assert {m.__name__.rsplit(".", 1)[1] for m in MODULES} == set(commands._names())
    assert len(MODULES) >= 55 and not any(n.startswith("_") for n in commands._names())
    owners = _registry.register_all(argparse.ArgumentParser().add_subparsers(), _registry.Context("Ada", "ada"))
    for m in MODULES:
        assert isinstance(m.ORDER, int) and callable(m.register), m.__name__
        assert callable(getattr(m, "run", None)) or callable(getattr(m, "early", None)), m.__name__
        assert any(o is m for o in owners.values()), f"{m.__name__} registers no command"
    orders = [m.ORDER for m in MODULES]
    usage_orders = [m.USAGE_ORDER for m in MODULES if getattr(m, "USAGE", "")]
    assert len(set(orders)) == len(orders) and len(set(usage_orders)) == len(usage_orders)   # one place each
    assert owners["doctor"] is owners["profile"] and owners["lessons"] is owners["lesson"]   # an alias, its module
    assert {"capture", "announce", "memory", "sessions", "quiet", "probes", "mcp", "ipc", "release", "telemetry",
            "notes", "migrate"} <= _registry.no_project()   # pinned: none of them gains --project; a new one adds none


def test_the_help_of_every_parser_formats_and_a_second_build_is_the_same(monkeypatch):
    """help_dump.py is the move's proof (its output before and after, diffed); here every parser formats its help,
    and a second build_parser in the same process gives the same text: no module's import replaced a registry
    function (brain.commands.usage, the command, once shadowed the usage lines' function of the same name)."""
    monkeypatch.setenv("COLUMNS", "120")
    first = help_dump.dump(cli.build_parser())
    assert help_dump.dump(cli.build_parser()) == first
    paths = [" ".join(p) for p, _ in help_dump.walk(cli.build_parser())]
    assert len(paths) >= 149 and {"brain record sr", "brain vault recipient add", "brain doctor list"} <= set(paths)
    assert "{owner}" not in first and "Ada's decision queue" in first
    epilog = cli.build_parser().epilog
    assert epilog.startswith("  brain record sr ") and "\n\nThe repo acted on is --root" in epilog
    assert epilog.index("  brain features list") < epilog.index("  brain modules [--write]")   # USAGE_ORDER, not ORDER


@pytest.mark.parametrize("line", ["item add", "item set", "item close", "doctor", "lessons"])
def test_a_command_and_each_of_its_arguments_say_what_they_do(line):
    """brain --help and brain <command> --help list a parser or an argument without help by its bare name."""
    parser, listed = cli.build_parser(), {}
    for word in line.split():
        sub = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
        parser = sub.choices[word]
        # an entry's metavar is its name, then its aliases: "profile (doctor)"
        listed = {name: c.help for c in sub._choices_actions for name in re.findall(r"[\w-]+", c.metavar)}
    assert listed.get(line.split()[-1]), f"brain {line}: no help line in the list of commands"
    assert [a.option_strings or a.dest for a in parser._actions if not a.help] == []


# Before the registry, cli._dispatch ran these before any root was resolved (a hook, a machine-wide command, a repo
# that may hold no graph store): their module defines early, and no run; decision, resume and check define both (early
# for announce, --hook and --public only), and profile (early when no root is found: a first install); every other
# command needs the project's root (run only). Each module declares its phase (PHASE), its aliases and its NO_PROJECT
# in its own file (wi-brain-cli-registry-declared): no shared list here, which every command PR used to edit; a sample
# stays pinned (a new command never joins it): the move of one of them is a change to review.
SAMPLE = {"early": (bundle, capture, ipc, memory, merge_check, merge_driver, merge_ready, probes, quiet, release,
                    sessions),
          "both": (check, decision, lint, profile, resume),
          "run": (code_map, collisions, formats, milestone, refresh, retro, spec)}


def test_every_command_module_declares_its_phase_aliases_and_no_project():
    assert _registry.undeclared() == []
    for ph, mods in SAMPLE.items():
        assert {m.__name__: _registry.phase(m) for m in mods} == {m.__name__: ph for m in mods}
        assert all(m in MODULES and _registry.handled(m) == ph for m in mods)
    by_name = {m.__name__.rsplit(".", 1)[1]: m for m in MODULES}
    assert by_name["profile"].ALIASES == ("doctor",) and by_name["lesson"].ALIASES == ("lessons",)


def test_a_declaration_that_disagrees_is_listed(monkeypatch):
    def run(args, root):
        return 0

    def early(args):
        return None

    def register(sub, ctx):
        sub.add_parser("fake").add_subparsers().add_parser("leaf")

    fake = types.ModuleType("brain.commands.fake")
    fake.__dict__.update(ORDER=1, register=register, run=run)
    monkeypatch.setattr(_registry, "load", lambda: (fake,))
    assert _registry.undeclared() == []   # run only, no PHASE: the default
    fake.early = early
    assert _registry.undeclared() == ["fake: PHASE 'run', its handlers give 'both'"]
    fake.PHASE, fake.NO_PROJECT, fake.ALIASES = "both", ("leaf",), ()
    assert _registry.undeclared() == []   # a nested parser's name is one NO_PROJECT may hold
    del fake.run
    fake.NO_PROJECT, fake.ALIASES = ("nope",), ("fakes",)
    assert _registry.undeclared() == [
        "fake: PHASE 'both', its handlers give 'early'",
        "fake: registers ['fake'], declares ['fake', 'fakes'] (its file name, then ALIASES)",
        "fake: NO_PROJECT names ['nope'], parsers it does not register"]
    fake.run, fake.PHASE, fake.ALIASES, fake.NO_PROJECT = run, "run", (), ("fake",)
    del fake.early
    assert _registry.undeclared() == [
        "fake: NO_PROJECT on a run-only command (it needs the project's root: declare early)"]


def test_brain_cli_adds_no_parser_itself():
    assert audit_measure._parsers_added(Path(cli.__file__).read_text(encoding="utf-8")) == []


def _fake(**handlers):
    return types.SimpleNamespace(__name__="brain.commands.fake", **handlers)


def test_the_dispatch_runs_early_first_then_run_with_the_root(monkeypatch, tmp_path):
    seen = []
    with monkeypatch.context() as m:
        m.setitem(_registry._OWNERS, "fake", _fake(early=lambda a: seen.append("early"),
                                                   run=lambda a, root: seen.append(root) or 7))
        args = argparse.Namespace(cmd="fake", root=str(tmp_path), project=None)
        assert cli._dispatch(args) == 7 and seen == ["early", tmp_path.resolve()]   # early's None: on to run
        m.setitem(_registry._OWNERS, "fake", _fake(early=lambda a: 3, run=lambda a, root: 1 / 0))
        assert cli._dispatch(args) == 3                                              # early's code: run never runs
        m.setitem(_registry._OWNERS, "fake", _fake(early=lambda a: None))
        assert cli._dispatch(args) is None                                           # no run: early's, even None
    assert "fake" not in _registry._OWNERS


REGISTRY = {
    "README.md": README,
    "src/a/__init__.py": "",
    "src/a/cli.py": "from a.commands import _registry\n\ndef main():\n    _registry.load()\n",
    "src/a/commands/__init__.py": "import pkgutil\n\n\ndef _names():\n    return [m.name for m in "
                                  "pkgutil.iter_modules(__path__)]\n",
    "src/a/commands/hello.py": "def register(sub, ctx):\n    sub.add_parser('hello')\n\n\ndef run(args, root):\n"
                               "    return 0\n",
    "src/a/commands/_common.py": "def helper():\n    pass\n",
}


def _registry_found(files: dict) -> dict:
    res = _measure({"a": files})
    return {f["unit"]: f for f in res["repos"][0]["findings"] if f["check"] == "cmd.registry"}


def test_audit_flags_a_parser_added_outside_the_registry_and_a_module_without_register():
    assert _registry_found(REGISTRY) == {}
    bad = dict(REGISTRY, **{
        "src/a/cli.py": "def main(sub):\n    sub.add_parser('stray').add_subparsers().add_parser('leaf')\n",
        "src/a/commands/half.py": "def run(args, root):\n    return 0\n"})
    found = _registry_found(bad)
    assert set(found) == {"src/a/cli.py", "src/a/commands/half.py"}
    assert "adds 2 parser(s) itself, outside the command registry: stray, leaf" in found["src/a/cli.py"]["why"]
    assert found["src/a/commands/half.py"]["fix"].startswith("define register(sub, ctx)")
    assert audit.CHECKS["cmd.registry"].scout == "new+left" and audit.RULESET >= 5
    plain = dict(bad, **{"src/a/commands/__init__.py": ""})   # a commands/ package that lists nothing: no registry
    assert _registry_found(plain) == {}


def test_audit_takes_a_register_a_command_module_imports():
    """The review of wi-brain-cli-registry: inventory.has_symbol reads definitions only, so a module whose register
    comes from an import was flagged although the registry finds it."""
    run = "\n\n\ndef run(args, root):\n    return 0\n"
    found = _registry_found(dict(REGISTRY, **{
        "src/a/commands/_impl.py": "def register(sub, ctx):\n    sub.add_parser('via')\n\n\ndef reg(sub, ctx):\n"
                                   "    sub.add_parser('alias')\n",
        "src/a/commands/via.py": "from ._impl import register" + run,
        "src/a/commands/alias.py": "from ._impl import reg as register" + run,
        "src/a/commands/other.py": "from ._impl import reg" + run}))
    assert set(found) == {"src/a/commands/other.py"}   # reg is not register


def test_the_engines_own_registry_passes_its_audit_check():
    root = Path(__file__).resolve().parents[3]
    if not (root / ".git").exists():
        pytest.skip("not a git checkout")
    rf = inventory.collect(inventory.work_tree(root), "brain")
    assert [f["unit"] for f in audit.registry_findings("brain", rf)] == []
    assert inventory.facts(rf.tree, "packages/brain/src/brain/commands/__init__.py").discovers


# --- the command lines of the docs and procedures ---

ENGINE = Path(__file__).resolve().parents[3]
# What a doc names that is not a command of this engine, on purpose: a design not built, or the example of a plugin
NOT_COMMANDS = {
    "adopt": "S6's publication of a machine's heartbeat, not built", "concept": "a later release's (docs/concepts.md)",
    "config migrate": "the design's name for brain migrate", "context": "the graph RAG, not built",
    "demo": "the example of a plugged project", "hello": "the example of a command module",
    "library": "the reference library, not built", "loop": "no runner yet (docs/loops.md)",
    "my-alerter": "the example of a task that would fail", "notes sync": "a later item's",
    "spec context": "the source it will read is said (docs/revisit.md)", "template": "a later item's migration"}


def _command_lines(text: str):
    """The brain command lines of a Markdown text: a code block's lines and the inline code that starts with brain."""
    fence = re.compile(r"^\s*```[^\n]*\n(.*?)^\s*```", re.S | re.M)
    for m in fence.finditer(text):
        for line in re.sub(r"\\\n\s*", " ", m.group(1)).splitlines():
            if line.strip().startswith("brain "):
                yield re.split(r"\s+#\s|\s{3,}", line.strip())[0]
    for m in re.finditer(r"`(brain [^`]+)`", fence.sub("", text)):
        yield " ".join(m.group(1).split())


def _drift(line: str, parser: argparse.ArgumentParser) -> str:
    """What ``line`` (a command or its synopsis) names that the parser does not know: a command, or an option of
    neither the command, those above it nor those under it; "" when it knows them all. A value is not judged."""
    line = re.sub(r"\"[^\"]*\"|'[^']*'|\$\([^)]*\)", "Q", line)
    line = re.split(r"\s(?:&&|\|\||;|>)\s|;\s|\s\|\s(?![\[-])", line)[0]
    options, path, valued = {}, [], False

    def subcommands(p):
        return next((a.choices for a in p._actions if isinstance(a, argparse._SubParsersAction)), {})

    def add(p):
        options.update({o: a for a in p._actions for o in a.option_strings})
    add(parser)
    for word in line.split()[1:]:
        if valued:
            valued = False
        elif word in options:
            valued = options[word].nargs is None
        elif word in subcommands(parser):
            parser = subcommands(parser)[word]
            path.append(word)
            add(parser)
        elif subcommands(parser) and re.fullmatch(r"[a-z][a-z-]+", word):
            return " ".join([*path, word])
        elif not word.startswith(("-", "[")):
            break
    under = [parser]
    while under:
        p = under.pop()
        add(p)
        under += subcommands(p).values()
    wrong = [o for o in re.findall(r"(?<![\w-])--[a-z][\w-]*", line)
             if not any(known.startswith(o) for known in options)]   # argparse takes an option's prefix
    return " ".join([*path, *wrong]) if wrong else ""


def test_drift_reads_a_command_and_its_synopsis():
    p = cli.build_parser()
    for line in ("brain lesson list --json", "brain --project lab graphs --json", "brain item add|link",
                 "brain journal last [N] [--titles] [--json]", "brain check --public && git push --tags",
                 'brain journal add --title "a --word" "x"', "brain msg key [init [--rotate] | add MACHINE AGE1...]"):
        assert _drift(line, p) == "", line
    assert _drift("brain lots", p) == "lots" and _drift("brain notes sync --apply", p) == "notes sync"
    assert _drift("brain lesson list [--jsn]", p) == "lesson list --jsn"


def test_every_command_line_of_the_docs_and_procedures_is_the_parsers():
    """A command line in prose is never run, so it drifts from the parser (lesson les-brain-doc-cli-drift): each
    names a command and options that exist, or what NOT_COMMANDS says is not built."""
    files = [ENGINE / "README.md", ENGINE / "SECURITY.md", ENGINE / "CONTRIBUTING.md", *(ENGINE / "docs").glob("*.md"),
             ENGINE / "packages" / "brain" / "README.md", *(ENGINE / "packages" / "brain" / "docs").rglob("*.md"),
             *(Path(cli.__file__).parent / "procedures").rglob("*.md")]
    parser, read, found = cli.build_parser(), 0, []
    for f in sorted(files):
        for line in _command_lines(f.read_text(encoding="utf-8")):
            read += 1
            wrong = _drift(line, parser)
            if wrong and not any(wrong == n or wrong.startswith(n + " ") for n in NOT_COMMANDS):
                found.append(f"{f.relative_to(ENGINE).as_posix()}: `{line}`: {wrong}")
    assert read > 1000 and not found, "\n".join(found)
