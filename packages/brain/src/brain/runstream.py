"""A command's output line by line while it runs, and a way to stop it with all it started (the cockpit's drawer, UX-14).
:func:`runner` stands where brain.detail's ``run`` calls ``subprocess.run``: the same arguments and the same answer. Each
line is checked for a secret before it is shown, a private key's block held back whole; the run's answer keeps the text as
it came, which brain.detail cleans before it logs or returns it. No standard input: the drawer shows output only (UX-15).
"""

from __future__ import annotations

import subprocess
import threading
import time

from . import proctree, secretscan

LINGER_S = 1.0   # a program left running may hold the output open: how long its lines are still read


class Run:
    """One run: ``on_line`` gets each shown line; :meth:`stop` ends it, from any thread."""

    def __init__(self, on_line) -> None:
        self.on_line, self.stopped = on_line, False
        self._tree: proctree.Tree | None = None
        self._lock = threading.Lock()

    def stop(self) -> None:
        with self._lock:
            self.stopped = True
            tree = self._tree
        if tree is not None:
            tree.kill()

    def __call__(self, argv: list[str], *, cwd=None, env=None, timeout: float | None = None, **_) -> subprocess.CompletedProcess:
        if self.stopped:
            raise OSError("stopped before it started")
        out: list[str] = []
        with proctree.Tree(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace") as tree:
            with self._lock:
                self._tree = tree
            if self.stopped:
                tree.kill()
            reader = threading.Thread(target=self._read, args=(tree.child.stdout, out), daemon=True)
            reader.start()
            try:
                code = tree.child.wait(timeout)
            except subprocess.TimeoutExpired:
                tree.kill()
                raise
            finally:
                with self._lock:
                    self._tree = None
            deadline = time.monotonic() + LINGER_S
            while reader.is_alive() and time.monotonic() < deadline:
                reader.join(0.05)
        return subprocess.CompletedProcess(argv, code, "".join(list(out)), "")

    def _read(self, stream, out: list[str]) -> None:
        inside = False   # a private key's block
        for raw in stream:
            out.append(raw)
            line = raw.rstrip("\r\n")
            hidden = inside or bool(secretscan.find(line))
            inside = secretscan.in_pem(line, inside)
            self.on_line(secretscan.DROPPED if hidden else line)
