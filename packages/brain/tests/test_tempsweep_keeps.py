"""What brain.tempsweep never removes, a test per rule: data nothing rebuilds, a registered git worktree, the temp
folder of a live session with no child process (wi-brain-tidy-live-scratchpad); and the review's scratch folder, swept
at its stamp (wi-brain-review-scratch-swept)."""

import json
import os
from pathlib import Path

import pytest
from conftest import run_git
from test_tempsweep import OLD, SID, SID2, SID3, folder, none_held, root, transcript

from brain import tempsweep

LINKS = pytest.mark.skipif(os.name == "nt", reason="symbolic links need a privilege on Windows")


def lots(tmp_path) -> Path:
    return tmp_path / "xdg-cache" / "brain-tmp"


def age(top: Path) -> None:
    """Everything under ``top``, itself included, dated OLD."""
    for p in [*top.rglob("*"), top]:
        if not p.is_symlink():
            os.utime(p, (OLD, OLD))


# --- data and worktrees --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", [".env", ".env.local", ".envrc", "notes.sqlite", "app.db", "cache.duckdb"])
def test_a_folder_that_holds_an_env_file_or_a_database_stays_and_is_named(tmp_path, name):
    s = folder(root(tmp_path) / "-a" / SID)
    lot = folder(lots(tmp_path) / "lot-a")
    for d in (s, lot):
        (d / "scratchpad" / name).write_text("x", encoding="utf-8")
        age(d)
    sweeps = tempsweep.plan(h=none_held())
    assert [x.remove for x in sweeps] == [False, False]
    assert {x.why for x in sweeps} == {f"it holds data nothing rebuilds: scratchpad/{name}"}
    text = tempsweep.render(sweeps)   # named one by one, never only counted
    assert f"  keep   {s.as_posix()}: it holds data nothing rebuilds: scratchpad/{name}" in text
    assert tempsweep.apply(sweeps, none_held()) == [] and s.is_dir() and lot.is_dir()


@pytest.mark.skipif(os.name == "nt" or getattr(os, "geteuid", lambda: 1)() == 0, reason="a folder nobody may read")
def test_a_folder_that_cannot_be_read_keeps_the_one_it_is_in(tmp_path):
    """What it holds cannot be told, and rmtree would remove everything beside it before failing on it."""
    s = folder(root(tmp_path) / "-a" / SID)
    shut = s / "scratchpad" / "shut"
    shut.mkdir()
    age(s)
    shut.chmod(0)
    try:
        (sw,) = tempsweep.plan(h=none_held())
        assert not sw.remove and sw.why == "it holds data nothing rebuilds: scratchpad/shut (cannot be read)"
    finally:
        shut.chmod(0o700)


def test_data_keeps_the_folder_of_a_session_whose_worktree_is_gone_too(tmp_path):
    s = folder(root(tmp_path) / "-wt" / SID)
    (s / ".env").write_text("K=1\n", encoding="utf-8")
    transcript(tmp_path, "-wt", SID, str(tmp_path / "removed-worktree"))
    (sw,) = tempsweep.plan(h=none_held())
    assert not sw.remove and sw.why == "it holds data nothing rebuilds: .env"


def test_an_example_env_a_tools_cache_and_a_pytest_run_are_no_data(tmp_path):
    lot = folder(lots(tmp_path) / "lot-a")
    for rel in (".env.example", ".mypy_cache/3.13/cache.db", "pytest-of-ada/pytest-3/test_x0/fake.sqlite"):
        (lot / rel).parent.mkdir(parents=True, exist_ok=True)
        (lot / rel).write_text("x", encoding="utf-8")
    age(lot)
    (sw,) = tempsweep.plan(h=none_held())
    assert sw.remove and sw.why == "idle 3 days, no process holds it"


def test_a_registered_worktree_in_a_temp_folder_is_gits_to_remove(tmp_path, make_repo):
    """rmtree would take its uncommitted changes and its commits with it, unseen: brain tidy's own rules come first."""
    repo = make_repo("eng", {"a.txt": "a\n"})
    s = folder(root(tmp_path) / "-a" / SID)
    wt = s / "wt"
    run_git(repo, "worktree", "add", "-q", "--detach", str(wt), "HEAD")
    age(s)
    (sw,) = tempsweep.plan(h=none_held())
    assert not sw.remove and sw.why == "a git worktree is in it: wt"
    assert f"  keep   {s.as_posix()}: {sw.why}" in tempsweep.render([sw])
    # a copy of a worktree holds a .git file too, which names another folder: a copy, swept
    copy = folder(root(tmp_path) / "-a" / SID2)
    (copy / ".git").write_bytes((wt / ".git").read_bytes())
    age(copy)
    assert {Path(x.target).name: x.remove for x in tempsweep.plan(h=none_held())} == {SID: False, SID2: True}


def test_the_apply_looks_again_at_what_the_folder_holds(tmp_path):
    r = root(tmp_path)
    a, b = folder(r / "-a" / SID, OLD), folder(r / "-a" / SID2, OLD)
    sweeps = tempsweep.plan(h=none_held())
    assert [x.remove for x in sweeps] == [True, True]
    (b / ".env").write_text("K=1\n", encoding="utf-8")   # placed since the plan
    (a / "scratchpad" / "late.txt").write_text("x", encoding="utf-8")   # a session came back to it
    assert tempsweep.apply(sweeps, none_held()) == [f"kept {a}: written since the plan",
                                                    f"kept {b}: it holds data nothing rebuilds: .env"]
    assert a.is_dir() and b.is_dir()


# --- a live session with no child -----------------------------------------------------------------------------------

def proc_of(tmp_path, pid: int, cmdline: str, cwd: str = "", pwd: str = "") -> Path:
    """A synthetic process table holding one process."""
    p = tmp_path / "proc" / str(pid)
    (p / "fd").mkdir(parents=True)
    (p / "cmdline").write_bytes(cmdline.replace(" ", "\0").encode() + b"\0")
    (p / "environ").write_bytes(b"HOME=/h\0" + (f"PWD={pwd}\0".encode() if pwd else b""))
    if cwd:
        os.symlink(cwd, p / "cwd")
    return tmp_path / "proc"


def record(tmp_path, pid: int, text: str) -> None:
    d = tmp_path / "claude-config" / "sessions"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{pid}.json").write_text(text, encoding="utf-8")


def test_a_plain_session_with_no_child_is_known_by_claude_codes_own_record(tmp_path):
    """A plain ``claude``: no --session-id, no child whose environment names it, no file open in its temp folder. Its
    record <config>/sessions/<pid>.json names it while the process lives."""
    wt = tmp_path / "gone-worktree"
    folder(root(tmp_path) / tempsweep.slug(wt) / SID, OLD)
    transcript(tmp_path, tempsweep.slug(wt), SID, str(wt))   # its start folder gone: it went at once
    proc = proc_of(tmp_path, 4242, "claude")
    record(tmp_path, 4242, json.dumps({"pid": 4242, "sessionId": SID, "cwd": str(wt)}))
    h = tempsweep.holds(str(proc))
    (sw,) = tempsweep.plan(h=h)
    assert not sw.remove and sw.why == "held by process 4242"
    assert h.holder(wt) == 4242 and h.holder(tmp_path / "other") == 0   # the worktree it was started in too
    record(tmp_path, 4242, json.dumps({"pid": 4242, "sessionId": SID2, "cwd": "/x"}))   # another session's
    assert tempsweep.plan(h=tempsweep.holds(str(proc)))[0].remove


def test_the_record_of_a_dead_process_or_one_that_does_not_read_holds_nothing(tmp_path):
    folder(root(tmp_path) / "-a" / SID, OLD)
    proc = proc_of(tmp_path, 77, "bash")
    record(tmp_path, 4242, json.dumps({"pid": 4242, "sessionId": SID}))   # no such process: a crash left it
    for n, text in ((78, "{bad"), (77, "[]"), (79, '{"sessionId": 3}')):
        record(tmp_path, n, text)
    h = tempsweep.holds(str(proc))
    assert h.readable and tempsweep.plan(h=h)[0].remove


@LINKS
@pytest.mark.parametrize("cmdline", ["claude", "/h/.local/share/claude/versions/2.1.3 --resume",
                                     "node /opt/node_modules/@anthropic-ai/claude-code/cli.js"])
@pytest.mark.parametrize("where", ["cwd", "deleted", "pwd"])
def test_a_session_without_a_record_keeps_every_folder_of_its_start_folder(tmp_path, cmdline, where):
    """An older Claude Code writes no record: which session the process is cannot be told, so each session folder of
    the folder it was started in stays."""
    wt = "/srv/ada/wt-1"
    r = root(tmp_path)
    folder(r / tempsweep.slug(wt) / SID, OLD)
    folder(r / tempsweep.slug(wt) / SID2, OLD)
    folder(r / "-srv-ada-wt-2" / SID3, OLD)
    proc = proc_of(tmp_path, 31, cmdline, cwd={"cwd": wt, "deleted": wt + " (deleted)", "pwd": "/"}[where],
                   pwd=wt if where == "pwd" else "")
    got = {Path(x.target).name: x.remove for x in tempsweep.plan(h=tempsweep.holds(str(proc)))}
    assert got == {SID: False, SID2: False, SID3: True}


@LINKS
def test_a_shell_in_the_folder_is_no_session(tmp_path):
    folder(root(tmp_path) / "-srv-ada-wt-1" / SID, OLD)
    proc = proc_of(tmp_path, 31, "bash -c claude-notes", cwd="/srv/ada/wt-1")
    assert tempsweep.plan(h=tempsweep.holds(str(proc)))[0].remove


# --- the review's scratch folder -----------------------------------------------------------------------------------

def scratch(tmp_path, pr: int) -> Path:
    return folder(lots(tmp_path) / f"review-{pr}" / "acme-eng")   # written just now: the stamp has no idle rule


def test_the_reviews_scratch_goes_at_the_stamp_and_only_that_prs(tmp_path, monkeypatch):
    monkeypatch.setattr(tempsweep, "holds", none_held)
    mine, other = scratch(tmp_path, 7), scratch(tmp_path, 77)
    assert tempsweep.sweep_review("7", "acme/eng") == [f"removed review temp folder {mine} (0 MB)"]
    assert not mine.parent.exists() and other.is_dir()
    assert tempsweep.sweep_review("7", "acme/eng") == []   # nothing there: nothing said


@pytest.mark.parametrize("pr", ["", "../lot-a", "7/..", "x", "7 ", "-7"])
def test_a_pr_that_is_no_number_sweeps_nothing(tmp_path, monkeypatch, pr):
    monkeypatch.setattr(tempsweep, "holds", none_held)
    lot, seven = folder(lots(tmp_path) / "lot-a"), scratch(tmp_path, 7)
    assert tempsweep.sweep_review(pr, "acme/eng") == [] and lot.is_dir() and seven.is_dir()


def test_the_reviews_scratch_stays_while_held_unknown_or_holding_data_or_the_note(tmp_path, monkeypatch):
    mine = scratch(tmp_path, 7)
    for h, why in ((tempsweep.Holds(readable=True, paths=[(str(mine / "scratchpad"), 9)]), "held by process 9"),
                   (tempsweep.Holds(readable=False), "no process table here: who holds it cannot be told")):
        monkeypatch.setattr(tempsweep, "holds", lambda h=h: h)
        assert tempsweep.sweep_review("7", "acme/eng") == [f"kept {mine}: {why}"] and mine.is_dir()
    monkeypatch.setattr(tempsweep, "holds", none_held)
    note = mine / "review.md"
    note.write_text("- high ...\n", encoding="utf-8")
    assert tempsweep.sweep_review("7", "acme/eng", note=note) == [f"kept {mine}: the stamp's note is in it"] and note.is_file()
    (mine / "app.sqlite").write_bytes(b"x")
    assert tempsweep.sweep_review("7", "acme/eng") == [f"kept {mine}: it holds data nothing rebuilds: app.sqlite"]
    assert mine.is_dir()


@LINKS
def test_a_linked_review_scratch_is_never_followed(tmp_path, monkeypatch):
    monkeypatch.setattr(tempsweep, "holds", none_held)
    target = folder(tmp_path / "elsewhere")
    (lots(tmp_path) / "review-7").mkdir(parents=True)
    link = lots(tmp_path) / "review-7" / "acme-eng"
    os.symlink(target, link)
    assert tempsweep.sweep_review("7", "acme/eng") == [f"kept {link}: a symbolic link, never followed"]
    assert (target / "scratchpad" / "out.txt").is_file()
    link.unlink()
    mine = scratch(tmp_path, 7)
    os.symlink(target, mine / "in")   # a link inside goes, what it names stays
    assert tempsweep.sweep_review("7", "acme/eng") and not mine.exists() and (target / "scratchpad" / "out.txt").is_file()


def test_a_clean_review_worktree_at_the_stamped_head_goes_with_the_scratch(tmp_path, monkeypatch, make_repo):
    """The PR's head no local branch holds: the stamp says it is pushed. git removes the worktree, not rmtree."""
    monkeypatch.setattr(tempsweep, "holds", none_held)
    mine = scratch(tmp_path, 7)
    repo = make_repo("eng", {"a.txt": "a\n"})
    base = run_git(repo, "rev-parse", "HEAD").strip()
    head = make_repo.commit(repo, {"b.txt": "b\n"})
    run_git(repo, "reset", "-q", "--hard", base)   # no branch holds head
    wt = mine / "head"
    run_git(repo, "worktree", "add", "-q", "--detach", str(wt), head)
    assert tempsweep.sweep_review("7", "acme/eng") == [f"kept {mine}: {wt}: detached on a commit no branch holds"]
    (wt / "a.txt").write_text("a mutant\n", encoding="utf-8")
    assert tempsweep.sweep_review("7", "acme/eng", head=head) == [f"kept {mine}: {wt}: 1 change(s) not committed"]
    assert (wt / "a.txt").read_text(encoding="utf-8") == "a mutant\n"
    run_git(wt, "checkout", "-q", "--", "a.txt")
    assert tempsweep.sweep_review("7", "acme/eng", head=head) == [f"removed worktree {wt}",
                                                      f"removed review temp folder {mine} (0 MB)"]
    assert not mine.exists() and str(wt) not in run_git(repo, "worktree", "list")
