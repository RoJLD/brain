"""wi-brain-hermetic-tests: the suite's environment is an allow list (conftest.py). Every variable the engine reads is
either cleared for the tests (its family: BRAIN_*, CLAUDE*, GIT_*, RESEARCH_GRAPH_*, OTEL_*, or a token or the editor),
pinned by the conftest, or examined here and passed through with its reason; git reads an empty global
configuration; no test calls monkeypatch.undo()."""

import ast
import os
import re
import subprocess
from pathlib import Path

import conftest
import pytest

TESTS = Path(__file__).resolve().parent
ENGINE = TESTS.parent / "src"                       # packages/brain/src: the brain package and its hooks
GRAPH = TESTS.parents[2] / "src" / "research_graph"   # research-graph, which the brain command runs in process
INSTALLER = TESTS.parent / "installer"               # the release and install scripts the tests import
ROOTS = (ENGINE, GRAPH, INSTALLER)
NAME = re.compile(r"^(?=.*[A-Z])[A-Za-z][A-Za-z0-9_]*$")   # SystemRoot as well as PATH: Windows ignores the case
SHELL_VAR = re.compile(r"\$\{?([A-Z][A-Z0-9_]*)")

# The variables the engine reads that the hermetic environment leaves as the machine has them, each examined: a new
# one the engine starts reading fails test_every_variable_the_engine_reads_is_cleared_pinned_or_examined until it is
# cleared (a family, conftest.CLEARED), pinned (conftest's brain_home) or added here with its reason.
PASSTHROUGH = {
    "PATH": "where git, bash and python are found: the tests need them",
    "PATHEXT": "Windows' executable suffixes, for shutil.which",
    "T": "never read: the line preflight.sh prints for the owner to type the GitHub token into names it",
    "N": "never read: the line preflight.sh prints for the owner to type git's identity into names it (the name)",
    "E": "never read: the same line, the e-mail",
    "Y": "never read: the same line, its y",
    "PWD": "bash's own working folder (common.sh's compiled_pick, when the event names no cwd): bash sets it for "
           "every hook a test starts, from the subprocess's cwd",
    "NODEFAULTCURRENTDIRECTORYINEXEPATH": "set, never read for a decision: the guard sets it so that no program comes "
                                          "from the working directory (brain.floor.git, brain.floorhook.pin)",
    "ORT_DISABLE_TELEMETRY": "set, never read for a decision: brain.meaning sets it before onnxruntime loads, so that "
                             "it sends nothing; never cleared, a machine's own opt-out stays",
    "HOME": "the user's home: every path the engine derives from it is pinned (BRAIN_HOME, CLAUDE_CONFIG_DIR, ...)",
    "USERPROFILE": "the same on Windows",
    "APPDATA": "Windows' roaming folder: the keystore's and the cockpit's defaults, overridden where a test reads them",
    "XDG_CONFIG_HOME": "the POSIX config folder, read as HOME is",
    "DISPLAY": "whether a Linux desktop can ask for its keyring (brain.keystore): never read under a test but the faked "
               "Linux of test_keystore_linux.py, which clears it or sets it itself",
    "WAYLAND_DISPLAY": "the same under Wayland",
    "USER": "the account's name, for a default display name: never a path to the owner's data",
    "USERNAME": "the same on Windows",
    "LOGNAME": "the same on POSIX",
    "USERDOMAIN": "the Windows domain, part of the machine's facts (brain doctor)",
    "COMPUTERNAME": "the machine's name (brain.machine): the tests pass their own where they compare it",
    "HOSTNAME": "the same in bash (the hooks)",
    "PROGRAMFILES": "where the stranger test finds Git for Windows' bash",
    "PROGRAMDATA": "where guard.sh's fallback looks for the machine's floor lock: a lock found only adds refusals",
    "SYSTEMROOT": "Windows' own folder, for a child process (brain.depprobes, the stranger test)",
    "GITHUB_STEP_SUMMARY": "the CI's step summary (release_check): the tests pass --summary",
    "CI": "the read mode's default: BRAIN_STRICT, pinned, wins over it; the tests about it set it themselves",
    "COLUMNS": "the terminal's width for argparse's help: brain.readme sets it while it renders",
    "TERM": "the terminal's type: brain.planviews gives the legacy console (linux) words for its glyphs; the tests pass "
            "plain or set it themselves",
    "PYTHONPATH": "passed to the venv a test builds (brain.detail): the checkout under test",
    "PYTHONDONTWRITEBYTECODE": "dropped from the bench's children (brain.perfbench), never read for a decision",
    "PYTEST_CURRENT_TEST": "pytest's own: the engine refuses the real ~/.brain and keystore under it, and sweeps no "
                           "pytest run of the machine's (brain.tempsweep.pytest_roots)",
    "PYTEST_DEBUG_TEMPROOT": "pytest's temp root: brain test sets it off a shared /tmp unless it is already set "
                             "(brain.tempsweep.pytest_env); the conftest sets it the same way for the run",
    "BRAIN_TEST_ROOT": "the brain suite's own temp knob (conftest): brain test then leaves the temp root to it",
    "EPOCHREALTIME": "bash's own clock (the hooks' timings)",
    "BASH_SOURCE": "bash's own",
    "BASH_REMATCH": "bash's own",
    "BASH_CMDS": "bash's own",
    "OSTYPE": "bash's own: the platform it was built for (tokenguard.sh reads a path as Python does there)",
}


def _envish(node) -> bool:
    """A node that reads like an environment mapping: os.environ, an ``env`` parameter, ``environ``."""
    return "env" in ast.unparse(node).lower()


def _call(node):
    """os.getenv("X"), <env>.get / pop / setdefault("X")."""
    if not (node.args and isinstance(node.args[0], ast.Constant)):
        return None
    func = node.func
    by_env = isinstance(func, ast.Attribute) and func.attr in ("get", "pop", "setdefault") and _envish(func.value)
    return node.args[0].value if by_env or ast.unparse(func).endswith("getenv") else None


def _subscript(node):
    """<env>["X"]."""
    return node.slice.value if isinstance(node.slice, ast.Constant) and _envish(node.value) else None


def _compare(node):
    """"X" in <env>."""
    hit = isinstance(node.left, ast.Constant) and isinstance(node.ops[0], (ast.In, ast.NotIn)) \
        and _envish(node.comparators[0])
    return node.left.value if hit else None


def _constant(node):
    """A string of a family anywhere (ALLOW_ENV = "BRAIN_GUARD_ALLOW", read through the name)."""
    return node.value if isinstance(node.value, str) and conftest.hermetic(node.value) else None


READERS = {ast.Call: _call, ast.Subscript: _subscript, ast.Compare: _compare, ast.Constant: _constant}


def _python_reads(tree) -> set[str]:
    """The constant names read from an environment, by the forms of :data:`READERS`."""
    names = (READERS[type(n)](n) for n in ast.walk(tree) if type(n) in READERS)
    return {n for n in names if isinstance(n, str) and NAME.match(n)}


def engine_reads() -> dict[str, list[str]]:
    """{variable: [files]} of what the engine's Python modules and shell hooks read from the environment."""
    reads: dict[str, list[str]] = {}
    for root in ROOTS:
        for f in sorted(root.rglob("*.py")):
            for name in _python_reads(ast.parse(f.read_text(encoding="utf-8"), str(f))):
                reads.setdefault(name, []).append(f.name)
        for f in sorted(root.rglob("*.sh")):
            for name in set(SHELL_VAR.findall(f.read_text(encoding="utf-8"))):
                reads.setdefault(name, []).append(f.name)
    return {n.upper(): files for n, files in reads.items()}   # Windows reads a variable whatever its case


def test_the_scan_sees_what_the_engine_reads():
    """The scan itself: the variables of the incidents behind the allow list, read through each form it knows."""
    assert all(root.is_dir() for root in ROOTS), ROOTS   # a moved root would scan nothing and pass
    reads = engine_reads()
    for name in ("SYSTEMROOT", "GITHUB_STEP_SUMMARY", "BRAIN_HOME", "CLAUDE_CODE_HOST_SESSION_ID", "CLAUDE_CONFIG_DIR", "BRAIN_GUARD_ALLOW",
                 "CLAUDE_PLUGIN_ROOT", "BRAIN_PERSONAL", "LOCALAPPDATA", "CI", "COLUMNS"):
        assert name in reads, name
    assert _python_reads(ast.parse('import os\nos.environ.get("A_1"); os.getenv("B"); env["C"]; "D" in os.environ\n'
                                   'env.pop("E", None); x = {"F": 1}.get("F")')) == {"A_1", "B", "C", "D", "E"}


def test_every_variable_the_engine_reads_is_cleared_pinned_or_examined():
    reads = engine_reads()
    unexamined = {n: files for n, files in reads.items()
                  if not conftest.hermetic(n) and n not in conftest.PINNED and n not in PASSTHROUGH}
    assert not unexamined, ("the engine reads these and the hermetic environment leaves them as the machine has them: "
                            "clear them (conftest.CLEARED), pin them (conftest's brain_home) or add them to "
                            f"PASSTHROUGH with the reason: {unexamined}")
    stale = sorted(set(PASSTHROUGH) - set(reads))
    assert not stale, f"PASSTHROUGH names variables the engine no longer reads: {stale}"


def test_the_conftest_leaves_no_variable_of_a_family_set_but_its_pins():
    """Inside a test, whatever the shell the suite runs from (a desktop-app session, CI, a terminal with BRAIN_*)."""
    left = sorted(k for k in os.environ if conftest.hermetic(k) and k.upper() not in conftest.PINNED
                  and k.upper() not in conftest.SESSION_PINS)
    assert left == []
    assert os.environ["BRAIN_STRICT"] == "1" and os.environ["GIT_CONFIG_NOSYSTEM"] == "1"


def test_the_environment_is_cleared_by_families_not_by_names():
    """A variable of a family nobody has named yet is cleared too: the deny list missed each new one."""
    env = {"CLAUDECODE": "1", "CLAUDE_CODE_HOST_SESSION_ID": "local_x", "CLAUDE_SOMETHING_NEW": "1",
           "BRAIN_NEXT_KNOB": "1", "GIT_DIR": "/elsewhere", "Git_Work_Tree": "/x", "GH_TOKEN": "t",
           "BRAIN_TEST_ROOT": "C:/t", "BRAIN_TEST_WORKERS": "4", "PATH": "/bin", "LANG": "C"}
    cleared = conftest.hermetic_environment(env, "/tmp/empty.gitconfig")
    assert cleared == sorted(["BRAIN_NEXT_KNOB", "CLAUDECODE", "CLAUDE_CODE_HOST_SESSION_ID", "CLAUDE_SOMETHING_NEW",
                              "GH_TOKEN", "GIT_DIR", "Git_Work_Tree"])
    assert env == {"BRAIN_TEST_ROOT": "C:/t", "BRAIN_TEST_WORKERS": "4", "PATH": "/bin", "LANG": "C",
                   "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/tmp/empty.gitconfig"}


def test_a_variable_set_without_monkeypatch_is_cleared_before_the_next_test(monkeypatch):
    """What brain_home does before each test: a variable a careless test set in os.environ itself is gone."""
    with monkeypatch.context() as m:
        os.environ["BRAIN_LEAKED_BY_A_TEST"] = "1"
        assert "BRAIN_LEAKED_BY_A_TEST" in conftest.clear_leftovers(m)   # with the pins, set again after it
        assert "BRAIN_LEAKED_BY_A_TEST" not in os.environ and os.environ["GIT_CONFIG_NOSYSTEM"] == "1"
    os.environ.pop("BRAIN_LEAKED_BY_A_TEST", None)   # the context put it back as it found it


def test_an_owners_opt_in_survives_the_clearing_aside():
    """BRAIN_TEST_KEYSTORE=wincred still runs test_wincred_round_trip, without leaving the engine its bypass."""
    env = {"BRAIN_TEST_KEYSTORE": "wincred"}
    conftest.hermetic_environment(env, "/tmp/g")
    assert "BRAIN_TEST_KEYSTORE" not in env and env[conftest.OPT_IN_PREFIX + "BRAIN_TEST_KEYSTORE"] == "wincred"
    assert not conftest.hermetic(conftest.OPT_IN_PREFIX + "BRAIN_TEST_KEYSTORE")


def test_git_reads_an_empty_global_configuration(tmp_path):
    """A user's diff.noprefix, alias or hook path never reaches a test: git sees no system file and a global one that
    only points its default ignore and attributes files ($XDG_CONFIG_HOME/git/ignore: *.log, say) at an empty one, and
    turns git's background upkeep off."""
    res = subprocess.run(["git", "config", "--list", "--show-scope"], cwd=tmp_path, capture_output=True, text=True,
                         timeout=60)
    lines = [line.split("\t", 1) for line in res.stdout.splitlines() if line.strip()]
    assert not [x for x in lines if x[0] == "system"], res.stdout
    found = dict(x[1].split("=", 1) for x in lines if x[0] == "global")
    assert (found.pop("maintenance.auto", ""), found.pop("gc.auto", "")) == ("false", "0"), res.stdout
    assert set(found) == {"core.excludesfile", "core.attributesfile"}, res.stdout
    assert found["core.attributesfile"] == found["core.excludesfile"]
    assert Path(found["core.excludesfile"]).read_text(encoding="utf-8") == ""
    xdg = tmp_path / "xdg"   # a user's default ignore file, which git reads without any setting
    (xdg / "git").mkdir(parents=True)
    (xdg / "git" / "ignore").write_text("*.log\n", encoding="utf-8")
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.log").write_text("x", encoding="utf-8")
    env = {**os.environ, "XDG_CONFIG_HOME": str(xdg)}
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True, capture_output=True, timeout=60, env=env)
    status = subprocess.run(["git", "status", "--porcelain"], cwd=repo, capture_output=True, text=True, timeout=60,
                            env=env).stdout
    assert "?? a.log" in status, status


def _undo_calls(tree) -> list[int]:
    """The lines of a ``<monkeypatch>.undo()`` call (comments and strings that mention it do not count)."""
    return [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
            and n.func.attr == "undo" and "monkeypatch" in ast.unparse(n.func.value) and not n.args]


def test_no_test_calls_monkeypatch_undo():
    """2026-11-03: a test's monkeypatch.undo() dropped the conftest's BRAIN_HOME and the memory keystore, and the rest
    of it rotated the owner's real device key. monkeypatch.context() undoes only what it set."""
    assert _undo_calls(ast.parse("monkeypatch.undo()\n# monkeypatch.undo()\nx = 'monkeypatch.undo()'\n")) == [1]
    found = {f.name: lines for f in sorted(TESTS.glob("*.py"))
             if (lines := _undo_calls(ast.parse(f.read_text(encoding="utf-8"), str(f))))}
    assert not found, f"monkeypatch.undo() drops the conftest's whole environment: use monkeypatch.context() {found}"


@pytest.mark.parametrize("name", sorted(conftest.PINNED))
def test_each_pin_is_set_before_a_test(name):
    assert os.environ.get(name), name
