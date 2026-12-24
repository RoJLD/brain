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
from test_tempsweep_keeps import age, lots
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
    "core.fsmonitor", "core.hooksPath", "core.worktree", "core.gitProxy", "core.askPass", "core.pager",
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
    for to in ("//example.invalid/share/x", "\\\\example.invalid\\share\\x"):
        dot.write_text(f"gitdir: {to}\n", encoding="utf-8")
        assert keeps.registered(str(dot))
    assert not [f for f in opened if "example.invalid" in f]


# --- never the opposite error, nor every clone kept -------------------------------------------------------------------

def test_an_ordinary_clone_still_goes(clone, make_repo, monkeypatch, tmp_path):  # noqa: F811
    """What git clone, git push -u, gh, git lfs and a clone's owner write; a filter in the user's own config is theirs."""
    lot, c = clone
    run_git(c, "checkout", "-q", "-b", "feat/a.b")
    run_git(c, "push", "-q", "-u", "origin", "feat/a.b")
    for k, v in (("core.repositoryformatversion", "1"), ("user.name", "t"), ("remote.origin.gh-resolved", "base"), ("lfs.repositoryformatversion", "0"),
                 ("lfs.https://example.invalid/x.git/info/lfs.access", "basic"), ("pull.rebase", "true"),
                 ("remote.pushDefault", "origin"), ("core.longpaths", "true"), ("core.symlinks", "false"),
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
    assert "what git cannot read" in judged().why


def test_a_repository_with_no_remote_is_scratch_whatever_its_config(clone, mark):  # noqa: F811
    lot, c = clone
    run_git(c, "remote", "remove", "origin")
    attributes(c)
    filtered(c / ".git" / "config", mark)
    age(lot)
    assert judged().remove and not mark.exists()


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
