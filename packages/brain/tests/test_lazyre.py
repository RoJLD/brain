"""brain.lazyre (wi-brain-guard-faster): a module-level regex compiled at its first use answers as re.compile's; every one
of the engine compiles, and none is given to what takes only a re.Pattern."""

import ast
import copy
import importlib
import re
from pathlib import Path

import pytest
from brain import lazyre

SRC = Path(lazyre.__file__).resolve().parent
USERS = sorted(f.stem for f in SRC.glob("*.py") if f.stem != "lazyre" and "lazyre.compile(" in f.read_text(encoding="utf-8"))


def test_it_answers_as_the_compiled_pattern():
    args = (r"(?P<a>b+)|c", re.I)
    lazy, rx = lazyre.compile(*args), re.compile(*args)
    assert "_rx" not in vars(lazy) and lazy.pattern == rx.pattern and "_rx" not in vars(lazy)   # read without a compile
    for text in ("xBBc", "", "zz"):
        assert lazy.findall(text) == rx.findall(text) and lazy.sub("-", text) == rx.sub("-", text)
        assert lazy.split(text) == rx.split(text) and lazy.subn("-", text) == rx.subn("-", text)
        for name in ("search", "match", "fullmatch"):
            a, b = getattr(lazy, name)(text), getattr(rx, name)(text)
            assert (a and (a.span(), a.groupdict())) == (b and (b.span(), b.groupdict()))
        assert [m.span() for m in lazy.finditer(text)] == [m.span() for m in rx.finditer(text)]
    assert (lazy.flags, lazy.groups, dict(lazy.groupindex)) == (rx.flags, rx.groups, dict(rx.groupindex))
    assert lazy.search("xxb", 2) and not lazy.search("bxx", 1)
    assert copy.copy(lazyre.compile("a")).search("a")
    with pytest.raises(AttributeError):
        getattr(lazy, "nothing")
    with pytest.raises(re.error):
        lazyre.compile("(").search("x")


def _lazies(value, seen):
    if isinstance(value, lazyre.Lazy):
        yield value
    elif isinstance(value, (list, tuple, set, frozenset, dict)) and id(value) not in seen:
        seen.add(id(value))
        for v in (value.values() if isinstance(value, dict) else value):
            yield from _lazies(v, seen)


@pytest.mark.parametrize("name", USERS)
def test_every_lazy_pattern_compiles(name):
    """What re.compile checked at import."""
    found = [x for v in vars(importlib.import_module(f"brain.{name}")).values() for x in _lazies(v, set())]
    assert found
    for lazy in found:
        re.compile(lazy.pattern, lazy._flags)


def test_no_lazy_pattern_goes_where_only_a_re_pattern_does():
    """``re.sub(NAME, ...)`` or ``isinstance(NAME, re.Pattern)`` of a lazy pattern would fail in the middle of a check."""
    names = set()
    trees = {f.stem: ast.parse(f.read_text(encoding="utf-8")) for f in SRC.rglob("*.py")}
    for user in USERS:
        for node in trees[user].body:
            if isinstance(node, ast.Assign) and "lazyre.compile(" in ast.unparse(node.value):
                names |= {t.id for t in node.targets if isinstance(t, ast.Name)}
    bad = []
    for stem, tree in trees.items():
        for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call) and n.args):
            what = ast.unparse(call.func)
            if what == "isinstance" and "Pattern" in ast.unparse(call.args[1]):
                bad.append((stem, call.lineno))
            if what.startswith("re.") and what != "re.escape":
                a = call.args[0]
                last = a.id if isinstance(a, ast.Name) else a.attr if isinstance(a, ast.Attribute) else ""
                if last in names:
                    bad.append((stem, call.lineno, last))
    assert not bad, bad
