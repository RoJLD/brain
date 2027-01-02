"""wi-brain-registry-unreadable-traceback: a projects.yaml that does not parse ends any command in one line (the file,
the line, what is wrong), exit 2, never a traceback; another error stays one."""

import pytest
import yaml
from brain import cli, config, projects

CUT = "app:\n  root: .\n  aliases: [old, older\n"   # saved half-written, in the middle of a list


@pytest.fixture
def registry(tmp_path, monkeypatch):
    f = tmp_path / "projects.yaml"
    monkeypatch.setenv("BRAIN_PROJECTS", str(f))
    return f


@pytest.mark.parametrize("line", [
    "next", "projects", "status", "health", "--project app health", "--project app next",
    "health --project app --json"])
def test_a_cut_registry_is_one_line_and_exit_2(registry, capsys, line):
    registry.write_text(CUT, encoding="utf-8")
    assert cli.main(line.split()) == 2
    out, err = capsys.readouterr()
    assert out == "" and err.count("\n") == 1 and "Traceback" not in err
    assert str(registry) in err and "line 4" in err and "(begun line 3)" in err
    assert "older" not in err   # none of the file's own text


def test_the_help_of_a_brain_that_names_no_owner(registry, capsys, monkeypatch):
    """config.json names no owner: the help reads the registry's store for one, before any command."""
    monkeypatch.setattr(config, "load", lambda root=None: config.Config(None, registry.parent))
    registry.write_text(CUT, encoding="utf-8")
    assert cli.main(["--help"]) == 2
    assert "does not parse: line 4" in capsys.readouterr().err


def test_the_stacks_document_keeps_its_own_line(registry, capsys):
    registry.write_text(CUT, encoding="utf-8")
    assert cli.main(["health", "--json"]) == 2
    out, err = capsys.readouterr()
    assert out == "" and err.startswith("brain health: no document:") and err.count("\n") == 1


@pytest.mark.parametrize("data, said", [
    (b"app:\n  root: .\n  title: \xff\n", "line 3: a byte that is not UTF-8"),
    (b"app:\n  lineage: [{at: 2026-13-45}]\n", "month must be in 1..12")])
def test_the_other_ways_a_registry_does_not_load(registry, capsys, data, said):
    registry.write_bytes(data)
    assert cli.main(["projects"]) == 2
    assert said in capsys.readouterr().err


def test_the_registry_of_root_is_named(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("BRAIN_PROJECTS", raising=False)
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "projects.yaml").write_text(CUT, encoding="utf-8")
    assert cli.main(["--root", str(tmp_path / "other"), "--project", "app", "next"]) == 2
    assert str(tmp_path / "other" / "projects.yaml") in capsys.readouterr().err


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
