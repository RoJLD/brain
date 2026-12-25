"""How the suite itself runs (conftest's own hooks, wi-brain-test-speed-2)."""

import ast
import os
from pathlib import Path
from types import SimpleNamespace

import conftest
import pytest


class _Config:
    def __init__(self, dist, numprocesses, xdist=True, maxschedchunk=None):
        self.option = SimpleNamespace(dist=dist, numprocesses=numprocesses, maxschedchunk=maxschedchunk)
        self.pluginmanager = SimpleNamespace(hasplugin=lambda name: xdist and name == "xdist")

    def getoption(self, name, default=None):
        return getattr(self.option, name, default)


def _dist(dist, numprocesses, xdist=True, maxschedchunk=None, keep_temproot=False):
    """The --dist the hook leaves; the PYTEST_DEBUG_TEMPROOT it may set (a run given --basetemp has none) put back
    unless ``keep_temproot``: it would point the later tests' pytest children at a deleted folder."""
    before = os.environ.get("PYTEST_DEBUG_TEMPROOT")
    config = _Config(dist, numprocesses, xdist, maxschedchunk)
    try:
        conftest.pytest_cmdline_main(config)
    finally:
        if not keep_temproot and before is None:
            os.environ.pop("PYTEST_DEBUG_TEMPROOT", None)
        elif not keep_temproot:
            os.environ["PYTEST_DEBUG_TEMPROOT"] = before
    return config.option.dist


def test_parallel_runs_steal_work_unless_told_otherwise():
    """-n N or -n auto with no --dist: worksteal; an explicit --dist is kept, and load when --maxschedchunk asks for
    it; no -n, -n 0 or no xdist: one process."""
    assert _dist("no", 16) == "worksteal"
    assert _dist("no", "auto") == "worksteal"
    assert _dist("load", 16) == "load" and _dist("loadfile", "auto") == "loadfile"
    assert _dist("no", 4, maxschedchunk=1) == "no"   # xdist then makes it load, with that chunk
    assert _dist("no", None) == "no" and _dist("no", 0) == "no"
    assert _dist("no", 16, xdist=False) == "no"


def test_the_hook_runs_before_xdist_turns_no_dist_into_load(pytestconfig):
    """The hook only works ahead of xdist's own pytest_cmdline_main, which turns dist "no" into "load": were it to run
    after (its tryfirst dropped, xdist's hooks reordered), every -n run would silently go back to load."""
    xdist = pytestconfig.pluginmanager.get_plugin("xdist")
    if xdist is None:
        return   # no xdist: nothing to order against
    order = [impl.plugin for impl in reversed(pytestconfig.hook.pytest_cmdline_main.get_hookimpls())]
    ours = next(i for i, p in enumerate(order)
                if Path(getattr(p, "__file__", "") or ".").resolve() == Path(conftest.__file__).resolve())
    assert ours < order.index(xdist)


def test_brain_test_workers_sets_what_n_auto_means(monkeypatch):
    """BRAIN_TEST_WORKERS: the count -n auto starts; unset or blank: one per CPU thread, psutil installed or not
    (xdist would count physical cores with it), unless xdist's own variable is set (None: xdist answers); anything
    but a whole number is a usage error, not a silent default."""
    monkeypatch.delenv("BRAIN_TEST_WORKERS", raising=False)
    monkeypatch.delenv("PYTEST_XDIST_AUTO_NUM_WORKERS", raising=False)
    assert conftest.pytest_xdist_auto_num_workers(None) == os.cpu_count()
    monkeypatch.setenv("PYTEST_XDIST_AUTO_NUM_WORKERS", "5")
    assert conftest.pytest_xdist_auto_num_workers(None) is None
    monkeypatch.delenv("PYTEST_XDIST_AUTO_NUM_WORKERS")
    for raw, workers in (("24", 24), (" 8 ", 8), ("0", 0), ("", os.cpu_count()), ("  ", os.cpu_count())):
        monkeypatch.setenv("BRAIN_TEST_WORKERS", raw)
        assert conftest.pytest_xdist_auto_num_workers(None) == workers
    for raw in ("many", "-2", "1.5"):
        monkeypatch.setenv("BRAIN_TEST_WORKERS", raw)
        with pytest.raises(pytest.UsageError, match="a whole number of workers"):
            conftest.pytest_xdist_auto_num_workers(None)


def _temp(monkeypatch, root=None, basetemp=None, temproot=None):
    for var, value in (("BRAIN_TEST_ROOT", root), ("PYTEST_DEBUG_TEMPROOT", temproot)):
        if value is None:
            monkeypatch.delenv(var, raising=False)
        else:
            monkeypatch.setenv(var, str(value))
    config = SimpleNamespace(getoption=lambda name, default=None: basetemp if name == "basetemp" else default)
    conftest.temp_under_test_root(config)
    return os.environ.get("PYTEST_DEBUG_TEMPROOT")


def _unset_after(monkeypatch, *names):
    """Each of ``names`` comes back as it was after the test, absent included: monkeypatch.delenv records nothing for
    a variable that is absent, and temp_under_test_root writes os.environ itself."""
    for name in names:
        monkeypatch.setenv(name, "x")
        monkeypatch.delenv(name)


def test_brain_test_root_holds_pytests_temp_folders(tmp_path, monkeypatch):
    """BRAIN_TEST_ROOT: pytest's temp root is <root>/tmp (made, absolute); unset or blank: the system's, untouched; an
    explicit --basetemp or PYTEST_DEBUG_TEMPROOT wins."""
    import tempfile
    _unset_after(monkeypatch, "BRAIN_TEST_ROOT", "PYTEST_DEBUG_TEMPROOT")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "own-temp"))   # not a shared /tmp: pytest's default kept
    root = tmp_path / "brain-tests"
    assert _temp(monkeypatch) is None
    assert _temp(monkeypatch, root="  ") is None
    assert _temp(monkeypatch, root=root) == str(root / "tmp") and (root / "tmp").is_dir()
    assert _temp(monkeypatch, root=root, basetemp=str(tmp_path / "bt")) is None
    assert _temp(monkeypatch, root=root, temproot=tmp_path / "mine") == str(tmp_path / "mine")
    monkeypatch.setenv("BRAIN_TEST_ROOT", str(root))
    assert conftest.test_root_dir("venvs") == root / "venvs" and (root / "venvs").is_dir()
    monkeypatch.chdir(tmp_path)   # a relative root is made absolute: subprocesses run from other folders
    monkeypatch.setenv("BRAIN_TEST_ROOT", "rel")
    assert conftest.test_root_dir("venvs") == (tmp_path / "rel" / "venvs").resolve()
    monkeypatch.delenv("BRAIN_TEST_ROOT")
    assert conftest.test_root_dir("venvs") is None


def test_without_brain_test_root_a_shared_tmp_is_left_for_the_lot_root(tmp_path, monkeypatch):
    """wi-brain-pytest-basetemp: BRAIN_TEST_ROOT unset and pytest's default the shared /tmp (a RAM tmpfs held
    ~300 000 files of pytest-of-<user>): the temp root is ~/.cache/brain-tmp/pytest; --basetemp still wins."""
    import tempfile

    from brain import tempsweep
    _unset_after(monkeypatch, "BRAIN_TEST_ROOT", "PYTEST_DEBUG_TEMPROOT")
    (tmp_path / "tmp").mkdir()
    monkeypatch.setattr(tempsweep, "SHARED_TEMPS", (str(tmp_path / "tmp"),))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "tmp"))
    assert _temp(monkeypatch) == str(tmp_path / "xdg-cache" / "brain-tmp" / "pytest")
    assert _temp(monkeypatch, basetemp=str(tmp_path / "bt")) is None


def test_the_cmdline_hook_moves_the_temp_root(tmp_path, monkeypatch):
    """pytest_cmdline_main itself applies BRAIN_TEST_ROOT (the hook pytest runs before any temp folder exists)."""
    _unset_after(monkeypatch, "BRAIN_TEST_ROOT", "PYTEST_DEBUG_TEMPROOT")
    monkeypatch.setenv("BRAIN_TEST_ROOT", str(tmp_path / "root"))
    _dist("no", 16, keep_temproot=True)
    assert os.environ.get("PYTEST_DEBUG_TEMPROOT") == str(tmp_path / "root" / "tmp")


def test_pytest_asks_brain_test_workers_before_xdist(pytestconfig, monkeypatch):
    """The hook pytest calls for -n auto answers with BRAIN_TEST_WORKERS ahead of xdist's own (firstresult), and over
    xdist's PYTEST_XDIST_AUTO_NUM_WORKERS; unset, xdist's answer comes back."""
    if not pytestconfig.pluginmanager.hasplugin("xdist"):
        return   # no xdist: no -n
    ask = pytestconfig.hook.pytest_xdist_auto_num_workers
    monkeypatch.setenv("PYTEST_XDIST_AUTO_NUM_WORKERS", "5")
    monkeypatch.setenv("BRAIN_TEST_WORKERS", "3")
    assert ask(config=pytestconfig) == 3
    monkeypatch.delenv("BRAIN_TEST_WORKERS")
    assert ask(config=pytestconfig) == 5


def test_only_git_bashs_own_line_about_tmp_is_not_the_hooks_word():
    """conftest.hook_stderr: '' for nothing, or for that one line, in text or in bytes; anything else comes back
    whole, that line included, so a hook that says a word still fails its test."""
    def said(err):
        return conftest.hook_stderr(SimpleNamespace(stderr=err))
    tmp = "bash.exe: warning: could not find /tmp, please create!\n"
    for quiet in ("", tmp, "/usr/bin/bash" + tmp[len("bash.exe"):]):
        assert said(quiet) == said(quiet.encode()) == "", quiet
    for word in ("a word\n", tmp + "a word\n", "a word\n" + tmp, tmp + tmp, tmp.strip() + " and more\n",
                 "bash.exe: warning: setlocale: LC_ALL: cannot change locale\n", "zsh" + tmp[len("bash.exe"):]):
        assert said(word) == said(word.encode()) == word, word


def _translated_crlf(source: str) -> list[int]:
    """The lines of ``source`` that write a text holding a carriage return through write_text without ``newline``."""
    return [n.lineno for n in ast.walk(ast.parse(source))
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "write_text"
            and not any(k.arg == "newline" for k in n.keywords)
            and any(isinstance(c, ast.Constant) and isinstance(c.value, str) and "\r" in c.value for c in ast.walk(n))]


def test_no_fixture_writes_crlf_through_text_mode():
    """On Windows text mode writes "\\r\\n" as "\\r\\r\\n", so a CRLF fixture written with write_text holds a blank line
    per line there, which Linux never shows (lesson les-brain-crlf-fixture-text-mode): write_bytes, or newline=""."""
    assert _translated_crlf('p.write_text("a\\r\\n")\np.write_text(f"{x}\\r\\n", encoding="utf-8")\n') == [1, 2]
    for sound in ('p.write_text("a\\r\\n", newline="")', 'p.write_bytes(b"a\\r\\n")', 'p.write_text("a\\n")'):
        assert _translated_crlf(sound) == [], sound
    here = Path(__file__).resolve().parent
    found = {f.name: lines for folder in (here, here.parents[2] / "tests") for f in sorted(folder.rglob("*.py"))
             if (lines := _translated_crlf(f.read_text(encoding="utf-8")))}
    assert not found, f"a CRLF fixture goes through write_bytes, or write_text(..., newline=''): {found}"
