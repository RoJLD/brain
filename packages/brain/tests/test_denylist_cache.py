"""What a cold guard asks of git (wi-brain-guard-push-deadline-under-load): the checkout of a folder and its main one
are read from the file system when its shape leaves no doubt, and asked of git for any other; the answer is git's
own."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from brain import denylist, paths

from conftest import run_git


def _asked(d) -> tuple[Path | None, Path | None]:
    """(the top of ``d``'s checkout, its main checkout) as git says them, asked here and now."""
    def ask(*args):
        r = subprocess.run(["git", "-C", str(d), "rev-parse", *args], capture_output=True, text=True,
                           encoding="utf-8", stdin=subprocess.DEVNULL)
        return r.stdout.strip() if r.returncode == 0 else ""
    top, common = ask("--show-toplevel"), ask("--path-format=absolute", "--git-common-dir")
    return Path(top) if top else None, Path(common).parent if common else None


@pytest.fixture
def cold(monkeypatch):
    """No answer kept from another test, and every folder the account's own (a CI runner's belong to its group)."""
    monkeypatch.setattr(paths, "_MAIN", {})
    monkeypatch.setattr(denylist, "_TOP", {})
    monkeypatch.setattr(paths, "_mine", lambda *found: True, raising=False)


@pytest.fixture
def runs(cold, monkeypatch):
    """The git runs made from here on."""
    made: list[list[str]] = []
    real = subprocess.run

    def run(cmd, *a, **kw):
        made.append(list(cmd))
        return real(cmd, *a, **kw)
    monkeypatch.setattr(subprocess, "run", run)
    return made


def _said(d) -> tuple[Path | None, Path | None]:
    return denylist._top(Path(d)), paths.main_checkout(d)


@pytest.fixture
def lab(make_repo, tmp_path):
    """A repo, a linked worktree of it beside, a folder in each, and a folder in no repo."""
    repo = make_repo("lab", {"notes/graph/a.yaml": "[]\n"})
    run_git(repo, "worktree", "add", "-q", "-b", "side", str(tmp_path / "side"))
    (tmp_path / "plain" / "in").mkdir(parents=True)
    return repo


def test_a_plain_checkout_and_its_worktree_are_read_without_a_git_run(lab, tmp_path, runs):
    side = tmp_path / "side"
    want = {lab: (lab, lab), lab / "notes" / "graph": (lab, lab), side: (side, lab),
            side / "notes" / "graph": (side, lab)}
    assert {d: _said(d) for d in want} == want
    assert runs == []
    assert {d: _asked(d) for d in want} == want   # and it is what git says


def test_a_folder_in_no_repo_and_a_missing_one_start_no_git(lab, tmp_path, runs):
    """A registry names projects that are not on this machine: each question about one was a git run that failed, and
    a None is asked again."""
    missing = tmp_path / "plain" / "gone" / "deeper"
    assert paths.main_checkout(missing) is None and paths.main_checkout(missing) is None
    assert paths.main_checkout(lab / "notes" / "graph" / "a.yaml") is None   # a file is no folder: git says so too
    assert _said(tmp_path / "plain" / "in") == (None, None)
    assert runs == []
    assert _asked(tmp_path / "plain" / "in") == (None, None)   # and it is what git says


def test_a_repo_made_later_is_seen(tmp_path, make_repo, cold):
    d = tmp_path / "later"
    assert paths.main_checkout(d) is None
    d.mkdir()
    assert _said(d) == (None, None)
    make_repo("later", {"a": "a\n"})
    assert _said(d) == (d, d)


def _git_file(repo: Path, d: Path, text: str) -> Path:
    d.mkdir(parents=True)
    (d / ".git").write_text(text, encoding="utf-8")
    return d


@pytest.fixture
def shutter():
    """Closes a folder for the time of one test: left closed, neither pytest nor rm -rf could delete it."""
    closed = []

    def close(folder: Path) -> None:
        closed.append(folder)
        folder.chmod(0o600)
    yield close
    for folder in closed:
        folder.chmod(0o700)


def _shapes(lab: Path, tmp_path: Path, make_repo, shutter) -> dict[str, Path]:
    """The shapes the file system does not settle alone, by name."""
    out = {}
    bare = tmp_path / "bare.git"
    run_git(lab, "clone", "-q", "--bare", str(lab), str(bare))
    out["a bare repo"], out["in a bare repo"] = bare, bare / "refs"
    out["in a .git folder"] = lab / ".git" / "refs"
    run_git(bare, "worktree", "add", "-q", str(tmp_path / "of-bare"), "main")
    out["a bare repo's worktree"] = tmp_path / "of-bare"
    away = tmp_path / "away"
    subprocess.run(["git", "init", "-q", "--separate-git-dir", str(tmp_path / "away-git"), str(away)], check=True,
                   capture_output=True)
    out["a separate git dir"] = away
    sub = make_repo("outer", {"a": "a\n"})
    run_git(sub, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(lab), "inner")
    out["a submodule"] = sub / "inner"
    moved = make_repo("moved", {"a": "a\n"})
    run_git(moved, "config", "core.worktree", str(tmp_path / "plain"))
    out["core.worktree"] = moved
    ext = make_repo("ext", {"a": "a\n"})
    run_git(ext, "config", "extensions.worktreeConfig", "true")
    out["an extension"] = ext
    newer = make_repo("newer", {"a": "a\n"})
    run_git(newer, "config", "core.repositoryformatversion", "7")
    out["a format git does not know"] = newer
    cr = make_repo("cr", {"a": "a\n"})
    with open(cr / ".git" / "config", "ab") as fh:   # git ends a line at a carriage return alone too
        fh.write(b"[core]\r\tworktree = " + (tmp_path / "plain").as_posix().encode() + b"\n")
    out["a carriage return in the config"] = cr
    broken = make_repo("broken", {"a": "a\n"})
    (broken / ".git" / "HEAD").write_text("nothing\n", encoding="utf-8")
    out["a HEAD that is none"] = broken
    inside = lab / "notes" / "empty"
    (inside / ".git").mkdir(parents=True)
    out["an empty .git folder in a repo"] = inside
    for name, has in (("neither objects nor refs", ()), ("no objects", ("refs",)), ("no refs", ("objects",))):
        stub = lab / "notes" / name.replace(" ", "-")   # a HEAD and a plain config alone: git goes on up to the repo
        (stub / ".git").mkdir(parents=True)
        for f in ("HEAD", "config"):
            shutil.copy(lab / ".git" / f, stub / ".git" / f)
        for folder in has:
            (stub / ".git" / folder).mkdir()
        out[f"a stub .git with {name}"] = stub
    for name in ("objects", "refs"):
        stub = lab / "notes" / f"file-{name}"   # an executable file by that name is enough for git, not for us
        shutil.copytree(lab / ".git", stub / ".git", ignore=shutil.ignore_patterns(name))
        (stub / ".git" / name).write_text("", encoding="utf-8")
        (stub / ".git" / name).chmod(0o755)
        out[f"a .git whose {name} is a file"] = stub
    if os.name != "nt" and os.geteuid() != 0:   # Windows and root enter every folder
        for shut in ("objects", "refs"):
            stub = lab / "notes" / f"shut-{shut}"   # git goes past a .git whose objects or refs it may not enter
            shutil.copytree(lab / ".git", stub / ".git")
            shutter(stub / ".git" / shut)
            out[f"a .git whose {shut} cannot be entered"] = stub
    out["a .git file that points nowhere"] = _git_file(lab, tmp_path / "lost", "gitdir: ../nowhere\n")
    out["a .git file that is none"] = _git_file(lab, tmp_path / "text", "a note\n")
    return out


def test_every_other_shape_is_asked_of_git(lab, tmp_path, make_repo, runs, shutter):
    """The file system's answer is taken for two shapes only: whatever else a folder's ``.git`` is made to say, git is
    the one that reads it."""
    for name, d in _shapes(lab, tmp_path, make_repo, shutter).items():
        assert paths.git_place(d) is None, name
        want = _asked(d)
        runs.clear()
        assert _said(d) == want, name
        assert [c for c in runs if "rev-parse" in c], name


def test_a_folder_that_tells_cases_apart_is_read_as_it_is_spelled(make_repo, tmp_path, cold):
    top = tmp_path / "cs"
    top.mkdir()
    if os.name == "nt" and subprocess.run(["fsutil", "file", "setCaseSensitiveInfo", str(top), "enable"],
                                          capture_output=True).returncode:
        pytest.skip("no case-sensitive folder on this file system")
    repo = make_repo("cs/Work/Engine", {"Notes/a": "a\n"})
    assert paths.main_checkout(repo / "Notes") == repo == _asked(repo / "Notes")[1]


@pytest.mark.parametrize("shut", ["objects", "refs"])
def test_a_git_folder_that_cannot_be_entered_is_asked_of_git(lab, monkeypatch, cold, shut):
    """The same on a system where a test cannot shut a folder: the file system's answer needs both to be entered."""
    real = os.access
    monkeypatch.setattr(os, "access", lambda p, mode, **kw: not (mode & os.X_OK and Path(p).name == shut) and real(
        p, mode, **kw))
    assert paths.git_place(lab) is None


def test_a_configuration_given_to_git_alone_is_git_s_to_read(lab, tmp_path, monkeypatch, runs):
    """git -c core.worktree=X gives it to its children by a variable: the folder that holds .git is not the top."""
    moved = f"core.worktree={(tmp_path / 'plain').as_posix()}"
    for given in ({"GIT_CONFIG_PARAMETERS": f"'{moved}'"},
                  {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.worktree",
                   "GIT_CONFIG_VALUE_0": moved.partition("=")[2]}):
        with monkeypatch.context() as m:
            for name, value in given.items():
                m.setenv(name, value)
            m.setattr(denylist, "_TOP", {})
            m.setattr(paths, "_MAIN", {})
            assert paths.git_place(lab) is None, given
            assert _said(lab) == _asked(lab), given


@pytest.mark.parametrize("name", ["GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_CEILING_DIRECTORIES"])
def test_git_s_own_variables_are_git_s_to_read(lab, tmp_path, monkeypatch, runs, name):
    other = tmp_path / "side"
    monkeypatch.setenv(name, {"GIT_DIR": str(lab / ".git"), "GIT_WORK_TREE": str(other),
                              "GIT_COMMON_DIR": str(lab / ".git"),
                              "GIT_CEILING_DIRECTORIES": str(lab / "notes")}[name])
    assert paths.git_place(lab / "notes") is None
    want = _asked(lab / "notes")
    assert _said(lab / "notes") == want


def test_a_folder_of_another_account_is_asked_of_git(lab, monkeypatch, runs):
    """git reads no repo another account owns but one safe.directory names: that refusal stays git's."""
    monkeypatch.setattr(paths, "_mine", lambda *found: False)
    assert paths.git_place(lab) is None
    assert _said(lab) == (lab, lab) and len(runs) == 2


def test_the_account_s_own_folder_is_told_from_another_s(lab, monkeypatch):
    from brain import floor
    monkeypatch.setattr(paths, "_ME", [])
    if os.name == "nt":
        monkeypatch.setattr(floor, "account", lambda: "S-1-5-21-1")
        monkeypatch.setattr(floor, "owner", lambda p: "S-1-5-21-1")
        assert paths._mine(str(lab))
        monkeypatch.setattr(floor, "owner", lambda p: "S-1-5-21-2" if str(p).endswith(".git") else "S-1-5-21-1")
        assert not paths._mine(str(lab), str(lab / ".git"))
        monkeypatch.setattr(floor, "owner", lambda p: "")
        monkeypatch.setattr(floor, "account", lambda: "")
        monkeypatch.setattr(paths, "_ME", [])
        assert not paths._mine(str(lab))   # neither can be read: they are not the same
    else:
        assert paths._mine(str(lab), str(lab / ".git"))
        uid = os.geteuid()
        monkeypatch.setattr(os, "geteuid", lambda: uid + 1)
        assert not paths._mine(str(lab))


def _link(link: Path, to: Path) -> None:
    if sys.platform == "win32":
        import _winapi
        _winapi.CreateJunction(str(to), str(link))
    else:
        link.symlink_to(to, target_is_directory=True)


def test_a_linked_folder_is_asked_of_git(lab, tmp_path, runs):
    """git walks up from the folder as the system names it: through a link, that is not always the one it points to."""
    _link(tmp_path / "to-notes", lab / "notes")
    assert paths.git_place(tmp_path / "to-notes") is None
    want = _asked(tmp_path / "to-notes")
    assert paths.main_checkout(tmp_path / "to-notes") == want[1]
    twin = tmp_path / "twin"
    twin.mkdir()
    _link(twin / ".git", lab / ".git")
    assert paths.git_place(twin) is None


def test_a_worktree_whose_main_checkout_went_is_asked_of_git(lab, tmp_path, runs):
    shutil.rmtree(lab / ".git", onerror=lambda f, p, e: (os.chmod(p, 0o700), f(p)))
    assert paths.git_place(tmp_path / "side") is None
    assert _said(tmp_path / "side") == (None, None)
