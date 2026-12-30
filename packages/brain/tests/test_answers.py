"""The answers' lane (wi-brain-answers-lane): the capture ties each answer to its DDR, --batch is strict and reads a
BOM, an agent's session never records a relayed answer, --captured records a batch in one PR with its merges."""

import io
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml
from conftest import GIT_ENV, git_init, run_git

from brain import answers, batch, capture, cli, decisions, graph, projects, records

AT = "2026-11-01T09:00:00Z"
LONG = "Le mécanisme dans le moteur public, les règles de plateforme lisibles par chaque locataire"
SHORT = "Le mécanisme dans le moteur public"


def _root(store):
    return store.parents[1]


def _ask(root, title, question, options, **kw):
    return decisions.ask(root, title=title, question=question, options=list(options), why="simplest", at=AT,
                         project="demo", **kw)[0]


def _demo(store):
    root = _root(store)
    _ask(root, "PLAT-5 — What is public?", "Qu'est-ce qui est public de la plateforme ?",
         [f"{LONG}:: the mechanism open", "Everything private: closed"])
    _ask(root, "Hosts", "Which hosts?", ["Alpha: a", "Beta, gamma: b", "Delta"], multi=True)
    _ask(root, "Lone question", "Alone?", ["Yes: go", "No: wait"])
    return root


def _status(root, ref):
    return decisions.find(root, ref)[1]


def _project(root):
    return projects.Project(name="demo", root=root, stores=[root / "notes" / "graph"])


def _batches(root):
    """What brain decision batch prints for the question tool, remembered as the command does."""
    data = batch.build(_project(root))
    answers.remember("demo", root, data["batches"], at=AT, session="s-1")
    return data["batches"]


def _hook(questions, replies, notes=None, sid="s-1", tuid="toolu_01ABCDEFGH"):
    payload = {"session_id": sid, "tool_name": "AskUserQuestion", "tool_use_id": tuid,
               "tool_input": {"questions": questions},
               "tool_response": {"questions": questions, "answers": replies,
                                 "annotations": {q: {"notes": n} for q, n in (notes or {}).items()}}}
    return capture.main(["post-tool-use"], stdin=io.StringIO(json.dumps(payload)))


def _ledger(home, name):
    return [json.loads(line) for f in sorted((home / "ledger").glob(f"{name}-*.jsonl"))
            for line in f.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def registry(tmp_path, monkeypatch, store):
    root = _demo(store)
    reg = tmp_path / "brain" / "projects.yaml"
    reg.parent.mkdir()
    reg.write_text(f"demo: {{root: {root.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    monkeypatch.setattr(graph, "research_graph_json", lambda *a: None)
    return root


# --- the two failures: #139 (a shortened label stored as free text), #146 (a BOM wrote nothing) ---

def test_139_a_shortened_label_is_refused_not_stored_as_free_text(store):
    root = _demo(store)
    with pytest.raises(batch.BatchError, match=r"nothing written[\s\S]*it shortens or extends") as exc:
        batch.answer_batch(root, json.dumps({"plat-5": SHORT}), at=AT)
    assert "the owner's own text goes in" in str(exc.value)
    assert _status(root, "plat-5")["status"] == "pending"
    done = batch.answer_batch(root, json.dumps({"plat-5": f"{LONG} (Recommandé)"}), at=AT)  # the tool's label
    assert done["answered"][0]["answer"]["choices"] == [LONG] and "other" not in done["answered"][0]["answer"]
    done = batch.answer_batch(root, json.dumps({"lone": {"other": SHORT}}), at=AT)  # free text, marked so
    assert done["answered"][0]["answer"]["other"] == SHORT


@pytest.mark.parametrize("encoding", ["utf-8-sig", "utf-16"])
def test_146_a_file_with_a_bom_is_read(registry, tmp_path, capsys, encoding):
    f = tmp_path / "answers.json"
    f.write_text(json.dumps({"Alone?": "Yes (Recommandé)"}, ensure_ascii=False), encoding=encoding)
    assert f.read_bytes()[:2] in (b"\xef\xbb", b"\xff\xfe")
    assert cli.main(["--project", "demo", "decision", "answer", "--batch", f"@{f}", "--at", AT]) == 0
    assert "answered 1 decision(s)" in capsys.readouterr().out
    assert _status(registry, "lone")["answer"]["choices"] == ["Yes"]
    assert batch.parse("﻿" + '{"a": "b"}') == [("a", "b")]


# --- the capture hook ---

def test_the_hook_ties_each_answer_to_the_ddr_its_question_came_from(store, brain_home):
    root = _demo(store)
    (b,) = _batches(root)
    qs = b["questions"]
    by_header = {q["header"]: q for q in qs}
    plat, hosts, lone = by_header["PLAT-5"], by_header["Hosts"], by_header["Lone"]
    assert plat["options"][0]["label"] == f"{LONG} (Recommandé)"
    replies = {plat["question"]: f"{LONG} (Recommandé)",          # the label as the tool returns it, ", " inside
               hosts["question"]: "Alpha (Recommandé), Beta, gamma, my own idea",   # multiple choice and Other
               lone["question"]: "Not before Friday"}                # the owner's own text
    assert _hook(qs, replies, notes={plat["question"]: "only the engine"}) == 0
    caps = {c["ddr"]: c for c in _ledger(brain_home, "answer")}
    p = caps["ddr-2026-11-01-plat-5-what-is-public"]
    assert p["answer"] == f"{LONG} (Recommandé)" and p["choices"] == [LONG] and p["notes"] == "only the engine"
    assert p["session"] == "s-1" and p["project"] == "demo" and p["header"] == "PLAT-5"
    h = caps["ddr-2026-11-01-hosts"]
    assert h["choices"] == ["Alpha", "Beta, gamma"] and h["other"] == "my own idea"
    assert caps["ddr-2026-11-01-lone-question"]["other"] == "Not before Friday"
    assert "choices" not in caps["ddr-2026-11-01-lone-question"]
    assert not (brain_home / "ledger" / f"ddr-{AT[:7]}.jsonl").exists() or not _ledger(brain_home, "ddr")
    assert {a["ddr"] for a in _ledger(brain_home, "ar")} == set(caps)
    _hook(qs, replies)  # the same call twice: captured once
    assert len(_ledger(brain_home, "answer")) == 3
    assert _status(root, "plat-5")["status"] == "pending"  # the capture never writes the repo


def test_a_question_asked_by_hand_stays_an_ad_hoc_ddr(store, brain_home):
    root = _demo(store)
    _batches(root)
    q = {"question": "Lunch?", "header": "Lunch", "multiSelect": False,
         "options": [{"label": "Now (Recommandé)", "description": "-"}, {"label": "Later", "description": "-"}]}
    _hook([q], {"Lunch?": "Now (Recommandé)"})
    assert not _ledger(brain_home, "answer")
    (ddr,) = _ledger(brain_home, "ddr")
    assert ddr["recommendation"]["option"] == "Now" and ddr["answer"]["choices"] == ["Now"]  # the French mark too


def test_match_by_id_suffix_then_text_then_header_and_labels():
    asked = [{"ddr": "ddr-1", "question": "Q?", "header": "H", "labels": ["A", "B"], "at": "1", "session": "s-1"},
             {"ddr": "ddr-2", "question": "Q?", "header": "H", "labels": ["C", "D"], "at": "2", "session": "s-1"}]
    q = {"question": "Q?", "header": "H", "options": [{"label": "C"}, {"label": "D"}]}
    assert answers.match(q, asked)["ddr"] == "ddr-2"  # the same text twice: the labels decide
    assert answers.match({"question": "Q? (ddr-1)", "header": "x"}, asked)["ddr"] == "ddr-1"
    reworded = {"question": "Reworded", "header": "H", "options": [{"label": "A"}, {"label": "B"}]}
    assert answers.match(reworded, asked, "s-1")["ddr"] == "ddr-1"
    # review of #19, finding 28: the header-and-labels fallback is this session's batch only
    assert answers.match(reworded, asked, "s-other") is None and answers.match(reworded, asked) is None
    assert answers.match({"question": "Q?", "header": "H", "options": []}, asked) is None  # ambiguous
    assert answers.match({"question": "Other?", "header": "Z"}, asked) is None


# --- one writer per batch: an agent's session never records a relayed answer ---

def test_an_agent_session_records_only_what_its_question_tool_captured(registry, monkeypatch, capsys, brain_home):
    root = registry
    (b,) = _batches(root)
    lone = next(q for q in b["questions"] if q["header"] == "Lone")
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "s-2")
    base = ["--project", "demo", "decision", "answer"]
    assert cli.main(base + ["lone", "Yes", "--at", AT]) == 1  # relayed by a message: refused
    err = capsys.readouterr().err
    assert "never recorded" in err and "brain decision ack" in err
    assert cli.main(base + ["--batch", '{"lone": "Yes"}', "--at", AT]) == 1
    assert "nothing written" in capsys.readouterr().err
    _hook(b["questions"], {lone["question"]: "Yes (Recommandé)"}, sid="s-1")   # another session asked it
    assert cli.main(base + ["lone", "Yes", "--at", AT]) == 1
    _hook(b["questions"], {lone["question"]: "Yes (Recommandé)"}, sid="s-2", tuid="toolu_02")  # this one did
    assert cli.main(base + ["lone", "No", "--at", AT]) == 1  # not what it captured
    assert cli.main(base + ["--batch", '{"Alone?": "Yes (Recommandé)"}', "--at", AT]) == 0
    assert _status(root, "lone")["answer"]["choices"] == ["Yes"]
    monkeypatch.delenv("CLAUDECODE")
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID")
    assert cli.main(base + ["hosts", "Delta", "--at", AT]) == 0  # the owner's own terminal records anything


# --- brain decision answer --captured: a worktree, one PR, merged with its retries ---

@pytest.fixture
def origin(registry, tmp_path, monkeypatch):
    """The project's checkout under git, with an origin (a bare repo) on main."""
    if not shutil.which("git"):
        pytest.skip("git not available")
    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)
    root = registry
    bare = tmp_path / "origin.git"
    git_init(bare, bare=True)
    git_init(root)
    run_git(root, "config", "commit.gpgsign", "false")
    (root / ".gitignore").write_text(".claude/\n", encoding="utf-8")
    decisions.write_view(root, "demo")
    run_git(root, "add", "-A")
    run_git(root, "commit", "-qm", "init")
    run_git(root, "remote", "add", "origin", str(bare))
    run_git(root, "push", "-q", "-u", "origin", "main")
    run_git(root, "remote", "set-head", "origin", "main")
    return root, bare


def _fake_gh(calls, merges):
    """gh: create answers a URL; merge refuses or merges (the branch pushed onto origin's main, as GitHub would)."""
    def gh(args, cwd):
        calls.append(args)
        if args[:2] == ["pr", "create"]:
            return subprocess.CompletedProcess(args, 0, "https://github.com/acme/demo/pull/7\n", "")
        ok = merges.pop(0) if merges else True
        if ok:
            run_git(cwd, "push", "-q", "origin", "HEAD:main")
        return subprocess.CompletedProcess(args, 0 if ok else 1, "", "" if ok else "not mergeable")
    return gh


@pytest.fixture(autouse=True)
def _landed(monkeypatch, tmp_path):
    """The one writer after the answers' PR merged (``brain views --pr``, brain.views.land), faked: main's decision
    queue written in a clone of origin and pushed, as its views PR would land it; each call's root recorded."""
    calls = []

    def land(root):
        calls.append(root)
        clone = tmp_path / f"writer-{len(calls)}"
        subprocess.run(["git", "clone", "-q", run_git(root, "remote", "get-url", "origin").strip(), str(clone)],
                       check=True, capture_output=True)
        decisions.write_view(clone, "demo")
        if run_git(clone, "status", "--porcelain").strip():
            run_git(clone, "commit", "-qam", "Views regenerated (brain views --write)")
            run_git(clone, "push", "-q", "origin", "HEAD:main")
        return {"state": "merged", "ok": True, "detail": "", "prs": []}
    monkeypatch.setattr(answers, "land_views", land)
    return calls


def _main(bare, path):
    return subprocess.run(["git", "--git-dir", str(bare), "show", f"main:{path}"], check=True, capture_output=True,
                          text=True, encoding="utf-8").stdout


def _refresh(worktree):
    decisions.write_view(worktree, "demo")
    return 0


def test_captured_records_the_batch_in_one_pr(origin, monkeypatch, capsys, brain_home, tmp_path, _landed):
    root, bare = origin
    (b,) = _batches(root)
    by_header = {q["header"]: q for q in b["questions"]}
    _hook(b["questions"], {by_header["PLAT-5"]["question"]: f"{LONG} (Recommandé)",
                           by_header["Lone"]["question"]: "No"}, notes={by_header["Lone"]["question"]: "not yet"})
    calls = []
    monkeypatch.setattr(answers, "gh", _fake_gh(calls, [True]))
    monkeypatch.setattr(answers, "refresh", _refresh)
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "s-1")
    base = ["--project", "demo", "decision", "answer", "--captured"]
    assert cli.main(base + ["--dry-run"]) == 0
    assert "dry run: 2 answer(s)" in capsys.readouterr().out
    assert cli.main(base + ["--session", "s-9"]) == 1  # another session's capture: refused
    assert "its own captured answers" in capsys.readouterr().err
    assert cli.main(base) == 0
    out = capsys.readouterr().out
    assert "recorded 2 answer(s) on claude/answers-" in out and "merged" in out
    assert [c[:2] for c in calls] == [["pr", "create"], ["pr", "merge"]]
    body = calls[0][calls[0].index("--body") + 1]
    assert f"{LONG} (Recommandé)" in body and "not yet" in body and "s-1" in body
    branch = next(line.split()[-2] for line in out.splitlines() if "recorded 2" in line).rstrip(":")
    log = subprocess.run(["git", "--git-dir", str(bare), "log", "main", "--format=%s"], capture_output=True,
                         text=True, check=True).stdout
    assert "Ada's answers: Lone, PLAT-5 (question tool, captured)" in log  # the order of the tool call
    ddr = yaml.safe_load(_main(bare, "records/ddr/ddr-2026-11-01-plat-5-what-is-public.yaml"))
    assert ddr["answer"] == {"at": ddr["answer"]["at"], "by": "Ada", "session": "s-1", "choices": [LONG],
                             "via": "ask-tool"}  # and the session that recorded it (scale study gap 19)
    lone = yaml.safe_load(_main(bare, "records/ddr/ddr-2026-11-01-lone-question.yaml"))
    assert lone["answer"]["choices"] == ["No"] and lone["answer"]["notes"] == "not yet"
    answers_commit = subprocess.run(["git", "--git-dir", str(bare), "log", "main", "--format=%H", "--grep",
                                     "Ada's answers"], capture_output=True, text=True, check=True).stdout.split()[0]
    files = subprocess.run(["git", "--git-dir", str(bare), "show", "--name-only", "--format=", answers_commit],
                           capture_output=True, text=True, check=True).stdout.split()
    assert files and all(f.startswith("records/ddr/") for f in files)   # the PR carries no view...
    assert _landed == [root]   # ...the one writer writes main's once it merged
    assert "Answered, to integrate (2)" in _main(bare, "notes/decision_queue.md")
    assert branch.startswith("claude/answers-") and branch not in subprocess.run(
        ["git", "--git-dir", str(bare), "branch"], capture_output=True, text=True).stdout  # deleted once merged
    assert not (root / ".claude" / "worktrees").exists() or not any((root / ".claude" / "worktrees").iterdir())
    assert branch not in run_git(root, "branch", "--list")
    assert _status(root, "plat-5")["status"] == "pending"  # the main checkout is untouched
    assert cli.main(base) == 0 and "no captured answer to record" in capsys.readouterr().out  # recorded once
    assert records.check(root)[0] == []


def test_captured_merges_main_and_retries_when_it_moved(origin, monkeypatch, brain_home, tmp_path):
    root, bare = origin
    (b,) = _batches(root)
    lone = next(q for q in b["questions"] if q["header"] == "Lone")
    _hook(b["questions"], {lone["question"]: "Yes (Recommandé)"})

    def main_moved():   # another PR lands on main once ours is open: the generated view conflicts
        other = tmp_path / "other"
        subprocess.run(["git", "clone", "-q", str(bare), str(other)], check=True)
        _ask(other, "Late", "Late question?", ["Yes: go", "No: wait"])
        decisions.write_view(other, "demo")
        run_git(other, "add", "-A")
        run_git(other, "commit", "-qm", "another decision")
        run_git(other, "push", "-q", "origin", "main")

    calls = []
    gh = _fake_gh(calls, [False, True])
    monkeypatch.setattr(answers, "gh", lambda args, cwd: (main_moved() if args[:2] == ["pr", "merge"] and
                                                          len(calls) == 1 else None) or gh(args, cwd))
    monkeypatch.setattr(answers, "refresh", _refresh)
    caps = answers.unrecorded("s-1", "demo")
    out = answers.record_captured(_project(root), caps, owner="Ada", session="s-1", wait=0, at=AT)
    assert out["merged"] and out["log"][0].startswith("merge refused") and "merged after 1 retry(ies)" in out["log"]
    assert any(line.startswith("merged main into claude/answers-") for line in out["log"])
    view = _main(bare, "notes/decision_queue.md")
    assert "ddr-2026-11-01-late" in view and "Answered, to integrate (1)" in view  # both sides, regenerated
    assert yaml.safe_load(_main(bare, "records/ddr/ddr-2026-11-01-lone-question.yaml"))["status"] == "answered"
    assert [c[:2] for c in calls] == [["pr", "create"], ["pr", "merge"], ["pr", "merge"]]


def test_captured_matches_the_exact_id_and_leaves_a_ddr_main_does_not_hold(origin, monkeypatch, brain_home,
                                                                          tmp_path):
    """A DDR asked on a branch not merged yet (ddr-...-lone, only in this checkout) is left captured and said; main's
    ddr-...-lone-question, whose id merely contains it, is never answered in its place; the batch's other answers are
    recorded (review of #19, finding 1)."""
    root, bare = origin
    new = _ask(root, "Lone", "A new one, asked on a branch?", ["Yes: go", "No: wait"])["id"]
    assert new == "ddr-2026-11-01-lone" and new in "ddr-2026-11-01-lone-question"
    b = next(b for b in _batches(root) if any(q["header"] == "Lone" for q in b["questions"]))
    by_header = {q["header"]: q for q in b["questions"]}
    _hook(b["questions"], {by_header["Lone"]["question"]: "No", by_header["PLAT-5"]["question"]: f"{LONG} (Recommandé)"})
    monkeypatch.setattr(answers, "gh", _fake_gh([], [True]))
    monkeypatch.setattr(answers, "refresh", _refresh)
    caps = answers.unrecorded("s-1")
    assert {c["ddr"] for c in caps} == {new, "ddr-2026-11-01-plat-5-what-is-public"}
    # recorded now, after the captures (stamped by the real clock): a recording is never older than its capture
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = answers.record_captured(_project(root), caps, owner="Ada", wait=0, at=now)
    assert out["recorded"] == ["ddr-2026-11-01-plat-5-what-is-public"] and out["missing"] == [new]
    assert "answer" not in yaml.safe_load(_main(bare, "records/ddr/ddr-2026-11-01-lone-question.yaml"))
    assert yaml.safe_load(_main(bare, "records/ddr/ddr-2026-11-01-plat-5-what-is-public.yaml"))["answer"]["choices"] \
        == [LONG]
    assert [c["ddr"] for c in answers.unrecorded("s-1")] == [new]   # still captured: recorded once its branch merges


def test_captured_leaves_a_decision_answered_meanwhile(origin, monkeypatch, brain_home, tmp_path):
    root, bare = origin
    (b,) = _batches(root)
    lone = next(q for q in b["questions"] if q["header"] == "Lone")
    _hook(b["questions"], {lone["question"]: "Yes (Recommandé)"})
    other = tmp_path / "other"   # someone else answered the same decision on main
    subprocess.run(["git", "clone", "-q", str(bare), str(other)], check=True)
    decisions.answer(other, "lone", ["No"], at=AT, by="Ada")
    run_git(other, "add", "-A")
    run_git(other, "commit", "-qm", "answered by hand")
    run_git(other, "push", "-q", "origin", "main")
    monkeypatch.setattr(answers, "gh", _fake_gh([], [False]))
    monkeypatch.setattr(answers, "refresh", _refresh)
    with pytest.raises(answers.AnswersError, match="nothing to record") as exc:  # fetched first: not pending
        answers.record_captured(_project(root), answers.unrecorded("s-1"), owner="Ada", wait=0, at=AT)
    assert "lone-question (answered)" in str(exc.value)
    assert not answers.read(answers.RECORDED)


# --- the question tool's real shapes (wi-brain-capture-multiselect, wi-brain-capture-unanswered) ---

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "ask_tool_results.json").read_text(encoding="utf-8"))
PLACEHOLDER = next(iter(FIXTURE["interrupted"]["answers"].values()))


def _tool_result(name):
    r = FIXTURE[name]
    payload = {"session_id": "s-1", "tool_name": "AskUserQuestion", "tool_use_id": "toolu_01REALSHAPE",
               "tool_input": {"questions": r["questions"]}, "tool_response": r}
    return capture.main(["post-tool-use"], stdin=io.StringIO(json.dumps(payload, ensure_ascii=False)))


def _errors(home):
    f = home / "ledger" / "errors.log"
    return f.read_text(encoding="utf-8") if f.exists() else ""


def test_a_multiple_choice_returned_as_a_list_is_captured(brain_home):
    """The tool returns a multiple choice as a list: the capture of the whole call was lost to a TypeError."""
    assert _tool_result("multiselect") == 0
    assert _errors(brain_home) == ""
    (ddr,) = _ledger(brain_home, "ddr")
    assert ddr["answer"]["choices"] == ["merge-check", "Two existing guards", "Public check at commit",
                                        "Sort the 7 candidates"] and "other" not in ddr["answer"]
    assert ddr["recommendation"]["option"] == "merge-check" and ddr["status"] == "answered"


def test_ddr_from_question_takes_a_list_or_a_joined_string_and_keeps_free_text():
    q = FIXTURE["multiselect"]["questions"][0]
    for answer in (["Two existing guards", "merge-check (Recommandé)", "my own idea"],
                   "merge-check (Recommandé), Two existing guards, my own idea"):
        ans = capture.ddr_from_question(q, answer, AT, {"session_id": "s-1"})["answer"]
        assert ans["choices"] == ["merge-check", "Two existing guards"]
        if isinstance(answer, list):
            assert ans["other"] == "my own idea"   # an item that names no option is the owner's text
    one = capture.ddr_from_question({**q, "multiSelect": False}, ["Two existing guards"], AT, {})["answer"]
    assert one["choices"] == ["Two existing guards"]


def test_a_batch_multiple_choice_as_a_list_is_tied_to_its_ddr(store, brain_home):
    root = _demo(store)
    (b,) = _batches(root)
    hosts = next(q for q in b["questions"] if q["header"] == "Hosts")
    _hook(b["questions"], {hosts["question"]: ["Alpha (Recommandé)", "Beta, gamma", "my own idea"]})
    (cap,) = _ledger(brain_home, "answer")
    assert cap["choices"] == ["Alpha", "Beta, gamma"] and cap["other"] == "my own idea"
    assert cap["answer"] == "Alpha (Recommandé), Beta, gamma, my own idea"


def test_an_interrupted_question_is_no_answer(store, brain_home):
    """The owner sent a message instead of answering: the tool's placeholder is never an answer."""
    assert _tool_result("interrupted") == 0 and _errors(brain_home) == ""
    ddrs = _ledger(brain_home, "ddr")
    assert len(ddrs) == 2 and all(d["status"] == "pending" and "answer" not in d for d in ddrs)
    root = _demo(store)
    (b,) = _batches(root)
    lone = next(q for q in b["questions"] if q["header"] == "Lone")
    _hook(b["questions"], {lone["question"]: PLACEHOLDER})
    assert not _ledger(brain_home, "answer")   # a printed question: nothing captured, as for an empty answer
    assert answers.unanswered(PLACEHOLDER) and answers.unanswered([PLACEHOLDER]) and not answers.unanswered("No")


def _cap(ddr, at, sid="s-1", n=0, **kw):
    """A capture row as the hook writes it (an older engine's rows included)."""
    rec = {"v": 1, "id": f"ans-{at[:10]}-{ddr[-6:]}-{at[11:13]}{at[14:16]}-{n}", "at": at, "ddr": ddr,
           "project": "demo", "root": "x", "session": sid, "tool_use_id": "t", "question": "q", "header": "H",
           "answer": kw.get("answer", ", ".join(kw.get("choices") or []) or kw.get("other", "")), "multi": False}
    rec.update({k: v for k, v in kw.items() if k != "answer"})
    answers._append(answers.CAPTURED, [rec])
    return rec


LONE = "ddr-2026-11-01-lone-question"


def test_captured_refuses_and_retires_a_placeholder_row(origin, monkeypatch, brain_home):
    """Rows an older engine wrote for an interrupted question (SIGMA-1 to 4): listed, refused, retired; --again never
    writes them."""
    root, bare = origin
    _cap(LONE, "2026-11-04T03:16:21Z", answer=PLACEHOLDER, other=PLACEHOLDER)
    monkeypatch.setattr(answers, "gh", _fake_gh([], [True]))
    monkeypatch.setattr(answers, "refresh", _refresh)
    (c,) = answers.unrecorded("s-1")
    with pytest.raises(answers.AnswersError, match="nothing to record: .*not answered: the owner sent a message"):
        answers.record_captured(_project(root), [c], owner="Ada", wait=0, at=AT, again=True)
    assert "answer" not in yaml.safe_load(_main(bare, f"records/ddr/{LONE}.yaml"))
    assert answers.read(answers.RECORDED)[0]["retired"].startswith("not answered") and not answers.unrecorded("s-1")


def test_a_real_answer_wins_over_a_later_placeholder(brain_home):
    _cap(LONE, "2026-11-04T03:00:00Z", choices=["No"])
    _cap(LONE, "2026-11-04T03:16:21Z", answer=PLACEHOLDER, other=PLACEHOLDER)
    assert [c["choices"] for c in answers.unrecorded("s-1")] == [["No"]]


# --- review of #19: the medium and low findings of the answers' lane ---

def test_5_an_older_capture_of_a_recorded_ddr_does_not_come_back(brain_home):
    a = _cap(LONE, "2026-11-04T09:00:00Z", choices=["Yes"])
    b = _cap(LONE, "2026-11-04T10:00:00Z", choices=["No"])
    assert [c["id"] for c in answers.unrecorded("s-1")] == [b["id"]]
    answers._append(answers.RECORDED, [{"v": 1, "id": b["id"], "at": "2026-11-04T10:05:00Z", "ddr": LONE,
                                        "pr": "u"}])   # an older engine's row: no captured_at
    assert answers.unrecorded("s-1") == [] and a["id"] not in {r["id"] for r in answers.read(answers.RECORDED)}


def test_5_a_capture_older_than_the_ddr_answer_is_stale_even_with_again(origin, monkeypatch, brain_home, tmp_path):
    root, bare = origin
    _cap(LONE, "2026-11-03T09:00:00Z", choices=["Yes"])
    other = tmp_path / "other"   # answered by hand on main after the capture (decision answer, --batch)
    subprocess.run(["git", "clone", "-q", str(bare), str(other)], check=True)
    decisions.answer(other, "lone", ["No"], at="2026-11-03T10:00:00Z", by="Ada")
    run_git(other, "add", "-A")
    run_git(other, "commit", "-qm", "answered by hand")
    run_git(other, "push", "-q", "origin", "main")
    monkeypatch.setattr(answers, "gh", _fake_gh([], [True]))
    monkeypatch.setattr(answers, "refresh", _refresh)
    with pytest.raises(answers.AnswersError, match="stale, retired"):
        answers.record_captured(_project(root), answers.unrecorded("s-1"), owner="Ada", wait=0, at=AT, again=True)
    assert yaml.safe_load(_main(bare, f"records/ddr/{LONE}.yaml"))["answer"]["choices"] == ["No"]
    assert answers.unrecorded("s-1") == []   # retired: it never comes back


def test_6_an_answer_captured_before_the_deadline_beats_the_default(origin, monkeypatch, brain_home, tmp_path):
    from brain import defaults
    root, bare = origin
    ddr = _ask(root, "Wording", "Which wording?", ["Short: fewer", "Long: more"], low_stakes=True)
    run_git(root, "add", "-A")
    run_git(root, "commit", "-qm", "a low-stakes decision")
    run_git(root, "push", "-q", "origin", "main")
    after = ddr["default"]["after"]
    _cap(ddr["id"], "2026-11-02T08:30:00Z", choices=["Long"])   # the owner answered in time
    assert defaults.finalize(root, "2026-11-02T09:05:00Z") == []   # this machine's refresh leaves it pending
    other = tmp_path / "other"   # another machine's refresh took the default meanwhile
    subprocess.run(["git", "clone", "-q", str(bare), str(other)], check=True)
    with monkeypatch.context() as m:
        m.setenv("BRAIN_HOME", str(tmp_path / "elsewhere"))
        assert defaults.finalize(other, "2026-11-02T09:05:00Z") == [ddr["id"]]
    run_git(other, "add", "-A")
    run_git(other, "commit", "-qm", "taken by default")
    run_git(other, "push", "-q", "origin", "main")
    monkeypatch.setattr(answers, "gh", _fake_gh([], [True]))
    monkeypatch.setattr(answers, "refresh", _refresh)
    out = answers.record_captured(_project(root), answers.unrecorded("s-1"), owner="Ada", wait=0, at=AT)
    assert out["recorded"] == [ddr["id"]]
    got = yaml.safe_load(_main(bare, f"records/ddr/{ddr['id']}.yaml"))["answer"]
    assert got["choices"] == ["Long"] and got["by"] == "Ada" and got["at"] < after


def test_8_a_shortened_label_is_kept_unmapped_and_refused(origin, monkeypatch, brain_home):
    root, bare = origin
    (b,) = _batches(root)
    plat = next(q for q in b["questions"] if q["header"] == "PLAT-5")
    short = {**plat, "options": [{"label": f"{SHORT} (Recommandé)"}, *plat["options"][1:]]}
    _hook([short], {short["question"]: f"{SHORT} (Recommandé)"})
    (cap,) = _ledger(brain_home, "answer")
    assert cap["unmapped"] == [f"{SHORT} (Recommandé)"] and "other" not in cap and "choices" not in cap
    monkeypatch.setattr(answers, "gh", _fake_gh([], [True]))
    monkeypatch.setattr(answers, "refresh", _refresh)
    with pytest.raises(answers.AnswersError, match="names no option of the DDR"):
        answers.record_captured(_project(root), answers.unrecorded("s-1"), owner="Ada", wait=0, at=AT)
    assert "answer" not in yaml.safe_load(_main(bare, "records/ddr/ddr-2026-11-01-plat-5-what-is-public.yaml"))


def test_retired_captures_are_printed_apart_from_the_ones_left(origin, monkeypatch, capsys, brain_home):
    """A refused capture was listed as « not pending, left: ... (--again replaces an answer) », which --again never
    does for it."""
    root, bare = origin
    _cap(LONE, "2026-11-04T03:16:21Z", answer=PLACEHOLDER, other=PLACEHOLDER)
    _cap("ddr-2026-11-01-plat-5-what-is-public", "2026-11-04T03:20:00Z", choices=[LONG])
    monkeypatch.setattr(answers, "gh", _fake_gh([], [True]))
    monkeypatch.setattr(answers, "refresh", _refresh)
    base = ["--project", "demo", "decision", "answer", "--captured"]
    assert cli.main(base + ["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert f"{LONE} (H): {PLACEHOLDER} — refused: not answered" in out
    assert "plat-5-what-is-public (H): " in out and out.count("refused:") == 1
    assert cli.main(base) == 0
    out = capsys.readouterr().out
    assert f"retired, never recorded: {LONE} (not answered: the owner sent a message instead" in out
    assert "not pending, left" not in out and "recorded 1 answer(s)" in out


def test_34_both_ledgers_are_read_over_the_same_months(brain_home):
    sep = _cap("ddr-a", "2026-09-10T09:00:00Z", choices=["A"])
    octo = _cap("ddr-b", "2026-10-31T23:50:00Z", choices=["B"])
    answers._append(answers.RECORDED, [{"v": 1, "id": sep["id"], "at": "2026-09-10T10:00:00Z", "ddr": "ddr-a"},
                                       {"v": 1, "id": octo["id"], "at": "2026-11-01T00:05:00Z", "ddr": "ddr-b"},
                                       {"v": 1, "id": "x", "at": "2026-10-02T00:00:00Z", "ddr": "ddr-x"}])
    assert answers.unrecorded() == []


# --- the PR's own review (2 lenses, 2 skeptics each) ---

def test_review_a_typed_single_choice_keeps_the_owners_reason():
    q = {"question": "Ship it?", "header": "Ship", "multiSelect": False,
         "options": [{"label": "Yes (Recommended)"}, {"label": "No"}]}
    ans = capture.ddr_from_question(q, "No, because it is slow", AT, {})["answer"]
    assert ans == {"at": AT, "by": "user", "via": "ask-tool", "other": "No, because it is slow"}
    assert capture.ddr_from_question(q, "No", AT, {})["answer"]["choices"] == ["No"]


def test_review_a_joined_multiple_choice_takes_the_longest_label():
    q = {"question": "Which?", "header": "Which", "multiSelect": True,
         "options": [{"label": "A, b"}, {"label": "C"}, {"label": "A"}]}
    ans = capture.ddr_from_question(q, "A, b, my idea", AT, {})["answer"]
    assert ans["choices"] == ["A, b"] and ans["other"] == "my idea"


def test_review_answers_of_another_shape_lose_nothing_else(brain_home):
    q = FIXTURE["multiselect"]["questions"][0]
    payload = {"session_id": "s-1", "tool_name": "AskUserQuestion", "tool_use_id": "toolu_01OTHERSHAPE",
               "tool_input": {"questions": [q]}, "tool_response": {"questions": [q], "answers": ["x"]}}
    assert capture.main(["post-tool-use"], stdin=io.StringIO(json.dumps(payload))) == 0
    assert _errors(brain_home) == "" and _ledger(brain_home, "ddr")[0]["status"] == "pending"



# --- wi-brain-captured-in-branch: each answer recorded where its DDR lives ---

PLAT = "ddr-2026-11-01-plat-5-what-is-public"


def _asking(root, tmp_path, *titles):
    """The asking session's worktree on feat/asking (forked from origin's main), its own DDRs asked and committed."""
    wt = tmp_path / "wt-asking"
    run_git(root, "worktree", "add", "-q", "-b", "feat/asking", str(wt), "origin/main")
    ids = [_ask(wt, t, f"{t}, only on this branch?", ["Yes: go", "No: wait"])["id"] for t in titles]
    decisions.write_view(wt, "demo")
    run_git(wt, "add", "-A")
    run_git(wt, "commit", "-qm", "ask")
    return wt, ids


def _branch_log(bare, branch):
    p = subprocess.run(["git", "--git-dir", str(bare), "log", branch, "--format=%s"], capture_output=True, text=True,
                       timeout=60)
    return p.stdout if p.returncode == 0 else ""


def test_captured_records_in_the_asking_branch_when_only_it_holds_the_ddrs(origin, monkeypatch, brain_home,
                                                                           tmp_path):
    """A session asked in its own worktree, its DDR not on main yet: --captured records it on that branch (committed,
    pushed: its own PR carries it), never in a fresh worktree from main where the DDR does not exist; a dirty
    checkout is refused; the branch tracking main never pushes the answers to main."""
    root, bare = origin
    wt, (new,) = _asking(root, tmp_path, "Asked here")
    run_git(wt, "branch", "-q", "--set-upstream-to", "origin/main")   # as a worktree forked from origin/main may be
    calls = []
    monkeypatch.setattr(answers, "gh", _fake_gh(calls, [True]))
    monkeypatch.setattr(answers, "refresh", _refresh)
    _cap(new, "2026-11-02T10:00:00Z", choices=["Yes"])
    (c,) = answers.unrecorded("s-1")
    top, branch = answers.session_branch(root, wt / "records", "main")
    assert top.resolve() == wt.resolve() and branch == "feat/asking"
    assert answers.session_branch(root, root, "main") is None   # the main checkout, on main: the default flow
    (wt / "scratch.txt").write_text("work in progress", encoding="utf-8")
    with pytest.raises(answers.AnswersError, match="holds uncommitted changes: commit them first"):
        answers.record_captured(_project(root), [c], owner="Ada", wait=0, at=AT, here=wt)
    (wt / "scratch.txt").unlink()
    out = answers.record_captured(_project(root), [c], owner="Ada", wait=0, at=AT, here=wt)
    assert out["in_branch"]["branch"] == "feat/asking" and out["in_branch"]["pushed"] and out["recorded"] == [new]
    assert out["pr"] == "" and out["in_pr"] == [] and out["errors"] == []
    assert calls == []   # no PR of its own, no merge: the branch's PR carries the answers
    assert yaml.safe_load((wt / "records" / "ddr" / f"{new}.yaml").read_text(encoding="utf-8"))["answer"][
        "choices"] == ["Yes"]
    assert "Ada's answers: H (question tool, captured, in branch)" in _branch_log(bare, "feat/asking")
    assert "in branch" not in _branch_log(bare, "main")   # its upstream was main: pushed under its own name
    assert not (root / ".claude" / "worktrees").exists() or not any((root / ".claude" / "worktrees").iterdir())
    assert answers.unrecorded("s-1") == [] and answers.read(answers.RECORDED)[-1]["branch"] == "feat/asking"
    assert run_git(wt, "show", "--name-only", "--format=", "HEAD").split() == [f"records/ddr/{new}.yaml"]
    assert "notes/decision_queue.md" in run_git(wt, "status", "--porcelain")   # refreshed, left out of the commit
    answers._refuse_dirty(wt, "feat/asking")   # a view the refresh left is no change of the session's own
    run_git(wt, "mv", f"records/ddr/{new}.yaml", "records/ddr/renamed.yaml")   # a rename: both its paths read
    with pytest.raises(answers.AnswersError, match="holds uncommitted changes"):
        answers._refuse_dirty(wt, "feat/asking")


def test_captured_stays_recorded_when_the_views_writer_breaks(origin, monkeypatch, brain_home):
    """The answers' PR merged, then brain views --pr raises: the answers stay recorded, the failure said."""
    root, bare = origin
    (b,) = _batches(root)
    lone = next(q for q in b["questions"] if q["header"] == "Lone")
    _hook(b["questions"], {lone["question"]: "Yes (Recommandé)"})
    monkeypatch.setattr(answers, "gh", _fake_gh([], [True]))
    monkeypatch.setattr(answers, "refresh", _refresh)

    def broken(root):
        raise OSError("no room left for the views worktree")
    monkeypatch.setattr(answers, "land_views", broken)
    out = answers.record_captured(_project(root), answers.unrecorded("s-1", "demo"), owner="Ada", session="s-1",
                                  wait=0, at=AT)
    assert out["merged"] and out["views"]["ok"] is False and "no room left" in out["views"]["detail"]
    assert "views: failed (OSError: no room left" in " ".join(out["log"])


def test_a_mixed_batch_goes_where_each_ddr_lives_in_one_run(origin, monkeypatch, capsys, brain_home, tmp_path):
    """Review findings 1, 2, 7, 8: from the asking worktree (the CLI's own cwd), a DDR only the branch holds is
    committed on it; a DDR main holds takes the PR from main, judged on main's copy: one answered there meanwhile is
    left (the branch's copy, still pending, never written), one main got after the fork (the branch lacks it) is
    recorded; the dry run says where each goes; one run, one output."""
    root, bare = origin
    wt, (new,) = _asking(root, tmp_path, "Asked here")
    other = tmp_path / "other"   # main moves after the fork: Lone answered by hand, a Late decision asked
    subprocess.run(["git", "clone", "-q", str(bare), str(other)], check=True, timeout=60)
    decisions.answer(other, "lone", ["No"], at=AT, by="Ada")
    late = _ask(other, "Late", "Late question?", ["Yes: go", "No: wait"])["id"]
    decisions.write_view(other, "demo")
    run_git(other, "add", "-A")
    run_git(other, "commit", "-qm", "main moved")
    run_git(other, "push", "-q", "origin", "main")
    for n, ddr in enumerate((new, LONE, PLAT, late)):
        _cap(ddr, f"2026-11-02T1{n}:00:00Z", n=n, choices=["Yes"] if ddr != PLAT else [LONG])
    calls = []
    monkeypatch.setattr(answers, "gh", _fake_gh(calls, [True]))
    monkeypatch.setattr(answers, "refresh", _refresh)
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "s-1")
    monkeypatch.chdir(wt)
    base = ["--project", "demo", "decision", "answer", "--captured"]
    assert cli.main(base + ["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert f"  {new}: committed on feat/asking, the branch that asked it" in out
    assert f"  {PLAT}: in one PR from main" in out and f"  {late}: in one PR from main" in out
    assert f"  {LONE}: in one PR from main" in out and calls == []
    assert cli.main(base) == 0
    out = capsys.readouterr().out
    assert "recorded 2 answer(s) on claude/answers-" in out and "merged" in out
    assert f"recorded 1 answer(s) on feat/asking, the branch that asked them (its own PR carries them): {new}" in out
    assert f"not pending, left: {LONE} (answered)" in out
    assert [c[:2] for c in calls] == [["pr", "create"], ["pr", "merge"]]
    assert yaml.safe_load(_main(bare, f"records/ddr/{PLAT}.yaml"))["answer"]["choices"] == [LONG]
    assert yaml.safe_load(_main(bare, f"records/ddr/{late}.yaml"))["answer"]["choices"] == ["Yes"]
    assert yaml.safe_load(_main(bare, f"records/ddr/{LONE}.yaml"))["answer"]["choices"] == ["No"]   # untouched
    assert "in branch" in _branch_log(bare, "feat/asking")
    assert _status(wt, LONE)["status"] == "pending" and _status(wt, PLAT)["status"] == "pending"   # main's part
    assert _status(wt, new)["status"] == "answered"
    assert [c["ddr"] for c in answers.unrecorded("s-1")] == [LONE]   # left, not recorded: --again replaces it


def test_a_failure_in_the_asking_checkout_puts_it_back_as_it_was(origin, monkeypatch, brain_home, tmp_path):
    """Review finding 3: the second answer raises once the first is written (a choice no option has), or the refresh
    fails: the checkout is put back exactly (its ignored files untouched), nothing is marked recorded, a rerun
    records; with the PR's part recorded first, the failure is the result's error, not a raise."""
    root, bare = origin
    wt, (one, two) = _asking(root, tmp_path, "First here", "Second here")
    (wt / ".claude").mkdir()
    (wt / ".claude" / "mine.txt").write_text("the session's own", encoding="utf-8")   # ignored, there before
    head = run_git(wt, "rev-parse", "HEAD").strip()
    _cap(one, "2026-11-02T10:00:00Z", choices=["Yes"])
    bad = _cap(two, "2026-11-02T11:00:00Z", n=1, choices=["Nope"])
    monkeypatch.setattr(answers, "gh", _fake_gh([], [True]))
    monkeypatch.setattr(answers, "refresh", _refresh)

    def back_as_it_was():
        assert run_git(wt, "status", "--porcelain") == "" and run_git(wt, "rev-parse", "HEAD").strip() == head
        assert _status(wt, one)["status"] == "pending" and (wt / ".claude" / "mine.txt").is_file()
        assert answers.read(answers.RECORDED) == []

    with pytest.raises(answers.AnswersError, match="nothing recorded on feat/asking: .*put back as it was"):
        answers.record_captured(_project(root), answers.unrecorded("s-1"), owner="Ada", wait=0, at=AT, here=wt)
    back_as_it_was()
    answers._append(answers.RECORDED, [{"v": 1, "id": bad["id"], "at": AT, "ddr": two, "pr": "", "retired": "test"}])
    with monkeypatch.context() as m:
        m.setattr(answers, "refresh", lambda w: 1 if Path(w).resolve() == wt.resolve() else _refresh(w))
        _cap(PLAT, "2026-11-02T12:00:00Z", n=2, choices=[LONG])
        out = answers.record_captured(_project(root), answers.unrecorded("s-1"), owner="Ada", wait=0, at=AT, here=wt)
    assert out["in_pr"] == [PLAT] and out["in_branch"] == {}
    (err,) = out["errors"]
    assert err.startswith("nothing recorded on feat/asking: brain refresh failed in ") and "put back as it was" in err
    assert run_git(wt, "status", "--porcelain") == "" and _status(wt, one)["status"] == "pending"
    assert [c["ddr"] for c in answers.unrecorded("s-1")] == [one]   # a rerun records it
    out = answers.record_captured(_project(root), answers.unrecorded("s-1"), owner="Ada", wait=0, at=AT, here=wt)
    assert out["in_branch"]["recorded"] == [one] and out["errors"] == []


def test_a_failed_push_of_the_asking_branch_exits_non_zero(origin, monkeypatch, capsys, brain_home, tmp_path):
    """Review finding 5: the remote branch moved (not a fast-forward): the commit is kept, git's message printed,
    exit 1."""
    root, bare = origin
    wt, (new,) = _asking(root, tmp_path, "Asked here")
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(bare), str(other)], check=True, timeout=60)
    (other / "elsewhere.txt").write_text("x", encoding="utf-8")
    run_git(other, "add", "-A")
    run_git(other, "commit", "-qm", "the remote branch moved")
    run_git(other, "push", "-q", "origin", "HEAD:refs/heads/feat/asking")
    _cap(new, "2026-11-02T10:00:00Z", choices=["Yes"])
    monkeypatch.setattr(answers, "gh", _fake_gh([], [True]))
    monkeypatch.setattr(answers, "refresh", _refresh)
    monkeypatch.chdir(wt)
    assert cli.main(["--project", "demo", "decision", "answer", "--captured"]) == 1
    cap = capsys.readouterr()
    assert "recorded 1 answer(s) on feat/asking" in cap.out and "the hooks announce" not in cap.out
    assert "brain: not pushed: " in cap.err and "push it yourself" in cap.err
    assert "in branch" in run_git(wt, "log", "-1", "--format=%s") and "in branch" not in _branch_log(bare,
                                                                                                    "feat/asking")


def test_the_asking_branch_is_pushed_to_its_upstream_of_another_name(origin, monkeypatch, brain_home, tmp_path):
    """Review finding 4: local feat/asking tracks origin/claude/feat-asking (its PR's head): the answers go there,
    no origin/feat/asking is made."""
    root, bare = origin
    wt, (new,) = _asking(root, tmp_path, "Asked here")
    run_git(wt, "push", "-q", "-u", "origin", "feat/asking:claude/feat-asking")
    _cap(new, "2026-11-02T10:00:00Z", choices=["Yes"])
    monkeypatch.setattr(answers, "gh", _fake_gh([], [True]))
    monkeypatch.setattr(answers, "refresh", _refresh)
    out = answers.record_captured(_project(root), answers.unrecorded("s-1"), owner="Ada", wait=0, at=AT, here=wt)
    assert out["in_branch"]["pushed"] and "in branch" in _branch_log(bare, "claude/feat-asking")
    assert _branch_log(bare, "feat/asking") == ""


# --- brain decision answer by hand: --dry-run writes nothing, the capture it answers is marked recorded ---

def _ddr_files(root):
    return {f.name: f.read_bytes() for f in (root / records.RECORDS_DIR / "ddr").glob("*.yaml")}


def test_answer_dry_run_prints_the_ddr_and_writes_nothing(registry, capsys, brain_home):
    """wi-brain-decision-answer-dry-run: the flag reached ask and --captured only; ID CHOICE and --batch wrote."""
    root = registry
    before, view = _ddr_files(root), (root / decisions.VIEW).exists()
    base = ["--project", "demo", "decision", "answer"]
    assert cli.main(base + ["lone", "Yes", "--notes", "maybe", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert f"dry run: would answer {LONE}: Yes" in out and "nothing written" in out
    assert "status: answered" in out and "notes: maybe" in out   # the DDR as it would be written
    assert cli.main(base + ["--batch", '{"lone": "No", "hosts": ["Alpha", "Delta"]}', "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "dry run: would answer 2 decision(s)" in out and "nothing written" in out
    assert cli.main(base + ["lone", "Maybe", "--dry-run"]) == 1   # its checks still run
    assert "not one of the options" in capsys.readouterr().err
    assert _ddr_files(root) == before and (root / decisions.VIEW).exists() == view
    assert _status(root, "lone")["status"] == "pending" and not _ledger(brain_home, "answer-recorded")


def test_an_answer_by_hand_marks_its_capture_recorded(registry, capsys, brain_home):
    """wi-brain-answer-marks-capture-recorded: a captured answer recorded by hand stayed unrecorded, and --captured
    proposed it again (and would write it from main while the hand answer waited on a branch)."""
    root = registry
    (b,) = _batches(root)
    by_header = {q["header"]: q for q in b["questions"]}
    _hook(b["questions"], {by_header["Lone"]["question"]: "Yes (Recommandé)",
                           by_header["Hosts"]["question"]: ["Alpha (Recommandé)"],
                           by_header["PLAT-5"]["question"]: f"{LONG} (Recommandé)"})
    assert len(answers.unrecorded("s-1")) == 3
    base = ["--project", "demo", "decision", "answer"]
    assert cli.main(base + ["lone", "Yes"]) == 0   # the captured answer, recorded by hand
    assert f"capture marked recorded: {LONE}" in capsys.readouterr().out
    assert cli.main(base + ["--batch", '{"hosts": ["Delta"]}', "--via", "cli"]) == 0   # the owner changed it since
    assert "capture of ddr-2026-11-01-hosts retired: answered by hand" in capsys.readouterr().out
    left = answers.unrecorded("s-1")
    assert [c["ddr"] for c in left] == ["ddr-2026-11-01-plat-5-what-is-public"]
    rows = {r["ddr"]: r for r in answers.read(answers.RECORDED)}
    assert rows[LONE]["pr"] == "" and "retired" not in rows[LONE] and rows[LONE]["via"] == "cli"
    assert rows["ddr-2026-11-01-hosts"]["retired"].endswith("superseded, retired")
    assert cli.main(base + ["--captured", "--session", "s-1", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "plat-5-what-is-public" in out and LONE not in out and "hosts" not in out


def test_a_capture_later_than_the_answer_by_hand_is_left_for_captured(registry, brain_home):
    """An answer by hand dated before a capture of another answer (the owner answered again since): left."""
    root = registry
    (b,) = _batches(root)
    lone = next(q for q in b["questions"] if q["header"] == "Lone")
    _hook(b["questions"], {lone["question"]: "No"})
    ddr = decisions.answer(root, "lone", ["Yes"], at="2026-11-01T09:30:00Z", by="Ada")
    assert answers.settle("demo", [ddr]) == [] and [c["ddr"] for c in answers.unrecorded("s-1")] == [LONE]
    same = decisions.answer(root, "lone", ["No"], at="2026-11-01T09:40:00Z", by="Ada", again=True)
    (row,) = answers.settle("demo", [same])   # the same answer: recorded whatever its time
    assert "retired" not in row and answers.unrecorded("s-1") == []
    assert answers.settle("other", [same]) == [] and answers.settle("demo", []) == []


# --- wi-brain-captured-no-merge-scope: the commit holds the DDRs it answered alone; two refusals before it ---

HOOKS, CONTRACT = "plugins/demo-core/hooks/hooks.json", "plugins/demo-core/hooks/contract.txt"
CARRIED = "notes/graph/edges/_generated_settings.yaml"   # a view a branch carries as data (brain.views.CARRIED)
REWRITTEN = (HOOKS, CONTRACT, CARRIED)


@pytest.fixture
def rendered(origin):
    """origin, main holding rendered plugin files and a carried generated file, as a personal brain's does."""
    root, bare = origin
    for rel in REWRITTEN:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text("as main has it\n", encoding="utf-8", newline="\n")
    run_git(root, "add", "-A")
    run_git(root, "commit", "-qm", "rendered files")
    run_git(root, "push", "-q", "origin", "main")
    return root, bare


def _rewriting(worktree):
    """A refresh that rewrites more than the views: the rendered hooks, a carried file, another DDR, a new file."""
    for rel in REWRITTEN:
        (worktree / rel).write_text("rewritten by the refresh\n", encoding="utf-8", newline="\n")
    (worktree / "plugins" / "demo-core" / "new.txt").write_text("new\n", encoding="utf-8")
    other = worktree / "records" / "ddr" / "ddr-2026-11-01-hosts.yaml"
    other.write_text(other.read_text(encoding="utf-8") + "# touched by the refresh\n", encoding="utf-8")
    return _refresh(worktree)


def _files_of(bare, ref):
    """Every file ``ref`` changes since it left main."""
    return subprocess.run(["git", "--git-dir", str(bare), "diff", "--name-only", f"main...{ref}"], check=True,
                          capture_output=True, text=True).stdout.split()


def test_captured_no_merge_commits_only_the_ddrs_it_answered(rendered, monkeypatch, brain_home):
    root, bare = rendered
    _cap(LONE, "2026-11-02T10:00:00Z", choices=["Yes"])
    _cap(PLAT, "2026-11-02T10:05:00Z", n=1, choices=[LONG])
    monkeypatch.setattr(answers, "gh", _fake_gh([], []))
    monkeypatch.setattr(answers, "refresh", _rewriting)
    out = answers.record_captured(_project(root), answers.unrecorded("s-1"), owner="Ada", merge=False, wait=0, at=AT)
    assert not out["merged"] and sorted(out["recorded"]) == sorted([LONE, PLAT])
    assert sorted(_files_of(bare, out["branch"])) == sorted(f"records/ddr/{d}.yaml" for d in (LONE, PLAT))


def test_captured_in_the_asking_branch_commits_only_its_ddr_and_leaves_no_rewrite(rendered, monkeypatch, brain_home,
                                                                                  tmp_path):
    """The refresh's other rewrites are put back: left in the asking checkout, the session's next commit would take
    them, and the next --captured would be refused for them."""
    root, bare = rendered
    wt, (new, later) = _asking(root, tmp_path, "Asked here", "Asked later")
    monkeypatch.setattr(answers, "gh", _fake_gh([], []))
    monkeypatch.setattr(answers, "refresh", _rewriting)
    for n, ddr in enumerate((new, later)):
        _cap(ddr, f"2026-11-02T1{n}:00:00Z", n=n, choices=["Yes"])
        out = answers.record_captured(_project(root), answers.unrecorded("s-1"), owner="Ada", wait=0, at=AT, here=wt)
        assert out["in_branch"]["recorded"] == [ddr] and out["errors"] == []
        assert run_git(wt, "show", "--name-only", "--format=", "HEAD").split() == [f"records/ddr/{ddr}.yaml"]
        left = [line[3:] for line in run_git(wt, "status", "--porcelain").splitlines()]
        assert left == ["notes/decision_queue.md"]   # the refreshed view alone, as before


def test_captured_retry_brings_main_and_no_rewrite(rendered, monkeypatch, brain_home, tmp_path):
    """Main moved, on a file the refresh had rewritten too: the merge is not stopped by it, main's own version is
    kept, and the branch still differs from main by its DDR alone."""
    root, bare = rendered
    _cap(LONE, "2026-11-02T10:00:00Z", choices=["Yes"])

    def main_moved():
        other = tmp_path / "other"
        subprocess.run(["git", "clone", "-q", str(bare), str(other)], check=True, timeout=60)
        (other / HOOKS).write_text("main's new hooks\n", encoding="utf-8", newline="\n")
        run_git(other, "commit", "-qam", "new hooks")
        run_git(other, "push", "-q", "origin", "main")

    calls = []
    gh = _fake_gh(calls, [False, False])
    monkeypatch.setattr(answers, "gh", lambda args, cwd: (main_moved() if args[:2] == ["pr", "merge"] and
                                                          len(calls) == 1 else None) or gh(args, cwd))
    monkeypatch.setattr(answers, "refresh", _rewriting)
    out = answers.record_captured(_project(root), answers.unrecorded("s-1"), owner="Ada", retries=1, wait=0, at=AT)
    assert not out["merged"] and any(line.startswith("merged main into ") for line in out["log"])
    assert _files_of(bare, out["branch"]) == [f"records/ddr/{LONE}.yaml"]
    assert subprocess.run(["git", "--git-dir", str(bare), "show", f"{out['branch']}:{HOOKS}"], check=True,
                          capture_output=True, text=True).stdout == "main's new hooks\n"


def test_captured_retry_stops_at_a_ddr_main_answered_meanwhile(rendered, monkeypatch, brain_home, tmp_path):
    """The one conflict the answers' branch can meet: its DDR. The merge is undone and left to a hand."""
    root, bare = rendered
    _cap(LONE, "2026-11-02T10:00:00Z", choices=["Yes"])

    def answered_by_hand():
        other = tmp_path / "other"
        subprocess.run(["git", "clone", "-q", str(bare), str(other)], check=True, timeout=60)
        decisions.answer(other, "lone", ["No"], at="2026-11-02T11:00:00Z", by="Ada")
        run_git(other, "commit", "-qam", "answered by hand")
        run_git(other, "push", "-q", "origin", "main")

    calls = []
    gh = _fake_gh(calls, [False, True])
    monkeypatch.setattr(answers, "gh", lambda args, cwd: (answered_by_hand() if args[:2] == ["pr", "merge"] else None)
                        or gh(args, cwd))
    monkeypatch.setattr(answers, "refresh", _refresh)
    with pytest.raises(answers.AnswersError, match=rf"a record conflicts with main \(records/ddr/{LONE}\.yaml\)"):
        answers.record_captured(_project(root), answers.unrecorded("s-1"), owner="Ada", wait=0, at=AT)
    (wt,) = (root / ".claude" / "worktrees").iterdir()   # kept for the hand merge, the merge undone
    assert run_git(wt, "status", "--porcelain") == "" and _status(wt, LONE)["answer"]["choices"] == ["Yes"]
    assert yaml.safe_load(_main(bare, f"records/ddr/{LONE}.yaml"))["answer"]["choices"] == ["No"]


def _nothing_recorded(root, wt, head):
    assert run_git(wt, "rev-parse", "HEAD").strip() == head and run_git(wt, "status", "--porcelain") == ""
    assert answers.read(answers.RECORDED) == []
    assert "claude/answers-" not in run_git(root, "branch", "-a")


def _removed(root, tmp_path, merged=False, rename=False):
    """(the asking worktree, the DDR it asked itself, one main held when it forked and removed or renamed since);
    ``merged``: the asking branch merged main after that."""
    gone = _ask(root, "Gone", "Removed from main later?", ["Yes: go", "No: wait"])["id"]
    run_git(root, "add", "-A")
    run_git(root, "commit", "-qm", "one more decision")
    run_git(root, "push", "-q", "origin", "main")
    wt, (new,) = _asking(root, tmp_path, "Asked here")
    f = f"records/ddr/{gone}.yaml"
    run_git(root, *(["mv", f, "records/moved.yaml"] if rename else ["rm", "-q", f]))
    run_git(root, "commit", "-qm", "main removed that decision")
    run_git(root, "push", "-q", "origin", "main")
    if merged:
        run_git(wt, "merge", "-q", "--no-edit", "origin/main")
    return wt, new, gone


def test_captured_leaves_only_the_ddr_main_removed_since_the_asking_branch_left_it(rendered, monkeypatch, brain_home,
                                                                                   tmp_path):
    """Main moves after each landing: being behind it is no reason to refuse, for the commit holds the DDRs alone. A
    DDR main removed or renamed since is one: that answer alone is not recorded, and said; the others are recorded."""
    root, _ = rendered
    wt, new, gone = _removed(root, tmp_path, rename=True)
    monkeypatch.setattr(answers, "gh", _fake_gh([], [True]))
    monkeypatch.setattr(answers, "refresh", _refresh)
    _cap(gone, "2026-11-02T10:00:00Z", choices=["Yes"])
    _cap(new, "2026-11-02T10:05:00Z", n=1, choices=["Yes"])
    _cap(LONE, "2026-11-02T10:10:00Z", n=2, choices=["Yes"])
    out = answers.record_captured(_project(root), answers.unrecorded("s-1"), owner="Ada", wait=0, at=AT, here=wt)
    assert out["in_pr"] == [LONE] and out["in_branch"]["recorded"] == [new] and out["retired"] == [gone]
    (err,) = out["errors"]
    assert f"{gone}: origin/main removed or renamed records/ddr/{gone}.yaml" in err and "git merge" not in err
    assert run_git(wt, "show", "--name-only", "--format=", "HEAD").split() == [f"records/ddr/{new}.yaml"]
    assert _status(wt, gone)["status"] == "pending" and answers.unrecorded("s-1") == []


@pytest.mark.parametrize("merged", [False, True])
def test_captured_says_a_removed_ddr_is_gone_once_then_retires_it(rendered, monkeypatch, capsys, brain_home, tmp_path,
                                                                  merged):
    """No later run could record it, whether the asking branch merged main or not: said once, exit 1, its answer kept
    in the message and in the ledger, then never proposed again. --dry-run says it and retires nothing."""
    root, _ = rendered
    wt, _, gone = _removed(root, tmp_path, merged)
    monkeypatch.setattr(answers, "gh", _fake_gh([], [True]))
    monkeypatch.setattr(answers, "refresh", _refresh)
    _cap(gone, "2026-11-02T10:00:00Z", answer="Yes, but later", choices=["Yes"], notes="after the move")
    monkeypatch.chdir(wt)
    run = ["--project", "demo", "decision", "answer", "--captured"]
    assert cli.main([*run, "--dry-run"]) == 0
    planned = capsys.readouterr().out
    assert f"{gone}: said, then retired, never recorded: main removed or renamed its DDR" in planned
    assert answers.read(answers.RECORDED) == []
    assert cli.main(run) == 1
    said = capsys.readouterr().err
    (row,) = answers.read(answers.RECORDED)
    assert row["ddr"] == gone and row["pr"] == "" and "gone, retired" in row["retired"]
    for text in (said, row["retired"]):
        assert gone in text and "Yes, but later" in text and "after the move" in text
    assert "not on main yet" not in said
    assert cli.main(run) == 0 and "no captured answer to record" in capsys.readouterr().out


@pytest.mark.parametrize("unread", ["ls-tree", "log", "the asking checkout's file", "never held"])
def test_captured_never_retires_a_ddr_it_cannot_tell_main_removed(rendered, monkeypatch, brain_home, tmp_path, unread):
    """Retired only on proof: main read, without the DDR, its history read, with it. Else it is left captured."""
    root, _ = rendered
    in_file = unread == "the asking checkout's file"
    wt, _, ddr = _removed(root, tmp_path, merged=not in_file)
    if in_file:
        (wt / "records" / "ddr" / f"{ddr}.yaml").write_text("{not yaml", encoding="utf-8")
    real = answers._git

    def git(cwd, *args, check=True):
        if args[0] == unread:
            return subprocess.CompletedProcess(args, 128, "", "fatal: cannot read")
        return real(cwd, *args, check=check)
    monkeypatch.setattr(answers, "_git", git)
    ddr = "ddr-2026-11-01-elsewhere" if unread == "never held" else ddr
    _cap(ddr, "2026-11-02T10:00:00Z", choices=["Yes"])
    with pytest.raises(answers.AnswersError, match=rf"{ddr} \(not on main yet\)"):
        answers.record_captured(_project(root), answers.unrecorded("s-1"), owner="Ada", wait=0, at=AT, here=wt)
    assert answers.read(answers.RECORDED) == [] and [c["ddr"] for c in answers.unrecorded("s-1")] == [ddr]


@pytest.mark.parametrize("run_from", ["the main checkout", "the asking branch"])
def test_captured_never_retires_a_ddr_main_still_lists(rendered, monkeypatch, brain_home, tmp_path, run_from):
    """The first look at main fails, as it does for a DDR main does not hold; the second lists the DDR: main holds it
    still, whatever its history says, and its answer is recorded by the default flow, not retired."""
    root, bare = rendered
    here = root
    if run_from == "the asking branch":   # which holds it too, as main had it before a later change
        here, _ = _asking(root, tmp_path, "Asked here")
        f = root / "records" / "ddr" / f"{LONE}.yaml"
        f.write_text(f.read_text(encoding="utf-8") + "# changed on main since\n", encoding="utf-8", newline="\n")
        run_git(root, "commit", "-qam", "main changed that decision")
        run_git(root, "push", "-q", "origin", "main")
    real = answers._git

    def git(cwd, *args, check=True):
        if args[0] == "cat-file" and args[-1].startswith("origin/"):
            return subprocess.CompletedProcess(args, 128, "", "fatal: cannot read")
        return real(cwd, *args, check=check)
    monkeypatch.setattr(answers, "_git", git)
    monkeypatch.setattr(answers, "gh", _fake_gh([], [True]))
    monkeypatch.setattr(answers, "refresh", _refresh)
    _cap(LONE, "2026-11-02T10:00:00Z", choices=["Yes"])
    out = answers.record_captured(_project(root), answers.unrecorded("s-1"), owner="Ada", wait=0, at=AT, here=here)
    assert out["in_pr"] == [LONE] and out["retired"] == [] and out["errors"] == []
    assert yaml.safe_load(_main(bare, f"records/ddr/{LONE}.yaml"))["answer"]["choices"] == ["Yes"]


@pytest.mark.parametrize("stop", ["dirty checkout", "no PR"])
def test_captured_retires_no_removed_ddr_in_a_run_that_did_not_say_it(rendered, monkeypatch, brain_home, tmp_path,
                                                                      stop):
    """A run stopped for another reason says that reason alone: the removed DDR is left for the run that says it."""
    root, _ = rendered
    wt, new, gone = _removed(root, tmp_path)
    if stop == "dirty checkout":
        (wt / "mine.txt").write_text("work in progress", encoding="utf-8")
    monkeypatch.setattr(answers, "gh", lambda args, cwd: subprocess.CompletedProcess(args, 1, "", "no network"))
    monkeypatch.setattr(answers, "refresh", _refresh)
    _cap(gone, "2026-11-02T10:00:00Z", choices=["Yes"])
    _cap(new if stop == "dirty checkout" else LONE, "2026-11-02T10:05:00Z", n=1, choices=["Yes"])
    with pytest.raises(answers.AnswersError, match="uncommitted changes|gh pr create: no network") as exc:
        answers.record_captured(_project(root), answers.unrecorded("s-1"), owner="Ada", wait=0, at=AT, here=wt)
    assert gone not in str(exc.value) and answers.read(answers.RECORDED) == []
    assert gone in {c["ddr"] for c in answers.unrecorded("s-1")}


@pytest.mark.parametrize("asked_on", ["main", "branch"])
@pytest.mark.parametrize("tree, personal", [("v9.9.9", "v1.2.3"), ("v1.2.3", "")])
def test_captured_refuses_an_engine_off_the_pin_its_refresh_checks(rendered, monkeypatch, brain_home, tmp_path,
                                                                   asked_on, tree, personal):
    """The pin is the one the refresh will check, read the same way ($BRAIN_PERSONAL's checkout when it is set, which
    may not have pulled a new pin, else the tree the answers go to): read elsewhere, no engine might pass both. The
    refusal names the file and the ways out; the refresh never runs."""
    from brain import skew
    root, _ = rendered
    (root / "config.json").write_text(json.dumps({"v": 1, "engine": {"pin": tree}}), encoding="utf-8")
    run_git(root, "add", "-A")
    run_git(root, "commit", "-qm", f"engine pinned at {tree}")
    run_git(root, "push", "-q", "origin", "main")
    monkeypatch.delenv("BRAIN_CONFIG", raising=False)
    if personal:
        (tmp_path / "personal").mkdir()
        (tmp_path / "personal" / "config.json").write_text(json.dumps({"v": 1, "engine": {"pin": personal}}),
                                                           encoding="utf-8")
        monkeypatch.setenv("BRAIN_PERSONAL", str(tmp_path / "personal"))
    wt, (new,) = _asking(root, tmp_path, "Asked here")
    head = run_git(wt, "rev-parse", "HEAD").strip()
    _cap(new if asked_on == "branch" else LONE, "2026-11-02T10:00:00Z", choices=["Yes"])
    _cap(PLAT, "2026-11-02T10:05:00Z", n=1, answer=PLACEHOLDER, other=PLACEHOLDER)   # refused: not retired either
    refreshed = []
    monkeypatch.setattr(answers, "gh", _fake_gh([], [True]))
    monkeypatch.setattr(answers, "refresh", lambda w: refreshed.append(w) or _refresh(w))
    monkeypatch.setattr(skew, "running", lambda: [skew.Engine("brain", "1.2.4", "v1.2.4")])
    with pytest.raises(answers.AnswersError, match=r"brain 1\.2\.4 is ahead of the pin v1\.2\.3") as exc:
        answers.record_captured(_project(root), answers.unrecorded("s-1"), owner="Ada", wait=0, at=AT, here=wt)
    said = str(exc.value)
    assert "pull the checkout that holds it" in said and "run the pinned engine" in said
    assert (str(tmp_path / "personal") in said) == bool(personal) and refreshed == []
    _nothing_recorded(root, wt, head)
    monkeypatch.setattr(skew, "running", lambda: [skew.Engine("brain", "1.2.3", "v1.2.3")])
    out = answers.record_captured(_project(root), answers.unrecorded("s-1"), owner="Ada", wait=0, at=AT, here=wt)
    assert len(out["recorded"]) == 1 and out["errors"] == []
    assert out["retired"] == [PLAT] and not answers.unrecorded("s-1")   # retired once, by the run that records


def test_the_mark_of_a_description_names_the_recommended_option():
    def rec(*notes, labels=("A", "B")):
        q = {"question": "Which?", "header": "Pick", "options": [{"label": x, "description": d} if d else {"label": x}
                                                                 for x, d in zip(labels, notes)]}
        ddr = capture.ddr_from_question(q, None, AT, {})
        return ddr["recommendation"]["option"], [o["label"] for o in ddr["options"]]
    assert rec("slow", "(Recommandé) quick") == ("B", ["B", "A"])
    assert rec("slow", "quick (Recommended).") == ("B", ["B", "A"])
    assert rec("(Recommandé) slow", "quick (Recommandé)") == (None, ["A", "B"])   # two: no single one is meant
    assert rec("not the (recommended) one", "quick") == (None, ["A", "B"])        # prose
    assert rec("(Recommandé) slow", "", labels=("A", "B (Recommandé)")) == ("B", ["B", "A"])   # the label wins
