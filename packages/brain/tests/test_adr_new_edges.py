"""brain adr new's edges under a file system that refuses a write (wi-brain-adr-new-edges-oserror): one write per file,
put in its place in one move, a transient refusal tried again, and each edge not written named with the command that
adds it."""

import errno
import io
import os
import shlex
import subprocess
import sys
import threading
from pathlib import Path

import pytest
import yaml

from brain import cli, filelock, graph, notes, premises
from brain.commands import adr

DAY = "2026-11-05"
NEW = "adr-2026-11-05-one-pass"
ITEMS = [f"wi-n{i:02d}" for i in range(15)]


class Clock:
    """brain adr new's own time: a pause passes at once, and is counted."""
    now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


@pytest.fixture
def lab(store, tmp_path, monkeypatch):
    """A registered project whose store takes premises, with fifteen items to decide and a log; no real wait."""
    root = store.parents[1]
    schema = store / "schema.yaml"
    schema.write_text(schema.read_text(encoding="utf-8").replace(
        "edge_types: [", "edge_types: [rests_on, revisit_when, affects, "), encoding="utf-8")
    with open(store / "nodes" / "work.yaml", "a", encoding="utf-8") as fh:
        fh.writelines(f'- {{id: {i}, type: WorkItem, status: todo, title: "{i}"}}\n' for i in ITEMS)
    (root / "notes" / "decisions.md").write_text("# Decisions\n\n## 2026-10-30 — Old\n\n**Context.** c\n",
                                                 encoding="utf-8")
    reg = tmp_path / "projects.yaml"
    reg.write_text(f"demo: {{root: {root.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    monkeypatch.setattr(graph, "research_graph_json", lambda *a: None)
    monkeypatch.setattr(adr, "time", Clock(), raising=False)
    return store


def _new(*args, affects=False):
    return cli.main(["--project", "demo", "adr", "new", "One pass", "--context", "c", "--decision", "d", "--why", "w",
                     "--revisit", "r", "--date", DAY, *([] if affects else ["--no-affects"]), *args])


def _decides(ids=ITEMS):
    return [x for i in ids for x in ("--decides", i)]


def _edges(store, name="work.yaml"):
    f = store / "edges" / name
    return [(e["from"], e["type"], e["to"]) for e in yaml.safe_load(f.read_text(encoding="utf-8")) or []
            if NEW in (e["from"], e["to"])] if f.is_file() else []


def _refusing(monkeypatch, store, refuse, exc=None):
    """Every write of one of the store's edges files goes through ``refuse(path, n)`` (n: its rank from 1), which says
    whether the system refuses it; returns the names written to, in order."""
    real, move, calls = notes.write, os.replace, []

    def ask(path):
        calls.append(path.name)
        if refuse(path, len(calls)):
            raise exc or OSError(errno.EINVAL, "Invalid argument", str(path))

    def write(path, text, nl="\n"):
        if path.parent == store / "edges":   # in place, as the other writers do
            ask(path)
        return real(path, text, nl)

    def replace(src, dst):
        if Path(dst).parent == store / "edges":
            ask(Path(dst))
        return move(src, dst)
    monkeypatch.setattr(notes, "write", write)
    monkeypatch.setattr(os, "replace", replace)
    return calls


def _no_leftover(store):
    return not [f.name for f in (store / "edges").iterdir() if f.suffix != ".yaml"]


def test_fifteen_edges_are_one_write(lab, monkeypatch, capsys):
    calls = _refusing(monkeypatch, lab, lambda path, n: n == 6)   # the incident: five edges, then OSError 22
    assert _new(*_decides()) == 0
    assert _edges(lab) == [(i, "decided_by", NEW) for i in ITEMS]
    assert calls == ["work.yaml"] and "15 edge(s)" in capsys.readouterr().out


def test_a_writer_that_fails_once_writes_each_edge_once(lab, monkeypatch, capsys):
    calls = _refusing(monkeypatch, lab, lambda path, n: n == 1)
    assert _new(*_decides(ITEMS[:3]), "--rests-on", "wi-one=open") == 0
    assert _edges(lab) == [(i, "decided_by", NEW) for i in ITEMS[:3]]
    assert _edges(lab, "decisions.yaml") == [(NEW, "rests_on", "wi-one")]
    assert calls == ["work.yaml", "work.yaml", "decisions.yaml"] and _no_leftover(lab)
    out = capsys.readouterr()
    assert "4 edge(s)" in out.out and out.err == ""


def test_a_writer_that_always_fails_names_each_edge_and_the_command_that_adds_it(lab, monkeypatch, capsys):
    before = (lab / "edges" / "work.yaml").read_bytes()
    calls = _refusing(monkeypatch, lab, lambda path, n: path.name == "work.yaml")
    assert _new(*_decides(ITEMS[:2]), "--rests-on", "wi-one=open", "--revisit-when", "wi-two=done") == 1
    assert (lab / "edges" / "work.yaml").read_bytes() == before and _no_leftover(lab)
    assert set(calls[:-1]) == {"work.yaml"} and len(calls) > 4 and calls[-1] == "decisions.yaml"
    assert 1.5 < adr.time.now <= 2   # « about two seconds a file »
    assert _edges(lab, "decisions.yaml") == [(NEW, "rests_on", "wi-one"), (NEW, "revisit_when", "wi-two")]
    out = capsys.readouterr()
    assert f"adr: {NEW} appended to decisions.md; 2 edge(s)" in out.out   # the log is written: said, not hidden
    assert f"2 edge(s) of {NEW} not written (edges/work.yaml: Invalid argument (OSError 22))" in out.err
    for i in ITEMS[:2]:
        assert f"brain --project demo item link {i} decided_by {NEW}" in out.err
    assert "wi-one" not in out.err and "wi-two" not in out.err


@pytest.mark.parametrize("holds", ["open", "-draft", 'the "fast" path', "$HOME stays", "a `b` c", "100% of it's"])
def test_the_command_that_adds_a_premise_holds_its_values(lab, monkeypatch, capsys, holds):
    """The line printed, run once the disk has room again: the same edges, the values as given."""
    with monkeypatch.context() as full:
        _refusing(full, lab, lambda path, n: True, OSError(errno.ENOSPC, "No space left on device"))
        assert _new("--rests-on", f"wi-one={holds}", "--affects", "wi-two=weakens:wi-one") == 1
    lines = [x.strip() for x in capsys.readouterr().err.splitlines() if x.startswith("  brain ")]
    with open(lab / "nodes" / "work.yaml", "a", encoding="utf-8") as fh:   # what brain sync derives from the log
        fh.write(f'- {{id: {NEW}, type: ADR, status: active, title: "One pass"}}\n')
    for line in lines:
        assert cli.main(shlex.split(line)[1:]) == 0, line
    got = {e["type"]: e["props"] for e in premises.edges(lab)}
    assert got["rests_on"]["holds"] == holds and got["affects"] == {"effect": "weakens", "via": "wi-one"}


def test_a_layer_a_reader_holds_open_is_written(lab):
    """Windows refuses to replace a file another process holds open: it is written in place."""
    code = "import sys; f = open(sys.argv[1], 'rb'); print('open', flush=True); sys.stdin.read()"
    reader = subprocess.Popen([sys.executable, "-c", code, str(lab / "edges" / "work.yaml")], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True)
    try:
        assert reader.stdout.readline().strip() == "open"
        assert _new("--decides", "wi-one") == 0
    finally:
        reader.communicate("")
    assert _edges(lab) == [("wi-one", "decided_by", NEW)] and _no_leftover(lab)


@pytest.mark.parametrize("cut", [0, 40, -7])
def test_a_write_in_place_cut_short_is_put_back(lab, monkeypatch, cut):
    f = lab / "edges" / "work.yaml"
    before, real, tries = f.read_bytes(), Path.write_bytes, []

    def write_bytes(path, data):
        if path == f:
            tries.append(data)
            if len(tries) == 1:
                real(path, data[:cut])
                raise OSError(errno.EINVAL, "Invalid argument")
        return real(path, data)

    def replace(src, dst):
        raise PermissionError(errno.EACCES, "Permission denied", str(dst))
    monkeypatch.setattr(Path, "write_bytes", write_bytes)
    monkeypatch.setattr(os, "replace", replace)
    assert _new("--decides", "wi-one") == 0
    assert tries[1] == before and len(tries) == 3   # put back, then written whole
    assert _edges(lab) == [("wi-one", "decided_by", NEW)] and _no_leftover(lab)


def test_a_file_cut_short_and_not_put_back_keeps_its_whole_copy(lab, monkeypatch, capsys):
    f, real = lab / "edges" / "work.yaml", Path.write_bytes
    before = f.read_bytes()

    def write_bytes(path, data):
        if path == f:   # a disk that refuses from now on, after the first bytes
            real(path, data[:10])
            raise OSError(errno.EIO, "I/O error")
        return real(path, data)

    def replace(src, dst):
        raise PermissionError(errno.EACCES, "Permission denied", str(dst))
    monkeypatch.setattr(Path, "write_bytes", write_bytes)
    monkeypatch.setattr(os, "replace", replace)
    assert _new("--decides", "wi-one") == 1
    (copy,) = [x for x in (lab / "edges").iterdir() if x.suffix == ".tmp"]
    assert f"its whole content is in {copy.name}" in capsys.readouterr().err
    assert copy.read_bytes().startswith(before.rstrip()) and NEW.encode() in copy.read_bytes()


def test_a_read_only_layer_is_refused_and_leaves_nothing(lab, monkeypatch, capsys):
    f = lab / "edges" / "work.yaml"
    before = f.read_bytes()
    f.chmod(0o444)
    if os.access(f, os.W_OK):   # root writes whatever the mode: it is given the answer of a read-only file system
        real = os.access
        monkeypatch.setattr(os, "access", lambda path, mode, **kw: not (Path(path) == f and mode & os.W_OK)
                            and real(path, mode, **kw))
    try:
        assert _new("--decides", "wi-one") == 1 and f.read_bytes() == before and _no_leftover(lab)
        assert "read-only" in capsys.readouterr().err
    finally:
        f.chmod(0o644)


def test_a_full_disk_is_said_at_once(lab, monkeypatch, capsys):
    calls = _refusing(monkeypatch, lab, lambda path, n: True, OSError(errno.ENOSPC, "No space left on device"))
    assert _new(*_decides(ITEMS[:1])) == 1
    assert len(calls) == 1 and "No space left on device" in capsys.readouterr().err


@pytest.mark.parametrize("always", [False, True])
def test_a_write_cut_short_never_reaches_the_file(lab, monkeypatch, capsys, always):
    f = lab / "edges" / "work.yaml"
    before, real, tries = f.read_bytes(), Path.write_bytes, []

    def write_bytes(path, data):
        if path.parent == lab / "edges" and path.name.endswith(".tmp"):
            tries.append(path)
            if always or len(tries) == 1:
                real(path, data[:-7])
                raise OSError(errno.EINVAL, "Invalid argument", str(path))
        return real(path, data)
    monkeypatch.setattr(Path, "write_bytes", write_bytes)
    assert _new(*_decides(ITEMS[:3])) == (1 if always else 0)
    assert _edges(lab) == ([] if always else [(i, "decided_by", NEW) for i in ITEMS[:3]])
    assert _no_leftover(lab) and (len(tries) > 4 if always else len(tries) == 2)
    if always:
        assert f.read_bytes() == before


def test_what_another_writer_does_meanwhile_stands(lab, monkeypatch):
    """brain item unlink takes an edge away between our read and our write: neither the retry nor the write brings it
    back."""
    f = lab / "edges" / "work.yaml"
    f.write_text(f.read_text(encoding="utf-8") + "- {from: wi-two, to: wi-one, type: depends_on}\n", encoding="utf-8")
    real, tries = Path.write_bytes, []

    def write_bytes(path, data):
        done = real(path, data)
        if path.parent == lab / "edges" and path.name.endswith(".tmp"):
            tries.append(path)
            if len(tries) == 1:
                graph.unlink(lab, "wi-two", "wi-one")
        return done
    monkeypatch.setattr(Path, "write_bytes", write_bytes)
    assert _new("--decides", "wi-one") == 0
    held = yaml.safe_load(f.read_text(encoding="utf-8"))
    assert {"from": "wi-two", "to": "wi-one", "type": "depends_on"} not in held
    assert {"from": "wi-one", "to": NEW, "type": "decided_by"} in held and len(tries) == 2


def test_a_read_refused_after_the_log_names_its_edge(lab, monkeypatch, capsys):
    (lab / "nodes" / "wi-own.yaml").write_text('- {id: wi-own, type: WorkItem, status: todo, title: "Own"}\n',
                                               encoding="utf-8")
    real = graph.is_own_file

    def is_own_file(f, nid):
        if f.name == "wi-own.yaml":
            raise PermissionError(errno.EACCES, "Permission denied", str(f))
        return real(f, nid)
    monkeypatch.setattr(graph, "is_own_file", is_own_file)
    assert _new("--decides", "wi-one", "--decides", "wi-own") == 1
    assert _edges(lab) == [("wi-one", "decided_by", NEW)]
    err = capsys.readouterr().err
    assert f"item link wi-own decided_by {NEW}" in err and "Permission denied" in err and "wi-one" not in err


def test_the_computed_affects_refused_a_read_hide_nothing(lab, monkeypatch, capsys):
    _refusing(monkeypatch, lab, lambda path, n: path.name == "work.yaml")
    monkeypatch.setattr(adr, "_affect_rows", lambda *a: [{"id": "wi-two", "effect": "weakens", "via": "x"}])
    real = premises.check_add

    def check_add(store, src, *a, **k):
        if src == NEW:
            raise PermissionError(errno.EACCES, "Permission denied")
        return real(store, src, *a, **k)
    monkeypatch.setattr(premises, "check_add", check_add)
    assert _new("--decides", "wi-one", affects=True) == 1
    err = capsys.readouterr().err
    assert f"item link wi-one decided_by {NEW}" in err and "the computed affects are not written" in err


def test_a_layer_that_does_not_read_is_said_before_the_log_is_written(lab, capsys):
    f, log = lab / "edges" / "work.yaml", lab.parents[1] / "notes" / "decisions.md"
    f.write_text(f.read_text(encoding="utf-8") + "- {from: wi-one, to: \n", encoding="utf-8")
    before = f.read_bytes(), log.read_bytes()
    assert _new("--decides", "wi-one") == 1 and (f.read_bytes(), log.read_bytes()) == before
    assert "work.yaml: not readable, nothing written" in capsys.readouterr().err
    f.write_bytes(b"- {from: wi-one, to: \xff}\n")   # not UTF-8
    assert _new("--decides", "wi-one") == 1 and log.read_bytes() == before[1]
    assert "work.yaml: not readable, nothing written" in capsys.readouterr().err
    assert _new() == 0 and log.read_bytes() != before[1]   # an ADR with no edge reads none


def test_an_adr_written_again_after_its_log_was_put_back_doubles_no_edge(lab, capsys):
    log = lab.parents[1] / "notes" / "decisions.md"
    before = log.read_bytes()
    assert _new("--decides", "wi-one", "--rests-on", "wi-two=open") == 0
    log.write_bytes(before)   # git checkout notes/decisions.md, the edges kept
    capsys.readouterr()
    assert _new("--decides", "wi-one", "--rests-on", "wi-two=open", "--decides", "wi-n00") == 0
    assert _edges(lab) == [("wi-one", "decided_by", NEW), ("wi-n00", "decided_by", NEW)]
    assert _edges(lab, "decisions.yaml") == [(NEW, "rests_on", "wi-two")]
    assert f"note: wi-one -> {NEW}: already linked (decided_by in work.yaml), kept as it is" in capsys.readouterr().err
    log.write_bytes(before)
    assert _new("--rests-on", "wi-two=done") == 1   # another value: never kept in silence
    err = capsys.readouterr().err
    assert "already linked (rests_on in decisions.yaml), with other values" in err
    lines = [x.strip() for x in err.splitlines() if x.startswith("  brain ")]
    assert "decision premise rm" in lines[0] and "--holds=done" in lines[1] and len(lines) == 2
    assert [e["props"]["holds"] for e in premises.edges(lab)] == ["open"]


def test_an_edge_asked_for_twice_is_written_once(lab, capsys):
    assert _new("--decides", "wi-one", "--decides", "wi-one", "--rests-on", "wi-two", "--rests-on", "wi-two") == 0
    assert _edges(lab) == [("wi-one", "decided_by", NEW)]
    assert _edges(lab, "decisions.yaml") == [(NEW, "rests_on", "wi-two")]
    log = lab.parents[1] / "notes" / "decisions.md"
    before = log.read_bytes()
    assert _new("--rests-on", "wi-two=open", "--rests-on", "wi-two=done") == 1   # refused before the log is written
    assert "wi-two: given twice as rests_on, with different values" in capsys.readouterr().err
    assert log.read_bytes() == before


def _holding(store, inside, leave):
    with adr._store_lock(store):
        inside.set()
        leave.wait(30)


@pytest.mark.parametrize("wait", [20.0, 0.0])
def test_two_at_once_wait_for_each_other_and_a_lock_not_had_is_no_refusal(lab, monkeypatch, capsys, wait):
    monkeypatch.setattr(adr, "LOCK_WAIT", wait)
    inside, leave = threading.Event(), threading.Event()
    t = threading.Thread(target=_holding, args=(lab, inside, leave))
    t.start()
    try:
        assert inside.wait(30)
        if wait:
            threading.Timer(0.5, leave.set).start()   # let go while the other waits
        assert _new("--decides", "wi-one") == 0
        assert _edges(lab) == [("wi-one", "decided_by", NEW)]
        err = capsys.readouterr().err
        assert leave.is_set() and err == "" if wait else "is held by" in err and "written without the lock" in err
    finally:
        leave.set()
        t.join()
    assert not list(filelock.Lock("x", 1).folder.glob("graph-*.lock"))


def test_a_locks_folder_that_refuses_is_no_refusal(lab, monkeypatch, capsys):
    real = os.open

    def refuse(path, *a, **k):
        if str(path).endswith(".lock"):
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
        return real(path, *a, **k)
    monkeypatch.setattr(os, "open", refuse)
    assert _new("--decides", "wi-one") == 0 and _edges(lab) == [("wi-one", "decided_by", NEW)]
    assert "written without the lock" in capsys.readouterr().err


def test_a_node_with_files_of_its_own_keeps_its_edges_there(lab, capsys):
    (lab / "nodes" / "wi-own.yaml").write_text('- {id: wi-own, type: WorkItem, status: todo, title: "Own"}\n',
                                               encoding="utf-8")
    assert _new("--decides", "wi-own", "--decides", "wi-one") == 0
    assert _edges(lab, "wi-own.yaml") == [("wi-own", "decided_by", NEW)]
    assert _edges(lab) == [("wi-one", "decided_by", NEW)]
    assert premises.edges(lab) == [] and "2 edge(s)" in capsys.readouterr().out


def _held_open(monkeypatch, store, on_write):
    """No edges file can be replaced (a reader holds each), and ``on_write(path, data, write)`` does the write in
    place."""
    real = Path.write_bytes

    def write_bytes(path, data):
        if path.parent == store / "edges" and path.suffix == ".yaml":
            return on_write(path, data, real)
        return real(path, data)

    def replace(src, dst):
        raise PermissionError(errno.EACCES, "Permission denied", str(dst))
    monkeypatch.setattr(Path, "write_bytes", write_bytes)
    monkeypatch.setattr(os, "replace", replace)


def test_a_file_neither_replaced_nor_written_costs_two_seconds(lab, monkeypatch, capsys):
    def refused(path, data, write):
        raise PermissionError(errno.EACCES, "Permission denied", str(path))
    _held_open(monkeypatch, lab, refused)
    assert _new("--decides", "wi-one", "--rests-on", "wi-two=open") == 1
    assert 3 < adr.time.now <= 4   # two files
    err = capsys.readouterr().err
    assert "item link wi-one decided_by" in err and "--rests-on wi-two" in err and _no_leftover(lab)


def test_another_writers_content_is_left_after_a_refused_write_in_place(lab, monkeypatch):
    """Another writer gets in as our own write in place fails: what it wrote is not put back to what we had read."""
    f = lab / "edges" / "work.yaml"
    theirs = f.read_bytes().rstrip() + b"\n- {from: wi-two, to: wi-one, type: depends_on}\n"
    tries = []

    def first_theirs(path, data, write):
        tries.append(data)
        if len(tries) == 1:
            write(path, theirs)
            raise OSError(errno.EINVAL, "Invalid argument")
        return write(path, data)
    _held_open(monkeypatch, lab, first_theirs)
    assert _new("--decides", "wi-one") == 0
    held = yaml.safe_load(f.read_text(encoding="utf-8"))
    assert {"from": "wi-two", "to": "wi-one", "type": "depends_on"} in held and len(tries) == 2
    assert _edges(lab) == [("wi-one", "decided_by", NEW)] and _no_leftover(lab)


@pytest.mark.parametrize("put_back", [True, False])
def test_an_interrupt_during_the_write_in_place_loses_nothing(lab, monkeypatch, capsys, put_back):
    f = lab / "edges" / "work.yaml"
    before, tries = f.read_bytes(), []

    def interrupted(path, data, write):
        tries.append(data)
        if len(tries) == 1:
            write(path, b"")
            raise KeyboardInterrupt
        if put_back:
            return write(path, data)
        raise OSError(errno.EIO, "I/O error", str(path))
    _held_open(monkeypatch, lab, interrupted)
    note, group = "2026-11-05: x", [{"from": "wi-one", "to": NEW, "type": "decided_by"}]
    with pytest.raises(KeyboardInterrupt):
        adr._append(lab, group, "edges/work.yaml", note, {NEW: "ADR"}, 0.0)
    if put_back:
        assert f.read_bytes() == before and _no_leftover(lab)
        return
    (copy,) = [x for x in (lab / "edges").iterdir() if x.suffix == ".tmp"]
    assert f.read_bytes() == b"" and NEW.encode() in copy.read_bytes()
    assert f"cut short, and not put back (I/O error): its whole content is in {copy.name}" in capsys.readouterr().err


def test_an_interrupt_once_the_write_in_place_is_whole_keeps_it(lab, monkeypatch, capsys):
    """Every edge is there: nothing is put back, no copy is left, and the interrupt goes on."""
    tries = []

    def interrupted(path, data, write):
        tries.append(data)
        write(path, data)
        raise KeyboardInterrupt
    _held_open(monkeypatch, lab, interrupted)
    group = [{"from": "wi-one", "to": NEW, "type": "decided_by"}]
    with pytest.raises(KeyboardInterrupt):
        adr._append(lab, group, "edges/work.yaml", "2026-11-05: x", {NEW: "ADR"}, 0.0)
    assert _edges(lab) == [("wi-one", "decided_by", NEW)] and len(tries) == 1 and _no_leftover(lab)
    assert capsys.readouterr().err == ""


def test_a_second_interrupt_names_the_whole_copy(lab, monkeypatch, capsys):
    def interrupted(path, data, write):
        write(path, b"")
        raise KeyboardInterrupt
    _held_open(monkeypatch, lab, interrupted)
    group = [{"from": "wi-one", "to": NEW, "type": "decided_by"}]
    with pytest.raises(KeyboardInterrupt):
        adr._append(lab, group, "edges/work.yaml", "2026-11-05: x", {NEW: "ADR"}, 0.0)
    (copy,) = [x for x in (lab / "edges").iterdir() if x.suffix == ".tmp"]
    assert f"its whole content is in {copy.name}" in capsys.readouterr().err


@pytest.mark.parametrize("opened", [False, True])
def test_a_file_that_stays_unreadable_is_not_said_cut(lab, monkeypatch, capsys, opened):
    """Another program holds it alone for good: our copy must not go over its save. Refused as the file opens, nothing
    of ours is in it; refused later, nobody can say."""
    f, real, refused = lab / "edges" / "work.yaml", Path.read_bytes, []
    before = f.read_bytes()

    def on_write(path, data, write):
        refused.append(path)
        raise PermissionError(errno.EACCES, "Permission denied", *([] if opened else [str(path)]))

    def read_bytes(path):
        if path == f and refused:
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
        return real(path)
    _held_open(monkeypatch, lab, on_write)
    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    assert _new("--decides", "wi-one") == 1
    err = capsys.readouterr().err
    assert ("maybe cut short, it cannot be read (Permission denied): compare it with .work.yaml." in err) is opened
    assert "not put back" not in err and real(f) == before and _no_leftover(lab) is not opened


def test_the_time_between_two_writes_is_not_the_files(lab, monkeypatch):
    edges = adr._Edges(lab, NEW)
    assert edges.write([{"from": "wi-one", "to": NEW, "type": "decided_by"}], graph.WORK_EDGES)
    adr.time.now += 11   # what decision impact computes meanwhile
    append, tries = adr._append, []

    def twice(*args):
        tries.append(args)
        if len(tries) <= 2:
            raise OSError(errno.EINVAL, "Invalid argument")
        return append(*args)
    monkeypatch.setattr(adr, "_append", twice)
    assert edges.write([{"from": "wi-two", "to": NEW, "type": "decided_by"}], graph.WORK_EDGES) and not edges.missing


def test_a_pair_held_by_another_type_is_named_with_both_commands(lab, capsys):
    f = lab / "edges" / "work.yaml"
    f.write_text(f.read_text(encoding="utf-8") + f"- {{from: wi-one, to: {NEW}, type: depends_on}}\n", encoding="utf-8")
    assert _new("--decides", "wi-one") == 1
    err = capsys.readouterr().err
    assert "already linked (depends_on in work.yaml)" in err and "with other values" not in err
    assert [x.strip() for x in err.splitlines() if x.startswith("  brain ")] == [
        f"brain --project demo item unlink wi-one {NEW}", f"brain --project demo item link wi-one decided_by {NEW}"]
    assert _edges(lab) == [("wi-one", "depends_on", NEW)]


def test_a_file_that_cannot_be_read_is_not_taken_for_a_cut_one(lab, monkeypatch):
    """Another writer holds the file alone while it saves: our write in place is refused, the read after it too; what
    it saved stands."""
    f = lab / "edges" / "work.yaml"
    theirs = f.read_bytes().rstrip() + b"\n- {from: wi-two, to: wi-one, type: depends_on}\n"
    real_read, alone = Path.read_bytes, []

    def on_write(path, data, write):
        if not alone:
            alone.append(True)
        if alone[0]:
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
        return write(path, data)
    _held_open(monkeypatch, lab, on_write)

    def read_bytes(path):
        if path == f and alone and alone[0]:
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
        return real_read(path)

    def sleep(seconds):   # it ends its save during our first pause after the refusal
        adr.time.now += seconds
        if alone and alone[0]:
            with open(f, "wb") as fh:
                fh.write(theirs)
            alone[0] = False
    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    monkeypatch.setattr(adr.time, "sleep", sleep, raising=False)
    assert _new("--decides", "wi-one") == 0
    held = yaml.safe_load(f.read_text(encoding="utf-8"))
    assert {"from": "wi-two", "to": "wi-one", "type": "depends_on"} in held
    assert _edges(lab) == [("wi-one", "decided_by", NEW)] and _no_leftover(lab)


def test_a_file_not_readable_after_a_good_write_leaves_no_copy(lab, monkeypatch):
    f, real_read, wrote = lab / "edges" / "work.yaml", Path.read_bytes, []

    def read_bytes(path):   # an antivirus scans what was just written
        if path == f and wrote:
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
        return real_read(path)
    _held_open(monkeypatch, lab, lambda path, data, write: write(path, data) and wrote.append(path))
    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    assert _new("--decides", "wi-one") == 0
    assert _edges(lab) == [("wi-one", "decided_by", NEW)] and _no_leftover(lab)


def test_many_files_refused_do_not_add_up_past_the_next_ones_wait(lab, monkeypatch, capsys):
    """Fifteen decided nodes with an edges file each, none writable: the next adr new still gets the lock."""
    ids = [f"wi-n{i:02d}" for i in range(15)]
    (lab / "nodes" / "more.yaml").write_text(
        "".join(f'- {{id: {i}, type: WorkItem, status: todo, title: "{i}"}}\n' for i in ids), encoding="utf-8")
    tried = []

    def refused(store, group, name, *rest):
        tried.append(name)
        raise PermissionError(errno.EACCES, "Permission denied", name)
    monkeypatch.setattr(adr, "_append", refused)
    monkeypatch.setattr(graph, "_own_edges_file", lambda store, src: f"edges/{src}.yaml")
    assert _new(*(x for i in ids for x in ("--decides", i))) == 1
    assert set(tried) == {f"edges/{i}.yaml" for i in ids} and adr.time.now <= 11 < adr.LOCK_WAIT
    err = capsys.readouterr().err
    assert all(f"item link {i} decided_by" in err for i in ids)


def test_a_store_slow_to_read_still_gets_its_second_try(lab, monkeypatch):
    append, tries = adr._append, []

    def slow(*args):
        tries.append(args)
        adr.time.now += 5   # the store alone takes more than the two seconds
        if len(tries) == 1:
            raise OSError(errno.EINVAL, "Invalid argument")
        return append(*args)
    monkeypatch.setattr(adr, "_append", slow)
    assert _new("--decides", "wi-one") == 0
    assert _edges(lab) == [("wi-one", "decided_by", NEW)] and len(tries) == 2


def test_a_write_refused_once_whole_is_not_done_twice(lab, monkeypatch):
    tries = []

    def on_write(path, data, write):   # the error comes with the close
        tries.append(data)
        write(path, data)
        raise OSError(errno.EINVAL, "Invalid argument")
    _held_open(monkeypatch, lab, on_write)
    assert _new("--decides", "wi-one") == 0
    assert _edges(lab) == [("wi-one", "decided_by", NEW)] and len(tries) == 1 and _no_leftover(lab)


# --- the reviews' last findings (wi-brain-writers-review-lows)

def test_the_system_names_the_file_it_refuses_to_open_and_not_the_one_it_refuses_to_write(tmp_path):
    """What _in_place tells an untouched file from a cut one by."""
    with pytest.raises(OSError) as opening:
        tmp_path.write_bytes(b"x")   # a folder
    assert opening.value.filename == str(tmp_path)
    with open(tmp_path / "f", "w+b", buffering=0) as fh:
        os.close(fh.fileno())
        with pytest.raises(OSError) as writing:
            fh.write(b"x")
        assert writing.value.filename is None
        os.dup2(os.open(tmp_path / "g", os.O_CREAT | os.O_WRONLY), fh.fileno())   # its close() needs one


def _dead_pid():
    done = subprocess.Popen([sys.executable, "-c", ""])
    done.wait()
    return done.pid


def test_what_a_killed_adr_new_left_is_named_or_removed(lab, monkeypatch, capsys):
    """Killed before its move, it leaves the only copy of its edges beside the layer; killed later, nothing is lost."""
    edges, pid = lab / "edges", _dead_pid()
    before = (edges / "work.yaml").read_bytes()
    only, held = edges / f".work.yaml.{pid}.tmp", edges / f".decisions.yaml.{pid}.tmp"
    only.write_bytes(before + b"- {from: wi-one, to: adr-lost, type: decided_by}\n")
    (edges / "decisions.yaml").write_bytes(b"# premises\n- {from: wi-one, to: wi-two, type: rests_on}\n")
    held.write_bytes(b"# premises\n")
    other = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE)
    ours = edges / f".work.yaml.{other.pid}.tmp"   # a live process's: it is writing
    ours.write_bytes(b"x")
    try:
        assert _new() == 0
    finally:
        other.communicate(b"")
    err = capsys.readouterr().err
    assert f"{only}: left by a brain adr new that was stopped" in err and "that work.yaml lacks" in err
    assert only.is_file() and ours.is_file() and not held.exists() and err.count("left by") == 1


@pytest.mark.parametrize("layer", ["refused", "gone"])
def test_a_copy_whose_layer_cannot_be_read_is_kept_and_named(lab, monkeypatch, capsys, layer):
    """It may be the only one there is."""
    edges, real = lab / "edges", Path.read_bytes
    f, only = edges / "old.yaml", edges / f".old.yaml.{_dead_pid()}.tmp"
    only.write_bytes(b"- {from: wi-one, to: adr-lost, type: decided_by}\n")

    def read_bytes(path):
        if path == f:
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
        return real(path)
    if layer == "refused":
        f.write_bytes(only.read_bytes())
        monkeypatch.setattr(Path, "read_bytes", read_bytes)
    adr._say_leftovers(lab)
    assert only.is_file() and f"{only}: left by a brain adr new that was stopped" in capsys.readouterr().err


@pytest.mark.parametrize("pid", [str(2 ** 70), "own"])
def test_a_copy_named_by_a_number_that_is_no_other_process_is_kept_and_named(lab, capsys, pid):
    """Too large for any process; or the number this one has been given since: our own copy takes another name."""
    only = lab / "edges" / f".work.yaml.{os.getpid() if pid == 'own' else pid}.tmp"
    lost = b"- {from: wi-one, to: adr-lost, type: decided_by}\n"
    only.write_bytes(lost)
    assert _new("--decides", "wi-one") == 0 and _edges(lab) == [("wi-one", "decided_by", NEW)]
    assert only.read_bytes() == lost and capsys.readouterr().err.count(f"{only}: left by a brain adr new") == 1


def test_a_copy_of_ours_that_could_take_no_free_name_is_named_too(lab, capsys):
    pid = _dead_pid()
    second = lab / "edges" / f".work.yaml.{pid}.1.tmp"
    second.write_bytes(b"- {from: wi-one, to: adr-lost, type: decided_by}\n")
    adr._say_leftovers(lab)
    assert f"{second}: left by a brain adr new" in capsys.readouterr().err


def test_a_layer_linked_to_its_own_folder_is_said_once(lab, capsys):
    f = lab / "edges" / "work.yaml"
    try:
        (lab / "edges" / "same.yaml").symlink_to(f)
    except OSError:
        pytest.skip("no right to make a link here")
    (lab / "edges" / f".work.yaml.{_dead_pid()}.tmp").write_bytes(b"x: 1\n")
    adr._say_leftovers(lab)
    assert capsys.readouterr().err.count("left by a brain adr new") == 1


def test_what_was_left_beside_a_linked_layer_is_named_too(lab, tmp_path, capsys):
    f, real = lab / "edges" / "work.yaml", tmp_path / "elsewhere" / "real.yaml"
    real.parent.mkdir()
    f.rename(real)
    try:
        f.symlink_to(real)
    except OSError:
        pytest.skip("no right to make a link here")
    left = real.with_name(f".real.yaml.{_dead_pid()}.tmp")
    left.write_bytes(real.read_bytes() + b"- {from: wi-one, to: adr-lost, type: decided_by}\n")
    assert _new() == 0 and left.is_file()
    assert f"{left}: left by a brain adr new that was stopped" in capsys.readouterr().err


def test_a_temporary_folder_that_is_gone_is_named_as_such(lab, monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(adr.tempfile, "tempdir", str(tmp_path / "gone"))
    assert _new("--decides", "wi-one") == 1
    err = capsys.readouterr().err
    assert "edges/work.yaml: the temporary folder: " in err and _no_leftover(lab)


@pytest.mark.parametrize("full", [False, True])
def test_a_full_temporary_folder_is_told_from_a_layer_that_does_not_read(lab, monkeypatch, capsys, full):
    """The copy's write fails with no name in the error, or the layer's read with the layer's."""
    read, write, copying, inside = Path.read_bytes, Path.write_bytes, adr._with_edges, []

    def with_edges(*args):
        inside.append(True)
        try:
            return copying(*args)
        finally:
            inside.clear()

    def read_bytes(path):
        if inside and not full and path == lab / "edges" / "work.yaml":
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
        return read(path)

    def write_bytes(path, data):
        if full and "brain-adr-" in str(path):
            raise OSError(errno.ENOSPC, "No space left on device")
        return write(path, data)
    monkeypatch.setattr(adr, "_with_edges", with_edges)
    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    monkeypatch.setattr(Path, "write_bytes", write_bytes)
    assert _new("--decides", "wi-one") == 1
    err = capsys.readouterr().err
    assert ("edges/work.yaml: the temporary folder: No space left on device" if full else
            "edges/work.yaml: Permission denied") in err and ("temporary folder" in err) is full


def _no_new_file(monkeypatch, store, on_write=None):
    """A folder of edges that takes no new file, its files writable (``on_write`` does that write)."""
    real = Path.write_bytes

    def write_bytes(path, data):
        if path.parent == store / "edges" and path.suffix == ".tmp":
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
        return on_write(path, data, real) if on_write and path.parent == store / "edges" else real(path, data)
    monkeypatch.setattr(Path, "write_bytes", write_bytes)


def test_a_layer_whose_folder_takes_no_new_file_is_written_in_place(lab, monkeypatch, tmp_path, capsys):
    (tmp_path / "temp").mkdir()
    monkeypatch.setattr(adr.tempfile, "tempdir", str(tmp_path / "temp"))
    _no_new_file(monkeypatch, lab)
    assert _new("--decides", "wi-one") == 0 and _edges(lab) == [("wi-one", "decided_by", NEW)]
    assert 1 <= adr.time.now < 2 and not list((tmp_path / "temp").iterdir())   # tried again first, then no copy left
    assert _new("--rests-on", "wi-one=open") == 1   # no layer to write in: refused, as before
    assert "Permission denied" in capsys.readouterr().err


def test_a_copy_that_does_not_fit_in_the_temporary_folder_is_taken_away(monkeypatch, tmp_path):
    class Full(io.BytesIO):
        def write(self, data):
            raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(adr.tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(adr.os, "fdopen", lambda fd, mode: os.close(fd) or Full())
    with pytest.raises(OSError, match="No space left"):
        adr._elsewhere(tmp_path / "edges" / "work.yaml", b"x")
    assert not list(tmp_path.iterdir())


def test_a_write_in_place_without_a_copy_beside_says_where_the_copy_is(lab, monkeypatch, tmp_path, capsys):
    (tmp_path / "temp").mkdir()
    monkeypatch.setattr(adr.tempfile, "tempdir", str(tmp_path / "temp"))

    def cut(path, data, write):
        write(path, data[:10])
        raise OSError(errno.EIO, "I/O error")
    _no_new_file(monkeypatch, lab, cut)
    assert _new("--decides", "wi-one") == 1
    (copy,) = (tmp_path / "temp").iterdir()
    assert f"its whole content is in {copy}" in capsys.readouterr().err and NEW.encode() in copy.read_bytes()


def test_a_writer_that_changed_the_layer_meanwhile_is_not_written_over_in_place(lab, monkeypatch):
    f, real = lab / "edges" / "work.yaml", adr._elsewhere
    theirs = f.read_bytes().rstrip() + b"\n- {from: wi-two, to: wi-one, type: depends_on}\n"
    done = []

    def elsewhere(path, after):
        if not done:
            done.append(f.write_bytes(theirs))
        return real(path, after)
    monkeypatch.setattr(adr, "_elsewhere", elsewhere)
    _no_new_file(monkeypatch, lab)
    assert _new("--decides", "wi-one") == 0
    assert {"from": "wi-two", "to": "wi-one", "type": "depends_on"} in yaml.safe_load(f.read_text(encoding="utf-8"))
    assert _edges(lab) == [("wi-one", "decided_by", NEW)]


def test_an_edge_taken_away_by_another_writer_does_not_come_back(lab, monkeypatch):
    """What it leaves is the start of what we were writing: a write of ours refused as the file opened is not it."""
    f, tries = lab / "edges" / "work.yaml", []
    shorter = f.read_bytes()
    f.write_bytes(shorter.rstrip() + b"\n- {from: wi-two, to: wi-one, type: depends_on}\n")

    def first_theirs(path, data, write):
        tries.append(data)
        if len(tries) == 1:
            write(path, shorter)
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
        return write(path, data)
    _held_open(monkeypatch, lab, first_theirs)
    assert _new("--decides", "wi-one") == 0
    assert {"from": "wi-two", "to": "wi-one", "type": "depends_on"} not in yaml.safe_load(f.read_text(encoding="utf-8"))
    assert _edges(lab) == [("wi-one", "decided_by", NEW)] and len(tries) == 2 and _no_leftover(lab)


def test_a_new_layer_cut_short_is_taken_away(lab, monkeypatch):
    """decisions.yaml did not exist: put back means none, not an empty one."""
    f, tries = lab / "edges" / "decisions.yaml", []

    def cut(path, data, write):
        tries.append(data)
        write(path, data[:10])
        raise OSError(errno.ENOSPC, "No space left on device")
    _held_open(monkeypatch, lab, cut)
    assert not f.exists() and _new("--rests-on", "wi-one=open") == 1
    assert not f.exists() and len(tries) == 1 and _no_leftover(lab)


@pytest.mark.parametrize("code, tried_again", [
    *((c, True) for c in ("EINVAL", "EACCES", "EPERM", "EBUSY", "EAGAIN")),
    *((c, False) for c in ("ENOSPC", "EROFS", "EIO", "ENOENT"))])
def test_only_a_refusal_of_a_moment_is_tried_again(lab, monkeypatch, code, tried_again):
    append, tries = adr._append, []

    def once(*args):
        tries.append(args)
        if len(tries) == 1:
            raise OSError(getattr(errno, code), code)
        return append(*args)
    monkeypatch.setattr(adr, "_append", once)
    assert _new("--decides", "wi-one") == (0 if tried_again else 1) and len(tries) == (2 if tried_again else 1)


def test_the_command_that_adds_an_edge_names_the_places_given(lab, monkeypatch, capsys, tmp_path):
    root, elsewhere = lab.parents[1], tmp_path / "a store"
    lab.rename(elsewhere)
    monkeypatch.delenv("BRAIN_PROJECTS")
    with monkeypatch.context() as full:
        _refusing(full, elsewhere, lambda path, n: True, OSError(errno.ENOSPC, "No space left on device"))
        assert cli.main(["--root", str(root), "--store", str(elsewhere), "adr", "new", "One pass", "--decision", "d",
                         "--date", DAY, "--no-affects", "--decides", "wi-one", "--edges-file", "edges/adrs.yaml"]) == 1
    (line,) = [x.strip() for x in capsys.readouterr().err.splitlines() if x.startswith("  brain ")]
    assert shlex.split(line)[1:5] == ["--root", str(root), "--store", str(elsewhere)]
    assert line.endswith(f"item link wi-one decided_by {NEW} --edges-file edges/adrs.yaml")
    with open(elsewhere / "nodes" / "work.yaml", "a", encoding="utf-8") as fh:
        fh.write(f'- {{id: {NEW}, type: ADR, status: active, title: "One pass"}}\n')
    assert cli.main(shlex.split(line)[1:]) == 0
    assert _edges(elsewhere, "adrs.yaml") == [("wi-one", "decided_by", NEW)]


def test_the_layer_keeps_its_mode(lab, monkeypatch):
    f, real, copied = lab / "edges" / "work.yaml", adr.shutil.copymode, []
    f.chmod(0o640)
    monkeypatch.setattr(adr.shutil, "copymode", lambda a, b: copied.append(Path(a).name) or real(a, b))
    assert _new("--decides", "wi-one") == 0 and copied == ["work.yaml"]
    assert os.name == "nt" or f.stat().st_mode & 0o777 == 0o640   # Windows keeps no such mode


def test_a_layer_that_is_a_link_stays_one(lab, tmp_path):
    f, real = lab / "edges" / "work.yaml", tmp_path / "real.yaml"
    f.rename(real)
    try:
        f.symlink_to(real)
    except OSError:
        pytest.skip("no right to make a link here")
    assert _new("--decides", "wi-one") == 0
    assert f.is_symlink() and NEW in real.read_text(encoding="utf-8") and _no_leftover(lab)


def test_a_store_with_edges_yaml_alone_gets_its_first_layer(lab):
    (lab / "edges.yaml").write_bytes((lab / "edges" / "work.yaml").read_bytes())
    for f in (lab / "edges").iterdir():
        f.unlink()
    (lab / "edges").rmdir()
    assert _new("--decides", "wi-one") == 0 and _edges(lab) == [("wi-one", "decided_by", NEW)]


def test_a_premise_of_another_type_on_the_same_node_is_no_double(lab):
    """A pair holds one edge, and one premise of each type."""
    log = lab.parents[1] / "notes" / "decisions.md"
    before = log.read_bytes()
    assert _new("--rests-on", "wi-two=open") == 0
    log.write_bytes(before)
    assert _new("--rests-on", "wi-two=open", "--revisit-when", "wi-two=done") == 0
    assert _edges(lab, "decisions.yaml") == [(NEW, "rests_on", "wi-two"), (NEW, "revisit_when", "wi-two")]


def test_the_files_of_one_adr_share_their_time_across_its_writes(lab, monkeypatch):
    """Past ALL_S, a file gets its two tries and no more: the next adr new waits on them."""
    def refused(*args):
        raise PermissionError(errno.EACCES, "Permission denied")
    monkeypatch.setattr(adr, "_append", refused)
    edges = adr._Edges(lab, NEW)
    for i in range(12):
        edges.write([{"from": "wi-one", "to": NEW, "type": "decided_by"}], f"edges/l{i}.yaml")
    assert adr.ALL_S <= adr.time.now < adr.ALL_S + 12 * 0.05 + 0.01 and len(edges.missing) == 12
