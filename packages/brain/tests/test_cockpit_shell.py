"""The cockpit around its panels (docs/cockpit.md): the probes' cadences, the scope selector, each panel's bar, the saved
views, several brains, the states it says, the packs' views and the audit kept for brain status. Fictitious names only."""

import asyncio
import json
import os
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from brain import (alerts, auditcache, auditrecord, cli, cockpit, cockpit_probes, cockpitroots, cockpitviews, codeindex, config, depprobes, forecast,
                   panelquery, plugin_panels, projects, resources, resources_view, scopepick, scopes, status, typology_packs, workspace)
from conftest import run_git
from test_cockpit import _cockpit
from test_scopes import TREE, brain  # noqa: F401 - a fixture

NOW = datetime(2026, 11, 2, 10, tzinfo=timezone.utc)


# --- the probes' cadences ---

@pytest.fixture
def probed(tmp_path, monkeypatch, store):
    cp = _cockpit(tmp_path, monkeypatch, store)
    calls = []
    monkeypatch.setattr(status, "audit_of", lambda p, detail=0: calls.append("audit") or {"counts": {"P0": 1}, "repos": 1,
                                                                                          "unreadable": []})
    monkeypatch.setattr(status, "_probes", lambda root, quick: (None, None))
    monkeypatch.setattr(status, "probed", lambda *a: calls.append("alerts") or {"stacks": [], "code_index": []})
    monkeypatch.setattr(status, "states_of", lambda *a: calls.append("stacks") or {"stacks": [], "code_index": []})
    monkeypatch.setattr(status, "alerts_of", lambda *a: {"open": 0, "counts": {}, "last_pass": None, "alerts": []})
    monkeypatch.setattr(alerts, "read_scheduler", lambda cfgs: {})
    monkeypatch.setattr(alerts, "checkouts", lambda root: None)
    clock = SimpleNamespace(t=1000.0)
    monkeypatch.setattr(cockpit_probes, "time", SimpleNamespace(monotonic=lambda: clock.t, perf_counter=lambda: clock.t))
    return SimpleNamespace(cp=cp, calls=calls, clock=clock)


def test_each_source_is_measured_at_its_own_cadence(probed):
    cp, calls, clock = probed.cp, probed.calls, probed.clock
    cp.probe_every = 300.0
    cp.refresh(probe=True)
    assert sorted(calls) == ["alerts", "audit"] and not cp.needs_probe()
    calls.clear()
    assert cp.sources_due() == set() and cp.due_in() == 60.0   # the stacks: a fifth of five minutes
    clock.t += 61
    assert cp.sources_due() == {"stacks"}
    cp.refresh(probe="due")
    assert calls == ["stacks"]
    clock.t += 240
    cp.refresh(probe="due")
    assert "alerts" in calls and "audit" not in calls
    clock.t += 600
    cp.refresh(probe="due")
    assert "audit" in calls
    calls.clear()
    cp.refresh(probe=True)   # r: every source, whatever is due
    assert sorted(calls) == ["alerts", "audit"]


def test_a_scope_picked_stops_the_run_and_the_rest_stays_due(probed):
    probed.cp.interrupted = lambda: True
    probed.cp.refresh(probe=True)
    assert probed.calls == [] and probed.cp.needs_probe()


def test_what_was_probed_is_shown_by_the_next_cockpit_with_its_age(probed, tmp_path):
    cp = probed.cp
    cp.refresh(probe=True)
    cp.keep()
    again = cockpit.Cockpit(cp.projs)
    assert again.restore() is True and again.snapshot()["panels"]["audit"]["projects"][0]["counts"] == {"P0": 1}
    snap = again.snapshot()
    assert snap["kept_at"] and "not run yet, kept from" in cockpit.render(snap)[0]
    assert cockpit.render(snap).count("  (kept, just now, measured again soon)") == 4   # alerts, audit, health, digest
    assert cockpit.kept_note({"kept_at": "2026-10-27T10:00:00Z"}, NOW) == "kept, 6 days ago, measured again soon"
    assert any("kept, " in x for c in cockpit.cards(snap) if c["tab"] == "health" for x in c["lines"])
    assert again.needs_probe()   # shown, and measured again all the same
    f = cockpit_probes.kept_file()
    data = json.loads(f.read_text(encoding="utf-8"))
    data["probes"]["demo"]["at"] = "2020-01-01T00:00:00Z"
    f.write_text(json.dumps(data), encoding="utf-8")
    assert cockpit.Cockpit(cp.projs).restore() is False   # too old to say anything
    for bad in ({**data, "engine": "0.0.1"}, {**data, "probes": []}, {**data, "probes": {"demo": {"alerts": None}}}):
        f.write_text(json.dumps(bad), encoding="utf-8")
        assert cockpit.Cockpit(cp.projs).restore() is False
    f.write_text("{", encoding="utf-8")
    assert cockpit.Cockpit(cp.projs).restore() is False and f.read_text(encoding="utf-8") == "{"


def test_once_measured_nothing_is_said_kept_and_each_panel_has_its_source_s_time(probed):
    cp, clock = probed.cp, probed.clock
    cp.probe_every = 300.0
    cp.refresh(probe=True)
    cp.keep()
    again = cockpit.Cockpit(cp.projs)
    again.restore()
    again.probe(now=NOW)
    assert "kept_at" not in again.snapshot() and "kept," not in "\n".join(cockpit.render(again.snapshot()))
    clock.t += 301
    again.probe(now=NOW + timedelta(seconds=301), sources={"alerts"})
    at = again.snapshot()["panel_at"]
    assert at["alerts"] == "2026-11-02T10:05:01Z" and at["audit"] == "2026-11-02T10:00:00Z"


def _fails(monkeypatch, where, name, why, of=lambda *a: True):
    real, state = getattr(where, name), SimpleNamespace(on=True)
    monkeypatch.setattr(where, name, lambda *a, **k: (_ for _ in ()).throw(OSError(why)) if state.on and of(*a) else real(*a, **k))
    return state


def test_a_source_that_fails_is_said_in_its_panel_beside_what_was_measured(probed, tmp_path, monkeypatch):
    cp, calls, clock = probed.cp, probed.calls, probed.clock
    other = projects.Project(name="other", root=tmp_path)
    cp.projs.append(other)
    cp.choices["other"] = other
    bad = _fails(monkeypatch, cockpit, "digest_of", "no journal", lambda p: p.name == "demo")
    cp.probe_every = 300.0
    cp.refresh(probe=True)

    def names(panel):
        return [p["project"] for p in cp.panels[panel]["projects"]]
    assert names("audit") == names("alerts") == names("health") == ["demo", "other"] and names("digest") == ["other"]
    assert cp.errors["digest"]["error"] == "demo: OSError: no journal" and set(cp.errors) == {"digest"}
    calls.clear()
    assert not cp.needs_probe() and cp.sources_due() == set()
    clock.t += 61
    cp.refresh(probe="due")   # the stacks alone: the digest was not read again, its error stays
    assert set(calls) == {"stacks"} and "no journal" in cp.errors["digest"]["error"]
    clock.t += 240
    assert "digest" in cp.sources_due() and "alerts" in cp.refresh(probe="due") and "no journal" in cp.errors["digest"]["error"]
    bad.on = False
    clock.t += 301
    cp.refresh(probe="due")
    assert "digest" not in cp.errors and names("digest") == ["demo", "other"]


def test_a_digest_never_read_says_why_and_the_rest_is_kept(probed, monkeypatch):
    cp = probed.cp
    _fails(monkeypatch, cockpit, "digest_of", "no journal")
    cp.refresh(probe=True)
    assert "digest" not in cp.panels and any("read failed at" in x and "no journal" in x for x in cockpit.render(cp.snapshot()))
    cp.keep()
    again = cockpit.Cockpit(cp.projs)
    assert again.restore() and again.panels["audit"] == cp.panels["audit"]


def test_a_failed_audit_is_said_with_its_own_time_until_it_is_read_again(probed, monkeypatch):
    cp, clock = probed.cp, probed.clock
    cp.probe_every = 300.0
    cp.refresh(probe=True)
    at = dict(cp.panel_at)
    bad = _fails(monkeypatch, status, "audit_of", "locked")
    clock.t += 901
    cp.refresh(probe="due")
    first = cp.errors["audit"]
    assert first["error"] == "OSError: locked" and cp.panels["audit"]["projects"]
    clock.t += 61
    cp.refresh(probe="due")
    assert cp.errors == {"audit": first} and cp.panel_at["audit"] == at["audit"]
    bad.on = False
    clock.t += 901
    cp.refresh(probe="due")
    assert cp.errors == {}


def test_what_every_project_s_measure_reads_failing_is_said_and_the_audit_read(probed, monkeypatch):
    cp = probed.cp
    _fails(monkeypatch, alerts, "read_scheduler", "no scheduler")
    _fails(monkeypatch, cockpit_probes.queue, "scan", "no transcript")
    cp.refresh(probe=True)
    assert set(cp.errors) == {"alerts", "health", "queue"} and {"audit", "digest"} <= set(cp.panels)
    assert "no transcript" in cp.errors["queue"]["error"]


def test_through_the_app_s_refresh_each_panel_keeps_its_source_s_time(probed, monkeypatch):
    cp, clock = probed.cp, probed.clock
    looks = iter(range(100000))

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW + timedelta(seconds=next(looks))
    monkeypatch.setattr(cockpit, "datetime", Clock)
    monkeypatch.setattr(cockpit_probes, "datetime", Clock)
    cp.probe_every = 300.0
    cp.refresh(probe=True)
    was = dict(cp.panel_at)
    clock.t += 61
    cp.refresh(probe="due")
    assert {n for n in cockpit.PROBE_PANELS if cp.panel_at[n] != was[n]} == {"health"}


@pytest.mark.parametrize("log", ["journal", "journal.md"])
def test_a_journal_in_fragments_makes_the_digest_due(probed, tmp_path, log):
    cp, d = probed.cp, tmp_path / "journal"
    d.mkdir()
    (d / "one.md").write_text("x", encoding="utf-8")
    cp.projs[0].journals = [tmp_path / log]   # the folder itself, or the log it is beside
    cp.refresh(probe=True)
    assert "digest" not in cp.sources_due()
    (d / "two.md").write_text("x", encoding="utf-8")
    assert "digest" in cp.sources_due()


def test_what_is_kept_is_this_user_s_and_the_registry_s(probed):
    cp = probed.cp
    cp.refresh(probe=True)
    cp.registry, cp.probes["gone"] = True, dict(cp.probes["demo"])
    gone = auditcache.file_of("gone")
    gone.parent.mkdir(parents=True, exist_ok=True)
    gone.write_text("{}", encoding="utf-8")
    cp.keep()
    f = cockpit_probes.kept_file()
    assert set(json.loads(f.read_text(encoding="utf-8"))["probes"]) == {"demo"} and not gone.exists()
    assert os.name == "nt" or f.stat().st_mode & 0o777 == 0o600


# --- the audit kept for brain status ---

def test_the_audit_is_read_again_while_nothing_moved(git_repo, store, monkeypatch):
    p = projects.Project(name="demo", title="Demo", root=git_repo, stores=[store], journals=[], ledgers={})
    monkeypatch.setattr(projects, "repos_of", lambda p, audit=False: [SimpleNamespace(name="demo", path=git_repo)])
    got = {"counts": {"P0": 1}, "repos": 1, "unreadable": []}
    assert auditcache.read(p) is None
    auditcache.write(p, {**got, "top": [1], "by_repo": []}, auditcache.basis(p))
    kept = auditcache.read(p)
    assert set(kept) == {*got, "at"}   # brain status' keys, whoever measured
    assert kept["counts"] == {"P0": 1} and kept["at"] and "no commit since" in status._audit(kept)
    assert auditcache.read(p, datetime.now(timezone.utc) + timedelta(days=2)) is None      # a day at most
    with (store / "nodes" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write("- {id: wi-new, type: WorkItem, status: todo, title: New}\n")
    assert auditcache.read(p) is None                                                       # the graph moved
    was = auditcache.basis(p)
    auditcache.write(p, got, was)
    p.audit = {"waive": {"x": "y"}}
    assert auditcache.read(p) is None                                                       # its registry entry changed
    p.audit = {}
    assert auditcache.read(p)
    (git_repo / "new.txt").write_text("x", encoding="utf-8")
    run_git(git_repo, "add", "-A")
    run_git(git_repo, "commit", "-qm", "more")
    assert auditcache.read(p) is None                                                       # a commit came
    auditcache.write(p, got, was)   # the commit came while it was measured
    assert auditcache.read(p) is None
    auditcache.write(p, {"error": "no"}, auditcache.basis(p))
    assert auditcache.read(p) is None


def test_the_stacks_of_a_project_are_read_together_in_their_order(monkeypatch):
    monkeypatch.setattr(status.stacks, "state", lambda s, off="": ("OK", s.name + off))
    monkeypatch.setattr(status.stacks, "profile_off", lambda reg: {"b": "!"})
    reg = {n: SimpleNamespace(name=n, project="demo") for n in "cab"}
    assert [(r["name"], r["why"]) for r in status.stacks_of(SimpleNamespace(name="demo"), reg)] == [
        ("c", "c"), ("a", "a"), ("b", "b!")]


# --- the scope selector ---

def test_the_selector_adds_up_what_each_node_holds(brain, monkeypatch):  # noqa: F811
    brain("alpha: {root: ., parent: finance}\nbeta: {root: ../beta, parent: acme}\ngamma: {root: ../gamma, parent: home}\n")
    (brain.root / scopes.FILE).write_text(TREE, encoding="utf-8")
    tree = scopes.load(brain.root)
    per = {n: Counter(open=2, p0=1, usd=3.4) for n in ("alpha", "beta", "gamma")}
    top = scopepick.nodes(tree, per, dict.fromkeys(("alpha", "beta", "gamma")))[0]
    assert top["label"] == "Global  3 projects  6 open, 3 P0, $10 in 7 days"
    pro = next(n for n in top["children"] if n["id"] == "pro")
    assert "2 projects" in pro["label"] and "4 open, 2 P0" in pro["label"] and pro["chosen"]
    home = next(n for n in top["children"] if n["id"] == "home")
    assert [(n["kind"], n["id"]) for n in home["children"]] == [("project", "gamma"), ("shortcut", "finance")]
    hidden = scopepick.nodes(tree, per, dict.fromkeys(("alpha", "beta", "gamma")), hidden={"gamma"})[0]
    assert "gamma" not in json.dumps(hidden) and "2 projects" in hidden["label"]   # neither named nor counted
    assert [i for i, _ in scopepick.crumbs(tree, "alpha")] == ["global", "pro", "acme", "finance", "alpha"]


def test_a_remembered_scope_follows_its_node(brain):  # noqa: F811
    brain("alpha: {root: ., parent: finance}\nbeta: {root: ../beta}\ngamma: {root: ../gamma}\n")
    (brain.root / scopes.FILE).write_text(TREE.replace("parent: acme,", "parent: acme, status: archived,"), encoding="utf-8")
    tree = scopes.load(brain.root)
    nid, said = scopepick.living(tree, "finance")
    assert nid == "acme" and "archived" in said
    assert scopepick.living(tree, "acme") == ("acme", "") and scopepick.living(tree, "gone")[0] == ""


def test_a_new_container_is_prepared_never_written(brain):  # noqa: F811
    (brain.root / scopes.FILE).write_text(TREE, encoding="utf-8")
    tree = scopes.load(brain.root)
    line, why = scopepick.new_node(tree, "legal", "unit", "Legal", "acme")
    assert not why and "legal" in line and "parent: acme" in line
    assert scopepick.new_node(tree, "acme", "unit", "x", "pro")[1] and scopepick.new_node(tree, "x y", "nope", "", "pro")[1]
    assert (brain.root / scopes.FILE).read_text(encoding="utf-8") == TREE


def test_scopes_counts_prints_the_selector(brain, capsys):  # noqa: F811
    brain("alpha: {root: ., parent: finance}\nbeta: {root: ../beta}\ngamma: {root: ../gamma}\n")
    (brain.root / scopes.FILE).write_text(TREE, encoding="utf-8")
    assert cli.main(["--root", str(brain.root), "scopes", "--counts"]) == 0
    out = capsys.readouterr().out
    assert "Global  3 projects" in out and "alpha" in out and "2 open, 1 P0" in out


def test_a_container_is_a_scope_of_the_cockpit(brain):  # noqa: F811
    brain("alpha: {root: ., parent: finance}\nbeta: {root: ../beta, parent: acme}\ngamma: {root: ../gamma}\n")
    (brain.root / scopes.FILE).write_text(TREE, encoding="utf-8")
    cp = cockpit.Cockpit(list(projects.load(brain.root).values()), every=True, root=brain.root)
    cp.select("acme")
    cp.refresh()
    assert cp.scope == "acme" and sorted(p.name for p in cp.projs) == ["alpha", "beta"] and not cp.every
    with pytest.raises(KeyError):
        cp.select("nowhere")


# --- a panel's bar ---

def _q(text, name="queue"):
    return panelquery.parse(name, text)


def _kept(text, rows, name="queue"):
    q = _q(text, name)
    return [r["id"] for r in rows if panelquery.keeps(name, r, q, f"{r['id']} {r.get('title', '')}".lower())]


QUEUE = [{"id": "a", "kind": "decision", "category": "ddr", "age_days": 9, "blocking": True, "title": "Pick one"},
         {"id": "b", "kind": "action", "category": "keys", "age_days": 2, "title": "Turn the key", "project": "demo"},
         {"id": "c", "kind": "permission", "age_days": None, "title": "Let it run"}]


@pytest.mark.parametrize("text, ids", [
    ("kind:decision", "a"), ("kind:dec,act", "ab"), ("-cat:keys", "ac"), ("age:>7", "a"), ("age:<=2", "b"),
    ("is:blocking", "a"), ("key", "b"), ("kind:action key", "b"), ("project:none", "ac"), ('"the key"', "b"), ("", "abc"),
    ('say "unclosed', ""), ("nofield:x", "")])
def test_the_bar_reads_words_and_tokens(text, ids):
    assert "".join(_kept(text, QUEUE)) == ids


def test_the_bar_says_what_it_cannot_read_and_what_hides_the_rows():
    assert _q("age:old").problems == ("age:old: a number, as age:>3",)
    assert "one of decision" in _q("kind:x").problems[0]
    hay = lambda n, r: f"{r['id']} {r['title']}".lower()  # noqa: E731
    assert panelquery.hiding("queue", QUEUE, _q("kind:decision zzz"), hay) == ["zzz"]
    assert panelquery.hiding("queue", QUEUE, _q("kind:decision key"), hay) == ["key", "kind:decision"]   # together only
    rows = [{"id": "x", "priority": p} for p in ("P0", "P1?", "P3", "")]
    assert [r["priority"] for r in rows if panelquery.keeps("frontier", r, _q("p:P0-P1", "frontier"), "")] == ["P0", "P1?"]


def test_a_chip_writes_in_the_bar_what_the_bar_reads():
    chips = {c["field"]: c for c in panelquery.chips("queue", QUEUE, "kind:action")}
    assert chips["kind"]["values"] == ["decision", "action", "permission"] and chips["kind"]["value"] == "action"
    assert panelquery.with_value("key kind:action", "kind", "decision") == "key kind:decision"
    assert panelquery.with_value("key kind:action", "kind", "") == "key"
    assert panelquery.of_flags(["queue:kind:decision", "word"]) == {"queue": "kind:decision", "*": "word"}
    assert panelquery.of_flags(["a", "b"]) == "a b" and panelquery.for_panel({"*": "w", "queue": "x"}, "queue") == "w x"


def test_every_token_s_field_and_every_panel_s_help_are_read():
    for name in cockpit.COLUMNS:
        for f, t in panelquery.tokens(name).items():
            t.get({})   # a row without the field is no error
            assert f and t.kind in ("word", "text", "number", "span", "priority", "flag")
        assert panelquery.help_lines(name)


# --- the saved views ---

@pytest.fixture
def views_file(tmp_path, monkeypatch):
    f = tmp_path / "mine" / config.FILE
    f.parent.mkdir()
    f.write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(f))
    return f.with_name(cockpitviews.FILE)


def test_a_view_names_what_it_sets_and_says_what_it_does_not_know(views_file):
    views_file.write_text("v: 1\nviews:\n  triage:\n    title: First\n    scope: global\n    tab: queue\n    view: tree\n"
                          "    axis: project\n    panels: {queue: {sort: score}, nope: {}}\n    queries: {queue: 'age:>7'}\n"
                          "    colour: red\n  Bad Name: {}\n  other: {tab: nowhere}\n", encoding="utf-8")
    views, notes = cockpitviews.load()
    v = views["triage"]
    assert (v["tab"], v["view"], v["axis"], v["source"]) == ("queue", "tree", "project", "brain")
    assert v["panels"]["queue"]["sort"] == "score" and set(views) == {"icebox", "triage", "other"}
    said = "\n".join(notes)
    assert "colour is no key" in said and "no panel 'nope'" in said and "'Bad Name'" in said and "no tab 'nowhere'" in said
    state = {"scope": "demo", "tab": "health", "tabs": {"health": {"view": "tests"}}, "queries": {"queue": "x", "alerts": "y"},
             "panels": {"queue": {"sort": "age"}, "frontier": {"sort": "age"}}}
    new = cockpitviews.over(state, v)
    assert new["scope"] == "all" and new["tab"] == "queue" and new["tabs"]["health"] == {"view": "tests"}
    assert new["tabs"]["queue"] == {"view": "tree", "axis": "project"}
    assert new["queries"] == {"alerts": "y", "queue": "age:>7"} and new["panels"]["frontier"] == {"sort": "age"}


def test_a_view_saved_here_is_a_draft_the_brain_s_file_wins_over(views_file, brain_home):
    state = {"scope": "all", "tab": "queue", "tabs": {"queue": {"view": "list"}}, "queries": {"queue": "key", "alerts": "x"},
             "panels": {"queue": {**cockpit.view_of("queue"), "sort": "score"}, "sessions": cockpit.view_of("sessions")}}
    v = cockpitviews.of_state(state)
    assert v == {"scope": "global", "tab": "queue", "view": "list", "panels": {"queue": {"sort": "score"}},
                 "queries": {"queue": "key"}}
    f = cockpitviews.save_draft("mine", v)
    assert f.parent == brain_home and cockpitviews.load()[0]["mine"]["source"] == "draft"
    assert "draft" in cockpitviews.label("mine", cockpitviews.load()[0]["mine"])
    views_file.write_text("v: 1\nviews:\n" + cockpitviews.text("mine", {**v, "title": "Shared"}), encoding="utf-8")
    got = cockpitviews.load()[0]["mine"]
    assert got["source"] == "brain" and got["title"] == "Shared" and got["panels"]["queue"]["sort"] == "score"
    with pytest.raises(cockpitviews.ViewError):
        cockpitviews.save_draft("No Good", v)
    f.write_text("views: [", encoding="utf-8")
    with pytest.raises(cockpitviews.ViewError):   # a file that cannot be read is not replaced
        cockpitviews.save_draft("more", v)


def test_the_text_view_opens_a_saved_view_and_the_icebox(tmp_path, monkeypatch, store, capsys):
    cp = _cockpit(tmp_path, monkeypatch, store)
    with (store / "nodes" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write("- {id: wi-cold, type: WorkItem, status: deferred, title: \"Later maybe\", props: {deferred_on: \"2026-10-01\", "
                "trigger: \"a second user\", priority: P2}}\n"
                "- {id: wi-wanted, type: WorkItem, status: deferred, title: \"Wanted by one\"}\n")
    with (store / "edges" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write("- {from: wi-one, to: wi-wanted, type: depends_on}\n")
    monkeypatch.setattr(cockpit, "Cockpit", lambda *a, **k: cp)
    assert cli.main(["tui", "--once", "--quick", "--view", "icebox"]) == 0
    out = capsys.readouterr().out
    assert out.index("wi-wanted") < out.index("wi-cold") and "a second user" in out and "wi-one" not in out
    with pytest.raises(SystemExit, match="no view 'nowhere'"):
        cli.main(["tui", "--once", "--view", "nowhere"])


# --- several brains ---

MEMBERS = """\
v: 1
people: [{id: ada, name: Ada}, {id: bob, name: Bob}]
memberships:
  - {person_id: ada, grade: viewer}
  - {person_id: ada, scope: lab, grade: maintainer}
  - {person_id: bob, grade: owner, until: "2020-01-01"}
"""


def _other(tmp_path, members=MEMBERS):
    d = tmp_path / "team"
    d.mkdir()
    (d / config.FILE).write_text('{"v": 1}', encoding="utf-8")
    (d / projects.REGISTRY).write_text("lab: {root: .}\n", encoding="utf-8")
    if members:
        (d / "members.yaml").write_text(members, encoding="utf-8")
    return d


def test_another_brain_is_shown_with_the_member_s_grade(tmp_path, monkeypatch):
    d = _other(tmp_path)
    given = cockpitroots.of_flags([f"{d}=ada", str(d), str(tmp_path / "mine")])
    monkeypatch.chdir(tmp_path)
    assert cockpitroots.of_flags(["team=ada"]) == given[:1]   # remembered whole: read from any folder
    (r, mine) = cockpitroots.roots(given, None)
    assert r == cockpitroots.Root(d.resolve().as_posix(), "ada")   # named twice, once
    assert cockpitroots.roots(given, d) == [mine]                  # the one shown is left out
    b = cockpitroots.brief(r)
    assert (b["projects"], b["grade"], b["said"]) == (1, "maintainer", "maintainer as ada")
    assert cockpitroots.rights(cockpitroots.Root(r.path, "bob"))[0] == ""   # a grant that ended
    assert cockpitroots.rights(cockpitroots.Root(r.path))[1].startswith("read only")
    assert cockpitroots.brief(mine)["error"]
    top = cockpitroots.nodes([b, cockpitroots.brief(mine)], "x")
    assert [(n.get("id", ""), bool(n.get("chosen"))) for n in top] == [("", True), (r.path, True), (mine.path, False)]
    assert cockpitroots.saved(["a", {"path": "b", "person": "ada", "x": 1}, 3, {"person": "z"}]) == [
        {"path": "a"}, {"path": "b", "person": "ada"}]


def test_another_brain_s_cockpit_reads_nothing_of_this_one(tmp_path, monkeypatch):
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "mine.yaml"))
    monkeypatch.setenv("BRAIN_PERSONAL", str(tmp_path / "mine"))
    d = _other(tmp_path)
    env = cockpitroots.environment(d.as_posix(), tmp_path / "next")
    assert env["BRAIN_PERSONAL"] == d.as_posix() and not {"BRAIN_PROJECTS", "BRAIN_CONFIG", "CLAUDE_BRAIN_DIR"} & set(env)
    for k in set(os.environ) - set(env):
        monkeypatch.delenv(k)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    assert list(projects.load(d)) == ["lab"] and cockpitroots.away() == d.as_posix()
    cockpitroots.leave("elsewhere")
    assert (tmp_path / "next").read_text(encoding="utf-8") == "elsewhere"


def test_what_another_brain_lacks_is_not_read_from_one_s_own(tmp_path, monkeypatch, brain_home):
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / projects.REGISTRY).write_text("private: {root: .}\n", encoding="utf-8")
    brain_home.mkdir(parents=True, exist_ok=True)
    (brain_home / "personal.json").write_text(json.dumps({"root": str(mine)}), encoding="utf-8")
    d = _other(tmp_path)
    (d / projects.REGISTRY).unlink()
    assert "projects.yaml" in cockpitroots.brief(cockpitroots.Root(d.as_posix()))["error"]
    monkeypatch.delenv("BRAIN_PROJECTS", raising=False)
    monkeypatch.setenv("BRAIN_PERSONAL", d.as_posix())
    assert "private" in projects.load(d)
    monkeypatch.setenv(cockpitroots.NEXT, str(tmp_path / "next"))
    assert "private" not in projects.load(d)


def test_nothing_of_another_brain_runs_or_is_kept(probed, tmp_path, monkeypatch, brain_home):
    monkeypatch.setenv(cockpitroots.NEXT, str(tmp_path / "next"))
    monkeypatch.setenv("BRAIN_PERSONAL", str(tmp_path))
    monkeypatch.setattr(depprobes, "measure", lambda *a: pytest.fail("a declared probe ran"))
    monkeypatch.setattr(plugin_panels, "load", lambda reg: pytest.fail("a plugin was loaded"))

    def files():
        return sorted(f for f in brain_home.rglob("*") if f.is_file() and f.name != "governor.json")   # the machine's load
    before = files()
    assert "not loaded" in cockpit.plug_registry(tmp_path)[0]
    probed.cp.refresh(probe=True)
    probed.cp.keep()
    assert depprobes.run()["probes"] == depprobes.last()["probes"] == [] and probed.cp.dep_probes is None
    assert files() == before


def test_a_project_of_the_same_name_in_another_brain_shows_nothing_of_one_s_own(tmp_path, monkeypatch, store, brain_home):
    cp, now = _cockpit(tmp_path, monkeypatch, store), datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    month = now[:7]
    own = {"digests/demo/2026-10-26_2026-11-01.md": "MINE", "forecast/demo/latest.json": '{"milestones": [{"id": "MINE"}]}',
           "usage/demo/audits.jsonl": '{"v": 1, "path": "MINE"}\n', "code-index.json": '{"demo": {"MINE": 1}}',
           "alerts/state.json": json.dumps({"v": 1, "demo": {"last_pass": now, "open": {"k": {"message": "MINE"}}}}),
           f"ledger/exec-{month}.jsonl": json.dumps({"v": 1, "kind": "exec", "at": now, "project": "demo", "task": "MINE",
                                                     "ok": False, "exit": 1, "duration_s": 5}) + "\n",
           f"ledger/queue-{month}.jsonl": json.dumps({"event": "queue-order", "id": "MINE", "order": 1, "at": now}) + "\n"}
    for name, text in own.items():
        (brain_home / name).parent.mkdir(parents=True, exist_ok=True)
        (brain_home / name).write_text(text, encoding="utf-8")

    def read():
        cp.refresh(probe=True)
        return json.dumps([cp.panels["digest"], cp.panels["alerts"], cp.panels["health"]["exec"], cp.panels["plan"],
                           forecast.load_latest("demo"), auditrecord.latest_audit("demo"), codeindex.read_record(),
                           alerts.state_load(), cockpit_probes.queue.order_stamps()], default=str)
    assert read().count("MINE") > 6   # seen in one's own cockpit
    monkeypatch.setenv(cockpitroots.NEXT, str(tmp_path / "next"))
    monkeypatch.setenv("BRAIN_PERSONAL", str(tmp_path))
    cp.sigs = {}
    assert "MINE" not in read()


def test_a_search_read_once_is_read_the_same_again():
    for given in (["queue token"], ["queue:kind:decision"]):
        once = panelquery.of_flags(given)
        assert panelquery.of_flags(once) == once


def test_the_brains_picked_follow_one_another_then_one_s_own(monkeypatch):
    from brain.commands import tui as cmd
    shown, answers = [], [(0, "b"), (0, "")]
    monkeypatch.setattr(cockpitroots, "show", lambda path, flags: shown.append((path, flags)) or answers.pop(0))
    monkeypatch.setattr(cmd, "cmd_tui", lambda args, root: 7)
    args = SimpleNamespace(brains=[{"path": "a", "person": "ada"}, {"path": "b"}], tab="queue", view=None, axis=None)
    assert cmd._brains(args, Path("."), "a") == 7 and args.tab is None
    assert shown == [("a", ["--brain", "a=ada", "--brain", "b"]), ("b", ["--brain", "a=ada", "--brain", "b"])]
    answers.append((3, None))
    assert cmd._brains(args, Path("."), "a") == 3   # quit there: quit here


# --- the states ---

def _row(**kw):
    return {"state": "running", "session_id": "s", "project": "demo", **kw}


def test_a_master_past_its_step_drains():
    assert cockpit.shown_state(_row(ctx_step=80)) == "drain" and cockpit.shown_state(_row(ctx_step=70)) == "running"
    assert cockpit.shown_state(_row(ctx_step=90, state="asking")) == "asking"
    assert cockpit.shown_state(_row(state="idle", background=[1], ctx_step=90)) == "waiting"
    keep = lambda r, s: cockpit._keep("sessions", r, {"state": s})  # noqa: E731
    assert keep(_row(ctx_step=80), "drain") and keep(_row(ctx_step=80), "running") and not keep(_row(), "drain")


def test_a_tab_says_it_failed_or_was_never_probed():
    panels = {"queue": {"projects": []}}
    assert cockpit.tab_count("health", {"panels": panels}) == "-" and cockpit.tab_count("health", {}) == ""
    assert cockpit.tab_count("frontier", {"panels": panels, "errors": {"frontier": {"error": "x"}}}) == "x"
    health = {**panels, "alerts": {"projects": [{"project": "demo", "error": "no docker"}]}}
    assert cockpit.tab_count("health", {"panels": health}) == "x"
    offline = {**panels, "health": {"projects": [{"project": "demo", "stacks": {"error": "x"}, "code_index": []}]}}
    assert cockpit.tab_count("health", {"panels": offline}) == "x"
    assert cockpit.tab_count("overview", {"panels": panels}) == ""


@pytest.mark.parametrize("state, shown, said", [
    ("uncalibrated", "range", "Dec 1 – Dec 20"), ("calibrated", "range", "Dec 1 · Dec 12 · Dec 20"),
    ("uncalibrated", "partial", "Dec 1 – beyond 6 weeks"), ("uncalibrated", "beyond", "beyond 6 weeks")])
def test_the_milestone_card_shows_a_date_as_the_forecast_does(tmp_path, monkeypatch, store, state, shown, said):
    """A range, the median only once calibrated, no date beyond six weeks."""
    monkeypatch.setattr(forecast, "load_latest", lambda name: {"calibration": {"state": state}, "milestones": [
        {"id": "ms-x", "shown": shown, "dates": {"p10": "2026-12-01", "p50": "2026-12-12", "p90": "2026-12-20"}}]})
    monkeypatch.setattr(cockpit, "_plan_of", lambda *a: {})
    cp = _cockpit(tmp_path, monkeypatch, store)
    cp.refresh()
    line = next(c for c in cockpit.cards(cp.snapshot()) if c["tab"] == "milestones")["lines"][0]
    assert line.endswith(" " + said) and ("Dec 12" in line) is (state == "calibrated")


def test_the_task_manager_names_orphans_and_the_machines_last_news():
    table = {1: {"name": "systemd"}, 5: {"name": "bash"}}
    assert resources._orphan(1, table) and resources._orphan(99, table) and not resources._orphan(5, table)
    rows = [{"pid": 7, "kind": "brain", "what": "tui", "orphan": True, "tree_bytes": 2048}, {"pid": 8, "kind": "brain"}]
    lines = resources_view.orphan_lines({"brain": rows, "suites": []})
    assert "1 brain command" in lines[0] and "pid 7" in lines[1] and len(lines) == 2
    assert resources_view.orphan_lines({}) == []
    lines = resources_view.machine_rows([{"machine": "one", "engine": "1.0", "age_days": 0.2},
                                         {"machine": "two", "age_days": 9.0, "silent": True}, {"machine": "three"}])
    assert "today" in lines[2] and "9 days ago, silent" in lines[3] and "no news yet" in lines[4]


# --- the packs' views ---

def test_a_pack_s_views_come_first(monkeypatch):
    spec = {"views": ["milestones:pert", "triage", "queue"]}
    assert typology_packs.part_errors("pack x", spec, True) == []
    assert "no tab and view" in typology_packs.part_errors("pack x", {"views": ["queue:nope"]}, True)[0]
    assert "list of ids" in typology_packs.part_errors("pack x", {"views": "queue"}, True)[0]
    got = [c["tab"] for c in cockpit.cards({"panels": {}, "views": spec["views"]})]
    assert got[:2] == ["milestones", "queue"] and sorted(got) == sorted(cockpit.card_tabs())
    from brain import resume
    assert [resume.cockpit_args(v) for v in spec["views"]] == ["--tab milestones --view pert", "--view triage", "--tab queue"]


def test_the_workspace_lists_the_active_packs_views():
    pack = SimpleNamespace(id="lab", core=False, spec={}, items=lambda k: ["queue"] if k == "views" else [])
    got = workspace._lists([(pack, "why")], None, "build", SimpleNamespace(stage=lambda s: s))
    assert got["views"] == [{"id": "queue", "from": "pack lab"}]


# --- in the Textual app ---

def _app(cp, test, size=(160, 48), **kw):
    pytest.importorskip("textual")
    from test_tui import HeldApp
    from test_tui_boards import _still

    async def main():
        app = HeldApp(cp, refresh=2.0, probe=300, **kw)
        async with app.run_test(size=size) as pilot:
            await _still(app, pilot)
            await test(app, pilot, _still)
        return app
    return asyncio.run(main())


def test_each_panel_keeps_its_query_and_a_chip_writes_it(tmp_path, monkeypatch, store):
    from test_tui import _why

    async def check(app, pilot, still):
        app.action_tab("queue")
        await pilot.pause()
        await pilot.press("slash", *"kind:action", "enter")
        assert "kind:action" in _why(app, "queue") and app.queries == {"queue": "kind:action"}
        app.action_tab("frontier")
        await pilot.pause()
        assert app.query_one("#search").value == "" and app.query_one("#frontier").row_count > 0
        app.action_tab("queue")
        await pilot.pause()
        assert app.query_one("#search").value == "kind:action"
        await pilot.press("escape")
        assert app.queries == {} and app.query_one("#queue").get_row_at(0)[0].plain == "now"
    _app(_cockpit(tmp_path, monkeypatch, store), check)


def test_the_selector_shows_a_container_and_picks_another_brain(brain, tmp_path, monkeypatch):  # noqa: F811
    brain("alpha: {root: ., parent: finance}\nbeta: {root: ../beta, parent: acme}\ngamma: {root: ../gamma}\n")
    (brain.root / scopes.FILE).write_text(TREE, encoding="utf-8")
    other = _other(tmp_path)
    cp = cockpit.Cockpit(list(projects.load(brain.root).values()), every=True, root=brain.root)

    async def check(app, pilot, still):
        await pilot.press("p")
        await still(app, pilot)
        tree = app.screen.query_one("ScopeTree")
        labels = [str(n.label) for n in tree.root.children]
        assert any("Global" in x and "3 projects" in x for x in labels) and any("maintainer as ada" in x for x in labels)
        app.screen.choose({"id": "acme", "chosen": True, "kind": "container"})
        await still(app, pilot)
        assert app.scope == "acme" and "acme" in str(app.query_one("#crumb").render())
        await pilot.press("p")
        await still(app, pilot)
        app.screen.choose({"id": other.as_posix(), "chosen": True, "kind": "brain"})
        await pilot.pause()
    app = _app(cp, check, settings={"brains": [{"path": str(other), "person": "ada"}]})
    assert app.next_brain == other.as_posix()


def test_a_cockpit_of_another_brain_runs_no_action_and_remembers_nothing(tmp_path, monkeypatch, store):
    monkeypatch.setenv(cockpitroots.NEXT, str(tmp_path / "next"))
    monkeypatch.setenv("BRAIN_PERSONAL", "/srv/team")
    said = []

    async def check(app, pilot, still):
        monkeypatch.setattr(app, "notify", lambda text, **k: said.append(text))
        app.start_action(SimpleNamespace(label="Apply", kind="apply", steps=[], ref="x"))
        app._save()
    _app(_cockpit(tmp_path, monkeypatch, store), check)
    assert "this is the brain at /srv/team" in said[0] and not cockpit.state_path().is_file()


def test_an_archived_container_is_said_and_not_opened(brain, monkeypatch):  # noqa: F811
    brain("alpha: {root: ., parent: finance}\nbeta: {root: ../beta, parent: acme}\n")
    (brain.root / scopes.FILE).write_text(TREE, encoding="utf-8")
    cp = cockpit.Cockpit(list(projects.load(brain.root).values()), every=True, root=brain.root)

    async def check(app, pilot, still):
        monkeypatch.setattr(app, "offered", lambda: {"alpha"})
        await pilot.press("p")
        await still(app, pilot)
        app.screen.choose({"id": "acme", "chosen": True, "kind": "container"})
        assert "archived" in str(app.screen.query_one("#scope-note").render())
        await pilot.press("escape")
        app.action_pick_node("nowhere")   # a value the selector lacks changes nothing
        assert app.scope == cockpit.ALL
    _app(cp, check)


def test_what_was_kept_is_drawn_whatever_the_scope_before_the_first_probe_ends(probed, monkeypatch):
    cp, found = probed.cp, {"level": "error", "key": "stack:x", "message": "down", "since": None}
    monkeypatch.setattr(status, "alerts_of", lambda *a: {"open": 1, "counts": {"error": 1}, "last_pass": None, "alerts": [found]})
    cp.refresh(probe=True)
    cp.keep()
    again = cockpit.Cockpit(cp.projs)
    assert again.restore() and set(cockpit.PROBE_PANELS) <= again.dirty
    monkeypatch.setattr(again, "probe", lambda now=None, sources=None: None)   # its first probe measures nothing yet

    async def check(app, pilot, still):
        table = app._q("#alerts")
        assert table.row_count == 1 and "~empty" not in [k.value for k in table.rows]
        assert "kept, just now" in str(table.border_subtitle)
    _app(again, check)


def test_a_failing_probe_is_not_run_at_each_tick_and_leaving_stops_it(tmp_path, monkeypatch, store):
    cp, runs = _cockpit(tmp_path, monkeypatch, store), []
    monkeypatch.setattr(cp, "probe", lambda now=None, sources=None: runs.append(1) or (_ for _ in ()).throw(OSError("no")))

    async def check(app, pilot, still):
        for _ in range(4):
            app.tick()
            await still(app, pilot)
        assert len(runs) == 1 and not cp.interrupted()
        app.exit()
        assert cp.interrupted()
    _app(cp, check)


def test_a_view_saved_from_another_brain_is_only_copied(tmp_path, monkeypatch, store, views_file, brain_home):
    monkeypatch.setenv(cockpitroots.NEXT, str(tmp_path / "next"))
    monkeypatch.setenv("BRAIN_PERSONAL", "/srv/team")

    async def check(app, pilot, still):
        app._save_view("mine")
    _app(_cockpit(tmp_path, monkeypatch, store), check)
    assert not (brain_home / cockpitviews.FILE).exists()


def test_a_view_is_saved_from_the_cockpit_and_opened_again(tmp_path, monkeypatch, store, views_file):
    async def check(app, pilot, still):
        app.action_tab("queue")
        await pilot.press("slash", *"pick", "enter")
        app._save_view("mine")
        await pilot.press("escape")
        app.action_tab("health")
        await pilot.pause()
        app.show_view("mine")
        await still(app, pilot)
        assert app.tab == "queue" and app.queries == {"queue": "pick"}
        app.show_view("icebox")
        await still(app, pilot)
        assert app.tab == "frontier" and app._view() == "icebox"
    _app(_cockpit(tmp_path, monkeypatch, store), check)
