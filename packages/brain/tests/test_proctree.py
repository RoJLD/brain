"""A child stopped with every process it started (brain.proctree, wi-brain-kill-tree-job-object), and the four modules
that start and stop theirs through it: brain.formats, brain.depprobes, brain.cbm and brain.nightqueue."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from brain import cbm, depprobes, formats, proctree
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


def _starts(code) -> list[str]:
    """A program that starts ``code`` in the background and ends."""
    return [sys.executable, "-c", "import subprocess, sys\nsubprocess.Popen([sys.executable, '-c', sys.argv[1]], "
            "stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n", code]


def test_a_sweep_stops_what_a_child_that_ended_left_running(tmp_path):
    pidfile = tmp_path / "held.pid"
    with proctree.Tree(_starts(holder(pidfile)), stdin=subprocess.DEVNULL) as tree:
        assert tree.child.wait(timeout=60) == 0
        _wait_for(pidfile)
        assert tree.left() >= 1 and tree.sweep(0.5) >= 1
        assert _nothing_left(pidfile) and tree.left() == 0


def test_a_sweep_lets_what_ends_in_time_end(tmp_path):
    """A job a session starts at its end (the memory's sync) is waited for, never cut."""
    done = tmp_path / "done"
    code = f"import time; time.sleep(1.5); open({str(done)!r}, 'w').write('whole')"
    with proctree.Tree(_starts(code), stdin=subprocess.DEVNULL) as tree:
        assert tree.child.wait(timeout=60) == 0
        t = time.monotonic()
        assert tree.sweep(60) == 0 and time.monotonic() - t < 50
    assert done.read_text(encoding="utf-8") == "whole"


def test_the_group_is_counted_from_proc_whatever_its_names(tmp_path):
    """A program's name is cut at 15 bytes, inside a letter too, and may hold a parenthesis; a zombie is over."""
    for pid, stat in ((10, b"10 (caf\xc3) S 1 77 77 0"), (11, b"11 (a) b) R 1 77 77 0"), (12, b"12 (x) Z 1 77 77 0"),
                      (13, b"13 (y) S 1 78 78 0")):
        (tmp_path / str(pid)).mkdir()
        (tmp_path / str(pid) / "stat").write_bytes(stat)
    assert proctree._in_group(77, tmp_path) == 2 and proctree._in_group(5, tmp_path) == 0
    assert proctree.descendants(1, tmp_path) and set(proctree.descendants(1, tmp_path)) == {10, 11, 12, 13}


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


# --- the four modules that start and stop a child through it ---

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


@pytest.mark.parametrize("stopped_by", [_stopped_by_formats, _stopped_by_depprobes, _stopped_by_nightqueue,
                                        _stopped_by_cbm], ids=lambda f: f.__name__.removeprefix("_stopped_by_"))
def test_a_module_that_stops_its_child_leaves_nothing_behind(tmp_path, monkeypatch, stopped_by):
    pidfile = tmp_path / "held.pid"
    stopped_by(_restarter(pidfile), tmp_path, monkeypatch)
    if not pidfile.exists():
        pytest.skip("the machine was too loaded for the child to start within its bound")
    assert _nothing_left(pidfile)


def test_formats_keeps_the_kill_other_modules_call(tmp_path):
    """brain.engineclone, brain.ship and brain.targeted start a plain Popen and call brain.formats._kill_tree(proc)."""
    pidfile = tmp_path / "held.pid"
    group = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    proc = subprocess.Popen([sys.executable, "-c", holder(pidfile)], stdin=subprocess.DEVNULL, **group)
    _wait_for(pidfile)
    formats._kill_tree(proc)
    assert proc.wait(timeout=30) is not None and _nothing_left(pidfile)
