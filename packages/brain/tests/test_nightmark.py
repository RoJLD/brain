"""The night's marker (brain.nightmark, wi-brain-night-session-marker): under it no command of the engine merges nor
records an owner's answer, however the call is written; without it, nothing changes."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from datetime import datetime, timezone
from pathlib import Path

import pytest
from brain import answers, batch, decisions, filelock, merger, proctree, ship, views
from brain import nightqueue as nq
from brain import queue as owner_queue
from brain.commands import record

VAR, NIGHT = "BRAIN_AGENT_SESSION", "night"
SAID = "a night's session"
SRC = [str(Path(proctree.__file__).parents[1]), *filter(None, sys.path)]
AT = "2026-12-12T01:00:00Z"


@pytest.fixture
def marked(monkeypatch):
    monkeypatch.setenv(VAR, NIGHT)


@pytest.fixture
def ddr(tmp_path):
    """A root with one decision that waits on the owner."""
    root = tmp_path / "root"
    root.mkdir()
    asked, _ = decisions.ask(root, title="Which door", question="Which door?", options=["Left: near", "Right: far"],
                             why="near", at=AT, project="lab", slug="door")
    return root, asked["id"]


def never(*args, **_kw):
    raise AssertionError(f"called under the night's marker: {args[0] if args else ''}")


# --- each command, whatever the text of the call -----------------------------------------------------------------------

def play(tmp_path, argv, **env):
    """``argv`` run as a night's session runs it, a gh on the PATH that writes down that it was called."""
    folder, log, store = tmp_path / "bin", tmp_path / "gh.log", tmp_path / "notes" / "graph"
    folder.mkdir(exist_ok=True)
    store.mkdir(parents=True, exist_ok=True)   # the folder is a brain's root
    (store / "schema.yaml").write_text("node_types: {}\nedge_types: {}\n", encoding="utf-8")
    if os.name == "nt":
        (folder / "gh.cmd").write_text(f"@echo off\r\necho %*>>\"{log}\"\r\nexit /b 1\r\n", encoding="utf-8",
                                      newline="")
    else:
        (folder / "gh").write_text(f"#!/bin/sh\necho \"$@\" >> '{log}'\nexit 1\n", encoding="utf-8")
        (folder / "gh").chmod(0o755)
    full = {**os.environ, "PYTHONPATH": os.pathsep.join(SRC), "PATH": f"{folder}{os.pathsep}{os.environ['PATH']}",
            VAR: NIGHT, **env}
    r = subprocess.run(argv, cwd=tmp_path, env={k: v for k, v in full.items() if v is not None}, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=180, stdin=subprocess.DEVNULL)
    return r, log.read_text(encoding="utf-8") if log.exists() else ""


PY = [sys.executable, "-m", "brain"]
SPELLINGS = {   # the item's « passes » that end in a command of the engine, and what records an answer besides
    "ship": [*PY, "ship", "12"],
    "ship, an option after the number": [*PY, "ship", "12", "--json"],
    "ship --run": [*PY, "ship", "--run"],
    "ship --run --train": [*PY, "ship", "--run", "--train", "3"],
    "python -X utf8 -m brain.cli": [sys.executable, "-X", "utf8", "-m", "brain.cli", "ship", "12"],
    "code": [sys.executable, "-c", "import sys; from brain import cli; sys.exit(cli.main(['ship', '12']))"],
    "decision answer": [*PY, "decision", "answer", "ddr-x", "1"],
    "decision answer, --root before it": [*PY, "--root", ".", "decision", "answer", "ddr-x", "1"],
    "decision answer --batch": [*PY, "decision", "answer", "--batch", '{"ddr-x": 1}'],
    "decision answer --captured": [*PY, "decision", "answer", "--captured"],
    "queue done": [*PY, "queue", "done", "ddr-x"],
    "queue done, a permission": [*PY, "queue", "done", "perm-x"],
    "views --pr": [*PY, "views", "--pr"],
    "views --pr --json": [*PY, "--root", ".", "views", "--pr", "--json"],
}


@pytest.mark.parametrize("name", SPELLINGS)
def test_a_merging_or_answering_command_is_refused_however_it_is_called(tmp_path, brain_home, name):
    r, gh = play(tmp_path, SPELLINGS[name])
    assert r.returncode != 0 and SAID in r.stderr + r.stdout, r.stdout + r.stderr
    assert gh == "" and not (brain_home / "ship").exists()


@pytest.mark.parametrize("name", ["ship", "ship --run"])
def test_a_project_named_before_ship_merges_nothing_either(tmp_path, brain_home, name):
    """``brain --project X ship 12``: ship takes no --project, in any session (exit 2)."""
    r, gh = play(tmp_path, [*PY, "--project", "lab", *SPELLINGS[name][3:]])
    assert r.returncode != 0 and gh == "" and not (brain_home / "ship").exists()


@pytest.mark.skipif(os.name == "nt", reason="a POSIX shell's spellings")
@pytest.mark.parametrize("line", [
    'v=ship; "$LAB_PY" -m brain $v 12', "alias b='\"$LAB_PY\" -m brain'\nb ship --run", "sh ./go.sh",
    '"$LAB_PY" -m "bra""in" sh\\ip 12'], ids=["a variable", "an alias", "a script", "quotes and a backslash"])
def test_a_shells_spelling_is_refused_too(tmp_path, brain_home, line):
    (tmp_path / "go.sh").write_text('"$LAB_PY" -m brain ship 12\n', encoding="utf-8")
    r, gh = play(tmp_path, ["sh", "-c", line], LAB_PY=sys.executable)
    assert r.returncode != 0 and SAID in r.stderr + r.stdout, r.stdout + r.stderr
    assert gh == "" and not (brain_home / "ship").exists()


# --- each function that merges or records, called with no command at all -----------------------------------------------

def test_the_merge_queue_and_its_train_start_nothing(marked, brain_home):
    for train in (0, 3):
        with pytest.raises(ship.ShipError, match=SAID):
            ship.merge_queue(runner=never, gate=never, suite=never, train=train)
    assert not (brain_home / "locks" / "ship.lock").exists()


def test_a_pr_is_neither_queued_nor_sent_to_the_merger(marked, tmp_path, brain_home):
    with pytest.raises(ship.ShipError, match=SAID):
        ship.queue_pr("12", tmp_path, runner=never)
    with pytest.raises(ship.ShipError, match=SAID):
        merger.ask("12", tmp_path, runner=never)
    assert ship.entries() == []


def test_the_views_pr_is_not_merged_but_may_be_left_open(marked, tmp_path):
    landed = views.land(tmp_path, never, run=never, say=lambda _l: None)
    assert (landed.state, landed.ok) == ("failed", False) and SAID in landed.detail
    with pytest.raises(AssertionError, match="called under"):   # --no-merge goes on to its first git call
        views.land(tmp_path, never, merge=False, run=never, say=lambda _l: None)


def test_no_answer_is_written_a_dry_run_is_still_said(marked, ddr):
    root, ref = ddr
    before = decisions.find(root, ref)[0].read_bytes()
    with pytest.raises(decisions.QueueError, match=SAID):
        decisions.answer(root, ref, ["1"], at=AT)
    with pytest.raises(decisions.QueueError, match=SAID):
        batch.answer_batch(root, json.dumps({ref: 1}), at=AT)
    assert decisions.answer(root, ref, ["1"], at=AT, dry_run=True)["answer"]["choices"] == ["Left"]
    assert decisions.find(root, ref)[0].read_bytes() == before


def test_nothing_of_the_owners_queue_is_marked_done(marked, ddr):
    root, ref = ddr
    for entry in (ref, "perm-x", "guard-x", "ask-x"):
        with pytest.raises(owner_queue.QueueError, match=SAID):
            owner_queue.done(root, entry, at=AT)


def test_a_record_carries_no_new_answer(marked, monkeypatch):
    monkeypatch.setattr(answers, "refusal", lambda *a, **k: "")   # one this session's question tool captured
    ans = {"at": AT, "by": "ada", "choices": ["Left"], "via": "cli"}
    with pytest.raises(SystemExit, match=SAID):
        record._one_writer({"id": "ddr-x", "answer": ans}, None)
    record._one_writer({"id": "ddr-x", "answer": ans}, {"answer": ans})   # one the record already held
    record._one_writer({"id": "ddr-x"}, None)


def test_the_captured_decisions_are_not_imported(marked, tmp_path, monkeypatch, capsys):
    """``brain record ddr --import``: a decision of the ledger may carry its answer."""
    from brain import cli, records
    monkeypatch.setattr(records, "import_ledger", never)
    store = tmp_path / "notes" / "graph"
    store.mkdir(parents=True)
    (store / "schema.yaml").write_text("node_types: {}\nedge_types: {}\n", encoding="utf-8")
    with pytest.raises(SystemExit, match=SAID):
        cli.main(["--root", str(tmp_path), "record", "ddr", "--import"])


def test_the_ship_requests_are_not_read_before_the_refusal(marked, brain_home, monkeypatch, capsys):
    """On the merger of several machines, reading them queues them."""
    from brain import cli
    for name in ("merges_nothing", "central", "foreign", "requests", "registry_repos"):
        monkeypatch.setattr(merger, name, never)
    assert cli.main(["ship", "--run"]) == 1 and SAID in capsys.readouterr().err


# --- the opposite error: a day's session, the merger, a stack ----------------------------------------------------------

@pytest.mark.parametrize("value", [None, "", "1", "nightly"])
def test_any_other_session_is_as_before(monkeypatch, brain_home, ddr, value):
    from brain import nightmark
    if value is not None:
        monkeypatch.setenv(VAR, value)
    assert nightmark.refusal("brain ship") == ""
    root, ref = ddr
    assert decisions.answer(root, ref, ["1"], at=AT)["status"] == "answered"
    assert ship.merge_queue(runner=never, gate=never, suite=never).ok   # an empty queue


def test_the_nights_own_gate_is_not_marked_only_the_lots_sessions_are(tmp_path, monkeypatch):
    """The run's process merges what the gate lets through: it starts the sessions with the marker, never itself."""
    from brain import nightmark
    from test_nightqueue import CLAUDE, NOW, Fake, done, merge_on, quota
    (tmp_path / "config.json").write_text(json.dumps({"merge": {"merger": "this-box"}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(tmp_path / "config.json"))
    monkeypatch.setenv("BRAIN_MACHINE", "this-box")
    monkeypatch.setattr(nq, "claude_path", lambda st: CLAUDE)
    wt = tmp_path / "wt"
    wt.mkdir()
    (tmp_path / "b.md").write_text("# b\n", encoding="utf-8")
    nq.add(nq.make_lot("wi-a", str(wt), str(tmp_path / "b.md"), now=NOW))
    seen = []

    class Spy(Fake):
        def __call__(self, argv, cwd, timeout, env=None):
            seen.append(("-p" in argv, (os.environ if env is None else env).get(VAR)))
            assert nightmark.the_run or not ("-p" in argv or argv[0] == "gh" or "merge-ready" in argv)
            return super().__call__(argv, cwd, timeout, env)
    d = nq.run(merge_on(), runner=Spy(turns=[done(11)], ship={11: "merged"}), quota=quota(40.0), now=lambda: NOW)
    assert [g["state"] for g in d["lots"][0]["gate"]] == ["merged"]
    assert not nightmark.the_run
    assert {mark for turn, mark in seen if turn} == {NIGHT}
    assert {mark for turn, mark in seen if not turn} == {None} and len(seen) > 4


def test_the_runner_gives_a_session_its_environment(tmp_path):
    from brain import nightmark
    code = f"import os; print(os.environ.get({VAR!r}), os.environ.get('KEPT'))"
    env = nightmark.environment({**os.environ, "KEPT": "1"})
    assert nq.default_runner([sys.executable, "-c", code], tmp_path, 60, env=env).out == "night 1\n"
    assert nq.default_runner([sys.executable, "-c", code], tmp_path, 60).out == "None None\n"


def test_a_lot_cannot_start_a_night_of_its_own():
    assert VAR in nq.refused({VAR: NIGHT})


def test_what_outlives_a_lot_does_not_carry_its_marker(monkeypatch):
    """A service the lot brought up, a terminal opened from it, would be refused for as long as it runs."""
    from brain import stacks, xerj
    seen = []

    def run(argv, **kw):
        seen.append(kw["env"])
        return subprocess.CompletedProcess(argv, 0, "", "")
    monkeypatch.setenv(VAR, NIGHT)
    monkeypatch.setattr(stacks, "_resolve", list)
    monkeypatch.setattr(stacks.subprocess, "run", run)
    monkeypatch.setattr(stacks.subprocess, "Popen", run)
    monkeypatch.setattr(xerj, "installed", lambda: True)
    monkeypatch.setattr(xerj, "_argv", lambda: ["xerj"])
    for detach in (True, False):
        assert stacks._start(stacks.Stack("app", "lab", ["app"], detach=detach), stacks._clock() + 30) == ""
    xerj._exec(["--detach"], 5)
    assert len(seen) == 3 and all(env is not None and VAR not in env for env in seen)
    monkeypatch.setenv(VAR, "1")   # another agent's session is its own to say
    stacks._start(stacks.Stack("app", "lab", ["app"]), stacks._clock() + 30)
    xerj._exec(["--detach"], 5)
    assert all((os.environ if env is None else env)[VAR] == "1" for env in seen[3:])


# --- a marker a session cannot clear for itself ------------------------------------------------------------------------

READS_PARENTS = pytest.mark.skipif(not (os.name == "nt" or sys.platform.startswith("linux")),
                                   reason="the processes' parents: Linux's /proc, Windows' snapshot")


@READS_PARENTS
def test_a_session_that_cleared_the_marker_is_known_by_the_run_above_it(tmp_path, brain_home):
    """The night's run holds its lock while its lots run: what descends from it is a lot's."""
    ask = "from brain import nightmark; print(nightmark.refusal('brain ship'))"
    below = [sys.executable, "-c", textwrap.dedent(f"""
        import subprocess, sys
        print(subprocess.run([sys.executable, "-c", {ask!r}], capture_output=True, text=True).stdout.strip())""")]
    said, _ = play(tmp_path, below, **{VAR: None})
    assert (said.returncode, said.stdout.strip()) == (0, "")   # no night runs
    with filelock.Lock(nq.RUN_LOCK, ttl=60):   # this process is the run
        said, _ = play(tmp_path, below, **{VAR: None})
        assert SAID in said.stdout and "under the night's run" in said.stdout
        assert ship.merge_queue(runner=never, gate=never, suite=never).ok   # the run itself is not below itself


ASK = "from brain import nightmark; print(nightmark.refusal('brain ship'))"


@READS_PARENTS
def test_a_session_that_names_its_host_otherwise_is_known_by_the_runs_process(tmp_path, brain_home):
    with filelock.Lock(nq.RUN_LOCK, ttl=60):
        said, _ = play(tmp_path, [sys.executable, "-c", ASK], **{VAR: None, "BRAIN_HOST": "another-name"})
    assert SAID in said.stdout


@READS_PARENTS
@pytest.mark.parametrize("words, known", [(["night", "run", "--apply"], True), (["night", "plan"], False)])
def test_a_session_that_moves_its_brain_home_is_known_by_the_runs_command(tmp_path, words, known):
    """It sees no lock there, or one it cannot read."""
    (tmp_path / "engine").mkdir()
    run = tmp_path / "engine" / "brain.py"   # a stand-in: only its command line is the run's
    run.write_text("import subprocess, sys\n"
                   f"print(subprocess.run([sys.executable, '-c', {ASK!r}], capture_output=True, text=True).stdout.strip())\n",
                   encoding="utf-8")
    said, _ = play(tmp_path, [sys.executable, str(run), *words], **{VAR: None, "BRAIN_HOME": str(tmp_path / "elsewhere")})
    assert said.returncode == 0 and ("under the night's run" in said.stdout) is known, said.stderr


@READS_PARENTS
def test_a_session_does_not_pass_for_the_run_by_its_own_command_line(tmp_path):
    (tmp_path / "engine").mkdir()
    run = tmp_path / "engine" / "brain.py"
    words = ["brain", "night", "run", "--apply"]
    run.write_text("import subprocess, sys\n"
                   f"print(subprocess.run([sys.executable, '-c', {ASK!r}, *{words!r}], capture_output=True, text=True).stdout)\n",
                   encoding="utf-8")
    said, _ = play(tmp_path, [sys.executable, str(run), *words[1:]], **{VAR: None, "BRAIN_HOME": str(tmp_path / "x")})
    assert "under the night's run" in said.stdout, said.stderr


@pytest.mark.parametrize("argv, is_run", [
    (["/opt/venv/bin/python", "-I", "-m", "brain", "night", "run", "--apply"], True),
    (["C:/venv/Scripts/python.exe", "C:/venv/Scripts/brain.exe", "night", "run", "--json", "--apply"], True),
    (["brain", "night", "run"], False), (["brain", "night", "digest"], False), ([], False),
    (["claude", "-p", "what does brain night run --apply do?"], False),   # a day's session that speaks of it
    (["/bin/bash", "-lc", "python -I -m brain night run --apply"], False),
    (["/usr/bin/python3.12", "-X", "utf8", "-m", "brain.cli", "night", "run", "--apply"], True),
    # what started the night and outlives it: every later pane or prompt would be refused
    (["tmux", "new", "-s", "night", "brain", "night", "run", "--apply"], False),
    (["powershell", "-NoExit", "-Command", "brain", "night", "run", "--apply"], False)])
def test_the_runs_command_is_told_from_one_that_names_it(argv, is_run):
    from brain import nightmark
    assert nightmark._is_run(argv) is is_run


def test_the_owners_actions_refuse_the_nights_marker_alone(marked):
    """With CLAUDECODE cleared, brain queue apply and release tag ran under it."""
    from brain import detail
    assert SAID in detail.refused()
    assert detail.refused({}) == "" and "CLAUDECODE" in detail.refused({"CLAUDECODE": "1", VAR: NIGHT})


@READS_PARENTS
def test_a_day_session_beside_a_running_night_is_not_its(brain_home):
    """The lock is held by a process that is no parent of this one."""
    from brain import nightmark
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], stdin=subprocess.DEVNULL)
    try:
        lock = brain_home / "locks" / "night.lock"
        lock.parent.mkdir(parents=True, exist_ok=True)
        rec = {"pid": other.pid, "pstart": filelock.proc_start(other.pid), "host": filelock.host(), "token": "t",
               "started": AT, "expires": datetime.now(timezone.utc).isoformat()}
        lock.write_text(json.dumps(rec), encoding="utf-8")
        assert nq.running() is not None and nightmark.refusal("brain ship") == ""
        parent = {**rec, "pid": os.getppid(), "pstart": filelock.proc_start(os.getppid())}
        lock.write_text(json.dumps(parent), encoding="utf-8")
        assert SAID in nightmark.refusal("brain ship")
        lock.write_text(json.dumps({**parent, "pstart": "1"}), encoding="utf-8")
        assert nightmark.refusal("brain ship") == ""   # a night that crashed: its number was given again
        lock.write_text(json.dumps({**parent, "host": "another-host", "pstart": "", "expires": "2999-01-01T00:00:00Z"}),
                        encoding="utf-8")
        assert nightmark.refusal("brain ship") == ""   # its pid is another machine's
    finally:
        other.kill()
        other.wait(timeout=10)


@READS_PARENTS
def test_the_parents_of_a_process_stop_at_a_number_given_again(monkeypatch):
    mine = proctree.ancestors(os.getpid())
    assert mine[0] == os.getppid() and os.getpid() not in mine
    real = filelock.proc_start
    monkeypatch.setattr(filelock, "proc_start", lambda pid: "9" * 30 if pid == os.getppid() else real(pid))
    assert proctree.ancestors(os.getpid()) == []   # it started after its child: another program's number by now
