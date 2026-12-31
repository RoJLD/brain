"""The engine's own CI workflows (wi-brain-harness-negative-controls): a step that writes a command substitution to
GITHUB_OUTPUT tests first that it is not empty. An empty output is no error to the shell: compat-prev once found no
tag and went on, green, testing nothing (the skeptic review of brain #52). And ci.yml cancels the run of a pull
request's replaced head, never one of main or a tag (wi-brain-ci-cancel-superseded). This checks the engine's
.github/workflows only, so no user repository is newly refused."""

import os
import re
import subprocess
from pathlib import Path

import pytest
from test_capture import _bash

yaml = pytest.importorskip("yaml")

REPO = Path(__file__).resolve().parents[3]
WORKFLOWS = REPO / ".github" / "workflows"

SUBST = re.compile(r"\$\(|`")
OUTPUT = re.compile(r"(?:>>|\btee\s+-a)\s*\"?\$(?:env:)?\{?GITHUB_OUTPUT\b")
ASSIGN = re.compile(r"^\s*(?:export\s+|local\s+|readonly\s+)?([A-Za-z_]\w*)=(.*)$")
VAR = re.compile(r"\$\{?([A-Za-z_]\w*)")


def checked_nonempty(var: str, lines: list[str]) -> bool:
    """A test, in ``lines``, that ``var`` is not empty: test -n / [ -n ] / [[ -n ]], test -z (or [ -z ]) followed by
    an exit or ||, or ${var:?}."""
    v = rf"\"?\$\{{?{var}\}}?\"?"
    nonempty = re.compile(rf"(?:\btest|\[\[?)\s+-n\s+{v}")
    empty = re.compile(rf"(?:\btest|\[\[?)\s+-z\s+{v}.*(?:\bexit\b|\|\|)")
    required = re.compile(rf"\$\{{{var}:\?")
    return any(nonempty.search(x) or empty.search(x) or required.search(x) for x in lines)


def unchecked_outputs(script: str) -> list[str]:
    """Each line of a step's script that writes a command substitution to GITHUB_OUTPUT (directly, or through a
    variable assigned one) with no test before it that the value is not empty."""
    lines = [x for x in script.splitlines() if not x.lstrip().startswith("#")]
    assigned: dict[str, int] = {}          # a variable assigned a command substitution: the line it was
    found = []
    for i, line in enumerate(lines):
        out = OUTPUT.search(line)
        if not out:
            m = ASSIGN.match(line)
            if m and SUBST.search(m.group(2)):
                assigned[m.group(1)] = i
            continue
        written = line[:out.start()]
        if SUBST.search(written):
            found.append(line.strip())
            continue
        if any(v in assigned and not checked_nonempty(v, lines[assigned[v] + 1:i + 1]) for v in VAR.findall(written)):
            found.append(line.strip())
    return found


def workflow_steps(path: Path):
    """(job, step name, run script) of each step of a workflow that runs a script."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    for job, spec in (data.get("jobs") or {}).items():
        for i, step in enumerate((spec or {}).get("steps") or []):
            if isinstance(step, dict) and isinstance(step.get("run"), str):
                yield job, step.get("name") or f"step {i + 1}", step["run"]


def test_the_engines_workflows_test_each_substitution_they_output():
    files = sorted(WORKFLOWS.glob("*.y*ml"))
    assert files, WORKFLOWS
    found = [f"{f.name}: {job} / {name}: {line}" for f in files for job, name, run in workflow_steps(f)
             for line in unchecked_outputs(run)]
    assert not found, "a command substitution written to GITHUB_OUTPUT untested (test -n first):\n" + "\n".join(found)
    # not vacuous: the engine's workflows do write such an output (compat-prev's last tag)
    assert any(OUTPUT.search(run) for f in files for _, _, run in workflow_steps(f))


@pytest.mark.parametrize("script, refused", [
    ('tag=$(git describe --tags)\necho "tag=$tag" >> "$GITHUB_OUTPUT"', True),
    ('tag=$(git describe --tags)\ntest -n "$tag"\necho "tag=$tag" >> "$GITHUB_OUTPUT"', False),
    ('tag=`git describe`\n[ -n "$tag" ] || exit 1\necho "tag=${tag}" >> $GITHUB_OUTPUT', False),
    ('tag=$(git describe)\n[ -z "$tag" ] && exit 1\necho "tag=$tag" >> "$GITHUB_OUTPUT"', False),
    ('tag=$(git describe)\necho "tag=${tag:?no tag}" >> "$GITHUB_OUTPUT"', False),
    ('echo "tag=$(git describe --tags)" >> "$GITHUB_OUTPUT"', True),
    ('tag=$(git describe)\ntest -n "$other"\necho "tag=$tag" >> "$GITHUB_OUTPUT"', True),
    ('echo "tag=$tag"\ntag=$(git describe)\n# test -n "$tag"\necho "tag=$tag" >> "$GITHUB_OUTPUT"', True),
    ('echo "run=true" >> "$GITHUB_OUTPUT"', False),
    ('echo "tag=$(git describe)" | tee -a "$GITHUB_OUTPUT"', True),
    ('"tag=$(git describe)" >> $env:GITHUB_OUTPUT', True),
    ('name=${{ github.ref_name }}\necho "name=$name" >> "$GITHUB_OUTPUT"', False),
])
def test_a_substitution_written_untested_is_refused(script, refused):
    assert bool(unchecked_outputs(script)) is refused, script


def test_compat_prev_without_its_guard_is_refused():
    """The negative control on the real workflow: ci.yml's last-tag step with its ``test -n "$tag"`` line removed is
    the check's finding."""
    text = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    unguarded, n = re.subn(r'^[ \t]*test -n "\$tag"\r?\n', "", text, flags=re.M)
    assert n == 1
    runs = [s["run"] for spec in yaml.safe_load(unguarded)["jobs"].values() for s in spec.get("steps", [])
            if "GITHUB_OUTPUT" in str(s.get("run", ""))]
    assert runs and any(unchecked_outputs(r) for r in runs)


def _commands(script: str) -> list[list[str]]:
    """A step's commands as words, its comments left out (a line's own ``#`` and what follows a `` #``)."""
    out = []
    for line in script.splitlines():
        words = []
        for w in line.split():
            if w.startswith("#"):
                break
            words.append(w)
        if words:
            out.append(words)
    return out


def _runs_suite(words: list[str], cwd: str) -> bool:
    """``pytest`` over the brain command's whole suite: packages/brain from the root, or tests (or .) in
    packages/brain, whatever options come first; one file, or the docker-only run (``-m docker``), is not it."""
    if "pytest" not in words:   # pytest ..., or python -m pytest ...
        return False
    args = words[words.index("pytest") + 1:]
    if any(a == "-m" and b.strip("'\"") == "docker" for a, b in zip(args, args[1:], strict=False)):
        return False
    paths = {a.rstrip("/") for a in args if not a.startswith("-")}
    return "packages/brain" in paths or (cwd.rstrip("/") == "packages/brain" and bool(paths & {"tests", "."}))


def suite_jobs_without_textual(data: dict) -> list[str]:
    """The jobs with a step that runs the brain command's suite and no step before it that installs Textual: there
    the cockpit's tests (test_tui*.py, ``pytest.importorskip("textual")``) are skipped, unseen, and the coverage
    counts none of them. A commented-out install is none; the working directory is the step's, else the job's
    ``defaults.run``."""
    return [job for job, spec in (data.get("jobs") or {}).items() if _suite_before_textual(spec or {})]


def _installs_textual(words: list[str]) -> bool:
    """Textual named on the line, or pinned by a requirement file it installs (the dependency lock, T27)."""
    if "install" not in words:
        return False
    if any(w.strip("'\"").startswith("textual") for w in words):
        return True
    files = [REPO / words[i + 1].strip("'\"") for i, w in enumerate(words[:-1]) if w in ("-r", "--requirement")]
    return any(f.is_file() and re.search(r"(?m)^textual==", f.read_text(encoding="utf-8")) for f in files)


def _suite_before_textual(spec: dict) -> bool:
    """A step of the job runs the suite before any step installed Textual."""
    home = ((spec.get("defaults") or {}).get("run") or {}).get("working-directory") or ""
    steps = [s for s in spec.get("steps") or [] if isinstance(s, dict) and isinstance(s.get("run"), str)]
    for s in steps:
        cmds = _commands(s["run"])
        if any(_runs_suite(c, s.get("working-directory") or home) for c in cmds):
            return True
        if any(_installs_textual(c) for c in cmds):
            return False
    return False


def test_the_jobs_that_run_the_brain_suite_install_textual():
    """The cockpit's tests ran nowhere while the CI lacked Textual: three of them broke unseen (a sort and three
    columns added to the frontier) and brain audit measured tui*.py at 0 % (wi-brain-engine-debt, batch 2)."""
    data = yaml.safe_load((WORKFLOWS / "ci.yml").read_text(encoding="utf-8"))
    assert suite_jobs_without_textual(data) == []
    assert {"brain", "brain-windows", "brain-linux"} <= {j for j, s in data["jobs"].items()   # the guard sees their suite
                                        if any(_runs_suite(c, x.get("working-directory") or "")
                                               for x in s.get("steps", []) for c in _commands(x.get("run") or ""))}


def test_a_suite_job_without_textual_is_named():
    def job(*steps, **spec):
        return {"jobs": {"a": {"steps": [s if isinstance(s, dict) else {"run": s} for s in steps], **spec}}}

    install = 'pip install pyyaml pytest\npip install "textual>=8,<9" psutil'
    suite = {"run": "pytest tests -n auto", "working-directory": "packages/brain"}
    assert suite_jobs_without_textual(job("pip install pyyaml pytest", suite)) == ["a"]
    assert suite_jobs_without_textual(job(install, suite)) == []
    assert suite_jobs_without_textual(job("pip install --require-hashes -r packages/brain/locks/ci.txt", suite)) == []
    assert suite_jobs_without_textual(job("pip install --require-hashes -r packages/brain/locks/base.txt",
                                          suite)) == ["a"]   # a lock that does not pin Textual
    assert suite_jobs_without_textual(job("pip install pytest  # pip install textual", suite)) == ["a"]  # a comment
    assert suite_jobs_without_textual(job("# pip install textual", suite)) == ["a"]
    assert suite_jobs_without_textual(job(suite, install)) == ["a"]   # installed after the suite ran
    assert suite_jobs_without_textual(job("pip install pytest", "pytest tests -n auto",
                                          defaults={"run": {"working-directory": "packages/brain"}})) == ["a"]
    for run in ("pytest -n auto packages/brain", "pytest packages/brain/ -q", "python -m pytest packages/brain"):
        assert suite_jobs_without_textual(job("pip install pytest", run)) == ["a"], run
    for run in ("pytest packages/brain -m docker", "pytest packages/brain -m 'docker'",
                "pytest packages/brain/tests/test_x.py", "pytest"):   # docker only, one file, the root's suite
        assert suite_jobs_without_textual(job("pip install pytest", run)) == [], run


# --- the Windows suite in parts -------------------------------------------------------------------------------------

def test_the_parts_of_the_windows_suite_hold_every_test_once():
    """Each part the workflow asks for exists once, and together they run all of the suite."""
    from conftest import in_shard, shard_of

    job = yaml.safe_load((WORKFLOWS / "ci.yml").read_text(encoding="utf-8"))["jobs"]["brain-windows"]
    spec = next(m[1] for s in job["steps"] if (m := re.search(r"--shard (.+?/\d+)", s.get("run") or "")))
    parts = [shard_of(spec.replace("${{ matrix.shard }}", str(k))) for k in job["strategy"]["matrix"]["shard"]]
    n = parts[0][1]
    assert parts == [(k, n) for k in range(1, n + 1)]
    ids = [f"tests/test_{i % 97}.py::test_{i}[{i}-é]" for i in range(4000)]
    counts = [sum(in_shard(x, k, n) for x in ids) for k in range(1, n + 1)]
    assert sum(counts) == len(ids) and all(sum(in_shard(x, k, n) for k in range(1, n + 1)) == 1 for x in ids)
    assert max(counts) < 1.15 * min(counts)
    assert in_shard("tests/test_a.py::test_b", 1, 2) == in_shard("packages\\brain\\tests\\test_a.py::test_b", 1, 2)


@pytest.mark.parametrize("spec", ["5/4", "0/4", "4", "a/4", "1/", "/4", "-1/4", "1/0"])
def test_a_part_misread_stops_the_run(spec):
    from conftest import shard_of

    assert shard_of("") is None
    with pytest.raises(pytest.UsageError, match="--shard"):
        shard_of(spec)


def test_the_names_mains_protection_requires_are_kept_and_never_green_for_nothing():
    """main requires « brain (3.10) » and « brain (3.12) » by name: a job each, which fails unless the suite it stands
    for succeeded, whatever became of the jobs it waits for."""
    jobs = yaml.safe_load((WORKFLOWS / "ci.yml").read_text(encoding="utf-8"))["jobs"]
    for job, name in (("brain-3-10", "brain (3.10)"), ("brain-3-12", "brain (3.12)")):
        spec = jobs[job]
        assert spec["name"] == name and "strategy" not in spec
        assert spec["if"].startswith("always()") and "scope" in spec["needs"] and "brain" in spec["needs"]
        assert "= success" in spec["steps"][0]["run"] and "continue-on-error" not in spec
    assert "brain-windows" in jobs["brain-3-12"]["needs"]
    assert "needs" not in jobs["brain-windows"]   # a part never waits for another job's runner
    assert [j for j, s in jobs.items() if s.get("name", j) in ("brain (3.10)", "brain (3.12)")] == ["brain-3-12", "brain-3-10"]


BASH = _bash()   # Git Bash on Windows, never WSL's


def _sh(script: str, cwd, **env) -> subprocess.CompletedProcess:
    """A step's script as the runner starts it (bash -e), on these variables."""
    return subprocess.run([BASH, "-e", "-c", script], cwd=cwd, env={**os.environ, **env}, capture_output=True, text=True,
                          timeout=60)


@pytest.mark.skipif(not BASH, reason="no bash")
@pytest.mark.parametrize("event, pythons, whole, parts, green", [
    ("pull_request", "[]", "skipped", "success", True),
    ("pull_request", "[]", "skipped", "failure", False),
    ("pull_request", "[]", "skipped", "cancelled", False),
    ("pull_request", '["3.10", "3.12"]', "success", "success", True),   # the version's pull request: both
    ("pull_request", '["3.10", "3.12"]', "failure", "success", False),
    ("push", '["3.12"]', "success", "skipped", True),
    ("push", '["3.12"]', "failure", "skipped", False),
])
def test_the_required_check_is_green_only_for_the_suite_that_had_to_run(tmp_path, event, pythons, whole, parts, green):
    jobs = yaml.safe_load((WORKFLOWS / "ci.yml").read_text(encoding="utf-8"))["jobs"]
    script = jobs["brain-3-12"]["steps"][0]["run"]
    env = {"EVENT": event, "PYTHONS": pythons, "WHOLE": whole, "PARTS": parts}
    assert (_sh(script, tmp_path, SCOPE="success", **env).returncode == 0) is green
    assert _sh(script, tmp_path, SCOPE="failure", **env).returncode != 0


@pytest.mark.skipif(not BASH, reason="no bash")
def test_scope_names_the_pythons_of_each_kind_of_run(tmp_path):
    """The step run on a small repository: a pull request that moves the version gets both Pythons, another none."""
    steps = yaml.safe_load((WORKFLOWS / "ci.yml").read_text(encoding="utf-8"))["jobs"]["scope"]["steps"]
    script = next(s["run"] for s in steps if s.get("id") == "scope")

    def git(*a):
        subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)

    init = tmp_path / "packages/brain/src/brain/__init__.py"
    init.parent.mkdir(parents=True)
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    init.write_text('__version__ = "1.0.0"\nX = 1\n', encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "a")
    git("branch", "base")

    def pythons(event, ref="refs/pull/1/merge"):
        out = tmp_path / "out"
        out.write_text("", encoding="utf-8")
        r = _sh(script, tmp_path, EVENT=event, REF=ref, BASE="base", GITHUB_OUTPUT="out", GITHUB_STEP_SUMMARY="summary")
        assert r.returncode == 0, r.stderr
        return out.read_text(encoding="utf-8").strip().removeprefix("pythons=")

    both = '["3.10", "3.12"]'
    init.write_text('__version__ = "1.0.0"\nX = 2\n', encoding="utf-8")
    git("commit", "-qam", "b")
    assert pythons("pull_request") == "[]"
    init.write_text('__version__ = "1.0.1"\nX = 2\n', encoding="utf-8")
    git("commit", "-qam", "c")
    assert pythons("pull_request") == both
    assert pythons("push", "refs/heads/main") == '["3.12"]'
    assert pythons("push", "refs/tags/v1.0.1") == pythons("schedule", "refs/heads/main") == both
    assert pythons("workflow_dispatch", "refs/heads/main") == both


# --- the runs a push replaces (wi-brain-ci-cancel-superseded) -------------------------------------------------------

def _value(expr: str, github: dict):
    """A workflow expression made of ``github.`` paths, quoted strings, ``||`` and ``==``: all ci.yml's block uses."""
    if "||" in expr:
        return next((v for v in (_value(x, github) for x in expr.split("||")) if v), None)
    if "==" in expr:
        left, right = (_value(x, github) for x in expr.split("=="))
        return left == right
    expr = expr.strip()
    if expr.startswith("'"):
        return expr.strip("'")
    assert re.fullmatch(r"github(\.\w+)+", expr), f"an expression this test does not read: {expr}"
    value = github
    for key in expr.split(".")[1:]:
        value = value.get(key) if isinstance(value, dict) else None
    return value


def _concurrency(block: dict, github: dict) -> tuple[str, bool]:
    """(the group, whether it cancels the run in progress there) of a run, as GitHub evaluates the block."""
    group = re.sub(r"\$\{\{(.*?)\}\}", lambda m: str(_value(m.group(1), github) or ""), str(block["group"]))
    cancel = block.get("cancel-in-progress", False)
    if isinstance(cancel, str):
        cancel = bool(_value(cancel.strip().removeprefix("${{").removesuffix("}}"), github))
    return group, cancel


def _pr_run(run_id: int, number: int, action: str) -> dict:
    return {"event_name": "pull_request", "run_id": run_id, "ref": f"refs/pull/{number}/merge",
            "event": {"action": action, "pull_request": {"number": number}}}


def _push_run(run_id: int, ref: str) -> dict:
    return {"event_name": "push", "run_id": run_id, "ref": ref, "event": {}}


def concurrency_faults(block: dict) -> list[str]:
    """What the block gets wrong: a replaced head's run left going, or a run cancelled that must keep its result."""
    opened, pushed, reopened, other = (_concurrency(block, _pr_run(i, number, action)) for i, (number, action) in
                                       enumerate([(7, "opened"), (7, "synchronize"), (7, "reopened"),
                                                  (8, "synchronize")], 1))
    found = []
    if pushed != (opened[0], True):
        found.append("a push to a pull request leaves the replaced head's run going")
    if other[0] == pushed[0]:
        found.append("two pull requests share a group")
    if reopened[0] == pushed[0] and reopened[1]:
        found.append("a pull request reopened on the same head cancels that head's own run")
    for name, ref in (("main", "refs/heads/main"), ("a tag", "refs/tags/v1.2.3")):
        groups = [_concurrency(block, _push_run(i, ref))[0] for i in (5, 6)]
        if groups[0] == groups[1]:   # a shared group cancels a queued run, cancel-in-progress or not
            found.append(f"two runs of {name} share a group")
        if set(groups) & {opened[0], pushed[0], other[0]}:
            found.append(f"a run of {name} shares a pull request's group")
    return found


def test_a_push_cancels_the_replaced_heads_run_and_never_one_of_main_or_a_tag():
    data = yaml.safe_load((WORKFLOWS / "ci.yml").read_text(encoding="utf-8"))
    assert concurrency_faults(data["concurrency"]) == []
    assert not [j for j, spec in data["jobs"].items() if "concurrency" in spec]   # no job with a rule of its own


@pytest.mark.parametrize("group, cancel, fault", [
    ("ci-${{ github.ref }}", True, "two runs of main share a group"),
    ("ci-${{ github.ref }}", "${{ github.event_name == 'pull_request' }}", "two runs of a tag share a group"),
    ("ci-${{ github.run_id }}", True, "a push to a pull request leaves the replaced head's run going"),
    ("ci-${{ github.event.pull_request.number || github.run_id }}", False,
     "a push to a pull request leaves the replaced head's run going"),
    ("ci-${{ github.event.pull_request.number || github.run_id }}", True,
     "a pull request reopened on the same head cancels that head's own run"),
    ("ci-${{ github.event_name }}", True, "two pull requests share a group"),
    ("ci", True, "a run of main shares a pull request's group"),
])
def test_a_concurrency_block_that_cancels_too_much_or_nothing_is_named(group, cancel, fault):
    assert fault in concurrency_faults({"group": group, "cancel-in-progress": cancel})
