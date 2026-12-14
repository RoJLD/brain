"""research_graph layers: a per-type version in the layer format (wi-brain-graph-layer-type-versions). A layer file's
``since:`` says the version each type joined at; a store whose layer holds the types of an older version is that
layer at that version, present: a layer that requires it is added beside it, and ``layers upgrade`` grows it. The
stores as 0.7.1 wrote them (decisions at v1, ADR alone, no ``templates:``) are the fixtures."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from research_graph import layers
from research_graph.cli import main

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "stores_v0_7_1"
GOOD = {"name": "lab", "version": 3, "title": "t", "mode": "written", "node_types": {"Bench": "a", "Probe": "b",
                                                                                     "Rig": "c"},
        "statuses": ["active"]}


def _old_store(tmp_path: Path, which: str) -> list[str]:
    """A copy of the store 0.7.1 wrote (``brain`` or ``research_graph``), and the arguments that name it."""
    store = tmp_path / which / "graph"
    shutil.copytree(FIXTURES / which, store)
    (store / "nodes").mkdir(exist_ok=True)
    return ["--store", str(store), "--repo-root", str(tmp_path / which)]


def _schema(args: list[str]) -> dict:
    return yaml.safe_load((Path(args[1]) / "schema.yaml").read_text(encoding="utf-8"))


# --- the format ----------------------------------------------------------------------------------------------------

def test_since_says_the_version_each_type_joined_at():
    la = layers.parse_layer({**GOOD, "since": {"Probe": 2, "Rig": 3, "Bench": 1}})
    assert la.since == {"Probe": 2, "Rig": 3}            # version 1 is every type's default
    assert [la.types_at(v) for v in (1, 2, 3)] == [["Bench"], ["Bench", "Probe"], ["Bench", "Probe", "Rig"]]
    assert la.version_held({"Bench"}) == 1 and la.version_held({"Bench", "Probe", "Own"}) == 2
    assert la.version_held({"Bench", "Rig"}) == 1 and la.version_held({"Probe"}) is None
    assert layers.parse_layer(GOOD).version_held(GOOD["node_types"]) == 3   # no since: one set of types


@pytest.mark.parametrize("since, says", [({"Lamp": 2}, "not one of its types"), ({"Probe": 4}, "from 1 to its version"),
                                         ({"Probe": 0}, "from 1 to its version"),
                                         ({"Probe": True}, "from 1 to its version"),
                                         ({"Probe": "2"}, "from 1 to its version"), (["Probe"], "a mapping"),
                                         ({"Bench": 2, "Probe": 2, "Rig": 3}, "no type at version 1")])
def test_a_since_that_does_not_hold_is_refused(since, says):
    with pytest.raises(layers.LayerError, match=says):
        layers.parse_layer({**GOOD, "since": since}, "lab.yaml")


def test_the_catalogue_s_decisions_took_assumption_at_v2():
    la = layers.catalogue()["decisions"]
    assert la.version == 2 and la.since == {"Assumption": 2} and la.types_at(1) == ["ADR"]
    assert all(set(c.types_at(1)) for c in layers.catalogue().values())


def test_layers_show_says_when_a_type_joined(capsys):
    assert main(["layers", "show", "decisions"]) == 0
    out = capsys.readouterr().out
    assert "(since v2)" in out.split("  Assumption:")[1].splitlines()[0]
    assert "(since" not in out.split("  ADR:")[1].splitlines()[0]


# --- the stores 0.7.1 wrote ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("which", ["brain", "research_graph"])
def test_an_older_store_s_layer_is_present_at_its_version(tmp_path, capsys, which):
    args = _old_store(tmp_path, which)
    have = layers.store_layers(_schema(args))
    assert "decisions" in have["present"] and "decisions" in have["exact"]
    assert have["versions"]["decisions"] == 1 and have["versions"]["work"] == 1
    assert main(args + ["check"]) == 0
    capsys.readouterr()
    assert main(args + ["layers", "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["store"]["versions"]["decisions"] == 1
    assert {r["layer"]: r["in_store"] for r in got["layers"]}["decisions"] is True
    assert main(args + ["layers", "propose", "--typology", "software", "--stage", "build"]) == 0
    assert "decisions" not in capsys.readouterr().out.split()


@pytest.mark.parametrize("which", ["brain", "research_graph"])
def test_a_layer_that_requires_an_older_layer_is_added_beside_it(tmp_path, capsys, which):
    args = _old_store(tmp_path, which)
    assert main(args + ["layers", "add", "settings", "--write"]) == 0, capsys.readouterr().out
    data = _schema(args)
    assert data["layers"]["decisions"] == ["ADR"] and data["layers"]["settings"] == ["Setting"]
    assert {"layer": "decisions", "version": 1} in data["templates"]          # recorded at the version it holds
    assert {"layer": "settings", "version": 1} in data["templates"]
    assert main(args + ["check"]) == 0


@pytest.mark.parametrize("which", ["brain", "research_graph"])
def test_a_layer_whose_edges_name_a_later_type_waits_on_the_upgrade(tmp_path, capsys, which):
    """tech's limited_by ends at an Assumption (decisions v2): beside decisions v1 it is refused, upgrade first."""
    args = _old_store(tmp_path, which)
    before = (Path(args[1]) / "schema.yaml").read_text(encoding="utf-8")
    assert main(args + ["layers", "add", "tech", "--write"]) == 1
    got = capsys.readouterr()
    out = got.out + got.err
    assert "its edges name Assumption, of layer decisions since v2" in out
    assert "research_graph layers upgrade decisions first" in out
    assert (Path(args[1]) / "schema.yaml").read_text(encoding="utf-8") == before
    assert main(args + ["layers", "upgrade", "decisions"]) == 0
    assert "upgrade layer decisions v1 by its types (no version recorded) -> v2" in capsys.readouterr().out
    assert main(args + ["layers", "upgrade", "decisions", "--write"]) == 0
    assert main(args + ["layers", "add", "tech", "--write"]) == 0, capsys.readouterr().out
    data = _schema(args)
    assert data["layers"]["decisions"] == ["ADR", "Assumption"] and "Technology" in data["node_types"]
    assert {"layer": "decisions", "version": 2} in data["templates"]
    assert main(args + ["check"]) == 0


def test_a_recorded_older_version_moves_on_upgrade(tmp_path, capsys):
    args = _old_store(tmp_path, "research_graph")
    assert main(args + ["layers", "add", "settings", "--write"]) == 0
    assert main(args + ["layers", "upgrade", "decisions", "--write"]) == 0
    assert "upgrade layer decisions v1 -> v2" in capsys.readouterr().out
    data = _schema(args)
    assert {"layer": "decisions", "version": 2} in data["templates"]
    assert layers.store_layers(data)["versions"]["decisions"] == 2


@pytest.mark.parametrize("version", ["v1", "x1", "1.0", "1.5", "2.0", '"2"', "true"])
def test_a_recorded_version_that_is_not_a_whole_number_is_a_problem_never_rewritten(tmp_path, capsys, version):
    """Text, a float or a boolean in templates: is never compared nor rewritten to the layer's version: a problem,
    nothing written (review-pr round 1 on brain#454)."""
    args = _old_store(tmp_path, "research_graph")
    path = Path(args[1]) / "schema.yaml"
    path.write_text(path.read_text(encoding="utf-8") + f"templates:\n  - {{layer: decisions, version: {version}}}\n",
                    encoding="utf-8")
    before = path.read_text(encoding="utf-8")
    assert layers.store_layers(_schema(args))["versions"]["decisions"] == 1     # the types say it
    plan = layers.upgrade_plan(Path(args[1]), ["decisions"])
    assert plan.added == [] and len(plan.problems) == 1
    assert "templates: records version" in plan.problems[0] and "not a whole number" in plan.problems[0]
    assert main(args + ["layers", "upgrade", "decisions", "--write"]) != 0
    assert "not a whole number" in capsys.readouterr().err
    assert path.read_text(encoding="utf-8") == before


def test_a_layer_without_its_first_version_s_types_is_still_a_stranger(tmp_path):
    """A store's decisions that lacks ADR is not the catalogue's at any version: refused as before."""
    args = _old_store(tmp_path, "research_graph")
    path = Path(args[1]) / "schema.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("  decisions: [ADR]\n", "  decisions: [Lesson]\n")
                    .replace("  lessons: [Lesson]\n", ""), encoding="utf-8")
    have = layers.store_layers(_schema(args))
    assert "decisions" not in have["present"] and "decisions" not in have["versions"]
    plan = layers.add_plan(Path(args[1]), ["settings"])
    assert plan.added == [] and "(ADR from its version 1): rename the store's layer first" in plan.problems[0]
