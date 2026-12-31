"""wi-brain-adr-revisit-report: the Revisit-if triggers already met or lapsed, read from the ADRs' prose at zero token
(brain.revisit; docs/revisit.md), and their sections in brain resume and brain digest."""

import json
from datetime import date, datetime, timezone

import pytest

from brain import cli, digest, projects, resume, revisit

from conftest import git_init, run_git

LOG = """# Decisions

## 2026-01-10 — Kettles boil at ninety

**Context.** x.

**Decision.** Kettles stop at 90.

**Why.** Tea.

**Revisit if.** wi-kettle-sensor is done (then measure), or wi-old-thing closes; ms-first-pot is reached.

## 2026-01-10 — Mugs stay white

**Context.** x.

**Decision.** White mugs.

**Revisit if.** the question ddr-2026-01-12-mug-colour is answered; wi-glaze is dropped; wave s2 closes; the 0.3.0
release ships; feat-lab-saucers is have.

## 2026-01-10 — Spoons by the dozen

**Context.** x.

**Decision.** Twelve spoons.

**Revisit if.** 2026-02-01 passes without a lost spoon, or 2026-09-01; après deux semaines; in its first month; after
3 months.

## 2026-01-10 — The pot's timer

**Context.** x.

**Decision.** `pot.timer_s` is 240.

**Revisit if.** `pot.timer_s` or `pot.size` changes, or transcript.py moves.

## 2026-01-10 — Cups are blue

**Context.** x.

**Decision.** Blue.

**Revisit if.** wi-kettle-sensor is done.

## 2026-01-11 — Cups are green

**Context.** x.

**Decision.** Green, reversing the blue.

**Revisit if.** never.

## 2026-01-10 — Nothing to revisit yet

**Context.** x.

**Decision.** x.

**Revisit if.** TODO

## 2026-01-10 — Trays are square

**Context.** x.

**Decision.** Square.

**Revisit if.** wi-tray-maker is done.

## 2026-02-20 — Trays looked at again

**Context.** adr-2026-01-10-trays-are-square met its trigger.

**Decision.** Square still.

**Revisit if.** wi-pending is done.

## 2026-01-20 — A note on kettles

**Context.** adr-2026-01-10-kettles-boil-at-ninety, read before its sensor came.

**Decision.** x.

**Revisit if.** never.

## 2026-02-25 — Spoons of another set

**Context.** adr-2026-01-10-spoons-by-the-dozen-2 is another ADR.

**Decision.** x.

**Revisit if.** never.

## 2026-01-10 — Forks are steel

**Context.** x.

**Decision.** Steel.

**Revisit if.** wi-kettle-sensor is done.
"""

NODES = """\
- {id: wi-kettle-sensor, type: WorkItem, status: done, title: Sensor, props: {done: "2026-02-03 measured"}}
- {id: wi-old-thing, type: WorkItem, status: done, title: Old, props: {done: "2026-01-05 before the ADR"}}
- {id: ms-first-pot, type: Milestone, status: reached, title: First pot}
- {id: wi-glaze, type: WorkItem, status: dropped, title: Glaze, props: {dropped: "2026-02-05 no kiln"}}
- {id: wave-s2, type: Milestone, status: reached, title: Wave s2, props: {kind: wave, seq: 2, reached: "2026-02-10",
   shipped_as: 0.2.0}}
- {id: wave-s3, type: Milestone, status: reached, title: Wave s3, props: {kind: wave, seq: 3, reached: "2026-02-15",
   shipped_as: 0.3.0}}
- {id: wave-s4, type: Milestone, status: pending, title: Wave s4, props: {kind: wave, seq: 4}}
- {id: feat-lab-saucers, type: Feature, status: have, title: Saucers}
- {id: ddr-2026-01-12-mug-colour, type: DDR, status: archived, title: Mug colour,
   anchor: "records/ddr/ddr-2026-01-12-mug-colour.yaml#ddr-2026-01-12-mug-colour"}
- {id: wi-tray-maker, type: WorkItem, status: done, title: Trays, props: {done: "2026-02-18 made"}}
- {id: wi-pending, type: WorkItem, status: todo, title: Pending}
- {id: adr-2026-01-10-cups-are-blue, type: ADR, status: active, title: Cups are blue}
- {id: adr-2026-01-11-cups-are-green, type: ADR, status: active, title: Cups are green}
- {id: adr-2026-01-10-forks-are-steel, type: ADR, status: superseded, title: Forks are steel}
"""

TODAY = "2026-03-01"
KETTLE = "adr-2026-01-10-kettles-boil-at-ninety"
MUGS = "adr-2026-01-10-mugs-stay-white"
SPOONS = "adr-2026-01-10-spoons-by-the-dozen"
POT = "adr-2026-01-10-the-pot-s-timer"
TRAYS = "adr-2026-01-10-trays-are-square"


def _commit(root, monkeypatch, day: str, config: dict | None, msg: str) -> None:
    if config is not None:
        (root / "config.json").write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setenv("GIT_COMMITTER_DATE", f"{day}T12:00:00")
    monkeypatch.setenv("GIT_AUTHOR_DATE", f"{day}T12:00:00")
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "--allow-empty", "-m", msg)


def _lab(tmp_path, monkeypatch):
    root = git_init(tmp_path / "lab")
    store = root / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text("node_types: [WorkItem, Milestone, Feature, ADR, DDR]\n"
                                       "edge_types: [part_of, supersedes, decided_by]\n", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(NODES, encoding="utf-8")
    (store / "edges" / "work.yaml").write_text(
        "- {from: adr-2026-01-11-cups-are-green, to: adr-2026-01-10-cups-are-blue, type: supersedes}\n",
        encoding="utf-8")
    (root / "records" / "ddr").mkdir(parents=True)
    (root / "records" / "ddr" / "ddr-2026-01-12-mug-colour.yaml").write_text(
        "id: ddr-2026-01-12-mug-colour\nstatus: archived\nanswer: {at: '2026-01-20T10:00:00Z', choices: [white]}\n",
        encoding="utf-8")
    (root / "notes" / "decisions.md").write_text(LOG, encoding="utf-8")
    _commit(root, monkeypatch, "2026-01-05", {"pot": {"timer_s": 240}}, "start")
    _commit(root, monkeypatch, "2026-01-10", {"pot": {"timer_s": 240, "size": 1}}, "same day as the ADR")
    _commit(root, monkeypatch, "2026-01-25", {"pot": {"timer_s": 300, "size": 1}}, "a longer timer")
    _commit(root, monkeypatch, "2026-01-28", {"pot": {"timer_s": 200, "size": 1}}, "shorter again")
    return root, store


def _report(tmp_path, monkeypatch, **kw):
    root, store = _lab(tmp_path, monkeypatch)
    return revisit.report(store, [root / "notes" / "decisions.md"], root, TODAY, **kw)


def _flagged(rep):
    return {f["id"]: {(t["kind"], t["ref"]): t for t in f["triggers"]} for f in rep["flagged"]}


def test_a_named_node_closed_after_the_adr_is_met_and_one_closed_before_is_not(tmp_path, monkeypatch):
    got = _flagged(_report(tmp_path, monkeypatch))[KETTLE]
    sensor = got[("node", "wi-kettle-sensor")]
    assert sensor["state"] == "met" and sensor["day"] == "2026-02-03"
    assert sensor["evidence"] == "wi-kettle-sensor (WorkItem) done 2026-02-03"
    assert ("node", "wi-old-thing") not in got   # done before the ADR was written: it knew
    assert ("node", "ms-first-pot") not in got   # no dated prop: the commit that made it reached, before the ADR


def test_a_dropped_node_lapses_and_waves_ddrs_and_features_are_read(tmp_path, monkeypatch):
    got = _flagged(_report(tmp_path, monkeypatch))[MUGS]
    assert got[("node", "wi-glaze")]["state"] == "lapsed"
    assert got[("node", "ddr-2026-01-12-mug-colour")]["day"] == "2026-01-20"   # its record's answer
    saucers = got[("node", "feat-lab-saucers")]   # a feature has no closing day: kept, and said
    assert saucers["state"] == "met" and saucers["day"] == "" and "its day unknown" in saucers["evidence"]
    s2 = got[("wave", "wave-s2")]
    assert s2["day"] == "2026-02-10" and "shipped as 0.2.0" in s2["evidence"] and "« wave s2 »" in s2["evidence"]
    assert got[("wave", "wave-s3")]["evidence"].endswith("(named « 0.3.0 »)")   # a release resolves its wave


def test_days_past_and_spans_elapsed_lapse_and_a_future_day_does_not(tmp_path, monkeypatch):
    got = _flagged(_report(tmp_path, monkeypatch))[SPOONS]
    assert set(got) == {("date", "2026-02-01"), ("date", "après deux semaines"), ("date", "in its first month")}
    assert got[("date", "après deux semaines")]["day"] == "2026-01-24"
    assert got[("date", "in its first month")]["day"] == "2026-02-10"
    later = revisit.report(*_lab_again(tmp_path), "2026-05-01")
    assert ("date", "after 3 months") in _flagged(later)[SPOONS]   # due 2026-04-10


def _lab_again(tmp_path):
    root = tmp_path / "lab"
    return root / "notes" / "graph", [root / "notes" / "decisions.md"], root


def test_a_config_key_changed_after_the_adr_day_is_met_with_its_commit(tmp_path, monkeypatch):
    got = _flagged(_report(tmp_path, monkeypatch))[POT]
    assert set(got) == {("config", "pot.timer_s")}   # pot.size was set on the ADR's day; transcript.py is no key
    t = got[("config", "pot.timer_s")]
    assert t["day"] == "2026-01-25"   # the first change; the evidence gives the value now
    assert t["evidence"].startswith("pot.timer_s: 240 on the ADR's day, 200 now; first changed in ")


def test_superseded_todo_and_reviewed_adrs_are_left_out(tmp_path, monkeypatch):
    rep = _report(tmp_path, monkeypatch)
    ids = set(_flagged(rep))
    assert ids == {KETTLE, MUGS, SPOONS, POT}
    # blue superseded by an edge, forks by its node's status; TODO skipped; the kettle note (dated before the sensor
    # closed) and the spoons-2 citation (another id) review nothing
    assert rep["adrs"] == 10 and rep["with_revisit"] == 9 and rep["reviewed"] == 1
    shown = {f["id"]: f for f in revisit.report(*_lab_again(tmp_path), TODAY, show_all=True)["flagged"]}
    assert shown[TRAYS]["reviewed_by"] == ["adr-2026-02-20-trays-looked-at-again"]


def test_the_newest_triggers_come_first_and_counts_add_up(tmp_path, monkeypatch):
    rep = _report(tmp_path, monkeypatch)
    assert [f["id"] for f in rep["flagged"]] == [MUGS, SPOONS, KETTLE, POT]   # by their newest trigger
    assert rep["counts"] == {"node": 4, "wave": 2, "date": 3, "config": 1}


def test_the_cli_json_keys_and_text(tmp_path, monkeypatch, capsys):
    root, _ = _lab(tmp_path, monkeypatch)
    (tmp_path / "projects.yaml").write_text(f"lab: {{root: {root.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    monkeypatch.chdir(root)
    assert cli.main(["adr", "revisit", "--today", TODAY, "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert list(out) == ["v", "today", "logs", "adrs", "with_revisit", "flagged", "reviewed", "counts"]
    assert out["v"] == 1 and out["logs"] == ["notes/decisions.md"]
    assert list(out["flagged"][0]) == ["id", "day", "title", "file", "line", "revisit", "triggers", "reviewed_by"]
    assert list(out["flagged"][0]["triggers"][0]) == ["kind", "ref", "state", "day", "evidence"]
    assert cli.main(["adr", "revisit", "--today", TODAY]) == 0
    text = capsys.readouterr().out
    assert text.startswith("revisit: 10 ADR(s) in force, 9 with a Revisit if; 4 with a trigger met or lapsed")
    assert "(--all shows them)" in text and f"- {POT} (notes/decisions.md:" in text
    assert "    met config: pot.timer_s: 240 on the ADR's day, 200 now; first changed in " in text
    assert cli.main(["adr", "revisit", "--today", TODAY, "--all", "--json"]) == 0
    shown = {f["id"]: f["reviewed_by"] for f in json.loads(capsys.readouterr().out)["flagged"]}
    assert shown[TRAYS] == ["adr-2026-02-20-trays-looked-at-again"] and shown[KETTLE] == []
    assert cli.main(["adr", "revisit", "--today", "March"]) == 1
    assert cli.main(["adr", "revisit", "--today", "20260601"]) == 1   # compared as text: YYYY-MM-DD only
    assert "YYYY-MM-DD" in capsys.readouterr().err


def test_resume_and_digest_carry_the_section(tmp_path, monkeypatch):
    root, _ = _lab(tmp_path, monkeypatch)
    (tmp_path / "projects.yaml").write_text(f"lab: {{root: {root.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    p = projects.get("lab")
    text = resume.build(p, offline=True, budget=0, now=datetime(2026, 3, 1, 9, tzinfo=timezone.utc))
    sec = text.split("## Revisit if met or lapsed")[1].split("\n## ")[0]
    assert "4 ADR(s) in force with a trigger met or lapsed:" in sec
    assert f"- {MUGS}: met wave wave-s3 (+4): Mugs stay white" in sec   # its newest trigger
    week = digest.gather(p, since="2026-02-09", until="2026-02-16", offline=True, today=date(2026, 3, 1))
    assert {f["id"]: [t["ref"] for t in f["triggers"]] for f in week["revisit"]} == {
        MUGS: ["wave-s2", "wave-s3"], SPOONS: ["in its first month"]}
    page = digest.build(p, since="2026-02-09", until="2026-02-16", offline=True, budget=0,
                        today=date(2026, 3, 1), now=datetime(2026, 3, 1, tzinfo=timezone.utc))
    assert "## Revisit if met or lapsed (2 ADRs; `brain adr revisit`)" in page
    assert "  met wave: wave-s2 (Milestone) reached 2026-02-10" in page
    later = digest.gather(p, since="2026-02-17", until="2026-02-19", offline=True, today=date(2026, 3, 1))
    assert [f["id"] for f in later["revisit"]] == [TRAYS]   # reviewed on 2026-02-20, still in its window's history


def test_a_project_without_a_log_or_store_reads_nothing(tmp_path):
    rep = revisit.report(None, [tmp_path / "none.md"], tmp_path, TODAY)
    assert rep["adrs"] == 0 and rep["flagged"] == [] and rep["logs"] == []


def test_related_is_the_spec_context_source(tmp_path, monkeypatch):
    rep = _report(tmp_path, monkeypatch)
    assert [f["id"] for f in revisit.related(rep, refs={"pot.timer_s"})] == [POT]
    assert [f["id"] for f in revisit.related(rep, words=["MUGS", "white"])] == [MUGS]
    assert revisit.related(rep) == []


def test_spans_count_calendar_months():
    assert revisit.add_span(date(2026, 1, 31), 1, "month") == date(2026, 2, 28)
    assert revisit.add_span(date(2026, 1, 10), 2, "semaines") == date(2026, 1, 24)
    assert revisit.add_span(date(2026, 1, 10), 1, "an") == date(2027, 1, 10)
    assert revisit.add_span(date(2026, 1, 10), 3, "jours") == date(2026, 1, 13)


def _ctx(nodes=None, today=TODAY):
    nodes = nodes or {}
    plan = revisit.waves.build(nodes, []) if nodes else None
    return revisit.Context(nodes, plan, today, None, None)


def test_french_spans_with_either_apostrophe():
    found = revisit.triggers("au bout d'un mois ; au bout d’une semaine ; d’ici 3 jours ; au bout de deux mois",
                             "2026-01-10", _ctx())
    assert [(t.ref, t.day) for t in found] == [   # « au bout de deux mois » is due 2026-03-10, after TODAY
        ("au bout d'un mois", "2026-02-10"), ("au bout d’une semaine", "2026-01-17"), ("d’ici 3 jours", "2026-01-13")]
    later = revisit.triggers("au bout de deux mois", "2026-01-10", _ctx(today="2026-03-10"))
    assert [(t.ref, t.day) for t in later] == [("au bout de deux mois", "2026-03-10")]   # due today: lapsed


def test_a_bare_s_number_is_not_a_wave_but_a_named_one_is():
    nodes = {"wave-s3": {"id": "wave-s3", "type": "Milestone", "status": "reached",
                         "props": {"kind": "wave", "seq": 3, "reached": "2026-02-15"}}}
    assert revisit.triggers("the logs go to an s3 bucket", "2026-01-10", _ctx(nodes)) == []
    for said in ("Wave S3 closes", "the lot (s3) ships", "la vague s3"):
        assert [t.ref for t in revisit.triggers(said, "2026-01-10", _ctx(nodes))] == ["wave-s3"], said


def test_a_config_change_merged_later_is_dated_by_its_merge_and_a_broken_version_is_skipped(tmp_path, monkeypatch):
    root = git_init(tmp_path / "cfg")
    _commit(root, monkeypatch, "2026-01-05", {"kettle": {"max": 90}}, "start")
    run_git(root, "switch", "-q", "-c", "topic")
    _commit(root, monkeypatch, "2026-01-09", {"kettle": {"max": 95}}, "on a branch, the day before the ADR")
    run_git(root, "switch", "-q", "main")
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-01-12T12:00:00")
    run_git(root, "merge", "-q", "--no-ff", "-m", "merged after the ADR", "topic")
    (root / "config.json").write_text("{not json", encoding="utf-8")
    _commit(root, monkeypatch, "2026-01-14", None, "a broken version")
    hist = revisit.ConfigHistory(root)
    t = hist.changed("kettle.max", "2026-01-10")
    assert t.day == "2026-01-12" and "90 on the ADR's day, 95 now" in t.evidence   # the broken one read as nothing
    assert hist.changed("kettle.min", "2026-01-10") is None   # not a key of any version


def test_a_project_outside_git_reads_its_store_and_no_config(tmp_path, monkeypatch):
    root, store = _lab(tmp_path, monkeypatch)
    plain = tmp_path / "plain"
    (plain / "notes").mkdir(parents=True)
    import shutil
    shutil.copytree(store, plain / "notes" / "graph")
    shutil.copytree(root / "records", plain / "records")
    (plain / "notes" / "decisions.md").write_text(LOG, encoding="utf-8")
    (plain / "config.json").write_text('{"pot": {"timer_s": 1}}', encoding="utf-8")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    rep = revisit.report(plain / "notes" / "graph", [plain / "notes" / "decisions.md"], plain, TODAY)
    got = _flagged(rep)
    assert POT not in got   # no git: no config history
    assert got[KETTLE][("node", "ms-first-pot")]["day"] == ""   # no git to date it: kept, said
    assert got[KETTLE][("node", "wi-kettle-sensor")]["day"] == "2026-02-03"


def _said(text, nodes=None):
    return [(t.kind, t.ref) for t in revisit.triggers(text, "2026-01-10", _ctx(nodes))]


WAVES = {"wave-s3": {"id": "wave-s3", "type": "Milestone", "status": "reached",
                     "props": {"kind": "wave", "seq": 3, "reached": "2026-02-15", "shipped_as": "0.3.0"}},
         "wi-lid": {"id": "wi-lid", "type": "WorkItem", "status": "done", "props": {"done": "2026-02-01"}}}


@pytest.mark.parametrize("text", [
    "the timer cannot be made safe (then 0.3.0); a spill hides a leak",   # cases 53, 13, 20 of the reading of 2026-12
    "a pot boils over: then wi-lid closes first, after a week",
    "le couvercle fuit (alors wi-lid) ; la bouilloire refroidit",
    "the update breaks the kettle, in which case the next one goes back to a window after a week of tea",
    "the kettle serves fewer than three cups after a week of use",
    "la bouilloire ne sert pas plus d'une fois par jour après une semaine d'usage",
    "les estimations restent fausses après deux semaines de calibration"])
def test_a_consequence_and_a_span_of_something_else_are_no_trigger(text):
    assert _said(text, WAVES) == []


@pytest.mark.parametrize("text, kind, ref", [
    ("a pot boils over (then 9.9.9), or wi-lid closes", "node", "wi-lid"),   # the clause ends with its bracket
    ("a pot boils over: then a lid; 0.3.0 ships", "wave", "wave-s3"),
    ("the pot moves and then wi-lid closes", "node", "wi-lid"),
    ("l'eau bout alors que wi-lid est fait", "node", "wi-lid"),
    ("after a week of the decision", "date", "after a week"),
    ("after a week, if nobody spoke", "date", "after a week"),
    ("the pot keeps a tool (the lineage, wi-lid)", "node", "wi-lid")])   # named as a tool: still the reader's to judge
def test_what_stands_beside_a_consequence_is_still_read(text, kind, ref):
    assert _said(text, WAVES) == [(kind, ref)]


def test_a_config_key_the_adrs_own_pr_sets_is_not_a_trigger_until_it_moves_again(tmp_path, monkeypatch):
    root = git_init(tmp_path / "own")
    (root / "notes" / "graph" / "nodes").mkdir(parents=True)
    log = root / "notes" / "decisions.md"
    log.write_text("# Decisions\n", encoding="utf-8")
    _commit(root, monkeypatch, "2026-01-05", {"pot": {"timer_s": 240}}, "start")
    log.write_text("# Decisions\n\n## 2026-01-10 — A longer timer\n\n**Decision.** 300.\n\n"
                   "**Revisit if.** `pot.timer_s` is read again.\n", encoding="utf-8")
    _commit(root, monkeypatch, "2026-01-12", {"pot": {"timer_s": 300}}, "the decision, merged two days later")

    def flagged():
        return _flagged(revisit.report(root / "notes" / "graph", [log], root, TODAY))
    assert flagged() == {}
    _commit(root, monkeypatch, "2026-01-20", {"pot": {"timer_s": 360}}, "longer still")
    (t,) = flagged()["adr-2026-01-10-a-longer-timer"].values()
    assert t["day"] == "2026-01-20" and "300 as the ADR's own PR set it, 360 now" in t["evidence"]
