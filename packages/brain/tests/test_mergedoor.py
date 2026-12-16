"""The door of a merge (wi-brain-merge-queue-combined-ci, brain.mergedoor): in a repo whose config.json entry sets
ready_required, a PR merges only with a green merge-ready of its head whose merged tree was tested on the base as it is
now. The door itself (the stamp, GitHub's answer, the proofs), what a gh command merges, the guard and every sibling
path through it (nested shells, gh api, graphql, brain ship, the night queue, guard.sh when the Python cannot judge),
and how brain merge-ready proves the merged tree. Two repos in the config, one asking: the other is never touched."""

import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import test_nightqueue as night
import test_ship as ships
from brain import cli, config, guards, mergedoor, mergeready, mergetogether, nightgate, public, review, ship
from conftest import git_init, run_git
from test_guard_error_fail_closed import _bash_functions, _guard_sh

H, OTHER, BASE, MOVED, TREE = "a" * 40, "b" * 40, "c" * 40, "d" * 40, "e" * 40
GREEN = [{"__typename": "CheckRun", "name": "tests", "status": "COMPLETED", "conclusion": "SUCCESS"}]
MERGE = {"merge": {"repos": {"Acme/Engine": {"ready_required": True}, "acme/lab": {"ready_required": False},
                             "acme/notes": {"ci": False}}}}
# what gh api graphql printed on 2026-12-16 for a merged PR (the query of mergedoor.QUERY, with the state)
REAL = ('{"data":{"repository":{"pullRequest":{"state":"MERGED","headRefOid":"86e3515f88d968af1c7ff8a3232cae4000356d59"'
        ',"baseRefName":"main","baseRef":{"target":{"oid":"e52e4a6e8dec12dbab9bee2a0524df056e8d9178","tree":{"oid":'
        '"9309917b4d5a5bcd1f73369a4c5951a614da4c3f"}}}}}}}')
NO_PR = ('{"data":{"repository":{"pullRequest":null}},"errors":[{"type":"NOT_FOUND","path":["repository",'
         '"pullRequest"],"message":"Could not resolve to a PullRequest with the number of 99999."}]}')


@pytest.fixture
def asks(tmp_path, monkeypatch):
    """config.json: acme/engine asks for a merge-ready, acme/lab and acme/notes do not."""
    f = tmp_path / "cfg" / "config.json"
    f.parent.mkdir()
    f.write_text(json.dumps(MERGE), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(f))
    monkeypatch.delenv("GH_REPO", raising=False)
    monkeypatch.delenv(guards.ALLOW_ENV, raising=False)
    return f


def _stamp(slug="acme/engine", pr=7, head=H, tested=None, **kw):
    g = mergeready.Gate(pr, slug, head, "main", [{"check": "open", "ok": True, "detail": ""}], base_sha=BASE,
                        tested=[{"how": "head", "onto": BASE}] if tested is None else tested)
    f = mergeready.stamp(g)
    if kw:
        f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), **kw}), encoding="utf-8")
    return f


def _now(head=H, base="main", sha=BASE, tree=TREE):
    return lambda slug, pr: mergedoor.Now(head, base, sha, tree)


def _door(now=None, slug="acme/engine", pr=7, head=H):
    return mergedoor.merge_refusal(slug, pr, head, now or _now())


# --- the door ---

def test_a_green_head_tested_on_the_base_as_it_is_merges():
    _stamp()
    assert _door() == ""
    assert _door(slug="Acme/Engine") == ""   # GitHub's names have no case


@pytest.mark.parametrize("now,why", [
    (_now(sha=MOVED), "was not tested on main as it is now (dddddddd"),   # main moved since, whatever the files
    (_now(head=OTHER), "head is bbbbbbbb, not aaaaaaaa"),
    (_now(base="release"), "merges into release, its merge-ready was for main"),
])
def test_what_moved_since_the_gate_refuses(now, why):
    _stamp()
    assert why in _door(now)


def test_no_stamp_refuses_and_so_does_one_of_another_pr_or_repo():
    assert "no green brain merge-ready of the head" in _door()
    _stamp(slug="acme/lab")   # the other repo's stamp of the same head
    assert "no green brain merge-ready of the head" in _door()
    _stamp(pr=8)   # two PRs of one branch onto two bases share their head
    assert "is of another PR (acme/engine#8)" in _door()


def test_an_old_a_newer_and_an_unreadable_stamp_are_never_green():
    f = _stamp()
    old = {"v": 1, "pr": 7, "repo": "acme/engine", "head": H, "base": "main", "checks": ["open"]}   # up to 0.12.0
    f.write_text(json.dumps(old), encoding="utf-8")
    assert "of an older brain" in _door()
    for v, why in ((3, "of a newer brain (v 3"), (None, "of an older brain"), (True, "of an older brain"),
                   ("2", "of an older brain")):
        _stamp(v=v)
        assert why in _door(), v
    for text in ("", "{not json", "[1]", "[" * 100000):
        f.write_text(text, encoding="utf-8")
        assert "cannot be read" in _door(), text[:9]
    f.unlink()
    f.mkdir()
    assert "cannot be read" in _door()


@pytest.mark.parametrize("tested", [
    None, "head", {}, [], ["x"], [{"how": "head"}], [{"how": "head", "onto": "c"}], [{"how": "other", "onto": BASE}],
    [{"how": "head", "onto_tree": TREE}], [{"how": "together", "onto": BASE}], [{"how": "tests", "onto": MOVED}],
])
def test_a_stamp_without_a_proof_on_this_base_refuses(tested):
    f = _stamp()
    f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), "tested": tested}), encoding="utf-8")
    assert "its merged tree was not tested on main as it is now" in _door()


def test_the_proof_of_a_set_holds_once_the_base_has_the_tree_the_others_left():
    """The last PR of a set tested together: refused on the base before the others merged, let through after, whatever
    merge method made the commit."""
    _stamp(tested=[{"how": "together", "onto_tree": TREE, "after": [5], "tests": 3}])
    assert "was not tested" in _door(_now(tree="f" * 40))
    assert _door(_now(sha=MOVED, tree=TREE)) == ""


def test_githubs_real_answer_is_read_and_anything_else_refuses():
    now = mergedoor.read_now(REAL)
    assert now == mergedoor.Now("86e3515f88d968af1c7ff8a3232cae4000356d59", "main",
                                "e52e4a6e8dec12dbab9bee2a0524df056e8d9178", "9309917b4d5a5bcd1f73369a4c5951a614da4c3f")
    for text in (NO_PR, "", "<html>502</html>", "[]", "{}", REAL.replace("86e3515f", ""), "[" * 100000,
                 REAL.replace('"main"', "null"), REAL.replace('{"target"', '{"t"')):
        with pytest.raises(mergedoor.DoorError, match="could not be read"):
            mergedoor.read_now(text)


def test_gh_missing_failing_or_slow_refuses(monkeypatch):
    _stamp()
    monkeypatch.setattr(mergedoor.shutil, "which", lambda name: None)
    assert _door(mergedoor.pr_now) == "gh is not on the PATH"
    monkeypatch.setattr(mergedoor.shutil, "which", lambda name: "gh")
    asked = []

    def run(argv, **kw):
        asked.append((argv, kw["timeout"]))
        return answers.pop(0)() if callable(answers[0]) else answers.pop(0)

    def slow():
        raise subprocess.TimeoutExpired("gh", 10)

    def broken():
        raise OSError("no such device")
    monkeypatch.setattr(mergedoor.subprocess, "run", run)
    answers = [SimpleNamespace(returncode=1, stdout=NO_PR, stderr="gh: Could not resolve to a PullRequest"), slow,
               broken, SimpleNamespace(returncode=0, stdout="<html>", stderr="")]
    for why in ("gh api: gh: Could not resolve", "GitHub did not answer in 10 s", "gh: no such device",
                "could not be read"):
        assert why in _door(mergedoor.pr_now), why
    argv, timeout = asked[0]
    assert argv[:3] == ["gh", "api", "graphql"] and {"owner=acme", "name=engine", "pr=7"} <= set(argv)
    assert timeout == mergedoor.NOW_TIMEOUT


def test_a_surprise_refuses(monkeypatch):
    _stamp()

    def boom(slug, pr):
        raise RuntimeError("x")
    assert _door(boom) == "its merge-ready could not be judged (RuntimeError)"
    assert "names no stamp" in _door(slug="../..") and "names no stamp" in _door(head="abc")


def test_which_repos_ask(asks, monkeypatch):
    assert mergedoor.required() == {"acme/engine"}

    def of(value):
        return mergedoor.required(config.Config(None, Path("."), {"merge": value}))
    assert of({"repos": {"a/b": {"ready_required": "true"}}}) == {"a/b"}   # a wrong type keeps the door shut
    assert of({"repos": {"a/b": {"ready_required": None}, "c/d": True}}) == of({"repos": []}) == of([]) == set()
    monkeypatch.delenv("BRAIN_CONFIG")
    assert mergedoor.required(config.Config(None, Path("."), {})) == set()   # no personal brain: nobody asks
    monkeypatch.setenv("BRAIN_PERSONAL", str(asks.parent / "moved"))
    with pytest.raises(mergedoor.DoorError, match="has no config.json"):
        mergedoor.required(config.Config(None, Path("."), {}))
    with pytest.raises(mergedoor.DoorError, match="config.json cannot be read"):
        mergedoor.required(config.Config(Path("x"), Path("."), {}, "config.json: not JSON"))


# --- the guard: what a command merges ---

def _judge(command, cwd=".", powershell=False):
    return guards.check_merge_ready(guards.calls(command, str(cwd), powershell), powershell, command)


@pytest.fixture
def github(asks, monkeypatch):
    """GitHub answering that PR 7's head is H and main at BASE; ``seen`` the questions asked."""
    seen = []

    def pr_now(slug, pr, timeout=0):
        seen.append((slug, pr))
        return _now()(slug, pr)
    monkeypatch.setattr(mergedoor, "pr_now", pr_now)
    return seen


PIN = f"--match-head-commit {H}"


@pytest.mark.parametrize("command", [
    f"gh pr merge 7 -R acme/engine --merge {PIN}", f"gh -R acme/engine pr merge 7 -sd {PIN}",
    f"gh pr merge 7 --repo=github.com/Acme/Engine --match-head-commit={H}", f"gh pr merge 7 -sRacme/engine {PIN}",
    f"gh pr merge https://github.com/acme/engine/pull/7 {PIN}", f"gh pr merge '#7' -R acme/engine -b 'pr 8' {PIN}",
    f"n=7; gh pr merge $n -R acme/engine {PIN}", f"bash -c 'gh pr merge 7 -R acme/engine {PIN}'",
    f"timeout 60 gh pr merge 7 -R acme/engine {PIN}", f"env GH_HOST=github.com gh.exe pr merge 7 -R acme/engine {PIN}",
    f"gh api -X PUT repos/acme/engine/pulls/7/merge -f merge_method=squash -f sha={H}",
    f"gh api -X=PUT repos/acme/engine/pulls/7/merge -f sha={H}", f"gh api -iXPUT repos/acme/engine/pulls/7/merge -f sha={H}",
    f"gh api -X \"$M\" repos/acme/engine/pulls/7/merge -f sha={H}", f"gh pr merge 7 -R acme/engine -b --help {PIN}",
    f"gh pr merge 7 -R acme/engine --disable-auto=false --auto=false {PIN}",
    f"OUT=`gh pr merge 7 -R acme/engine {PIN} 2>&1`; echo $OUT", f"gh pr merge 7 -t ${{t}} -R acme/engine {PIN}",
    f"env GH_PAGER=cat gh pr merge 7 -R acme/engine {PIN}",
    f"gh api --method=PUT '/repos/acme/engine/pulls/7/merge?x=1' -fsha={H}",
])
def test_the_guard_asks_the_door_for_a_merge_in_a_repo_that_asks(github, command):
    why = _judge(command)
    assert why and "acme/engine" in why.lower() and "no green brain merge-ready of the head" in why, command
    assert "brain merge-ready 7 --test" in why and github == []
    _stamp()
    assert _judge(command) is None, command
    assert [(s.lower(), n) for s, n in github] == [("acme/engine", 7)]


@pytest.mark.parametrize("command", [
    "gh pr merge 7 -R acme/lab --squash", "gh pr merge 7 -R acme/notes", "gh pr merge 7 -R someone/else --auto",
    "gh api -X PUT repos/acme/lab/pulls/7/merge", "gh pr merge https://github.com/acme/lab/pull/7 -R acme/engine",
    "gh pr merge 7 -R acme/engine --disable-auto", "gh pr merge --help", "gh pr view 7 -R acme/engine",
    "gh api repos/acme/engine/pulls/7/merge", "git merge origin/main", "echo gh pr merge 7 -R acme/engine",
    "gh pr merge $PR -R acme/engine-docs", "gh pr merge $PR -R acme/lab --merge --body 'pin to acme/engine v0.13'",
    f"env GH_PAGER=cat gh pr merge 7 -R acme/lab {PIN}",
    "gh api repos/acme/engine/pulls/${N}/files --paginate > x; brain merge-ready 7; cat packages/merge.py output",
    "for n in 1 2; do gh pr merge $n -R acme/lab; done", "for n in 1 2; do gh api -X PUT repos/acme/lab/pulls/$n/merge; done",
    "for n in 1 2; do gh api -X PUT repos/acme/lab/pulls/${n}/merge; done", "gh api -X PUT repos/acme/lab/contents/${f}",
    "gh pr merge 7 -R acme/lab && gh pr merge 8 -R acme/lab", "gh api -X PUT repos/acme/engine/issues/7/lock",
    'gh api -X PUT "repos/acme/engine/contents/$f"', "cd - && gh pr merge 7 -R acme/lab",
])
def test_another_repos_merge_and_a_read_are_never_asked(github, command):
    assert _judge(command) is None, command
    assert github == []


@pytest.mark.parametrize("command,why", [
    ("gh pr merge 7 -R acme/engine --merge", "does not pin that head"),
    (f"gh pr merge 7 -R acme/engine --match-head-commit {H[:12]}", "does not pin that head"),
    ("gh api -X PUT repos/acme/engine/pulls/7/merge", "-f sha=<the full head sha>"),
    (f"gh pr merge 7 -R acme/engine --auto {PIN}", "--auto merges later"),
    (f"gh pr merge -R acme/engine {PIN}", "number cannot be read"),
    (f"gh pr merge my-branch -R acme/engine {PIN}", "number cannot be read"),
    (f"for n in 7 8; do gh pr merge $n -R acme/engine {PIN}; done", "number cannot be read"),
    (f'gh pr merge 7 -R "$REPO" {PIN}', "is not written out"),
    (f"GH_REPO=$X gh pr merge 7 {PIN}", "is not written out"),
    (f'cd "$DIR" && gh pr merge 7 {PIN}', "the folder it runs in cannot be followed"),
    ("gh api -X PUT repos/$O/engine/pulls/7/merge", "path is not written out"),
    ("gh api -X PUT repos/$R/pulls/7/merge", "path is not written out"),
    ('gh api -X PUT "repos/$(gh repo view --json nameWithOwner -q .nameWithOwner)/pulls/7/merge"', "path is not written"),
    ('gh api -X PUT "$URL"', "path is not written out"), ("gh api -X PUT repos/acme/lab/pulls/7/$what", "not written out"),
    ("gh api -X PUT repos/acme/engine/pulls/$N/merge", "number cannot be read"),
    ("for n in 7 8; do gh api -X PUT repos/acme/engine/pulls/${n}/merge; done", "number cannot be read"),
    ('gh api -X PUT "repos/acme/engine/pulls/$(gh pr view --json number -q .number)/merge"', "number cannot be read"),
    ("gh pr merge 7 -t ${t} -R acme/engine", "does not pin"), ("gh api -X ${M} repos/acme/engine/pulls/7/merge", "pin"),
    ("gh api -X PUT /repos/acme/engine/pulls/`cat n`/merge", "number cannot be read"),
    ("gh api repos/acme/engine/pulls/${n}/merge -X PUT", "number cannot be read"),
    ("cd - && gh pr merge 7", "cannot be followed"), ("env -C ../engine gh pr merge 7", "cannot be followed"),
    ("cd /no/such/folder && gh pr merge 7", "folder it runs in cannot be read"),
    ("git worktree add ../wt7 && cd ../wt7 && gh pr merge 7 --merge", "folder it runs in cannot be read"),
    ("ssh box gh pr merge 7", "folder it runs in cannot be read"),
    ("URL=$(gh pr view 7 -R acme/engine --json url -q .url); gh pr merge \"$URL\" -R acme/lab", "number cannot be read"),
    ("for u in https://github.com/acme/engine/pull/7; do gh pr merge $u -R acme/lab; done", "number cannot be read"),
    ("echo https://github.com/acme/engine/pull/7 | xargs gh pr merge -R acme/lab --merge", "number cannot be read"),
    ("gh api graphql -f query='mutation { enablePullRequestAutoMerge(input: {}) { clientMutationId } }'", "a node id"),
    ("gh api graphql -f query='mutation { mergePullRequest(input: {pullRequestId: \"x\"}) { clientMutationId } }'",
     "names its PR by a node id"),
])
def test_what_the_guard_cannot_read_is_refused_with_the_form_to_write(github, command, why):
    _stamp()
    said = _judge(command)
    assert said and why in said and "gh pr merge" in said, (command, said)
    assert github == []


def test_the_checkouts_remote_names_the_repo_when_the_command_does_not(github, make_repo):
    _stamp()
    engine, lab = make_repo("engine", {"a": "a\n"}), make_repo("lab", {"a": "a\n"})
    run_git(engine, "remote", "add", "up", "https://github.com/acme/engine.git")
    run_git(lab, "remote", "add", "origin", "git@gh-work:acme/lab.git")   # an ssh alias: GitHub's too
    assert _judge(f"gh pr merge 7 {PIN}", engine) is None and len(github) == 1
    assert "does not pin" in _judge("gh pr merge 7", engine)
    assert "does not pin" in _judge(f'cd "{engine.as_posix()}" && gh pr merge 7', lab)
    assert "does not pin" in _judge("gh api --method PUT 'repos/{owner}/{repo}/pulls/7/merge'", engine)
    assert "does not pin" in _judge("gh api -X PUT repos/{owner}/{repo}/pulls/7/merge", engine)   # gh's, unquoted
    assert _judge("gh api -X PUT repos/{owner}/{repo}/pulls/7/merge", lab) is None
    assert _judge(f"env GH_PAGER=cat gh pr merge 7 {PIN}", lab) is None
    run_git(engine, "remote", "set-url", "up", "git@gh-work:acme/engine.git")
    assert "does not pin" in _judge("gh pr merge 7", engine)
    assert _judge("gh pr merge 7", lab) is None
    assert "does not pin" in _judge(f"Set-Location '{engine.as_posix()}'; gh pr merge 7", lab, powershell=True)
    assert "may merge in acme/engine or acme/lab" in _judge("$env:GH_REPO = 'acme/engine'; gh pr merge 7", lab, True)
    assert "cannot be followed" in _judge("Set-Location (Join-Path .. engine); gh pr merge 7", lab, powershell=True)
    assert "number cannot be read" in _judge("7, 8 | % { gh pr merge $_ }", engine, powershell=True)


@pytest.mark.parametrize("command,why", [
    ("$r = gh pr merge 7 -R acme/engine --merge", "does not pin"), ("$null = gh pr merge 7 -R acme/engine", "does not pin"),
    ("$out = gh pr merge 7 -R acme/engine --squash 2>&1; $LASTEXITCODE", "does not pin"),
    ("$out=gh pr merge 7 -R acme/engine", "does not pin"), ("[string]$o = gh pr merge 7 -R acme/engine", "does not pin"),
    ("$x = gh api -X PUT repos/acme/engine/pulls/7/merge", "does not pin"),
    ("$r = (gh pr merge 7 -R acme/engine)", "does not pin"), ("return gh pr merge 7 -R acme/engine", "does not pin"),
    ("gh pr merge 7 --match-head-commit (gh pr view 7 -R acme/engine --json headRefOid -q .headRefOid) -R acme/engine",
     "an argument in parentheses"),
    ("gh pr merge 7 --match-head-commit (git rev-parse HEAD).Trim() --repo acme/engine", "an argument in parentheses"),
    ("gh pr merge ${n} -R acme/engine", "number cannot be read"),
    ("gh api -X PUT repos/acme/engine/pulls/$($pr.number)/merge", "number cannot be read"),
    ("foreach ($pr in $prs) { gh api -X PUT repos/acme/engine/pulls/$($pr.number)/merge -f merge_method=merge }",
     "number cannot be read"),
    ("gh pr merge 7 --match-head-commit (gh pr view 7 --json headRefOid | ConvertFrom-Json).headRefOid -R acme/engine",
     "an argument in parentheses"),
    ("$url = (gh pr create -R acme/engine -f); gh pr merge $url --merge", "number cannot be read"),
])
def test_powershells_own_spellings_are_read(github, make_repo, command, why):
    lab = make_repo("lab", {"a": "a\n"})
    run_git(lab, "remote", "add", "origin", "https://github.com/acme/lab.git")
    assert why in (_judge(command, lab, True) or ""), command
    assert _judge("$r = gh pr merge 7 --merge", lab, True) is None
    assert _judge("$n = 3; gh pr merge 7 -R acme/lab -b (Get-Content x) --merge", lab, True) is None


def test_what_else_the_call_holds_never_refuses_a_plain_merge(github, make_repo):
    """A bracket or a folder change elsewhere in the call says nothing of the merge's own repo."""
    _stamp()
    engine = make_repo("engine", {"a": "a\n"})
    run_git(engine, "remote", "add", "origin", "https://github.com/acme/engine.git")
    for command in (f"gh pr merge 7 --merge {PIN}; if ((git status) -eq '') {{ 1 }}",
                    f"$x = (Get-Content a) -join ','; gh pr merge 7 --merge {PIN}",
                    f"gh pr merge 7 --merge {PIN} | ForEach-Object {{ (Get-Date) -f 'x' }}",
                    f"gh pr merge 7 --merge {PIN}; Set-Location $env:TEMP"):
        assert _judge(command, engine, True) is None, command
    assert _judge(f'gh pr merge 7 --merge {PIN} && cd "$DIR" && ls', engine) is None
    assert "cannot be followed" in _judge(f'cd "$DIR" && gh pr merge 7 --merge {PIN}; cd /', engine)


def test_gh_repo_alone_names_the_repo_in_a_folder_without_one(github, tmp_path):
    for command in (f"GH_REPO=acme/engine gh pr merge 7 {PIN}", f"export GH_REPO='acme/engine'; gh pr merge 7 {PIN}"):
        assert "no green brain merge-ready of the head" in _judge(command, tmp_path), command
    assert _judge("GH_REPO=acme/lab gh pr merge 7", tmp_path) is None


def test_another_commands_gh_repo_never_lifts_the_door(github, make_repo):
    """GH_REPO is read over the whole call: every value counts, and one repo that asks is enough."""
    _stamp()
    engine = make_repo("engine", {"a": "a\n"})
    run_git(engine, "remote", "add", "origin", "https://github.com/acme/engine.git")
    for command in (f"GH_REPO=acme/engine gh pr merge 7 {PIN} && GH_REPO=acme/lab gh pr merge 8",
                    "gh pr merge 7 --merge && GH_REPO=acme/lab gh pr merge 8",
                    "gh pr merge 7 -b 'see GH_REPO=acme/lab'"):
        assert "may merge in" in _judge(command, engine), command
    assert github == []


def test_one_merge_per_call_in_a_repo_that_asks(github, monkeypatch):
    """Both PRs proved on the same base: the first merge moves it under the second."""
    _stamp()
    _stamp(pr=8, head=OTHER)
    two = f"gh pr merge 7 -R acme/engine {PIN} && gh pr merge 8 -R acme/engine --match-head-commit {OTHER}"
    heads = {7: H, 8: OTHER}
    monkeypatch.setattr(mergedoor, "pr_now", lambda slug, pr, t=0: _now(head=heads[pr])(slug, pr))
    assert "this call merges twice in acme/engine" in _judge(two)
    assert _judge(two.split(" && ")[0]) is None and _judge(two.split(" && ")[1]) is None
    between = two.replace(" && ", " && gh pr merge 3 -R acme/lab && ")
    assert "this call merges twice in acme/engine" in _judge(between)
    assert _judge(f"{two.split(' && ')[0]} && gh pr merge 3 -R acme/lab") is None


def test_nothing_is_asked_without_the_key_and_a_config_that_cannot_be_read_refuses(github, asks, monkeypatch):
    asks.write_text("{}", encoding="utf-8")
    assert _judge("gh pr merge 7 -R acme/engine") is None and github == []
    asks.write_text("{broken", encoding="utf-8")
    assert "config.json cannot be read" in _judge("gh pr merge 7 -R acme/engine")
    assert _judge("gh pr view 7 -R acme/engine") is None


def test_a_gate_and_its_merge_in_one_call_are_told_to_be_two(github):
    said = _judge(f"brain merge-ready 7 --test && gh pr merge 7 -R acme/engine {PIN}")
    assert "run the gate in one call and the merge in the next" in said


def test_the_question_to_github_fits_the_guards_deadline(asks, monkeypatch):
    _stamp()
    given = []
    monkeypatch.setattr(mergedoor, "pr_now", lambda s, n, t: given.append(t) or _now()(s, n))
    for left in (25.0, 9.0, 2.0):
        monkeypatch.setattr(guards, "_time_left", lambda left=left: left)
        assert _judge(f"gh pr merge 7 -R acme/engine {PIN}") is None
    assert given == [mergedoor.NOW_TIMEOUT, 5.0, 1.0]


def test_the_hook_refuses_and_the_owners_override_lifts_it(github, monkeypatch, tmp_path):
    p = {"tool_name": "Bash", "tool_input": {"command": "gh pr merge 7 -R acme/engine"}, "cwd": str(tmp_path)}
    assert [(g, c) for g, c, *_ in guards.refusals(p)] == [("merges", "ready")]
    p["tool_name"] = "PowerShell"
    assert [(g, c) for g, c, *_ in guards.refusals(p)] == [("merges", "ready")]


# --- every path decides alike when the guard cannot judge ---

GATED = ["gh pr merge 7 -R acme/engine", "gh -R acme/engine pr merge 7 --squash", "bash -c 'gh pr merge 7'",
         "gh api -X PUT repos/acme/engine/pulls/7/merge", "gh.exe pr merge 7", '"gh" pr merge 7', "GH pr merge 7",
         "gh api graphql -f query='mutation { mergePullRequest(input: {}) { clientMutationId } }'"]


@pytest.mark.parametrize("command", GATED)
def test_an_error_the_deadline_and_guard_sh_refuse_a_gated_merge(asks, tmp_path, monkeypatch, command):
    p = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(tmp_path)}
    guarded = guards.protected(guards.calls(command, str(tmp_path)), False, command)
    assert guarded == "a merge that asks for a green brain merge-ready"
    assert guards.fail_mode(guards.category(p), p, {}, "off", guarded) == "closed"
    monkeypatch.setattr(guards, "check_merge_ready", lambda *a, **k: 1 / 0)
    assert ("merges", "error") in [(g, c) for g, c, *_ in guards.refusals(p)]
    call = f'BRAIN_CONFIG="{asks.as_posix()}"; needs_python shell "$l" && out_of_time shell "$l" 28'
    [backstop] = _bash_functions([json.dumps(p)], call)
    assert json.loads(backstop)["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.parametrize("text,refused", [
    (json.dumps(MERGE), True), (json.dumps(MERGE, indent=2), True), ("{}", False),
    ('{"merge": {"repos": {"a/b": {"ready_required": false}}}}', False), ("", True),
])
def test_guard_sh_without_python_reads_the_key(asks, tmp_path, monkeypatch, text, refused):
    """_guard_sh drops BRAIN_CONFIG: the personal brain's config.json, by BRAIN_PERSONAL, is the one it reads."""
    asks.write_text(text, encoding="utf-8")
    monkeypatch.setenv("BRAIN_PERSONAL", asks.parent.as_posix())
    monkeypatch.delenv("CLAUDE_BRAIN_DIR", raising=False)
    p = {"tool_name": "Bash", "tool_input": {"command": "gh pr merge 7 -R acme/engine"}, "cwd": str(tmp_path)}
    out = _guard_sh(tmp_path, p, "shell")
    assert bool(out) is refused, out
    if out:
        assert "ready_required" in json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"]
    asks.unlink()   # a personal brain named, its config.json gone: which repos ask is unknown
    (tmp_path / "home").mkdir(exist_ok=True)
    assert _guard_sh(tmp_path, p, "shell")
    p["tool_input"]["command"] = "gh issue list"
    assert _guard_sh(tmp_path, p, "shell") == ""


# --- the engine's own merges ---

def _answer(head=ships.HEAD, sha=BASE):
    return json.dumps({"data": {"repository": {"pullRequest": {"headRefOid": head, "baseRefName": "main", "baseRef": {
        "target": {"oid": sha, "tree": {"oid": TREE}}}}}}})


def _ship_gate(**kw):
    inner = ships._gate()

    def gate(*a):
        g = inner(*a)
        g.base_sha, g.tested = BASE, [{"how": "head", "onto": BASE}]
        return g
    return gate


@pytest.mark.parametrize("repo,answer,merged", [
    ("acme/engine", _answer(), True), ("acme/engine", _answer(sha=MOVED), False), ("acme/engine", "<html>", False),
    ("acme/lab", "<html>", True),   # a repo that does not ask: GitHub is not asked either
])
def test_brain_ship_asks_the_door_at_its_merge(asks, tmp_path, repo, answer, merged):
    _hub, fake = ships._setup(tmp_path, 7, rules=[(r"gh api graphql", ship.Result(0, answer))], repo=repo)
    report = ships._merger(fake, gate=_ship_gate()).run()
    [e] = ship.entries()
    assert (e["status"] == "merged") is merged, (e, report)
    assert bool(fake.ran("pr merge")) is merged
    assert bool(fake.ran("api graphql")) is (repo == "acme/engine")
    if not merged:
        assert "the merge's door" in e["reason"]


@pytest.mark.parametrize("repo,sha,held", [("acme/engine", BASE, False), ("acme/engine", MOVED, True),
                                           ("acme/lab", MOVED, False)])
def test_the_night_queue_asks_the_door_at_its_merge(asks, tmp_path, monkeypatch, repo, sha, held):
    head = f"{7:040d}"
    _stamp(slug=repo, head=head)
    fake = night.Fake(ship={7: "merged"})

    def runner(argv, cwd, timeout):
        if argv[:3] == ["gh", "api", "graphql"]:
            fake.calls.append(list(argv))
            return night.nq.Result(0, _answer(head, sha))
        return fake(argv, cwd, timeout)
    lot = {"cwd": str(tmp_path)}
    state, why = nightgate._merge_one({"repo": repo, "number": 7}, head, lot, {"lot_timeout_minutes": 5}, runner)
    assert (state, "the merge's door" in why) == (("held", True) if held else ("merged", False)), why
    assert any(c[:3] == ["gh", "pr", "merge"] for c in fake.calls) is not held
    gate = next(c for c in fake.calls if "merge-ready" in c)
    assert ("--test" in gate) is (repo == "acme/engine")   # no new check in a repo that never asked


# --- brain merge-ready proves the merged tree ---

@pytest.fixture
def prs(asks, make_repo, tmp_path, monkeypatch):
    """A clone of an origin whose main holds lib.py; PR 1 adds one.py, PR 2 two.py, each branched from the first main,
    both reviewed; ``main(files)`` commits on origin's main."""
    origin = git_init(tmp_path / "origin.git", bare=True)
    work = make_repo("work", {"lib.py": "X = 1\n"})
    run_git(work, "remote", "add", "origin", str(origin))
    run_git(work, "push", "-q", "origin", "main")
    heads = {}
    for n, name in ((1, "one"), (2, "two")):
        run_git(work, "switch", "-q", "-c", f"pr{n}", "main")
        heads[n] = make_repo.commit(work, {f"{name}.py": f"{name} = 1\n", f"tests/test_{name}.py":
                                           f"from pathlib import Path\n\n\ndef test_{name}():\n"
                                           f"    assert Path('lib.py').read_text() == 'X = 1\\n'\n"}, msg=name)
        run_git(work, "push", "-q", "origin", f"pr{n}")
    run_git(work, "switch", "-q", "main")
    for h in heads.values():
        review.stamp(h, 0, 0)

    def view(number, slug, cwd=None):
        n = int(number)
        return {"number": n, "state": "OPEN", "isDraft": False, "mergeable": "MERGEABLE", "headRefName": f"pr{n}",
                "headRefOid": heads[n], "baseRefName": "main", "title": f"PR {n}", "body": "A change.",
                "statusCheckRollup": GREEN}
    monkeypatch.setattr(mergeready, "gh_view", view)
    monkeypatch.setattr(mergetogether, "chosen_tests", lambda repo, base, result, project="": (
        sorted(f for f in mergeready._names(repo, base, result) if f.startswith("tests/")), "chosen", ""))

    class P:
        pass
    P.repo, P.heads, P.view = work, heads, staticmethod(view)
    P.main = staticmethod(lambda files: (make_repo.commit(work, files), run_git(work, "push", "-q", "origin", "main")))
    P.now = staticmethod(lambda n: lambda slug, pr: mergedoor.Now(
        heads[n], "main", run_git(work, "rev-parse", "main").strip(), run_git(work, "rev-parse", "main^{tree}").strip()))
    return P


def _ready(p, *args, slug="acme/engine"):
    return cli.main(["merge-ready", *args, "--repo-dir", str(p.repo), "--slug", slug, "--no-wait"])


def _refused(p, n, slug="acme/engine"):
    return mergedoor.merge_refusal(slug, n, p.heads[n], p.now(n))


def test_a_head_that_holds_the_base_is_its_own_merged_tree(prs, capsys):
    assert _ready(prs, "1") == 0
    assert "merged-tree the head holds main at" in capsys.readouterr().out
    assert _refused(prs, 1) == ""
    prs.main({"other.txt": "x\n"})   # main moves on a file the PR does not touch: the stamp no longer merges it
    assert "was not tested on main as it is now" in _refused(prs, 1)


def test_a_pr_behind_on_other_files_merges_once_its_merged_tree_is_tested(prs, capsys, monkeypatch):
    """The known limit this closes: main moved under no file of the PR, the two green alone, red together."""
    prs.main({"other.txt": "x\n"})
    assert _ready(prs, "1") == 1
    assert "BLOCK merged-tree behind main" in capsys.readouterr().out
    assert "no green brain merge-ready" in _refused(prs, 1)
    assert _ready(prs, "1", "--test", "--json") == 0
    out = json.loads(capsys.readouterr().out)
    assert [(p["how"], p["tests"]) for p in out["tested"]] == [("tests", 1)] and out["base_sha"] == out["tested"][0]["onto"]
    assert _refused(prs, 1) == ""
    monkeypatch.setattr(mergetogether, "run_tests", lambda *a: pytest.fail("tested again on the same base"))
    assert _ready(prs, "1", "--test") == 0   # the earlier proof is carried: no second run, and the stamp keeps it
    assert _refused(prs, 1) == ""


def test_a_merge_red_on_the_new_main_blocks_and_writes_no_stamp(prs, capsys):
    prs.main({"lib.py": "X = 2\n"})   # no file shared with PR 1, whose test reads it
    assert _ready(prs, "1", "--test") == 1
    out = capsys.readouterr().out
    assert "BLOCK merged-tree chosen; pytest exit 1 on the merged tree" in out
    assert "no green brain merge-ready" in _refused(prs, 1)


def test_no_test_chosen_proves_nothing_for_code(prs, monkeypatch, capsys):
    prs.main({"other.txt": "x\n"})
    monkeypatch.setattr(mergetogether, "chosen_tests", lambda *a, **k: ([], "none", ""))
    assert _ready(prs, "1", "--test") == 1
    assert "no test was chosen for 2 file(s) that are not prose: one.py, tests/test_one.py" in capsys.readouterr().out
    monkeypatch.setattr(mergetogether, "chosen_tests", lambda *a, **k: ([], "x", "brain impact failed: x"))
    assert _ready(prs, "1", "--test") == 1
    assert "BLOCK merged-tree brain impact failed" in capsys.readouterr().out


def test_an_empty_choice_proves_a_merge_of_prose_alone(prs, make_repo):
    base = run_git(prs.repo, "rev-parse", "main").strip()
    prose = make_repo.commit(prs.repo, {"docs/a.md": "a\n", "NOTES.txt": "b\n"})
    assert mergetogether.untested_code(prs.repo, base, prose, []) == ""
    for name in ("hook.sh", "config.schema.json", "app.ts", "Makefile"):
        head = make_repo.commit(prs.repo, {name: "x\n"})
        assert name in mergetogether.untested_code(prs.repo, prose, head, []), name
        assert mergetogether.untested_code(prs.repo, prose, head, ["tests/test_x.py"]) == ""


def test_tests_are_not_run_for_a_pr_something_else_blocks(prs, monkeypatch, capsys):
    prs.main({"other.txt": "x\n"})
    monkeypatch.setattr(mergetogether, "run_tests", lambda *a: pytest.fail("ran"))
    review.stamp(prs.heads[1], 1, 0)   # a finding left open
    assert _ready(prs, "1", "--test") == 1
    assert "not tested: what blocks above comes first" in capsys.readouterr().out


def test_a_repo_that_does_not_ask_is_judged_as_before(prs, capsys):
    prs.main({"other.txt": "x\n"})
    assert _ready(prs, "1", slug="acme/lab") == 0
    assert "merged-tree" not in capsys.readouterr().out


def test_a_head_that_blocks_later_loses_its_stamp(prs):
    assert _ready(prs, "1") == 0 and _refused(prs, 1) == ""
    review.stamp(prs.heads[1], 1, 0)   # a finding found since
    assert _ready(prs, "1") == 1
    assert "no green brain merge-ready" in _refused(prs, 1)
    review.stamp(prs.heads[1], 1, 1)
    assert _ready(prs, "1") == 0 and _refused(prs, 1) == ""
    prs.main({"other.txt": "x\n"})
    assert _ready(prs, "1") == 1   # only the merged tree blocks: the stamp stays, the door judges it
    assert mergeready.stamp_path("acme/engine", prs.heads[1]).is_file()


def test_a_set_proves_its_last_pr_after_the_others_and_not_the_first_behind_main(prs, capsys):
    assert _ready(prs, "1", "--with", "2", "--test") == 0
    capsys.readouterr()
    assert _refused(prs, 1) == ""   # it holds main: its CI ran on its merged tree
    run_git(prs.repo, "merge", "-q", "--squash", "pr1")   # PR 1 merged by GitHub, squashed
    run_git(prs.repo, "commit", "-q", "-m", "PR 1")
    run_git(prs.repo, "push", "-q", "origin", "main")
    assert _refused(prs, 2) == ""   # the tree the set tested it on
    prs.main({"other.txt": "x\n"})
    assert "was not tested on main as it is now" in _refused(prs, 2)


def test_the_first_pr_of_a_set_behind_main_needs_its_own_test(prs, capsys):
    prs.main({"other.txt": "x\n"})
    assert _ready(prs, "1", "--with", "2", "--test") == 1
    out = capsys.readouterr().out
    assert "its own merge onto main at" in out and "brain merge-ready 1 --test" in out
    assert "tests green with #1 before it" in out
    assert "no green brain merge-ready" in _refused(prs, 1)
    assert _ready(prs, "1", "--test") == 0
    assert _ready(prs, "1", "--with", "2", "--test") == 0   # its proof carried, the set is ready
    prs.main({"more.txt": "y\n"})   # the set's proof is of a tree the PRs no longer leave
    assert _ready(prs, "1", "--test") == 0
    capsys.readouterr()
    assert _ready(prs, "1", "--with", "2") == 1
    assert "BLOCK merged-tree its own merge onto main" in capsys.readouterr().out


def test_a_set_not_tested_proves_nothing(prs, capsys):
    prs.main({"other.txt": "x\n"})
    assert _ready(prs, "1", "--with", "2") == 1
    assert capsys.readouterr().out.count("BLOCK merged-tree") == 2


# --- a head whose public stamp's inputs moved is checked again ---

@pytest.fixture
def pub(prs, asks, monkeypatch):
    """acme/engine public, its remote named so, a term denied; PR 1's head stamped under an older list."""
    def deny(*terms):
        asks.write_text(json.dumps({**MERGE, "public": {"repos": ["acme/engine"], "derive": [],
                                                        "deny": {"hosts": list(terms)}}}), encoding="utf-8")
    monkeypatch.setattr(public, "gitleaks_exe", lambda: None)
    monkeypatch.setattr(public, "gitleaks_history", lambda repo, rev: None)
    real = public.remote_of
    monkeypatch.setattr(public, "remote_of", lambda repo, cfg, name="": (real(repo, cfg, name)[0] or "origin",
                                                                        "acme/engine"))
    deny("zebra-box")
    f = public.stamp_path("acme/engine", prs.heads[1])
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps({"v": 3, "key": public.stamp_key(config.load(), False)}), encoding="utf-8")
    prs.deny, prs.stamp = deny, f
    return prs


def test_a_term_more_is_checked_again_here_and_the_head_stamped_anew(pub, capsys):
    pub.deny("zebra-box", "yak-box")
    head = pub.heads[1]
    assert "other denied terms" in public.stamp_refusal("acme/engine", head, config.load())
    assert _ready(pub, "1") == 0
    assert "so the check ran again here and is green" in capsys.readouterr().out
    assert public.stamp_refusal("acme/engine", head, config.load()) == ""
    assert json.loads(pub.stamp.read_text(encoding="utf-8"))["commits"] == 1   # pushed already, read all the same
    assert len(run_git(pub.repo, "worktree", "list").splitlines()) == 1


def test_an_older_formats_stamp_is_checked_again_never_read_as_green(pub, monkeypatch, capsys):
    pub.stamp.write_text(json.dumps({"v": 2, "key": {"engine": "0.12.0", "rules": "x", "gitleaks": False}}),
                         encoding="utf-8")
    with monkeypatch.context() as m:
        m.setattr(mergeready, "_rechecked", lambda *a: "not run")
        assert _ready(pub, "1") == 1
        assert "BLOCK public" in capsys.readouterr().out
    assert _ready(pub, "1") == 0


def test_a_term_the_head_holds_is_found_again_in_an_earlier_commit_too(pub, make_repo, capsys):
    run_git(pub.repo, "switch", "-q", "pr1")
    make_repo.commit(pub.repo, {"one.py": "HOST = 'yak-box'\n"})
    head = make_repo.commit(pub.repo, {"one.py": "one = 1\n"})   # taken out again: only the history holds it
    run_git(pub.repo, "push", "-q", "origin", "pr1")
    run_git(pub.repo, "switch", "-q", "main")
    pub.heads[1] = head
    review.stamp(head, 0, 0)
    pub.stamp.rename(public.stamp_path("acme/engine", head))
    assert _ready(pub, "1") == 0   # zebra-box alone is denied: the stamp is valid
    capsys.readouterr()
    pub.deny("zebra-box", "yak-box")
    assert _ready(pub, "1") == 1
    out = capsys.readouterr().out
    assert "BLOCK public" in out and "run again finds 1" in out and "yak-box" in out
    assert "other denied terms" in public.stamp_refusal("acme/engine", head, config.load())   # the old one stays stale


def test_a_head_never_stamped_or_with_an_unreadable_stamp_blocks_without_a_check(pub, monkeypatch, capsys):
    monkeypatch.setattr(public, "recheck", lambda *a: pytest.fail("checked"))
    for text in ("{broken", "[1]", json.dumps({"at": "2026-11-01T10:00:00Z"}), json.dumps({"v": 9, "key": {}})):
        pub.stamp.write_text(text, encoding="utf-8")
        assert _ready(pub, "1") == 1, text
    pub.stamp.unlink()
    assert _ready(pub, "1") == 1
    assert "has no green brain check --public" in capsys.readouterr().out


def test_a_check_that_cannot_run_again_blocks(pub, monkeypatch, capsys):
    pub.deny("zebra-box", "yak-box")

    def fails(*a, **k):
        raise public.PublicError("the private repos cannot be compared")
    monkeypatch.setattr(public, "check", fails)
    assert _ready(pub, "1") == 1
    assert "the public check could not run again: the private repos cannot be compared" in capsys.readouterr().out


def test_the_environment_names_a_repo_too(github, monkeypatch, tmp_path):
    monkeypatch.setitem(os.environ, "GH_REPO", "acme/engine")
    assert "does not pin" in _judge("gh pr merge 7", tmp_path)
    assert _judge("gh pr merge 7 -R acme/lab") is None
