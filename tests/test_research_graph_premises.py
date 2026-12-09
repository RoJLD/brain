"""Decision premises in the engine (the decisions layer v2, research_graph.premises): the loader's side table (a
premise never takes another edge's pair), a dangling premise set aside and refused by check, the checks and the
advisories of the v1 vocabularies, the layer upgrade from v1."""

from pathlib import Path

import pytest
import yaml

from research_graph import layers, premises
from research_graph.cli import main
from research_graph.loader import ValidationError, load_store
from research_graph.schema import parse_schema

V2 = layers.compose(["work", "decisions"])
V1_SCHEMA = (   # the decisions layer as 0.7.1 composed it, recorded at v1
    "templates:\n  - {layer: work, version: 1}\n  - {layer: decisions, version: 1}\n"
    "node_types: [WorkItem, Milestone, Spec, ADR]\n"
    "edge_types: [depends_on, part_of, specified_by, decided_by, supersedes]\n"
    "statuses: [todo, doing, blocked, done, dropped, pending, reached, proposed, active, superseded]\n"
    "layers:\n  work: [WorkItem, Milestone, Spec]\n  decisions: [ADR]\n"
    "status_by_type:\n  ADR: [active, superseded]\n"
    "endpoints:\n  decided_by: [{from: '*', to: [ADR]}]\n  supersedes: [{from: [ADR], to: [ADR]}]\n")
NODES = [
    {"id": "wi-a", "type": "WorkItem", "status": "todo", "title": "A"},
    {"id": "wi-b", "type": "WorkItem", "status": "done", "title": "B"},
    {"id": "adr-2026-01-01-x", "type": "ADR", "status": "active", "title": "X"},
    {"id": "asm-lab-one-owner", "type": "Assumption", "status": "holds", "title": "One owner",
     "props": {"statement": "one person decides", "class": "judgement", "kind": "people"}},
]


def _store(tmp_path: Path, edges: list, nodes: list | None = None, schema: str | None = None) -> Path:
    s = tmp_path / "graph"
    (s / "nodes").mkdir(parents=True)
    (s / "edges").mkdir()
    (s / "schema.yaml").write_text(schema if schema is not None else layers.render(V2), encoding="utf-8")
    (s / "nodes" / "n.yaml").write_text(yaml.safe_dump(nodes if nodes is not None else NODES), encoding="utf-8")
    (s / "edges.yaml").write_text("[]\n", encoding="utf-8")
    (s / "edges" / "e.yaml").write_text(yaml.safe_dump(edges), encoding="utf-8")
    return s


def _check(s: Path, capsys) -> tuple[int, str, str]:
    rc = main(["--store", str(s), "--repo-root", str(s.parent), "check"])
    got = capsys.readouterr()
    return rc, got.out, got.err


@pytest.mark.parametrize("first_regular", [True, False])
def test_a_premise_never_takes_another_edge_s_pair(tmp_path, first_regular):
    regular = {"from": "wi-a", "to": "adr-2026-01-01-x", "type": "decided_by"}
    rest = {"from": "wi-a", "to": "adr-2026-01-01-x", "type": "rests_on", "props": {"kind": "decision"}}
    g = load_store(_store(tmp_path, [regular, rest] if first_regular else [rest, regular]))
    assert g.edges["wi-a", "adr-2026-01-01-x"]["type"] == "decided_by"   # whatever the order
    assert [e["type"] for e in premises.table(g)] == ["rests_on"]
    assert "collapsed_edges" not in g.graph


def test_two_premises_on_one_pair_are_both_kept(tmp_path):
    g = load_store(_store(tmp_path, [
        {"from": "adr-2026-01-01-x", "to": "wi-b", "type": "rests_on", "props": {"holds": "open"}},
        {"from": "adr-2026-01-01-x", "to": "wi-b", "type": "revisit_when", "props": {"when": "done"}}]))
    got = premises.of(g, "adr-2026-01-01-x")
    assert [e["to"] for e in got["rests_on"]] == ["wi-b"] and [e["to"] for e in got["revisit_when"]] == ["wi-b"]
    assert [e["from"] for e in premises.of(g, "wi-b")["revisited_by"]] == ["adr-2026-01-01-x"]


def test_a_dangling_premise_loads_and_check_refuses_it_by_name(tmp_path, capsys):
    s = _store(tmp_path, [{"from": "adr-2026-01-01-x", "to": "doc:gone", "type": "rests_on"}])
    g = load_store(s)   # the store loads: every other command still runs
    assert premises.dangling(g)[0]["missing"] == ["target 'doc:gone'"] and not premises.table(g)
    rc, _, err = _check(s, capsys)
    assert rc == 1 and "premise rests_on adr-2026-01-01-x -> doc:gone: unknown target 'doc:gone'" in err


def test_another_edge_to_an_unknown_node_still_fails_the_load(tmp_path):
    with pytest.raises(ValidationError, match="unknown target"):
        load_store(_store(tmp_path, [{"from": "wi-a", "to": "wi-gone", "type": "depends_on"}]))


def test_a_premise_type_the_schema_lacks_is_refused_as_before(tmp_path):
    s = _store(tmp_path, [{"from": "wi-a", "to": "wi-b", "type": "rests_on"}], nodes=NODES[:3], schema=V1_SCHEMA)
    with pytest.raises(ValidationError, match="unknown type 'rests_on'"):
        load_store(s)


def test_the_blocking_checks(tmp_path, capsys):
    nodes = NODES + [{"id": "asm-lab-quota", "type": "Assumption", "status": "unknown", "title": "Quota",
                      "props": {"statement": "the weekly window", "class": "checkable"}}]
    s = _store(tmp_path, [{"from": "wi-a", "to": "wi-b", "type": "affects", "props": {"effect": "weakens"}},
                          {"from": "adr-2026-01-01-x", "to": "wi-b", "type": "rests_on"},
                          {"from": "adr-2026-01-01-x", "to": "wi-b", "type": "rests_on"}], nodes=nodes)
    rc, _, err = _check(s, capsys)
    assert rc == 1
    assert "node asm-lab-quota: a checkable Assumption without a check" in err
    assert "affects wi-a -> wi-b: from a WorkItem, not an ADR" in err   # the side table is checked, not the DiGraph
    assert "premise rests_on adr-2026-01-01-x -> wi-b: written twice" in err


def test_unknown_values_are_kept_shown_as_other_and_advised(tmp_path, capsys):
    nodes = NODES + [{"id": "asm-lab-later", "type": "Assumption", "status": "broken", "title": "Later",
                      "props": {"statement": "s", "class": "checkable", "check": "v9:something new"}}]
    s = _store(tmp_path, [
        {"from": "adr-2026-01-01-x", "to": "wi-b", "type": "revisit_when", "props": {"when": "eclipse", "kind": "mood"}},
        {"from": "adr-2026-01-01-x", "to": "wi-a", "type": "affects", "props": {"effect": "delights"}},
        {"from": "adr-2026-01-01-x", "to": "asm-lab-later", "type": "rests_on"}], nodes=nodes)
    rc, out, _ = _check(s, capsys)
    assert rc == 0
    assert "when 'eclipse' is not of v1" in out and "kind 'mood' is not of v1" in out
    assert "effect 'delights' is not of v1" in out and "check of v9, written by a later engine: read unknown" in out
    assert premises.shown("when", "eclipse") == "other" and premises.shown("when", "above:3") == "above:3"
    assert premises.assumption_status(nodes[-1]) == "unknown"   # never broken on a check it cannot read


@pytest.mark.parametrize("check, said", [
    ("v1:node wi-a in todo,doing", ""), ("v1:config guards.refuse == true", ""), ("v1:measure ledger:x < 3", ""),
    ("v1:date < 2027-01-01", ""), ("v1:visibility lab == private", ""), ("v2:anything", ""),
    ("node wi-a in todo", "states no version"), ("v1:weather sunny", "subject is one of"),
    ("v1:date soon", "not a v1 date check")])
def test_the_check_vocabulary_v1(check, said):
    got = premises.check_problem(check)
    assert (said in got) if said else got == ""


@pytest.mark.parametrize("when, ok", [("done", True), ("above:3", True), ("below:-1.5", True),
                                      ("after:2027-01-01", True), ("after:soon", False), ("above:", False),
                                      ("sometimes", False)])
def test_the_when_vocabulary_v1(when, ok):
    assert premises.when_known(when) is ok


def test_a_v1_store_still_loads_and_checks(tmp_path, capsys):
    s = _store(tmp_path, [{"from": "wi-a", "to": "adr-2026-01-01-x", "type": "decided_by"}], nodes=NODES[:3],
               schema=V1_SCHEMA)
    assert not premises.table(load_store(s))
    assert _check(s, capsys)[0] == 0


def test_upgrade_moves_a_recorded_v1_layer_to_the_catalogues(tmp_path, capsys):
    s = _store(tmp_path, [{"from": "wi-a", "to": "adr-2026-01-01-x", "type": "decided_by"}], nodes=NODES[:3],
               schema=V1_SCHEMA)
    before = (s / "schema.yaml").read_text(encoding="utf-8")
    plan = layers.upgrade_plan(s, ["decisions"])
    assert not plan.problems and plan.added == ["decisions"]
    assert plan.lines[0].startswith("upgrade layer decisions v1 -> v3: type Assumption, type Setting, edge rests_on")
    layers.write(plan)
    data = yaml.safe_load((s / "schema.yaml").read_text(encoding="utf-8"))
    assert {"layer": "decisions", "version": 3} in data["templates"] and {"layer": "work", "version": 1} in \
        data["templates"] and len(data["templates"]) == 2
    assert data["layers"]["decisions"] == ["ADR", "Assumption", "Setting"] and "affects" in data["endpoints"]
    assert all(ln in (s / "schema.yaml").read_text(encoding="utf-8").splitlines() for ln in before.splitlines()
               if ln.startswith("templates") or ln.startswith("  work"))
    parse_schema(data)
    assert layers.upgrade_plan(s, ["decisions"]).lines == ["layer decisions: up to date (v3)"]
    assert _check(s, capsys)[0] == 0


def test_upgrade_keeps_a_hand_schema_s_own_types_in_the_layer(tmp_path):
    hand = V1_SCHEMA.split("node_types:", 1)[1].replace("decisions: [ADR]", "decisions: [ADR, Rule]")
    hand = hand.replace("ADR: [active, superseded]", "ADR: [active, superseded, retired]").replace(
        "statuses: [", "statuses: [retired, ")
    hand = "node_types:" + hand.replace("[WorkItem, Milestone, Spec, ADR]", "[WorkItem, Milestone, Spec, ADR, Rule]")
    s = _store(tmp_path, [], nodes=NODES[:3], schema="# my own words\n" + hand)
    plan = layers.upgrade_plan(s, ["decisions"])
    assert not plan.problems, plan.problems
    layers.write(plan)
    text = (s / "schema.yaml").read_text(encoding="utf-8")
    data = yaml.safe_load(text)
    assert text.startswith("# my own words\n") and "templates" not in data   # no version recorded where none was
    assert data["layers"]["decisions"] == ["ADR", "Rule", "Assumption", "Setting"]
    assert data["status_by_type"]["ADR"] == ["active", "superseded", "retired"]   # the store's own entry kept


def test_upgrade_refuses_a_layer_a_later_engine_wrote_and_one_not_in_the_store(tmp_path):
    later = V1_SCHEMA.replace("{layer: decisions, version: 1}", "{layer: decisions, version: 9}")
    s = _store(tmp_path, [], nodes=NODES[:3], schema=later)
    assert "written by a later engine" in layers.upgrade_plan(s, ["decisions"]).problems[0]
    assert "not in the store: research_graph layers add lessons" in layers.upgrade_plan(s, ["lessons"]).problems[0]
    with pytest.raises(layers.LayerError, match="not in the catalogue"):
        layers.upgrade_plan(s, ["nope"])


def test_the_upgrade_command_plans_then_writes(tmp_path, capsys):
    s = _store(tmp_path, [], nodes=NODES[:3], schema=V1_SCHEMA)
    args = ["--store", str(s), "--repo-root", str(tmp_path), "layers", "upgrade", "decisions"]
    assert main(args) == 0 and "(plan only: --write writes it)" in capsys.readouterr().out
    assert "Assumption" not in (s / "schema.yaml").read_text(encoding="utf-8")
    assert main(args + ["--write"]) == 0 and "Assumption" in (s / "schema.yaml").read_text(encoding="utf-8")
