"""A confirmed command with a terminal of its own inside the cockpit (wi-brain-tui-embedded-terminal): a pty on Linux and
macOS, a ConPTY on Windows (pywinpty), its screen kept by pyte. Both come with the optional extra ``brain[terminal]``;
without it (``missing`` says what) the cockpit offers its other ways: the drawer, a terminal's window, the suspended
screen.

Every run keeps the rules of the others: shown, confirmed, logged as the owner's (UX-9), and only what
brain.commandblocks' ``RUN_POLICY`` lets run. What the command prints there is drawn, never kept nor logged, since a
question may be answered with a secret; what is typed is written to the command and nowhere else. Only such a
command takes typing, never a shell of its own; ``settings.typing`` off leaves the output alone.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import threading

from . import proctree, runstream

ROWS, COLUMNS, HISTORY = 24, 100, 2000
EXTRA = "brain[terminal]"
# the child takes the pty as its controlling terminal, then becomes the command (no Python code between fork and exec)
_TAKE = ("import fcntl,os,sys,termios; fcntl.ioctl(0, termios.TIOCSCTTY, 0); os.execvp(sys.argv[1], sys.argv[1:])")
KEYS = {"enter": "\r", "tab": "\t", "shift+tab": "\x1b[Z", "escape": "\x1b", "backspace": "\x7f", "up": "\x1b[A",
        "down": "\x1b[B", "right": "\x1b[C", "left": "\x1b[D", "home": "\x1b[H", "end": "\x1b[F", "pageup": "\x1b[5~",
        "pagedown": "\x1b[6~", "delete": "\x1b[3~", "insert": "\x1b[2~", "space": " "}


def missing(windows: bool = os.name == "nt") -> list[str]:
    """The packages of the extra this Python lacks; [] when a command can have its terminal here."""
    return [name for name, module in (("pyte", "pyte"), *((("pywinpty", "winpty"),) if windows else ()))
            if importlib.util.find_spec(module) is None]


def key_bytes(key: str, character: str | None) -> str:
    """What a terminal sends for a key as Textual names it; '' for one that has no meaning there."""
    if key in KEYS:
        return KEYS[key]
    if key.startswith("ctrl+") and len(key) == 6 and key[5].isalpha():
        return chr(ord(key[5].lower()) - 96)
    return character if character and character.isprintable() else ""


class Posix:
    def __init__(self, argv: list[str], cwd, env, rows: int, columns: int) -> None:
        import pty
        self.fd, child = pty.openpty()
        self.resize(rows, columns)
        try:
            self.tree = proctree.Tree([sys.executable, "-I", "-c", _TAKE, *argv], cwd=cwd, env=env, stdin=child, stdout=child,
                                      stderr=child)
        except BaseException:
            os.close(self.fd)
            raise
        finally:
            os.close(child)

    def read(self) -> bytes:
        try:
            return os.read(self.fd, 65536)
        except OSError:   # Linux: the last program of the terminal has left
            return b""

    def write(self, text: str) -> None:
        data = text.encode()
        while data:
            data = data[os.write(self.fd, data):]

    def resize(self, rows: int, columns: int) -> None:
        import fcntl
        import struct
        import termios
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))

    def wait(self, timeout: float | None) -> int:
        return self.tree.child.wait(timeout)

    def kill(self) -> None:
        self.tree.kill()

    def close(self) -> None:
        self.tree.close()
        os.close(self.fd)


# what pywinpty's own thread sends for a read that found nothing: no output, and not the end either
_NOTHING = "0011Ignore"


def _take_ctrl_c() -> None:
    """A process started with Ctrl+C ignored (by a shell in the background, say) hands that on to its children, and
    Ctrl+C typed in the terminal would do nothing: give it back before the command starts."""
    import ctypes
    ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)


class Windows:
    """pywinpty's ConPTY."""

    def __init__(self, argv: list[str], cwd, env, rows: int, columns: int) -> None:
        import winpty
        _take_ctrl_c()
        self.proc = winpty.PtyProcess.spawn(argv, cwd=cwd, env=env, dimensions=(rows, columns))

    def read(self) -> bytes:
        """The next output; b"" at the end only: an empty read on the way would stop the reader, and lose the rest."""
        try:
            while True:
                if text := self.proc.read(65536).replace(_NOTHING, ""):
                    return text.encode()
        except (EOFError, OSError):
            return b""

    def write(self, text: str) -> None:
        self.proc.write(text)

    def resize(self, rows: int, columns: int) -> None:
        self.proc.setwinsize(rows, columns)

    def wait(self, timeout: float | None) -> int:
        return self.proc.wait()

    def kill(self) -> None:
        proctree._taskkill(self.proc.pid)

    def close(self) -> None:
        try:
            self.proc.close(force=True)
        finally:   # once the command has ended, pywinpty's close() does nothing and leaves its sockets open
            for name in ("fileobj", "_server"):
                if (sock := getattr(self.proc, name, None)) is not None:
                    sock.close()


class PtyRun(runstream.Run):
    """The runner brain.detail's ``run`` calls with ``tty``: the action's own command in a pty, whose bytes go to
    ``on_bytes``; its next steps, captured, as the drawer's."""

    def __init__(self, on_line, on_bytes) -> None:
        super().__init__(on_line)
        self.on_bytes, self.size = on_bytes, (ROWS, COLUMNS)
        self.pty = None

    def stop(self) -> None:
        super().stop()
        pty = self.pty   # read once the stop is said: a terminal made meanwhile sees one or the other
        if pty is not None:
            pty.kill()

    def write(self, text: str) -> None:
        pty = self.pty
        if pty is not None and text:
            try:
                pty.write(text)
            except (OSError, EOFError):   # the command has just ended
                pass

    def resize(self, rows: int, columns: int) -> None:
        self.size = (rows, columns)
        pty = self.pty
        if pty is not None:
            try:
                pty.resize(rows, columns)
            except Exception:  # noqa: BLE001 - the command has just ended: nothing left to resize
                pass

    def __call__(self, argv: list[str], *, cwd=None, env=None, **kw) -> subprocess.CompletedProcess:
        if "capture_output" in kw:
            return super().__call__(argv, cwd=cwd, env=env, **kw)
        if self.stopped:
            raise OSError("stopped before it started")
        env = {**(os.environ if env is None else env), "TERM": "xterm-256color"}
        pty = (Windows if os.name == "nt" else Posix)(argv, cwd, env, *self.size)
        self.pty = pty
        if self.stopped:   # asked while its terminal was being made
            pty.kill()
        try:
            reader = threading.Thread(target=self._pump, args=(pty,), daemon=True)
            reader.start()
            code = pty.wait(None)
            reader.join(runstream.LINGER_S)
        finally:
            self.pty = None
            pty.close()
        return subprocess.CompletedProcess(argv, code, "", "")

    def _pump(self, pty) -> None:
        while data := pty.read():
            try:
                self.on_bytes(data)
            except Exception:  # noqa: BLE001 - not drawn; still read, or the command would block on a full terminal
                pass
