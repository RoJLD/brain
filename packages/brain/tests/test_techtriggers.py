"""wi-brain-tech-triggers: brain tech measure (a limit's value from its measured_by, dated) and brain tech triggers
(an alternative's trigger read by the premises' evaluator, a met one filed once as a revisit DDR and never a switch, a
trigger without a metric a dated review in the digest) (brain.techtriggers; docs/tech.md)."""

import json
from pathlib import Path

import pytest
from brain import cli, decisions, digest, graph, premiseeval, techtriggers

from research_graph.cli import main as rg_main

DEFAULT = Path(cli.__file__).parent / "templates" / "schemas" / "default.yaml"
ADR = "adr-2026-01-02-keep-the-cups-in-yaml"
LIMIT = "asm-lab-walks-stay-short"
BENCH_LIMIT = "asm-lab-bench-recall"


@pytest.fixture
def lab(tmp_path, monkeypatch):
    """A brain-made store with the tech layer, a bench item with a number, records/ddr, a choice in force, its
    limits and three alternatives: one with a check trigger, one with a text trigger, one retired."""
    root = tmp_path / "lab"
    store = root / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (root / "records" / "ddr").mkdir(parents=True)
    (store / "schema.yaml").write_text(DEFAULT.read_text(encoding="utf-8").replace("{owner_line}", ""),
                                       encoding="utf-8")
    (store / "edges.yaml").write_text("", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(
        "- {id: wi-bench, type: WorkItem, status: todo, title: Bench the kettle, props: {recall: 0.82}}\n",
        encoding="utf-8")
    (store / "nodes" / "_generated_decisions.yaml").write_text(
        f"- {{id: {ADR}, type: ADR, status: active, title: Keep the cups in YAML, "
        f"anchor: 'notes/decisions.md#{ADR[4:]}'}}\n", encoding="utf-8")
    (root / "config.json").write_text(json.dumps({"v": 1}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    (tmp_path / "projects.yaml").write_text(f"lab: {{root: {root.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.chdir(root)
    assert rg_main(["--store", str(store), "layers", "add", "tech", "--write"]) == 0
    assert brain("tech", "add", "tech-yaml-git", "--title", "YAML in git", "--ring", "adopt", "--kind", "format",
                 "--alias", "yaml", "--adr", ADR) == 0
    assert brain("tech", "limit", "yaml", "--statement", "Walks stay short", "--metric", "sessions",
                 "--threshold", "3", "--measured-by", "ledger:sessions.7d", "--slug", "walks-stay-short") == 0
    assert brain("tech", "limit", "yaml", "--statement", "Bench recall", "--metric", "recall",
                 "--measured-by", "node:wi-bench/recall", "--slug", "bench-recall") == 0
    assert brain("tech", "limit", "yaml", "--statement", "Fits in a head", "--metric", "files",
                 "--measured-by", "a person counts them", "--slug", "fits-in-a-head") == 0
    assert brain("tech", "add", "tech-graph-db", "--title", "A graph DB", "--ring", "assess", "--kind", "library",
                 "--alternative-to", "yaml", "--why-not-now", "no query needs it",
                 "--trigger", f"v1:measure node:{BENCH_LIMIT}/value > 0.8") == 0
    assert brain("tech", "add", "tech-sqlite", "--title", "SQLite", "--ring", "hold", "--kind", "library",
                 "--alternative-to", "yaml", "--why-not-now", "diffs matter", "--trigger", "diffs stop mattering") == 0
    assert brain("tech", "add", "tech-old", "--title", "Old", "--ring", "superseded", "--kind", "library",
                 "--alternative-to", "yaml", "--why-not-now", "gone", "--trigger", "v1:date >= 2000-01-01") == 0
    graph._edit(store, "tech-old", lambda n: n.update(status="retired"))
    return root, store


def brain(*argv) -> int:
    return cli.main(list(argv))


def _json(capsys, *argv) -> dict:
    capsys.readouterr()
    assert brain(*argv, "--json") == 0
    return json.loads(capsys.readouterr().out)


def test_measure_reads_each_limit_from_its_measured_by_and_writes_it_dated_once(lab, capsys):
    root, store = lab
    doc = _json(capsys, "tech", "measure", "--today", "2026-06-01")
    assert doc["v"] == 1 and set(doc) == {"v", "today", "store", "limits", "counts"}
    by = {r["id"]: r for r in doc["limits"]}
    assert by[BENCH_LIMIT]["state"] == "measured" and by[BENCH_LIMIT]["value"] == 0.82
    assert by["asm-lab-fits-in-a-head"]["state"] == "by hand" and by["asm-lab-fits-in-a-head"]["value"] is None
    assert by[LIMIT]["state"] == "measured" and by[LIMIT]["tech"] == "tech-yaml-git"
    text = (store / "nodes" / "assumptions.yaml").read_text(encoding="utf-8")
    assert "measured:" not in text                                     # a plan writes nothing
    assert brain("tech", "measure", "--today", "2026-06-01", "--write") == 0
    node = graph.node_index(store)[BENCH_LIMIT][1]
    assert node["props"]["value"] == 0.82 and node["props"]["measured"] == "2026-06-01"
    assert "recall" in node["props"]["measure_evidence"]
    assert "measured" not in graph.node_index(store)["asm-lab-fits-in-a-head"][1]["props"]   # never typed
    written = (store / "nodes" / "assumptions.yaml").read_text(encoding="utf-8")
    assert _json(capsys, "tech", "measure", "--today", "2026-06-01")["counts"]["to_write"] == 0
    assert brain("tech", "measure", "--today", "2026-06-01", "--write") == 0
    assert (store / "nodes" / "assumptions.yaml").read_text(encoding="utf-8") == written   # the same day: unchanged
    assert [r["id"] for r in _json(capsys, "tech", "measure", BENCH_LIMIT)["limits"]] == [BENCH_LIMIT]
    assert len(_json(capsys, "tech", "measure", "yaml")["limits"]) == 3
    capsys.readouterr()
    assert brain("tech", "why", "yaml") == 0 and "= 0.82 on 2026-06-01" in capsys.readouterr().out


def test_a_trigger_is_met_when_its_check_holds_and_filed_once_never_a_switch(lab, capsys):
    root, store = lab
    doc = _json(capsys, "tech", "triggers", "--today", "2026-06-01")
    assert set(doc) == {"v", "today", "store", "triggers", "reviews", "counts"}
    [t] = doc["triggers"]                                              # the retired alternative is not read
    assert (t["from"], t["to"], t["type"], t["state"]) == ("tech-graph-db", "tech-yaml-git", "alternative_to",
                                                             "unknown")   # no value measured yet
    assert brain("tech", "measure", "--write", "--today", "2026-06-01") == 0
    [t] = _json(capsys, "tech", "triggers", "--today", "2026-06-01")["triggers"]
    assert t["state"] == "met" and "0.82" in t["evidence"]
    edges = (store / "edges" / "tech.yaml").read_text(encoding="utf-8")
    nodes = (store / "nodes" / "tech.yaml").read_text(encoding="utf-8")
    assert brain("tech", "triggers", "--write", "--today", "2026-06-01") == 0
    [ddr_id] = [f.stem for f in (root / "records" / "ddr").glob("*.yaml")]
    _, ddr = decisions.find(root, ddr_id, exact=True)
    assert ddr["title"] == "Revisit tech-yaml-git: tech-graph-db's trigger is met"
    assert 2 <= len(ddr["options"]) <= 4 and ddr["options"][0]["label"] == "Review tech-yaml-git"
    assert ADR in json.dumps(ddr)                                      # linked to the ADR that chose it
    assert (store / "edges" / "tech.yaml").read_text(encoding="utf-8") == edges     # never a switch
    assert (store / "nodes" / "tech.yaml").read_text(encoding="utf-8") == nodes
    again = _json(capsys, "tech", "triggers", "--today", "2026-06-02")
    assert again["triggers"][0]["filed"] == ddr_id and again["counts"]["to_file"] == 0
    assert brain("tech", "triggers", "--write", "--today", "2026-06-02") == 0
    assert len(list((root / "records" / "ddr").glob("*.yaml"))) == 1   # filed once


def test_the_one_evaluator_reads_them_so_sync_and_the_alerts_pass_see_them(lab, capsys):
    root, store = lab
    assert brain("tech", "measure", "--write") == 0
    rep = premiseeval.report(store, root, "lab", offline=True)
    assert [t["type"] for t in rep["triggers"]] == ["alternative_to"] and rep["counts"]["to_file"] == 1
    rows = premiseeval.alert_rows([store], root, "lab")
    assert [r["subject"] for r in rows] == ["tech-graph-db"] and "reopened by" in rows[0]["message"]
    wrote = premiseeval.write(store, root, "lab", rep)
    assert len(wrote["filed"]) == 1 and wrote["filed"][0].startswith("ddr-")
    assert premiseeval.to_file(premiseeval.report(store, root, "lab", offline=True)) == []


def test_a_trigger_without_a_metric_is_a_dated_review_in_the_digest(lab, capsys):
    root, store = lab
    doc = _json(capsys, "tech", "triggers", "--today", "2026-06-01")
    assert [(r["from"], r["trigger"], r["due"]) for r in doc["reviews"]] == \
        [("tech-sqlite", "diffs stop mattering", True)]
    rows = premiseeval.digest_rows(store, "2026-05-28", "2026-06-04")
    assert [(t["from"], t["day"]) for t in rows["triggers"]] == [("tech-sqlite", "2026-06-04")]
    part = digest._premises(rows)
    assert any("review on 2026-06-04 tech-sqlite -> tech-yaml-git" in line and "diffs stop mattering" in line
               for line in part.levels[0])
    text = (store / "edges" / "tech.yaml").read_text(encoding="utf-8")
    (store / "edges" / "tech.yaml").write_text(
        text.replace('trigger: "diffs stop mattering"', 'trigger: "diffs stop mattering", review_by: "2026-09-01"'),
        encoding="utf-8")
    assert techtriggers.reviews(store, "2026-06-04")[0]["due"] is False
    assert premiseeval.digest_rows(store, "2026-05-28", "2026-06-04")["triggers"] == []


@pytest.mark.parametrize("trigger, ok", [("v1:measure ledger:cost.30d > 200", True), ("v1:nonsense", False),
                                         ("v9:later", False), ("a walk over 250 ms", True)])
def test_a_trigger_written_as_a_check_is_checked_before_it_is_written(lab, capsys, trigger, ok):
    root, store = lab
    code = brain("tech", "add", "tech-new", "--title", "New", "--ring", "assess", "--kind", "library",
                 "--alternative-to", "yaml", "--why-not-now", "w", "--trigger", trigger)
    assert (code == 0) is ok
    if not ok:
        assert "--trigger" in capsys.readouterr().err and "tech-new" not in graph.node_index(store)


def test_an_unknown_reference_is_refused(lab, capsys):
    capsys.readouterr()
    assert brain("tech", "measure", "tech-nope") == 1 and "tech-nope" in capsys.readouterr().err
    assert brain("tech", "triggers", "tech-nope") == 1


def test_a_checkable_limits_revisit_measures_now_after_its_value_was_written(lab, capsys):
    """Review of #464: brain tech measure --write records props.value on a limit; a checkable limit's
    above:N/below:N revisit still reads its check's measure now, never that snapshot of an earlier day."""
    from brain import premises
    root, store = lab
    assert brain("tech", "limit", "yaml", "--statement", "Recall stays low", "--metric", "recall",
                 "--measured-by", "node:wi-bench/recall", "--check", "v1:measure node:wi-bench/recall < 0.9",
                 "--slug", "recall-stays-low") == 0
    lid = "asm-lab-recall-stays-low"
    premises.add(store, ADR, premises.REVISIT, lid, {"when": "above:0.85"})
    assert brain("tech", "measure", lid, "--today", "2026-06-01", "--write") == 0
    assert graph.node_index(store)[lid][1]["props"]["value"] == 0.82
    graph.set_item(store, "wi-bench", ["props.recall=0.95"])            # the bench moved since the measure
    doc = premiseeval.report(store, root, "lab", "2026-06-02")
    [t] = [t for t in doc["triggers"] if t["to"] == lid]
    assert t["state"] == "met" and "0.95" in t["evidence"], t
    graph.set_item(store, "wi-bench", ["props.recall=n/a"])             # unreadable now: unknown, never the snapshot
    [t] = [t for t in premiseeval.report(store, root, "lab", "2026-06-02")["triggers"] if t["to"] == lid]
    assert t["state"] == "unknown", t


@pytest.mark.parametrize("check", ["v1:measure node:wi-bench/recall", "v1:measure", "v2:measure node:wi-bench/recall < 1"])
def test_a_measure_check_it_cannot_read_is_unknown_never_the_snapshot_nor_a_crash(lab, check):
    root, store = lab
    graph._edit(store, BENCH_LIMIT, lambda n: n["props"].update({"class": "checkable", "check": check, "value": 5}))
    ctx = premiseeval.context(store, root, "lab", "2026-06-01")
    value, said = premiseeval._number_of(BENCH_LIMIT, ctx)
    assert value is None and "check" in said, said


@pytest.mark.parametrize("day", ["2026-13-40", "20260601"])
@pytest.mark.parametrize("sub", ["measure", "triggers"])
def test_tech_refuses_a_malformed_day_as_premise_eval_does(lab, capsys, sub, day):
    """Review of #464: brain tech measure|triggers --today checks its day (brain decision premise eval's rule):
    a malformed day, or one not written YYYY-MM-DD, is refused before anything is read or written."""
    root, store = lab
    before = (store / "nodes" / "assumptions.yaml").read_text(encoding="utf-8")
    capsys.readouterr()
    assert brain("tech", sub, "--today", day, "--write") == 1
    assert "--today" in capsys.readouterr().err
    assert (store / "nodes" / "assumptions.yaml").read_text(encoding="utf-8") == before
    assert brain("decision", "premise", "eval", "--today", day) == 1
