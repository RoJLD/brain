"""wi-brain-registry-unreadable-traceback: a projects.yaml that does not parse ends any command in one line (the file,
the line, what is wrong), exit 1, never a traceback; another error stays one."""

import subprocess

import pytest
import yaml
from brain import cli, config, graph, paths, projects

CUT = "app:\n  root: .\n  aliases: [old, older\n"   # saved half-written, in the middle of a list


@pytest.fixture
def registry(tmp_path, monkeypatch):
    f = tmp_path / "projects.yaml"
    monkeypatch.setenv("BRAIN_PROJECTS", str(f))
    return f


@pytest.mark.parametrize("line", [
    "next", "projects", "status", "health", "--project app health", "--project app next",
    "health --project app --json"])
def test_a_cut_registry_is_one_line_and_exit_1(registry, capsys, line):
    registry.write_text(CUT, encoding="utf-8")
    assert cli.main(line.split()) == 1
    out, err = capsys.readouterr()
    assert out == "" and err.count("\n") == 1 and "Traceback" not in err
    assert str(registry) in err and "line 4" in err and "(begun line 3)" in err
    assert "older" not in err   # none of the file's own text


def test_the_help_of_a_brain_that_names_no_owner(registry, capsys, monkeypatch):
    """config.json names no owner: the help reads the registry's store for one, before any command."""
    monkeypatch.setattr(config, "load", lambda root=None: config.Config(None, registry.parent))
    registry.write_text(CUT, encoding="utf-8")
    assert cli.main(["--help"]) == 1
    assert "does not parse: line 4" in capsys.readouterr().err


def test_the_stacks_document_keeps_its_own_line(registry, capsys):
    registry.write_text(CUT, encoding="utf-8")
    assert cli.main(["health", "--json"]) == 2
    out, err = capsys.readouterr()
    assert out == "" and err.startswith("brain health: no document:") and err.count("\n") == 1


@pytest.mark.parametrize("data, said", [
    (b"app:\n  root: .\n  title: \xff\n", "line 3: a byte that is not UTF-8"),
    (b"app:\n  lineage: [{at: 2026-13-45}]\n", "a date or a time that does not exist"),
    (b"app:\n  root: .\n  title: \x01\n", "line 3: a character that YAML does not take")])
def test_the_other_ways_a_registry_does_not_load(registry, capsys, data, said):
    registry.write_bytes(data)
    assert cli.main(["projects"]) == 1
    assert said in capsys.readouterr().err


def test_the_registry_of_root_is_named(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("BRAIN_PROJECTS", raising=False)
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "projects.yaml").write_text(CUT, encoding="utf-8")
    assert cli.main(["--root", str(tmp_path / "other"), "--project", "app", "next"]) == 1
    assert str(tmp_path / "other" / "projects.yaml") in capsys.readouterr().err


@pytest.mark.parametrize("text", [
    "x: !zebra 3", "x: !!int 'zebra'", "x: !!float 'zebra'", "x: !!bool 'zebra'", "x: !zebra!t 3", "x: *zebra",
    "x: !!timestamp zebra", "zebra: [a\nb: c", "x: &zebra &b 1", "x: 'zebra\n", "x: \"\\zebra\"", "\tzebra: 1", "zebra\nb: 1",
    "x: {a: 'it''s zebra'\ny: 1"])
def test_the_line_holds_none_of_the_files_text(registry, capsys, text):
    registry.write_text(text, encoding="utf-8")
    with pytest.raises(Exception):  # noqa: B017 - whatever it raises: a text that loads tests nothing
        yaml.safe_load(text)
    assert cli.main(["projects"]) == 1
    err = capsys.readouterr().err
    assert "zebra" not in err and err.count("\n") == 1 and "does not parse" in err


@pytest.fixture
def found(tmp_path, monkeypatch, store):
    """A brain whose projects.yaml is cut, beside a good one that the default way finds."""
    monkeypatch.delenv("BRAIN_PROJECTS", raising=False)
    monkeypatch.delenv("BRAIN_ROOT", raising=False)
    good = tmp_path / "good"
    good.mkdir()
    (good / "projects.yaml").write_text("app: {root: .}\n", encoding="utf-8")
    (good / "config.json").write_text('{"v": 1, "identity": {"owner": "Ada"}}', encoding="utf-8")
    monkeypatch.delenv("BRAIN_PERSONAL", raising=False)
    monkeypatch.setattr(paths, "pointer_root", lambda: good)
    monkeypatch.chdir(good)
    assert projects.raw() == {"app": {"root": "."}}
    root = store.parent.parent
    (root / "projects.yaml").write_text(CUT, encoding="utf-8")
    return root


def _says(capsys, file, *argv):
    assert cli.main([*argv]) == 1
    err = capsys.readouterr().err
    assert str(file) in err and "line 4" in err and err.count("\n") == 1


@pytest.mark.parametrize("way", ["cwd", "BRAIN_ROOT"])
def test_the_registry_found_from_the_folder_is_named(found, monkeypatch, capsys, way):
    if way == "cwd":
        monkeypatch.chdir(found)
    else:
        monkeypatch.setenv("BRAIN_ROOT", str(found))
    _says(capsys, found / "projects.yaml", "next")


def test_the_registry_of_a_linked_worktree_is_named(found, tmp_path, monkeypatch, capsys):
    def git(*args):
        subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@example.com", *args], cwd=found, check=True,
                       capture_output=True)
    (found / "projects.yaml").write_text("app: {root: .}\n", encoding="utf-8")
    git("init", "-q")
    git("add", "-A")
    git("commit", "-qm", "one")
    wt = tmp_path / "wt"
    git("worktree", "add", "-q", str(wt))
    (wt / "projects.yaml").write_text(CUT, encoding="utf-8")
    monkeypatch.setattr(paths, "pointer_root", lambda: found)   # the main checkout's registry reads
    monkeypatch.chdir(wt)
    for line in ("next", "--project app next"):
        _says(capsys, wt / "projects.yaml", *line.split())


def test_a_plugged_projects_command_says_the_registry_not_a_typo(registry, capsys):
    registry.write_text(CUT, encoding="utf-8")
    _says(capsys, registry, "app", "sub")
    registry.write_text("app: {root: .}\n", encoding="utf-8")
    with pytest.raises(SystemExit):   # a registry that reads: argparse's own error, as before
        cli.main(["app", "sub"])


def test_another_error_is_not_the_registrys(registry, monkeypatch):
    """The same kind of error from elsewhere stays what it is, whether the registry reads or not."""
    def broken(argv):
        raise yaml.YAMLError("a store's file")
    monkeypatch.setattr(cli, "_main", broken)
    for text in ("app: {root: .}\n", CUT):
        registry.write_text(text, encoding="utf-8")
        with pytest.raises(yaml.YAMLError, match="a store's file"):
            cli.main(["next"])
    monkeypatch.setattr(projects, "raw", lambda root=None: {}[root])
    with pytest.raises(yaml.YAMLError):
        cli.main(["next"])


@pytest.mark.parametrize("bug", [TypeError, AttributeError, KeyError, RecursionError])
def test_a_bug_of_the_loader_is_not_the_registrys(registry, monkeypatch, bug):
    """On a registry that reads, an error the engine's own loader raises keeps its traceback."""
    def broken(*a, **k):
        raise bug("the loader")
    registry.write_text("app: {root: .}\n", encoding="utf-8")
    monkeypatch.setattr(graph, "load_yaml", broken)
    with pytest.raises(bug, match="the loader"):
        cli.main(["projects"])


def test_the_exit_code_is_not_the_one_an_older_engine_gives(registry, monkeypatch):
    """The installer and brain update take argparse's 2 for an engine without the command, and go on without it
    (the permissions step then writes the allow rules unchecked): these commands must not give it here."""
    registry.write_text(CUT, encoding="utf-8")
    conf = registry.parent / "config.json"
    conf.write_text('{"v": 1, "public": {"repos": ["ada/lab"]}}', encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(conf))
    for line in ("permissions render --level user --json", "schedule install", "check --public --refresh"):
        try:
            code = cli.main(line.split())
        except SystemExit as exc:
            code = exc.code
        assert code == 1, line
