"""Module-level regexes compiled at their first use, not at import (wi-brain-guard-faster).

The guard hook (brain.guards) is a fresh process on every tool call, and Python keeps no compiled regex on disk: the
hook compiled about 390 of them for a call that used a third. :func:`compile` takes what ``re.compile`` takes and
answers through the same methods (``search``, ``sub``, ``pattern``...): the first one asked for compiles the pattern
and keeps the compiled one's own methods, so a later call costs what it does on a ``re.Pattern``.

It is not a ``re.Pattern``: ``re.sub(X, ...)`` and ``isinstance(X, re.Pattern)`` do not take it, so a module calls the
pattern's methods. A pattern that does not compile raises ``re.error`` at its first use instead of at import;
tests/test_lazyre.py compiles every one of them, and checks both rules on the modules that use it.
"""

from __future__ import annotations

import re

METHODS = ("search", "match", "fullmatch", "split", "findall", "finditer", "sub", "subn")


class Lazy:
    """A regex not compiled yet; its attributes are the compiled pattern's."""

    def __init__(self, pattern: str, flags: int = 0):
        self.pattern = pattern
        self._flags = flags

    def __getattr__(self, name: str):   # only what the instance does not hold: before the first use, then the rest
        if name.startswith("__") or name in ("pattern", "_flags"):   # copy, pickle: no compile, no recursion
            raise AttributeError(name)
        rx = self.__dict__.get("_rx")
        if rx is None:
            rx = re.compile(self.pattern, self._flags)
            self.__dict__.update({m: getattr(rx, m) for m in METHODS}, _rx=rx)   # two threads: the same methods twice
        return rx if name == "_rx" else getattr(rx, name)

    def __repr__(self) -> str:
        return f"lazyre.compile({self.pattern!r}, {int(self._flags)})"


def compile(pattern: str, flags: int = 0) -> Lazy:   # noqa: A001 - read as re.compile
    return Lazy(pattern, flags)
