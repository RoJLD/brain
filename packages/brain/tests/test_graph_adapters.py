"""The graph adapters' contract (brain.graphadapters, wi-brain-graph-adapters): the declaration's shape, brain check's
three refusals on a fixture, the JSON-LD export declared as the first adapter, brain health ID."""

import json
import shutil
from pathlib import Path

import pytest

from brain import classes, cli, graphadapters as ga, jsonld, tiers
from brain.commands import _stores

FIXTURE = Path(__file__).parent / "fixtures" / "graph_adapters" / "config.json"


@pytest.fixture
def brain(tmp_path, monkeypatch):
    """A brain root with an empty registry and the fixture's config.json (three refused declarations, one valid)."""
    (tmp_path / "projects.yaml").write_text("{}\n", encoding="utf-8")
    shutil.copy(FIXTURE, tmp_path / "config.json")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    monkeypatch.setenv("BRAIN_CONFIG", str(tmp_path / "config.json"))
    monkeypatch.setenv("BRAIN_STRICT", "0")
    return tmp_path


def _decl(**over):
    d = {"genre": "graph", "title": "t", "direction": "export", "exit": "machine", "source": "graph", "key": "id",
         "owns": [], "select": {}, "class_ceiling": "private", "state": "none", "class": "extra",
         "profile": "custom", "provides": ["x"], "requires": [], "resources": {}, "fallback": "the YAML"}
    d.update(over)
    return {k: v for k, v in d.items() if v is not None}


def _errs(**over):
    return " | ".join(ga.shape("a", _decl(**over), "a"))


# --- the three refusals, on the fixture -----------------------------------------------------------------------------

def test_brain_check_refuses_each_of_the_three_cases_on_the_fixture(brain, capsys):
    errors = ga.check(brain)
    text = " | ".join(errors)
    assert "knowledge.adapters.no-fallback: no fallback" in text
    assert "knowledge.adapters.owns-no-return: owns status without direction sync or a declared narrow_return" in text
    assert ("knowledge.adapters.above-exit: class_ceiling confidential is above what the exit third-party admits "
            "(private") in text
    assert not [e for e in errors if "notes-view" in e]   # the valid one passes
    assert len(errors) == 3
    assert _stores.check_registry(brain, []) == 1     # brain check's registry pass carries them
    out = capsys.readouterr().out
    assert "error: adapters: config.json: knowledge.adapters.no-fallback: no fallback" in out


def test_each_refusal_alone():
    assert "no class_ceiling" in _errs(class_ceiling=None)
    assert "no fallback" in _errs(fallback="")
    assert "without direction sync or a declared narrow_return" in _errs(owns=["status"])
    assert _errs(owns=["status"], narrow_return=["ideas", "links"]) == ""      # a narrow return declared
    assert "above what the exit git-public admits (public" in _errs(exit="git-public")
    assert "above what the exit offsite admits" in _errs(exit="offsite")      # private reaches offsite only sealed
    assert _errs(exit="third-party", select={"share": "x"}) == ""             # private, opt-in: marked notes only
    assert "only on opt-in: select names what is marked" in _errs(exit="third-party")
    assert _errs(class_ceiling="resident") == ""                               # nothing leaves the machine
    assert "class_ceiling 'secret' is not one of" in _errs(class_ceiling="secret")


def test_sync_is_planned_only_and_a_query_owns_nothing():
    assert "a built two-way sync is refused" in _errs(direction="sync", owns=["status"])
    assert _errs(direction="sync", owns=["status"], status="planned", item="wi-x") == ""
    assert "a planned adapter names the item" in _errs(status="planned")
    assert "a query copies nothing, so it owns nothing" in _errs(direction="query", owns=["x"], narrow_return=["x"])
    assert "narrow_return is an export's" in _errs(direction="import", narrow_return=["x"])


def test_the_shape_refuses_what_it_does_not_know():
    assert "unknown key(s) projection" in _errs(projection={"gitnexus": "research-graph"})
    assert "genre 'data' is not one of graph" in _errs(genre="data")
    assert "direction 'both' is not one of" in _errs(direction="both")
    assert "exit 'nas' is not one of" in _errs(exit="nas")
    assert "state is none or adapters/a" in _errs(state="~/elsewhere")
    assert _errs(state="adapters/a") == ""
    assert "format is {id: NAME, v: N}" in _errs(format={"id": "x"})
    assert "command is the brain command line" in _errs(command="rm -rf /")
    assert "missing source, key" in _errs(key=None, source=None)
    assert "requirement 'NOTION TOKEN'" in _errs(requires=["NOTION TOKEN"])
    assert "a core entry is in every profile" in _errs(**{"class": "core", "profile": "custom"})
    assert ga.shape("a", ["x"], "a") == ["a: a declaration is a mapping"]


def test_what_an_exit_admits_follows_the_class_policy():
    assert ga.admits("machine") == "resident"
    assert ga.admits("git-public") == "public"
    assert ga.admits("third-party") == "private" and ga.opt_in("private", "third-party")
    assert ga.admits("git-private") == "private" and not ga.opt_in("private", "git-private")
    for exit_ in classes.EXITS:   # never above a class the policy lets reach the exit only sealed or never
        top = ga.admits(exit_)
        assert not top or classes.POLICY[top][exit_] in ("clear", "opt-in")


# --- the engine's declarations: JSON-LD first ----------------------------------------------------------------------

def test_the_jsonld_export_is_declared_and_matches_its_code():
    reg, errors = ga.engine()
    assert errors == []
    a = reg["jsonld"]
    assert a.origin == ga.ENGINE and a.get("direction") == "export" and a.get("genre") == "graph"
    assert a.get("format") == {"id": jsonld.FORMAT, "v": jsonld.V}
    assert a.get("class_ceiling") == jsonld.DEFAULT_CEILING
    assert max(jsonld.CEILINGS, key=classes.RANK.__getitem__) == a.get("class_ceiling")
    assert a.get("command").startswith("brain graph export --format jsonld")
    assert a.requires == []   # the standard library alone: Lite
    assert a.get("profile") == "lite" and a.get("state") == "none"


def test_an_engine_declaration_names_no_capability_and_the_capabilities_still_load():
    caps, errors = tiers.capabilities()
    assert errors == [] and "jsonld" not in caps
    assert not set(ga.engine()[0]) & set(caps)


def test_an_owner_declaration_never_takes_an_engine_or_a_check_id(brain):
    cfg = json.loads((brain / "config.json").read_text(encoding="utf-8"))
    cfg["knowledge"]["adapters"] = {"jsonld": _decl(), "vault": _decl(), "backlog": _decl()}
    (brain / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    text = " | ".join(ga.check(brain))
    assert "knowledge.adapters.jsonld: the id of an engine adapter" in text
    assert "knowledge.adapters.vault: the name of a brain health check" in text
    assert "knowledge.adapters.backlog: the name of a capability" in text


def test_a_list_of_names_is_no_declaration(brain):
    (brain / "config.json").write_text(json.dumps({"v": 1, "knowledge": {"adapters": ["obsidian"]}}),
                                       encoding="utf-8")
    assert ga.owner(brain) == ({}, [])
    assert ga.check(brain) == []


# --- brain health ID -------------------------------------------------------------------------------------------------

def test_brain_health_reports_a_declared_adapters_requirements(brain, monkeypatch, capsys):
    monkeypatch.delenv("NOTES_VIEW_TOKEN", raising=False)
    assert cli.main(["--root", str(brain), "health", "jsonld"]) == 0
    out = capsys.readouterr().out
    assert "jsonld OK (export, exit machine, ceiling private, profile lite)" in out
    assert "requires nothing" in out and "command  brain graph export --format jsonld" in out
    # a requirement missing: its fallback holds, and a named adapter exits 1
    assert cli.main(["--root", str(brain), "health", "notes-view"]) == 1
    out = capsys.readouterr().out
    assert "notes-view FALLBACK (export, exit third-party, ceiling private, profile custom, config)" in out
    assert "requires env:NOTES_VIEW_TOKEN no" in out and "fallback nothing: the core loses nothing" in out
    assert "state    " in out and "adapters" in out and "(not created yet)" in out
    monkeypatch.setenv("NOTES_VIEW_TOKEN", "set")
    assert cli.main(["--root", str(brain), "health", "notes-view"]) == 0   # the others' refusals are not its own
    assert "notes-view OK" in capsys.readouterr().out
    assert cli.main(["--root", str(brain), "health", "owns-no-return"]) == 1
    assert "  refused  owns status without direction sync" in capsys.readouterr().out


def test_brain_health_adapters_lists_every_one_and_unknown_facts_say_so(brain, capsys):
    reg, _ = ga.declared(brain)
    a = ga.Adapter("x", ga.OWNER, _decl(requires=["docker", "network"]))
    r = ga.report(a, {"docker": True})
    assert r["requires"] == {"docker": True, "network": None} and r["verdict"] == "unknown"
    assert ga.report(a, {"docker": False, "network": True})["verdict"] == "fallback"
    assert ga.report(ga.Adapter("p", ga.OWNER, _decl(status="planned", item="wi-x")), {})["verdict"] == "planned"
    assert ga.health(brain, [ga.CHECK], facts={}) == 1   # notes-view's token unset; the fixture's errors
    out = capsys.readouterr().out
    assert all(f"{i} " in out for i in reg) and "adapters error: config.json: knowledge.adapters.no-fallback" in out


def test_the_report_lines_say_planned_and_unknown():
    planned = ga.render(ga.report(ga.Adapter("p", ga.OWNER, _decl(status="planned", item="wi-x")), {}))
    assert planned[0] == "p PLANNED (export, exit machine, ceiling private, profile custom, config): wi-x"
    unknown = ga.render(ga.report(ga.Adapter("u", ga.ENGINE, _decl(requires=["network"])), None))
    assert unknown[:2] == ["u UNKNOWN (export, exit machine, ceiling private, profile custom)",
                           "  requires network unknown"]
    assert "select is a mapping ({}: what the command selects)" in _errs(select=[])


def test_under_all_an_adapter_that_can_run_is_silent(brain, monkeypatch, capsys):
    monkeypatch.setenv("NOTES_VIEW_TOKEN", "set")
    assert ga.health(brain, [], named=False, facts={}) == 0
    out = capsys.readouterr().out
    assert "jsonld" not in out and "notes-view" not in out
    assert "adapters error:" in out   # the declarations' errors are said, never failed under --all
    monkeypatch.delenv("NOTES_VIEW_TOKEN")
    assert ga.health(brain, [], named=False, facts={}, but=("notes-view",)) == 0
    assert "notes-view" not in capsys.readouterr().out   # reported once, by its name, not again under --all
    assert ga.health(brain, [], named=False, facts={}) == 0
    assert "notes-view FALLBACK" in capsys.readouterr().out


def test_health_never_breaks_on_a_declaration_it_cannot_read(brain, monkeypatch, capsys):
    def boom(root):
        raise RuntimeError("broken")
    monkeypatch.setattr(ga, "declared", boom)
    assert ga.health(brain, ["jsonld"]) == 1 and ga.health(brain, [], named=False) == 0
    assert "adapters error: the declarations cannot be read (RuntimeError: broken)" in capsys.readouterr().out


def test_health_names_and_a_stack_of_another_name_are_kept_apart(brain):
    assert {"jsonld", "notes-view", ga.CHECK} <= ga.names(brain)
    cfg = json.loads((brain / "config.json").read_text(encoding="utf-8"))
    cfg["knowledge"]["adapters"]["sovereign"] = _decl()   # a bundle's name: refused, and brain health keeps the bundle
    cfg["knowledge"]["adapters"]["vault"] = _decl()
    (brain / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    assert "knowledge.adapters.sovereign: the name of a bundle" in " | ".join(ga.check(brain))
    assert not {"sovereign", "vault"} & ga.names(brain)
    (brain / "config.json").write_text("{not json", encoding="utf-8")
    assert ga.CHECK in ga.names(brain)   # a broken file never breaks brain health
