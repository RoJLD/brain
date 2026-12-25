"""A tool's own path read as Claude Code opens it (wi-brain-tokenguard-git-bash-tool-paths): trimmed as JavaScript's
trim, ``~`` the user's folder, and on Windows Git Bash's ``/c/x`` the drive C:, the call's working folder too. Every
guard that judges an edit's path (brain.guards.EDIT_TOOLS) reads it so: the production checkouts, the owner guard's
override files (the usage allow file, the chain roots) and the locked floor's config.json. Owner Ada, a temporary
BRAIN_HOME."""

import os

import pytest
from test_floor import config
from test_guards import decide, payload, plat  # noqa: F401 - plat: a fixture

from brain import governor, guards

NT = os.name == "nt"


def _msys(path) -> str:
    path = str(path)
    return f"/{path[0].lower()}" + path[2:].replace("\\", "/")


def _spellings(path, cwd) -> list[tuple[str, str]]:
    """(working folder, path) pairs that Claude Code opens as ``path`` from ``cwd``."""
    path, cwd = str(path), str(cwd)
    out = [(cwd, " " + path), (cwd, path + " "), (cwd, "\t" + path), (cwd, "\u00a0" + path),
           (os.path.dirname(path), " " + os.path.basename(path))]
    if NT:
        out += [(cwd, _msys(path)), (cwd, " " + _msys(path)), (_msys(os.path.dirname(path)), os.path.basename(path))]
    return out


def _edits(path, cwd, **extra) -> list[dict]:
    return [payload(tool, d, file_path=p, **extra, **({"content": "{}"} if tool == "Write" else
                                                      {"old_string": "a", "new_string": "b"}))
            for d, p in _spellings(path, cwd) for tool in ("Write", "Edit")]


def test_tool_path_reads_a_path_as_claude_code_opens_it(tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE" if NT else "HOME", str(tmp_path))
    assert guards.tool_path("", "x") == guards.tool_path(" \t ", "x") == ""
    assert guards.tool_path(" a.md\u3000", str(tmp_path)) == os.path.join(str(tmp_path), "a.md")
    assert os.path.normcase(guards.tool_path("~/a.md", "x")) == os.path.normcase(os.path.join(str(tmp_path), "a.md"))
    assert os.path.normcase(guards.tool_path("~", "x")) == os.path.normcase(str(tmp_path))
    w = str(tmp_path / "w")
    for name in ("~x/a.md", "~\\a.md", "\u0085a.md", "a.md\u001c", "$HOME/a.md"):   # names Claude Code keeps
        assert guards.tool_path(name, w) == os.path.join(w, name), name
    if NT:
        assert guards.tool_path("/d/w/a.md", "C:\\x").lower() == "d:/w/a.md"
        assert guards.tool_path("/D", "C:\\x") == "C:/D"   # a lone /d: measured, not the drive
        assert guards.tool_path("a.md", "/d/w").lower() == "d:/w\\a.md"
        assert guards.tool_path("/dev/x", "C:\\x") == "C:/dev/x"   # not a drive: the working folder's
    else:
        assert guards.tool_path("/d/w/a.md", "/x") == "/d/w/a.md"


def test_an_edit_in_production_by_any_spelling(plat):  # noqa: F811
    lab = plat / "demo-lab"
    for p in _edits(lab / "src" / "x.py", plat):
        reason = decide(p)
        assert reason and "production checkout" in reason, p
    wt = lab / ".claude" / "worktrees" / "wt"
    assert [decide(p) for p in _edits(wt / "x.py", plat)] == [None] * len(_edits(wt / "x.py", plat))


def test_an_edit_in_production_names_no_variable(plat):  # noqa: F811
    """A tool's path is literal: a $ in it, or in the working folder, is a name's (review of the PR, 2026-12-20)."""
    lab = plat / "demo-lab"
    odd = plat / "wt$nosuchvar"
    odd.mkdir()
    for p in (payload("Write", odd, file_path="../demo-lab/src/x.py", content="x"),
              payload("Write", plat, file_path=str(lab / "src" / "$nosuchvar.py"), content="x"),
              payload("Write", plat, file_path=str(lab / "src" / "%nosuchvar%.py"), content="x")):
        reason = decide(p)
        assert reason and "production checkout" in reason, p
    assert decide(payload("Write", plat, file_path="$HOME/demo-lab/x.py", content="x")) is None   # plat/$HOME/...


def test_the_usage_override_file_by_any_spelling(tmp_path, monkeypatch):
    monkeypatch.delenv(guards.ALLOW_ENV, raising=False)
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "no-projects.yaml"))
    work = tmp_path / "work"
    work.mkdir()
    for p in _edits(governor.allow_file(), work):
        reason = decide(p)
        assert reason and "lifts the usage guard" in reason, p


def test_the_chain_roots_file_by_any_spelling(tmp_path, monkeypatch):
    monkeypatch.delenv(guards.ALLOW_ENV, raising=False)
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "no-projects.yaml"))
    work = tmp_path / "work"
    work.mkdir()
    guards.roots_file().parent.mkdir(parents=True)
    for p in _edits(guards.roots_file(), work):
        reason = decide(p)
        assert reason and "chain roots" in reason, p


@pytest.fixture
def floor_on(tmp_path, monkeypatch):
    from brain import floor
    monkeypatch.setattr(floor, "unlocked", lambda *a, **k: "")   # a lock that holds (test_floor's held)
    return config(tmp_path, monkeypatch, refuse=True)


def test_the_floors_config_by_any_spelling(tmp_path, floor_on):
    work = tmp_path / "work"
    work.mkdir()
    for p in _edits(floor_on, work):
        reason = decide(p)
        assert reason and "sets the floor" in reason, p
    assert decide(payload("Write", work, file_path=" " + str(work / "notes.md"), content="x")) is None


def test_a_tilde_names_the_users_folder_for_an_edit_too(tmp_path, monkeypatch, floor_on):
    """Claude Code opens ~/x in the user's folder (measured with Read): the floor's config.json there is the floor's."""
    monkeypatch.setenv("USERPROFILE" if NT else "HOME", str(floor_on.parent))
    work = tmp_path / "work"
    work.mkdir()
    reason = decide(payload("Write", work, file_path="~/" + floor_on.name, content="{}"))
    assert reason and "sets the floor" in reason
    if NT:   # a folder link named ~x in the working folder: Claude Code writes through it (review of the PR)
        import _winapi
        _winapi.CreateJunction(str(floor_on.parent), str(work / "~x"))
    else:
        os.symlink(floor_on.parent, work / "~x", target_is_directory=True)
    reason = decide(payload("Write", work, file_path="~x/" + floor_on.name, content="{}"))
    assert reason and "sets the floor" in reason
