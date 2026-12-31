import errno
import io
import os
import signal
import stat
import struct
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from brain import cli, graph, notes, shutdown, stateio

from conftest import git_init, run_git

JOURNAL = "# Journal\n\nOne entry per day.\n\n## 2026-10-31 — Old day\n\n- done\n"
LOG = ("# Decisions\n\n## 2026-10-30 — Old rule (ADR)\n\n**Context.** c\n\n**Décision.** d\n\n"
       "## 2026-10-30 — Old rule (ADR)\n\n**Context.** again\n")


def _file(tmp_path, name, text, crlf=False):
    f = tmp_path / name
    f.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))
    return f


def test_journal_new_entry_then_lines_append_only(tmp_path):
    f = _file(tmp_path, "journal.md", JOURNAL)
    assert notes.journal_add(f, ["first", "- already a bullet\n  continued", "two\nlines\n\n1. numbered"],
                             title="New  day", day="2026-11-01") == "entry"
    assert notes.journal_add(f, ["second " + "word " * 30], day="2026-11-01") == "lines"
    text = f.read_text(encoding="utf-8")
    assert text.startswith(JOURNAL.rstrip())
    tail = text[len(JOURNAL.rstrip()):]
    assert tail.startswith("\n\n## 2026-11-01 — New day\n\n- first\n- already a bullet continued\n- two lines\n"
                           "1. numbered\n- second word")
    assert all(len(line) <= notes.WIDTH for line in text.splitlines())
    assert text.splitlines()[-1].startswith("  word")  # wrapped under the bullet's text


def test_journal_refuses_another_day_and_secrets(tmp_path):
    f = _file(tmp_path, "journal.md", JOURNAL)
    with pytest.raises(notes.NotesError, match="last entry is 2026-10-31"):
        notes.journal_add(f, ["x"], day="2026-11-01")
    with pytest.raises(notes.NotesError, match="secret"):
        notes.journal_add(f, ["token " + "ghp_" + "a" * 36], day="2026-10-31")
    assert f.read_text(encoding="utf-8") == JOURNAL
    with pytest.raises(notes.NotesError, match="no journal"):
        notes.journal_add(tmp_path / "none.md", ["x"], title="t")


def test_journal_keeps_crlf(tmp_path):
    f = _file(tmp_path, "journal.md", JOURNAL, crlf=True)
    notes.journal_add(f, ["line"], day="2026-10-31")
    raw = f.read_bytes().decode("utf-8")
    assert raw.endswith("- done\r\n- line\r\n") and "\n" not in raw.replace("\r\n", "")


def test_adr_new_template_label_and_todo(tmp_path):
    f = _file(tmp_path, "decisions.md", LOG)
    out = notes.adr_new(f, "New rule (ADR)", {"context": "Why now.", "decision": "Do it:\n- one\n- two",
                                             "why_not_script": "needs judgement"}, day="2026-11-01")
    assert out == {"id": "adr-2026-11-01-new-rule-adr", "title": "New rule (ADR)", "supersedes": "",
                   "todo": ["why", "revisit"], "file": f}
    tail = f.read_text(encoding="utf-8")[len(LOG.rstrip()):]
    assert tail == ("\n\n## 2026-11-01 — New rule (ADR)\n\n**Context.** Why now.\n\n**Décision.** Do it:\n- one\n- two"
                    "\n\n**Why.** TODO\n\n**Revisit if.** TODO\n\n**Why not a script.** needs judgement\n")


def test_adr_ids_follow_research_graph_and_reversal(tmp_path):
    f = _file(tmp_path, "decisions.md", LOG)
    text = f.read_text(encoding="utf-8")
    assert notes.find_adr(text, "Old rule")[2] == "adr-2026-10-30-old-rule-adr-1"  # the second heading
    assert notes.find_adr(text, "adr-2026-10-30-old-rule-adr")[1] == "Old rule (ADR)"
    out = notes.adr_new(f, "", {"trigger": "it broke", "decision": "undo"}, day="2026-11-01",
                        reverses="adr-2026-10-30-old-rule-adr-1")
    assert out["title"] == "REVERSAL: Old rule"
    assert out["id"] == "adr-2026-11-01-reversal-old-rule"
    assert out["supersedes"] == "adr-2026-10-30-old-rule-adr-1"
    tail = f.read_text(encoding="utf-8")[len(LOG.rstrip()):]
    assert "**Supersedes.** 2026-10-30 — Old rule (ADR) (`adr-2026-10-30-old-rule-adr-1`)" in tail
    assert tail.index("**Trigger.**") < tail.index("**New decision.** undo") < tail.index("**Migration.** TODO")
    with pytest.raises(notes.NotesError, match="no ADR"):
        notes.adr_new(f, "", {}, reverses="adr-nope")


def test_graph_edits_keep_crlf(store):
    for f in (store / "nodes" / "work.yaml", store / "edges" / "work.yaml"):
        f.write_bytes(f.read_bytes().replace(b"\n", b"\r\n"))
    graph.add_item(store, "wi-three", "Third", after=["wi-one"], today="2026-11-01")
    graph.close_item(store, "wi-one", "engine #1", "ok", today="2026-11-01")
    for f in (store / "nodes" / "work.yaml", store / "edges" / "work.yaml"):
        raw = f.read_bytes()
        assert raw.count(b"\n") == raw.count(b"\r\n")
    nodes = {n["id"]: n for n in yaml.safe_load((store / "nodes" / "work.yaml").read_text(encoding="utf-8"))}
    assert nodes["wi-one"]["props"]["done"] == "2026-11-01 ok" and nodes["wi-one"]["status"] == "done"


# --- a write in one step (wi-brain-store-writes-atomic)

OLD = b"- {id: wi-a, title: \"\xc3\xa9t\xc3\xa9\"}\r\n" * 400   # 13 KB
NEW = "- {id: wi-b}\n" * 1500


def _listing(folder):
    return sorted(p.name for p in folder.iterdir())


def _linked(link, to):
    try:
        link.symlink_to(to)
    except OSError:
        pytest.skip("no symbolic link here")


def _no_replace(monkeypatch, code=errno.EACCES):
    """The system replaces no file (a reader holds each open, on Windows); no real wait between the tries."""
    def replace(src, dst):
        raise OSError(code, os.strerror(code), str(dst))
    monkeypatch.setattr(os, "replace", replace)
    monkeypatch.setattr(stateio.time, "sleep", lambda s: None)


@pytest.mark.skipif(os.name == "nt", reason="a limit on a file's size")
@pytest.mark.parametrize("linked", [False, True])
def test_a_write_the_system_cuts_leaves_the_old_file_whole(tmp_path, linked):
    """The system itself refuses the write half way, as a full disk does."""
    f = tmp_path / "real.yaml"
    f.write_bytes(OLD)
    if linked:
        _linked(tmp_path / "work.yaml", f)
    code = ("import resource, signal, sys\nfrom pathlib import Path\nfrom brain import notes\n"
            "signal.signal(signal.SIGXFSZ, signal.SIG_IGN)\nresource.setrlimit(resource.RLIMIT_FSIZE, (8192, 8192))\n"
            "notes.write(Path(sys.argv[1]), '- {id: wi-b}\\n' * 1500)\n")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p), "PYTHONDONTWRITEBYTECODE": "1"}
    ran = subprocess.run([sys.executable, "-c", code, str(tmp_path / "work.yaml" if linked else f)], env=env,
                         capture_output=True, text=True)
    assert ran.returncode == 1 and "File too large" in ran.stderr
    assert f.read_bytes() == OLD and _listing(tmp_path) == ["real.yaml"] + ["work.yaml"] * linked


@pytest.mark.parametrize("stop", [KeyboardInterrupt, OSError(errno.ENOSPC, "No space left on device")])
def test_a_write_stopped_before_its_end_leaves_the_old_file_whole(tmp_path, monkeypatch, stop):
    f = tmp_path / "work.yaml"
    f.write_bytes(OLD)

    def fsync(fd):   # all of it is written, nothing is in place
        raise stop
    monkeypatch.setattr(os, "fsync", fsync)
    with pytest.raises(stop if isinstance(stop, type) else type(stop)):
        notes.write(f, NEW)
    assert f.read_bytes() == OLD and _listing(tmp_path) == ["work.yaml"]


def test_a_full_disk_leaves_the_graph_and_the_log_whole(store, monkeypatch):
    """By their own writers: brain item add and brain journal add."""
    journal = store.parent / "journal.md"
    journal.write_text("# Journal\n\n## 2026-11-01 — One\n\n- a\n", encoding="utf-8")
    before = {f: f.read_bytes() for f in store.parent.rglob("*") if f.is_file()}
    monkeypatch.setenv("BRAIN_FAULT", "write:disk-full")
    with pytest.raises(OSError):
        graph.add_item(store, "wi-three", "Third", today="2026-11-01")
    with pytest.raises(OSError):
        notes.journal_add(journal, ["b"], day="2026-11-01")
    assert {f: f.read_bytes() for f in store.parent.rglob("*") if f.is_file()} == before


@pytest.mark.parametrize("old", [None, b"", b"\xff\xfe not UTF-8", b"no final newline", OLD])
@pytest.mark.parametrize("nl", ["\n", "\r\n"])
@pytest.mark.parametrize("text", ["", "no final newline", "a\n\nb \u00e9\u2014\U0001f600\n"])
def test_what_is_written_is_the_text_with_the_files_line_ends(tmp_path, old, nl, text):
    f = tmp_path / "work.yaml"
    if old is not None:
        f.write_bytes(old)
    notes.write(f, text, nl)
    assert f.read_bytes() == text.replace("\n", nl).encode("utf-8") and _listing(tmp_path) == ["work.yaml"]


@pytest.mark.skipif(os.name == "nt", reason="permission bits")
@pytest.mark.parametrize("mode", [0o600, 0o644, 0o664, 0o755])
def test_a_file_keeps_its_mode(tmp_path, mode):
    f = tmp_path / "work.yaml"
    f.write_bytes(OLD)
    f.chmod(mode)
    notes.write(f, NEW)
    assert stat.S_IMODE(f.stat().st_mode) == mode and f.read_bytes() == NEW.encode()


@pytest.mark.parametrize("absolute", [True, False])
def test_a_link_stays_a_link_and_the_file_it_names_is_written(tmp_path, absolute):
    kept, seen = tmp_path / "kept", tmp_path / "graph"
    kept.mkdir()
    seen.mkdir()
    (kept / "real.yaml").write_bytes(OLD)
    to = kept / "real.yaml" if absolute else Path("..") / "kept" / "real.yaml"
    _linked(seen / "work.yaml", to)
    notes.write(seen / "work.yaml", NEW)
    assert os.readlink(seen / "work.yaml").endswith(str(to)) and (kept / "real.yaml").read_bytes() == NEW.encode()
    assert _listing(kept) == ["real.yaml"] and _listing(seen) == ["work.yaml"]


def test_a_file_of_two_names_keeps_both(tmp_path):
    """Replaced, one name would hold the new text and the other the old one."""
    f, other = tmp_path / "work.yaml", tmp_path / "other.yaml"
    f.write_bytes(OLD)
    try:
        os.link(f, other)
    except OSError:
        pytest.skip("no hard link here")
    notes.write(f, NEW)
    assert f.read_bytes() == other.read_bytes() == NEW.encode()


def test_what_was_refused_still_is_and_no_folder_is_made(tmp_path):
    with pytest.raises(FileNotFoundError):
        notes.write(tmp_path / "typo" / "work.yaml", NEW)
    assert _listing(tmp_path) == []
    f = tmp_path / "work.yaml"
    f.write_bytes(OLD)
    f.chmod(0o444)
    if os.access(f, os.W_OK):
        pytest.skip("this user writes any file")
    try:
        with pytest.raises(PermissionError):   # a rename would take no notice of it
            notes.write(f, NEW)
        assert f.read_bytes() == OLD and _listing(tmp_path) == ["work.yaml"]
    finally:
        f.chmod(0o644)


@pytest.mark.skipif(os.name == "nt", reason="permission bits")
def test_a_folder_that_takes_no_new_file_is_no_new_refusal(tmp_path):
    f = tmp_path / "graph" / "work.yaml"
    f.parent.mkdir()
    f.write_bytes(OLD)
    f.parent.chmod(0o555)
    try:
        if os.access(f.parent, os.W_OK):
            pytest.skip("this user writes in any folder")
        notes.write(f, NEW)
        assert f.read_bytes() == NEW.encode()
    finally:
        f.parent.chmod(0o755)


def test_a_file_a_reader_holds_open_is_written(tmp_path):
    """Windows refuses to replace it for as long as it is open: written in place, as before."""
    f = tmp_path / "work.yaml"
    f.write_bytes(OLD)
    code = "import sys; f = open(sys.argv[1], 'rb'); print('open', flush=True); sys.stdin.read()"
    reader = subprocess.Popen([sys.executable, "-c", code, str(f)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              text=True)
    try:
        assert reader.stdout.readline().strip() == "open"
        notes.write(f, NEW)
    finally:
        reader.communicate("")
    assert f.read_bytes() == NEW.encode() and _listing(tmp_path) == ["work.yaml"]


@pytest.mark.parametrize("code", [errno.EACCES, errno.EBUSY])
def test_a_file_that_cannot_be_replaced_is_written_in_place(tmp_path, monkeypatch, code):
    """EBUSY: a file mounted by itself in a container."""
    f = tmp_path / "work.yaml"
    f.write_bytes(OLD)
    _no_replace(monkeypatch, code)
    notes.write(f, NEW, "\r\n")
    assert f.read_bytes() == NEW.replace("\n", "\r\n").encode() and _listing(tmp_path) == ["work.yaml"]


def test_a_disk_that_syncs_no_file_is_no_new_refusal(tmp_path, monkeypatch):
    """Some network file systems answer fsync by EINVAL."""
    f = tmp_path / "work.yaml"
    f.write_bytes(OLD)

    def fsync(fd):
        raise OSError(errno.EINVAL, "Invalid argument")
    monkeypatch.setattr(os, "fsync", fsync)
    notes.write(f, NEW)
    assert f.read_bytes() == NEW.encode() and _listing(tmp_path) == ["work.yaml"]


def test_a_name_with_no_room_for_a_longer_one_is_written(tmp_path):
    f = tmp_path / ("w" * 250 + ".yaml")   # 255 characters: whatever the process's number
    try:
        f.write_bytes(OLD)
    except OSError:
        pytest.skip("no name that long here")
    notes.write(f, NEW)
    assert f.read_bytes() == NEW.encode() and _listing(tmp_path) == [f.name]


def test_a_move_refused_waits_for_nobody(tmp_path, monkeypatch):
    """What another program saves in the meantime would be written over with a text built from what we read before."""
    f, waited = tmp_path / "work.yaml", []
    f.write_bytes(OLD)
    _no_replace(monkeypatch)
    monkeypatch.setattr(stateio.time, "sleep", waited.append)
    notes.write(f, NEW)
    assert f.read_bytes() == NEW.encode() and waited == []


@pytest.mark.skipif(os.name == "nt", reason="groups and access lists of POSIX")
@pytest.mark.parametrize("held", ["another group's", "an access list"])
def test_a_file_whose_rights_a_new_one_would_lose_is_written_in_place(tmp_path, monkeypatch, held):
    f = tmp_path / "work.yaml"
    f.write_bytes(OLD)
    if held == "another group's":   # one this user is not in: a new file could not be given to it
        monkeypatch.setattr(os, "getgroups", lambda: [])
        monkeypatch.setattr(os, "getegid", lambda: f.stat().st_gid + 1)
    else:
        monkeypatch.setattr(os, "listxattr", lambda path, **kw: ["system.posix_acl_access"], raising=False)
    before = f.stat().st_ino
    notes.write(f, NEW)
    assert f.stat().st_ino == before and f.read_bytes() == NEW.encode() and _listing(tmp_path) == ["work.yaml"]


@pytest.mark.skipif(not hasattr(os, "setxattr"), reason="Linux's access lists")
def test_a_folder_that_gives_its_files_an_access_list_gives_a_written_one_none(tmp_path):
    """A new file takes the list of its folder: one user more could read a file that had none."""
    f, no_id = tmp_path / "work.yaml", 0xFFFFFFFF
    f.write_bytes(OLD)
    f.chmod(0o640)
    entries = [(0x01, 7, no_id), (0x02, 7, 65534), (0x04, 5, no_id), (0x10, 7, no_id), (0x20, 0, no_id)]
    try:   # rwx for the user 65534 on every file made here from now on
        os.setxattr(tmp_path, "system.posix_acl_default",
                    struct.pack("<I", 2) + b"".join(struct.pack("<HHI", *e) for e in entries))
    except OSError:
        pytest.skip("no access list on this file system")
    notes.write(f, NEW)
    assert f.read_bytes() == NEW.encode() and "system.posix_acl_access" not in os.listxattr(f)
    assert stat.S_IMODE(f.stat().st_mode) == 0o640 and _listing(tmp_path) == ["work.yaml"]


@pytest.mark.skipif(os.name == "nt", reason="groups of POSIX")
def test_a_signal_during_the_move_does_not_change_the_group(tmp_path, monkeypatch):
    other = [g for g in os.getgroups() if g != os.getegid()]
    if not other:
        pytest.skip("a user of one group")
    f, move = tmp_path / "work.yaml", os.replace
    f.write_bytes(OLD)
    os.chown(f, -1, other[0])

    def replace(src, dst):
        os.kill(os.getpid(), signal.SIGTERM)
        return move(src, dst)
    monkeypatch.setattr(os, "replace", replace)
    with pytest.raises(shutdown.Stopped), shutdown.graceful():
        notes.write(f, NEW)
    assert f.read_bytes() == NEW.encode() and f.stat().st_gid == other[0]


@pytest.mark.parametrize("cut", [0, 40, None])
@pytest.mark.parametrize("stop", [KeyboardInterrupt, OSError(errno.ENOSPC, "No space left on device")])
def test_a_write_in_place_cut_short_is_put_back(tmp_path, monkeypatch, capsys, cut, stop):
    f, real, tries = tmp_path / "work.yaml", Path.write_bytes, []
    f.write_bytes(OLD)
    _no_replace(monkeypatch)

    def write_bytes(path, data):
        tries.append(data)
        if len(tries) == 1:
            real(path, data[:cut])
            raise stop
        return real(path, data)
    monkeypatch.setattr(Path, "write_bytes", write_bytes)
    with pytest.raises(stop if isinstance(stop, type) else type(stop)):
        notes.write(f, NEW)
    assert f.read_bytes() == OLD and _listing(tmp_path) == ["work.yaml"] and capsys.readouterr().err == ""


def test_a_write_in_place_not_put_back_is_said(tmp_path, monkeypatch, capsys):
    f, real = tmp_path / "work.yaml", Path.write_bytes
    f.write_bytes(OLD)
    _no_replace(monkeypatch)

    def write_bytes(path, data):
        if data != OLD:
            real(path, data[:40])
        raise OSError(errno.EIO, "I/O error")
    monkeypatch.setattr(Path, "write_bytes", write_bytes)
    with pytest.raises(OSError):
        notes.write(f, NEW)
    assert f"{f}: cut short, and not put back (I/O error)" in capsys.readouterr().err


@pytest.mark.parametrize("named", [[], ["work.yaml"]])   # open() names its file, a write does not
def test_what_another_program_saves_meanwhile_is_left(tmp_path, monkeypatch, named):
    """Not replaced, and the write in place refused: what it holds by then is not put back to what we had read."""
    f, real = tmp_path / "work.yaml", Path.write_bytes
    f.write_bytes(OLD)
    _no_replace(monkeypatch)

    tries = []

    def write_bytes(path, data):
        tries.append(data)
        if len(tries) > 1:   # a second write is ours, over theirs: it would show
            return real(path, data)
        real(path, b"theirs\n")
        raise PermissionError(errno.EACCES, "Permission denied", *named)
    monkeypatch.setattr(Path, "write_bytes", write_bytes)
    with pytest.raises(PermissionError):
        notes.write(f, NEW)
    assert f.read_bytes() == b"theirs\n"


def test_a_new_file_cut_short_leaves_nothing_to_put_back(tmp_path, monkeypatch):
    f, real = tmp_path / "work.yaml", Path.write_bytes
    _no_replace(monkeypatch)

    def write_bytes(path, data):
        real(path, data[:10])
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(Path, "write_bytes", write_bytes)
    with pytest.raises(OSError, match="No space left"):
        notes.write(f, NEW)
    assert f.read_bytes() == NEW.encode()[:10]


@pytest.mark.skipif(os.name == "nt", reason="a POSIX signal")
def test_a_signal_during_a_write_in_place_waits_for_it(tmp_path, monkeypatch):
    f, real = tmp_path / "work.yaml", Path.write_bytes
    f.write_bytes(OLD)
    _no_replace(monkeypatch)

    def write_bytes(path, data):
        real(path, data[:40])
        os.kill(os.getpid(), signal.SIGTERM)
        return real(path, data)
    monkeypatch.setattr(Path, "write_bytes", write_bytes)
    with pytest.raises(shutdown.Stopped), shutdown.graceful():
        notes.write(f, NEW)
    assert f.read_bytes() == NEW.encode()


def test_a_temporary_file_held_open_as_it_is_moved_is_removed_once_the_text_is_written(tmp_path, monkeypatch):
    """Windows: a program (an antivirus) that holds the new file open has the move and its first removal refused."""
    f, real, refused = tmp_path / "work.yaml", Path.unlink, []
    f.write_bytes(OLD)
    _no_replace(monkeypatch)

    def unlink(path, *a, **kw):
        if path.name.endswith(".tmp") and len(refused) < 3:
            refused.append(path)
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
        return real(path, *a, **kw)
    monkeypatch.setattr(Path, "unlink", unlink)
    notes.write(f, NEW)
    assert len(refused) == 3 and f.read_bytes() == NEW.encode() and _listing(tmp_path) == ["work.yaml"]


# --- the lines of a file, and whose entry they continue ---

def test_a_file_gives_one_bullet_a_line_and_an_indented_line_continues(tmp_path, monkeypatch, capsys):
    f = _file(tmp_path, "journal.md", JOURNAL)
    src = tmp_path / "lines.txt"
    src.write_text("one\ntwo\n  goes on\n- three\nwrapped\n\nfour\n```\ncode\n```\n", encoding="utf-8")
    add = ["--root", str(tmp_path), "journal", "add", "--file", str(f), "--title", "T"]
    assert cli.main([*add, f"@{src}"]) == 0
    assert f.read_text(encoding="utf-8").endswith(
        "- one\n- two goes on\n- three wrapped\n- four\n```\ncode\n```\n")
    monkeypatch.setattr("sys.stdin", io.StringIO("five\nsix\n"))
    assert cli.main([*add, "-"]) == 0
    assert f.read_text(encoding="utf-8").endswith("\n- five\n- six\n")


def _fragments(tmp_path):
    """A repo whose journal is kept as fragments, main at origin/main."""
    root = git_init(tmp_path / "r")
    (root / "notes" / "journal").mkdir(parents=True)
    j = root / "notes" / "journal.md"
    j.write_text("# Journal\n\n## 2026-11-01 — Old form\n\n- a\n", encoding="utf-8")
    notes.journal_add(j, ["theirs"], title="Another stream", day="2026-11-02")
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", "journal")
    run_git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    return root, j


def test_lines_never_continue_an_entry_the_default_branch_holds_already(tmp_path):
    root, j = _fragments(tmp_path)
    run_git(root, "switch", "-q", "-c", "lot")
    with pytest.raises(notes.NotesError, match="« Another stream ».*give --title to start your own"):
        notes.journal_add(j, ["mine"], day="2026-11-02")
    with pytest.raises(notes.NotesError, match="on the default branch already"):   # the legacy file's entries too
        (j.parent / "journal" / next(p.name for p in (j.parent / "journal").iterdir())).unlink()
        notes.journal_add(j, ["mine"], day="2026-11-01")
    run_git(root, "checkout", "-q", "--", "notes")
    notes.journal_add(j, ["mine"], title="My lot", day="2026-11-02")
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", "my entry")
    # another stream's later entry of the day, merged into the branch: the lines still go to mine
    run_git(root, "switch", "-q", "-c", "theirs", "main")
    notes.journal_add(j, ["later"], title="Later stream", day="2026-11-02")
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", "their entry")
    run_git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    run_git(root, "switch", "-q", "lot")
    run_git(root, "merge", "-q", "-m", "main", "theirs")
    assert [s["title"] for s in notes.log_sections(j, "journal")][-1] == "Later stream"
    notes.journal_add(j, ["mine again"], day="2026-11-02")
    texts = {s["title"]: s["text"] for s in notes.log_sections(j, "journal")}
    assert texts["My lot"].endswith("- mine again") and "again" not in texts["Later stream"]


def test_on_the_default_branch_or_without_a_remote_the_days_last_entry_is_continued(tmp_path):
    root, j = _fragments(tmp_path)
    assert notes.journal_add(j, ["more"], day="2026-11-02") == "lines"   # a brain kept in one checkout
    run_git(root, "update-ref", "-d", "refs/remotes/origin/main")
    run_git(root, "switch", "-q", "-c", "lot")
    assert notes.journal_add(j, ["and more"], day="2026-11-02") == "lines"
