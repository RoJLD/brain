"""brain release apply (wi-brain-release-apply; docs/release.md, « 4. The pin and the machines »): the install in one
owner gesture, with a fake installer and a fake engine made in the test (no real install, no network): the
installer's plan, one y, -Apply, the version against the pin, the engine clone fast-forwarded by its rule, brain
release verify, the open sessions named. Each step stops the rest when it fails and says which; the command refuses an
agent's session."""

import contextlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_engine_clone import CLASHES, clash, half_way, merge_that, put_aside

from brain import cli, engineclone, gestures, releaseapply

needs_git = pytest.mark.skipif(not shutil.which("git"), reason="git missing")
INSTALLER = '''import os, sys
from pathlib import Path
log = Path(os.environ["FAKE_LOG"])
with log.open("a", encoding="utf-8") as fh:
    fh.write("installer " + " ".join(sys.argv[1:]) + "\\n")
if "-Apply" not in sys.argv:
    if os.environ.get("FAKE_PLAN_SLEEP"):
        import time
        time.sleep(float(os.environ["FAKE_PLAN_SLEEP"]))
    print("plan: install brain " + os.environ["FAKE_PIN"])
    sys.exit(int(os.environ.get("FAKE_PLAN_EXIT", "0")))
if os.environ.get("FAKE_APPLY_EXIT"):
    print("install failed")
    sys.exit(int(os.environ["FAKE_APPLY_EXIT"]))
Path(os.environ["FAKE_INSTALLED"]).write_text(os.environ.get("FAKE_GETS", os.environ["FAKE_PIN"]), encoding="utf-8")
print("installed")
'''
BRAIN = '''import os, sys
from pathlib import Path
with Path(os.environ["FAKE_LOG"]).open("a", encoding="utf-8") as fh:
    fh.write("brain " + " ".join(sys.argv[1:]) + "\\n")
if sys.argv[1:] == ["--version"]:
    if os.environ.get("FAKE_VERSION_GARBAGE"):
        print("Traceback (most recent call last): ...")
        sys.exit(1)
    print("brain " + Path(os.environ["FAKE_INSTALLED"]).read_text(encoding="utf-8").lstrip("v"))
    sys.exit(0)
if sys.argv[1:3] == ["release", "verify"]:
    print("verify   passed" if not os.environ.get("FAKE_VERIFY_EXIT") else "verify   FAILED")
    sys.exit(int(os.environ.get("FAKE_VERIFY_EXIT", "0")))
sys.exit(3)
'''


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                          timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


@pytest.fixture
def brain(tmp_path, monkeypatch):
    """A planning brain at pin v1.2.0 with a fake installer (install.py), a fake engine command, the installed
    version 1.1.0, an engine clone one commit behind its remote: SimpleNamespace(root, log, brain, clone, behind)."""
    cfgfile = tmp_path / "gitconfig"
    cfgfile.write_text("[user]\n\tname = Ada\n\temail = ada@example.com\n[commit]\n\tgpgsign = false\n"
                       "[init]\n\tdefaultBranch = main\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfgfile))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for var in gestures.MARKER_NAMES:
        monkeypatch.delenv(var, raising=False)
    remote, clone, other = tmp_path / "engine.git", tmp_path / "clone", tmp_path / "other"
    git(tmp_path, "init", "--quiet", "--bare", str(remote))
    git(tmp_path, "clone", "--quiet", str(remote), str(other))
    (other / "a.txt").write_text("a\n", encoding="utf-8")
    git(other, "add", "a.txt")
    git(other, "commit", "--quiet", "-m", "a")
    git(other, "push", "--quiet", "origin", "main")
    git(tmp_path, "clone", "--quiet", str(remote), str(clone))
    (other / "b.txt").write_text("b\n", encoding="utf-8")
    git(other, "add", "b.txt")
    git(other, "commit", "--quiet", "-m", "b")
    git(other, "push", "--quiet", "origin", "main")
    root = tmp_path / "brain"
    root.mkdir()
    (root / "config.json").write_text(json.dumps({"v": 1, "engine": {
        "repo": "ada/engine", "pin": "v1.2.0", "installer": "install.py", "clone": str(clone)}}), encoding="utf-8")
    (root / "install.py").write_text(INSTALLER, encoding="utf-8")
    fake = tmp_path / "fake_brain.py"
    fake.write_text(BRAIN, encoding="utf-8")
    installed = tmp_path / "installed.txt"
    installed.write_text("1.1.0", encoding="utf-8")
    log = tmp_path / "log.txt"
    for k, v in {"FAKE_LOG": log, "FAKE_PIN": "v1.2.0", "FAKE_INSTALLED": installed}.items():
        monkeypatch.setenv(k, str(v))
    for k in ("FAKE_PLAN_EXIT", "FAKE_APPLY_EXIT", "FAKE_GETS", "FAKE_VERIFY_EXIT", "FAKE_PLAN_SLEEP",
              "FAKE_VERSION_GARBAGE"):
        monkeypatch.delenv(k, raising=False)
    return SimpleNamespace(root=root, log=log, brain=[sys.executable, str(fake)], clone=clone,
                           behind=git(other, "rev-parse", "HEAD"))


def args(b, **kw):
    base = dict(planning=str(b.root), root=None, yes=True, tests=True, offline=False)
    return SimpleNamespace(**{**base, **kw})


def run(b, capsys, refused="", sessions=lambda: ["local_abcd1234 a coordinator (idle)"], **kw):
    code = releaseapply.main(args(b, **kw), brain=b.brain, refused=refused, sessions=sessions)
    return code, capsys.readouterr().out


def logged(b) -> list[str]:
    return b.log.read_text(encoding="utf-8").splitlines() if b.log.exists() else []


def ran(out: str, step: str) -> bool:
    return any(ln.startswith(f"{step:<9}{o}") for ln in out.splitlines()
               for o in ("done", "same", "skipped", "failed"))


@needs_git
def test_the_install_runs_in_order_and_names_the_sessions(brain, capsys):
    code, out = run(brain, capsys)
    assert code == 0, out
    assert logged(brain) == ["installer ", "installer -Apply", "brain --version",
                             f"brain release verify --planning {brain.root}"]
    assert "plan: install brain v1.2.0" in out
    assert "version  done    brain 1.2.0 = engine.pin v1.2.0" in out
    assert git(brain.clone, "rev-parse", "HEAD") == brain.behind and "clone    done" in out
    assert "restart these 1 session(s) to run v1.2.0 (nothing restarted)" in out and "local_abcd1234" in out
    assert "next     brain release status 1.2.0" in out


@needs_git
def test_an_agent_session_sees_the_plan_and_nothing_runs(brain, capsys, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    code = cli.main(["release", "apply", "--planning", str(brain.root), "--yes"])
    out = capsys.readouterr().out
    assert code == 1 and "plan: install brain v1.2.0" in out
    assert "not from a Claude Code session's shell (CLAUDECODE is set)" in out
    assert logged(brain) == ["installer "]   # the plan only: no -Apply
    assert git(brain.clone, "rev-parse", "HEAD") != brain.behind


@needs_git
def test_a_plan_that_fails_stops_before_the_y(brain, capsys, monkeypatch):
    monkeypatch.setenv("FAKE_PLAN_EXIT", "2")
    asked = []
    code = releaseapply.main(args(brain, yes=False), brain=brain.brain, refused="", ask=asked.append)
    out = capsys.readouterr().out
    assert code == 1 and "stopped  at plan: install.py's plan failed (exit 2); nothing installed" in out
    assert not asked and logged(brain) == ["installer "]


@needs_git
@pytest.mark.parametrize("env, step, said", [
    ({"FAKE_APPLY_EXIT": "1"}, "install", "install.py -Apply failed (exit 1)"),
    ({"FAKE_GETS": "v1.1.9"}, "version", "brain 1.1.9 runs, not the pin v1.2.0: the install did not take"),
    ({"FAKE_VERIFY_EXIT": "1"}, "verify", "brain release verify failed (exit 1)"),
])
def test_a_failed_step_stops_the_rest_and_says_which(brain, capsys, monkeypatch, env, step, said):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    code, out = run(brain, capsys)
    assert code == 1 and f"{step:<9}failed  {said}" in out and f"stopped  at {step}" in out
    after = releaseapply.STEPS[releaseapply.STEPS.index(step) + 1:]
    assert not any(ran(out, s) for s in after)
    if step == "install":
        assert git(brain.clone, "rev-parse", "HEAD") != brain.behind   # the clone is not touched either


@needs_git
def test_a_clone_off_main_is_said_and_left_not_a_failure(brain, capsys):
    git(brain.clone, "switch", "--quiet", "-c", "feat/mine")
    code, out = run(brain, capsys)
    assert code == 0 and "clone    skipped" in out and "on feat/mine, not main: left as it is" in out
    assert git(brain.clone, "branch", "--show-current") == "feat/mine"


@needs_git
def test_offline_and_no_tests(brain, capsys):
    code, out = run(brain, capsys, offline=True, tests=False)
    assert code == 0 and "clone    skipped --offline" in out
    assert logged(brain)[-1] == f"brain release verify --planning {brain.root} --no-tests"
    assert git(brain.clone, "rev-parse", "HEAD") != brain.behind


@needs_git
def test_no_open_session_is_said(brain, capsys):
    code, out = run(brain, capsys, sessions=lambda: [])
    assert code == 0 and "sessions done    no open session found: new ones run v1.2.0" in out


@needs_git
def test_no_y_installs_nothing(brain, capsys, monkeypatch):
    code = releaseapply.main(args(brain, yes=False), brain=brain.brain, refused="", ask=lambda q: "n")
    assert code == 0 and "nothing installed" in capsys.readouterr().out and logged(brain) == ["installer "]
    monkeypatch.setattr(sys, "stdin", open(__file__, encoding="utf-8"))   # no terminal, no --yes: a failure
    code = releaseapply.main(args(brain, yes=False), brain=brain.brain, refused="")
    sys.stdin.close()
    assert code == 1 and "no terminal to answer y; --yes runs it (nothing installed)" in capsys.readouterr().out


@needs_git
def test_a_checkout_whose_pin_is_not_the_default_branch_s_is_refused(brain, capsys, tmp_path):
    origin = tmp_path / "brain.git"
    git(tmp_path, "init", "--quiet", "--bare", str(origin))
    git(brain.root, "init", "--quiet")
    git(brain.root, "remote", "add", "origin", str(origin))
    git(brain.root, "add", "config.json", "install.py")
    git(brain.root, "commit", "--quiet", "-m", "pin v1.1.0 on main")
    git(brain.root, "push", "--quiet", "-u", "origin", "main")
    git(brain.root, "remote", "set-head", "origin", "main")
    cfg = json.loads((brain.root / "config.json").read_text(encoding="utf-8"))
    cfg["engine"]["pin"] = "v1.1.0"
    (brain.root / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    git(brain.root, "commit", "--quiet", "-am", "pin v1.1.0")
    git(brain.root, "push", "--quiet", "origin", "main")
    cfg["engine"]["pin"] = "v1.2.0"   # a pin branch's checkout: v1.2.0 here, v1.1.0 on main
    (brain.root / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    code, out = run(brain, capsys)
    assert code == 1 and "this checkout pins v1.2.0, the default branch v1.1.0" in out and logged(brain) == []
    cfg["engine"]["pin"] = "v1.1.0"
    (brain.root / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    code, out = run(brain, capsys, yes=False)
    assert "pin      v1.1.0, as on the default branch" in out


@pytest.fixture
def behind(brain, tmp_path):
    """The planning brain's checkout one pin PR behind its remote: v1.1.0 here, v1.2.0 and an installer whose
    plan says so on the remote's main. ``head``: the checkout's commit; ``main``: the remote's."""
    return _behind(brain, tmp_path)


def _behind(brain, tmp_path, folder: str = ""):
    """:func:`behind`'s checkout and remote; ``folder``: the brain kept in that folder of its repository."""
    origin, other = tmp_path / "brain.git", tmp_path / "brain-other"
    if folder:
        (tmp_path / "mono").mkdir()
        brain.root = brain.root.rename(tmp_path / "mono" / folder)
    git(tmp_path, "init", "--quiet", "--bare", str(origin))
    git(tmp_path / "mono" if folder else brain.root, "init", "--quiet")
    git(brain.root, "remote", "add", "origin", str(origin))
    _pin(brain.root, "v1.1.0")
    (brain.root / "notes.md").write_text("notes\n", encoding="utf-8")
    git(brain.root, "add", "config.json", "install.py", "notes.md")
    git(brain.root, "commit", "--quiet", "-m", "pin v1.1.0")
    git(brain.root, "push", "--quiet", "-u", "origin", "main")
    git(tmp_path, "clone", "--quiet", str(origin), str(other))
    _pin(other / folder, "v1.2.0")
    (other / folder / "install.py").write_text(INSTALLER.replace("plan: install", "the pulled plan:"), encoding="utf-8")
    git(other, "commit", "--quiet", "-am", "pin v1.2.0")
    git(other, "push", "--quiet", "origin", "main")
    brain.head, brain.main = git(brain.root, "rev-parse", "HEAD"), git(other, "rev-parse", "HEAD")
    return brain


def _pin(root: Path, pin: str) -> None:
    cfg = json.loads((root / "config.json").read_text(encoding="utf-8"))
    cfg["engine"]["pin"] = pin
    (root / "config.json").write_text(json.dumps(cfg), encoding="utf-8")


@needs_git
def test_a_planning_checkout_behind_is_fast_forwarded_then_installed(behind, capsys):
    """wi-brain-release-apply-pulls: no git pull by hand; the pin and the installer are the pulled checkout's."""
    code, out = run(behind, capsys)
    assert code == 0, out
    assert git(behind.root, "rev-parse", "HEAD") == behind.main
    assert f"pull     main fast-forwarded {behind.head[:12]} -> {behind.main[:12]}" in out
    assert "apply    engine.pin v1.2.0 of" in out and "pin      v1.2.0, as on the default branch" in out
    assert "the pulled plan: brain v1.2.0" in out and "version  done    brain 1.2.0 = engine.pin v1.2.0" in out
    code, out = run(behind, capsys)   # once more: nothing to pull
    assert code == 0 and f"pull     main up to date at {behind.main[:12]}" in out


@needs_git
@pytest.mark.parametrize("state, said", [
    ("changed", "1 tracked file(s) changed: left as it is"),
    ("branch", "on feat/mine, not main: left as it is (never switched)"),
    ("diverged", "git merge --ff-only did not move it"),
])
def test_a_planning_checkout_that_cannot_move_is_left_and_the_apply_refused(behind, capsys, state, said):
    if state == "changed":
        (behind.root / "install.py").write_text(INSTALLER + "# mine\n", encoding="utf-8")
    elif state == "branch":
        git(behind.root, "switch", "--quiet", "-c", "feat/mine")
    else:
        git(behind.root, "commit", "--quiet", "--allow-empty", "-m", "mine")
    head = git(behind.root, "rev-parse", "HEAD")
    status = git(behind.root, "status", "--porcelain")
    code, out = run(behind, capsys)
    assert code == 1 and logged(behind) == [], out
    assert f"pull     {said}" in out and "this checkout pins v1.1.0, the default branch v1.2.0" in out
    assert git(behind.root, "rev-parse", "HEAD") == head and git(behind.root, "status", "--porcelain") == status


@needs_git
def test_neither_an_agent_session_nor_offline_pulls_the_planning_checkout(behind, capsys):
    code, out = run(behind, capsys, refused="an owner gesture")
    assert code == 1 and "pull     left to the owner's terminal" in out
    assert "this checkout pins v1.1.0, the default branch v1.2.0" in out
    code, out = run(behind, capsys, offline=True)   # nothing fetched since: both read v1.2.0 from the last fetch
    assert code == 1 and "pull     --offline: the planning checkout left as it is" in out
    assert git(behind.root, "rev-parse", "HEAD") == behind.head and logged(behind) == []


@needs_git
@pytest.mark.parametrize("folder", ["", "brain"])
@pytest.mark.parametrize("case", CLASHES)
def test_a_file_git_ignores_in_the_planning_checkout_is_never_written_over(brain, tmp_path, capsys, case, folder):
    b = _behind(brain, tmp_path, folder)
    top = tmp_path / "mono" if folder else b.root
    mine, named = clash(top, tmp_path / "brain-other", case)
    _, out = run(b, capsys)
    assert f"pull     the fast-forward would write over 1 local path(s) here ({named})" in out, out
    assert mine.read_text(encoding="utf-8") == "mine\n" and git(top, "rev-parse", "HEAD") == b.head


@needs_git
@pytest.mark.parametrize("folder", ["", "brain"])
@pytest.mark.parametrize("how", ["held", "exit", "timeout"])
def test_a_pull_stopped_half_way_installs_nothing_then_nor_at_the_next_run(brain, tmp_path, capsys, how, folder):
    """config.json holds the new pin and install.py the old text: the pins would agree on a mixed checkout."""
    b = _behind(brain, tmp_path, folder)
    written = f"{folder}/config.json" if folder else "config.json"
    if how == "held" and os.name != "nt":
        pytest.skip("another system replaces a file that is open")
    stopped = engineclone.bounded if how == "held" else half_way(written, how=how)
    with open(b.root / "install.py", encoding="utf-8") if how == "held" else contextlib.nullcontext():
        code = releaseapply.main(args(b), brain=b.brain, refused="", sessions=list, capture=stopped)
    first = capsys.readouterr().out
    assert code == 1 and logged(b) == [], first
    assert f"1 path(s) differ from it ({written})" in first and "left as it is" not in first
    assert "stopped  at plan: the planning checkout is not as it was" in first and "nothing installed" in first
    code, out = run(b, capsys)   # the file released
    assert code == 1 and logged(b) == [] and not ran(out, "install"), out
    assert "config.json pins v1.2.0 here, an uncommitted change: HEAD pins v1.1.0" in out
    put_aside(out)   # the refusal gives the way out again
    code, out = run(b, capsys)
    assert code == 0 and "the pulled plan: brain v1.2.0" in out and git(b.root, "rev-parse", "HEAD") == b.main, out


@needs_git
@pytest.mark.parametrize("how", ["held", "exit"])
def test_the_way_out_of_a_stopped_pull_keeps_the_owner_s_edits_then_installs(behind, capsys, how):
    """One edit saved while it fetches, one after the failure: both are in the stash, and the next run pulls and
    installs."""
    b = behind
    if how == "held" and os.name != "nt":
        pytest.skip("another system replaces a file that is open")

    def runner(argv, **kw):
        done = (engineclone.bounded if how == "held" else half_way("config.json"))(argv, **kw)
        if argv[0] == "git" and argv[3] == "fetch":
            (b.root / "notes.md").write_text("saved while it fetched\n", encoding="utf-8")
        return done
    with open(b.root / "install.py", encoding="utf-8") if how == "held" else contextlib.nullcontext():
        code = releaseapply.main(args(b), brain=b.brain, refused="", sessions=list, capture=runner)
    out = capsys.readouterr().out
    assert code == 1 and logged(b) == [] and "2 path(s) differ from it (config.json, notes.md)" in out, out
    (b.root / "mine.txt").write_text("created after the failure\n", encoding="utf-8")
    put_aside(out)
    code, out = run(b, capsys)
    assert code == 0 and git(b.root, "rev-parse", "HEAD") == b.main and "the pulled plan: brain v1.2.0" in out, out
    assert git(b.root, "show", "stash@{0}:notes.md") == "saved while it fetched"
    assert git(b.root, "show", "stash@{0}^3:mine.txt") == "created after the failure"


@needs_git
@pytest.mark.skipif(os.name != "nt", reason="another system replaces a file that is open")
@pytest.mark.parametrize("folder", ["", "brain"])
def test_a_held_config_json_installs_nothing_at_the_next_run(brain, tmp_path, capsys, folder):
    """The other way round, the old pin beside the new installer: the default branch's pin is read in the brain's
    folder, a subfolder of its repository included."""
    b = _behind(brain, tmp_path, folder)
    with open(b.root / "config.json", encoding="utf-8"):
        assert run(b, capsys)[0] == 1
    code, out = run(b, capsys)
    assert code == 1 and logged(b) == [] and "this checkout pins v1.1.0, the default branch v1.2.0" in out, out


@needs_git
def test_a_pull_that_fails_once_head_has_moved_installs_the_pulled_pin(behind, capsys):
    def fails(argv, kw):
        engineclone.bounded(argv, **kw)
        raise subprocess.TimeoutExpired(argv, 60)
    code = releaseapply.main(args(behind), brain=behind.brain, refused="", sessions=list, capture=merge_that(fails))
    out = capsys.readouterr().out
    assert code == 0 and "main fast-forwarded" in out and "the pulled plan: brain v1.2.0" in out, out


@needs_git
@pytest.mark.parametrize("offline", [False, True])
def test_a_pin_changed_here_and_not_committed_is_refused(behind, capsys, offline):
    git(behind.root, "fetch", "--quiet")
    _pin(behind.root, "v1.2.0")   # the default branch's pin, by hand
    code, out = run(behind, capsys, offline=offline)
    assert code == 1 and logged(behind) == [], out
    assert "config.json pins v1.2.0 here, an uncommitted change: HEAD pins v1.1.0" in out


@needs_git
@pytest.mark.parametrize("marker", gestures.AGENT_ENV)
def test_any_agent_marker_leaves_the_planning_checkout(behind, capsys, monkeypatch, marker):
    """The pull reads every marker of an agent's session, where the install's own refusal reads CLAUDECODE alone."""
    monkeypatch.setenv(marker, "1")
    code, out = run(behind, capsys, refused=None)
    assert code == 1 and "pull     left to the owner's terminal" in out, out
    assert git(behind.root, "rev-parse", "HEAD") == behind.head and logged(behind) == []
    git(behind.root, "pull", "--quiet", "--ff-only")   # the pins agree: no new refusal of the install
    code, out = run(behind, capsys, refused=None)
    assert code == (1 if marker == "CLAUDECODE" else 0) and "pull     left to the owner's terminal" in out, out


@needs_git
def test_without_a_terminal_nor_yes_the_planning_checkout_is_left(behind, capsys, monkeypatch):
    """Nobody can answer the y, so nothing moves; --yes pulls without a terminal."""
    with open(__file__, encoding="utf-8") as no_terminal:
        monkeypatch.setattr(sys, "stdin", no_terminal)
        code = releaseapply.main(args(behind, yes=False), brain=behind.brain, refused="", sessions=list)
        out = capsys.readouterr().out
        assert code == 1 and "pull     no terminal to answer y: the planning checkout left as it is" in out
        assert git(behind.root, "rev-parse", "HEAD") == behind.head and logged(behind) == []
        code, out = run(behind, capsys)
    assert code == 0 and git(behind.root, "rev-parse", "HEAD") == behind.main, out


@needs_git
def test_a_changed_checkout_at_the_default_branch_s_pin_still_installs(behind, capsys):
    """The pull is refused, the install is not: the pins agree, as before."""
    git(behind.root, "pull", "--quiet", "--ff-only")
    (behind.root / "install.py").write_text(INSTALLER + "# mine\n", encoding="utf-8")
    code, out = run(behind, capsys)
    assert code == 0 and "pull     1 tracked file(s) changed: left as it is" in out, out


@needs_git
def test_a_pulled_config_that_names_no_installer_is_said(behind, capsys, tmp_path):
    other = tmp_path / "brain-other"
    cfg = json.loads((other / "config.json").read_text(encoding="utf-8"))
    del cfg["engine"]["installer"]
    (other / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    git(other, "commit", "--quiet", "-am", "no installer")
    git(other, "push", "--quiet", "origin", "main")
    code = releaseapply.main(args(behind), brain=behind.brain, refused="", sessions=list)
    err = capsys.readouterr().err
    assert code == 2 and "no engine.installer" in err and logged(behind) == []
    moved = git(behind.root, "rev-parse", "HEAD")
    assert moved != behind.head   # and the error says so
    assert f"the planning checkout was pulled first: main fast-forwarded {behind.head[:12]} -> {moved[:12]}" in err


@needs_git
def test_a_plan_that_hangs_is_stopped_before_the_y(brain, capsys, monkeypatch):
    monkeypatch.setenv("FAKE_PLAN_SLEEP", "30")
    monkeypatch.setattr(releaseapply, "PLAN_TIMEOUT_S", 2)
    code = releaseapply.main(args(brain), brain=brain.brain, refused="")   # the bounded runner, by default
    out = capsys.readouterr().out
    assert code == 1 and "install.py's plan did not end in 2s (stopped)" in out


@needs_git
def test_an_installer_that_cannot_run_and_a_version_that_says_garbage(brain, capsys, monkeypatch):
    def runner(argv, *a, **kw):
        if "-Apply" in argv:
            raise OSError("no PowerShell")
        return subprocess.run(argv, *a, **kw)
    code = releaseapply.main(args(brain), brain=brain.brain, refused="", runner=runner, capture=subprocess.run,
                             sessions=lambda: [])
    out = capsys.readouterr().out
    assert code == 1 and "install  failed  install.py -Apply could not run (OSError)" in out
    monkeypatch.setenv("FAKE_VERSION_GARBAGE", "1")
    code, out = run(brain, capsys)
    assert code == 1 and "version  failed  brain --version said 'Traceback" in out and not ran(out, "verify")


@needs_git
def test_a_clone_whose_remote_is_gone_is_said_and_the_install_goes_on(brain, capsys):
    git(brain.clone, "remote", "set-url", "origin", str(brain.clone.parent / "gone.git"))
    code, out = run(brain, capsys)
    assert code == 0 and "clone    skipped" in out and "git fetch origin main failed" in out and ran(out, "verify")


def test_the_engine_is_brain_home_s_venv_else_the_path_s(tmp_path, monkeypatch):
    from brain import slots
    venv = tmp_path / "venv"
    monkeypatch.setattr(slots, "active_path", lambda: venv)
    monkeypatch.setattr(shutil, "which", lambda name: str(tmp_path / "brain.exe"))
    assert releaseapply.new_brain() == [str(tmp_path / "brain.exe")]
    py = slots.python_of(venv)
    py.parent.mkdir(parents=True)
    py.write_text("", encoding="utf-8")
    assert releaseapply.new_brain() == [str(py), "-I", "-m", "brain"]
    monkeypatch.setattr(slots, "active_path", lambda: tmp_path / "none")
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert releaseapply.new_brain() == [sys.executable, "-m", "brain"]


def test_an_unreadable_session_index_is_said_not_taken_for_none(monkeypatch, capsys):
    from brain import sessions

    def broken(**kw):
        raise ValueError("unreadable")
    monkeypatch.setattr(sessions, "load", broken)
    assert releaseapply.open_sessions() is None
    p = releaseapply.ApplyPlan(root=Path("."), pin="v1.2.0", installer=Path("install.py"))
    outcome, said = releaseapply._sessions(p, {"sessions": releaseapply.open_sessions})
    assert outcome == "done" and "could not be listed here: restart every Claude Code session" in said


@pytest.mark.parametrize("engine, said", [
    ({"repo": "ada/engine", "pin": "v1.2.0"}, "no engine.installer: brain update is this brain's install"),
    ({"repo": "ada/engine", "pin": "main", "installer": "install.py"}, "engine.pin is 'main', not a release tag"),
    ({"repo": "ada/engine", "pin": "v1.2.0", "installer": "missing.ps1"}, "missing.ps1: the installer"),
])
def test_nothing_to_apply_is_refused(tmp_path, capsys, engine, said):
    (tmp_path / "config.json").write_text(json.dumps({"v": 1, "engine": engine}), encoding="utf-8")
    code = releaseapply.main(SimpleNamespace(planning=str(tmp_path), root=None, yes=True, tests=True, offline=False),
                             refused="")
    assert code == 2 and said in capsys.readouterr().err


def test_the_commands_it_runs_pass_the_real_parser(tmp_path):
    parser = cli.build_parser()
    ns = parser.parse_args(["release", "verify", "--planning", str(tmp_path), "--no-tests"])
    assert ns.release_cmd == "verify" and ns.tests is False
    ns = parser.parse_args(["release", "apply", "--planning", str(tmp_path), "--yes", "--no-tests", "--offline"])
    assert ns.release_cmd == "apply" and ns.yes and not ns.tests and ns.offline


def test_the_help_names_the_pull(capsys):
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["release", "apply", "--help"])
    said = " ".join(capsys.readouterr().out.split())
    assert "the brain's checkout fast-forwarded" in said
    assert "leave the brain's checkout and the engine clone as they are" in said


def test_installer_argv():
    assert releaseapply.installer_argv(Path("i.py"), ["-Apply"]) == [sys.executable, "i.py", "-Apply"]
    assert releaseapply.installer_argv(Path("install.ps1"), ["-Apply"])[-2:] == ["install.ps1", "-Apply"]


@needs_git
def test_the_apply_tells_the_installer_to_leave_the_verify_to_it(brain, monkeypatch):
    """wi-brain-release-verify-freshness: the installer ends with brain release verify, the apply's own step; the
    variable reaches the -Apply run alone, never the plan nor the verify after it."""
    monkeypatch.delenv(releaseapply.APPLY_ENV, raising=False)
    seen = []

    def runner(argv, **kw):
        seen.append((argv[-1], (kw.get("env") or {}).get(releaseapply.APPLY_ENV)))
        return subprocess.run(argv, **{**kw, "capture_output": True})
    assert releaseapply.main(args(brain), runner=runner, brain=brain.brain, refused="", sessions=list) == 0
    assert [s for s in seen if s[1]] == [("-Apply", "1")] and str(brain.root) in [s[0] for s in seen]
