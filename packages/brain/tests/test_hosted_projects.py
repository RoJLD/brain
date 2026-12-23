"""wi-brain-hosted-project-plan: a project whose items live in another project's store (the registry's ``backlog: {in,
where}``) is planned from that store, filtered (brain.hosted): brain wave plan, propose, placements and next; brain
wave plan --open cuts lots for the open items that sit in no wave. Fixtures only: acme hosts shop, and kiosk is a
sub-project of shop (a slice of a slice)."""

import json

import pytest

from brain import cli, governor, hosted, projects, quota, waves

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


def test_a_project_with_no_store_and_no_backlog_is_refused_cleanly(reg, capsys):
    for argv in (["--project", "orphan", "wave", "plan"], ["--project", "orphan", "next"]):
        with pytest.raises(SystemExit) as exc:
            cli.main(argv)
        assert exc.value.code == 2
        assert "project orphan: no graph store at" in capsys.readouterr().err
    assert cli.main(["--project", "shop", "wave", "add"]) == 2   # its waves are its host's
    assert "project shop is hosted in acme's store" in capsys.readouterr().err


def test_the_registry_checks_the_key_and_refuses_what_it_does_not_know(reg, monkeypatch):
    f = reg / "brain" / "projects.yaml"
    assert projects.check() == []
    assert "backlog" in projects.KEYS and projects.get("shop").backlog["in"] == "acme"
    f.write_text("acme: {root: ../acme}\n"
                 "shop: {root: ../shop, backlog: {in: acme, where: {realizes: M7}}}\n"
                 "kiosk: {root: ../kiosk, stores: [notes/graph], backlog: {in: acme, where: {repo: k}}}\n"
                 "bare: {root: ../orphan, backlog: {in: acme}}\n"
                 "pair: {root: ../orphan, backlog: {in: acme, where: {repo: a, module: b}}}\n", encoding="utf-8")
    errors = projects.check()
    assert any("project shop: backlog.where: unknown clause 'realizes'" in e for e in errors)   # strict, as in CI
    assert "project kiosk: stores and backlog: a hosted project's items live in its host's store: give it one of them" \
        in errors
    assert any(e.startswith("project bare: backlog.where is required") for e in errors)
    assert any(e.startswith("project pair: backlog.where: a clause is a mapping of one key") for e in errors)
    monkeypatch.setenv("BRAIN_STRICT", "0")   # read mode: a later engine's clause is a note, the project still refused
    assert not any("realizes" in e for e in projects.check())
    with pytest.raises(hosted.HostedError, match="unknown clause 'realizes'"):
        hosted.scope_of(projects.get("shop"))


def test_a_host_chain_that_comes_back_or_names_no_store_is_refused(reg):
    f = reg / "brain" / "projects.yaml"
    for name in "abcdef":
        (reg / name).mkdir()
    f.write_text("acme: {root: ../acme}\n"
                 "a: {root: ../a, backlog: {in: b, where: {repo: x}}}\n"
                 "b: {root: ../b, backlog: {in: a, where: {repo: x}}}\n"
                 "c: {root: ../c, backlog: {in: acme:notes/graph, where: {repo: shop}}}\n"
                 "d: {root: ../d, backlog: {in: acme:notes/other, where: {repo: shop}}}\n"
                 "e: {root: ../e, backlog: {in: nobody, where: {repo: shop}}}\n"
                 "f: {root: ../f, backlog: {in: orphan, where: {repo: shop}}}\n"
                 "orphan: {root: ../orphan}\n", encoding="utf-8")
    with pytest.raises(hosted.HostedError, match="come back on a"):
        hosted.scope_of(projects.get("a"))
    c = hosted.scope_of(projects.get("c"))   # <project>:<store>: one of its stores
    assert c.host == "acme" and c.store.name == "graph"
    with pytest.raises(hosted.HostedError, match="not one of acme's stores"):
        hosted.scope_of(projects.get("d"))
    with pytest.raises(hosted.HostedError, match="'nobody' is not a loaded project"):
        hosted.scope_of(projects.get("e"))
    with pytest.raises(hosted.HostedError, match="its host orphan has no graph store"):
        hosted.scope_of(projects.get("f"))


def test_a_hosted_project_at_its_host_root_declares_no_store_of_its_own(reg, capsys):
    """A sub-project kept in its host's checkout: its journal and its decision log its own, no store (its items are
    its host's), so it is loaded beside the owner and plans its slice."""
    f = reg / "brain" / "projects.yaml"
    f.write_text("acme: {root: ../acme}\n"
                 "shop: {root: ../acme, journal: shop/journal.md, decisions: shop/decisions.md, backlog: "
                 f"{SHOP}}}\n", encoding="utf-8")
    assert list(projects.load()) == ["acme", "shop"] and projects.check() == []
    data = _json(capsys, ["--project", "shop", "wave", "plan", "--open", "--no-merged", "--json"])
    assert {i for r in data["rounds"] for lot in r for i in lot["items"]} == {"wi-shop-a", "wi-shop-b", "wi-shop-c",
                                                                             "wi-shop-dep"}
