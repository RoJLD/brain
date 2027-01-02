"""A child stopped with every process it started (brain.proctree, wi-brain-kill-tree-job-object), and the modules that
start and stop theirs through it: brain.formats, brain.depprobes, brain.cbm, brain.nightqueue, brain.engineclone,
brain.ship and brain.targeted (wi-brain-kill-tree-other-callers)."""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from brain import cbm, depprobes, engineclone, formats, proctree, ship, targeted
from brain import nightqueue as nq
from proc_tree import all_gone, holder

# a parent that starts each of its children again the moment it ends: a kill one process after another (taskkill /T, the
# leaves first) ends the first child while the parent still runs, and never sees the one that replaces it
CHILDREN = 6
RESTARTER = ("import subprocess, sys, threading\n"
             "def again():\n"
             "    while True:\n"
             "        subprocess.run([sys.executable, '-c', sys.argv[1]], stdin=subprocess.DEVNULL,\n"
             "                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
             f"for _ in range({CHILDREN}): threading.Thread(target=again).start()\n")
WINDOWS = pytest.mark.skipif(os.name != "nt", reason="a job object is Windows'")


def _wait_for(pidfile, bound=60.0):
    end = time.monotonic() + bound
    while not (pidfile.exists() and pidfile.read_text(encoding="utf-8").strip()) and time.monotonic() < end:
        time.sleep(0.05)
    assert pidfile.exists() and pidfile.read_text(encoding="utf-8").strip(), "the child never started"


def _nothing_left(pidfile):
    """No holder of ``pidfile`` runs, now nor a second later (one started during the kill has written its pid by then)."""
    end = time.monotonic() + 10
    while not all_gone(pidfile) and time.monotonic() < end:
        time.sleep(0.2)
    first = all_gone(pidfile)
    time.sleep(1)
    return first and all_gone(pidfile)


def _restarter(pidfile) -> list[str]:
    return [sys.executable, "-c", RESTARTER, holder(pidfile)]


# --- the helper ---

def test_kill_ends_a_child_its_parent_starts_again_during_the_kill(tmp_path):
    pidfile = tmp_path / "held.pid"
    with proctree.Tree(_restarter(pidfile), stdin=subprocess.DEVNULL) as tree:
        _wait_for(pidfile)
        assert tree.kill() is True and tree.child.poll() is not None
        assert _nothing_left(pidfile)


def test_a_child_that_ended_by_itself_leaves_what_it_started_running(tmp_path):
    """Only a kill stops the tree: a program that starts a server and returns (adb, gpg-agent) keeps its server."""
    stop, pidfile = tmp_path / "stop", tmp_path / "held.pid"
    server = (f"import os, time\nopen({str(pidfile)!r}, 'w').write(str(os.getpid()))\n"
              f"end = time.monotonic() + 60\n"
              f"while not os.path.exists({str(stop)!r}) and time.monotonic() < end: time.sleep(0.05)\n"
              f"open({str(tmp_path / 'ended')!r}, 'w').write('by itself')\n")
    start = ("import subprocess, sys\nsubprocess.Popen([sys.executable, '-c', sys.argv[1]], stdin=subprocess.DEVNULL, "
             "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n")
    with proctree.Tree([sys.executable, "-c", start, server], stdin=subprocess.DEVNULL) as tree:
        assert tree.child.wait(timeout=60) == 0
    _wait_for(pidfile)
    stop.write_text("", encoding="utf-8")
    end = time.monotonic() + 30
    while not (tmp_path / "ended").exists() and time.monotonic() < end:
        time.sleep(0.05)
    assert (tmp_path / "ended").exists()   # it was still there to see the file


def _starts(code, own_session=False) -> list[str]:
    """A program that starts ``code`` in the background and ends; ``own_session``: as Claude Code's shell tool does."""
    return [sys.executable, "-c", "import subprocess, sys\nsubprocess.Popen([sys.executable, '-c', sys.argv[1]], "
            "stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL"
            + (", start_new_session=True" if own_session else "") + ")\n", code]


LINUX = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="a session of its own, and /proc")


@LINUX
@pytest.mark.parametrize("how", ["sweep", "kill once it ended", "kill while it runs"])
def test_on_linux_a_program_in_a_session_of_its_own_is_the_turns_still(tmp_path, how):
    pidfile = tmp_path / "held.pid"
    argv = _starts(holder(pidfile), own_session=True)
    if how == "kill while it runs":
        argv[2] += "import time; time.sleep(60)\n"
    with proctree.Tree(argv, stdin=subprocess.DEVNULL) as tree:
        if how != "kill while it runs":
            assert tree.child.wait(timeout=60) == 0
        _wait_for(pidfile)
        assert len(tree.left()) == (2 if how == "kill while it runs" else 1)
        if how == "sweep":
            assert tree.sweep(0.2) == [os.path.basename(os.path.realpath(sys.executable))]   # its file's name
        else:
            assert tree.kill() is True
        assert _nothing_left(pidfile) and tree.left() == {}


@LINUX
def test_on_linux_the_number_of_a_group_that_emptied_is_no_ones(tmp_path):
    """Once the child was waited for, the number may be another program's group: only the mark counts."""
    with proctree.Tree([sys.executable, "-c", "pass"], stdin=subprocess.DEVNULL) as tree:
        assert tree.child.wait(timeout=60) == 0
        other = subprocess.Popen(["sleep", "60"], start_new_session=True)
        try:
            tree.child.pid = other.pid   # as if the number had been given again
            assert tree.left() == {} and tree.sweep(0) == [] and tree.kill() is True
            assert other.poll() is None
        finally:
            other.kill()
            other.wait(timeout=10)


def _importing() -> dict:
    """The environment of a child that imports the engine from where this process does."""
    return {**os.environ, "PYTHONPATH": os.pathsep.join([str(Path(proctree.__file__).parents[1]), *filter(None, sys.path)])}


@LINUX
@pytest.mark.parametrize("starter", ["still runs", "has ended"])
@pytest.mark.parametrize("detach", [True, False], ids=["a launcher that execs the app", "a control script that returns"])
def test_on_linux_a_stack_brought_up_under_a_tree_outlives_it(tmp_path, detach, starter):
    """brain up waits two minutes for a stack's health: a lot can meet its bound meanwhile, the starter still running."""
    pidfile, script = tmp_path / "held.pid", tmp_path / "ctl.sh"
    (tmp_path / "app.py").write_text(holder(pidfile), encoding="utf-8")
    app = f"exec {sys.executable} {tmp_path / 'app.py'}"
    script.write_text(f"{app}\n" if detach else f"setsid sh -c '{app}' >/dev/null 2>&1 &\n", encoding="utf-8")
    code = (f"import time\nfrom brain import stacks\ns = stacks.Stack('app', 'lab', ['sh', {str(script)!r}], detach={detach})\n"
            "assert stacks._start(s, stacks._clock() + 30) == ''\n" + ("time.sleep(60)\n" if starter == "still runs" else ""))
    with proctree.Tree([sys.executable, "-c", code], stdin=subprocess.DEVNULL, env=_importing()) as tree:
        try:
            _wait_for(pidfile)
            if starter == "has ended":
                assert tree.child.wait(timeout=60) == 0 and tree.sweep(0) == []
            tree.kill()
            time.sleep(0.3)
            assert tree.child.poll() is not None and not all_gone(pidfile)
        finally:
            for pid in pidfile.read_text(encoding="utf-8").split() if pidfile.exists() else ():
                with contextlib.suppress(OSError):
                    os.kill(int(pid), 9)


@LINUX
def test_on_linux_the_childs_group_goes_with_it_whatever_it_carries(tmp_path):
    """One that cleared its environment, and one whose environment cannot be read, are still in the group."""
    pidfile, script = tmp_path / "held.pid", tmp_path / "hold.py"
    script.write_text(holder(pidfile), encoding="utf-8")
    with proctree.Tree(["sh", "-c", f"env -i {sys.executable} {script} & wait"], stdin=subprocess.DEVNULL) as tree:
        _wait_for(pidfile)
        tree.kill()
        assert _nothing_left(pidfile)


CLEARS = ("import subprocess, sys, time\nsubprocess.Popen([sys.executable, '-c', sys.argv[1]], stdin=subprocess.DEVNULL, "
          "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env={}, start_new_session=True)\ntime.sleep(60)\n")


@LINUX
@pytest.mark.parametrize("depth", [0, 1, 2], ids=["the child's", "a tool's", "a tool's own tool's"])
def test_on_linux_what_cleared_its_environment_goes_with_the_program_that_started_it(tmp_path, depth):
    """``env -i``, a test runner that starts from an empty environment: no mark, a session of its own. Killed one after the
    other from the top, its parent would be gone before it is looked for."""
    pidfile = tmp_path / "held.pid"
    argv = [sys.executable, "-c", CLEARS, holder(pidfile)]
    for _ in range(depth):   # each tool in a session of its own, as Claude Code's shell tool starts them
        argv = [sys.executable, "-c", "import subprocess, sys\nsubprocess.run(sys.argv[1:], start_new_session=True)", *argv]
    with proctree.Tree(argv, stdin=subprocess.DEVNULL) as tree:
        _wait_for(pidfile)
        assert int(pidfile.read_text(encoding="utf-8")) in tree.left()
        tree.kill()
        assert _nothing_left(pidfile) and tree.spared() == []


@LINUX
def test_on_linux_a_sweep_finds_what_cleared_its_environment_below_a_leftover(tmp_path):
    """The child has ended: its number is no root any more, but what it left still has its own children."""
    pidfile = tmp_path / "held.pid"
    code = "import subprocess, sys\nsubprocess.Popen(sys.argv[1:], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, " \
           "stderr=subprocess.DEVNULL, start_new_session=True)\n"
    argv = [sys.executable, "-c", code, sys.executable, "-c", CLEARS, holder(pidfile)]
    with proctree.Tree(argv, stdin=subprocess.DEVNULL) as tree:
        assert tree.child.wait(timeout=60) == 0
        _wait_for(pidfile)
        assert len(tree.left()) == 2 and tree.sweep(0.2) != []
        assert _nothing_left(pidfile)


# a program that writes its title over its environment, as postgres or a browser does
TITLED = ("import os, sys\nf = open('/proc/self/stat').read().rsplit(')', 1)[1].split()\nstart, end = int(f[47]), int(f[48])\n"
          "m = open('/proc/self/mem', 'r+b', 0); m.seek(start); m.write(b'lab: worker'.ljust(end - start, b'\\0'))\n")


@LINUX
@pytest.mark.parametrize("how", ["kill", "sweep"])
def test_on_linux_one_whose_environment_does_not_say_is_spared_and_named(tmp_path, how):
    """It may be a stack's: a doubt stops nothing, and is said."""
    pidfile = tmp_path / "held.pid"
    code = "import subprocess, sys\nsubprocess.run(sys.argv[1:], start_new_session=True)\n"
    argv = [sys.executable, "-c", code, sys.executable, "-c", TITLED + holder(pidfile).replace("time.sleep(60)", "time.sleep(20)")]
    if how == "sweep":   # the program above it still runs when the child has ended
        argv = [sys.executable, "-c", code.replace(".run(", ".Popen("), *argv]
    with proctree.Tree(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL) as tree:
        try:
            _wait_for(pidfile)
            if how == "sweep":
                assert tree.child.wait(timeout=60) == 0 and tree.sweep(0.2) != []
            else:
                assert tree.kill()
            time.sleep(0.3)
            assert not all_gone(pidfile)
            assert tree.spared() == [os.path.basename(os.path.realpath(sys.executable))]
        finally:
            for pid in pidfile.read_text(encoding="utf-8").split() if pidfile.exists() else ():
                with contextlib.suppress(OSError):
                    os.kill(int(pid), 9)
        time.sleep(0.3)
        assert tree.spared() == []   # it ended by itself since: nothing to say


@LINUX
def test_without_a_mark_every_descendant_goes_at_the_bound(tmp_path, monkeypatch):
    """macOS, played on Linux: one that left the group is found by its parents while the child runs."""
    monkeypatch.setattr(proctree, "PROC", tmp_path / "none")
    pidfile = tmp_path / "held.pid"
    argv = _starts(holder(pidfile), own_session=True)
    argv[2] += "import time; time.sleep(60)\n"
    with proctree.Tree(argv, stdin=subprocess.DEVNULL) as tree:
        _wait_for(pidfile)
        assert tree._mark == ""
        tree.kill()
        assert _nothing_left(pidfile)


def test_the_callers_environment_is_the_childs(tmp_path):
    env = {**os.environ, "ONLY_HERE": "1"}
    with proctree.Tree([sys.executable, "-c", "import os; print(os.environ.get('ONLY_HERE'))"], stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, text=True, env=env) as tree:
        assert tree.child.communicate(timeout=60)[0].strip() == "1"


def test_a_stacks_start_alone_says_that_it_outlives_the_tree(monkeypatch):
    """Its health, its logs or its stop are the turn's own work: one of them cut at its bound leaves nothing behind."""
    from brain import stacks, xerj
    seen = []

    def run(argv, **kw):
        seen.append(kw["env"])
        return subprocess.CompletedProcess(argv, 0, "", "")
    monkeypatch.setenv(proctree.MARK, "m0:m1")
    monkeypatch.setenv("KEPT", "1")
    monkeypatch.setattr(stacks, "_resolve", list)
    monkeypatch.setattr(stacks.subprocess, "run", run)
    monkeypatch.setattr(stacks.subprocess, "Popen", run)
    monkeypatch.setattr(xerj, "installed", lambda: True)
    monkeypatch.setattr(xerj, "_argv", lambda: ["xerj"])
    for detach in (True, False):
        assert stacks._start(stacks.Stack("app", "lab", ["app"], detach=detach), stacks._clock() + 30) == ""
    xerj._exec(["--detach"], 5)
    assert len(seen) == 3 and all(env[proctree.MARK] == proctree.STAYS and env["KEPT"] == "1" for env in seen)
    stacks._run(["docker", "info"], None, 5)
    assert seen[-1] is None   # inherited, the mark with it
    stacks._run(["app"], None, 5, {"KEY": "x"})
    assert seen[-1]["KEY"] == "x" and seen[-1][proctree.MARK] == "m0:m1"


@LINUX
def test_on_linux_a_stack_brought_up_from_a_cleared_environment_outlives_the_tree(tmp_path):
    """``env -i ... brain up``: the mark is gone from its own environment, but the tree is still above it."""
    pidfile = tmp_path / "held.pid"
    up = ("import sys, time\nsys.path[:0] = " + repr(_importing()["PYTHONPATH"].split(os.pathsep)) + "\n"
          "from brain import stacks\n"
          f"s = stacks.Stack('app', 'lab', [sys.executable, '-c', {holder(pidfile)!r}], detach=True)\n"
          "assert stacks._start(s, stacks._clock() + 30) == ''\ntime.sleep(60)\n")   # it waits for the stack's health
    with proctree.Tree([sys.executable, "-c", CLEARS, up], stdin=subprocess.DEVNULL) as tree:
        try:
            _wait_for(pidfile)
            tree.kill()
            time.sleep(0.3)
            assert not all_gone(pidfile)
        finally:
            for pid in pidfile.read_text(encoding="utf-8").split() if pidfile.exists() else ():
                with contextlib.suppress(OSError):
                    os.kill(int(pid), 9)


def test_a_stack_with_secrets_brought_up_by_a_lot(monkeypatch, capsys):
    """Its secrets and the mark go in one environment: neither takes the other's place, and its output stays hidden."""
    from brain import stacks
    seen = []

    def run(argv, **kw):
        seen.append(kw["env"])
        return subprocess.CompletedProcess(argv, 3, "the key is s3cr3t", "")
    monkeypatch.setattr(stacks, "_resolve", list)
    monkeypatch.setattr(stacks, "_open_secrets", lambda s: {"LAB_KEY": "s3cr3t"} if s.secrets else {})
    monkeypatch.setattr(stacks.subprocess, "run", run)
    monkeypatch.setattr(stacks.subprocess, "Popen", run)
    with_key = stacks.Stack("app", "lab", ["app"], secrets={"LAB_KEY": "lab-key"})
    for var, value in ((proctree.MARK, "m0"), ("BRAIN_AGENT_SESSION", "night")):
        monkeypatch.setenv(var, value)
        said = stacks._start(with_key, stacks._clock() + 30)
        assert "s3cr3t" not in said and "not shown" in said and seen[-1]["LAB_KEY"] == "s3cr3t"
        assert seen[-1][proctree.MARK] == proctree.STAYS and "BRAIN_AGENT_SESSION" not in seen[-1]
        assert "LAB_KEY" not in os.environ
    assert "the key is" in stacks._start(stacks.Stack("app", "lab", ["app"]), stacks._clock() + 30)   # no secret: shown
    with_key.detach = True
    assert stacks._start(with_key, stacks._clock() + 30) == "" and seen[-1]["LAB_KEY"] == "s3cr3t"
    assert seen[-1][proctree.MARK] == proctree.STAYS


@LINUX
def test_on_linux_a_tree_inside_a_tree_is_the_outer_ones_too(tmp_path):
    """A night lot runs brain, which starts a tree of its own: its mark is added, not put in the other's place."""
    pidfile = tmp_path / "held.pid"
    inner = ("import subprocess, sys\nfrom brain import proctree\nproctree.Tree([sys.executable, '-c', sys.argv[1]], "
             "stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n")
    argv = [sys.executable, "-c", inner, holder(pidfile)]
    with proctree.Tree(argv, stdin=subprocess.DEVNULL, env=_importing()) as tree:
        assert tree.child.wait(timeout=60) == 0
        _wait_for(pidfile)
        tree.sweep(0.2)
        assert _nothing_left(pidfile)


def test_a_program_meant_to_run_on_stays_with_what_it_started(tmp_path):
    """The leftover is a venv's Python on Windows: a launcher, and the interpreter it starts."""
    pidfile = tmp_path / "held.pid"
    me = os.path.realpath(sys.executable)
    with proctree.Tree(_starts(holder(pidfile)), stdin=subprocess.DEVNULL) as tree:
        assert tree.child.wait(timeout=60) == 0
        _wait_for(pidfile)
        t = time.monotonic()
        assert tree.sweep(60, lambda file: os.path.realpath(file) == me) == [] and time.monotonic() - t < 30
        assert tree.left() and not all_gone(pidfile)
        assert tree.sweep(0.2, lambda file: False) != [] and _nothing_left(pidfile)


def test_beside_a_program_that_stays_the_others_are_ended_one_by_one(monkeypatch):
    """A job ended at once would take the stack with it. One that starts another during the kill is looked at again."""
    rows = {1: (0, "stack", "/s"), 2: (1, "its-helper", "/h"), 3: (0, "tool", "/t"), 5: (0, "conhost.exe", "/c")}
    tree = proctree.Tree([sys.executable, "-c", "pass"], stdin=subprocess.DEVNULL)
    tree.child.wait(timeout=60)
    again = {3: (4, (0, "tool", "/t"))}

    def end(pid, job):
        rows.pop(pid, None)
        if pid in again:
            new, row = again.pop(pid)
            rows[new] = row
    monkeypatch.setattr(proctree, "_of_job" if os.name == "nt" else "_of_proc", lambda *a, **k: dict(rows))
    monkeypatch.setattr(proctree, "_end", end)
    assert tree.sweep(0, lambda file: file == "/s") == ["tool"] and set(rows) == {1, 2}   # not the console's host
    rows[7] = (0, "conhost.exe", "/c")
    assert tree.sweep(0, lambda file: file == "/s") == ["conhost.exe"] and set(rows) == {1, 2}   # unless it is alone
    rows[6] = (0, "tool", "/t")
    if os.name == "nt":   # at the bound too; on Linux a stack is not the tree's
        tree.kill(5, lambda file: file == "/s")
        assert set(rows) == {1, 2}
    tree.close()
    assert tree.left() == {}   # closed: nothing is read, nor ended, by numbers that may be others' by now


def test_a_sweep_stops_what_a_child_that_ended_left_running(tmp_path):
    pidfile = tmp_path / "held.pid"
    with proctree.Tree(_starts(holder(pidfile)), stdin=subprocess.DEVNULL) as tree:
        assert tree.child.wait(timeout=60) == 0
        _wait_for(pidfile)
        assert tree.left()
        assert any("python" in name.lower() for name in tree.sweep(0.5))   # named, for the digest
        assert _nothing_left(pidfile) and tree.left() == {}


def test_a_sweep_lets_what_ends_in_time_end(tmp_path):
    """A job a session starts at its end (the memory's sync) is waited for, never cut."""
    done = tmp_path / "done"
    code = f"import time; time.sleep(1.5); open({str(done)!r}, 'w').write('whole')"
    with proctree.Tree(_starts(code), stdin=subprocess.DEVNULL) as tree:
        assert tree.child.wait(timeout=60) == 0
        t = time.monotonic()
        assert tree.sweep(60) == [] and time.monotonic() - t < 50
    assert done.read_text(encoding="utf-8") == "whole"


def test_the_tree_is_read_from_proc_whatever_its_names(tmp_path, monkeypatch):
    """A program's name is cut at 15 bytes, inside a letter too, and may hold a parenthesis; a zombie is over."""
    for pid, stat, env in ((10, b"10 (caf\xc3) S 1 77 77 0", b""), (11, b"11 (a) b) R 1 77 77 0", b""),
                           (12, b"12 (x) Z 1 77 77 0", b""), (13, b"13 (y) S 1 78 78 0", b"A=1\0BRAIN_PROCTREE=m0:m1"),
                           (14, b"14 (z) S 1 79 79 0", b"A=1"), (15, b"15 (w) X 1 77 77 0", b"")):
        (tmp_path / str(pid)).mkdir()
        (tmp_path / str(pid) / "stat").write_bytes(stat)
        (tmp_path / str(pid) / "environ").write_bytes(env)
    assert set(proctree._of_proc(77, "m1", tmp_path)) == {13}   # the mark alone: a group's number may be another's
    assert {pid: row[1] for pid, row in proctree._of_proc(77, "", tmp_path).items()} == {10: "caf\ufffd", 11: "a) b"}
    assert proctree._of_proc(5, "", tmp_path) == {} == proctree._of_proc(77, "m9", tmp_path)
    # below 13: one that cleared its environment, one that outlives the tree with all below it, one of a tree of its own
    # there, one that wrote over its environment, and what they started
    for pid, parent, env in ((20, 13, b""), (21, 20, b"A=1"), (22, 13, b"A=1\0BRAIN_PROCTREE=stays"), (23, 22, b""),
                             (24, 20, b"BRAIN_PROCTREE=stays:m7\0B=2"), (25, 13, b"lab: worker\0\0\0"), (26, 25, b"A=1"),
                             (30, 1, b"A=1"), (31, 30, b"A=1")):
        (tmp_path / str(pid)).mkdir()
        (tmp_path / str(pid) / "stat").write_bytes(f"{pid} (p{pid}) S {parent} 80 80 0".encode())
        (tmp_path / str(pid) / "environ").write_bytes(env)
    doubts: dict = {}
    assert set(proctree._of_proc(77, "m1", tmp_path, doubts=doubts)) == {13, 20, 21, 24} and doubts == {25: "p25"}
    assert set(proctree._of_proc(77, "m1", tmp_path, root=30)) == {13, 20, 21, 24, 31}   # below the child, not the child
    for pid in (20, 21, 22, 23, 24, 25, 26, 30, 31):
        (tmp_path / str(pid) / "stat").write_bytes(b"")
    monkeypatch.setattr(proctree, "_link", lambda f: "/opt/node/bin/node")
    assert [row[1] for row in proctree._of_proc(77, "m1", tmp_path).values()] == ["node"]   # not what it calls itself
    assert set(proctree.descendants(1, tmp_path)) == {10, 11, 12, 13, 14, 15}


def test_without_proc_the_group_alone_tells(tmp_path, monkeypatch):
    """macOS: no list of the processes to read, but a group answers while it holds one."""
    alive = [True]

    def killpg(group, sig):
        assert (group, sig) == (77, 0)
        if not alive[0]:
            raise ProcessLookupError
    monkeypatch.setattr(proctree.os, "killpg", killpg, raising=False)
    assert set(proctree._of_proc(77, "", tmp_path / "none")) == {77}
    alive[0] = False
    assert proctree._of_proc(77, "", tmp_path / "none") == {}


def test_the_callers_flags_and_pipes_are_kept(tmp_path):
    kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {}
    with proctree.Tree([sys.executable, "-c", "import sys; print(sys.stdin.read().upper())"], stdin=subprocess.PIPE,
                       stdout=subprocess.PIPE, text=True, cwd=tmp_path, **kw) as tree:
        out, _ = tree.child.communicate("ada", timeout=60)
    assert out.strip() == "ADA" and tree.child.returncode == 0


def test_a_kill_after_the_child_ended_or_the_tree_closed_is_quiet():
    with proctree.Tree([sys.executable, "-c", "pass"], stdin=subprocess.DEVNULL) as tree:
        assert tree.child.wait(timeout=60) == 0
        assert tree.kill() is True
    assert tree.kill() is True


def test_a_program_that_cannot_start_is_an_oserror(tmp_path):
    with pytest.raises(OSError):
        proctree.Tree([str(tmp_path / "none")], stdin=subprocess.DEVNULL)


@WINDOWS
@pytest.mark.parametrize("broken", ["create", "assign"])
def test_without_a_job_the_child_still_runs_and_taskkill_stops_it(tmp_path, monkeypatch, broken):
    """A job that cannot be made, or a child it refuses (an outer job that forbids nesting): as before the job, never
    a child left suspended."""
    monkeypatch.setattr(proctree, "_create_job" if broken == "create" else "_assign",
                        lambda *a: None if broken == "create" else False)
    pidfile = tmp_path / "held.pid"
    with proctree.Tree([sys.executable, "-c", holder(pidfile)], stdin=subprocess.DEVNULL) as tree:
        _wait_for(pidfile)
        assert tree._job is None and tree.kill() is True
        assert _nothing_left(pidfile)


# a caller killed outright: it starts its child, says so once the child runs, then waits to be killed
CALLER = ("import subprocess, sys, time\nfrom brain import proctree\n"
          "t = proctree.Tree([sys.executable, '-c', sys.argv[1]], ends_with_me=sys.argv[2] == 'yes', "
          "stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\ntime.sleep(120)\n")


@WINDOWS
@pytest.mark.parametrize("bound", ["yes", "no"])
def test_a_caller_killed_outright_takes_the_tree_with_it_when_asked(tmp_path, bound):
    """Ended from outside, as the Task Scheduler ends a task past its limit: no line of the caller runs after that."""
    pidfile = tmp_path / "held.pid"
    caller = subprocess.Popen([sys.executable, "-c", CALLER, holder(pidfile), bound], stdin=subprocess.DEVNULL)
    try:
        _wait_for(pidfile)
    finally:
        caller.kill()   # TerminateProcess
        caller.wait(timeout=60)
    if bound == "yes":
        assert _nothing_left(pidfile)
        return
    time.sleep(2)
    assert not all_gone(pidfile)   # what the night did before: the control of the case above
    for pid in pidfile.read_text(encoding="utf-8").split():
        subprocess.run(["taskkill", "/F", "/PID", pid], capture_output=True, timeout=60)


def test_a_tree_that_ends_with_its_caller_still_stops_nothing_when_closed(tmp_path):
    """A stack spared at the end of a turn runs on."""
    pidfile = tmp_path / "held.pid"
    with proctree.Tree([sys.executable, "-c", holder(pidfile)], ends_with_me=True, stdin=subprocess.DEVNULL) as tree:
        _wait_for(pidfile)
    try:
        time.sleep(1)
        assert tree.child.poll() is None and not all_gone(pidfile)
    finally:
        tree.child.kill()
        tree.child.wait(timeout=60)


def test_the_nights_runner_asks_for_a_tree_that_ends_with_it(tmp_path, monkeypatch):
    asked = []

    class Tree(proctree.Tree):
        def __init__(self, argv, **kw):
            asked.append(kw.get("ends_with_me"))
            super().__init__(argv, **kw)
    monkeypatch.setattr(nq.proctree, "Tree", Tree)
    assert nq.default_runner([sys.executable, "-c", "pass"], tmp_path, 60).rc == 0 and asked == [True]


def _started(monkeypatch, then=lambda: None):
    """The children Tree starts, ``then`` called as each one's Popen returns."""
    started = []
    real = subprocess.Popen

    def popen(*a, **kw):
        started.append(real(*a, **kw))
        then()
        return started[-1]
    monkeypatch.setattr(proctree.subprocess, "Popen", popen)
    return started


def test_a_signal_while_the_child_starts_leaves_none_behind(monkeypatch):
    """Ctrl+C inside Popen is raised before the caller holds the child: suspended, it would stay for ever."""
    before = signal.getsignal(signal.SIGINT)
    started = _started(monkeypatch, lambda: signal.raise_signal(signal.SIGINT))
    with pytest.raises(KeyboardInterrupt):
        proctree.Tree([sys.executable, "-c", "import time; time.sleep(60)"], stdin=subprocess.DEVNULL)
    assert len(started) == 1 and started[0].poll() is not None
    assert signal.getsignal(signal.SIGINT) is before


@WINDOWS
def test_what_a_git_bash_shell_started_is_stopped_too(tmp_path):
    """Git Bash asks for every program it starts to break away from the job: a job that allowed it would keep none."""
    git = shutil.which("git")
    bash = next((b for d in (Path(git).resolve().parents if git else ()) if (b := d / "bin" / "bash.exe").is_file()), None)
    if bash is None:
        pytest.skip("Git Bash not found beside git")
    pidfile, code = tmp_path / "held.pid", tmp_path / "hold.py"
    code.write_text(holder(pidfile), encoding="utf-8")
    line = f"'{Path(sys.executable).as_posix()}' '{code.as_posix()}' & wait"
    with proctree.Tree([str(bash), "-c", line], stdin=subprocess.DEVNULL) as tree:
        _wait_for(pidfile)
        tree.kill()
        assert _nothing_left(pidfile)


@pytest.mark.skipif(os.name == "nt", reason="a process group is POSIX's")
def test_on_posix_the_group_is_stopped_when_the_child_itself_just_ended(tmp_path):
    """Ctrl+C: Popen.communicate waits for the child first; a grandchild that holds its pipes is still there."""
    pidfile = tmp_path / "held.pid"
    code = "import subprocess, sys\nsubprocess.Popen([sys.executable, '-c', sys.argv[1]], stdin=subprocess.DEVNULL)\n"
    with proctree.Tree([sys.executable, "-c", code, holder(pidfile)], stdin=subprocess.DEVNULL) as tree:
        _wait_for(pidfile)
        assert tree.child.wait(timeout=60) == 0
        tree.kill()
        assert _nothing_left(pidfile)


@WINDOWS
def test_a_child_that_cannot_be_resumed_is_ended_and_said(monkeypatch):
    started = _started(monkeypatch)
    monkeypatch.setattr(proctree, "_resume", lambda h: False)
    with pytest.raises(OSError, match="could not be resumed"):
        proctree.Tree([sys.executable, "-c", "pass"], stdin=subprocess.DEVNULL)
    assert started[0].poll() is not None


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the process tree, read in /proc")
def test_on_linux_a_grandchild_that_left_the_group_is_stopped_too(tmp_path):
    pidfile = tmp_path / "held.pid"
    code = ("import subprocess, sys\nsubprocess.run([sys.executable, '-c', sys.argv[1]], start_new_session=True, "
            "stdin=subprocess.DEVNULL)\n")
    with proctree.Tree([sys.executable, "-c", code, holder(pidfile)], stdin=subprocess.DEVNULL) as tree:
        _wait_for(pidfile)
        tree.kill()
        assert _nothing_left(pidfile)


# --- the modules that start and stop a child through it ---

BOUND = 4   # seconds a child has before its module stops it: two Pythons started, on a loaded machine


def _stopped_by_formats(argv, tmp_path, monkeypatch):
    f = formats.Format(id="slow", globs=[], cls="private", version="v", check=argv, timeout=BOUND)
    assert formats.run_one(f, tmp_path).status == "timeout"


def _stopped_by_depprobes(argv, tmp_path, monkeypatch):
    p = {"argv": argv, "timeout": float(BOUND), "ok_exit": [0]}
    assert depprobes.probe_command(p, None)[0] == "TIMEOUT"


def _stopped_by_nightqueue(argv, tmp_path, monkeypatch):
    assert nq.default_runner(argv, tmp_path, BOUND).timed_out


def _stopped_by_cbm(argv, tmp_path, monkeypatch):
    """A server that never answers and runs on once its input is closed."""
    monkeypatch.setattr(cbm, "ensure_off", lambda: [])
    monkeypatch.setattr(cbm, "_argv", lambda: argv)
    with pytest.raises(cbm.CbmError, match="no answer"):
        cbm.Session(start_timeout=BOUND)


def _stopped_by_engineclone(argv, tmp_path, monkeypatch):
    with pytest.raises(subprocess.TimeoutExpired):
        engineclone.bounded(argv, timeout=BOUND, stdin=subprocess.DEVNULL)


def _stopped_by_ship(argv, tmp_path, monkeypatch):
    r = ship.run(argv, tmp_path, BOUND)
    assert r.rc == 124 and "its process tree stopped" in r.err


def _stopped_by_targeted(argv, tmp_path, monkeypatch):
    monkeypatch.setattr(targeted, "commands", lambda *a: [(tmp_path, argv)])
    log = tmp_path / "pytest.log"
    assert targeted.run_logged(tmp_path, ["tests/test_a.py"], log, BOUND) == (124, True)
    assert "its process tree killed" in log.read_text(encoding="utf-8")


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the process tree, read in /proc")
@pytest.mark.parametrize("stopped_by", [_stopped_by_engineclone, _stopped_by_ship, _stopped_by_targeted],
                         ids=lambda f: f.__name__.removeprefix("_stopped_by_"))
def test_on_linux_a_module_stops_what_left_its_childs_group(tmp_path, monkeypatch, stopped_by):
    """git's own detached maintenance, a test's server: a session of its own is no way out at the bound."""
    pidfile = tmp_path / "held.pid"
    code = ("import subprocess, sys\nsubprocess.run([sys.executable, '-c', sys.argv[1]], start_new_session=True, "
            "stdin=subprocess.DEVNULL)\n")
    stopped_by([sys.executable, "-c", code, holder(pidfile)], tmp_path, monkeypatch)
    if not pidfile.exists():
        pytest.skip("the machine was too loaded for the child to start within its bound")
    assert _nothing_left(pidfile)


@pytest.mark.parametrize("stopped_by", [_stopped_by_formats, _stopped_by_depprobes, _stopped_by_nightqueue,
                                        _stopped_by_cbm, _stopped_by_engineclone, _stopped_by_ship,
                                        _stopped_by_targeted], ids=lambda f: f.__name__.removeprefix("_stopped_by_"))
def test_a_module_that_stops_its_child_leaves_nothing_behind(tmp_path, monkeypatch, stopped_by):
    pidfile = tmp_path / "held.pid"
    stopped_by(_restarter(pidfile), tmp_path, monkeypatch)
    if not pidfile.exists():
        pytest.skip("the machine was too loaded for the child to start within its bound")
    assert _nothing_left(pidfile)
