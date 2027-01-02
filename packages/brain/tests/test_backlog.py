"""``brain next --all`` and ``--scope`` (brain.backlog, wi-brain-next-all), and the items that just became free to start
(brain.ready, wi-brain-dependency-ready-alert). Invented projects: alpha (the brain's own root), beta beside it,
kiosk whose items live in alpha's store, lab that is read only."""

import json
import os
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from brain import (alerts, backlog, cli, closemerged, config, contracts, faults, lots, planclaims, projects, ready,
                   releasedeps, typologies, waves)

TODAY = date(2026, 11, 10)
MERGED_OF = lots.merged_of
REGISTRY = ("alpha: {root: .}\nbeta: {root: ../beta, title: The second}\nkiosk: {root: ../kiosk}\n"
            "lab: {title: A lab, access: read}\n")
SCHEMA = ("node_types: [WorkItem, Milestone]\nedge_types: [part_of, depends_on, gated_by]\n"
          "statuses: [todo, doing, blocked, done, dropped, pending, reached]\n")


def node(nid, status="todo", priority="P2", title="", **props):
    return {"id": nid, "type": "WorkItem", "status": status, "title": title or f"Item {nid}",
            "props": {**({"priority": priority} if priority else {}), **props}}


def edge(a, b, kind="depends_on"):
    return {"from": a, "to": b, "type": kind}


def write(root, nodes, edges=()):
    s = root / "notes" / "graph"
    (s / "nodes").mkdir(parents=True, exist_ok=True)
    (s / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (s / "nodes" / "work.yaml").write_text(json.dumps(list(nodes)), encoding="utf-8")   # JSON is YAML
    (s / "edges.yaml").write_text(json.dumps(list(edges)), encoding="utf-8")
    return s


WAVE = {"id": "wave-s1", "type": "Milestone", "status": "pending", "title": "Wave s1",
        "props": {"kind": "wave", "seq": 1, "release": "0.1.0"}}
ALPHA = [WAVE, node("wi-root", size="L"), node("wi-mid", size="S"), node("wi-leaf", priority="P1"),
         node("wi-asked", priority="P1", size="S", open="which colour?"), node("wi-now", "doing"),
         node("wi-stuck", "blocked"), node("wi-shut", "done", done="2026-11-09"),
         node("wi-kiosk-till", repo="kiosk"), node("wi-kiosk-sign", where="kiosk", priority="P3"),
         node("wi-inwave", priority="P3")]
ALPHA_EDGES = [edge("wi-mid", "wi-root"), edge("wi-leaf", "wi-mid"), edge("wi-inwave", "wave-s1", "part_of"),
               edge("wi-now", "wave-s1", "part_of")]
BETA = [node("wi-beta-one", size="S"), node("wi-beta-two", "done", done="2026-11-09"), node("wi-beta-three"),
        node("wi-beta-far")]
BETA_EDGES = [edge("wi-beta-three", "wi-beta-two"), edge("wi-beta-far", "wi-root")]   # alpha's item frees beta's


@pytest.fixture
def brain(tmp_path, monkeypatch):
    root = tmp_path / "alpha"
    write(root, ALPHA, ALPHA_EDGES)
    write(tmp_path / "beta", BETA, BETA_EDGES)
    (tmp_path / "kiosk").mkdir()
    (root / config.FILE).write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"}}), encoding="utf-8")
    (root / "projects.yaml").write_text(REGISTRY, encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(root / config.FILE))
    monkeypatch.setenv("BRAIN_PROJECTS", str(root / "projects.yaml"))
    monkeypatch.delenv("BRAIN_SCOPES", raising=False)
    monkeypatch.setattr(faults, "now", lambda: datetime(2026, 11, 10, 9, tzinfo=timezone.utc))
    monkeypatch.setattr(lots, "merged_of", lambda *a: ({}, {}))
    return root


def data(root, node="global"):
    return backlog.read(root, node).as_dict(TODAY)


def by(rows, key):
    return {r[key]: r for r in rows}


# --- the projects ---

def test_every_project_has_a_row_with_its_wave_and_its_items_by_state(brain):
    rows = by(data(brain)["projects"], "project")
    assert list(rows) == ["alpha", "beta", "kiosk", "lab"]
    a = rows["alpha"]
    assert a["wave"] == {"id": "wave-s1", "release": "0.1.0", "items": 2, "open": 2, "done": 0}
    assert {k: a[k] for k in ("open", *backlog.STATES)} == \
        {"open": 9, "startable": 4, "doing": 1, "blocked": 3, "waiting": 1, "claimed": 0}
    assert a["next"] == ["wi-inwave"]   # its wave's first, not the frontier's
    b = rows["beta"]
    assert b["wave"] is None and b["title"] == "The second" and b["next"] == ["wi-beta-one", "wi-beta-three"]
    assert (b["open"], b["startable"], b["blocked"]) == (3, 2, 1)


def test_a_hosted_project_counts_the_items_of_the_store_that_holds_them(brain):
    d = data(brain)
    k = by(d["projects"], "project")["kiosk"]
    assert (k["open"], k["startable"]) == (2, 2) and k["next"] == ["wi-kiosk-till", "wi-kiosk-sign"]
    assert k["hosted"] == [{"project": "alpha", "store": "notes/graph", "items": 2, "by": "props.repo, props.where"}]
    assert "its items live in another store: 2 in alpha's store" in k["note"]
    assert d["totals"]["open"] == 12   # alpha's 9 and beta's 3: kiosk's are alpha's, counted once
    assert by(d["backlog"], "id")["wi-kiosk-till"]["for"] == ["kiosk"]
    write(brain, [n for n in ALPHA if "kiosk" not in n["id"]], ALPHA_EDGES)
    k = by(data(brain)["projects"], "project")["kiosk"]
    assert k["open"] is None and k["startable"] is None and "no item of another store names it" in k["note"]
    write(brain, [{**n, "status": "done"} if "kiosk" in n["id"] else n for n in ALPHA], ALPHA_EDGES)
    k = by(data(brain)["projects"], "project")["kiosk"]   # its items are known, and none is open
    assert (k["open"], k["startable"]) == (0, 0) and k["note"] == "its items live in another store: none open"


def test_a_read_only_project_is_shown_and_never_read(brain):
    lab = by(data(brain)["projects"], "project")["lab"]
    assert lab["access"] == "read" and lab["open"] is None and lab["found"] is None and "read only" in lab["note"]


def test_a_store_that_does_not_parse_is_said_and_the_others_are_read(brain):
    (brain.parent / "beta" / "notes" / "graph" / "nodes" / "work.yaml").write_text("- {id: [", encoding="utf-8")
    d = data(brain)
    rows = by(d["projects"], "project")
    assert rows["beta"]["open"] is None and "cannot be read" in rows["beta"]["note"] and rows["alpha"]["open"] == 9
    assert any(e.startswith("beta: ") for e in d["errors"])
    write(brain, [*ALPHA, node("wi-for-beta", repo="beta")], ALPHA_EDGES)
    row = by(data(brain)["projects"], "project")["beta"]   # one item held elsewhere is not its backlog
    assert row["open"] is None and row["hosted"][0]["items"] == 1 and row["note"].endswith("; 1 in alpha's store")
    assert any(line.startswith("not read: beta: ") for line in backlog.render(d))


def test_a_folder_missing_here_is_said(brain):
    (brain / "projects.yaml").write_text(REGISTRY + "gone: {root: ../gone}\n", encoding="utf-8")
    gone = by(data(brain)["projects"], "project")["gone"]
    assert gone["found"] is False and gone["open"] is None and "not found" in gone["note"]


def test_an_id_two_stores_hold_is_counted_once_and_said(brain):
    write(brain.parent / "beta", [*BETA, node("wi-root")], BETA_EDGES)
    d = data(brain)
    assert d["totals"]["open"] == 12 and any("wi-root is also in alpha's store" in e for e in d["errors"])


def test_two_projects_may_name_their_waves_alike(brain):
    write(brain.parent / "beta", [*BETA, {**WAVE, "props": {**WAVE["props"], "release": "7.0.0"}}],
          [*BETA_EDGES, edge("wi-beta-one", "wave-s1", "part_of")])
    d = data(brain)
    rows = by(d["projects"], "project")
    assert rows["beta"]["wave"]["release"] == "7.0.0" and rows["beta"]["wave"]["items"] == 1
    assert rows["alpha"]["wave"]["items"] == 2 and rows["beta"]["next"] == ["wi-beta-one"]


def test_the_items_merged_and_not_closed_of_a_project_with_a_wave_count_done(brain, monkeypatch):
    monkeypatch.setattr(lots, "merged_of", lambda *a: ({}, {"wi-now": ["alpha #3"]}))
    a = by(data(brain)["projects"], "project")["alpha"]
    assert a["doing"] == 0 and a["wave"]["done"] == 1 and a["open"] == 8


def test_a_merged_item_of_a_life_project_stays_open_to_its_owner(brain, monkeypatch):
    monkeypatch.setattr(lots, "merged_of", MERGED_OF)
    pr = closemerged.MergedPR("alpha", 3, "wi-now: a first part", "", "2026-11-09")
    monkeypatch.setattr(closemerged, "_read_repo", lambda *a: (True, [pr], "v0.0.9..main"))
    assert by(data(brain)["projects"], "project")["alpha"]["doing"] == 0   # counted done
    (brain / "projects.yaml").write_text(REGISTRY.replace("{root: .}", "{root: ., lifecycle: {typologies: [life]}}"),
                                         encoding="utf-8")
    d = data(brain)
    assert by(d["projects"], "project")["alpha"]["doing"] == 1 and d["errors"] == []


def test_a_merged_item_is_read_with_the_brains_own_catalog(brain, monkeypatch):
    """A sub-profile of life the brain's config.json declares is the owner's too; a catalog that cannot be read leaves
    the merged items open, said."""
    monkeypatch.setattr(lots, "merged_of", MERGED_OF)
    pr = closemerged.MergedPR("alpha", 3, "wi-now: a first part", "", "2026-11-09")
    monkeypatch.setattr(closemerged, "_read_repo", lambda *a: (True, [pr], "v0.0.9..main"))
    write(brain, [node("wi-now", "doing", typology="health") if n["id"] == "wi-now" else n for n in ALPHA], ALPHA_EDGES)
    assert by(data(brain)["projects"], "project")["alpha"]["doing"] == 0   # the engine's catalog alone: unknown
    (brain / config.FILE).write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"}, "typologies": {
        "health": {"en": "Health", "parent": "life"}}}), encoding="utf-8")
    assert by(data(brain)["projects"], "project")["alpha"]["doing"] == 1

    def broken(cfg=None):
        raise typologies.CatalogError("typologies.yaml: not readable")
    monkeypatch.setattr(typologies, "load", broken)
    d = data(brain)
    assert by(d["projects"], "project")["alpha"]["doing"] == 1
    assert "alpha: the merged items could not be read (typologies.yaml: not readable)" in d["errors"]


def test_git_that_fails_leaves_the_items_open_and_is_said(brain, monkeypatch):
    monkeypatch.setattr(lots, "merged_of", MERGED_OF)   # the real one: alpha is no git repo
    d = data(brain)
    assert by(d["projects"], "project")["alpha"]["doing"] == 1
    assert any(e.startswith("alpha: the merges of alpha could not be read (git ") for e in d["errors"])
    monkeypatch.setattr(lots, "merged_of", lambda *a: ({"skipped": {"alpha": f"{closemerged.NO_LEDGER} at HEAD"}}, {}))
    assert data(brain)["errors"] == []   # a planning repo, left out by design


def test_brain_projects_and_the_queue_read_a_project_with_a_production_folder_on_another_drive(tmp_path, monkeypatch):
    from brain import projects, queue
    (tmp_path / "lab").mkdir()
    p = projects.Project("lab", tmp_path / "lab", production=[tmp_path / "away"])

    def drives(path, *start):
        raise ValueError("path is on mount 'D:', start on mount 'C:'")
    monkeypatch.setattr(os.path, "relpath", drives)
    said = projects.describe(p)
    assert said["repos"] == ["error: path is on mount 'D:', start on mount 'C:'"]
    assert said["production"] == [(tmp_path / "away").as_posix()]
    assert [name for _, name in queue.Placer([p]).roots] == ["lab"]


def test_a_production_checkout_on_another_drive_is_said_and_the_others_are_read(brain, monkeypatch, capsys):
    """On Windows os.path.relpath raises between a root on C: and a checkout on D:: brain next --all and --scope say
    whose merged items were not read, and list every project."""
    (brain / "projects.yaml").write_text(REGISTRY.replace("{root: .}", "{root: ., production: ../far}"),
                                         encoding="utf-8")
    relpath = os.path.relpath

    def drives(path, *start):
        if Path(path).name == "far":
            raise ValueError("path is on mount 'D:', start on mount 'C:'")
        return relpath(path, *start)
    monkeypatch.setattr(os.path, "relpath", drives)
    d = data(brain)
    assert d["errors"] == ["alpha: the merged items could not be read (path is on mount 'D:', start on mount 'C:')"]
    rows = by(d["projects"], "project")
    assert rows["alpha"]["open"] == 9 and rows["beta"]["open"] == 3
    for argv in (["next", "--all"], ["next", "--scope", "global"]):
        assert cli.main(argv) == 0, argv
        assert "not read: alpha: the merged items could not be read (path is on mount 'D:'" in capsys.readouterr().out


def test_an_item_another_worker_holds_is_claimed_and_claims_that_fail_are_said(brain, monkeypatch):
    mark = {"kind": "held", "seat": "desk", "lot": "", "lease_until": "later"}

    def marked(plan, view):
        if "wi-root" in plan.nodes:
            plan.claims = {"wi-root": mark}
        return plan
    monkeypatch.setattr(planclaims, "mark", marked)
    monkeypatch.setattr(planclaims, "read", lambda root, store, name: planclaims.View(
        "on", error="no remote" if name == "beta" else ""))
    d = data(brain)
    row = by(d["backlog"], "id")["wi-root"]
    assert row["state"] == "claimed" and row["claim"] == mark and any("no remote" in e for e in d["errors"])


# --- the waves compiled over the scope tree (wi-brain-waves-per-project) ---

def scoped_brain(brain):
    """alpha under the folder suite; beta under alpha, with a wave of its own of the same id; lab, read only, alone
    under the folder far."""
    (brain / "projects.yaml").write_text("alpha: {root: ., parent: suite}\nbeta: {root: ../beta, parent: alpha}\n"
                                         "kiosk: {root: ../kiosk, parent: suite}\n"
                                         "lab: {access: read, parent: far}\n", encoding="utf-8")
    (brain / "scopes.yaml").write_text("v: 1\nscopes:\n  suite: {type: folder, title: The suite}\n"
                                       "  far: {type: folder}\n  bare: {type: folder}\n", encoding="utf-8")
    write(brain.parent / "beta", [WAVE, *BETA], [*BETA_EDGES, edge("wi-beta-one", "wave-s1", "part_of"),
                                                 edge("wi-beta-two", "wave-s1", "part_of")])
    return brain


def test_every_node_adds_up_the_waves_of_the_projects_below_it(brain):
    d = data(scoped_brain(brain))
    rows = by(d["scopes"], "scope")
    assert [r["scope"] for r in d["scopes"]] == ["global", "suite", "alpha", "far"]   # no project under bare, beta
    assert rows["suite"]["title"] == "The suite" and rows["alpha"]["parent"] == "suite"
    assert rows["suite"]["waves"] == {"projects": 2, "items": 4, "open": 3, "done": 1}
    assert rows["alpha"]["waves"] == rows["suite"]["waves"] and rows["alpha"]["projects"] == 2
    assert rows["global"]["waves"] == rows["suite"]["waves"] and rows["global"]["unread"] == 1
    assert (rows["far"]["open"], rows["far"]["waves"]["projects"], rows["far"]["unread"]) == (None, 0, 1)
    assert [r["project"] for r in d["projects"]] == ["alpha", "beta", "kiosk", "lab"]   # a row each, as before


def test_a_node_counts_each_item_once_and_agrees_with_the_totals_of_its_scope(brain):
    scoped_brain(brain)
    for nid, r in by(data(brain)["scopes"], "scope").items():
        t = data(brain, nid)["totals"]
        if r["open"] is not None:
            assert {k: r[k] for k in ("open", *backlog.STATES)} == {k: t[k] for k in ("open", *backlog.STATES)}, nid
    assert by(data(brain)["scopes"], "scope")["suite"]["open"] == 12   # kiosk's two are alpha's


def test_a_scope_starts_at_its_own_node_and_a_lone_project_has_none(brain):
    scoped_brain(brain)
    assert [r["scope"] for r in data(brain, "suite")["scopes"]] == ["suite", "alpha"]
    assert data(brain, "beta")["scopes"] == []


def test_the_text_shows_the_waves_by_scope_only_where_there_is_one(brain, capsys):
    scoped_brain(brain)
    text = backlog.render(data(brain))
    at = text.index("Waves by scope (computed from the projects' own, each item once):")
    assert text[at + 2] == "  suite   2 of 3 project(s) in a wave: 1 of 4 item(s) done, 3 open; 12 open item(s) in all"
    assert not any(line.startswith("  far") for line in text[at:at + 5])
    write(brain, [n for n in ALPHA if n is not WAVE], [e for e in ALPHA_EDGES if e["to"] != "wave-s1"])
    write(brain.parent / "beta", BETA, BETA_EDGES)
    assert not any("Waves by scope" in line for line in backlog.render(data(brain)))


# --- the order ---

def ranked(tmp_path, nodes, edges=()):
    b = backlog.Backlog(tmp_path, backlog.scopes.Tree())
    b.plan = waves.build({n["id"]: n for n in nodes}, list(edges))
    return b, sorted(b.items, key=b.key)


def test_small_with_a_large_effect_comes_first_then_medium_with_a_large_effect(tmp_path):
    def freeing(nid, n):
        return [node(f"{nid}-{k}", priority="P3") for k in range(n)], [edge(f"{nid}-{k}", nid) for k in range(n)]
    nodes, edges = [node("wi-large", size="L"), node("wi-small", size="S"), node("wi-medium", size="M"),
                    node("wi-some", size="S"), node("wi-alone", size="S"), node("wi-first", priority="P1", size="XL")], []
    for nid, n in (("wi-large", 16), ("wi-small", 5), ("wi-medium", 9), ("wi-some", 4)):
        more, links = freeing(nid, n)
        nodes, edges = nodes + more, edges + links
    nodes += [node("wi-urgent", priority="P1"), node("wi-quick", priority="P1", size="S")]
    b, order = ranked(tmp_path, nodes, edges)
    assert order[:8] == ["wi-quick", "wi-small", "wi-urgent", "wi-medium", "wi-first", "wi-large", "wi-some", "wi-alone"]
    assert [b.group(i) for i in order[:8]] == ["small"] * 2 + ["medium"] * 2 + ["large"] * 2 + ["rest"] * 2
    assert b.frees("wi-large") == (16, 0)
    assert "effect large (5 or more): frees 16 open item(s), 0 of them P0 or P1; size L" in b.explain("wi-large")
    assert b.explain("wi-large").startswith("group large, one at a time; ")
    assert b.explain("wi-urgent").endswith("no size, read as M")


def test_a_p3_never_has_a_large_effect_and_a_p2_needs_the_band(tmp_path):
    nodes = [node("wi-low", priority="P3", size="S"), node("wi-none", priority="", size="S"), node("wi-two", size="S")]
    nodes += [node(f"wi-k{k}", priority="P3") for k in range(5)]
    b, _ = ranked(tmp_path, nodes, [edge(f"wi-k{k}", i) for k in range(5) for i in ("wi-low", "wi-none", "wi-two")])
    assert [b.group(i) for i in ("wi-low", "wi-none", "wi-two", "wi-k0")] == ["rest", "rest", "small", "rest"]
    assert backlog.band(5) == "large" and backlog.band(4) == "some" and backlog.band(0) == "none"


def test_inside_a_group_confirmed_then_priority_then_order_then_effect(tmp_path):
    p1 = dict(priority="P1", size="S")
    nodes = [node("wi-asked", priority="", priority_proposed="P0", size="S"), node("wi-zero", priority="P0", size="S"),
             node("wi-one", **p1), node("wi-more", **p1), node("wi-put", order=1, **p1), node("wi-x"), node("wi-y")]
    b, order = ranked(tmp_path, nodes, [edge("wi-x", "wi-more"), edge("wi-y", "wi-more"), edge("wi-y", "wi-one")])
    assert order[:5] == ["wi-zero", "wi-put", "wi-more", "wi-one", "wi-asked"]


def test_every_size_of_the_scale_has_a_group():
    assert sorted(s for sizes in backlog.GROUPS.values() for s in sizes) == sorted(backlog.sizing.SIZES)
    assert tuple(backlog.TITLES) == backlog.KEYS["groups"]


def test_inside_one_band_and_size_the_urgent_ones_freed_then_the_count_decide(tmp_path):
    nodes = [node("wi-a"), node("wi-b"), node("wi-c"), node("wi-a1"), node("wi-a2"), node("wi-b1", priority="P1"),
             node("wi-c1")]
    _, order = ranked(tmp_path, nodes, [edge("wi-a1", "wi-a"), edge("wi-a2", "wi-a"), edge("wi-b1", "wi-b"),
                                        edge("wi-c1", "wi-c")])
    assert order[:4] == ["wi-b1", "wi-b", "wi-a", "wi-c"]   # wi-b1 is a P1; the others are in the last group


def test_the_owner_s_priority_and_order_come_before_everything(tmp_path):
    b, order = ranked(tmp_path, [node("wi-none", priority=""), node("wi-two"), node("wi-set", order=2),
                                 node("wi-put", order=1), node("wi-new", priority="", priority_proposed="P1"),
                                 node("wi-one", priority="P1")])
    assert order == ["wi-one", "wi-new", "wi-put", "wi-set", "wi-two", "wi-none"]   # the first two: medium
    assert "the owner's order 1" in b.explain("wi-put") and "P1 (proposed)" in b.explain("wi-new")
    assert "; no priority; " in b.explain("wi-none")


def test_a_cycle_ends_and_neither_item_frees_itself(tmp_path):
    b, _ = ranked(tmp_path, [node("wi-a"), node("wi-b")], [edge("wi-a", "wi-b"), edge("wi-b", "wi-a")])
    assert b.frees("wi-a") == (1, 0) == b.frees("wi-b")


def test_what_an_item_frees_is_counted_across_the_stores(brain):
    root = by(data(brain)["backlog"], "id")["wi-root"]
    assert (root["frees"], root["frees_high"], root["effect"]) == (3, 1, "some")   # wi-mid, wi-leaf, beta's wi-beta-far
    assert by(data(brain)["backlog"], "id")["wi-beta-far"]["after"] == ["wi-root"]


def test_a_done_prerequisite_of_another_store_is_met(brain):
    write(brain, [{**n, "status": "done"} if n["id"] == "wi-root" else n for n in ALPHA], ALPHA_EDGES)
    assert by(data(brain)["backlog"], "id")["wi-beta-far"]["state"] == "startable"


def test_the_states_are_exclusive_and_the_first_that_holds(tmp_path):
    b, _ = ranked(tmp_path, [node("wi-d", "doing", open="x"), node("wi-after", open="x"), node("wi-ask", "blocked", open="x"),
                             node("wi-off", "blocked"), node("wi-go")], [edge("wi-after", "wi-go")])
    assert {i: backlog.state(b.plan, i) for i in b.items} == {
        "wi-d": "doing", "wi-after": "blocked", "wi-ask": "waiting", "wi-off": "blocked", "wi-go": "startable"}


# --- the command ---

def test_the_text_lists_what_one_can_act_on_and_marks_what_waits_on_the_owner(brain, capsys):
    assert cli.main(["--root", str(brain), "next", "--all", "--top", "2", "--explain"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("4 project(s): 12 open item(s), 6 startable, 1 doing, 4 blocked, 1 waiting on Ada, 0 claimed")
    assert "lab (read)" in out and "waits on Ada: open: which colour?" in out
    assert out.index("wi-asked: ") < out.index("wi-root: ") and "priority P1 (confirmed); effect none (nothing)" in out
    assert "Small, large effect: 1 to take\n" in out and "Large, one at a time" not in out
    assert "Medium, large effect: 0 to take (and 1 after another item or blocked)" in out
    assert "Everything else: 6 to take (and 1 in progress, 3 after another item or blocked)" in out
    assert out.count("\n        group ") == 3   # one of the first group, two of the last
    assert "Ready: 1 item(s)" in out and "wi-beta-three (P2, since 2026-11-09, after wi-beta-two)" in out


def test_the_json_is_next_all_v1_with_its_declared_keys_and_the_whole_order(brain, capsys):
    assert cli.main(["--root", str(brain), "next", "--all", "--top", "1", "--json"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert (d["v"], d["format"], d["scope"], d["owner"]) == (1, "next-all/v1", "global", "Ada")
    assert tuple(d) == backlog.KEYS["document"] and len(d["backlog"]) == d["totals"]["open"] == 12
    assert all(tuple(r) == backlog.KEYS["project"] for r in d["projects"])
    assert all(tuple(r) == backlog.KEYS["item"] for r in d["backlog"])
    assert d["backlog"][0]["id"] == "wi-asked" and d["backlog"][0]["group"] == "small"
    assert [r["rank"] for r in d["backlog"]] == list(range(1, 13))
    assert tuple(d["projects"][0]["wave"]) == backlog.KEYS["wave"]
    assert tuple(by(d["projects"], "project")["kiosk"]["hosted"][0]) == backlog.KEYS["hosted"]
    assert tuple(d["ready"][0]) == backlog.KEYS["ready"] and d["gate"]["state"] == "off"
    assert tuple(d["totals"]) == backlog.KEYS["totals"] and tuple(d["gate"]) == backlog.KEYS["gate"]
    assert contracts.by_id()["next-all"].row()["v"] == 1


def test_scope_keeps_a_subtree_its_hosted_items_and_its_read_only_projects(brain, capsys):
    (brain / "projects.yaml").write_text(
        "alpha: {root: .}\nbeta: {root: ../beta, parent: shops}\nkiosk: {root: ../kiosk, parent: shops}\n"
        "lab: {title: A lab, access: read, parent: labs}\n", encoding="utf-8")
    (brain / "scopes.yaml").write_text("v: 1\nscopes:\n  shops: {type: folder}\n  labs: {type: folder}\n",
                                       encoding="utf-8")
    d = data(brain, "shops")
    assert [r["project"] for r in d["projects"]] == ["beta", "kiosk"] and d["totals"]["open"] == 5
    assert {r["project"] for r in d["backlog"]} == {"alpha", "beta"}   # kiosk's two, held by alpha's store
    assert cli.main(["--root", str(brain), "next", "--scope", "labs"]) == 0   # read-only projects alone: their rows
    out = capsys.readouterr().out
    assert "1 project(s) under labs: 0 open" in out and "read only" in out


@pytest.mark.parametrize(("argv", "why"), [
    (["next", "--all", "--scope", "alpha"], "one of them"), (["--project", "beta", "next", "--all"], "one of them"),
    (["next", "--scope", "nowhere"], "no node of that id")])
def test_a_wrong_call_is_refused(brain, argv, why):
    with pytest.raises(SystemExit, match=why):
        cli.main(["--root", str(brain), *argv])


def test_without_a_registry_the_command_says_so(brain):
    (brain / "projects.yaml").unlink()
    with pytest.raises(SystemExit, match="need the project registry"):
        cli.main(["--root", str(brain), "next", "--all"])


def test_a_title_s_escape_sequence_never_reaches_the_terminal(brain, capsys):
    write(brain.parent / "beta", [node("wi-beta-two", "done", done="2026-11-09"),
                                  node("wi-beta-three", priority="P1", size="S", title="Red \x1b[31m\x07 alert",
                                       open="why \x1b]0;x\x07")], BETA_EDGES[:1])
    cli.main(["--root", str(brain), "next", "--all"])
    out = capsys.readouterr().out
    assert "wi-beta-three" in out and "\x1b" not in out and "\x07" not in out
    assert "\x1b" not in ready.lines([{"id": "wi-a", "title": "\x1b[2J", "priority": "", "day": "2026-11-09",
                                       "met": ["wi-b"]}])[1]


def test_nothing_is_written(brain):
    def files():
        return {f: f.read_bytes() for f in brain.parent.rglob("*") if f.is_file() and "brain-home" not in f.parts}
    before = files()
    cli.main(["--root", str(brain), "next", "--all"])
    assert files() == before


# --- ready ---

def test_an_item_is_ready_while_its_last_prerequisite_is_recent(tmp_path):
    def found(today, *nodes, links=(edge("wi-x", "wi-a"), edge("wi-x", "wi-b"))):
        return ready.rows(waves.build({n["id"]: n for n in nodes}, list(links)), today)
    old, new = node("wi-a", "done", done="2026-11-01"), node("wi-b", "done", done="2026-11-09 merged")
    rows = found(TODAY, node("wi-x", title="X"), old, new)
    assert rows == [{"id": "wi-x", "title": "X", "priority": "P2", "day": "2026-11-09", "met": ["wi-b"]}]
    assert tuple(rows[0]) == ready.KEYS
    assert found(date(2026, 11, 12), node("wi-x"), old, new) and not found(date(2026, 11, 13), node("wi-x"), old, new)
    assert not found(TODAY, node("wi-x", "doing"), old, new)
    assert not found(TODAY, node("wi-x", open="which?"), old, new)
    assert not found(TODAY, node("wi-x"), {**old, "status": "todo"}, new)
    assert not found(TODAY, node("wi-x", created="2026-11-10"), old, new)        # born free
    assert found(TODAY, node("wi-x", created="2026-11-09"), old, new)
    assert not found(TODAY, node("wi-x"), old, node("wi-b", "done"))             # the undated one is passed over
    assert not found(TODAY, node("wi-x"), node("wi-a", "done"), node("wi-b", "done", done="2026-02-31"))
    assert not found(TODAY, node("wi-x"), links=())


def test_an_engine_change_makes_an_item_ready_when_its_release_is_pinned():
    dep = node("wi-a", "done", done="2026-10-01", pr="motor #7")
    plan = waves.build({n["id"]: n for n in (dep, node("wi-x"), node("wi-y", repo="motor"))},
                       [edge("wi-x", "wi-a"), edge("wi-y", "wi-a")])
    plan.gate = releasedeps.Gate("read", "v1", "motor", frozenset({"motor"}), frozenset({7}), 6)
    assert plan.unreleased("wi-x") == {"wi-a": "motor #7"} and not plan.startable("wi-x") and plan.startable("wi-y")
    plan.gate = releasedeps.Gate("read", "v2", "motor", frozenset({"motor"}), frozenset(), 7, arrived={7: "2026-11-10"})
    assert [r["id"] for r in ready.rows(plan, TODAY)] == ["wi-x"]


def test_a_merged_item_not_closed_is_held_by_its_merged_pull_request():
    plan = waves.build({n["id"]: n for n in (node("wi-a", "doing"), node("wi-x"))}, [edge("wi-x", "wi-a")])
    plan.gate = releasedeps.Gate("read", "v1", "motor", frozenset({"motor"}), frozenset({7}), 6)
    assert lots.as_done(plan, {"wi-a": ["motor #7"]}).unreleased("wi-x") == {"wi-a": "motor #7"}


def test_brain_next_reads_the_other_stores_and_lists_what_is_ready_without_a_wave(brain, capsys):
    write(brain, [{**n, "status": "done", "props": {**n["props"], "done": "2026-11-10"}} if n["id"] == "wi-root" else n
                  for n in ALPHA], ALPHA_EDGES)
    assert cli.main(["--project", "beta", "next"]) == 0
    out = capsys.readouterr().out
    assert "No open wave" in out and "Ready: 2 item(s)" in out
    assert "wi-beta-far (P2, since 2026-11-10, after wi-root)" in out
    assert cli.main(["--project", "beta", "next", "--json"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert [r["id"] for r in d["ready"]] == ["wi-beta-far", "wi-beta-three"] and d["gate"]["state"] == "off"


def test_the_lots_read_the_other_stores_too(brain):
    store = write(brain.parent / "beta", [*BETA, WAVE], [*BETA_EDGES, edge("wi-beta-far", "wave-s1", "part_of")])
    assert lots.plan(store, brain).units["wi-beta-far"].outside == ["wi-root"]
    write(brain, [{**n, "status": "done"} if n["id"] == "wi-root" else n for n in ALPHA], ALPHA_EDGES)
    assert lots.plan(store, brain).units["wi-beta-far"].outside == []


def test_the_wave_plan_marks_the_lot_that_waits_for_a_release(tmp_path):
    store = write(tmp_path / "solo", [WAVE, node("wi-part", "done", pr="motor #7", done="2026-11-09"), node("wi-use")],
                  [edge("wi-use", "wi-part"), edge("wi-use", "wave-s1", "part_of"), edge("wi-part", "wave-s1", "part_of")])
    gate = releasedeps.Gate("read", "v1", "motor", frozenset({"motor"}), frozenset({7}), 6)
    wp = lots.plan(store, tmp_path / "solo", gate=gate)
    text = "\n".join(lots.render(wp))
    assert wp.units["wi-use"].outside == [] and wp.as_dict()["unreleased"] == {"wi-use": {"wi-part": "motor #7"}}
    assert wp.lots[0].waits == "after wi-part (merged in motor #7, not in the pinned release)"
    assert "wi-part outside the wave" not in text and "not in the pinned release" in text
    gate = releasedeps.Gate("unreadable", "v1", "motor", error="git failed")
    wp = lots.plan(store, tmp_path / "solo", gate=gate)
    assert "are not checked (git failed)" in "\n".join(lots.render(wp)) and wp.as_dict()["gate"]["state"] == "unreadable"


def test_the_alerts_pass_says_what_it_could_not_read(brain, monkeypatch):
    now = datetime(2026, 11, 10, 9, tzinfo=timezone.utc)
    monkeypatch.setattr(alerts, "carries_engine", lambda p: p.name == "alpha")
    monkeypatch.setattr(releasedeps, "read", lambda root: releasedeps.Gate("unreadable", "v1", error="git failed"))
    (row,) = alerts.ready_rows(brain, now)["alpha"]
    assert row["key"] == "ready:not-read" and "git failed" in row["message"]
    monkeypatch.setattr(releasedeps, "read", lambda root: releasedeps.Gate("off", "v1", error="no clone here"))
    assert "alpha" not in alerts.ready_rows(brain, now)


def test_an_item_that_waits_on_a_project_that_is_not_here_is_unknown_not_closed(brain, tmp_path):
    """Its prerequisite's project renamed or not mounted: whether the item is free to start is not known here."""
    now = datetime(2026, 11, 10, 9, tzinfo=timezone.utc)
    beta, was = projects.load(brain)["beta"], {"level": "info", "message": "free to start", "source": "ready"}
    last = {f"ready:{i}": was for i in ("wi-beta-one", "wi-far", "wi-gone")}
    nodes = [*BETA, node("wi-far"), node("wi-gone", status="done")]
    write(tmp_path / "beta", nodes, [*BETA_EDGES, edge("wi-far", "wi-elsewhere"), edge("wi-gone", "wi-elsewhere")])

    def kept():
        rows = alerts.ready_rows(brain, now).get("beta") or []
        found, unread = alerts.read_project(beta, ready_rows=rows, last_open=last, now=now)
        return {a.key for a in found if a.source == "ready"} & set(last), unread
    assert kept()[0] == set()   # every project is here: an id in no store is brain check's to say
    (tmp_path / "kiosk").rmdir()
    held, unread = kept()
    assert held == {"ready:wi-far"} and "wi-elsewhere" in unread["ready"]   # one that is done waits on nothing


def test_the_alerts_pass_announces_it_once_at_info(brain, monkeypatch):
    now = datetime(2026, 11, 10, 9, tzinfo=timezone.utc)
    rows = alerts.ready_rows(brain, now)
    assert list(rows) == ["beta"] and rows["beta"][0]["key"] == "ready:wi-beta-three"
    beta = projects.load(brain)["beta"]
    (a,) = [x for x in alerts.of_project(beta, ready_rows=rows["beta"], now=now) if x.source == "ready"]
    assert (a.level, a.key) == ("info", "ready:wi-beta-three") and "after wi-beta-two" in a.message
    assert "ready" in alerts.SOURCES and not [x for x in alerts.of_project(beta, now=now) if x.source == "ready"]
    monkeypatch.delenv("BRAIN_PROJECTS")
    assert alerts.ready_rows(brain.parent / "beta", now) == {}   # no registry: nothing to read


def test_many_ready_items_are_counted_and_the_first_shown():
    rows = [{"id": f"wi-{k}", "title": "T", "priority": "", "day": "2026-11-09", "met": ["wi-a"]} for k in range(12)]
    out = ready.lines(rows)
    assert len(out) == 12 and out[-1] == "  and 2 more (--json: ready)" and ready.lines([]) == []
