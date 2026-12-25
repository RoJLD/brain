"""tokenguard.sh's prefilter against the full check (wi-brain-tokenguard-prefilter-gaps): whatever guard.py read refuses
of a Read or a Grep, the prefilter starts Python for, whatever the spelling (an 8.3 name, a link or a junction, a dot
segment, a doubled separator, the working folder itself, the folder $BRAIN_IPC_TOKEN_FILE's file is in); an ordinary
Read or Grep still starts none. Every path is under a temporary BRAIN_HOME with an invented token."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from conftest import hook_stderr
from test_capture import _bash
from test_guards import PLUGIN, decide, payload
from test_tokenguard import TOKEN, _token_refusal, machine  # noqa: F401 - machine: a fixture

from brain import ipcauth

NT = os.name == "nt"


def home() -> str:
    return os.environ["BRAIN_HOME"]


def _starts(calls, raw: bool = False) -> list[bool]:
    """Whether the prefilter starts Python for each call, in this process's environment. The calls never spell the
    words it looks for (a test's name, so its temporary folder's, included): the spelling alone is judged. ``raw``:
    the JSON in UTF-8, as Claude Code writes it, not in json.dumps's \\u escapes."""
    sh = _bash()
    if not sh:
        pytest.skip("no bash")
    lines = "\n".join(json.dumps(p, ensure_ascii=not raw) for p in calls) + "\n"
    assert not any(w in lines.lower() for w in ("ipc", "token", ".brain"))
    script = (f'source "{(PLUGIN / "hooks" / "tokenguard.sh").as_posix()}"; '
              'while IFS= read -r l; do reads_token "$l" && echo 1 || echo 0; done')
    out = subprocess.run([sh, "-c", script], input=lines.encode("utf-8"), capture_output=True, timeout=60)
    assert out.returncode == 0 and hook_stderr(out) == "", out.stderr
    got = [x == b"1" for x in out.stdout.split()]
    assert len(got) == len(calls)
    return got


def _link(target: Path, at: Path) -> str:
    """A folder link at ``at``: a junction on Windows (no right needed), a symbolic link elsewhere."""
    if NT:
        import _winapi
        _winapi.CreateJunction(str(target), str(at))
    else:
        os.symlink(target, at, target_is_directory=True)
    return str(at)


def _short(path) -> str:
    """A path's 8.3 spelling, its last name alone changed; '' where the volume makes none."""
    if not NT:
        return ""
    import ctypes
    buf = ctypes.create_unicode_buffer(1024)
    ctypes.windll.kernel32.GetShortPathNameW(str(path), buf, 1024)
    name = os.path.basename(buf.value)
    return os.path.join(os.path.dirname(str(path)), name) if "~" in name else ""


def _spellings(path: str, beside: str) -> list[str]:
    """The ways to write the folder ``path`` that the file system resolves to it; ``beside``: a folder next to it."""
    s = os.sep
    up = os.path.join(beside, "..", os.path.basename(path))
    out = [path, path + s, path + s + ".", path + s + "." + s, path + s + s, path + s + s + ".",
           os.path.dirname(path) + s + s + os.path.basename(path), path + s + "gone" + s + "..", up]
    if NT:
        out += [path.replace("\\", "/"), path.replace("\\", "/") + "/.", path.upper(), path + ".", path + " ",
                path + "::$INDEX_ALLOCATION", path[2:], "\\\\?\\" + path, f"/mnt/{path[0].lower()}"
                + path[2:].replace("\\", "/"), f"/MNT/{path[0]}" + path[2:].replace("\\", "/"),
                f"\\\\localhost\\{path[0]}$" + path[2:]]
    return out


def _refused(calls) -> list[bool]:
    return [_token_refusal(decide(p)) for p in calls]


def _leaks(calls) -> list[dict]:
    """The calls the full check refuses and the prefilter lets pass without Python."""
    return [p for p, full, starts in zip(calls, _refused(calls), _starts(calls)) if full and not starts]


@pytest.fixture
def folder(machine):   # noqa: F811
    """The working folder, with a folder of it whose name says nothing."""
    (machine / "src").mkdir()
    (machine / "README.md").write_text("x", encoding="utf-8")
    return machine


@pytest.fixture
def key(tmp_path, monkeypatch):
    """The token kept elsewhere: $BRAIN_IPC_TOKEN_FILE names it."""
    f = tmp_path / "longkeysfolder" / "svc-key"
    f.parent.mkdir()
    f.write_text(TOKEN, encoding="utf-8")
    monkeypatch.setenv(ipcauth.ENV, str(f))
    return f


def test_the_home_by_a_link_whatever_is_written_after_it(folder):
    junction = _link(Path(home()), folder / "innocent")
    calls = [payload("Grep", folder, pattern=".", path=p) for p in _spellings(junction, str(folder / "src"))]
    calls += [payload("Grep", folder, pattern=".", path=p) for p in
              ("innocent", "./innocent", "innocent/.", "src/../innocent", "innocent//", "src//..//innocent")]
    assert sum(_refused(calls)) >= 12   # the matrix reaches the full check: it is not empty
    assert _leaks(calls) == []


def test_a_working_folder_that_is_a_link_to_the_home(folder):
    junction = _link(Path(home()), folder / "innocent")
    calls = [payload("Grep", junction, pattern="."), payload("Grep", junction, pattern=".", path="."),
             payload("Grep", junction, pattern=".", path="./"), payload("Grep", junction + os.sep, pattern="."),
             payload("Grep", junction, pattern=".", path="")]
    if NT:
        calls.append(payload("Grep", junction + "::$INDEX_ALLOCATION", pattern="."))
    assert all(_refused(calls))
    assert _leaks(calls) == []


def test_a_dot_dot_after_a_link_is_read_as_the_full_check_reads_it(folder, tmp_path):
    """``innocent/away/..`` is ``innocent`` (the home), though ``away`` is a link that leads elsewhere."""
    (tmp_path / "far" / "away").mkdir(parents=True)
    _link(tmp_path / "far" / "away", Path(home()) / "away")
    junction = _link(Path(home()), folder / "innocent")
    calls = [payload("Grep", folder, pattern=".", path=os.path.join(junction, "away", "..")),
             payload("Grep", os.path.join(junction, "away"), pattern=".", path="..")]
    assert all(_refused(calls))
    assert _leaks(calls) == []


@pytest.mark.skipif(not NT, reason="8.3 names are Windows'")
def test_the_home_by_its_short_name(folder):
    short = _short(home())
    if not short:
        pytest.skip("this volume makes no 8.3 name")
    calls = [payload("Grep", folder, pattern=".", path=p) for p in _spellings(short, str(folder))]
    calls += [payload("Grep", short, pattern="."), payload("Grep", short, pattern=".", path=".")]
    assert sum(_refused(calls)) >= 12
    assert _leaks(calls) == []


def test_the_folder_of_the_file_the_environment_names(folder, key):
    where = str(key.parent)
    junction = _link(key.parent, folder / "innocent")
    paths = _spellings(where, str(folder)) + _spellings(junction, str(folder / "src"))
    if _short(where):
        paths += _spellings(_short(where), str(folder))
    calls = [payload("Grep", folder, pattern=".", path=p) for p in paths]
    calls += [payload("Grep", w, pattern=".") for w in (where, junction, _short(where)) if w]
    calls += [payload("Read", folder, file_path=os.path.join(p, key.name)) for p in paths]
    calls.append(payload("Read", where, file_path=key.name))
    assert sum(_refused(calls)) >= 24
    assert _leaks(calls) == []


def test_a_key_kept_deeper_in_the_home(folder, monkeypatch):
    """Every folder of the home that holds the file is refused: the ones between the home and the file too."""
    f = Path(home()) / "vault" / "deep" / "svc-key"
    f.parent.mkdir(parents=True)
    f.write_text(TOKEN, encoding="utf-8")
    monkeypatch.setenv(ipcauth.ENV, str(f))
    one, two = _link(f.parent.parent, folder / "one"), _link(f.parent, folder / "two")
    calls = [payload("Grep", folder, pattern=".", path=p + tail) for p in (one, two) for tail in ("", os.sep + ".")]
    calls += [payload("Grep", one, pattern="."), payload("Grep", two, pattern=".")]
    assert all(_refused(calls))
    assert _leaks(calls) == []


def test_a_key_that_is_itself_a_link(folder, tmp_path, monkeypatch):
    """The file the link leads to is the token's too, and a folder of the home that holds that file."""
    real = Path(home()) / "vault" / "v1"
    real.parent.mkdir()
    real.write_text(TOKEN, encoding="utf-8")
    link = tmp_path / "current-key"
    try:
        os.symlink(real, link)
    except (OSError, NotImplementedError):
        pytest.skip("this machine cannot make a symbolic link")
    monkeypatch.setenv(ipcauth.ENV, str(link))
    vault = _link(real.parent, folder / "innocent")
    calls = [payload("Read", folder, file_path=os.path.join(vault, "v1")),
             payload("Grep", folder, pattern=".", path=os.path.join(vault, "v1")),
             payload("Grep", folder, pattern=".", path=vault + os.sep + "."), payload("Grep", vault, pattern=".")]
    assert all(_refused(calls))
    assert _leaks(calls) == []


def test_a_home_written_with_slashes_or_a_tilde(folder, monkeypatch, tmp_path):
    """BRAIN_HOME is read as Python reads it (``~`` is the user's folder, / and \\ are one on Windows)."""
    junction = _link(Path(home()), folder / "innocent")
    spelled = ["~/" + os.path.basename(home())] + ([home().replace("\\", "/")] if NT else [])
    monkeypatch.setenv("USERPROFILE" if NT else "HOME", str(tmp_path))
    calls = [payload("Grep", folder, pattern=".", path=p) for p in (junction + os.sep + ".", "~/work/innocent/.")]
    for h in spelled:
        monkeypatch.setenv("BRAIN_HOME", h)
        assert all(_refused(calls)), h
        assert _leaks(calls) == [], h


def test_the_whole_hook_refuses_a_gap_it_let_pass(folder):
    junction = _link(Path(home()), folder / "innocent")
    said = _whole_hook(payload("Grep", folder, pattern=".", path=junction + os.sep + "."))
    assert json.loads(said)["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert _whole_hook(payload("Grep", folder, pattern=".", path=str(folder))) == ""


def test_the_default_home_by_a_link(folder, tmp_path, monkeypatch):
    """BRAIN_HOME unset: the home is the user's own .brain folder (the full check refuses to run on it in a test)."""
    (tmp_path / ".brain").mkdir()
    junction = _link(tmp_path / ".brain", folder / "innocent")
    monkeypatch.setenv("USERPROFILE" if NT else "HOME", str(tmp_path))
    monkeypatch.delenv("BRAIN_HOME")
    calls = [payload("Grep", folder, pattern=".", path=junction + os.sep + "."), payload("Grep", junction, pattern="."),
             payload("Grep", folder, pattern=".")]
    assert _starts(calls) == [True, True, False]


def test_a_call_without_a_cwd_is_read_from_the_hooks_own(folder, monkeypatch):
    call = payload("Grep", folder, pattern=".")
    del call["cwd"]
    monkeypatch.chdir(folder)
    assert (_refused([call]), _starts([call])) == ([False], [False])
    monkeypatch.chdir(home())
    assert (_refused([call]), _starts([call])) == ([True], [True])


# --- the review's cases (2026-12-19) ---------------------------------------------------------------------------------

def _whole_hook(call, **env) -> str:
    """The hook's stdout for ``call``, run as Claude Code runs it, with ``env`` over this process's environment."""
    sh = _bash()
    if not sh:
        pytest.skip("no bash")
    base = {k: v for k, v in os.environ.items() if k != "CLAUDE_PLUGIN_ROOT"}
    out = subprocess.run([sh, str(PLUGIN / "hooks" / "tokenguard.sh")], timeout=60, capture_output=True,
                         input=json.dumps(call, ensure_ascii=False).encode("utf-8"),
                         env={**base, "BRAIN_PYTHON": sys.executable, **env})
    assert out.returncode == 0
    return out.stdout.decode("utf-8")


@pytest.mark.skipif(not NT, reason="Git Bash rewrites a /c/ variable for the Windows programs it starts")
def test_a_variable_written_as_git_bash_writes_a_path(folder, key, monkeypatch):
    def msys(path) -> str:
        return f"/{str(path)[0].lower()}" + str(path)[2:].replace("\\", "/")
    to_home = payload("Grep", folder, pattern=".", path=_link(Path(home()), folder / "innocent"))
    to_key = payload("Grep", folder, pattern=".", path=str(key.parent))
    assert "deny" in _whole_hook(to_home, BRAIN_HOME=msys(home()))
    assert "deny" in _whole_hook(to_key, **{ipcauth.ENV: msys(key)})
    monkeypatch.setenv("BRAIN_HOME", msys(home()))
    monkeypatch.setenv(ipcauth.ENV, msys(key))
    assert _starts([to_home, to_key, payload("Grep", folder, pattern=".")]) == [True, True, False]
    monkeypatch.setenv(ipcauth.ENV, "/somewhere/svc-key")   # a mount of Git Bash: Python alone knows where
    assert _starts([payload("Grep", folder, pattern=".")]) == [True]


@pytest.mark.parametrize("locale", ["C.UTF-8", "fr_FR", "en_US.ISO-8859-1"])
def test_a_name_outside_ascii_in_any_locale(folder, monkeypatch, locale):
    (folder / "caf\u00e9").mkdir()
    junction = _link(Path(home()), folder / "\u00e9t\u00e9")
    monkeypatch.setenv("LC_ALL", locale)
    calls = [payload("Grep", folder, pattern=".", path=junction + os.sep + "."), payload("Grep", junction, pattern="."),
             payload("Grep", folder, pattern=".", path=str(folder / "caf\u00e9"))]
    if not NT and locale != "C.UTF-8":   # a locale this machine may not have: bash says so on stderr
        pytest.skip("a file's name is its bytes outside Windows")
    assert _starts(calls, raw=True) == [True, True, False]


def test_a_relative_or_oddly_ended_key(folder, monkeypatch):
    f = Path(home()) / "vault" / "deep" / "svc-key"
    f.parent.mkdir(parents=True)
    f.write_text(TOKEN, encoding="utf-8")
    vault = _link(f.parent.parent, folder / "one")
    deep = _link(f.parent, folder / "two")
    calls = [payload("Grep", folder, pattern=".", path=p) for p in (vault, deep)]
    calls.append(payload("Read", folder, file_path=os.path.join(deep, f.name)))
    for where, value in ((home(), "vault/deep/svc-key"), (f.parent.parent, "deep/svc-key"), (f.parent, "svc-key")):
        monkeypatch.chdir(where)
        monkeypatch.setenv(ipcauth.ENV, value)
        assert all(_refused(calls)), value
        assert _leaks(calls) == [], value
    monkeypatch.chdir(folder)
    for tail in (os.sep, os.sep + ".", os.sep + "." + os.sep) + ((".", " .", "::$DATA") if NT else ()):
        monkeypatch.setenv(ipcauth.ENV, str(f) + tail)
        assert any(_refused(calls)), tail
        assert _leaks(calls) == [], tail


def test_the_key_through_a_folder_and_back(folder, key):
    """Windows folds ``x\\..`` as text, after a file or a folder that is not there too: Git Bash finds nothing there."""
    folders = [p for p in (_link(key.parent, folder / "innocent"), _short(key.parent)) if p]
    long = key.with_name("a-long-service-key.txt")
    long.write_text(TOKEN, encoding="utf-8")
    (key.parent / "sub").mkdir()
    names = [(key, key.name)] + ([(long, os.path.basename(_short(long)))] if _short(long) else [])
    for f, name in names:
        calls = [payload("Read", folder, file_path=os.path.join(p, *parts)) for p in folders
                 for parts in (("sub", "..", name), ("gone", "..", name), (name, "gone", ".."),
                               (name, "gone", "..", "."))]
        with pytest.MonkeyPatch.context() as m:
            m.setenv(ipcauth.ENV, str(f))
            assert all(_refused(calls))
            assert _leaks(calls) == []


def test_a_long_tail_of_separators_costs_nothing(folder):
    """The hook has a deadline, and past it the call goes through: no spelling may spend it."""
    junction = _link(Path(home()), folder / "innocent")
    call = payload("Grep", folder, pattern=".", path=junction + "/" * 20000)
    t0 = time.monotonic()
    assert _starts([call]) == [True]
    assert time.monotonic() - t0 < 10


@pytest.mark.skipif(not NT, reason="a Windows path under a bash that does not say it runs on Windows")
def test_an_inherited_ostype_does_not_turn_the_paths_into_posix_ones(folder, monkeypatch):
    junction = _link(Path(home()), folder / "innocent")
    monkeypatch.setenv("OSTYPE", "linux-gnu")
    assert _starts([payload("Grep", folder, pattern=".", path=junction), payload("Grep", junction, pattern=".")]) == [
        True, True]


def test_an_ordinary_read_or_grep_starts_no_python(folder, key, monkeypatch):
    other = folder.parent / "elsewhere"
    other.mkdir()
    through = _link(other, folder / "linked")   # a project opened through a link is ordinary
    s = os.sep
    calls = [payload("Read", folder, file_path=str(folder / "README.md")),
             payload("Read", folder, file_path="README.md"),
             payload("Read", folder, file_path=str(folder / "missing.md")),
             payload("Read", folder, file_path=str(folder / ".gitignore")),
             payload("Grep", folder, pattern="def "), payload("Grep", folder, pattern="def ", path="."),
             payload("Grep", folder, pattern="def ", path="./"), payload("Grep", folder, pattern="def ", path="src"),
             payload("Grep", folder, pattern="def ", path=str(folder)),
             payload("Grep", folder, pattern="def ", path=str(folder) + s),
             payload("Grep", folder, pattern="def ", path=str(folder / "src") + s + "."),
             payload("Grep", folder, pattern="path", path=str(folder / "README.md")),
             payload("Grep", through, pattern="def "), payload("Read", through, file_path="x.md"),
             payload("Grep", folder, pattern="def ", path=str(folder.parent))]   # above the key's folder, not the home
    if NT:
        calls += [payload("Grep", folder / "src", pattern="def ", path=".."),
                  payload("Read", folder, file_path=(folder / "README.md").as_posix())]
        if _short(other):   # a temporary folder written with a ~ and a digit is an ordinary one
            calls += [payload("Grep", _short(other), pattern="x"),
                      payload("Grep", folder, pattern="x", path=_short(other))]
    for value in (str(key), ""):
        monkeypatch.setenv(ipcauth.ENV, value)
        assert not any(_refused(calls))
        assert [p for p, starts in zip(calls, _starts(calls)) if starts] == []


def test_a_spelling_the_prefilter_cannot_read_starts_python(folder):
    """What bash cannot resolve as Python would goes to the full check, never past it."""
    calls = [payload("Read", folder, file_path="caf\u00e9.md"),   # json.dumps writes it as a \\u escape
             payload("Read", folder, file_path="~someone/x.md")]
    if NT:
        calls += [payload("Grep", folder, pattern=".", path=p) for p in
                  ("C:innocent", "src::$INDEX_ALLOCATION", "src.", "src .", "\\\\.\\C:\\x")]   # "src ": trimmed
    else:
        calls.append(payload("Grep", folder / "src", pattern=".", path=".."))
    assert _starts(calls) == [True] * len(calls)


@pytest.mark.skipif(NT, reason="a backslash is a file name's character outside Windows only")
def test_a_backslash_is_a_names_character_outside_windows(folder):
    (folder / "a\\b").mkdir()
    assert _starts([payload("Grep", folder, pattern=".", path="a\\b")]) == [False]
    junction = _link(Path(home()), folder / "in\\nocent")
    assert _leaks([payload("Grep", folder, pattern=".", path=junction + "/.")]) == []


# --- a tool's path as Claude Code opens it (wi-brain-tokenguard-git-bash-tool-paths) ---------------------------------

def _msys(path) -> str:
    """A Windows path as Git Bash writes it: C:\\x\\y is /c/x/y."""
    path = str(path)
    return f"/{path[0].lower()}" + path[2:].replace("\\", "/")


# what JavaScript's trim drops at either end of a string, outside ASCII (Claude Code opens a tool's path trimmed)
JS_SPACES = "\u00a0\u1680" + "".join(chr(c) for c in range(0x2000, 0x200b)) + "\u2028\u2029\u202f\u205f\u3000\ufeff"


@pytest.mark.skipif(not NT, reason="Git Bash's /c/ names a drive on Windows only")
def test_a_git_bash_path_or_working_folder_is_the_drive_it_names(folder):
    """Claude Code opens /c/x as C:\\x (measured with Read, Grep and Write): the full check reads it so, as a tool's path
    and as the call's working folder, and the prefilter starts Python wherever that reaches the token."""
    t = ipcauth.token_file()
    edit = {"old_string": "a", "new_string": "b"}
    full = [payload("Read", folder, file_path=_msys(t)), payload("Read", folder, file_path=_msys(t).upper()),
            payload("Grep", folder, pattern=".", path=_msys(t.parent)),
            payload("Grep", folder, pattern=".", path=_msys(home())),
            payload("Grep", folder, pattern=".", path=_msys(home()) + "/."),
            payload("Read", _msys(home()), file_path="ipc/token"), payload("Read", _msys(t.parent), file_path="token"),
            payload("Grep", _msys(home()), pattern="."), payload("Grep", _msys(t.parent), pattern=".", path="."),
            payload("Edit", folder, file_path=_msys(t), **edit),
            payload("Edit", _msys(t.parent), file_path="token", **edit),
            payload("Write", folder, file_path=_msys(t), content="x"),
            payload("MultiEdit", folder, file_path=_msys(t), edits=[edit])]
    assert [p for p, refused in zip(full, _refused(full)) if not refused] == []
    junction = _link(Path(home()), folder / "innocent")
    calls = [payload("Grep", folder, pattern=".", path=_msys(junction)),
             payload("Grep", folder, pattern=".", path=_msys(junction) + "/."),
             payload("Grep", _msys(junction), pattern="."), payload("Grep", _msys(folder), pattern=".", path="innocent"),
             payload("Grep", _msys(folder / "src"), pattern=".", path="../innocent")]
    if _short(home()):
        calls.append(payload("Grep", folder, pattern=".", path=_msys(_short(home()))))
    assert all(_refused(calls))
    assert _leaks(calls) == []
    ordinary = [payload("Read", folder, file_path=_msys(folder / "README.md")),
                payload("Grep", folder, pattern="def ", path=_msys(folder)),
                payload("Grep", _msys(folder), pattern="def "), payload("Read", _msys(folder), file_path="README.md")]
    assert not any(_refused(ordinary))
    assert _starts(ordinary) == [False] * len(ordinary)


def test_a_tool_path_with_spaces_around_it_is_read_trimmed(folder):
    """Claude Code opens a tool's path trimmed (a space, a tab, U+00A0 before it: measured with Read, Grep and
    Write): the full check trims it too, and the prefilter starts Python wherever the trimmed path reaches the
    token."""
    t = str(ipcauth.token_file())
    edit = {"old_string": "a", "new_string": "b"}
    full = [payload("Read", folder, file_path=" " + t), payload("Read", folder, file_path=t + " "),
            payload("Read", folder, file_path="\t" + t), payload("Read", folder, file_path="\u00a0" + t + "\u3000"),
            payload("Read", folder, file_path="\ufeff" + t), payload("Read", folder, file_path="  " + t + "\n"),
            payload("Grep", folder, pattern=".", path=" " + home()),
            payload("Grep", folder, pattern=".", path=home() + " "),
            payload("Grep", folder, pattern=".", path=" " + str(Path(t).parent)),
            payload("Edit", folder, file_path=" " + t, **edit), payload("Write", folder, file_path=t + " ", content="x"),
            payload("Edit", home(), file_path=" ipc/token", **edit)]
    assert [p for p, refused in zip(full, _refused(full)) if not refused] == []
    junction = _link(Path(home()), folder / "innocent")
    spelled = [" " + junction, junction + " ", "  " + junction + os.sep + ".", " innocent", "innocent ", " ./innocent "]
    spelled += [s + junction for s in JS_SPACES] + [junction + s for s in JS_SPACES]
    calls = [payload("Grep", folder, pattern=".", path=p) for p in spelled]
    assert all(_refused(calls))
    assert _leaks(calls) == []
    raw = [p for p, starts in zip(calls, _starts(calls, raw=True)) if not starts]   # the spaces as UTF-8, unescaped
    assert raw == []
    ordinary = [payload("Read", folder, file_path=" " + str(folder / "README.md")),
                payload("Grep", folder, pattern="def ", path=" src "), payload("Grep", folder, pattern="def ", path=" ")]
    assert not any(_refused(ordinary))
    assert _starts(ordinary) == [False] * len(ordinary)


def test_the_spaces_the_prefilter_looks_for_are_the_ones_the_full_check_trims():
    from brain import guards
    trimmed = {chr(c) for c in range(0x80, 0x110000) if not 0xD800 <= c < 0xE000 and guards.TOOL_TRIM.fullmatch(chr(c))}
    assert trimmed == set(JS_SPACES)
    ascii_ = {chr(c) for c in range(0x80) if guards.TOOL_TRIM.fullmatch(chr(c))}
    assert ascii_ == set("\t\n\v\f\r ")   # not U+001C to U+001F, which Python's \s holds


def test_what_javascript_does_not_trim_is_a_name(folder):
    """U+0085 and U+001C to U+001F are no space to JavaScript's trim: Claude Code opens a name that ends in one (review
    of the PR, 2026-12-20)."""
    names = ["inno\u0085"] + ([] if NT else ["inno\u001c"])   # Windows refuses a control character in a name
    calls = []
    for name in names:
        junction = _link(Path(home()), folder / name)
        calls += [payload("Grep", folder, pattern=".", path=name), payload("Grep", folder, pattern=".", path=junction),
                  payload("Grep", junction, pattern=".")]
    assert all(_refused(calls))
    assert _leaks(calls) == []
    assert [p for p, starts in zip(calls, _starts(calls, raw=True)) if not starts] == []


def test_a_tilde_is_the_users_folder_alone_or_before_a_slash(folder, tmp_path, monkeypatch):
    """Claude Code reads ~ and ~/x as the user's folder, and ~x/y, ~\\x as names in the working folder (measured: a
    Read of ~\\x is not the user's x): a link named so is followed (review of the PR, 2026-12-20)."""
    monkeypatch.setenv("USERPROFILE" if NT else "HOME", str(tmp_path / "elsewhere"))
    junction = _link(Path(home()), folder / "~x")
    calls = [payload("Grep", folder, pattern=".", path="~x"), payload("Grep", folder, pattern=".", path="~x/."),
             payload("Grep", folder, pattern=".", path=junction)]
    full = [payload("Read", folder, file_path="~x/ipc/token"), payload("Write", folder, file_path="~x/ipc/token",
                                                                       content="x")]
    if NT:
        _link(Path(home()), folder / "~")
        calls.append(payload("Grep", folder, pattern=".", path="~\\"))
        full.append(payload("Read", folder, file_path="~\\ipc\\token"))
    assert all(_refused(calls + full))
    assert _leaks(calls) == []
    monkeypatch.setenv("USERPROFILE" if NT else "HOME", str(Path(home()).parent))   # ~/<the home's name> is the home
    mine = [payload("Grep", folder, pattern=".", path="~/" + Path(home()).name)]
    assert all(_refused(mine)) and _starts(mine) == [True]
