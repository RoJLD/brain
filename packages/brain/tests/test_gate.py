"""brain gate: the pre-push checks in one call. Each step passes, fails (its own reason and next command) or is
skipped (it does not apply, or --skip); the gate exits 0 only when no step failed, whichever step it is (every path
through the door refused alike), writes each step's log and verdict.json, and says three lines. git runs for real on
a local repository with a local bare origin; the steps' brain commands go through a faked runner."""

import contextlib
import io
import json
import os
import re
import shutil
from pathlib import Path

import pytest
from brain import brief, cli, gate, projects, review, ship, verdict
from conftest import NO_LOCKS, git_init, run_git

STAMPED = {"findings": 2, "fixed": 2, "contested": 0}
_TEMPLATE: dict[str, tuple[Path, str]] = {}


@pytest.fixture(scope="module")
def _template(tmp_path_factory):
    """A clone of a local bare origin, on a branch with one commit past origin/main: made once per module, copied by
    each test (git costs seconds a call on a loaded Windows machine)."""
    root = tmp_path_factory.mktemp("gate-template")
    origin = git_init(root / "origin.git", bare=True)
    work = git_init(root / "work")
    (work / "a.py").write_text("A = 1\n", encoding="utf-8")
    run_git(work, "add", "-A")
    run_git(work, "commit", "-q", "-m", "init")
    run_git(work, "remote", "add", "origin", str(origin))
    run_git(work, "push", "-q", "origin", "main")
    run_git(work, "fetch", "-q", "origin")
    run_git(work, "switch", "-q", "-c", "feat")
    (work / "a.py").write_text("A = 2\n", encoding="utf-8")
    run_git(work, "commit", "-q", "-am", "change")
    return work, run_git(work, "rev-parse", "HEAD").strip()


@pytest.fixture
def repo(_template, tmp_path, monkeypatch):
    """The template's copy; the runs' logs under the test's own temporary folder."""
    monkeypatch.setattr(verdict.tempfile, "tempdir", str(tmp_path / "tmp"))
    (tmp_path / "tmp").mkdir()
    work = Path(shutil.copytree(_template[0], tmp_path / "work", ignore=NO_LOCKS))
    _TEMPLATE[str(work)] = (work, _template[1])
    return work


def head(repo: Path) -> str:
    return _TEMPLATE[str(repo)][1] if str(repo) in _TEMPLATE else run_git(repo, "rev-parse", "HEAD").strip()


class Fake:
    """The runner: every brain step green unless a rule (a pattern on the command line) answers otherwise."""

    def __init__(self, rules=None):
        self.rules = dict(rules or {})
        self.calls: list[str] = []
        self.exes: set[str] = set()   # the interpreters that ran the brain steps

    def __call__(self, cmd, cwd=None, timeout=0, env=None):
        line = " ".join(str(c) for c in cmd[1:])
        self.calls.append(line)
        self.exes.add(str(cmd[0]))
        for pattern, answer in self.rules.items():
            if re.search(pattern, line):
                return answer(cmd, cwd) if callable(answer) else answer
        if "merge-check" in line:
            return ship.Result(0, json.dumps({"base": "origin/main", "base_sha": "c" * 40, "behind": False,
                                              "lost": [], "lost_ids": []}))
        if "audit --diff" in line:
            return ship.Result(0, "== scout\nscout: 0 to fix in this PR (0 NEW, 0 LEFT), 0 deferred\n")
        if " test --changed" in line:
            return ship.Result(0, "brain test: tests/test_a.py\n3 passed in 0.5s\n")
        return ship.Result(0, "", "")


def make(repo, fake=None, public=(False, ""), stamp_valid=False, **kw):
    return gate.Gate(repo, runner=fake or Fake(), is_public=lambda top: public,
                     stamp_valid=lambda slug, sha: stamp_valid, **kw)


def stamp(repo, **counts):
    c = {**STAMPED, **counts}
    review.stamp(head(repo), c["findings"], c["fixed"], c["contested"])


def by_name(report) -> dict:
    return {s.name: s for s in report.steps}


def test_every_step_green_passes_with_three_lines_and_the_logs(repo):
    stamp(repo)
    g = make(repo)
    r = g.run()
    assert r.ok and [s.name for s in r.steps] == list(gate.STEPS)
    steps = by_name(r)
    assert steps["views"].ok is None and steps["views"].detail == "no graph store"
    assert steps["public"].ok is None and steps["public"].detail == "not a public repo"
    assert all(steps[n].ok for n in ("clean", "merge-check", "review", "audit", "tests"))
    lines = r.lines()
    assert len(lines) == 3
    assert lines[0].startswith("gate: PASSED 5/5 (clean, merge-check, review, audit, tests); skipped: views (no "
                               "graph store), public (not a public repo), contract (no contract registry); logs: ")
    assert lines[1] == "failed: none" and lines[2].startswith("next: git push")
    logs = sorted(p.name for p in g.folder.iterdir())
    assert logs == ["1-clean.log", "2-merge-check.log", "3-review.log", "4-audit.log", "5-tests.log", "verdict.json"]
    assert json.loads((g.folder / "verdict.json").read_text(encoding="utf-8"))["ok"] is True
    assert "exit: 0" in (g.folder / "4-audit.log").read_text(encoding="utf-8")
    assert g.folder.parent == verdict.scratch_root("gate")


def _dirty(repo, fake):
    (repo / "a.py").write_text("A = 3\n", encoding="utf-8")


def _untracked(repo, fake):
    (repo / "new_module.py").write_text("B = 1\n", encoding="utf-8")


def _merge_checks(fake):
    """The runner's merge-check answered by the real command, in this process: git judges what is behind and lost."""
    def real(cmd, cwd):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = cli.main([str(c) for c in cmd[3:]])
        return ship.Result(rc, out.getvalue())
    fake.rules["merge-check"] = real
    return fake


def _advance(repo, files, msg="main moves on"):
    """A commit on origin/main past the branch's merge base; the branch checked out again."""
    origin = repo.parent / "origin.git"
    if not origin.exists():   # its own: the template's origin is every test's
        shutil.copytree(run_git(repo, "remote", "get-url", "origin").strip(), origin, ignore=NO_LOCKS)
        run_git(repo, "remote", "set-url", "origin", str(origin))
    run_git(repo, "switch", "-q", "--detach", "origin/main")
    for name, text in files.items():
        (repo / name).write_text(text, encoding="utf-8")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", msg)
    run_git(repo, "push", "-q", "origin", "HEAD:main")
    run_git(repo, "switch", "-q", "feat")


def _behind(repo, fake):
    """origin/main changed the line the branch changed: a conflict."""
    _advance(repo, {"a.py": "A = 9\n"})
    _merge_checks(fake)


def _lost(repo, fake):
    fake.rules["merge-check"] = ship.Result(1, json.dumps({"base": "origin/main", "base_sha": "c" * 40,
                                                           "behind": False, "lost": [{"path": "CHANGELOG.md"}],
                                                           "lost_ids": []}))


def _garbage(repo, fake):
    fake.rules["merge-check"] = ship.Result(2, "", "brain merge-check: not a git repo")


def _no_stamp(repo, fake):
    review.stamp_file(head(repo)).unlink()


def _open(repo, fake):
    stamp(repo, findings=3, fixed=1)


def _audit(repo, fake):
    fake.rules["audit --diff"] = ship.Result(1, "NEW P1 feature.links x.py\nscout: 1 to fix in this PR (1 NEW, 0 "
                                                "LEFT), 0 deferred\n")


def _tests(repo, fake):
    fake.rules[" test --changed"] = ship.Result(1, "FAILED tests/test_a.py::test_one - assert 1 == 2\n"
                                                   "1 failed, 2 passed in 0.4s\n")


FAILURES = {
    "clean": (_dirty, "file(s) changed or untracked", "git add -A"),
    "clean-untracked": (_untracked, "new_module.py", "git add -A"),
    "merge-check": (_behind, "behind origin/main: 1 file(s) conflict", "git merge origin/main"),
    "merge-check-lost": (_lost, "1 line(s), node change(s) or id(s) of origin/main lost", "brain merge-check"),
    "merge-check-garbage": (_garbage, "not a git repo", "brain merge-check"),
    "review": (_no_stamp, "no review stamp for HEAD", "brain review stamp"),
    "review-open": (_open, "2 finding(s) left open", "brain review stamp HEAD"),
    "audit": (_audit, "scout: 1 to fix in this PR (1 NEW, 0 LEFT)", "brain audit --diff origin/main"),
    "tests": (_tests, "1 failed, 2 passed: tests/test_a.py::test_one", "python -m pytest tests/test_a.py::test_one"),
}


@pytest.mark.parametrize("case", sorted(FAILURES))
def test_any_step_that_fails_fails_the_gate_with_its_reason_and_next_command(repo, case):
    """The door's every path: whichever step fails, the gate fails, the others still run, the verdict names it."""
    stamp(repo)
    fake = Fake()
    setup, why, nxt = FAILURES[case]
    setup(repo, fake)
    r = make(repo, fake).run()
    name = "merge-check" if case.startswith("merge-check") else case.split("-")[0]
    failed = [s for s in r.steps if s.ok is False]
    assert not r.ok and [s.name for s in failed] == [name]
    assert len(r.steps) == len(gate.STEPS)   # the others ran
    lines = r.lines()
    assert lines[0].startswith("gate: FAILED 4/5") and why in lines[1] and lines[1].startswith(f"failed: {name}: ")
    assert lines[2].startswith("next: ") and nxt in lines[2]
    assert Path(failed[0].log).is_file()


# --- a branch behind the base (wi-brain-gate-before-push) ---

def test_a_branch_merely_behind_passes_and_is_told_so(repo):
    """Main moved on other files: no conflict and no rule asks for the merge, so the gate sends no one to make it."""
    stamp(repo)
    _advance(repo, {"b.py": "B = 1\n"})
    fake = _merge_checks(Fake())
    r = make(repo, fake).run()
    step = by_name(r)["merge-check"]
    assert r.ok and step.ok and step.told and not step.next
    assert step.detail == ("behind origin/main by 1 commit(s), on other files only: no conflict, no rule asks for a "
                           "merge; nothing lost")
    lines = r.lines()
    assert len(lines) == 3 and lines[1] == f"failed: none; to see: merge-check: {step.detail}"
    assert lines[2].startswith("next: git push")
    mb = run_git(repo, "merge-base", "HEAD", "origin/main").strip()
    assert [c for c in fake.calls if "merge-check" in c][1].endswith(f"--base {mb} --no-fetch --json")


def test_a_branch_behind_with_a_conflict_or_a_file_both_changed_is_sent_to_merge(repo):
    stamp(repo)
    _advance(repo, {"a.py": "A = 9\n"})
    step = by_name(make(repo, _merge_checks(Fake())).run())["merge-check"]
    assert step.ok is False and step.detail == "behind origin/main: 1 file(s) conflict with it (a.py)"
    assert step.next == "git merge origin/main, resolve, commit, then brain gate"


def test_a_file_both_changed_without_a_conflict_is_the_rule_of_merge_ready(repo):
    """brain merge-ready refuses such a head (its fresh check): the gate says it before the push."""
    body = "".join(f"{n}\n" for n in range(40))
    _advance(repo, {"long.py": body}, "a long file")
    run_git(repo, "merge", "-q", "--no-edit", "origin/main")
    (repo / "long.py").write_text(body.replace("39\n", "39 the branch\n"), encoding="utf-8")
    run_git(repo, "commit", "-q", "-am", "its end")
    _TEMPLATE.pop(str(repo))   # a new HEAD
    stamp(repo)
    _advance(repo, {"long.py": "0 main\n" + body[2:]}, "its start")
    step = by_name(make(repo, _merge_checks(Fake())).run())["merge-check"]
    assert step.ok is False and step.detail == ("behind origin/main: it moved under 1 file(s) the branch changes "
                                                "(long.py): brain merge-ready asks for the merge")


def test_a_branch_behind_that_lost_what_it_had_merged_still_fails(repo):
    """Merely behind now, but an earlier merge dropped a line of main's CHANGELOG: that check is not skipped."""
    _advance(repo, {"CHANGELOG.md": "# Changelog\n\n- one\n"}, "one")
    run_git(repo, "merge", "-q", "-s", "ours", "--no-edit", "origin/main")
    _TEMPLATE.pop(str(repo))
    stamp(repo)
    _advance(repo, {"b.py": "B = 1\n"})
    step = by_name(make(repo, _merge_checks(Fake())).run())["merge-check"]
    assert step.ok is False and "of origin/main lost" in step.detail and "brain merge-check --base" in step.next


def test_a_push_guard_s_rule_asks_for_the_merge_too(repo, monkeypatch):
    from brain import mergecheck
    stamp(repo)
    _advance(repo, {"b.py": "B = 1\n"})
    monkeypatch.setattr(mergecheck, "stale", lambda *a, **k: "the merge 1234 resolved x against a stale base")
    step = by_name(make(repo, _merge_checks(Fake())).run())["merge-check"]
    assert step.ok is False and step.detail.endswith("the merge 1234 resolved x against a stale base")


def test_a_comparison_that_cannot_be_made_asks_for_the_merge_as_before(repo, monkeypatch):
    from brain import mergeready
    stamp(repo)
    _advance(repo, {"b.py": "B = 1\n"})

    def boom(*a):
        raise mergeready.GateError("git merge-tree: too old")
    monkeypatch.setattr(mergeready, "stale_files", boom)
    step = by_name(make(repo, _merge_checks(Fake())).run())["merge-check"]
    assert step.ok is False and "could not be compared (git merge-tree: too old)" in step.detail


# --- a field both sides changed (wi-brain-merge-check-both-changed) ---

BOTH = {"path": "notes/graph/nodes/work.yaml", "line": 0, "text": "wi-a status: doing", "both": True}


def _found(rc, *lost):
    return ship.Result(rc, json.dumps({"base": "origin/main", "base_sha": "c" * 40, "behind": False, "lost": list(lost),
                                       "lost_ids": []}))


def test_a_field_both_sides_changed_passes_and_is_told_a_lost_one_beside_it_fails(repo):
    stamp(repo)
    r = make(repo, Fake({"merge-check": _found(0, BOTH)})).run()
    step = by_name(r)["merge-check"]
    assert r.ok and step.ok and step.told
    assert step.detail == ("holds origin/main (cccccccc), nothing lost; 1 field(s) both sides changed, to check by eye "
                           "(wi-a status)")
    assert "to see: merge-check: " in r.lines()[1]
    lost = {**BOTH, "text": "wi-a props.priority: P1", "both": False}
    r = make(repo, Fake({"merge-check": _found(1, BOTH, lost)})).run()
    step = by_name(r)["merge-check"]
    assert not r.ok and step.ok is False
    assert step.detail == ("1 line(s), node change(s) or id(s) of origin/main lost; 1 field(s) both sides changed, to "
                           "check by eye (wi-a status)")


def test_a_branch_behind_still_tells_the_fields_to_check_by_eye(repo, monkeypatch):
    from brain import mergecheck
    stamp(repo)
    _advance(repo, {"b.py": "B = 1\n"})
    behind = ship.Result(1, json.dumps({"base": "origin/main", "base_sha": "c" * 40, "behind": True, "lost": [],
                                        "lost_ids": []}))
    fake = Fake({r"merge-check.*--base origin/main": behind, r"merge-check.*--no-fetch": _found(0, BOTH)})
    step = by_name(make(repo, fake).run())["merge-check"]
    assert step.ok and "behind origin/main by 1 commit(s)" in step.detail and "(wi-a status)" in step.detail
    # sent to merge the base again: told now, the next merge leaves the field out of what is compared
    monkeypatch.setattr(mergecheck, "stale", lambda *a, **k: "a merge resolved against a stale base")
    step = by_name(make(repo, fake).run())["merge-check"]
    assert step.ok is False and "against a stale base; 1 field(s) both sides changed" in step.detail


# --- the contract check the CI makes (wi-brain-gate-before-push) ---

NEED = {"id": "cli", "change": "changed", "v": [None, None], "resolved": "",
        "need": "needs a 'Contract: cli adr-<id>' line", "detail": []}


def _contracts(repo, changes=(), stale=(), rc=None, body="", pr=True):
    """The engine's repo as the gate sees it (a lock folder), its contract check and gh answered: the check resolves
    ``changes`` when the PR's body it is given names a Contract line."""
    from brain import contracts
    lock = repo / contracts.LOCK_PATH
    lock.mkdir(parents=True)
    (lock / "_lock.json").write_text('{"v": 2}\n', encoding="utf-8")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", "the lock")
    _TEMPLATE.pop(str(repo), None)
    stamp(repo)

    def check(cmd, cwd):
        given = Path(cmd[cmd.index("--pr-body") + 1]).read_text(encoding="utf-8") if "--pr-body" in cmd else ""
        rows = [{**c, "resolved": "Contract: cli adr-x" if "Contract: cli adr-x" in given else c["resolved"]}
                for c in changes]
        bad = [c for c in rows if not c["resolved"]]
        return ship.Result(rc if rc is not None else int(bool(bad or stale)),
                           json.dumps({"against": "x", "base": "x", "lock_at_base": True, "stale": list(stale),
                                       "changes": rows}) if rc != 2 else "", "brain contracts check: bad lock")
    return Fake({"contracts check": check,
                 "pr list": ship.Result(0, json.dumps([{"number": 5, "body": body}] if pr else []))})


def test_a_contract_change_with_no_line_is_told_and_never_fails(repo):
    fake = _contracts(repo, [NEED], pr=False)
    r = make(repo, fake).run()
    step = by_name(r)["contract"]
    assert r.ok and step.ok and step.told   # it reports: a refusal waits for 1.0
    assert step.detail == ("cli changed, no Contract line yet: put 'Contract: cli adr-<id>' in a commit or in the PR's "
                           "body (the CI's contract check fails without it)")
    assert f"to see: contract: {step.detail}" in r.lines()[1] and len(r.lines()) == 3
    mb = run_git(repo, "merge-base", "HEAD", "origin/main").strip()
    assert f"contracts check --against {mb} --repo-dir {repo} --json" in " ".join(fake.calls)


def test_the_line_in_a_commit_or_in_the_open_pr_s_body_is_enough(repo):
    fake = _contracts(repo, [{**NEED, "resolved": "Contract: cli adr-x", "need": ""}])
    r = make(repo, fake).run()   # a commit's: the check itself reads them
    step = by_name(r)["contract"]
    assert step.ok and not step.told and step.detail == "1 contract change(s), each with its Contract line"
    assert "to see" not in r.lines()[1] and not any("pr list" in c for c in fake.calls)   # no need to ask GitHub


def test_the_open_pr_s_body_is_read_when_no_commit_has_the_line(repo):
    fake = _contracts(repo, [NEED], body="What it does.\n\nContract: cli adr-x\n")
    step = by_name(make(repo, fake).run())["contract"]
    assert step.ok and not step.told and step.detail == "1 contract change(s), each with its Contract line"
    assert any(c.startswith("pr list --head feat --state open") for c in fake.calls)


def test_a_pr_without_the_line_and_a_body_that_cannot_be_read_are_told(repo):
    fake = _contracts(repo, [NEED], body="No line here.")
    step = by_name(make(repo, fake).run())["contract"]
    assert step.told and "no Contract line yet" in step.detail and "could not be read" not in step.detail
    fake.rules["pr list"] = ship.Result(4, "", "gh: not logged in")
    step = by_name(make(repo, fake).run())["contract"]
    assert step.ok and step.told and step.detail.endswith("; the open PR's body could not be read (gh: not logged in)")


def test_a_stale_lock_and_a_version_that_goes_down_are_told(repo):
    down = {**NEED, "id": "queue", "v": [2, 1], "need": "v2 -> v1: a contract's version never goes down"}
    step = by_name(make(repo, _contracts(repo, [down], stale=["cli"])).run())["contract"]
    assert step.ok and step.told
    assert step.detail.startswith("the lock is stale for cli: python -m brain contracts --write with this checkout's "
                                  "code (PYTHONPATH=packages/brain/src")   # the installed engine writes its own lock
    assert step.detail.endswith("; queue v2 -> v1: a contract's version never goes down")
    assert "no Contract line yet" not in step.detail


def test_a_contract_check_that_cannot_run_is_skipped_with_its_reason(repo):
    r = make(repo, _contracts(repo, rc=2)).run()
    step = by_name(r)["contract"]
    assert r.ok and step.ok is None and step.detail == "could not be checked: brain contracts check: bad lock"


def test_a_contract_step_that_raises_is_skipped_too_never_failed(repo, monkeypatch):
    """It fails nothing: git out of time, a folder that cannot be written."""
    fake = _contracts(repo)

    def boom(self, *more):
        raise OSError("disk gone")
    monkeypatch.setattr(gate.Gate, "_contracts_checked", boom)
    r = make(repo, fake).run()
    assert r.ok and by_name(r)["contract"].ok is None
    assert by_name(r)["contract"].detail == "could not be checked: disk gone"


def test_no_contract_change_says_so_and_the_step_can_be_skipped(repo):
    fake = _contracts(repo)
    step = by_name(make(repo, fake).run())["contract"]
    assert step.ok and not step.told and step.detail == "no contract changed"
    r = make(repo, fake, skip=("contract",)).run()
    assert not r.ok and r.skipped_on_purpose == ["contract"]


def test_the_contract_check_runs_the_checkout_s_own_engine(repo):
    """The CI installs the branch: a lock its code no longer matches is seen by that code alone."""
    seen = {}
    fake = _contracts(repo)

    def runner(cmd, cwd=None, timeout=0, env=None):
        if "contracts" in cmd:
            seen["path"] = (env or {}).get("PYTHONPATH", "")
        return fake(cmd, cwd, timeout, env)
    gate.Gate(repo, runner=runner, is_public=lambda top: (False, ""), stamp_valid=lambda s, h: False).run()
    first = seen["path"].split(os.pathsep)[:2]
    assert first == [str(repo / "packages" / "brain" / "src"), str(repo / "src")]


def test_the_brief_names_the_gate_as_the_step_before_a_push(repo):
    lines = brief._start(projects.Project(name="demo", root=repo), {"id": "wi-x"})
    assert any(x.startswith("- before each push: `brain gate`") and "only when something asks" in x
               and "in the engine's repo" in x for x in lines)


def test_a_change_the_review_scope_exempts_needs_no_stamp_and_a_code_change_still_does(repo):
    """wi-brain-gate-review-scope: the change's files (merge base..HEAD) all under review_exempt pass the review step
    with no stamp; a code file outside: no stamp, the step fails."""
    from brain import config, mergeready
    cfg = config.Config(None, Path("."), {"merge": {"repos": {"acme/lab": {"review_exempt": ["*.py"]}}}})
    seen = []

    def exempt(top, files):
        seen.append(files)
        return mergeready.review_exempt("acme/lab", cfg, files)
    r = make(repo, review_exempt=exempt).run()   # no stamp: the change is a.py alone
    step = by_name(r)["review"]
    assert r.ok and step.ok and step.detail.startswith("n/a: 1 file(s), each under merge.repos.acme/lab")
    assert seen == [["a.py"]]
    r = make(repo, review_exempt=lambda top, files: "").run()
    assert not r.ok and "no review stamp for HEAD" in by_name(r)["review"].detail
    stamp(repo, findings=2, fixed=1)   # a stamp given anyway is judged: its open finding fails the step
    r = make(repo, review_exempt=exempt).run()
    assert not r.ok and "1 finding(s) left open" in by_name(r)["review"].detail
    from brain import review   # a low filed as an item its line names holds no push
    review.stamp(run_git(repo, "rev-parse", "HEAD").strip(), 1, 0, note="- low docs open: wi-lab-typo, a word twice\n")
    step = by_name(make(repo).run())["review"]
    assert step.ok and "1 low filed as follow-up" in step.detail


def test_the_review_scope_is_read_from_config_json_by_the_origins_slug(repo, tmp_path, monkeypatch):
    """The default reader: config.json merge.repos keyed by the origin remote's owner/name."""
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"v": 1, "identity": {"owner": "ada"},
                               "merge": {"repos": {"Acme/Lab": {"review_exempt": ["**/*.py"]}}}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    run_git(repo, "remote", "set-url", "origin", "https://github.com/acme/lab.git")
    r = gate.Gate(repo, runner=Fake(), is_public=lambda top: (False, ""), stamp_valid=lambda s, h: False).run()
    assert by_name(r)["review"].ok and "merge.repos.acme/lab.review_exempt" in by_name(r)["review"].detail
    run_git(repo, "remote", "set-url", "origin", "https://github.com/acme/other.git")
    r = gate.Gate(repo, runner=Fake(), is_public=lambda top: (False, ""), stamp_valid=lambda s, h: False).run()
    assert by_name(r)["review"].ok is False


def test_views_regenerated_and_checked_in_a_graph_repo_and_a_rewritten_view_fails(repo):
    (repo / gate.GRAPH).parent.mkdir(parents=True)
    (repo / gate.GRAPH).write_text("v: 1\n", encoding="utf-8")
    (repo / "notes" / "kanban.md").write_text("old\n", encoding="utf-8")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", "store")
    _TEMPLATE.pop(str(repo))   # a new HEAD
    stamp(repo)
    fake = Fake()
    r = make(repo, fake).run()
    assert by_name(r)["views"].ok and any("refresh --offline" in c and str(repo) in c for c in fake.calls)

    def rewrite(cmd, cwd):
        (repo / "notes" / "kanban.md").write_text("new\n", encoding="utf-8")
        return ship.Result(0)
    r = make(repo, Fake({"refresh": rewrite})).run()
    v = by_name(r)["views"]
    assert not r.ok and v.ok is False and "refresh rewrote 1 file(s) (notes/kanban.md)" in v.detail
    run_git(repo, "checkout", "--", "notes/kanban.md")
    r = make(repo, Fake({"refresh": ship.Result(1, "", "check: 1 project(s) failed")})).run()
    assert by_name(r)["views"].detail == "brain refresh: check: 1 project(s) failed"


VIEW = "notes/kanban_graph.md"
GENERATED_VIEW = "<!-- GENERATED by `brain sync`. Do not edit. -->\n# Board\n{}\n"


def _graph_branch(repo: Path, commit_view: bool = False) -> None:
    """A graph store and its view on main (pushed: origin/main holds them), merged into the branch; ``commit_view``:
    the branch then commits a change to the view too."""
    run_git(repo, "switch", "-q", "main")
    (repo / gate.GRAPH).parent.mkdir(parents=True)
    (repo / gate.GRAPH).write_text("v: 1\n", encoding="utf-8")
    (repo / VIEW).write_text(GENERATED_VIEW.format("main"), encoding="utf-8")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", "store")
    origin = git_init(repo.parent / "origin.git", bare=True)   # its own: the template's origin is every test's
    run_git(repo, "remote", "set-url", "origin", str(origin))
    run_git(repo, "push", "-q", "origin", "main")
    run_git(repo, "switch", "-q", "feat")
    run_git(repo, "merge", "-q", "--no-edit", "main")
    if commit_view:
        (repo / VIEW).write_text(GENERATED_VIEW.format("feat"), encoding="utf-8")
        run_git(repo, "commit", "-q", "-am", "the view, committed")
    _TEMPLATE.pop(str(repo), None)   # a new HEAD
    stamp(repo)


def test_on_a_branch_of_a_graph_store_a_regenerated_view_stays_out_of_the_commit(repo):
    """wi-brain-lot-views-unstaged: refresh rewriting a view passes on a branch, and the next gate's clean step does
    not ask to commit it; another file refresh rewrites still fails."""
    _graph_branch(repo)

    def rewrite(cmd, cwd):
        (repo / VIEW).write_text(GENERATED_VIEW.format("regenerated"), encoding="utf-8")
        return ship.Result(0)
    r = make(repo, Fake({"refresh": rewrite})).run()
    steps = by_name(r)
    assert r.ok, r.lines()
    assert steps["views"].detail.startswith("1 view(s) regenerated in the working tree, kept out of the commit "
                                            "(brain views --reset before a merge of origin/main)")
    r = make(repo).run()   # the view is still changed in the working tree
    assert r.ok and by_name(r)["clean"].detail == "nothing left out of HEAD; 1 view(s) kept out of the commit"
    assert "view kept out of the commit: notes/kanban_graph.md" in Path(by_name(r)["clean"].log).read_text("utf-8")

    def rewrite_more(cmd, cwd):
        (repo / "notes" / "other.md").write_text("not a view\n", encoding="utf-8")
        return ship.Result(0)
    r = make(repo, Fake({"refresh": rewrite_more})).run()
    v = by_name(r)["views"]
    assert v.ok is False and "refresh rewrote 1 file(s) (notes/other.md)" in v.detail


def test_on_a_branch_the_gate_unstages_the_views_git_add_staged(repo):
    _graph_branch(repo)
    (repo / VIEW).write_text(GENERATED_VIEW.format("staged"), encoding="utf-8")
    run_git(repo, "add", "-A")
    r = make(repo).run()
    assert r.ok and by_name(r)["clean"].detail == ("nothing left out of HEAD; 1 view(s) unstaged; 1 view(s) kept out "
                                                   "of the commit")
    assert run_git(repo, "diff", "--cached", "--name-only").strip() == ""
    assert "staged" in (repo / VIEW).read_text(encoding="utf-8")   # the working tree keeps it


def test_a_view_still_staged_after_unstage_fails_the_clean_step(repo, monkeypatch):
    """The door refuses: when brain views --unstage leaves a view staged, the gate fails and says how to unstage."""
    from brain import views
    _graph_branch(repo)
    (repo / VIEW).write_text(GENERATED_VIEW.format("staged"), encoding="utf-8")
    run_git(repo, "add", "-A")
    monkeypatch.setattr(views, "unstage", lambda root: [])
    r = make(repo).run()
    c = by_name(r)["clean"]
    assert not r.ok and c.ok is False
    assert c.detail == "1 view(s) still staged after brain views --unstage (notes/kanban_graph.md)"
    assert c.next.startswith("git reset -q -- notes/kanban_graph.md")


def test_the_decision_stubs_are_carried_as_data_not_left_to_the_writer(repo):
    """A new ADR's stub (_generated_decisions.yaml) is named by hand-written edges: the gate leaves it staged, asks
    to commit it like any change, and never names it among the committed views (brain.views.carried)."""
    _graph_branch(repo)
    stub = repo / "notes" / "graph" / "nodes" / "_generated_decisions.yaml"
    stub.parent.mkdir(parents=True, exist_ok=True)
    stub.write_text("- {id: adr-x, type: ADR, title: \"X\", status: active}\n", encoding="utf-8")
    (repo / VIEW).write_text(GENERATED_VIEW.format("staged"), encoding="utf-8")
    run_git(repo, "add", "-A")
    c = by_name(make(repo).run())["clean"]
    assert c.ok is False and "_generated_decisions.yaml" in c.detail   # left out of HEAD: commit it
    assert run_git(repo, "diff", "--cached", "--name-only").split() == ["notes/graph/nodes/_generated_decisions.yaml"]
    run_git(repo, "commit", "-q", "-m", "the ADR's stub")
    _TEMPLATE.pop(str(repo), None)
    stamp(repo)
    r = make(repo).run()
    c = by_name(r)["clean"]
    assert c.ok and "committed since" not in c.detail and "1 view(s) kept out of the commit" in c.detail


def test_a_view_the_branch_committed_is_named_and_behind_names_the_reset(repo):
    _graph_branch(repo, commit_view=True)
    fake = Fake()
    _behind(repo, fake)
    r = make(repo, fake).run()
    steps = by_name(r)
    assert steps["clean"].ok and ("1 view(s) committed since origin/main (notes/kanban_graph.md): the merge driver "
                                  "keeps one side of each") in steps["clean"].detail
    assert steps["merge-check"].next == "brain views --reset && git merge origin/main, resolve, commit, then brain gate"


def test_without_a_graph_store_a_changed_view_is_a_change_to_commit(repo):
    """The other path through the clean step: a repo with no graph store (the engine's, whose views are fixtures and
    docs) commits its views; a changed one fails as any file, and git add -A is not followed by --unstage."""
    stamp(repo)
    (repo / VIEW).parent.mkdir(parents=True)
    (repo / VIEW).write_text(GENERATED_VIEW.format("x"), encoding="utf-8")
    r = make(repo).run()
    c = by_name(r)["clean"]
    assert c.ok is False and "notes/" in c.detail and c.next.startswith("git add -A && git commit")


def test_public_repo_runs_the_public_check_unless_the_head_is_stamped(repo):
    stamp(repo)
    fake = Fake()
    r = make(repo, fake, public=(True, "o/r"), stamp_valid=True).run()
    assert by_name(r)["public"].ok and not any("--public" in c for c in fake.calls)
    r = make(repo, fake, public=(True, "o/r")).run()
    assert by_name(r)["public"].ok and any("check --public --history" in c for c in fake.calls)
    r = make(repo, Fake({"--public": ship.Result(1, "private term: x.py:3\n1 finding(s)\n")}),
             public=(True, "o/r")).run()
    p = by_name(r)["public"]
    assert not r.ok and p.ok is False and p.detail == "brain check --public: 1 finding(s)"
    assert "make the branch again" in p.next
    for said, cure in (("a shallow clone", "git fetch --unshallow"),
                       ("the default branch of origin is unknown here", "git remote set-branches")):
        r = make(repo, Fake({"--public": ship.Result(1, f"refused: {said}, nothing is stamped (see the note)\n")}),
                 public=(True, "o/r")).run()
        assert cure in by_name(r)["public"].next and "make the branch again" not in by_name(r)["public"].next
    # the check reads every commit of the branch: a new commit clears none of their findings
    assert "in a new commit" not in p.next and "make the branch again without it" in p.next


def test_skip_and_fail_fast(repo):
    fake = Fake()
    r = make(repo, fake, skip=("tests", "audit")).run()   # no stamp: review fails
    steps = by_name(r)
    assert steps["tests"].ok is None and steps["tests"].detail == "--skip" and not any("test --changed" in c
                                                                                       for c in fake.calls)
    assert "tests (--skip)" in r.lines()[0] and not r.ok
    r = make(repo, Fake(), fail_fast=True).run()
    assert [s.name for s in r.steps] == ["clean", "merge-check", "review"]
    with pytest.raises(gate.GateError, match="--skip nope: not a step"):
        make(repo, skip=("nope",))


def test_a_check_skipped_on_purpose_is_no_pass(repo):
    """--skip never turns the gate green: nothing failed, yet INCOMPLETE and not ok (exit 1)."""
    stamp(repo)
    r = make(repo, skip=("tests",)).run()
    lines = r.lines()
    assert not r.ok and r.skipped_on_purpose == ["tests"] and not [s for s in r.steps if s.ok is False]
    assert lines[0].startswith("gate: INCOMPLETE 4/4") and lines[1] == "failed: none"
    assert lines[2] == "next: brain gate without --skip (tests) before the push"
    assert make(repo).run().ok   # the steps that do not apply (views, public) are no skip on purpose


def test_the_brain_steps_run_with_this_engine_and_the_tests_with_python(repo):
    import sys
    stamp(repo)
    fake = Fake()
    make(repo, fake, python="other-python", workers="4").run()
    assert fake.exes == {sys.executable}
    assert [c for c in fake.calls if " test --changed" in c][0].endswith("--python other-python -n 4")


def test_a_base_that_is_no_commit_cannot_start(repo, capsys, tmp_path):
    with pytest.raises(gate.GateError, match="--base origin/nope: not a commit of this checkout, nor of its remote"):
        make(repo, base="origin/nope")
    origin = run_git(repo, "remote", "get-url", "origin").strip()
    later = f"later-{tmp_path.name}"
    run_git(origin, "branch", later, "main")   # on the remote, never fetched by the clone
    assert make(repo, base=f"origin/{later}").base == f"origin/{later}"   # fetched once, then it starts
    assert cli.main(["gate", "--repo-dir", str(repo), "--base", "origin/nope"]) == 2
    assert "not a commit" in capsys.readouterr().err


def test_a_widened_selection_that_ran_nothing_says_so(repo):
    stamp(repo)
    nothing = ship.Result(0, "", "brain test: no test module to run\nbrain test: shadow mode: the whole suite is the "
                                 "answer; the CI runs it before the merge\n")
    t = by_name(make(repo, Fake({" test --changed": nothing})).run())["tests"]
    assert t.ok and t.detail == "no test module selected; widened: the CI runs the whole suite"


def test_a_step_that_raises_fails_alone(repo, monkeypatch):
    stamp(repo)
    monkeypatch.setattr(gate.Gate, "audit", lambda self: (_ for _ in ()).throw(OSError("disk gone")))
    r = make(repo).run()
    a = by_name(r)["audit"]
    assert not r.ok and a.ok is False and a.detail == "could not run: disk gone" and by_name(r)["tests"].ok
    assert "--skip" not in a.next and a.next.startswith("run the audit step's command by hand")


def test_the_command_exit_codes_and_outputs(repo, monkeypatch, capsys):
    stamp(repo)
    monkeypatch.setattr(gate, "_default_runner", lambda: Fake())
    monkeypatch.setattr(gate, "_is_public", lambda top: (False, ""))
    assert cli.main(["gate", "--repo-dir", str(repo)]) == 0
    out = capsys.readouterr()
    assert len(out.out.strip().splitlines()) == 3 and "brain gate: clean: ok" in out.err
    assert cli.main(["gate", "--repo-dir", str(repo), "--json", "--logs", str(repo.parent / "logs")]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] and data["head"] == head(repo) and data["logs"] == (repo.parent / "logs").as_posix()
    _untracked(repo, None)
    assert cli.main(["gate", "--repo-dir", str(repo), "--skip", "tests"]) == 1
    assert capsys.readouterr().out.splitlines()[1].startswith("failed: clean: ")
    assert cli.main(["gate", "--repo-dir", str(repo.parent)]) == 2   # not a git repo
    assert "brain gate:" in capsys.readouterr().err


def test_verdict_reads_pytest_and_keeps_the_newest_runs(tmp_path):
    s = verdict.pytest_summary("x\nFAILED t/a.py::b - boom\nERROR t/c.py::d\nFAILED t/a.py::b\n"
                               "== 1 failed, 4 passed, 1 error in 2.0s ==\n== 2 passed in 1s ==\n")
    assert s.failed == ["t/a.py::b", "t/c.py::d"] and s.counts == {"failed": 1, "passed": 6, "error": 1}
    assert not verdict.pytest_summary("nothing here").found
    for _ in range(verdict.KEEP + 3):
        verdict.run_folder("gate", "x", root=tmp_path)
    assert len(list(tmp_path.iterdir())) == verdict.KEEP
    assert verdict.last_line("", "a\n\nlast one\n") == "last one" and len(verdict.last_line("x" * 500)) == \
        verdict.DETAIL


@pytest.mark.parametrize("line, path", [
    (" M notes/kanban_graph.md", "notes/kanban_graph.md"),
    ("R  old.md -> notes/new.md", "notes/new.md"),
    (r' M "notes/\303\251t\303\251_graph.md"', "notes/\u00e9t\u00e9_graph.md"),   # git's octal escapes
    ('?? "notes/a b.md"', "notes/a b.md"),
])
def test_a_porcelain_line_gives_its_path_quoted_or_not(line, path):
    assert gate._path(line) == path
