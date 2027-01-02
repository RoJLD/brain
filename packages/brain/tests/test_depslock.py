"""The engine's dependencies locked by hash (wi-brain-dependency-lock, threat T27; brain.depslock).

The check (installer/deps_lock.py --check, the CI's supply-chain job) holds on this checkout and refuses each way a
dependency or an action escapes the lock; every path that installs the engine (install.ps1, brain update in place,
brain update into a slot) takes the lock by hash and refuses a locked release that has none."""

import io
import json
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.error import HTTPError

import pytest
from brain import depslock, slots, update

REPO = Path(__file__).resolve().parents[3]
INSTALLER = Path(__file__).resolve().parents[1] / "installer" / "install.ps1"
SCRIPT = Path(__file__).resolve().parents[1] / "installer" / "deps_lock.py"
PS = shutil.which("powershell.exe") or shutil.which("pwsh")
needs_ps = pytest.mark.skipif(not PS, reason="no PowerShell to run install.ps1")
H = "--hash=sha256:" + "a" * 64
SHA = "11d5960a326750d5838078e36cf38b85af677262"
NOW = 1_793_700_000.0


# --- this checkout ----------------------------------------------------------------------------------------------------

def test_this_checkout_locks_every_dependency_and_pins_every_action():
    """The catch-up test: T27's controls hold on the engine itself, by the script the CI runs (stdlib, no install)."""
    assert depslock.check(REPO) == []
    r = subprocess.run([sys.executable, "-I", str(SCRIPT), "--check"], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and r.stdout.startswith("ok "), r.stdout + r.stderr


def test_every_lock_is_hashed_for_every_platform_and_holds_the_build_backend():
    for group in depslock.GROUPS:
        entries, problems = depslock.parse((REPO / depslock.LOCKS / f"{group}.txt").read_text(encoding="utf-8"))
        assert not problems and entries, group
        names = {e["name"] for e in entries}
        assert {"pyyaml", "networkx", "setuptools", "tomli"} <= names, group   # --no-build-isolation needs setuptools
        assert any("python_full_version < '3.11'" in e["marker"] for e in entries if e["name"] == "tomli")
    ci = {e["name"] for e in depslock.parse((REPO / depslock.LOCKS / "ci.txt").read_text(encoding="utf-8"))[0]}
    assert {"pytest", "pytest-xdist", "pytest-cov", "ruff", "textual", "psutil", "colorama"} <= ci


# --- the workflows ----------------------------------------------------------------------------------------------------

def _wf(*lines: str) -> list[str]:
    return depslock.check_workflow("ci.yml", "\n".join(["permissions:", "  contents: read", "jobs:", "  t:",
                                                         "    steps:", *lines]))


def test_a_workflow_that_leaves_its_tokens_rights_to_the_default_is_refused():
    found = depslock.check_workflow("ci.yml", "jobs:\n  t:\n    permissions:\n      contents: read\n")
    assert found == ["ci.yml: no top-level permissions: (contents: read, then what a job needs)"]


def test_an_action_by_a_moving_tag_or_a_bare_sha_is_refused():
    assert _wf(f"      - uses: actions/checkout@{SHA} # v4.4.0", "      - uses: ./local-action",
               "      - uses: docker://alpine@sha256:" + "b" * 64) == []
    assert "not pinned by a full commit sha" in _wf("      - uses: actions/checkout@v4")[0]
    assert "not pinned by a full commit sha" in _wf("      - uses: actions/checkout@main # v4")[0]
    assert "not pinned by a full commit sha" in _wf(f"      - uses: actions/checkout@{SHA[:12]} # v4")[0]
    assert "names no tag in a comment" in _wf(f"      - uses: actions/checkout@{SHA}")[0]
    assert "by its digest" in _wf("      - uses: docker://alpine:3")[0]
    assert _wf("      # - uses: actions/checkout@v4") == []   # a comment is not a step


@pytest.mark.parametrize("line, why", [
    ("pip install pyyaml", "unlocked"),
    ("pip install -e .", "unlocked"),
    ('pip install -e ".[test]"', "unlocked"),
    ("python -m pip install -q ruff", "unlocked"),
    ("pip install -e . && pip install --no-deps -e packages/brain", "unlocked"),
    ("pip install --require-hashes -r requirements.txt", "outside packages/brain/locks"),
    ("pip install --require-hashes -r packages/brain/locks/ci.txt ruff", "beside the lock"),
    ("pip install --require-hashes -r packages/brain/locks/ci.txt --index-url https://example.org", "moves the index"),
    ("pip install --no-deps pyyaml", "--no-deps with pyyaml: only ., packages/brain"),
    ("pip install --no-deps ./dist/evil-1.0-py3-none-any.whl", "--no-deps with ./dist/evil"),
    ("pip install --no-deps /tmp/x", "--no-deps with /tmp/x"),
    ("pip install --require-hashes -r packages/brain/locks/../../../evil.txt", "outside packages/brain/locks"),
    ("pip install --require-hashes -r packages/brain/locks/sub/evil.txt", "outside packages/brain/locks"),
    ("pip install -r packages/brain/locks/ci.txt", "unlocked"),
])
def test_a_pip_install_outside_the_lock_is_refused(line, why):
    found = _wf(f"        run: {line}")
    assert found and why in found[-1], found


def test_a_locked_install_and_this_checkouts_own_distributions_pass():
    assert _wf("        run: |",
               "          pip install --require-hashes -r packages/brain/locks/ci.txt",
               "          pip install -q --no-deps --no-build-isolation -e . -e packages/brain",
               '          pip install --no-deps -e ".[test]" ./packages/brain/',
               "          python -m pip install --require-hashes -r packages/brain/locks/base.txt") == []


# --- the locks against the pyproject files ----------------------------------------------------------------------------

def _store(tmp_path, *, extra_dep=None, lock_edit=None):
    """A checkout's two pyproject files and its locks, from this checkout's, changed as the test says."""
    root = tmp_path / "engine"
    (root / "packages" / "brain").mkdir(parents=True)
    shutil.copy(REPO / "pyproject.toml", root / "pyproject.toml")
    brain = (REPO / "packages/brain/pyproject.toml").read_text(encoding="utf-8")
    if extra_dep:
        brain = brain.replace('dependencies = ["pyyaml>=6",', f'dependencies = ["{extra_dep}", "pyyaml>=6",', 1)
    (root / "packages/brain/pyproject.toml").write_text(brain, encoding="utf-8")
    shutil.copytree(REPO / depslock.LOCKS, root / depslock.LOCKS)
    if lock_edit:
        for group in depslock.GROUPS:
            f = root / depslock.LOCKS / f"{group}.txt"
            f.write_text(lock_edit(group, f.read_text(encoding="utf-8")), encoding="utf-8")
    return root


def test_a_dependency_added_without_a_refresh_is_refused(tmp_path):
    root = _store(tmp_path, extra_dep="requests>=2")
    found = depslock.check_locks(root)
    assert any("base.in is not the group's input" in f for f in found)
    assert any("base.txt: requests>=2: not in the lock (an unlocked dependency" in f for f in found)


def test_an_entry_unpinned_unhashed_or_redirected_is_refused():
    entries, problems = depslock.parse("\n".join([
        f"pyyaml==6.0.4 \\\n    {H}", "networkx>=3.2", "ruff==0.17.6", f"evil @ https://x.example/e.whl {H}",
        "--extra-index-url https://x.example/simple", f"tomli==2.5.0 ; python_full_version < '3.11' \\\n    {H}",
        f"psutil==7.2.2 --hash=md5:{'c' * 32}"]))
    assert [e["name"] for e in entries] == ["pyyaml", "tomli"] and entries[1]["marker"]
    assert "not pinned by ==: networkx>=3.2" in problems
    assert any(p.startswith("ruff==0.17.6: no sha256") for p in problems)
    assert any("evil" in p for p in problems) and any("--extra-index-url" in p for p in problems)
    assert any(p.startswith("psutil==7.2.2: no sha256") for p in problems)


def test_a_pin_outside_its_specifier_or_two_versions_of_a_package_are_refused(tmp_path):
    def edit(group, text):
        text = text.replace("pyyaml==6.0.4", "pyyaml==5.4.1")   # pyproject asks pyyaml>=6
        return text.replace("pytest==9.2.0", "pytest==9.1.0") if group == "ci" else text
    found = depslock.check_locks(_store(tmp_path, lock_edit=edit))
    if depslock._packaging():
        assert any("pyyaml>=6: the lock pins 5.4.1" in f for f in found), found
    found = depslock.check_locks(_store(tmp_path / "b", lock_edit=lambda g, t: t.replace(
        "psutil==7.2.2", "psutil==7.2.1") if g == "tui" else t))
    assert any(f.startswith("psutil has several versions: ci 7.2.2") and "tui 7.2.1" in f for f in found), found


def test_a_group_lost_is_refused(tmp_path):
    root = _store(tmp_path)
    (root / depslock.LOCKS / "lint.txt").unlink()
    assert any(f.startswith("lint.txt is missing") for f in depslock.check_locks(root))


# --- brain update: in place and into a slot ---------------------------------------------------------------------------

LOCK_FILES = {"base": f"pyyaml==6.0.4 \\\n    {H}\n", "tui": f"pyyaml==6.0.4 \\\n    {H}\ntextual==8.2.8 \\\n    {H}\n"}


def _reader(files):
    def read(repo, ref, groups):
        read.asked = (repo, ref, groups)
        if isinstance(files, Exception):
            raise files
        return None if files is None else {g: files[g] for g in groups}
    return read


def _tags(latest):
    return lambda repo: ["v0.2.2", latest]


def _plan(latest="v0.2.3", files=LOCK_FILES, status="verified"):
    info = update.check(fetch=_tags(latest), now=NOW, installed="0.2.2")
    verdict = {"status": status, "tag": latest, "signer": "ada", "commit": "c" * 40, "why": "", "source": ""}
    reader = _reader(files)
    p = update.plan(info, read_changelog=lambda *a: [], verify=lambda *a: verdict, read_lock=reader)
    return p, reader


@pytest.fixture
def venv(brain_home):
    scripts = brain_home / "venv" / ("Scripts" if update.WINDOWS else "bin")
    scripts.mkdir(parents=True)
    (scripts / ("python.exe" if update.WINDOWS else "python")).write_bytes(b"python")
    (scripts / "brain.exe").write_bytes(b"launcher v2")
    site = brain_home / "venv" / ("Lib/site-packages" if update.WINDOWS else "lib/python3.12/site-packages")
    (site / "textual-1.0.0.dist-info").mkdir(parents=True)
    return scripts


def test_update_reads_the_lock_at_the_verified_commit_and_installs_it_by_hash(venv):
    p, reader = _plan()
    assert reader.asked == ("RoJLD/brain", "c" * 40, ["base", "tui"]) and p["lock"]["status"] == "locked"
    assert "lock     dependencies by hash from packages/brain/locks at cccccccccccc (base, tui" in "\n".join(
        update.lines(p))
    ran, seen = [], {}

    def run(cmd, **kw):
        ran.append(cmd)
        if "-r" in cmd:
            seen[Path(cmd[-1]).name] = Path(cmd[-1]).read_text(encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    code, done = update.apply(p, runner=run)
    assert code == 0, done
    pip = [c[c.index("pip") + 1:] for c in ran]
    assert pip[0][-3:] == ["--require-hashes", "-r", pip[0][-1]] and Path(pip[0][-1]).name == "base.txt"
    assert Path(pip[1][-1]).name == "tui.txt" and seen == {"base.txt": LOCK_FILES["base"], "tui.txt": LOCK_FILES["tui"]}
    assert pip[2][3:5] == ["--no-deps", "--no-build-isolation"]
    assert pip[2][5:] == ["research-graph @ git+https://github.com/RoJLD/brain.git@v0.2.3",
                          "brain[tui] @ git+https://github.com/RoJLD/brain.git@v0.2.3#subdirectory=packages/brain"]
    assert pip[3] == ["check"] and len(ran) == 4
    assert not Path(ran[0][-1]).exists()   # the lock files' temporary folder is gone

    failed = update.apply(p, runner=lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1 if "check" in cmd else 0,
                                                                                    "brain 0.2.3 requires x", ""))
    assert failed[0] == 1 and failed[1][0].startswith("pip check failed with exit code 1")


def test_a_tag_before_the_lock_installs_as_before_said_unlocked(venv):
    p, _ = _plan(files=None)
    assert p["lock"]["status"] == "unlocked" and p["spec"] and not p["blocked"]
    assert "lock     unlocked: v0.2.3 predates the dependency lock" in "\n".join(update.lines(p))
    ran = []
    update.apply(p, runner=lambda cmd, **kw: ran.append(cmd) or subprocess.CompletedProcess(cmd, 0, "", ""))
    assert ran == [[p["python"], "-m", "pip", "install", "--quiet", "--disable-pip-version-check", p["spec"]]]


@pytest.mark.parametrize("files, why", [(None, "v0.9.0 carries no dependency lock"),
                                        (depslock.Unreadable("HTTP 500"), "could not be read (HTTP 500)")])
def test_a_locked_release_without_its_lock_is_refused_whatever_verify_tags_says(venv, files, why):
    for status in ("verified", "unsigned"):
        p, _ = _plan(latest="v0.9.0", files=files, status=status)
        assert p["spec"] is None and p["blocked"].startswith("refused: ") and why in p["blocked"], p["blocked"]
        assert p["pin"] is None
        assert update.apply(p, runner=lambda *a, **k: pytest.fail("no pip"))[0] == 1


def test_a_release_before_an_extra_installs_without_it_and_the_plan_says_so(venv):
    (next((venv.parent).rglob("site-packages")) / "pyte-0.8.2.dist-info").mkdir()

    def opener(url, timeout):
        group = url.rsplit("/", 1)[1].removesuffix(".txt")
        if group not in LOCK_FILES:
            raise HTTPError(url, 404, "Not Found", None, None)
        return io.BytesIO(LOCK_FILES[group].encode())
    info = update.check(fetch=_tags("v0.14.0"), now=NOW, installed="0.2.2")
    verdict = {"status": "verified", "tag": "v0.14.0", "signer": "ada", "commit": "c" * 40, "why": "", "source": ""}
    p = update.plan(info, read_changelog=lambda *a: [], verify=lambda *a: verdict,
                    read_lock=lambda repo, ref, groups: depslock.fetch(repo, ref, groups, opener))
    assert p["lock"]["status"] == "locked" and p["lock"]["groups"] == ["base", "tui"] and p["extras"] == ["tui"]
    assert p["spec"].startswith("brain[tui] @") and "without terminal" in update.lock_line(p["lock"])
    with pytest.raises(depslock.Missing):   # tui came with the lock: its absence refuses the install still
        depslock.fetch("a/b", "v1", ["base", "lint"], opener)


def test_an_unverified_tag_reads_its_lock_at_the_tag(venv):
    _, reader = _plan(status="unsigned")
    assert reader.asked[1] == "v0.2.3"


def test_a_slot_installs_the_lock_then_the_engine_and_names_a_failed_step(tmp_path):
    base = tmp_path / "base-python"
    base.write_bytes(b"base")
    dest = tmp_path / "venvs" / "v0.9.0"
    ran = []

    def run(cmd, **kw):
        ran.append([str(c) for c in cmd])
        if cmd[1:3] == ["-m", "venv"]:
            py = slots.python_of(Path(cmd[3]))
            py.parent.mkdir(parents=True)
            py.write_bytes(b"python")
            site = Path(cmd[3]) / ("Lib/site-packages" if slots.WINDOWS else "lib/python3.12/site-packages")
            (site / "pip").mkdir(parents=True)
        return subprocess.CompletedProcess(cmd, 1 if "--no-deps" in cmd else 0, "", "no network")

    def steps(py):
        return depslock.steps(str(py), ["base.txt"], ["research-graph @ x", "brain @ y"])
    said = slots.create(dest, base, "brain @ y", run, install=steps)
    assert [c[3:5] for c in ran[1:]] == [["install", "--quiet"], ["install", "--quiet"]]
    assert said[0].startswith("pip install --quiet --disable-pip-version-check --no-deps --no-build-isolation") \
        and "failed with exit code 1" in said[0]


# --- install.ps1, run alone -------------------------------------------------------------------------------------------

def _func(text: str, name: str) -> str:
    import re
    return re.search(rf"^function {name}\b.*?^}}", text, re.S | re.M).group(0)


def _engine_repo(tmp_path) -> Path:
    """A local engine repo: v0.8.0 with no lock, v0.9.0 with one, v0.9.1 without (a locked release that lost it)."""
    repo = tmp_path / "engine"
    repo.mkdir()

    def git(*args):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, timeout=60)
    git("init", "-q")
    git("config", "user.email", "ada@example.org")
    git("config", "user.name", "Ada")
    (repo / "README.md").write_text("engine\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "0.8.0")
    git("tag", "v0.8.0")
    locks = repo / "packages" / "brain" / "locks"
    locks.mkdir(parents=True)
    for g, text in LOCK_FILES.items():
        (locks / f"{g}.txt").write_text(text, encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "0.9.0")
    git("tag", "v0.9.0")
    git("rm", "-rq", "packages")
    git("commit", "-qm", "0.9.1")
    git("tag", "v0.9.1")
    return repo


@needs_ps
def test_the_installer_fetches_the_pins_lock_and_refuses_a_locked_release_without_it(tmp_path):
    text = INSTALLER.read_text(encoding="utf-8-sig")
    repo = _engine_repo(tmp_path)
    commit = subprocess.run(["git", "-C", str(repo), "rev-parse", "v0.9.0^{commit}"], capture_output=True, timeout=60,
                            text=True).stdout.strip()
    funcs = "\n".join(_func(text, n) for n in ("Test-LockRequired", "Get-PinLock"))
    url = repo.as_uri()
    script = ("$ErrorActionPreference = 'Stop'\n$locked_since = [version]'0.9.0'\n" + funcs + "\n"
              f"foreach ($t in @(@('v0.8.0', ''), @('v0.9.0', ''), @('v0.9.0', '{commit}'), @('v0.9.0', '{'d' * 40}'),"
              f" @('v0.9.1', ''), @('v0.9.9', ''))) {{\n"
              f"  $r = Get-PinLock '{url}' $t[0] $t[1]\n"
              "  $files = if ($r.dir) { (Get-ChildItem $r.dir -Name | Sort-Object) -join ',' } else { '' }\n"
              "  [pscustomobject]@{ tag = $t[0]; status = $r.status; files = $files; why = $r.why } | ConvertTo-Json -Compress\n"
              "  if ($r.dir) { Remove-Item -LiteralPath $r.dir -Recurse -Force }\n}\n")
    r = subprocess.run([PS, "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=300)
    assert r.returncode == 0, r.stderr
    got = [json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]
    assert [g["status"] for g in got] == ["unlocked", "locked", "locked", "refused", "refused", "refused"], got
    assert got[1]["files"] == "base.txt,tui.txt"
    assert "the tag moved" in got[3]["why"]
    assert "v0.9.1 carries no dependency lock" in got[4]["why"]
    assert "git fetch v0.9.9 failed" in got[5]["why"]   # no such tag: a locked release that cannot be read


@needs_ps
def test_the_installer_installs_the_lock_by_hash_then_the_engine_with_no_deps(tmp_path):
    text = INSTALLER.read_text(encoding="utf-8-sig")
    locks = tmp_path / "locks"
    locks.mkdir()
    for g, body in LOCK_FILES.items():
        (locks / f"{g}.txt").write_text(body, encoding="utf-8")
    funcs = "\n".join(_func(text, n) for n in ("Get-LockGroups", "Install-Brain"))
    spec = "brain[tui] @ git+https://github.com/ada/engine.git@v0.9.0#subdirectory=packages/brain"
    script = ("$ErrorActionPreference = 'Stop'\n"
              "$global:calls = @()\n"   # pip check's output is kept by Install-Brain: each call logged instead
              "function Fake-Python { $global:calls += \"PY $($args -join ' ')\"; $global:LASTEXITCODE = 0 }\n"
              "$venv_python = 'Fake-Python'\n$engine_repo = 'ada/engine'\n$engine_pin = 'v0.9.0'\n"
              f"$pin_lock = [pscustomobject]@{{ status = 'locked'; dir = '{locks}' }}\n{funcs}\n"
              f"Install-Brain '{spec}'\n"
              "$pin_lock = [pscustomobject]@{ status = 'unlocked'; dir = '' }\nInstall-Brain 'brain @ x'\n"
              "$global:calls\n")
    r = subprocess.run([PS, "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=120)
    assert r.returncode == 0, r.stderr
    said = [ln for ln in r.stdout.splitlines() if ln.startswith("PY ")]
    assert said[0].endswith(f"--require-hashes -r {locks / 'base.txt'}")
    assert said[1].endswith(f"--require-hashes -r {locks / 'tui.txt'}")
    assert said[2] == ("PY -m pip install --quiet --disable-pip-version-check --no-deps --no-build-isolation "
                       f"research-graph @ git+https://github.com/ada/engine.git@v0.9.0 {spec}")
    assert said[3] == "PY -m pip check"
    assert said[4] == "PY -m pip install --quiet --disable-pip-version-check brain @ x" and len(said) == 5


def test_the_installer_refuses_before_any_venv_and_locks_at_the_verified_commit():
    """The command step: the lock read after the signature (at the commit it verified), a refusal thrown on -Apply
    before the venv is made, whatever engine.verify_tags says; -Engine said unlocked."""
    text = INSTALLER.read_text(encoding="utf-8-sig")
    step = text[text.index("if (-not $SkipCommand) {"):text.index("$cut = (Test-Path $venv_python)")]
    lock = step[step.index("$pin_lock = $null"):]
    assert "$sig.status -eq 'verified') { $sig.commit }" in lock and "verify_tags" not in lock
    assert "if ($Apply) { throw" in lock and "-Engine installs what it names" in lock
    assert "$locked_since = [version]'0.9.0'" in text and depslock.LOCKED_SINCE == (0, 9, 0)


def test_a_rollback_leaves_out_every_extra_the_older_release_lacks():
    lacks = ("meaning", "terminal")

    def read(repo, ref, groups):
        for g in groups:
            if g in lacks:
                raise depslock.Missing(g, f"https://x/{g}.txt")
        return {g: LOCK_FILES["base"] for g in groups}
    got = update.lock("a/b", "v0.14.0", "v0.14.0", ["tui", *lacks], read)
    assert got["status"] == "locked" and got["groups"] == ["base", "tui"] and got["dropped"] == ["meaning", "terminal"]
