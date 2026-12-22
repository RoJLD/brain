"""The door of a merge (wi-brain-merge-queue-combined-ci, brain.mergedoor): in a repo whose config.json entry sets
ready_required, a PR merges only with a green merge-ready of its head whose merged tree was tested on the base as it is
now. The door itself (the stamp, GitHub's answer, the proofs), what a gh command merges, the guard and every sibling
path through it (nested shells, gh api, graphql, brain ship, the night queue, guard.sh when the Python cannot judge),
and how brain merge-ready proves the merged tree. Two repos in the config, one asking: the other is never touched."""

import json
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import test_nightqueue as night
import test_ship as ships
from brain import cli, config, guards, mergedoor, mergeready, mergetogether, nightgate, public, review, ship
from conftest import git_init, run_git
from test_guard_error_fail_closed import _bash_functions, _decide, _guard_sh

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


def _door(now=None, slug="acme/engine", pr=7, head=H, fork=BASE):
    return mergedoor.merge_refusal(slug, pr, head, now or _now(), lambda *a: fork)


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
    [{"how": "together", "onto_tree": TREE}], [{"how": "together", "onto_tree": TREE, "merge_base": MOVED}],
])
def test_a_stamp_without_a_proof_on_this_base_refuses(tested):
    f = _stamp()
    f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), "tested": tested}), encoding="utf-8")
    assert "its merged tree was not tested on main as it is now" in _door()


def test_the_proof_of_a_set_holds_once_the_base_has_the_tree_the_others_left():
    """The last PR of a set tested together: refused on the base before the others merged, let through after, while it
    leaves the base where it did in the set; GitHub is asked where once the tree is the set's, and only then."""
    _stamp(tested=[{"how": "together", "onto_tree": TREE, "merge_base": BASE, "after": [5], "tests": 3}])
    assert "was not tested" in _door(_now(tree="f" * 40), fork=None)
    assert _door(_now(sha=MOVED, tree=TREE)) == ""
    assert "a PR it is stacked on was squashed or rebased since" in _door(_now(sha=MOVED, tree=TREE), fork=OTHER)

    def silent(*a):
        raise mergedoor.DoorError("GitHub did not answer in 10 s")
    assert mergedoor.merge_refusal("acme/engine", 7, H, _now(tree=TREE), silent) == "GitHub did not answer in 10 s"
    for text in ("", "null", "<html>", BASE[:39], f"{BASE} {BASE}"):
        with pytest.raises(mergedoor.DoorError, match="could not be read"):
            mergedoor.read_fork(text)
    assert mergedoor.read_fork(BASE + "\n") == BASE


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


@pytest.mark.parametrize("powershell", [False, True], ids=["bash", "powershell"])
@pytest.mark.parametrize("command", [
    f"gh pr merge 7 -R acme/engine --merge {PIN}", f"gh -R acme/engine pr merge 7 -sd {PIN}",
    f"gh pr merge 7 --repo=github.com/Acme/Engine --match-head-commit={H}", f"gh pr merge 7 -sRacme/engine {PIN}",
    f"gh pr merge https://github.com/acme/engine/pull/7 {PIN}", f"gh pr merge '#7' -R acme/engine -b 'pr 8' {PIN}",
    f"gh pr merge https://github.com/acme/engine/pull/7 -R acme/lab {PIN}",   # gh takes the URL's repo
    f"gh pr merge https://GitHub.com/acme/engine/pull/7 -R acme/lab {PIN}", f"gh pr -R acme/engine merge 7 {PIN}",
    f"gh pr merge https://github.com:443/acme/engine/pull/7/files -R acme/lab {PIN}", f"gh 'pr' \"merge\" 7 -R acme/engine {PIN}",
    f"gh api -X PUT repos/acme/engine/pulls/7/merge/ -f sha={H}",
    f"gh.exe pr merge 7 -R acme/engine {PIN}", f"cd /x && gh pr merge 7 -R \"acme/engine\" {PIN} 2>&1 | tail -3",
    f"gh pr merge 7 > out.txt -R acme/engine {PIN}; echo done", f"(gh pr merge 7 -R acme/engine {PIN})",
    f"gh pr merge 7 -R acme/engine -b --help {PIN}", f"gh pr merge 7 -R acme/engine --disable-auto=false {PIN}",
    f"gh api -X PUT repos/acme/engine/pulls/7/merge -f merge_method=squash -f sha={H}",
    f"gh api --method=PUT '/repos/acme/engine/pulls/7/merge?x=1' -fsha={H}",
    f"gh api -iXPUT repos/acme/engine/pulls/7/merge -f sha={H}  # a note",
])
def test_a_sessions_merge_in_a_repo_that_asks_is_refused_and_sent_to_brain_ship(github, command, powershell):
    """The owner's choice of 2026-12-22 (« Fusions par brain ship seul »): no session's call merges a PR of a repo that
    asks, its head stamped green or not; the merge train or the merger does, from brain's own process. GitHub is never
    asked: the guard has nothing left to prove."""
    if powershell and command.startswith("cd"):
        command = command.replace(" && ", "; ")
    _stamp()
    why = _judge(command, powershell=powershell)
    assert why and "brain ship 7" in why and "merge.repos.acme/engine.ready_required" in why.lower(), (command, why)
    assert "never by a session's call" in why and github == []


def test_a_merge_over_several_lines_or_behind_a_wrapper_is_plain_too(github):
    """The same forms go on in a repo that does not ask, and are sent to brain ship in one that does."""
    for command, ps in ((f"gh pr merge 7 \\\n  -R acme/engine \\\n  --merge {PIN}", False),
                        (f"gh pr merge 7 `\n  -R acme/engine `\r\n  --merge {PIN}", True),
                        (f"timeout 60 gh pr merge 7 -R acme/engine {PIN}", False),
                        (f"GH_PAGER=cat gh pr merge 7 -R acme/engine {PIN}", False),
                        (f"if true; then gh pr merge 7 -R acme/engine {PIN}; fi", False),
                        (f"OUT=$(gh pr merge 7 -R acme/engine {PIN})", False),
                        (f"OUT=`gh pr merge 7 -R acme/engine {PIN}`", False),
                        (f"git fetch origin refs/pull/7/head; gh pr merge 7 -R acme/engine {PIN}", False),
                        (f"$out = gh pr merge 7 -R acme/engine {PIN} 2>&1; $out", True),
                        (f"if ($ok) {{ gh pr merge 7 -R acme/engine {PIN} }}", True),
                        (f"gh pr merge 7 -R acme/engine {PIN} 2>$null", True),
                        (f"if (Select-String gh x) {{ gh pr merge 7 -R acme/engine {PIN} }}", True),
                        (f"if (echo gh | grep -q api x); then gh pr merge 7 -R acme/engine {PIN}; fi", False),
                        (f"gh pr merge 7 -R acme/engine {PIN} *> $null; $?", True),
                        (f"gh pr merge 7 -R acme/engine {PIN} *>&1 | Out-String", True),
                        (f"/usr/bin/gh pr merge 7 -R acme/engine {PIN} >/dev/null 2>&1", False),
                        (f"git commit -m $'the guard\\'s door' && gh pr merge 7 -R acme/engine {PIN}", False),
                        (f"gh pr merge 7 -R acme/engine {PIN} --body-file - <<'EOF'\nit's done\nEOF", False),
                        (f"gh pr merge 7 -R acme/engine {PIN} -F - <<EOF\nit's done\nEOF\necho ok", False),
                        (f"gh pr merge 7 -R acme/engine {PIN} --body @'\nit's done\n'@", True)):
        lab = command.replace("acme/engine", "acme/lab")
        assert _judge(lab, powershell=ps) is None, lab
        assert "brain ship 7" in (_judge(command, powershell=ps) or ""), command
        assert "brain ship 7" in (_judge(command.replace(PIN, ""), powershell=ps) or ""), command
    assert github == []


@pytest.mark.parametrize("command", [
    "gh pr merge 7 -R acme/lab --squash", "gh pr merge 7 -R acme/notes", "gh pr merge 7 -R someone/else --auto",
    "gh pr merge my-branch -R acme/lab", "gh pr merge 7 -R acme/lab && gh pr merge 8 -R acme/lab",
    "gh api -X PUT repos/acme/lab/pulls/7/merge", "gh pr merge https://github.com/acme/lab/pull/7 -R acme/engine",
    "gh pr merge 7 -R acme/lab --merge --body 'pin to acme/engine v0.13, $5'", "cd \"$D\" && gh pr merge 7 -R acme/lab",
    "gh pr merge 7 -R acme/engine --disable-auto", "gh pr --help", "gh pr view 7 --help | head -5",
    "gh pr view 7 -R acme/engine", "git merge origin/main", 'gh api -X DELETE "repos/$R/git/refs/heads/feat/merge"',
    "rg 'x' -g gh\n$x", "gh pr view $n; git merge x", "gh pr checks $n | grep merge",
    "gh api -X PUT repos/acme/engine/issues/7/lock", 'gh api -X PUT "repos/acme/engine/contents/$f"',
    "gh api repos/acme/engine/pulls/${N}/files --paginate > x; brain merge-ready 7; cat packages/merge.py",
    "gh api graphql -f query='{ repository(owner: $o) { id } }'", "gh 'pr' merge 7 -R acme/lab", 'rm -f "$S/gh" "$S/gh_all"',
    "brain ship 7", "brain ship 7 --repo-dir ../engine --slug acme/engine --json", "brain ship --list",
    "git commit -F msg.txt && gh pr create --title x --body-file body.md", 'rm -f "$S/gh" "$S/gh_all"; ls "$S/gh" -l', 'rm -f "$S/gh"',
])
def test_another_repos_plain_merge_a_read_and_the_ship_request_go_on(github, command):
    assert _judge(command) is None, command
    assert github == []


# A text that names a merge by gh, outside a merge written plainly: a message, a body, a search, a comment, a heredoc,
# a read of a pull's /merge. While some repo asks, it is refused whatever runs it (2026-12-22): the guard no longer
# reads which program may run it. The way out is the text in a file, passed by its name.
TEXTS = [
    "echo gh pr merge 7 -R acme/engine", "grep -rn 'gh pr merge' docs", "grep -rn gh pr merge docs",
    "git commit -m 'gh pr merge $n is refused'", "git commit -m \"gh pr merge 7 is refused\"",
    "cat <<'EOF' > body.md\nthen gh pr merge $n\nEOF\ngh pr create -F body.md", "git commit -F - <<'EOF'\nit's refused: gh pr merge $n\nEOF",
    "git commit -m \"$(cat <<'EOF'\nA bare \"gh pr merge 7\" is\nrefused: gh pr merge $n\nEOF\n)\"",
    "gh pr create -t x --body \"$(cat <<'EOF'\nit's \"gh pr merge 7\"\n\n  gh pr merge $n\nEOF\n)\"",
    'gh api --method GET "repos/$R/pulls/7/merge"', "gh api repos/acme/engine/pulls/7/merge", "(gh api repos/acme/engine/pulls/7/merge)",
    "gh api repos/{owner}/{repo}/pulls/$n/merge", "git log --oneline | grep pr merge; gh pr view 7",
    "for n in 1 2; do echo gh pr merge $n; done", "if gh pr view 7; then echo pr merge ok; fi", "gh api user; curl -X PUT $u/merge",
    "ls   # gh pr merge $n", "brain --root . item add x --title 'the door of gh pr merge, $5'",
    "gh api repos/acme/engine/issues/7/comments -f body='a mergePullRequest(input) is refused'",
    "gh pr merge 7 -R acme/lab --body-file - <<'EOF'\nit's `gh pr merge 7 -R acme/engine`\nEOF",
    "gh pr comment 7 -R acme/lab --body 'merge it with gh pr merge 7'", "gh pr merge 7 -R acme/lab; echo 'gh pr merge 8 -R acme/lab'",
    "gh pr merge --help", "gh pr merge 7 -R acme/engine --help | head -5",
]


@pytest.mark.parametrize("command", TEXTS)
def test_a_text_that_names_a_merge_is_refused_whatever_runs_it(github, command):
    said = _judge(command)
    assert said and "names a merge by gh in a text" in said and "Write tool" in said, (command, said)
    assert github == []


NOT_PLAIN = [
    "for n in 7 8; do gh pr merge $n -R acme/lab; done", 'gh pr merge 7 -R "$REPO"', "gh pr merge ${n} -R acme/lab",
    "gh pr merge 7 -R acme/lab --body \"$(cat b)\"", "gh pr merge 7 -t `cat t` -R acme/lab",
    "gh pr merge --help; bash -c 'gh pr merge 7 -R acme/lab'", "bash -c 'gh pr merge 7 -R acme/lab'", "ssh box gh 'pr merge 7'", "bash <<'EOF'\ngh pr merge 7 -R acme/lab\nEOF",
    "echo https://github.com/acme/engine/pull/7 | xargs gh pr merge -R acme/lab", "\"gh\" pr merge 7 -R acme/lab",
    "echo \"$(gh pr merge 7 -R acme/lab)\"", "gh $sub; git merge x", 'gh pr "$what" 7',   # its own subcommand in clear
    "gh api -X PUT repos/{owner}/{repo}/pulls/7/merge", "gh api -X PUT repos/acme/lab/pulls/$n/merge",
    "gh api repos/acme/lab/pulls/${n}/merge --method PUT", "args=(pr merge 7 -R acme/engine); gh \"${args[@]}\"",
    "a='pr merge 7 -R acme/engine'; gh $a", "GH=/usr/bin/gh\n$GH pr merge 7 -R acme/lab", "GH=gh; $GH pr merge 7 -R acme/lab",
    "args=(pr merge 7); gh -R acme/engine \"${args[@]}\"", "GH=gh; $GH api -X PUT repos/acme/lab/pulls/7/merge",
    "cat <<\\EOF > a\nit's\nEOF\ngh pr merge $n -R acme/lab", "echo $((1<<3)); gh pr merge $n -R acme/lab",
    'gh api -X PUT "$URL"', "gh api -X ${M} repos/acme/lab/pulls/7/merge",
    "gh api -X PUT /repos/acme/lab/pulls/`cat n`/merge", "gh pr merge 7 -R acme/lab `cat flags`",
    "gh api -X PUT repositories/123456/pulls/7/merge", "gh api -X POST -H 'X-HTTP-Method-Override: PUT' repositories/1/pulls/7/merge",
    "gh api graphql -f query='mutation{mergePullRequest,(input:{})}'", "gh api graphql -f query='mutation{mergePullRequest #c\n(input:{})}'",
    "gh api graphql -F query=@- <<'EOF'\nmutation{mergePullRequest(input:{})}\nEOF", "gh api /graphql --input - <<'EOF'\nmergePullRequest(\nEOF",
    "p=pulls/7/merge; gh api -X PUT repos/acme/engine/$p", "b=repos/acme/engine/pulls/7; gh api -X PUT \"$b/merge\"",
    "gh pr merge 7 -R acme/lab <<< \"$x\"", "gh pr merge 7 -R acme/lab\\\nx", "{ gh pr merge 7 -R acme/lab }",
]
NOT_PLAIN_PS = [
    "$r = gh pr merge $n -R acme/lab", "7, 8 | % { gh pr merge $_ -R acme/lab }", "gh pr merge 7 -R $repo",
    "gh pr merge 7 --match-head-commit (gh pr view 7 --json headRefOid -q .headRefOid) -R acme/engine --merge",
    "gh pr merge 7 `\n  --match-head-commit (git rev-parse HEAD).Trim() `\n  -R acme/engine",
    "gh pr merge @a -R acme/lab", "$gh = (Get-Command gh).Source; & $gh pr merge 7 -R acme/lab",
    "$a = 'pr', 'merge', '7'; gh -R acme/engine @a", "$a = 'pr merge 7'; gh --repo acme/engine $a",
    "$a = 'pr', 'merge', '7', '-R', 'acme/engine'; gh @a", "$a = @(\n  'pr'\n  'merge'\n); gh @a", "gh api -X PUT repos/acme/engine/pulls/$($pr.number)/merge",
    "gh api -X PUT (\"repos/acme/engine/pulls/{0}/merge\" -f $n)", "& 'C:/gh/gh.exe' pr merge 7 -R acme/lab",
    "pwsh -Command \"gh pr merge 7 -R acme/lab\"",
    # what Windows PowerShell makes of these arguments: two, a comment, the -R swallowed by the one before it, one cut in two
    "gh pr merge 7 -R acme/lab --body 'x'--repo=acme/engine", "gh pr merge 7 -b \"x\"-R acme/engine -R acme/lab",
    "gh pr merge 7 --body 'x'#y -R acme/lab", "gh pr merge 7 --subject 'a b\\' -R acme/lab", "gh pr merge 7 --subject '' -R acme/lab",
    "gh pr merge 7 -b \"a\"\"b\" -R acme/lab", "gh pr merge 7 -b 'say \"x\"' -R acme/lab", "gh pr merge 7 -Racme/lab.x",
    "gh pr merge 7 --% -R acme/lab", "Start-Process gh -ArgumentList 'pr merge 7 -R acme/lab'",
]


@pytest.mark.parametrize("command,powershell", [*((c, False) for c in NOT_PLAIN), *((c, True) for c in NOT_PLAIN_PS)])
def test_a_merge_not_written_plainly_is_refused_in_any_repo_with_the_form_to_write(github, command, powershell):
    _stamp()
    said = _judge(command, powershell=powershell)
    assert said and "refused" in said and "gh pr merge N -R OWNER/NAME --merge" in said, (command, said)
    assert "brain ship <pr>" in said and github == []


@pytest.mark.parametrize("command,why", [
    ("gh pr merge 7", "does not name its repo"), ("gh pr merge 7 -R engine", "does not name its repo"),
    (f"GH_REPO=acme/engine gh pr merge 7 {PIN}", "does not name its repo"),
    ("gh pr merge 7 -R acme/engine --merge", "brain ship 7"),
    (f"gh pr merge 7 -R acme/engine --match-head-commit {H[:12]}", "brain ship 7"),
    ("gh api -X PUT repos/acme/engine/pulls/7/merge", "brain ship 7"),
    (f"gh pr merge 7 -R acme/engine --auto {PIN}", "brain ship 7"),
    (f"gh pr merge -R acme/engine {PIN}", "brain ship <pr>"),
    (f"gh pr merge my-branch -R acme/engine {PIN}", "brain ship <pr>"),
    ("gh api graphql -f query='mutation { mergePullRequest(input: {}) { id } }'", "name its repo"),
    ("gh api graphql -f query='mutation { enablePullRequestAutoMerge(input: {}) { id } }'", "name its repo"),
])
def test_a_plain_merge_is_told_what_to_do(github, command, why):
    _stamp()
    for powershell in (False, True):
        if not (powershell and command.startswith("GH_REPO")):
            assert why in (_judge(command, powershell=powershell) or ""), command
    assert github == []


def test_merges_of_repos_that_do_not_ask_go_on_together_and_one_that_asks_refuses_the_call(github):
    assert _judge("gh pr merge 3 -R acme/lab && gh pr merge 4 -R acme/notes --squash") is None
    said = _judge(f"gh pr merge 3 -R acme/lab && gh pr merge 7 -R acme/engine {PIN} && gh pr merge 4 -R acme/notes")
    assert "brain ship 7" in said and github == []


def test_nothing_is_asked_without_the_key_and_a_config_that_cannot_be_read_refuses(github, asks, monkeypatch):
    asks.write_text("{}", encoding="utf-8")
    for command in ("gh pr merge 7 -R acme/engine", "git commit -m 'gh pr merge 7'", "gh pr merge 7"):
        assert _judge(command) is None, command   # no repo asks: nothing of a merge is judged
    assert github == []
    asks.write_text("{broken", encoding="utf-8")
    assert "config.json cannot be read" in _judge("gh pr merge 7 -R acme/engine")
    assert _judge("gh pr view 7 -R acme/engine") is None


def test_a_gate_and_its_merge_in_one_call_are_sent_to_brain_ship(github):
    _stamp()
    said = _judge(f"brain merge-ready 7 --test && gh pr merge 7 -R acme/engine {PIN}")
    assert "brain ship 7" in said and "run the gate" not in said


def test_the_guard_asks_github_nothing(asks, monkeypatch):
    """No merge of a repo that asks goes on from a session, so the guard has no stamp to read and no head to ask:
    the call is judged on its text alone, in no time."""
    _stamp()

    def asked(*a, **k):
        raise AssertionError("the guard asked GitHub")
    monkeypatch.setattr(mergedoor, "pr_now", asked)
    monkeypatch.setattr(mergedoor, "fork_now", asked)
    monkeypatch.setattr(mergedoor, "read_stamp", asked)
    assert "brain ship 7" in _judge(f"gh pr merge 7 -R acme/engine {PIN}")
    assert _judge("gh pr merge 7 -R acme/lab") is None


def test_a_config_that_cannot_be_read_is_said_by_brain_merge_ready_too(prs, asks, capsys):
    asks.write_text("{", encoding="utf-8")
    for args in (("1",), ("1", "--with", "2")):
        assert _ready(prs, *args) == 2
        assert "brain merge-ready: " in capsys.readouterr().err, args


def test_the_hook_refuses_and_the_owners_override_lifts_it(github, monkeypatch, tmp_path):
    p = {"tool_name": "Bash", "tool_input": {"command": "gh pr merge 7 -R acme/engine"}, "cwd": str(tmp_path)}
    assert [(g, c) for g, c, *_ in guards.refusals(p)] == [("merges", "ready")]
    p["tool_name"] = "PowerShell"
    assert [(g, c) for g, c, *_ in guards.refusals(p)] == [("merges", "ready")]
    assert "merges:ready" in _decide(p)["permissionDecisionReason"]
    for allow in ("merges", "merges:ready"):
        monkeypatch.setenv(guards.ALLOW_ENV, allow)
        assert _decide(p) is None, allow


@pytest.mark.parametrize("text", [
    "github " + "/" * 60_000, "gh " * 30_000 + "merge", "gh pr merge 7 " * 5_000, "gh pr merge 7; " * 5_000,
    "merge gh '" + "\\" * 60_000, 'merge gh "' + "$(" * 20_000, "merge gh " + "#x " * 30_000, "merge gh <<A\n" + "x\n" * 30_000,
    "merge gh " + "`" * 60_000, "merge gh @'\n" * 5_000, "merge gh " + "'\"" * 30_000, "", "merge gh",
    "merge gh " + '"$(' * 5_000, "gh pr merge " + "pr merge " * 10_000, "gh " + "api " * 30_000 + "merge",
], ids=range(16))
def test_the_text_is_read_fast_and_never_raises(text):
    for powershell in (False, True):
        start = time.perf_counter()
        mergedoor.names_merge(text, powershell, [])
        assert time.perf_counter() - start < 5, text[:20]   # 0.4 s at most on a quiet machine


# --- every path decides alike when the guard cannot judge ---

GATED = ["gh pr merge 7 -R acme/engine", "gh -R acme/engine pr merge 7 --squash", "bash -c 'gh pr merge 7'",
         "gh api -X PUT repos/acme/engine/pulls/7/merge", "gh.exe pr merge 7", '"gh" pr merge 7', "GH pr merge 7",
         "gh api graphql -f query='mutation { mergePullRequest(input: {}) { clientMutationId } }'"]


@pytest.mark.parametrize("command", GATED)
def test_an_error_the_deadline_and_guard_sh_refuse_a_gated_merge(asks, tmp_path, monkeypatch, command):
    p = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(tmp_path)}
    guarded = guards.protected(guards.calls(command, str(tmp_path)), False, command)
    assert guarded == "a merge while a repo asks for the door (brain ship merges there)"
    assert guards.fail_mode(guards.category(p), p, {}, "off", guarded) == "closed"
    monkeypatch.setattr(guards, "check_merge_ready", lambda *a, **k: 1 / 0)
    assert ("merges", "error") in [(g, c) for g, c, *_ in guards.refusals(p)]
    call = f'BRAIN_CONFIG="{asks.as_posix()}"; needs_python shell "$l" && out_of_time shell "$l" 28'
    [backstop] = _bash_functions([json.dumps(p)], call)
    assert json.loads(backstop)["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.parametrize("command,refused", [
    *((c, True) for c in GATED), ("gh\tpr\tmerge 7 -R acme/engine", True), ("gh pr\tmerge 7", True), ("gh \\\npr \\\nmerge 7", True),
    ("g\\h pr m''erge 7", True), ("gh pr mer\\\nge 7", True), ("for s in merge; do gh pr $s 7; done", True),
    ("& \"C:\\tools\\gh.exe\" pr merge 7", True), ("C:\\tools\\gh.exe pr merge 7", True), ("cd C:\\src\\engine\\\ngh pr merge 7", True),   # a path's \
    ("ls C:\\high\\pr\\merge", False),
    ("gh pr view 7 --json mergeable", False), ("gh pr list --search 'is:merged'", False), ("git merge origin/main", False),
    ("brain merge-ready 7 --test", False), ("echo high; cat merge.md", False), ("gh issue list", False),
])
def test_guard_sh_names_a_merge_however_its_words_are_split(command, refused):
    p = {"tool_name": "Bash", "tool_input": {"command": command}}
    [said] = _bash_functions([json.dumps(p)], 'ready_required=1; gated_merge shell "$l" && echo yes || echo no')
    assert said.strip() == ("yes" if refused else "no")


def test_guard_sh_starts_python_for_a_merge_and_not_for_a_folder_whose_name_ends_in_gh():
    def starts(command):
        p = {"cwd": "D:\\high\\x","tool_name": "Bash", "tool_input": {"command": command}}
        return _bash_functions([json.dumps(p)], 'needs_python shell "$l" && echo yes || echo no')[0].strip() == "yes"
    assert not starts("ls") and not starts("git status") and not starts("brain merge-ready 7")
    for command in (*GATED, "g\\\nh api -X PUT repos/acme/engine/pulls/7/merge", "g\\\nh p\\\nr mer\\\nge 7", "g\\h pr merge 7", "gh\tpr\tmerge 7", "G=g; ${G}h pr merge 7", "& ('g'+'h') pr merge 7"):
        assert starts(command), command


@pytest.mark.parametrize("text,refused", [
    (json.dumps(MERGE), True), (json.dumps(MERGE, indent=2), True), ("{}", False),
    ('{"merge": {"repos": {"a/b": {"ready_required": false}}}}', False), ("", True),
    ("{", True), (json.dumps(MERGE)[:20], True), ("\ufeff" + json.dumps(MERGE) + "\r\n", True), ("\ufeff{}\n", False),   # cut; a BOM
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


def test_a_gate_brain_ship_refuses_takes_the_earlier_green_stamp_away(asks, tmp_path):
    _hub, fake = ships._setup(tmp_path, 7, repo="acme/engine")
    f = _stamp(head=ships.HEAD)
    ships._merger(fake, gate=ships._gate(blocks=("review",))).run()
    assert ship.entries()[0]["status"] == "refused" and not f.exists()


@pytest.mark.parametrize("sha,merged", [(BASE, True), (MOVED, False)])
def test_the_targeted_tests_green_in_brain_ship_prove_a_head_none_of_whose_checks_ran(asks, tmp_path, sha, merged):
    """Its checks all skipped, the gate gave it no proof: the tests brain ship ran on the base the gate read are one."""
    def gate(*a):
        g = ships._gate()(*a)
        g.base_sha, g.tested = BASE, []
        return g
    _hub, fake = ships._setup(tmp_path, 7, rules=[(r"rev-parse --verify origin/main", ship.Result(0, sha + "\n")),
                                                 (r"gh api graphql", ship.Result(0, _answer()))], repo="acme/engine")
    ships._merger(fake, gate=gate).run()
    [e] = ship.entries()
    assert (e["status"] == "merged") is merged, e
    tested = json.loads(mergeready.stamp_path("acme/engine", ships.HEAD).read_text(encoding="utf-8"))["tested"]
    assert tested == ([{"how": "tests", "onto": BASE, "commit": ships.HEAD, "by": "brain ship"}] if merged else [])


def test_brain_ship_proves_the_base_its_tests_ran_on_not_the_one_after_the_ci_wait(asks, tmp_path):
    """Behind main, caught up and tested on main at BASE; main moved to MOVED during the CI wait: no proof of MOVED."""
    def gate(*a):
        g = ships._gate()(*a)
        g.base_sha, g.tested = MOVED, []   # the regate read main as it is now
        return g
    shas = iter([BASE, MOVED, MOVED, MOVED])
    _hub, fake = ships._setup(tmp_path, 7, rules=[ships.BEHIND, (r"rev-parse --verify origin/main", lambda c, w: ship.Result(0, next(shas) + "\n")),
                                                 (r"gh api graphql", ship.Result(0, _answer(sha=MOVED)))], repo="acme/engine")
    ships._merger(fake, gate=gate).run()
    [e] = ship.entries()
    assert e["status"] == "failed" and "the merge's door" in e["reason"], e


@pytest.mark.parametrize("behind", [False, True])
def test_the_targeted_tests_red_in_brain_ship_take_the_earlier_green_stamp_away(asks, tmp_path, behind):
    _hub, fake = ships._setup(tmp_path, 7, rules=[(r"test --changed", ship.Result(1, "1 failed")), *([ships.BEHIND] if behind else [])],
                              repo="acme/engine")
    f = _stamp(head=ships.HEAD)
    ships._merger(fake, gate=_ship_gate()).run()
    [e] = ship.entries()
    assert e["status"] == "failed" and "targeted tests" in e["reason"] and not f.exists()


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
    return mergedoor.merge_refusal(slug, n, p.heads[n], p.now(n), lambda repo, base, head: run_git(
        p.repo, "merge-base", base, head).strip())   # what GitHub's comparison says


def test_a_ready_pr_of_a_repo_that_asks_is_sent_to_brain_ship(prs, capsys):
    """Its merge is the merge train's or the merger's: the gate names brain ship, no gh pr merge to paste."""
    assert _ready(prs, "1") == 0
    out = capsys.readouterr().out
    assert "READY: brain ship 1 (merge.repos.acme/engine.ready_required" in out and "gh pr merge" not in out, out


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
    prose = make_repo.commit(prs.repo, {"docs/a.md": "a\n", "NOTES.rst": "b\n"})
    assert mergetogether.untested_code(prs.repo, base, prose, []) == ""
    for name in ("hook.sh", "config.schema.json", "app.ts", "Makefile", "requirements.txt", "CMakeLists.txt", "data/denylist.txt"):
        before, prose = prose, make_repo.commit(prs.repo, {name: "x\n"})
        assert name in mergetogether.untested_code(prs.repo, before, prose, []), name
        assert mergetogether.untested_code(prs.repo, before, prose, ["tests/test_x.py"]) == ""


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


def _land(p, how, branch):
    """GitHub's merge of ``branch`` into main by one of the three methods a repo may allow."""
    if how == "squash":
        run_git(p.repo, "merge", "-q", "--squash", branch)
        run_git(p.repo, "commit", "-q", "-m", branch)
    elif how == "rebase":   # new commits, the same changes
        run_git(p.repo, "cherry-pick", "--no-ff", f"main..{branch}")
    else:
        run_git(p.repo, "merge", "-q", "--no-ff", "-m", branch, branch)
    run_git(p.repo, "push", "-q", "origin", "main")


@pytest.mark.parametrize("how,merges", [("merge", True), ("squash", False), ("rebase", False)])
def test_the_proof_of_a_pr_stacked_on_another_holds_only_if_that_one_keeps_its_commits(prs, make_repo, capsys, how, merges):
    """PR 3, made on PR 1's branch, takes out the file PR 1 adds. After a squash or a rebase of PR 1 GitHub's merge of PR 3
    keeps that file (the merge base is main's, where it was not), though main has the very tree the set was tested on."""
    run_git(prs.repo, "switch", "-q", "pr1")
    prs.heads[1] = make_repo.commit(prs.repo, {"debug.flag": "on\n"})
    run_git(prs.repo, "switch", "-q", "-c", "pr3")
    (prs.repo / "debug.flag").unlink()
    prs.heads[3] = make_repo.commit(prs.repo, {"tests/test_three.py": "from pathlib import Path\n\n\ndef test_three():\n"
                                                                       "    assert not Path('debug.flag').exists()\n"})
    run_git(prs.repo, "push", "-q", "origin", "pr1", "pr3")
    run_git(prs.repo, "switch", "-q", "main")
    for n in (1, 3):
        review.stamp(prs.heads[n], 0, 0)
    assert _ready(prs, "1", "--with", "3", "--test") == 0, capsys.readouterr().out
    _land(prs, how, "pr1")
    merged = run_git(prs.repo, "merge-tree", "--write-tree", "main", "pr3").split()[0]
    assert ("debug.flag" in run_git(prs.repo, "ls-tree", "--name-only", merged)) is not merges   # what GitHub would make
    why = _refused(prs, 3)
    assert (why == "") is merges and (merges or "was squashed or rebased since" in why), why
    capsys.readouterr()
    assert _ready(prs, "3") == (0 if merges else 1)   # the gate reads the same proof alike
    out = capsys.readouterr().out
    assert ("BLOCK merged-tree behind main" in out) is not merges, out
    if not merges:   # --test is no way out: main moved under the files both PRs touch, so the PR merges main in
        assert _ready(prs, "3", "--test") == 1 and "BLOCK fresh" in capsys.readouterr().out


@pytest.mark.parametrize("how", ["merge", "squash", "rebase"])
def test_a_set_whose_prs_leave_main_apart_merges_by_any_method(prs, how):
    assert _ready(prs, "1", "--with", "2", "--test") == 0
    _land(prs, how, "pr1")
    assert _refused(prs, 2) == ""


def test_another_prs_tests_prove_nothing_of_the_last_one_of_a_set(prs, make_repo, capsys):
    run_git(prs.repo, "switch", "-q", "-c", "pr3", "main")
    prs.heads[3] = make_repo.commit(prs.repo, {"run.sh": "x\n"})
    run_git(prs.repo, "push", "-q", "origin", "pr3")
    run_git(prs.repo, "switch", "-q", "main")
    review.stamp(prs.heads[3], 0, 0)
    prs.main({"other.md": "x\n"})
    assert _ready(prs, "1", "--test") == 0
    for args in (("3", "--test"), ("1", "--with", "3", "--test")):
        capsys.readouterr()
        assert _ready(prs, *args) == 1, args
        assert "no test was chosen for 1 file(s) that are not prose: run.sh" in capsys.readouterr().out, args
    _land(prs, "merge", "pr1")
    assert "no green brain merge-ready" in _refused(prs, 3)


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


def test_every_test_of_the_last_prs_own_change_runs_in_a_set(prs, make_repo, capsys):
    """PR 3, made on PR 1's first commit (which loosens a test), puts main's strict test back. From main to the set that file
    does not change, so it was not chosen; PR 1's second commit makes it red: green alone, red together."""
    strict = "def test_lib():\n    from pathlib import Path\n    assert Path('lib.py').read_text() == 'X = 1\\n'\n"
    prs.main({"tests/test_lib.py": strict})
    run_git(prs.repo, "switch", "-q", "-c", "pr4", "main")
    make_repo.commit(prs.repo, {"tests/test_lib.py": "def test_lib():\n    pass\n"})
    run_git(prs.repo, "switch", "-q", "-c", "pr3")
    prs.heads[3] = make_repo.commit(prs.repo, {"tests/test_lib.py": strict, "tests/test_three.py": "def test_three():\n    pass\n"})
    run_git(prs.repo, "switch", "-q", "pr4")
    prs.heads[4] = make_repo.commit(prs.repo, {"lib.py": "X = 2\n"})
    run_git(prs.repo, "push", "-q", "origin", "pr3", "pr4")
    run_git(prs.repo, "switch", "-q", "main")
    for n in (3, 4):
        review.stamp(prs.heads[n], 0, 0)
    assert _ready(prs, "4", "--with", "3", "--test") == 1
    out = capsys.readouterr().out
    assert "pytest exit 1" in out and "test_lib" in out, out
    _land(prs, "merge", "pr4")
    assert _refused(prs, 3)


def test_a_set_red_on_a_second_run_takes_its_proof_away(prs, monkeypatch, capsys):
    assert _ready(prs, "1", "--with", "2", "--test") == 0
    f = mergeready.stamp_path("acme/engine", prs.heads[2])
    assert f.is_file()
    monkeypatch.setattr(mergetogether, "run_tests", lambda *a: (1, "FAILED tests/test_two.py"))
    assert _ready(prs, "1", "--with", "2", "--test") == 1 and not f.exists()
    _land(prs, "merge", "pr1")
    assert "no green brain merge-ready" in _refused(prs, 2)


def test_a_set_whose_pytest_did_not_start_keeps_its_proof(prs, monkeypatch, capsys):
    assert _ready(prs, "1", "--with", "2", "--test") == 0
    monkeypatch.setattr(mergetogether, "run_tests", lambda *a: (127, "no-such-python"))
    assert _ready(prs, "1", "--with", "2", "--test") == 1
    _land(prs, "merge", "pr1")
    assert _refused(prs, 2) == ""


def test_the_reasons_no_proof_is_given_are_said(prs, monkeypatch):
    t = mergetogether.Together([], steps=[mergetogether.Step(1, prs.heads[1], merged=True, github="a" * 40),
                                          mergetogether.Step(2, prs.heads[2], merged=True, github="b" * 40)],
                               result="c" * 40, tests_run=True, tests_rc=0)
    t.gates = [mergeready.Gate(n, "acme/engine", prs.heads[n], "main") for n in (1, 2)]
    monkeypatch.setattr(mergetogether, "_tree", lambda repo, commit: commit[:1] * 40)   # GitHub's tree is not the driver's
    proof, why = mergetogether._set_proof(t, prs.repo)
    assert proof is None and "GitHub merges with no driver, into another tree" in why and "merge main into it" in why
    g = mergeready.Gate(1, "acme/engine", prs.heads[1], "main", base_sha=BASE, tested=[{"how": "tests", "onto": BASE, "by": "brain ship"}])
    monkeypatch.setattr(mergetogether, "_holds", lambda *a: True)
    assert mergetogether._proved_now(g, prs.repo).startswith("the targeted tests of brain ship green on the merge onto main")


def test_a_set_red_in_the_other_order_takes_its_proof_away_too(prs, monkeypatch, capsys):
    assert _ready(prs, "1", "--with", "2", "--test") == 0   # #2 proved after #1
    monkeypatch.setattr(mergetogether, "run_tests", lambda *a: (1, "FAILED tests/test_two.py"))
    assert _ready(prs, "2", "--with", "1", "--test") == 1   # the same tree, red
    _land(prs, "merge", "pr1")
    assert "no green brain merge-ready" in _refused(prs, 2)


def test_a_stacked_pr_that_merged_main_in_is_told_why_the_set_does_not_prove_it(prs, make_repo, capsys):
    run_git(prs.repo, "switch", "-q", "-c", "pr3", "pr1")
    make_repo.commit(prs.repo, {"tests/test_three.py": "def test_three():\n    pass\n"})
    run_git(prs.repo, "switch", "-q", "main")
    prs.main({"other.txt": "x\n"})
    for n in (1, 3):   # « Update branch » on both
        run_git(prs.repo, "switch", "-q", f"pr{n}")
        run_git(prs.repo, "merge", "-q", "--no-ff", "-m", "main", "main")
        prs.heads[n] = run_git(prs.repo, "rev-parse", "HEAD").strip()
        review.stamp(prs.heads[n], 0, 0)
        run_git(prs.repo, "push", "-q", "origin", f"pr{n}")
    run_git(prs.repo, "switch", "-q", "main")
    capsys.readouterr()
    _ready(prs, "1", "--with", "3", "--test")
    out = capsys.readouterr().out
    assert "#3 gets no proof of its merge after the others: it leaves the PRs before it at more than one commit: once they merged" in out


@pytest.mark.parametrize("conclusion", ["SKIPPED", "NEUTRAL"])
def test_a_head_none_of_whose_checks_ran_is_tested_before_it_merges(prs, monkeypatch, capsys, conclusion):
    """It holds main's tip and its rollup is green, but nothing ran on its tree: --test runs the tests."""
    monkeypatch.setattr(mergeready, "gh_view", lambda *a, **k: {**prs.view(*a, **k), "statusCheckRollup": [
        {**GREEN[0], "conclusion": conclusion}]})
    assert _ready(prs, "1") == 1
    assert "none of its checks ran (all skipped or neutral): brain merge-ready 1 --test" in capsys.readouterr().out
    assert _ready(prs, "1", "--test") == 0 and "test module(s) green" in capsys.readouterr().out
    assert _refused(prs, 1) == ""


def test_a_head_its_own_ci_skipped_whole_and_no_test_covers_merges_after_the_test_run(prs, make_repo, monkeypatch, capsys):
    """Its CI saw the merged tree and had nothing to run, brain impact chose nothing: merging main in would change nothing."""
    run_git(prs.repo, "switch", "-q", "-c", "pr3", "main")
    prs.heads[3] = make_repo.commit(prs.repo, {"conf/app.yaml": "x: 1\n"})
    run_git(prs.repo, "push", "-q", "origin", "pr3")
    run_git(prs.repo, "switch", "-q", "main")
    review.stamp(prs.heads[3], 0, 0)
    monkeypatch.setattr(mergeready, "gh_view", lambda *a, **k: {**prs.view(*a, **k), "statusCheckRollup": [
        {**GREEN[0], "conclusion": "SKIPPED"}]})
    assert _ready(prs, "3") == 1 and _ready(prs, "3", "--test") == 0, capsys.readouterr().out
    assert _refused(prs, 3) == ""
    prs.main({"other.py": "x\n"})   # behind, nothing ran on its merge: no way round a test
    assert _ready(prs, "3", "--test") == 1 and "no test was chosen for 1 file(s)" in capsys.readouterr().out


@pytest.mark.parametrize("state", [{"conclusion": "FAILURE"}, {"status": "IN_PROGRESS", "conclusion": None}])
def test_a_head_red_or_still_running_is_not_said_to_have_run_nothing(prs, monkeypatch, capsys, state):
    monkeypatch.setattr(mergeready, "gh_view", lambda *a, **k: {**prs.view(*a, **k), "statusCheckRollup": [{**GREEN[0], **state}]})
    assert _ready(prs, "1") == 1
    out = capsys.readouterr().out
    assert "BLOCK ci" in out and "none of its checks ran" not in out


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
