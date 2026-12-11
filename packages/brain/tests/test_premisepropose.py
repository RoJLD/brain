"""wi-brain-premises-backfill: brain decision premise list --propose, the premises the prose names by id, proposed at
zero token and never written (brain.premisepropose; docs/premises.md, « The backfill »)."""

import json
import shlex
from pathlib import Path

import pytest
from brain import cli, premisepropose, premises

DEFAULT = Path(cli.__file__).parent / "templates" / "schemas" / "default.yaml"
CUPS = "adr-2026-01-10-a-format-for-the-cups"
OLD = "adr-2026-01-05-an-old-kettle"
NEW = "adr-2026-01-20-a-new-kettle"
LOG = f"""# Decisions

## 2026-01-05 — An old kettle

**Context.** x.

**Decision.** Keep the old kettle.

**Revisit if.** wi-now lands.

## 2026-01-10 — A format for the cups

**Context.** Cups need a format.

**Decision.** The cup file is YAML.

**Revisit if.** wi-now is done; wi-early landed before this; wi-late lands; wave s2 closes; guards.x is turned on;
the spec spec-cups changes; or {OLD} is reread.

## 2026-01-20 — A new kettle

**Context.** x.

**Decision.** Reverses the old kettle.

**Supersedes.** {OLD}

**Revisit if.** TODO
"""


@pytest.fixture
def lab(tmp_path, monkeypatch):
    """A brain-made store (the decisions layer v2) with items, a wave, a Setting, a spec, its log and registry."""
    root = tmp_path / "lab"
    store = root / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(DEFAULT.read_text(encoding="utf-8").replace("{owner_line}", ""),
                                       encoding="utf-8")
    (store / "edges.yaml").write_text("", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(
        "- {id: wi-now, type: WorkItem, status: todo, title: Now, props: {priority_reason: 'needs wi-late first; "
        "see wi-ghost', decided_2026_01_10: 'Ada (adr-2026-01-10-a-format-for-the-cups): YAML'}}\n"
        "- {id: wi-early, type: WorkItem, status: done, title: Early, props: {done: '2026-01-08 shipped'}}\n"
        "- {id: wi-late, type: WorkItem, status: done, title: Late, props: {done: '2026-01-15 shipped'}}\n"
        "- {id: wi-shut, type: WorkItem, status: done, title: Shut, props: {priority_reason: 'after wi-now'}}\n"
        "- {id: ms-tea, type: Milestone, status: pending, title: First cup, props: {trigger: 'spec-cups section 2 "
        "holds'}}\n"
        "- {id: wave-s2, type: Milestone, status: pending, title: Wave s2, props: {kind: wave, seq: 2}}\n"
        "- {id: spec-cups, type: Spec, status: active, title: Cups}\n", encoding="utf-8")
    (store / "nodes" / "_generated_settings.yaml").write_text(
        "- {id: 'cfg:lab:config:guards.x', type: Setting, status: active, title: config.json guards.x, "
        "props: {key: guards.x, file: config.json, source: config.json}}\n", encoding="utf-8")
    (store / "nodes" / "_generated_decisions.yaml").write_text(
        "".join(f"- {{id: {a}, type: ADR, status: active, title: {a}}}\n" for a in (OLD, CUPS, NEW)),
        encoding="utf-8")
    (store / "edges" / "work.yaml").write_text(
        f"- {{from: wi-now, to: {CUPS}, type: decided_by}}\n- {{from: {NEW}, to: {OLD}, type: supersedes}}\n",
        encoding="utf-8")
    (root / "notes" / "decisions.md").write_text(LOG, encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    (tmp_path / "projects.yaml").write_text(f"lab: {{root: {root.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.chdir(root)
    return root, store


def brain(*argv) -> int:
    return cli.main(list(argv))


def proposed(capsys, *extra) -> dict:
    capsys.readouterr()
    assert brain("decision", "premise", "list", "--propose", "--json", *extra) == 0
    return json.loads(capsys.readouterr().out)


def by_pair(doc: dict) -> dict:
    return {(p["from"], p["type"], p["to"]): p for p in doc["proposals"]}


def test_the_revisit_ifs_give_revisit_when_edges_with_their_state(lab, capsys):
    doc = proposed(capsys)
    assert list(doc) == ["v", "node", "proposals", "counts"] and doc["v"] == 1
    got = by_pair(doc)
    rv = {k[2]: p for k, p in got.items() if k[0] == CUPS}
    assert list(rv) == sorted(["wi-now", "wi-early", "wi-late", "wave-s2", "cfg:lab:config:guards.x", "spec-cups",
                               OLD])   # each once, sorted by target
    assert {t: (p["props"].get("when"), p["props"].get("kind"), p["state"]) for t, p in rv.items()} == {
        "wi-now": ("done", "item", "open"),
        "wi-early": ("done", "item", "known"),     # closed before the ADR's day: written knowing it
        "wi-late": ("done", "item", "met"),        # closed after it: a sync would file it at once
        "wave-s2": ("wave-closed", "item", "open"),
        "cfg:lab:config:guards.x": ("changed", "config", "open"),   # no git history: nothing changed
        "spec-cups": ("judgement", "item", "judgement"),            # no status of a spec says done
        OLD: ("judgement", "decision", "judgement")}
    assert rv["wave-s2"]["said"] == "wave s2 closes"
    assert rv["wi-now"]["live"] and rv["wi-now"]["source"] == "revisit" and rv["wi-now"]["day"] == "2026-01-10"
    assert rv["wi-now"]["end"] == {"id": "wi-now", "type": "WorkItem", "status": "todo", "title": "Now"}
    assert not any(k[0] in (OLD, NEW) for k in got)   # superseded; a TODO Revisit if
    assert doc["counts"]["open"] == 3 and doc["counts"]["met"] == 1 and doc["counts"]["known"] == 1


def test_the_reason_props_give_rests_on_edges(lab, capsys):
    doc = proposed(capsys)
    got = by_pair(doc)
    late = got[("wi-now", "rests_on", "wi-late")]
    assert late["props"] == {"kind": "item"} and late["source"] == "priority_reason" and late["state"] == "-"
    assert late["said"] == "needs wi-late first" and late["live"]
    assert got[("ms-tea", "rests_on", "spec-cups")]["source"] == "trigger"
    assert not got[("wi-shut", "rests_on", "wi-now")]["live"]       # a closed node is not a live source
    assert ("wi-now", "rests_on", CUPS) not in got                  # decided_by already says it
    assert doc["counts"]["decided"] == 1
    assert not any(k[2] == "wi-ghost" for k in got)                 # not a node of the store
    assert doc["counts"]["by_source"] == {"priority_reason": 2, "revisit": 7, "trigger": 1}


def test_live_node_and_recorded_filters(lab, capsys):
    root, store = lab
    assert brain("decision", "premise", "add", CUPS, "--revisit-when", "wi-now", "--when", "done") == 0
    doc = proposed(capsys)
    assert (CUPS, "revisit_when", "wi-now") not in by_pair(doc) and doc["counts"]["recorded"] == 1
    live = proposed(capsys, "--live")
    assert live["proposals"] and all(p["live"] for p in live["proposals"])
    assert ("wi-shut", "rests_on", "wi-now") not in by_pair(live)
    one = proposed(capsys, "wave-s2")
    assert [(p["from"], p["to"]) for p in one["proposals"]] == [(CUPS, "wave-s2")] and one["node"] == "wave-s2"


def test_an_unknown_node_is_refused(lab, capsys):
    assert brain("decision", "premise", "list", "--propose", "wi-nope") == 1
    assert "wi-nope: unknown node" in capsys.readouterr().err


def test_each_proposal_line_passes_the_real_parser_and_records_it(lab, capsys):
    root, store = lab
    doc = proposed(capsys)
    keep = [p for p in doc["proposals"] if p["state"] in ("open", "-", "judgement")]
    for p in keep:
        argv = shlex.split(p["command"])
        assert argv[:4] == ["brain", "decision", "premise", "add"]
        assert brain(*argv[1:]) == 0, p["command"]
    written = {(e["from"], e["type"], e["to"]) for e in premises.edges(store)}
    assert {(p["from"], p["type"], p["to"]) for p in keep} == written
    assert not proposed(capsys)["proposals"] or all(p["state"] in ("met", "known")
                                                    for p in proposed(capsys)["proposals"])


def test_the_text_view_says_nothing_is_written(lab, capsys):
    capsys.readouterr()
    assert brain("decision", "premise", "list", "--propose") == 0
    out = capsys.readouterr().out
    assert out.startswith("10 premise(s) proposed (7 revisit_when, 3 rests_on;")
    assert "nothing is written here" in out
    assert (f"- {CUPS} revisit_when -> wi-late [WorkItem done] (kind item, when done) [revisit; met; files a revisit "
            "DDR at once: no add line; live]") in out


def test_met_and_known_give_no_add_line(lab, capsys):
    got = by_pair(proposed(capsys))
    for to, state in (("wi-late", "met"), ("wi-early", "known")):
        p = got[(CUPS, "revisit_when", to)]
        assert (p["state"], p["files_at_once"], p["command"]) == (state, True, "")   # a sync would file it at once
    now = got[(CUPS, "revisit_when", "wi-now")]
    assert not now["files_at_once"] and now["command"].startswith(f"brain decision premise add {CUPS} ")


def test_live_without_propose_is_refused(lab, capsys):
    assert brain("decision", "premise", "list", "--live") == 1
    assert "--live filters the proposals: with --propose only" in capsys.readouterr().err


def test_an_adr_without_a_node_odd_props_and_twice_named_targets(lab, capsys):
    root, store = lab
    log = root / "notes" / "decisions.md"
    log.write_text(log.read_text(encoding="utf-8") + "\n## 2026-01-25 — Not synced yet\n\n**Context.** x.\n\n"
                   "**Decision.** y.\n\n**Revisit if.** wi-now lands.\n", encoding="utf-8")
    with (store / "nodes" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write("- {id: wi-odd, type: WorkItem, status: todo, title: Odd, props: [a, b]}\n"
                f"- {{id: wi-twice, type: WorkItem, status: todo, title: Twice, props: {{decided_a: '{CUPS} and "
                f"{CUPS}', decided_b: '{CUPS}'}}}}\n")
    with (store / "edges" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write(f"- {{from: wi-twice, to: {CUPS}, type: decided_by}}\n")
    doc = proposed(capsys)
    assert not any(p["from"].startswith("adr-2026-01-25") for p in doc["proposals"])   # check_add would refuse it
    assert doc["counts"]["no_node"] == 1
    assert doc["counts"]["decided"] == 2   # wi-now's and wi-twice's, each pair once
    assert proposed(capsys, "--live")["counts"]["no_node"] == 1


def test_said_cuts_a_long_clause():
    text = "x " * 300 + "wi-a"
    cut = premisepropose.said(text, "wi-a")
    assert cut.startswith("…") and cut.endswith("wi-a") and len(cut) <= premisepropose.SAID_MAX   # the ref kept
    mid = premisepropose.said("x " * 300 + "wi-a " + "y " * 300, "wi-a")
    assert mid.startswith("…") and mid.endswith("…") and "wi-a" in mid and len(mid) <= premisepropose.SAID_MAX
    assert abs(mid.index("wi-a") - len(mid) // 2) < 10                                           # centred on it
    assert premisepropose.said("a wi-a; b wi-b", "wi-b") == "b wi-b"


def test_said_matches_the_whole_id_not_the_start_of_another():
    assert premisepropose.said("wi-a-b lands; then wi-a", "wi-a") == "then wi-a"
    assert premisepropose.said("wave s2 closes; s2 x", "wave s2") == "wave s2 closes"
