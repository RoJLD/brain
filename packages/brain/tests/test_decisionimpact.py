"""wi-brain-decision-impact: brain decision impact NODE|ADR|SETTING|DDR|--diff, brain impact --diff's decisions at
stake, brain adr new's affects and brain decision ask --touches (brain.decisionimpact; docs/premises.md)."""

import json
from pathlib import Path

import pytest
import yaml
from brain import cli, decisionimpact, premises, records
from brain.decisionimpact import Changed, rest_effect, revisit_effect

DEFAULT = Path(cli.__file__).parent / "templates" / "schemas" / "default.yaml"
CUPS = "adr-2026-01-02-a-format-for-the-cups"
MONDAYS = "adr-2026-01-03-meet-on-mondays"
LOG = f"""# Decisions

## 2026-01-02 — A format for the cups

**Context.** Cups need a format.

**Decision.** The cup file is YAML.

**Revisit if.** a second kettle arrives.

## 2026-01-03 — Meet on Mondays

**Context.** x.

**Decision.** Meet on Mondays, as {CUPS} says.

**Revisit if.** never.
"""
SETTING = "cfg:lab:config:guards.refuse_token_read"
NODES = {
    "nodes/work.yaml": "- {id: wi-now, type: WorkItem, status: todo, title: Now}\n"
                       "- {id: wi-later, type: WorkItem, status: todo, title: Later}\n"
                       "- {id: ms-tea, type: Milestone, status: pending, title: First cup}\n",
    "nodes/_generated_decisions.yaml":
        f"- {{id: {CUPS}, type: ADR, status: active, title: A format for the cups, "
        f"anchor: 'notes/decisions.md#{CUPS[4:]}'}}\n"
        f"- {{id: {MONDAYS}, type: ADR, status: active, title: Meet on Mondays, "
        f"anchor: 'notes/decisions.md#{MONDAYS[4:]}'}}\n",
    "nodes/_generated_settings.yaml":
        f"- {{id: '{SETTING}', type: Setting, status: active, title: guards.refuse_token_read, "
        "props: {key: guards.refuse_token_read, file: config.json, source: config.json, value: true}}\n",
    "edges/work.yaml": f"- {{from: wi-now, to: {CUPS}, type: decided_by}}\n",
    "edges/_generated_settings.yaml": f"- {{from: '{SETTING}', to: {CUPS}, type: decided_by}}\n",
    "edges/decisions.yaml":
        f"- {{from: {CUPS}, to: wi-later, type: revisit_when, props: {{when: done, then: JSON}}}}\n"
        f"- {{from: {CUPS}, to: '{SETTING}', type: rests_on, props: {{kind: config, holds: 'true'}}}}\n"
        f"- {{from: {MONDAYS}, to: {CUPS}, type: rests_on}}\n"
        f"- {{from: ms-tea, to: wi-later, type: rests_on, props: {{holds: todo}}}}\n",
}


def _store(root: Path) -> Path:
    store = root / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(DEFAULT.read_text(encoding="utf-8").replace("{owner_line}", ""),
                                       encoding="utf-8")
    (store / "edges.yaml").write_text("", encoding="utf-8")
    for rel, text in NODES.items():
        (store / rel).write_text(text, encoding="utf-8")
    (root / "notes" / "decisions.md").write_text(LOG, encoding="utf-8")
    return store


@pytest.fixture
def lab(tmp_path, monkeypatch):
    """A brain-made store with premises on an item, a milestone, an ADR and a Setting; its log and its registry."""
    root = tmp_path / "lab"
    store = _store(root)
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    (tmp_path / "projects.yaml").write_text(f"lab: {{root: {root.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.chdir(root)
    return root, store


def brain(*argv) -> int:
    return cli.main(list(argv))


def impact_of(capsys, *argv) -> dict:
    capsys.readouterr()
    assert brain("decision", "impact", *argv, "--json") == 0
    return json.loads(capsys.readouterr().out)


def by_id(doc_or_rows) -> dict:
    rows = doc_or_rows["at_stake"] if isinstance(doc_or_rows, dict) else doc_or_rows
    return {r["id"]: r for r in rows}


# --- the effect rules ---

@pytest.mark.parametrize("props, ch, effect, said", [
    ({}, Changed("x", "removed"), "invalidates", "now removed"),
    ({"holds": "open"}, Changed("x", after="retired"), "invalidates", "now retired"),
    ({"holds": "true"}, Changed("x", after=True), "confirms", "still so"),
    ({"holds": "True "}, Changed("x", after="true"), "confirms", "still so"),
    ({"holds": "3"}, Changed("x", after=4), "invalidates", "holds 3 on x, now 4"),
    ({"holds": "3"}, Changed("x"), "weakens", "check it still holds"),
    ({}, Changed("x"), "weakens", "which changes"),
    ({"holds": "3"}, Changed("x", "at-stake", source="enables"), "weakens", "itself at stake (enables)"),
])
def test_what_a_change_does_to_a_choice_resting_on_it(props, ch, effect, said):
    got, why = rest_effect(props, ch)
    assert got == effect and said in why


@pytest.mark.parametrize("when, ch, state, effect, said", [
    ("changed", Changed("x"), None, "enables", "it does"),
    ("changed", Changed("x", "asked"), None, "enables", "it would"),
    ("done", Changed("x"), "done", "enables", "now done"),
    ("done", Changed("x"), "doing", "review", "not met (now doing)"),
    ("wave-closed", Changed("x"), "reached", "enables", "now reached"),
    ("above:3", Changed("x"), 5, "enables", "now 5"),
    ("below:3", Changed("x"), 5, "review", "not met"),
    ("above:3", Changed("x"), "many", "review", "no value to compare"),
    ("after:2026-01-01", Changed("x"), None, "enables", "past"),
    ("after:2027-01-01", Changed("x"), None, "review", "not yet"),
    ("judgement", Changed("x"), None, "review", "a judgement"),
    ("soon", Changed("x"), None, "review", "revisit when x soon"),   # a later engine's when: never evaluated
    ("done", Changed("x", "removed"), None, "review", "a node gone"),
    ("changed", Changed("x", "at-stake", source="weakens"), None, "review", "itself at stake"),
])
def test_when_a_revisit_trigger_is_met(when, ch, state, effect, said):
    got, why = revisit_effect({"when": when}, ch, state, "2026-06-01")
    assert got == effect and said in why


# --- brain decision impact NODE | SETTING | ADR ---

def test_a_node_done_enables_its_revisit_and_reaches_what_rests_on_it(lab, capsys):
    doc = impact_of(capsys, "wi-later", "--as", "done")
    assert list(doc) == ["v", "entry", "changed", "at_stake", "counts", "notes"] and doc["v"] == 1
    assert doc["entry"] == {"kind": "node", "id": "wi-later", "type": "WorkItem", "as": "done"}
    assert doc["changed"] == [{"id": "wi-later", "how": "asked", "before": "todo", "after": "done",
                               "source": "node"}]
    rows = by_id(doc)
    assert rows[CUPS]["effect"] == "enables" and rows[CUPS]["then"] == "JSON" and rows[CUPS]["depth"] == 1
    assert rows["ms-tea"]["effect"] == "invalidates" and "holds todo on wi-later, now done" in rows["ms-tea"]["why"]
    # one level further, from the enabled ADR: what rests on it is weakened, what it decided is to review
    assert (rows[MONDAYS]["effect"], rows[MONDAYS]["depth"], rows[MONDAYS]["via"]) == ("weakens", 2, CUPS)
    assert rows["wi-now"]["effect"] == "review" and rows["wi-now"]["edge"] == "decided_by"
    assert doc["counts"] == {"invalidates": 1, "weakens": 1, "enables": 1, "confirms": 0, "review": 2}
    assert set(rows[CUPS]) >= {"id", "type", "status", "title", "effect", "edge", "via", "why", "depth", "store",
                               "critical"}
    assert [r["effect"] for r in doc["at_stake"]] == ["invalidates", "weakens", "enables", "review", "review"]
    assert by_id(impact_of(capsys, "wi-later", "--as", "done", "--depth", "1")).keys() == {CUPS, "ms-tea"}


def test_a_setting_by_its_key_with_a_value_compared(lab, capsys):
    doc = impact_of(capsys, "guards.refuse_token_read", "--as", "false")
    assert doc["entry"]["kind"] == "setting" and doc["entry"]["id"] == SETTING and doc["entry"]["as"] is False
    rows = by_id(doc)
    assert rows[CUPS]["effect"] == "invalidates" and "holds true" in rows[CUPS]["why"]
    assert impact_of(capsys, "config:guards.refuse_token_read", "--as", "true")["at_stake"][0]["effect"] == "confirms"
    asked = by_id(impact_of(capsys, SETTING))
    assert asked[CUPS]["effect"] == "weakens" and "check it still holds" in asked[CUPS]["why"]
    capsys.readouterr()
    assert brain("decision", "impact", "guards.nothing") == 1
    assert "guards.nothing: no such node" in capsys.readouterr().err


def test_an_adr_entry_gives_its_recorded_affects(lab, capsys):
    root, store = lab
    assert brain("decision", "premise", "add", MONDAYS, "--affects", "wi-now", "--effect", "enables", "--via",
                 "the kettle") == 0
    assert brain("decision", "premise", "add", MONDAYS, "--affects", "ms-tea", "--effect", "weakens") == 0
    with (store / premises.FILE).open("a", encoding="utf-8") as f:   # a later engine's effect: kept, reviewed
        f.write(f"- {{from: {MONDAYS}, to: wi-later, type: affects, props: {{effect: delights}}}}\n")
    doc = impact_of(capsys, MONDAYS)
    assert doc["entry"]["kind"] == "adr"
    rows = by_id(doc)
    assert rows["wi-now"]["effect"] == "enables" and "via the kettle" in rows["wi-now"]["why"]
    assert rows["ms-tea"]["effect"] == "weakens"
    assert rows["wi-later"]["effect"] == "review" and rows["wi-later"]["recorded"] == "delights"


def test_the_text_view_groups_by_effect(lab, capsys):
    capsys.readouterr()
    assert brain("decision", "impact", "wi-later", "--as", "done") == 0
    out = capsys.readouterr().out
    assert out.startswith('== decision impact of wi-later becoming "done"')
    assert out.index("invalidates (1):") < out.index("weakens (1):") < out.index("enables (1):") \
        < out.index("review (2):")
    assert brain("decision", "impact", "ms-tea") == 0
    assert "no decision at stake" in capsys.readouterr().out
    assert brain("decision", "impact") == 1 and "or --diff" in capsys.readouterr().err
    assert brain("decision", "impact", "wi-now", "--diff") == 1 and "not both" in capsys.readouterr().err


def test_a_store_without_premises_reads_none_and_says_the_way(lab, capsys):
    root, store = lab
    schema = store / "schema.yaml"
    schema.write_text(schema.read_text(encoding="utf-8").replace("rests_on", "rests_upon"), encoding="utf-8")
    (store / premises.FILE).unlink()
    doc = impact_of(capsys, "wi-later", "--as", "done")
    assert "no decisions layer v2" in doc["notes"][0] and "layers upgrade decisions" in doc["notes"][0]


def test_a_reached_item_carries_its_criticality_from_the_saved_forecast(lab, capsys, monkeypatch):
    from brain import forecast
    monkeypatch.setattr(forecast, "load_latest", lambda p: {"items": [{"id": "wi-now", "critical": {"ms-a": 0.4,
                                                                                                    "ms-b": 0.8}}]})
    assert by_id(impact_of(capsys, "wi-later", "--as", "done"))["wi-now"]["critical"] == 0.8
    monkeypatch.setattr(forecast, "load_latest", lambda p: {})
    doc = impact_of(capsys, "wi-later", "--as", "done")
    assert by_id(doc)["wi-now"]["critical"] is None
    assert any("no saved forecast of lab" in n for n in doc["notes"])


def test_another_store_whose_edges_name_a_node_reached_is_walked(lab, capsys, tmp_path):
    root, _ = lab
    other = tmp_path / "pot"
    store = _store(other)
    for f in ("nodes/_generated_decisions.yaml", "nodes/_generated_settings.yaml", "edges/_generated_settings.yaml",
              "edges/decisions.yaml", "edges/work.yaml"):
        (store / f).unlink()
    (store / "nodes" / "work.yaml").write_text("- {id: wi-pot, type: WorkItem, status: todo, title: Pot}\n",
                                               encoding="utf-8")
    (store / "edges" / "decisions.yaml").write_text(f"- {{from: wi-pot, to: {CUPS}, type: rests_on}}\n",
                                                    encoding="utf-8")
    reg = tmp_path / "projects.yaml"
    reg.write_text(reg.read_text(encoding="utf-8") + f"pot: {{root: {other.as_posix()}}}\n", encoding="utf-8")
    rows = {(r["store"], r["id"]): r for r in impact_of(capsys, "wi-later", "--as", "done")["at_stake"]}
    assert rows[("pot:notes/graph", "wi-pot")]["effect"] == "weakens"


# --- brain decision ask --touches, brain decision impact DDR ---

ASK = ["decision", "ask", "--title", "Kettle", "--question", "Which kettle?", "--option", "Steel: lasts",
       "--option", "Glass: shows", "--why", "it lasts", "--at", "2026-01-05T10:00:00Z"]


def test_each_option_says_what_it_touches(lab, capsys):
    root, store = lab
    assert brain(*ASK, "--touches", "1=wi-later", "--touches", f"Glass={SETTING},wi-now") == 0
    out = capsys.readouterr().out
    assert "option 'Steel' touches wi-later: " in out and f"option 'Glass' touches {SETTING}, wi-now: " in out
    ddr = yaml.safe_load((root / records.RECORDS_DIR / "ddr" / "ddr-2026-01-05-lab-kettle.yaml").read_text(
        encoding="utf-8"))
    assert [o.get("touches") for o in ddr["options"]] == [["wi-later"], [SETTING, "wi-now"]]
    assert records.validate("ddr", ddr) == ddr
    doc = impact_of(capsys, "ddr-2026-01-05-lab-kettle")
    assert doc["entry"] == {"kind": "ddr", "id": "ddr-2026-01-05-lab-kettle"} and doc["at_stake"] == []
    steel, glass = doc["options"]
    assert steel["label"] == "Steel" and steel["touches"] == ["wi-later"]
    assert by_id(steel)[CUPS]["effect"] == "enables" or by_id(steel)[CUPS]["effect"] == "review"
    assert by_id(glass)[CUPS]["effect"] == "weakens"   # it rests on the setting the option touches


@pytest.mark.parametrize("touches, said", [
    ("3=wi-now", "N=ID[,ID...]"), ("1=", "N=ID[,ID...]"), ("Copper=wi-now", "N=ID[,ID...]"),
    ("1=wi-gone", "unknown node(s): wi-gone"),
])
def test_a_wrong_touches_asks_nothing(lab, capsys, touches, said):
    root, _ = lab
    assert brain(*ASK, "--touches", touches) == 1
    assert said in capsys.readouterr().err
    assert not (root / records.RECORDS_DIR / "ddr").exists()


def test_a_ddr_whose_options_say_nothing(lab, capsys):
    assert brain(*ASK) == 0
    doc = impact_of(capsys, "ddr-2026-01-05-lab-kettle")
    assert [o["touches"] for o in doc["options"]] == [[], []]
    assert "no option says what it touches" in doc["notes"][-1]


# --- brain adr new: affects ---

def test_adr_new_records_what_it_affects(lab, capsys):
    root, store = lab
    log = root / "notes" / "decisions.md"
    base = ["adr", "new", "Mondays no more", "--context", "c", "--decision", "d", "--why", "w", "--revisit", "r",
            "--date", "2026-01-06"]
    before = log.read_text(encoding="utf-8")
    assert brain(*base, "--affects", "wi-later") == 1 and log.read_text(encoding="utf-8") == before
    assert brain(*base, "--affects", "wi-later=delights") == 1 and log.read_text(encoding="utf-8") == before
    assert "--effect 'delights'" in capsys.readouterr().err
    assert brain("decision", "premise", "add", "wi-now", "--rests-on", MONDAYS) == 0
    assert brain(*base, "--reverses", MONDAYS, "--trigger", "t", "--migration", "m", "--decides", "wi-later",
                 "--affects", "ms-tea=enables:the new day") == 0
    out = capsys.readouterr().out
    new = "adr-2026-01-06-mondays-no-more"
    assert f"adr: {new} appended" in out
    got = {(e["to"], e["props"]["effect"]) for e in premises.edges(store) if e["type"] == "affects"
           and e["from"] == new}
    # given: ms-tea; computed: what rests on the ADR it supersedes is invalidated; wi-later's revisit is CUPS's, and
    # what rests on wi-later (ms-tea, holds todo) is given already
    assert got == {("ms-tea", "enables"), ("wi-now", "invalidates")}
    assert "affects (2):" in out
    assert "to review (1;" in out and CUPS in out   # CUPS is revisited when wi-later is done: not yet


def test_adr_new_no_affects(lab, capsys):
    root, store = lab
    assert brain("decision", "premise", "add", "wi-now", "--rests-on", MONDAYS) == 0
    assert brain("adr", "new", "--reverses", MONDAYS, "--trigger", "t", "--decision", "d", "--why", "w",
                 "--migration", "m", "--date", "2026-01-06", "--no-affects") == 0
    assert not [e for e in premises.edges(store) if e["type"] == "affects"]


# --- the diff's entry adapters ---

@pytest.fixture
def repo(lab, make_repo, tmp_path, monkeypatch):
    """The lab as a git repo on a branch from main."""
    root, store = lab
    from conftest import run_git
    run_git(root, "init", "-q", "-b", "main")
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", "lab")
    run_git(root, "switch", "-q", "-c", "work")
    return root, store, run_git


def test_the_diff_adapters_read_the_store_the_log_and_the_records(repo, capsys):
    root, store, run_git = repo
    work = store / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8").replace("Later}", "Later, x: 1}").replace(
        "status: todo, title: Later", "status: done, title: Later").replace(
        "- {id: ms-tea, type: Milestone, status: pending, title: First cup}\n", ""), encoding="utf-8")
    log = root / "notes" / "decisions.md"
    log.write_text(log.read_text(encoding="utf-8") + "\n## 2026-01-07 — Tea at five\n\n**Decision.** Five.\n",
                   encoding="utf-8")
    ddr = root / records.RECORDS_DIR / "ddr" / "ddr-2026-01-05-kettle.yaml"
    ddr.parent.mkdir(parents=True)
    ddr.write_text("v: 1\nid: ddr-2026-01-05-kettle\nstatus: answered\n", encoding="utf-8")
    (root / "uv.lock").write_text("x\n", encoding="utf-8")
    capsys.readouterr()
    assert brain("decision", "impact", "--diff", "--json") == 0, capsys.readouterr().err
    doc = json.loads(capsys.readouterr().out)
    assert doc["entry"]["kind"] == "diff" and doc["entry"]["files"] == 4
    changed = {c["id"]: c for c in doc["changed"]}
    assert changed["wi-later"] == {"id": "wi-later", "how": "changed", "before": "todo", "after": "done",
                                   "source": "graph"}
    assert changed["ms-tea"]["how"] == "removed"
    assert changed["adr-2026-01-07-tea-at-five"] == {"id": "adr-2026-01-07-tea-at-five", "how": "added",
                                                     "before": None, "after": "active", "source": "decisions"}
    assert changed["ddr-2026-01-05-kettle"]["after"] == "answered"
    rows = by_id(doc)
    assert rows[CUPS]["effect"] == "enables" and rows[MONDAYS]["effect"] == "weakens"
    # brain impact --diff carries the same, in its checklist and its JSON
    assert brain("impact", "--diff", "--json") == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["at_stake"] == doc["at_stake"] and rep["changed_nodes"] == doc["changed"]
    assert brain("impact", "--diff") == 0
    out = capsys.readouterr().out
    assert "[ ] decisions at stake (4: 1 weakens, 1 enables, 2 review): re-read each" in out
    assert "      wi-now [WorkItem todo] Now  (decided by " in out   # the Setting and the item CUPS decided
    assert brain("impact", "--diff", "--markdown") == 0
    assert "- [ ] decisions at stake (4" in capsys.readouterr().out


def test_a_setting_changed_by_the_diff(repo, capsys):
    root, store, run_git = repo
    (root / "config.json").write_text('{"v": 1, "guards": {"refuse_token_read": true}}\n', encoding="utf-8")
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", "config")
    run_git(root, "switch", "-q", "main")
    run_git(root, "merge", "-q", "--ff-only", "work")
    run_git(root, "switch", "-q", "work")
    (root / "config.json").write_text('{"v": 1, "guards": {"refuse_token_read": false}}\n', encoding="utf-8")
    doc = impact_of(capsys, "--diff")
    assert {c["id"]: c["after"] for c in doc["changed"]}.get(SETTING) is False, doc
    assert by_id(doc)[CUPS]["effect"] == "invalidates"


def test_the_decisions_part_never_fails_the_impact(repo, capsys, monkeypatch):
    root, store, run_git = repo
    work = store / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8").replace("status: todo, title: Later", "status: done, title: Later"),
                    encoding="utf-8")

    def boom(*a, **k):
        raise RuntimeError("a store that does not parse")
    monkeypatch.setattr(decisionimpact, "walk", boom)
    rep = impact_of_report(capsys)
    assert rep["at_stake"] == [] and any("decisions at stake not read: RuntimeError" in s for s in rep["stores"])
    from types import SimpleNamespace

    from brain import impact
    quiet = impact.run(SimpleNamespace(repo_dir=str(root), diff="", depth=None, project=None, stakes=False), None)
    assert quiet.changed_nodes == [] and not any("decisions at stake" in s for s in quiet.stores)


def impact_of_report(capsys) -> dict:
    capsys.readouterr()
    assert brain("impact", "--diff", "--json") == 0
    return json.loads(capsys.readouterr().out)


def test_as_is_refused_on_a_ddr_and_a_failed_walk_keeps_the_ask(lab, capsys, monkeypatch):
    assert brain(*ASK, "--touches", "1=wi-later") == 0
    capsys.readouterr()
    assert brain("decision", "impact", "ddr-2026-01-05-kettle", "--as", "done") == 1
    assert "--as is for a node or a setting" in capsys.readouterr().err

    def boom(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(decisionimpact, "stake", boom)
    assert brain(*ASK, "--slug", "kettle-two", "--touches", "1=wi-later") == 0
    assert "warning: touches not walked: RuntimeError: down" in capsys.readouterr().out


def test_adr_new_decides_an_adr_without_taking_its_affects(lab, capsys):
    root, store = lab
    assert brain("decision", "premise", "add", MONDAYS, "--affects", "wi-now", "--effect", "enables") == 0
    assert brain("adr", "new", "Tuesdays", "--context", "c", "--decision", "d", "--why", "w", "--revisit", "r",
                 "--date", "2026-01-06", "--decides", MONDAYS) == 0
    assert not [e for e in premises.edges(store) if e["type"] == "affects" and e["from"].endswith("tuesdays")]


def test_the_entry_adapters_of_records_and_locks(tmp_path):
    g = __import__("networkx").DiGraph()
    g.add_node("pkg-yaml", type="Package", status="active", anchor="uv.lock#pyyaml")
    assert decisionimpact.LOCKS.search("sub/uv.lock") and decisionimpact.LOCKS.search("requirements-dev.txt")
    assert not decisionimpact.LOCKS.search("docs/lock.md")
    assert decisionimpact._yaml_nodes("- {id: a, status: done}\n- 3\n") == {"a": {"id": "a", "status": "done"}}
    assert decisionimpact._yaml_nodes("id: b\nstatus: x\n") == {"b": {"id": "b", "status": "x"}}
    assert decisionimpact._yaml_nodes("{: bad") == {} and decisionimpact._yaml_nodes(None) == {}
