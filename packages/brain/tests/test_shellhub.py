"""shell-hub's panels in the cockpit (brain.shellhub), against a stand-in for its hub command."""

import json
import os
import sys

import pytest

from brain import cli, cockpit, plugin_panels, projects, shellhub

AGENTS = [
    {"agent": "claude", "key": "k1", "name": "tidy-up", "state": "working", "waiting_for": "", "folder": "/work/shop",
     "project": "shop", "background": False, "started": 1767000000.0, "pid": 7, "id": "", "session": "shop"},
    {"agent": "claude", "key": "k2", "name": "deploy", "state": "waiting", "waiting_for": "permission prompt",
     "folder": "/work/lab", "project": "", "background": True, "started": 1767000100.0, "pid": 8, "id": "9e1f",
     "session": ""},
    {"agent": "claude", "key": "k3", "name": "notes", "state": "idle", "waiting_for": "", "folder": "/work/notes",
     "project": "", "background": False, "started": 0, "pid": 9, "id": "", "session": ""},
]
SESSIONS = [
    {"name": "shop", "state": "waiting", "problem": "", "shell": "pwsh", "folder": "/work/shop", "host": "",
     "started": 1767000000.0,
     "lot": {"ref": "brain:shop:wi-sell", "project": "shop", "id": "wi-sell", "title": "Sell", "status": "doing",
             "chosen_by": "chosen", "pending": [{"id": "ddr-1", "kind": "decision", "title": "Which price?"},
                                                {"id": "ddr-2", "kind": "action", "title": "Sign"}]}},
    {"name": "far", "state": "open", "problem": "", "shell": "ssh", "folder": "", "host": "ada@server",
     "started": 1767000000.0},
]


@pytest.fixture(autouse=True)
def _unplugged():
    yield
    cockpit.plug(plugin_panels.Plugged())


@pytest.fixture
def hub(tmp_path, monkeypatch):
    """A ``hub`` alone on the PATH; hub(code) is its Python code."""
    folder = tmp_path / "bin"
    folder.mkdir()
    script = tmp_path / "fake_hub.py"
    if os.name == "nt":
        (folder / "hub.cmd").write_text(f'@"{sys.executable}" "{script}" %*\n', encoding="utf-8")
    else:
        (folder / "hub").write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8")
        (folder / "hub").chmod(0o755)
    monkeypatch.setenv("PATH", str(folder))

    def says(code):
        script.write_text("import json, sys, time\n" + code, encoding="utf-8")

    says(f"answers = {{'agents': {AGENTS!r}, 'sessions': {SESSIONS!r}}}\n"
         "assert sys.argv[2:] == ['--json'], sys.argv\nprint(json.dumps(answers[sys.argv[1]]))\n")
    return says


@pytest.fixture
def registry(tmp_path, monkeypatch, store):
    reg = tmp_path / "brain" / "projects.yaml"
    reg.parent.mkdir()
    reg.write_text(f"shell-hub: {{root: {store.parents[1].as_posix()}, plugin: 'brain.shellhub:main'}}\n",
                   encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))


def test_the_declaration_is_whole():
    notes = []
    panels, tabs = plugin_panels.parse("shell-hub", "brain.shellhub:main", plugin_panels.declaration(shellhub.main),
                                       notes)
    assert notes == [] and list(panels) == ["shell-hub-agents", "shell-hub-sessions"]
    assert tabs["shell-hub-shells"].panels == tuple(panels)


def test_the_cockpit_shows_the_agents_and_the_sessions(hub, registry):
    assert cockpit.plug_registry() == []
    cp = cockpit.Cockpit([projects.load()["shell-hub"]])
    cp.refresh()
    panels = cp.snapshot()["panels"]
    assert not cp.snapshot()["errors"]
    asks, *others = [cockpit.cells("shell-hub-agents", r)
                     for r in cockpit.shown("shell-hub-agents", panels["shell-hub-agents"], {})]
    assert asks[1:5] == ("permission prompt", "waiting", "deploy", "/work/lab") and asks[6] == "claude attach 9e1f"
    assert [(r[2], r[6]) for r in others] == [("working", "hub sessions open shop"), ("idle", "-")]
    assert others[1][5] == "-"   # no start known
    far, shop = [cockpit.cells("shell-hub-sessions", r)
                 for r in cockpit.shown("shell-hub-sessions", panels["shell-hub-sessions"], {})]
    assert far[1:5] == ("far", "open", "-", "-") and far[5:7] == ("ada@server", "ssh") and far[8] == "hub sessions open far"
    assert shop[1:5] == ("shop", "detached", "wi-sell", "Which price? (+1)") and shop[5:7] == ("/work/shop", "pwsh")


@pytest.mark.parametrize("lot", [None, "x", {}, {"pending": "x"}, {"pending": ["x"]}])
def test_a_session_without_an_item(hub, lot):
    hub(f"print(json.dumps([{{'name': 'shop', 'state': 'open', 'lot': {lot!r}}}]))")
    row = shellhub.sessions(None)[0]
    assert (row["lot"], row["item"], row["waits"]) == ("", "", "")


def test_an_agent_that_waits_without_a_reason_still_comes_first(hub):
    hub("print(json.dumps([{'state': 'waiting', 'waiting_for': ''}]))")
    assert shellhub.agents(None)[0]["asks"] == "an answer"


@pytest.mark.parametrize("code, why", [
    ("sys.exit('hub: Claude Code was not found')", "sessions --json: Claude Code was not found"),
    ("print('usage: hub [-h]', file=sys.stderr); sys.exit(2)", "hub update"),
    ("print('a word')", "is this hub shell-hub's"),
    ("print('{}')", "is this hub shell-hub's"),
])
def test_a_hub_that_cannot_answer_says_why(hub, code, why):
    hub(code)
    with pytest.raises(shellhub.HubError, match=why):
        shellhub.sessions(None)


def test_a_hub_that_hangs_is_stopped(hub, monkeypatch):
    monkeypatch.setattr(shellhub, "TIMEOUT", 0.5)
    hub("time.sleep(60)")
    with pytest.raises(shellhub.HubError, match="did not answer in 0.5 s"):
        shellhub.sessions(None)


def test_without_hub_the_panels_say_what_to_install(registry, tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    cockpit.plug_registry()
    cp = cockpit.Cockpit([projects.load()["shell-hub"]])
    cp.refresh()
    errors = cp.snapshot()["errors"]
    assert "install shell-hub" in errors["shell-hub-agents"]["error"]
    assert "install shell-hub" in errors["shell-hub-sessions"]["error"]


def test_brain_shell_hub_runs_hub(hub, registry, tmp_path, capsys):
    hub(f"open({str(tmp_path / 'words')!r}, 'w').write(json.dumps(sys.argv[1:])); sys.exit(3)")
    assert cli.main(["shell-hub", "sessions", "open", "shop"]) == 3
    assert json.loads((tmp_path / "words").read_text()) == ["sessions", "open", "shop"]
    (tmp_path / "bin" / ("hub.cmd" if os.name == "nt" else "hub")).unlink()
    assert cli.main(["shell-hub", "agents"]) == 2 and "install shell-hub" in capsys.readouterr().err
