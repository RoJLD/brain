"""brain.tempsweep: the session temp folders, lot copies and pytest runs a finished session leaves, swept at zero
token (wi-brain-auto-cleanup-on-merge, wi-brain-pytest-basetemp); brain doctor's temp-filesystem and swap warnings;
pytest's temp root kept out of a shared /tmp."""

import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from brain import closing, keepsheld, tempsweep

OLD = time.time() - 3 * 86400
SID = "0b7e64f1-0395-4414-9b76-56b0875f800b"
SID2 = "3f0fe11e-6d33-4521-a4c8-991da9f76918"
SID3 = "9a9e1653-055d-472e-a1dd-4194fb05335a"


def root(tmp_path) -> Path:
    """The temp root the tests' CLAUDE_CODE_TMPDIR names (conftest), made."""
    uid = f"claude-{os.getuid()}" if hasattr(os, "getuid") else "claude"
    r = tmp_path / "claude-tmp" / uid
    r.mkdir(parents=True, exist_ok=True)
    return r


def folder(path: Path, when: float | None = None, size: int = 10) -> Path:
    """A folder holding a file of ``size`` bytes, everything dated ``when`` (now when None)."""
    (path / "scratchpad").mkdir(parents=True, exist_ok=True)
    (path / "scratchpad" / "out.txt").write_bytes(b"x" * size)
    if when is not None:
        for p in (path / "scratchpad" / "out.txt", path / "scratchpad", path):
            os.utime(p, (when, when))
    return path


def transcript(tmp_path, slug: str, sid: str, cwd: str) -> None:
    d = tmp_path / "claude-config" / "projects" / slug
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{sid}.jsonl").write_text(json.dumps({"type": "user", "cwd": cwd}) + "\n", encoding="utf-8")


def none_held() -> tempsweep.Holds:
    return tempsweep.Holds(readable=True)


@pytest.mark.skipif(os.name == "nt", reason="a POSIX absolute path")
def test_slug_is_claude_codes_folder_name():
    assert tempsweep.slug("/srv/ada/src/brain/.claude/worktrees/x-1") == "-srv-ada-src-brain--claude-worktrees-x-1"


def test_lot_names_strip_the_apps_suffix_and_the_brain_prefix():
    assert tempsweep.lot_names("claude/brain-auto-cleanup") == {"brain-auto-cleanup", "auto-cleanup"}
    assert tempsweep.lot_names("claude/brain-loops-view-50f01e") >= {"loops-view", "brain-loops-view"}
    assert tempsweep.lot_names("claude/fix-decade") == {"fix-decade"}   # a word, not the app's suffix


def test_never_the_tmpdir_variables_own_folder(tmp_path, monkeypatch):
    """CLAUDE_CODE_TMPDIR=/tmp is common: its other folders are not Claude Code's, only its claude-<uid> is looked at."""
    shared = tmp_path / "shared-tmp"
    other = folder(shared / "some-app" / SID, OLD)
    monkeypatch.setenv("CLAUDE_CODE_TMPDIR", str(shared))
    assert tempsweep.temp_roots() == [] and tempsweep.plan(h=none_held()) == [] and other.is_dir()
    mine = folder(shared / root(tmp_path).name / "-s" / SID2, OLD)   # its claude-<uid>
    assert [s.target for s in tempsweep.plan(h=none_held())] == [str(mine)]


@pytest.mark.skipif(os.name == "nt", reason="symbolic links need a privilege on Windows")
def test_a_holder_through_a_linked_folder_is_seen(tmp_path):
    real = folder(tmp_path / "disk" / "lot", OLD)
    os.symlink(tmp_path / "disk", tmp_path / "cache")
    h = tempsweep.Holds(readable=True, paths=[(str(real / "scratchpad"), 5)])   # /proc's links are resolved
    assert h.holder(tmp_path / "cache" / "lot") == 5


def test_an_idle_unheld_session_folder_goes_a_recent_or_held_one_stays(tmp_path):
    r = root(tmp_path)
    old = folder(r / "-a" / SID, OLD, size=2_000_000)
    new = folder(r / "-a" / SID2)
    held = folder(r / "-b" / SID3, OLD)
    folder(r / "-b" / "not-a-session", OLD)   # never looked at
    h = tempsweep.Holds(readable=True, args=[(f"claude --session-id={SID3}", 42)])
    got = {Path(s.target).name: s for s in tempsweep.plan(h=h)}
    assert set(got) == {SID, SID2, SID3}
    assert got[SID].remove and got[SID].why == "idle 3 days, no process holds it" and got[SID].bytes == 2_000_000
    assert not got[SID2].remove and got[SID2].why.startswith("written ")
    assert not got[SID3].remove and got[SID3].why == "held by process 42"
    text = tempsweep.render(list(got.values()))
    assert text[0] == "== temp folders: 3 session folder(s), lot copies and pytest runs, 1 to remove (2 MB)"
    assert f"  remove {old.as_posix()}: idle 3 days, no process holds it" in text
    assert "  keep   1: held by a process" in text and "  keep   1: written in the last 48 h" in text
    lines = tempsweep.apply(list(got.values()), h)
    assert lines == [f"removed session temp folder {old} (2 MB)"]
    assert not old.exists() and new.is_dir() and held.is_dir() and (r / "-a").is_dir()


def test_a_file_dated_in_the_future_never_keeps_its_folder(tmp_path):
    """Seen on a machine: 345 664 files, 1 GB, the newest dated 2030: « written 0 h ago » for ever without this."""
    s = folder(root(tmp_path) / "-a" / SID, OLD)
    late = s / "scratchpad" / "unpacked.txt"
    late.write_text("x\n", encoding="utf-8")
    year_2030 = 1899999999.0
    for p in (late, s / "scratchpad", s):
        os.utime(p, (year_2030 if p == late else OLD,) * 2)
    (sw,) = tempsweep.plan(h=none_held())
    assert sw.remove and sw.why == "idle 3 days, no process holds it (1 time(s) dated in the future ignored)"
    os.utime(late, (time.time() + 600,) * 2)   # within the skew: a clock a little ahead is still trusted
    (sw,) = tempsweep.plan(h=none_held())
    assert not sw.remove and sw.why.startswith("written ")


def test_a_session_whose_worktree_is_gone_waits_as_any_other(tmp_path):
    """brain tidy may have removed that worktree an hour ago, and the session's notes be of this evening."""
    r = root(tmp_path)
    s = folder(r / "-wt" / SID)   # written just now
    transcript(tmp_path, "-wt", SID, str(tmp_path / "removed-worktree"))
    (sw,) = tempsweep.plan(h=none_held())
    assert not sw.remove and sw.why.startswith("written ")
    folder(s, OLD)
    (sw,) = tempsweep.plan(h=none_held())
    assert sw.remove and sw.why == "idle 3 days, no process holds it"
    assert tempsweep.apply([sw], none_held()) and not s.exists()
    assert not (r / "-wt").exists()   # the emptied slug folder goes too


def test_the_apply_checks_again_who_holds_it(tmp_path):
    s = folder(root(tmp_path) / "-a" / SID, OLD)
    (sw,) = tempsweep.plan(h=none_held())
    late = tempsweep.Holds(readable=True, paths=[(str(s / "scratchpad" / "out.txt"), 7)])
    assert tempsweep.apply([sw], late) == [f"kept {s}: held by process 7"] and s.is_dir()


def test_nothing_is_swept_without_a_process_table(tmp_path, monkeypatch):
    monkeypatch.setattr(keepsheld, "WINDOWS", False)   # which has its own rule: test_tidy_residues.py
    folder(root(tmp_path) / "-a" / SID, OLD)
    (sw,) = tempsweep.plan(h=tempsweep.Holds(readable=False))
    assert not sw.remove and sw.why == "no process table here: who holds it cannot be told"


def test_the_apps_open_session_keeps_its_folder(tmp_path):
    folder(root(tmp_path) / "-a" / SID, OLD)
    state = SimpleNamespace(cli={SID: "local_x"}, sessions={"local_x": {"archived": False}})
    (sw,) = tempsweep.plan(h=none_held(), state=state)
    assert not sw.remove and sw.why == "session local_x is open"
    state.sessions["local_x"]["archived"] = True
    assert tempsweep.plan(h=none_held(), state=state)[0].remove


@pytest.mark.skipif(os.name == "nt", reason="symbolic links need a privilege on Windows")
def test_a_linked_session_folder_is_never_followed(tmp_path):
    target = folder(tmp_path / "elsewhere", OLD)
    (root(tmp_path) / "-a").mkdir()
    os.symlink(target, root(tmp_path) / "-a" / SID)
    (sw,) = tempsweep.plan(h=none_held())
    assert not sw.remove and sw.why == "a symbolic link, never followed"
    sw.remove = True   # even a plan that says so: the apply checks again
    assert tempsweep.apply([sw], none_held()) == [f"kept {sw.target}: a symbolic link"] and target.is_dir()


def test_lot_copies_go_once_idle_and_unheld(tmp_path):
    base = tmp_path / "xdg-cache" / "brain-tmp"
    old = folder(base / "loops-view", OLD)
    live = folder(base / "orphan-watch", OLD)
    new = folder(base / "auto-cleanup")
    h = tempsweep.Holds(readable=True, paths=[(str(live), 9)])   # a process's TMPDIR
    got = {Path(s.target).name: s for s in tempsweep.plan(h=h)}
    assert got["loops-view"].remove and not got["orphan-watch"].remove and not got["auto-cleanup"].remove
    tempsweep.apply(list(got.values()), h)
    assert not old.exists() and live.is_dir() and new.is_dir()


def test_the_close_narrows_to_its_own_folders_and_drops_the_idle_rule(tmp_path):
    r = root(tmp_path)
    wt = tmp_path / "wts" / "brain-auto-cleanup-739599"
    mine = folder(r / tempsweep.slug(wt) / SID)                        # written just now
    other = folder(r / "-other" / SID2, OLD)
    lot = folder(tmp_path / "xdg-cache" / "brain-tmp" / "auto-cleanup")
    keep = folder(tmp_path / "xdg-cache" / "brain-tmp" / "loops-view", OLD)
    sweeps = tempsweep.plan(h=none_held(), slugs={tempsweep.slug(wt)},
                            lots=tempsweep.lot_names("claude/brain-auto-cleanup"), idle=False)
    assert {Path(s.target).name for s in sweeps} == {SID, "auto-cleanup"} and all(s.remove for s in sweeps)
    tempsweep.apply(sweeps, none_held())
    assert not mine.exists() and not lot.exists() and other.is_dir() and keep.is_dir()


def test_brain_close_write_sweeps_the_removed_worktrees_sessions(tmp_path, monkeypatch):
    wt = tmp_path / "wts" / "brain-x-1a2b3c"
    s = folder(root(tmp_path) / tempsweep.slug(wt) / SID)
    monkeypatch.setattr(tempsweep, "holds", none_held)
    step = SimpleNamespace(kind="worktree", target=str(wt), remove=True, why="clean")
    p = SimpleNamespace(pr=SimpleNamespace(head="claude/brain-x"), tidy=SimpleNamespace(steps=[step]))
    done = [f"removed worktree {wt}", "deleted branch claude/brain-x"]
    assert closing._sweep(p, done) == [f"tidy: removed session temp folder {s} (0 MB)"]

    def broken(**kw):
        raise OSError("disk gone")
    monkeypatch.setattr(tempsweep, "plan", broken)
    assert closing._sweep(p, done) == ["tidy: warning: the temp folders were not swept: disk gone"]


def test_the_close_keeps_its_lot_copy_while_a_worktree_on_its_head_stays(tmp_path, monkeypatch):
    """The review of RoJLD/brain #460: the lot's copy went by branch name, no idle rule, even when tidy kept the PR's
    worktree for a live session."""
    lot = folder(tmp_path / "xdg-cache" / "brain-tmp" / "x", OLD)
    monkeypatch.setattr(tempsweep, "holds", none_held)
    wt = str(tmp_path / "wts" / "brain-x-1a2b3c")
    kept = SimpleNamespace(kind="worktree", target=wt, remove=False, why="session local_y is open")
    p = SimpleNamespace(pr=SimpleNamespace(head="claude/brain-x"), tidy=SimpleNamespace(steps=[kept]))
    assert closing._sweep(p, []) == [] and lot.is_dir()
    meant = SimpleNamespace(kind="worktree", target=wt, remove=True, why="clean")   # refused at apply: it stays
    p.tidy.steps = [meant]
    assert closing._sweep(p, [f"kept {wt}: dirty"]) == [] and lot.is_dir()
    assert closing._sweep(p, [f"removed worktree {wt}"]) == [f"tidy: removed lot temp folder {lot} (0 MB)"]


def test_the_close_sweeps_its_lot_copy_by_the_idle_rule(tmp_path, monkeypatch):
    """The lot may still be working in another repo's worktree (its records PR): a copy written in the last
    IDLE_HOURS stays at the close, as brain tidy keeps it."""
    lot = folder(tmp_path / "xdg-cache" / "brain-tmp" / "x")   # written just now
    monkeypatch.setattr(tempsweep, "holds", none_held)
    p = SimpleNamespace(pr=SimpleNamespace(head="claude/brain-x"), tidy=SimpleNamespace(steps=[]))
    assert closing._sweep(p, ["deleted branch claude/brain-x"]) == [] and lot.is_dir()
    for x in (lot / "scratchpad" / "out.txt", lot / "scratchpad", lot):
        os.utime(x, (OLD, OLD))
    assert closing._sweep(p, ["deleted branch claude/brain-x"]) == [f"tidy: removed lot temp folder {lot} (0 MB)"]


def test_the_close_plan_says_what_it_does_with_the_lot_copy():
    keep = SimpleNamespace(kind="worktree", target="/w/x", remove=False, why="session local_y is open")
    go = SimpleNamespace(kind="worktree", target="/w/x", remove=True, why="clean")

    def lines(*steps):
        rp = SimpleNamespace(steps=list(steps), of=lambda k, r=None: [s for s in steps if s.kind == k
                                                                      and (r is None or s.remove == r)],
                             path="/w/main")
        return [x for x in closing._plan_lines(SimpleNamespace(closes=False, owner="", status="done", item="x", features=[],
                                                                claims=[], tidy=rp)) if "lot's copy" in x]
    assert lines(keep) == ["tidy: its lot's copy stays while a worktree on its head stays"]
    (line,) = lines(go)
    assert "nothing in it was written in the last 48 h" in line


def test_holds_reads_the_session_id_an_open_sessions_environment_names(tmp_path):
    """The review of RoJLD/brain #460: on Linux an open but idle session, started with no --session-id, was seen by
    no rule (its processes hold no file of its temp folder): its environment names it."""
    proc = tmp_path / "proc"
    (proc / "321" / "fd").mkdir(parents=True)
    (proc / "321" / "cmdline").write_bytes(b"node\0mcp-server.js\0")   # one of the session's MCP servers
    (proc / "321" / "environ").write_bytes(b"HOME=/h\0CLAUDE_CODE_SESSION_ID=" + SID.encode() + b"\0")
    h = tempsweep.holds(str(proc))
    assert h.holder("/tmp/claude-1/-s/" + SID) == 321 and h.holder("/tmp/claude-1/-s/" + SID2) == 0
    assert h.holder("/tmp/claude-1/-s/not-a-session") == 0


def test_an_idle_session_named_by_a_process_environment_keeps_its_folder_even_once_its_worktree_is_gone(tmp_path):
    r = root(tmp_path)
    wt = tmp_path / "wts" / "gone-1"
    s = folder(r / tempsweep.slug(wt) / SID, OLD)
    transcript(tmp_path, tempsweep.slug(wt), SID, str(wt))   # its worktree removed: the gone rule
    h = tempsweep.Holds(readable=True, sessions=[(SID, 77)])
    (sw,) = tempsweep.plan(h=h)
    assert not sw.remove and sw.why == "held by process 77"
    tempsweep.apply([sw], h)
    assert s.is_dir()


@pytest.mark.skipif(os.name == "nt", reason="symbolic links need a privilege on Windows")
def test_holds_reads_the_command_line_working_folder_open_files_and_tmpdir(tmp_path):
    proc = tmp_path / "proc"
    p = proc / "123"
    (p / "fd").mkdir(parents=True)
    (p / "cmdline").write_bytes(b"claude\0--session-id=" + SID.encode() + b"\0")
    (p / "environ").write_bytes(b"HOME=/h\0TMPDIR=/cache/brain-tmp/lot-a\0")
    os.symlink("/work/wt-a", p / "cwd")
    os.symlink("/tmp/claude-1/-s/" + SID2 + "/tasks/x.output", p / "fd" / "3")
    (proc / "self-not-a-pid").mkdir()
    h = tempsweep.holds(str(proc))
    assert h.readable
    assert h.holder("/tmp/claude-1/-s/" + SID) == 123                  # its session id on the command line
    assert h.holder("/tmp/claude-1/-s/" + SID2) == 123                 # an open file in it
    assert h.holder("/work/wt-a") == 123 and h.holder("/work/wt-b") == 0   # its working folder
    assert h.holder("/cache/brain-tmp/lot-a") == 123 and h.holder("/cache/brain-tmp/lot-b") == 0
    assert not tempsweep.holds(str(tmp_path / "no-proc")).readable


def test_doctor_warns_on_a_full_temp_filesystem_and_a_full_swap(tmp_path, monkeypatch):
    fs = SimpleNamespace(f_blocks=100, f_bfree=20, f_bavail=20, f_files=1000, f_ffree=900)
    monkeypatch.setattr(os, "statvfs", lambda p: fs, raising=False)
    mem = tmp_path / "meminfo"
    mem.write_text("MemTotal: 100 kB\nSwapTotal:  4194304 kB\nSwapFree:  100000 kB\n", encoding="utf-8")
    got = tempsweep.warnings([tmp_path], str(mem))
    assert got[0] == (f"temp: {tmp_path.as_posix()}'s filesystem uses 80 % of its space: brain tidy lists the idle "
                      "session folders, lot copies and pytest runs, --apply removes them")
    assert got[1].startswith("swap: 98 % of 4.0 GiB in use")
    fs.f_bfree, fs.f_bavail, fs.f_ffree = 50, 50, 100   # half full, its inodes 90 % used
    mem.write_text("SwapTotal: 4194304 kB\nSwapFree: 4000000 kB\n", encoding="utf-8")
    assert tempsweep.warnings([tmp_path], str(mem)) == [
        f"temp: {tmp_path.as_posix()}'s filesystem uses 90 % of its inodes: brain tidy lists the idle session folders, "
        "lot copies and pytest runs, --apply removes them"]
    mem.write_text("SwapTotal: 0 kB\nSwapFree: 0 kB\n", encoding="utf-8")   # no swap: nothing to say
    fs.f_ffree = 900
    assert tempsweep.warnings([tmp_path], str(mem)) == []
    assert tempsweep.warnings([tmp_path / "gone"], str(tmp_path / "no-meminfo")) == []


# --- pytest's runs (wi-brain-pytest-basetemp) ----------------------------------------------------------------------

def pytest_run(base: Path, n: int, when: float | None = None, lock: int = 0) -> Path:
    """``<base>/pytest-of-<user>/pytest-<n>``, dated ``when``, its ``.lock`` naming ``lock`` when given."""
    import getpass
    run = folder(base / f"pytest-of-{getpass.getuser()}" / f"pytest-{n}")
    if lock:
        (run / ".lock").write_text(str(lock), encoding="utf-8")
    if when is not None:
        for p in [*run.rglob("*"), run]:
            os.utime(p, (when, when))
    return run


def test_pytest_runs_in_the_shared_temp_go_once_idle_unless_their_lock_is_live(tmp_path, monkeypatch):
    """A run killed keeps its lock and stays for days in /tmp (one held ~300 000 files): an idle run
    whose lock names no live process goes; a live run, a recent one, pytest's own link and a lot copy's stay."""
    shared = tmp_path / "shared"
    dead = pytest_run(shared, 288, OLD, lock=999_999)
    live = pytest_run(shared, 453, OLD, lock=4242)
    recent = pytest_run(shared, 455)
    plain = pytest_run(shared, 454, OLD)
    if os.name != "nt":   # pytest's own link to its last run: never a run itself
        (dead.parent / "pytest-current").symlink_to(recent)
    (dead.parent / "not-a-run").mkdir()
    in_lot = pytest_run(tmp_path / "xdg-cache" / "brain-tmp" / "lot-a", 7, OLD)   # its lot copy's to sweep
    monkeypatch.setattr(tempsweep, "PYTEST_TEMPS", (str(shared), str(shared), str(in_lot.parent.parent)))
    h = tempsweep.Holds(readable=True, args=[("python -m pytest -n 8", 4242)])
    got = {Path(s.target).name: s for s in tempsweep.plan(h=h) if s.kind == "pytest"}
    assert set(got) == {"pytest-288", "pytest-453", "pytest-454", "pytest-455"}
    assert got["pytest-288"].remove and got["pytest-288"].why == "idle 3 days, no process holds it"
    assert got["pytest-454"].remove
    assert not got["pytest-453"].remove and got["pytest-453"].why == "a live pytest run (process 4242)"
    assert not got["pytest-455"].remove and got["pytest-455"].why.startswith("written ")
    assert "  keep   1: a live pytest run" in tempsweep.render(list(got.values()))
    lines = tempsweep.apply(list(got.values()), h)
    assert lines == [f"removed pytest temp folder {dead} (0 MB)", f"removed pytest temp folder {plain} (0 MB)"]
    assert not dead.exists() and not plain.exists() and live.is_dir() and recent.is_dir() and in_lot.is_dir()
    # a narrowed plan (brain close: a PR's own) never looks at pytest's runs
    assert [s for s in tempsweep.plan(h=h, slugs=set(), lots=set()) if s.kind == "pytest"] == []


def test_the_lot_roots_pytest_copy_is_judged_run_by_run_never_swept_whole(tmp_path, monkeypatch):
    """~/.cache/brain-tmp/pytest (pytest_temproot's) holds every lot's runs: an idle one goes, a live one stays, and
    the folder is never one lot copy removed whole."""
    monkeypatch.setattr(tempsweep, "PYTEST_TEMPS", ())
    base = tmp_path / "xdg-cache" / "brain-tmp" / "pytest"
    old = pytest_run(base, 1, OLD)
    live = pytest_run(base, 2, OLD, lock=31)
    h = tempsweep.Holds(readable=True, args=[("python -m pytest", 31)])
    got = {Path(s.target).name: (s.kind, s.remove) for s in tempsweep.plan(h=h)}
    assert got == {"pytest-1": ("pytest", True), "pytest-2": ("pytest", False)}
    tempsweep.apply(tempsweep.plan(h=h), h)
    assert not old.exists() and live.is_dir()


def test_the_apply_keeps_a_run_whose_lock_came_alive(tmp_path, monkeypatch):
    run = pytest_run(tmp_path / "shared", 9, OLD, lock=77)
    monkeypatch.setattr(tempsweep, "PYTEST_TEMPS", (str(tmp_path / "shared"),))
    sweeps = tempsweep.plan(h=none_held())
    assert [s.remove for s in sweeps] == [True]
    h = tempsweep.Holds(readable=True, args=[("python -m pytest", 77)])
    assert tempsweep.apply(sweeps, h) == [f"kept {run}: held by process 77"] and run.is_dir()


def test_a_test_never_sweeps_the_machines_pytest_runs(monkeypatch):
    """Under pytest (PYTEST_CURRENT_TEST, a child brain tidy included) the default roots are none: the machine's
    /tmp/pytest-of-<user> holds this very run."""
    monkeypatch.setattr(tempsweep, "PYTEST_TEMPS", None)
    assert os.environ.get("PYTEST_CURRENT_TEST") and tempsweep.pytest_roots() == []


def test_pytests_temp_root_leaves_a_shared_tmp_for_the_lot_root(tmp_path, monkeypatch):
    """No TMPDIR (or TMPDIR=/tmp): pytest's temp root is ~/.cache/brain-tmp/pytest, made; a TMPDIR of its own (a
    lot's copy) or the platform's per-user folder: pytest's default, untouched."""
    import tempfile
    monkeypatch.setattr(tempsweep, "SHARED_TEMPS", (str(tmp_path / "tmp"),))
    (tmp_path / "tmp").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "tmp"))
    root = tmp_path / "xdg-cache" / "brain-tmp" / "pytest"
    assert tempsweep.pytest_temproot() == root and root.is_dir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "lot-copy"))
    assert tempsweep.pytest_temproot() is None


def test_brain_test_gives_pytest_the_temp_root_unless_the_run_chose_one(tmp_path, monkeypatch):
    import tempfile
    from brain import targeted
    monkeypatch.setattr(tempsweep, "SHARED_TEMPS", (str(tmp_path),))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    root = str(tmp_path / "xdg-cache" / "brain-tmp" / "pytest")
    base = {"PATH": "/bin"}
    assert tempsweep.pytest_env(base) == {"PATH": "/bin", "PYTEST_DEBUG_TEMPROOT": root} and base == {"PATH": "/bin"}
    assert tempsweep.pytest_env(base, ["-x", "--basetemp", "d"]) == base
    assert tempsweep.pytest_env(base, ["--basetemp=d"]) == base
    assert tempsweep.pytest_env({**base, "PYTEST_DEBUG_TEMPROOT": "/mine"})["PYTEST_DEBUG_TEMPROOT"] == "/mine"
    assert "PYTEST_DEBUG_TEMPROOT" not in tempsweep.pytest_env({**base, "BRAIN_TEST_ROOT": "/t"})
    monkeypatch.delenv("PYTEST_DEBUG_TEMPROOT", raising=False)
    monkeypatch.delenv("BRAIN_TEST_ROOT", raising=False)
    seen = {}

    def fake_run(cmd, cwd=None, env=None, **kwargs):
        seen["env"] = env
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(targeted.subprocess, "run", fake_run)
    assert targeted.run(tmp_path, ["tests/test_x.py"], echo=lambda line: None) == 0
    assert seen["env"]["PYTEST_DEBUG_TEMPROOT"] == root


def _run_coverage(tmp_path, monkeypatch, fake_run):
    from brain import testcov
    monkeypatch.setattr(testcov.subprocess, "run", fake_run)
    with pytest.raises(testcov.CoverageError):   # the fake's exit 5: nothing measured, the call is what counts
        testcov.run(tmp_path, "demo", ["tests/test_x.py"], ["src"], echo=lambda line: None)


def _run_together(tmp_path, monkeypatch, fake_run):
    from brain import mergetogether
    monkeypatch.setattr(mergetogether, "git", lambda *a, **kw: "")
    monkeypatch.setattr(mergetogether, "_remove", lambda repo, scratch: "")
    monkeypatch.setattr(mergetogether.subprocess, "run", fake_run)
    assert mergetogether.run_tests(tmp_path, "HEAD", ["tests/test_x.py"])[0] == 5


def _run_release_verify(tmp_path, monkeypatch, fake_run):
    from brain import releasestatus
    (tmp_path / "tests").mkdir()
    rec = releasestatus.verify(tmp_path, runner=fake_run, say=lambda line: None)
    assert "tests" in [c["name"] for c in rec["checks"]]


def _run_ship(tmp_path, monkeypatch, fake_run):
    from brain import ship

    def runner(cmd, cwd=None, timeout=0, env=None):
        r = fake_run([str(c) for c in cmd], env=env)
        return ship.Result(r.returncode, r.stdout, r.stderr)
    merger = ship.Merger(runner=runner, suite=lambda top, python: [(top, [python, "-m", "pytest", "-q"])])
    assert merger.run_suite(tmp_path, "0" * 40)[0] == "pass"   # 5, nothing collected


@pytest.mark.parametrize("launch", [_run_coverage, _run_together, _run_release_verify, _run_ship])
@pytest.mark.parametrize("own", ["", "PYTEST_DEBUG_TEMPROOT"])
def test_every_engine_command_that_runs_pytest_gives_it_the_temp_root(tmp_path, monkeypatch, launch, own):
    """Review of #465: brain coverage, brain merge-ready --test, brain release verify and brain ship started pytest
    with the raw environment, so its runs went on filling a shared /tmp. A root the caller set wins."""
    import tempfile
    monkeypatch.setattr(tempsweep, "SHARED_TEMPS", (str(tmp_path),))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    for name in ("PYTEST_DEBUG_TEMPROOT", "BRAIN_TEST_ROOT"):
        monkeypatch.delenv(name, raising=False)
    if own:
        monkeypatch.setenv(own, "/mine")
    seen = []

    def fake_run(argv, env=None, **kwargs):
        if argv[1:3] == ["-m", "pytest"]:
            seen.append((env if env is not None else dict(os.environ)).get("PYTEST_DEBUG_TEMPROOT"))
            return SimpleNamespace(returncode=5, stdout="no tests ran", stderr="")
        return SimpleNamespace(returncode=0, stdout="", stderr="")
    launch(tmp_path, monkeypatch, fake_run)
    assert seen == ["/mine" if own else str(tmp_path / "xdg-cache" / "brain-tmp" / "pytest")]
