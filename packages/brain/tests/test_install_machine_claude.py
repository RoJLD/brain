"""The Claude Code CLI a machine declares in config.json hosts.<name>.tools.claude (wi-brain-machine-tools-claude,
ADR-2026-12-12-machine-tools-claude): install.ps1 reads it before its own lookup when -Claude is not passed; the schema
accepts the entry and refuses what it does not know. A remote host, 2026-12-11: the install stopped at « Claude Code CLI not
found » on a host that has only the desktop app's remote copy."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from brain import schema

ROOT = Path(__file__).resolve().parents[3]
INSTALLER = ROOT / "packages" / "brain" / "installer" / "install.ps1"
PS = shutil.which("powershell.exe") or shutil.which("pwsh")
needs_ps = pytest.mark.skipif(not PS, reason="no PowerShell to run install.ps1")
FUNCS = ("Test-VersionOf", "Find-RemoteClaude", "Find-DesktopClaude", "Get-MachineName", "Get-DeclaredClaude",
         "Resolve-DeclaredClaude")


def _funcs() -> str:
    text = INSTALLER.read_text(encoding="utf-8-sig")
    return "\n".join(re.search(rf"^function {f}\b.*?^}}", text, re.S | re.M).group(0) for f in FUNCS)


def _ps(body: str, env: dict | None = None) -> subprocess.CompletedProcess:
    script = f"$ErrorActionPreference = 'Stop'\n{_funcs()}\n{body}\n"
    return subprocess.run([PS, "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=120, env={**os.environ, **(env or {})})


def _q(s) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def _resolve(tmp_path, entry, machine="box1", dirs=(), local=None) -> dict:
    """{notes, cli, error} for config.json {hosts: {box1: {tools: {claude: entry}}}} on the machine named machine."""
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"hosts": {"box1": {"repos_root": "~/code", "tools": {"claude": entry}}}}),
                   encoding="utf-8")
    listed = ",".join(_q(d) for d in dirs) or "''"
    body = (f"$config = Get-Content -LiteralPath {_q(cfg)} -Raw -Encoding UTF8 | ConvertFrom-Json\n"
            f"$env:LOCALAPPDATA = {_q(local or tmp_path / 'nolocal')}\n"
            f"$d = Get-DeclaredClaude $config {_q(machine)}\n"
            "$out = [ordered]@{ declared = [bool]$d; notes = @(if ($d) { $d.notes }); cli = $null; error = $null }\n"
            f"if ($d) {{ try {{ $out.cli = Resolve-DeclaredClaude $d @({listed}) }} catch {{ $out.error = \"$_\" }} }}\n"
            "ConvertTo-Json -Compress $out\n")
    r = _ps(body)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip())


def _program(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"#!/bin/sh\n")
    path.chmod(0o755)
    return path


# --- the installer reads the entry ---

@needs_ps
def test_a_declared_path_is_the_cli(tmp_path):
    cli = _program(tmp_path / "bin" / "claude")
    out = _resolve(tmp_path, {"path": cli.as_posix()})
    assert out["cli"] == cli.as_posix() and out["notes"] == [] and out["error"] is None


@needs_ps
def test_a_declared_path_that_is_no_file_stops_with_the_reason(tmp_path):
    out = _resolve(tmp_path, {"path": (tmp_path / "gone" / "claude").as_posix()})
    assert out["cli"] is None
    assert "hosts.box1.tools.claude.path: no file at" in out["error"] and "-Claude" in out["error"]


@needs_ps
def test_channel_desktop_remote_takes_the_declared_version(tmp_path):
    """A remote host's case: several builds of the app's remote CLI; the entry picks the version, not the newest."""
    home = tmp_path / "home" / ".claude"
    cli = home / "remote" / "ccd-cli"
    want = _program(cli / "2.1.341-6bd0a1ec9fd4")
    _program(cli / "2.1.345-0cb6427fc088")
    _program(cli / "2.10.1")                                            # 2.1 names 2.1.x, never 2.10
    assert _resolve(tmp_path, {"channel": "desktop-remote", "version": "2.1.341"}, dirs=[home])["cli"] == str(want)
    newest = _resolve(tmp_path, {"channel": "desktop-remote", "version": "2.1"}, dirs=[home])
    assert newest["cli"] == str(cli / "2.1.345-0cb6427fc088")
    assert _resolve(tmp_path, {"channel": "desktop-remote"}, dirs=[home])["cli"] == str(cli / "2.10.1")


@needs_ps
def test_channel_desktop_remote_with_nothing_there_stops_with_the_reason(tmp_path):
    home = tmp_path / "home" / ".claude"
    _program(home / "remote" / "ccd-cli" / "2.1.345-0cb6427fc088")
    out = _resolve(tmp_path, {"channel": "desktop-remote", "version": "2.2"}, dirs=[home])
    assert out["cli"] is None and "no Claude Code CLI of version 2.2 in channel desktop-remote" in out["error"]


@needs_ps
def test_channel_desktop_takes_the_apps_copy_of_the_version(tmp_path):
    local = tmp_path / "local"
    base = local / "Claude-Data" / "claude_x" / "claude-code"
    old = _program(base / "2.1.300" / "b1" / "claude.exe")
    _program(base / "2.1.345" / "b2" / "claude.exe")
    _program(base / "partial" / "b3" / "claude.exe")                    # a folder that is no version is skipped
    assert _resolve(tmp_path, {"channel": "desktop", "version": "2.1.300"}, local=local)["cli"] == str(old)
    assert _resolve(tmp_path, {"channel": "desktop"}, local=local)["cli"] == str(base / "2.1.345" / "b2" / "claude.exe")


def test_nothing_declared_is_the_installers_own_lookup(tmp_path):
    """Absent: no hosts, no entry for this machine, no tools, no claude under tools: the lookup of before, unchanged."""
    if not PS:
        pytest.skip("no PowerShell to run install.ps1")
    for cfg in ({}, {"hosts": {}}, {"hosts": {"box2": {"tools": {"claude": {"channel": "path"}}}}},
                {"hosts": {"box1": {"repos_root": "~/code"}}}, {"hosts": {"box1": {"tools": {}}}}):
        r = _ps(f"$config = ConvertFrom-Json {_q(json.dumps(cfg))}\n"
                "ConvertTo-Json -Compress @{ none = ($null -eq (Get-DeclaredClaude $config 'box1')) }")
        assert r.returncode == 0, r.stderr
        assert json.loads(r.stdout)["none"], cfg
    r = _ps("ConvertTo-Json -Compress @{ none = ($null -eq (Get-DeclaredClaude $null 'box1')) }")
    assert json.loads(r.stdout)["none"]


@needs_ps
@pytest.mark.parametrize("entry, note", [
    ("desktop-remote", "tools.claude is no object"),
    ({"channel": "snap"}, "channel 'snap' is none this installer knows"),      # a later engine's channel
    ({"channel": 3}, "channel '3' is none this installer knows"),
    ({"path": "bin/claude"}, "path is not an absolute path or ~"),
    ({"version": "latest", "channel": "desktop-remote"}, "version 'latest' is not x, x.y or x.y.z"),
    ({"version": "2.1"}, "version is read only with channel desktop or desktop-remote"),
    ({"channel": "path", "version": "2.1"}, "version is read only with channel desktop or desktop-remote"),
    ({"pin": "2.1"}, "tools.claude.pin is no key this installer knows"),
])
def test_a_malformed_or_unknown_value_is_a_note_and_the_own_lookup_runs(tmp_path, entry, note):
    out = _resolve(tmp_path, entry)
    assert out["declared"] and any(note in n for n in out["notes"]), out
    if not (isinstance(entry, dict) and entry.get("channel") in ("path", "desktop-remote")):
        assert out["cli"] is None and out["error"] is None               # nothing read: the installer's lookup


@needs_ps
def test_path_wins_over_channel(tmp_path):
    cli = _program(tmp_path / "bin" / "claude")
    out = _resolve(tmp_path, {"path": cli.as_posix(), "channel": "desktop-remote"})
    assert out["cli"] == cli.as_posix() and any("path wins" in n for n in out["notes"])


@needs_ps
def test_a_tilde_path_is_the_home(tmp_path):
    home = tmp_path / "home"
    cli = _program(home / ".local" / "bin" / "claude")
    cfg = {"hosts": {"box1": {"tools": {"claude": {"path": "~/.local/bin/claude"}}}}}
    r = _ps(f"$HOME_ = {_q(home)}; Set-Variable -Name HOME -Value $HOME_ -Force -Scope Global\n"
            f"$d = Get-DeclaredClaude (ConvertFrom-Json {_q(json.dumps(cfg))}) 'box1'\n"
            "Resolve-DeclaredClaude $d @()")
    if r.returncode != 0 and "HOME" in r.stderr:   # $HOME is read-only on some hosts: the path rule alone
        pytest.skip("$HOME cannot be set here")
    assert r.returncode == 0, r.stderr
    assert Path(r.stdout.strip()) == cli


@needs_ps
@pytest.mark.parametrize("raw, name", [("BOX-07", "box-07"), ("My Box.local", "my-box-local"), ("--x--", "x"),
                                       ("a" * 50, "a" * 40)])
def test_the_machine_name_is_brains(raw, name):
    """The entry is the one brain.machine.name names: $BRAIN_MACHINE, else the host name, normalized the same way."""
    from brain import machine
    assert machine.normalize(raw) == name
    r = _ps("Get-MachineName", env={"BRAIN_MACHINE": raw})
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == name


# --- the schema ---

def _config_errors(hosts: dict) -> list[str]:
    return schema.schema_errors("config", {"v": 1, "identity": {"owner": "Ada"}, "hosts": hosts})


@pytest.mark.parametrize("entry, ok", [
    ({"channel": "desktop-remote"}, True), ({"channel": "desktop-remote", "version": "2.1.345"}, True),
    ({"channel": "path"}, True), ({"channel": "desktop", "version": "2"}, True),
    ({"path": "~/.local/bin/claude"}, True), ({"path": "C:/tools/claude.exe"}, True), ({}, True),
    ({"channel": "snap"}, False), ({"path": "bin/claude"}, False), ({"version": "latest"}, False),
    ({"pin": "2.1"}, False), ("desktop-remote", False),
])
def test_the_schema_accepts_the_entry_and_refuses_what_it_does_not_know(entry, ok):
    found = _config_errors({"box1": {"tools": {"claude": entry}}})
    assert (found == []) == ok, found


def test_another_tool_under_tools_is_refused_until_an_engine_knows_it():
    assert _config_errors({"box1": {"tools": {"node": {"version": "24"}}}})
    assert _config_errors({"box1": {"repos_root": "~/code"}}) == []   # absent: as before
