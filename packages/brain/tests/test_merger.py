"""wi-brain-ship-lock-repo, central mode (spec-brain-multi-seat § 3.4, PL-4): config.json merge.merger names the one
machine that merges. Elsewhere the guard refuses gh pr merge (and gh api PUT on a pull's /merge), brain ship --run
refuses to start, merge-ready warns, and brain ship <pr> writes a ship request (a label) that the merger's run reads
from GitHub and queues. Without merge.merger nothing changes."""

import json

import pytest
from brain import cli, guards, merger, ship
from test_ship import Fake, _locate_rules, _pr_json


@pytest.fixture
def central(tmp_path, monkeypatch):
    """config.json naming PO-1 the merger; this machine is box2 unless a test says otherwise."""
    from brain import config

    base = json.loads(open(config.config_file(), encoding="utf-8").read())
    base["merge"] = {"merger": "PO-1"}
    f = tmp_path / "cfg" / "config.json"
    f.parent.mkdir()
    f.write_text(json.dumps(base), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(f))
    monkeypatch.setenv("BRAIN_MACHINE", "box2")
    return f


def _judge(command: str, cwd: str = ".") -> str | None:
    return guards.check_merger(guards.calls(command, cwd, False), False, command)


# --- who merges ---

def test_the_merger_is_named_and_compared_by_machine_name(central, monkeypatch):
    assert merger.name() == "po-1"
    assert "merge is po-1's" in merger.elsewhere() and "box2" in merger.elsewhere()
    monkeypatch.setenv("BRAIN_MACHINE", "PO-1")
    assert merger.elsewhere() == ""
    assert merger.name({"merge": {}}) == "" and merger.elsewhere({"merge": {"merger": None}}) == ""
    assert merger.name({"merge": "junk"}) == "" and merger.name({}) == ""


# --- a merger per repo (wi-brain-merger-per-repo) ---

def _merge_cfg(central, merge: dict) -> None:
    central.write_text(json.dumps({**json.loads(central.read_text(encoding="utf-8")), "merge": merge}),
                       encoding="utf-8")


def test_a_repos_own_merger_takes_precedence_over_the_brain_wide_one(central, monkeypatch):
    _merge_cfg(central, {"merger": "PO-1", "repos": {"Acme/Engine": {"merger": "Box2", "ci": False}}})
    assert merger.name(repo="acme/engine") == "box2" and merger.name(repo="acme/lab") == "po-1"
    assert merger.elsewhere(repo="ACME/engine") == ""   # this machine (box2) merges the engine
    why = merger.elsewhere(repo="acme/lab")
    assert "config.json merge.merger names po-1" in why and "the merge is po-1's" in why
    assert "merge is po-1's" in merger.elsewhere()   # no repo: the brain-wide answer, as before the key
    assert merger.merges_nothing() == ""   # a repo names box2: its run starts
    monkeypatch.setenv("BRAIN_MACHINE", "po-1")
    why = merger.elsewhere(repo="acme/engine")
    assert "config.json merge.repos.acme/engine.merger names box2" in why and "is box2's" in why
    assert merger.elsewhere(repo="acme/lab") == "" and merger.elsewhere() == ""
    monkeypatch.setenv("BRAIN_MACHINE", "box3")   # named by nothing: its run does not start
    assert "merge is po-1's" in merger.merges_nothing()
    assert merger.per_repo({"merge": {"repos": {"a/b": {"merger": None}, "c/d": "junk", "e/f": {"merger": ""}}}}) == {}


def test_a_repo_no_merger_is_named_for_is_merged_anywhere(central, monkeypatch):
    _merge_cfg(central, {"repos": {"acme/engine": {"merger": "box9"}}})
    assert merger.central() and not merger.central({"merge": {"repos": {"acme/lab": {"ci": False}}}})
    assert merger.name(repo="acme/lab") == "" and merger.elsewhere(repo="acme/lab") == ""
    assert merger.elsewhere() == "" and merger.merges_nothing() == ""   # the guard and the run: as before
    assert "acme/engine.merger names box9" in merger.elsewhere(repo="acme/engine")
    repos = [("acme/lab", "/l"), ("acme/engine", "/e")]
    assert merger.mine(repos) == []   # box2 merges no named repo: it reads no ship request
    monkeypatch.setenv("BRAIN_MACHINE", "box9")
    assert merger.mine(repos) == [("acme/engine", "/e")]   # acme/lab has no merger: nobody sends it a request


def test_the_guard_still_reads_the_brain_wide_merger_alone(central):
    """The guard asks elsewhere() with no repo (brain.guards.check_merger): a repo's own merger is not its yet."""
    _merge_cfg(central, {"repos": {"acme/engine": {"merger": "box9"}}})
    assert _judge("gh pr merge 12 --repo acme/engine") is None
    _merge_cfg(central, {"merger": "po-1", "repos": {"acme/engine": {"merger": "box2"}}})
    assert "refused" in (_judge("gh pr merge 12 --repo acme/engine") or "")


def test_ship_pr_asks_by_the_prs_repo(central, tmp_path, capsys, monkeypatch):
    _merge_cfg(central, {"repos": {"acme/engine": {"merger": "train-box"}}})
    asked, queued = [], []
    monkeypatch.setattr(merger, "ask", lambda *a, **k: asked.append(a[0]) or {
        "repo": "acme/engine", "pr": 12, "label": merger.LABEL, "merger": "train-box", "status": "requested"})
    monkeypatch.setattr(ship, "queue_pr", lambda *a, **k: queued.append(a[0]) or (
        {"repo": "acme/lab", "pr": 13, "status": "queued", "title": "t"}, True, (1, 1), []))
    monkeypatch.setattr(ship, "run", Fake(tmp_path, _locate_rules(tmp_path, "https://github.com/acme/engine.git")))
    assert cli.main(["ship", "12", "--repo-dir", str(tmp_path / "lab")]) == 0
    assert "ship request: acme/engine#12" in capsys.readouterr().out and asked == ["12"]
    monkeypatch.setattr(ship, "run", Fake(tmp_path, _locate_rules(tmp_path)))   # acme/lab: no merger, queued here
    assert cli.main(["ship", "13", "--repo-dir", str(tmp_path / "lab")]) == 0
    assert "queued: acme/lab#13" in capsys.readouterr().out and queued == ["13"]
    # an engine PR named from a lab checkout: no request; queue_pr gets it and refuses it, as before the key
    url = "https://github.com/acme/engine/pull/14"
    monkeypatch.setattr(ship, "run", Fake(tmp_path, _locate_rules(tmp_path)))
    cli.main(["ship", url, "--repo-dir", str(tmp_path / "lab")])
    assert asked == ["12"] and queued == ["13", url]
    with pytest.raises(ship.ShipError, match="not a PR of this checkout's repo"):
        merger.repo_of(url, tmp_path / "lab", runner=Fake(tmp_path, _locate_rules(tmp_path)))


def test_merger_run_refuses_a_queued_pr_of_a_repo_merged_elsewhere(central, tmp_path, capsys, monkeypatch):
    _merge_cfg(central, {"merger": "box7", "repos": {"acme/engine": {"merger": "train-box"}}})
    monkeypatch.setenv("BRAIN_MACHINE", "train-box")
    d = str(tmp_path / "lab")
    ship.enqueue("acme/lab", 4, d, "origin", "an old entry", "feat-4")   # queued before the config named a merger
    ship.enqueue("acme/engine", 5, d, "origin", "engine", "feat-5")
    fake = Fake(tmp_path, [(r"pr list --repo acme/engine", _listed((6, "2026-12-22T10:00:00Z")))])
    monkeypatch.setattr(ship, "run", fake)
    monkeypatch.setattr(merger, "registry_repos", lambda say=None: [("acme/lab", d), ("acme/engine", d)])
    seen = []
    monkeypatch.setattr(ship, "merge_queue", lambda *a, **k: seen.append(
        sorted((e["pr"], e["status"]) for e in ship.entries())) or ship.Report())
    assert cli.main(["ship", "--run"]) == 0
    assert seen == [[(4, "refused"), (5, "queued"), (6, "queued")]]
    lab = next(e for e in ship.entries() if e["pr"] == 4)
    assert "merge.merger names box7" in lab["reason"] and "acme/lab#4: REFUSED" in capsys.readouterr().out
    assert not fake.ran(r"pr list --repo acme/lab")   # box7's ship requests are not read here
    monkeypatch.setattr(ship, "merge_queue", lambda *a, **k: pytest.fail("ran on a machine that merges nothing"))
    monkeypatch.setenv("BRAIN_MACHINE", "box3")
    assert cli.main(["ship", "--run"]) == 1
    assert "the merger does not run here" in capsys.readouterr().err


def test_a_running_entry_a_killed_run_left_is_refused_and_a_live_ones_kept(central, monkeypatch):
    import os

    from brain import filelock

    _merge_cfg(central, {"repos": {"acme/engine": {"merger": "box9"}}})
    live = {"host": filelock.host(), "pid": os.getpid(), "pstart": "", "token": "t-live"}
    rows = [{"repo": "acme/engine", "pr": 1, "status": "running", "merger": {**live, "pid": 2 ** 22 + 12345}},
            {"repo": "acme/engine", "pr": 2, "status": "running", "merger": live},
            {"repo": "acme/engine", "pr": 3, "status": "merged"}, {"repo": "acme/lab", "pr": 4, "status": "queued"},
            {"repo": "Acme/Engine", "pr": 5, "status": "queued"}, "junk"]
    monkeypatch.setattr(filelock, "pid_alive", lambda pid, pstart="": pid == os.getpid())
    assert [e["pr"] for e, why in merger.foreign(rows)] == [1, 5]
    assert all("merge.repos.acme/engine.merger names box9" in why.replace("Acme/Engine", "acme/engine")
               for _e, why in merger.foreign(rows))


def test_the_prs_repo_behind_an_ssh_host_alias_is_read_from_gh(central, tmp_path):
    rules = _locate_rules(tmp_path, "git@github-work:acme/engine.git")   # the URL names no github.com
    view = ship.Result(0, json.dumps({"url": "https://github.com/acme/engine/pull/12"}))
    assert merger.repo_of("12", tmp_path / "lab", runner=Fake(tmp_path, [*rules, (r"^gh pr view", view)])) == \
        "acme/engine"
    down = Fake(tmp_path, [*rules, (r"^gh pr view", ship.Result(124, "", "slow"))])
    assert merger.repo_of("12", tmp_path / "lab", runner=down) == ""   # the brain-wide answer then


def test_merge_ready_names_the_merger_of_the_prs_repo(central, tmp_path, capsys, monkeypatch):
    from brain import mergeready
    from brain.commands import merge_check

    _merge_cfg(central, {"merger": "box2", "repos": {"acme/lab": {"merger": "train-box"}}})
    monkeypatch.setattr(merge_check, "git_top", lambda d: str(tmp_path))
    blocked = mergeready.Gate(12, "acme/lab", "a" * 40, "main", [{"check": "ci", "ok": False, "detail": "red"}])
    monkeypatch.setattr(mergeready, "gate", lambda *a, **k: blocked)
    assert cli.main(["merge-ready", "12", "--json"]) == 1
    assert "merge.repos.acme/lab.merger names train-box" in json.loads(capsys.readouterr().out)["merger"]


# --- the guard ---

@pytest.mark.parametrize("command", [
    "gh pr merge 12 --squash", "gh -R acme/lab pr merge 12", "gh pr merge --repo acme/lab 12 --match-head-commit x",
    "cd /tmp && gh pr merge 3", "gh api -X PUT repos/acme/lab/pulls/12/merge", "gh api --method=PUT /repos/a/b/pulls/1/merge",
    "gh api repos/acme/lab/pulls/12/merge -XPUT -f merge_method=squash",
    "bash -c 'gh pr merge 12 --squash'", "env GH_HOST=github.com gh pr merge 12",
    "gh api graphql -f query='mutation { mergePullRequest(input: {pullRequestId: \"x\"}) { clientMutationId } }'",
])
def test_the_guard_refuses_a_merge_elsewhere(central, command):
    why = _judge(command)
    assert why and "refused" in why and "brain ship <pr>" in why, command


@pytest.mark.parametrize("command", [
    "gh pr view 12", "gh pr merge --help", "gh api repos/acme/lab/pulls/12/merge", "gh api repos/acme/lab/pulls/12",
    "git merge origin/main", "gh pr create --title merge",
])
def test_the_guard_lets_reads_and_other_calls_through(central, command):
    assert _judge(command) is None, command


def test_the_guard_lets_the_merger_and_a_brain_without_one_merge(central, monkeypatch):
    monkeypatch.setenv("BRAIN_MACHINE", "po-1")
    assert _judge("gh pr merge 12") is None
    monkeypatch.setenv("BRAIN_MACHINE", "box2")
    central.write_text(json.dumps({**json.loads(central.read_text(encoding="utf-8")), "merge": {}}), encoding="utf-8")
    assert _judge("gh pr merge 12") is None


# --- brain ship elsewhere: a ship request ---

def test_ship_elsewhere_writes_a_ship_request_and_queues_nothing(central, tmp_path):
    fake = Fake(tmp_path, [*_locate_rules(tmp_path), (r"^gh pr view", _pr_json(12, "feat-x", "Adds"))])
    e = merger.ask("12", tmp_path / "lab", runner=fake)
    assert (e["repo"], e["status"], e["merger"], e["label"]) == ("acme/lab", "requested", "po-1", merger.LABEL)
    assert fake.ran(r"(?i)gh(\.exe)? label create brain-ship --repo acme/lab")
    assert fake.ran(r"(?i)gh(\.exe)? pr edit 12 --repo acme/lab --add-label brain-ship")
    assert ship.entries() == []


def test_a_ship_request_gh_refuses_is_said(central, tmp_path):
    fake = Fake(tmp_path, [*_locate_rules(tmp_path), (r"^gh pr view", _pr_json(12)),
                           (r"^gh pr edit", ship.Result(1, "", "HTTP 403: Resource not accessible"))])
    with pytest.raises(ship.ShipError, match="ship request.*403"):
        merger.ask("12", tmp_path / "lab", runner=fake)
    closed = ship.Result(0, json.dumps({"number": 12, "state": "MERGED", "url": "https://github.com/acme/lab/pull/12"}))
    with pytest.raises(ship.ShipError, match="merged: only an open PR"):
        merger.ask("12", tmp_path / "lab", runner=Fake(tmp_path, [*_locate_rules(tmp_path), (r"^gh pr view", closed)]))
    with pytest.raises(ship.ShipError, match="gh pr view"):   # gh down: no request (unlike the local queue)
        merger.ask("12", tmp_path / "lab", runner=Fake(tmp_path, [*_locate_rules(tmp_path),
                                                                  (r"^gh pr view", ship.Result(124, "", "slow"))]))


def test_the_cli_elsewhere_asks_and_refuses_to_run(central, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(merger, "ask", lambda *a, **k: {"repo": "acme/lab", "pr": 12, "label": merger.LABEL,
                                                       "merger": "po-1", "status": "requested"})
    monkeypatch.setattr(ship, "queue_pr", lambda *a, **k: pytest.fail("queued on a machine that is not the merger"))
    assert cli.main(["ship", "12"]) == 0
    assert "ship request: acme/lab#12 labelled brain-ship" in capsys.readouterr().out
    monkeypatch.setattr(ship, "merge_queue", lambda *a, **k: pytest.fail("ran on a machine that is not the merger"))
    assert cli.main(["ship", "--run"]) == 1
    assert "the merger does not run here" in capsys.readouterr().err


# --- the merger reads the requests ---

def _listed(*prs):
    return ship.Result(0, json.dumps([{"number": n, "title": f"PR {n}", "headRefName": f"feat-{n}",
                                       "updatedAt": at} for n, at in prs]))


def test_the_merger_queues_new_requests_and_a_refused_one_once_it_changed(central, tmp_path):
    d = str(tmp_path / "lab")
    fake = Fake(tmp_path, [(r"pr list --repo acme/lab", _listed((1, "2026-12-07T10:00:00Z"), (2, "2026-12-07T10:00:00Z"))),
                           (r"pr list --repo acme/down", ship.Result(124, "", "gh: no answer")),
                           (r"pr list --repo acme/junk", ship.Result(0, "<html>"))])
    said = []
    assert merger.requests(fake, [("acme/lab", d), ("acme/down", d), ("acme/junk", d)], said.append) == 2
    assert [(e["pr"], e["status"], e["by"]) for e in ship.entries()] == [(1, "queued", "ship request (brain-ship)"),
                                                                         (2, "queued", "ship request (brain-ship)")]
    assert len(said) == 2 and "acme/down" in said[0] and "acme/junk" in said[1]
    assert merger.requests(fake, [("acme/lab", d)], said.append) == 0   # already queued: once
    ship.update("acme/lab", 1, status="refused", reason="no review")   # its entry's updated: now
    assert merger.requests(fake, [("acme/lab", d)], said.append) == 0   # refused, the PR unchanged since
    fake.rules[0] = (r"pr list --repo acme/lab", _listed((1, "2999-01-01T00:00:00Z")))
    assert merger.requests(fake, [("acme/lab", d)], said.append) == 1   # a new head: queued again
    assert next(e for e in ship.entries() if e["pr"] == 1)["status"] == "queued"


def test_the_merger_run_reads_the_requests_first(central, tmp_path, monkeypatch):
    monkeypatch.setenv("BRAIN_MACHINE", "po-1")
    fake = Fake(tmp_path, [(r"pr list --repo acme/lab", _listed((7, "2026-12-07T10:00:00Z")))])
    monkeypatch.setattr(ship, "run", fake)
    monkeypatch.setattr(merger, "registry_repos", lambda say=None: [("acme/lab", str(tmp_path / "lab"))])
    seen = []
    monkeypatch.setattr(ship, "merge_queue", lambda *a, **k: seen.append([e["pr"] for e in ship.entries()]) or
                        ship.Report())
    assert cli.main(["ship", "--run"]) == 0
    assert seen == [[7]]


def test_merge_ready_elsewhere_warns_and_says_it_in_json(central, tmp_path, capsys, monkeypatch):
    from brain import mergeready
    from brain.commands import merge_check

    monkeypatch.setattr(merge_check, "git_top", lambda d: str(tmp_path))
    blocked = mergeready.Gate(12, "acme/lab", "a" * 40, "main", [{"check": "ci", "ok": False, "detail": "red"}])
    monkeypatch.setattr(mergeready, "gate", lambda *a, **k: blocked)
    assert cli.main(["merge-ready", "12", "--json"]) == 1
    out = capsys.readouterr()
    assert "merge is po-1's" in out.err and "merge is po-1's" in json.loads(out.out)["merger"]
    monkeypatch.setenv("BRAIN_MACHINE", "po-1")
    assert cli.main(["merge-ready", "12", "--json"]) == 1
    out = capsys.readouterr()
    assert "merger" not in json.loads(out.out) and "warning" not in out.err


def test_a_repo_without_a_checkout_here_is_said(central, monkeypatch):
    from brain import branches

    refs = [branches.RepoRef("lab", "lab", "/x", "acme/lab"),
            branches.RepoRef("far", "far", "/y", "", error="its root is not on this machine")]
    monkeypatch.setattr(branches, "repos", lambda scope: refs)
    said = []
    assert merger.registry_repos(said.append) == [("acme/lab", "/x")]
    assert said and "far/far: its root is not on this machine" in said[0]
