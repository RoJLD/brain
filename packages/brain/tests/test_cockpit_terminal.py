"""The cockpit's terminal side: the command blocks, the clipboard, the terminals, the drawer, the terminal it draws, the
themes, the icons' words, the text view for a screen reader and the French words (wi-brain-tui-command-blocks,
-embedded-terminal, -themes, -accessibility, -i18n)."""

import ast
import asyncio
import importlib
import inspect
import io
import json
import shlex
import string
import subprocess
import sys
import threading
import time
import types
from datetime import date
from pathlib import Path

import pytest
from rich.style import Style

from brain import (clipboard, cockpit, cockpitthemes, cockpitwords, commandblocks, detail, icons, paths, projects, ptyrun,
                   queue, resources_view, runstream, secretscan, terminals)

SRC = Path(cockpit.__file__).parent


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("BRAIN_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("BRAIN_LANG", raising=False)
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.setenv("TERM", "xterm-256color")
    cockpit._settings_cache.clear()
    yield tmp_path / "home"
    cockpit._settings_cache.clear()


def _action(tmp_path, steps, kind="apply", ref="ddr-x", **kw):
    return detail.Action(kind, kind.capitalize(), "demo", ref, tmp_path, steps=steps, **kw)


def _d(actions=(), sections=(), **kw):
    return {"panel": "queue", "id": "x", "title": "x", "sections": list(sections), "links": [], "actions": list(actions),
            "refused": "", **kw}


# --- the blocks ---

def test_a_block_holds_its_command_whole_its_folder_and_what_may_run_it(tmp_path):
    a = _action(tmp_path, [["brain", "config", "--note", "a b; c"], ["brain", "queue", "done", "ddr-x"]])
    (b,) = commandblocks.of(_d([a]))
    assert b.text == "brain config --note 'a b; c'" and b.cwd == str(tmp_path)   # not the step that marks it done
    assert b.origin == "brain" and b.runs and commandblocks.shown(b)[0] == "$ brain config --note 'a b; c'"
    (s,) = commandblocks.of(_d([_action(tmp_path, [["gh", "pr", "merge", "3"]])]))
    assert s.origin == "session" and not s.runs   # a session's own command: copied, never run from here
    for source in ("denial", "guard"):
        (g,) = commandblocks.of(_d([a], source=source))
        assert g.origin == "guard" and not g.runs   # a refused call: only an allowlist would let it run
    (i,) = commandblocks.of(_d([_action(tmp_path, [[r".\install.ps1", "-Apply"]])]))
    assert i.origin == "installer" and i.runs and i.shell == "powershell"


def test_what_is_copied_is_one_command_for_its_shell():
    words = ["brain", "config", "--note", "a; echo X $(echo Y) it's \u2019 `z`", ""]
    assert shlex.split(commandblocks.line_of(words, "sh")) == words
    assert commandblocks.line_of(words, "powershell") == (
        "brain config --note 'a; echo X $(echo Y) it''s \u2019\u2019 `z`' ''")
    assert commandblocks.line_of(["C:/a b/x.ps1", "-Apply"], "powershell") == "& 'C:/a b/x.ps1' -Apply"
    assert commandblocks.altered(words, "powershell") == "''" and commandblocks.altered(words, "sh") == ""
    for word, changed in (('Keep "fast --yes mode" on', True), ("C:\\a b\\", True), ("C:\\a\\", False), ("it's; $x", False)):
        assert bool(commandblocks.altered(["brain", word], "powershell")) is changed
        assert commandblocks.altered(["x.ps1", word], "powershell") == ""   # a script gets its words as they are
    if sys.platform != "win32":
        got = subprocess.run(["sh", "-c", commandblocks.line_of(["printf", "%s", words[3]], "sh")], capture_output=True, text=True)
        assert got.stdout == words[3]
    assert commandblocks.uncopied("brain x\nbrain y") == "" and "U+001B" in commandblocks.uncopied("brain \x1b[2J")


@pytest.mark.parametrize("guard", ["owner", ""])
def test_a_refused_call_from_the_queue_never_runs_by_any_key(home, tmp_path, guard):
    call = {"id": "perm-abc1", "call": "Bash(brain decision answer ddr-x 1)", "reason": "an account", "via": "auto", "guard": guard,
            "category": "accounts", "cwds": [], "branches": [], "first": "2026-11-01", "last": "2026-11-02T10:00", "count": 1, "sessions": []}
    e = queue._denial_entry(call, queue.Graph({}, {}), date(2026, 11, 2), "Ada")
    assert e["source"] == ("guard" if guard else "denial")
    (apply,) = [a for a in detail.queue_actions({**e, "title": "run `brain decision answer ddr-x 1`", "project": "demo"},
                                                projects.Project("demo", tmp_path)) if a.kind == "apply"]
    assert commandblocks.policy_of(apply) == "guard"

    async def check(app, pilot, fake):
        _show(app, _d([apply], source=e["source"]))
        await pilot.pause(0.1)
        assert "Apply" not in {b.binding.description for b in app.screen.active_bindings.values() if b.enabled}
        shown = app.screen
        await pilot.press("A")
        await pilot.pause(0.1)
        assert app.screen is shown
    _run(check)


def test_a_refusal_is_not_offered_and_one_queued_as_an_action_says_it_was_refused(home, tmp_path):
    from brain import tui_screens
    d = _d([_action(tmp_path, [["brain", "x"]], origin="guard"), _action(tmp_path, [["brain", "y"]], "done")], source="guard")
    assert "brain y" in tui_screens.detail_foot(d) and "brain x" not in tui_screens.detail_foot(d)
    said = detail.lines({**d, "sections": []})
    assert not [x for x in said if x.startswith("  Apply:")] and [x for x in said if x.startswith("  Done:")]
    e = {"id": "ddr-x", "kind": "action", "source": "ddr", "project": "demo", "title": "t"}
    ddr = {"id": "ddr-x", "status": "pending", "kind": "action", "question": "q", "guard": "guard-1",
           "command": "brain decision answer ddr-y 1"}
    (apply,) = [a for a in detail.queue_actions(e, projects.Project("demo", tmp_path), ddr) if a.kind == "apply"]
    assert commandblocks.why_not(apply) == "" and "a guard refused this call" in apply.plan[0]


def test_a_ddrs_command_shows_as_its_block_and_not_twice(tmp_path):
    ddr, _, _ = queue.add(tmp_path, kind="action", title="List", what="List them.", at="2026-11-02T10:00:00Z",
                          project="demo", command="brain alerts", cwd=".")
    d = detail.ddr(ddr["id"], projects.Project("demo", tmp_path))
    blocks = commandblocks.of(d)
    assert blocks[0].lines == ["brain alerts"] and blocks[0].origin == "brain"
    assert "Command" not in [h for h, _ in commandblocks.sections(d, blocks)]
    text = detail.lines(d)
    assert [x.strip() for x in text].count("$ brain alerts") == 1
    assert json.loads(detail.as_json(d))["blocks"][0]["policy"] == "confirm"


@pytest.mark.parametrize("text, found", [
    ("brain alerts --project demo: every open alert and its history", ["brain alerts --project demo"]),
    ("the narrow rules proposed: brain permissions grant perm-abc1 (a PR, never a direct write)",
     ["brain permissions grant perm-abc1"]),
    ("run `brain queue done X --note \"a b\"` then wait", ['brain queue done X --note "a b"']),
    ("brain decision answer <id> <option>", ["brain decision answer <id> <option>"]),
    ("brain brief prints the page", ["brain brief"]),
    ("the brain is quiet; no command", []),
])
def test_the_commands_a_sentence_quotes(text, found):
    assert commandblocks.quoted(text) == found


# --- the clipboard and the terminals ---

def test_the_desktop_s_tool_gets_the_text_on_its_input_and_never_over_ssh():
    assert clipboard.tool({"SSH_TTY": "x"}, "win32") is None
    assert clipboard.tool({}, "darwin") == ["pbcopy"] and clipboard.tool({}, "win32")[0] == "powershell"
    assert clipboard.tool({"DISPLAY": ":0"}, "linux", lambda n: n) == ["xclip", "-selection", "clipboard"]
    assert clipboard.tool({}, "linux", lambda n: n) is None
    seen = []

    def run(cmd, **kw):
        seen.append((cmd, kw["input"]))
        return subprocess.CompletedProcess(cmd, 0)
    if clipboard.tool({"WAYLAND_DISPLAY": "w"}, which=lambda n: n) == ["wl-copy"]:
        pass   # named only when it is installed: copy() asks shutil
    assert clipboard.copy("brain x", {"SSH_TTY": "x"}, run) == "" and seen == []


def test_which_terminal_opens_where():
    def plan(command=None, setting="auto", env=None, system="win32", which=lambda n: n):
        return terminals.plan("C:/a;b", command, setting, env=env or {}, system=system, which=which)
    assert plan() == ("wt", ["wt", "-w", "0", "new-tab", "-d", "C:/a\\;b"])   # wt cuts its line at each ;
    assert plan(["brain", "x"], which=lambda n: None)[1][-1] == "& 'brain' 'x'"
    assert plan(env={"SSH_CONNECTION": "1"}) == ("suspend", ["powershell", "-NoLogo"])
    assert plan(env={"DISPLAY": ":0"}, system="linux") == ("window", ["gnome-terminal", "--working-directory=C:/a;b"])
    assert plan(["brain"], env={"DISPLAY": ":0"}, system="linux", which=lambda n: n == "xterm")[1] == ["xterm", "-e", "brain"]
    assert plan(env={"SHELL": "/bin/zsh"}, system="linux") == ("suspend", ["/bin/zsh"])
    assert plan(["brain", "x y"], "kitty --directory {cwd} {command}")[1] == ["kitty", "--directory", "C:/a;b", "brain", "x y"]
    for bad in ("kitty", "{cwd} x", "kitty {cwd} a{command}"):
        with pytest.raises(ValueError):
            terminals.check(bad)
    with pytest.raises(ValueError):
        plan(["brain"], "kitty {cwd}")   # a template that opens a folder only


# --- a run: its lines as they come, its stop ---

def test_a_run_gives_its_lines_hides_secrets_and_stops_with_all_it_started(tmp_path):
    lines = []
    key = "-----BEGIN RSA PRIVATE " + "KEY-----"
    code = f"print('one', flush=True); print({key!r}); print('MIIabc'); print('two')"
    done = runstream.Run(lines.append)([sys.executable, "-c", code], cwd=str(tmp_path), timeout=30)
    assert done.returncode == 0 and lines[0] == "one" and set(lines[1:]) == {secretscan.DROPPED}
    lines.clear()
    run = runstream.Run(lambda line: (lines.append(line), run.stop()))
    t0 = time.monotonic()
    done = run([sys.executable, "-c", "import time; print('up', flush=True); time.sleep(60)"], cwd=str(tmp_path), timeout=50)
    assert lines == ["up"] and done.returncode != 0 and run.stopped and time.monotonic() - t0 < 30
    with pytest.raises(OSError):
        run([sys.executable, "-c", ""])   # stopped: its next command does not start


def test_a_command_with_its_own_terminal_is_logged_without_its_output(home, tmp_path):
    calls = []

    def runner(argv, **kw):
        calls.append(sorted(kw))
        return subprocess.CompletedProcess(argv, 0, "captured", "")
    a = _action(tmp_path, [["brain", "x"], ["brain", "queue", "done", "ddr-x"]])
    res = detail.run(a, a.steps, runner=runner, env={}, tty=True)
    assert calls[0] == ["cwd", "env"] and "capture_output" in calls[1]
    assert [r["output"] for r in res] == [detail.TTY_NOTE, "captured"]
    (log,) = paths.ledger_dir().glob("cockpit-*.jsonl")
    assert detail.TTY_NOTE in log.read_text(encoding="utf-8")


def test_the_windows_terminal_reads_to_the_end_and_lets_its_sockets_go(monkeypatch):
    """pywinpty sends a marker for an empty read: neither the end of the output nor something to draw."""
    steps, reads = [], ["a", "", "b0011Ignore", "0011Ignore", "c"]

    def read(size):
        if not reads:
            raise EOFError
        return reads.pop(0)

    def sock(name):
        return types.SimpleNamespace(close=lambda: steps.append(name))

    proc = types.SimpleNamespace(read=read, close=lambda force: steps.append("close"), fileobj=sock("file"),
                                 _server=sock("server"))
    spawn = types.SimpleNamespace(spawn=lambda *a, **k: steps.append("spawn") or proc)
    monkeypatch.setitem(sys.modules, "winpty", types.SimpleNamespace(PtyProcess=spawn))
    monkeypatch.setattr(ptyrun, "_take_ctrl_c", lambda: steps.append("ctrl+c"))
    pty = ptyrun.Windows(["x"], None, {}, 24, 80)
    assert list(iter(pty.read, b"")) == [b"a", b"b", b"c"]
    pty.close()
    assert steps == ["ctrl+c", "spawn", "close", "file", "server"]


def _pty_here():
    if sys.platform == "win32":
        pytest.importorskip("winpty")


def test_what_cannot_be_drawn_is_still_read_and_a_stop_is_never_lost(monkeypatch):
    chunks = [b"a", b"b"]

    class Fake:
        killed = False

        def __init__(self, *a):
            run.stop()   # asked while the terminal is being made

        def read(self):
            return chunks.pop(0) if chunks else b""

        def wait(self, timeout):
            return 1

        def kill(self):
            Fake.killed = True

        def resize(self, rows, columns):
            raise OSError("it has ended")

        def close(self):
            pass
    monkeypatch.setattr(ptyrun, "Windows", Fake)
    monkeypatch.setattr(ptyrun, "Posix", Fake)
    run = ptyrun.PtyRun(lambda line: None, lambda data: 1 / 0)
    assert run(["x"]).returncode == 1 and Fake.killed and chunks == []
    run.pty = Fake.__new__(Fake)
    run.resize(10, 20)


def test_a_terminal_made_while_the_stop_is_said_is_stopped(monkeypatch):
    killed = []
    run = ptyrun.PtyRun(lambda line: None, lambda data: None)
    monkeypatch.setattr(runstream.Run, "stop", lambda self: setattr(self, "pty", types.SimpleNamespace(kill=lambda: killed.append(1))))
    run.stop()
    assert killed == [1]


def test_a_stop_ends_the_command_and_its_terminal():
    _pty_here()
    run = ptyrun.PtyRun(lambda line: None, lambda data: b"up" in data and threading.Thread(target=run.stop).start())
    start = time.monotonic()
    assert run([sys.executable, "-c", "import time; print('up', flush=True); time.sleep(60)"]).returncode != 0
    assert time.monotonic() - start < 30


def test_a_command_gets_a_terminal_it_can_ask_in():
    _pty_here()
    seen, run = b"", None

    def got(data):
        nonlocal seen
        seen += data
        if b"name?" in seen and not got.sent:
            got.sent = True
            run.write("ada\r")
    got.sent = False
    run = ptyrun.PtyRun(lambda line: None, got)
    code = "import sys; n = input('name? '); print('tty', sys.stdin.isatty(), n.upper())"
    done = run([sys.executable, "-c", code], cwd=None, env=None)
    assert done.returncode == 0 and b"tty True ADA" in seen and done.stdout == ""
    assert ptyrun.key_bytes("ctrl+c", "\x03") == "\x03" and ptyrun.key_bytes("up", None) == "\x1b[A"
    assert ptyrun.key_bytes("a", "a") == "a" and ptyrun.key_bytes("f9", None) == ""


# --- the app ---

def _run(check, settings=None, size=(160, 48)):
    from test_tui import FakeCockpit, tui

    class Held(tui.CockpitApp):
        def _check_update(self):
            pass

        def _band_tick(self):
            pass

    async def go():
        fake = FakeCockpit()
        app = Held(fake, refresh=60, probe=60, settings=settings)
        async with app.run_test(size=size) as pilot:
            await pilot.pause(0.2)
            await check(app, pilot, fake)
    asyncio.run(go())


def _show(app, d):
    from brain.tui_screens import DetailScreen
    app.push_screen(DetailScreen(d))


def test_the_blocks_copy_open_a_terminal_and_run_through_the_confirmation(home, tmp_path, monkeypatch):
    from brain import tui_blocks, tui_screens
    copied, opened = [], []
    monkeypatch.setattr(tui_blocks.clipboard, "copy", lambda text: copied.append(text) or "x")
    monkeypatch.setattr(tui_blocks.terminals, "opened", lambda cwd, command=None, setting="auto": opened.append(
        (cwd, command, setting)) or ("wt", []))

    def run(a, steps, runner=None, env=None, tty=False):
        runner.on_line("half way")
        return [{"command": "brain x", "exit": 0, "seconds": 1, "output": "half way"} for _ in steps]
    monkeypatch.setattr(detail, "run", run)
    root = str(tmp_path)
    a = _action(tmp_path, [["brain", "x"], ["brain", "--root", root, "queue", "done", "ddr-x", "--note", "n"]])
    d = _d([a, _action(tmp_path, [["brain", "--root", root, "queue", "done", "ddr-x"]], "done")],
           [("How", ["brain queue"])])

    async def check(app, pilot, fake):
        _show(app, d)
        await pilot.pause(0.2)
        blocks = list(app.screen.query(tui_blocks.CommandBlock))
        assert [b.block.action for b in blocks] == ["apply", "done", ""]
        await pilot.press("c")
        await app.workers.wait_for_complete()
        assert copied == [blocks[0].block.text]
        await pilot.press("tab")
        blocks[2].focus()
        await pilot.press("c", "enter")   # quoted: copied, never run
        await app.workers.wait_for_complete()
        assert copied[-1] == "brain queue" and opened == [] and app.screen.d is d
        blocks[0].focus()
        await pilot.press("T")
        assert opened == [(root, None, "wt")]
        await pilot.press("enter")
        await pilot.pause(0.2)
        assert isinstance(app.screen, tui_screens.ConfirmScreen) and app.screen.query_one("#terminal")
        await pilot.press("t")   # a terminal of its own: the entry's id on its command line, never the command
        await pilot.pause(0.1)
        assert opened[-1][1][1:] == ["-m", "brain", "--root", root, "queue", "apply", "ddr-x", "--tty"]
        await pilot.press("A")
        await pilot.pause(0.2)
        await pilot.press("y")
        await pilot.pause(0.3)
        await app.workers.wait_for_complete()
        await pilot.pause(0.2)
        assert len(app.screen_stack) == 1 and app.query_one("#drawer").display
        assert app.runs[1].lines == ["half way", "ok in 1 s: brain x", "ok in 1 s: brain x"] and app.runs[1].state == "ok"
        await pilot.press("e")
        assert not app.query_one("#drawer").display
        await pilot.press("e")
        await pilot.pause(0.1)
        await pilot.press("c")
        await app.workers.wait_for_complete()
        assert copied[-1] == "half way\nok in 1 s: brain x\nok in 1 s: brain x"
    _run(check, {"terminal": "wt"})


def test_a_sessions_own_command_never_reaches_the_confirmation(home, tmp_path):
    a = _action(tmp_path, [["gh", "pr", "merge", "3"]])

    async def check(app, pilot, fake):
        _show(app, _d([a]))
        await pilot.pause(0.1)
        shown = app.screen
        await pilot.press("A")
        await pilot.pause(0.1)
        assert app.screen is shown
    _run(check)


@pytest.mark.parametrize("typing", ["off", "on"])
def test_the_drawer_draws_a_terminal_and_types_in_it_only_when_allowed(home, tmp_path, monkeypatch, typing):
    pytest.importorskip("pyte")
    _pty_here()
    monkeypatch.setattr(detail, "argv", lambda words, cwd: [sys.executable, "-c", "print('said', input('name? '))"])

    async def check(app, pilot, fake):
        a = _action(tmp_path, [["brain", "x"]])
        app._run_action(a, "cockpit")
        for _ in range(60):
            await pilot.pause(0.1)
            if "name?" in app.runs[1].screen.text():
                break
        assert app.focused is app.runs[1].screen   # the command that asks has the keys
        await pilot.press("a", "d", "a", "enter")
        if typing == "off":
            await pilot.pause(0.3)
            assert "ada" not in app.runs[1].screen.text() and app.runs[1].state == "running"
            app.runs[1].run.stop()
        for _ in range(60):
            await pilot.pause(0.1)
            if app.runs[1].state != "running":
                break
        assert ("said ada" in app.runs[1].screen.text()) == (typing == "on")
        assert app.runs[1].state == ("ok" if typing == "on" else "stopped")
        app.runs[1].screen.pty.write("late")       # it has ended: nothing to write to
        if typing == "on":                         # it ended under their fingers: the rest is no key of the cockpit's
            await pilot.press("s", "q", "x")
            assert app.query_one("#drawer").display and app.is_running and len(app.screen_stack) == 1
            await pilot.press("enter")
        await pilot.press("escape")                # and the keys are the drawer's again
        assert not app.query_one("#drawer").display
    _run(check, {"typing": "off"} if typing == "off" else {})   # on unless the settings say otherwise
    (log,) = paths.ledger_dir().glob("cockpit-*.jsonl")
    assert "ada" not in json.loads(log.read_text(encoding="utf-8").splitlines()[0])["output"]


def test_ctrl_bracket_gives_the_keys_to_the_drawer_and_leaving_asks_first(home, tmp_path, monkeypatch):
    pytest.importorskip("pyte")
    _pty_here()
    from brain.tui_blocks import Drawer, QuitScreen
    monkeypatch.setattr(detail, "argv", lambda words, cwd: [sys.executable, "-c", "input('name? ')"])

    async def until(pilot, what):
        for _ in range(100):
            if what():
                return
            await pilot.pause(0.1)
        raise AssertionError("waited in vain")

    async def check(app, pilot, fake):
        app._run_action(_action(tmp_path, [["brain", "x"]]), "cockpit")
        await until(pilot, lambda: "name?" in app.runs[1].screen.text() and app.focused is app.runs[1].screen)
        keys = {b.binding.description for b in app.screen.active_bindings.values()}
        assert "Keys back" in keys and not {"Stop", "Quit", "Hide"} & keys
        await pilot.press("ctrl+p")   # the command's, not the cockpit's palette
        assert len(app.screen_stack) == 1
        await pilot.press("ctrl+right_square_bracket")
        assert isinstance(app.focused, Drawer) and app.query_one("#drawer").display
        assert {"Stop", "Quit", "Hide", "Type"} <= {b.binding.description for b in app.screen.active_bindings.values()}
        await pilot.press("q")
        await pilot.pause(0.1)
        assert isinstance(app.screen, QuitScreen) and app.runs[1].state == "running"
        await pilot.press("n")
        await pilot.press("enter")
        assert app.focused is app.runs[1].screen
        await pilot.press("ctrl+right_square_bracket", "x")
        await until(pilot, lambda: app.runs[1].state == "stopped")
        app._run_action(_action(tmp_path, [["brain", "x"]]), "cockpit")
        await until(pilot, lambda: "name?" in app.runs[2].screen.text())
        await pilot.press("ctrl+right_square_bracket", "q", "y")
        assert app.runs[2].run.stopped
    _run(check)


def test_odd_output_is_drawn_as_it_can_be(home):
    pytest.importorskip("pyte")
    from brain import tui_terminal
    for name in ("bfightmagenta", "brightbrown", "default", "ff00aa", "nocolour"):
        Style(color=tui_terminal._colour(name))
    page = tui_terminal._screen()
    pyte = pytest.importorskip("pyte")
    pyte.ByteStream(page).feed(b"\x1b[105mA\x1b[?4mB")
    assert page.display[0].startswith("AB")
    page.resize(5, 40)   # said before the drawer gave its size: still there
    assert page.display[0].startswith("AB") and len(page.display) == 5
    pyte.ByteStream(page).feed(b"\r\n1\r\n2\r\n3\r\n4")
    page.resize(3, 40)   # no room: the first rows go to the history, the cursor stays on its own
    assert [x.strip() for x in page.display] == ["2", "3", "4"] and page.cursor.y == 2
    assert [row[0].data for row in page.history.top] == ["A", "1"]


def test_a_command_faster_than_the_screen_loses_nothing(home, tmp_path, monkeypatch):
    pytest.importorskip("pyte")

    async def check(app, pilot, fake):
        app.drawer_open("x", tty=True)
        app._drawer_bytes(1, b"name?")   # before the terminal is on screen
        await pilot.pause(0.3)
        assert app.runs[1].screen.size.height < 24 and "name?" in app.runs[1].screen.text()
        screen = app.runs[1].screen
        assert any("name?" in screen.render_line(y).text for y in range(screen.size.height))   # drawn, not only kept
    _run(check)


def test_no_way_to_run_opens_before_the_plan_has_passed(home, tmp_path, monkeypatch):
    from textual.widgets import Button

    from brain import tui_screens
    gate = threading.Event()

    def plan(a, steps, **kw):
        gate.wait(10)
        return [{"command": "brain plan", "exit": 1, "seconds": 0, "output": "no"}]
    monkeypatch.setattr(detail, "run", plan)
    a = _action(tmp_path, [["brain", "x"]], gated=True, preview=["brain", "plan"])

    async def check(app, pilot, fake):
        screen = tui_screens.ConfirmScreen(a, a.steps, terminal=True, cockpit_terminal=True)
        app.push_screen(screen)
        await pilot.pause(0.1)
        for _ in range(2):   # while the plan runs, then once it failed
            for name in ("run", "terminal", "cockpit"):
                assert screen.query_one(f"#{name}", Button).disabled
                screen.on_button_pressed(types.SimpleNamespace(button=types.SimpleNamespace(id=name))) if name != "run" else None
            await pilot.press("t", "d", "y")
            assert app.screen is screen
            gate.set()
            await app.workers.wait_for_complete()
            await pilot.pause(0.1)
    _run(check)


# --- the themes, the icons, the screen reader ---

def test_a_theme_is_checked_kept_and_shown_on_its_key(home, tmp_path):
    assert cockpitthemes.check(cockpitthemes.graph.load_yaml(cockpitthemes.TEMPLATE.read_text(encoding="utf-8")))
    for bad in ({"name": "x"}, {"name": "X", "primary": "#fff"}, {"name": "x", "primary": "url(x)"}, {"name": "x", "primary": "bleu"},
                {"name": "x", "primary": "#fff", "css": "*"}, {"v": 2, "name": "x", "primary": "#fff"}, []):
        with pytest.raises(cockpitthemes.ThemeError):
            cockpitthemes.check(bad)
    f = tmp_path / "t.yaml"
    f.write_text('name: dusk\nprimary: "#336699"\n', encoding="utf-8")
    with pytest.raises(cockpitthemes.ThemeError):
        cockpitthemes.add(str(f), taken=("dusk",))

    async def check(app, pilot, fake):
        assert "high-contrast" in app.available_themes and "dusk" not in app.available_themes
        app._import_theme(str(f))
        assert app.theme == "dusk" and (cockpitthemes.folder() / "dusk.yaml").is_file()
        await pilot.press("f6")
        assert app.theme == "high-contrast"
        await pilot.press("f7")   # none chosen: said
        assert app.theme == "high-contrast"
    _run(check, {"favourites": {"1": "high-contrast"}})
    assert [t["name"] for t in cockpitthemes.load()[0]] == ["high-contrast", "dusk"]
    (cockpitthemes.folder() / "broken.yaml").write_text("name: [", encoding="utf-8")
    assert len(cockpitthemes.load()[0]) == 2 and "broken.yaml" in cockpitthemes.load()[1][0]
    (cockpitthemes.folder() / "broken.yaml").write_text("name: one\nprimary: bleu\n", encoding="utf-8")
    assert "broken.yaml: primary: 'bleu'" in cockpitthemes.load()[1][0]


def test_the_new_settings_are_kept_and_a_wrong_one_is_not(home):
    given = {"terminal": "wt", "icons": "words", "typing": "on", "favourites": {"1": "nord"}}
    assert cockpit.save_state({"settings": given}) and cockpit.load_state()["settings"] == given
    from brain import settings
    assert settings.parse("icons", "words") == "words" and settings.parse("terminal", "") is None
    for key, value in (("icons", "emoji"), ("terminal", "rm"), ("typing", "maybe")):
        with pytest.raises(ValueError):
            settings.parse(key, value)
    assert settings.edited({"favourites": {"1": "a", "2": "b"}}, "favourites.1", None) == {"favourites": {"2": "b"}}
    cockpit.state_path().write_text(json.dumps({"v": 1, "settings": {"terminal": "rm -rf", "icons": 3}}), encoding="utf-8")
    cockpit._settings_cache.clear()
    assert cockpit.load_state()["settings"] == {}


def test_words_stand_in_for_the_glyphs_where_the_terminal_lacks_them(home, monkeypatch):
    assert icons.poor({"TERM": "linux"}) and not icons.poor({"TERM": "xterm"}, windows=False)
    assert icons.poor({}, windows=True, tty=True) and not icons.poor({}, windows=True, tty=False)
    assert not icons.poor({"WT_SESSION": "1"}, windows=True, tty=True)
    assert icons.icon("copy") == "⧉"
    monkeypatch.setenv("TERM", "linux")
    assert icons.icon("copy") == "copy"
    cockpit.save_state({"settings": {"icons": "glyphs"}})
    assert icons.icon("copy") == "⧉"


def test_a_level_is_a_sign_as_well_as_a_colour():
    assert set(resources_view.SIGNS) == {"warn", "critical"}


def test_the_text_view_adds_what_changed_and_nothing_for_an_age(home, monkeypatch):
    a = ["Queue (2: 2 action)", "  now  3 d  ddr-a: One", "", "Alerts (1 open)", "  P0 x down since 5 min"]
    b = ["Queue (2: 2 action)", "  now  4 d  ddr-a: One", "  now  0 d  ddr-b: Two", "", "Alerts (0 open)"]
    assert cockpit.changes(a, a) == []
    assert cockpit.changes(a, b) == ["Queue", "  new: now  0 d  ddr-b: Two", "Alerts", "  new: Alerts (0 open)",
                                     "  gone: Alerts (1 open)", "  gone: P0 x down since 5 min"]
    texts = iter([a, b])
    monkeypatch.setattr(cockpit, "render", lambda *x, **k: next(texts))
    monkeypatch.setattr(cockpit.time, "sleep", lambda s: None)

    class Cp:
        def refresh(self, probe):
            return {"queue"}

        def snapshot(self):
            return {}
    out = io.StringIO()
    cockpit.watch(Cp(), 1, 60, out=out, ticks=2, append=True)
    text = out.getvalue()
    assert "\x1b" not in text and text.count("ddr-a") == 1 and "new: now  0 d  ddr-b: Two" in text


# --- the words ---

def _said() -> dict[str, str]:
    """Every sentence the cockpit gives to its catalogue: ``t("...")`` in the code, the keys' words, the columns, the
    panels' titles and why they are empty, the filters' fields."""
    out: dict[str, str] = {}
    for f in SRC.glob("*.py"):
        text = f.read_text(encoding="utf-8")
        if "cockpitwords" not in text or f.name == "cockpitwords.py":
            continue
        for n in ast.walk(ast.parse(text)):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "t" and n.args:
                literal = n.args[0]
                picks = [literal.body, literal.orelse] if isinstance(literal, ast.IfExp) else [literal]
                out.update({x.value: f.name for x in picks if isinstance(x, ast.Constant) and isinstance(x.value, str)})
    for f in SRC.glob("tui*.py"):
        for _, cls in inspect.getmembers(importlib.import_module(f"brain.{f.stem}"), inspect.isclass):
            if cls.__module__.startswith("brain."):
                out.update({b.description: f.name for b in vars(cls).get("BINDINGS", []) if b.description})
    from brain import tui_settings
    out.update({c: "columns" for n in cockpit.COLUMNS for c in cockpit.every_column(n)})
    out.update(dict.fromkeys((*cockpit.NOTHING.values(), *cockpit.TITLES.values(), *tui_settings.SETTING_COLUMNS,
                              *commandblocks.WHY_NOT.values(), *(w for _, w in icons.ICONS.values()),
                              *queue.BAND_NAMES.values(), *(f.capitalize() for fs in cockpit.FILTERS.values() for f in fs),
                              *(x["arrives"] for x in cockpit.TABS.values() if "arrives" in x)), "cockpit.py"))
    return out


def test_every_sentence_of_the_cockpit_has_its_french():
    words = cockpitwords.catalogue()["words"]
    assert {k: v for k, v in _said().items() if k and k not in words} == {}

    def fields(text):
        return sorted(x[1] for x in string.Formatter().parse(text) if x[1])
    assert [k for k, v in words.items() if fields(k) != fields(v)] == []


def test_every_panels_help_has_a_french_written_from_its_english():
    french = cockpitwords.catalogue()["help"]
    stale = {n: cockpitwords.of(h) for n, h in cockpit.HELP.items() if french.get(n, {}).get("of") != cockpitwords.of(h)}
    assert stale == {}, "write these panels' help again in words/cockpit-fr.yaml, with this « of »"


def test_the_cockpit_speaks_french_and_leaves_the_data_alone(home):
    from test_tui import DataTable

    async def check(app, pilot, fake):
        await pilot.press("1")
        await pilot.pause(0.1)
        table = app.query_one("#queue", DataTable)
        before = [str(x) for x in table.get_row_at(0)]
        assert "Kind" in [str(c.label) for c in table.columns.values()]
        app.speak("fr")
        await pilot.pause(0.2)
        assert "Genre" in [str(c.label) for c in table.columns.values()]
        assert [str(x) for x in table.get_row_at(0)] == before
        assert {"Quitter", "Chercher"} <= {b.binding.description for b in app.screen.active_bindings.values()}
        assert cockpit.load_state()["settings"]["lang"] == "fr"
        assert cockpit.help_lines("audit")[0].startswith("La dette d'audit")
    _run(check)
    assert cockpit.help_lines("audit")[-1].startswith("Touches :")


def test_lang_is_kept_by_a_cockpit_and_only_for_its_command_by_a_read(home, monkeypatch):
    from types import SimpleNamespace
    from brain.commands import tui as cmd
    monkeypatch.setenv("BRAIN_LANG", "en")   # the flag wins over the environment
    args = SimpleNamespace(lang="fr", once=True, json=False, detail=None)
    cmd._speak(args)
    assert cockpit.lang() == "fr" and not cockpit.load_state().get("settings", {}).get("lang")
    assert cockpit.save_state({"tab": "queue", "settings": {"tz": "utc"}})
    args.once = False
    cmd._speak(args)
    state = cockpit.load_state()
    assert cockpit.lang() == "fr" and state["tab"] == "queue" and state["settings"] == {"tz": "utc", "lang": "fr"}
