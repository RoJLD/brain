"""brain adr new's edges under a file system that refuses a write (wi-brain-adr-new-edges-oserror): one write per file,
a transient refusal tried again, and each edge the store does not hold named with the command that adds it."""

import errno
import threading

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


def _new(*args):
    return cli.main(["--project", "demo", "adr", "new", "One pass", "--context", "c", "--decision", "d", "--why", "w",
                     "--revisit", "r", "--date", DAY, "--no-affects", *args])


def _decides(ids=ITEMS):
    return [x for i in ids for x in ("--decides", i)]


def _edges(store, name="work.yaml"):
    f = store / "edges" / name
    return [(e["from"], e["type"], e["to"]) for e in yaml.safe_load(f.read_text(encoding="utf-8")) or []
            if NEW in (e["from"], e["to"])] if f.is_file() else []


def _refusing(monkeypatch, refuse, exc=None):
    """Every write of an edges file goes through ``refuse(path, n)`` (n: its rank from 1), which raises or not;
    returns the names written to, in order."""
    real, calls = notes.write, []

    def write(path, text, nl="\n"):
        if path.parent.name == "edges":
            calls.append(path.name)
            if refuse(path, len(calls)):
                raise exc or OSError(errno.EINVAL, "Invalid argument", str(path))
        return real(path, text, nl)
    monkeypatch.setattr(notes, "write", write)
    return calls


def test_fifteen_edges_are_one_write_and_a_transient_refusal_is_tried_again(lab, monkeypatch, capsys):
    calls = _refusing(monkeypatch, lambda path, n: n == 6)   # the incident: five edges written, then OSError 22
    assert _new(*_decides()) == 0
    assert _edges(lab) == [(i, "decided_by", NEW) for i in ITEMS]
    assert len(calls) < 6 and "15 edge(s)" in capsys.readouterr().out


def test_a_writer_that_fails_once_writes_each_edge_once(lab, monkeypatch, capsys):
    calls = _refusing(monkeypatch, lambda path, n: n == 1)
    assert _new(*_decides(ITEMS[:3]), "--rests-on", "wi-one=open") == 0
    assert _edges(lab) == [(i, "decided_by", NEW) for i in ITEMS[:3]]
    assert _edges(lab, "decisions.yaml") == [(NEW, "rests_on", "wi-one")]
    assert calls == ["work.yaml", "work.yaml", "decisions.yaml"]
    out = capsys.readouterr()
    assert "4 edge(s)" in out.out and out.err == ""


def test_a_writer_that_always_fails_names_each_edge_and_the_command_that_adds_it(lab, monkeypatch, capsys):
    before = (lab / "edges" / "work.yaml").read_bytes()
    calls = _refusing(monkeypatch, lambda path, n: path.name == "work.yaml")
    assert _new(*_decides(ITEMS[:2]), "--rests-on", "wi-one=open", "--revisit-when", "wi-two=done") == 1
    assert (lab / "edges" / "work.yaml").read_bytes() == before and len(calls) == 5   # four tries, then the premises
    assert _edges(lab, "decisions.yaml") == [(NEW, "rests_on", "wi-one"), (NEW, "revisit_when", "wi-two")]
    out = capsys.readouterr()
    assert f"adr: {NEW} appended to decisions.md; 2 edge(s)" in out.out   # the log is written: said, not hidden
    assert f"2 edge(s) of {NEW} not written (edges/work.yaml: Invalid argument (OSError 22))" in out.err
    for i in ITEMS[:2]:
        assert f"brain item link {i} decided_by {NEW}" in out.err
    assert "wi-one" not in out.err and "wi-two" not in out.err


def test_a_premise_not_written_is_named_with_its_values(lab, monkeypatch, capsys):
    _refusing(monkeypatch, lambda path, n: path.name == "decisions.yaml")
    assert _new("--rests-on", "wi-one=open", "--affects", "wi-two=weakens:wi-one") == 1
    err = capsys.readouterr().err
    assert f'brain decision premise add {NEW} --rests-on wi-one --holds "open"' in err
    assert f'brain decision premise add {NEW} --affects wi-two --effect "weakens" --via "wi-one"' in err


def test_a_full_disk_is_said_at_once(lab, monkeypatch, capsys):
    calls = _refusing(monkeypatch, lambda path, n: True, OSError(errno.ENOSPC, "No space left on device"))
    assert _new(*_decides(ITEMS[:1])) == 1
    assert len(calls) == 1 and "No space left on device" in capsys.readouterr().err


@pytest.mark.parametrize("kept", [0, 40, -7, -60])   # emptied, in the old edges, in the last new one, one line less
def test_a_write_cut_short_is_put_back_before_the_next_try(lab, monkeypatch, capsys, kept):
    """write_bytes empties the file first: a try cut in the middle leaves the old edges lost, or half an edge more."""
    f = lab / "edges" / "work.yaml"
    before, real, tries = f.read_bytes(), notes.write, []

    def write(path, text, nl="\n"):
        if path != f:
            return real(path, text, nl)
        tries.append(path)
        if len(tries) < 3:
            data = text.replace("\n", nl).encode("utf-8")
            path.write_bytes(data[:kept])
            raise OSError(errno.EINVAL, "Invalid argument", str(path))
        return real(path, text, nl)
    monkeypatch.setattr(notes, "write", write)
    assert _new(*_decides(ITEMS[:3])) == 0
    assert f.read_bytes().startswith(before.rstrip()) and len(tries) == 3
    assert _edges(lab) == [(i, "decided_by", NEW) for i in ITEMS[:3]]


def test_put_back_leaves_what_another_writer_wrote(lab):
    f = lab / "edges" / "work.yaml"
    before = f.read_bytes()
    f.write_bytes(before + b"\n# 2026-11-05: wi-z (brain item link)\n- {from: wi-one, to: wi-n01, type: depends_on}\n")
    theirs = f.read_bytes()
    ours = [{"from": "wi-one", "to": NEW, "type": "decided_by"}]
    assert adr._put_back(f, before, ours) and f.read_bytes() == theirs


def test_an_edge_asked_for_twice_is_written_once(lab, capsys):
    assert _new("--decides", "wi-one", "--decides", "wi-one", "--rests-on", "wi-two", "--rests-on", "wi-two") == 0
    assert _edges(lab) == [("wi-one", "decided_by", NEW)]
    assert _edges(lab, "decisions.yaml") == [(NEW, "rests_on", "wi-two")]
    log = lab.parents[1] / "notes" / "decisions.md"
    before = log.read_bytes()
    assert _new("--rests-on", "wi-two=open", "--rests-on", "wi-two=done") == 1   # refused before the log is written
    assert "wi-two: given twice as rests_on, with different values" in capsys.readouterr().err
    assert log.read_bytes() == before


def test_two_at_once_wait_for_each_other_and_a_lock_not_had_is_no_refusal(lab, monkeypatch, capsys):
    monkeypatch.setattr(adr, "LOCK_WAIT", 0.0)
    inside, leave = threading.Event(), threading.Event()

    def hold():
        with adr._store_lock(lab):
            inside.set()
            leave.wait(30)
    t = threading.Thread(target=hold)
    t.start()
    try:
        assert inside.wait(30)
        assert _new("--decides", "wi-one") == 0
        err = capsys.readouterr().err
        assert "is held by" in err and "written without the lock" in err
        assert _edges(lab) == [("wi-one", "decided_by", NEW)]
    finally:
        leave.set()
        t.join()
    with adr._store_lock(lab):   # released: had at once
        pass
    assert capsys.readouterr().err == "" and not list(filelock.Lock("x", 1).folder.glob("graph-*.lock"))


def test_a_node_with_files_of_its_own_keeps_its_edges_there(lab, capsys):
    (lab / "nodes" / "wi-own.yaml").write_text('- {id: wi-own, type: WorkItem, status: todo, title: "Own"}\n',
                                               encoding="utf-8")
    assert _new("--decides", "wi-own", "--decides", "wi-one") == 0
    assert _edges(lab, "wi-own.yaml") == [("wi-own", "decided_by", NEW)]
    assert _edges(lab) == [("wi-one", "decided_by", NEW)]
    assert premises.edges(lab) == [] and "2 edge(s)" in capsys.readouterr().out
