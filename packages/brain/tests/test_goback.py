"""brain update --to vX.Y.Z (brain.goback, wi-brain-init-slot-rollback): this machine's engine back to a version it
kept. The slots and the link are real, in each test's own BRAIN_HOME; the engines in them are a fake runner's answers,
and so is git."""

import json
import subprocess
from pathlib import Path

import pytest

from brain import cli, goback, slots, update

GREEN = "records: 0 DDR, 0 SR, 0 AR; 0 error(s), 0 warning(s)\n$ research_graph check\ngraph-check OK\n"
STALE = GREEN + "render claude: 1 differs, 22 same\nbrain render: 1 file(s) not current: brain render --write\n"


def _slot(home: Path, version: str, holds: str | None = None) -> Path:
    folder = home / "venvs" / f"v{version}"
    for f in (slots.python_of(folder), slots.launcher_of(folder)):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x")
    site = folder / ("Lib/site-packages" if slots.WINDOWS else "lib/python3.12/site-packages")
    (site / f"brain-{holds or version}.dist-info").mkdir(parents=True)
    return folder


def _config(root: Path, **engine) -> None:
    (root / "config.json").write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"}, "engine": engine}, indent=2),
                                      encoding="utf-8")


@pytest.fixture
def machine(brain_home, tmp_path, monkeypatch):
    """0.3.0 runs; 0.2.9 and 0.2.8 are kept; Ada's brain pins v0.3.0 and declares no installer."""
    for v in ("0.2.8", "0.2.9", "0.3.0"):
        _slot(brain_home, v)
    slots.make_link(brain_home / "venvs" / "v0.3.0", brain_home / "venv")
    root = tmp_path / "ada-brain"
    root.mkdir()
    _config(root, pin="v0.3.0")
    monkeypatch.setenv("BRAIN_CONFIG", str(root / "config.json"))
    monkeypatch.delenv("CLAUDECODE", raising=False)
    return root


def _runner(ran=None, *, check=(0, GREEN), now=(0, GREEN), files=(), dirty="", smoke=0, watch=0, sync=0):
    """``check``: brain check under the version gone to; ``now``: under the running one; ``files``: what brain migrate
    --plan lists; ``smoke``, ``watch``: the exit code of brain --version before and after the switch."""
    def run(cmd, **kw):
        args = [str(c) for c in cmd]
        if ran is not None:
            ran.append(args)
        said = lambda rc, out="": subprocess.CompletedProcess(cmd, rc, out, "")   # noqa: E731
        if args[0] == "git":
            return said(0, dirty if "status" in args else "main\n")
        in_slot = next((p.name for p in Path(args[0]).parents if slots.SLOT_RE.match(p.name)), "")
        if "migrate" in args:
            return said(0, json.dumps({"files": list(files)}))
        if "check" in args:
            return said(*(check if in_slot else now))
        if "--version" in args:
            version = in_slot or slots.active().name
            return said(smoke if in_slot else watch, f"brain {version[1:]}\n")
        return said(sync if "sync" in args else 0)
    return run


# --- which versions -------------------------------------------------------------------------------------------------


def test_the_versions_kept_newest_first_without_the_active_one(machine, brain_home):
    assert [t for t, _ in goback.kept()] == ["v0.2.9", "v0.2.8"]


def test_a_slot_that_holds_another_engine_than_its_name_is_not_offered(machine, brain_home):
    _slot(brain_home, "0.2.7", holds="0.3.0")      # an installer installed in place
    (brain_home / "venvs" / "notes").mkdir()
    assert [t for t, _ in goback.kept()] == ["v0.2.9", "v0.2.8"]


@pytest.mark.parametrize("to, why", [("v0.1.0", "is not kept on this machine (kept: v0.2.9, v0.2.8)"),
                                     ("yesterday", "is no version"), ("0.3.0", "is the version that runs")])
def test_a_version_not_there_is_refused_and_the_kept_ones_named(machine, to, why):
    p = goback.plan(machine, to, runner=_runner())
    assert why in p["blocked"] and goback.apply(p, _runner())[0] == 1
    assert slots.active().name == "v0.3.0"


# --- does it read this brain ----------------------------------------------------------------------------------------


def test_a_file_of_a_newer_format_refuses_the_way_back(machine):
    files = [{"file": "tui.json", "status": "newer", "why": "written by a newer brain (v 2, this engine knows v 1)"},
             {"file": "config.json", "status": "current", "why": ""}]
    p = goback.plan(machine, "v0.2.9", runner=_runner(files=files))
    assert p["unreadable"] == ["tui.json: written by a newer brain (v 2, this engine knows v 1)"]
    text = "\n".join(goback.lines(p))
    assert "cannot take over" in text and "tui.json" in text and "Nothing changed" in text


@pytest.mark.parametrize("said, why", [
    ("error: records/ddr/x.yaml: ddr: v2 is written by brain > 0.2.9, which reads v1: brain update\n", "x.yaml"),
    ("$ research_graph check\n1 store validation error(s):\nnode wi-x: unknown type 'Zork'\n== registry\nall\n",
     "node wi-x: unknown type 'Zork'")])
def test_an_error_only_the_older_version_finds_refuses_it(machine, said, why):
    p = goback.plan(machine, "v0.2.9", runner=_runner(check=(1, STALE + said)))
    assert len(p["unreadable"]) == 1 and why in p["unreadable"][0] and p["blocked"]


def test_a_newer_file_said_as_a_warning_alone_refuses_it_too(machine):
    said = GREEN + "warning: loops.yaml: v2 is written by brain > 0.2.9, which reads v1 (its loops are left unread)\n"
    assert goback.plan(machine, "v0.2.9", runner=_runner(check=(0, said)))["blocked"]


def test_an_error_both_versions_find_does_not_hold_the_way_back(machine):
    said = "error: loops.yaml: v9 is written by brain > {}, which reads v1\n"
    p = goback.plan(machine, "v0.2.9", runner=_runner(check=(1, said.format("0.2.9")), now=(1, said.format("0.3.0"))))
    assert p["blocked"] == "" and p["unreadable"] == []


def test_the_plugin_to_render_again_is_no_error(machine):
    ran = []
    assert goback.plan(machine, "v0.2.9", runner=_runner(ran, check=(1, STALE)))["blocked"] == ""
    assert sum("check" in a for a in ran) == 1      # the running engine is not asked for nothing


@pytest.mark.parametrize("check", [(1, "what this engine does not explain\n"), (127, "Traceback\n"), (2, "usage\n")])
def test_a_check_that_fails_unexplained_refuses_it(machine, check):
    assert goback.plan(machine, "v0.2.9", runner=_runner(check=check))["blocked"]


def test_a_version_that_cannot_say_what_it_reads_is_refused(machine):
    def run(cmd, **kw):
        if "migrate" in cmd:
            return subprocess.CompletedProcess(cmd, 2, "", "invalid choice: 'migrate'")
        return _runner()(cmd, **kw)
    assert "could not say which files it reads" in goback.plan(machine, "v0.2.9", runner=run)["unreadable"][0]


# --- the switch and the pin -----------------------------------------------------------------------------------------


def test_the_way_back_switches_the_link_then_moves_the_pin_and_syncs(machine):
    ran = []
    p = goback.plan(machine, "0.2.9", runner=_runner(ran))
    text = "\n".join(goback.lines(p))
    assert "nothing downloaded" in text and "engine.pin v0.3.0 -> v0.2.9" in text and "loses what" in text
    assert slots.active().name == "v0.3.0"          # the plan changed nothing
    code, out = goback.apply(p, _runner(ran))
    assert code == 0 and slots.active().name == "v0.2.9"
    assert json.loads((machine / "config.json").read_text(encoding="utf-8"))["engine"]["pin"] == "v0.2.9"
    assert any("commit" in a for a in ran)
    assert [a for a in ran if "status" not in a][-1][-1] == "sync"   # then git status names what it left
    assert not any("pip" in a for a in ran)
    assert "wait for the one that fixes" in out[-1]
    assert [t for t, _ in goback.kept()] == ["v0.3.0", "v0.2.8"]     # and forward again, with nothing lost
    assert goback.plan(machine, "v0.3.0", runner=_runner())["back"] is False


def test_a_gate_that_fails_switches_nothing(machine):
    code, out = goback.apply(goback.plan(machine, "v0.2.9", runner=_runner()), _runner(smoke=1))
    assert code == 1 and slots.active().name == "v0.3.0" and any("not switched" in x for x in out)


def test_a_version_that_does_not_answer_is_switched_away_from(machine):
    before = (machine / "config.json").read_bytes()
    code, out = goback.apply(goback.plan(machine, "v0.2.9", runner=_runner()), _runner(watch=1))
    assert code == 1 and slots.active().name == "v0.3.0" and out[-1].startswith("back ")
    assert (machine / "config.json").read_bytes() == before


def test_a_pin_that_could_not_follow_holds_the_whole_plan(machine):
    p = goback.plan(machine, "v0.2.9", runner=_runner(dirty=" M config.json\n"))
    assert "engine.pin cannot follow" in p["blocked"] and "not committed" in p["blocked"]


def test_a_brain_with_its_installer_moves_the_pin_by_a_pr(machine):
    _config(machine, pin="v0.3.0", installer="install.ps1")
    ran = []
    p = goback.plan(machine, "v0.2.9", runner=_runner(ran))
    assert p["pin"]["move"] == "pr" and "reviewed PR" in "\n".join(goback.lines(p))
    code, out = goback.apply(p, _runner(ran))
    assert code == 0 and any(x.startswith("to do ") for x in out) and not any(a[0] == "git" for a in ran)


# --- the command ----------------------------------------------------------------------------------------------------


def test_the_switch_is_the_owners_never_a_sessions(machine, monkeypatch, capsys):
    plan = goback.plan
    monkeypatch.setattr(goback, "plan", lambda root, to: plan(root, to, runner=_runner()))
    monkeypatch.setattr(goback, "apply", lambda p: (0, ["applied"]))
    assert cli.main(["--root", str(machine), "update", "--to", "v0.2.9", "--check"]) == 0
    assert "applied" not in capsys.readouterr().out
    assert cli.main(["--root", str(machine), "update", "--to", "v0.2.9", "--yes"]) == 0
    assert "applied" in capsys.readouterr().out
    monkeypatch.setenv("CLAUDECODE", "1")
    assert cli.main(["--root", str(machine), "update", "--to", "v0.2.9", "--yes"]) == 1
    assert "applied" not in capsys.readouterr().out
    monkeypatch.delenv("CLAUDECODE")
    said = []
    assert goback.main(machine, "v0.2.9", check_only=False, yes=False, as_json=False, ask=lambda q: "n",
                       out=said.append) == 0 and said[-1] == "nothing switched"


def test_the_plans_json_says_what_is_kept(machine, monkeypatch, capsys):
    plan = goback.plan
    monkeypatch.setattr(goback, "plan", lambda root, to: plan(root, to, runner=_runner()))
    assert cli.main(["--root", str(machine), "update", "--to", "v0.1.0", "--json"]) == 1
    p = json.loads(capsys.readouterr().out)
    assert p["kept"] == ["v0.2.9", "v0.2.8"] and p["blocked"] and p["slot"] is None


def test_brain_update_names_the_versions_kept(machine):
    p = {"installed": "0.3.0", "latest": "0.3.0", "tag": "v0.3.0", "repo": "ada/engine", "kept": ["v0.2.9"]}
    assert any("brain update --to v0.2.9" in line for line in update.lines(p))
