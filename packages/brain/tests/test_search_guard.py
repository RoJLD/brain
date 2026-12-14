"""The search guard (wi-brain-orphan-process-watch, part 1): a file search or a recursive grep from the root of the
machine or of a drive is refused and a bounded path named; a bounded one passes; guard.sh's pre-filter starts the
Python for every refused shape, and the override lifts it."""

import pytest
import test_guards
from test_guards import _needs_python, bash, pwsh

from brain import guards

plat = test_guards.plat   # test_guards' platform fixture

REFUSED = ["find / -name foo", "find / -type f -name '*.log'", "cd / && find . -name x", "find -L / -name x",
           "grep -rn foo /", "grep -R foo /*", "grep --recursive foo / src", "grep -r -e x /",
           "egrep -r x /", "rgrep x /", "rg foo /", "rg -i foo / --hidden", "ag foo /", "fd x /",
           "fd -e log x /c", "fd x --search-path /", "ls -R /", "tree /", "find /c -name x", "find /mnt/d -name x",
           "find C:/ -name x", "timeout 600 grep -r x /", "nohup find / -name x &", "bash -c 'find / -name x'",
           "sudo find / -name x", "cd / && grep -r x", "cd / && rg x"]
PASSED = ["find . -name x", "find /etc -name x", "find / -maxdepth 2 -name x", "find / -maxdepth 3 -name x",
          "grep -rn foo src", "grep -n foo /etc/hosts", "grep x /", "rg foo", "rg --max-depth 2 foo /",
          "rg -d 1 foo /", "fd x src", "fd -d 2 x /", "ls /", "ls -la /", "tree -L 2 /", "grep -r / src",
          "grep -rF / src", "rg / src", "find /srv/proj -name x", "grep -r foo /c/work/proj"]


@pytest.mark.parametrize("command", REFUSED)
def test_a_search_from_a_root_is_refused_and_names_a_bounded_path(plat, command):
    reason = bash(plat, command)
    assert reason and "search over the whole machine" in reason, command
    assert "bounded path" in reason and "-maxdepth" in reason


@pytest.mark.parametrize("command", PASSED)
def test_a_bounded_search_passes(plat, command):
    assert guards.check_search(guards.calls(command, str(plat))) is None, command


def test_the_refusal_names_the_folder_of_the_call(plat):
    reason = guards.check_search(guards.calls("find / -name x", str(plat)))
    assert str(plat) in reason
    home = guards.check_search(guards.calls("cd / && find . -name x", str(plat)))
    assert "the folder it runs in" not in home and ". in /" in home


@pytest.mark.parametrize("command", ["find / -maxdepth 4 -name x", "rg --max-depth 9 x /", "tree -L 5 /"])
def test_a_deep_bound_is_no_bound(plat, command):
    assert guards.check_search(guards.calls(command, str(plat)))


@pytest.mark.parametrize("command", ["Get-ChildItem -Path C:\\ -Recurse -Filter x.log", "gci C:\\ -rec",
                                     "Get-ChildItem / -Recurse", "dir D:/ -Recurse"])
def test_powershell_recursive_listing_from_a_drive_root_is_refused(plat, command):
    reason = pwsh(plat, command)
    assert reason and "search over the whole machine" in reason, command


@pytest.mark.parametrize("command", ["Get-ChildItem -Path C:\\ -Recurse -Depth 2", "gci . -Recurse",
                                     "Get-ChildItem C:\\", "Get-ChildItem -Path C:\\work\\proj -Recurse"])
def test_powershell_bounded_listing_passes(plat, command):
    assert guards.check_search(guards.calls(command, str(plat), True), True) is None, command


def test_the_override_lifts_the_search_guard(plat, monkeypatch):
    monkeypatch.setenv(guards.ALLOW_ENV, "search")
    assert bash(plat, "find / -name x") is None
    monkeypatch.setenv(guards.ALLOW_ENV, "search:root")
    assert bash(plat, "grep -r x /") is None


def test_the_search_guard_is_a_named_guard():
    assert "search" in guards.GUARDS


def test_the_prefilter_starts_python_for_every_refused_shape():
    shapes = [c for c in REFUSED if not c.startswith("cd /")]
    assert all(_needs_python(shapes)), [c for c, s in zip(shapes, _needs_python(shapes), strict=True) if not s]
    assert all(_needs_python(["cd / && grep -r x", "cd / && rg x", "ls -R C:\\\\"]))


def test_the_prefilter_still_skips_a_bounded_read():
    assert _needs_python(["grep -rn foo src", "rg foo", "ls -la", "grep -n x /etc/hosts"]) == [False] * 4
