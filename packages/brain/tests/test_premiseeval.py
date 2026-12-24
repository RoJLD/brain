"""The premises' evaluator (wi-brain-premise-evaluator; spec decision premises, PREM-2; TG-2): check v1 read at zero
token (node, config through its Setting node, measure, date, visibility), a checkable Assumption's status changes
dated, a met trigger filed once as a revisit DDR and never a change, the judgement reviews and the watch's matches
listed, the alerts pass and the digest. Fictitious names."""

import json
from pathlib import Path

import pytest

from brain import alerts, cli, decisions, digest, graph, premiseeval, premises, projects, records
from brain.commands import _stores
from conftest import git_init, run_git

DEFAULT = Path(cli.__file__).parent / "templates" / "schemas" / "default.yaml"
CUPS = "adr-2026-01-02-a-format-for-the-cups"
OLD = "adr-2026-01-01-an-older-format"
STRICT = "cfg:lab:config:views.strict"
DEPTH = "cfg:lab:config:queue.depth"
LOG = ("# Decisions\n\n## 2026-01-01 — An older format\n\n**Decision.** x.\n\n"
       "## 2026-01-02 — A format for the cups\n\n**Decision.** The cup file is YAML.\n")


@pytest.fixture
def lab(tmp_path, monkeypatch):
    """A brain-made store (decisions v2, settings v1) with two Setting nodes, a done item and records/ddr."""
    root = tmp_path / "lab"
    store = root / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (root / "records" / "ddr").mkdir(parents=True)
    (store / "schema.yaml").write_text(DEFAULT.read_text(encoding="utf-8").replace("{owner_line}", ""),
                                       encoding="utf-8")
    (store / "edges.yaml").write_text("", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(
        "- {id: wi-now, type: WorkItem, status: todo, title: Now}\n"
        "- {id: wi-later, type: WorkItem, status: done, title: Later}\n"
        "- {id: ms-tea, type: Milestone, status: reached, title: First cup}\n", encoding="utf-8")
    (store / "nodes" / "_generated_decisions.yaml").write_text(
        f"- {{id: {CUPS}, type: ADR, status: active, title: A format for the cups, "
        f"anchor: 'notes/decisions.md#{CUPS[4:]}'}}\n"
        f"- {{id: {OLD}, type: ADR, status: superseded, title: An older format, "
        f"anchor: 'notes/decisions.md#{OLD[4:]}'}}\n", encoding="utf-8")
    (store / "nodes" / "_generated_settings.yaml").write_text(
        f"- {{id: '{STRICT}', type: Setting, status: active, title: config.json views.strict, "
        "props: {key: views.strict, file: config.json, source: config.json, value: true}}\n"
        f"- {{id: '{DEPTH}', type: Setting, status: active, title: config.json queue.depth, "
        "props: {key: queue.depth, file: config.json, source: config.json, value: 12}}\n", encoding="utf-8")
    (root / "notes" / "decisions.md").write_text(LOG, encoding="utf-8")
    (root / "config.json").write_text(json.dumps({"v": 1}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    (tmp_path / "projects.yaml").write_text(f"lab: {{root: {root.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.chdir(root)
    return root, store


def ctx(lab, today="2026-06-01", **kw):
    root, store = lab
    return premiseeval.context(store, root, "lab", today, **kw)


def assume(store, slug, check, cls="checkable", status="unknown", **props):
    node, _ = premises.assume(store, "lab", f"the {slug} holds", slug=slug, cls=cls, check=check, status=status,
                              **props)
    return node["id"]


def brain(*argv) -> int:
    return cli.main(list(argv))


# --- the checks ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("check, state", [
    ("v1:node wi-now in todo,doing", "holds"),
    ("v1:node wi-later in todo,doing", "broken"),
    ("v1:node wi-gone in todo", "unknown"),
    ("v1:config views.strict == true", "holds"),
    ("v1:config views.strict != true", "broken"),
    ("v1:config queue.depth < 20", "holds"),
    ("v1:config queue.depth >= 20", "broken"),
    ("v1:config views.strict < 3", "unknown"),         # an order between a bool and a number cannot be told
    ("v1:date < 2027-01-01", "holds"),
    ("v1:date >= 2027-01-01", "broken"),
    ("v1:date == 2026-06-01", "holds"),
    ("v2:anything a later engine writes", "unknown"),  # never broken
    ("node wi-now in todo", "unknown"),                # no version
    ("v1:colour red", "unknown"),                      # not a v1 subject
])
def test_each_v1_check_reads_holds_broken_or_unknown(lab, check, state):
    assert premiseeval.evaluate(check, ctx(lab)).state == state


def test_config_reads_its_setting_node_first_then_the_file(lab):
    root, store = lab
    r = premiseeval.evaluate("v1:config views.strict == true", ctx(lab))
    assert STRICT in r.evidence and r.value is True
    (store / "nodes" / "_generated_settings.yaml").write_text("", encoding="utf-8")   # a store without Settings
    (root / "config.json").write_text(json.dumps({"v": 1, "views": {"strict": False}}), encoding="utf-8")
    r = premiseeval.evaluate("v1:config views.strict == true", ctx(lab))
    assert (r.state, r.value) == ("broken", False) and "no Setting node" in r.evidence
    assert premiseeval.evaluate("v1:config no.such.key == 1", ctx(lab)).state == "unknown"


def test_a_measure_reads_a_probe_the_ledger_or_a_node(lab, monkeypatch):
    from brain import depprobes, usage
    monkeypatch.setattr(depprobes, "last", lambda: {"probes": [
        {"name": "backup", "state": "OK", "age_s": 3600.0, "at": "2026-06-01T08:00:00Z"},
        {"name": "login", "state": "FAIL", "why": "missing"}]})
    monkeypatch.setattr(usage, "load", lambda: {
        "a.jsonl": {"days": {"2026-05-30": {"cost": 4.0}, "2026-04-01": {"cost": 100.0}}},
        "b.jsonl": {"days": {"2026-06-01": {"cost": 2.5}}}})
    c = ctx(lab)
    assert premiseeval.evaluate("v1:measure probe:backup < 7200", c).state == "holds"
    assert premiseeval.evaluate("v1:measure probe:backup > 7200", c).state == "broken"
    assert premiseeval.evaluate("v1:measure probe:login < 10", c).state == "unknown"      # no age: unknown
    assert premiseeval.evaluate("v1:measure probe:never < 10", c).state == "unknown"
    assert premiseeval.measure("ledger:cost.7d", c)[0] == 6.5                             # the April day is out
    assert premiseeval.evaluate("v1:measure ledger:cost.7d < 5", c).state == "broken"
    assert premiseeval.measure("ledger:sessions.7d", c)[0] == 2.0
    root, store = lab
    graph.set_item(store, "wi-now", ["props.value=3"])
    assert premiseeval.evaluate("v1:measure node:wi-now/value < 5", ctx(lab)).state == "holds"
    said = premiseeval.evaluate("v1:measure bench:x < 5", c)
    assert said.state == "unknown" and "not a source this engine reads" in said.evidence


def test_visibility_goes_through_gh_and_reads_unknown_when_it_cannot(lab):
    import subprocess
    calls = []

    def runner(argv, timeout):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "PRIVATE\n", "")
    c = ctx(lab, runner=runner)
    assert premiseeval.evaluate("v1:visibility acme/cups == private", c).state == "holds"
    assert premiseeval.evaluate("v1:visibility acme/cups == public", c).state == "broken"
    assert calls == [["gh", "repo", "view", "acme/cups", "--json", "visibility", "-q", ".visibility"]]   # read once
    assert premiseeval.evaluate("v1:visibility acme/cups == private", ctx(lab, offline=True)).state == "unknown"

    def down(argv, timeout):
        raise subprocess.TimeoutExpired(argv, timeout)

    def garbage(argv, timeout):
        return subprocess.CompletedProcess(argv, 0, "<html>", "")

    def refused(argv, timeout):
        return subprocess.CompletedProcess(argv, 1, "", "HTTP 404: Not Found")
    for fake in (down, garbage, refused):
        assert premiseeval.evaluate("v1:visibility acme/cups == private", ctx(lab, runner=fake)).state == "unknown"


@pytest.mark.parametrize("left, op, right, said", [
    (3, "==", 3.0, True), ("3", "==", 3, True), (True, "==", True, True), (True, "==", 1, False),
    ("a b", "==", "a b", True), (None, "!=", 0, True), ("x", "<", 3, None), (2, "<=", 2, True)])
def test_compare(left, op, right, said):
    assert premiseeval.compare(left, op, right) is said


def test_a_check_value_reads_as_json_or_a_bare_word():
    assert premiseeval.parse_value("true") is True and premiseeval.parse_value("12") == 12
    assert premiseeval.parse_value('"a b"') == "a b" and premiseeval.parse_value("'x'") == "x"
    assert premiseeval.parse_value("main") == "main"


# --- the statuses ----------------------------------------------------------------------------------------------

def test_a_status_change_is_written_dated_and_only_once(lab):
    root, store = lab
    nid = assume(store, "later-open", "v1:node wi-later in todo,doing")
    doc = premiseeval.report(store, root, "lab", "2026-06-01")
    a = doc["assumptions"][0]
    assert (a["id"], a["was"], a["state"], a["status"], a["changed"]) == (nid, "unknown", "broken", "broken", True)
    wrote = premiseeval.write(store, root, "lab", doc)
    assert wrote["changed"] == [nid]
    node = graph.node_index(store)[nid][1]
    assert node["status"] == "broken" and node["props"]["evaluated"] == "2026-06-01"
    assert node["props"]["history"] == ["2026-06-01 unknown -> broken: wi-later is done (holds in todo, doing)"]
    text = (store / premises.NODES_FILE).read_text(encoding="utf-8")
    again = premiseeval.report(store, root, "lab", "2026-06-02")
    assert not again["assumptions"][0]["changed"]
    assert premiseeval.write(store, root, "lab", again) == {"changed": [], "filed": []}
    assert (store / premises.NODES_FILE).read_text(encoding="utf-8") == text   # a daily pass leaves the file alone
    assert brain("check") == 0


def test_an_unknown_check_keeps_the_status_written(lab):
    root, store = lab
    assume(store, "repo-private", "v1:visibility acme/cups == private", status="holds")
    doc = premiseeval.report(store, root, "lab", "2026-06-01", offline=True)
    a = doc["assumptions"][0]
    assert (a["state"], a["status"], a["changed"]) == ("unknown", "holds", False)


def test_the_history_keeps_the_last_lines(lab):
    root, store = lab
    nid = assume(store, "flip", "v1:node wi-now in todo")
    for i in range(premiseeval.HISTORY_MAX + 3):
        graph.set_item(store, "wi-now", [f"status={'todo' if i % 2 else 'done'}"])
        premiseeval.write(store, root, "lab", premiseeval.report(store, root, "lab", f"2026-06-{i + 1:02d}"))
    hist = graph.node_index(store)[nid][1]["props"]["history"]
    assert len(hist) == premiseeval.HISTORY_MAX and hist[-1].startswith("2026-06-23")


# --- the triggers ----------------------------------------------------------------------------------------------

def test_a_revisit_ddr_title_stays_within_the_schema(lab):
    """wi-brain-premise-revisit-title: a long source and target made a title over the DDR schema's 100 characters
    (the DDR failed records.validate and brain views --pr); the title is cut there, the full trigger kept."""
    root, _store = lab
    schema = json.loads((Path(records.__file__).parent / "schemas" / "ddr.schema.json").read_text(encoding="utf-8"))
    assert premiseeval.TITLE_MAX == schema["properties"]["title"]["maxLength"]
    target = "wi-" + "a-long-target-item-name-" * 4
    t = {"type": premises.REVISIT, "from": CUPS, "to": target, "when": "done", "then": "", "holds": "",
         "key": "k1", "evidence": f"{target} is done"}
    _, ddr = decisions.find(root, premiseeval.file(root, t, "lab", "2026-06-01"), exact=True)
    assert len(ddr["title"]) == premiseeval.TITLE_MAX and ddr["title"].endswith("…")
    assert target in ddr["question"]
    records.validate("ddr", ddr)


def test_a_met_trigger_is_filed_once_as_a_revisit_ddr(lab):
    root, store = lab
    premises.add(store, CUPS, premises.REVISIT, "wi-later", {"when": "done", "then": "TOML"})
    premises.add(store, CUPS, premises.REVISIT, "wi-now", {"when": "done"})
    doc = premiseeval.report(store, root, "lab", "2026-06-01")
    states = {t["to"]: t["state"] for t in doc["triggers"]}
    assert states == {"wi-later": "met", "wi-now": "not met"}
    wrote = premiseeval.write(store, root, "lab", doc)
    assert len(wrote["filed"]) == 1
    _, ddr = decisions.find(root, wrote["filed"][0], exact=True)
    key = premiseeval.key({"type": "revisit_when", "from": CUPS, "to": "wi-later", "props": {"when": "done"}})
    assert ddr["id"].startswith(f"ddr-2026-06-01-revisit-{key}-") and ddr["status"] == "pending"
    assert [o["label"] for o in ddr["options"]] == ["Review it", "Reconsider: TOML", "Keep it as it is"]
    assert ddr["recommendation"]["option"] == "Review it" and ddr["links"]["adrs"] == [CUPS]
    assert ddr["links"]["project"] == "lab" and "wi-later is done" in ddr["question"]
    records.validate("ddr", ddr)
    later = premiseeval.report(store, root, "lab", "2026-06-09")
    assert [t["filed"] for t in later["triggers"] if t["to"] == "wi-later"] == [ddr["id"]]
    assert premiseeval.write(store, root, "lab", later)["filed"] == []          # never twice
    decisions.answer(root, ddr["id"], ["Keep it as it is"], at="2026-06-10T00:00:00Z")
    decisions.ack(root, ddr["id"], ["looked at: it stands"], at="2026-06-10T00:00:00Z")
    assert decisions.find(root, ddr["id"], exact=True)[1]["status"] == "archived"
    assert premiseeval.write(store, root, "lab", premiseeval.report(store, root, "lab", "2026-06-11"))["filed"] == []


def test_a_trigger_the_default_branch_filed_is_not_filed_again(lab):
    root, store = lab
    git_init(root)
    premises.add(store, CUPS, premises.REVISIT, "wi-later", {"when": "done", "then": "A::B"})
    filed = premiseeval.write(store, root, "lab", premiseeval.report(store, root, "lab", "2026-06-01"))["filed"]
    _, ddr = decisions.find(root, filed[0], exact=True)
    assert [o["label"] for o in ddr["options"]][1] == "Reconsider: A:B"   # a '::' in then never splits the option
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", "filed on another branch, merged")
    run_git(root, "update-ref", "refs/remotes/origin/HEAD", "HEAD")
    (root / "records" / "ddr" / f"{filed[0]}.yaml").unlink()   # a branch cut before that merge: not in its tree
    later = premiseeval.report(store, root, "lab", "2026-06-09")
    assert [t["filed"] for t in later["triggers"]] == filed and premiseeval.to_file(later) == []


def test_eval_refuses_a_malformed_day_and_its_write_keeps_the_views_fresh(lab, capsys):
    root, store = lab
    assert brain("decision", "premise", "eval", "--today", "2026-6-1") == 1
    assert "YYYY-MM-DD" in capsys.readouterr().err
    premises.add(store, CUPS, premises.REVISIT, "wi-later", {"when": "done"})
    assert brain("decision", "premise", "eval", "--write", "--json", "--today", "2026-06-01") == 0
    json.loads(capsys.readouterr().out)   # one JSON document, no view line in it
    filed = next((root / "records" / "ddr").glob("*-revisit-*.yaml")).stem
    assert filed in (store / "nodes" / "_generated_records.yaml").read_text(encoding="utf-8")
    assert filed in (root / decisions.VIEW).read_text(encoding="utf-8")


def test_a_broken_assumption_reopens_what_rests_on_it(lab):
    root, store = lab
    nid = assume(store, "now-open", "v1:node wi-now in todo")
    premises.add(store, CUPS, premises.REST, nid, {"kind": "item"})
    premises.add(store, OLD, premises.REST, nid, {})   # superseded: never reopened
    doc = premiseeval.report(store, root, "lab", "2026-06-01")
    assert [(t["from"], t["state"]) for t in doc["triggers"]] == [(CUPS, "not met")]
    graph.set_item(store, "wi-now", ["status=done"])
    doc = premiseeval.report(store, root, "lab", "2026-06-02")
    assert [(t["from"], t["state"], t["evidence"]) for t in doc["triggers"]] == [(CUPS, "met", f"{nid} is broken")]
    assert premiseeval.write(store, root, "lab", doc)["filed"]


def test_a_setting_rested_on_with_holds(lab):
    root, store = lab
    premises.add(store, CUPS, premises.REST, STRICT, {"kind": "config", "holds": "false"})
    premises.add(store, "wi-now", premises.REST, DEPTH, {"holds": "12"})
    premises.add(store, "ms-tea", premises.REST, STRICT, {"holds": "false"})   # reached: not read
    doc = premiseeval.report(store, root, "lab", "2026-06-01")
    assert {t["from"]: t["state"] for t in doc["triggers"]} == {CUPS: "met", "wi-now": "not met"}


@pytest.mark.parametrize("to, when, state", [
    ("wi-now", "after:2026-05-01", "met"), ("wi-now", "after:2026-12-01", "not met"),
    ("ms-tea", "wave-closed", "met"), ("wi-now", "wave-closed", "not met"),
    (DEPTH, "above:10", "met"), (DEPTH, "below:10", "not met"), ("wi-now", "above:10", "unknown"),
    ("wi-now", "judgement", "judgement"), ("wi-later", "published", "not met"),
    (STRICT, "changed", "unknown"),   # outside git: no history to read
])
def test_each_when_of_v1(lab, to, when, state):
    root, store = lab
    premises.add(store, CUPS, premises.REVISIT, to, {"when": when})
    doc = premiseeval.report(store, root, "lab", "2026-06-01")
    assert [t["state"] for t in doc["triggers"]] == [state]
    if state != "met":
        assert premiseeval.to_file(doc) == []


def test_a_when_of_a_later_engine_is_kept_and_never_filed(lab):
    root, store = lab
    (store / premises.FILE).write_text(f"- {{from: {CUPS}, to: wi-later, type: revisit_when, "
                                       "props: {when: 'forked'}}\n", encoding="utf-8")
    doc = premiseeval.report(store, root, "lab", "2026-06-01")
    assert [t["state"] for t in doc["triggers"]] == ["unknown"] and premiseeval.to_file(doc) == []


def test_changed_reads_config_json_along_git(tmp_path, monkeypatch, lab):
    root, store = lab
    git_init(root)
    (root / "config.json").write_text(json.dumps({"v": 1, "views": {"strict": False}}), encoding="utf-8")
    run_git(root, "add", "-A")
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2025-12-20T10:00:00+00:00")
    run_git(root, "commit", "-q", "-m", "before")
    (root / "config.json").write_text(json.dumps({"v": 1, "views": {"strict": True}}), encoding="utf-8")
    run_git(root, "add", "-A")
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-03-01T10:00:00+00:00")
    run_git(root, "commit", "-q", "-m", "after")
    premises.add(store, CUPS, premises.REVISIT, STRICT, {"when": "changed"})
    doc = premiseeval.report(store, root, "lab", "2026-06-01")
    t = doc["triggers"][0]
    assert t["state"] == "met" and "2026-03-01" in t["evidence"]


# --- a node of another store (wi-brain-premise-cross-store-unknown) ----------------------------------------------

BOIL = "cfg:tea:config:kettle.degrees"


@pytest.fixture
def tea(lab, tmp_path):
    """A second project of the registry, its own store: an open item, a done one, a Setting, a config.json."""
    root, store = tmp_path / "tea", tmp_path / "tea" / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text((lab[1] / "schema.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    (store / "edges.yaml").write_text("", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(
        "- {id: wi-tea-open, type: WorkItem, status: todo, title: Open, props: {value: 5}}\n"
        "- {id: wi-tea-done, type: WorkItem, status: done, title: Done}\n", encoding="utf-8")
    (store / "nodes" / "_generated_settings.yaml").write_text(
        f"- {{id: '{BOIL}', type: Setting, status: active, title: config.json kettle.degrees, "
        "props: {key: kettle.degrees, file: config.json, source: config.json, value: 90}}\n", encoding="utf-8")
    (root / "config.json").write_text(json.dumps({"v": 1, "kettle": {"degrees": 90}}), encoding="utf-8")
    (tmp_path / "projects.yaml").write_text(f"lab: {{root: {lab[0].as_posix()}}}\ntea: {{root: {root.as_posix()}}}\n",
                                            encoding="utf-8")
    return root, store


def _states(lab, today="2026-06-01"):
    root, store = lab
    return {t["to"]: (t["state"], t["evidence"]) for t in premiseeval.report(store, root, "lab", today)["triggers"]}


@pytest.mark.parametrize("to, props, state", [
    ("wi-tea-done", {"when": "done"}, "met"), ("wi-tea-open", {"when": "done"}, "not met"),
    ("wi-tea-open", {"when": "above:4"}, "met"), (BOIL, {"when": "below:80"}, "not met")])
def test_a_revisit_trigger_on_another_stores_node_is_read_there(lab, tea, to, props, state):
    root, store = lab
    assert brain("decision", "premise", "add", CUPS, "--revisit-when", to, "--when", props["when"]) == 0   # accepted
    assert _states(lab)[to][0] == state
    doc = premiseeval.report(store, root, "lab", "2026-06-01")
    assert len(premiseeval.write(store, root, "lab", doc)["filed"]) == (1 if state == "met" else 0)


def test_what_rests_on_another_stores_setting_or_assumption_is_listed(lab, tea):
    root, store = lab
    premises.assume(tea[1], "tea", "the kettle is open", slug="kettle", cls="checkable",
                    check="v1:node wi-tea-open in todo", status="unknown")
    premises.assume(tea[1], "tea", "tea is hot", slug="hot", cls="checkable", status="unknown",
                    check="v1:config kettle.degrees > 80")   # its own project's config.json, never lab's
    for to, props in (("asm-tea-kettle", {}), ("asm-tea-hot", {}), (BOIL, {"holds": "100"}), ("wi-tea-open", {})):
        premises.add(store, CUPS, premises.REST, to, props, foreign={to: "tea"})
    got = {k: v[0] for k, v in _states(lab).items()}
    assert got == {"asm-tea-kettle": "not met", "asm-tea-hot": "not met", BOIL: "met"}   # an item: not read, as here
    graph.set_item(tea[1], "wi-tea-open", ["status=done"])
    assert _states(lab)["asm-tea-kettle"] == ("met", "asm-tea-kettle is broken")
    assert graph.node_index(tea[1])["asm-tea-kettle"][1]["status"] == "unknown"   # read, never written there


def test_a_check_names_another_stores_node(lab, tea):
    c = ctx(lab)
    assert premiseeval.evaluate("v1:node wi-tea-open in todo", c).state == "holds"
    assert premiseeval.evaluate("v1:node wi-tea-done in todo", c).state == "broken"
    assert premiseeval.evaluate("v1:measure node:wi-tea-open/value < 3", c).state == "broken"


def test_a_setting_of_another_project_changed_along_its_own_history(lab, tea, monkeypatch):
    root, store = lab
    git_init(tea[0])
    for day, degrees in (("2025-12-20", 90), ("2026-03-01", 95)):
        (tea[0] / "config.json").write_text(json.dumps({"v": 1, "kettle": {"degrees": degrees}}), encoding="utf-8")
        run_git(tea[0], "add", "-A")
        monkeypatch.setenv("GIT_COMMITTER_DATE", f"{day}T10:00:00+00:00")
        run_git(tea[0], "commit", "-q", "-m", day)
    premises.add(store, CUPS, premises.REVISIT, BOIL, {"when": "changed"}, foreign={BOIL: "tea"})
    state, said = _states(lab)[BOIL]
    assert state == "met" and "2026-03-01" in said


def test_a_node_whose_store_is_not_here_stays_unknown_and_says_why(lab, tea, tmp_path):
    """The dangerous error: a premise no one can evaluate here, read as fine."""
    root, store = lab
    nid = assume(store, "tea-open", "v1:node wi-tea-open in todo", status="holds")
    for to, etype, props in (("wi-tea-done", premises.REVISIT, {"when": "done"}), ("asm-tea-x", premises.REST, {}),
                             (BOIL, premises.REST, {"holds": "90"})):
        premises.add(store, CUPS, etype, to, props, foreign={to: "tea"})
    tea[0].rename(tmp_path / "elsewhere")
    got = _states(lab)
    assert {k: v[0] for k, v in got.items()} == {"wi-tea-done": "unknown", "asm-tea-x": "unknown", BOIL: "unknown"}
    assert all("on this machine (not read: tea:notes/graph)" in said for _, said in got.values())
    doc = premiseeval.report(store, root, "lab", "2026-06-01")
    assert [(a["id"], a["state"], a["status"], a["changed"]) for a in doc["assumptions"]] == [
        (nid, "unknown", "holds", False)] and premiseeval.to_file(doc) == []
    rows = premiseeval.alert_rows([store], root, "lab")
    assert len(rows) == 4 and all("not on" in r["unknown"] or "not a node" in r["unknown"] for r in rows)


def test_a_store_that_does_not_load_or_an_id_two_stores_hold_is_unknown(lab, tea, tmp_path):
    c = ctx(lab)
    work = tea[1] / "nodes" / "work.yaml"
    text = work.read_text(encoding="utf-8")
    work.write_text("- {id: wi-tea-open, type: [unclosed\n", encoding="utf-8")
    r = premiseeval.evaluate("v1:node wi-tea-open in todo", c)
    assert r.state == "unknown" and "not read: tea:notes/graph" in r.evidence
    work.write_text(text, encoding="utf-8")
    twin = tmp_path / "cup" / "notes" / "graph"
    (twin / "nodes").mkdir(parents=True)
    (twin / "schema.yaml").write_text((tea[1] / "schema.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    (twin / "nodes" / "work.yaml").write_text(text.replace("status: todo", "status: done"), encoding="utf-8")
    with (tmp_path / "projects.yaml").open("a", encoding="utf-8") as f:
        f.write(f"cup: {{root: {(tmp_path / 'cup').as_posix()}}}\n")
    r = premiseeval.evaluate("v1:node wi-tea-open in todo", ctx(lab))
    assert r.state == "unknown" and "held by 2 other stores" in r.evidence


def test_a_malformed_node_of_another_store_never_stops_the_pass(lab, tea):
    root, store = lab
    work = tea[1] / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8").replace("{value: 5}", "[value, 5]"), encoding="utf-8")
    premises.add(store, CUPS, premises.REVISIT, "wi-tea-open", {"when": "above:4"}, foreign={"wi-tea-open": "tea"})
    premises.add(store, CUPS, premises.REVISIT, "wi-later", {"when": "done"})
    (tea[1] / "nodes" / "assumptions.yaml").write_text(
        "- {id: asm-tea-list, type: Assumption, status: holds, title: L, props: [a, b]}\n"
        "- {id: asm-tea-text, type: Assumption, status: broken, title: T, props: a text}\n", encoding="utf-8")
    for nid in ("asm-tea-list", "asm-tea-text"):
        premises.add(store, CUPS, premises.REST, nid, {}, foreign={nid: "tea"})
    assert {k: v[0] for k, v in _states(lab).items()} == {
        "wi-tea-open": "unknown", "wi-later": "met", "asm-tea-list": "not met", "asm-tea-text": "met"}


@pytest.fixture
def garden(lab, tea, tmp_path):
    """tea in the personal sphere: what it says never enters lab's records."""
    (tmp_path / "projects.yaml").write_text(
        f"lab: {{root: {lab[0].as_posix()}}}\ntea: {{root: {tea[0].as_posix()}, parent: personal}}\n",
        encoding="utf-8")
    work = tea[1] / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8").replace("{value: 5}", "{value: 5, note: a private sentence}"),
                    encoding="utf-8")
    return tea


def test_a_node_of_the_personal_sphere_is_judged_and_never_quoted(lab, garden):
    root, store = lab
    premises.assume(garden[1], "tea", "hot", slug="hot", cls="checkable", check="v1:config kettle.degrees > 95")
    mine = [assume(store, "tea-open", "v1:node wi-tea-open in done"),
            assume(store, "tea-many", "v1:measure node:wi-tea-open/value > 6"),
            assume(store, "tea-note", "v1:measure node:wi-tea-open/note > 6")]
    for to, etype, props in (("wi-tea-done", premises.REVISIT, {"when": "done"}),
                             ("wi-tea-open", premises.REVISIT, {"when": "above:4"}),
                             (BOIL, premises.REST, {"holds": "100"}), ("asm-tea-hot", premises.REST, {})):
        premises.add(store, CUPS, etype, to, props, foreign={to: "tea"})
    assert _states(lab) == {to: ("met", f"{to}: read in its own store")
                            for to in ("wi-tea-done", "wi-tea-open", BOIL, "asm-tea-hot")}
    said = [r.get("message") or r["unknown"] for r in premiseeval.alert_rows([store], root, "lab")]
    doc = premiseeval.report(store, root, "lab", "2026-06-01")
    assert [(a["id"], a["state"]) for a in doc["assumptions"]] == [(mine[1], "broken"), (mine[2], "unknown"),
                                                                    (mine[0], "broken")]
    assert premiseeval.measure("node:wi-tea-open/value", ctx(lab)) == (None, "wi-tea-open: read in its own store")
    assert len(premiseeval.write(store, root, "lab", doc)["filed"]) == 4
    written = [f.read_text(encoding="utf-8") for f in (*(root / "records" / "ddr").glob("*.yaml"),
                                                       store / "nodes" / "assumptions.yaml")]
    for text in (*said, *written, json.dumps(doc)):
        assert "private sentence" not in text and "= 90" not in text and "= 5" not in text and "is todo" not in text \
            and "is done" not in text and "is broken" not in text


def test_a_project_of_the_personal_sphere_quotes_its_own_and_an_unread_store_is_not_named(lab, garden, tmp_path):
    root, store = garden
    other = premiseeval.context(store, root, "tea", "2026-06-01")
    assert premiseeval.evaluate("v1:node wi-tea-open in todo", other).evidence.startswith("wi-tea-open is todo")
    assert premiseeval.evaluate("v1:node wi-now in todo", other).evidence.startswith("wi-now is todo")   # lab's
    garden[0].rename(tmp_path / "elsewhere")
    said = premiseeval.evaluate("v1:node wi-tea-open in todo", ctx(lab)).evidence
    assert "a store of the personal sphere" in said and "notes/graph" not in said


SPHERES = "v: 1\nscopes:\n  pro: {type: sphere, title: Work}\n  personal: {type: sphere, title: Personal}\n"


def _registry_text(lab, tea, parent, more=""):
    return (f"lab: {{root: {lab[0].as_posix()}, parent: {parent}{more}}}\n"
            f"tea: {{root: {tea[0].as_posix()}, parent: personal}}\n")


@pytest.mark.parametrize("parent, more, scopes_text, quoted", [
    ("pro", "", SPHERES, False),
    ("pro", "", "v: 1\nscopes: {pro: [unclosed\n", False),   # a tree that does not read
    ("pro", "", None, False),                                # no scopes.yaml: every parent unknown
    ("por", "", SPHERES, False),                             # a parent mistyped
    ("pro", ", classes: {floor: confidential}", SPHERES, False),
    ("personal", "", SPHERES, True),                         # certainly personal: it reads its own sphere
    ("personal", "", None, False)])
def test_only_a_project_of_the_sphere_for_certain_quotes_a_personal_node(lab, garden, tmp_path, monkeypatch, parent,
                                                                         more, scopes_text, quoted):
    """scopes.personal says yes to a doubt because it hides; here that yes would copy a private value."""
    root, store = lab
    (tmp_path / "projects.yaml").write_text(_registry_text(lab, garden, parent, more), encoding="utf-8")
    if scopes_text:
        (tmp_path / "scopes.yaml").write_text(scopes_text, encoding="utf-8")
        monkeypatch.setenv("BRAIN_SCOPES", str(tmp_path / "scopes.yaml"))
    premises.add(store, CUPS, premises.REST, BOIL, {"holds": "100"}, foreign={BOIL: "tea"})
    state, said = _states(lab)[BOIL]
    assert state == "met" and said == (f"{BOIL} = 90 (holds 100)" if quoted else f"{BOIL}: read in its own store")
    assert premiseeval.measure("node:wi-tea-open/value", ctx(lab))[0] == (5.0 if quoted else None)
    premiseeval.write(store, root, "lab", premiseeval.report(store, root, "lab", "2026-06-01"))
    [ddr] = (root / "records" / "ddr").glob("*.yaml")
    assert ("= 90" in ddr.read_text(encoding="utf-8")) is quoted


def test_a_project_with_its_own_config_json_never_lifts_the_veil(lab, garden, tmp_path, brain_home, monkeypatch):
    """Its config.json hides the brain's, so the brain's scopes.yaml is not found and its place reads unknown."""
    root, store = lab
    me = tmp_path / "me"
    me.mkdir()
    (me / "config.json").write_text(json.dumps({"v": 1}), encoding="utf-8")
    (me / "scopes.yaml").write_text(SPHERES, encoding="utf-8")
    (me / "projects.yaml").write_text(_registry_text(lab, garden, "pro"), encoding="utf-8")
    brain_home.mkdir(exist_ok=True)
    (brain_home / "personal.json").write_text(json.dumps({"root": me.as_posix()}), encoding="utf-8")
    monkeypatch.delenv("BRAIN_CONFIG")
    monkeypatch.delenv("BRAIN_PROJECTS")
    assert (root / "config.json").is_file()
    r = premiseeval.evaluate("v1:node wi-tea-open in todo", ctx(lab))
    assert (r.state, r.evidence) == ("holds", "wi-tea-open: read in its own store")


def test_a_crossed_trigger_on_an_own_assumption_that_measures_a_personal_node(lab, garden):
    root, store = lab
    nid = assume(store, "tea-many", "v1:measure node:wi-tea-open/value < 9")
    premises.add(store, CUPS, premises.REVISIT, nid, {"when": "above:4"})
    assert _states(lab)[nid] == ("met", "wi-tea-open: read in its own store (above:4)")


def test_a_sphere_that_cannot_be_read_veils_every_other_store(lab, tea, monkeypatch):
    from brain import scopes

    def broken(root, reg=None):
        raise ValueError("no tree")
    monkeypatch.setattr(scopes, "personal_sphere", broken)
    r = premiseeval.evaluate("v1:node wi-tea-open in todo", ctx(lab))
    assert (r.state, r.evidence) == ("holds", "wi-tea-open: read in its own store")


def test_a_prop_that_is_no_number_is_not_quoted_and_a_masked_setting_is_unknown(lab):
    root, store = lab
    graph.set_item(store, "wi-now", ["props.value=a long sentence"])
    assert premiseeval.measure("node:wi-now/value", ctx(lab)) == (None, "wi-now value is not a number")
    gen = store / "nodes" / "_generated_settings.yaml"
    gen.write_text(gen.read_text(encoding="utf-8").replace("value: 12", "value: <masked>"), encoding="utf-8")
    premises.add(store, CUPS, premises.REST, DEPTH, {"holds": "12"})
    assert _states(lab)[DEPTH] == ("unknown", f"{DEPTH}: masked")


def test_another_stores_check_is_read_on_the_days_and_the_network_of_the_pass(lab, tea):
    """--today and --offline hold for the other store's Assumptions too."""
    import subprocess
    root, store = lab
    calls = []

    def runner(argv, timeout):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "PUBLIC\n", "")
    for slug, check in (("spring", "v1:date < 2026-06-01"), ("shown", "v1:visibility acme/tea == private")):
        premises.assume(tea[1], "tea", slug, slug=slug, cls="checkable", check=check)
        premises.add(store, CUPS, premises.REST, f"asm-tea-{slug}", {}, foreign={f"asm-tea-{slug}": "tea"})

    def states(today, offline):
        doc = premiseeval.report(store, root, "lab", today, offline=offline, runner=runner)
        return {t["to"]: t["state"] for t in doc["triggers"]}
    assert states("2026-05-31", True) == {"asm-tea-spring": "not met", "asm-tea-shown": "unknown"} and calls == []
    assert states("2026-06-01", False) == {"asm-tea-spring": "met", "asm-tea-shown": "met"} and len(calls) == 1


@pytest.mark.parametrize("registered, state", [(True, "met"), (False, "unknown")])
def test_a_store_two_projects_list_is_judged_on_its_own_projects_history(lab, tea, tmp_path, monkeypatch, registered,
                                                                         state):
    root, store = lab
    hub = tmp_path / "hub"
    for repo, late in ((hub, 90), (tea[0], 95)):
        git_init(repo)
        for day, degrees in (("2025-12-20", 90), ("2026-03-01", late)):
            (repo / "config.json").write_text(json.dumps({"day": day, "kettle": {"degrees": degrees}}),
                                              encoding="utf-8")
            run_git(repo, "add", "-A")
            monkeypatch.setenv("GIT_COMMITTER_DATE", f"{day}T10:00:00+00:00")
            run_git(repo, "commit", "-q", "-m", day)
    (tmp_path / "projects.yaml").write_text(
        f"lab: {{root: {root.as_posix()}}}\nhub: {{root: {hub.as_posix()}, stores: [../tea/notes/graph]}}\n"
        + (f"tea: {{root: {tea[0].as_posix()}}}\n" if registered else ""), encoding="utf-8")
    premises.add(store, CUPS, premises.REVISIT, BOIL, {"when": "changed"}, foreign={BOIL: "tea"})
    assert _states(lab)[BOIL][0] == state   # hub's config.json did not change: never « not met » from there


def test_a_pass_that_names_its_own_nodes_only_reads_no_other_store(lab, tea, monkeypatch):
    root, store = lab
    premises.add(store, CUPS, premises.REVISIT, "wi-later", {"when": "done"})
    monkeypatch.setattr(projects, "seen_from", lambda *a: pytest.fail("the registry was read"))
    assert _states(lab)["wi-later"][0] == "met"


# --- what it lists ---------------------------------------------------------------------------------------------

def test_judgement_assumptions_are_listed_by_review_by(lab):
    root, store = lab
    assume(store, "late", "", cls="judgement", review_by="2026-05-01")
    assume(store, "soon", "", cls="judgement", review_by="2026-09-01")
    assume(store, "undated", "", cls="judgement")
    doc = premiseeval.report(store, root, "lab", "2026-06-01")
    assert [(j["id"].rsplit("-", 1)[-1], j["due"]) for j in doc["judgement"]] == \
        [("late", True), ("soon", False), ("undated", False)]
    assert doc["counts"]["due_reviews"] == 1 and premiseeval.to_file(doc) == []


def test_a_watchable_assumption_takes_the_watch_matches_as_evidence(lab, monkeypatch):
    root, store = lab
    nid = assume(store, "quota", "", cls="watchable")
    seen = []

    def window(project, since, until):
        seen.append((project, since, until))
        return {"entries": 2, "nodes": [{"node": nid, "entries": [{"title": "Quota doubled", "url": "u",
                                                                     "published": "2026-05-20", "signal": "watch-x"}]},
                                        {"node": "tech-other", "entries": [{"title": "noise"}]}]}
    monkeypatch.setattr(premiseeval, "_watch", window)
    doc = premiseeval.report(store, root, "lab", "2026-06-01")
    w = doc["watchable"][0]
    assert w["id"] == nid and [m["title"] for m in w["matches"]] == ["Quota doubled"]
    assert seen == [("lab", "2026-05-02", "2026-06-01")]
    assert (graph.node_index(store)[nid][1]["status"]) == "unknown"   # evidence, never a status


def test_the_json_keys_are_v1(lab, capsys):
    root, store = lab
    assume(store, "later-open", "v1:node wi-later in todo")
    premises.add(store, CUPS, premises.REVISIT, "wi-later", {"when": "done"})
    assert brain("decision", "premise", "eval", "--json", "--today", "2026-06-01") == 0
    doc = json.loads(capsys.readouterr().out)
    assert list(doc) == ["v", "today", "store", "assumptions", "triggers", "judgement", "watchable", "counts"]
    assert list(doc["assumptions"][0]) == ["id", "check", "was", "state", "status", "evidence", "changed"]
    assert list(doc["triggers"][0]) == ["key", "from", "to", "type", "when", "holds", "then", "state", "evidence",
                                        "filed"]
    assert not list((root / "records" / "ddr").glob("*.yaml"))   # a plan: nothing written
    assert brain("decision", "premise", "eval", "--write", "--today", "2026-06-01") == 0
    out = capsys.readouterr().out
    assert "written: 1 status change(s), 1 revisit DDR(s)" in out
    assert len(list((root / "records" / "ddr").glob("*-revisit-*.yaml"))) == 1


def test_a_store_without_premises_reads_empty(tmp_path):
    store = tmp_path / "g"
    (store / "nodes").mkdir(parents=True)
    (store / "schema.yaml").write_text("node_types: [WorkItem]\nedge_types: [depends_on]\n", encoding="utf-8")
    doc = premiseeval.report(store, tmp_path, "x", "2026-06-01")
    assert doc["assumptions"] == doc["triggers"] == [] and doc["counts"]["met"] == 0
    assert premiseeval.sync(store, tmp_path, "x") == ([], [])


# --- brain sync, the alerts pass, the digest -------------------------------------------------------------------

def test_brain_sync_records_and_files_then_the_records_graph_is_fresh(lab, capsys, monkeypatch):
    root, store = lab
    assume(store, "later-open", "v1:node wi-later in todo")
    premises.add(store, CUPS, premises.REVISIT, "wi-later", {"when": "done"})
    monkeypatch.setattr(graph, "research_graph", lambda root, store, *a: 0)
    args = type("A", (), {"project": "lab", "root": None, "store": None, "offline": True})()
    assert _stores._graph_views(args, root, store) == 0
    out = capsys.readouterr().out
    assert "premises: 1 checkable assumption(s), 1 status change(s); 1 trigger(s), 1 met, 1 filed" in out
    filed = list((root / "records" / "ddr").glob("*-revisit-*.yaml"))
    assert len(filed) == 1
    gen = (store / "nodes" / "_generated_records.yaml")
    assert gen.is_file() and filed[0].stem in gen.read_text(encoding="utf-8")


def test_the_alerts_pass_shows_what_a_sync_would_write(lab):
    root, store = lab
    nid = assume(store, "later-open", "v1:node wi-later in todo")
    premises.add(store, CUPS, premises.REVISIT, "wi-later", {"when": "done"})
    p = projects.load()["lab"]
    rows = alerts.premise_rows(p)
    assert {r["subject"] for r in rows} == {nid, CUPS}
    found = alerts.of_project(p, premise_rows=rows)
    mine = [a for a in found if a.source == "premise"]
    assert len(mine) == 2 and {a.level for a in mine} == {"info"}
    assert not list((root / "records" / "ddr").glob("*.yaml"))   # read only
    assert graph.node_index(store)[nid][1]["status"] == "unknown"
    assert alerts.of_project(p, premise_rows=None) == [a for a in found if a.source != "premise"]


def test_a_check_the_pass_cannot_evaluate_is_unknown_and_raises_nothing(lab):
    """Offline, no one can say whether a repo is public: the alert it had, if any, is not closed (brain.alerts.Gaps)."""
    root, store = lab
    nid = assume(store, "repo-public", "v1:visibility acme/lab == public")
    premises.add(store, CUPS, premises.REVISIT, nid, {"when": "above:3"})
    p = projects.load()["lab"]
    rows = alerts.premise_rows(p)
    assert {r["subject"] for r in rows if r["unknown"]} == {nid, CUPS} and not any("message" in r for r in rows)
    assert not [a for a in alerts.of_project(p, premise_rows=rows) if a.source == "premise"]
    was = {rows[0]["key"]: {"level": "info", "message": "m", "source": "premise"}}
    assert [a.key for a in alerts.of_project(p, premise_rows=rows, last_open=was)] == [rows[0]["key"]]


@pytest.mark.parametrize("says_no", [False, True])
def test_a_store_on_a_share_that_does_not_answer_is_not_an_empty_one(lab, monkeypatch, says_no):
    """``is_file`` raises there before Python 3.14, and answers no since; ``stat`` raises on each."""
    root, store = lab
    p, schema = projects.load()["lab"], store / "schema.yaml"
    stores, real, stat = projects.stores_of(p), Path.is_file, Path.stat

    def dead(self, *a, **k):
        if self == schema:
            raise OSError(1231, "the network location cannot be reached")
        return stat(self, *a, **k)
    monkeypatch.setattr(projects, "stores_of", lambda p: stores)
    monkeypatch.setattr(Path, "stat", dead)
    monkeypatch.setattr(Path, "is_file", lambda self: False if says_no and self == schema else real(self)
                        if self != schema else dead(self))
    (row,) = alerts.premise_rows(p)
    assert row["key"] == "premise:unreadable" and "cannot be reached" in row["message"]


def test_a_store_that_cannot_be_read_is_an_alert_not_a_crash(lab):
    root, store = lab
    (store / "nodes" / "work.yaml").write_text("- {id: wi-now, type: [unclosed\n", encoding="utf-8")
    rows = premiseeval.alert_rows([store], root, "lab")
    assert [r["key"] for r in rows] == ["premise:unreadable"] and "not evaluated" in rows[0]["message"]


def test_the_digest_lists_the_changes_and_the_reviews_due(lab):
    root, store = lab
    nid = assume(store, "later-open", "v1:node wi-later in todo")
    jid = assume(store, "people", "", cls="judgement", review_by="2026-06-03")
    premiseeval.write(store, root, "lab", premiseeval.report(store, root, "lab", "2026-06-01"))
    rows = premiseeval.digest_rows(store, "2026-05-28", "2026-06-04")
    assert [(c["id"], c["day"]) for c in rows["changes"]] == [(nid, "2026-06-01")]
    assert [r["id"] for r in rows["reviews"]] == [jid]
    assert premiseeval.digest_rows(store, "2026-06-02", "2026-06-02") == {"changes": [], "reviews": [],
                                                                            "triggers": []}
    part = digest._premises(rows)
    assert part.key == "premises" and "1 status change(s), 1 review(s) due" in part.title
    assert any(nid in line for line in part.levels[0])
    assert digest._premises({"changes": [], "reviews": []}) is None
    (store / "nodes" / "work.yaml").write_text("- {id: wi-now, type: [unclosed\n", encoding="utf-8")
    assert digest.premise_rows(store, digest.Window("2026-05-28", "2026-06-04")) == {"changes": [], "reviews": []}   # an unreadable store: empty, no crash
