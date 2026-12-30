"""The engine's detached tasks on Windows, started for real by each ``_spawn``: no console window, and they outlive the
hook. The flags alone would not tell: a venv's python.exe is a launcher, and the console window was its child's."""

from __future__ import annotations

import ctypes
import os
import struct
import subprocess
import sys
import time
import venv
from pathlib import Path

import pytest

from brain import compiled, memory, proctree

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="a console and a job object are Windows questions")

SPAWNS = [memory, compiled]
WAIT = 60.0   # seconds a started Python has to answer: it takes one or less, a loaded machine more
KILL_ON_CLOSE, BREAKAWAY_OK = 0x2000, 0x0800
# written under another name, then renamed: the file is there only once whole
TASK = """
import ctypes, os, sys, time
time.sleep(float(sys.argv[2]))
k32 = ctypes.WinDLL("kernel32")
k32.GetConsoleWindow.restype = ctypes.c_void_p
open(sys.argv[1] + ".part", "w").write("window" if k32.GetConsoleWindow() else "none")
os.replace(sys.argv[1] + ".part", sys.argv[1])
"""


@pytest.fixture(scope="module")
def python(tmp_path_factory) -> str:
    """A venv's python.exe, as the installed engine's: the launcher, which starts the real one."""
    home = tmp_path_factory.mktemp("detached") / "venv"
    venv.create(home, with_pip=False)
    return str(home / "Scripts" / "python.exe")


def task(python: str, out: Path, after: float = 0) -> list[str]:
    return [python, "-I", "-c", TASK, str(out), str(after)]


def answer(out: Path, wait: float = WAIT) -> str:
    """What the task wrote; '' when it wrote nothing in ``wait`` seconds."""
    end = time.monotonic() + wait
    while not out.exists():
        if time.monotonic() > end:
            return ""
        time.sleep(0.05)
    return out.read_text()


@pytest.fixture(scope="module")
def measurable(python, tmp_path_factory) -> None:
    """The check sees a console window where there is one: a console of its own, asked hidden so that none shows."""
    out = tmp_path_factory.mktemp("control") / "out"
    hidden = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
    subprocess.run(task(python, out), creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=hidden, timeout=WAIT)
    if answer(out, 0) != "window":
        pytest.skip("no console window can be seen here (a session with no desktop)")


@pytest.mark.parametrize("module", SPAWNS, ids=lambda m: m.__name__)
def test_a_detached_task_has_no_console_window(module, python, measurable, tmp_path):
    module._spawn(task(python, tmp_path / "out"))
    assert answer(tmp_path / "out") == "none"


def parent_in_job(module, argv: list[str], limits: int) -> None:
    """A process that starts ``argv`` through ``module._spawn`` and exits at once, in a job object with ``limits``
    (0: no limit), closed as soon as it exited."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
    job = proctree._create_job()
    assert job
    info = ctypes.create_string_buffer(144 if sys.maxsize > 2**32 else 112)   # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    struct.pack_into("<I", info, 16, limits)   # its LimitFlags
    assert k32.SetInformationJobObject(job, 9, info, len(info)), ctypes.get_last_error()
    code = f"import sys; from {module.__name__} import _spawn; _spawn(sys.argv[1:])"
    env = {**os.environ, "PYTHONPATH": str(Path(module.__file__).parents[1])}
    parent = subprocess.Popen([sys.executable, "-c", code, *argv], env=env, stdin=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW | proctree.CREATE_SUSPENDED)
    handle = proctree._open(parent.pid)
    try:
        assert proctree._assign(job, handle) and proctree._resume(handle)
        assert parent.wait(WAIT) == 0
    finally:
        parent.kill()
        proctree._close(handle)
        proctree._close(job)


@pytest.mark.parametrize("module", SPAWNS, ids=lambda m: m.__name__)
def test_a_detached_task_outlives_a_job_that_kills_on_close(module, python, tmp_path):
    """The hook's case: Claude Code may run it in a job object that ends with it, and lets a process break away."""
    try:
        subprocess.run([python, "-I", "-c", ""], timeout=WAIT,
                       creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_BREAKAWAY_FROM_JOB)
    except OSError:
        pytest.skip("the tests run in a job object that lets nothing break away")
    parent_in_job(module, task(python, tmp_path / "out", after=1), KILL_ON_CLOSE | BREAKAWAY_OK)
    assert answer(tmp_path / "out", 15), "the task ended with its parent's job"
