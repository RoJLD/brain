"""The toolchain probe (wi-brain-machine-tools-probe): each tool's version, the Claude CLI found as install.ps1 finds it
(config.json's hand declaration first, then the PATH, the desktop app's copy, its remote copy), in brain doctor's
status document and its text."""

from __future__ import annotations

import sys
import time

import pytest

from brain import probe, schema, tiers


@pytest.fixture
def box(tmp_path, monkeypatch):
    """A machine with nothing on the PATH, an empty LOCALAPPDATA and an empty ~/.claude."""
    data, home = tmp_path / "local", tmp_path / "home"
    data.mkdir(), home.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(data))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.setattr(probe.Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(probe, "_which", lambda name: None)
    monkeypatch.setattr(probe, "_system", lambda: "Windows")
    return data, home


def _desktop(data, *versions):
    for v in versions:
        exe = data / "Claude-Data" / "abc" / "claude-code" / v / "build1" / "claude.exe"
        exe.parent.mkdir(parents=True)
        exe.write_text("x", encoding="utf-8")


def _remote(home, *names):
    cli = home / ".claude" / "remote" / "ccd-cli"
    for n in names:
        (cli / n).mkdir(parents=True)
        (cli / n / "claude").write_text("x", encoding="utf-8")


def _declared(**claude):
    return {"hosts": {"box": {"tools": {"claude": claude}}}}


def test_without_a_declaration_the_path_comes_first_then_the_desktop_copy_then_the_remote_one(box, monkeypatch):
    data, home = box
    _desktop(data, "2.9.1", "2.10.0")
    _remote(home, "2.11.0")
    assert probe.probe_claude({}, "box") == {"found": True, "version": "2.10.0", "channel": "desktop",
                                             "declared": False}   # by number, not as text
    monkeypatch.setattr(probe, "_which", lambda name: "/bin/claude" if name == "claude" else None)
    monkeypatch.setattr(probe, "_run", lambda argv, timeout: (0, "2.1.400 (Claude Code)\n"))
    assert probe.probe_claude({}, "box")["channel"] == "path"
    assert probe.probe_claude({}, "box")["version"] == "2.1.400"


def test_the_remote_copy_is_named_without_its_build_id_and_a_download_in_progress_is_skipped(box):
    _, home = box
    _remote(home, "2.1.345-0cb6427fc088", "2.1.400.tmp", "2.1.30")
    assert probe.probe_claude({}, "box") == {"found": True, "version": "2.1.345", "channel": "desktop-remote",
                                             "declared": False}


def test_the_hand_declaration_wins_and_is_looked_for_only_where_it_points(box):
    data, home = box
    _desktop(data, "2.1.345", "2.10.1", "2.1.9")
    _remote(home, "2.10.0")
    # version 2.1 names 2.1.x, never 2.10: the newest 2.1.x of the desktop channel, though the remote one is newer
    assert probe.probe_claude(_declared(channel="desktop", version="2.1"), "box") == {
        "found": True, "version": "2.1.345", "channel": "desktop", "declared": True}
    # declared on the PATH, where there is none: not found, never the desktop copy instead
    assert probe.probe_claude(_declared(channel="path"), "box") == {
        "found": False, "version": None, "channel": "path", "declared": True}


def test_a_declared_file_wins_over_its_channel_and_a_missing_one_is_reported(box, monkeypatch, tmp_path):
    exe = tmp_path / "tools" / "claude.exe"
    exe.parent.mkdir()
    exe.write_text("x", encoding="utf-8")
    monkeypatch.setattr(probe, "_run", lambda argv, timeout: (0, "2.1.401 (Claude Code)"))
    assert probe.probe_claude(_declared(path=str(exe), channel="desktop"), "box") == {
        "found": True, "version": "2.1.401", "channel": "file", "declared": True}
    assert probe.probe_claude(_declared(path=str(tmp_path / "gone")), "box") == {
        "found": False, "version": None, "channel": "file", "declared": True}


@pytest.mark.parametrize("cfg", [_declared(channel="later-channel"), _declared(path="relative/claude"),
                                 {"hosts": {"other": {"tools": {"claude": {"channel": "path"}}}}},
                                 {"hosts": {"box": {"tools": "desktop"}}}, {"hosts": ["box"]}])
def test_a_declaration_this_engine_cannot_read_or_another_machines_leaves_its_own_lookup(box, cfg):
    """install.ps1 notes what it does not know and runs its own lookup: the probe takes the same lookup."""
    data, _ = box
    _desktop(data, "2.1.345")
    assert probe.probe_claude(cfg, "box") == {"found": True, "version": "2.1.345", "channel": "desktop",
                                              "declared": False}


def test_each_tool_gives_its_version_and_pythons_store_stub_is_passed_over(monkeypatch):
    on_path = {"node": "/n/node", "pnpm": "/n/pnpm.cmd", "python3": "/w/python3", "python": "/p/python",
               "pwsh": "/p/pwsh"}
    out = {"/n/node": (0, "v24.22.3"), "/n/pnpm.cmd": (0, "12.26.0"), "/w/python3": (9009, ""),
           "/p/python": (0, "Python 3.12.4"), "/p/pwsh": (0, "7.5.1")}
    monkeypatch.setattr(probe, "_which", on_path.get)
    monkeypatch.setattr(probe, "_system", lambda: "Linux")
    monkeypatch.setattr(probe, "_run", lambda argv, timeout: out[argv[0]])
    monkeypatch.setattr(probe, "probe_claude", lambda cfg=None, name=None, timeout=0: {"found": False})
    got = probe.probe_toolchain({}, "box")
    assert list(got) == list(probe.TOOLCHAIN)
    assert got["node"] == {"found": True, "version": "24.22.3"}
    assert got["python"] == {"found": True, "version": "3.12.4"}
    assert got["pwsh"] == {"found": True, "version": "7.5.1"}
    assert got["powershell"] == {"found": False, "version": None}   # Windows PowerShell: Windows only
    assert got["git"] == {"found": False, "version": None}


def test_the_toolchain_is_a_slow_probe_and_the_full_document_holds_it(monkeypatch):
    fast = {"cpu": lambda: {"model": "", "cores": 4, "avx2": None, "avx512": None},
            "memory": lambda: {"total_bytes": 1, "free_bytes": 1}, "gpus": lambda: [],
            "tools": lambda: {"python": "3.12"}, "docker": lambda: None, "kube": lambda: None,
            "encryption": lambda: None, "hardware": lambda: None}
    for k, f in fast.items():
        monkeypatch.setattr(probe, f"probe_{k}", f)
    monkeypatch.setattr(probe, "probe_disk", lambda roots=None: {"disks": [], "brain_home": None})
    chain = {"claude": {"found": True, "version": "2.1.345", "channel": "desktop", "declared": False},
             "node": {"found": True, "version": "24.22.3"}, "pwsh": {"found": False, "version": None}}
    monkeypatch.setattr(probe, "probe_toolchain", lambda cfg=None, name=None: chain)
    quick = probe.collect(quick=True)
    assert quick["brain"]["toolchain"] is None
    assert quick["brain"]["probes"]["toolchain"]["error"] == "skipped (--quick)"
    full = probe.collect()
    assert full["brain"]["toolchain"] == chain
    assert schema.validate("status", full, schema.STRICT) == ([], [])
    assert schema.validate("status", {**full, "brain": {**full["brain"], "toolchain": {"node": {"version": "1"}}}},
                           schema.STRICT)[0]   # found is required


def test_brain_doctors_line_names_each_tool_its_version_and_claudes_channel():
    cells = [tiers._toolchain_cell("claude", {"found": True, "version": "2.1.345", "channel": "desktop-remote",
                                              "declared": True}),
             tiers._toolchain_cell("node", {"found": True, "version": "24.22.3"}),
             tiers._toolchain_cell("pnpm", {"found": True, "version": None}),
             tiers._toolchain_cell("pwsh", {"found": False, "version": None}),
             tiers._toolchain_cell("claude", {"found": False, "channel": "path", "declared": True})]
    assert cells == ["claude 2.1.345 (declared desktop-remote)", "node 24.22.3", "pnpm (no version)", "pwsh absent",
                     "claude absent (declared path: nothing there)"]


def test_the_doctor_line_lists_the_tools_in_order_and_is_left_out_when_not_probed():
    tc = {"pwsh": {"found": False, "version": None}, "node": {"found": True, "version": "24.22.3"}, "later": {}}
    assert tiers._toolchain_line(tc) == ["toolchain node 24.22.3, pwsh absent"]
    assert tiers._toolchain_line(None) == []


@pytest.mark.parametrize("bad", ["v2.1", "latest", "2.", 2.1])
def test_a_declared_version_install_ps1_would_not_read_is_ignored_and_the_newest_copy_taken(box, bad):
    data, _ = box
    _desktop(data, "2.1.345", "2.10.1")
    assert probe.probe_claude(_declared(channel="desktop", version=bad), "box") == {
        "found": True, "version": "2.10.1", "channel": "desktop", "declared": True}


def test_the_config_home_and_an_upper_case_build_id_are_read_and_a_copy_this_user_cannot_run_is_not(
        box, monkeypatch, tmp_path):
    _, home = box
    copy = tmp_path / "conf" / "remote" / "ccd-cli" / "2.1.500-0CB6427FC088"
    copy.mkdir(parents=True)
    (copy / "claude").write_text("x", encoding="utf-8")
    _remote(home, "2.1.400")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "conf"))
    assert probe.probe_claude({}, "box")["version"] == "2.1.500"
    monkeypatch.setattr(probe, "_system", lambda: "Linux")
    monkeypatch.setattr(probe.os, "access", lambda path, mode: "2.1.500" not in str(path))
    assert probe.probe_claude({}, "box")["version"] == "2.1.400"


@pytest.mark.parametrize("answer,found,version", [((None, ""), True, None), ((0, "no version here"), True, None),
                                                  ((0, "v24.22.3\n"), True, "24.22.3"), ((1, "broken"), False, None)])
def test_a_tool_that_times_out_or_answers_garbage_is_there_without_a_version(monkeypatch, answer, found, version):
    """A timeout (exit None) or an answer with no x.y[.z] is there, its version unknown, never its text; one that ran
    and failed is not there."""
    monkeypatch.setattr(probe, "_which", lambda name: "/n/" + name if name == "node" else None)
    monkeypatch.setattr(probe, "_run", lambda argv, timeout: answer)
    assert probe._tool_version("node", 1.0) == {"found": found, "version": version}


def test_the_store_stub_alone_is_no_python_and_the_budget_holds_python3_then_python(monkeypatch):
    monkeypatch.setattr(probe, "_which", lambda name: "/w/python3" if name == "python3" else None)
    monkeypatch.setattr(probe, "_run", lambda argv, timeout: (9009, ""))
    assert probe._tool_version("python", 1.0) == {"found": False, "version": None}
    assert probe.TIMEOUTS["toolchain"] > 2 * (probe.TOOLCHAIN_RUN + probe.KILL_WAIT)   # python3 timing out, then python


def test_a_program_that_does_not_answer_is_killed_and_its_run_ends_on_time():
    t0 = time.monotonic()
    assert probe._run([sys.executable, "-c", "import time; time.sleep(30)"], 0.5) == (None, "")
    assert time.monotonic() - t0 < 0.5 + probe.KILL_WAIT + 2.0   # the interpreter's start, on a slow runner


def test_brain_doctors_root_config_holds_the_declaration_the_toolchain_reads(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(probe.config, "load", lambda root=None: seen.setdefault("root", root) and
                        type("C", (), {"data": {"hosts": {}}})())
    monkeypatch.setattr(probe, "probe_toolchain", lambda cfg=None, name=None: seen.update(cfg=cfg) or {})
    probe.collect(roots=[tmp_path], timeouts={k: 0.01 for k in probe.TIMEOUTS if k != "toolchain"})
    assert seen["root"] == tmp_path and seen["cfg"] == {"hosts": {}}
