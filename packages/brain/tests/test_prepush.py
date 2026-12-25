"""wi-brain-main-prepush-guard (spec-brain-multi-seat § 3.7, OW-6): the pre-push hook git runs for every harness
refuses a push to main or master and a non-fast-forward push outside refs/claims/; brain prepush install writes it
(a plan, then --apply; another hook never overwritten); brain check --history flags a first-parent commit of main
that came from no pull request."""

import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from brain import cli, prepush
from conftest import GIT_ENV


@pytest.fixture(autouse=True)
def git_identity(monkeypatch):
    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)


def _git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=check)


def _commit(repo: Path, name: str, message: str = "") -> str:
    (repo / name).write_text(name, encoding="utf-8")
    _git(repo, "add", name)
    _git(repo, "commit", "-qm", message or f"add {name}")
    return _git(repo, "rev-parse", "HEAD").stdout.strip()


@pytest.fixture
def clone(tmp_path):
    """A bare origin with main, and a clone of it with the hook installed."""
    origin, work = tmp_path / "origin.git", tmp_path / "work"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    _git(tmp_path, "clone", "-q", str(origin), str(work))
    _git(work, "checkout", "-qb", "main")
    _commit(work, "a")
    _git(work, "push", "-q", "origin", "main")   # before the hook: the origin's first main
    assert prepush.install([work], do_apply=True) == 0
    return work


def _push(work: Path, *args: str) -> subprocess.CompletedProcess:
    return _git(work, "push", "-q", "origin", *args, check=False)


# --- the hook ---

def test_a_push_to_main_or_master_is_refused_whatever_its_form(clone):
    _commit(clone, "b")
    for spec in ("main", "HEAD:main", "HEAD:refs/heads/main", "HEAD:master", ":main"):
        r = _push(clone, spec)
        assert r.returncode != 0 and "brain pre-push: refused: a push to" in r.stderr, spec
    assert _git(clone, "ls-remote", "origin", "refs/heads/master").stdout == ""


def test_a_branch_a_new_ref_and_a_deletion_pass(clone):
    _git(clone, "checkout", "-qb", "feat/x")
    _commit(clone, "b")
    assert _push(clone, "feat/x").returncode == 0
    _commit(clone, "c")
    assert _push(clone, "feat/x").returncode == 0   # a fast-forward
    assert _push(clone, "HEAD:refs/tags/v1").returncode == 0
    assert _push(clone, ":feat/x").returncode == 0   # a deletion of a ref other than main


def test_a_force_push_is_refused_but_under_refs_claims(clone):
    _git(clone, "checkout", "-qb", "feat/y")
    _commit(clone, "b")
    assert _push(clone, "feat/y").returncode == 0
    _git(clone, "reset", "-q", "--hard", "HEAD~1")
    _commit(clone, "c")
    r = _push(clone, "--force", "feat/y")
    assert r.returncode != 0 and "not a fast-forward" in r.stderr
    claim = "refs/claims/lab/wi-x"
    assert _push(clone, f"HEAD~1:{claim}").returncode == 0
    assert _push(clone, "--force", f"HEAD:{claim}").returncode == 0   # a claim's compare-and-swap moves it
    assert _push(clone, f":{claim}").returncode == 0


def test_no_verify_skips_it_and_the_audit_flags_it(clone):
    _commit(clone, "b", "a direct commit")
    assert _git(clone, "push", "-q", "--no-verify", "origin", "main", check=False).returncode == 0
    _git(clone, "fetch", "-q", "origin")
    code, lines = prepush.audit_lines(clone, "2000-01-01")
    assert code == 1 and any("came from no pull request" in x and "a direct commit" in x for x in lines)


# --- the install: a plan, then an apply ---

def test_install_plans_writes_and_never_overwrites_another_hook(tmp_path, capsys):
    repo = tmp_path / "r"
    _git(tmp_path, "init", "-q", str(repo))
    hook = repo / ".git" / "hooks" / "pre-push"
    assert prepush.plan(repo).state == "write" and not hook.exists()
    assert cli.main(["prepush", "install", "--repo", str(repo)]) == 0
    assert "pre-push hook written (--apply)" in capsys.readouterr().out and not hook.exists()
    assert cli.main(["prepush", "install", "--repo", str(repo), "--apply"]) == 0
    assert "pre-push hook written" in capsys.readouterr().out
    assert hook.read_bytes() == prepush.HOOK.encode("utf-8") and b"\r\n" not in hook.read_bytes()
    assert prepush.plan(repo).state == "ok"
    hook.write_text(prepush.HOOK + "# older\n", encoding="utf-8")
    assert prepush.plan(repo).state == "update"
    hook.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")   # another tool's hook
    assert cli.main(["prepush", "install", "--repo", str(repo), "--apply", "--json"]) == 1
    got = json.loads(capsys.readouterr().out)
    assert got[0]["state"] == "foreign" and hook.read_text(encoding="utf-8") == "#!/bin/sh\nexit 0\n"
    assert prepush.plan(tmp_path / "nowhere").state == "error"


@pytest.mark.parametrize("body", [b"#!/bin/sh\n# caf\xe9\nexit 0\n", b"\x7fELF\x02\x01\xff\xfe\x00"])
def test_a_hook_that_is_no_utf_8_text_is_another_s_and_is_kept(clone, body):
    hook = clone / ".git" / "hooks" / "pre-push"
    hook.write_bytes(body)
    assert prepush.plan(clone).state == "foreign" and prepush.install([clone], do_apply=True) == 1
    assert hook.read_bytes() == body


@pytest.mark.skipif(os.name != "posix", reason="Windows has no execute bit")
def test_the_brain_s_hook_that_git_would_not_run_is_written_again(clone):
    hook = clone / ".git" / "hooks" / "pre-push"
    hook.chmod(0o644)
    assert prepush.plan(clone).state == "update"
    assert prepush.install([clone], do_apply=True) == 0 and os.access(hook, os.X_OK) and prepush.plan(clone).state == "ok"


def _link(hook: Path, target: Path) -> None:
    hook.unlink(missing_ok=True)
    try:
        hook.symlink_to(target)
    except OSError:
        pytest.skip("no right to make a link here")


@pytest.mark.parametrize("old", [prepush.HOOK + "# older\n", None], ids=["older", "broken"])
def test_a_hook_that_is_a_link_is_never_written_through(clone, tmp_path, capsys, old):
    """What it points to is outside the checkout: the owner's file, changed or made through the link."""
    hook, target = clone / ".git" / "hooks" / "pre-push", tmp_path / "dotfiles-pre-push"
    if old:
        target.write_text(old, encoding="utf-8")
    _link(hook, target)
    assert prepush.plan(clone).state == "foreign" and prepush.install([clone], do_apply=True) == 1
    said = capsys.readouterr().out      # why: not « is not the brain's », which an older one is
    assert f"a link to {target}" in said and ("older" if old else "missing") in said and "not the brain's" not in said, said
    assert hook.is_symlink() and (target.read_text(encoding="utf-8") == old if old else not target.exists())


@pytest.mark.parametrize("given, shown", [
    ("\\\\?\\C:\\dotfiles\\pre-push", "C:\\dotfiles\\pre-push"),
    ("\\\\?\\UNC\\server\\share\\pre-push", "\\\\server\\share\\pre-push"),
    ("\\\\server\\share\\pre-push", "\\\\server\\share\\pre-push"),
    ("../dotfiles/pre-push", "../dotfiles/pre-push")])
def test_where_a_link_leads_is_said_as_its_owner_writes_it(given, shown):
    assert prepush._plain(given) == shown


def test_a_link_to_the_brain_s_own_hook_is_fine(clone, tmp_path):
    hook, target = clone / ".git" / "hooks" / "pre-push", tmp_path / "dotfiles-pre-push"
    hook.replace(target)
    _link(hook, target)
    assert prepush.plan(clone).state == "ok"


@pytest.mark.parametrize("inner", [".git/hooks", "elsewhere"])
def test_a_git_before_2_31_does_not_name_a_folder_after_an_option(clone, monkeypatch, inner):
    """It knows no --path-format and prints it back, then the path as it is, from the folder it was asked in."""
    real = prepush._git

    def older(repo, *args):
        if "--path-format=absolute" not in args:
            return real(repo, *args)
        return subprocess.CompletedProcess(args, 0, f"--path-format=absolute\n{inner}\n", "")
    monkeypatch.setattr(prepush, "_git", older)
    p = prepush.plan(clone)
    assert Path(p.file) == clone / inner / "pre-push" and p.state == ("ok" if inner == ".git/hooks" else "write")


def test_install_honours_core_hookspath_and_reaches_worktrees(tmp_path):
    repo = tmp_path / "r"
    _git(tmp_path, "init", "-q", str(repo))
    _git(repo, "config", "core.hooksPath", ".githooks")
    assert prepush.install([repo], do_apply=True) == 0
    assert (repo / ".githooks" / "pre-push").is_file()
    _git(tmp_path, "init", "-q", str(tmp_path / "w"))
    _commit(tmp_path / "w", "a")
    _git(tmp_path / "w", "worktree", "add", "-q", str(tmp_path / "wt"))
    assert prepush.install([tmp_path / "wt"], do_apply=True) == 0
    assert (tmp_path / "w" / ".git" / "hooks" / "pre-push").is_file()   # the common hooks folder


# --- the audit ---

def test_the_audit_takes_pr_merges_and_squashes(tmp_path):
    repo = tmp_path / "r"
    _git(tmp_path, "init", "-q", "-b", "main", str(repo))
    _commit(repo, "a", "Add the base (#1)")   # a squash naming its PR
    _git(repo, "checkout", "-qb", "feat")
    _commit(repo, "b")
    _git(repo, "checkout", "-q", "main")
    _git(repo, "merge", "-q", "--no-ff", "feat", "-m", "Merge pull request #2 from someone/feat")
    ref, commits, bad = prepush.audit(repo, "2000-01-01")
    assert ref == "main" and len(commits) == 2 and bad == []
    _commit(repo, "c", "a fix straight on main")
    _git(repo, "merge", "-q", "--no-ff", "feat", "-m", "Merge branch feat")   # a merge that is no PR's
    bad = prepush.audit(repo, "2000-01-01")[2]
    assert [c.subject for c in bad] == ["a fix straight on main"]
    assert prepush.audit(repo, "", now=datetime(2100, 1, 1, tzinfo=timezone.utc))[1] == []   # 30 days back
    with pytest.raises(ValueError, match="a day"):
        prepush.audit(repo, "last week")


def test_the_audit_never_prompts_and_says_a_timeout(tmp_path, monkeypatch):
    seen = []

    def slow(*args, **kw):
        seen.append(kw.get("env") or {})
        raise subprocess.TimeoutExpired(["git", "-C", "r", "log", "x"], 30)

    monkeypatch.setattr(prepush.subprocess, "run", slow)
    code, lines = prepush.audit_lines(tmp_path, "2000-01-01")
    assert code == 1 and lines == ["error: history: git did not answer in 30 s (log x)"]
    assert seen[0]["GIT_TERMINAL_PROMPT"] == "0" and seen[0]["GCM_INTERACTIVE"] == "never"


def test_check_history_runs_the_audit(tmp_path, capsys, monkeypatch):
    repo = tmp_path / "r"
    _git(tmp_path, "init", "-q", "-b", "main", str(repo))
    _commit(repo, "a", "Add it (#1)")
    monkeypatch.chdir(repo)
    assert cli.main(["check", "--history", "--repo", str(repo), "--since", "2000-01-01"]) == 0
    assert "each from a pull request" in capsys.readouterr().out
    _commit(repo, "b", "direct")
    assert cli.main(["check", "--history", "--repo", str(repo), "--since", "2000-01-01"]) == 1
    assert "came from no pull request" in capsys.readouterr().out
