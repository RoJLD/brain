"""brain adr new's edges under a file system that refuses a write (wi-brain-adr-new-edges-oserror): one write per file,
put in its place in one move, a transient refusal tried again, and each edge not written named with the command that
adds it."""

import errno
import os
import shlex
import threading
from pathlib import Path

import pytest
import yaml

from brain import cli, filelock, graph, notes, premises
from brain.commands import adr

DAY = "2026-11-05"
NEW = "adr-2026-11-05-one-pass"
ITEMS = [f"wi-n{i:02d}" for i in range(15)]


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
    monkeypatch.setattr(adr, "PAUSES", (0, 0, 0), raising=False)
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
    assert calls == ["work.yaml"] * 4 + ["decisions.yaml"]
    assert _edges(lab, "decisions.yaml") == [(NEW, "rests_on", "wi-one"), (NEW, "revisit_when", "wi-two")]
    out = capsys.readouterr()
    assert f"adr: {NEW} appended to decisions.md; 2 edge(s)" in out.out   # the log is written: said, not hidden
    assert f"2 edge(s) of {NEW} not written (edges/work.yaml: Invalid argument (OSError 22))" in out.err
    for i in ITEMS[:2]:
        assert f"brain --project demo item link {i} decided_by {NEW}" in out.err
    assert "wi-one" not in out.err and "wi-two" not in out.err


@pytest.mark.parametrize("holds", ["open", 'the "fast" path', "$HOME stays", "a `b` c", "100% of it's"])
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
    assert _no_leftover(lab) and len(tries) == (4 if always else 2)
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
