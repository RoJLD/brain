"""wi-brain-perf-budgets: the import graphs of brain's hot paths, read from ``python -X importtime`` in a fresh
process: a regression that brings a heavy module back into brain --version, a command's start or the guard hook
fails here, whatever the machine's speed (no wall clock). The bench (brain.perfbench) measures the time."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from brain import perfbench

HOOKS = Path(perfbench.__file__).resolve().parent / "adapters" / "claude" / "hooks"
# brain --version: the command line's skeleton, no command module, no config, no YAML (docs/performance.md)
VERSION_MODULES = {"brain", "brain.cli", "brain.nowindow", "brain.plugins", "brain.commands",
                   "brain.commands._registry"}
# what no hot path but its own command needs: the cockpit (TUI), the graph engine's networkx, Textual, psutil
HEAVY = ("brain.cockpit", "networkx", "textual", "psutil")
# the guard hook judges with brain.guards and its checks; every other brain module stays out (none of the commands)
# 37 on 2026-12-11: a new module on the hook's path is a decision, raise it knowingly. 43 on 2026-12-24: brain.stampguard and
# brain.stamppaths (the proofs of the brain's home), 8 ms of a shell call's 640 ms of processor, within the noise; the check's
# other two modules load only for a call that has to do with a proof. 37 on 2026-12-26 (wi-brain-guard-faster): brain.notes,
# brain.inventory and brain.privatecopy, with what they import, load where a check reads them
GUARD_MAX_BRAIN_MODULES = 37
GUARD_NEVER = ("brain.notes", "brain.inventory", "brain.privatecopy", "brain.fragmenttitles", "tarfile", "random", "brain.cli", "brain.commands", "brain.tidy", "brain.detail", "brain.queue", "research_graph.loader",
               *HEAVY)


PROBE = ("import atexit, json, runpy, sys\n"
         "out, script, *sys.argv = sys.argv[1:]\n"
         "atexit.register(lambda: open(out, 'w', encoding='utf-8').write(json.dumps(sorted(sys.modules))))\n"
         "sys.argv.insert(0, script)\n"
         "if script == '-': sys.exit(__import__('brain.cli', fromlist=['main']).main())\n"
         "runpy.run_path(script, run_name='__main__')\n")


def _imported(script: str, args: list[str], tmp_path: Path, stdin: str | None = None, flags=()) -> set[str]:
    """Every module in ``sys.modules`` when ``script`` (a file, or ``-`` for brain's console script) exits, run with
    ``args`` in a fresh interpreter (``flags`` before ``-c``, as -I): no wall clock, no -X importtime (brain.cli
    reconfigures stderr, which drops its lines)."""
    out = tmp_path / f"modules-{len(list(tmp_path.iterdir()))}.json"
    proc = subprocess.run([sys.executable, *flags, "-c", PROBE, str(out), script, *args], input=stdin,
                          capture_output=True, text=True, cwd=tmp_path, timeout=120)
    LAST[:] = [proc]
    return set(json.loads(out.read_text(encoding="utf-8")))


LAST: list = []   # the last probe's process, for a test that checks the command ran


def _brain(mods: set[str]) -> set[str]:
    return {m for m in mods if m == "brain" or m.startswith("brain.")}


def _hits(mods: set[str], names) -> set[str]:
    return {m for m in mods for n in names if m == n or m.startswith(n + ".")}


def test_brain_version_imports_the_skeleton_alone(tmp_path):
    mods = _imported("-", ["--version"], tmp_path)
    assert "brain.cli" in mods, "the probe did not run brain.cli"
    assert _brain(mods) <= VERSION_MODULES, sorted(_brain(mods) - VERSION_MODULES)
    assert not _hits(mods, ("yaml", "research_graph", *HEAVY)), sorted(_hits(mods, ("yaml", "research_graph", *HEAVY)))


def test_a_command_imports_its_own_module_alone(tmp_path):
    mods = _imported("-", ["item", "--help"], tmp_path)
    commands = {m for m in mods if m.startswith("brain.commands.") and not m.split(".")[-1].startswith("_")}
    assert commands == {"brain.commands.item"}, sorted(commands)
    assert not _hits(mods, HEAVY), sorted(_hits(mods, HEAVY))


@pytest.mark.parametrize("command", ["next", "queue"])
def test_the_hot_read_commands_leave_the_cockpit_out(command, tmp_path):
    mods = _imported("-", [command, "--help"], tmp_path)
    assert f"brain.commands.{command}" in mods
    assert not _hits(mods, HEAVY), sorted(_hits(mods, HEAVY))


@pytest.mark.parametrize("argv", [["item", "show", "wi-one"], ["next"], ["queue"]])
def test_the_hot_read_commands_run_without_the_tui(argv, store, tmp_path):
    """Their runs too, not only their parsers: the imports moved into handlers (detail, the cockpit) stay out."""
    mods = _imported("-", ["--root", str(store.parents[1]), *argv], tmp_path)
    assert LAST[0].returncode == 0, LAST[0].stderr[-2000:]   # the command ran to its end
    assert f"brain.commands.{argv[0]}" in mods and "research_graph.yamlio" in mods
    tui = ("brain.cockpit", "brain.detail", "textual", "psutil")
    assert not _hits(mods, tui), sorted(_hits(mods, tui))


@pytest.mark.parametrize("kind", ["shell", "edit"])
def test_the_guard_hook_imports_its_checks_and_no_command(kind, tmp_path):
    (tmp_path / "notes.txt").write_text("a\n", encoding="utf-8")
    tool = ({"tool_name": "Bash", "tool_input": {"command": "rm -f build/out.txt"}} if kind == "shell" else
            {"tool_name": "Edit", "tool_input": {"file_path": str(tmp_path / "notes.txt"), "old_string": "a",
                                                  "new_string": "b"}})
    payload = json.dumps({**tool, "cwd": str(tmp_path), "session_id": "perf-imports"})
    mods = _imported(str(HOOKS / "guard.py"), [kind], tmp_path, payload, flags=("-X", "utf8", "-I"))
    assert "brain.guards" in mods, "the probe did not run the guards"
    assert not _hits(mods, GUARD_NEVER), sorted(_hits(mods, GUARD_NEVER))
    assert len(_brain(mods)) <= GUARD_MAX_BRAIN_MODULES, sorted(_brain(mods))


# --- the bench itself (brain.perfbench) ---


def test_the_summary_and_the_budgets():
    assert perfbench.summary([10.0]) == {"n": 1, "p50": 10.0, "p95": 10.0, "max": 10.0}
    s = perfbench.summary([float(x) for x in range(1, 21)])
    assert (s["n"], s["p50"], s["max"]) == (20, 10.5, 20.0) and 19.0 <= s["p95"] <= 20.0
    assert perfbench.BUDGETS["guard-shell"] == perfbench.GUARD_MS == 100
    assert perfbench.BUDGETS["item-show"] == perfbench.READ_MS == 300


def test_the_cases_without_and_with_a_root(tmp_path):
    names = list(perfbench.cases(None, None, tmp_path))
    assert names == ["floor", "version", "help", "guard-prefilter", "guard-shell", "guard-edit", "sample-tick"]
    names = list(perfbench.cases(tmp_path, "wi-a", tmp_path))
    assert names[-5:] == ["item-show", "items", "next", "queue", "sample-tick"]
    argv, stdin = perfbench.cases(tmp_path, "wi-a", tmp_path)["item-show"]
    assert argv[-3:] == ["item", "show", "wi-a"] and stdin is None
    assert perfbench.cases(tmp_path, None, tmp_path)["items"][0][-1] == "items"   # items needs no --item
    assert perfbench.BUDGETS["items"] == perfbench.READ_MS
    assert perfbench.BUDGETS["sample-tick"] == 60_000 * 2 // 100   # 2 % of a core at one tick a minute (the ADR)
    assert json.loads(perfbench.cases(None, None, tmp_path)["guard-shell"][1])["tool_name"] == "Bash"


def test_a_short_run_reports_each_case_and_its_verdict(capsys):
    assert perfbench.main(["--runs", "1", "--case", "floor", "--case", "version", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)["rows"]
    assert [r["case"] for r in rows] == ["floor", "version"]
    version = rows[1]
    assert version["exit"] == 0 and version["budget"] == 300 and isinstance(version["ok"], bool)
    assert "budget" not in rows[0]
    assert perfbench.main(["--runs", "1", "--case", "floor"]) == 0
    assert "floor" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        perfbench.main(["--runs", "0"])


def test_a_case_whose_command_fails_never_passes_its_budget(tmp_path, capsys):
    """A fast failure is no measure: brain next at a folder with no store exits non-zero in milliseconds."""
    assert perfbench.main(["--runs", "1", "--root", str(tmp_path), "--case", "next", "--json", "--check"]) == 1
    (row,) = json.loads(capsys.readouterr().out)["rows"]
    assert row["exit"] != 0 and row["ok"] is False


def test_a_case_s_output_in_another_encoding_is_no_error(tmp_path, monkeypatch):
    """A command's output is read as UTF-8 with replacement: bytes the console's code page cannot decode (a French
    title under cp1252) never raise in the bench's reader threads."""
    import threading
    raised = []
    monkeypatch.setattr(threading, "excepthook", lambda args: raised.append(args.exc_type))
    ms, code = perfbench.run_once([sys.executable, "-c", "import sys; sys.stdout.buffer.write(bytes([0x90, 0xff]))"],
                                  None, dict(os.environ), tmp_path)
    assert code == 0 and ms > 0 and raised == []
