"""tokenguard.sh's prefilter against the full check (wi-brain-tokenguard-prefilter-gaps): whatever guard.py read refuses
of a Read or a Grep, the prefilter starts Python for, whatever the spelling (an 8.3 name, a link or a junction, a dot
segment, a doubled separator, the working folder itself, the folder $BRAIN_IPC_TOKEN_FILE's file is in); an ordinary
Read or Grep still starts none. Every path is under a temporary BRAIN_HOME with an invented token."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from test_capture import _bash
from test_guards import PLUGIN, decide, payload
from test_tokenguard import TOKEN, _token_refusal, machine  # noqa: F401 - machine: a fixture

from brain import ipcauth

NT = os.name == "nt"


def home() -> str:
    return os.environ["BRAIN_HOME"]


def _starts(calls) -> list[bool]:
    """Whether the prefilter starts Python for each call, in this process's environment. The calls never spell the
    words it looks for (a test's name, so its temporary folder's, included): the spelling alone is judged."""
    sh = _bash()
    if not sh:
        pytest.skip("no bash")
    lines = "\n".join(json.dumps(p) for p in calls) + "\n"
    assert not any(w in lines.lower() for w in ("ipc", "token", ".brain"))
    script = (f'source "{(PLUGIN / "hooks" / "tokenguard.sh").as_posix()}"; '
              'while IFS= read -r l; do reads_token "$l" && echo 1 || echo 0; done')
    out = subprocess.run([sh, "-c", script], input=lines.encode(), capture_output=True, timeout=60)
    assert out.returncode == 0 and not out.stderr, out.stderr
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
                + path[2:].replace("\\", "/"), f"\\\\localhost\\{path[0]}$" + path[2:]]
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


def test_the_whole_hook_refuses_a_gap_it_let_pass(folder, monkeypatch):
    """The hook as Claude Code runs it: the call on its stdin, the refusal on its stdout."""
    sh = _bash()
    if not sh:
        pytest.skip("no bash")
    junction = _link(Path(home()), folder / "innocent")
    monkeypatch.setenv("BRAIN_PYTHON", sys.executable)
    monkeypatch.delenv("CLAUDE_PLUGIN_ROOT", raising=False)
    said = []
    for where in (junction + os.sep + ".", str(folder)):
        call = json.dumps(payload("Grep", folder, pattern=".", path=where))
        out = subprocess.run([sh, str(PLUGIN / "hooks" / "tokenguard.sh")], input=call.encode(), capture_output=True,
                             timeout=60)
        assert out.returncode == 0
        said.append(out.stdout.decode("utf-8"))
    assert json.loads(said[0])["hookSpecificOutput"]["permissionDecision"] == "deny" and said[1] == ""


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
                  ("C:innocent", "src::$INDEX_ALLOCATION", "src.", "src ", "\\\\.\\C:\\x")]
    else:
        calls.append(payload("Grep", folder / "src", pattern=".", path=".."))
    assert _starts(calls) == [True] * len(calls)


@pytest.mark.skipif(NT, reason="a backslash is a file name's character outside Windows only")
def test_a_backslash_is_a_names_character_outside_windows(folder):
    (folder / "a\\b").mkdir()
    assert _starts([payload("Grep", folder, pattern=".", path="a\\b")]) == [False]
    junction = _link(Path(home()), folder / "in\\nocent")
    assert _leaks([payload("Grep", folder, pattern=".", path=junction + "/.")]) == []
