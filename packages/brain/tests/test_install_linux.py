"""The installer's and the guide's defects found on a first Linux machine (wi-brain-install-linux-defects, 2026-12-08):
the Claude Code CLI the desktop app keeps under ~/.claude/remote/ccd-cli/<version> off the PATH, the guide's shallow
clone of a tag (no default branch for brain status) in a folder no registry names, and the Python versions the CI
matrix left out although they install."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
INSTALLER = ROOT / "packages" / "brain" / "installer" / "install.ps1"
GUIDE = ROOT / "docs" / "install.md"
CI = ROOT / ".github" / "workflows" / "ci.yml"
PS = shutil.which("powershell.exe") or shutil.which("pwsh")
needs_ps = pytest.mark.skipif(not PS, reason="no PowerShell to run install.ps1")


def _func(name: str) -> str:
    text = INSTALLER.read_text(encoding="utf-8-sig")
    return re.search(rf"^function {name}\b.*?^}}", text, re.S | re.M).group(0)


def _find(*dirs: Path) -> list[str]:
    listed = ",".join("'" + str(d).replace("'", "''") + "'" for d in dirs)
    script = (f"$ErrorActionPreference = 'Stop'\n{_func('Test-VersionOf')}\n{_func('Find-RemoteClaude')}\n"
              f"ConvertTo-Json -Compress @(Find-RemoteClaude @({listed}))\n")
    r = subprocess.run([PS, "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=120)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout.strip() or "[]")
    return [out] if isinstance(out, str) else list(out or [])


def _program(path: Path, mode: int = 0o755, mtime: int | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"#!/bin/sh\n")
    path.chmod(mode)
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


@needs_ps
def test_the_desktop_apps_remote_cli_is_found_the_newest_version_first(tmp_path):
    home = tmp_path / "home" / ".claude"
    cli = home / "remote" / "ccd-cli"
    _program(cli / "2.1.9")                          # the version is the program itself
    newest = _program(cli / "2.1.30" / "claude")     # or a folder holding claude: 2.1.30 > 2.1.9, not as text
    _program(cli / "2.1.31.partial")                 # a name that is no version is never taken
    (cli / "2.2.0").mkdir()                          # a version folder without the program is skipped
    _program(cli / "99999999999")                    # a number [int] cannot hold is no version: skipped, no error
    assert _find(home) == [str(newest)]


@needs_ps
def test_the_apps_own_names_with_a_build_id_are_versions(tmp_path):
    """A remote host, 2026-12-11 (wi-brain-installer-claude-cli-desktop): the app names each copy
    <version>-<build hex id>, the program itself; the installer refused every one and stopped at « Claude Code CLI not
    found »."""
    home = tmp_path / "home" / ".claude"
    cli = home / "remote" / "ccd-cli"
    _program(cli / "2.1.335-4bf1cf401f44")
    _program(cli / "2.1.341-6bd0a1ec9fd4")
    # two builds of one version: the newer file wins, here the one after the other in name and listing order
    _program(cli / "2.1.345-0cb6427fc088", mtime=1_900_000_000)
    newest = _program(cli / "2.1.345-1cb6427fc088", mtime=2_000_000_000)
    (cli / "2.1.350-5cb6427fc088").mkdir()                        # an empty version folder is skipped
    _program(cli / "2.1.351-partial")                             # a suffix that is no hex build id is no version
    _program(cli / "2.1.352-abc")                                 # nor one too short to be a build id
    _program(cli / "2.1.353-")
    assert _find(home) == [str(newest)]
    os.utime(cli / "2.1.345-0cb6427fc088", (2_100_000_000, 2_100_000_000))
    assert _find(home) == [str(cli / "2.1.345-0cb6427fc088")]           # the mtime decides, not the order


@needs_ps
@pytest.mark.skipif(os.name == "nt", reason="Windows has no execute bit to read")
def test_a_remote_cli_this_user_cannot_run_is_never_taken(tmp_path):
    home = tmp_path / "home" / ".claude"
    cli = home / "remote" / "ccd-cli"
    runnable = _program(cli / "2.1.341-6bd0a1ec9fd4")
    _program(cli / "2.1.345-0cb6427fc088", mode=0o644)                  # a copy cut short keeps no execute bit
    _program(cli / "2.1.346" / "claude", mode=0o644)                    # nor in a version folder
    assert _find(home) == [str(runnable)]
    (cli / "2.1.341-6bd0a1ec9fd4").chmod(0o644)
    assert _find(home) == []                                             # none runnable: nothing, no error


@needs_ps
def test_a_second_claude_folder_is_searched_and_none_found_is_empty(tmp_path):
    config, home = tmp_path / "config", tmp_path / "home" / ".claude"   # CLAUDE_CONFIG_DIR, then ~/.claude
    assert _find(config, home) == []                                     # no remote folder: nothing, no error
    only = _program(home / "remote" / "ccd-cli" / "1.0.0")
    assert _find(config, home) == [str(only)]
    assert _find(home, home) == [str(only)]                              # the same folder twice is read once


def test_the_installer_looks_for_the_remote_cli_after_the_path_and_the_desktop_app():
    text = INSTALLER.read_text(encoding="utf-8-sig")
    steps = [text.index("$declared = Get-DeclaredClaude $config (Get-MachineName)"),   # config.json's entry first
             text.index("$Claude = (Get-Command claude -ErrorAction SilentlyContinue).Source"),
             text.index("$Claude = Find-DesktopClaude $env:LOCALAPPDATA"),
             text.index("$Claude = Find-RemoteClaude @($home_claude, (Join-Path $HOME '.claude'))"),
             text.index("throw 'Claude Code CLI not found"),
             text.index('"cli      $Claude$cli_from"')]                         # the output names the CLI it took
    assert steps == sorted(steps)
    # each only when nothing found it before; config.json's entry only when -Claude is not passed (no earlier
    # assignment of $Claude: the parameter alone holds it there)
    assert "$Claude =" not in text[text.index("$claude_steps = "):steps[0]]
    for step in steps[0:4]:
        guarded = text[:step].rstrip().splitlines()[-2:]
        assert guarded[-1].strip() == "if (-not $Claude) {" or guarded[0].strip() == "if (-not $Claude) {", guarded
    assert "~/.claude/remote/ccd-cli/" in text.split("#>")[0]           # the script's help says where it looks


def _clones(guide: str) -> list[str]:
    return [line for line in guide.splitlines() if re.match(r"\s*git clone\b", line) and "RoJLD/brain" in line]


def test_the_guide_clones_the_engine_on_its_default_branch_into_a_folder_named_brain():
    guide = GUIDE.read_text(encoding="utf-8")
    version = re.search(r'__version__ = "([^"]+)"', (ROOT / "packages/brain/src/brain/__init__.py").read_text(
        encoding="utf-8")).group(1)
    clones = _clones(guide)
    assert len(clones) == 2, clones                                      # Windows, then Linux
    for line in clones:
        assert "--depth" not in line and "--branch" not in line and "--single-branch" not in line, line
        assert re.search(r"""(?:\$HOME\\|~/)brain"?\s*(?:#|$)""", line), line
        # then the tag's installer (main may name a release not tagged yet), then back on the default branch
        block = guide[guide.index(line):].split("```")[0].splitlines()
        assert re.search(rf"switch --detach v{re.escape(version)}$", block[1]), block
        assert "install.ps1" in block[2] and "install.ps1" in block[3] and "-Apply" in block[3], block
        assert re.search(r"switch -$", block[4]), block
    assert "brain-engine" not in guide
    for line in guide.splitlines():                                     # the installer and the locks read from there
        if "packages" in line and ("installer" in line or "locks" in line) and ("$HOME" in line or "~/" in line):
            assert re.search(r"""(?:\$HOME\\|~/)brain[\\/]packages""", line), line


def _matrix(job: dict) -> list[str]:
    return list(((job.get("strategy") or {}).get("matrix") or {}).get("python-version") or [])


def test_every_python_the_engine_declares_is_in_a_ci_matrix_up_to_the_newest():
    yaml = pytest.importorskip("yaml")
    jobs = yaml.safe_load(CI.read_text(encoding="utf-8"))["jobs"]
    floor = re.search(r'requires-python = ">=3\.(\d+)"', (ROOT / "packages/brain/pyproject.toml").read_text(
        encoding="utf-8")).group(1)
    tested = sorted(int(v.split(".")[1]) for v in _matrix(jobs["test"]))
    assert tested == list(range(int(floor), tested[-1] + 1)) and tested[-1] >= 14, tested   # the floor up, no gap
    # brain-linux is a required check of main's branch protection by that exact name: a matrix would rename it
    # (« brain-linux (3.12) ») and the required check would never report; the newest Python has a job of its own
    assert "strategy" not in jobs["brain-linux"]

    def python_of(job: dict) -> str:
        return next(str(s["with"]["python-version"]) for s in job["steps"] if "setup-python" in str(s.get("uses")))

    assert python_of(jobs["brain-linux"]) == "3.12"
    nxt = jobs["brain-linux-next"]                    # the brain suite on Linux, where 3.14 was the system Python
    assert nxt["runs-on"].startswith("ubuntu") and python_of(nxt) == "3.14" and "strategy" not in nxt
    assert [s.get("run") for s in nxt["steps"]] == [s.get("run") for s in jobs["brain-linux"]["steps"]]
