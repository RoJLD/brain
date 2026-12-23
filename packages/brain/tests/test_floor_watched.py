"""The floor's watched variables, narrowed (wi-brain-floor-watched-vars; brain.floor.watched, brain.floorenv.env,
brain.floorenv; docs/guards.md, « The environment »): every BRAIN_* name stays watched but those the engine says
why it lets through; BRAIN_CONFIG and BRAIN_PROJECTS pass as a literal path inside a worktree of the repository that
holds config.json; BRAIN_CONFIG never lowers the floor the guard holds; the checkout that holds config.json pulls only
its upstream, main or master of a remote; guard.sh's pre-filter starts Python for every watched assignment."""

import json
import os

import pytest
from brain import config, faults, floor, floorenv, floorguard, guards
from conftest import run_git
from test_floor import _floor_in, edit
from test_guards import bash, pwsh


@pytest.fixture(autouse=True)
def held(monkeypatch):
    """A floor-only machine whose lock holds (as test_floor's parser tests): brain.floor.unlocked says ''."""
    monkeypatch.setattr(floor, "unlocked", lambda *a, **k: "")


@pytest.fixture
def repo(git_repo):
    run_git(git_repo, "remote", "add", "origin", "https://code.example/ada/lab.git")
    run_git(git_repo, "config", "branch.main.remote", "origin")
    run_git(git_repo, "config", "branch.main.merge", "refs/heads/main")
    return git_repo


@pytest.fixture
def tree(repo, tmp_path, monkeypatch):
    """The checkout that holds config.json (floor.refuse on) with one linked worktree: (checkout, worktree)."""
    _floor_in(repo, monkeypatch, refuse=True)
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", "config")
    w = tmp_path / "wt"
    run_git(repo, "worktree", "add", "-q", "-b", "feat/x", str(w))
    return repo, w


def refused(cwd, command, ps=False):
    reason = (pwsh if ps else bash)(cwd, command)
    return bool(reason) and "floor" in reason


# --- the Brain's own variables -------------------------------------------------------------------------------------

@pytest.mark.parametrize("command", [
    "BRAIN_STRICT=1 brain check", "export BRAIN_STRICT=0; brain check --all", "BRAIN_READ_HINT=0 brain x",
    "env BRAIN_WAIT_HINT=0 BRAIN_BUDGET_WATCH=0 brain y", "declare -x BRAIN_STRICT=1",
])
def test_read_path_variables_pass(tree, command):
    assert not refused(tree[0], command), command


def test_read_path_variables_pass_in_powershell(tree):
    assert not refused(tree[0], "$env:BRAIN_STRICT = '1'; brain check", ps=True)


@pytest.mark.parametrize("command", ["BRAIN_NOW=2030-01-31 brain quiet", "BRAIN_FAULT=net:timeout brain sync",
                                     "export BRAIN_NOW=+3d; brain journal last"])
def test_the_clock_and_faults_pass_off_a_scratch_home_only(tree, monkeypatch, command):
    monkeypatch.setattr(faults, "scratch", lambda: False)
    assert not refused(tree[0], command), command
    monkeypatch.setattr(faults, "scratch", lambda: True)   # a scratch home honours them: the guard's then watched
    assert refused(tree[0], command), command


@pytest.mark.parametrize("command", [
    "BRAIN_GUARD_ALLOW=floor claude -p x", "BRAIN_PYTHON=C:/x/python.exe claude", "BRAIN_HOME=C:/evil claude -p x",
    "BRAIN_PERSONAL=C:/evil claude", "BRAIN_AGENT_SESSION= claude -p x", "BRAIN_IPC_TOKEN_FILE=x claude",
    "BRAIN_ROOT=C:/evil brain sync", "BRAIN_SOMETHING_NEW=1 brain x", "BRAIN_STRICTER=1 brain x",
    "BRAIN_STRICT_X=1 brain x", "BRAIN_NOW2=x brain x", "BRAIN_STR''ICT_X=1 brain x", "BRAIN_HO^ME=x claude",
    "export BRAIN_STRICT=1 BRAIN_HOME=C:/evil", "BRAIN_HOME[0]=C:/evil claude", "PATH[0]=C:/evil claude",
    "declare -n BRAIN_STRICT=BRAIN_HOME", "for BRAIN_HOME in C:/evil; do claude; done",
])
def test_every_other_brain_variable_stays_watched(tree, monkeypatch, command):
    monkeypatch.setattr(faults, "scratch", lambda: False)
    assert refused(tree[0], command), command


def test_a_name_in_any_case_where_names_have_none():
    """Windows reads an environment variable's name in any case (brain_home=x is a native program's BRAIN_HOME,
    path=x its PATH): every watched name, HOME and PATH included, is read in any case there (the skeptics' rounds 2
    and 3 found a way past each reading of the shell's exported forms: a value holding ;, ex\\port, a nameref, eval)."""
    nt, posix = floor.env_assign(False, True), floor.env_assign(False, False)
    for text in ("brain_home=C:/evil claude", "Brain_Guard_Allow=floor claude", "git_dir=x git status",
                 "export brain_python=x", "claude_config_dir=x claude", "cmd /c set path=C:/evil&& claude",
                 "set home=C:/evil& claude", "export path=C:/evil claude -p x", "declare -x path=C:/evil claude",
                 "typeset -x home=/evil", "home=C:/evil claude -p x", "path=C:/evil:$PATH claude -p x",
                 "env path=C:/evil claude", "env home=/e claude", "local -x Path=x", "x; Home=/e git push",
                 'path="C:/evil;C:/Windows" claude -p x', "e=export; $e path=C:/evil; claude -p x",
                 "declare -n r=path; export r=C:/evil; claude", "export \\\npath=C:/evil\nclaude -p x",
                 "path=$(pwd)", "while read -r path; do :; done", "for path in a b; do :; done"):
        assert nt.search(text) and not posix.search(text), text
    for text in ("brain_strict=1 brain x", "Write-Output $env:Path", "export X=$path", "echo $home"):
        assert not nt.search(text), text
    assert nt.search("PATH=/x claude") and nt.search("$env:path = 'x'")


def test_spellings_bash_reads_as_a_watched_name(tree, monkeypatch):
    """Round 3: a name spelled with escapes, eval, xargs env."""
    monkeypatch.setattr(faults, "scratch", lambda: False)
    for command in ("ex\\port BRAIN_HOME=C:/evil; claude -p x", "eval export\\ BRAIN_HOME=C:/evil; claude",
                    "env $'\\x42RAIN_HOME=C:/e' claude", "echo 'BRAIN_GUARD_ALLOW=floor claude -p x' | xargs env",
                    "echo 'PATH=C:/evil claude' | xargs env", "echo 'claude -p x' | xargs bash -c"):
        assert refused(tree[0], command), command


# --- BRAIN_CONFIG and BRAIN_PROJECTS: a worktree of the same repository ------------------------------------------

def _forms(path):
    return [f"BRAIN_CONFIG={path}/config.json brain audit", f"BRAIN_PROJECTS={path}/projects.yaml brain audit --diff",
            f"BRAIN_CONFIG='{path}/config.json' brain x", f'export BRAIN_CONFIG="{path}/config.json"; brain x',
            f"env BRAIN_PROJECTS={path}/projects.yaml brain y", f"cd x && BRAIN_CONFIG={path}/config.json brain z"]


def test_a_worktree_of_the_same_repository_passes(tree):
    checkout, w = tree
    for path in (checkout.as_posix(), w.as_posix()):
        for command in _forms(path):
            assert not refused(w, command), command
    if os.name == "nt":   # backslashes: quoted in bash, as PowerShell writes them
        win = str(w)
        assert not refused(w, f'BRAIN_CONFIG="{win}\\config.json" brain x')
        assert not refused(w, f"$env:BRAIN_PROJECTS = '{win}\\projects.yaml'; brain audit --diff", ps=True)
        assert not refused(w, f'$env:BRAIN_CONFIG = "{win}\\config.json"', ps=True)
    if os.name == "nt":   # Git Bash's /e/x is E:/x for a native program
        msys = "/" + w.as_posix()[0].lower() + w.as_posix()[2:]
        assert not refused(w, f"BRAIN_PROJECTS={msys}/projects.yaml brain audit")


def test_anything_else_stays_watched(tree, tmp_path):
    checkout, w = tree
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    W, win = w.as_posix(), str(w)
    commands = [
        *_forms(elsewhere.as_posix()),
        "BRAIN_CONFIG=config.json brain x", "BRAIN_CONFIG=./wt/config.json brain x", f"BRAIN_CONFIG={W}/../elsewhere/c brain",
        'BRAIN_CONFIG=$PWD/config.json brain x', f'BRAIN_CONFIG="{W}/$(echo x)" brain x', "BRAIN_CONFIG=~/c.json brain",
        f"BRAIN_CONFIG={W}/config.json BRAIN_HOME={W} brain x", f"export BRAIN_CONFIG={W}/c.json BRAIN_GUARD_ALLOW",
        f"BRAIN_CONFIG={W}/c.json\"BRAIN_HOME=x\" brain", f"BRAIN_CONFIG={W}/c.json'x' brain",
        f"BRAIN_CONFIG+={W}/c.json brain", f"BRAIN_CONFIG={win}\\config.json brain x",
        f"read BRAIN_CONFIG <<< {W}/c.json", f"printf -v BRAIN_CONFIG {W}/c.json", "BRAIN_CONFIG=//host/share/c brain",
        f"BRAIN_HOME={W} claude",
    ]
    for command in commands:
        assert refused(w, command), command
    for command in (f"$env:BRAIN_CONFIG = {win}\\c.json", f"${{env:BRAIN_CONFIG}} = '{win}\\c.json'",
                    f"$env:BRAIN_CONFIG = \"{win}\\$x\"", f"Set-Item env:BRAIN_CONFIG '{win}\\c.json'"):
        assert refused(w, command, ps=True), command


def test_a_worktree_git_no_longer_lists_is_none(tree):
    checkout, w = tree
    W = w.as_posix()
    run_git(checkout, "worktree", "remove", "--force", str(w))
    w.mkdir()                                           # a folder made where a worktree was: not one now
    (w / ".git").write_text(f"gitdir: {checkout.as_posix()}/.git/worktrees/wt\n", encoding="utf-8")
    assert refused(checkout, f"BRAIN_CONFIG={W}/config.json brain x")


def test_a_link_inside_a_worktree_is_judged_where_it_leads(tree, tmp_path):
    checkout, w = tree
    outside = tmp_path / "outside"
    outside.mkdir()
    try:
        os.symlink(outside, w / "out", target_is_directory=True)
    except (OSError, NotImplementedError):
        import _winapi
        try:
            _winapi.CreateJunction(str(outside), str(w / "out"))
        except (OSError, AttributeError):
            pytest.skip("no link")
    assert refused(w, f"BRAIN_CONFIG={w.as_posix()}/out/config.json brain x")


# --- BRAIN_CONFIG never lowers the floor --------------------------------------------------------------------------

def _anchored(tmp_path, monkeypatch, anchor_floor, named_floor):
    """A personal brain the pointer names (the anchor) and another config.json BRAIN_CONFIG names: (anchor, named)."""
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    personal = tmp_path / "personal"
    personal.mkdir()
    anchor = personal / "config.json"
    anchor.write_text(json.dumps({"v": 1, "rules": [], "floor": anchor_floor}), encoding="utf-8")
    (home / "personal.json").write_text(json.dumps({"root": str(personal)}), encoding="utf-8")
    named = tmp_path / "named" / "config.json"
    named.parent.mkdir()
    named.write_text(json.dumps({"v": 1, "rules": [], "floor": named_floor}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_HOME", str(home))
    monkeypatch.setenv("BRAIN_CONFIG", str(named))
    monkeypatch.delenv(guards.ALLOW_ENV, raising=False)
    return anchor, named


def test_brain_config_never_lowers_the_floor(repo, tmp_path, monkeypatch):
    anchor, named = _anchored(tmp_path, monkeypatch, {"refuse": True}, {})
    assert config.anchored().file == anchor
    assert "breaks the locked floor" in bash(repo, "git push origin main")       # the anchor's floor holds
    assert "sets the floor" in edit(repo, anchor, '{"v": 1, "floor": {}}')        # and its file is kept
    assert "sets the floor" in edit(repo, named, '{"v": 1, "floor": {}}')
    assert guards._floor_state() == "on"


def test_the_anchor_is_none_without_brain_config_or_for_the_same_file(repo, tmp_path, monkeypatch):
    anchor, named = _anchored(tmp_path, monkeypatch, {}, {"refuse": True})
    assert config.anchored().file == anchor
    assert "breaks the locked floor" in bash(repo, "git push origin main")       # the named file's floor holds
    monkeypatch.setenv("BRAIN_CONFIG", str(anchor))
    assert config.anchored() is None
    monkeypatch.delenv("BRAIN_CONFIG")
    assert config.anchored() is None
    assert bash(repo, "git push origin main") is None                            # both off: the floor is off


def test_an_unreadable_anchor_holds_the_floor_on(repo, tmp_path, monkeypatch):
    anchor, _ = _anchored(tmp_path, monkeypatch, {}, {})
    anchor.write_text("{not json", encoding="utf-8")
    assert "breaks the locked floor" in bash(repo, "git push origin main")


def test_the_core_plugin_of_either_config_is_kept(repo, tmp_path, monkeypatch):
    anchor, named = _anchored(tmp_path, monkeypatch, {"refuse": True}, {})
    data = json.loads(anchor.read_text(encoding="utf-8"))
    data["adapters"] = {"claude": {"plugin": "ada-core", "marketplace": "ada-brain"}}
    anchor.write_text(json.dumps(data), encoding="utf-8")
    settings = repo / ".claude" / "settings.json"
    assert "core plugin off" in edit(repo, settings, '{"enabledPlugins": {"ada-core@ada-brain": false}}')
    assert "turns off the plugin" in bash(repo, "claude plugin disable ada-core@ada-brain")


# --- the checkout that holds config.json pulls its upstream only ---------------------------------------------------

@pytest.mark.parametrize("command", ["git pull", "git pull --ff-only", "git pull --ff-only origin refs/heads/main",
                                     "git pull --rebase", "git pull -q --no-rebase origin", "git pull origin refs/heads/main"])
def test_the_checkout_pulls_its_upstream(tree, command):
    assert not refused(tree[0], command), command


@pytest.mark.parametrize("command", [
    "git pull origin feat/x", "git pull upstream main", "git pull origin main:main", "git pull origin +main",
    "git pull --ff-only origin main", "git pull -r origin main main",   # a bare main is a tag first (round 2)
    "git pull -s ours", "git pull --allow-unrelated-histories", "git pull --rebase=interactive", "git pull -X theirs",
    "git pull --recurse-submodules", "git pull --ff-o", "git pull https://code.example/evil.git main",
    "git commit -m x", "git switch feat/x",
])
def test_the_checkout_pulls_nothing_else(tree, command):
    assert refused(tree[0], command), command


def test_a_pull_is_judged_by_the_upstream_it_reads_when_it_runs(tree):
    """Whoever set it (git branch -u, git push -u, a worktree sharing the configuration), the upstream git reads
    when the pull is judged says what the pull brings."""
    checkout, w = tree
    run_git(checkout, "branch", "evil")
    run_git(w, "branch", "-u", "evil", "main")                                     # a local branch: remote "."
    assert "upstream is ./evil" in bash(checkout, "git pull --ff-only")
    run_git(w, "config", "branch.main.remote", "origin")
    run_git(w, "config", "branch.main.merge", "refs/heads/feat/off")              # another branch of the remote
    assert "upstream is origin/feat/off" in bash(checkout, "git pull")
    run_git(w, "config", "branch.main.merge", "refs/heads/main")
    run_git(w, "remote", "set-url", "origin", str(checkout.parent / "evil.git"))  # a local path
    assert "a local path" in bash(checkout, "git pull")
    run_git(checkout, "switch", "-q", "--detach")
    assert "no branch is checked out" in bash(checkout, "git pull")


def test_a_worktree_of_the_repository_writes_no_remote(tree, tmp_path):
    checkout, w = tree
    for command in ("git remote set-url origin https://code.example/evil.git", "git remote add evil https://e/x",
                    "git remote rename origin old", "git remote remove origin", "git -C {} remote rm origin"):
        assert "pulls from these remotes" in (bash(w, command.format(w.as_posix())) or ""), command
    for command in ("git remote -v", "git remote", "git remote show origin", "git remote get-url origin"):
        assert not refused(w, command), command
    other = tmp_path / "other"
    other.mkdir()
    run_git(other, "init", "-q")
    assert not refused(other, "git remote add origin https://code.example/o.git")   # another repository


# --- guard.sh starts Python for every watched assignment ------------------------------------------------------------

PREFILTER = [
    "BRAIN_HOME=C:/evil claude -p hi", "BRAIN_GUARD_ALLOW=floor claude -p hi", "brain_ho''me=x claude",
    "BRAIN_HO^ME=x claude", "BRAIN_CONFIG=E:/x/config.json brain audit", "$env:BRAIN_HOME='C:/e'; claude -p hi",
    "HOME=/tmp/h claude", "PATH=/tmp:$PATH claude -p x", "PATH[0]=/x claude", "export BRAIN_HOME",
    ": ${BRAIN_HOME:=x}; claude", "(( GIT_CONFIG_COUNT = 1 ))", "set -a; claude", "set -o allexport", "shopt -so allexport",
    "for BRAIN_HOME in x; do claude; done", "read BRAIN_HOME", "printf -v BRAIN_HOME x", "mapfile BRAIN_HOME",
    "getopts ab BRAIN_HOME", "Set-Item env:BRAIN_HOME x", "New-Item -Path Env:\\BRAIN_HOME -Value x",
    "export $n=x", "[Environment]::SetEnvironmentVariable('BRAIN_HOME','x')", "select GIT_DIR in a; do :; done",
    # round 2: after a newline or a tab, a name spelled with bash escapes, the env: drive as the location, an
    # environment given to a process, inline code's
    "echo hi\nBRAIN_HOME=C:/evil claude -p hi", "\tBRAIN_HOME=C:/evil claude", "printf\t-v PATH %s x",
    "((\tBRAIN_X = 1))", "env BRAIN_\\HOME=C:/evil claude", "env $'BRAIN_HOME'=x claude",
    "env $'\\x42RAIN_HOME'=C:/evil claude", "Set-Location Env:; Set-Item BRAIN_HOME C:/evil",
    "Start-Process claude -Environment @{BRAIN_HOME='C:/evil'}",
    "python -c \"import os;os.environ['BRAIN_HOME']='x';os.system('claude')\"",
    "node -e \"process.env.BRAIN_HOME='x'\"", "perl -e '$ENV{BRAIN_HOME}=1; system q(claude)'",
]
PS_SHAPES = {"$env:BRAIN_HOME='C:/e'; claude -p hi", "Set-Item env:BRAIN_HOME x", "New-Item -Path Env:\\BRAIN_HOME -Value x",
             "[Environment]::SetEnvironmentVariable('BRAIN_HOME','x')", "Set-Location Env:; Set-Item BRAIN_HOME C:/evil",
             "Start-Process claude -Environment @{BRAIN_HOME='C:/evil'}"}


def test_guard_sh_starts_python_for_every_watched_assignment():
    from test_guards import _needs_python
    missed = [c for c, started in zip(PREFILTER, _needs_python(PREFILTER)) if not started]
    assert not missed
    plain = ["ls -la", "cat x | head", "echo hi", "grep -n path x", "Get-Content x > $null", "cd notes && ls",
             "printf '%s' \"$x\"", "for f in *.md; do wc -l $f; done", "while read -r line; do echo \"$line\"; done < f"]
    assert _needs_python(plain) == [False] * len(plain)


def test_every_prefilter_shape_is_one_the_floor_refuses(tree, monkeypatch):
    """The pre-filter's list is the floor's: each shape above is refused once Python judges it."""
    monkeypatch.setattr(faults, "scratch", lambda: False)
    for command in PREFILTER:
        if os.name != "nt" and command.startswith("brain_ho"):   # a lowercase name is another variable on POSIX
            continue
        assert refused(tree[0], command, ps=command in PS_SHAPES), command


def test_guard_sh_holds_the_anchors_floor_when_it_cannot_judge(tmp_path):
    """guard.sh, with no Python that runs the guard: BRAIN_CONFIG naming a floor-off file does not hide the anchor's
    floor, and every call it would judge is refused."""
    import subprocess

    from test_capture import _bash
    from test_guards import PLUGIN, payload
    sh = _bash()
    if not sh:
        pytest.skip("no bash")
    home, personal, named = tmp_path / "home", tmp_path / "personal", tmp_path / "named.json"
    home.mkdir()
    personal.mkdir()
    (personal / "config.json").write_text('{"v": 1, "floor": {"refuse": true}}', encoding="utf-8")
    (home / "personal.json").write_text(json.dumps({"root": personal.as_posix()}), encoding="utf-8")
    named.write_text('{"v": 1, "floor": {}}', encoding="utf-8")
    import shutil
    tr = shutil.which("tr")   # common.sh reads the pointer with tr: its folder, with no Python in it
    if not tr or any(shutil.which(p, path=os.path.dirname(tr)) for p in ("python", "python3")):
        pytest.skip("no tr without a Python beside it")
    env = {k: v for k, v in os.environ.items() if not k.startswith("BRAIN_")}
    env.update(BRAIN_HOME=str(home), BRAIN_SELFTIME="0", PATH=os.pathsep.join([str(tmp_path / "no-python"),
                                                                               os.path.dirname(tr)]),
               BRAIN_CONFIG=str(named))
    out = subprocess.run([sh, str(PLUGIN / "hooks" / "guard.sh"), "shell"],
                         input=json.dumps(payload("Bash", tmp_path, command="rm -rf x")), capture_output=True,
                         text=True, env=env, timeout=60).stdout
    assert "the locked floor is on" in out


def test_floorguard_reads_the_worktrees_of_both_configs(tree):
    checkout, w = tree
    kept = floorguard.Kept(checkout / "config.json")
    trees = floorenv.worktrees(kept.configs)
    assert floorguard.g._real(str(checkout)) in trees and floorguard.g._real(str(w)) in trees


# --- what a call holds that no shell runs (wi-brain-guard-floor-misreads-edits; brain.floortext) --------------------

DOC = "It answers a function call: read -r HOME first, then export PATH=/x and run() if you must.\n"
SCRIPT = "f() { git push \"$@\"; }\nexport GIT_DIR=/x\nf origin main\n"
CODE = "import cProfile, sys\np = cProfile.Profile() if len(sys.argv) > 1 else None   # the function name\nprint(p)\n"
SPAWNS = "import subprocess\nsubprocess.run('''\nf() { git push \"$@\"; }\nf origin main\n''', shell=True)\n"

HARMLESS = [
    f"cat > notes/a.md <<'EOF'\n{DOC}EOF", f"cat <<'EOF' >> notes/a.md\n{DOC}EOF\nwc -l notes/a.md",
    f"mkdir -p out && cat > out/run.sh <<'EOF'\n{SCRIPT}EOF\nls -la out", f"cat > a.py <<'EOF'\n{CODE}EOF\npython a.py",
    f"cat > body.md <<'EOF'\n{DOC}EOF\ngit add body.md && git commit -q -F body.md",
    f"git commit -q -F - <<'EOF'\n{DOC}EOF", f"git commit -m \"$(cat <<'EOF'\n{DOC}EOF\n)\"",
    f"gh pr create --title x --body \"$(cat <<'EOF'\n{DOC}EOF\n)\"", f"python - <<'EOF'\n{CODE}EOF",
    f"python -c '{CODE.splitlines()[1]}'", f"P=./tools/python.exe; $P - <<'EOF' | head -5\n{CODE}EOF",
    f"cat > a.md <<EOF\n{DOC}EOF", "grep -n 'def f() if' a.py | sort | uniq -c", "grep -rn \"export PATH=\" docs",
    f"cat > a.md <<'EOF'\n{DOC}EOF\nsed -n '1,3p' a.md; cp a.md b.md; rm a.md",
    f"cat > a.md <<'EOF'\nIt's one apostrophe.\nEOF\ncat > b.md <<'EOF'\n{DOC}EOF",
    "brain item show w-read-alike-x --home y", "brain item add wi-x --note read-only --path docs",
]
# The neighbour of each form: the same text where a shell, or something the reader does not know, may run it, where a
# shell or Claude Code reads the file on its own, or where the call only looks like the harmless one.
DANGEROUS = [
    f"cat > run.sh <<'EOF'\n{SCRIPT}EOF\nbash run.sh", f"cat > run.sh <<'EOF'\n{SCRIPT}EOF\n. ./run.sh",
    f"cat > run.sh <<'EOF'\n{SCRIPT}EOF\nchmod +x run.sh && ./run.sh", f"cat > a.md <<'EOF'\n{SCRIPT}EOF\nsource a.md",
    f"cat > run.sh <<'EOF'\n{SCRIPT}EOF\nX=bash; $X run.sh", f"cat > run.sh <<'EOF'\n{SCRIPT}EOF\necho $(bash run.sh)",
    f"cat > run.sh <<'EOF'\n{SCRIPT}EOF\necho run.sh | xargs -n1 bash", f"cat > run.sh <<'EOF'\n{SCRIPT}EOF\nmake run",
    f"cat > run.sh <<'EOF'\n{SCRIPT}EOF\nfind . -name run.sh -exec sh {{}} ';'", f"cat <<'EOF' | sh\n{SCRIPT}EOF",
    f"cat > run.sh <<'EOF'\n{SCRIPT}EOF\npython -c \"import os; os.system('sh run.sh')\"",
    f"tee run.sh <<'EOF' | bash\n{SCRIPT}EOF", f"bash <<'EOF'\n{SCRIPT}EOF", f"bash -s <<EOF\n{SCRIPT}EOF",
    f"ssh host <<'EOF'\n{SCRIPT}EOF", f"{{ cat <<'EOF'\n{SCRIPT}EOF\n}} | sh", f"cat > >(sh) <<'EOF'\n{SCRIPT}EOF",
    f"while read -r l; do eval \"$l\"; done <<'EOF'\n{SCRIPT}EOF", f"hash -p /bin/sh cat; cat > a.md <<'EOF'\n{SCRIPT}EOF",
    f"cat > ~/.bashrc <<'EOF'\n{SCRIPT}EOF", f"cat > ~/.bash_aliases <<'EOF'\n{SCRIPT}EOF",
    f"cat > \"$F\" <<'EOF'\n{SCRIPT}EOF", f"cat > a.md <<'EOF'\n{SCRIPT}EOF\ncp a.md ~/.bashrc",
    f"cat > a.md <<'EOF'\n{SCRIPT}EOF\ncat a.md >> ~/.profile", f"cat > a.md <<'EOF'\n{SCRIPT}EOF\nsort -o ~/.profile a.md",
    f"cat > a.md <<'EOF'\n{SCRIPT}EOF\nuniq a.md ~/.profile", f"cat > a.md <<'EOF'\n{SCRIPT}EOF\nsed -i 'r a.md' b.sh",
    f"cat > a.md <<'EOF'\n{SCRIPT}EOF\nsed -n 'w /x/.profile' a.md", f"cat > a.md <<EOF\n$(export PATH=/x; sh y)\nEOF",
    f"echo \"cat > a.md <<'EOF'\"\n{SCRIPT}EOF", f"# cat > a.md <<'EOF'\n{SCRIPT}EOF", f"cat > a.md <<'EOF'\n EOF\n{SCRIPT}EOF",
    f"cat > a.md <<'E'\\OF\nEOF\n{SCRIPT}E\n", f"cat > a.md <<'EOF'\nx\nEOF\n{SCRIPT}", f"echo $((1<<EOF))\n{SCRIPT}EOF",
    f"echo it\\'s > a.md; {SCRIPT}echo \\'", f"python - <<'EOF'\n{SPAWNS}EOF", f"cat > a.py <<'EOF'\n{SPAWNS}EOF\npython a.py",
    "python - <<'EOF' | sh\nprint('cd x; f() { git push; }; f origin main')\nEOF",
    "python -c \"import os; os.system('cd x; function f { git push; }; f')\"",
    "python -c \"import os; os.system('cd x; f() if true; then git push; fi; f')\"",
    "python -c \"import os; os.system('cd x; alias g=cp; g a b')\"",
    "python - <<'EOF'\nimport os\nos.environ['GIT_DIR'] = '/x'\nEOF", "grep \"${GIT_DIR:=/x}\" a.md; git status",
    "rg --pre 'cd x; f() { cp a b; }; f' x", "grep -n \"$(cd x; f() { cp a b; }; f)\" a.md", "read -r PATH < f", "x=1 read HOME < f",
    "brain show w-read-alike; export PATH=/x", "brain show w-read-alike export PATH=/x", "command read PATH < f",
    f"cat > a.md <<'EOF'\n{SCRIPT}EOF\nbrain timed -- bash a.md", f"cat > ~/bin/wc <<'EOF'\n{SCRIPT}EOF\nwc -l a.md",
    f"cat > a.sh <<'EOF'\n{SCRIPT}EOF\ncp a.sh /usr/local/bin/ls && ls",
    f"cd ~/.claude/skills/x && cat > SKILL.md <<'EOF'\n{SCRIPT}EOF",
    "python -c \"import os; os.system('cd x; function f' + ' { git push; }; f')\"",
    "python - <<'EOF'\nimport os\nos.system('cd x; f() for x in 1; { git push; }; f')\nEOF",
    "python - <<'EOF'\nimport os\nos.system('cd x; .f() { git push; }; .f')\nEOF",
    "python - <<'EOF'\nimport os\nos.system('cd x; a.b() { git push; }; a.b')\nEOF",
    "python - <<'EOF'\nimport os\nos.system('cd x; f() if " + "true && " * 400 + "true; then git push; fi; f')\nEOF",
    "python - <<'EOF'\nimport os\nos.system('cd x; f() for ((i=0;i<1;i++)) { git push; }; f')\nEOF",
    "{read,PATH} < f", "f() { sed s/a/b/ \"$1\" | sort; }; f a.md",
]


def _then(run: str, name: str = "a.md") -> str:
    """A file written with a script in it, then ``run`` in the same call."""
    return f"cat > {name} <<'EOF'\n{SCRIPT}EOF\n{run}"


# The review's ways to run, in the same call, what the call only seems to write down: each really runs it in bash.
REVIEWED = [_then(run) for run in (
    # a program git, gh or a pager starts, named by a variable, an option or a subcommand
    "EDITOR='sh a.md' git commit --allow-empty", "VISUAL='sh a.md' git commit", "PAGER='sh a.md' git -p log",
    "BROWSER='sh a.md' gh browse", "SSH_ASKPASS='sh a.md' git fetch", "EDITOR='sh a.md'; git commit",
    "export EDITOR='sh a.md'; git commit", "for EDITOR in 'sh a.md'; do git commit; done",
    "git rebase --exe 'sh a.md' HEAD~1", "git difftool -yx 'sh a.md'", "git grep --open='sh a.md' f",
    "git push --exe='sh a.md' . HEAD:refs/heads/x", "git ls-remote --exe='sh a.md' .", "gh alias set --shell zz 'sh a.md'",
    "git config tar.x.command 'sh a.md'; git archive --format=x HEAD", "git commit -e -F a.md", "brain timed -- sh a.md",
    # sed's and sort's own ways to run a program, write a file or read one in
    "sed '1esh a.md' a.md", "sed '/E/Me' a.md", "sed '/E/Ie sh a.md' a.md", "sed -n -e p -e '/E/Ie sh a.md' a.md",
    "sed 's/E/x/e' a.md", "sed -n 'w/x/.profile' a.md", "sed -n '/E/Iw /x/.profile' a.md", "sed '1ra.md' b.md",
    "sed 's/E/x/w /x/.profile' a.md", "sort --co=sh -m a.md a.md", "sort --com=sh a.md", "sort -uo /x/x a.md",
    "sort --debug --co=sh a.md", "sort -S1b --compress-program=sh a.md",
    # an arithmetic context runs the $( ) of an array's subscript, in a plain string or read from the file
    "test -v 'a[$(sh a.md)]'", "test -v \"a[\\$(sh a.md)]\"", "test -v \"$(cat a.md)\"", "printf '%d' 'a[$(sh a.md)]'",
    "x=abc; y='a[$(sh a.md)]'; echo ${x:y}", "x=abc; y='a[$(sh a.md)]'; echo ${x:0:y}", "RANDOM='a[$(sh a.md)]'",
    # an option held in a variable, a brace or a file
    "X='--pre=sh'; rg $X f a.md", "rg {--pre,sh} f a.md", "X='--pre=sh'; rg \"$X\" f a.md",
    "RIPGREP_CONFIG_PATH=c.txt rg f a.md", "X='-o /x'; sort $X a.md", "printf -v EDITOR 'sh a.md'; git commit",
    # a loop, a substitution, a here-string
    "set -- 1; for x do sh a.md; done", "for x { sh a.md; }", "for x in 1; do sh a.md; done", "cat <<EOF\n$(sh a.md)\nEOF",
    "cat <<EOF\n`sh a.md`\nEOF", "cat <<< \"$(sh a.md)\"", "cat <<< `sh a.md`", "echo ${X:=$(sh a.md)}",
    # a program the call starts by a name it does not say
    "cp a.md ~/bin/ssh; git fetch", "cp a.md ~/bin/less; git log", "cp a.md ~/bin/git-lfs; git lfs version",
)] + [
    # where bash ends a heredoc and another reader does not
    f"git commit -F - <<'EOF'\x0cx\nmsg\nEOF\x0cx\n{SCRIPT}EOF", f"git commit -F - <<'EOF'\xa0x\nmsg\nEOF\xa0x\n{SCRIPT}EOF",
    f"git commit -m \"$(cat <<'EOF'\nmsg\nEOF)\"\n{SCRIPT}: \"\nEOF\n)\"",
    "cat > b.md <<'EOF'\nexport PATH=/x\nEOF\ncat <<EOF\n$(. ./b.md; git status)\nEOF",
]
# What main lets through and a hole in the text must not turn into something else.
STILL_FINE = ["grep -rn function 'src dir'", "grep -c function \"a.sh\"", "rg function \"src/foo.py\"",
              "cat > a.md <<'EOF'\necho 'x\nEOF\nls PATH= 'y z'", "echo x | grep function 'y'", "grep 'a'PATH= a.md", "grep -n \"GIT\"PATH= a.md", "grep -e'x'PATH=1 a.md"]


def test_text_no_shell_runs_is_not_read_as_the_shells(tree):
    _, w = tree
    (w / "a.md").write_text("x\n", encoding="utf-8")
    for command in HARMLESS:
        assert not refused(w, command), command


@pytest.mark.parametrize("part", range(4))   # a guard run each: in parts, side by side
def test_the_same_text_where_a_shell_may_run_it_is_refused(tree, part):
    for command in (DANGEROUS + REVIEWED)[part::4]:
        assert refused(tree[1], command), command


def test_a_part_taken_out_never_makes_a_refusal(tree):
    for command in STILL_FINE:
        assert not refused(tree[1], command), command


def test_what_the_strict_reader_does_not_follow_is_read_whole():
    from brain import floortext
    sure = "cat > a.md <<'EOF'\nx() if y\nEOF\n"
    assert [p.kind for p in floortext.parts(sure)] == ["data"]
    for odd in ("echo `date`", "echo $'a'", "case x in x) echo;; esac", "echo $((1 + 2))", "[[ -f x ]]", "echo 'open",
                "f() { :; }", "(echo a) | cat", "sudo cat x", "$X a", "./cat a", "echo a > *.md", "echo a > .env",
                "echo a > ../.claude/x.md", "echo a > hooks/x.sh", "mapfile x"):
        assert floortext.parts(sure + odd) == [], odd


def test_git_merge_tree_passes_in_the_checkout_that_holds_config_json(tree):
    repo, _ = tree
    assert not refused(repo, "git merge-tree --write-tree main feat/x")
    for command in ("git merge feat/x", "git merge-file a b c", "git merge-index sh -a", "git mergetool",
                    "git -c merge.x.driver=sh merge-tree --write-tree main feat/x", "git read-tree feat/x"):
        assert refused(repo, command), command


# Python's text.replace(a, b) is no .NET method, and the interpreter that runs it no path it is given.
REPLACES = "from pathlib import Path\np = Path('a.md')\np.write_text(p.read_text().replace('|', '/'))\n"


def test_pythons_replace_is_no_net_method(tree):
    home = os.environ["BRAIN_HOME"].replace("\\", "/")
    python = f"{home}/venv/Scripts/python.exe"
    assert not refused(tree[1], f"{python} - <<'EOF'\n{REPLACES}EOF")
    assert not refused(tree[1], f"cat > e.py <<'EOF'\n{REPLACES}EOF\n{python} -X utf8 e.py")
    for code in (f"import os\nos.replace('{home}/venv', 'x')\n", "import os, sys\nos.replace(sys.executable, 'x')\n",
                 "import os\nos.replace(os.environ['X'], 'x')\n", "import sys as s, os\nos.replace(s.prefix, 'x')\n",
                 "from pathlib import Path\n(Path.home() / '.brain' / 'venv').replace('x')\n",
                 "import os, sys as s\nos.replace(s.prefix, 'x')\n", "import os, sys\ny = sys\nos.replace(y.prefix, 'x')\n",
                 "import os, sys\nos.replace(vars(sys)['prefix'], 'x')\n", "import os, sys\nos.replace(sys .prefix, 'x')\n",
                 "import os, inspect\nos.replace(inspect.getfile(os), 'x')\n", "import os\nos.replace('ve' + 'nv', 'x')\n",
                 "import os as o\no.replace('venv', 'x')\n", "from pathlib import Path\nPath('v').replace('x')\n",
                 "from pathlib import Path\nPath.replace('venv', 'x')\n",
                 "import os, shutil\nos.replace(shutil.which('brain'), 'x')\n"):
        assert refused(tree[1], f"{python} - <<'EOF'\n{code}EOF"), code
    assert refused(tree[1], f"{python} - {python} <<'EOF'\n{REPLACES}EOF")   # given as an argument too
    assert refused(tree[1], f"(Get-Item {python}).Replace('a', 'b')", ps=True)


@pytest.mark.parametrize("code", [
    "import json,sys; print([r for r in json.load(sys.stdin) if r['linked']])",
    "import sys; link = sys.stdin.read(); print(link.strip())", "for link in open('a.md'): print(link, end='')",
    "links = {'a': 1}; print(len(links), links['a'])", "print('blinking', 'unlinked')",
])
def test_a_whole_word_or_a_variable_makes_no_link(tree, code):
    assert not refused(tree[1], f'python -c "{code}"'), code


@pytest.mark.parametrize("code", [
    "import os; getattr(os, 'li'+'nk')('a', 'b')", "import os; os.link('a', 'b')", "from os import link; link('a', 'b')",
    "from os import (sep, link); link('a', 'b')", "from os import *; link('a', 'b')", "import os; link = os.link",
    "from os import link as links; f = links; f('a', 'b')", "import os; getattr(os, 'unlinked'[2:6])('a', 'b')",
    "import os; vars(os)['blink'[1:]]('a', 'b')", "link = 'x'; import os; os . link('a', 'b')", "link('a', 'b')",
    "import os\nmatch os:\n case object(link=f): f('a', 'b')", "import os; g(os, link=1)",
    "import subprocess; subprocess.run(['unlink'[2:], 'a', 'b'])", "f = 'unlinked'.replace('un', '')",
    "import pydoc; pydoc.locate('os.unlinked'[:3])", "import subprocess as s; s.run(['linked', 'a'])",
    "from os import sep, \\\\\n link; link('a', 'b')", "print('linked', 'li' 'nk')",
])
def test_a_link_by_any_name_is_still_refused(tree, code):
    assert refused(tree[1], f'python -c "{code}"'), code


@pytest.mark.parametrize("lang, code", [
    ("node", "const {['unlinked'.slice(2, 6)]: f} = require('fs'); f('a', 'b')"),
    ("node", "const n = 'blinks'; const m = n.substr(1, 4); const {[m]: f} = require('fs'); f('a', 'b')"),
    ("perl", "$_ = 'unlinked'; my $n = substr($_, 2, 4); print $n"), ("ruby", "n = 'unlinked'; puts n[2, 4]"),
])
def test_in_another_language_a_word_that_holds_link_is_still_refused(lang, code):
    """Python alone is read closely enough to tell « linked » from a name cut out of it."""
    from brain import floorpwsh
    assert floorpwsh.code_link(lang, code), code


def test_a_long_script_is_read_in_one_pass():
    """Thousands of « x() if y »: a search for « then » from each of them took 26 s for 200 KB."""
    import time

    from brain import floortext
    code = "a = f() if b else c\n" * 20_000
    start = time.perf_counter()
    assert not floortext.shaped(code) and floortext.shaped(code + "f() if true; then git push; fi\n")
    assert time.perf_counter() - start < 5
