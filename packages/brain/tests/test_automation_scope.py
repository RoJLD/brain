"""The archive's scope (config.json automation.archive_scope, wi-brain-archive-auto-never-seen; brain.automation:
archive_scope): whose finished sessions a coordinator archives, its own (children, the default) or those of the chain
of coordinators it relieved (chain). Read as the levels are: config.json, held to the config.json found without
BRAIN_CONFIG, then the machine file, which only narrows it; anything unreadable reads children. The owner's key:
brain config set refuses it; the settings view, brain config --keys and brain automation explain show it."""

import json

import pytest

from brain import automation, cli, config, configset, schema, settings
from test_automation_config import NO_MACHINE, machine, write_config


def section(value, **more):
    return {"v": 1, "archive_scope": value, **more}


def scope(cfg, anchor=False, mach=NO_MACHINE) -> tuple[str, str]:
    r = automation.resolve_scope(*automation.layers(cfg, anchor, mach))
    return r.level, r.source


def test_without_the_key_it_is_todays_scope(tmp_path, monkeypatch):
    assert scope(write_config(tmp_path, monkeypatch)) == ("children", "default")
    assert scope(write_config(tmp_path, monkeypatch, {"v": 1})) == ("children", "default")
    assert automation.archive_scope() == automation.SCOPES[0] == "children"


def test_the_owners_config_widens_it(tmp_path, monkeypatch):
    cfg = write_config(tmp_path, monkeypatch, section("chain"))
    assert scope(cfg) == ("chain", "config")
    assert scope(write_config(tmp_path, monkeypatch, section("children"))) == ("children", "config")


def test_a_config_a_session_wrote_never_widens_it(tmp_path, monkeypatch):
    """BRAIN_CONFIG names a file with chain: the config.json found without it says children, or nothing."""
    base = write_config(tmp_path, monkeypatch, {"v": 1}, name="base.json")
    wide = write_config(tmp_path, monkeypatch, section("chain"), name="session.json")
    assert scope(wide, anchor=base)[0] == "children"
    assert scope(wide, anchor=config.Config(None, tmp_path))[0] == "children"
    assert scope(write_config(tmp_path, monkeypatch, {"v": 1}, name="s2.json"),
                 anchor=write_config(tmp_path, monkeypatch, section("chain"), name="b2.json"))[0] == "children"
    monkeypatch.setenv("BRAIN_CONFIG", str(tmp_path / "session.json"))
    assert automation.archive_scope() == "children"   # as the guard reads it: no config.json without BRAIN_CONFIG


def test_the_machine_file_only_narrows_it(tmp_path, monkeypatch):
    wide = write_config(tmp_path, monkeypatch, section("chain"))
    assert scope(wide, mach=machine(tmp_path, section("children"))) == ("children", "machine")
    assert scope(wide, mach=machine(tmp_path, section("chain"))) == ("chain", "config")
    plain = write_config(tmp_path, monkeypatch, {"v": 1}, name="plain.json")
    assert scope(plain, mach=machine(tmp_path, section("chain"))) == ("children", "default")


@pytest.mark.parametrize("value", ["everything", "Chain", True, None, ["chain"], 1])
def test_a_value_it_does_not_know_reads_children_with_a_note(tmp_path, monkeypatch, value):
    cfg = write_config(tmp_path, monkeypatch, section(value))
    assert scope(cfg)[0] == "children"
    assert any("archive_scope" in n and "children" in n for n in automation.config_layer(cfg).notes)
    wide = write_config(tmp_path, monkeypatch, section("chain"), name="wide.json")
    assert scope(wide, mach=machine(tmp_path, section(value)))[0] == "children"


@pytest.mark.parametrize("bad", ["{", json.dumps({"v": 2, "archive_scope": "chain"}), "[]"])
def test_what_cannot_be_read_reads_children(tmp_path, monkeypatch, bad):
    wide = write_config(tmp_path, monkeypatch, section("chain"))
    assert scope(wide, mach=machine(tmp_path, bad))[0] == "children"
    f = tmp_path / "config.json"
    f.write_text(bad if bad == "{" else json.dumps({"v": 1, "automation": json.loads(bad)}), encoding="utf-8")
    assert scope(config.load())[0] == "children"


def test_a_failure_reads_children(monkeypatch):
    def boom(*a, **kw):
        raise OSError("the disk is gone")
    monkeypatch.setattr(automation, "layers", boom)
    assert automation.archive_scope() == "children"


def test_it_changes_no_level(tmp_path, monkeypatch):
    cfg = write_config(tmp_path, monkeypatch, section("chain"))
    plain = write_config(tmp_path, monkeypatch, name="plain.json")
    assert {k: r.level for k, r in automation.resolve(cfg, False, NO_MACHINE).items()} == \
        {k: r.level for k, r in automation.resolve(plain, False, NO_MACHINE).items()}


def test_the_schema_and_the_settings_contract_hold_it(tmp_path, monkeypatch):
    data = {"v": 1, "identity": {"owner": "Ada"}, "automation": section("chain")}
    assert schema.schema_errors("config", data) == []
    data["automation"]["archive_scope"] = "everything"
    assert schema.schema_errors("config", data)
    assert "automation.archive_scope" in dict(config.keys())
    s = configset.setting("automation.archive_scope")
    row = configset.row(s, {"automation": section("chain")})
    assert row["kind"] == "enum" and row["allowed"] == list(automation.SCOPES) and row["default"] == "children"
    assert row["owner_only"] and not row["settable"] and row["value"] == "chain"


def test_brain_config_set_refuses_it(tmp_path, monkeypatch, capsys):
    cfg = write_config(tmp_path, monkeypatch, {"v": 1})
    before = cfg.file.read_bytes()
    assert cli.main(["--root", str(tmp_path), "config", "set", "automation.archive_scope", "chain", "--apply"]) == 1
    assert "automation.archive_scope is owner-only" in capsys.readouterr().err
    assert cfg.file.read_bytes() == before


def test_explain_shows_it_with_the_archives_gesture_alone(tmp_path, monkeypatch, capsys):
    cfg = write_config(tmp_path, monkeypatch, section("chain"))
    data = automation.explain("session-archive", cfg, False, machine(tmp_path, section("children")))
    [g] = data["gestures"]
    assert (g["scope"]["value"], g["scope"]["source"], g["scope"]["allowed"]) == ("children", "machine",
                                                                                 ["children", "chain"])
    assert any("lowers it" in s or "narrows it" in s for s in g["scope"]["steps"])
    assert all("scope" not in x for x in automation.explain(None, cfg, False, NO_MACHINE)["gestures"]
               if x["id"] != "session-archive")
    assert cli.main(["automation", "explain", "session-archive"]) == 0
    assert "scope: children (" in capsys.readouterr().out


def test_the_settings_view_shows_it(tmp_path, monkeypatch):
    write_config(tmp_path, monkeypatch, section("chain"))
    monkeypatch.setattr(automation, "anchor_config", lambda cfg: None)
    [row] = [s for s in settings.permission_settings() if s.key == "automation.archive_scope"]
    assert row.value.startswith("chain") and "config.json" in row.source and "brain automation explain" in row.change
    assert row.edit == "" and row.default == "children"


def test_the_settings_view_reads_what_the_guard_reads_and_names_its_file(tmp_path, monkeypatch):
    """Not the config.json of the repo acted on, and the very file that set the value: config.json, the one found
    without BRAIN_CONFIG that holds it back, or the machine file."""
    def row():
        [r] = [s for s in settings.permission_settings(other) if s.key == "automation.archive_scope"]
        return r
    other = tmp_path / "other"
    other.mkdir()
    (other / "config.json").write_text(json.dumps({"v": 1, "automation": section("chain")}), encoding="utf-8")
    with monkeypatch.context() as m:   # no BRAIN_CONFIG: config.json is found from the folder, or the repo acted on
        for name in ("BRAIN_CONFIG", "BRAIN_PERSONAL"):
            m.delenv(name, raising=False)
        m.chdir(tmp_path)
        assert config.load(other).file == other / "config.json"
        assert row().value.startswith("children") and automation.archive_scope() == "children"
    monkeypatch.setattr(automation, "anchor_config", lambda cfg: None)
    wide = write_config(tmp_path, monkeypatch, section("chain"), name="wide.json")
    assert row().value.startswith("chain") and str(wide.file) in row().source
    narrow = machine(tmp_path, section("children"))
    monkeypatch.setattr(automation, "machine_layer", lambda f=None: narrow)
    assert row().value.startswith("children") and row().source == str(tmp_path / "automation.json")
    monkeypatch.setattr(automation, "machine_layer", lambda f=None: NO_MACHINE)
    base = write_config(tmp_path, monkeypatch, section("children"), name="base.json")
    write_config(tmp_path, monkeypatch, section("chain"), name="wide.json")
    monkeypatch.setattr(automation, "anchor_config", lambda cfg: base)
    assert row().value.startswith("children") and str(base.file) in row().source
    assert str(wide.file) not in row().source
