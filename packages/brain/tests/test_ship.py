"""brain ship: a local merge queue. The queue file (idempotent, per repo, any title kept and escaped, a PR of another
repo refused), the merger (the merge gate's every block refuses, a fork PR and a push to the base refused, the
catch-up, a caught-up head stamped, pushed, its CI awaited and gated again, the merge read back, the batch's full
suite per repo and base, its confirmed bisection, a red base waiting), and every external system down, slow or
answering garbage. gh, git and pytest are faked through the runner; the test that runs git for real uses a local
bare origin, never a real remote."""

import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

import pytest
from brain import cli, filelock, mergeready, review, ship
from conftest import git_init, run_git

HEAD = "a" * 40
NEW = "b" * 40   # the caught-up head the scratch's HEAD reads
CHECKS = ("open", "fresh", "merge-check", "ci", "review", "public", "body", "pins")
ROOT = Path(__file__).resolve().parents[1]   # packages/brain


def _sha(n: int) -> str:
    return f"{n:040x}"


@pytest.fixture(autouse=True)
def _own_temp(tmp_path, monkeypatch):
    """The scratch worktrees' folder under this test's own temporary folder."""
    monkeypatch.setattr(ship.tempfile, "tempdir", str(tmp_path / "tmp"))
    (tmp_path / "tmp").mkdir()


class Fake:
    """The runner: records each call and answers by the first rule whose pattern the command line matches."""

    def __init__(self, tmp: Path, rules=None):
        self.calls: list[list[str]] = []
        self.cwds: list = []   # each call's folder
        self.envs: list = []
        self.tmp = tmp
        self.rules = list(rules or [])
        self.at: dict[str, str] = {}   # scratch worktree -> the commit it was added at

    def __call__(self, cmd, cwd=None, timeout=0, env=None):
        cmd = [str(c) for c in cmd]
        self.calls.append(cmd)
        self.cwds.append(cwd)
        self.envs.append(env or {})
        line = " ".join(Path(cmd[0]).stem if i == 0 else c for i, c in enumerate(cmd))
        if "worktree add" in line:
            scratch, commit = cmd[-2], cmd[-1]
            Path(scratch).mkdir(parents=True, exist_ok=True)
            self.at[str(Path(scratch))] = commit
        if "worktree remove" in line:
            import shutil
            shutil.rmtree(cmd[-1], ignore_errors=True)
        for pattern, answer in self.rules:
            if re.search(pattern, line):
                return answer(cmd, cwd) if callable(answer) else answer
        return ship.Result(0, "", "")

    def ran(self, pattern: str) -> list[str]:
        return [" ".join(c) for c in self.calls if re.search(pattern, " ".join(c))]


class Hub:
    """GitHub as the merger reads it: each PR's head, branch, base, fork flag and checks; a merge makes a merge
    commit on its base, whose parent is the base's tip before it."""

    def __init__(self):
        self.prs: dict[tuple[str, int], dict] = {}
        self.count = 100
        self.parent: dict[str, str] = {}
        self.tip: dict[tuple[str, str], str] = {}
        self.methods = {"mergeCommitAllowed": True, "squashMergeAllowed": True}
        self.pushes: list[str] = []

    def pr(self, repo: str, n: int, **kw) -> dict:
        p = {"head": HEAD, "branch": f"feat-{n}", "base": "main", "cross": False, "state": "OPEN", "merge": "",
             "checks": "SUCCESS", "new_checks": "SUCCESS"}
        p.update(kw)
        self.prs[(repo, n)] = p
        return p

    def _of(self, cmd):
        return self.prs[(cmd[cmd.index("--repo") + 1], int(cmd[3]))]

    def view(self, cmd, cwd):
        n, p = int(cmd[3]), self._of(cmd)
        checks = p["new_checks"] if p["head"] == NEW else p["checks"]
        rollup = [{"__typename": "CheckRun", "name": "tests", "status": "IN_PROGRESS" if checks == "RUNNING" else
                   "COMPLETED", "conclusion": "" if checks == "RUNNING" else checks}, *p.get("statuses", [])]
        return ship.Result(0, json.dumps({
            "number": n, "state": p["state"], "isDraft": False, "mergeable": "MERGEABLE", "headRefName": p["branch"],
            "headRefOid": p["head"], "baseRefName": p["base"], "isCrossRepository": p["cross"],
            "headRepositoryOwner": {"login": "ada"}, "statusCheckRollup": rollup, "title": f"PR {n}", "body": "",
            "mergeCommit": {"oid": p["merge"]} if p["merge"] else None, "url": f"https://github.com/x/y/pull/{n}"}))

    def merge(self, cmd, cwd):
        p = self._of(cmd)
        repo = cmd[cmd.index("--repo") + 1]
        if p["state"] != "OPEN" or cmd[-1] != p["head"]:
            return ship.Result(1, "", "the head moved")
        self.count += 1
        oid = _sha(self.count)
        self.parent[oid] = self.tip.get((repo, p["base"]), _sha(99))
        self.tip[(repo, p["base"])] = oid
        p.update(state="MERGED", merge=oid)
        return ship.Result(0, "merged")

    def push(self, cmd, cwd):
        branch = cmd[-1].split("refs/heads/", 1)[1]
        self.pushes.append(branch)
        for p in self.prs.values():
            if p["branch"] == branch:
                p["head"] = NEW
        return ship.Result(0)

    def rules(self):
        return [(r"^gh pr view", self.view), (r"^gh pr merge", self.merge),
                (r"^gh repo view", lambda c, w: ship.Result(0, json.dumps(self.methods))),
                (r"^git push", self.push), (r"rev-parse --verify HEAD", ship.Result(0, NEW + "\n")),
                (r"rev-parse --verify [0-9a-f]{40}\^1", lambda c, w: ship.Result(
                    0, self.parent.get(c[-1].split("^")[0], _sha(99)) + "\n")),
                (r"symbolic-ref", ship.Result(0, "origin/main\n"))]


def _gate(blocks=(), on_new=(), by_eye=""):
    """A gate that reads the PR through the merger's view (gh through the runner), then answers ``blocks`` on the
    PR's own head and ``on_new`` on the caught-up head; ``by_eye``: what its merge-check adds on the PR's own head."""
    def gate(top, pr, slug, remote, view):
        data = view(pr, slug, top)
        g = mergeready.Gate(int(pr), slug, data["headRefOid"], data["baseRefName"])
        b = on_new if data["headRefOid"] == NEW else blocks
        for c in CHECKS:
            said = c == "merge-check" and by_eye and data["headRefOid"] != NEW
            g.add(c, c not in b, mergeready.KEPT + by_eye if said else f"{c} detail")
        return g
    return gate


def _pr_json(pr=7, branch="feat", title="Adds a line"):
    return ship.Result(0, json.dumps({"number": pr, "state": "OPEN", "headRefName": branch, "title": title,
                                      "url": f"https://github.com/acme/lab/pull/{pr}"}))


def _queue(tmp_path, *prs, repo="acme/lab", hub=None, **kw):
    d = tmp_path / repo.replace("/", "-")
    d.mkdir(exist_ok=True)
    for pr in prs:
        ship.enqueue(repo, pr, str(d), "origin", f"PR {pr}", f"feat-{pr}")
        if hub is not None:
            hub.pr(repo, pr, **kw)
    return d


def _suite_at(fake: Fake, bad=()):
    """The suite: one pytest run per tip; it fails on the tips in ``bad`` (a callable for a changing answer)."""
    def answer(cmd, cwd):
        failing = bad(cmd[-1]) if callable(bad) else cmd[-1] in bad
        return ship.Result(1 if failing else 0, "1 failed" if failing else "")
    fake.rules.insert(0, (r"^pytest-suite", answer))

    def suite(top, python):
        return [(top, ["pytest-suite", fake.at[str(Path(top))]])]
    return suite


def _setup(tmp_path, *prs, rules=(), **kw):
    hub = Hub()
    _queue(tmp_path, *prs, hub=hub, **kw)
    fake = Fake(tmp_path, [*rules, *hub.rules()])
    return hub, fake


def _merger(fake, gate=None, batch=5, suite=None, **kw):
    kw = {"say": lambda line: None, "is_public": lambda repo: False, "sleep": lambda s: None, "ci_wait": 0,
          "gate_wait": 0, "workers": 1, "modules": lambda top: 4,   # the workers, the claim step: their own tests below
          "release": lambda top, merged_at, commit: [], **kw}
    return ship.Merger(fake, gate or _gate(), suite or _suite_at(fake), batch, **kw)


BEHIND = (r"merge-base --is-ancestor", ship.Result(1))


# --- the queue file ---------------------------------------------------------------------------------------------


def test_queuing_twice_keeps_one_entry_and_says_its_place_per_repo(tmp_path):
    d = _queue(tmp_path, 3, 4)
    e, added, place = ship.enqueue("acme/lab", 4, str(d), title="again")
    assert not added and place == (2, 2) and e["title"] == "again"
    ship.enqueue("acme/web", 4, str(d))   # the same number in another repo: its own entry, its own count
    assert [(r["repo"], r["pr"]) for r in ship.entries()] == [("acme/lab", 3), ("acme/lab", 4), ("acme/web", 4)]
    assert ship.place(ship.entries(), "acme/web", 4) == (1, 1)
    ship.update("acme/lab", 3, status="failed", reason="tests")
    e, added, place = ship.enqueue("ACME/lab", 3, str(d))   # a failed PR goes back to queued, at its old place
    assert added and e["status"] == "queued" and e["reason"] == "" and len(ship.entries("acme/lab")) == 2


def test_a_title_with_newlines_quotes_percent_and_dollar_round_trips_and_the_table_escapes_it(tmp_path):
    title = 'Fix "x" | 100% of $HOME\nsecond line `code` <b>'
    ship.enqueue("acme/lab", 9, str(tmp_path), title=title)
    raw = ship.queue_path().read_text(encoding="utf-8")
    assert json.loads(raw)["entries"][0]["title"] == title and "\n" not in json.dumps(title)
    rows = ship.table(ship.entries())
    assert len(rows) == 3   # one line per entry: the newline did not break the table
    row = rows[2]
    assert "\\|" in row and "\\`code\\`" in row and "&lt;b&gt;" in row and "100% of $HOME second line" in row
    assert row.count(" | ") == 6   # its own pipe escaped: the columns hold


def test_an_unreadable_queue_reads_empty_and_the_next_write_sets_it_aside(tmp_path):
    ship.queue_path().parent.mkdir(parents=True)
    ship.queue_path().write_text("{not json", encoding="utf-8")
    assert ship.entries() == []
    ship.enqueue("acme/lab", 1, str(tmp_path))
    assert [e["pr"] for e in ship.entries()] == [1]
    assert any(".unreadable-" in p.name for p in ship.queue_path().parent.iterdir())


def test_a_queue_a_newer_brain_wrote_is_read_but_never_written(tmp_path, capsys, monkeypatch):
    ship.queue_path().parent.mkdir(parents=True)
    ship.queue_path().write_text(json.dumps({"v": 2, "entries": [{"repo": "acme/lab", "pr": 1, "status": "queued",
                                                                  "lane": "a newer key"}]}), encoding="utf-8")
    assert [e["pr"] for e in ship.entries()] == [1]
    with pytest.raises(ship.stateio.StateError):
        ship.enqueue("acme/lab", 2, str(tmp_path))
    monkeypatch.setattr(ship, "merge_queue", lambda *a, **k: (_ for _ in ()).throw(ship.stateio.StateError("newer")))
    assert cli.main(["ship", "--run"]) == 1 and "newer" in capsys.readouterr().err
    assert json.loads(ship.queue_path().read_text(encoding="utf-8"))["v"] == 2


def _locate_rules(tmp_path, remote_url="https://github.com/acme/lab.git"):
    git_dir = tmp_path / "lab" / ".git"
    git_dir.mkdir(parents=True, exist_ok=True)
    return [(r"git-common-dir", ship.Result(0, str(git_dir) + "\n")),
            (r"remote get-url", ship.Result(0, remote_url + "\n"))]


def test_queue_pr_reads_the_title_and_queues_the_main_checkout(tmp_path):
    fake = Fake(tmp_path, [*_locate_rules(tmp_path), (r"^gh pr view", _pr_json(12, "feat-x", "Adds 50% more $"))])
    e, added, place, warnings = ship.queue_pr("12", tmp_path / "lab" / "wt", runner=fake)
    assert added and place == (1, 1) and not warnings
    assert (e["repo"], e["pr"], e["branch"], e["title"]) == ("acme/lab", 12, "feat-x", "Adds 50% more $")
    assert Path(e["dir"]) == tmp_path / "lab"   # the main checkout, not the session's worktree


@pytest.mark.parametrize("answer", [ship.Result(127, "", "gh: not found"), ship.Result(124, "", "gh: no answer in 120 s"),
                                    ship.Result(0, "<html>rate limited</html>"), ship.Result(0, "[1, 2]")],
                         ids=["down", "slow", "garbage", "not-an-object"])
def test_gh_down_slow_or_garbage_still_queues_the_pr_with_a_warning(tmp_path, answer):
    fake = Fake(tmp_path, [*_locate_rules(tmp_path), (r"^gh pr view", answer)])
    e, added, _, warnings = ship.queue_pr("https://github.com/acme/lab/pull/5", tmp_path, runner=fake)
    assert added and e["repo"] == "acme/lab" and e["pr"] == 5 and e["title"] == ""
    assert len(warnings) == 1 and "gh pr view 5" in warnings[0]


def test_a_closed_pr_a_bad_number_and_an_unknown_repo_are_refused(tmp_path):
    closed = ship.Result(0, json.dumps({"number": 5, "state": "MERGED", "title": "t", "headRefName": "f"}))
    fake = Fake(tmp_path, [*_locate_rules(tmp_path), (r"^gh pr view", closed)])
    with pytest.raises(ship.ShipError, match="merged"):
        ship.queue_pr("5", tmp_path, runner=fake)
    with pytest.raises(ship.ShipError, match="not a PR"):
        ship.queue_pr("five", tmp_path, runner=fake)
    fake = Fake(tmp_path, [*_locate_rules(tmp_path, "https://gitlab.example/x.git"),
                           (r"^gh pr view", ship.Result(1, "", "no"))])
    with pytest.raises(ship.ShipError, match="--slug"):
        ship.queue_pr("5", tmp_path, runner=fake)
    fake = Fake(tmp_path, [(r"git-common-dir", ship.Result(128, "", "fatal: not a git repository"))])
    with pytest.raises(ship.ShipError, match="not in a git checkout"):
        ship.queue_pr("5", tmp_path, runner=fake)
    assert ship.entries() == []


def test_a_pr_of_another_repo_than_the_checkouts_is_refused(tmp_path):
    fake = Fake(tmp_path, [*_locate_rules(tmp_path), (r"^gh pr view", _pr_json(5))])
    with pytest.raises(ship.ShipError, match="not a PR of this checkout's repo"):
        ship.queue_pr("https://github.com/acme/web/pull/5", tmp_path, runner=fake)
    with pytest.raises(ship.ShipError, match="acme/web#5 is not a PR"):
        ship.queue_pr("5", tmp_path, slug="acme/web", runner=fake)
    assert ship.entries() == [] and not fake.ran("pr view")
    e, *_ = ship.queue_pr("5", tmp_path, slug="ACME/lab", runner=fake)   # the same repo, any case
    assert e["repo"] == "ACME/lab"


def test_the_finished_entries_past_the_newest_kept_are_dropped_and_a_culprit_stays(tmp_path, monkeypatch):
    monkeypatch.setattr(ship, "KEEP_FINISHED", 2)
    _queue(tmp_path, 1, 2, 3, 4)
    _queue(tmp_path, 1, repo="acme/web")
    for pr, st in ((1, "culprit"), (2, "merged"), (3, "failed")):
        ship.update("acme/lab", pr, status=st)
    ship.update("acme/web", 1, status="merged")
    ship.update("acme/lab", 4, status="merged")   # a third finished one of acme/lab: the oldest goes
    assert [(e["repo"], e["pr"]) for e in ship.entries()] == [("acme/lab", 1), ("acme/lab", 3), ("acme/lab", 4),
                                                              ("acme/web", 1)]


# --- the merger -------------------------------------------------------------------------------------------------


def test_an_up_to_date_pr_is_checked_and_merged_at_the_head_the_gate_saw(tmp_path):
    hub, fake = _setup(tmp_path, 7)
    rep = _merger(fake).run()
    assert rep.ok and [d["status"] for d in rep.done] == ["merged"], rep.done
    assert fake.ran("merge-base --is-ancestor origin/main HEAD") and not hub.pushes
    assert fake.ran(f"pr merge 7 --repo acme/lab --merge --match-head-commit {HEAD}")
    assert fake.ran(r"-m brain test --changed origin/main --repo-dir .* --strict --json$")
    assert not fake.ran("merge-check")
    assert rep.suites and rep.suites[0]["prs"] == [7] and rep.suites[0]["result"] == "pass"   # the partial batch
    e = ship.entries()[0]
    assert e["status"] == "merged" and e["head"] == HEAD and e["merged"] == _sha(101)
    assert mergeready.stamp_path("acme/lab", HEAD).is_file()   # the gate's own stamp, for the head merged
    assert not any(Path(p).exists() for p in fake.at)   # the scratch worktrees removed


SAID = {"head": HEAD, "suite_size": 4, "ran": 4, "rc": 0}   # brain test --json's answer after the whole suite


@pytest.mark.parametrize("trees, runs", [({}, []), ({_sha(101): "f" * 40}, [_sha(101)])], ids=["same", "moved"])
def test_a_pr_whose_checks_ran_the_whole_suite_has_no_second_one_on_the_same_tree(tmp_path, trees, runs):
    """wi-brain-train-parallel-proof, one by one: the base moved between the checks and the merge, the suite runs."""
    hub, fake = _setup(tmp_path, 7, rules=[
        (r"brain test --changed", ship.Result(0, json.dumps(SAID))),
        (r"rev-parse --verify HEAD", ship.Result(0, HEAD + "\n")),
        (r"rev-parse --verify \w+\^\{tree\}", lambda c, w: ship.Result(
            0, trees.get(c[-1].split("^")[0], "e" * 40) + "\n"))])
    rep = _merger(fake).run()
    assert rep.ok and rep.suites[0]["result"] == "pass"
    assert [c[-1] for c in fake.calls if c[0] == "pytest-suite"] == runs
    assert ("not run again" in rep.suites[0]["detail"]) is not runs


@pytest.mark.parametrize("answer, whole", [
    (ship.Result(0, json.dumps(SAID)), True),
    (ship.Result(1, json.dumps(SAID)), False),                                    # brain test itself failed
    (ship.Result(0, json.dumps({**SAID, "rc": 1})), False),
    (ship.Result(0, json.dumps({**SAID, "ran": 3})), False),                      # a part of the suite
    (ship.Result(0, json.dumps({**SAID, "head": NEW})), False),                   # another commit's
    (ship.Result(0, json.dumps({**SAID, "suite_size": 0, "ran": 0})), False),     # no suite: nothing passed
    (ship.Result(0, json.dumps({**SAID, "suite_size": True, "ran": True})), False),
    (ship.Result(0, json.dumps({k: v for k, v in SAID.items() if k != "ran"})), False),
    (ship.Result(0, ""), False), (ship.Result(0, "[]"), False), (ship.Result(0, "no json"), False)])
def test_only_a_plain_answer_says_the_whole_suite_passed(answer, whole):
    assert ship.ran_whole(answer, HEAD, 4) is whole


@pytest.mark.parametrize("modules", [3, 5, 0])
def test_an_answer_that_counts_the_suite_otherwise_than_the_merger_is_no_whole_suite(modules):
    """In the engine's repo the answer comes from the PR's own code: one that leaves a module out would hide it."""
    assert ship.ran_whole(ship.Result(0, json.dumps(SAID)), HEAD, modules) is False


def test_the_merger_counts_the_suites_modules_itself(make_repo, tmp_path):
    repo = make_repo("lab", {"pyproject.toml": "[project]\nname='p'\n", "tests/test_a.py": "", "tests/test_b.py": "",
                             "tests/helper.py": ""})
    assert ship.default_modules(repo) == 2 and ship.default_modules(tmp_path / "gone") == 0


def test_an_unknown_head_never_has_a_whole_suite():
    assert ship.ran_whole(ship.Result(0, json.dumps({**SAID, "head": ""})), "", 4) is False


def test_two_trees_that_cannot_be_read_are_not_one_tree(tmp_path):
    m = _merger(Fake(tmp_path, [(r"rev-parse", ship.Result(128, "", "bad object"))]))
    m.whole.add(HEAD)
    m.proved(tmp_path, _sha(101), HEAD)
    assert m.known == {}


def test_a_merger_that_lost_its_lock_answers_no_known_suite(tmp_path):
    m = _merger(Fake(tmp_path))
    m.known[_sha(101)] = HEAD
    assert m.run_suite(tmp_path, _sha(101))[0] == "pass"
    m.lock = type("Lost", (), {"lost": "taken"})()
    with pytest.raises(filelock.LockError):
        m.run_suite(tmp_path, _sha(101))


def test_a_culprit_is_confirmed_on_its_parent_as_the_machine_is_now(tmp_path):
    """A disk that filled up since the proof: every suite is red, the parent's too, though a proof had passed it."""
    hub, fake = _setup(tmp_path, 1, 2)
    m = _merger(fake, suite=_suite_at(fake, bad=lambda sha: True))
    m.known[_sha(101)] = HEAD
    rep = m.run()
    assert rep.suites[0]["culprit"] is None and "red before #2's merge" in rep.suites[0]["detail"]
    assert [c[-1] for c in fake.calls if c[0] == "pytest-suite"] == [_sha(102), _sha(102), _sha(101)]


def test_brain_tests_own_json_says_a_whole_suite(make_repo, capsys):
    """The real answer of brain test --strict --json, which :func:`brain.ship.ran_whole` reads: no map, so the whole
    suite runs."""
    repo = make_repo("lab", {"src/p/__init__.py": "", "src/p/a.py": "X = 1\n",
                             "pyproject.toml": "[project]\nname='p'\n",
                             "tests/test_a.py": "def test_a():\n    assert True\n"})
    head = run_git(repo, "rev-parse", "HEAD").strip()
    make_repo.write(repo, {"src/p/a.py": "X = 2\n"})
    assert cli.main(["test", "--changed", "--repo-dir", str(repo), "--strict", "--json"]) == 0
    out = capsys.readouterr().out
    assert json.loads(out)["complete"] is False and ship.ran_whole(ship.Result(0, out), head, 1)


# --- the workers (wi-brain-train-parallel-proof) ---


@pytest.fixture
def pool(monkeypatch):
    """A machine of 16 logical processors; ``pool(n)`` holds n of its test workers from outside."""
    monkeypatch.setattr(ship.testpool, "logical", lambda: 16)
    clock = [0.0]
    monkeypatch.setattr(ship.testpool.take, "__kwdefaults__", {
        **ship.testpool.take.__kwdefaults__, "clock": lambda: clock[0],
        "sleep": lambda s: clock.__setitem__(0, clock[0] + max(s, 0.01))})

    def hold(n: int) -> None:
        ship.testpool.take(n, 16, what="another session's suite")
    hold.clock = clock
    return hold


@pytest.mark.parametrize("processors, n", [(16, 8), (32, 8), (6, 3), (3, 1), (1, 1)])
def test_a_merger_tests_on_half_the_processors_eight_at_most(tmp_path, monkeypatch, processors, n):
    monkeypatch.setattr(ship.testpool, "logical", lambda: processors)
    hub, fake = _setup(tmp_path, 7)
    assert _merger(fake, workers=None).run().ok
    end = rf" -n {n} --slot-wait 300$" if n > 1 else r" --strict --json$"
    assert fake.ran(r"-m brain test --changed .*" + end)
    assert fake.ran(rf"^pytest-suite {_sha(101)}" + (rf" -n {n}$" if n > 1 else "$"))
    assert len(fake.ran("-c import xdist")) == (n > 1)   # asked once


def test_without_xdist_the_tests_run_on_one_process_and_it_is_said_once(tmp_path):
    hub, fake = _setup(tmp_path, 7, 8, rules=[(r"-c import xdist", ship.Result(1, "", "No module named 'xdist'"))])
    said = []
    assert _merger(fake, workers=8, batch=1, say=said.append).run().ok
    assert not fake.ran(r" -n \d") and len([x for x in said if "pytest-xdist is not in" in x]) == 1
    assert len(fake.ran("-c import xdist")) == 1


def _said(rc: int, workers: int = 4, **more) -> ship.Result:
    """brain test --json's answer after a run on ``workers``, pytest's report on stderr."""
    out = json.dumps({**SAID, "rc": rc, "slot": {"workers": workers}, **more})
    return ship.Result(rc, out, "1 failed" if rc else "")


def _own_sources(m) -> None:
    """The merger's environment of a test run names the checkout it is for (its sources come first)."""
    m._env = lambda where: {"FOR": str(where)}


def _folders(fake, pattern: str) -> list[tuple[str, bool]]:
    """(the commit checked out there, whether the folder is a scratch worktree) of each call of ``pattern``, whose
    environment is that folder's (:func:`_own_sources`)."""
    at = [w for c, w in zip(fake.calls, fake.cwds, strict=True) if re.search(pattern, " ".join(c))]
    assert at == [Path(e["FOR"]) for c, e in zip(fake.calls, fake.envs, strict=True) if re.search(
        pattern, " ".join(c))]
    return [(fake.at.get(str(Path(w)), "?"), Path(w).parent == ship.scratch_root()) for w in at]


@pytest.mark.parametrize("alone, status", [(0, "merged"), (1, "failed"), (124, "failed"), (127, "failed")])
def test_targeted_tests_red_on_several_workers_are_decided_by_one_process(tmp_path, alone, status):
    hub, fake = _setup(tmp_path, 7, rules=[(r"brain test --changed .* -n 4 ", _said(1)),
                                           (r"brain test --changed", ship.Result(alone, "", "alone"))])
    said = []
    m = _merger(fake, workers=4, say=said.append)
    _own_sources(m)
    rep = m.run()
    assert rep.done[0]["status"] == status and len(fake.ran(r"brain test --changed")) == 2
    assert [x for x in said if "red on 4 worker(s) (1 failed): once more on one process" in x]
    # in a worktree of its own, at the commit under test, removed after
    first, second = [w for c, w in zip(fake.calls, fake.cwds, strict=True) if "--changed" in c]
    assert first != second and _folders(fake, "brain test --changed") == [(HEAD, True), (NEW, True)]
    assert f"--repo-dir {second} " in fake.ran("--changed")[1] and not Path(second).exists()
    reason = rep.done[0]["reason"]   # a run that did not answer leaves the red one's
    assert status == "merged" or ("alone" if alone == 1 else "1 failed") in reason
    assert len([x for x in said if "it stays red: alone" in x]) == (alone > 1)


def test_a_whole_suite_red_beside_others_and_green_alone_is_the_whole_suite(tmp_path):
    hub, fake = _setup(tmp_path, 7, rules=[(r"brain test --changed .* -n 4 ", _said(1, head=NEW)),
                                           (r"brain test --changed", _said(0, 1, head=NEW))])
    m = _merger(fake, workers=4)
    assert m.run().ok and m.whole == {NEW}


@pytest.mark.parametrize("asked, had, runs", [(1, 1, 1), (2, 1, 2), (2, 2, 2)])
def test_a_red_run_under_xdist_is_decided_alone_even_on_the_one_worker_the_pool_left(tmp_path, asked, had, runs):
    """brain test passes -n 1 then: a pytest that refuses -n, or a test that fails in a worker only, is no guilt."""
    hub, fake = _setup(tmp_path, 7, rules=[(r"brain test --changed", _said(1, had))])
    assert _merger(fake, workers=asked).run().done[0]["status"] == "failed"
    assert len(fake.ran(r"brain test --changed")) == runs


@pytest.mark.parametrize("status, whole", [(ship.Result(0, ""), True), (ship.Result(0, "!! notes/view.md\n"), False),
                                           (ship.Result(128, "", "not a git repository"), False)])
def test_a_scratch_with_a_file_its_commit_has_not_proves_no_whole_suite(tmp_path, status, whole):
    """A store that ignores its generated views: the proof saw one that a clean checkout lacks."""
    hub, fake = _setup(tmp_path, 7, rules=[(r"^git status --porcelain --ignored$", status),
                                           (r"brain test --changed", _said(0, 1, head=NEW))])
    counted = []
    m = _merger(fake, modules=lambda top: counted.append(top) or 4)
    assert m.run().ok and (m.whole == {NEW}) is whole
    assert [str(c) in fake.at for c in counted] == [True] * whole   # its own scratch's


def test_targeted_tests_that_found_no_workers_run_on_one(tmp_path):
    """brain test's answer when its slot never came: nothing ran, and one worker is asked for as before."""
    none = ship.Result(124, json.dumps({**SAID, "ran": 0, "rc": 124, "slot": None, "error": "no test slot"}), "waiting")
    hub, fake = _setup(tmp_path, 7, rules=[(r"brain test --changed .* -n 4 ", none),
                                           (r"brain test --changed", _said(1, 1))])
    rep = _merger(fake, workers=4).run()
    assert [c.endswith("--json") for c in fake.ran("brain test --changed")] == [False, True]
    assert rep.done[0]["status"] == "failed" and "1 failed" in rep.done[0]["reason"]   # red on one: decided


@pytest.mark.parametrize("r, n", [
    (_said(0, 5), 5), (_said(1, 5), 5), (ship.Result(1, "no json"), 8), (ship.Result(1, "[]"), 8),
    (ship.Result(124, "", "no answer in 3600 s"), 8), (_said(0, 0), 8), (ship.Result(1, json.dumps(SAID)), 8),
    (ship.Result(124, json.dumps({"rc": 124, "slot": None, "error": "waited"})), 0)])
def test_the_workers_brain_test_ran_on_are_read_from_its_answer(r, n):
    assert ship.slot_of(r, 8) == n


@pytest.mark.parametrize("rc, alone, result", [(1, 0, "pass"), (1, 1, "fail"), (2, 0, "pass"), (3, 0, "pass"),
                                               (4, 0, "pass"), (-9, 0, "pass"), (1, 124, "fail"), (1, 127, "fail")])
def test_a_full_suite_red_on_several_workers_is_decided_by_one_process(tmp_path, pool, rc, alone, result):
    """4: a pytest-xdist that is there but refuses -n. The pool holds one worker for the run on one process."""
    held = []

    def suite(cmd, cwd):
        held.append(ship.testpool.held(ship.testpool.holders()))
        return ship.Result(rc if "-n" in cmd else alone, "1 failed")
    hub, fake = _setup(tmp_path, 7, rules=[(r"^pytest-suite", suite)])
    m = _merger(fake, workers=4, suite=lambda top, py: [(top, ["pytest-suite", "x"])])
    _own_sources(m)
    rep = m.run()
    assert rep.suites[0]["result"] == result
    assert fake.ran("^pytest-suite")[:2] == ["pytest-suite x -n 4", "pytest-suite x"] and held[:2] == [4, 1]
    first, second = [w for c, w in zip(fake.calls, fake.cwds, strict=True) if c[0] == "pytest-suite"][:2]
    assert first != second and _folders(fake, "^pytest-suite")[:2] == [(_sha(101), True)] * 2


@pytest.mark.parametrize("rc, result", [(124, "error"), (127, "error"), (5, "pass"), (0, "pass")])
def test_a_run_that_did_not_answer_or_is_green_is_not_run_again_on_one_process(tmp_path, rc, result):
    hub, fake = _setup(tmp_path, 7, rules=[(r"^pytest-suite", ship.Result(rc, "", "no answer"))])
    rep = _merger(fake, workers=4, suite=lambda top, py: [(top, ["pytest-suite", "x"])]).run()
    assert rep.suites[0]["result"] == result and len(fake.ran("^pytest-suite")) == 1


def test_the_run_that_decides_starts_from_the_commits_own_files(make_repo):
    """A test that writes the golden file it lacks (and may commit it) fails once, then passes: a red commit would be
    merged as green. The first run's folder, and the repo, stay as they were."""
    repo = make_repo("lab", {"a.txt": "a\n", ".gitignore": "*.cache\n"})
    sha = run_git(repo, "rev-parse", "HEAD").strip()
    seen = []

    def go(n, where):
        seen.append((n, sorted(p.name for p in where.iterdir() if p.name != ".git"), (where / "a.txt").read_text()))
        lacks = not (where / "golden.txt").exists() and not (where / "x.cache").exists()
        for name in ("golden.txt", "x.cache", "a.txt"):
            (where / name).write_text("changed\n")
        run_git(where, "add", "golden.txt")
        run_git(where, "commit", "-q", "-m", "golden")
        return ship.Result(1 if lacks else 0, "1 failed"), f"{n}"
    m = ship.Merger(say=lambda line: None, workers=4, python="python-with-xdist",
                    runner=lambda cmd, *a, **k: ship.Result(0) if "import xdist" in cmd else ship.run(cmd, *a, **k))
    scratch = m._worktree(repo, sha)
    assert m._decided("the suite", scratch, sha, go).rc == 1
    assert seen == [(4, [".gitignore", "a.txt"], "a\n"), (1, [".gitignore", "a.txt"], "a\n")]
    assert (repo / "a.txt").read_text() == "a\n" and list(ship.scratch_root().glob("wt-*")) == [scratch]
    m._remove(repo, scratch)


def test_a_second_worktree_that_cannot_be_made_keeps_the_red_answer(tmp_path):
    fake, said = Fake(tmp_path, [(r"worktree add", ship.Result(128, "", "disk full"))]), []
    m = _merger(fake, say=said.append, workers=4)
    assert m._decided("the suite", tmp_path, HEAD, lambda n, w: (ship.Result(1, "1 failed"), f"{n} workers")).rc == 1
    assert len(said) == 2 and "it stays red" in said[1] and "disk full" in said[1]


def test_a_run_that_decides_and_finds_no_slot_keeps_the_red_answer(tmp_path):
    m = _merger(Fake(tmp_path), workers=4)

    def go(n, where):
        if n == 1:
            raise ship.testpool.Timeout(1, 16, [], 1800)
        return ship.Result(1, "1 failed"), f"{n}"
    assert m._decided("the suite", tmp_path, HEAD, go).rc == 1


@pytest.mark.parametrize("held, ran, waited", [(0, " -n 8", 0), (12, " -n 4", 0), (13, "", 300), (15, "", 300)])
def test_a_busy_pool_slows_the_full_suite_and_marks_no_base_red(tmp_path, pool, held, ran, waited):
    """Asking for 8 waited for 4 free: with 13 of 16 held for the whole wait, a green main was marked red."""
    if held:
        pool(held)
    hub, fake = _setup(tmp_path, 7)
    rep = _merger(fake, workers=8).run()
    assert rep.ok and ship.red() == {} and fake.ran("^pytest-suite") == [f"pytest-suite {_sha(101)}{ran}"]
    assert waited <= pool.clock[0] < waited + 5


@pytest.mark.parametrize("workers, least", [(8, ship.POOL_WAIT + ship.SUITE_TIMEOUT / 2), (1, ship.SUITE_TIMEOUT / 2)])
def test_a_pool_held_whole_says_the_suite_waited(tmp_path, pool, workers, least):
    pool(16)
    hub, fake = _setup(tmp_path, 7)
    rep = _merger(fake, workers=workers).run()
    assert rep.suites[0]["result"] == "error" and "waited for a test slot" in rep.suites[0]["detail"]
    assert least <= pool.clock[0] < least + 5


@pytest.mark.skipif(os.name == "nt", reason="a pipe whose reader is gone, as POSIX says it")
def test_a_reader_that_leaves_never_stops_the_merger(tmp_path, monkeypatch):
    """`brain ship --run | head -1`: the merge was done, recorded failed, and its red suite never recorded."""
    hub, fake = _setup(tmp_path, 7, 8)
    m = _merger(fake, suite=_suite_at(fake, bad=lambda sha: True))

    def merge_queue(batch, say, **kw):
        m.say = say
        return m.run()
    monkeypatch.setattr(ship, "merge_queue", merge_queue)
    read, write = os.pipe()
    os.close(read)
    with os.fdopen(write, "w") as out:
        monkeypatch.setattr(sys, "stdout", out)
        assert cli.main(["ship", "--run"]) == 1
        print("said to nobody", flush=True)   # the pipe is the null device now
    assert [e["status"] for e in ship.entries()] == ["merged", "merged"] and "acme/lab@main" in ship.red()


def test_a_disk_full_for_a_moment_loses_one_line_and_stops_nothing(monkeypatch):
    class Out:
        text, full = "", True

        def write(self, s):
            self.text += s

        def flush(self):
            if self.full:
                raise OSError(28, "No space left on device")
    out, seen = Out(), []
    monkeypatch.setattr("brain.commands.ship._to_nowhere", lambda o: pytest.fail("the disk may be free again"))

    def merge_queue(batch, say, **kw):
        say("the first")
        out.full = False
        say("the second")
        seen.append(out.text)
        return ship.Report(waiting=[{}])
    monkeypatch.setattr(ship, "merge_queue", merge_queue)
    monkeypatch.setattr(sys, "stdout", out)
    assert cli.main(["ship", "--run"]) == 1 and "the second\n" in seen[0]


def test_with_json_the_steps_go_to_stderr(monkeypatch, capsys):
    monkeypatch.setattr(ship, "merge_queue", lambda batch, say, **kw: say("a step") or ship.Report())
    assert cli.main(["ship", "--run", "--json"]) == 0
    out = capsys.readouterr()
    assert json.loads(out.out)["ok"] and out.err == "a step\n"


def test_each_step_the_merger_says_is_flushed(monkeypatch):
    """A run read through a file or a pipe showed nothing until it ended."""
    class Out:
        text, flushed = "", ""

        def write(self, s):
            self.text += s

        def flush(self):
            self.flushed = self.text
    seen, out = [], Out()

    def merge_queue(batch, say, **kw):
        say("the proof: PASS")
        seen.append(out.flushed)
        return ship.Report(waiting=[{}])
    monkeypatch.setattr(ship, "merge_queue", merge_queue)
    monkeypatch.setattr(sys, "stdout", out)
    cli.main(["ship", "--run"])
    assert seen == ["the proof: PASS\n"]


def test_a_caught_up_head_is_pushed_its_ci_awaited_and_gated_again_before_its_merge(tmp_path):
    hub, fake = _setup(tmp_path, 7, rules=[BEHIND])
    seen = []
    gate = _gate()

    def watching(top, pr, slug, remote, view):
        g = gate(top, pr, slug, remote, view)
        seen.append(g.head)
        return g
    rep = _merger(fake, watching).run()
    assert rep.ok, rep.done
    steps = (r"merge --no-ff|commit --no-edit|merge-check|test --changed| push |pr view 7 --repo acme/lab --json "
             r"headRefOid,|pr merge")
    order = [re.search(steps, c).group(0).strip().rstrip(",") for c in (" ".join(x) for x in fake.calls)
             if re.search(steps, c)]
    assert order == ["merge --no-ff", "commit --no-edit", "merge-check", "test --changed", "push",
                     "pr view 7 --repo acme/lab --json headRefOid", "pr merge"], order
    assert hub.pushes == ["feat-7"] and fake.ran(f"--match-head-commit {NEW}")
    assert seen == [HEAD, NEW]   # the gate ran on the caught-up head too
    assert mergeready.stamp_path("acme/lab", NEW).is_file() and "gated again" in rep.done[0]["reason"]


def test_a_catch_up_that_chose_a_field_both_sides_changed_says_it_with_the_merge(tmp_path):
    """wi-brain-mergeready-loses: the merge driver chose alone and nothing stops the merge, so its reason says where."""
    from brain import mergecheck
    rows = [{"path": "notes/graph/nodes/work.yaml", "line": 0, "text": f"wi-{i} props.priority: P0", "both": True}
            for i in range(50)]
    found = {"base": "origin/main", "base_sha": "c" * 40, "behind": False, "files": 1, "lost_ids": [], "lost": rows}
    said = [ship.Result(0, "\n".join(mergecheck.render(found)), "")]
    answer = (r"-m brain merge-check ", lambda cmd, cwd: said.pop() if said else ship.Result(0, mergecheck.OK, ""))
    _, fake = _setup(tmp_path, 7, 8, rules=[BEHIND, answer])
    rep = _merger(fake, _gate()).run()
    assert rep.ok, rep.done
    plain = "caught up with main, gated again and merged"
    assert rep.done[0]["reason"] == plain + ("; 50 field(s) both sides changed, to check by eye (wi-0 props.priority, "
                                             "wi-1 props.priority, wi-2 props.priority, ...)")
    assert rep.done[1]["reason"] == plain   # the next PR's own answer


def test_a_field_both_sides_changed_in_the_prs_own_merge_is_said_with_and_without_a_catch_up(tmp_path):
    """The PR's own merge of main chose it: its gate says so, and a catch-up leaves it out of what is compared next."""
    clause = "; 1 field(s) both sides changed, to check by eye (wi-a status)"
    _, fake = _setup(tmp_path, 7)
    rep = _merger(fake, _gate(by_eye=clause)).run()
    assert rep.ok and rep.done[0]["reason"] == "checked and merged" + clause + " in its own merge of main"
    _, fake = _setup(tmp_path, 8, rules=[BEHIND, (r"-m brain merge-check ", ship.Result(0, mergecheck_ok(), ""))])
    rep = _merger(fake, _gate(by_eye=clause)).run()
    # the catch-up's first: nobody chose it, and brain ship --list cuts a long reason
    assert rep.ok and rep.done[0]["reason"] == ("caught up with main, gated again and merged; 2 field(s) both sides "
                                                "changed" + clause + " in its own merge of main")
    # a step that fails past the pushed catch-up: the PR queued again is no longer read against its own merge
    _, fake = _setup(tmp_path, 9, rules=[BEHIND])
    rep = _merger(fake, _gate(by_eye=clause, on_new=("review",))).run()
    assert rep.done[0]["status"] == "failed" and rep.done[0]["reason"].endswith(clause + " in its own merge of main")


def test_a_pr_with_no_catch_up_does_not_carry_the_fields_of_the_one_before(tmp_path):
    from brain import mergecheck
    behind = [ship.Result(1)]
    said = ship.Result(0, mergecheck.OK + "; 1 field(s) both sides changed, to check by eye (wi-a status)", "")
    _, fake = _setup(tmp_path, 7, 8, rules=[(BEHIND[0], lambda c, w: behind.pop() if behind else ship.Result(0)),
                                            (r"-m brain merge-check ", said)])
    rep = _merger(fake, _gate()).run()
    assert rep.ok and rep.done[0]["reason"].endswith("(wi-a status)")
    assert rep.done[1]["reason"] == "checked and merged"


def mergecheck_ok():
    from brain import mergecheck
    return mergecheck.OK + "; 2 field(s) both sides changed"


def test_a_catch_up_that_lost_something_of_main_stops_the_merge(tmp_path):
    lost = ship.Result(1, "merge-check against origin/main\n  lost     n.yaml: wi-a props.priority: P0\nput each lost "
                          "line or value back from origin/main", "")
    hub, fake = _setup(tmp_path, 7, rules=[BEHIND, (r"-m brain merge-check ", lost)])
    rep = _merger(fake, _gate()).run()
    assert not rep.ok and rep.done[0]["status"] == "failed" and "wi-a props.priority: P0" in rep.done[0]["reason"]
    assert hub.pushes == [] and not fake.ran("pr merge")


def test_a_public_repos_caught_up_head_is_stamped_before_its_push(tmp_path):
    hub, fake = _setup(tmp_path, 7, rules=[BEHIND])
    assert _merger(fake, is_public=lambda repo: repo == "acme/lab").run().ok
    calls = [" ".join(c) for c in fake.calls]
    stamp = next(i for i, c in enumerate(calls) if "check --public --history" in c)
    push = next(i for i, c in enumerate(calls) if " push " in c)
    assert stamp < push
    hub, fake = _setup(tmp_path, 8, rules=[BEHIND, (r"check --public --history", ship.Result(1, "denied 1"))])
    rep = _merger(fake, is_public=lambda repo: True).run()
    assert rep.done[-1]["status"] == "failed" and "brain check --public" in rep.done[-1]["reason"]
    assert not hub.pushes and not fake.ran("pr merge")


def test_the_review_status_on_a_caught_up_head_is_no_ci_check(tmp_path):
    """wi-brain-ship-stamps-across-machines: the brain/review status (brain review stamp --pr) never fails nor greens
    the caught-up head's CI wait: a failure status beside a green CI merges."""
    hub, fake = _setup(tmp_path, 7, rules=[BEHIND])
    hub.prs[("acme/lab", 7)]["statuses"] = [{"__typename": "StatusContext", "context": "brain/review",
                                              "state": "FAILURE"}]
    rep = _merger(fake).run()
    assert [(d["pr"], d["status"]) for d in rep.done] == [(7, "merged")], rep.done


@pytest.mark.parametrize("checks,why", [("FAILURE", "the CI of the caught-up head"),
                                        ("RUNNING", "not green in 0 s")], ids=["red", "never-green"])
def test_a_caught_up_head_whose_ci_is_red_or_never_green_fails_and_the_next_goes_on(tmp_path, checks, why):
    hub, fake = _setup(tmp_path, 7, 8, rules=[BEHIND])
    hub.prs[("acme/lab", 7)]["new_checks"] = checks
    hub.prs[("acme/lab", 8)]["branch"] = "feat-8b"
    rep = _merger(fake).run()
    assert [(d["pr"], d["status"]) for d in rep.done] == [(7, "failed"), (8, "merged")]
    assert why in rep.done[0]["reason"] and not fake.ran("pr merge 7 ")


def test_the_ci_wait_polls_until_green(tmp_path):
    hub, fake = _setup(tmp_path, 7, rules=[BEHIND])
    p = hub.prs[("acme/lab", 7)]
    p["new_checks"] = "RUNNING"
    slept = []

    def sleep(s):
        slept.append(s)
        if len(slept) == 2:
            p["new_checks"] = "SUCCESS"
    assert _merger(fake, sleep=sleep, ci_wait=3600).run().ok and slept == [ship.CI_POLL] * 2


def _ci_gate():
    """A gate whose ci check is the real one, on the rollup the merger's view reads (every other check green)."""
    def gate(top, pr, slug, remote, view):
        data = view(pr, slug, top)
        g = mergeready.Gate(int(pr), slug, data["headRefOid"], data["baseRefName"])
        g.rollup = data["statusCheckRollup"]
        for c in CHECKS:
            g.add(c, *(mergeready.ci(g.rollup) if c == "ci" else (True, f"{c} detail")))
        return g
    return gate


class _Clock:
    def __init__(self):
        self.t, self.slept = 0.0, []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


def test_the_first_gate_awaits_a_running_check_then_merges_and_no_wait_refuses_it(tmp_path):
    """wi-brain-gate-wait-running-ci: a batch was refused while a check was still running on its heads."""
    hub, fake = _setup(tmp_path, 7, checks="RUNNING")
    p, clock = hub.prs[("acme/lab", 7)], _Clock()

    def sleep(s):
        clock.sleep(s)
        if len(clock.slept) == 2:
            p["checks"] = "SUCCESS"
    lines: list[str] = []
    gated, gate = [], _ci_gate()

    def counting(*a):
        gated.append(1)
        return gate(*a)
    rep = _merger(fake, counting, sleep=sleep, clock=clock, gate_wait=600, say=lines.append).run()
    assert rep.ok and [d["status"] for d in rep.done] == ["merged"], rep.done
    assert len(gated) == 2   # the gate again once the wait ended green: its other checks were as old as the wait
    assert clock.slept == [mergeready.CI_POLL] * 2 and any("waiting for it" in x for x in lines)
    hub, fake = _setup(tmp_path, 8, checks="RUNNING")
    rep = _merger(fake, _ci_gate(), sleep=clock.sleep, clock=clock).run()   # gate_wait 0: --no-wait
    assert rep.done[-1]["status"] == "refused" and "ci: running: tests" in rep.done[-1]["reason"]


def test_the_first_gate_refuses_past_the_wait_or_when_the_head_moves(tmp_path):
    hub, fake = _setup(tmp_path, 7, checks="RUNNING")
    clock = _Clock()
    rep = _merger(fake, _ci_gate(), sleep=clock.sleep, clock=clock, gate_wait=60).run()
    assert rep.done[0]["status"] == "refused" and "still running after waiting 60 s" in rep.done[0]["reason"]
    assert not fake.ran("pr merge")
    hub, fake = _setup(tmp_path, 8, checks="RUNNING")
    p = hub.prs[("acme/lab", 8)]

    def sleep(s):
        clock.sleep(s)
        p["head"] = "c" * 40   # a push during the wait
    rep = _merger(fake, _ci_gate(), sleep=sleep, clock=clock, gate_wait=600).run()
    assert rep.done[-1]["status"] == "refused" and "the head moved from aaaaaaaa to cccccccc" in rep.done[-1]["reason"]
    assert not fake.ran("pr merge 8 ")



def test_brain_ship_no_wait_goes_with_run_only(capsys):
    assert cli.main(["ship", "7", "--no-wait"]) == 2
    assert "--no-wait" in capsys.readouterr().err


def test_the_gate_on_the_caught_up_head_refuses_with_nothing_waived(tmp_path):
    hub, fake = _setup(tmp_path, 7, rules=[BEHIND])
    rep = _merger(fake, _gate(on_new=("review",))).run()
    assert rep.done[0]["status"] == "failed" and "the merge gate on the caught-up head" in rep.done[0]["reason"]
    assert f"a new review stamp for {NEW}" in rep.done[0]["reason"] and not fake.ran("pr merge")
    hub, fake = _setup(tmp_path, 8, rules=[BEHIND])
    rep = _merger(fake, _gate(on_new=("fresh",))).run()   # fresh is waived on the PR's own head only
    assert rep.done[-1]["status"] == "failed" and "fresh: fresh detail" in rep.done[-1]["reason"]


def test_a_graph_store_gets_its_views_regenerated_once_after_the_catch_up(tmp_path):
    def add(cmd, cwd):
        Path(cmd[-2], "notes", "graph").mkdir(parents=True)
        Path(cmd[-2], "notes", "graph", "schema.yaml").write_text("x: 1\n", encoding="utf-8")
        return ship.Result(0)
    hub, fake = _setup(tmp_path, 7, rules=[(r"worktree add", add), BEHIND])
    assert _merger(fake).run().ok
    assert len(fake.ran(r"-m brain --root .* refresh --offline")) == 1 and not fake.ran(r"-m brain --root .* check$")
    hub, fake = _setup(tmp_path, 8, rules=[(r"worktree add", add)])
    assert _merger(fake).run().ok
    assert fake.ran(r"-m brain --root .* check$") and not fake.ran("refresh")


def test_a_refresh_refused_for_the_engine_pin_says_so(tmp_path):
    def add(cmd, cwd):
        Path(cmd[-2], "notes", "graph").mkdir(parents=True)
        Path(cmd[-2], "notes", "graph", "schema.yaml").write_text("x: 1\n", encoding="utf-8")
        return ship.Result(0)
    hub, fake = _setup(tmp_path, 7, rules=[(r"worktree add", add), BEHIND, (r"refresh --offline", ship.Result(
        1, "", "brain refresh: the running engine is not config.json engine.pin v9"))])
    rep = _merger(fake).run()
    assert "pins another engine" in rep.done[0]["reason"]


def _store_at(top: Path) -> None:
    (top / "notes" / "graph").mkdir(parents=True, exist_ok=True)
    (top / "notes" / "graph" / "schema.yaml").write_text("x: 1\n", encoding="utf-8")


def test_the_merger_writes_the_views_once_per_repo_after_its_merges(tmp_path):
    """wi-brain-views-single-writer: the PRs carry no view; once the run's merges are done, brain views --pr runs
    once per repo with a graph store it merged into, from its main checkout."""
    landed = json.dumps({"state": "merged", "ok": True, "detail": "", "prs": ["https://github.com/x/y/pull/9"]})
    hub, fake = _setup(tmp_path, 7, 8, rules=[(r"views --pr --json", ship.Result(0, landed))])
    _store_at(tmp_path / "acme-lab")
    _queue(tmp_path, 3, repo="acme/plain", hub=hub)   # a repo without a graph store: no views to write
    rep = _merger(fake).run()
    assert rep.ok and [d["status"] for d in rep.done] == ["merged"] * 3
    assert len(fake.ran(r"-m brain --root .*acme-lab views --pr --json")) == 1 and not fake.ran("acme-plain views")
    assert rep.views == [{"repo": "acme/lab", "ok": True, "state": "merged", "prs": ["https://github.com/x/y/pull/9"],
                          "detail": "merged"}]
    assert rep.to_json()["views"] == rep.views


@pytest.mark.parametrize("answer", [
    ship.Result(1, json.dumps({"state": "opened", "ok": False, "detail": "left open", "prs": []})),
    ship.Result(0, "not json at all"),                                   # garbage: not written
    ship.Result(124, "", "brain did not answer in 3600 s"),              # slow: not written
])
def test_views_not_written_by_the_merger_fail_its_run(tmp_path, answer):
    hub, fake = _setup(tmp_path, 7, rules=[(r"views --pr --json", answer)])
    _store_at(tmp_path / "acme-lab")
    rep = _merger(fake).run()
    assert rep.done[0]["status"] == "merged" and not rep.ok and rep.views[0]["ok"] is False


def test_a_stray_line_before_the_views_json_is_skipped(tmp_path):
    landed = json.dumps({"state": "fresh", "ok": True, "detail": "", "prs": []}, indent=1)
    hub, fake = _setup(tmp_path, 7, rules=[(r"views --pr --json", ship.Result(0, "warning: {a stray}\n" + landed))])
    _store_at(tmp_path / "acme-lab")
    rep = _merger(fake).run()
    assert rep.ok and rep.views[0]["ok"] and rep.views[0]["state"] == "fresh"


def test_no_views_written_when_nothing_merged(tmp_path):
    hub, fake = _setup(tmp_path, 7)
    _store_at(tmp_path / "acme-lab")
    rep = _merger(fake, _gate(blocks=("ci",))).run()
    assert rep.done[0]["status"] == "refused" and not fake.ran("views --pr") and rep.views == []


@pytest.mark.parametrize("check", [c for c in CHECKS if c != "fresh"])
def test_every_block_of_the_merge_gate_refuses_the_pr(tmp_path, check):
    hub, fake = _setup(tmp_path, 7)
    rep = _merger(fake, _gate(blocks=(check,))).run()
    assert [d["status"] for d in rep.done] == ["refused"] and f"{check}: {check} detail" in rep.done[0]["reason"]
    assert not fake.ran("worktree add") and not fake.ran("pr merge") and not rep.ok
    assert ship.entries()[0]["status"] == "refused"


def _no_ci_gate(blocks=()):
    """A gate for a repo that declares no CI: its ci check blocks marked local (brain.mergeready.LOCAL)."""
    def gate(top, pr, slug, remote, view):
        g = _gate(blocks)(top, pr, slug, remote, view)
        ci = next(c for c in g.checks if c["check"] == "ci")
        ci.update(ok=False, detail=mergeready.no_ci_detail(slug), local=True)
        return g
    return gate


def test_a_no_ci_repos_pr_is_merged_on_the_mergers_local_checks(tmp_path):
    """wi-brain-gate-local-checks-no-ci: the local ci block does not refuse; the targeted tests run, and the gate's
    stamp records ci answered by them."""
    hub, fake = _setup(tmp_path, 7)
    rep = _merger(fake, _no_ci_gate()).run()
    assert [d["status"] for d in rep.done] == ["merged"], rep.done
    assert fake.ran(r"-m brain test --changed origin/main")
    rec = json.loads(mergeready.stamp_path("acme/lab", HEAD).read_text(encoding="utf-8"))
    assert rec["local"] == ["ci"] and "ci" in rec["checks"]   # told apart from a CI's green
    assert "local" not in json.loads(mergeready.stamp(mergeready.Gate(8, "acme/lab", NEW, "main")).read_text(
        encoding="utf-8"))


def test_a_no_ci_repos_caught_up_head_awaits_no_ci_and_a_failed_local_check_refuses_the_merge(tmp_path):
    hub, fake = _setup(tmp_path, 7, rules=[BEHIND])
    p = hub.prs[("acme/lab", 7)]
    p["new_checks"] = "RUNNING"   # no CI to await: a running check never holds the merge
    lag = []

    def lagging(cmd, cwd):   # GitHub reads the pushed head one poll late
        lag.append(1)
        if len(lag) == 1:
            return ship.Result(0, json.dumps({"headRefOid": HEAD, "statusCheckRollup": []}))
        return hub.view(cmd, cwd)
    fake.rules.insert(0, (r"^gh pr view 7 .*headRefOid,statusCheckRollup", lagging))
    slept = []
    rep = _merger(fake, _no_ci_gate(), sleep=slept.append, ci_wait=3600).run()
    assert rep.ok and "gated again" in rep.done[0]["reason"], rep.done
    assert len(lag) == 2 and slept == [ship.CI_POLL] and fake.ran(f"--match-head-commit {NEW}")
    hub, fake = _setup(tmp_path, 8, rules=[(r"test --changed", ship.Result(1, "1 failed"))])
    rep = _merger(fake, _no_ci_gate()).run()
    assert rep.done[-1]["status"] == "failed" and "the targeted tests" in rep.done[-1]["reason"]
    assert not fake.ran("pr merge")


def test_a_local_ci_block_never_waives_another_block(tmp_path):
    hub, fake = _setup(tmp_path, 7)
    rep = _merger(fake, _no_ci_gate(blocks=("review",))).run()
    assert rep.done[0]["status"] == "refused" and "review: review detail" in rep.done[0]["reason"]
    assert "ci:" not in rep.done[0]["reason"] and not fake.ran("worktree add")


def test_fresh_alone_is_the_mergers_own_job_and_a_gate_with_no_check_refuses(tmp_path):
    hub, fake = _setup(tmp_path, 7, rules=[BEHIND])
    assert _merger(fake, _gate(blocks=("fresh",))).run().ok

    def empty(top, pr, slug, remote, view):
        view(pr, slug, top)
        return mergeready.Gate(int(pr), slug, HEAD, "main")
    hub, fake = _setup(tmp_path, 8)
    rep = _merger(fake, empty).run()
    assert rep.done[0]["status"] == "refused" and "no check" in rep.done[0]["reason"]


@pytest.mark.parametrize("change,why", [({"cross": True}, "a PR from a fork (ada)"),
                                        ({"cross": None}, "a PR from a fork"),
                                        ({"branch": "main"}, "is the base or the default branch"),
                                        ({"branch": "trunk", "base": "trunk"}, "is the base"),
                                        ({"branch": ""}, "(unknown)")],
                         ids=["fork", "fork-unknown", "branch-is-main", "branch-is-base", "no-branch"])
def test_a_fork_pr_or_a_branch_that_is_the_base_is_refused_and_never_pushed(tmp_path, change, why):
    hub, fake = _setup(tmp_path, 7, rules=[BEHIND])
    hub.prs[("acme/lab", 7)].update(change)
    rep = _merger(fake).run()
    assert rep.done[0]["status"] == "refused" and why in rep.done[0]["reason"]
    assert not hub.pushes and not fake.ran("worktree add") and not fake.ran("pr merge")


@pytest.mark.parametrize("answer,why", [(ship.Result(127, "", "gh: not found"), "not found"),
                                        (ship.Result(124, "", "gh: no answer in 120 s"), "no answer"),
                                        (ship.Result(0, "Bad gateway <html>"), "not JSON")],
                         ids=["down", "slow", "garbage"])
def test_gh_down_slow_or_garbage_at_the_gate_fails_that_pr_and_the_next_goes_on(tmp_path, answer, why):
    hub, fake = _setup(tmp_path, 7, 8, rules=[(r"pr view 7 ", answer)])
    rep = _merger(fake).run()
    assert [(d["pr"], d["status"]) for d in rep.done] == [(7, "failed"), (8, "merged")]
    assert why in rep.done[0]["reason"] and "merge gate could not run" in rep.done[0]["reason"]
    assert not fake.ran("pr merge 7 ")


def test_an_unexpected_exception_fails_that_pr_only_and_never_poisons_the_queue(tmp_path):
    hub, fake = _setup(tmp_path, 7, 8)
    gate = _gate()

    def garbage(top, pr, slug, remote, view):   # gh's JSON valid but not the shape: the gate's code raises
        if int(pr) == 7:
            view(pr, slug, top)
            return mergeready._check_state(1)   # AttributeError: 1 is no check
        return gate(top, pr, slug, remote, view)
    rep = _merger(fake, garbage).run()
    assert [(d["pr"], d["status"]) for d in rep.done] == [(7, "failed"), (8, "merged")]
    assert "an unexpected AttributeError" in rep.done[0]["reason"]
    rep = _merger(Fake(tmp_path, hub.rules()), garbage).run()   # the next run: nothing left running to choke on
    assert rep.done == []


@pytest.mark.parametrize("pattern,answer,why", [
    (r"worktree add", ship.Result(127, "", "git: not found"), "git worktree add: git: not found"),
    (r"merge-base --is-ancestor", ship.Result(128, "", "fatal: bad object"), "git merge-base"),
    (r"test --changed", ship.Result(124, "", "python: no answer in 1800 s"), "targeted tests"),
    (r"test --changed", ship.Result(1, "3 failed"), "3 failed"),
], ids=["git-down", "git-garbage", "tests-slow", "tests-red"])
def test_a_step_that_fails_marks_the_pr_failed_with_its_reason(tmp_path, pattern, answer, why):
    first = [True]

    def once(cmd, cwd):   # only the first PR's step fails
        if first[0]:
            first[0] = False
            return answer
        return ship.Result(0)
    hub, fake = _setup(tmp_path, 7, 8, rules=[(pattern, once)])
    rep = _merger(fake).run()
    assert [(d["pr"], d["status"]) for d in rep.done] == [(7, "failed"), (8, "merged")], rep.done
    assert why in rep.done[0]["reason"] and not rep.ok
    assert ship.entries()[0]["reason"] == rep.done[0]["reason"]


def test_the_merge_is_read_back_whatever_gh_pr_merge_answered(tmp_path):
    hub, fake = _setup(tmp_path, 7)
    real = hub.merge
    fake.rules.insert(0, (r"^gh pr merge", lambda c, w: (real(c, w), ship.Result(124, "", "gh: no answer"))[1]))
    rep = _merger(fake).run()   # gh timed out after GitHub merged: merged, in the batch
    assert rep.ok and rep.done[0]["status"] == "merged" and rep.suites[0]["prs"] == [7]
    hub, fake = _setup(tmp_path, 8)
    fake.rules.insert(0, (r"^gh pr merge", ship.Result(0, "queued")))   # GitHub's own queue: still open
    rep = _merger(fake).run()
    assert rep.done[-1]["status"] == "failed" and "still open" in rep.done[-1]["reason"] and not rep.suites


def test_a_merge_whose_outcome_cannot_be_read_stops_the_run(tmp_path):
    hub, fake = _setup(tmp_path, 7, 8)
    merged = []

    def view(cmd, cwd):
        if merged and "state,mergeCommit" in " ".join(cmd):
            return ship.Result(0, "<html>")
        return hub.view(cmd, cwd)

    def merge(cmd, cwd):
        merged.append(1)
        return hub.merge(cmd, cwd)
    fake.rules[:0] = [(r"^gh pr view", view), (r"^gh pr merge", merge)]
    rep = _merger(fake).run()
    assert rep.stopped and "check it by hand" in rep.stopped and [d["pr"] for d in rep.done] == [7]
    assert ship.entries()[1]["status"] == "queued"


def test_the_repos_allowed_merge_method_is_used(tmp_path):
    hub, fake = _setup(tmp_path, 7)
    hub.methods = {"mergeCommitAllowed": False, "squashMergeAllowed": True}
    assert _merger(fake).run().ok and fake.ran(r"pr merge 7 --repo acme/lab --squash")


def test_a_conflict_the_driver_leaves_aborts_the_merge_and_fails_the_pr(tmp_path):
    hub, fake = _setup(tmp_path, 7, rules=[BEHIND, (r"merge --no-ff", ship.Result(1, "CONFLICT (content)")),
                                           (r"diff --name-only --diff-filter=U",
                                            ship.Result(0, "README.md\nCHANGELOG.md\n"))])
    rep = _merger(fake).run()
    assert rep.done[0]["status"] == "failed" and "README.md, CHANGELOG.md" in rep.done[0]["reason"]
    assert fake.ran("merge --abort") and not hub.pushes and not fake.ran("pr merge")


def test_a_missing_checkout_fails_without_a_call(tmp_path):
    ship.enqueue("acme/lab", 7, str(tmp_path / "gone"))
    fake = Fake(tmp_path)
    rep = _merger(fake).run()
    assert rep.done[0]["status"] == "failed" and "is gone" in rep.done[0]["reason"] and not fake.calls


def test_a_running_entry_a_live_merger_holds_is_never_taken(tmp_path):
    hub, fake = _setup(tmp_path, 7, 8)
    live = {"pid": os.getpid(), "pstart": filelock.proc_start(os.getpid()), "host": filelock.host(), "token": "t2"}
    ship.update("acme/lab", 7, status="running", merger=live)
    rep = _merger(fake).run()
    assert [d["pr"] for d in rep.done] == [8] and ship.entries()[0]["status"] == "running"
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait(timeout=60)
    ship.update("acme/lab", 7, merger={**live, "pid": dead.pid, "pstart": ""})
    rep = _merger(fake).run()   # its merger is gone: taken
    assert [d["pr"] for d in rep.done] == [7]


# --- the batch's full suite ---------------------------------------------------------------------------------------


def test_the_full_suite_runs_once_per_batch_and_a_confirmed_bisection_names_the_culprit(tmp_path):
    hub, fake = _setup(tmp_path, 1, 2, 3, 4, 5, 6)
    suite = _suite_at(fake, {_sha(105), _sha(106)})   # main fails from #5's merge (the 5th merge commit) on
    rep = _merger(fake, batch=3, suite=suite).run()
    assert [d["status"] for d in rep.done] == ["merged"] * 6
    assert [(s["prs"], s["result"], s["culprit"]) for s in rep.suites] == [([1, 2, 3], "pass", None),
                                                                            ([4, 5, 6], "fail", 5)]
    runs = [c[-1] for c in fake.calls if c[0] == "pytest-suite"]
    # once per batch; the bisection's two steps; the culprit's merge again, then its parent
    assert runs == [_sha(103), _sha(106), _sha(104), _sha(105), _sha(105), _sha(104)]
    by = {e["pr"]: e for e in ship.entries()}
    assert by[5]["status"] == "culprit" and "not reverted" in by[5]["reason"] and by[6]["status"] == "merged"
    assert rep.stopped and not rep.ok and ship.red()["acme/lab@main"]["culprit"] == 5


def test_a_failure_that_does_not_reproduce_is_flaky_and_names_no_culprit(tmp_path):
    hub, fake = _setup(tmp_path, 1, 2)
    calls = []

    def once(sha):
        calls.append(sha)
        return len(calls) == 1
    rep = _merger(fake, batch=2, suite=_suite_at(fake, once)).run()
    assert rep.suites[0]["culprit"] is None and "flaky" in rep.suites[0]["detail"]
    assert {e["status"] for e in ship.entries()} == {"merged"} and rep.stopped


def test_a_main_red_before_the_batch_blames_no_pr_and_its_prs_wait(tmp_path):
    hub, fake = _setup(tmp_path, 1, 2)
    rep = _merger(fake, batch=2, suite=_suite_at(fake, lambda sha: True)).run()
    assert rep.suites[0]["culprit"] is None and "red before #1's merge" in rep.suites[0]["detail"]
    assert {e["status"] for e in ship.entries()} == {"merged"} and "acme/lab@main" in ship.red()
    _queue(tmp_path, 3, hub=hub)
    rep = _merger(Fake(tmp_path, hub.rules())).run()   # main is red: the next PR waits
    assert rep.waiting and ship.entries()[-1]["status"] == "queued" and "waiting" in ship.entries()[-1]["reason"]
    assert not rep.ok
    fake = Fake(tmp_path, hub.rules())
    rep = _merger(fake, force=True).run()   # --force ships it, and a green suite clears the red base
    assert rep.ok and ship.entries()[-1]["status"] == "merged" and ship.red() == {}


@pytest.mark.parametrize("answer", [ship.Result(124, "", "pytest: no answer in 3600 s"),
                                    ship.Result(127, "", "python: not found")], ids=["slow", "down"])
def test_a_suite_that_cannot_answer_names_no_culprit_and_stops(tmp_path, answer):
    hub, fake = _setup(tmp_path, 1, 2, rules=[(r"^pytest-suite", answer)])
    rep = _merger(fake, batch=2, suite=lambda top, py: [(top, ["pytest-suite"])]).run()
    assert rep.suites[0]["result"] == "error" and rep.suites[0]["culprit"] is None and rep.stopped
    assert {e["status"] for e in ship.entries()} == {"merged"}


def test_a_red_batch_stops_the_run_and_the_other_repos_batches_are_still_tested(tmp_path):
    hub = Hub()
    _queue(tmp_path, 1, repo="acme/web", hub=hub)
    _queue(tmp_path, 1, 2, 3, hub=hub)
    fake = Fake(tmp_path, hub.rules())
    rep = _merger(fake, batch=2, suite=_suite_at(fake, {_sha(102), _sha(103)})).run()
    assert [(d["repo"], d["pr"]) for d in rep.done] == [("acme/web", 1), ("acme/lab", 1), ("acme/lab", 2)]
    assert [(s["repo"], s["prs"], s["result"]) for s in rep.suites] == [("acme/lab", [1, 2], "fail"),
                                                                       ("acme/web", [1], "pass")]
    assert ship.entries("acme/lab")[2]["status"] == "queued" and rep.stopped


def test_two_repos_and_two_bases_never_mix_their_batches(tmp_path):
    hub = Hub()
    lab = _queue(tmp_path, 1, hub=hub)
    _queue(tmp_path, 1, repo="acme/web", hub=hub)
    ship.enqueue("acme/lab", 2, str(lab))
    hub.pr("acme/lab", 2, base="feat-x")
    ship.enqueue("acme/lab", 3, str(lab))
    hub.pr("acme/lab", 3)
    fake = Fake(tmp_path, hub.rules())
    rep = _merger(fake, batch=2).run()
    assert [(d["repo"], d["pr"]) for d in rep.done] == [("acme/lab", 1), ("acme/web", 1), ("acme/lab", 2),
                                                        ("acme/lab", 3)]
    assert sorted((s["repo"], s["base"], s["prs"]) for s in rep.suites) == [
        ("acme/lab", "feat-x", [2]), ("acme/lab", "main", [1, 3]), ("acme/web", "main", [1])]
    assert ship.place(ship.entries(), "acme/web", 1) == (0, 0)


def test_a_lost_lock_marks_the_pending_batch_untested(tmp_path):
    hub, fake = _setup(tmp_path, 1, 2)
    m = _merger(fake, batch=5)

    class Lost:
        token, lost = "t", ""

        def holder(self):
            return {"token": "t"}
    m.lock = Lost()
    real = m.process

    def process(e):
        out = real(e)
        m.lock.lost = "broken by another"
        return out
    m.process = process
    with pytest.raises(filelock.LockError):
        m.run()
    assert m.report.untested and m.report.untested[0]["prs"] == [1]
    assert ship.entries()[0]["suite"].startswith("untested")


def test_the_mergers_lock_is_released_when_its_run_raises(tmp_path):
    def gate(*a):
        raise KeyboardInterrupt
    _queue(tmp_path, 1)
    with pytest.raises(KeyboardInterrupt):
        ship.merge_queue(runner=Fake(tmp_path), gate=gate, suite=lambda t, p: [], say=lambda line: None)
    assert ship.lock_holder() == {} and not filelock.Lock(ship.LOCK, 1).path.exists()


def test_a_run_sweeps_the_scratch_worktrees_a_killed_merger_left(tmp_path):
    left = ship.scratch_root() / "wt-old"
    left.mkdir(parents=True)
    other = Path(ship.tempfile.gettempdir()) / "brain-ship-0123456789" / "wt-x"   # another BRAIN_HOME's: kept
    other.mkdir(parents=True)
    _queue(tmp_path, 1)
    fake = Fake(tmp_path, [(r"pr view", ship.Result(1, "", "down"))])
    ship.merge_queue(runner=fake, suite=lambda t, p: [], say=lambda line: None, is_public=lambda r: False)
    assert not left.exists() and other.exists() and fake.ran("worktree prune")


def test_the_sweep_removes_a_gates_public_scratch_only_once_it_is_old(tmp_path):
    """A public- folder is a gate's check run here (brain.public.check_head), which a merge-ready may hold outside the
    merger's lock: a recent one is kept, one older than PUBLIC_SCRATCH_AGE was left by a gate killed hard."""
    root = ship.scratch_root()
    fresh, old = root / "public-fresh", root / "public-old"
    for d in (fresh, old):
        (d / "sub").mkdir(parents=True)
    then = time.time() - ship.PUBLIC_SCRATCH_AGE - 60
    os.utime(old, (then, then))
    _queue(tmp_path, 1)
    fake = Fake(tmp_path)
    ship.Merger(runner=fake, say=lambda line: None).sweep()
    assert fresh.is_dir() and not old.exists() and fake.ran("worktree prune")
    assert ship.PUBLIC_SCRATCH_AGE == 2 * ship.CHECK_TIMEOUT
    assert 0 < mergeready.public.SCRATCH_BEAT * 10 <= ship.PUBLIC_SCRATCH_AGE   # a live check renews it many times over


def test_a_dry_run_says_the_plan_and_calls_nothing(tmp_path, capsys, monkeypatch):
    _queue(tmp_path, 1, 2, 3)
    called = []
    monkeypatch.setattr(ship, "run", lambda *a, **k: called.append(a))
    monkeypatch.setattr(ship, "merge_queue", lambda *a, **k: called.append(a))
    assert cli.main(["ship", "--run", "--dry-run", "--batch", "2"]) == 0
    out = capsys.readouterr().out
    assert "3 PR(s) open" in out and "would ship acme/lab#1" in out and "a batch of 2" in out
    assert "for its last 1 merge(s)" in out and not called and not filelock.Lock(ship.LOCK, 1).path.exists()


def test_the_real_gate_and_real_git_on_a_local_origin(make_repo, tmp_path):
    """The gate's own function, git for real on a local bare origin: a reviewed PR behind main is caught up, pushed,
    gated again (its review carried: git's own merge of main) and merged; gh and the brain children are faked."""
    origin = git_init(tmp_path / "origin.git", bare=True)
    work = make_repo("lab", {"a.txt": "a\n", "b.txt": "b\n"})
    run_git(work, "remote", "add", "origin", str(origin))
    run_git(work, "push", "-q", "origin", "main")
    run_git(work, "switch", "-q", "-c", "feat")
    head = make_repo.commit(work, {"a.txt": "a, changed\n"})
    run_git(work, "push", "-q", "origin", "feat")
    run_git(work, "switch", "-q", "main")
    make_repo.commit(work, {"b.txt": "b, on main\n"})
    run_git(work, "push", "-q", "origin", "main")
    review.stamp(head, 0, 0)
    gh_side = tmp_path / "gh-side"
    run_git(tmp_path, "clone", "-q", str(origin), str(gh_side))
    green = [{"__typename": "CheckRun", "name": "tests", "status": "COMPLETED", "conclusion": "SUCCESS"}]
    state = {"state": "OPEN", "merge": ""}

    def data():
        return {"number": 7, "state": state["state"], "isDraft": False, "mergeable": "MERGEABLE",
                "headRefName": "feat", "headRefOid": run_git(origin, "rev-parse", "feat").strip(),
                "baseRefName": "main", "title": "t", "body": "b", "statusCheckRollup": green,
                "isCrossRepository": False, "mergeCommit": {"oid": state["merge"]} if state["merge"] else None,
                "url": "https://github.com/acme/lab/pull/7"}

    def runner(cmd, cwd=None, timeout=0, env=None):
        cmd = [str(c) for c in cmd]
        calls.append(cmd)
        if Path(cmd[0]).stem == "git":
            return ship.run(cmd, cwd, timeout, env)
        if cmd[1:3] == ["pr", "view"]:
            return ship.Result(0, json.dumps(data()))
        if cmd[1:3] == ["pr", "merge"]:
            run_git(gh_side, "fetch", "-q", "origin")
            run_git(gh_side, "merge", "-q", "--no-ff", "-m", "Merge PR 7", "origin/feat")
            run_git(gh_side, "push", "-q", "origin", "HEAD:main")
            state.update(state="MERGED", merge=run_git(gh_side, "rev-parse", "HEAD").strip())
            return ship.Result(0)
        return ship.Result(0)
    calls: list[list[str]] = []
    ship.enqueue("acme/lab", 7, str(work), "origin", "t", "feat")
    rep = ship.merge_queue(runner=runner, suite=lambda top, py: [], say=lambda line: None, sleep=lambda s: None)
    assert rep.ok, (rep.done, rep.suites)
    new = run_git(origin, "rev-parse", "feat").strip()
    assert new != head and run_git(origin, "rev-list", "--parents", "-n", "1", new).split()[1:] == [
        head, run_git(origin, "rev-parse", "main^1").strip()]   # main's merge of feat, whose head merged main
    assert run_git(origin, "merge-base", "--is-ancestor", "feat", "main") == ""
    assert [c for c in calls if c[1:3] == ["pr", "merge"]][0][-1] == new
    assert mergeready.stamp_path("acme/lab", new).is_file() and ship.lock_holder() == {}


# --- the runner -------------------------------------------------------------------------------------------------


_TREE = """
import subprocess, sys, time
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
time.sleep(30)
"""


def test_the_runner_stops_the_whole_process_tree_at_its_timeout():
    t0 = time.monotonic()
    r = ship.run([sys.executable, "-c", _TREE], timeout=2)
    assert r.rc == 124 and "process tree stopped" in r.err and time.monotonic() - t0 < 20


def test_the_runner_never_lets_git_prompt_and_says_a_missing_tool():
    r = ship.run([sys.executable, "-c", "import os; print(os.environ['GIT_TERMINAL_PROMPT'], "
                                        "os.environ['GCM_INTERACTIVE'])"], timeout=60)
    assert r.ok and r.out.split() == ["0", "never"]
    assert ship.run(["no-such-tool-here"], timeout=5).rc == 127


# --- the command line -------------------------------------------------------------------------------------------


def test_the_command_line_refuses_project_and_root_and_a_mixed_mode(capsys):
    p = cli.build_parser()
    a = p.parse_args(["ship", "12", "--project", "lab", "--repo-dir", "x", "--json"])
    assert (a.cmd, a.pr, a.project, a.repo_dir, a.json) == ("ship", "12", "lab", "x", True)
    assert cli.main(["ship", "12", "--project", "lab"]) == 2 and "--project and --root" in capsys.readouterr().err
    assert cli.main(["--root", ".", "ship", "12"]) == 2
    assert cli.main(["ship"]) == 2 and cli.main(["ship", "12", "--list"]) == 2
    assert cli.main(["ship", "12", "--batch", "3"]) == 2 and cli.main(["ship", "--run", "--batch", "0"]) == 2
    assert cli.main(["ship", "12", "--force"]) == 2
    assert "give one of" in capsys.readouterr().err


def test_list_json_and_text(tmp_path, capsys):
    assert cli.main(["ship", "--list"]) == 0 and "the queue is empty" in capsys.readouterr().out
    _queue(tmp_path, 4)
    ship.set_red("acme/lab", "main", {"sha": _sha(1), "detail": "1 failed", "culprit": None})
    assert cli.main(["ship", "--list", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert [e["pr"] for e in out["entries"]] == [4] and out["lock"] is None and "acme/lab@main" in out["red"]
    lk = filelock.Lock(ship.LOCK, 60).acquire()
    try:
        assert cli.main(["ship", "--list"]) == 0
        text = capsys.readouterr().out
        assert "| 1 | acme/lab | #4 | queued | PR 4 |" in text and f"pid {os.getpid()}" in text
        assert "red: acme/lab@main: 1 failed" in text
        assert cli.main(["ship", "--run"]) == 1   # another merger holds the lock
        assert "another merger runs: pid" in capsys.readouterr().err
        assert cli.main(["ship", "--run", "--json"]) == 1
        assert json.loads(capsys.readouterr().out)["ok"] is False
    finally:
        lk.release()


@pytest.mark.parametrize("exc", [ship.ShipError("no repo here"), PermissionError(13, "no repo here")],
                         ids=["refused", "os-error"])
def test_the_queue_command_exits_non_zero_without_a_traceback(tmp_path, capsys, monkeypatch, exc):
    monkeypatch.setattr(ship, "queue_pr", lambda *a, **k: (_ for _ in ()).throw(exc))
    assert cli.main(["ship", "3"]) == 1 and "no repo here" in capsys.readouterr().err
    assert cli.main(["ship", "3", "--json"]) == 1 and json.loads(capsys.readouterr().out)["ok"] is False


def _doc_lines() -> list[tuple[str, str]]:
    """Every ``brain ship ...`` command line of the docs that name it."""
    files = [ROOT / "README.md", ROOT / "docs" / "merge-driver.md"]
    out = []
    for f in files:
        for line in f.read_text(encoding="utf-8").splitlines():
            for m in re.finditer(r"(?:^|`)(brain ship[^`#]*)", line.strip()):
                cmd = m.group(1).strip()
                if cmd != "brain ship":
                    out.append((f.name, cmd))
    return out


def test_every_brain_ship_line_of_the_docs_passes_the_real_parser():
    lines = _doc_lines()
    assert len(lines) >= 5, lines
    p = cli.build_parser()
    for name, line in lines:
        words = [w for w in shlex.split(line.replace("[", "").replace("]", "").replace("...", ""))
                 if w not in ("|",)]
        words = ["12" if w == "PR" else "3" if w == "N" else "." if w == "D" else
                 "acme/lab" if w == "OWNER/NAME" else "origin" if w == "R" else w for w in words]
        try:
            p.parse_args(words[1:])
        except SystemExit:
            pytest.fail(f"{name}: {line!r} does not parse")


# --- the claims a merge releases (wi-brain-claims-release-on-merge) ---


def test_a_merge_gives_its_commit_to_the_claim_step_and_a_refused_pr_releases_none(tmp_path):
    from brain import claims
    hub, fake = _setup(tmp_path, 7, 8)
    block = next(c for c in CHECKS if c != "fresh")
    asked, lines, seen = [], [], []

    def gate(top, pr, slug, remote, view):   # PR 8 refused by the gate: never merged, nothing released
        return _gate(blocks=(block,) if int(pr) == 8 else ())(top, pr, slug, remote, view)

    def release(top, merged_at, commit):
        asked.append((Path(top).name, merged_at, commit))
        seen.append(len(fake.calls))
        return ["claim: released lab/wi-a (s)"]
    rep = _merger(fake, gate, release=release, say=lines.append).run()
    assert [d["status"] for d in rep.done] == ["merged", "refused"]
    assert [(name, commit) for name, _, commit in asked] == [("acme-lab", _sha(101))]   # the merged PR only
    assert claims.parse_time(asked[0][1]) is not None   # gh gave no mergedAt: the merger's clock, readable
    assert "acme/lab#7: claim: released lab/wi-a (s)" in lines
    merged = next(i for i, c in enumerate(fake.calls) if "pr merge 7" in " ".join(c))
    assert any("fetch" in c for c in fake.calls[merged:seen[0]])   # the base fetched first: its commit is known here


def test_a_claim_step_that_fails_never_fails_the_merge(tmp_path):
    hub, fake = _setup(tmp_path, 7)
    lines = []

    def release(top, merged_at, commit):
        raise RuntimeError("boom")
    rep = _merger(fake, release=release, say=lines.append).run()
    assert [d["status"] for d in rep.done] == ["merged"] and rep.ok
    assert any("claim: not released (RuntimeError: boom)" in ln for ln in lines)


def test_the_merge_time_given_to_the_claim_step_is_ghs_merged_at(tmp_path):
    hub, fake = _setup(tmp_path, 7)
    view = hub.view

    def with_time(cmd, cwd):   # gh pr view's read-back after the merge, as gh gives it
        data = json.loads(view(cmd, cwd).out)
        if data["state"] == "MERGED":
            data["mergedAt"] = "2030-01-05T12:00:00Z"
        return ship.Result(0, json.dumps(data))
    fake.rules.insert(0, (r"^gh pr view", with_time))
    asked = []
    _merger(fake, release=lambda top, when, commit: asked.append(when) or []).run()
    assert asked == ["2030-01-05T12:00:00Z"]


def test_the_default_claim_step_reads_the_project_whose_store_the_repo_holds(tmp_path, monkeypatch, git_repo):
    from types import SimpleNamespace

    from brain import claims, config, projects
    calls = []

    def fake_release(store, project, *, merged_at, at_ref, since):   # release_on_merge's keywords: a rename fails
        calls.append((project, merged_at, at_ref, since))
        return [f"claim: released {project}/wi-a (s)"]
    monkeypatch.setattr(claims, "release_on_merge", fake_release)
    other = git_init(tmp_path / "engine")
    reg = {"lab": SimpleNamespace(name="lab", stores=[git_repo / "notes" / "graph"], root=git_repo),
           "web": SimpleNamespace(name="web", stores=[other / "notes" / "graph"], root=other),
           "loose": SimpleNamespace(name="loose", stores=[tmp_path / "loose"], root=tmp_path / "loose")}
    (tmp_path / "loose").mkdir()
    monkeypatch.setattr(projects, "load", lambda root=None: reg)
    on = SimpleNamespace(data={"coordination": {"claims": "on"}})
    monkeypatch.setattr(config, "load", lambda root=None: on)
    assert ship.default_release(git_repo, "2030-01-05T12:00:00Z", "c0ffee") == ["claim: released lab/wi-a (s)"]
    assert calls == [("lab", "2030-01-05T12:00:00Z", "c0ffee", "c0ffee^1")]   # closed by the merge: vs its parent
    calls.clear()
    assert ship.default_release(other, "2030-01-05T12:00:00Z", "c0ffee") == [] and calls == []   # no store there
    assert ship.default_release(git_repo, "2030-01-05T12:00:00Z", "") == [] and calls == []   # no commit
    monkeypatch.setattr(config, "load", lambda root=None: SimpleNamespace(data={"coordination": {"claims": "off"}}))
    assert ship.default_release(git_repo, "2030-01-05T12:00:00Z", "c0ffee") == [] and calls == []   # off
    monkeypatch.setattr(config, "load", lambda root=None: on)
    monkeypatch.setattr(projects, "load", lambda root=None: (_ for _ in ()).throw(OSError("registry gone")))
    line, = ship.default_release(git_repo, "2030-01-05T12:00:00Z", "c0ffee")
    assert line.startswith("claim: not released (OSError: registry gone)")
