"""wi-brain-hosted-project-plan: a project whose items live in another project's store (the registry's ``backlog: {in,
where}``) is planned from that store, filtered (brain.hosted): brain wave plan, propose, placements and next; brain
wave plan --open cuts lots for the open items that sit in no wave. Fixtures only: acme hosts shop, and kiosk is a
sub-project of shop (a slice of a slice)."""

import json
import os
from pathlib import Path

import pytest

from brain import cli, governor, hosted, projects, propose, quota, waves

SCHEMA = (
    "node_types: [WorkItem, Milestone]\n"
    "edge_types: [part_of, depends_on]\n"
    "statuses: [todo, doing, blocked, done, dropped, pending, reached]\n"
    "status_by_type:\n  WorkItem: [todo, doing, blocked, done, dropped]\n  Milestone: [pending, reached, dropped]\n")

NODES = """\
- {id: wave-s1, type: Milestone, status: pending, title: "Wave 1.0.0", props: {kind: wave, release: 1.0.0}}
- {id: wi-shop-a, type: WorkItem, status: todo, title: "shop.py: the basket", props: {repo: shop, priority: P1}}
- {id: wi-shop-b, type: WorkItem, status: todo, title: "views.py: the shelf", props: {module: M7, priority: P2}}
- {id: wi-shop-c, type: WorkItem, status: todo, title: "shop.py: the receipt", props: {repo: "acme, Shop"}}
- {id: wi-shop-dep, type: WorkItem, status: todo, title: "after the core: till.py", props: {repo: shop}}
- {id: wi-shop-waved, type: WorkItem, status: todo, title: "In the wave: shop.py", props: {repo: shop}}
- {id: wi-shop-done, type: WorkItem, status: done, title: "Done: shop.py", props: {repo: shop}}
- {id: wi-other-m70, type: WorkItem, status: todo, title: "Module 70: other.py", props: {module: M70}}
- {id: wi-acme-core, type: WorkItem, status: todo, title: "core.py", props: {repo: acme, priority: P1}}
- {id: wi-acme-waved, type: WorkItem, status: todo, title: "In the wave: core.py", props: {repo: acme}}
- {id: wi-acme-ask, type: WorkItem, status: todo, title: "ask.py", props: {repo: acme, priority_proposed: P2}}
"""

EDGES = """\
- {from: wi-shop-waved, to: wave-s1, type: part_of}
- {from: wi-acme-waved, to: wave-s1, type: part_of}
- {from: wi-shop-dep, to: wi-acme-core, type: depends_on}
"""

SHOP = "{in: acme, where: {any: [{repo: shop}, {module: M7}]}}"


@pytest.fixture
def reg(tmp_path, monkeypatch):
    """acme (a store), shop hosted in it, kiosk hosted in shop, orphan with neither a store nor a backlog."""
    store = tmp_path / "acme" / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (store / "edges.yaml").write_text("", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(NODES, encoding="utf-8", newline="\n")
    (store / "edges" / "work.yaml").write_text(EDGES, encoding="utf-8", newline="\n")
    for name in ("shop", "kiosk", "orphan"):
        (tmp_path / name).mkdir()
    f = tmp_path / "brain" / "projects.yaml"
    f.parent.mkdir()
    f.write_text(f"acme: {{root: ../acme}}\nshop: {{root: ../shop, backlog: {SHOP}}}\n"
                 "kiosk: {root: ../kiosk, parent: shop, backlog: {in: shop, where: {module: M7}}}\n"
                 "orphan: {root: ../orphan}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(f))
    monkeypatch.setattr(governor, "memory_info", lambda: {"committed": 40.0, "available_gb": 30.0})
    monkeypatch.setattr(quota, "load_status", lambda: {})
    return tmp_path


def _json(capsys, argv) -> dict:
    assert cli.main(argv) == 0
    return json.loads(capsys.readouterr().out)


def test_a_hosted_project_resolves_to_its_host_store_and_its_filter_at_any_depth(reg):
    shop = hosted.scope_of(projects.get("shop"))
    assert shop.store == reg / "acme" / "notes" / "graph" and shop.host == "acme" and shop.chain == ["shop", "acme"]
    assert shop.root == (reg / "acme").resolve() and shop.owner == "acme"
    nodes = waves.load(shop.store).nodes
    assert shop.ids(nodes) == {"wi-shop-a", "wi-shop-b", "wi-shop-c", "wi-shop-dep", "wi-shop-waved", "wi-shop-done"}
    kiosk = hosted.scope_of(projects.get("kiosk"))   # a slice of a slice: both filters hold
    assert kiosk.store == shop.store and kiosk.host == "acme" and kiosk.chain == ["kiosk", "shop", "acme"]
    assert kiosk.ids(nodes) == {"wi-shop-b"}
    assert kiosk.line() == ("scope: kiosk, in acme's store through shop, where all of any of repo shop, module M7, "
                            "module M7")
    own = hosted.scope_of(projects.get("acme"))
    assert own.where is None and not own.hosted and own.line() == ""


def test_a_clause_matches_whole_values_without_case_never_a_substring():
    node = {"props": {"repo": "acme, Shop", "module": ["M7", "B2"]}}
    assert hosted.matches(node, {"repo": "shop"}) and hosted.matches(node, {"module": "m7"})
    assert not hosted.matches(node, {"repo": "sho"}) and not hosted.matches({"props": {"module": "M70"}},
                                                                             {"module": "M7"})
    assert hosted.matches({"props": {"repos": "x,shop"}}, {"repo": ["y", "shop"]})
    assert hosted.matches(node, {"all": [{"repo": "acme"}, {"module": "B2"}]})
    assert not hosted.matches(node, {"all": [{"repo": "acme"}, {"module": "C1"}]})
    assert not hosted.matches(node, {"later": "x"}) and not hosted.matches(node, {"repo": "shop", "module": "M7"})


def test_wave_plan_open_cuts_lots_from_the_host_store_filtered(reg, capsys):
    """The acceptance case: brain --project shop wave plan --open, the lots of shop's open items in no wave."""
    data = _json(capsys, ["--project", "shop", "wave", "plan", "--open", "--no-merged", "--json"])
    units = {i for r in data["rounds"] for lot in r for i in lot["items"]}
    assert units == {"wi-shop-a", "wi-shop-b", "wi-shop-c", "wi-shop-dep"}   # in no wave, open, of shop's slice
    assert data["open"] is True and data["id"] == waves.OPEN_WAVE and data["slot"] == {}
    assert data["scope"]["host"] == "acme" and data["scope"]["chain"] == ["shop", "acme"]
    assert data["outside"] == {"wi-shop-dep": ["wi-acme-core"]}   # a prerequisite out of the slice is still read
    lot_of = {i: lot for r in data["rounds"] for lot in r for i in lot["items"]}
    assert lot_of["wi-shop-a"] is lot_of["wi-shop-c"]   # shop.py: the cutter is unchanged
    assert cli.main(["--project", "shop", "wave", "plan", "--open", "--no-merged"]) == 0
    text = capsys.readouterr().out
    assert text.startswith("Open items in no wave (--open, no release label): 4 open item(s)")
    assert "Scope: shop, in acme's store" in text and "where any of repo shop, module M7" in text


def test_where_narrows_the_slice_and_a_sub_project_plans_its_own(reg, capsys):
    data = _json(capsys, ["--project", "shop", "wave", "plan", "--open", "--no-merged", "--where", "module=M7",
                          "--json"])
    assert [lot["items"] for r in data["rounds"] for lot in r] == [["wi-shop-b"]]
    data = _json(capsys, ["--project", "kiosk", "wave", "plan", "--open", "--no-merged", "--json"])
    assert [lot["items"] for r in data["rounds"] for lot in r] == [["wi-shop-b"]]
    data = _json(capsys, ["--project", "acme", "wave", "plan", "--open", "--no-merged", "--where", "repo=acme",
                          "--json"])   # a project's own store narrowed too
    assert {i for r in data["rounds"] for lot in r for i in lot["items"]} == {"wi-acme-core", "wi-acme-ask",
                                                                             "wi-shop-c"}
    with pytest.raises(SystemExit) as exc:
        cli.main(["--project", "shop", "wave", "plan", "--open", "--where", "theme=x"])
    assert exc.value.code == 2 and "--where 'theme=x'" in capsys.readouterr().err


def test_a_hosted_project_plans_its_slice_of_the_host_wave_and_names_it_in_next(reg, capsys):
    data = _json(capsys, ["--project", "shop", "wave", "plan", "--no-merged", "--json"])
    assert data["id"] == "wave-s1" and not data["open"]
    assert {i for r in data["rounds"] for lot in r for i in lot["items"]} == {"wi-shop-waved"}
    nxt = _json(capsys, ["--project", "shop", "next", "--json"])
    assert nxt["scope"]["host"] == "acme"
    assert [r["id"] for r in nxt["current"]["startable"]] == ["wi-shop-waved"]   # acme's waved item left out
    assert "wi-acme-ask" not in {r["id"] for r in nxt["proposals"]}   # the lane is the slice's too
    assert "wi-acme-ask" in {r["id"] for r in _json(capsys, ["--project", "acme", "next", "--json"])["proposals"]}
    assert cli.main(["--project", "kiosk", "next"]) == 0   # nothing of kiosk in the wave: its open lots instead
    text = capsys.readouterr().out
    assert text.splitlines()[0].startswith("scope: kiosk, in acme's store")
    assert "Lots (brain wave plan --open): 1 lot(s)" in text and "wi-shop-b" in text


def test_propose_and_placements_read_the_slice_alone(reg, capsys):
    prop = _json(capsys, ["--project", "shop", "wave", "propose", "--waves", "1", "--no-merged", "--json"])
    drafted = {r["id"] for w in prop["waves"] for r in w["items"]}
    named = drafted | {r["id"] for r in prop["out"]}
    assert named and named <= {"wi-shop-a", "wi-shop-b", "wi-shop-c", "wi-shop-dep", "wi-shop-waved"}
    assert "a hosted slice" in prop["capacity"]["basis"]   # the host's waves never measured shop's throughput
    pls = _json(capsys, ["--project", "shop", "wave", "placements", "--all", "--json"])
    assert {r["id"] for r in pls["items"]} <= {"wi-shop-a", "wi-shop-b", "wi-shop-c", "wi-shop-dep",
                                               "wi-shop-waved"}
    assert cli.main(["--project", "shop", "wave", "placements", "wi-acme-core"]) == 1   # not an item of shop's slice
    assert "not a work item: wi-acme-core" in capsys.readouterr().err


def test_a_store_with_no_wave_is_drafted_from_the_first_place(reg, capsys):
    store = reg / "acme" / "notes" / "graph"
    text = (store / "nodes" / "work.yaml").read_text(encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text("\n".join(x for x in text.splitlines() if "wave-s1," not in x),
                                               encoding="utf-8")
    (store / "edges" / "work.yaml").write_text("- {from: wi-shop-dep, to: wi-acme-core, type: depends_on}\n",
                                               encoding="utf-8")
    prop = _json(capsys, ["--project", "shop", "wave", "propose", "--waves", "1", "--no-merged", "--json"])
    assert prop["from"] == "" and [w["id"] for w in prop["waves"]] == ["wave-s1"]
    assert cli.main(["--project", "shop", "wave", "plan", "--no-merged"]) == 1
    assert "--open plans the open items in no wave" in capsys.readouterr().err


def test_a_project_without_a_backlog_plans_its_own_store_as_before(reg, capsys, tmp_path, monkeypatch):
    """No refusal for a project that declares no backlog: a missing store reads as an empty one, as before (the clean
    refusal of a project with neither comes with the resolver everywhere)."""
    assert cli.main(["--project", "orphan", "wave", "plan"]) == 1
    assert "no open wave in" in capsys.readouterr().err
    assert cli.main(["--project", "orphan", "next"]) == 0
    assert capsys.readouterr().out.startswith("No open wave")
    bare = tmp_path / "bare"   # an unregistered folder: the default project
    bare.mkdir()
    monkeypatch.chdir(bare)
    assert cli.main(["--root", str(bare), "next"]) == 0


def test_the_wave_commands_that_act_on_whole_waves_refuse_a_hosted_project_and_name_its_last_host(reg, capsys):
    for argv in (["wave", "add"], ["wave", "check", "1.0.0"], ["wave", "close", "1.0.0"], ["wave", "rename", "x"],
                 ["wave", "import"], ["wave", "retro", "wave-s1"], ["wave", "close-merged", "1.0.0"]):
        assert cli.main(["--project", "kiosk", *argv]) == 2, argv
        err = capsys.readouterr().err   # kiosk's backlog names shop; the waves are acme's, the chain's last host
        assert "project kiosk is hosted in acme's store" in err and "(--project acme)" in err, argv
    store = reg / "acme" / "notes" / "graph"   # --store lifts the refusal: the store named is read as it is
    assert cli.main(["--project", "shop", "--store", str(store), "wave", "check", "1.0.0"]) != 2


def test_store_keeps_a_hosted_projects_filter_and_where_stays_within_the_slice(reg, capsys):
    store = reg / "acme" / "notes" / "graph"
    data = _json(capsys, ["--project", "shop", "--store", str(store), "wave", "plan", "--open", "--no-merged",
                          "--json"])
    assert {i for r in data["rounds"] for lot in r for i in lot["items"]} == {"wi-shop-a", "wi-shop-b", "wi-shop-c",
                                                                             "wi-shop-dep"}
    data = _json(capsys, ["--project", "shop", "wave", "plan", "--open", "--no-merged", "--where", "repo=acme",
                          "--json"])   # acme's own items are not shop's: the slice's filter holds with --where
    assert {i for r in data["rounds"] for lot in r for i in lot["items"]} == {"wi-shop-c"}
    assert hosted.where_of(["repo=a,b", "module=M7"]) == {"all": [{"repo": ["a", "b"]}, {"module": "M7"}]}
    assert hosted.where_of(None) is None and hosted.where_of(["repo=a"]) == {"repo": "a"}
    for bad in ("repo", "repo=", "theme=x", "=a"):
        with pytest.raises(hosted.HostedError):
            hosted.where_of([bad])


def test_open_reads_the_merges_since_the_current_release_and_counts_them_done(reg, monkeypatch):
    from types import SimpleNamespace

    from brain import closemerged, lots
    read = []

    def overlay(pl, repos, version, kinds=None):
        read.append(version)
        return closemerged.Plan(version, "", to_close={"wi-shop-a": [SimpleNamespace(ref="shop #1")]})
    monkeypatch.setattr(closemerged, "overlay", overlay)
    shop = hosted.scope_of(projects.get("shop"))
    wp = lots.plan(shop.store, shop.root, "", "shop", repos=[("shop", reg / "shop")], scope=shop, open_=True)
    assert read == ["1.0.0"]   # the current wave's release: what merged since its last tag
    assert "wi-shop-a" not in wp.units and wp.merged["items"] == {"wi-shop-a": ["shop #1"]}
    assert set(wp.units) == {"wi-shop-b", "wi-shop-c", "wi-shop-dep"}   # read again once the merged one is done
    assert wp.carried == {} and wp.starvation == {} and wp.slot == {}   # no places to fill


def test_open_and_a_wave_together_or_a_store_that_holds_its_id_are_refused(reg, capsys):
    assert cli.main(["--project", "shop", "wave", "plan", "1.0.0", "--open"]) == 2
    assert "a wave or --open, not both" in capsys.readouterr().err
    work = reg / "acme" / "notes" / "graph" / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8") + "- {id: wave-open, type: Milestone, status: pending, title: X, "
                    "props: {kind: wave, release: 2.0.0}}\n", encoding="utf-8")
    assert cli.main(["--project", "shop", "wave", "plan", "--open", "--no-merged"]) == 1
    assert "the store holds a node wave-open" in capsys.readouterr().err


def test_a_slice_reads_its_hosts_config_and_its_review_debts_alone(reg, capsys, monkeypatch):
    monkeypatch.delenv("BRAIN_CONFIG", raising=False)   # the config.json found from the root read, not the suite's
    (reg / "acme" / "config.json").write_text(json.dumps({"wave_plan": {"max_items": 1}}), encoding="utf-8")
    data = _json(capsys, ["--project", "shop", "wave", "plan", "--open", "--no-merged", "--json"])
    assert data["ceiling"]["items"] == 1   # the host's config.json, not the slice's root (it has none)
    work = reg / "acme" / "notes" / "graph" / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8")
                    + "- {id: wi-acme-owed, type: WorkItem, status: done, title: owed, props: {repo: acme, "
                    "review_owed: 'acme #9'}}\n- {id: wi-shop-owed, type: WorkItem, status: done, title: owed, "
                    "props: {repo: shop, review_owed: 'shop #8'}}\n", encoding="utf-8")
    assert [r["item"] for r in _json(capsys, ["--project", "shop", "next", "--json"])["review_owed"]] == ["wi-shop-owed"]
    assert {r["item"] for r in _json(capsys, ["--project", "acme", "next", "--json"])["review_owed"]} == {
        "wi-acme-owed", "wi-shop-owed"}


def test_next_on_a_slice_with_nothing_in_the_hosts_wave_points_at_the_host_and_reads_the_open_merges(reg, capsys,
                                                                                                    monkeypatch):
    from brain import closemerged
    read = []
    monkeypatch.setattr(closemerged, "overlay", lambda pl, repos, version, kinds=None: read.append(
        (version, waves.OPEN_WAVE in pl.members)) or closemerged.Plan(version, ""))
    assert cli.main(["--project", "kiosk", "next"]) == 0
    text = capsys.readouterr().out
    assert "nothing of this slice open: the wave is acme's (brain --project acme next)" in text
    assert "brain wave close" not in text
    assert (("1.0.0", True)) in read   # its open lots read their merges as brain wave plan --open does


def test_a_slice_item_keeps_its_placement_and_its_prerequisites_among_its_hosts_items(reg, capsys):
    """A slice item after a host item, or depending on one the host placed in a wave, keeps that constraint."""
    store = reg / "acme" / "notes" / "graph"
    work = store / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8")
                    + "- {id: wave-s2, type: Milestone, status: pending, title: Wave 1.0.1, props: {kind: wave}}\n"
                    "- {id: wi-shop-later, type: WorkItem, status: todo, title: later.py, props: {repo: shop, "
                    "place: 'after wi-acme-waved'}}\n", encoding="utf-8")
    pls = _json(capsys, ["--project", "shop", "wave", "placements", "wi-shop-later", "--json"])
    assert not any("names no item" in n for r in pls["items"] for n in r.get("notes", []))
    assert pls["items"][0]["status"] != "unparsed"
    prop = _json(capsys, ["--project", "shop", "wave", "propose", "--from", "wave-s1", "--waves", "2", "--no-merged",
                          "--json"])
    at = {r["id"]: w["id"] for w in prop["waves"] for r in w["items"]}
    out = {r["id"]: r["why"] for r in prop["out"]}
    # wi-acme-core is in no wave: its dependant waits; wi-acme-waved is in wave-s1, before the drafted waves
    assert "wi-shop-dep" in out and "wi-acme-core" in out["wi-shop-dep"]
    assert at.get("wi-shop-later") in ("wave-s2", "wave-s3"), out.get("wi-shop-later")
    edges = store / "edges" / "work.yaml"
    edges.write_text(edges.read_text(encoding="utf-8") + "- {from: wi-acme-core, to: wave-s2, type: part_of}\n",
                     encoding="utf-8")
    prop = _json(capsys, ["--project", "shop", "wave", "propose", "--from", "wave-s1", "--waves", "2", "--no-merged",
                          "--json"])
    at = {r["id"]: w["id"] for w in prop["waves"] for r in w["items"]}
    assert at.get("wi-shop-dep") in ("wave-s2", "wave-s3")   # after the host's item placed in wave-s2, never out
    assert "wi-acme-core" not in at   # the host's item is the host's: never drafted for the slice
    assert not prop["checks"]


def test_the_registry_check_resolves_the_host_chains_and_refuses_a_hosted_project_at_a_shared_root(reg):
    f = reg / "brain" / "projects.yaml"
    for name in "abe":
        (reg / name).mkdir()
    f.write_text("acme: {root: ../acme}\n"
                 "a: {root: ../a, backlog: {in: b, where: {repo: x}}}\n"
                 "b: {root: ../b, backlog: {in: a, where: {repo: x}}}\n"
                 "e: {root: ../e, backlog: {in: acmee, where: {repo: shop}}}\n", encoding="utf-8")
    errors = projects.check()
    assert any("come back on a" in e for e in errors) and any("'acmee' is not a loaded project" in e for e in errors)
    for text in ("acme: {root: ../acme}\nshop: {root: ../acme, journal: s/j.md, decisions: s/d.md, backlog: "
                 f"{SHOP}}}\n", f"shop: {{root: ../acme, backlog: {SHOP}}}\nacme: {{root: ../acme}}\n"):
        f.write_text(text, encoding="utf-8")   # a hosted project shares no root, whichever is registered first
        assert any("a hosted project has a root of its own" in e for e in projects.check()), text
        assert list(projects.load()) == ["acme"], text   # never loaded beside its host; the host never refused
        assert projects.for_root(reg / "acme").name == "acme", text


def test_the_registry_check_refuses_a_bad_entry_and_reads_a_later_clause_as_a_note(reg, monkeypatch):
    f = reg / "brain" / "projects.yaml"
    assert projects.check() == []
    assert "backlog" in projects.KEYS and projects.get("shop").backlog["in"] == "acme"
    f.write_text("acme: {root: ../acme}\n"
                 "shop: {root: ../shop, backlog: {in: acme, where: {realizes: M7}}}\n"
                 "kiosk: {root: ../kiosk, stores: [notes/graph], backlog: {in: acme, where: {repo: k}}}\n"
                 "bare: {root: ../orphan, backlog: {in: acme}}\n"
                 "odd: {root: ../a, backlog: {in: acme, where: {repo: a}, filter: x}}\n"
                 "pair: {root: ../b, backlog: {in: acme, where: {repo: a, module: b}}}\n", encoding="utf-8")
    errors = projects.check()
    assert any("project shop: backlog.where: unknown clause 'realizes'" in e for e in errors)   # strict, as in CI
    assert "project kiosk: stores and backlog: a hosted project's items live in its host's store: give it one of them" \
        in errors
    assert any(e.startswith("project bare: backlog.where is required") for e in errors)
    assert any(e.startswith("project odd: backlog: unknown key(s) filter") for e in errors)
    assert any(e.startswith("project pair: backlog.where: a clause is a mapping of one key") for e in errors)
    monkeypatch.setenv("BRAIN_STRICT", "0")   # read mode: a later engine's clause is a note, the project still refused
    assert not any("realizes" in e for e in projects.check())
    with pytest.raises(hosted.HostedError, match="unknown clause 'realizes'"):
        hosted.scope_of(projects.get("shop"))


def test_the_resolver_reads_aliases_stores_and_repos_and_refuses_a_chain_it_cannot_end(reg):
    f = reg / "brain" / "projects.yaml"
    for name in "abcdef":
        (reg / name).mkdir()
    f.write_text("acme: {root: ../acme, aliases: [acme-old]}\n"
                 "shop: {root: ../shop, backlog: {in: acme-old, where: {repo: shop}}}\n"
                 "a: {root: ../a, backlog: {in: b, where: {repo: x}}}\n"
                 "b: {root: ../b, backlog: {in: a, where: {repo: x}}}\n"
                 "c: {root: ../c, backlog: {in: acme:notes/graph, where: {repo: shop}}}\n"
                 "d: {root: ../d, backlog: {in: acme:notes/other, where: {repo: shop}}}\n"
                 "e: {root: ../e, backlog: {in: shop:notes/graph, where: {repo: shop}}}\n"
                 "f: {root: ../f, backlog: {in: orphan, where: {repo: shop}}}\n"
                 "orphan: {root: ../orphan}\n", encoding="utf-8")
    shop = hosted.scope_of(projects.get("shop"))   # an alias names the host
    assert shop.host == "acme" and [r.path for r in shop.repos] == [(reg / "shop").resolve(), (reg / "acme").resolve()]
    with pytest.raises(hosted.HostedError, match="come back on a"):
        hosted.scope_of(projects.get("a"))
    c = hosted.scope_of(projects.get("c"))   # <project>:<store>: one of its stores
    assert c.host == "acme" and c.store.name == "graph"
    with pytest.raises(hosted.HostedError, match="not one of acme's stores"):
        hosted.scope_of(projects.get("d"))
    with pytest.raises(hosted.HostedError, match="shop is hosted itself"):
        hosted.scope_of(projects.get("e"))
    with pytest.raises(hosted.HostedError, match="its host orphan has no graph store"):
        hosted.scope_of(projects.get("f"))


def test_a_slice_reads_its_hosts_root_and_claims_in_next_and_wave_plan(reg, capsys, monkeypatch):
    from brain import planclaims
    read = []
    real = planclaims.read

    def spy(root, store, project, **kw):
        read.append((root, project))
        return real(root, store, project, **kw)
    monkeypatch.setattr(planclaims, "read", spy)
    assert cli.main(["--project", "shop", "next"]) == 0
    assert cli.main(["--project", "shop", "wave", "plan", "--open", "--no-merged"]) == 0
    capsys.readouterr()
    acme = (reg / "acme").resolve()
    assert read == [(acme, "acme"), (acme, "acme")]   # the host's root and the host's claims, not the slice's


def test_a_slices_merged_items_are_its_own_and_closed_by_hand(reg, monkeypatch):
    from types import SimpleNamespace

    from brain import closemerged, lots

    def overlay(pl, repos, version, kinds=None):
        ov = closemerged.Plan(version, "", to_close={"wi-acme-waved": [SimpleNamespace(ref="acme #2")],
                                                      "wi-shop-c": [SimpleNamespace(ref="s #3")]})
        ov.kept = {"wi-acme-core": "left: a step after the pin"}
        return ov
    monkeypatch.setattr(closemerged, "overlay", overlay)
    shop = hosted.scope_of(projects.get("shop"))
    wp = lots.plan(shop.store, shop.root, "", "shop", repos=[("shop", reg / "shop")], scope=shop, open_=True)
    assert wp.merged["items"] == {"wi-shop-c": ["s #3"]} and wp.merged["outside"] == {}   # acme's are not listed
    assert wp.merged["kept_outside"] == {}
    assert "brain item close each (a slice of the store" in "\n".join(lots.render(wp))   # never close-merged --write
    own = lots.plan(shop.store, shop.root, "", "acme", repos=[("acme", reg / "acme")])   # the whole store lists all
    assert own.merged["outside"] == {"wi-shop-c": ["s #3"]} and own.merged["kept_outside"] == {
        "wi-acme-core": "left: a step after the pin"}
    prop = propose.propose(shop.store, shop.root, 1, "", [("shop", reg / "shop")], scope=shop)
    assert prop.merged == ["wi-shop-c"]   # the slice's own merged item alone


def test_next_on_a_slice_when_its_host_has_no_open_wave_and_open_reads_the_shipped_release(reg, capsys, monkeypatch):
    from brain import closemerged, lots
    work = reg / "acme" / "notes" / "graph" / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8").replace(
        'status: pending, title: "Wave 1.0.0", props: {kind: wave, release: 1.0.0}',
        'status: reached, title: "Wave 1.0.0", props: {kind: wave, release: 1.0.0, shipped_as: 1.1.0}')
        + '- {id: wave-s2, type: Milestone, status: reached, title: "Wave 1.1.1", props: {kind: wave, '
        'shipped_as: 1.2.0}}\n', encoding="utf-8")
    assert cli.main(["--project", "shop", "next"]) == 0
    assert "No open wave in acme's store: its waves are acme's (brain --project acme next)" in capsys.readouterr().out
    read = []

    def overlay(pl, repos, version, kinds=None):
        read.append(version)
        return closemerged.Plan(version, "")
    monkeypatch.setattr(closemerged, "overlay", overlay)
    shop = hosted.scope_of(projects.get("shop"))
    lots.plan(shop.store, shop.root, "", "shop", repos=[("shop", reg / "shop")], scope=shop, open_=True)
    assert read == ["1.2.0"]   # no pending wave: the release the last live wave shipped as, not the first's


def test_next_says_to_close_a_slices_merged_items_by_hand(reg, capsys, monkeypatch):
    from types import SimpleNamespace

    from brain import closemerged

    def overlay(pl, repos, version, kinds=None):
        return closemerged.Plan(version, "", to_close={"wi-shop-waved": [SimpleNamespace(ref="shop #4")]})
    monkeypatch.setattr(closemerged, "overlay", overlay)
    assert cli.main(["--project", "shop", "next"]) == 0
    text = capsys.readouterr().out
    assert "merged, to close (1), counted done: wi-shop-waved (brain item close each (a slice of the store" in text
    assert "close-merged 1.0.0 --write)" not in text


def _in_lots(plan: dict) -> set[str]:
    return {i for lots in plan["rounds"] for lot in lots for i in lot["items"]}


def _merge(monkeypatch, *items: str) -> None:
    """A merged PR per item, read in every repo (brain.closemerged's mapping itself is not stubbed)."""
    from brain import closemerged
    prs = [closemerged.MergedPR("shop", n, f"{i}: its part", "", "2026-12-01", [f"changes/{i}.md"])
           for n, i in enumerate(items, 1)]
    monkeypatch.setattr(closemerged, "_read_repo", lambda *a: (True, prs, "v0..main"))


@pytest.mark.parametrize("ref", ["acme", "acme:notes/graph"])
@pytest.mark.parametrize("host, own, life", [("life", "software", True), ("software", "life", False)])
def test_a_merged_item_hosted_by_a_life_project_stays_open_to_its_owner(reg, capsys, monkeypatch, host, own, life, ref):
    """The host's lifecycle types the items of its store, a slice's too, as its brain wave close-merged reads them: a
    merged item of a life host stays open in every plan of the slice; the hosted project's own lifecycle decides
    nothing there."""
    (reg / "brain" / "projects.yaml").write_text(
        f"acme: {{root: ../acme, lifecycle: {{typologies: [{host}]}}}}\n"
        f"shop: {{root: ../shop, lifecycle: {{typologies: [{own}]}}, backlog: {{in: '{ref}', where: {{any: [{{repo: "
        "shop}, {module: M7}]}}}\n", encoding="utf-8")
    _merge(monkeypatch, "wi-shop-a", "wi-shop-waved", "wi-acme-core")
    mine = {"wi-shop-a", "wi-shop-waved"}
    writer = _json(capsys, ["--project", "acme", "wave", "close-merged", "1.0.0", "--json"])
    assert mine | {"wi-acme-core"} <= set(writer["owner"] if life else writer["close"])   # what the host would close
    shop = ["--project", "shop"]
    wp = _json(capsys, [*shop, "wave", "plan", "--open", "--json"])
    listed = [*shop, "--store", str(reg / "acme" / "notes" / "graph"), "wave", "plan", "--open", "--json"]
    for data in (wp, _json(capsys, listed)):   # the host's store named by --store: the same slice, typed the same way
        merged = data["merged"]
        assert set(merged["owner"]) == (mine if life else set())   # the slice's alone: the host's is not listed
        assert set(merged["items"]) == (set() if life else {"wi-shop-a"})
        assert ("wi-shop-a" in _in_lots(data)) is life
    nxt = _json(capsys, [*shop, "next", "--json"])
    assert nxt["errors"] == [] and set(nxt["merged"]["owner"]) == (mine if life else set())
    assert set(nxt["merged"]["items"]) == (set() if life else {"wi-shop-waved"})
    prop = _json(capsys, [*shop, "wave", "propose", "--from", "wave-s1", "--waves", "1", "--json"])
    assert prop["merged"] == ([] if life else sorted(mine))


def test_next_types_the_open_items_merges_of_a_slice_the_current_wave_does_not_hold(reg, capsys, monkeypatch):
    """kiosk (a slice of a slice, two hosts up) has no item in acme's wave: brain next cuts its open items' lots with
    acme's lifecycle, two levels up, as brain wave plan --open does."""
    f = reg / "brain" / "projects.yaml"
    text = f.read_text(encoding="utf-8")
    _merge(monkeypatch, "wi-shop-b")
    kiosk = ["--project", "kiosk", "next", "--json"]
    assert set(_json(capsys, kiosk)["lots"]["merged"]["items"]) == {"wi-shop-b"}
    f.write_text("acme: {root: ../acme, lifecycle: {typologies: [life]}}\n" + text.split("\n", 1)[1], encoding="utf-8")
    said = _json(capsys, kiosk)["lots"]
    assert set(said["merged"]["owner"]) == {"wi-shop-b"} and "wi-shop-b" in _in_lots(said)


def test_a_slices_items_are_typed_by_its_hosts_config_with_or_without_store(reg, capsys, monkeypatch):
    """A sub-profile of life only the host's config.json declares: every plan of the slice leaves such a merged item to
    its owner, as the host's close-merged does, --store naming the host's store (a link to it too) or not."""
    monkeypatch.delenv("BRAIN_CONFIG", raising=False)   # the config.json found from the root read, not the suite's
    (reg / "acme" / "config.json").write_text(json.dumps(
        {"v": 1, "typologies": {"health": {"en": "Health", "parent": "life"}}}), encoding="utf-8")
    (reg / "acme2").mkdir()
    (reg / "acme2" / "config.json").write_bytes((reg / "acme" / "config.json").read_bytes())
    roots = ["acme", "acme2"]
    try:
        (reg / "acme2" / "notes").symlink_to(reg / "acme" / "notes", target_is_directory=True)
    except OSError:   # Windows without the right to make a link
        roots = ["acme"]
    mine = {"wi-shop-a", "wi-shop-waved"}
    _merge(monkeypatch, *sorted(mine))
    for root in roots:
        (reg / "brain" / "projects.yaml").write_text(
            f"acme: {{root: ../{root}, lifecycle: {{typologies: [health]}}}}\nshop: {{root: ../shop, backlog: {SHOP}}}\n"
            "kiosk: {root: ../kiosk, backlog: {in: shop, where: {module: M7}}}\n", encoding="utf-8")
        store = ["--store", str(reg / root / "notes" / "graph")]
        assert mine == set(_json(capsys, ["--project", "acme", "wave", "close-merged", "1.0.0", "--json"])["owner"])
        for named in ([], store):
            base = ["--project", "shop", *named]
            assert set(_json(capsys, [*base, "wave", "plan", "--open", "--json"])["merged"]["owner"]) == mine
            assert set(_json(capsys, [*base, "next", "--json"])["merged"]["owner"]) == mine
            assert _json(capsys, [*base, "wave", "propose", "--from", "wave-s1", "--json"])["merged"] == []
            data = _json(capsys, ["--project", "kiosk", *named, "next", "--json"])   # nothing of it in the wave
            assert data["host"] == "acme" and "wi-shop-b" in _in_lots(data["lots"])


def test_a_slice_says_whose_repos_were_not_read_and_reads_the_others(reg, capsys, monkeypatch):
    (reg / "brain" / "projects.yaml").write_text(
        f"acme: {{root: ../acme}}\nshop: {{root: ../shop, repos: [4], backlog: {SHOP}}}\n", encoding="utf-8")
    _merge(monkeypatch, "wi-shop-waved")
    data = _json(capsys, ["--project", "shop", "next", "--json"])
    assert set(data["merged"]["items"]) == {"wi-shop-waved"}   # merged in acme's repo, read all the same
    (error,) = data["errors"]
    assert "project shop: repos[0]" in error and error.endswith("what merged there counts open")


@pytest.mark.parametrize("ref", ["acme", "acme:notes/graph"])
def test_a_slice_says_the_bad_repos_of_its_chain_and_an_unreadable_catalog(reg, capsys, monkeypatch, ref):
    """What brain next says of a project's own repos and catalog (errors, stderr) it says of a slice's: its merged items
    count open, told from nothing merged, with a wave pending or none."""
    from brain import typologies
    f = reg / "brain" / "projects.yaml"
    f.write_text("acme: {root: ../acme, repos: [3]}\n"
                 f"shop: {{root: ../shop, repos: [4], backlog: {{in: '{ref}', where: {{repo: shop}}}}}}\n",
                 encoding="utf-8")
    assert cli.main(["--project", "shop", "next", "--json"]) == 0
    out, err = capsys.readouterr()
    errors = json.loads(out)["errors"]
    assert ["project shop: repos[0]" in errors[0], "project acme: repos[0]" in errors[1]] == [True, True]
    assert len(errors) == 2 and all(f"brain next: {e}" in err for e in errors)
    assert cli.main(["--project", "shop", "wave", "plan", "--open", "--json"]) == 0
    err = capsys.readouterr().err
    assert "brain: project shop: repos[0]" in err and "brain: project acme: repos[0]" in err

    def broken(cfg=None):
        raise typologies.CatalogError("typologies.yaml: not readable")
    monkeypatch.setattr(typologies, "load", broken)
    f.write_text(f"acme: {{root: ../acme}}\nshop: {{root: ../shop, backlog: {SHOP}}}\n", encoding="utf-8")
    _merge(monkeypatch, "wi-shop-a", "wi-shop-waved")
    work = reg / "acme" / "notes" / "graph" / "nodes" / "work.yaml"
    pending = work.read_text(encoding="utf-8")
    for text in (pending, pending.replace("status: pending", "status: reached")):
        work.write_text(text, encoding="utf-8")
        data = _json(capsys, ["--project", "shop", "next", "--json"])
        assert data["merged"] is None
        assert data["errors"] == ["the merged items could not be read (typologies.yaml: not readable): they count open"]
        assert data["lots"]["merged"] == {} and _in_lots(data["lots"])
    assert cli.main(["--project", "shop", "wave", "plan", "--open"]) == 1
    assert "brain wave plan: typologies.yaml: not readable" in capsys.readouterr().err


def test_a_production_checkout_on_another_drive_ends_no_planning_command_in_a_traceback(reg, capsys, monkeypatch):
    """On Windows no relative path leads from a root on C: to a checkout on D:, and os.path.relpath raises: a command
    that reads no repo plans as before, brain wave plan and propose stop with the reason, brain next goes on with it."""
    relpath = os.path.relpath

    def drives(path, *start):
        if Path(path).name == "prod":
            raise ValueError("path is on mount 'D:', start on mount 'C:'")
        return relpath(path, *start)
    monkeypatch.setattr(os.path, "relpath", drives)
    (reg / "brain" / "projects.yaml").write_text(
        f"acme: {{root: ../acme, production: ../prod}}\nshop: {{root: ../shop, backlog: {SHOP}}}\n", encoding="utf-8")
    acme, shop = ["--project", "acme"], ["--project", "shop"]
    for argv in ([*acme, "wave", "placements"], [*acme, "wave", "propose", "--waves", "1", "--no-merged"],
                 [*shop, "wave", "placements"], [*shop, "wave", "propose", "--waves", "1", "--no-merged"]):
        assert cli.main(argv) == 0, argv
        assert "mount" not in capsys.readouterr().err, argv
    for argv in (["wave", "plan"], ["wave", "propose", "--waves", "1"]):
        assert cli.main([*acme, *argv]) == 1
        assert f"brain {' '.join(argv[:2])}: path is on mount 'D:'" in capsys.readouterr().err
        assert cli.main([*shop, *argv]) == 0   # its own repo is read
        assert "brain: project acme: path is on mount 'D:'" in capsys.readouterr().err
    assert _json(capsys, [*acme, "next", "--json"])["errors"] == [
        "the merged items could not be read (path is on mount 'D:', start on mount 'C:'): they count open"]
    (error,) = _json(capsys, [*shop, "next", "--json"])["errors"]
    assert "(project acme: path is on mount 'D:'" in error
    work = reg / "acme" / "notes" / "graph" / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8").replace("status: pending", "status: reached"), encoding="utf-8")
    assert _json(capsys, [*acme, "next", "--json"])["errors"] == []   # no wave pending: no repo read


def test_store_naming_another_store_plans_that_one_with_the_slices_filter(reg, capsys):
    other = reg / "second" / "graph"
    (other / "nodes").mkdir(parents=True)
    (other / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (other / "edges.yaml").write_text("", encoding="utf-8")
    (other / "nodes" / "work.yaml").write_text(
        "- {id: wi-second-shop, type: WorkItem, status: todo, title: second.py, props: {repo: shop}}\n"
        "- {id: wi-second-acme, type: WorkItem, status: todo, title: core.py, props: {repo: acme}}\n", encoding="utf-8")
    data = _json(capsys, ["--project", "shop", "--store", str(other), "wave", "plan", "--open", "--no-merged", "--json"])
    assert _in_lots(data) == {"wi-second-shop"}
    assert data["scope"]["store"] == other.resolve().as_posix() and data["scope"]["host"] == ""   # not its host's


def test_where_narrows_a_slice_and_keeps_what_types_it_and_what_was_not_read(reg, capsys, monkeypatch):
    """--where changes the filter alone, --store naming the host's store or not: the slice's items stay a life host's
    own to close, and the repos not read are still said."""
    (reg / "brain" / "projects.yaml").write_text(
        "acme: {root: ../acme, lifecycle: {typologies: [life]}}\n"
        f"shop: {{root: ../shop, repos: [4], backlog: {SHOP}}}\n", encoding="utf-8")
    _merge(monkeypatch, "wi-shop-a", "wi-shop-b")
    for named in ([], ["--store", str(reg / "acme" / "notes" / "graph")]):
        assert cli.main(["--project", "shop", *named, "wave", "plan", "--open", "--where", "module=M7", "--json"]) == 0
        out, err = capsys.readouterr()
        data = json.loads(out)
        assert _in_lots(data) == {"wi-shop-b"} and set(data["merged"]["owner"]) == {"wi-shop-b"}
        assert err.count("brain: project shop: repos[0]") == 1


@pytest.mark.parametrize("own, life", [("life", True), ("software", False)])
def test_a_projects_own_store_named_by_store_keeps_its_lifecycle(reg, capsys, monkeypatch, own, life):
    (reg / "brain" / "projects.yaml").write_text(
        f"acme: {{root: ../acme, lifecycle: {{typologies: [{own}]}}}}\n", encoding="utf-8")
    _merge(monkeypatch, "wi-acme-waved")
    for named in ([], ["--store", str(reg / "acme" / "notes" / "graph")]):
        merged = _json(capsys, ["--project", "acme", *named, "wave", "plan", "--json"])["merged"]
        assert (set(merged["owner"]), set(merged["items"])) == (
            ({"wi-acme-waved"}, set()) if life else (set(), {"wi-acme-waved"}))


def test_a_bad_repos_entry_of_an_ordinary_project_is_said_once(reg, capsys):
    (reg / "brain" / "projects.yaml").write_text("acme: {root: ../acme, repos: [3]}\n", encoding="utf-8")
    for argv in (["wave", "plan"], ["wave", "propose", "--waves", "1"], ["next"]):
        assert cli.main(["--project", "acme", *argv]) == 0
        assert capsys.readouterr().err.count("project acme: repos[0]") == 1, argv


@pytest.mark.parametrize("skip, why", [("access: wirte", "access is read or write"), ("access: read", "read only"),
                                       ("status: archived", "archived")])
@pytest.mark.parametrize("beside", [True, False])
def test_the_store_of_a_skipped_hosted_entry_is_refused(reg, skip, why, beside):
    """At its root, --store naming what a skipped hosted entry lists never runs as another project, nor with the
    defaults of none."""
    (reg / "brain" / "projects.yaml").write_text(
        f"acme: {{root: ../acme}}\nshop: {{root: ../shop, {skip}, stores: [s/graph], backlog: {SHOP}}}\n"
        + ("plain: {root: ../shop}\n" if beside else ""), encoding="utf-8")
    root = reg / "shop"
    with pytest.raises(SystemExit, match=why):
        projects.lister(root / "s" / "graph", root)
    if beside:   # the valid project there still runs its own store
        assert projects.lister(root / "notes" / "graph", root).name == "plain"


def test_a_skipped_hosted_entry_holds_no_root_and_a_null_backlog_is_none(reg):
    f = reg / "brain" / "projects.yaml"
    f.write_text("acme: {root: ../acme}\n"
                 "shop: {root: ../shop, access: wirte, backlog: {in: acme, where: {repo: shop}}}\n"
                 "plain: {root: ../shop}\n", encoding="utf-8")
    assert list(projects.load()) == ["acme", "plain"]   # an access typo never hands a hosted entry plain's root
    f.write_text("acme: {root: ../acme}\n"
                 "nul: {root: ../acme, backlog: null, stores: [n/graph], journal: n/j.md, decisions: n/d.md}\n"
                 "emp: {root: ../acme, backlog: {}}\n", encoding="utf-8")
    loaded, refused = projects._load()
    assert list(loaded) == ["acme", "nul"]   # backlog: null is no backlog: a sharer like any other
    assert "a hosted project has a root of its own" in refused["emp"][1][0]   # backlog: {} is one, refused here


@pytest.mark.parametrize("backlog", ["{in: acme, where: {repo: shop}}", "{}"])
@pytest.mark.parametrize("skip", ["access: wirte", "access: read", "status: archived"])
def test_the_project_at_a_skipped_hosted_entrys_root_syncs_and_checks(reg, capsys, skip, backlog):
    store = reg / "shop" / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (store / "edges.yaml").write_text("", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(
        '- {id: wi-plain-a, type: WorkItem, status: todo, title: "The shelf"}\n', encoding="utf-8")
    (reg / "brain" / "projects.yaml").write_text(
        f"acme: {{root: ../acme}}\nshop: {{root: ../shop, {skip}, backlog: {backlog}}}\nplain: {{root: ../shop}}\n",
        encoding="utf-8")
    assert [p.name for p in projects.holders()] == ["acme", "plain"]   # shop writes no file at ../shop
    assert projects.get("plain").shares_root_with == ""   # its owner, not a sharer
    code = cli.main(["--project", "plain", "sync"])
    text = capsys.readouterr()
    assert code == 0 and "not synced" not in text.out + text.err, text.out + text.err
    cli.main(["--project", "plain", "check"])
    text = capsys.readouterr()
    assert "writes its views in" not in text.out + text.err
    assert not [e for e in projects.check() if e.startswith("project plain:")]   # shop's own error stays, plain has none


@pytest.mark.parametrize("backlog", ["{in: acme, where: {repo: shop}}", "{}"])
@pytest.mark.parametrize("first", [True, False])
def test_a_skipped_hosted_entry_still_refuses_another_hosted_one_at_its_root(reg, first, backlog):
    skipped = f"shop: {{root: ../shop, access: wirte, backlog: {backlog}}}\n"
    other = "kiosk: {root: ../shop, backlog: {in: acme, where: {module: M7}}}\n"
    (reg / "brain" / "projects.yaml").write_text(
        "acme: {root: ../acme}\n" + (skipped + other if first else other + skipped), encoding="utf-8")
    assert list(projects.load()) == ["acme"]
    refused = projects.refused()
    assert list(refused) == ["kiosk"]   # shop is named for its access value, not as a refused sharer
    assert refused["kiosk"][0].startswith("project kiosk: hosted (backlog:), it shares its root with shop")


def test_hosted_entries_at_one_root_are_all_refused_whatever_their_order(reg):
    f = reg / "brain" / "projects.yaml"
    f.write_text("acme: {root: ../acme}\n"
                 "kiosk: {root: ../shop, backlog: {in: shop, where: {module: M7}}}\n"
                 f"shop: {{root: ../shop, backlog: {SHOP}}}\n", encoding="utf-8")
    assert list(projects.load()) == ["acme"]   # neither owns ../shop, so neither is refused for the other's sake
    errors = projects.check()
    assert any(e.startswith("project kiosk: hosted (backlog:), it shares its root with shop") for e in errors)
    assert any(e.startswith("project shop: hosted (backlog:), it shares its root with kiosk") for e in errors)


def test_propose_names_a_store_with_no_wave_and_keeps_a_with_partner_its_host_composed(reg, capsys):
    store = reg / "acme" / "notes" / "graph"
    work = store / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8")
                    + "- {id: wi-shop-with, type: WorkItem, status: todo, title: with.py, props: {repo: shop, "
                    "place: 'with wi-acme-waved'}}\n", encoding="utf-8")
    prop = _json(capsys, ["--project", "shop", "wave", "propose", "--from", "wave-s1", "--waves", "1", "--no-merged",
                          "--json"])
    assert not any("wi-acme-waved" in q and "no drafted wave" in q for q in prop["questions"]), prop["questions"]
    text = work.read_text(encoding="utf-8")
    work.write_text("\n".join(x for x in text.splitlines() if "wave-s1," not in x), encoding="utf-8")
    (store / "edges" / "work.yaml").write_text("", encoding="utf-8")
    assert cli.main(["--project", "shop", "wave", "propose", "--waves", "1", "--no-merged"]) == 0
    out = capsys.readouterr().out
    assert "1 wave(s) from the first place (the store has no wave)" in out and "(no release yet, " in out
