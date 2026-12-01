"""wi-brain-decision-premises: brain decision premise add|list|rm, brain decision premises NODE, brain adr new
--rests-on --revisit-when, and the one-way-door advisory (brain.premises; docs/premises.md)."""

import json
from pathlib import Path

import pytest
from brain import cli, graph, premises

DEFAULT = Path(cli.__file__).parent / "templates" / "schemas" / "default.yaml"
LOG = """# Decisions

## 2026-01-02 — A format for the cups

**Context.** Cups need a format.

**Decision.** The cup file is YAML.

**Scope.** This lab, up to 1.0.

**Why.** It reads well.

**Target compatibility.**
- `wi-later`: compatible

**Revisit if.** a second kettle arrives.

## 2026-01-03 — Meet on Mondays

**Context.** x.

**Decision.** Meet on Mondays.

**Revisit if.** never.
"""
CUPS = "adr-2026-01-02-a-format-for-the-cups"
MONDAYS = "adr-2026-01-03-meet-on-mondays"


@pytest.fixture
def lab(tmp_path, monkeypatch):
    """A brain-made store (brain init's default schema, the decisions layer v2), its log and its registry."""
    root = tmp_path / "lab"
    store = root / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(DEFAULT.read_text(encoding="utf-8").replace("{owner_line}", ""),
                                       encoding="utf-8")
    (store / "edges.yaml").write_text("", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(
        "- {id: wi-now, type: WorkItem, status: todo, title: Now}\n"
        "- {id: wi-later, type: WorkItem, status: todo, title: Later}\n"
        "- {id: ms-tea, type: Milestone, status: pending, title: First cup}\n", encoding="utf-8")
    (store / "nodes" / "_generated_decisions.yaml").write_text(
        f"- {{id: {CUPS}, type: ADR, status: active, title: A format for the cups, "
        f"anchor: 'notes/decisions.md#{CUPS[4:]}'}}\n"
        f"- {{id: {MONDAYS}, type: ADR, status: active, title: Meet on Mondays, "
        f"anchor: 'notes/decisions.md#{MONDAYS[4:]}'}}\n", encoding="utf-8")
    (store / "edges" / "work.yaml").write_text(f"- {{from: wi-now, to: {CUPS}, type: decided_by}}\n",
                                               encoding="utf-8")
    (root / "notes" / "decisions.md").write_text(LOG, encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    (tmp_path / "projects.yaml").write_text(f"lab: {{root: {root.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.chdir(root)
    return root, store


def brain(*argv) -> int:
    return cli.main(list(argv))


def test_add_list_show_and_remove_a_premise(lab, capsys):
    root, store = lab
    assert brain("decision", "premise", "add", CUPS, "--rests-on", "wi-now", "--kind", "item", "--holds", "open",
                 "--since", "2026-01-02") == 0
    assert brain("decision", "premise", "add", CUPS, "--revisit-when", "wi-later", "--when", "done", "--then",
                 "JSON") == 0
    text = (store / premises.FILE).read_text(encoding="utf-8")
    assert f"- {{from: {CUPS}, to: wi-now, type: rests_on, props: {{kind: item, holds: open, since: " in text
    assert "(brain decision premise add)" in text
    capsys.readouterr()
    assert brain("decision", "premises", CUPS, "--json") == 0
    doc = json.loads(capsys.readouterr().out)
    assert list(doc) == ["v", "node", "rests_on", "revisit_when", "affects", "rested_on_by", "revisited_by",
                         "affected_by"] and doc["v"] == 1
    assert doc["rests_on"][0]["end"] == {"id": "wi-now", "type": "WorkItem", "status": "todo", "title": "Now"}
    assert doc["revisit_when"][0]["props"] == {"when": "done", "then": "JSON"}
    assert brain("decision", "premises", "wi-later") == 0
    assert f"<- revisit_when  {CUPS}" in capsys.readouterr().out
    assert brain("decision", "premise", "list", "--json") == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed["counts"] == {"rests_on": 1, "revisit_when": 1, "affects": 0, "assumptions": 0}
    assert brain("decision", "premise", "rm", CUPS, "wi-now") == 0
    assert [e["to"] for e in premises.edges(store)] == ["wi-later"]


def test_a_premise_shares_a_pair_with_another_edge(lab, capsys):
    root, store = lab
    assert brain("decision", "premise", "add", "wi-now", "--rests-on", CUPS) == 0   # wi-now is decided_by CUPS
    assert brain("item", "link", "wi-later", "depends_on", "wi-now") == 0
    assert brain("decision", "premise", "add", "wi-later", "--rests-on", "wi-now") == 0
    assert brain("item", "unlink", "wi-later", "wi-now") == 0   # the depends_on edge, never the premise
    assert [(e["from"], e["to"]) for e in premises.edges(store)] == [("wi-now", CUPS), ("wi-later", "wi-now")]
    capsys.readouterr()
    assert brain("check") == 0, capsys.readouterr()


@pytest.mark.parametrize("argv, said", [
    (["wi-now", "--rests-on", "wi-gone"], "wi-gone: unknown node"),
    (["wi-now", "--rests-on", "wi-later", "--kind", "mood"], "--kind 'mood': one of item"),
    (["wi-now", "--revisit-when", "wi-later"], "--when '': one of done"),
    (["wi-now", "--revisit-when", "wi-later", "--when", "after:soon"], "--when 'after:soon'"),
    (["wi-now", "--affects", "wi-later", "--effect", "weakens"], "affects goes from an ADR"),
    ([CUPS, "--affects", "wi-later", "--effect", "delights"], "--effect 'delights'"),
    (["wi-now", "--rests-on", "wi-later", "--when", "done"], "rests_on takes kind, holds, since, not when"),
    (["wi-now", "--rests-on", "wi-later", "--since", "soon"], "--since 'soon': YYYY-MM-DD"),
    (["wi-now", "--rests-on", "wi-now"], "a premise of itself"),
    (["wi-now", "--rests-on", "wi-later", "--assume", "x"], "takes one of"),
    (["wi-now", "--assume", "the quota resets weekly", "--class", "checkable"], "needs --check v1:"),
    (["wi-now", "--assume", "the quota resets weekly", "--check", "v1:weather sunny"], "v1 subjects"),
    (["wi-gone", "--assume", "the quota resets weekly"], "wi-gone: unknown node"),
])
def test_a_write_is_strict_and_writes_nothing_when_refused(lab, capsys, argv, said):
    root, store = lab
    assert brain("decision", "premise", "add", *argv) == 1
    assert said in capsys.readouterr().err
    assert not (store / premises.FILE).exists() and not (store / premises.NODES_FILE).exists()


def test_the_same_premise_twice_is_refused(lab, capsys):
    assert brain("decision", "premise", "add", CUPS, "--rests-on", "wi-now") == 0
    assert brain("decision", "premise", "add", CUPS, "--rests-on", "wi-now", "--holds", "x") == 1
    assert "already written in edges/decisions.yaml" in capsys.readouterr().err


def test_an_assumption_is_made_once_and_shared(lab, capsys):
    root, store = lab
    assert brain("decision", "premise", "add", CUPS, "--assume", "One person decides for the lab", "--kind",
                 "people", "--holds", "one owner") == 0
    assert brain("decision", "premise", "add", MONDAYS, "--assume", "One person decides for the lab") == 0
    assert "reused asm-lab-one-person-decides-for-the-lab" in capsys.readouterr().out
    assert brain("decision", "premise", "add", "wi-now", "--assume", "One person decides for the lab", "--class",
                 "watchable") == 1 and "describe a new Assumption only" in capsys.readouterr().err
    assert premises.assume(store, "My_Lab", "x y", today="2026-01-01")[0]["id"] == "asm-my-lab-x-y"
    node = graph.node_index(store)["asm-lab-one-person-decides-for-the-lab"][1]
    assert node["type"] == "Assumption" and node["status"] == "unknown"
    assert node["props"] == {"statement": "One person decides for the lab", "class": "judgement", "kind": "people"}
    assert brain("decision", "premise", "add", "wi-now", "--assume", "Two people decide", "--slug",
                 "one-person-decides-for-the-lab") == 1
    assert "frozen at birth" in capsys.readouterr().err
    assert brain("decision", "premise", "add", "wi-now", "--assume", "The quota resets weekly", "--class",
                 "checkable", "--check", "v1:date < 2027-01-01", "--review-by", "2026-06-01") == 0
    capsys.readouterr()
    assert brain("decision", "premises", "asm-lab-one-person-decides-for-the-lab", "--json") == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["node"]["assumption"]["class"] == "judgement"
    assert sorted(e["from"] for e in doc["rested_on_by"]) == [CUPS, MONDAYS]
    assert brain("check") == 0, capsys.readouterr()


def test_adr_new_writes_its_premises_or_nothing(lab, capsys):
    root, store = lab
    log = root / "notes" / "decisions.md"
    before = log.read_text(encoding="utf-8")
    base = ["adr", "new", "Saucers too", "--context", "c", "--decision", "d", "--why", "w", "--revisit", "r",
            "--date", "2026-01-06"]
    assert brain(*base, "--revisit-when", "wi-later=eventually") == 1   # refused before the log is written
    assert "--when 'eventually'" in capsys.readouterr().err and log.read_text(encoding="utf-8") == before
    assert brain(*base, "--rests-on", "wi-gone") == 1 and log.read_text(encoding="utf-8") == before
    assert brain(*base, "--revisit-when", "wi-later") == 1   # ID=WHEN
    assert brain(*base, "--rests-on", f"{CUPS}=the cup file is YAML", "--revisit-when", "ms-tea=done") == 0
    assert "2 edge(s)" in capsys.readouterr().out
    got = {(e["from"], e["to"], e["type"]): e.get("props") for e in premises.edges(store)}
    assert got == {("adr-2026-01-06-saucers-too", CUPS, "rests_on"): {"holds": "the cup file is YAML"},
                   ("adr-2026-01-06-saucers-too", "ms-tea", "revisit_when"): {"when": "done"}}


def test_the_one_way_door_with_no_premise_is_an_advisory(lab, capsys):
    root, store = lab
    logs = [root / "notes" / "decisions.md"]
    assert [d["id"] for d in premises.bare_doors(store, logs, root)] == [CUPS]   # Mondays is a two-way door
    assert "1 one-way-door ADR(s) rest on no premise" in premises.check_lines(store, logs, root)[0]
    assert brain("adr", "target", "--json") == 0
    found = json.loads(capsys.readouterr().out)["findings"]
    assert ("decision.premise-missing", f"decision:{CUPS}") in {(f["id"], f["subjects"][0]) for f in found}
    assert brain("decision", "premise", "add", CUPS, "--revisit-when", "wi-later", "--when", "done") == 0
    assert premises.check_lines(store, logs, root) == []


def test_a_dangling_premise_fails_the_check_by_name(lab, capsys):
    root, store = lab
    assert brain("decision", "premise", "add", CUPS, "--rests-on", "wi-later") == 0
    work = store / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8").replace("- {id: wi-later, type: WorkItem, status: todo, "
                                                             "title: Later}\n", ""), encoding="utf-8")
    capsys.readouterr()
    assert brain("check") == 1
    assert f"premise rests_on {CUPS} -> wi-later: unknown target 'wi-later'" in capsys.readouterr().err
    assert brain("decision", "premise", "rm", CUPS, "wi-later") == 0


def test_a_store_before_the_layer_v2_reads_no_premise_and_says_the_way(lab, capsys):
    root, store = lab
    schema = store / "schema.yaml"
    schema.write_text(schema.read_text(encoding="utf-8").replace("rests_on, revisit_when, affects, ", "")
                      .replace("ADR, Assumption", "ADR"), encoding="utf-8")
    assert not premises.supported(store)
    assert brain("decision", "premise", "list") == 0 and "0 premise(s)" in capsys.readouterr().out
    assert brain("decision", "premises", CUPS) == 0 and "no premise" in capsys.readouterr().out
    assert premises.check_lines(store, [root / "notes" / "decisions.md"], root) == []   # no advisory without v2
    assert brain("decision", "premise", "add", CUPS, "--rests-on", "wi-now") == 1
    assert "layers upgrade decisions" in capsys.readouterr().err
