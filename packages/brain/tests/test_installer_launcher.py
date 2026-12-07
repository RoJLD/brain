"""install.ps1's Set-Launcher: brain.exe is replaced even while a brain runs (Windows refuses to overwrite a running
image; sessions' hooks run it many times a minute, so -Apply failed on its last step on 2026-11-02 and 03)."""
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

INSTALLER = Path(__file__).resolve().parents[1] / "installer" / "install.ps1"
pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="the launcher is copied on Windows only")


def set_launcher(src, dst):
    """Run the installer's own Set-Launcher function on two files; its result: same, copied or swapped."""
    text = INSTALLER.read_text(encoding="utf-8")
    func = re.search(r"^function Set-Launcher\b.*?^}", text, re.S | re.M).group(0)
    script = f"$ErrorActionPreference = 'Stop'\n{func}\nSet-Launcher '{src}' '{dst}'\n"
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def test_identical_launcher_is_left_alone(tmp_path):
    src, dst = tmp_path / "venv-brain.exe", tmp_path / "brain.exe"
    src.write_bytes(b"launcher v1")
    dst.write_bytes(b"launcher v1")
    assert set_launcher(src, dst) == "same"
    assert not (tmp_path / "brain.exe.new").exists()


def test_new_launcher_is_copied(tmp_path):
    src, dst = tmp_path / "venv-brain.exe", tmp_path / "brain.exe"
    src.write_bytes(b"launcher v2")
    assert set_launcher(src, dst) == "copied"
    dst.write_bytes(b"launcher v1")
    assert set_launcher(src, dst) == "copied"
    assert dst.read_bytes() == b"launcher v2" and not (tmp_path / "brain.exe.new").exists()


def test_running_launcher_is_swapped_then_cleaned(tmp_path):
    src, dst = tmp_path / "venv-brain.exe", tmp_path / "brain.exe"
    src.write_bytes(b"launcher v2")
    shutil.copy(Path(r"C:\Windows\System32\PING.EXE"), dst)  # a real image, locked while it runs
    running = subprocess.Popen([str(dst), "-n", "30", "127.0.0.1"], stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
    try:
        assert set_launcher(src, dst) == "swapped"
        assert dst.read_bytes() == b"launcher v2"
        assert len(list(tmp_path.glob("brain.exe.old-*"))) == 1
    finally:
        running.kill()
        running.wait()
    assert set_launcher(src, dst) == "same"  # the next run removes the old launcher once nothing runs it
    assert not list(tmp_path.glob("brain.exe.old-*"))


# --- wi-brain-release-apply-launcher-swap: a launcher held open by the brain started from it ---

OLD_ENGINE = "import importlib.metadata as m, sys\n"
NEW_ENGINE = "import brain, importlib.metadata as m, sys\n"   # pip's launcher imports brain first (brain.cli)


def hold(launcher: Path, engine: str = OLD_ENGINE) -> subprocess.Popen:
    """A brain started from ``launcher``, as brain release apply is from <BRAIN_HOME>/bin/brain.exe: Python runs the
    launcher's archive from sys.path[0], and an importlib.metadata lookup (brain.skew's, a dependency's) opens it
    and keeps it open until the process exits, so it can be neither replaced nor renamed (seen at 0.7.1 and 0.8.1)."""
    with zipfile.ZipFile(launcher, "w") as z:
        z.writestr("__main__.py", engine + "list(m.distributions())\nprint('ready', flush=True)\nsys.stdin.read()\n")
    held = subprocess.Popen([sys.executable, str(launcher)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    if held.stdout.readline().strip() != "ready":
        held.kill()
        held.wait(timeout=30)
        pytest.fail(f"the fake launcher {launcher} did not start (exit {held.returncode})")
    return held


def release(held: subprocess.Popen) -> None:
    held.stdin.close()
    held.wait(timeout=30)


def test_a_held_launcher_is_left_pending_not_failed(tmp_path):
    src, dst = tmp_path / "venv-brain.exe", tmp_path / "brain.exe"
    src.write_bytes(b"launcher v2")
    held = hold(dst)
    try:
        before = dst.read_bytes()
        assert set_launcher(src, dst) == "pending"   # it threw after its four retries before
        assert dst.read_bytes() == before and (tmp_path / "brain.exe.new").read_bytes() == b"launcher v2"
    finally:
        release(held)
    assert set_launcher(src, dst) == "copied"   # the next run completes it
    assert dst.read_bytes() == b"launcher v2" and not (tmp_path / "brain.exe.new").exists()


def test_a_pending_swap_completed_elsewhere_is_cleaned(tmp_path):
    src, dst = tmp_path / "venv-brain.exe", tmp_path / "brain.exe"
    src.write_bytes(b"launcher v2")
    dst.write_bytes(b"launcher v2")
    (tmp_path / "brain.exe.new").write_bytes(b"launcher v2")
    assert set_launcher(src, dst) == "same"
    assert not (tmp_path / "brain.exe.new").exists()


def test_update_s_own_swap_is_left_pending_too(tmp_path):
    from brain import update
    src, dst = tmp_path / "venv-brain.exe", tmp_path / "brain.exe"
    src.write_bytes(b"launcher v2")
    held = hold(dst)
    try:
        assert update.set_launcher(src, dst) == "pending"
        assert (tmp_path / "brain.exe.new").is_file()
    finally:
        release(held)
    assert update.set_launcher(src, dst) == "copied" and not (tmp_path / "brain.exe.new").exists()


def test_a_brain_started_from_its_launcher_no_longer_holds_it(tmp_path):
    """The cause: brain drops the launcher's archive from sys.path on import, so a brain release apply run from
    <BRAIN_HOME>/bin/brain.exe lets its installer swap that launcher."""
    src, dst = tmp_path / "venv-brain.exe", tmp_path / "brain.exe"
    src.write_bytes(b"launcher v2")
    held = hold(dst, NEW_ENGINE)
    try:
        assert set_launcher(src, dst) == "copied"
        assert dst.read_bytes() == b"launcher v2" and not (tmp_path / "brain.exe.new").exists()
    finally:
        release(held)


def test_brain_drops_only_a_launcher_from_sys_path(tmp_path):
    probe = "import sys; sys.path.insert(0, {!r}); import brain; print(sys.path[0])"
    for first, dropped in ((str(tmp_path / "brain.exe"), True), (str(tmp_path / "src"), False)):
        r = subprocess.run([sys.executable, "-c", probe.format(first)], capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr
        assert (r.stdout.strip() != first) is dropped
    bundle = tmp_path / "bundle.exe"   # brain imported from the archive itself (a frozen bundle): it stays
    with zipfile.ZipFile(bundle, "w") as z:
        z.write(Path(__import__("brain").__file__), "brain/__init__.py")
    r = subprocess.run([sys.executable, "-I", "-c", probe.format(str(bundle)) + "; print(brain.__file__)"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.split() == [str(bundle), str(bundle / "brain" / "__init__.py")]
