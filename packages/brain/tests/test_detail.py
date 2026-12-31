"""wi-brain-tui-detail and wi-brain-tui-actions: a row's detail (brain.detail), its links and its actions, run as
the owner's (Ada's, the tests' owner) and logged; brain tui --detail."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import git_init, run_git

from brain import cli, decisions, detail, paths, projects, queue, sessions, status

AT = "2026-11-02T10:00:00Z"


@pytest.fixture
def demo(store):
    """The store's project, with a spec section, an ADR, a code file and a DDR asked of Ada."""
    root = store.parents[1]
    (root / "docs").mkdir()
    (root / "docs" / "x.md").write_text("# Spec X\n\n## 2.1 The section\n\ntext\n\n## 3 Ce qui reste à décider\n",
                                        encoding="utf-8")
    (root / "notes" / "decisions.md").write_text("# Decisions\n\n## 2026-10-30 — X\n\nbody\n", encoding="utf-8")
    (root / "src").mkdir()
    (root / "src" / "x.py").write_text("x = 1\n", encoding="utf-8")
    with open(store / "edges" / "work.yaml", "a", encoding="utf-8") as fh:
        fh.write("- {from: wi-one, to: adr-2026-10-30-x, type: decided_by}\n"
                 "- {from: wi-one, to: ms-x, type: part_of}\n- {from: wi-two, to: ms-x, type: part_of}\n"
                 "- {from: wi-two, to: wi-one, type: depends_on}\n"
                 "- {from: wi-one, to: \"code:demo:src/x.py\", type: implemented_by}\n")
    p = projects.Project("demo", root, stores=[store])
    ddr, _ = decisions.ask(root, title="Pick a layout", question="Grid or tabs?", at=AT, why="both views",
                           options=["Grid and tabs: an overview and a tab per panel", "Tabs only", "-x odd"],
                           items=["wi-one"], specs=["spec-x 2.1"], project="demo")
    return p, ddr["id"]


def _entry(p, ref):
    data = queue.build(p, transcripts=False, with_graph=False)
    return next(e for e in data["entries"] if e["id"] == ref)


def test_a_decision_shows_its_options_links_and_answer(demo):
    p, ref = demo
    st = status._store(p)
    d = detail.of("queue", {**_entry(p, ref), "project": "demo"}, project=p, store=st)
    heads = [h for h, _ in d["sections"]]
    assert d["title"] == "Pick a layout" and heads[:2] == [ref, "Question"]
    assert {"Options", "Why the recommendation", "Linked", "Unblocks (3)", "How"} <= set(heads)
    opts = dict(d["sections"])["Options"]
    assert opts[0] == "1. Grid and tabs (recommended): an overview and a tab per panel" and opts[-1].startswith("Other")
    assert dict(d["sections"])["Unblocks (3)"] == ["ms-x [pending]: Milestone X", "wi-one [todo]: First: with a colon, "
                                                   "and a comma", "wi-two [doing]: Second"]
    files = {x["label"]: x for x in d["links"] if x["kind"] == "file"}
    assert files[f"the DDR {ref}.yaml"]["path"].endswith(f"{ref}.yaml")
    assert files["spec spec-x §2.1"]["line"] == 3  # the spec at its section
    assert {x["id"] for x in d["links"] if x["kind"] == "item"} == {"ms-x", "wi-one", "wi-two"}
    (a,) = d["actions"]
    assert (a.kind, a.multi, a.cwd) == ("answer", False, p.root)
    root = str(p.root)
    assert detail.answer_steps(a, ["Grid and tabs"]) == [
        ["brain", "--root", root, "decision", "answer", ref, "Grid and tabs", "--via", "tui", "--by", "Ada"]]
    assert detail.answer_steps(a, ["-x odd"], notes="  my\nnote ")[0][6:] == ["3", "--notes", "my note", "--via", "tui",
                                                                            "--by", "Ada"]  # by number
    assert detail.answer_steps(a, [], other="neither")[0][6:8] == ["--other", "neither"]
    with pytest.raises(ValueError):
        detail.answer_steps(a, [])
    with pytest.raises(ValueError):
        detail.answer_steps(a, ["Grid and tabs", "Tabs only"])  # one choice only
    text = "\n".join(detail.lines(d))
    assert "Actions (in the TUI, after a confirmation)" in text and "decision answer" in text


def test_an_action_offers_done_and_apply_with_its_exact_command(demo):
    p, _ = demo
    ddr, _, _ = queue.add(p.root, kind="action", title="Install the TUI extra",
                          what=r"Run `.\install.ps1 -Apply -Extras tui` on box1, then `git push` nothing", at=AT,
                          project="demo")
    d = detail.of("queue", {**_entry(p, ddr["id"]), "project": "demo"}, project=p, store=status._store(p))
    assert [a.kind for a in d["actions"]] == ["done", "apply"]
    done, apply = d["actions"]
    root = str(p.root)
    assert done.steps == [["brain", "--root", root, "queue", "done", ddr["id"]]] and done.note
    assert detail.done_steps(done, "did it once") == [done.steps[0] + ["--note", "did it once"]]
    assert apply.steps == [[r".\install.ps1", "-Apply", "-Extras", "tui"],
                           ["brain", "--root", root, "queue", "done", ddr["id"], "--note",
                            r"applied in brain tui: .\install.ps1 -Apply -Extras tui"]]
    assert apply.handover and not done.handover  # an install: run by a window once the cockpit closes (INST-2)
    assert "What" in dict(d["sections"])
    answered = detail.ddr(ddr["id"], p)  # once answered, no action is offered
    decisions.answer(p.root, ddr["id"], [], other="done", at=AT)
    assert answered["actions"] and not detail.ddr(ddr["id"], p)["actions"]
    assert "Answer (answered)" in dict(detail.ddr(ddr["id"], p)["sections"])


def test_a_denied_call_is_marked_done_and_its_grant_named():
    e = {"id": "perm-abc1234567", "kind": "permission", "source": "denial", "project": queue.OUTSIDE,
         "title": "Bash: git push", "detail": "permission rule", "count": 2, "last": "2026-11-02",
         "how": "grant a narrow allow rule", "unblocks": 0, "unblocked": []}
    d = detail.of("queue", e)
    (a,) = d["actions"]
    assert a.kind == "done" and a.steps == [["brain", "--root", str(detail.HERE), "queue", "done", e["id"]]]
    assert any("brain permissions grant perm-abc1234567" in x for x in dict(d["sections"])["How"])
    assert "2 time(s), last 2026-11-02" in dict(d["sections"])["The call"]
    prop = {"id": "wi-x:needs", "kind": "action", "source": "prop:needs", "project": "demo", "item": "wi-x",
            "title": "Ada runs `brain permissions render --level user`", "unblocks": 0}
    p = projects.Project("demo", detail.HERE)
    (apply,) = detail.of("queue", prop, project=p)["actions"]  # an item prop: the model clears it, no done
    assert apply.kind == "apply" and apply.steps == [["brain", "permissions", "render", "--level", "user"]]


def test_install_named_without_backquotes_is_an_apply_with_its_plan():
    seed = (r"Once merged and pulled: 1. cd D:\work\brain; git pull --ff-only. 2. .\install.ps1 (the plan: "
            r"allow ...). 3. .\install.ps1 -Apply. 4. brain permissions: the user file. 5. brain queue done <this id>.")
    assert detail.commands(seed) == [[r".\install.ps1", "-Apply"], [r".\install.ps1"]]  # the apply first
    assert detail.commands("needs install.ps1 -Apply -Extras tui, Ada's to run") == [
        ["install.ps1", "-Apply", "-Extras", "tui"]]
    assert detail.commands("reinstall.ps1 -Apply") == []
    assert detail.preview([r".\install.ps1", "-Apply", "-Extras", "tui"]) == [r".\install.ps1", "-Extras", "tui"]
    assert detail.preview(["brain", "permissions", "render", "--write"]) is None


def test_commands_split_and_shown():
    assert detail.commands("Run `brain permissions render --write` then `git push` and `brain x`") == [
        ["brain", "permissions", "render", "--write"], ["brain", "x"]]
    assert detail.commands(r".\install.ps1 -Apply -Extras tui; then check") == [
        [r".\install.ps1", "-Apply", "-Extras", "tui"]]
    assert detail.commands("Rotate the key", "", None) == []
    assert detail.split('brain decision answer x "Grid and tabs" \'a b\'') == [
        "brain", "decision", "answer", "x", "Grid and tabs", "a b"]
    assert detail.shown(["brain", "decision", "answer", "Grid and tabs", "--other", "it's", ""]) == (
        'brain decision answer "Grid and tabs" --other "it\'s" ""')


def test_an_item_shows_its_spec_adrs_pr_code_and_neighbours(demo, monkeypatch):
    p, _ = demo
    st = status._store(p)
    st.nodes["wi-one"]["props"]["pr"] = "demo #7"
    monkeypatch.setitem(detail._OWNERS, str(p.root), detail._REPO_RE.search("git@github.com:RoJLD/demo.git"))
    d = detail.item("wi-one", p, st, row={"unblocks": 2, "since": "2026-10-30"})
    s = dict(d["sections"])
    assert d["sections"][0] == ("wi-one", ["WorkItem todo, priority P0, milestone ms-x", "unblocks 2, idea 2026-10-30"])
    assert s["Spec"] == ["spec-x [active]: Spec X"] and s["ADRs (decided_by)"] == ["adr-2026-10-30-x [active]: X"]
    assert s["PR"] == ["demo #7"] and s["Code and tests"] == ["code:demo:src/x.py"]
    assert s["Waiting on it"] == ["wi-two [doing]: Second"] and "theme: 3.1" in s["Props"]
    links = {x["label"]: x for x in d["links"]}
    assert links["ADR adr-2026-10-30-x"]["line"] == 3 and links["spec spec-x"]["line"] == 1
    assert links["PR demo #7"]["url"] == "https://github.com/RoJLD/demo/pull/7"
    assert links["code src/x.py"]["path"].endswith("x.py")
    assert detail.pr_url("https://github.com/o/r/pull/3 merged", p) == "https://github.com/o/r/pull/3"
    assert detail.pr_url("not a pr", p) == ""


def test_milestone_session_and_alert(demo, brain_home):
    p, _ = demo
    st = status._store(p)
    d = detail.milestone("ms-x", p, st, row={"done": 0, "items": 2, "project": "demo"})
    assert dict(d["sections"])["Trigger"] == ["x: y, z"]
    assert dict(d["sections"])["todo (1)"] == ["wi-one [todo]: First: with a colon, and a comma"]
    assert dict(d["sections"])["doing (1)"] == ["wi-two [doing]: Second"] and len(d["links"]) == 2
    (paths.sessions_dir()).mkdir(parents=True)
    (paths.sessions_dir() / "s1.plan.json").write_text(json.dumps({"session_id": "s1", "steps": [
        {"content": "Read", "status": "completed"}, {"content": "Write", "status": "in_progress"}]}), encoding="utf-8")
    row = {"session_id": "s1", "state": "running", "project": "demo", "age_s": 30, "folder": str(p.root),
           "branch": "b", "model": "claude-opus-5-5", "effort": "high", "context": 1000, "budget": 4000,
           "output_tokens": 10, "cost_usd": 1.5, "title": "T", "last_write": AT}
    s = dict(detail.session(row)["sections"])
    assert s["Plan (2/2 Write; from the hook)"] == ["[x] 1. Read", "[>] 2. Write"]
    assert s["Where"] == [f"folder: {p.root}", "branch: b"] and "$1.50 at API prices" in s["Model"][0]
    a = detail.alert({"level": "warn", "project": "demo", "key": "stack:x", "message": "x is down " * 30,
                      "source": "stacks", "since": AT})
    assert dict(a["sections"])["Message"][0].startswith("x is down x is down") and a["actions"] == []
    assert detail.find({"alerts": {"projects": [{"project": "demo", "alerts": [{"key": "stack:x"}]}]}},
                       "stack:x")[0] == "alerts"


KID, KID_CLI = "local_22222222-2222-4222-8222-222222222222", "bbbbbbbb-0000-4000-8000-000000000002"
LEAD, LEAD_CLI = "local_11111111-1111-4111-8111-111111111111", "aaaaaaaa-0000-4000-8000-000000000001"


@pytest.fixture
def family(demo, tmp_path, brain_home):
    """Ada's coordinator and the archived session it started, in the desktop app's files, each with its report; wi-one
    is in the wave wave-s1, planned as 0.4.0, and closed by a pull request."""
    p, _ = demo
    store = p.stores[0]
    with open(store / "nodes" / "work.yaml", "a", encoding="utf-8") as fh:
        fh.write("- {id: wave-s1, type: Milestone, status: pending, title: \"Wave 1\",\n"
                 "   props: {kind: wave, seq: 1, release: 0.4.0}}\n"
                 "- {id: wi-three, type: WorkItem, status: done, title: \"Third\", props: {pr: \"demo #7\"}}\n")
    with open(store / "edges" / "work.yaml", "a", encoding="utf-8") as fh:
        fh.write("- {from: wi-three, to: wave-s1, type: part_of}\n")
    d = tmp_path / "appdata" / "Claude-Data" / "c" / "claude-code-sessions" / "a" / "o"
    d.mkdir(parents=True)
    for host, sid, extra in ((LEAD, LEAD_CLI, {}), (KID, KID_CLI, {"isArchived": True, "spawnedFrom": {
            "sessionId": LEAD, "name": "l1-three"}})):
        (d / f"{host}.json").write_text(json.dumps({"sessionId": host, "cliSessionId": sid, "title": f"T {host[6]}",
                                                    "lastActivityAt": 1_762_164_000_000, **extra}), encoding="utf-8")
    sessions.write_report(KID_CLI, {
        "v": 1, "session": KID_CLI, "host_id": KID, "name": "l1-three", "at": AT, "ddrs": ["ddr-2026-11-02-x"],
        "items": ["wi-three", "wi-two", "wi-gone", "wi-one"], "prs": [{"repo": "ada/demo", "number": 7,
                                                                       "items": ["wi-three"]}],
        "roles": {"wi-three": "delivered", "wi-two": "acted", "wi-gone": "assigned", "wi-one": "mentioned"}})
    sessions.write_report(LEAD_CLI, {"v": 1, "session": LEAD_CLI, "host_id": LEAD, "at": AT, "items": ["wi-one"],
                                     "roles": {"wi-one": "acted"}})
    return p


def _row(host, sid, **kw):
    return {"session_id": sid, "host_id": host, "state": "idle", "project": "demo", "age_s": 30, "title": "T", **kw}


def test_a_session_shows_the_items_it_worked_on_with_their_state_and_pr(family):
    p, st = family, status._store(family)
    d = detail.of("sessions", _row(KID, KID_CLI), project=p, store=st)
    s = dict(d["sections"])
    assert s["Items worked on (3)"] == ["delivered: wi-three [done]: Third; demo #7", "acted: wi-two [doing]: Second",
                                        "assigned: wi-gone (not in a graph read here)"]
    assert s["Items only mentioned"] == [f"1, named by brain sessions show {KID_CLI} --json"]
    assert s["DDRs"] == ["ddr-2026-11-02-x"]
    assert [(x["id"], x["project"]) for x in d["links"] if x["kind"] == "item"] == [("wi-three", "demo"),
                                                                                    ("wi-two", "demo")]
    # a session of a project without these items: read in the graphs the cockpit has read
    far = detail.session(_row(KID, KID_CLI), cp=SimpleNamespace(stores={"demo": st}))
    assert dict(far["sections"])["Items worked on (3)"] == s["Items worked on (3)"]


def test_a_master_shows_its_childrens_items_by_wave(family):
    st = status._store(family)
    s = dict(detail.of("sessions", _row(LEAD, LEAD_CLI, kids=1, role="master"), project=family, store=st)["sections"])
    assert s["Items worked on (1)"] == ["acted: wi-one [todo]: First: with a colon, and a comma"]
    assert s["Its sessions' items, wave-s1 (0.4.0)"] == ["l1-three, delivered: wi-three [done]: Third; demo #7"]
    assert s["Its sessions' items, no wave"] == ["l1-three, acted: wi-two [doing]: Second",
                                                 "l1-three, assigned: wi-gone (not in a graph read here)"]


def test_an_item_lists_the_sessions_that_worked_on_it(family):
    st = status._store(family)

    def sessions_of(nid):
        return dict(detail.item(nid, family, st)["sections"]).get("Sessions")
    assert sessions_of("wi-three") == ["delivered: l1-three, 2026-11-02, archived; PR demo#7 "
                                       "(brain sessions show local_22222222)"]
    assert sessions_of("wi-one") == ["acted: local_11111111, 2026-11-02 (brain sessions show local_11111111)",
                                     "1 more only mention it"]
    assert sessions_of("ms-x") is None


def test_the_detail_of_a_session_off_the_panel(family):
    """An archived session keeps its items: its id or its name opens its detail, though no panel lists it."""
    st = status._store(family)
    cp = SimpleNamespace(snapshot=lambda: {"panels": {}}, found=[family], stores={"demo": st}, choices={"demo": family})
    d = detail.lookup(cp, "l1-three")
    assert d["id"] == KID_CLI and "archived, off the panel" in d["sections"][0][1][0]
    assert dict(d["sections"])["Items worked on (3)"][0].startswith("delivered: wi-three")
    assert detail.lookup(cp, "wi-nowhere") is None
    # one the panel lists is its row there, whichever id or name asks for it
    cp.snapshot = lambda: {"panels": {"sessions": {"rows": [_row(KID, KID_CLI, title="On the panel")]}}}
    assert {detail.lookup(cp, ref)["title"] for ref in ("l1-three", KID, KID_CLI)} == {"On the panel"}


def test_anchor_line(tmp_path):
    f = tmp_path / "s.md"
    f.write_text("# Title\n\n### 4.6 Le détail (drill-down) — P1\n\n## 10. Les réponses d'Ada\n\n"
                 "## 2026-11-02 — Le tableau : un sélecteur de dossier, des vues\n", encoding="utf-8")
    assert detail.anchor_line(f, "4.6") == 3 and detail.anchor_line(f, "10") == 5
    assert detail.anchor_line(f, "46-le-détail-drill-down--p1") == 3  # GitHub's anchor
    assert detail.anchor_line(f, "2026-11-02-le-tableau-un-s-lecteur-de") == 7  # the engine's, cut
    assert detail.anchor_line(f, "top") == 1 and detail.anchor_line(f, "nowhere") is None
    assert detail.anchor_line(tmp_path / "gone.md", "x") is None


def test_opener_picks_the_editor(monkeypatch):
    x = {"kind": "file", "path": "f.md", "line": 3}
    assert detail.opener(x, {"EDITOR": "code --wait"}) == (["code", "--wait", "-g", "f.md:3"], False)
    assert detail.opener(x, {"EDITOR": "vim"}) == (["vim", "+3", "f.md"], True)
    assert detail.opener({**x, "line": None}, {"EDITOR": "notepad"}) == (["notepad", "f.md"], True)
    monkeypatch.setattr(detail.shutil, "which", lambda name: None)
    assert detail.opener(x, {}) == (None, False)
    monkeypatch.setattr(detail.shutil, "which", lambda name: "/bin/code")
    assert detail.opener(x, {}) == (["/bin/code", "-g", "f.md:3"], False)


def _done(code=0, out="ok"):
    return subprocess.CompletedProcess([], code, out, "")


def test_run_logs_each_step_as_robins_and_stops_at_a_failure(tmp_path, brain_home):
    a = detail.Action("apply", "Apply", "demo", "ddr-x", tmp_path, steps=[["brain", "x"], ["brain", "y"]])
    calls = []

    def runner(argv, **kw):
        calls.append((argv, kw["cwd"]))
        return _done(1 if argv[-1] == "x" else 0, "token=ghp_" + "a" * 36 + "\nfailed")
    res = detail.run(a, a.steps, runner=runner, env={})
    assert [r["exit"] for r in res] == [1] and calls == [([sys.executable, "-m", "brain", "x"], str(tmp_path))]
    (log,) = paths.ledger_dir().glob("cockpit-*.jsonl")
    (line,) = log.read_text(encoding="utf-8").splitlines()
    row = json.loads(line)
    assert {k: row[k] for k in ("event", "action", "by", "via", "project", "id", "command", "exit")} == {
        "event": "tui-action", "action": "apply", "by": "Ada", "via": "tui", "project": "demo", "id": "ddr-x",
        "command": "brain x", "exit": 1}
    assert "ghp_" not in row["output"] and "failed" in row["output"]  # secrets dropped
    assert "failed (exit 1): brain x" in detail.summary(res)
    with pytest.raises(PermissionError):
        detail.run(a, a.steps, runner=runner, env={"CLAUDECODE": "1"})  # a session's shell: refused
    assert detail.refused({"CLAUDECODE": "1"}) and not detail.refused({})
    with pytest.raises(ValueError):
        detail.argv(["git", "push"], tmp_path)
    (tmp_path / "install.ps1").write_text("", encoding="utf-8")
    assert detail.argv([r".\install.ps1", "-Apply"], tmp_path)[-2:] == [str(tmp_path / "install.ps1"), "-Apply"]


def test_argv_runs_the_installer_the_brain_declares(tmp_path, monkeypatch):
    """wi-brain-tui-apply-reload (INST-1): the brain's config.json engine.installer, whatever its name, runs from the
    brain's root; another script of that folder does not."""
    cfg = {"v": 1, "identity": {"owner": "Ada", "kind": "person"},
           "engine": {"repo": "ada/engine", "pin": "v0.2.3", "installer": "setup/bootstrap.ps1"}}
    (tmp_path / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    (tmp_path / "setup").mkdir()
    (tmp_path / "setup" / "bootstrap.ps1").write_text("", encoding="utf-8")
    (tmp_path / "setup" / "other.ps1").write_text("", encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(tmp_path / "config.json"))
    words = detail.argv(["setup/bootstrap.ps1", "-Apply"], tmp_path)
    assert words[1:] == ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(tmp_path / "setup" / "bootstrap.ps1"),
                         "-Apply"]
    with pytest.raises(ValueError):
        detail.argv(["setup/other.ps1"], tmp_path)


def _given(words, cwd) -> float:
    """The seconds detail.run gives the command, its process faked."""
    given = []

    def runner(argv, **kw):
        given.append(kw["timeout"])
        return _done()
    (res,) = detail.run(detail.Action("apply", "Apply", "demo", "ddr-x", cwd, steps=[words]), [words], runner=runner,
                        env={})
    assert res["exit"] == 0, res
    return given[0]


@pytest.fixture
def ada(tmp_path, monkeypatch, brain_home):
    """Ada's personal brain (its installer install.ps1 at its root, its own tests/), named by BRAIN_HOME's pointer, the
    verify step's limit on the tests moved to two hours: SimpleNamespace(root, quick, full), ``quick`` the limit of a
    run whose verify step has no tests to run, ``full`` with them."""
    from brain import releasestatus
    root = tmp_path / "ada brain"
    (root / "tests").mkdir(parents=True)
    (root / "install.ps1").write_text("", encoding="utf-8")
    (root / "config.json").write_text(json.dumps({"engine": {"installer": "install.ps1"}}), encoding="utf-8")
    brain_home.mkdir(exist_ok=True)
    (brain_home / "personal.json").write_text(json.dumps({"root": root.as_posix()}), encoding="utf-8")
    monkeypatch.delenv("BRAIN_CONFIG", raising=False)
    monkeypatch.setattr(detail, "HERE", root)
    monkeypatch.setattr(releasestatus, "TESTS_TIMEOUT_S", 7200)
    quick = detail.TIMEOUT_S + sum(t for name, _, _, t in releasestatus.checks(root) if name != "tests")
    return SimpleNamespace(root=root, quick=quick, full=quick + 7200)


def test_the_installer_s_apply_has_the_time_its_verify_step_may_take(ada):
    """wi-brain-queue-apply-install-timeout: -Apply ends with brain release verify, whose own limits the run adds to
    the 15 minutes, following them when they move; any other command, the plan included, keeps the 15 minutes."""
    for words, limit in [
            (["install.ps1", "-Apply"], ada.full), ([".\\install.ps1", "-apply"], ada.full),
            (["install.ps1", "-Apply", "-NoTests"], ada.quick),
            (["install.ps1", "-Apply", "-SkipCommand"], detail.TIMEOUT_S), (["install.ps1"], detail.TIMEOUT_S),
            (["brain", "sync"], detail.TIMEOUT_S), (["brain", "x", "-Apply"], detail.TIMEOUT_S)]:
        assert _given(words, ada.root) == limit, words


def test_the_limit_is_the_verified_brain_s_not_the_folder_s(ada, tmp_path, monkeypatch):
    """The installer verifies -Personal, else $BRAIN_PERSONAL, the pointer, the folder: whatever folder it runs in."""
    plain = tmp_path / "lab"   # a project with neither install.ps1 nor tests/: the personal brain's installer runs
    plain.mkdir()
    assert _given(["install.ps1", "-Apply"], plain) == ada.full
    engine = tmp_path / "engine" / "packages" / "brain"   # the engine's own installer, run from its folder
    (engine / "installer").mkdir(parents=True)
    (engine / "installer" / "install.ps1").write_text("", encoding="utf-8")
    (engine / "src" / "brain").mkdir(parents=True)
    (engine / "src" / "brain" / "__init__.py").write_text("", encoding="utf-8")
    assert _given([".\\install.ps1", "-Apply"], engine / "installer") == ada.full
    other = tmp_path / "other brain"   # one without tests/: -Personal, then the variable, name it
    other.mkdir()
    (other / "config.json").write_text("{}", encoding="utf-8")
    for words in (["-Personal", str(other)], [f"-personal:{other}"], ["-Personal", "../../../../other brain"]):
        assert _given(["install.ps1", "-Apply", *words], engine / "installer") == ada.quick, words
    assert _given(["install.ps1", "-Apply", "-Personal", str(plain)], engine / "installer") == detail.TIMEOUT_S
    monkeypatch.setenv("BRAIN_PERSONAL", str(other))
    assert _given(["install.ps1", "-Apply"], engine / "installer") == ada.quick
    assert _given(["install.ps1", "-Apply", "-Personal", str(ada.root)], engine / "installer") == ada.full


def test_a_brain_s_installer_in_a_subfolder_has_its_brain_s_limit(ada):
    (ada.root / "setup").mkdir()
    (ada.root / "install.ps1").rename(ada.root / "setup" / "install.ps1")
    (ada.root / "config.json").write_text(json.dumps({"engine": {"installer": "setup/install.ps1"}}),
                                          encoding="utf-8")
    assert _given(["setup/install.ps1", "-Apply"], ada.root) == ada.full
    assert _given([".\\install.ps1", "-Apply"], ada.root / "setup") == ada.full


@pytest.mark.skipif(not shutil.which("git"), reason="git missing")
def test_the_limit_of_a_worktree_is_its_main_checkout_s(ada, tmp_path):
    """The installer verifies the main checkout: a worktree named by -Personal whose branch lacks tests/ has them."""
    git_init(ada.root)
    run_git(ada.root, "add", "config.json", "install.ps1")
    run_git(ada.root, "commit", "-q", "-m", "a brain")
    run_git(ada.root, "worktree", "add", "-q", str(tmp_path / "wt"), "-b", "pin")
    assert not (tmp_path / "wt" / "tests").exists()
    assert _given(["install.ps1", "-Apply"], tmp_path / "wt") == ada.full


def _brain(root: Path, engine: dict | None, tests: bool = True) -> Path:
    """A brain of its own in ``root``: an install.ps1 at its root, its tests/ when ``tests``, its config.json."""
    root.mkdir()
    (root / "install.ps1").write_text("", encoding="utf-8")
    (root / "config.json").write_text(json.dumps({"engine": engine}) if engine is not None else "{}",
                                      encoding="utf-8")
    if tests:
        (root / "tests").mkdir()
    return root


@pytest.mark.parametrize("var", ["BRAIN_PERSONAL", "CLAUDE_BRAIN_DIR", "BRAIN_CONFIG"])
def test_a_second_brain_s_installer_verifies_that_brain_whatever_the_machine_names(ada, tmp_path, monkeypatch, var):
    """The variables that name the personal brain come before the folder in the config's lookup: the script's own
    folder says whose installer it is, and that brain's tests count, not the personal one's."""
    monkeypatch.setenv(var, str(ada.root / "config.json" if var == "BRAIN_CONFIG" else ada.root))
    second = _brain(tmp_path / "second", {"installer": "install.ps1"}, tests=False)
    assert _given(["install.ps1", "-Apply"], second) == ada.quick   # the personal brain has tests, not this one
    (second / "tests").mkdir()
    (ada.root / "tests").rmdir()
    assert _given([".\\install.ps1", "-Apply"], second) == ada.full
    (second / "setup").mkdir()   # its installer in a subfolder, run from there
    (second / "install.ps1").rename(second / "setup" / "install.ps1")
    (second / "config.json").write_text(json.dumps({"engine": {"installer": "setup/install.ps1"}}), encoding="utf-8")
    assert _given([".\\install.ps1", "-Apply"], second / "setup") == ada.full


@pytest.mark.skipif(not shutil.which("git"), reason="git missing")
def test_a_worktree_of_the_brain_the_variable_names_has_its_limit(ada, tmp_path, monkeypatch):
    monkeypatch.setenv("BRAIN_PERSONAL", str(ada.root))
    git_init(ada.root)
    run_git(ada.root, "add", "config.json", "install.ps1")
    run_git(ada.root, "commit", "-q", "-m", "a brain")
    run_git(ada.root, "worktree", "add", "-q", str(tmp_path / "wt"), "-b", "pin")
    assert _given(["install.ps1", "-Apply"], tmp_path / "wt") == ada.full


@pytest.mark.parametrize("where", ["../engine", "engine"])   # beside the brain that declares it, or inside
def test_the_engine_s_installer_declared_directly_verifies_the_personal_brain(ada, tmp_path, monkeypatch, where):
    """Nothing passes -Personal then: $BRAIN_PERSONAL, the pointer, then the folder, as install.ps1 reads them."""
    name = f"{where}/packages/brain/installer/install.ps1"
    second = _brain(tmp_path / "second", {"installer": name}, tests=False)
    (second / name).parent.mkdir(parents=True)
    (second / name).write_text("", encoding="utf-8")
    package = second / where / "packages" / "brain" / "src" / "brain"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(second / "config.json"))   # this brain is the one acted on
    assert _given([name, "-Apply"], second) == ada.full               # the pointer's brain is verified
    monkeypatch.setenv("BRAIN_PERSONAL", ".")                         # read from the folder it runs in
    assert _given([name, "-Apply"], second) == ada.quick
    monkeypatch.delenv("BRAIN_PERSONAL")
    (second / "tests").mkdir()
    (ada.root / "tests").rmdir()
    assert _given([name, "-Apply"], second) == ada.quick
    (paths.brain_home() / "personal.json").unlink()                   # a first install: the folder's brain
    assert _given([name, "-Apply"], second) == ada.full


@pytest.mark.parametrize("name", ["../tools/boot.ps1", "setup/install.ps1"])
def test_an_installer_kept_outside_its_brain_verifies_the_brain_that_declares_it(ada, tmp_path, name):
    """The folder above the script's real file is not the brain's: a path that leads out, a linked folder."""
    second = _brain(tmp_path / "second", {"installer": name}, tests=False)
    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / name.split("/")[-1]).write_text("", encoding="utf-8")
    if name.startswith("setup"):
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(tools), str(second / "setup"))
        else:
            os.symlink(tools, second / "setup", target_is_directory=True)
    assert _given([name, "-Apply"], second) == ada.quick   # the personal brain has tests, not this one


def test_a_brain_that_names_no_installer_owns_the_install_ps1_beside_its_config(ada, tmp_path, monkeypatch):
    monkeypatch.setenv("BRAIN_PERSONAL", str(ada.root))
    second = _brain(tmp_path / "second", {"pin": "v1.2.0"}, tests=False)
    assert _given(["install.ps1", "-Apply"], second) == ada.quick
    (ada.root / "config.json").write_text("{}", encoding="utf-8")   # the personal brain's: whatever its config says
    assert _given(["install.ps1", "-Apply"], ada.root) == ada.full


def test_a_folder_named_installer_is_not_the_engine_s(ada, tmp_path, monkeypatch):
    monkeypatch.setenv("BRAIN_PERSONAL", str(ada.root))
    second = _brain(tmp_path / "second", {"installer": "installer/install.ps1"}, tests=False)
    (second / "installer").mkdir()
    (second / "install.ps1").rename(second / "installer" / "install.ps1")
    assert _given(["install.ps1", "-Apply"], second / "installer") == ada.quick
    (second / "config.json").write_text("{}", encoding="utf-8")
    assert _given(["install.ps1", "-Apply"], second / "installer") == detail.TIMEOUT_S


@pytest.mark.parametrize("config", ["{}", "[1]", "{not json", json.dumps({"engine": "x"}),
                                    json.dumps({"engine": {"installer": "setup/other.ps1"}})])
def test_a_config_json_that_declares_no_such_installer_is_a_project_s(ada, tmp_path, config):
    """Any project may hold a config.json and an install.ps1: neither makes it a brain's installer."""
    lab = _brain(tmp_path / "lab", {})
    (lab / "config.json").write_text(config, encoding="utf-8")
    assert _given(["install.ps1", "-Apply"], lab) == detail.TIMEOUT_S


def test_a_project_s_own_installer_keeps_the_15_minutes(ada, tmp_path):
    """Its install.ps1 runs no brain release verify."""
    lab = tmp_path / "lab"
    (lab / "tests").mkdir(parents=True)
    (lab / "install.ps1").write_text("", encoding="utf-8")
    assert _given(["install.ps1", "-Apply"], lab) == detail.TIMEOUT_S


@pytest.mark.parametrize("error", [OSError("gone"), ValueError("bad"), RuntimeError("a bug")])
def test_a_verify_step_that_cannot_be_read_keeps_the_15_minutes(ada, monkeypatch, error):
    from brain import releasestatus

    def broken(*a, **k):
        raise error
    monkeypatch.setattr(releasestatus, "checks", broken)
    assert _given(["install.ps1", "-Apply"], ada.root) == detail.TIMEOUT_S   # run, not stopped


def test_run_answers_a_decision_for_real(demo, monkeypatch):
    p, ref = demo
    monkeypatch.delenv("CLAUDECODE", raising=False)
    (a,) = detail.of("queue", {**_entry(p, ref), "project": "demo"}, project=p, store=status._store(p))["actions"]
    res = detail.run(a, detail.answer_steps(a, ["Tabs only"], notes="from the test"))
    assert res[0]["exit"] == 0, res[0]["output"]
    got = decisions.find(p.root, ref)[1]
    assert got["status"] == "answered" and got["answer"]["choices"] == ["Tabs only"]
    assert (got["answer"]["via"], got["answer"]["by"], got["answer"]["notes"]) == ("tui", "Ada", "from the test")


def test_brain_tui_detail_prints_a_row_or_a_node(demo, capsys):
    p, ref = demo
    assert cli.main(["--root", str(p.root), "tui", "--detail", ref, "--quick"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Pick a layout") and "1. Grid and tabs (recommended)" in out
    assert cli.main(["--root", str(p.root), "tui", "--detail", "wi-two", "--quick", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["id"] == "wi-two" and data["actions"] == []
    assert cli.main(["--root", str(p.root), "tui", "--detail", "ms-x", "--quick"]) == 0
    assert capsys.readouterr().out.startswith("Milestone X")
    assert cli.main(["--root", str(p.root), "tui", "--detail", "nothing-here", "--quick"]) == 1
    assert "no row, DDR, item, milestone or session" in capsys.readouterr().err


def test_an_actions_own_command_and_brain_queue_apply(demo, monkeypatch, capsys):
    p, _ = demo
    with pytest.raises(queue.QueueError):
        queue.add(p.root, kind="action", title="T", what="w", at=AT, command="git push --force")
    ddr, _, _ = queue.add(p.root, kind="action", title="Render the user rules", what="see the plan first", at=AT,
                          command="brain  permissions render --level user", cwd="sub", project="demo")
    assert (ddr["command"], ddr["cwd"]) == ("brain permissions render --level user", "sub")
    e = {**_entry(p, ddr["id"]), "project": "demo"}
    assert e["command"] == ddr["command"] and e["how"].startswith(f"brain queue apply {ddr['id']}")
    d = detail.of("queue", e, project=p)
    apply = next(a for a in d["actions"] if a.kind == "apply")
    assert apply.steps[0] == ["brain", "permissions", "render", "--level", "user"] and apply.cwd == p.root / "sub"
    assert dict(d["sections"])["Command"] == ["brain permissions render --level user (in sub)"]
    ran = []
    monkeypatch.setattr(detail, "run", lambda a, steps: ran.append(steps) or [
        {"command": detail.shown(s), "exit": 0, "seconds": 0.1, "output": "fine"} for s in steps])
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.setattr("builtins.input", lambda prompt: "n")
    assert cli.main(["--root", str(p.root), "queue", "apply", ddr["id"]]) == 1  # the owner said no: nothing run
    assert not ran and "nothing run" in capsys.readouterr().out
    monkeypatch.setattr("builtins.input", lambda prompt: "y")
    assert cli.main(["--root", str(p.root), "queue", "apply", ddr["id"]]) == 0
    assert ran[0][0] == apply.steps[0] and ran[0][1][-1] == (
        "applied in brain queue apply: brain permissions render --level user")
    assert apply.steps[1][-1] == "applied in brain tui: brain permissions render --level user"
    out = capsys.readouterr().out
    assert "$ brain permissions render --level user" in out and "ok in 0.1 s" in out
    monkeypatch.setenv("CLAUDECODE", "1")
    assert cli.main(["--root", str(p.root), "queue", "apply", ddr["id"]]) == 1  # a session's shell: refused
    assert "the actions are Ada's" in capsys.readouterr().err
    other, _, _ = queue.add(p.root, kind="action", title="Rotate the key", what="by hand", at=AT, project="demo")
    assert cli.main(["--root", str(p.root), "queue", "apply", other["id"]]) == 1
    assert "names no command to apply" in capsys.readouterr().err
