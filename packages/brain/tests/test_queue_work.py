"""What `brain queue` asks of the machine (wi-brain-perf-budgets): the same document as a queue that keeps nothing between
two runs, and the files it opens bounded by what changed, not by what the brain holds. The work is counted, never
timed: a count holds on a loaded runner."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from brain import cli, crossstore, governor, graph, paths, queue, resume, sessions, tidy, yamlcache

snapshots = pytest.importorskip("research_graph.snapshots",
                                reason="a research_graph older than this engine (the pinned one): no read index")
from research_graph import yamlio  # noqa: E402

ITEMS = 40        # node files of the store, one per item, as many edge files
PLAIN = 30        # transcripts without a denial
OLD = 1_700_000_000 * 10**9
DENIED = "Permission to use Bash has been denied."

_seen: dict[str, list] = {"open": [], "process": []}
_on = [False]


def _hook(event, args):
    if _on[0] and event == "open" and isinstance(args[0], str):
        _seen["open"].append(os.path.normcase(os.path.abspath(args[0])))
    elif _on[0] and event == "subprocess.Popen":
        _seen["process"].append(args[1])


@pytest.fixture(scope="module", autouse=True)
def _audit():
    sys.addaudithook(_hook)   # an audit hook stays for the process: it counts only within _work


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.delenv(yamlio.CACHE_ENV, raising=False)
    _forget()
    yield
    yamlio.clear()


def _forget() -> None:
    """What a process keeps in memory, dropped: the next run is a new process's."""
    yamlio.clear()
    yamlcache._REPOS.clear()
    yamlcache._DIRS.clear()
    paths._MAIN.clear()


def _at(minutes: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=1, minutes=-minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _denial(cwd: str, sid: str, tid: str, command: str, minutes: int = 0) -> str:
    rows = [{"type": "assistant", "timestamp": _at(minutes), "sessionId": sid, "cwd": cwd, "message": {"content": [
                {"type": "tool_use", "id": tid, "name": "Bash", "input": {"command": command}}]}},
            {"type": "user", "timestamp": _at(minutes + 1), "sessionId": sid, "cwd": cwd, "message": {"content": [
                {"type": "tool_result", "tool_use_id": tid, "is_error": True, "content": DENIED}]}}]
    return "".join(json.dumps(r) + "\n" for r in rows)


@pytest.fixture
def brain(tmp_path, monkeypatch):
    """A made-up brain: a store of one file per item whose edges name another registered store's item, transcripts with
    and without denials (a session's subagents' too), one asking its owner, and the desktop app's session files."""
    from research_graph.cli import main as research_graph
    roots = {}
    for name in ("home", "parent"):
        root = roots[name] = tmp_path / name
        (root / ".git").mkdir(parents=True)
        store = root / "notes" / "graph"
        assert research_graph(["--store", str(store), "--repo-root", str(root), "init", "--owner", "Ada"]) == 0
    nodes, edges = (roots["home"] / "notes" / "graph" / d for d in ("nodes", "edges"))
    for i in range(ITEMS):
        ask = ', props: {open: "which host first?", idea: "Ada, 2026-11-02"}' if i % 7 == 0 else ""
        (nodes / f"wi-{i}.yaml").write_text(
            f'- {{id: wi-{i}, type: WorkItem, status: todo, title: "Item {i}"{ask}}}\n', encoding="utf-8")
        to = "wi-s" if i == 0 else f"wi-{i - 1}"
        (edges / f"wi-{i}.yaml").write_text(f"- {{from: wi-{i}, to: {to}, type: depends_on}}\n", encoding="utf-8")
    (nodes / "ms-w.yaml").write_text("- {id: ms-w, type: Milestone, status: pending, title: Wave, props: {kind: wave, "
                                     'release: 1.0.0, trigger: "its items are done"}}\n', encoding="utf-8")
    (edges / "ms-w.yaml").write_text("".join(f"- {{from: wi-{i}, to: ms-w, type: part_of}}\n" for i in range(3)),
                                     encoding="utf-8")
    (roots["parent"] / "notes" / "graph" / "nodes" / "work.yaml").write_text(
        "- {id: wi-s, type: WorkItem, status: todo, title: Shared}\n", encoding="utf-8")
    reg = tmp_path / "reg" / "projects.yaml"
    reg.parent.mkdir()
    reg.write_text("".join(f"{n}: {{root: {r.as_posix()}}}\n" for n, r in roots.items()), encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    for folder in (*roots.values(), reg.parent):   # written long ago: a snapshot of younger files is not kept
        for d, _dirs, files in os.walk(folder):
            for f in files:
                os.utime(os.path.join(d, f), ns=(OLD, OLD))

    cwd = str(roots["home"])
    logs = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects" / "p"
    (logs / "s-0" / "subagents").mkdir(parents=True)
    plain = json.dumps({"type": "user", "turnOrigin": "human", "timestamp": _at(0), "cwd": cwd,
                        "message": {"content": "go"}}) + "\n"
    for i in range(PLAIN):
        (logs / (f"s-{i}.jsonl" if i % 2 else f"s-0/subagents/agent-{i}.jsonl")).write_text(plain, encoding="utf-8")
    for sid in ("live", "archived", "gone"):
        # the app keeps no file of « gone »: its transcript alone says it is there
        (logs / f"{sid}.jsonl").write_text(plain + _denial(cwd, sid, "t1", f"run {sid}"), encoding="utf-8")
    (logs / "asking.jsonl").write_text(plain + json.dumps(
        {"type": "assistant", "timestamp": _at(2), "cwd": cwd, "message": {"content": [
            {"type": "text", "text": "Done. Shall I ship it?"}]}}) + "\n", encoding="utf-8")
    app = Path(os.environ["LOCALAPPDATA"]) / "Claude-Data" / "acct" / "claude-code-sessions" / "a" / "b"
    app.mkdir(parents=True)
    for n, (sid, archived) in enumerate((("live", False), ("archived", True), ("asking", False))):
        (app / f"local_{n}.json").write_text(json.dumps(
            {"sessionId": f"local_{n}", "cliSessionId": sid, "cwd": cwd, "title": f"T{n}", "isArchived": archived}),
            encoding="utf-8")
    (app / "local_torn.json").write_text("{", encoding="utf-8")
    return {"home": roots["home"], "nodes": nodes, "logs": logs, "app": app, "cwd": cwd}


def _run(brain, capsys) -> dict:
    _forget()
    capsys.readouterr()
    assert cli.main(["--root", str(brain["home"]), "queue", "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def _work(brain, capsys) -> tuple[dict, list[Path], int]:
    """(the document, the files opened under the brain, its transcripts and the app's folder, the processes started)."""
    for found in _seen.values():
        found.clear()
    _on[0] = True
    try:
        doc = _run(brain, capsys)
    finally:
        _on[0] = False
    under = [os.path.normcase(str(brain[k])) + os.sep for k in ("home", "logs", "app")]
    return doc, [Path(f) for f in _seen["open"] if f.startswith(tuple(under))], len(_seen["process"])


def _keeping_nothing(brain, capsys, monkeypatch) -> dict:
    """The document of a queue that reads everything at each run, as it did before: every YAML file, every transcript of
    the window, the app's files through brain.tidy."""
    def states(projects_dir=None, names=None):
        st = tidy.app_state()
        known = {cli_: ("archived" if st.sessions.get(app, {}).get("archived") else "live")
                 for cli_, app in st.cli.items()}
        return (lambda sid: known.get(sid) or ("live" if sid in names else "gone")) if st.seen else None
    with monkeypatch.context() as m:
        m.setenv(yamlio.CACHE_ENV, "0")
        m.setattr(queue, "_load_unmarked", dict)
        m.setattr(queue, "_save_unmarked", lambda files: None)
        m.setattr(queue, "session_states", states)
        return _run(brain, capsys)


def _calls(doc: dict) -> set[str]:
    return {e["title"] for e in doc["entries"] if e["source"] == "denial"}


def test_the_document_is_the_one_a_full_read_gives(brain, capsys, monkeypatch):
    want = _keeping_nothing(brain, capsys, monkeypatch)
    assert _calls(want) == {"Bash: run live", "Bash: run gone"} and want["expired"] == 1
    assert {e["source"] for e in want["entries"]} >= {"denial", "session", "prop:open"}
    assert _run(brain, capsys) == want                     # the first run, which fills what it keeps
    assert snapshots.stats["writes"] and queue.unmarked_file().is_file()
    assert _run(brain, capsys) == want                     # the next one, which reads it


def test_a_second_run_opens_only_what_may_have_changed(brain, capsys):
    _, first, _ = _work(brain, capsys)
    assert len([f for f in first if f.suffix == ".yaml"]) > 2 * ITEMS   # each item's node and edges
    assert len({f for f in first if f.suffix == ".jsonl"}) == PLAIN + 4
    _, again, processes = _work(brain, capsys)
    store = [f for f in again if "graph" in f.parts and f.suffix == ".yaml" and f.parent.name in ("nodes", "edges")]
    assert store == []                                     # none, whatever the number of items
    logs = {f.stem for f in again if f.suffix == ".jsonl"}
    assert logs == {"live", "archived", "gone"}            # those that hold a denial, whatever the number of others
    assert [f.name for f in again if f.name.startswith("local_")] == ["local_torn.json"] * 2   # it never parses
    assert processes <= 2                                  # git, once a project whose .git the files do not settle


def test_what_changed_is_seen(brain, capsys, monkeypatch):
    _run(brain, capsys)
    with open(brain["logs"] / "s-1.jsonl", "a", encoding="utf-8") as fh:   # read before without a denial
        fh.write(_denial(brain["cwd"], "s-1", "t9", "run later", 5))
    (brain["nodes"] / "wi-1.yaml").write_text(
        '- {id: wi-1, type: WorkItem, status: todo, title: "Item 1", props: {open: "and now?"}}\n', encoding="utf-8")
    (brain["app"] / "local_0.json").write_text(json.dumps(
        {"sessionId": "local_0", "cliSessionId": "live", "cwd": brain["cwd"], "isArchived": True}), encoding="utf-8")
    doc = _run(brain, capsys)
    assert _calls(doc) == {"Bash: run later", "Bash: run gone"} and doc["expired"] == 2
    assert "wi-1:open" in {e["id"] for e in doc["entries"]}
    assert doc == _keeping_nothing(brain, capsys, monkeypatch)


@pytest.mark.parametrize("text", ["{", "[]", '{"v": 0, "files": {}}', '{"v": 1, "markers": ["other"], "files": {}}',
                                  '{"v": 1, "files": []}'])
def test_a_cache_that_is_not_this_engine_s_is_read_as_none(brain, capsys, text):
    want = _run(brain, capsys)
    queue.unmarked_file().write_text(text, encoding="utf-8")
    assert queue._load_unmarked() == {}
    assert _run(brain, capsys) == want


def test_the_cache_of_the_transcripts_holds_no_text(brain, capsys):
    _run(brain, capsys)
    data = json.loads(queue.unmarked_file().read_text(encoding="utf-8"))
    assert set(data) == {"v", "markers", "files"} and len(data["files"]) == PLAIN + 1
    assert all(len(stamp) == 2 and all(type(n) is int for n in stamp) for stamp in data["files"].values())


def test_a_transcript_gone_leaves_the_cache(brain, capsys):
    _run(brain, capsys)
    (brain["logs"] / "s-3.jsonl").unlink()
    _run(brain, capsys)
    assert not any(f.endswith("s-3.jsonl") for f in queue._load_unmarked())


def test_engine_args_are_the_same_from_their_snapshot(brain, monkeypatch):
    home = brain["home"]
    store = home / "notes" / "graph"
    want = crossstore.engine_args(home, store)
    assert want == ["--foreign-store",
                    f"parent:notes/graph={home.parent / 'parent' / 'notes' / 'graph'}"]
    with snapshots.disk_index(paths.brain_home() / "cache" / "index", lambda p: True):
        assert crossstore.engine_args(home, store) == want
        with monkeypatch.context() as m:
            m.setattr(crossstore, "holders", None)   # not computed again
            assert crossstore.engine_args(home, store) == want
        edge = store / "edges" / "wi-0.yaml"
        edge.write_text("- {from: wi-0, to: wi-1, type: depends_on}\n", encoding="utf-8")
        assert crossstore.engine_args(home, store) == []   # its edges name only its own ids now


def test_a_store_read_from_its_snapshot_is_the_same_and_a_caller_may_change_it(brain, monkeypatch):
    store = brain["home"] / "notes" / "graph"
    want = resume.Store.load(store)
    assert len([n for n in want.nodes if n.startswith("wi-")]) == ITEMS and len(want.edges) >= ITEMS
    with snapshots.disk_index(paths.brain_home() / "cache" / "index", lambda p: True):
        assert resume.Store.load(store) == want
        with monkeypatch.context() as m:
            m.setattr(resume, "_load_list", None)   # no file of the store is read again
            got = resume.Store.load(store)
            assert got == want and list(got.nodes) == list(want.nodes)
            got.nodes["wi-0"]["title"] = "changed"
            assert resume.Store.load(store) == want
        (store / "nodes" / "wi-2.yaml").unlink()
        assert "wi-2" not in resume.Store.load(store).nodes


def test_app_known_tells_no_app_from_an_app_without_a_session(tmp_path):
    assert sessions.app_known() is None
    acct = Path(os.environ["LOCALAPPDATA"]) / "Claude-Data" / "acct"
    acct.mkdir(parents=True)
    assert sessions.app_known() is None
    (acct / "git-worktrees.json").write_text("{}", encoding="utf-8")   # its worktree register alone: the app is here
    assert sessions.app_known() == {}


# --- the conditions of what is kept ---

INDEX = ("nodes", "holders")   # the snapshots this read added


def _snapshots(kind: str) -> list[Path]:
    return sorted((paths.brain_home() / "cache" / "index").glob(f"{kind}-*.pkl"))


def _text(brain, capsys, *argv: str) -> str:
    _forget()
    capsys.readouterr()
    assert cli.main(["--root", str(brain["home"]), *argv]) == 0
    return capsys.readouterr().out


@pytest.mark.parametrize("argv", [("next",), ("next", "--json"), ("resume", "--offline"), ("queue",),
                                  ("queue", "--explain"), ("queue", "--all")], ids=" ".join)
def test_what_reads_a_store_prints_the_same_bytes(brain, capsys, monkeypatch, argv):
    # brain next prints the machine's memory, which moves between two runs
    monkeypatch.setattr(governor, "memory_info", lambda: {"committed": 50.0, "available_gb": 16.0,
                                                          "commit_free_gb": 32.0})
    # and brain resume the minute it is made at, which may pass between two runs
    at = datetime.now(timezone.utc)
    monkeypatch.setattr(resume, "datetime", type("Fixed", (datetime,), {"now": classmethod(lambda cls, tz=None: at)}))
    with monkeypatch.context() as m:
        m.setenv(yamlio.CACHE_ENV, "0")   # every file of the store read, as before
        want = _text(brain, capsys, *argv)
    assert "wi-0" in want
    assert _text(brain, capsys, *argv) == want
    assert _snapshots("nodes")
    assert _text(brain, capsys, *argv) == want


@pytest.mark.parametrize("cls", ["sealed", "resident", "secret", "tenant:acme"])
def test_a_store_of_a_class_past_confidential_is_never_kept(brain, capsys, monkeypatch, tmp_path, cls):
    want = _run(brain, capsys)
    assert all(_snapshots(kind) for kind in INDEX)
    cfg = tmp_path / "cfg" / "config.json"
    cfg.parent.mkdir()
    cfg.write_text(json.dumps({"v": 1, "identity": {"owner": "Ada", "kind": "person"}, "classes": {"stores": {
        "graph": {"class": cls, "paths": ["notes/**"]}}}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    for _ in range(2):   # what an earlier class left is removed, and nothing is written again
        got = _run(brain, capsys)
        assert [(e["id"], e["title"]) for e in got["entries"]] == [(e["id"], e["title"]) for e in want["entries"]]
        assert not any(_snapshots(kind) for kind in INDEX)


def test_a_store_edited_within_the_second_is_read_as_it_is(brain, capsys, monkeypatch):
    node = brain["nodes"] / "wi-1.yaml"
    for word in ("one?", "two?", "six?"):   # the same size, one write after the other
        node.write_text(f'- {{id: wi-1, type: WorkItem, status: todo, title: "Item 1", props: {{open: "{word}"}}}}\n',
                        encoding="utf-8")
        assert [e["title"] for e in _run(brain, capsys)["entries"] if e["id"] == "wi-1:open"] == [word]
    edge = brain["home"] / "notes" / "graph" / "edges" / "wi-0.yaml"
    for to, count in (("wi-1", 0), ("wi-s", 2), ("wi-2", 0)):
        edge.write_text(f"- {{from: wi-0, to: {to}, type: depends_on}}\n", encoding="utf-8")
        _forget()
        with snapshots.disk_index(paths.brain_home() / "cache" / "index", lambda p: True):
            assert len(crossstore.engine_args(brain["home"], edge.parents[1])) == count


@pytest.mark.parametrize("damage", ["gone", "torn", "foreign"])
def test_an_index_missing_or_damaged_is_built_again(brain, capsys, damage):
    want = _run(brain, capsys)
    for f in [f for kind in INDEX for f in _snapshots(kind)]:
        if damage == "gone":
            f.unlink()
        else:
            f.write_bytes(f.read_bytes()[:100] if damage == "torn" else b"not a snapshot")
    queue.unmarked_file().unlink()
    assert _run(brain, capsys) == want
    assert _run(brain, capsys) == want


def test_a_machine_without_some_stores_of_the_registry(brain, capsys, monkeypatch):
    reg = Path(os.environ["BRAIN_PROJECTS"])
    reg.write_text(reg.read_text(encoding="utf-8") + f"away: {{root: {(reg.parent / 'away').as_posix()}}}\n",
                   encoding="utf-8")
    want = _keeping_nothing(brain, capsys, monkeypatch)
    assert _run(brain, capsys) == want and _run(brain, capsys) == want
    away = brain["home"].parent / "parent"   # the store its edge reaches leaves the machine
    away.rename(away.with_name("elsewhere"))
    with snapshots.disk_index(paths.brain_home() / "cache" / "index", lambda p: True):
        assert crossstore.engine_args(brain["home"], brain["nodes"].parent) == []


def test_two_queues_writing_the_cache_at_once_leave_a_whole_one(brain):
    code = ("import sys; from brain import queue\n"
            "for i in range(40): queue._save_unmarked({f'{sys.argv[1]}-{n}': [n, i] for n in range(500)})")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)}
    runs = [subprocess.Popen([sys.executable, "-c", code, name], env=env) for name in ("a", "b")]
    while any(p.poll() is None for p in runs):
        f = queue.unmarked_file()
        try:
            text = f.read_text(encoding="utf-8")
        except OSError:   # not there yet, or being replaced on Windows
            continue
        assert len(json.loads(text)["files"]) == 500
    assert [p.returncode for p in runs] == [0, 0]
    assert len({name.split("-")[0] for name in queue._load_unmarked()}) == 1
    assert [f.name for f in queue.unmarked_file().parent.iterdir() if f.suffix == ".tmp"] == []


@pytest.mark.parametrize("name", ["work.yaml", "wi-0.yaml"], ids=["another store's node", "its own edge"])
@pytest.mark.parametrize("answer", [crossstore.engine_args, crossstore.foreign_nodes])
def test_a_file_locked_for_a_moment_is_not_kept_as_an_answer(brain, monkeypatch, name, answer):
    home, store = brain["home"], brain["nodes"].parent
    folder = store / "edges" if name == "wi-0.yaml" else home.parent / "parent" / "notes" / "graph" / "nodes"
    want = answer(home, store)
    assert want
    real = graph.load_yaml_file

    def locked(path):
        if Path(path) == folder / name:
            raise PermissionError(13, "locked by another program", str(path))
        return real(path)
    with snapshots.disk_index(paths.brain_home() / "cache" / "index", lambda p: True):
        with monkeypatch.context() as m:
            m.setattr(graph, "load_yaml_file", locked)
            assert not answer(home, store)   # the tolerant read, as without the index
        assert answer(home, store) == want
        assert _snapshots("holders") + _snapshots("foreign")   # and this one is kept
        assert answer(home, store) == want


def test_a_store_sealed_after_an_upgrade_leaves_no_snapshot_of_the_engine_before(brain, monkeypatch):
    import brain as engine
    store, index = brain["nodes"].parent, paths.brain_home() / "cache" / "index"
    want = resume.Store.load(store)
    with snapshots.disk_index(index, lambda p: True):
        resume.Store.load(store)
        monkeypatch.setattr(engine, "__version__", "999.0.0")
        snapshots.stats.update(hits=0)
        assert resume.Store.load(store) == want and snapshots.stats["hits"] == 0   # another engine's: not read
        assert len(_snapshots("nodes")) == 1                                       # written over, not beside
        assert resume.Store.load(store) == want and snapshots.stats["hits"] == 1
        monkeypatch.setattr(engine, "__version__", "999.1.0")
    with snapshots.disk_index(index, lambda p: False):   # sealed since
        assert resume.Store.load(store) == want
    assert _snapshots("nodes") == []


def test_a_session_two_account_folders_hold_keeps_both_its_transcripts(brain, capsys, monkeypatch):
    other = brain["app"].parents[3] / "acct2" / "claude-code-sessions" / "a" / "b"
    other.mkdir(parents=True)
    (other / "local_1.json").write_text(json.dumps(   # local_1 is « archived » in the first folder
        {"sessionId": "local_1", "cliSessionId": "again", "cwd": brain["cwd"], "isArchived": True}), encoding="utf-8")
    st = tidy.app_state()
    known = sessions.app_known()
    assert known == {c: "archived" if st.sessions[a]["archived"] else "live" for c, a in st.cli.items()}
    assert known["archived"] == known["again"] == "archived"
    doc = _run(brain, capsys)
    assert doc["expired"] == 1 and doc == _keeping_nothing(brain, capsys, monkeypatch)


def test_a_broken_registry_fails_no_read_that_does_not_need_it(brain):
    home, store = brain["home"], brain["nodes"].parent
    (store / "edges" / "wi-0.yaml").write_text("- {from: wi-0, to: wi-1, type: depends_on}\n", encoding="utf-8")
    Path(os.environ["BRAIN_PROJECTS"]).write_text("home: {root: [\n", encoding="utf-8")
    assert crossstore.engine_args(home, store) == []   # its edges name only its own ids
    with snapshots.disk_index(paths.brain_home() / "cache" / "index", lambda p: True):
        assert crossstore.engine_args(home, store) == [] and crossstore.foreign_nodes(home, store) is None


def test_a_cache_that_cannot_be_written_costs_a_read_never_an_error(brain, capsys, monkeypatch):
    want = _run(brain, capsys)
    queue.unmarked_file().unlink()
    queue.unmarked_file().mkdir()
    assert _run(brain, capsys) == want
