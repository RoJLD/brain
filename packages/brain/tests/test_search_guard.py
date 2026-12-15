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
    assert ". in " in home   # the folder a cd / leaves: / here, the drive's root on Windows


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


QUOTED = ["grep -r x '/'", "rg x '/'", "ls -R '/'", "fd x --search-path=/", "fd x --base-directory=/",
          "R=/; grep -r x $R", "rg x /.", "rg x //", "grep -r x /usr/..", "ack -r foo /", "ag -g name /"]
PS_QUOTED = ["Get-ChildItem 'C:\\' -Recurse -Filter *.log", "Get-ChildItem -Path:C:\\ -Recurse",
             "Get-ChildItem C:\\ -Re", "tree C:\\ /f"]


@pytest.mark.parametrize("command", QUOTED)
def test_quoted_assigned_and_dotted_roots_are_refused(plat, command):
    assert bash(plat, command), command


@pytest.mark.parametrize("command", PS_QUOTED)
def test_powershell_quoted_colon_and_abbreviated_shapes_are_refused(plat, command):
    assert pwsh(plat, command), command


def test_powershell_value_parameters_are_no_paths():
    assert guards._gci_paths(["-Recurse", "-ea", "0"]) == (["."], False)
    assert guards._gci_paths(["-Recurse", "-ErrorAction", "SilentlyContinue"]) == (["."], False)


@pytest.mark.parametrize("command", ['find /v /c "" notes.txt', 'find /i "x" f.txt'])
def test_windows_find_exe_in_powershell_is_no_search(plat, command):
    assert guards.check_search(guards.calls(command, str(plat), True), True) is None


def test_the_prefilter_starts_python_for_quoted_and_dotted_roots():
    shapes = QUOTED + [c.replace("\\", "\\\\") for c in PS_QUOTED]
    started = _needs_python(shapes)
    assert all(started), [c for c, s in zip(shapes, started, strict=True) if not s]


def test_the_prefilter_still_skips_a_bounded_read():
    assert _needs_python(["grep -rn foo src", "rg foo", "ls -la", "grep -n x /etc/hosts"]) == [False] * 4


# --- the review of 2026-12-14 (RoJLD/brain #461) ----------------------------------------------------------------------
# PowerShell's current-drive root and backslash paths, as the hook's JSON carries them (one backslash: \\ in the JSON)
PS_BACKSLASH = ["Get-ChildItem \\ -Recurse -Filter foo.exe", "gci -Path \\ -Recurse", "Get-ChildItem -Path:\\ -Recurse",
                "Get-ChildItem '\\' -Recurse", 'Get-ChildItem "\\" -Recurse', "Get-ChildItem \\* -Recurse",
                "Get-ChildItem ..\\..\\..\\..\\..\\..\\..\\..\\..\\..\\..\\..\\.. -Recurse", "dir \\ -Recurse",
                "Get-ChildItem \\.\\ -Recurse", "Get-ChildItem C:\\.\\ -Recurse", "Get-ChildItem \\.\\* -Recurse",
                "Get-ChildItem \\.\\.\\ -Recurse"]   # dot parts: the review of brain #467


def test_the_prefilter_starts_python_for_dotted_roots_in_bash():
    shapes = ["grep -r x /./", "ls -R /./", "rg x /./.", "find /c/./ -name x",
              "rg x />/dev/null", "rg x /./</dev/null", "rg x /./{,}", "grep -r x ..>/dev/null"]   # round 2's
    assert all(_needs_python(shapes)), [c for c, s in zip(shapes, _needs_python(shapes), strict=True) if not s]
    assert _needs_python(["grep -r x ./src", "rg x /.config/x"]) == [False, False]


@pytest.mark.parametrize("command", ["grep -r x /./", "ls -R /./", "rg x /./.", "rg x /mnt/c/./",
                                     "grep -r x /cygdrive/c/.", "rg x C:/./"])
def test_dotted_roots_in_bash_are_refused(plat, command):
    assert bash(plat, command), command


def test_a_dot_part_is_dropped_before_a_drive_root_is_matched():
    assert guards._root("C:\\.\\", "/w") and guards._root("/mnt/c/./", "/w") and guards._root("\\.\\", "/w")
    assert not guards._root("/./etc", "/w") and not guards._root("./src", "/w") and not guards._root("/.git", "/w")


def test_the_prefilter_starts_python_for_powershells_backslash_roots():
    started = _needs_python(PS_BACKSLASH)   # each command as written, json.dumps doubling its backslash once
    assert all(started), [c for c, s in zip(PS_BACKSLASH, started, strict=True) if not s]
    assert _needs_python(["Get-ChildItem C:\\work\\proj -Recurse", "gci src\\lib -Recurse"]) == [False, False]


@pytest.mark.parametrize("command", PS_BACKSLASH)
def test_powershells_backslash_roots_are_refused(plat, command):
    reason = pwsh(plat, command)
    assert reason and "search over the whole machine" in reason, command


@pytest.mark.parametrize("command", ["Get-ChildItem C:\\ -Recurse:$true", "gci C:\\ -r:$True -Filter x",
                                     "Get-ChildItem -Path C:\\ -Recurse:$x"])
def test_a_recurse_switch_given_true_is_recursion(plat, command):
    assert pwsh(plat, command), command


@pytest.mark.parametrize("command", ["Get-ChildItem C:\\ -Recurse:$false", "gci C:\\ -Recurse:0"])
def test_a_recurse_switch_given_false_is_no_recursion(plat, command):
    assert guards.check_search(guards.calls(command, str(plat), True), True) is None, command


def test_rgs_glob_is_a_filter_not_the_pattern(plat):
    assert guards.check_search(guards.calls("rg -g '*.py' / src", str(plat))) is None   # / is the pattern
    assert guards.check_search(guards.calls("rg --glob '*.py' / src", str(plat))) is None
    assert guards.check_search(guards.calls("cd / && rg -g '*.py' foo", str(plat)))       # foo from /
    assert guards.check_search(guards.calls("rg -g '*.py' foo /", str(plat)))
    assert guards.check_search(guards.calls("ag -g name /", str(plat)))   # ag's and ack's -g gives the pattern
    assert guards.check_search(guards.calls("ack -g name /", str(plat)))
