"""wi-brain-cli-lazy-imports: a command line loads its own command module alone (brain.cli._modules); its parser is
the full parser's, every documented ``brain ...`` line parses alike either way, and brain --version reads no command
module."""

import argparse
import contextlib
import io
import re
import shlex
from pathlib import Path

import pytest

import help_dump
from brain import cli
from brain.commands import _registry

PKG = Path(__file__).resolve().parents[1]


@pytest.fixture
def full(monkeypatch):
    """The full parser, built in the test (the conftest's BRAIN_HOME and identity), at a fixed help width."""
    monkeypatch.setenv("COLUMNS", "120")
    return cli.build_parser()


def _sub(parser: argparse.ArgumentParser, name: str) -> argparse.ArgumentParser:
    action = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    return action.choices[name]


def test_each_command_alone_builds_the_parser_and_help_of_the_full_one(full):
    """Every command module through the lazy path: its parser alone registered, each of its subparsers' help and
    arguments as the full parser's (--project after its leaves included)."""
    names = [m.__name__.rsplit(".", 1)[1].replace("_", "-") for m in _registry.load()]
    assert len(names) >= 100
    for name in names:
        lazy = cli.build_parser([name, "--help"])
        commands = next(a for a in lazy._actions if isinstance(a, argparse._SubParsersAction)).choices
        module = _registry.module_of(name)
        assert module is not None and set(commands) == {name, *getattr(module, "ALIASES", ())}, name
        assert help_dump.dump(_sub(lazy, name)) == help_dump.dump(_sub(full, name)), name


def test_the_modules_a_command_line_needs():
    item = _registry.module_of("item")
    assert cli._modules(["item", "show", "wi-a"]) == (item,)
    assert cli._modules(["--root", ".", "--project", "acme", "item", "--help"]) == (item,)
    assert cli._modules(["--proj", "acme", "item"]) == (item,)            # an abbreviation argparse accepts
    assert cli._modules(["merge-check"]) == (_registry.module_of("merge-check"),)   # - read as _
    assert cli._modules(["--version"]) == ()                               # no command module at all
    every = _registry.load()
    for argv in (["--help"], ["-h", "item"], ["--he", "item"], ["--version", "--help"], [], ["lessons"],
                 ["nosuch"], ["acme", "run"], ["_registry"], ["--root", "."], ["merge_check"], ["-", "status"]):
        assert cli._modules(argv) == every, argv   # the epilog, an alias, a plugin, a typo: the full list


def test_the_one_module_path_errors_and_dispatches_as_before(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["nosuch"])
    err = capsys.readouterr().err
    assert exc.value.code == 2 and "invalid choice: 'nosuch'" in err and "item" in err   # every choice named
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0 and capsys.readouterr().out.startswith("brain ")
    with pytest.raises(SystemExit) as exc:
        cli.main(["lessons", "--help"])   # an alias: the full parser, its module's parser
    assert exc.value.code == 0 and "usage: brain lesson " in capsys.readouterr().out


def _doc_lines() -> list[tuple[str, str]]:
    """Every ``brain <command> ...`` line of the brain package's README and docs, as a reader would type it."""
    files = [PKG / "README.md", *sorted((PKG / "docs").rglob("*.md"))]
    out = []
    for f in files:
        for line in f.read_text(encoding="utf-8").splitlines():
            for m in re.finditer(r"(?:^|`)(brain [a-z][^`#|<>]*)", line.strip()):
                out.append((f.name, m.group(1).strip()))
    return out


def _parse(parser: argparse.ArgumentParser, words: list[str]):
    """The namespace ``words`` parse to, or the exit code and message of the refusal."""
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            return vars(parser.parse_args(words))
    except SystemExit as exc:
        return ("exit", exc.code, err.getvalue().split("error:")[-1].strip())


def test_every_brain_line_of_the_docs_parses_alike_through_its_command_alone(full):
    """The docs' lines through the real parser, the one a command line gets (its command's module alone), and the
    full one: the same namespace, or the same refusal (a line with a placeholder may fail both)."""
    FULL = full
    lines = _doc_lines()
    assert len(lines) >= 500, len(lines)
    parsed = 0
    for name, line in lines:
        try:
            words = shlex.split(line.replace("[", " ").replace("]", " ").replace("...", " "))[1:]
        except ValueError:   # a quote the line leaves open
            continue
        if not words or "-h" in words or "--help" in words:
            continue
        full, lazy = _parse(FULL, words), _parse(cli.build_parser(words), words)
        if isinstance(full, tuple):   # a refusal: both refuse, with the same message but a choice list's
            assert isinstance(lazy, tuple), f"{name}: {line!r}: the full parser refuses it, its command alone not"
            same = lazy[:2] if "invalid choice" in full[2] else lazy
            assert same == (full[:2] if "invalid choice" in full[2] else full), f"{name}: {line!r}: {lazy} != {full}"
            continue
        assert lazy == full, f"{name}: {line!r}"
        parsed += 1
    assert parsed >= 300, parsed


def test_a_command_runs_with_the_yaml_memo_on_disk_in_its_home(monkeypatch):
    """wi-brain-perf-budgets: the command's run reads the store files through <BRAIN_HOME>/cache/yaml; the block
    closed with it."""
    from research_graph import yamlio
    if not hasattr(yamlio, "disk_cache"):
        pytest.skip("a research_graph older than this engine (the pinned one): no disk cache")
    from brain import paths
    monkeypatch.delenv(yamlio.CACHE_ENV, raising=False)
    seen = []
    monkeypatch.setattr(cli, "_dispatch",
                        lambda args: seen.append(yamlio._disk[-1][0] if yamlio._disk else None) or 0)
    assert cli.main(["items"]) == 0
    assert seen == [str(paths.brain_home() / "cache" / "yaml")] and not yamlio._disk


def test_the_facade_names_resolve_when_reached():
    from brain import features, graph, links
    from brain.commands import _stores
    assert (cli.features, cli.graph, cli.links) == (features, graph, links)
    assert cli.check_registry is _stores.check_registry and cli._sync_store is _stores._sync_store
    with pytest.raises(AttributeError):
        _ = cli.no_such_name
