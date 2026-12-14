"""brain.tempsweep: the session temp folders and lot copies a finished session leaves, swept at zero token
(wi-brain-auto-cleanup-on-merge); brain doctor's temp-filesystem and swap warnings."""

import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from brain import closing, tempsweep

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
    assert text[0] == "== temp folders: 3 session folder(s) and lot copies, 1 to remove (2 MB)"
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


def test_a_session_whose_worktree_is_gone_goes_without_waiting(tmp_path):
    r = root(tmp_path)
    s = folder(r / "-wt" / SID)   # written just now
    transcript(tmp_path, "-wt", SID, str(tmp_path / "removed-worktree"))
    (sw,) = tempsweep.plan(h=none_held())
    assert sw.remove and sw.why.startswith("its session's folder is gone")
    assert tempsweep.apply([sw], none_held()) and not s.exists()
    assert not (r / "-wt").exists()   # the emptied slug folder goes too


def test_the_apply_checks_again_who_holds_it(tmp_path):
    s = folder(root(tmp_path) / "-a" / SID, OLD)
    (sw,) = tempsweep.plan(h=none_held())
    late = tempsweep.Holds(readable=True, paths=[(str(s / "scratchpad" / "out.txt"), 7)])
    assert tempsweep.apply([sw], late) == [f"kept {s}: held by process 7"] and s.is_dir()


def test_nothing_is_swept_without_a_process_table(tmp_path):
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
    p = SimpleNamespace(pr=SimpleNamespace(head="claude/brain-x"))
    done = [f"removed worktree {wt}", "deleted branch claude/brain-x"]
    assert closing._sweep(p, done) == [f"tidy: removed session temp folder {s} (0 MB)"]

    def broken(**kw):
        raise OSError("disk gone")
    monkeypatch.setattr(tempsweep, "plan", broken)
    assert closing._sweep(p, done) == ["tidy: warning: the temp folders were not swept: disk gone"]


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
    fs = SimpleNamespace(f_blocks=100, f_bfree=20, f_files=1000, f_ffree=900)
    monkeypatch.setattr(os, "statvfs", lambda p: fs, raising=False)
    mem = tmp_path / "meminfo"
    mem.write_text("MemTotal: 100 kB\nSwapTotal:  4194304 kB\nSwapFree:  100000 kB\n", encoding="utf-8")
    got = tempsweep.warnings([tmp_path], str(mem))
    assert got[0] == (f"temp: {tmp_path.as_posix()}'s filesystem uses 80 % of its space: brain tidy lists the idle "
                      "session folders and lot copies, --apply removes them")
    assert got[1].startswith("swap: 98 % of 4.0 GiB in use")
    fs.f_bfree, fs.f_ffree = 50, 100   # half full, its inodes 90 % used
    mem.write_text("SwapTotal: 4194304 kB\nSwapFree: 4000000 kB\n", encoding="utf-8")
    assert tempsweep.warnings([tmp_path], str(mem)) == [
        f"temp: {tmp_path.as_posix()}'s filesystem uses 90 % of its inodes: brain tidy lists the idle session folders "
        "and lot copies, --apply removes them"]
    mem.write_text("SwapTotal: 0 kB\nSwapFree: 0 kB\n", encoding="utf-8")   # no swap: nothing to say
    fs.f_ffree = 900
    assert tempsweep.warnings([tmp_path], str(mem)) == []
    assert tempsweep.warnings([tmp_path / "gone"], str(tmp_path / "no-meminfo")) == []
