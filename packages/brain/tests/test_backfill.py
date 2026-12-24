import json
import os
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml
from conftest import git_init, run_git
from test_actions import slow_git

from brain import actions, backfill, cli, records

SID = "aaaabbbb-1111-2222-3333-444455556666"
LIVE = "ccccdddd-1111-2222-3333-444455556666"
NOW = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)


def _root(store):
    return store.parents[1]


def _call(session, tuid, command, cwd, t_use, t_result, stdout="", agent=""):
    use = {"type": "assistant", "sessionId": session, "timestamp": t_use, "cwd": cwd, "gitBranch": "main",
           "version": "2.1.320", "entrypoint": "cli", "isSidechain": bool(agent),
           "message": {"id": f"msg_{tuid}", "model": "claude-opus-5-5", "role": "assistant",
                       "content": [{"type": "tool_use", "id": tuid, "name": "Bash", "input": {"command": command}}],
                       "usage": {"input_tokens": 1, "output_tokens": 10}}}
    result = {"type": "user", "sessionId": session, "timestamp": t_result, "cwd": cwd, "gitBranch": "main",
              "isSidechain": bool(agent),
              "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tuid, "content": "ok"}]},
              "toolUseResult": {"stdout": stdout, "stderr": ""}}
    return "".join(json.dumps(r) + "\n" for r in (use, result))


def _old(path, when="2026-10-30T11:00:00"):
    t = datetime.fromisoformat(when).replace(tzinfo=timezone.utc).timestamp()
    os.utime(path, (t, t))


@pytest.fixture
def machine(tmp_path, monkeypatch, brain_home, fixture_transcript):
    """Transcripts and a ledger: one finished session with a subagent, one live session."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "no-registry.yaml"))
    proj = tmp_path / "claude" / "projects" / "E--work"
    proj.mkdir(parents=True)
    main = proj / f"{SID}.jsonl"
    shutil.copy(fixture_transcript, main)
    _old(main)
    sub = proj / SID / "subagents" / "agent-a1.jsonl"
    sub.parent.mkdir(parents=True)
    sub.write_text(_call(SID, "toolu_sub1", "gh pr create --fill", "/work/brain", "2026-10-30T10:05:00Z",
                         "2026-10-30T10:05:09Z", "https://github.com/RoJLD/brain-test/pull/8\n", agent="a1"),
                   encoding="utf-8")
    (sub.parent / "agent-a1.meta.json").write_text('{"agentType": "general-purpose"}', encoding="utf-8")
    (sub.parent / "workflows" / "wf_1").mkdir(parents=True)
    (sub.parent / "workflows" / "wf_1" / "journal.jsonl").write_text('{"x": 1}\n', encoding="utf-8")
    live = proj / f"{LIVE}.jsonl"
    live.write_text(_call(LIVE, "toolu_live1", "gh pr merge 9 --repo RoJLD/brain-test --merge", "/work/brain",
                          "2026-11-01T11:30:00Z", "2026-11-01T11:30:05Z"), encoding="utf-8")
    _old(live, "2026-11-01T11:30:05")
    ledger = brain_home / "ledger"
    ledger.mkdir(parents=True)
    hook_push = {"v": 1, "id": "ar-2026-10-30-push-brain-test-feat-0123456789", "kind": "push",
                 "at": "2026-10-30T10:01:00Z", "repo": "RoJLD/brain-test", "branch": "feat", "sha": "0123456789",
                 "session": {"id": SID, "tool": "claude-code"}, "source": "hook", "tool_use_id": "toolu_push1"}
    scratch = {"v": 1, "id": "ar-2026-10-30-commit-scratch-abcdef0123", "kind": "commit", "at": "2026-10-30T10:02:00Z",
               "repo": "scratch", "sha": "abcdef0123", "subject": "test only",
               "session": {"id": SID, "tool": "claude-code"}, "source": "hook", "tool_use_id": "toolu_scratch"}
    (ledger / "ar-2026-10.jsonl").write_text(json.dumps(hook_push) + "\n" + json.dumps(scratch) + "\n",
                                             encoding="utf-8")
    (ledger / "ddr-2026-10.jsonl").write_text(json.dumps({"id": "ddr-2026-10-30-which", "asked": {"by": SID}}) + "\n",
                                              encoding="utf-8")
    (ledger / "events-2026-10.jsonl").write_text(
        json.dumps({"at": "2026-10-30T10:30:00Z", "event": "session_end", "session_id": SID, "reason": "clear"})
        + "\n", encoding="utf-8")
    return proj


def test_backfill_writes_once(store, machine):
    root = _root(store)
    report = backfill.run(root, now=NOW)
    assert report["2026-10"]["sr"] == 1 and report["2026-11"]["sr-live"] == 1
    # the hook's push (keyed by its SHA) stands for the transcript's push of the same tool call
    assert report["2026-10"]["ar-push"] == 1 and report["2026-10"]["ar-known"] == 1
    assert report["2026-10"]["ar-pr"] == 2 and report["2026-11"]["ar-pr"] == 1
    assert report["2026-10"]["ar-unpublished"] == 1  # a commit in a scratch repo (no PR, not registered)
    ars = {a["id"]: a for _, a in records.load(root)["ar"]}
    assert not [a for a in ars.values() if a.get("repo") == "scratch"]
    assert "ar-2026-10-30-push-brain-test-feat-0123456789" in ars
    (sub_pr,) = [a for a in ars.values() if a.get("pr", {}).get("number") == 8]
    assert sub_pr["session"]["agent"] == "general-purpose" and sub_pr["session"]["id"] == SID
    sr = yaml.safe_load((root / "records" / "sr" / "2026-10" / "sr-2026-10-30-aaaabbbb.yaml").read_text("utf-8"))
    assert sr["status"] == "closed" and sr["end_reason"] == "clear" and sr["ddrs"] == ["ddr-2026-10-30-which"]
    assert sr["subagents"]["count"] == 1  # the workflow's journal.jsonl is not a transcript
    assert sorted(sr["actions"]) == sorted(a["id"] for a in ars.values() if a["session"]["id"] == SID)
    assert not list((root / "records" / "sr").glob("2026-11/*"))  # the live session waits
    before = {p: p.read_bytes() for p in (root / "records").rglob("*") if p.is_file()}
    again = backfill.run(root, now=NOW)
    assert {p: p.read_bytes() for p in (root / "records").rglob("*") if p.is_file()} == before
    assert sum(sum(backfill._written(c).values()) for c in again.values()) == 0
    assert again["2026-10"]["sr-kept"] == 1 and "sr" not in again["2026-10"]
    assert records.check(root) == ([], [])


def test_backfill_update_keeps_what_was_written_by_hand(store, machine, capsys):
    root = _root(store)
    backfill.run(root, now=NOW, ledger=False)
    f = root / "records" / "sr" / "2026-10" / "sr-2026-10-30-aaaabbbb.yaml"
    sr = yaml.safe_load(f.read_text("utf-8"))
    sr.update(summary="Built the thing, by hand", end="2026-10-30T10:10:00.000Z", actions=["ar-2026-10-29-pr-x-1-created"])
    records.write(root, "sr", sr, replace=True)
    assert backfill.run(root, now=NOW, ledger=False)["2026-10"]["sr-stale"] == 1
    assert cli.main(["--root", str(root), "record", "backfill", "--update", "--no-ledger", "--quiet-hours", "0"]) == 0
    assert "1 updated" in capsys.readouterr().out
    new = yaml.safe_load(f.read_text("utf-8"))
    assert new["summary"] == "Built the thing, by hand" and new["end"] == "2026-10-30T10:22:00.000Z"
    assert "ar-2026-10-29-pr-x-1-created" in new["actions"] and len(new["actions"]) > 1


def test_backfill_dry_run_and_window(store, machine, capsys):
    root = _root(store)
    assert cli.main(["--root", str(root), "record", "backfill", "--dry-run", "--until", "2026-11-01"]) == 0
    out = capsys.readouterr().out
    assert "2026-10: 1 SR written" in out and "dry run: would write 1 SR" in out
    assert not (root / "records").exists() or not list((root / "records").rglob("*.*"))
    report = backfill.run(root, since="2026-11-01", now=NOW)
    assert "2026-10" not in report and report["2026-11"]["sr-live"] == 1


def test_backfill_keeps_a_newer_brains_data(store, machine):
    """wi-brain-tolerant-reader: an update keeps a newer brain's SR fields; a newer SR is never replaced, and an AR id
    a newer brain wrote is not appended again (its line is skipped by the reader, not by the dedup)."""
    root = _root(store)
    backfill.run(root, now=NOW, ledger=False)
    f = root / "records" / "sr" / "2026-10" / "sr-2026-10-30-aaaabbbb.yaml"
    sr = yaml.safe_load(f.read_text("utf-8"))
    f.write_text(yaml.safe_dump({**sr, "end": "2026-10-30T10:10:00.000Z", "energy_wh": 1.5}), encoding="utf-8")
    assert backfill.run(root, now=NOW, ledger=False, update=True)["2026-10"]["sr-updated"] == 1
    new = yaml.safe_load(f.read_text("utf-8"))
    assert new["energy_wh"] == 1.5 and new["end"] == "2026-10-30T10:22:00.000Z"
    f.write_text(yaml.safe_dump({**new, "v": 2}), encoding="utf-8")
    before = f.read_bytes()
    assert backfill.run(root, now=NOW, ledger=False, update=True)["2026-10"]["sr-refused"] == 1
    assert f.read_bytes() == before
    ar_file = sorted((root / "records" / "ar").glob("*.jsonl"))[0]
    lines = ar_file.read_text("utf-8").splitlines()
    ar_file.write_text("\n".join([lines[0].replace('"v":1', '"v":2', 1)] + lines[1:]) + "\n", encoding="utf-8")
    backfill.run(root, now=NOW, ledger=False)
    assert len(ar_file.read_text("utf-8").splitlines()) == len(lines)


def _late_machine(git_repo, machine, monkeypatch):
    """A quiet session that made a commit changing wi-a in a repo with a pull request; its SID and the commit's SHA."""
    sid = "eeeeffff-1111-2222-3333-444455556666"
    run_git(git_repo, "remote", "add", "origin", "https://github.com/RoJLD/demo.git")
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-10-30T10:00:05Z")
    work = git_repo / "notes" / "graph" / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8").replace("priority: P1", "priority: P0"), encoding="utf-8")
    run_git(git_repo, "commit", "-qam", "Raise it")
    t = machine / f"{sid}.jsonl"
    t.write_text(_call(sid, "toolu_l1", "git commit -qam 'Raise it'", str(git_repo), "2026-10-30T10:00:00Z",
                       "2026-10-30T10:00:10Z")
                 + _call(sid, "toolu_l2", "gh pr create --fill", str(git_repo), "2026-10-30T10:01:00Z",
                         "2026-10-30T10:01:05Z", "https://github.com/RoJLD/demo/pull/3\n"), encoding="utf-8")
    _old(t)
    return sid, run_git(git_repo, "rev-parse", "HEAD").strip()


def test_a_slow_git_is_reported_and_leaves_its_session_to_the_next_run(store, machine, git_repo, monkeypatch):
    """wi-brain-actions-git-timeout: a lookup that does not end in time neither drops the commit without a word nor
    closes its session's SR without it; the next run records both, whole."""
    root = _root(store)
    sid, sha = _late_machine(git_repo, machine, monkeypatch)
    needs = {"show": 500}
    slow_git(monkeypatch, needs)
    report = backfill.run(root, now=NOW)
    assert not [a for _, a in records.load(root)["ar"] if a["kind"] == "commit"]
    assert report["2026-10"]["ar-late"] == 1 and report["2026-10"]["sr-late"] == 1
    assert report["2026-10"]["sr"] == 1   # the other quiet session's
    assert not {"commit", "late"} & set(backfill._written(report["2026-10"]))
    text = backfill.format_report(report)
    assert "2026-10: 1 SR written" in text and "1 action(s) and 1 session(s) left to the next run" in text
    assert "git too slow: " in text and "git show in " in text and "run it again" in text
    needs["show"] = 8   # a loaded machine, over the 5 s default
    report = backfill.run(root, now=NOW)
    assert report["2026-10"]["ar-commit"] == 1 and report["2026-10"]["sr"] == 1 and report.late == []
    assert "too slow" not in backfill.format_report(report)
    (commit,) = [a for _, a in records.load(root)["ar"] if a["kind"] == "commit"]
    assert commit["sha"] == sha and commit["items"] == ["wi-a"]
    (sr,) = [s for _, s in records.load(root)["sr"] if s["session_id"] == sid]
    assert commit["id"] in sr["actions"] and sr["items"] == ["wi-a"]
    assert records.check(root) == ([], [])


def test_a_known_repo_whose_name_is_late_makes_no_action_unpublished(store, machine, git_repo, monkeypatch, tmp_path):
    root = _root(store)
    _late_machine(git_repo, machine, monkeypatch)
    reg = tmp_path / "registry.yaml"
    reg.write_text(f"demo: {{root: {git_repo.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    needs = {"remote": 500}
    slow_git(monkeypatch, needs)
    report = backfill.run(root, now=NOW)
    assert report["2026-10"]["ar-unpublished"] == 0   # the scratch repo's commit: the late one could be it
    assert report["2026-10"]["ar-late"] == 2 and report["2026-10"]["sr-late"] == 2
    needs.clear()
    report = backfill.run(root, now=NOW)
    assert report["2026-10"]["ar-unpublished"] == 1 and report["2026-10"]["ar-commit"] == 1
    assert report["2026-10"]["sr"] == 2 and "ar-late" not in report["2026-10"]


def test_a_known_repo_too_slow_to_resolve_is_still_searched(store, machine, git_repo, monkeypatch, tmp_path):
    reg = tmp_path / "registry.yaml"
    reg.write_text(f"demo: {{root: {git_repo.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    slow_git(monkeypatch, {"rev-parse": 500})
    with actions.waiting(each=1):
        assert git_repo in backfill.known_repos(_root(store))


@pytest.mark.parametrize("update", [False, True])
def test_a_repo_that_never_answers_does_not_hold_a_session_for_good(store, machine, git_repo, monkeypatch, update):
    root = _root(store)
    sid, _ = _late_machine(git_repo, machine, monkeypatch)
    needs = {"show": 500}
    slow_git(monkeypatch, needs)
    assert backfill.run(root, now=NOW)["2026-10"]["sr-late"] == 1
    later = NOW + timedelta(days=backfill.LATE_DAYS)
    report = backfill.run(root, now=later)
    assert report["2026-10"]["sr"] == 1 and "sr-late" not in report["2026-10"]
    assert report["2026-10"]["ar-late"] == 1   # the commit still waits, and is still said
    needs.clear()
    report = backfill.run(root, now=later, update=update)   # found at last: it joins the session's SR
    assert report["2026-10"]["ar-commit"] == 1 and report["2026-10"]["sr-updated"] == 1
    (sr,) = [s for _, s in records.load(root)["sr"] if s["session_id"] == sid]
    (commit,) = [a for _, a in records.load(root)["ar"] if a["kind"] == "commit"]
    assert commit["id"] in sr["actions"] and len(sr["actions"]) == 2 and sr["items"] == ["wi-a"]
    assert records.check(root) == ([], [])
    before = {p: p.read_bytes() for p in (root / "records").rglob("*") if p.is_file()}
    backfill.run(root, now=later)
    assert {p: p.read_bytes() for p in (root / "records").rglob("*") if p.is_file()} == before


def test_a_commit_the_hook_recorded_without_items_is_completed(store, machine, git_repo, monkeypatch, tmp_path,
                                                               brain_home):
    """The hook alone saw it (its message in a file, its branch deleted since) while git was too slow for its items."""
    root = _root(store)
    reg = tmp_path / "registry.yaml"
    reg.write_text(f"demo: {{root: {git_repo.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    run_git(git_repo, "remote", "add", "origin", "https://github.com/RoJLD/demo.git")
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-10-30T10:00:05Z")
    run_git(git_repo, "checkout", "-q", "-b", "gone")
    work = git_repo / "notes" / "graph" / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8").replace("priority: P1", "priority: P0"), encoding="utf-8")
    with open(git_repo / "notes" / "decisions.md", "a", encoding="utf-8") as fh:
        fh.write("\n## 2026-10-30 — Raise it (ADR)\n\nBody.\n")
    run_git(git_repo, "commit", "-qam", "Raise it")
    run_git(git_repo, "commit", "-q", "--allow-empty", "-m", "Code only")
    needs = {"show": 500}
    slow_git(monkeypatch, needs)
    meta = {"session_id": SID, "tool": "claude-code"}
    live = []
    for back in ("HEAD~1", "HEAD"):
        run_git(git_repo, "checkout", "-q", back if back == "HEAD~1" else "gone")
        live += actions.from_tool_call("git commit -qF msg.txt", git_repo, {}, meta, tool_use_id=f"toolu_{back}",
                                       now=datetime(2026, 10, 30, 10, 0, 20, tzinfo=timezone.utc))
    assert [a["subject"] for a in live] == ["Raise it", "Code only"] and not any(a.get("items") for a in live)
    run_git(git_repo, "checkout", "-q", "main")
    run_git(git_repo, "branch", "-q", "-D", "gone")
    with open(brain_home / "ledger" / "ar-2026-10.jsonl", "a", encoding="utf-8") as fh:
        fh.writelines(json.dumps(a) + "\n" for a in live)
    report = backfill.run(root, now=NOW)   # still too slow: left whole to the next run
    assert report["2026-10"]["ar-late"] == 2 and "ar-commit" not in report["2026-10"]
    needs.clear()
    report = backfill.run(root, now=NOW)
    assert report["2026-10"]["ar-commit"] == 2 and report["2026-10"]["ar-adr"] == 1
    got = {a["subject"]: a for _, a in records.load(root)["ar"] if a["kind"] == "commit"}
    assert got["Raise it"]["items"] == ["wi-a"] and got["Raise it"]["id"] == live[0]["id"]
    assert got["Raise it"]["source"] == "hook" and got["Raise it"]["tool_use_id"] == "toolu_HEAD~1"
    assert "items" not in got["Code only"] and records.check(root) == ([], [])
    before = {p: p.read_bytes() for p in (root / "records").rglob("*") if p.is_file()}
    backfill.run(root, now=NOW)
    assert {p: p.read_bytes() for p in (root / "records").rglob("*") if p.is_file()} == before


def _bare(root, git_repo, brain_home, session=SID, sha=""):
    """The AR the hook wrote without items for the repo's last commit (or ``sha``), in the ledger; the commit's SHA."""
    sha = sha or run_git(git_repo, "rev-parse", "HEAD").strip()
    ar = {"v": 1, "id": f"ar-2026-10-30-commit-demo-{sha[:10]}", "kind": "commit", "at": "2026-10-30T10:00:05Z",
          "repo": "RoJLD/demo", "sha": sha, "subject": "Raise it", "session": {"id": session, "tool": "claude-code"},
          "source": "hook", "tool_use_id": "toolu_bare"}
    with open(brain_home / "ledger" / "ar-2026-10.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(ar) + "\n")
    return sha


def _nameless(git_repo):
    """The checkout's own files do not say its repo's name for sure: git alone does."""
    run_git(git_repo, "config", "include.path", "none")


def _items(root):
    return [a.get("items") for _, a in records.load(root)["ar"] if a["kind"] == "commit"]


def test_a_bare_commit_is_read_in_the_checkout_that_holds_it(store, machine, git_repo, monkeypatch, tmp_path,
                                                             brain_home):
    """Two checkouts of one repo: the first registered lacks the commit, which says nothing of its items."""
    root = _root(store)
    old = shutil.copytree(git_repo, tmp_path / "aaa-old")
    _late_machine(git_repo, machine, monkeypatch)
    run_git(old, "remote", "add", "origin", "https://github.com/RoJLD/demo.git")
    _bare(root, git_repo, brain_home)
    reg = tmp_path / "registry.yaml"
    reg.write_text(f"old: {{root: {old.as_posix()}}}\ndemo: {{root: {git_repo.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    backfill.run(root, now=NOW)
    assert _items(root) == [["wi-a"]]


def test_a_bare_commit_of_a_repo_known_by_its_pull_request_is_completed(store, machine, git_repo, monkeypatch,
                                                                        brain_home):
    """The repo is not registered: its folder is the one a command of the transcripts ran in."""
    root = _root(store)
    _late_machine(git_repo, machine, monkeypatch)   # its transcript names the pull request, and the folder
    _bare(root, git_repo, brain_home)
    backfill.run(root, now=NOW)
    assert _items(root) == [["wi-a"]]


def test_a_bare_commit_waits_while_its_repo_has_no_name(store, machine, git_repo, monkeypatch, tmp_path, brain_home):
    root = _root(store)
    _late_machine(git_repo, machine, monkeypatch)
    _nameless(git_repo)
    _bare(root, git_repo, brain_home)
    reg = tmp_path / "registry.yaml"
    reg.write_text(f"demo: {{root: {git_repo.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    needs = {"remote": 500}
    slow_git(monkeypatch, needs)
    assert backfill.run(root, now=NOW)["2026-10"]["ar-late"] >= 1 and _items(root) == []
    needs.clear()
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "no-registry.yaml"))   # known by a command's folder alone
    needs["rev-parse"] = 500                                                   # which git is too slow to resolve
    assert backfill.run(root, now=NOW)["2026-10"]["ar-late"] >= 1 and _items(root) == []
    needs.clear()
    backfill.run(root, now=NOW)
    assert _items(root) == [["wi-a"]]


def test_a_bare_commit_waits_for_the_checkout_not_named_yet(git_repo, tmp_path):
    """Two checkouts of one repo, the one that holds the commit not named in time: the other says nothing of it."""
    sha = run_git(git_repo, "rev-parse", "HEAD").strip()
    ar = {"sha": sha, "repo": "RoJLD/demo", "session": {"id": SID}}
    other = git_init(tmp_path / "other")
    assert actions.completed(ar, [other]) == [ar]   # every checkout named: none holds it
    with pytest.raises(actions.GitTimeout, match="not all named in time"):
        actions.completed(ar, [other], sure=False)


QUIET = "99990000-1111-2222-3333-444455556666"


def _quiet_session(machine, sid=QUIET):
    """A finished session whose transcript shows no git command."""
    t = machine / f"{sid}.jsonl"
    t.write_text(_call(sid, "toolu_q1", "ls", "/work", "2026-10-30T10:00:00Z", "2026-10-30T10:00:10Z"),
                 encoding="utf-8")
    _old(t)


def _in_ledger(brain_home, git_repo, *kinds, session=QUIET):
    """Live captures of RoJLD/demo in the ledger, one of each kind."""
    sha = run_git(git_repo, "rev-parse", "HEAD").strip()
    more = {"commit": {"sha": sha, "subject": "init"}, "push": {"branch": "main", "sha": sha},
            "pr": {"pr": {"number": 3, "action": "created"}}}
    with open(brain_home / "ledger" / "ar-2026-10.jsonl", "a", encoding="utf-8") as fh:
        for kind in kinds:
            fh.write(json.dumps({
                "v": 1, "id": f"ar-2026-10-30-{kind}-demo-{sha[:10]}", "kind": kind, "at": "2026-10-30T10:00:05Z",
                "repo": "RoJLD/demo", **more[kind], "session": {"id": session, "tool": "claude-code"},
                "source": "hook", "tool_use_id": f"toolu_{kind}"}) + "\n")


def _registered(monkeypatch, tmp_path, git_repo):
    run_git(git_repo, "remote", "add", "origin", "https://github.com/RoJLD/demo.git")
    reg = tmp_path / "registry.yaml"
    reg.write_text(f"demo: {{root: {git_repo.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))


def test_a_sessions_only_action_waits_for_its_repos_name(store, machine, git_repo, monkeypatch, tmp_path, brain_home):
    """The registered repo is not named in time: its push is neither "unpublished" nor forgotten, and the session is
    not closed without it."""
    root = _root(store)
    _registered(monkeypatch, tmp_path, git_repo)
    _quiet_session(machine)
    _in_ledger(brain_home, git_repo, "push")
    needs = {"remote": 500}
    slow_git(monkeypatch, needs)
    counts = backfill.run(root, now=NOW)["2026-10"]
    assert (counts["ar-unpublished"], counts["ar-late"], counts["sr-late"]) == (0, 2, 2)   # and the scratch repo's
    assert not [s for _, s in records.load(root)["sr"]]
    needs.clear()
    counts = backfill.run(root, now=NOW)["2026-10"]
    assert (counts["ar-unpublished"], counts["ar-late"], counts["sr"]) == (1, 0, 2)
    (sr,) = [s for _, s in records.load(root)["sr"] if s["session_id"] == QUIET]
    assert sr["actions"] == [a["id"] for _, a in records.load(root)["ar"] if a.get("tool_use_id") == "toolu_push"]


def test_a_bare_commit_waits_for_a_registered_repo_not_named(store, machine, git_repo, monkeypatch, tmp_path,
                                                             brain_home):
    """Its repo is published by a pull request, and no command ran in a folder of it: only the registry knows where."""
    root = _root(store)
    _registered(monkeypatch, tmp_path, git_repo)
    _nameless(git_repo)
    _quiet_session(machine)
    _in_ledger(brain_home, git_repo, "commit", "pr")
    needs = {"remote": 500}
    slow_git(monkeypatch, needs)
    backfill.run(root, now=NOW)
    assert _items(root) == []
    needs.clear()
    backfill.run(root, now=NOW)
    assert _items(root) == [["wi-a", "wi-b"]]


def test_a_bare_commit_waits_for_a_commands_folder_not_named(store, machine, git_repo, monkeypatch, brain_home):
    """The repo is not registered: a folder a command ran in is found in time, its repo's name is not."""
    root = _root(store)
    run_git(git_repo, "remote", "add", "origin", "https://github.com/RoJLD/demo.git")
    _nameless(git_repo)
    t = machine / f"{QUIET}.jsonl"
    t.write_text(_call(QUIET, "toolu_q1", "gh pr create --fill", str(git_repo), "2026-10-30T10:00:00Z",
                       "2026-10-30T10:00:10Z", "https://github.com/RoJLD/demo/pull/3\n"), encoding="utf-8")
    _old(t)
    _in_ledger(brain_home, git_repo, "commit")
    needs = {"remote": 500}
    slow_git(monkeypatch, needs)
    backfill.run(root, now=NOW)
    assert _items(root) == []
    needs.clear()
    backfill.run(root, now=NOW)
    assert _items(root) == [["wi-a", "wi-b"]]


def test_an_update_rewrites_a_grown_session_whole_rather_than_joining_it(store, machine, git_repo, monkeypatch,
                                                                         tmp_path, brain_home):
    root = _root(store)
    _registered(monkeypatch, tmp_path, git_repo)
    _quiet_session(machine)
    later = NOW + timedelta(days=backfill.LATE_DAYS)
    backfill.run(root, now=later)
    (f,) = [f for f, s in records.load(root)["sr"] if s["session_id"] == QUIET]
    sr = yaml.safe_load(f.read_text("utf-8"))
    f.write_text(yaml.safe_dump({**sr, "end": "2026-10-30T10:00:01.000Z"}), encoding="utf-8")   # its transcript grew
    _in_ledger(brain_home, git_repo, "push")
    assert backfill.run(root, now=later, update=True)["2026-10"]["sr-updated"] == 1
    new = yaml.safe_load(f.read_text("utf-8"))
    assert new["end"] == sr["end"] and len(new["actions"]) == 1   # its numbers too, not the push alone


# --- the reviews' last findings (wi-brain-writers-review-lows)

def _late_in(monkeypatch, *late):
    """git's lookups that start as these (folder, command...)s do not end in time; the list may be changed."""
    real, late = actions.git, list(late)

    def git(d, *args, **kw):
        if any((Path(d), *args)[:len(x)] == x for x in late):
            raise actions.GitTimeout(f"git {args[0]} in {d}: no answer in 120 s")
        return real(d, *args, **kw)
    monkeypatch.setattr(actions, "git", git)
    return late


def _two_registered(git_repo, tmp_path, monkeypatch, other_url):
    """RoJLD/demo's checkout, and another registered one whose origin is ``other_url``."""
    run_git(git_repo, "remote", "add", "origin", "https://github.com/RoJLD/demo.git")
    other = git_init(tmp_path / "other")
    run_git(other, "remote", "add", "origin", other_url)
    reg = tmp_path / "registry.yaml"
    reg.write_text(f"demo: {{root: {git_repo.as_posix()}}}\nother: {{root: {other.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    return other


GONE = "0123456789" * 4   # a commit no checkout holds any more


@pytest.mark.parametrize("ran", [False, True])
def test_a_silent_repo_that_is_another_one_holds_no_commit(store, machine, git_repo, monkeypatch, tmp_path, brain_home,
                                                           ran):
    """git never answers there, its own files name it: a commit of RoJLD/demo that no checkout holds is not in that
    one, whether or not a session's command ran in it."""
    root = _root(store)
    other = _two_registered(git_repo, tmp_path, monkeypatch, "https://github.com/RoJLD/other.git")
    _quiet_session(machine)
    if ran:
        (other / "sub").mkdir()
        t = machine / "77770000-1111-2222-3333-444455556666.jsonl"
        t.write_text(_call(t.stem, "toolu_o1", "git push", str(other / "sub"), "2026-10-30T10:00:00Z",
                           "2026-10-30T10:00:10Z"), encoding="utf-8")
        _old(t)
    _bare(root, git_repo, brain_home, session=QUIET, sha=GONE)
    _late_in(monkeypatch, (other, "remote"), (other, "rev-parse"), (other / "sub", "rev-parse"))
    report = backfill.run(root, now=NOW)
    assert _items(root) == [None] and report["2026-10"]["ar-commit"] == 1
    assert [x for x in report.late if x.startswith("git remote in ")]   # the silent repo is still said
    (sr,) = [s for _, s in records.load(root)["sr"] if s["session_id"] == QUIET]
    assert sr["actions"] == [f"ar-2026-10-30-commit-demo-{GONE[:10]}"] and records.check(root) == ([], [])


@pytest.mark.parametrize("files", ["the same repo", "unsure"])
def test_a_silent_repo_that_may_be_the_commits_holds_it_at_any_age(store, machine, git_repo, monkeypatch, tmp_path,
                                                                    brain_home, files):
    root = _root(store)
    other = _two_registered(git_repo, tmp_path, monkeypatch, "https://github.com/RoJLD/demo.git")
    if files == "unsure":
        run_git(other, "config", "url.https://github.com/New/.insteadOf", "https://github.com/RoJLD/")
    _quiet_session(machine)
    _bare(root, git_repo, brain_home, session=QUIET, sha=GONE)
    late = _late_in(monkeypatch, (other, "remote"), (other, "rev-parse"))
    for days in (0, 40):
        report = backfill.run(root, now=NOW + timedelta(days=days))
        assert _items(root) == [] and report["2026-10"]["ar-late"] >= 1
    late.clear()
    backfill.run(root, now=NOW + timedelta(days=40))
    assert _items(root) == [None]


def test_a_commit_held_by_a_checkout_git_does_not_name_is_completed_there(store, machine, git_repo, monkeypatch,
                                                                           tmp_path, brain_home):
    """The first registered checkout lacks it, and the one that has it is named by its files alone."""
    root = _root(store)
    old = shutil.copytree(git_repo, tmp_path / "aaa-old")
    _late_machine(git_repo, machine, monkeypatch)
    run_git(old, "remote", "add", "origin", "https://github.com/RoJLD/demo.git")
    _bare(root, git_repo, brain_home)
    reg = tmp_path / "registry.yaml"
    reg.write_text(f"old: {{root: {old.as_posix()}}}\ndemo: {{root: {git_repo.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    _late_in(monkeypatch, (git_repo, "remote"))
    backfill.run(root, now=NOW)
    assert _items(root) == [["wi-a"]]


@pytest.mark.parametrize("slow", ["remote", "show", "rev-parse"])
def test_one_slow_run_costs_an_old_commit_nothing(store, machine, git_repo, monkeypatch, tmp_path, brain_home, slow):
    """A month old, and git too slow for the whole of the first run: the next one gives its items and its ADR."""
    root = _root(store)
    log = git_repo / "notes" / "decisions.md"
    log.write_text((log.read_text(encoding="utf-8") if log.is_file() else "# Decisions\n")
                   + "\n## 2026-10-30 — Raise it (ADR)\n\nBody.\n", encoding="utf-8")
    run_git(git_repo, "add", "notes/decisions.md")
    _registered(monkeypatch, tmp_path, git_repo)
    work = git_repo / "notes" / "graph" / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8").replace("priority: P1", "priority: P0"), encoding="utf-8")
    run_git(git_repo, "commit", "-qam", "Raise it")
    _quiet_session(machine)
    _bare(root, git_repo, brain_home, session=QUIET)
    late = _late_in(monkeypatch, (git_repo, slow))
    later = NOW + timedelta(days=30)
    backfill.run(root, now=later)
    assert _items(root) == []
    late.clear()
    report = backfill.run(root, now=later)
    assert _items(root) == [["wi-a"]] and report["2026-10"]["ar-adr"] == 1 and report.late == []


@pytest.mark.parametrize("registered", [False, True])
def test_a_commit_is_read_from_the_top_of_its_checkout(store, machine, git_repo, monkeypatch, tmp_path, brain_home,
                                                       registered):
    """A command ran in a folder of the repo, which git is once too slow to place: its files name the repo, and the
    commit's items are not looked for under that folder."""
    root = _root(store)
    if registered:
        _registered(monkeypatch, tmp_path, git_repo)
    else:
        run_git(git_repo, "remote", "add", "origin", "https://github.com/RoJLD/demo.git")
    (git_repo / "src").mkdir()
    work = git_repo / "notes" / "graph" / "nodes" / "work.yaml"   # the graph alone: no decision log
    work.write_text(work.read_text(encoding="utf-8").replace("priority: P1", "priority: P0"), encoding="utf-8")
    run_git(git_repo, "commit", "-qam", "Raise it")
    t = machine / f"{QUIET}.jsonl"
    t.write_text(_call(QUIET, "toolu_q1", "gh pr create --fill", str(git_repo / "src"), "2026-10-30T10:00:00Z",
                       "2026-10-30T10:00:10Z", "https://github.com/RoJLD/demo/pull/3\n"), encoding="utf-8")
    _old(t)
    _in_ledger(brain_home, git_repo, "commit")
    late = _late_in(monkeypatch, (git_repo / "src", "rev-parse", "--show-toplevel"), (git_repo, "remote"))
    backfill.run(root, now=NOW)
    assert _items(root) == [["wi-a"]]
    late.clear()
    backfill.run(root, now=NOW)
    assert _items(root) == [["wi-a"]]


def test_a_silent_checkout_is_asked_once_for_all_its_commits(store, machine, git_repo, monkeypatch, tmp_path,
                                                              brain_home):
    """Each of them could wait for it in vain: 5 s and more apiece."""
    root = _root(store)
    other = _two_registered(git_repo, tmp_path, monkeypatch, "https://github.com/RoJLD/demo.git")
    _quiet_session(machine)
    for i in range(8):
        _bare(root, git_repo, brain_home, session=QUIET, sha=f"{i}" * 40)
    _bare(root, git_repo, brain_home, session=QUIET)   # and one that the other checkout holds
    late = _late_in(monkeypatch, (other, "remote"), (other, "rev-parse"))
    asked, git = [], actions.git
    monkeypatch.setattr(actions, "git", lambda d, *a, **k: (asked.append((Path(d), *a)), git(d, *a, **k))[1])
    report = backfill.run(root, now=NOW)
    assert _items(root) == [["wi-a", "wi-b"]] and report["2026-10"]["ar-late"] == 9   # with the scratch repo's
    assert len([x for x in asked if x[:2] == (other, "rev-parse") and "--verify" in x]) == 1
    late.clear()
    backfill.run(root, now=NOW)
    assert len(_items(root)) == 9


def test_a_run_that_leaves_nothing_does_not_ask_for_another(store, machine, git_repo, monkeypatch, tmp_path):
    root = _root(store)
    other = _two_registered(git_repo, tmp_path, monkeypatch, "https://github.com/RoJLD/other.git")
    _late_in(monkeypatch, (other, "remote"))
    report = backfill.run(root, now=NOW)
    report["2026-10"].pop("ar-late", None)
    report["2026-10"].pop("sr-late", None)
    text = backfill.format_report(report)
    assert "git too slow, nothing left out: git remote in " in text and "run it again" not in text


def test_an_action_already_recorded_is_not_left_to_the_next_run(store, machine, git_repo, monkeypatch, tmp_path,
                                                                brain_home):
    root = _root(store)
    _registered(monkeypatch, tmp_path, git_repo)
    _quiet_session(machine)
    _in_ledger(brain_home, git_repo, "push")
    known = backfill.run(root, now=NOW)["2026-10"]["ar-known"]
    slow_git(monkeypatch, {"remote": 500})
    counts = backfill.run(root, now=NOW)["2026-10"]
    assert counts["ar-known"] > known and counts["ar-late"] == 1   # the scratch repo's alone
