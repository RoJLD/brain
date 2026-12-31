"""wi-brain-hosted-repos-overlay: a store's merged-PR overlay, its files hot by history, brain wave close-merged and
brain collisions read the repos of the projects it hosts too (the registry's ``backlog: {in, where}``). A repo that
does not tag the waves' releases is read from the day the wave before was reached (props.reached), no new key.
Fixtures only: acme's store hosts shop, whose repo has no tag; kiosk is a slice of shop's."""

import json
import shutil

import pytest
import yaml
from conftest import GIT_ENV, git_init, run_git
from test_closemerged import _commit, _pr
from test_hosted_projects import EDGES, NODES, SCHEMA, SHOP

from brain import cli, closemerged, collisions, governor, hosted, lots, projects, quota, waves

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="git not available")

BEFORE = ('- {id: wave-s1, type: Milestone, status: reached, title: "Wave 1.0.0", props: {kind: wave, seq: 1, '
          'release: 1.0.0, shipped_as: 1.0.0, reached: "2030-01-05: closed by brain wave close"}}\n'
          '- {id: wave-s2, type: Milestone, status: pending, title: "Wave s2", props: {kind: wave, seq: 2}}\n')


@pytest.fixture
def reg(tmp_path, monkeypatch):
    """acme (its store, its repo tagged v1.0.0), shop hosted in it (a repo with no tag), kiosk hosted in shop."""
    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)
    store = tmp_path / "acme" / "notes" / "graph"
    (store / "edges").mkdir(parents=True)
    (store / "nodes").mkdir()
    (store / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (store / "edges.yaml").write_text("", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(BEFORE + NODES.split("\n", 1)[1], encoding="utf-8", newline="\n")
    (store / "edges" / "work.yaml").write_text(EDGES.replace("wave-s1", "wave-s2"), encoding="utf-8", newline="\n")
    acme = git_init(tmp_path / "acme")
    _commit(acme, {"changes/README.md": "fragments\n"}, "base", "2030-01-01")
    run_git(acme, "tag", "v1.0.0")
    shop = git_init(tmp_path / "shop")
    _commit(shop, {"changes/README.md": "fragments\n", "till.py": "x\n"}, "base", "2030-01-01")
    _pr(shop, 1, "The shelf", {"changes/wi-shop-b.md": "section: Added\n\n- shelf\n"}, "2030-01-03")
    _pr(shop, 2, "The basket", {"changes/wi-shop-a.md": "section: Added\n\n- basket\n"}, "2030-01-05")
    _pr(shop, 3, "In the wave", {"changes/wi-shop-waved.md": "section: Added\n\n- waved\n"}, "2030-01-07")
    kiosk = git_init(tmp_path / "kiosk")
    _commit(kiosk, {"changes/README.md": "fragments\n"}, "base", "2030-01-06")
    f = tmp_path / "brain" / "projects.yaml"
    f.parent.mkdir()
    f.write_text(f"acme: {{root: ../acme}}\nshop: {{root: ../shop, backlog: {SHOP}}}\n"
                 "kiosk: {root: ../kiosk, parent: shop, backlog: {in: shop, where: {module: M7}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(f))
    monkeypatch.setattr(governor, "memory_info", lambda: {"committed": 40.0, "available_gb": 30.0})
    monkeypatch.setattr(quota, "load_status", lambda: {})
    return tmp_path


def _json(capsys, argv) -> dict:
    assert cli.main(argv) == 0
    return json.loads(capsys.readouterr().out)


def test_a_store_names_the_projects_it_hosts_at_any_depth(reg):
    store = reg / "acme" / "notes" / "graph"
    assert [p.name for p, _ in hosted.guests(store)] == ["shop", "kiosk"]
    assert hosted.guests(reg / "elsewhere") == []
    repos, unread = hosted.with_guests(projects.repos_of(projects.get("acme")), store)
    assert [r.name for r in repos] == ["acme", "shop", "kiosk"] and unread == []


def test_the_hosts_plan_counts_what_merged_in_a_hosted_repo_done(reg, capsys):
    data = _json(capsys, ["--project", "acme", "wave", "plan", "--json"])
    assert data["merged"]["items"] == {"wi-shop-waved": ["shop #3"]}
    assert data["merged"]["outside"] == {"wi-shop-a": ["shop #2"]}   # merged the day the wave before was reached
    assert "wi-shop-b" not in data["merged"]["outside"]   # merged two days before it: the wave before's
    assert data["merged"]["ranges"]["shop"].startswith("2030-01-05..")
    assert data["merged"]["ranges"]["acme"].startswith("v1.0.0 (")   # it tags the waves' releases: as before
    assert data["merged"]["ranges"]["kiosk"].startswith("2030-01-05..")   # younger than that day: read whole
    assert set(data["history"]["read"]) == {"acme", "shop", "kiosk"}   # the files hot by history too


def test_next_and_next_all_count_what_the_plan_counts(reg, capsys):
    plan = _json(capsys, ["--project", "acme", "wave", "plan", "--json"])["merged"]
    one = _json(capsys, ["--project", "acme", "next", "--json"])
    assert one["merged"] == plan and one["lots"]["merged"] == plan and one["errors"] == []
    done = {*plan["items"], *plan["outside"]}
    assert done == {"wi-shop-waved", "wi-shop-a"}
    text = json.dumps(_json(capsys, ["--root", str(reg / "acme"), "next", "--all", "--json"]))
    assert "wi-shop-b" in text and not [i for i in done if f'"{i}"' in text]   # neither startable nor open
    f = reg / "brain" / "projects.yaml"   # hosting none: its own repos alone, as before
    f.write_text("acme: {root: ../acme}\n", encoding="utf-8")
    assert list(_json(capsys, ["--project", "acme", "next", "--json"])["merged"]["ranges"]) == ["acme"]


def test_next_says_a_hosted_projects_bad_repos(reg, capsys):
    f = reg / "brain" / "projects.yaml"
    f.write_text(f.read_text("utf-8").replace("{root: ../shop,", "{root: ../shop, repos: [3],"), encoding="utf-8")
    assert "project shop: repos[0]" in " ".join(_json(capsys, ["--project", "acme", "next", "--json"])["errors"])
    every = _json(capsys, ["--root", str(reg / "acme"), "next", "--all", "--json"])["errors"]
    assert [e for e in every if e.startswith("acme: ") and "project shop: repos[0]" in e]


def test_close_merged_reads_the_hosted_repos_and_closes_their_items(reg, capsys):
    base = ["--project", "acme", "wave", "close-merged", "1.0.1"]
    data = _json(capsys, base + ["--json"])
    assert set(data["close"]) == {"wi-shop-a", "wi-shop-waved"} and set(data["ranges"]) == {"acme", "shop", "kiosk"}
    assert set(_json(capsys, base + ["--repo", "acme", "--json"])["ranges"]) == {"acme"}
    assert cli.main(base + ["--write"]) == 0
    nodes = yaml.safe_load((reg / "acme/notes/graph/nodes/work.yaml").read_text("utf-8"))
    assert {n["id"]: n for n in nodes}["wi-shop-waved"]["props"]["pr"] == "shop #3"


def test_a_hosted_repos_own_version_tags_do_not_stand_for_the_waves(reg, capsys):
    """shop tags its own versions: v0.9.0 is below the wave's 1.0.1, and its v1.0.0 is no release of acme's."""
    run_git(reg / "shop", "tag", "v0.9.0", "HEAD~3")
    run_git(reg / "shop", "tag", "v1.0.0", "HEAD")
    run_git(reg / "shop", "tag", "v1.0.1", "HEAD~2")
    data = _json(capsys, ["--project", "acme", "wave", "close-merged", "1.0.1", "--json"])
    assert set(data["close"]) == {"wi-shop-a", "wi-shop-waved"}
    assert data["ranges"]["shop"].startswith("2030-01-05..")


def test_a_linked_worktree_of_the_host_reads_the_hosted_repos_too(reg, capsys):
    wt = reg / "wt"
    run_git(reg / "acme", "worktree", "add", "-q", "-b", "lane", str(wt))
    for command in (["wave", "plan"], ["next"]):
        data = _json(capsys, ["--root", str(wt), *command, "--json"])
        assert set(data["merged"]["ranges"]) == {"acme", "shop", "kiosk"}
        assert data["merged"]["items"] == {"wi-shop-waved": ["shop #3"]}
    f = reg / "brain" / "projects.yaml"   # shop lists its host's repo: the same one, whatever checkout is read
    f.write_text(f.read_text("utf-8").replace("{root: ../shop,", "{root: ../shop, repos: [., ../acme],"), "utf-8")
    assert cli.main(["--root", str(wt), "wave", "close-merged", "1.0.1", "--write"]) == 0
    assert "is not read" not in capsys.readouterr().err


def test_a_projects_own_repos_are_read_by_their_tags_as_before(reg):
    """The day is the hosted repos' alone: an own repo with no tag is not read, one with an older tag is from it."""
    wp = waves.load(reg / "acme" / "notes" / "graph", reg / "acme")
    ov = closemerged.overlay(wp, [("shop", reg / "shop")], "1.0.1")
    assert ov.ranges == {} and "no release tag before 1.0.1" in ov.skipped["shop"]
    run_git(reg / "shop", "tag", "v0.9.0", "HEAD~3")
    ov = closemerged.overlay(wp, [("shop", reg / "shop")], "1.0.1")
    assert ov.ranges["shop"].startswith("v0.9.0 (") and "wi-shop-b" in ov.to_close


def test_since_reads_a_hosted_repo_by_day_when_it_holds_no_such_ref(reg, capsys):
    base = ["--project", "acme", "wave", "close-merged", "1.0.1", "--since", "v1.0.0"]
    data = _json(capsys, base + ["--json"])
    assert data["ranges"]["acme"].startswith("v1.0.0 (") and data["ranges"]["shop"].startswith("2030-01-05..")
    assert data["skipped"] == {}


def test_open_with_no_pending_wave_reads_what_merged_since_the_last_one(reg):
    work = reg / "acme" / "notes" / "graph" / "nodes" / "work.yaml"
    work.write_text("".join(x for x in work.read_text("utf-8").splitlines(True) if "wave-s2" not in x), "utf-8")
    edges = reg / "acme" / "notes" / "graph" / "edges" / "work.yaml"
    edges.write_text("".join(x for x in edges.read_text("utf-8").splitlines(True) if "wave-s2" not in x), "utf-8")
    store = reg / "acme" / "notes" / "graph"
    repos, _ = hosted.with_guests([], store)
    wp = lots.plan(store, reg / "acme", repos=[(r.name, r.path) for r in repos], open_=True)
    assert set(wp.merged["items"]) == {"wi-shop-a", "wi-shop-waved"}


def test_next_all_reads_the_projects_every_store_hosts_and_a_host_with_bad_repos(reg, capsys):
    f = reg / "brain" / "projects.yaml"
    shutil.copytree(reg / "acme" / "notes" / "graph", reg / "acme" / "plan" / "graph")
    good = f.read_text("utf-8")
    f.write_text(good.replace("{root: ../acme}", "{root: ../acme, repos: [3]}"), "utf-8")
    text = json.dumps(_json(capsys, ["--root", str(reg / "acme"), "next", "--all", "--json"]))
    assert "repos[0]" in text and '"wi-shop-waved"' not in text
    f.write_text(good.replace("{root: ../acme}", "{root: ../acme, stores: [empty/graph, plan/graph]}")
                 .replace("in: acme,", "in: 'acme:plan/graph',"), "utf-8")
    empty = reg / "acme" / "empty" / "graph"
    empty.mkdir(parents=True)
    (empty / "schema.yaml").write_text(SCHEMA, "utf-8")
    text = json.dumps(_json(capsys, ["--root", str(reg / "acme"), "next", "--all", "--json"]))
    assert '"wi-shop-b"' in text and '"wi-shop-waved"' not in text


def test_a_repo_the_host_and_a_hosted_project_both_list_is_told_once(reg):
    f = reg / "brain" / "projects.yaml"
    f.write_text(f.read_text("utf-8").replace("{root: ../acme}", "{root: ../acme, repos: [., ../shop]}"), "utf-8")
    run_git(reg / "shop", "checkout", "-q", "-b", "claude/till")
    _commit(reg / "shop", {"till.py": "y\n"}, "work")
    rep = collisions.report([projects.get("acme")], frontier=True, stale=True)
    assert [b.label for b in rep.branches if b.label == "claude/till"] == ["claude/till"] and rep.overlaps() == {}


def test_a_closed_waves_range_ends_the_day_it_was_reached(reg, capsys):
    work = reg / "acme" / "notes" / "graph" / "nodes" / "work.yaml"
    work.write_text(work.read_text("utf-8").replace(
        'status: pending, title: "Wave s2", props: {kind: wave, seq: 2}',
        'status: reached, title: "Wave s2", props: {kind: wave, seq: 2, shipped_as: 1.0.1, reached: "2030-01-06: x"}'),
        encoding="utf-8")
    wp = waves.load(reg / "acme" / "notes" / "graph", reg / "acme")
    ov = closemerged.overlay(wp, [(hosted.GuestName("shop"), reg / "shop")], "1.0.1")
    assert set(ov.to_close) == {"wi-shop-a"} and ov.ranges["shop"].startswith("2030-01-05..2030-01-06 ")


THIRD = '- {id: wave-s3, type: Milestone, status: pending, title: "Wave s3", props: {kind: wave, seq: 3}}\n'


@pytest.mark.parametrize("tagged", [False, True])
def test_the_second_pending_wave_reads_a_hosted_repo_from_the_last_day_reached(reg, capsys, tagged):
    """No wave just before it was reached: the nearest earlier one was, whatever tags the hosted repo has."""
    work = reg / "acme" / "notes" / "graph" / "nodes" / "work.yaml"
    work.write_text(work.read_text("utf-8") + THIRD, encoding="utf-8")
    if tagged:
        run_git(reg / "shop", "tag", "v1.0.0", "HEAD~1")   # its own version, between two merges
    data = _json(capsys, ["--project", "acme", "wave", "plan", "1.0.2", "--json"])["merged"]
    assert data["ranges"]["shop"].startswith("2030-01-05..") and "shop" not in data["skipped"]
    assert set(data["outside"]) == {"wi-shop-a", "wi-shop-waved"}


@pytest.mark.parametrize("day", ["2026-13-45", "20-01-05", "20200105", ""])
def test_a_reached_value_that_is_no_day_is_not_read_as_one(reg, day):
    work = reg / "acme" / "notes" / "graph" / "nodes" / "work.yaml"
    work.write_text(work.read_text("utf-8").replace("2030-01-05: closed by brain wave close", day), encoding="utf-8")
    run_git(reg / "shop", "tag", "v0.9.0", "HEAD~1")
    wp = waves.load(reg / "acme" / "notes" / "graph", reg / "acme")
    ov = closemerged.overlay(wp, [(hosted.GuestName("shop"), reg / "shop")], "1.0.1")
    assert ov.ranges == {} and "no wave before 1.0.1 holds the day it was reached" in ov.skipped["shop"]


def test_a_named_checkout_of_a_hosted_repo_is_read_by_day_too(reg, capsys):
    run_git(reg / "shop", "tag", "v1.0.0", "HEAD~1")
    base = ["--project", "acme", "wave", "close-merged", "1.0.1", "--repo-dir", str(reg / "shop"), "--json"]
    alone = _json(capsys, base)
    for name in ("shop", "till"):   # its declared name, or another one given to it
        both = _json(capsys, base + ["--repo", name])
        assert set(both["close"]) == set(alone["close"]) == {"wi-shop-a", "wi-shop-waved"}
        assert both["ranges"][name] == alone["ranges"]["shop"] and both["ranges"][name].startswith("2030-01-05..")
    own = _json(capsys, ["--project", "acme", "wave", "close-merged", "1.0.1", "--repo-dir", str(reg / "acme"),
                         "--repo", "acme", "--json"])
    assert own["ranges"]["acme"].startswith("v1.0.0 (")


def test_a_ref_that_is_a_hosted_repos_own_tag_is_said_and_never_ends_its_range(reg, capsys):
    run_git(reg / "shop", "tag", "v0.9.0", "HEAD~3")
    run_git(reg / "shop", "tag", "v1.0.1", "HEAD~2")
    data = _json(capsys, ["--project", "acme", "wave", "close-merged", "1.0.1", "--repo", "shop", "--since", "v0.9.0",
                          "--json"])
    assert "its own tag" in data["ranges"]["shop"] and "wi-shop-waved" in data["close"]


def test_a_repo_asked_by_name_and_not_read_refuses_the_write(reg, capsys):
    f = reg / "brain" / "projects.yaml"
    f.write_text(f.read_text("utf-8").replace("{root: ../shop,", "{root: ../shop, repos: [3],"), encoding="utf-8")
    base = ["--project", "acme", "wave", "close-merged", "1.0.1", "--repo", "acme", "--repo", "shop"]
    assert cli.main(base) == 0
    err = capsys.readouterr().err
    assert "--repo shop: not a repo read here" in err and "project shop: repos[0]" in err
    assert cli.main(base + ["--write"]) == 1 and "nothing written" in capsys.readouterr().err


def test_no_day_in_the_store_and_no_tag_is_said_and_refuses_the_write(reg, capsys):
    work = reg / "acme" / "notes" / "graph" / "nodes" / "work.yaml"
    work.write_text(work.read_text("utf-8").replace(', reached: "2030-01-05: closed by brain wave close"', ""),
                    encoding="utf-8")
    base = ["--project", "acme", "wave", "close-merged", "1.0.1"]
    assert cli.main(base + ["--write"]) == 1
    assert "shop: a hosted project's repo, and no wave before 1.0.1 holds the day" in capsys.readouterr().err
    data = _json(capsys, base + ["--repo", "shop", "--since", "HEAD~1", "--json"])   # the existing flag answers
    assert set(data["close"]) == {"wi-shop-waved"}


def test_a_hosted_projects_bad_repos_are_said_and_refuse_the_write(reg, capsys):
    f = reg / "brain" / "projects.yaml"
    f.write_text(f.read_text("utf-8").replace("{root: ../shop,", "{root: ../shop, repos: [3],"), encoding="utf-8")
    base = ["--project", "acme", "wave", "close-merged", "1.0.1"]
    assert cli.main(base) == 0 and "project shop: repos[0]" in capsys.readouterr().err
    assert cli.main(base + ["--write"]) == 1 and "nothing written" in capsys.readouterr().err
    assert cli.main(base + ["--write", "--repo", "acme"]) == 0


def test_two_repos_of_one_name_are_not_mixed(reg):
    """« shop #3 » must name one repo: a hosted repo whose name another one read holds is left out, and said."""
    own = projects.repos_of(projects.get("acme"))
    own[0].name = "shop"
    repos, unread = hosted.with_guests(own, reg / "acme" / "notes" / "graph")
    assert [r.path.name for r in repos] == ["acme", "kiosk"]
    assert len(unread) == 1 and "project shop: its repo shop" in unread[0]


def test_retro_still_reads_the_projects_own_repos(reg, capsys):
    data = _json(capsys, ["--project", "acme", "wave", "retro", "1.0.1", "--until", "2030-02-01", "--json"])
    assert "shop" not in json.dumps(data["ranges"])


def test_a_slice_reads_its_sub_projects_repos(reg, capsys):
    data = _json(capsys, ["--project", "shop", "wave", "plan", "--open", "--json"])
    assert set(data["merged"]["ranges"]) == {"shop", "acme", "kiosk"}


def test_collisions_cross_the_hosts_items_with_the_hosted_repos_branches(reg):
    shop = reg / "shop"
    run_git(shop, "checkout", "-q", "-b", "claude/till")
    _commit(shop, {"till.py": "y\n", "core.py": "y\n"}, "work")
    run_git(shop, "checkout", "-q", "-b", "claude/shop-c-1", "main")
    _commit(shop, {"other.txt": "y\n"}, "work")
    run_git(shop, "checkout", "-q", "main")
    work = reg / "acme" / "notes" / "graph" / "nodes" / "work.yaml"
    work.write_text(work.read_text("utf-8").replace('"shop.py: the basket"', '"till.py: the basket"'),
                    encoding="utf-8")
    rep = collisions.report([projects.get("acme")], frontier=True, stale=True)
    items = {i.id: i for i in rep.items}
    assert [w["branch"] for w in items["wi-shop-a"].waits] == ["claude/till"]
    assert items["wi-shop-c"].on == ["claude/shop-c-1"]
    assert items["wi-acme-core"].waits == []   # acme's own core.py, not the file of that name in shop
    every = collisions.report([projects.get(n) for n in ("acme", "shop", "kiosk")], frontier=True, stale=True)
    labels = [b.label for b in every.branches if b.repo == "shop"]
    assert sorted(labels) == sorted(set(labels))   # read once, whoever asks


def test_a_project_that_hosts_none_reads_its_own_repos_alone(reg):
    f = reg / "brain" / "projects.yaml"
    f.write_text("acme: {root: ../acme}\nshop: {root: ../shop}\n", encoding="utf-8")
    store = reg / "acme" / "notes" / "graph"
    repos, _ = hosted.with_guests(projects.repos_of(projects.get("acme")), store)
    assert [r.name for r in repos] == ["acme"]
    wp = lots.plan(store, reg / "acme", repos=[(r.name, r.path) for r in repos])
    assert list(wp.merged["ranges"]) == ["acme"]
