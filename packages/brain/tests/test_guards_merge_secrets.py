"""The secrets guard during a merge: a line that a merged branch's own file already holds is not the session's, so a
false positive published there no longer refuses the commit of a conflicted merge. What the session writes stays
refused: in the resolution, in its own files, under a strict folder. Each case is read by the built-in scan, by a
stand-in that writes gitleaks' report, and by the real gitleaks when it is on the PATH."""

import hashlib
import json
import re
import shutil
import subprocess
import types

import pytest
from brain import guards
from conftest import run_git
from test_guards import bash

FAKE = hashlib.sha256(b"an invented digest").hexdigest()   # the false positive main has published
REAL = hashlib.sha256(b"an invented key").hexdigest()      # what a session must never commit
PAT = "ghp_" + hashlib.sha256(b"an invented token").hexdigest()[:36]
STATE = f'NAME = "state"\nstate_token = "{FAKE}"\nLAST = 1\n'   # its line 2 is the false positive
KIND = "RSA " + "PRIVATE KEY"
RULES = [("github-pat", re.compile(r"()ghp_[0-9A-Za-z]{36}()")),
         ("generic-api-key", re.compile(r"(\w*(?:token|key)\w* = \"?)[0-9a-z]{32,}(\"?)"))]


def pem(body):
    return f"-----BEGIN {KIND}-----\n" + f"{body}\n" * 3 + f"-----END {KIND}-----\n"


def _report(repo):
    """What gitleaks writes of the staged lines: the line, and the match with its secret redacted."""
    out = []
    diff = run_git(repo, "diff", "--cached", "-U0")
    for path, rows in guards.diffs.added_lines(diff).items():
        for n, text in rows:
            rule, m = next(((r, m) for r, rx in RULES if (m := rx.search(text))), (None, None))
            if rule and "gitleaks:allow" not in text:
                out.append({"RuleID": rule, "File": path, "StartLine": n, "EndLine": n,
                            "Match": f"{m[1]}REDACTED{m[2]}"})
    return out


@pytest.fixture(params=["built-in", "report", "gitleaks"])
def scan(request, monkeypatch):
    monkeypatch.delenv(guards.ALLOW_ENV, raising=False)
    if request.param == "built-in":
        monkeypatch.setattr(guards, "gitleaks", lambda repo: None)
    elif request.param == "report":
        real, which = guards._run, shutil.which

        def run(argv, cwd, **kw):
            if argv[0] != "leaks":
                return real(argv, cwd, **kw)
            found = _report(cwd)
            with open(argv[argv.index("--report-path") + 1], "w", encoding="utf-8") as fh:
                json.dump(found, fh)
            return types.SimpleNamespace(returncode=1 if found else 0)
        monkeypatch.setattr(guards, "_run", run)
        monkeypatch.setattr(guards.shutil, "which", lambda name, *a, **k: "leaks" if name == "gitleaks"
                            else which(name, *a, **k))
    elif not shutil.which("gitleaks"):
        pytest.skip("gitleaks is not on the PATH")
    return request.param


@pytest.fixture
def repo(git_repo, monkeypatch):
    monkeypatch.setenv("BRAIN_PROJECTS", str(git_repo / "no-registry.yaml"))
    return git_repo


def write(repo, files):
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_bytes(text.encode())


def merge(repo, main=None, feat=None):
    """The branch feat (its own ``feat`` files) merges main (``main``'s files, state.py by default), stopped by a
    conflict on work.txt."""
    write(repo, {"work.txt": "base\n"})
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-qm", "work")
    run_git(repo, "branch", "-M", "main")
    run_git(repo, "checkout", "-q", "-b", "feat")
    write(repo, {"work.txt": "feat\n", **(feat or {})})
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-qm", "feat")
    run_git(repo, "checkout", "-q", "main")
    write(repo, {"work.txt": "main\n", **({"state.py": STATE} if main is None else main)})
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-qm", "main")
    run_git(repo, "checkout", "-q", "feat")
    r = subprocess.run(["git", "-C", str(repo), "merge", "-q", "--no-edit", "main"], capture_output=True)
    assert r.returncode == 1 and (repo / ".git" / "MERGE_HEAD").is_file()


def resolve(repo, files=None):
    write(repo, {"work.txt": "both\n", **(files or {})})
    run_git(repo, "add", "-A")


def refused(repo, where, command="git commit --no-edit"):
    """The commit is refused for one line, ``where``, and no other (two scans may name it by two rules)."""
    reason = bash(repo, command) or ""
    assert f"git commit refused: {where} (" in reason, reason or "the commit passed"
    assert REAL not in reason and FAKE not in reason
    hits = guards.commit_secrets(str(repo), [guards.WHOLE_TREE] if "git add" in command else [], False)
    assert {hit.split(" (")[0] for hit in hits} == {where}
    return True


# --- what passes -------------------------------------------------------------------------------------------------

def test_a_false_positive_of_the_merged_branch_passes(repo, scan):
    merge(repo)
    write(repo, {"work.txt": "both\n"})
    for command in ("git add -A && git commit --no-edit", "git add work.txt && git status && git commit --no-edit",
                    'git commit -am "merge main"'):   # judged before the add: the working tree is read
        assert bash(repo, command) is None, command
    run_git(repo, "add", "-A")
    for command in ("git commit --no-edit", 'git commit -m "merge main"'):
        assert bash(repo, command) is None, command
    assert bash(repo / "notes", "git commit --no-edit") is None   # from a subfolder too


@pytest.mark.parametrize("text", [f"x = 1\n{PAT}\n", f"x = 1\nplain_token = {FAKE}\ny = 2\n",
                                  f'x = 1\r\nstate_token = "{FAKE}"\r\ny = 2\r\n', pem(FAKE)])
def test_each_shape_of_a_false_positive_passes(repo, scan, text):
    merge(repo, main={"state.py": text})
    resolve(repo)
    assert bash(repo, "git commit --no-edit") is None


def test_it_passes_wherever_the_resolution_moves_it(repo, scan):
    """Matched by the line's content in the parent's file, not by its number."""
    merge(repo, main={"work.txt": "main\n" + STATE})
    resolve(repo, {"work.txt": "both\none line more\n" + STATE})
    assert bash(repo, "git commit --no-edit") is None


def test_every_merged_branch_is_read(repo, scan):
    run_git(repo, "branch", "-M", "main")
    for name in ("one", "two"):
        run_git(repo, "checkout", "-q", "-b", name, "main")
        write(repo, {f"{name}.py": STATE})
        run_git(repo, "add", "-A")
        run_git(repo, "commit", "-qm", name)
    run_git(repo, "checkout", "-q", "-b", "feat", "main")
    write(repo, {"own.txt": "own\n"})
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-qm", "own")
    run_git(repo, "merge", "-q", "--no-commit", "one", "two")
    assert len((repo / ".git" / "MERGE_HEAD").read_text().split()) == 2
    assert bash(repo, "git commit --no-edit") is None


# --- what stays refused ------------------------------------------------------------------------------------------

def test_a_secret_written_in_the_resolution_is_refused(repo, scan):
    merge(repo)
    resolve(repo, {"work.txt": f'both\nmy_token = "{REAL}"\n'})
    assert refused(repo, "work.txt:2") and refused(repo, "work.txt:2", "git add -A && git commit --no-edit")
    resolve(repo, {"state.py": f'my_token = "{REAL}"\n' + STATE})   # beside the false positive, in its own file
    assert refused(repo, "state.py:1")


def test_a_secret_in_place_of_the_false_positive_is_refused(repo, scan):
    """The same file, the same line number, the same words around it: only the value is the session's."""
    merge(repo)
    resolve(repo, {"state.py": STATE.replace(FAKE, REAL)})
    assert refused(repo, "state.py:2") and refused(repo, "state.py:2", "git add -A && git commit --no-edit")


def test_a_secret_of_the_branchs_own_file_is_refused(repo, scan):
    merge(repo, feat={"own.py": "x = 1\n"})
    resolve(repo, {"own.py": f'x = 1\nmy_token = "{REAL}"\n'})
    assert refused(repo, "own.py:2")
    resolve(repo, {"own.py": STATE})   # main holds that very line, in another file
    assert refused(repo, "own.py:2")
    resolve(repo, {"own.py": "x = 1\n", "new.py": f'my_token = "{REAL}"\n'})   # a file of neither branch
    assert refused(repo, "new.py:1")
    run_git(repo, "rm", "-q", "--cached", "new.py")   # untracked: the add of the same call stages it
    assert refused(repo, "new.py:1", "git add new.py && git commit --no-edit")


@pytest.mark.parametrize("folder", ["machines", "memory"])
def test_a_strict_folder_is_refused_whatever_main_holds(repo, scan, folder):
    merge(repo, main={f"{folder}/state.py": STATE})
    resolve(repo)
    assert refused(repo, f"{folder}/state.py:2")
    assert refused(repo, f"{folder}/state.py:2", "git add -A && git commit --no-edit")


def test_a_key_under_a_published_header_is_refused(repo, scan):
    """The opening line of a private key says nothing of the key: its whole block is compared."""
    merge(repo, main={"key.txt": pem(FAKE)})
    resolve(repo, {"key.txt": pem(REAL)})
    if scan != "report":   # the stand-in knows no such rule
        assert refused(repo, "key.txt:1")
    resolve(repo, {"key.txt": pem(FAKE).rsplit("-----END", 1)[0]})   # a block with no end proves nothing
    if scan == "built-in":
        assert refused(repo, "key.txt:1")


# --- as before: no merge, or parents that cannot be read ----------------------------------------------------------

def test_a_commit_that_is_no_merge_is_judged_as_before(repo, scan):
    merge(repo)
    run_git(repo, "merge", "--abort")
    run_git(repo, "checkout", "-q", "main", "--", "state.py")
    assert refused(repo, "state.py:2", "git commit -m state")   # the merged branch's file, in the branch's own commit
    run_git(repo, "reset", "-q", "--hard")
    subprocess.run(["git", "-C", str(repo), "merge", "-q", "--squash", "main"], capture_output=True)
    resolve(repo)
    assert refused(repo, "state.py:2", "git commit -m squash")


@pytest.mark.parametrize("command", ["git merge --quit && git commit -m x",
                                     "git reset -q && git add -A && git commit -m x",
                                     "git commit --no-edit && git add -A && git commit -m x"])
def test_a_call_that_ends_the_merge_first_is_judged_as_before(repo, scan, command):
    merge(repo)
    resolve(repo)
    reason = bash(repo, command) or ""
    assert "git commit refused: state.py:2 (" in reason


@pytest.mark.parametrize("head", ["", "main", "0" * 40, "--output=x", "\xff\xfe"])
def test_parents_that_cannot_be_read_refuse_as_before(repo, scan, head):
    merge(repo)
    resolve(repo)
    (repo / ".git" / "MERGE_HEAD").write_bytes(head.encode("latin-1") + b"\n")
    assert guards.commit_secrets(str(repo), [], False)[0].startswith("state.py:2 (")
    assert not (repo / "x").exists()


def test_a_parents_file_that_cannot_be_read_refuses_as_before(repo, scan, monkeypatch):
    merge(repo)
    resolve(repo)
    real = guards._run

    def run(argv, cwd, **kw):
        if "cat-file" in argv:
            raise subprocess.TimeoutExpired(argv, 10)
        return real(argv, cwd, **kw)
    monkeypatch.setattr(guards, "_run", run)
    assert guards.commit_secrets(str(repo), [], False)[0].startswith("state.py:2 (")


# --- a finding of gitleaks, matched to its line -------------------------------------------------------------------

@pytest.mark.parametrize("found, held", [
    ({}, True),
    ({"StartLine": 1, "EndLine": 1}, False),              # main holds line 1 too, but it is not the finding's
    ({"StartLine": 1}, True),                             # a finding of two lines, both main's
    ({"EndLine": 4}, False),                              # past the file's end
    ({"StartLine": 0, "EndLine": 2}, False),
    ({"StartLine": 2, "EndLine": 1}, False),
    ({"StartLine": None}, False),
    ({"File": "work.txt"}, False),
    ({"File": None}, False),
    ({"Match": 'other_token = "REDACTED"'}, False),       # another line's words: the number is wrong
    ({"Match": 'state_token = "'}, False),                # no secret in it
    ({"Match": None}, False),
    ({"Match": "REDACTED"}, True),                        # no word kept, but the line has a secret's shape
    ({"Match": "REDACTED", "StartLine": 3, "EndLine": 3}, False),   # no word kept, a line of no such shape
])
def test_a_finding_is_dropped_only_when_its_line_carries_it(repo, found, held):
    merge(repo)
    resolve(repo)
    leak = guards.Leak("state.py:2 (generic-api-key)")
    leak.found = {"File": "state.py", "StartLine": 2, "EndLine": 2, "Match": 'state_token = "REDACTED"', **found}
    assert guards._merged(str(repo)).leak(leak) is held


def test_a_hit_with_no_report_stays(repo):
    merge(repo)
    resolve(repo)
    assert guards._merged(str(repo)).leak("state.py:2 (generic-api-key)") is False


def test_bytes_that_are_no_text_prove_nothing(repo):
    """Two different bytes read as the same replacement character: such a line is never taken for the parent's."""
    merge(repo, main={})
    line = f'state_token = "{FAKE}" # '.encode()
    run_git(repo, "merge", "--abort")
    run_git(repo, "checkout", "-q", "main")
    (repo / "state.py").write_bytes(line + b"\xe8\n")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-qm", "latin")
    run_git(repo, "checkout", "-q", "feat")
    subprocess.run(["git", "-C", str(repo), "merge", "-q", "--no-edit", "main"], capture_output=True)
    (repo / "state.py").write_bytes(line + b"\xe9\n")
    resolve(repo)
    assert guards._merged(str(repo)).holds("state.py", {1: line.decode() + "\ufffd"}, 1, 1) is False


def test_only_so_many_files_are_read(repo, monkeypatch):
    monkeypatch.setattr(guards, "gitleaks", lambda repo: None)
    monkeypatch.setattr(guards, "HELD_FILES", 2)
    merge(repo, main={f"s{i}.py": STATE for i in range(4)})
    resolve(repo)
    assert guards.commit_secrets(str(repo), [], False) == ["s2.py:2 (assignment)", "s3.py:2 (assignment)"]


# --- what git SUB --continue records ------------------------------------------------------------------------------

@pytest.mark.parametrize("command", ["git merge --continue", "git merge --cont", "git add -A && git merge --continue"])
def test_a_merge_continue_is_read_as_its_commit(repo, scan, command):
    """The merged branch's own lines pass, the session's do not."""
    merge(repo)
    resolve(repo)
    assert bash(repo, command) is None
    resolve(repo, {"mine.py": f'state_token = "{REAL}"\n'})
    reason = bash(repo, command) or ""
    assert "git merge --continue refused: mine.py:1 (" in reason and REAL not in reason, reason or "it passed"


@pytest.mark.parametrize("command", ["git rebase --continue", "git cherry-pick --continue", "git revert --continue",
                                     "git am --continue", "git am --resolved", "git am -r", "git am -3r",
                                     "git rebase --con"])
def test_the_other_continues_are_read_too(repo, scan, command):
    write(repo, {"mine.py": f'state_token = "{REAL}"\n'})
    run_git(repo, "add", "-A")
    reason = bash(repo, command) or ""
    assert "--continue refused: mine.py:1 (" in reason and REAL not in reason, reason or "it passed"


def test_an_abort_or_a_skip_is_not_read(repo, scan):
    write(repo, {"mine.py": f'state_token = "{REAL}"\n'})
    run_git(repo, "add", "-A")
    for command in ("git merge --abort", "git rebase --skip", "git am --abort", "git rebase --edit-todo"):
        assert bash(repo, command) is None, command
