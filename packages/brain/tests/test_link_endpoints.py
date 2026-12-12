"""The writers' endpoints door (brain.graph.check_edges): every command that writes an edge refuses, before anything is
written, an edge whose ends are outside the schema's ``endpoints`` for its type (what brain check refuses later); a
schema with no endpoints for a type keeps writing it between any nodes. Fixtures only: the tests' Ada."""

import pytest

from brain import cli, features, graph

ENDPOINTS = ("endpoints:\n"
             "  raised_by: {from: DDR, to: Session}\n"
             "  part_of: {from: WorkItem, to: Milestone}\n"
             "  decided_by: [{from: WorkItem, to: ADR}, {from: Feature, to: ADR}]\n"
             "  supersedes: {from: ADR, to: ADR}\n"
             "  specified_by: {from: [WorkItem, Feature], to: Spec}\n")
LOG = "# Decisions\n\n## 2026-10-30 — X\n\n**Context.** c\n"


def _with_endpoints(store):
    schema = store / "schema.yaml"
    schema.write_text(schema.read_text(encoding="utf-8") + ENDPOINTS, encoding="utf-8")
    return store


def _files(store):
    return {f: f.read_bytes() for f in sorted(store.rglob("*.yaml"))}


def _brain(store, *argv) -> int:
    return cli.main(["--root", str(store.parents[1]), *argv])


def test_link_refuses_an_edge_outside_its_endpoints_and_writes_nothing(store, capsys):
    _with_endpoints(store)
    before = _files(store)
    with pytest.raises(graph.GraphError, match=r"raised_by from WorkItem to WorkItem is outside its endpoints "
                                               r"\(DDR -> Session; schema.yaml endpoints\)"):
        graph.link(store, "wi-two", "raised_by", "wi-one")
    assert _brain(store, "item", "link", "wi-two", "part_of", "spec-x") == 1
    assert "part_of from WorkItem to Spec is outside its endpoints" in capsys.readouterr().err
    assert _files(store) == before
    graph.link(store, "wi-two", "part_of", "ms-x")   # a pair the endpoints allow
    graph.link(store, "wi-one", "depends_on", "wi-two")   # a type without endpoints: any nodes


def test_a_schema_without_endpoints_keeps_writing_any_pair(store):
    graph.link(store, "wi-two", "raised_by", "wi-one")
    assert graph.endpoint_problems(store, [{"from": "wi-two", "to": "wi-one", "type": "raised_by"}]) == []


def test_ends_of_unknown_type_are_not_checked_and_pending_ends_are_adrs(store):
    _with_endpoints(store)
    assert graph.endpoint_problems(store, [{"from": "wi-one", "to": "other-store-id", "type": "part_of"}]) == []
    with pytest.raises(graph.GraphError, match="decided_by from Spec to ADR is outside its endpoints"):
        graph.link(store, "spec-x", "decided_by", "adr-new", pending={"adr-new"})
    graph.link(store, "wi-two", "decided_by", "adr-new", pending={"adr-new"})


def test_item_add_refuses_before_the_node_is_written(store):
    _with_endpoints(store)
    before = _files(store)
    with pytest.raises(graph.GraphError, match="part_of from WorkItem to WorkItem"):
        graph.add_item(store, "wi-three", "Third", milestone="wi-one")
    with pytest.raises(graph.GraphError, match="specified_by from Milestone to Spec"):
        graph.add_item(store, "ms-y", "Y", node_type="Milestone", status="pending", spec="spec-x")
    assert _files(store) == before


def test_features_link_refuses_before_anything_is_written(store, capsys):
    s = store
    schema = s / "schema.yaml"
    schema.write_text(schema.read_text(encoding="utf-8")
                      .replace("node_types: [", "node_types: [Feature, CodeRef, Repo, ")
                      .replace("edge_types: [", "edge_types: [implemented_by, delivers, ")
                      .replace("status_by_type:\n", "status_by_type:\n  Feature: [have, planned]\n")
                      .replace("statuses: [", "statuses: [have, planned, ") + ENDPOINTS
                      + "  delivers: {from: WorkItem, to: Feature}\n", encoding="utf-8")
    features.add(s, "feat-lab-core", "Core", "engine", "lab", specs=["spec-x"], adrs=["adr-2026-10-30-x"])
    before = _files(s)
    with pytest.raises(features.FeatureError, match="delivers from Milestone to Feature is outside its endpoints"):
        features.link(s, "feat-lab-core", code=["src/lab/core.py"], items=["ms-x"])
    with pytest.raises(features.FeatureError, match="specified_by from Feature to Milestone"):
        features.add(s, "feat-lab-new", "New", "engine", "lab", specs=["ms-x"])
    assert _files(s) == before   # neither the CodeRef, its Repo nor the new feature
    features.link(s, "feat-lab-core", items=["wi-one"])


def test_adr_new_decides_refuses_before_the_log_is_written(store, capsys):
    _with_endpoints(store)
    log = store.parents[1] / "notes" / "decisions.md"
    log.write_text(LOG, encoding="utf-8", newline="\n")
    before = _files(store)
    adr = ["adr", "new", "Y", "--context", "c", "--decision", "d", "--why", "w", "--revisit", "r",
           "--date", "2026-11-01", "--no-affects"]
    assert _brain(store, *adr, "--decides", "wi-one", "--decides", "ms-x") == 1
    assert "ms-x -> adr-pending: decided_by from Milestone to ADR is outside its endpoints" in capsys.readouterr().err
    assert log.read_text(encoding="utf-8") == LOG and _files(store) == before
    assert _brain(store, *adr, "--decides", "wi-one") == 0


def _schema_plus(store, types: str, edges: str, endpoints: str):
    schema = store / "schema.yaml"
    text = schema.read_text(encoding="utf-8")
    text = text.replace("node_types: [", f"node_types: [{types}, ").replace("edge_types: [", f"edge_types: [{edges}, ")
    schema.write_text(text + "endpoints:\n" + endpoints, encoding="utf-8")


def test_lesson_add_refuses_before_the_lesson_is_written(store):
    from brain import lessons
    _schema_plus(store, "Lesson", "learned_from, enforced_by, led_to", "  learned_from: {from: Lesson, to: Session}\n")
    before = _files(store)
    with pytest.raises(graph.GraphError, match="learned_from from Lesson to WorkItem is outside its endpoints"):
        lessons.add(store, "les-x", "X", trigger="t", anti_pattern="a", check="c", frm=["wi-one"], propose=False)
    assert _files(store) == before


def test_lesson_seen_refuses_before_its_counters_are_written(store):
    from brain import lessons
    _schema_plus(store, "Lesson", "learned_from, enforced_by, led_to", "  learned_from: {from: Lesson, to: WorkItem}\n")
    lessons.add(store, "les-x", "X", trigger="t", anti_pattern="a", check="c", frm=["wi-one"], propose=False)
    before = _files(store)
    with pytest.raises(graph.GraphError, match="learned_from from Lesson to Spec is outside its endpoints"):
        lessons.seen(store, "les-x", frm=["spec-x"], propose=False)
    assert _files(store) == before   # seen, last_seen and the status left as they were


def test_a_computed_affects_outside_its_endpoints_is_said_and_left_to_review(store, capsys):
    from brain import premises
    from brain.commands import adr
    _schema_plus(store, "Assumption", "rests_on, revisit_when, affects", "  affects: {from: ADR, to: Spec}\n")
    rows = [{"id": "wi-one", "effect": "weakens", "via": "x"}, {"id": "spec-x", "effect": "weakens", "via": "x"}]
    written, review = adr._computed_affects(store, "adr-2026-10-30-x", rows, "2026-11-01")
    assert [e["to"] for e in written] == ["spec-x"] and review == ["wi-one"]
    assert "note: adr-2026-10-30-x -> wi-one: affects from ADR to WorkItem is outside its endpoints" in \
        capsys.readouterr().err
    assert [e["to"] for e in premises.edges(store) if e["type"] == "affects"] == ["spec-x"]


def test_tech_add_and_limit_refuse_before_the_node_is_written(store):
    from brain import techgraph
    _schema_plus(store, "Technology, Assumption", "alternative_to, limited_by, used_by, rests_on, revisit_when, affects",
                 "  used_by: {from: Technology, to: Spec}\n  limited_by: {from: WorkItem, to: Assumption}\n")
    before = _files(store)
    with pytest.raises(techgraph.TechError, match="used_by from Technology to WorkItem is outside its endpoints"):
        techgraph.add(store, "tech-x", "X", ring="trial", kind="library", used_by=["wi-one"])
    assert _files(store) == before
    techgraph.add(store, "tech-x", "X", ring="trial", kind="library", used_by=["spec-x"])
    before = _files(store)
    with pytest.raises(techgraph.TechError, match="limited_by from Technology to Assumption is outside"):
        techgraph.limit(store, "lab", "tech-x", "It holds 10 cups", metric="cups")
    assert _files(store) == before


def test_a_premise_of_a_new_adr_is_refused_outside_its_endpoints(store):
    from brain import premises
    _schema_plus(store, "Assumption", "rests_on, revisit_when, affects", "  rests_on: {from: ADR, to: Spec}\n")
    with pytest.raises(premises.PremiseError, match="rests_on from ADR to WorkItem is outside its endpoints"):
        premises.check_add(store, premises.PENDING_ADR, "rests_on", "wi-one", {}, pending={premises.PENDING_ADR})
    assert premises.check_add(store, premises.PENDING_ADR, "rests_on", "spec-x", {}, pending={premises.PENDING_ADR})
