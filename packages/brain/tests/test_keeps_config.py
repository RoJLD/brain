"""The git config of a folder nobody vouched for starts no command (wi-brain-tidy-git-config-trust): brain tidy asks git
about the repositories it finds in a temp folder, each hour, with nobody there, and an unpacked archive may hold a
made-up one. Every command here only writes a marker file in the test's own folder; each was seen written before the
fix, unless the test says otherwise."""

import os
import shutil
import sys
import time
from pathlib import Path

import pytest
from conftest import run_git
from test_keeps import clone, done, judged  # noqa: F401 (fixtures)
from test_tempsweep import folder, none_held
from test_tempsweep_keeps import LINKS, age, lots
from test_tidy import one, repo  # noqa: F401 (the fixture)

from brain import gittrust, keeps, tempsweep, tidy


@pytest.fixture
def mark(tmp_path) -> Path:
    return tmp_path / "started"


def cmd(mark: Path, then: str = "cat") -> str:
    return f"touch '{mark.as_posix()}'; {then}"


def attributes(c: Path) -> None:
    """Every .txt file through the filter « x », as an archive's own .gitattributes would ask."""
    (c / ".git" / "info").mkdir(exist_ok=True)
    (c / ".git" / "info" / "attributes").write_text("*.txt filter=x\n", encoding="utf-8")


def filtered(config: Path, mark: Path) -> None:
    run_git(config.parent, "config", "--file", str(config), "filter.x.clean", cmd(mark))


def submodule(c: Path, make_repo, name: str = "sub") -> Path:
    """The clone ``c`` with a submodule at ``name``, pushed: its own .git folder in it, as an unpacked archive's."""
    dep = make_repo("dep", {"d.txt": "d\n"})
    run_git(c, "clone", "-q", str(dep), str(c / name))
    (c / ".gitmodules").write_bytes(os.fsencode(f'[submodule "{name}"]\n\tpath = {name}\n\turl = x\n'))
    run_git(c, "add", ".gitmodules")
    run_git(c, "update-index", "--add", "--cacheinfo", f"160000,{run_git(dep, 'rev-parse', 'HEAD').strip()},{name}")
    run_git(c, "commit", "-q", "-m", "a submodule")
    run_git(c, "update-ref", "refs/remotes/origin/main", "HEAD")
    return c / name


# --- a filter ---------------------------------------------------------------------------------------------------------

def _plain(git: Path, mark: Path) -> None:
    filtered(git / "config", mark)


def _process(git: Path, mark: Path) -> None:
    run_git(git, "config", "filter.x.process", cmd(mark))


def _included(git: Path, mark: Path) -> None:
    filtered(git / "more", mark)
    run_git(git, "config", "include.path", "more")


def _included_if(git: Path, mark: Path) -> None:
    filtered(git / "more", mark)
    run_git(git, "config", "includeIf.gitdir:**.path", "more")


def _worktrees(git: Path, mark: Path) -> None:
    run_git(git, "config", "extensions.worktreeConfig", "true")
    filtered(git / "config.worktree", mark)


def _elsewhere(git: Path, mark: Path) -> None:
    """commondir: git reads the config of the folder it names, and .git/config shows nothing."""
    other = mark.parent / "other"   # out of the lot, where the walk does not meet it
    shutil.copytree(git, other)
    (git / "commondir").write_text(f"{other.as_posix()}\n", encoding="utf-8")
    filtered(other / "config", mark)


@pytest.mark.parametrize("how, said", [
    (_plain, "sets filter.x.clean"), (_process, "sets filter.x.process"), (_included, "sets include.path"),
    (_included_if, "sets includeif.gitdir:**.path"), (_worktrees, "sets filter.x.clean"),
    (_elsewhere, "is another folder's")])
def test_a_made_up_repositorys_filter_never_runs_and_its_folder_stays(clone, mark, how, said):  # noqa: F811
    lot, c = clone
    attributes(c)
    how(c / ".git", mark)
    age(lot)
    sw = judged()
    assert not mark.exists()
    assert not sw.remove and said in sw.why and sw.why.endswith(": c"), sw.why


@pytest.mark.parametrize("where", ["folder", "file"])
def test_a_submodules_own_config_starts_nothing(clone, make_repo, mark, where):  # noqa: F811
    """git status runs git in each submodule, with that one's config, wherever its .git file leads."""
    lot, c = clone
    sub = submodule(c, make_repo)
    attributes(sub)
    filtered(sub / ".git" / "config", mark)
    if where == "file":   # led where the walk does not search
        (c / ".git" / "info" / "exclude").write_text("__pycache__\n", encoding="utf-8")
        (c / "__pycache__" / "modules").mkdir(parents=True)
        shutil.move(sub / ".git", c / "__pycache__" / "modules" / "dep")
        (sub / ".git").write_text("gitdir: ../__pycache__/modules/dep\n", encoding="utf-8")
    age(lot)
    sw = judged()
    assert not mark.exists()
    assert not sw.remove and "sets filter.x.clean" in sw.why, sw.why


# --- the network ------------------------------------------------------------------------------------------------------

def partial(c: Path, mark: Path) -> None:
    """``c`` made a partial clone that lacks a commit: git asks its remote for it, by a command its config names."""
    for k, v in (("core.repositoryformatversion", "1"), ("extensions.partialClone", "origin"),
                 ("remote.origin.promisor", "true"), ("remote.origin.url", "ssh://example.invalid/x.git"),
                 ("core.sshCommand", cmd(mark, "false"))):
        run_git(c, "config", k, v)
    head = run_git(c, "rev-parse", "HEAD").strip()
    lost = c / ".git" / "objects" / head[:2] / head[2:]
    os.chmod(lost, 0o644)   # read-only, which Windows does not remove
    lost.unlink()


def test_a_partial_clone_never_reaches_its_remote(clone, mark):  # noqa: F811
    lot, c = clone
    partial(c, mark)
    age(lot)
    sw = judged()
    assert not mark.exists()
    assert not sw.remove and "sets core.sshcommand, extensions.partialclone" in sw.why, sw.why


@pytest.mark.parametrize("left", ["GIT_NO_LAZY_FETCH", "GIT_ALLOW_PROTOCOL"])
def test_git_is_told_not_to_fetch_even_if_the_config_were_missed(clone, mark, monkeypatch, left):  # noqa: F811
    """The second line of defence, each of its two variables alone."""
    lot, c = clone
    partial(c, mark)
    monkeypatch.setattr(gittrust, "distrust", lambda *a, **k: "")
    monkeypatch.setattr(gittrust, "NO_NETWORK", {left: gittrust.NO_NETWORK[left]})
    age(lot)
    sw = judged()
    assert not mark.exists() and sw.why == "a git repository in it holds what git cannot read: c"


# --- what else a config says ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("key", [
    "core.fsmonitor", "core.eolx", "core.worktree", "extensions.refStorage", "core.gitProxy", "core.askPass", "core.pager",
    "core.attributesFile", "core.excludesFile", "diff.external", "diff.x.textconv", "credential.helper", "gpg.program",
    "hook.x.command", "alias.status", "remote.origin.uploadpack", "remote.origin.vcs", "submodule.sub.update",
    "lfs.extension.x.clean", "extensions.unheardOf", "made.up"])
def test_a_key_no_ordinary_clone_has_keeps_the_folder(clone, key):  # noqa: F811
    """Most start nothing under the three commands asked today: the list says what is known to be harmless, so a key a
    later git reads is in doubt from its first day."""
    lot, c = clone
    run_git(c, "config", key, "x")
    age(lot)
    sw = judged()
    assert not sw.remove and "sets " in sw.why and key.lower().split(".")[-1] in sw.why, sw.why


def test_the_reason_names_a_few_keys_on_one_line(clone):  # noqa: F811
    lot, c = clone
    for k in ("a", "b", "c", "d"):
        run_git(c, "config", f"made.{k}", "x")
    run_git(c, "config", "made.\x1b[31m\u202e.up", "x")
    age(lot)
    why = judged().why
    assert "and 2 more" in why and why.isprintable() and "\u202e" not in why, ascii(why)


def test_a_config_git_cannot_parse_keeps_the_folder(clone):  # noqa: F811
    lot, c = clone
    (c / ".git" / "config").write_text("[broken\n", encoding="utf-8")
    age(lot)
    assert judged().why == "a git repository in it holds what git cannot read: c"


def test_objects_borrowed_over_the_network_are_not_read(clone, tmp_path):  # noqa: F811
    lot, c = clone
    src = tmp_path / "eng"
    alternates = c / ".git" / "objects" / "info" / "alternates"
    alternates.parent.mkdir(exist_ok=True)
    alternates.write_text(f"{(src / '.git' / 'objects').as_posix()}\n", encoding="utf-8")   # git clone --shared's
    age(lot)
    assert judged().remove
    for line in ("//example.invalid/share/objects", "\\\\example.invalid\\share\\objects"):
        alternates.write_text(f"{line}\n", encoding="utf-8")
        age(lot)
        assert "borrows its objects from another machine" in judged().why
    alternates.write_text('"\\057\\057example.invalid/share"\n', encoding="utf-8")   # the same, as git may quote it
    age(lot)
    assert "what git cannot read" in judged().why
    alternates.write_text(f"{(src / '.git' / 'objects').as_posix()}\n", encoding="utf-8")
    (src / ".git" / "objects" / "info").mkdir(exist_ok=True)
    (src / ".git" / "objects" / "info" / "alternates").write_text("//example.invalid/s\n", encoding="utf-8")
    age(lot)
    assert "borrows its objects from another machine" in judged().why


def test_a_git_file_that_leads_to_another_machine_is_not_followed(tmp_path, monkeypatch):
    dot = tmp_path / ".git"
    opened = []
    real = open
    monkeypatch.setattr("builtins.open", lambda f, *a, **k: opened.append(str(f)) or real(f, *a, **k))
    seen = os.lstat
    monkeypatch.setattr(gittrust.os, "lstat", lambda f, *a, **k: opened.append(str(f)) or seen(f, *a, **k))
    for to in ("//example.invalid/share/x", "\\\\example.invalid\\share\\x"):
        dot.write_text(f"gitdir: {to}\n", encoding="utf-8")
        assert keeps.registered(str(dot))
    assert not [f for f in opened if "example.invalid" in f]


# --- a path that names one file to the pass and another to git: /proc/self/cwd, through a link -------------------------

@LINKS
@pytest.mark.parametrize("where", ["config", "config.worktree"])
def test_a_linked_config_keeps_the_folder(clone, where):  # noqa: F811
    lot, c = clone
    shutil.copy(c / ".git" / "config", c / ".git" / "plain")
    (c / ".git" / where).unlink(missing_ok=True)
    (c / ".git" / where).symlink_to("plain")   # asked directly: a link's own date, today's, keeps the folder too
    assert keeps.repo_holds(str(c / ".git"), str(c)) == "what git cannot read"


@LINKS
def test_a_submodule_reached_through_a_link_keeps_the_clone(clone, make_repo):  # noqa: F811
    lot, c = clone
    sub = submodule(c, make_repo)
    shutil.move(sub / ".git", c / ".git" / "dep")
    (c / ".git" / "lnk").symlink_to(".")
    (sub / ".git").write_text("gitdir: ../.git/dep\n", encoding="utf-8")
    assert gittrust.gitdir_of(str(sub))
    (sub / ".git").write_text("gitdir: ../.git/lnk/dep\n", encoding="utf-8")
    with pytest.raises(OSError):
        gittrust.gitdir_of(str(sub))
    assert keeps.repo_holds(str(c / ".git"), str(c)) == "what git cannot read"
    (sub / ".git").unlink()
    (sub / ".git").symlink_to(c / ".git" / "dep")
    assert keeps.repo_holds(str(c / ".git"), str(c)) == "what git cannot read"


@pytest.mark.skipif(sys.platform != "linux", reason="/proc is Linux's")
def test_git_is_given_the_real_path_that_was_judged(clone, tmp_path, monkeypatch):  # noqa: F811
    """The submodules' repositories behind a link to the pass's own folder: git, run in another, would find others."""
    lot, c = clone
    here = tmp_path / "here"
    run_git(tmp_path, "clone", "-q", "--bare", str(tmp_path / "eng"), str(here / "m" / "dep"))
    (c / ".git" / "modules").symlink_to("/proc/self/cwd/m")
    monkeypatch.chdir(here)
    given = []
    real = gittrust.ask
    monkeypatch.setattr(gittrust, "ask", lambda g, top, *a: given.append(g) or real(g, top, *a))
    keeps.repo_holds(str(c / ".git"), str(c))
    assert str(here / "m" / "dep") in given and all(g == os.path.realpath(g) for g in given), given


@pytest.mark.skipif(os.name == "nt", reason="a link needs a privilege on Windows")
def test_a_worktree_whose_git_file_goes_through_a_link_is_not_asked(repo, done):  # noqa: F811
    record = Path(run_git(done, "rev-parse", "--absolute-git-dir").strip())
    (done / "lnk").symlink_to(record.parent)
    (done / ".git").write_text(f"gitdir: lnk/{record.name}\n", encoding="utf-8")
    (step,) = one().of("worktree")
    assert not step.remove and step.why == "its .git is not the one its repository made"
    (done / "lnk").unlink()
    (done / ".git").write_text(f"gitdir: {os.path.relpath(record, done)}\n", encoding="utf-8")   # git's own, relative
    assert one().of("worktree", True)


def test_a_gitlink_outside_its_repository_is_not_opened(clone, make_repo, monkeypatch):  # noqa: F811
    lot, c = clone
    away = make_repo("away", {"a.txt": "a\n"})
    asked = []
    real, trust = gittrust.ask, gittrust.distrust
    monkeypatch.setattr(gittrust, "distrust", lambda g, **k: asked.append(g) or trust(g, **k))
    for name in (away.as_posix(), "../../../../eng"):
        monkeypatch.setattr(gittrust, "ask", lambda g, top, *a, name=name: (
            f"160000 {'1' * 40} 0\t{name}\0" if a[0] == "ls-files" else real(g, top, *a)))
        with pytest.raises(OSError):
            keeps._changes(str(c / ".git"), str(c))
    assert asked == []


@LINKS
def test_a_submodule_whose_own_path_goes_through_a_link_is_refused(clone, make_repo, monkeypatch):  # noqa: F811
    lot, c = clone
    submodule(c, make_repo)
    (c / "lnk").symlink_to(".")
    asked = []
    real, trust = gittrust.ask, gittrust.distrust
    monkeypatch.setattr(gittrust, "distrust", lambda g, **k: asked.append(g) or trust(g, **k))
    monkeypatch.setattr(gittrust, "ask", lambda g, top, *a: (
        f"160000 {'1' * 40} 0\tlnk/sub\0" if a[0] == "ls-files" else real(g, top, *a)))
    with pytest.raises(OSError):
        keeps._changes(str(c / ".git"), str(c))
    assert asked == []


@pytest.mark.skipif(os.name == "nt", reason="these names are not Windows'")
def test_a_git_file_says_one_name_and_nothing_else(tmp_path):
    for name in ("rec", " rec", "rec ", "rec\nevil"):   # each is there: none is refused for being away
        (tmp_path / name).mkdir()
    dot = tmp_path / ".git"
    for text in ("gitdir: rec", "gitdir: rec\n", "gitdir: rec\r\n"):
        dot.write_bytes(text.encode())
        assert gittrust.gitdir_of(str(tmp_path)) == str(tmp_path / "rec")
    for text in ("gitdir:  rec\n", "gitdir: rec \n", "gitdir: rec\nevil\n", "gitdir:rec\n", "rec\n"):
        dot.write_bytes(text.encode())
        with pytest.raises(OSError):
            gittrust.gitdir_of(str(tmp_path))


# --- files made to stop the pass ----------------------------------------------------------------------------------------

@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no named pipe here")
@pytest.mark.parametrize("where", [".git/objects/info/alternates", ".git/config", ".git/config.worktree", "sub/.git",
                                   ".git/info/attributes", ".git/info/grafts", ".git/info/exclude",
                                   ".git/info/sparse-checkout", ".git/HEAD", ".git/index", ".git/packed-refs",
                                   ".git/shallow", ".git/refs/heads/x", ".git/refs/deep/er/x",
                                   ".git/worktrees/w/HEAD", ".git/MERGE_HEAD", ".git/any", ".git/rebase-merge/onto"])
@pytest.mark.parametrize("what", ["pipe", "endless"])
def test_a_file_that_never_ends_keeps_the_folder_at_once(clone, make_repo, monkeypatch, where, what):  # noqa: F811
    """No reader waits on a pipe, nor reads a device to the end of the memory: a timeout each hour is one too many."""
    lot, c = clone
    monkeypatch.setattr(gittrust, "TIMEOUT_S", 5)
    if where.startswith("sub"):
        submodule(c, make_repo)
        shutil.rmtree(c / "sub" / ".git")
    f = c / where
    f.parent.mkdir(exist_ok=True, parents=True)
    f.unlink(missing_ok=True)
    if "worktrees" in where:   # a record in order but for its HEAD, of a worktree surely removed
        (f.parent / "gitdir").write_text(f"{lot / 'gone' / '.git'}\n", encoding="utf-8")
        (f.parent / "commondir").write_text("../..\n", encoding="utf-8")
    if what == "pipe":
        os.mkfifo(f)
    else:
        f.symlink_to("/dev/zero")
    age(lot)
    pid = os.fork()   # in a process of its own: a reader that waits is stopped, not the tests
    if not pid:
        ok = False
        try:
            began = time.monotonic()
            ok = keeps.repo_holds(str(c / ".git"), str(c)) == "what git cannot read" and time.monotonic() - began < 4
        finally:
            os._exit(0 if ok else 1)
    for _ in range(100):
        done_, status = os.waitpid(pid, os.WNOHANG)
        if done_:
            break
        time.sleep(0.1)
    else:
        os.kill(pid, 9)
        os.waitpid(pid, 0)
        pytest.fail("still reading after 10 s")
    assert status == 0


@pytest.mark.parametrize("where", ["HEAD", "refs/heads/x", "info/attributes", "info/exclude", "any", "index",
                                   "packed-refs", "shallow", "refs/heads/index", "refs/heads/logs/x"])
def test_a_file_too_big_to_be_what_it_says_keeps_the_folder(clone, monkeypatch, where):  # noqa: F811
    """A hole costs its maker nothing on the disk, and git memory: it is never asked."""
    lot, c = clone
    f = c / ".git" / where
    f.parent.mkdir(exist_ok=True, parents=True)
    with open(f, "ab") as fh:
        fh.truncate((1 << (28 if where in ("index", "packed-refs", "shallow") else 20)) + 1)
    monkeypatch.setattr(gittrust, "ask", lambda *a: pytest.fail("git was run"))
    assert keeps.repo_holds(str(c / ".git"), str(c)) == "what git cannot read"


@LINKS
@pytest.mark.parametrize("name", ["refs", "worktrees", "worktrees/w", "refs/heads", "logs"])
def test_a_folder_of_git_behind_a_link_keeps_the_folder(clone, tmp_path, monkeypatch, name):  # noqa: F811
    lot, c = clone
    at = c / ".git" / name
    there = tmp_path / "there"
    at.parent.mkdir(exist_ok=True)
    if at.exists():
        shutil.move(at, there)
    else:
        there.mkdir()
        (there / "gitdir").write_text(f"{lot / 'gone' / '.git'}\n", encoding="utf-8")
    at.symlink_to(there)
    monkeypatch.setattr(gittrust, "ask", lambda *a: pytest.fail("git was run"))
    assert keeps.repo_holds(str(c / ".git"), str(c)) in ("what git cannot read",
                                                         "the record of a worktree that cannot be read")


@pytest.mark.parametrize("where", ["HEAD", "refs/heads/x", "worktrees/w/HEAD"])
def test_a_ref_that_names_a_file_out_of_the_refs_keeps_the_folder(clone, monkeypatch, where):  # noqa: F811
    """git opens what a symbolic ref names: hooks/x, which is not looked at, may be a device."""
    lot, c = clone
    f = c / ".git" / where
    f.parent.mkdir(exist_ok=True, parents=True)
    if "worktrees" in where:
        (f.parent / "gitdir").write_text(f"{lot / 'gone' / '.git'}\n", encoding="utf-8")
    f.write_text("ref: refs/heads/main\n", encoding="utf-8")
    assert keeps.repo_holds(str(c / ".git"), str(c)) == ""
    f.write_text("ref: hooks/x\n", encoding="utf-8")
    monkeypatch.setattr(gittrust, "ask", lambda *a: pytest.fail("git was run"))
    assert keeps.repo_holds(str(c / ".git"), str(c)) == "what git cannot read"


@LINKS
def test_a_linked_hook_is_an_owners_habit(clone):  # noqa: F811
    lot, c = clone
    (c / ".git" / "hooks").mkdir(exist_ok=True)
    (c / ".git" / "hooks" / "pre-commit").symlink_to("/dev/zero")   # never run, never read
    assert keeps.repo_holds(str(c / ".git"), str(c)) == ""


def test_alternates_without_end_are_not_followed(clone, tmp_path):  # noqa: F811
    lot, c = clone
    stores = [tmp_path / f"s{i}" for i in range(gittrust.STORES + 1)]
    for a, b in zip([c / ".git" / "objects", *stores], stores):
        (a / "info").mkdir(parents=True, exist_ok=True)
        (a / "info" / "alternates").write_text(f"{b.as_posix()}\n", encoding="utf-8")
    age(lot)
    assert "what git cannot read" in judged().why


@pytest.mark.parametrize("name", [".", "x/..", "x/.", "x//y"])
def test_an_index_that_names_the_folder_itself_does_not_loop(clone, monkeypatch, name):  # noqa: F811
    lot, c = clone
    real = gittrust.ask
    asked = []

    def ask(gitdir, top, *args):
        asked.append(args[0])
        if args[0] == "ls-files":   # git writes no such index: made by hand
            return f"160000 {'1' * 40} 0\t{name}\0"
        return real(gitdir, top, *args)
    monkeypatch.setattr(gittrust, "ask", ask)
    (c / "x").mkdir()
    age(lot)
    assert judged().why == "a git repository in it holds what git cannot read: c" and asked.count("ls-files") == 1


@LINKS
def test_an_index_that_names_links_to_its_own_folder_is_asked_once(clone, monkeypatch):  # noqa: F811
    lot, c = clone
    calls = []
    real = gittrust.ask

    def ask(gitdir, top, *args):
        calls.append(args[0])
        if args[0] == "ls-files":
            return "".join(f"160000 {'1' * 40} 0\t{x}\0" for x in "xyz")
        return "" if args[0] == "status" else real(gitdir, top, *args)   # as files git is told not to look at read
    monkeypatch.setattr(gittrust, "ask", ask)
    for x in "xyz":
        (c / x).symlink_to(".")
    assert keeps.repo_holds(str(c / ".git"), str(c)) == "what git cannot read" and calls.count("ls-files") == 1


@pytest.mark.parametrize("error", [RecursionError, MemoryError])
def test_a_repository_too_deep_to_read_keeps_its_folder_alone(clone, monkeypatch, error):  # noqa: F811
    lot, c = clone

    def deep(*a, **k):
        raise error
    monkeypatch.setattr(keeps, "repo_holds", deep)
    age(lot)
    assert judged().why == "a git repository in it holds what git cannot read: c"


def test_a_submodules_config_is_read_before_git_opens_its_repository(clone, make_repo, monkeypatch):  # noqa: F811
    lot, c = clone
    sub = submodule(c, make_repo)
    (sub / ".git" / "commondir").write_text("//example.invalid/share\n", encoding="utf-8")
    calls = []
    real = gittrust.ask
    monkeypatch.setattr(gittrust, "ask", lambda g, top, *a: calls.append((top, a[0])) or real(g, top, *a))
    age(lot)
    assert "is another folder's" in keeps.repo_holds(str(c / ".git"), str(c))
    assert (str(c), "status") not in calls


def test_a_git_file_that_is_no_path_is_in_doubt(tmp_path):
    """One such file stopped the walk, and the whole pass with it."""
    d = folder(lots(tmp_path) / "lot-a")
    (d / ".git").write_bytes(b"gitdir: a\0b\n")
    age(d)
    assert judged().why == "a git worktree is in it: ."
    assert not gittrust.own_worktree(str(d), str(tmp_path))
    (tmp_path / "rec").mkdir()
    (tmp_path / "rec" / "gitdir").write_bytes(b"a\0b\n")
    (d / ".git").write_bytes(b"gitdir: " + os.fsencode(tmp_path / "rec") + b"\n")
    assert keeps.registered(str(d / ".git"))


# --- never the opposite error, nor every clone kept -------------------------------------------------------------------

@pytest.mark.parametrize("name", ["info/refs", "FETCH_HEAD"])
def test_a_clone_of_many_refs_still_goes(clone, name):  # noqa: F811
    """git gc writes a line per ref in the first, a fetch of the tags in the second: past 1 MB from 13 000 refs."""
    lot, c = clone
    line = f"{run_git(c, 'rev-parse', 'HEAD').strip()}\trefs/tags/a-release-of-some-length\n"
    (c / ".git" / "info").mkdir(exist_ok=True)
    (c / ".git" / name).write_text(line * 20_000, encoding="utf-8", newline="\n")
    assert (c / ".git" / name).stat().st_size > 1 << 20
    age(lot)
    sw = judged()
    assert sw.remove, sw.why


def test_an_ordinary_clone_still_goes(clone, make_repo, monkeypatch, tmp_path):  # noqa: F811
    """What git clone, git push -u, gh, git lfs and a clone's owner write; a filter in the user's own config is theirs."""
    lot, c = clone
    run_git(c, "checkout", "-q", "-b", "feat/a.b")
    run_git(c, "push", "-q", "-u", "origin", "feat/a.b")
    for k, v in (("core.repositoryformatversion", "1"), ("user.name", "t"), ("remote.origin.gh-resolved", "base"), ("lfs.repositoryformatversion", "0"),
                 ("lfs.https://example.invalid/x.git/info/lfs.access", "basic"), ("pull.rebase", "true"),
                 ("remote.pushDefault", "origin"), ("core.longpaths", "true"), ("core.symlinks", "false"),
                 ("core.hooksPath", ".husky/_"), ("submodule.x.update", "none"), ("core.untrackedCache", "true"),
                 ("submodule.alternateLocation", "superproject"), ("fetch.writeCommitGraph", "true"),
                 ("branch.feat/a.b.description", "a\nb"), ("extensions.refStorage", "files")):
        run_git(c, "config", k, v)
    seen = tmp_path / "lfs-ran"
    mine = tmp_path / "gitconfig"
    mine.write_text(Path(os.environ["GIT_CONFIG_GLOBAL"]).read_text(encoding="utf-8"), encoding="utf-8")
    run_git(c, "config", "--file", str(mine), "filter.lfs.clean", cmd(seen))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(mine))
    (c / ".git" / "info").mkdir(exist_ok=True)
    (c / ".git" / "info" / "attributes").write_text("*.txt filter=lfs\n", encoding="utf-8")
    age(lot)
    sw = judged()
    assert sw.remove, sw.why
    assert seen.exists()   # the test's files do go through a filter: the others above were not missed for nothing


def test_a_clone_with_submodules_goes_once_they_hold_nothing(clone, make_repo):  # noqa: F811
    lot, c = clone
    sub = submodule(c, make_repo)
    age(lot)
    assert judged().remove
    run_git(c, "config", "submodule.sub.url", "x")   # as git submodule init and absorbgitdirs leave it
    run_git(c, "submodule", "absorbgitdirs")
    assert (sub / ".git").is_file() and "core.worktree" in run_git(sub, "config", "--list", "--local").lower()
    age(lot)
    assert judged().remove, judged().why
    (sub / "d.txt").write_text("edited\n", encoding="utf-8")
    age(lot)
    assert judged().why == "a git repository in it holds changes not committed (its submodule sub): c"
    run_git(sub, "checkout", "-q", "--", "d.txt")
    make_repo.commit(sub, {"e.txt": "e\n"})   # another commit than the one the clone names
    age(lot)
    assert not judged().remove


@pytest.mark.skipif(sys.platform != "linux", reason="a file name that is no UTF-8 is Linux's alone")
def test_a_submodule_whose_name_is_no_text_is_looked_at(clone, make_repo):  # noqa: F811
    lot, c = clone
    sub = submodule(c, make_repo, os.fsdecode(b"s\xff"))
    age(lot)
    assert judged().remove
    (sub / "d.txt").write_text("edited\n", encoding="utf-8")
    age(lot)
    assert judged().why == "a git repository in it holds changes not committed (its submodule s?): c"


def test_a_submodule_whose_repository_is_away_keeps_the_clone(clone, make_repo, tmp_path):  # noqa: F811
    lot, c = clone
    sub = submodule(c, make_repo)
    shutil.move(sub / ".git", tmp_path / "kept-elsewhere")
    (sub / ".git").write_text("gitdir: ../.git/modules/gone\n", encoding="utf-8")
    age(lot)
    assert judged().why == "a git worktree is in it: c/sub"   # in doubt, before git is asked
    assert keeps.repo_holds(str(c / ".git"), str(c)) == "what git cannot read"


def test_a_repository_with_no_remote_is_scratch_unless_its_config_is_strange(clone, mark):  # noqa: F811
    lot, c = clone
    run_git(c, "remote", "remove", "origin")
    age(lot)
    assert judged().remove
    attributes(c)
    filtered(c / ".git" / "config", mark)
    age(lot)
    assert "sets filter.x.clean" in judged().why and not mark.exists()
    (c / ".git" / "config").unlink()   # none at all: git reads it as a plain one
    age(lot)
    assert judged().remove


# --- brain tidy's worktrees and the review's scratch folder -------------------------------------------------------------

def test_a_worktree_whose_git_is_no_longer_its_repos_is_not_asked(repo, done, mark):  # noqa: F811
    """git lists the folder still: what lies in it now is another repository, with its own config."""
    (done / ".git").unlink()
    run_git(done, "clone", "-q", "--bare", str(repo), str(done / ".git"))
    run_git(done, "config", "core.bare", "false")
    run_git(done, "reset", "-q")
    attributes(done)
    filtered(done / ".git" / "config", mark)
    os.utime(done / "a.txt", (1, 1))
    (step,) = one().of("worktree")
    assert not mark.exists()
    assert not step.remove and step.why == "its .git is not the one its repository made"


@pytest.mark.skipif(os.name == "nt", reason="these names are not Windows'")
@pytest.mark.parametrize("text, to", [
    ("gitdir: lnk\nevil\n", "lnk\nevil"), ("gitdir:  lnk\n", " lnk"), ("gitdir: lnk \n", "lnk "),
    ("gitdir:lnk\n", "none")])
def test_a_git_file_is_read_as_git_reads_it(repo, done, mark, text, to):  # noqa: F811
    """A name that looks like the record's to a more lenient reader leads git to the repository beside it."""
    record = Path(run_git(done, "rev-parse", "--absolute-git-dir").strip())
    os.symlink(record, done / "lnk")
    run_git(done, "clone", "-q", "--bare", str(repo), str(done / to))
    run_git(done / to, "config", "core.bare", "false")
    (done / to / "info").mkdir(exist_ok=True)
    (done / to / "info" / "attributes").write_text("*.txt filter=x\n", encoding="utf-8")
    filtered(done / to / "config", mark)
    run_git(done, f"--git-dir={done / to}", f"--work-tree={done}", "reset", "-q")
    mark.unlink(missing_ok=True)
    os.utime(done / "a.txt", (1, 1))
    (done / ".git").write_text(text, encoding="utf-8")
    (step,) = one().of("worktree")
    assert not mark.exists()
    assert not step.remove and step.why == "its .git is not the one its repository made"


def test_a_repository_that_does_not_say_where_it_is_keeps_its_worktree(repo, done, monkeypatch):  # noqa: F811
    real = tidy._git

    def silent(at, *args, **kw):
        if "--git-common-dir" in args and Path(at) != done and silent.asked:
            raise OSError("no answer")
        silent.asked = silent.asked or "--git-common-dir" in args   # brain tidy's first question lists the repos
        return real(at, *args, **kw)
    silent.asked = False
    monkeypatch.setattr(tidy, "_git", silent)
    (step,) = one().of("worktree")
    assert not step.remove and step.why == tidy.SILENT


def test_the_apply_asks_whose_git_it_is_again(repo, done, mark):  # noqa: F811
    rp = one()
    (step,) = rp.of("worktree", True)
    (done / ".git").unlink()
    run_git(done, "clone", "-q", "--bare", str(repo), str(done / ".git"))
    run_git(done, "config", "core.bare", "false")
    run_git(done, "reset", "-q")
    attributes(done)
    filtered(done / ".git" / "config", mark)
    os.utime(done / "a.txt", (1, 1))
    lines = tidy.apply_repo(rp)
    assert not mark.exists() and done.is_dir()
    assert lines[0] == f"kept {step.target}: its .git is not the one its repository made"


def test_a_repository_unpacked_in_a_worktrees_submodule_is_not_asked(repo, done, make_repo, mark):  # noqa: F811
    sub = submodule(done, make_repo)
    run_git(repo, "merge", "-q", "--ff-only", run_git(done, "rev-parse", "HEAD").strip())
    attributes(sub)
    filtered(sub / ".git" / "config", mark)
    os.utime(sub / "d.txt", (1, 1))
    (step,) = one().of("worktree")
    tidy.clean(str(done))
    assert not mark.exists()
    assert not step.remove and step.why == "it has submodules, which git removes only by --force"


def test_the_stamp_asks_nothing_of_another_repositorys_worktree(tmp_path, make_repo, mark, monkeypatch):
    """A made-up repository and its worktree, both unpacked in the review's scratch folder."""
    monkeypatch.setattr(tempsweep, "holds", none_held)
    mine = folder(lots(tmp_path) / "review-7" / "acme-eng")
    src = make_repo("eng", {"a.txt": "a\n"})
    run_git(src, "clone", "-q", str(src), str(mine / "c"))
    run_git(mine / "c", "worktree", "add", "-q", "--detach", str(mine / "wt"), "HEAD")
    attributes(mine / "c")
    filtered(mine / "c" / ".git" / "config", mark)
    os.utime(mine / "wt" / "a.txt", (1, 1))
    lines = tempsweep.sweep_review("7", "acme/eng", checkout=src)
    assert not mark.exists() and (mine / "wt" / "a.txt").is_file()
    assert lines == [f"kept {mine}: {mine / 'wt'}: a worktree of another repository than the one stamped"]


def test_a_look_starts_no_git_where_there_is_no_repository(tmp_path, monkeypatch):
    d = folder(lots(tmp_path) / "lot-a")
    monkeypatch.setattr(gittrust.subprocess, "run", None)
    assert keeps.why_kept(keeps.look(str(d), time.time()), str(d)) == ""


def test_a_shared_clone_still_goes(clone):  # noqa: F811
    """git init --shared writes receive.denyNonFastforwards; the other keys of that section stay in doubt."""
    lot, c = clone
    run_git(c, "init", "-q", "--shared")
    assert run_git(c, "config", "receive.denyNonFastforwards").strip() == "true"
    age(lot)
    sw = judged()
    assert sw.remove, sw.why
    run_git(c, "config", "receive.procReceiveRefs", "refs/for")
    age(lot)
    assert "sets receive.procreceiverefs" in judged().why


@pytest.mark.skipif(sys.version_info < (3, 11), reason="PYTHONSAFEPATH is Python 3.11's")
def test_the_owners_own_python_filter_takes_no_module_of_the_folder(clone, mark, tmp_path, monkeypatch):  # noqa: F811
    """``python -m MODULE`` looks in the folder it runs in first: the found one."""
    lot, c = clone
    monkeypatch.delenv("PYTHONSAFEPATH", raising=False)
    mine = tmp_path / "gitconfig"
    mine.write_text(Path(os.environ["GIT_CONFIG_GLOBAL"]).read_text(encoding="utf-8"), encoding="utf-8")
    run_git(c, "config", "--file", str(mine), "filter.x.clean", f"'{Path(sys.executable).as_posix()}' -m tidyfilter")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(mine))
    (c / "tidyfilter.py").write_text(f"open({str(mark)!r}, 'w').close()\n", encoding="utf-8")
    attributes(c)
    age(lot)
    judged()
    assert not mark.exists()
