"""A source the alerts could not read keeps its open alerts (wi-brain-alerts-unread-source-closes): a scheduler that
times out, a stacks file gone, a path that is not on this machine, `--quick`. Neither resolved nor rung again; one that
was read and holds nothing still closes its own. Then what a pass does with an alert that aged out, and with a line it
cannot keep."""

import json
import re
from datetime import datetime, timedelta, timezone

import pytest
from brain import (alerts, branches, budget, cockpit, codeindex, depprobes, greenprs, notify, projects, stacks, status,
                   timing)
from conftest import git_init
from test_alerts import EVERY_15, NOTIFY
from test_notify import ENV, Fake

UTC = timezone.utc
START = datetime(2026, 11, 3, 8, 0, tzinfo=UTC)


class Clock:
    now = START

    def set(self, *a):
        self.now = datetime(*a, tzinfo=UTC)
        return self.now


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(alerts, "_now", lambda: c.now)
    return c


@pytest.fixture(autouse=True)
def phone(monkeypatch):
    """The notifications, kept by a fake: none leaves."""
    f = Fake()
    monkeypatch.setattr(notify, "_post_json", f.post)
    monkeypatch.setattr(notify, "_smtp", lambda *a: pytest.fail("no mail"))
    monkeypatch.delenv("BRAIN_NOTIFY", raising=False)
    return f


@pytest.fixture(autouse=True)
def machine(monkeypatch):
    """This machine's own probes, all of them empty: a test sets the one it is about."""
    monkeypatch.setattr(alerts, "read_scheduler", lambda cfgs: {})
    monkeypatch.setattr(status, "_probes", lambda root, quick: (None, None) if quick else ({}, (None, {}, {}, None)))
    monkeypatch.setattr(status, "audit_of", lambda p, **k: {"counts": {}, "repos": 0, "unreadable": []})
    monkeypatch.setattr(status, "_children", lambda p: [])
    monkeypatch.setattr(alerts, "checkout_rows", lambda p, scope=None: [])
    monkeypatch.setattr(alerts, "branch_rows", lambda p, scope=None: [])
    monkeypatch.setattr(alerts, "premise_rows", lambda p: [])
    monkeypatch.setattr(depprobes, "_LATEST", {})
    monkeypatch.setattr(greenprs, "_LATEST", {})
    monkeypatch.setattr(greenprs, "run", lambda root=None: {})


def _project(tmp_path, monkeypatch, entry="", name="demo", more=""):
    root = tmp_path / name
    root.mkdir(exist_ok=True)
    text = f"{name}:\n  root: {root.as_posix()}\n"
    for key, body in (("alerts", entry), ("notify", NOTIFY)):
        text += f"  {key}:\n" + "".join(f"    {line}\n" for line in body.strip("\n").splitlines()) if body else ""
    (tmp_path / "projects.yaml").write_text(text + more, encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    return projects.load()[name]


def _pass(p, quick=False):
    """(the project's document, the pass's lines)."""
    data = alerts.run([p], quick=quick)
    return data["projects"][0], alerts.notify_pass(data, {p.name: p}, env=ENV)


def _keys(doc):
    return {a["key"] for a in doc["alerts"]}


def _open(p):
    return set(alerts.state_load()[p.name]["open"])


def _event(at, state="open", key="freshness:prices", severity="warn", **kw):
    return {"v": 1, "kind": "alert", "at": at, "host": "pc", "project": "demo", "task": "nightly-copy", "key": key,
            "severity": severity, "state": state, "message": "the last copy is 26 h old", **kw}


def _write(path, *events):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    return path


def _history(tmp_path):
    return [json.loads(x) for f in sorted((tmp_path / "brain-home" / "alerts").glob("alert-*.jsonl"))
            for x in f.read_text(encoding="utf-8").splitlines()]


def _resolved(lines):
    """The keys a pass said resolved, whatever became of the message (the throttle holds back a second one at info)."""
    return {ln.split(" resolved ", 1)[1].rsplit(": ", 1)[0] for ln in lines if re.match(r"\w+: resolved ", ln)}


def _kept(p, phone, key, source, why, quick=False):
    """One pass that cannot read ``source``: ``key`` stays open, nothing leaves, and the document says why."""
    n = len(phone.posts)
    doc, lines = _pass(p, quick)
    assert key in _keys(doc) and key in _open(p), lines
    assert _resolved(lines) == set() and len(phone.posts) == n, lines
    assert why in (doc.get("unread") or {}).get(source, "") if why else source not in (doc.get("unread") or {})
    return doc


def _closed(p, phone, key):
    """One pass that read everything: ``key`` is closed, and said resolved."""
    doc, lines = _pass(p)
    assert key in _resolved(lines), lines
    assert key not in _keys(doc) | _open(p) and "unread" not in doc


# --- the measured sources ---

ROW = {"name": "snap", "folder": "\\demo\\", "state": "Ready", "last_result": 0, "triggers": EVERY_15}
LATE, FRESH = {**ROW, "last_run": "2026-11-01T08:00:00Z"}, {**ROW, "last_run": "2026-11-03T07:59:00Z"}


def test_the_scheduler_that_does_not_answer_keeps_its_tasks_alerts(tmp_path, monkeypatch, phone):
    p = _project(tmp_path, monkeypatch, "scheduler: ['\\demo']\ntasks:\n  copy: {every: 1h, ledger: copy*}\n"
                                        "  permanent: {running: true}")
    timing.write_event(timing.make_event("copy", START - timedelta(hours=9), START - timedelta(hours=9), 1, 0,
                                         project="demo", version="x"))
    answer = {"rows": [LATE]}
    monkeypatch.setattr(alerts, "read_scheduler", lambda cfgs: answer)
    doc, _ = _pass(p)
    mine = {"task:snap:missed", "task:copy:missed", "task:permanent:stopped"}   # the last two: their source is ledger
    assert mine <= _keys(doc)
    answer = {"error": "the scheduler could not be read: TimeoutExpired"}
    doc, lines = _pass(p)
    assert mine | {"scheduler"} == _keys(doc) == _open(p) and "TimeoutExpired" in doc["unread"]["scheduler"]
    assert _resolved(lines) == set()
    answer = {}   # --quick, or another system: as last known, and nothing to say
    doc, lines = _pass(p, quick=True)
    assert mine <= _keys(doc) and "unread" not in doc and _resolved(lines) == set()
    answer = {"rows": [FRESH, {**FRESH, "name": "permanent", "state": "Running"}]}
    _, lines = _pass(p)
    assert {"task:snap:missed", "task:permanent:stopped", "scheduler"} <= _resolved(lines)


def test_a_project_that_declares_no_scheduler_folder_any_more_closes_its_tasks(tmp_path, monkeypatch, phone):
    p = _project(tmp_path, monkeypatch, "scheduler: ['\\demo']")
    monkeypatch.setattr(alerts, "read_scheduler", lambda cfgs: {"rows": [LATE]})
    _pass(p)
    monkeypatch.setattr(alerts, "read_scheduler", lambda cfgs: {})
    _closed(_project(tmp_path, monkeypatch), phone, "task:snap:missed")


def _stack(monkeypatch, state, why=""):
    monkeypatch.setattr(status, "_probes", lambda root, quick: (None, None) if quick else (
        {"web": stacks.Stack("web", "demo", ["run"], watch=True)}, (None, {}, {}, None)))
    monkeypatch.setattr(stacks, "state", lambda s, *a: (state, why))


def test_stacks_that_cannot_be_read_keep_their_alerts_and_are_said(tmp_path, monkeypatch, phone):
    """The JSON of a registry error was the one of a healthy project."""
    p = _project(tmp_path, monkeypatch)
    _stack(monkeypatch, "DOWN", "refused")
    _pass(p)
    monkeypatch.setattr(status, "_probes", lambda root, quick: (
        stacks.StackError("project other: stacks file nope.yaml not found"), (None, {}, {}, None)))
    doc = _kept(p, phone, "stack:web", "stack", "nope.yaml not found")
    assert "not read stack: project other: stacks file nope.yaml" in "\n".join(alerts.render({"projects": [doc]}))
    assert "not read: stack" in alerts.status_line(doc)
    assert any("demo: not read stack: " in ln for ln in cockpit.alert_lines({"projects": [doc]}))
    _stack(monkeypatch, "OK")
    _closed(p, phone, "stack:web")
    monkeypatch.setattr(status, "_probes", lambda root, quick: (stacks.StackError("x"), (None, {}, {}, None)))
    doc, _ = _pass(p)   # nothing open, and still not « all is well »
    assert doc["alerts"] == [] and doc["unread"] == {"stack": "x"}
    assert alerts.status_line(doc).startswith("none open; not read: stack;")


def test_a_stale_stack_whose_compose_file_cannot_be_compared_stays(tmp_path, monkeypatch, phone):
    p = _project(tmp_path, monkeypatch)
    _stack(monkeypatch, "STALE", "web differs from the compose file")
    _pass(p)
    _stack(monkeypatch, "OK", stacks.UNCOMPARED)
    _kept(p, phone, "stack:web", "stack", "web")
    _stack(monkeypatch, "OK")
    _closed(p, phone, "stack:web")
    _stack(monkeypatch, "DOWN", "refused")
    _pass(p)
    _stack(monkeypatch, "OK", stacks.UNCOMPARED)   # it answers: no longer down, whatever Compose says
    _, lines = _pass(p)
    assert "stack:web" in _resolved(lines)


def test_drift_is_told_from_a_compose_that_does_not_answer(monkeypatch, tmp_path):
    s = stacks.Stack("web", "demo", ["docker", "compose", "up", "-d"], cwd=tmp_path)
    monkeypatch.setattr(stacks, "check", lambda s: "")
    monkeypatch.setattr(stacks, "_compose", lambda s: ["docker", "compose"])
    monkeypatch.setattr(stacks, "_resolve", lambda argv: argv)
    monkeypatch.setattr(stacks, "_run", lambda *a: (1, "cannot connect"))
    assert stacks.state(s) == ("OK", stacks.UNCOMPARED) and stacks.drift(s) == ""
    monkeypatch.setattr(stacks, "_run", lambda argv, *a: (0, "web " + "a" * 64))
    assert stacks.state(s) == ("OK", "")
    monkeypatch.setattr(stacks, "_compose", lambda s: None)
    assert stacks.state(s) == ("OK", "")   # not a Compose stack: nothing to compare


def _index(monkeypatch, *rows):
    monkeypatch.setattr(status, "_probes", lambda root, quick: (None, None) if quick else ({}, ("ix", {}, {}, None)))
    monkeypatch.setattr(status, "code_index_of", lambda p, *index: [
        {"repo": r, "state": s, "why": w} for r, s, w in rows])


def test_a_code_index_that_cannot_be_read_keeps_its_alerts(tmp_path, monkeypatch, phone):
    p = _project(tmp_path, monkeypatch)
    _index(monkeypatch, ("lab", "MISSING", "GitNexus no longer lists it (its volume reset?)"))
    _pass(p)
    monkeypatch.setattr(status, "_probes", lambda root, quick: ({}, codeindex.CodeIndexError("bad code_index:")))
    _kept(p, phone, "code-index:lab", "code-index", "bad code_index:")
    _index(monkeypatch, ("lab", "OK", f"main@abc1234; {codeindex.UNLISTED}"))   # GitNexus alone can say it is back
    _kept(p, phone, "code-index:lab", "code-index", "lab")
    _index(monkeypatch, ("lab", "OK", "main@abc1234, indexed"))
    _closed(p, phone, "code-index:lab")
    _index(monkeypatch, ("lab", "STALE", "main is 3 commits past the index (abc1234)"))
    _pass(p)
    _index(monkeypatch, ("lab", "OK", f"main@def5678; {codeindex.UNLISTED}"))   # the record says it: git, not GitNexus
    _, lines = _pass(p)
    assert "code-index:lab" in _resolved(lines)


def test_the_index_s_state_says_when_gitnexus_did_not_answer(monkeypatch, tmp_path):
    monkeypatch.setattr(codeindex, "head", lambda r: ("main", "a" * 40, ""))
    r, rec = codeindex.Repo("lab", tmp_path, "demo"), {"sha": "a" * 40, "indexed_at": "2026-11-02T10:00:00Z"}
    s = codeindex.state(None, r, rec, None)
    assert s.state == "OK" and s.why.endswith(codeindex.UNLISTED)


def _audit(monkeypatch, p, counts=None, **doc):
    (p.root / "notes").mkdir(exist_ok=True)
    (p.root / "notes" / "audit.md").write_text("**demo: P0 0, P1 4, P2 23.**\n", encoding="utf-8")
    got = {"counts": counts, "repos": 1, "unreadable": [], **doc} if counts else doc
    monkeypatch.setattr(status, "audit_of", lambda p, **k: got)


def test_an_audit_that_fails_or_misses_a_repo_keeps_its_alert(tmp_path, monkeypatch, phone):
    p = _project(tmp_path, monkeypatch)
    more, less = {"P0": 0, "P1": 5, "P2": 20}, {"P0": 0, "P1": 3, "P2": 20}
    _audit(monkeypatch, p, more)
    _pass(p)
    _audit(monkeypatch, p, error="bad repos")
    _kept(p, phone, "audit:debt", "audit", "bad repos")
    _audit(monkeypatch, p, less, unreadable=["lab"])   # fewer findings: one repo was not counted
    _kept(p, phone, "audit:debt", "audit", "lab")
    _audit(monkeypatch, p, less)
    _closed(p, phone, "audit:debt")
    _audit(monkeypatch, p, more, unreadable=["lab"])   # a repo that is never on this machine
    _pass(p)
    _audit(monkeypatch, p, less, unreadable=["lab"])
    _, lines = _pass(p)
    assert "audit:debt" in _resolved(lines)


HANG = {"branch": "x", "sha": "0" * 40, "date": "2026-10-01", "days": 33}
DIRTY = {"repo": "demo", "path": "/x", "files": ["?? a.txt"]}


def test_branches_and_checkouts_that_cannot_be_read_keep_their_alerts(tmp_path, monkeypatch, phone):
    p = _project(tmp_path, monkeypatch)
    row = {"project": "demo", "repo": "demo", "path": "/x", "default": "main", "days": 14, "unmerged": 1, "total": 2}

    def rows(branch, checkout):
        monkeypatch.setattr(alerts, "branch_rows", lambda p, scope=None: branch)
        monkeypatch.setattr(alerts, "checkout_rows", lambda p, scope=None: checkout)

    rows([{**row, "hanging": [HANG]}, {**row, "repo": "site", "hanging": [HANG]}], [DIRTY, {**DIRTY, "repo": "site"}])
    _pass(p)
    rows([{**row, "error": "git timed out"}, {**row, "repo": "site", "hanging": [HANG]}],
         [{"repo": "demo", "path": "/x", "error": "git timed out"}, {**DIRTY, "repo": "site"}])
    _kept(p, phone, "branches:demo", "branch", "demo: git timed out")
    _kept(p, phone, "checkout:demo", "checkout", "demo: git timed out")
    gone = {"repo": "demo", "path": "/x", "error": "not on this machine", "absent": True}
    rows([{**row, **gone}, {**row, "repo": "site", "hanging": [HANG]}], [gone, {**DIRTY, "repo": "site"}])
    _kept(p, phone, "branches:demo", "branch", "not on this machine")
    _kept(p, phone, "checkout:demo", "checkout", "not on this machine")
    unlisted = {"repo": "", "path": "", "error": "its repos cannot be listed: bad repos:"}
    rows([unlisted], [unlisted])
    assert {"branches:demo", "branches:site", "checkout:demo", "checkout:site"} <= _keys(
        _kept(p, phone, "branches:site", "branch", "bad repos:"))
    for key in ("branches:demo", "checkout:demo"):
        _kept(p, phone, key, "branch", "", quick=True)
    rows([{**row, "hanging": []}, {**row, **gone, "repo": "site"}],
         [{**DIRTY, "files": []}, {**gone, "repo": "site"}])   # one repo read and clean: its own alerts close, no other
    doc, lines = _pass(p)
    assert {"branches:demo", "checkout:demo"} <= _resolved(lines)
    assert _open(p) == {"branches:site", "checkout:site"} == _keys(doc)


def test_a_repo_that_was_never_here_is_not_said(tmp_path, monkeypatch):
    p = _project(tmp_path, monkeypatch)
    gone = {"repo": "lab", "path": "/x", "error": "not on this machine", "absent": True}
    monkeypatch.setattr(alerts, "branch_rows", lambda p, scope=None: [gone])
    monkeypatch.setattr(alerts, "checkout_rows", lambda p, scope=None: [gone])
    doc, _ = _pass(p)
    assert doc["alerts"] == [] and "unread" not in doc
    monkeypatch.setattr(alerts, "branch_rows", lambda p, scope=None: [
        {"repo": "demo", "path": "/x", "error": branches.NO_DEFAULT}])   # nor a repo without a default branch
    assert "unread" not in _pass(p)[0]


def test_a_premise_store_or_an_item_store_that_cannot_be_read_keeps_what_it_said(tmp_path, monkeypatch, phone):
    p = _project(tmp_path, monkeypatch)
    premise = {"key": "premise:a-1", "subject": "a-1", "message": "a-1: holds -> broken"}
    ready = {"key": "ready:wi-1", "subject": "wi-1", "message": "free to start"}

    def rows(premises, free, why=""):
        monkeypatch.setattr(alerts, "premise_rows", lambda p: premises)
        monkeypatch.setattr(alerts, "ready_read", lambda root, now: ({"demo": free}, why))

    rows([premise], [ready])
    _pass(p)
    rows([{"key": "premise:unreadable", "subject": "s", "message": "not evaluated: bad yaml"}], [], "lab: bad yaml")
    doc, lines = _pass(p)
    assert {"premise:a-1", "ready:wi-1"} <= _open(p) and _resolved(lines) == set()
    assert "bad yaml" in doc["unread"]["premise"] and doc["unread"]["ready"] == "lab: bad yaml"
    doc, _ = _pass(p, quick=True)
    assert {"premise:a-1", "ready:wi-1"} <= _open(p) & _keys(doc) and "unread" not in doc
    rows([], [])
    _, lines = _pass(p)
    assert {"premise:a-1", "ready:wi-1"} <= _resolved(lines)


# --- the files read on every run ---

def test_a_declared_event_path_that_is_not_there_keeps_what_it_opened(tmp_path, monkeypatch, phone):
    own = tmp_path / "own"
    _write(own / "watch.jsonl", _event("2026-11-03T07:00:00Z"),
           {"v": 1, "kind": "error", "at": "2026-11-03T07:00:00Z", "host": "pc", "project": "demo", "task": "copy",
            "code": 7, "severity": "error"},
           timing.make_event("cycle", START - timedelta(hours=1), START, 1, 3, project="demo", version="x"))
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']\ntasks:\n  cycle: {{ledger: cycle}}")
    alerts.emit("demo", "ledger:one", "warn", "x", at=START)
    doc, _ = _pass(p)
    mine = {"freshness:prices", "error:copy:7", "task:cycle:result"}
    assert mine | {"ledger:one"} <= _keys(doc)
    own.rename(tmp_path / "unplugged")
    alerts.emit("demo", "ledger:one", "info", state="resolved", at=START + timedelta(minutes=1))
    doc, lines = _pass(p)
    assert mine <= _open(p) & _keys(doc) and "own" in doc["unread"]["events"]
    assert _resolved(lines) == {"ledger:one"}   # it was read
    alerts.emit("demo", "freshness:prices", "info", state="resolved", at=START + timedelta(minutes=2))
    timing.write_event(timing.make_event("cycle", START + timedelta(minutes=3), START + timedelta(minutes=4), 60, 0,
                                         project="demo", version="x"))
    _, lines = _pass(p)   # what was read closes them, the path still missing
    assert {"freshness:prices", "task:cycle:result"} <= _resolved(lines)
    assert "error:copy:7" in _open(p)


def test_a_missing_event_path_does_not_let_an_older_resolved_line_close_a_newer_alert(tmp_path, monkeypatch, phone):
    own = tmp_path / "own"
    alerts.emit("demo", "freshness:prices", "info", state="resolved", at=START - timedelta(days=2))
    _write(own / "watch.jsonl", _event("2026-11-03T07:00:00Z"))
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']")
    _pass(p)
    own.rename(tmp_path / "unplugged")
    _kept(p, phone, "freshness:prices", "events", "own")


def test_an_event_file_that_cannot_be_opened_is_not_read_either(tmp_path, monkeypatch, phone):
    p = _project(tmp_path, monkeypatch)
    alerts.emit("demo", "freshness:prices", "error", "x", at=START)
    _pass(p)
    real = alerts.Path.read_text

    def locked(self, *a, **k):
        if self.name.startswith("alert-") and self.parent.name == "ledger":
            raise PermissionError("in use")
        return real(self, *a, **k)
    with monkeypatch.context() as m:
        m.setattr(alerts.Path, "read_text", locked)
        _kept(p, phone, "freshness:prices", "events", "alert-2026-11.jsonl")
    _kept(p, phone, "freshness:prices", "events", "")


def test_a_markdown_file_that_is_not_there_keeps_its_own_alerts_only(tmp_path, monkeypatch, phone):
    p = _project(tmp_path, monkeypatch, "files: [a.md, b.md]")
    for name in ("a", "b"):
        (p.root / f"{name}.md").write_text(f"## 2026-11-03 — m\nWARN  {name}:x  bad\n", encoding="utf-8")
    _pass(p)
    (p.root / "a.md").unlink()
    (p.root / "b.md").write_text("## 2026-11-03 — m\n", encoding="utf-8")
    doc, lines = _pass(p)
    assert "b:x" in _resolved(lines) and _open(p) == {"a:x"} == _keys(doc)
    assert "a.md" in doc["unread"]["file"]
    (p.root / "a.md").write_text("## 2026-11-03 — m\n", encoding="utf-8")
    _closed(p, phone, "a:x")


GOOD_LOOPS = "v: 1\nloops:\n  - {id: weekly, scale: macro, period: 1w, last_run: 2026-10-01}\n"


def test_a_loops_file_that_does_not_load_keeps_its_loops_alerts(tmp_path, monkeypatch, phone):
    p = _project(tmp_path, monkeypatch)
    f = p.root / "loops.yaml"
    f.write_text(GOOD_LOOPS, encoding="utf-8")
    _pass(p)
    f.write_text("loops: [\n", encoding="utf-8")
    _kept(p, phone, "loop:weekly", "loop", "unreadable YAML")
    f.write_text(GOOD_LOOPS.replace("2026-10-01", "2026-11-02"), encoding="utf-8")
    _closed(p, phone, "loop:weekly")


def test_the_brain_s_own_sources_keep_their_alerts_too(tmp_path, monkeypatch, phone):
    """Probes that a bad declaration hides, a session's budget state held by its writer, no reading of the green PRs."""
    p = _project(tmp_path, monkeypatch, name="brain")
    probe = {"name": "backup", "state": "FAIL", "why": "x", "level": "warn", "kind": "file-age"}
    last = {"host": "pc", "at": "", "probes": [probe], "errors": []}
    monkeypatch.setattr(depprobes, "run", lambda *a, **k: last)
    monkeypatch.setattr(depprobes, "last", lambda: last)
    lab = {"at": alerts._iso(START), "prs": [], "error": "gh failed"}
    green = {"at": alerts._iso(START), "repos": {"acme/lab": lab}}
    monkeypatch.setattr(greenprs, "last", lambda: green)
    state = budget.state_dir() / "s-1.json"
    state.parent.mkdir(parents=True)
    state.write_text(json.dumps({"master": {"pct": 92, "live": 2, "host_id": "local_1"}}), encoding="utf-8")
    monkeypatch.setattr(alerts, "_live_now", lambda *a: 2)
    mine = {"probe:backup": "probe", "green-prs": "green-pr", "session:master:local_1": "session"}
    doc, _ = _pass(p)
    assert set(mine) <= _keys(doc)
    last, green = {**last, "probes": [], "errors": ["probe backup: unknown key"]}, {}
    state.write_text("{ half a line", encoding="utf-8")
    doc, lines = _pass(p)
    assert set(mine) <= _open(p) & _keys(doc) and _resolved(lines) == set()
    assert "unknown key" in doc["unread"]["probe"] and "s-1" in doc["unread"]["session"]
    assert "green-pr" not in doc["unread"]   # never read here, or its cache gone: no error to say
    last, green = {**last, "errors": []}, {"at": alerts._iso(START), "repos": {}}
    state.write_text("{}", encoding="utf-8")
    _, lines = _pass(p)
    assert set(mine) <= _resolved(lines)


def test_a_probe_that_ran_closes_its_alert_beside_a_bad_declaration(tmp_path, monkeypatch, phone):
    p = _project(tmp_path, monkeypatch, name="brain")
    rows = [{"name": n, "state": "FAIL", "why": "x", "level": "warn", "kind": "file-age"} for n in ("one", "two")]
    last = {"probes": rows, "errors": []}
    monkeypatch.setattr(depprobes, "run", lambda *a, **k: last)
    monkeypatch.setattr(depprobes, "last", lambda: last)
    _pass(p)
    last = {"probes": [{**rows[0], "state": "OK"}], "errors": ["probe two: unknown key"]}
    _, lines = _pass(p)
    assert _resolved(lines) == {"probe:one"} and _open(p) == {"probe:two"}
    last = {"probes": [], "errors": [f"{depprobes.NOT_RECORDED}disk full"]}   # each probe ran: its state was not saved
    doc, lines = _pass(p)
    assert _resolved(lines) == {"probe:two"} and "unread" not in doc


def test_the_probes_last_run_that_cannot_be_read_is_an_error_not_an_empty_run(tmp_path, monkeypatch):
    f = depprobes.state_file()
    f.parent.mkdir(parents=True)
    f.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(depprobes, "_LATEST", {})
    assert depprobes.last()["errors"] == []
    f.write_text("{ half", encoding="utf-8")
    (why,) = depprobes.last()["errors"]
    assert "cannot be read" in why


def test_the_engine_s_errors_and_the_sampler_s_schedule_unread(tmp_path, monkeypatch, phone):
    from brain import paths, schedule
    p = _project(tmp_path, monkeypatch, name="brain")
    f = paths.ledger_dir() / "engine" / "error-2026-11.jsonl"
    _write(f, *[{"v": 1, "kind": "error", "at": f"2026-11-03T07:0{i}:00Z", "host": "pc", "project": "brain",
                 "task": "hook guard", "code": "TypeError", "severity": "error"} for i in range(3)])
    silent = {"silent": True, "schedule": "machine-sampler", "line": "SILENT", "last": ""}
    monkeypatch.setattr(schedule, "watch_sampler", lambda *a, **k: silent)
    _pass(p)
    assert {"engine:hook-guard:TypeError", "sampler:silent"} <= _open(p)
    real = alerts.Path.read_text

    def locked(self, *a, **k):
        if self.parent.name == "engine":
            raise PermissionError("in use")
        return real(self, *a, **k)

    def bad(*a, **k):
        raise schedule.ScheduleError("brain: schedules: unknown key")
    with monkeypatch.context() as m:
        m.setattr(alerts.Path, "read_text", locked)
        m.setattr(schedule, "watch_sampler", bad)
        doc, lines = _pass(p)
    assert {"engine:hook-guard:TypeError", "sampler:silent"} <= _open(p) and _resolved(lines) == set()
    assert "error-2026-11.jsonl" in doc["unread"]["engine"] and "unknown key" in doc["unread"]["sampler"]


# --- what a kept alert is ---

def test_a_kept_alert_that_had_not_left_is_still_sent_and_one_of_another_tool_closes_as_before(tmp_path, monkeypatch,
                                                                                              phone):
    p = _project(tmp_path, monkeypatch)
    _stack(monkeypatch, "DOWN", "refused")
    phone.fail = {"ntfy"}
    _, lines = _pass(p)
    assert "demo: error stack:web: failed" in lines
    phone.fail = set()
    _, lines = _pass(p, quick=True)
    assert "demo: error stack:web: delivered" in lines
    st = alerts.state_load()
    st["demo"]["open"]["x:y"] = {"level": "warn", "message": "no source named", "sent": "delivered"}
    alerts._state_save(st)
    _, lines = _pass(p, quick=True)
    assert "x:y" in _resolved(lines) and "stack:web" in _open(p)


def test_one_unread_pass_does_not_silence_the_alert(tmp_path, monkeypatch, clock, phone):
    """A pass every 15 minutes, a throttle of 60: the last message said resolved while the alert was open."""
    p = _project(tmp_path, monkeypatch, "scheduler: ['\\demo']")
    for minutes, answer in ((0, {"rows": [LATE]}), (15, {"error": "TimeoutExpired"}), (30, {"rows": [LATE]}),
                            (180, {"rows": [LATE]})):
        clock.now = START + timedelta(minutes=minutes)
        monkeypatch.setattr(alerts, "read_scheduler", lambda cfgs, a=answer: a)
        _pass(p)
    titles = [x[1]["title"] for x in phone.posts if "snap" in x[1]["title"]]
    assert len(titles) == 1 and titles[0].startswith("[demo error] snap: ")


def test_the_repos_a_probe_leaves_out_are_rows(tmp_path, monkeypatch):
    """A repo whose folder is not there, or whose git does not answer, was left out as if it held nothing."""
    monkeypatch.undo()   # the real rows
    root, here = tmp_path / "demo", tmp_path / "site"
    for d in (root, here):
        git_init(d)
    (tmp_path / "projects.yaml").write_text(
        f"demo:\n  root: {root.as_posix()}\n  repos: ['{here.as_posix()}', '{(tmp_path / 'gone').as_posix()}']\n",
        encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    monkeypatch.setattr(branches, "project_rows", lambda *a, **k: [])   # git answered for none
    monkeypatch.setattr(alerts, "_porcelain", lambda path: ([], ""))
    p = projects.load()["demo"]
    rows = {r["repo"]: r for r in alerts.branch_rows(p)}
    assert rows["site"]["error"] == "git did not answer" and rows["gone"] == {
        "repo": "gone", "path": (tmp_path / "gone").as_posix(), "error": "not on this machine", "absent": True}
    assert [r["repo"] for r in alerts.checkout_rows(p) if r.get("absent")] == ["gone"]
    lab = projects.Project(name="lab", root=root, repos="bad")
    assert "cannot be listed" in alerts.checkout_rows(lab)[0]["error"] and not alerts.checkout_rows(lab)[0]["repo"]
    assert alerts.checkout_alerts(alerts.Config("lab"), alerts.checkout_rows(lab)) == []


def test_a_git_that_fails_midway_is_an_error_not_a_repo_without_branches(monkeypatch):
    r = branches.RepoRef("demo", "demo", "/x", default="main", refs=["refs/heads/main"])
    failed = branches.subprocess.CompletedProcess([], 128, "", "fatal: bad\n")
    monkeypatch.setattr(branches, "_git", lambda *a, **k: failed)
    assert "git for-each-ref: fatal: bad" in branches.row(r, 14)["error"]

    def slow(*a, **k):
        raise branches.subprocess.TimeoutExpired("git", 60)
    monkeypatch.setattr(branches, "_git", slow)
    assert "TimeoutExpired" in branches.row(r, 14)["error"]


# --- an alert that aged out (wi-brain-alerts-ledger-ages-out) ---

def test_an_alert_no_file_holds_any_more_expires_it_is_not_said_resolved(tmp_path, monkeypatch, clock, phone):
    p = _project(tmp_path, monkeypatch)
    alerts.emit("demo", "freshness:prices", "error", "the last copy is 26 h old", at=START)
    _pass(p)
    clock.set(2026, 12, 31, 23, 59)
    assert _pass(p)[1] == ["demo: 1 open, 0 new, risen or retried, 0 resolved"]
    clock.set(2027, 1, 1)
    doc, lines = _pass(p)
    assert lines == ["demo: expired freshness:prices: delivered",
                     "demo: 0 open, 0 new, risen or retried, 0 resolved, 1 expired"] and doc["alerts"] == []
    assert phone.posts[-1][1]["title"] == "[demo info] expired, never resolved: the last copy is 26 h old"
    last = _history(tmp_path)[-1]
    assert last["state"] == "resolved" and last["message"].startswith("expired, never resolved: ")   # the schema's word
    assert _pass(p)[1] == ["demo: 0 open, 0 new, risen or retried, 0 resolved"]


def test_an_alert_resolved_then_raised_again_expires_whatever_the_older_line_says(tmp_path, monkeypatch, clock, phone):
    own = _write(tmp_path / "own" / "watch.jsonl")
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']")
    alerts.emit("demo", "k:x", "info", state="resolved", at=START)
    alerts.emit("demo", "k:x", "warn", "again", at=clock.set(2026, 11, 20))
    _pass(p)
    clock.set(2027, 1, 1)
    assert _pass(p)[1][0] == "demo: expired k:x: delivered"


def test_an_error_event_closes_by_its_day_as_before(tmp_path, monkeypatch, clock, phone):
    p = _project(tmp_path, monkeypatch)
    timing.write_event({"v": 1, "kind": "error", "at": "2026-11-03T07:00:00Z", "host": "pc", "project": "demo",
                        "task": "copy", "code": 7, "severity": "error"})
    _pass(p)
    clock.set(2026, 11, 5)
    _closed(p, phone, "error:copy:7")


def test_an_own_file_s_alert_resolved_in_the_ledger_stays_closed_when_that_line_ages_out(tmp_path, monkeypatch, clock,
                                                                                        phone):
    own = _write(tmp_path / "own" / "watch.jsonl", _event("2026-11-03T07:00:00Z"))
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']")
    _pass(p)
    alerts.emit("demo", "freshness:prices", "info", state="resolved", at=clock.set(2026, 11, 30, 12))
    alerts.emit("demo", "ledger:only", "warn", "x", at=clock.now)
    _pass(p)
    n = len(phone.posts)
    for at in ((2027, 1, 1), (2027, 6, 1)):
        clock.set(*at)
        assert alerts.of_project(p) == []   # nor does an older open line of the ledger come back
        _pass(p)
    assert [x[1]["title"] for x in phone.posts[n:]] == ["[demo info] expired, never resolved: x"]
    _write(own, _event("2026-11-03T07:00:00Z"), _event("2027-06-02T07:00:00Z"))   # raised again: open again
    clock.set(2027, 6, 2, 8)
    assert [a.key for a in alerts.of_project(p)] == ["freshness:prices"]


# --- a line the history cannot keep (wi-brain-alerts-pass-bad-line) ---

@pytest.mark.parametrize("bad", [{"task": "   "}, {"task": "caf\ud800"}, {"key": "k:\ud800"}, {"message": "x \udfff y"},
                                 {"task": "\ud800", "code": "\ud800"}])
def test_one_bad_line_of_an_own_file_never_stops_the_pass(tmp_path, monkeypatch, phone, capsys, bad):
    own = _write(tmp_path / "own" / "watch.jsonl", _event("2026-11-03T07:00:00Z", **bad),
                 _event("2026-11-03T07:00:00Z", key="good:one"))
    p = _project(tmp_path, monkeypatch, f"events: ['{own.as_posix()}']")
    doc, lines = _pass(p)
    assert len(phone.posts) == 2 and len(_open(p)) == 2 and len(_history(tmp_path)) == 2
    assert _pass(p)[1] == ["demo: 2 open, 0 new, risen or retried, 0 resolved"] and len(phone.posts) == 2
    json.dumps(doc, ensure_ascii=False).encode("utf-8")   # what `brain alerts --json` prints


@pytest.mark.parametrize("exc", [ValueError("invalid event"), OSError("disk full")])
def test_a_history_that_refuses_an_alert_says_it_and_the_pass_is_recorded(tmp_path, monkeypatch, phone, exc):
    p = _project(tmp_path, monkeypatch)
    alerts.emit("demo", "a:x", "warn", "x", at=START)
    alerts.emit("demo", "b:x", "warn", "x", at=START)
    real = timing.write_event

    def write(ev, ledger=None):
        if ev["key"] == "a:x":
            raise exc
        return real(ev, ledger)
    monkeypatch.setattr(timing, "write_event", write)
    _, lines = _pass(p)
    assert f"demo: a:x: not in the history: {exc}" in lines
    assert [e["key"] for e in _history(tmp_path)] == ["b:x"] and _open(p) == {"a:x", "b:x"}
    assert _pass(p)[1] == ["demo: 2 open, 0 new, risen or retried, 0 resolved"] and len(phone.posts) == 2


