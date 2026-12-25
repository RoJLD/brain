"""brain ship --run --train (brain.mergetrain, wi-brain-merge-train): independent queued PRs grouped per repo and base,
integrated as GitHub merges them, proved once on the train's head, merged together at their own heads (no push, no CI
run per PR); a red proof bisects to the guilty car (confirmed, a flaky proof sends the cars one by one), the prefix
merged, the rest the next train; a car that conflicts or whose CI proves nothing goes one by one; the base moving or
a merged tree that is not the proved one stops the train. gh, git and pytest are faked through the merger's runner
(test_ship's Fake and Hub); the integration is injected, and tested for real in test_mergetogether."""

import hashlib
import json
from pathlib import Path

import pytest
from brain import cli, mergeready, mergetogether, mergetrain, ship
from test_ship import HEAD, Fake, Hub, _gate, _merger, _queue, _sha, _suite_at

TREE = "e" * 40


@pytest.fixture(autouse=True)
def _own_temp(tmp_path, monkeypatch):
    monkeypatch.setattr(ship.tempfile, "tempdir", str(tmp_path / "tmp"))
    (tmp_path / "tmp").mkdir()


def _chain(prs) -> str:
    return hashlib.sha1(",".join(str(p) for p in prs).encode()).hexdigest()


def _ran(fake, *words) -> list[list[str]]:
    """The calls of ``words`` (``gh pr merge``), the tool by its name whatever its path (``...\\gh.exe`` on
    Windows)."""
    return [c for c in fake.calls if Path(c[0]).stem.lower() == words[0] and c[1:len(words)] == list(words[1:])]


class World:
    """The hub, the runner, the queue and a fake integration: each car's chain commit names the cars merged up to it
    (``chains``); ``conflict`` and ``as_text`` make a car conflict with the driver or as text."""

    def __init__(self, tmp_path, prs, conflict=(), as_text=(), **kw):
        self.hub = Hub()
        _queue(tmp_path, *prs, hub=self.hub, **kw)
        self.fake = Fake(tmp_path, [
            (r"rev-parse --verify origin/main\^\{commit\}", lambda c, w: ship.Result(
                0, self.hub.tip.get(("acme/lab", "main"), _sha(99)) + "\n")),
            (r"rev-parse --verify \w+\^\{tree\}", lambda c, w: ship.Result(0, self.tree(c[-1].split("^")[0]) + "\n")),
            *self.hub.rules()])
        self.conflict, self.as_text = set(conflict), set(as_text)
        self.chains: dict[str, list[int]] = {}
        self.integrations: list[list[int]] = []
        self.proofs: list[list[int]] = []
        self.trees: dict[str, str] = {}

    def tree(self, commit: str) -> str:
        return self.trees.get(commit, TREE)

    def integrate(self, top, tip, heads):
        self.integrations.append([pr for pr, _ in heads])
        steps, merged = [], []
        for pr, head in heads:
            s = mergetogether.Step(pr, head)
            if pr in self.conflict:
                s.conflicts = ["a.txt"]
            else:
                s.merged = True
                merged.append(pr)
                s.github = _chain(merged)
                self.chains[s.github] = list(merged)
                if pr in self.as_text:
                    s.as_text = ["CHANGELOG.md"]
            steps.append(s)
        return (steps[-1].github if steps else tip), steps

    def prover(self, bad=(), answers=None):
        """A proof that fails when the chain holds a car of ``bad``; ``answers``: a list of results taken first."""
        answers = list(answers or [])

        def prove(top, base_ref, sha):
            self.proofs.append(self.chains[sha])
            if answers:
                return answers.pop(0)
            if set(self.chains[sha]) & set(bad):
                return "fail", "1 failed"
            return "pass", "green"
        return prove

    def run(self, size=8, prove=None, gate=None, real=False, **kw):
        """The trains on a fake integration; the proof ``prove``, else a green one, else (``real``) the module's."""
        m = _merger(self.fake, gate=gate, train=size, **kw)
        trains = mergetrain.Trains(m, size, integrate=self.integrate,
                                   prove=None if real else prove or self.prover())
        self.merger, self.trains = m, trains
        go = trains.run()
        return m, go

    def status(self):
        return {int(e["pr"]): e["status"] for e in ship.entries()}


def test_a_green_train_merges_each_car_at_its_own_head_with_no_push_and_one_proof(tmp_path):
    w = World(tmp_path, [1, 2, 3])
    m, go = w.run()
    assert go and w.status() == {1: "merged", 2: "merged", 3: "merged"}
    assert w.proofs == [[1, 2, 3]]                       # one proof, on the train's head
    assert w.hub.pushes == [] and not _ran(w.fake, "git", "push")
    merges = _ran(w.fake, "gh", "pr", "merge")
    assert [c[3] for c in merges] == ["1", "2", "3"] and all(c[-1] == HEAD for c in merges)
    rep = m.report.trains[0]
    assert rep.cars == [1, 2, 3] and rep.merged == [1, 2, 3] and rep.proof == "pass" and rep.head == _chain([1, 2, 3])
    e = {int(x["pr"]): x for x in ship.entries()}
    assert e[2]["train"]["train"] == [1, 2, 3] and e[2]["train"]["proved"] == _chain([1, 2, 3])
    # each merge joins ship's batch, before -> after chained on the hub's tips
    batch = m.batches[("acme/lab", "main")]
    assert [b.after for b in batch] == [_sha(101), _sha(102), _sha(103)]
    assert [b.before for b in batch] == [_sha(99), _sha(101), _sha(102)]
    assert json.loads(json.dumps(m.report.to_json()))["trains"][0]["merged"] == [1, 2, 3]


def test_a_car_says_the_fields_its_own_merge_chose(tmp_path):
    clause = "; 1 field(s) both sides changed, to check by eye (wi-a status)"
    w = World(tmp_path, [1, 2])
    m, _ = w.run(gate=_gate(by_eye=clause))
    assert w.status() == {1: "merged", 2: "merged"}
    assert all(x["reason"].startswith("in a train of 2") and x["reason"].endswith(clause) for x in m.report.done)


def test_the_trains_size_caps_a_train_and_the_rest_rides_the_next(tmp_path):
    w = World(tmp_path, [1, 2, 3, 4, 5])
    m, _ = w.run(size=2)
    assert [t.cars for t in m.report.trains] == [[1, 2], [3, 4], [5]]
    assert set(w.status().values()) == {"merged"}


def test_a_car_whose_ci_is_skipped_or_neutral_only_goes_one_by_one(tmp_path):
    w = World(tmp_path, [1])
    w.hub.pr("acme/lab", 2, checks="SKIPPED")
    ship.enqueue("acme/lab", 2, str(tmp_path / "acme-lab"), "origin", "PR 2", "feat-2")
    m, _ = w.run()
    assert m.report.trains[0].cars == [1]
    e = {int(x["pr"]): x for x in ship.entries()}
    assert e[2]["status"] == "queued" and "concluded with success" in e[2]["reason"]
    assert (ship._key("acme/lab", 2)) in w.trains.solo


@pytest.mark.parametrize("rollup, proved", [
    ([{"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "SKIPPED"}], False),
    ([{"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "NEUTRAL"},
      {"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "SKIPPED"}], False),
    ([{"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "SKIPPED"},
      {"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "SUCCESS"}], True),
    ([{"__typename": "StatusContext", "state": "SUCCESS"}], True),
    # wi-brain-ship-stamps-across-machines: the review stamp's status (brain review stamp --pr) is no CI run
    ([{"__typename": "StatusContext", "context": "brain/review", "state": "SUCCESS"},
      {"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "SKIPPED"}], False),
    ([{"__typename": "StatusContext", "context": "brain/review", "state": "SUCCESS"}], False),
    ([], False), (None, False), ("garbage", False), ([None, 3], False)])
def test_a_ci_proves_a_head_only_with_one_success(rollup, proved):
    assert mergetrain.ci_proved(rollup) is proved


def test_a_no_ci_repos_car_boards_on_the_trains_local_proof(tmp_path):
    w = World(tmp_path, [1, 2], checks="SKIPPED")

    def gate(top, pr, slug, remote, view):
        data = view(pr, slug, top)
        g = mergeready.Gate(int(pr), slug, data["headRefOid"], data["baseRefName"])
        g.add("ci", False, mergeready.no_ci_detail(slug), local=True)
        g.add("fresh", False, "main moved under a.txt")
        return g
    m, _ = w.run(gate=gate)
    assert w.status() == {1: "merged", 2: "merged"}
    stamp = json.loads(mergeready.stamp_path("acme/lab", HEAD).read_text())
    assert stamp["local"] == ["ci"] and stamp["together"]["train"] == [1, 2]


def test_a_conflicting_car_goes_one_by_one_and_the_others_are_integrated_again_without_it(tmp_path):
    w = World(tmp_path, [1, 2, 3, 4], conflict={2}, as_text={3})
    m, _ = w.run()
    assert w.integrations == [[1, 2, 3, 4], [1, 4]]
    assert m.report.trains[0].cars == [1, 4] and sorted(m.report.trains[0].solo) == [2, 3]
    st = {int(x["pr"]): x for x in ship.entries()}
    assert st[2]["status"] == "queued" and "conflicts after #1 on a.txt" in st[2]["reason"]
    assert "CHANGELOG.md" in st[3]["reason"]
    assert st[1]["status"] == st[4]["status"] == "merged"


def test_every_block_of_the_gate_but_fresh_refuses_a_car_as_ship_does(tmp_path):
    w = World(tmp_path, [1, 2])
    gates = {1: ("review",), 2: ("fresh",)}

    def gate(top, pr, slug, remote, view):
        return _gate(blocks=gates[int(pr)])(top, pr, slug, remote, view)
    m, _ = w.run(gate=gate)
    assert w.status() == {1: "refused", 2: "merged"}


def test_a_red_proof_bisects_to_the_guilty_car_merges_the_prefix_and_the_rest_rides_the_next_train(tmp_path):
    w = World(tmp_path, [1, 2, 3, 4, 5, 6, 7, 8])
    m, _ = w.run(prove=w.prover(bad={6}))
    assert w.status() == {1: "merged", 2: "merged", 3: "merged", 4: "merged", 5: "merged", 6: "failed",
                          7: "merged", 8: "merged"}
    first = m.report.trains[0]
    assert first.culprit == 6 and first.merged == [1, 2, 3, 4, 5] and first.back == [7, 8]
    # the head, log2(8) = 3 bisection proofs, one confirmation; then the next train's single proof
    assert w.proofs == [[1, 2, 3, 4, 5, 6, 7, 8], [1, 2, 3, 4], [1, 2, 3, 4, 5, 6], [1, 2, 3, 4, 5],
                        [1, 2, 3, 4, 5, 6], [7, 8]]
    e6 = next(x for x in ship.entries() if int(x["pr"]) == 6)
    assert "bisection" in e6["reason"] and "1 failed" in e6["reason"]
    assert m.report.trains[1].cars == [7, 8] and m.report.trains[1].merged == [7, 8]


def test_a_guilty_first_car_merges_nothing_before_it(tmp_path):
    w = World(tmp_path, [1, 2])
    m, _ = w.run(prove=w.prover(bad={1}))
    assert w.status() == {1: "failed", 2: "merged"}
    assert m.report.trains[0].merged == [] and m.report.trains[0].culprit == 1


def test_a_flaky_proof_names_no_guilty_car_and_sends_the_cars_one_by_one(tmp_path):
    w = World(tmp_path, [1, 2])
    m, _ = w.run(prove=w.prover(answers=[("fail", "1 failed"), ("pass", "green")]))
    rep = m.report.trains[0]
    assert rep.culprit is None and rep.merged == [] and sorted(rep.solo) == [1, 2] and "flaky" in rep.detail
    assert w.status() == {1: "queued", 2: "queued"} and not _ran(w.fake, "gh", "pr", "merge")


@pytest.mark.parametrize("answers", [[("error", "pytest: no answer in 3600 s")],
                                     [("fail", "1 failed"), ("error", "no worktree")]])
def test_a_proof_that_cannot_run_sends_the_cars_one_by_one(tmp_path, answers):
    w = World(tmp_path, [1, 2, 3])
    m, _ = w.run(prove=w.prover(answers=answers))
    assert w.status() == {1: "queued", 2: "queued", 3: "queued"} and not _ran(w.fake, "gh", "pr", "merge")
    assert sorted(m.report.trains[0].solo) == [1, 2, 3]


def test_the_base_moving_under_the_train_stops_it_and_its_cars_ride_the_next(tmp_path):
    w = World(tmp_path, [1, 2, 3])
    real = w.hub.merge

    def merge_and_move(cmd, cwd):   # after #1, another merger lands a commit on main
        r = real(cmd, cwd)
        if cmd[3] == "1":
            w.hub.tip[("acme/lab", "main")] = _sha(500)
        return r
    w.fake.rules.insert(0, (r"^gh pr merge", merge_and_move))
    m, _ = w.run()
    first = m.report.trains[0]
    assert first.merged == [1] and first.back == [2, 3] and "moved under the train" in first.stopped
    assert m.report.trains[1].tip == _sha(500) and m.report.trains[1].merged == [2, 3]


def test_a_merged_tree_that_is_not_the_proved_one_stops_the_train(tmp_path):
    w = World(tmp_path, [1, 2, 3])
    w.trees[_sha(102)] = "d" * 40   # GitHub's merge of #2 is not the proved chain's tree
    m, _ = w.run(size=3)
    first = m.report.trains[0]
    assert first.merged == [1, 2] and first.back == [3] and "not the proved tree" in first.stopped


def test_a_merge_refused_twice_fails_that_car_and_sends_the_rest_to_the_next_train(tmp_path):
    w = World(tmp_path, [1, 2, 3])
    w.fake.rules.insert(0, (r"^gh pr merge 2 ", lambda c, cwd: ship.Result(1, "", "required review")))
    slept = []
    m, _ = w.run(sleep=slept.append)
    assert w.status() == {1: "merged", 2: "failed", 3: "merged"}
    assert m.report.trains[0].back == [3] and slept == [mergetrain.MERGE_RETRY]
    assert len([c for c in _ran(w.fake, "gh", "pr", "merge") if c[3] == "2"]) == 2


def test_a_merge_refused_once_while_github_computes_merges_on_the_retry(tmp_path):
    w = World(tmp_path, [1, 2])
    tries = []

    def unknown_once(cmd, cwd):
        tries.append(cmd)
        return ship.Result(1, "", "Pull request is not mergeable yet") if len(tries) == 1 else w.hub.merge(cmd, cwd)
    w.fake.rules.insert(0, (r"^gh pr merge 2 ", unknown_once))
    m, _ = w.run()
    assert w.status() == {1: "merged", 2: "merged"} and len(tries) == 2


def test_a_full_batch_runs_the_suite_and_a_red_one_stops_the_run(tmp_path):
    w = World(tmp_path, [1, 2, 3])
    w.fake.rules = [r for r in w.fake.rules if r[0] != r"^pytest-suite"]
    m = _merger(w.fake, batch=2, train=8, suite=_suite_at(w.fake, bad=lambda sha: True))
    go = mergetrain.Trains(m, 8, integrate=w.integrate, prove=w.prover()).run()
    assert not go and "full suite is not green" in m.report.stopped
    assert m.report.suites and m.report.suites[0]["prs"] == [1, 2, 3]


def test_the_real_proof_runs_the_targeted_tests_from_the_base_in_a_worktree_of_the_trains_head(tmp_path):
    w = World(tmp_path, [1, 2])
    w.fake.rules.insert(0, (r"diff --name-only", ship.Result(0, "src/a.py\n")))
    m, _ = w.run(real=True)
    w2 = mergetrain.Trains(m, 8)
    assert w2.prove == w2._prove
    test = w.fake.ran(r"-m brain test --changed origin/main --repo-dir \S+ --strict")
    assert len(test) == 1 and w.status() == {1: "merged", 2: "merged"}
    assert any(c.endswith(_chain([1, 2])) for c in w.fake.ran(r"worktree add"))


def _whole(world, ran=4, of=4, bad=()):
    """``brain test --json``'s answer on the scratch it runs in: ``ran`` modules of a suite ``of`` so many, red when the
    chain at its commit holds a car of ``bad``."""
    def answer(cmd, cwd):
        head = world.fake.at[str(Path(cwd))]
        rc = 1 if set(world.chains[head]) & set(bad) else 0
        out = json.dumps({"head": head, "suite_size": of, "ran": ran, "rc": rc})
        return ship.Result(rc, out, "1 failed" if rc else "")
    world.fake.rules.insert(0, (r"brain test --changed", answer))


def _suites(world) -> list[str]:
    return [c[-1] for c in world.fake.calls if c[0] == "pytest-suite"]


def test_a_proof_that_ran_the_whole_suite_is_the_batchs_full_suite_on_the_same_tree(tmp_path):
    """wi-brain-train-parallel-proof: every proof of the engine's trains widened to the whole suite, and the full suite
    then ran the same modules on the same tree again, as long as the proof."""
    w = World(tmp_path, [1, 2, 3])
    _whole(w)
    m, _ = w.run(real=True)
    assert m.report.trains[0].detail == "the whole suite green"
    assert m.verify(("acme/lab", "main")) and _suites(w) == []
    s = m.report.suites[0]
    assert (s["result"], s["prs"], s["sha"]) == ("pass", [1, 2, 3], _sha(103))
    assert _chain([1, 2, 3])[:8] in s["detail"] and "not run again" in s["detail"]
    # known of the train's last merge alone: the proof saw no other car's tree
    assert m.known == {_sha(103): _chain([1, 2, 3])}


@pytest.mark.parametrize("ran, of", [(3, 4), (0, 0)])
def test_a_proof_of_a_part_of_the_suite_leaves_the_full_suite_to_run(tmp_path, ran, of):
    w = World(tmp_path, [1, 2])
    _whole(w, ran, of)
    m, _ = w.run(real=True)
    assert m.report.trains[0].detail == "the targeted tests green"
    assert m.verify(("acme/lab", "main")) and _suites(w) == [_sha(102)]


@pytest.mark.parametrize("got", ["f" * 40, ""], ids=["another", "unreadable"])
def test_a_merge_whose_tree_is_not_the_proved_one_has_its_full_suite_run(tmp_path, got):
    w = World(tmp_path, [1, 2])
    _whole(w)
    w.trees[_sha(102)] = got
    m, _ = w.run(real=True)
    assert "is not the proved tree" in m.report.trains[0].stopped and m.known == {}
    assert m.verify(("acme/lab", "main")) and _suites(w) == [_sha(102)]


def test_after_a_bisection_the_prefixs_own_proof_is_its_full_suite(tmp_path):
    w = World(tmp_path, [1, 2, 3])
    _whole(w, bad={3})
    m, _ = w.run(real=True)
    assert m.report.trains[0].culprit == 3 and m.report.trains[0].merged == [1, 2]
    assert m.known == {_sha(101): _chain([1]), _sha(102): _chain([1, 2])}   # the bisection proved both
    assert m.verify(("acme/lab", "main")) and _suites(w) == []


def test_a_part_of_the_suite_after_a_whole_one_is_said_a_part(tmp_path):
    """Two trains of one run: the second proof ran a part, though the first ran the whole."""
    w = World(tmp_path, [1, 2])
    _whole(w, 3, 4)
    m = _merger(w.fake, train=1)
    m.whole.add(_sha(7))
    mergetrain.Trains(m, 1, integrate=w.integrate).run()
    assert [t.detail for t in m.report.trains] == ["the targeted tests green"] * 2


def test_a_merge_after_the_proved_one_has_the_full_suite_run(tmp_path):
    w = World(tmp_path, [1, 2])
    _whole(w)
    m, _ = w.run(real=True)
    key = ("acme/lab", "main")
    m.batches[key].append(ship.Merged(m.batches[key][-1].entry, _sha(102), _sha(103)))   # one by one, after the train
    assert m.verify(key) and _suites(w) == [_sha(103)]


def test_the_real_proof_regenerates_a_graph_stores_views_and_puts_them_back(tmp_path):
    w = World(tmp_path, [1])

    def add(cmd, cwd):   # the scratch is a graph store
        scratch = Path(cmd[-2])
        scratch.mkdir(parents=True, exist_ok=True)
        (scratch / "notes" / "graph").mkdir(parents=True)
        (scratch / "notes" / "graph" / "schema.yaml").write_text("v: 1\n")
        w.fake.at[str(scratch)] = cmd[-1]
        return ship.Result(0)
    w.fake.rules.insert(0, (r"worktree add", add))
    w.fake.rules.insert(0, (r"diff --name-only", ship.Result(0, "notes/graph/nodes/work.yaml\n")))
    w.run(real=True)
    assert w.fake.ran(r"refresh --offline --no-tidy") and w.fake.ran(r"reset --hard")
    assert w.fake.ran(r"clean -ffdxq$")   # the views that git ignores too
    assert w.status() == {1: "merged"}


def test_the_real_proof_says_a_refused_refresh_fails_and_a_missing_tool_is_an_error(tmp_path):
    w = World(tmp_path, [1])
    m = _merger(w.fake, train=8)
    t = mergetrain.Trains(m, 8)
    (tmp_path / "g").mkdir()

    def add(cmd, cwd):
        scratch = Path(cmd[-2])
        (scratch / "notes" / "graph").mkdir(parents=True)
        (scratch / "notes" / "graph" / "schema.yaml").write_text("v: 1\n")
        return ship.Result(0)
    w.fake.rules.insert(0, (r"worktree add", add))
    w.fake.rules.insert(0, (r"refresh --offline", ship.Result(1, "", "store does not load")))
    assert t._prove(tmp_path / "g", "origin/main", _sha(5)) == (
        "fail", "brain refresh (the views regenerated, the store checked): store does not load")
    w.fake.rules[0] = (r"refresh --offline", ship.Result(127, "", "python: not found"))
    assert t._prove(tmp_path / "g", "origin/main", _sha(5))[0] == "error"


def test_a_train_of_generated_views_only_runs_no_test(tmp_path):
    w = World(tmp_path, [1])
    w.fake.rules.insert(0, (r"diff --name-only", ship.Result(0, "notes/kanban_graph.md\nnotes/_generated_x.yaml\n")))

    def add(cmd, cwd):
        scratch = Path(cmd[-2])
        (scratch / "notes").mkdir(parents=True)
        (scratch / "notes" / "kanban_graph.md").write_text("<!-- GENERATED by `research_graph kanban --write` -->\n")
        return ship.Result(0)
    w.fake.rules.insert(0, (r"worktree add", add))
    m, _ = w.run(real=True)
    assert not w.fake.ran(r"brain test --changed") and m.report.trains[0].detail.endswith("no test")


def test_the_merger_runs_the_trains_first_then_one_by_one_what_no_train_took(tmp_path, monkeypatch):
    w = World(tmp_path, [1, 2], conflict={2})
    monkeypatch.setattr(mergetogether, "integrate", w.integrate)
    monkeypatch.setattr(mergetrain.Trains, "_prove", lambda self, top, base_ref, sha: ("pass", "green"))
    m = _merger(w.fake, train=8)
    rep = m.run()
    assert [t.cars for t in rep.trains] == [[1]]
    assert w.status() == {1: "merged", 2: "merged"}   # #2 shipped one by one after the train
    assert [d["pr"] for d in rep.done] == [1, 2]


def test_the_cli_refuses_train_without_run_or_below_one_and_the_dry_run_names_the_trains(tmp_path, capsys):
    _queue(tmp_path, 7)
    assert cli.main(["ship", "7", "--train", "3"]) == 2
    assert "--train" in capsys.readouterr().err
    assert cli.main(["ship", "--run", "--train", "0"]) == 2
    assert cli.main(["ship", "--run", "--train", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "first the trains (at most 8 cars each" in out
    assert cli.main(["ship", "--run", "--dry-run"]) == 0
    assert "trains" not in capsys.readouterr().out
