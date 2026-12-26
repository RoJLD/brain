import ast
import json
import os
import shlex
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import git_init, run_git

from brain import actions, cli, schema

META = {"session_id": "s-1", "tool": "claude-code", "model": "claude-opus-5-5", "effort": "xhigh"}


def test_parse_command_follows_cd_dash_c_and_variables(tmp_path):
    (tmp_path / "a" / "b").mkdir(parents=True)
    ops = actions.parse_command(
        f'W="{tmp_path.as_posix()}/a"; cd "$W" && git -C b commit -m "x; git push" && git push -u origin feat 2>&1 '
        f"| tail -1; gh pr create --fill",
        tmp_path)
    assert [(o["op"], o["dir"].name) for o in ops] == [("commit", "b"), ("push", "a"), ("push", "a"),
                                                       ("pr-create", "a")]
    assert actions.parse_command("echo git commit", tmp_path) == []
    assert actions.parse_command("git status && git log -1", tmp_path) == []


def test_commit_records_items_and_adrs(git_repo):
    run_git(git_repo, "remote", "add", "origin", "https://someone:" + "x" * 12 + "@github.com/RoJLD/demo.git")
    work = git_repo / "notes" / "graph" / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8").replace("priority: P1", "priority: P0"), encoding="utf-8")
    with open(git_repo / "notes" / "decisions.md", "a", encoding="utf-8") as fh:
        fh.write("\n## 2026-10-31 — Registres DDR, SR et AR (ADR)\n\nBody.\n")
    run_git(git_repo, "commit", "-qam", "Records and capture")
    ars = actions.from_tool_call("git commit -qam 'Records and capture'", git_repo, {"stdout": ""}, META)
    commit, adr = ars
    sha = run_git(git_repo, "rev-parse", "HEAD").strip()
    assert commit["kind"] == "commit" and commit["sha"] == sha and commit["repo"] == "RoJLD/demo"
    assert commit["branch"] == "main" and commit["subject"] == "Records and capture"
    assert commit["items"] == ["wi-a"]
    assert adr["kind"] == "adr" and adr["adr"] == {"id": "adr-2026-10-31-registres-ddr-sr-et-ar-adr",
                                                   "title": "Registres DDR, SR et AR (ADR)", "file": "notes/decisions.md"}
    assert commit["session"]["model"] == "claude-opus-5-5"
    for a in ars:
        assert schema.check("ar", a) == ([], [])


def test_old_head_is_not_a_new_commit(git_repo):
    later = datetime.now(timezone.utc) + timedelta(hours=1)
    assert actions.from_tool_call("git commit -m x", git_repo, {}, META, now=later) == []


def test_push_needs_evidence(git_repo, tmp_path):
    out = "To https://github.com/RoJLD/demo.git\n   1234567..89abcde  main -> main\n"
    (push,) = actions.from_tool_call("git push", git_repo, {"stderr": out}, META)
    assert push["refs"] == ["main -> main"] and push["sha"] == "89abcde" and push["repo"] == "RoJLD/demo"
    assert actions.from_tool_call("git push", git_repo, {"stderr": "Everything up-to-date"}, META) == []
    # quiet push: the remote-tracking ref equals the local branch
    remote = tmp_path / "remote.git"
    git_init(remote, bare=True)
    run_git(git_repo, "remote", "add", "origin", str(remote))
    run_git(git_repo, "push", "-q", "-u", "origin", "main")
    (quiet,) = actions.from_tool_call("git push -q -u origin main", git_repo, {"stdout": ""}, META)
    assert quiet["branch"] == "main" and quiet["sha"] == run_git(git_repo, "rev-parse", "HEAD").strip()
    assert actions.from_tool_call("git push -q", git_repo, {}, META, source="transcript") == []


def test_pull_requests(tmp_path):
    out = {"stdout": "https://github.com/RoJLD/demo/pull/12\n"}
    (pr,) = actions.from_tool_call('gh pr create --title "x"', tmp_path, out, META)
    assert pr["id"].endswith("-pr-demo-12-created") and pr["repo"] == "RoJLD/demo"
    chain = actions.from_tool_call("gh pr create --fill && gh pr merge --squash", tmp_path,
                                   {"stdout": "https://github.com/RoJLD/demo/pull/13\n",
                                    "gitOperation": {"pr": {"number": 13, "action": "created",
                                                            "url": "https://github.com/RoJLD/demo/pull/13"}}}, META)
    assert [(a["pr"]["number"], a["pr"]["action"]) for a in chain] == [(13, "created"), (13, "merged")]
    (merged,) = actions.from_tool_call("gh pr merge 14 --repo RoJLD/other --merge", tmp_path, {}, META)
    assert merged["repo"] == "RoJLD/other" and merged["pr"] == {"number": 14, "action": "merged"}
    (named,) = actions.from_tool_call('R=RoJLD/third; gh pr merge 15 --repo "$R" --merge', tmp_path, {}, META)
    assert named["repo"] == "RoJLD/third"
    assert actions.from_tool_call("gh pr merge 16 --repo RoJLD/$1 --merge", tmp_path, {}, META) == []
    assert actions.from_tool_call("gh pr create --fill", tmp_path, {"stdout": "no url"}, META) == []
    assert actions.from_tool_call("gh pr create --fill", tmp_path, out, META, family="git") == []


def _call(tuid, command, cwd, t_use, t_result, stdout="", branch="main"):
    """The two transcript records of one Bash call: the tool use and its result."""
    use = {"type": "assistant", "sessionId": "s-1", "timestamp": t_use, "cwd": str(cwd), "gitBranch": branch,
           "version": "2.1.320", "entrypoint": "cli",
           "message": {"id": f"msg_{tuid}", "model": "claude-opus-5-5", "role": "assistant",
                       "content": [{"type": "tool_use", "id": tuid, "name": "Bash", "input": {"command": command}}]}}
    result = {"type": "user", "sessionId": "s-1", "timestamp": t_result, "cwd": str(cwd), "gitBranch": branch,
              "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tuid, "content": "ok"}]},
              "toolUseResult": {"stdout": stdout, "stderr": ""}}
    return [use, result]


def test_transcript_commits_are_found_in_the_history(git_repo, tmp_path, monkeypatch):
    run_git(git_repo, "remote", "add", "origin", "https://github.com/RoJLD/demo.git")

    def commit(when, *args):
        monkeypatch.setenv("GIT_COMMITTER_DATE", when)
        run_git(git_repo, "commit", "-q", *args)
        return run_git(git_repo, "rev-parse", "HEAD").strip()

    work = git_repo / "notes" / "graph" / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8").replace("priority: P1", "priority: P0"), encoding="utf-8")
    with open(git_repo / "notes" / "decisions.md", "a", encoding="utf-8") as fh:
        fh.write("\n## 2026-10-30 — Backfill (ADR)\n\nBody.\n")
    first = commit("2026-10-30T10:00:05Z", "-am", 'Records "and" capture')
    second = commit("2026-10-30T10:00:06Z", "--allow-empty", "-m", "Second one")
    gone = commit("2026-10-30T10:05:05Z", "--allow-empty", "-m", "From a removed worktree")
    commit("2026-10-30T10:10:02Z", "--allow-empty", "-m", "Merge x")
    lines = (_call("toolu_c1", 'git commit -qam "Records \\"and\\" capture" && git commit -q --allow-empty -m '
                               "'Second one'", git_repo, "2026-10-30T10:00:00Z", "2026-10-30T10:00:10Z")
             + _call("toolu_c2", f'cd "{(tmp_path / "gone-wt").as_posix()}" && git commit -qm "From a removed worktree"',
                     tmp_path, "2026-10-30T10:05:00Z", "2026-10-30T10:05:10Z")
             + _call("toolu_c3", "git commit -q --no-edit", git_repo, "2026-10-30T10:10:00Z", "2026-10-30T10:10:05Z")
             + _call("toolu_c4", 'git commit -qm "Second one"', git_repo, "2026-10-30T11:00:00Z",
                     "2026-10-30T11:00:05Z"))
    t = tmp_path / "t.jsonl"
    t.write_text("".join(json.dumps(r) + "\n" for r in lines), encoding="utf-8")
    ars = actions.from_transcript(t, history=actions.History([git_repo]))
    commits = {a["sha"]: a for a in ars if a["kind"] == "commit"}
    assert set(commits) == {first, second, gone}  # not the --no-edit merge, not a commit outside the call's time
    assert commits[first]["subject"] == 'Records "and" capture' and commits[first]["items"] == ["wi-a"]
    assert commits[first]["branch"] == "main" and commits[first]["repo"] == "RoJLD/demo"
    assert commits[first]["id"] == f"ar-2026-10-30-commit-demo-{first[:10]}"  # the hook's id: one action, one id
    assert "branch" not in commits[gone] and commits[gone]["at"] == "2026-10-30T10:05:05Z"
    (adr,) = [a for a in ars if a["kind"] == "adr"]
    assert adr["sha"] == first and adr["adr"]["id"] == "adr-2026-10-30-backfill-adr"
    assert actions.from_transcript(t) == [a for a in ars if a["kind"] != "commit" or a["sha"] != gone]
    for a in ars:
        assert schema.check("ar", a) == ([], [])


def test_push_evidence_on_a_transcript(git_repo, tmp_path):
    new = ("remote: \nremote: Create a pull request for 'feat/x' on GitHub by visiting:\n"
           "remote:      https://github.com/RoJLD/demo/pull/new/feat/x        \nremote: \n")
    (push,) = actions.from_tool_call("git push -q -u origin feat/x 2>&1 | tail -4", tmp_path, {"stdout": new}, META,
                                     source="transcript", tool_use_id="toolu_abcd1234")
    assert push["repo"] == "RoJLD/demo" and push["branch"] == "feat/x" and "sha" not in push
    assert push["id"] == "ar-" + push["at"][:10] + "-push-demo-feat-x-abcd1234"
    rejected = "To https://github.com/RoJLD/demo.git\n ! [rejected]        main -> main (fetch first)\n"
    assert actions.from_tool_call("git push", git_repo, {"stderr": rejected}, META, source="transcript") == []
    # a transcript's push takes no SHA from today's branch: a rerun finds the same id
    created = "To https://github.com/RoJLD/demo.git\n * [new branch]      main -> main\n"
    (p,) = actions.from_tool_call("git push -u origin main", git_repo, {"stderr": created}, META,
                                  source="transcript", tool_use_id="toolu_efgh5678")
    assert "sha" not in p and p["id"].endswith("-push-demo-main-efgh5678")


def test_remote_repo_names_only_published_remotes():
    assert actions.remote_repo("https://user:" + "x" * 12 + "@github.com/RoJLD/demo.git") == "RoJLD/demo"
    assert actions.remote_repo("git@github.com:RoJLD/demo.git") == "RoJLD/demo"
    assert actions.remote_repo("ssh://git@gitlab.example/group/sub/name") == "sub/name"
    for local in ("D:/work/brain", "/c/Users/someone/scratchpad/cb-audit", "file:///srv/git/demo.git", ""):
        assert actions.remote_repo(local) == "", local


def test_tag(git_repo):
    run_git(git_repo, "tag", "-a", "v0.1.0", "-m", "first")
    (tag,) = actions.from_tool_call('git tag -a v0.1.0 -m "first"', git_repo, {}, META)
    assert tag["tag"] == "v0.1.0" and tag["sha"] == run_git(git_repo, "rev-parse", "HEAD").strip()
    assert actions.from_tool_call("git tag -l", git_repo, {}, META) == []


# --- a loaded machine: git too slow (wi-brain-actions-git-timeout) ---

def _asked(argv):
    """The git command of ``git -C <dir> [-c setting]... <command>``."""
    return next(a for before, a in zip(argv[2:], argv[3:]) if "-c" not in (before, a))


def timed_git(monkeypatch, cost):
    """A git whose n-th lookup by ``command`` takes ``cost(command, n)`` seconds of a clock of its own, one given less
    ending late once they are spent; the clock's time so far is returned by a call."""
    real, clock, calls = subprocess.run, [0.0], []
    monkeypatch.setattr(actions, "time", SimpleNamespace(monotonic=lambda: 1000.0 + clock[0]))

    def run(argv, **kw):
        if argv[:2] != ["git", "-C"] or not kw.get("timeout"):
            return real(argv, **kw)
        calls.append(_asked(argv))
        need = cost(calls[-1], calls.count(calls[-1]))
        clock[0] += min(need, kw["timeout"])
        if need > kw["timeout"]:
            raise subprocess.TimeoutExpired(argv, kw["timeout"])
        return real(argv, **{**kw, "timeout": 60})
    monkeypatch.setattr(actions.subprocess, "run", run)
    return lambda: clock[0]


def slow_git(monkeypatch, needs):
    """A git whose subcommands need this many seconds (``{"show": 8}``, "" for any other): one given less does not end
    in time, nobody really waiting. Returns the (subcommand, seconds given) of each call; ``needs`` may be changed."""
    real, given = subprocess.run, []

    def run(argv, **kw):
        if argv[:2] != ["git", "-C"] or not kw.get("timeout"):
            return real(argv, **kw)
        what = _asked(argv)
        given.append((what, kw["timeout"]))
        if kw["timeout"] < needs.get(what, needs.get("", 0)):
            raise subprocess.TimeoutExpired(argv, kw["timeout"])
        return real(argv, **{**kw, "timeout": 60})
    monkeypatch.setattr(actions.subprocess, "run", run)
    return given


def _one_commit(git_repo, tmp_path, monkeypatch):
    """A commit that changes wi-a, and the transcript of the call that made it: (its SHA, the transcript)."""
    run_git(git_repo, "remote", "add", "origin", "https://github.com/RoJLD/demo.git")
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-10-30T10:00:05Z")
    work = git_repo / "notes" / "graph" / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8").replace("priority: P1", "priority: P0"), encoding="utf-8")
    run_git(git_repo, "commit", "-qam", "Raise it")
    t = tmp_path / "t.jsonl"
    t.write_text("".join(json.dumps(r) + "\n" for r in _call(
        "toolu_c1", "git commit -qam 'Raise it'", git_repo, "2026-10-30T10:00:00Z", "2026-10-30T10:00:10Z")),
        encoding="utf-8")
    return run_git(git_repo, "rev-parse", "HEAD").strip(), t


def test_a_git_slower_than_the_default_loses_nothing_of_a_transcript(git_repo, tmp_path, monkeypatch):
    sha, t = _one_commit(git_repo, tmp_path, monkeypatch)
    slow_git(monkeypatch, {"": 8})   # more than the 5 s a waiting session gives, as measured under a suite
    history = actions.History()
    (commit,) = actions.from_transcript(t, history=history)
    assert commit["sha"] == sha and commit["items"] == ["wi-a"] and commit["repo"] == "RoJLD/demo"
    assert history.late == []
    assert actions.git(git_repo, "rev-parse", "HEAD") == ""   # a lookup a session waits on keeps its short time


def test_a_lookup_that_never_ends_is_late_not_empty(git_repo, tmp_path, monkeypatch, capsys):
    """A commit without its items is never written as if it had none; the timeout is not cached as an empty history,
    so the next transcript's commit is late too, not lost."""
    sha, t = _one_commit(git_repo, tmp_path, monkeypatch)
    needs = {"show": 500}
    slow_git(monkeypatch, needs)
    history = actions.History()
    assert actions.from_transcript(t, history=history) == []
    (late,) = history.late
    assert late.op == "commit" and late.at.startswith("2026-10-30T10:00:10") and late.why.startswith("git show in ")
    assert late.why.endswith("no answer in 120 s")
    needs.clear()
    needs["log"] = 500
    history = actions.History()
    assert actions.from_transcript(t, history=history) == actions.from_transcript(t, history=history) == []
    assert [x.why.split(" in ")[0] for x in history.late] == ["git log", "git log"]
    assert actions.from_transcript(t) == []   # no history given: said on stderr
    assert "commit of 2026-10-30T10:00:10" in capsys.readouterr().err
    needs.clear()
    history = actions.History()
    assert [a["sha"] for a in actions.from_transcript(t, history=history)] == [sha] and history.late == []


def test_a_late_repo_does_not_hide_a_commit_another_one_holds(git_repo, tmp_path, monkeypatch):
    sha, _ = _one_commit(git_repo, tmp_path, monkeypatch)
    other = git_init(tmp_path / "other")
    gone = (tmp_path / "gone-wt").as_posix()
    t = tmp_path / "gone.jsonl"
    t.write_text("".join(json.dumps(r) + "\n" for r in _call(
        "toolu_c2", f"cd {gone} && git commit -qam 'Raise it'", tmp_path, "2026-10-30T10:00:00Z",
        "2026-10-30T10:00:10Z")), encoding="utf-8")
    real_log = actions._log_all

    def log_all(d):
        if d == other:
            raise actions.GitTimeout("git log in other: no answer in 120 s")
        return real_log(d)
    monkeypatch.setattr(actions, "_log_all", log_all)
    history = actions.History([other, git_repo])
    assert [a["sha"] for a in actions.from_transcript(t, history=history)] == [sha] and history.late == []
    history = actions.History([other])   # nowhere else: too slow to say, not "no commit"
    assert actions.from_transcript(t, history=history) == [] and [x.op for x in history.late] == ["commit"]


def test_the_live_hook_says_what_git_was_too_slow_for(git_repo, tmp_path, monkeypatch, brain_home):
    """The hook's lookups share HOOK_S seconds, under its harness's 30: a commit it knows is recorded without the items
    git was too slow for, and logged; one it cannot read is logged; a push keeps the evidence git printed."""
    run_git(git_repo, "remote", "add", "origin", "https://github.com/RoJLD/demo.git")
    run_git(git_repo, "commit", "-q", "--allow-empty", "-m", "Live one")
    needs = {"show": 8}
    given = slow_git(monkeypatch, needs)
    (commit,) = actions.from_tool_call("git commit -qm 'Live one'", git_repo, {}, META)
    assert commit["subject"] == "Live one" and max(s for _, s in given) <= actions.HOOK_S < 30
    needs["show"] = 500
    (bare,) = actions.from_tool_call("git commit -qF msg.txt", git_repo, {}, META)   # no backfill finds this message
    assert bare["sha"] == commit["sha"] and bare["id"] == commit["id"] and "items" not in bare
    errors = brain_home / "ledger" / "errors.log"
    (line,) = errors.read_text(encoding="utf-8").splitlines()
    assert "recorded without its items" in line and commit["sha"][:10] in line and "git show in " in line
    assert "brain record backfill completes it" in line
    needs.clear()
    needs["log"] = 500
    assert actions.from_tool_call("git commit -qm 'Live one'", git_repo, {}, META) == []
    assert "not recorded: git log in " in errors.read_text(encoding="utf-8").splitlines()[-1]
    needs.clear()
    needs["rev-parse"] = 500
    head = run_git(git_repo, "rev-parse", "HEAD").strip()
    for branch, sha in (("main", head), ("other", None)):   # the current branch's is read in the files
        out = {"stderr": f"To https://github.com/RoJLD/demo.git\n * [new branch]      {branch} -> {branch}\n"}
        (push,) = actions.from_tool_call(f"git push -u origin {branch}", git_repo, out, META)
        assert push["refs"] == [f"{branch} -> {branch}"] and push.get("sha") == sha


def test_the_shared_time_runs_out(git_repo, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(actions, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    given = slow_git(monkeypatch, {})
    with actions.waiting(total=10):
        actions.git(git_repo, "status")
        clock[0] += 7
        with actions.waiting(each=99):   # inside a run: its times stand
            actions.git(git_repo, "status", timeout=60)
        clock[0] += 7
        with pytest.raises(actions.GitTimeout, match="git status in .*: no answer in 0 s"):
            actions.git(git_repo, "status")
    assert [round(s) for _, s in given] == [10, 3]   # the last one not even started


def test_a_disk_that_never_answers_does_not_hold_a_run_for_hours(git_repo, tmp_path, monkeypatch):
    needs = {"": 10 ** 6}
    given = slow_git(monkeypatch, needs)
    with actions.waiting(each=actions.REPLAY_S):
        for _ in range(5):
            with pytest.raises(actions.GitTimeout):
                actions.git(git_repo, "status")
        assert [s for _, s in given] == [actions.REPLAY_S] * actions.LATE_MAX + [5, 5]
        needs[""] = 8   # a slow repo beside it keeps its time, and one that answers has it again
        assert actions.git(git_init(tmp_path / "other"), "rev-parse", "--show-toplevel")
        needs[""] = 0
        assert actions.git(git_repo, "rev-parse", "HEAD")
        needs[""] = 8
        assert actions.git(git_repo, "rev-parse", "HEAD")


def test_many_folders_on_one_dead_disk_do_not_add_up(tmp_path, monkeypatch):
    given = slow_git(monkeypatch, {"": 10 ** 6})
    with actions.waiting(each=actions.REPLAY_S):
        for i in range(40):
            with pytest.raises(actions.GitTimeout):
                actions.git(tmp_path / str(i), "status")
    assert sum(s for _, s in given) <= actions.LATE_TOTAL_S + actions.REPLAY_S + 40 * 5


def test_the_late_lookups_of_a_transcript_are_counted_together(git_repo, tmp_path, monkeypatch, capsys):
    """brain record ar --from-transcript on a git that hangs: three long waits in all, not one per commit."""
    lines = []
    for i in range(6):
        monkeypatch.setenv("GIT_COMMITTER_DATE", f"2026-10-30T10:0{i}:05Z")
        run_git(git_repo, "commit", "-q", "--allow-empty", "-m", f"Commit number {i}")
        lines += _call(f"toolu_{i}", f"git commit -q --allow-empty -m 'Commit number {i}'", git_repo,
                       f"2026-10-30T10:0{i}:00Z", f"2026-10-30T10:0{i}:10Z")
    lines += _call("toolu_t", "git tag v1", git_repo, "2026-10-30T11:00:00Z", "2026-10-30T11:00:05Z")
    t = tmp_path / "t.jsonl"
    t.write_text("".join(json.dumps(r) + "\n" for r in lines), encoding="utf-8")
    given = slow_git(monkeypatch, {"show": 10 ** 6})
    assert actions.from_transcript(t) == []
    assert [s for c, s in given if c == "show"] == [actions.REPLAY_S] * 3 + [5] * 3
    slow_git(monkeypatch, {"rev-parse": 10 ** 6})
    history = actions.History()
    actions.from_transcript(t, history=history)
    assert [x.op for x in history.late] == ["commit"] * 6   # a tag is never read in a transcript: none is late
    capsys.readouterr()


def test_a_bare_commit_that_touches_a_decision_log_alone_is_completed(git_repo):
    log = git_repo / "notes" / "decisions.md"
    log.write_text((log.read_text(encoding="utf-8") if log.is_file() else "# Decisions\n")
                   + "\n## 2026-10-30 — Decide it (ADR)\n\nBody.\n", encoding="utf-8")
    run_git(git_repo, "add", "notes/decisions.md")
    run_git(git_repo, "commit", "-qm", "Decide it")
    sha = run_git(git_repo, "rev-parse", "HEAD").strip()
    bare = {"id": f"ar-2026-10-30-commit-demo-{sha[:10]}", "kind": "commit", "at": "2026-10-30T10:00:05Z", "sha": sha,
            "repo": "RoJLD/demo", "subject": "Decide it", "session": {"id": "s-1", "tool": "claude-code"},
            "source": "hook"}
    commit, adr = actions.completed(bare, [git_repo])
    assert commit["sha"] == sha and "items" not in commit
    assert adr["kind"] == "adr" and adr["adr"]["title"] == "Decide it (ADR)"


def _errors(brain_home):
    log = brain_home / "ledger" / "errors.log"
    return log.read_text(encoding="utf-8").splitlines() if log.is_file() else []


def _commit_tag_push(git_repo):
    """The state right after ``git commit && git tag v9 && git push -q origin HEAD``: the command."""
    run_git(git_repo, "remote", "add", "origin", "https://github.com/RoJLD/demo.git")
    work = git_repo / "notes" / "graph" / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8").replace("priority: P1", "priority: P0"), encoding="utf-8")
    run_git(git_repo, "commit", "-qam", "Three in one")
    run_git(git_repo, "tag", "v9")
    run_git(git_repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    return "git commit -qam 'Three in one' && git tag v9 && git push -q origin HEAD"


@pytest.mark.parametrize("cost", [
    pytest.param(lambda what, n: 25 if what == "show" else 0.1, id="one-lookup-hangs"),
    pytest.param(lambda what, n: 1.5, id="each-is-slow")])
def test_each_operation_of_a_call_has_its_part_of_the_time(git_repo, monkeypatch, brain_home, cost):
    """A tag and a push that prints nothing are recorded by the live hook or never: the commit before them, which the
    backfill completes, does not spend their time."""
    command = _commit_tag_push(git_repo)
    spent = timed_git(monkeypatch, cost)
    commit, tag, push = actions.from_tool_call(command, git_repo, {}, META)
    assert (commit["kind"], tag["kind"], push["kind"]) == ("commit", "tag", "push") and "items" not in commit
    assert tag["tag"] == "v9" and push["branch"] == "main"
    assert {a["repo"] for a in (commit, tag, push)} == {"RoJLD/demo"}
    assert round(spent(), 6) <= actions.HOOK_S
    (line,) = _errors(brain_home)
    assert "commit of " in line and "recorded without its items" in line
    assert "brain record backfill completes it, unless brain record ar --import records it first" in line


def test_what_an_operation_does_not_use_goes_to_the_next_ones(git_repo, monkeypatch):
    command = _commit_tag_push(git_repo)
    spent = timed_git(monkeypatch, lambda what, n: 0.1)
    given = []
    of = actions._Waits.of
    monkeypatch.setattr(actions._Waits, "of", lambda self, d, t: given.append(of(self, d, t)) or given[-1])
    ars = actions.from_tool_call(command, git_repo, {}, META)
    assert [a["kind"] for a in ars] == ["commit", "tag", "push"] and ars[0]["items"] == ["wi-a"]
    assert round(given[0], 1) == round(actions.HOOK_S / 3, 1)          # three to do: a third
    assert max(given) > actions.HOOK_S - spent() - 0.2                 # the last one: all that is left


def test_the_hook_says_what_no_transcript_gives_back(git_repo, monkeypatch, brain_home):
    command = _commit_tag_push(git_repo)
    slow_git(monkeypatch, {"rev-parse": 500})
    (commit,) = actions.from_tool_call(command, git_repo, {}, META)
    assert commit["items"] == ["wi-a"] and commit["repo"] == "RoJLD/demo"
    assert commit["branch"] == "main"   # read in the repo's own files
    tag, push = _errors(brain_home)
    assert "tag of " in tag and "not recorded: git rev-parse in " in tag
    assert "no transcript shows it: if it was made, brain record ar --repo RoJLD/demo --kind tag --tag v9, by" in tag
    assert "push of " in push
    assert "if it was made, brain record ar --repo RoJLD/demo --kind push --branch main, by hand" in push
    slow_git(monkeypatch, {"log": 500})
    assert actions.from_tool_call("git commit -qF message.txt", git_repo, {}, META) == []
    spaced = git_repo.with_name("Plain Repo")   # no origin: its folder names it, quoted for the shell
    monkeypatch.setattr(actions, "name_in_files", lambda d: d.name)
    assert actions._repo_by_hand(spaced) == "--repo 'Plain Repo'"
    assert ("brain record backfill looks for it in the transcript, which gives back a commit only when its message is "
            "in the command") in _errors(brain_home)[-1]


@pytest.mark.parametrize("origin, repo", [
    ("https://github.com/RoJLD/demo.git", "RoJLD/demo"),
    ("", "repo"),                                             # no origin: its folder's name, as the hook records it
    ("https://github.com/insteadof/demo.git", "OWNER/NAME")])   # only git can say: to fill in
def test_the_command_said_for_what_no_transcript_gives_back_is_accepted(git_repo, monkeypatch, brain_home, capsys,
                                                                        origin, repo):
    """What the line gives, typed as it is, records the tag and the push, a name with a sign quoted whole."""
    if origin:
        run_git(git_repo, "remote", "add", "origin", origin)
    slow_git(monkeypatch, {"rev-parse": 500})
    assert actions.from_tool_call("git tag 'v9&co' && git push -q origin feat/side", git_repo, {}, META) == []
    recorded = {}
    for line in _errors(brain_home):
        command = line.partition("if it was made, brain ")[2].partition(", by hand")[0]
        assert cli.main(["--root", str(git_repo), *shlex.split(command), "--dry-run"]) == 0, command
        ar = ast.literal_eval(capsys.readouterr().out)
        recorded[ar["kind"]] = (ar["repo"], ar.get("tag") or ar.get("branch"))
    assert recorded == {"tag": (repo, "v9&co"), "push": (repo, "feat/side")}


def test_a_push_whose_address_was_printed_is_said_with_its_repo(git_repo, monkeypatch, brain_home):
    """git printed where it pushed, and no ref: the checkout's origin is another repo."""
    run_git(git_repo, "remote", "add", "origin", "https://github.com/RoJLD/demo.git")
    slow_git(monkeypatch, {"rev-parse": 500})
    printed = {"stderr": "To https://github.com/RoJLD/fork.git\n"}
    assert actions.from_tool_call("git push fork feat/side", git_repo, printed, META) == []
    assert "brain record ar --repo RoJLD/fork --kind push --branch feat/side, by hand" in _errors(brain_home)[0]


def test_a_commit_is_recorded_though_git_is_too_slow_to_name_its_repo(git_repo, tmp_path, monkeypatch):
    """Its SHA is known: origin's URL is read in the checkout's own files, a worktree's in its main checkout's."""
    command = _commit_tag_push(git_repo)
    run_git(git_repo, "config", "remote.other.url", "https://github.com/RoJLD/another.git")
    run_git(git_repo, "worktree", "add", "-q", "-b", "side", str(tmp_path / "side"))
    run_git(tmp_path / "side", "commit", "-q", "--allow-empty", "-m", "On the side")
    slow_git(monkeypatch, {"remote": 500})
    ars = actions.from_tool_call(command, git_repo, {}, META)
    assert [(a["kind"], a["repo"]) for a in ars] == [(k, "RoJLD/demo") for k in ("commit", "tag", "push")]
    (side,) = actions.from_tool_call("git commit -qm 'On the side'", tmp_path / "side", {}, META)
    assert side["repo"] == "RoJLD/demo" and side["branch"] == "side"
    run_git(git_repo, "remote", "remove", "origin")
    slow_git(monkeypatch, {"remote": 500, "rev-parse": 500})
    assert actions.from_tool_call("git commit -qm x", git_repo, {}, META)[0]["repo"] == "repo"   # its folder


def _apart(git_repo, tmp_path):
    """A checkout of the repo whose git folder is kept apart, as a submodule's is: its .git is a file, with no common
    folder."""
    run_git(tmp_path, "clone", "-q", "--separate-git-dir", str(tmp_path / "apart.git"), str(git_repo),
            str(tmp_path / "apart"))
    return tmp_path / "apart"


def test_a_repos_name_is_never_guessed(git_repo, tmp_path, monkeypatch):
    """The files give the name git gives, or nothing: under a wrong one the backfill drops the action for good."""
    url, config = "https://github.com/RoJLD/demo.git", git_repo / ".git" / "config"
    base = config.read_text(encoding="utf-8")
    known = {
        "plain": f'[remote "origin"]\n\turl = {url}\n',
        "others": f'[remote "up"]\n\turl = https://github.com/x/y\n[remote "origin"]\n\tpushurl = no\n\turl = {url}\n',
        "commented": f'[remote "origin"]\r\n\t# url = https://github.com/x/y\r\n\turl = {url} ; ours\r\n',
        "none": '[remote "up"]\n\turl = https://github.com/x/y\n'}
    more = f'[remote "origin"]\n\turl = {url}\n'
    unsure = {
        "owner": more + '[url "https://github.com/New/"]\n\tinsteadOf = https://github.com/RoJLD/\n',
        "reset": more + "\turl =\n\turl = https://github.com/b/two.git\n",
        "worktrees": "[extensions]\n\tworktreeConfig = true\n",
        "alias": '[url "https://github.com/"]\n\tinsteadOf = gh:\n[remote "origin"]\n\turl = gh:RoJLD/demo.git\n',
        "quoted": f'[remote "origin"]\n\turl = "{url}"\n', "spelling": f'[Remote "origin"]\n\tURL = {url}\n',
        "bracket": f'[remote "origin"]\n\t# see [wiki]\n\turl = {url}\n',
        "included": f"[include]\n\tpath = {(tmp_path / 'more').as_posix()}\n"}
    (tmp_path / "more").write_text(known["plain"], encoding="utf-8")
    git_says, files_say = {}, {}
    for name, text in (known | unsure).items():
        config.write_text(base + text, encoding="utf-8", newline="")
        git_says[name] = actions.repo_name(git_repo)
    apart, mirror = _apart(git_repo, tmp_path), git_repo / "mirror.git"
    run_git(apart, "remote", "set-url", "origin", url)
    run_git(tmp_path, "init", "-q", "--bare", str(mirror))
    slow_git(monkeypatch, {"remote": 500})
    for name, text in (known | unsure).items():
        config.write_text(base + text, encoding="utf-8", newline="")
        with actions.waiting(total=20):
            try:
                files_say[name] = actions._named(git_repo)
            except actions.GitTimeout:
                files_say[name] = None
    assert files_say == {**{k: git_says[k] for k in known}, **dict.fromkeys(unsure)}
    # An empty url clears the ones above it from git 2.46 on; an older git still gives the first one.
    assert git_says.pop("reset") in ("b/two", "RoJLD/demo")
    assert set(git_says.values()) == {"RoJLD/demo", "repo", "New/demo"}
    config.write_text(base + known["plain"], encoding="utf-8")
    for elsewhere in (tmp_path, mirror):   # outside any checkout; a bare repo inside another one's
        with actions.waiting(total=20), pytest.raises(actions.GitTimeout):
            actions._named(elsewhere)
    config.write_bytes(base.encode() + b'[user]\n\tname = Ren\xe9\n')   # not UTF-8
    with actions.waiting(total=20):
        assert actions._named(apart) == "RoJLD/demo"
        with pytest.raises(actions.GitTimeout):
            actions._named(git_repo)


@pytest.fixture
def user_git(git_repo, tmp_path, monkeypatch):
    """A user's home git reads its configuration from, beside a checkout of RoJLD/demo."""
    run_git(git_repo, "remote", "add", "origin", "https://github.com/RoJLD/demo.git")
    home = tmp_path / "home"
    (home / ".config" / "git").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "profile"))   # git reads HOME first, on Windows too
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.delenv("GIT_CONFIG_GLOBAL")
    return home


def _instead(base, old):
    return f'[url "{base}"]\n\tinsteadOf = {old}\n'


OWNER = _instead("https://github.com/New/", "https://github.com/RoJLD/")   # git says New/demo


@pytest.mark.parametrize("text", [
    pytest.param(_instead("git@github.com:", "https://github.com/"), id="https to ssh"),
    pytest.param(_instead("ssh://git@github.com/", "https://github.com/"), id="https to ssh, as a URL"),
    pytest.param(_instead("https://token@github.com/", "https://github.com/"), id="a user in the URL"),
    pytest.param(_instead("https://github.com/", "gh:"), id="a shorthand the origin does not use"),
    pytest.param(_instead("https://mirror.example/x/", "https://gitlab.com/"), id="another host"),
    pytest.param(_instead("github.com/New/", "github.com/RoJLD/"), id="not the start of the URL"),
    pytest.param(OWNER.replace("insteadOf", "pushInsteadOf"), id="the pushes' own address"),
    pytest.param(f"# {OWNER.splitlines()[0]}\n; insteadOf = https://github.com/RoJLD/\n", id="comments"),
    pytest.param('[alias]\n\tincluded = log\n[difftool "x"]\n\tpath = owner\n', id="a path that includes nothing"),
    pytest.param('[difftool "x"]\n\tpath = C:/"Program Files"/x\n', id="a path only git can read, of no file read"),
    pytest.param("[include]\n\t# path = owner\n\tpath = gone\n", id="an include that is not there")])
def test_a_configuration_that_does_not_change_the_name_costs_nothing(git_repo, user_git, text):
    """A tag or a quiet push that is not recorded is lost: the name is refused only when it may be another one."""
    (user_git / "owner").write_text(OWNER, encoding="utf-8")
    (user_git / ".gitconfig").write_bytes(text.encode() + b"[user]\n\tname = Ren\xe9\n")   # not UTF-8 either
    with actions.waiting(each=60):   # git itself, on a machine that may be busy
        assert actions.repo_name(git_repo) == "RoJLD/demo"
    assert actions.name_in_files(git_repo) == "RoJLD/demo"


@pytest.mark.parametrize("text", [
    pytest.param(OWNER, id="as git writes it"),
    pytest.param('[URL "https://github.com/New/"] InsteadOf="https://github.com/RoJLD/" ; mine\n', id="on one line"),
    pytest.param(_instead("git@github.com:", "https://github.com/") + OWNER, id="after one that changes nothing"),
    pytest.param("[include]\n\tpath = owner # mine\n", id="included"),
    pytest.param('\ufeff[include]\n\tpath = "owner" ; mine\n', id="included, after a BOM"),
    pytest.param('[INCLUDE] path = ~/owner\n', id="included from the home"),
    pytest.param("[include]\n\tpath = sub\\\\..\\\\owner\n", id="a Windows path",
                 marks=pytest.mark.skipif(os.name != "nt", reason="Windows' own separator")),
    pytest.param("[include]\n\tpath = gone\n\tpath = owner\n", id="the second path")])
def test_a_name_the_users_own_configuration_changes_is_not_given(git_repo, user_git, monkeypatch, text):
    (user_git / "owner").write_text(OWNER, encoding="utf-8")
    (user_git / ".config" / "git" / "owner").write_text(OWNER, encoding="utf-8")
    for d in (user_git, user_git / ".config" / "git"):
        (d / "sub").mkdir()
    for f in (user_git / ".gitconfig", user_git / ".config" / "git" / "config"):
        f.write_text(text, encoding="utf-8")
        with actions.waiting(each=60):
            assert actions.repo_name(git_repo) == "New/demo"
        assert actions.name_in_files(git_repo) == "", f
        f.unlink()
        assert actions.name_in_files(git_repo) == "RoJLD/demo"
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(user_git / "named"))
    (user_git / "named").write_text(text, encoding="utf-8")
    slow_git(monkeypatch, {"remote": 500})
    with actions.waiting(total=20), pytest.raises(actions.GitTimeout):
        actions._named(git_repo)


def test_files_that_include_each_other_are_read_once(git_repo, user_git):
    (user_git / ".gitconfig").write_text("[include]\n\tpath = more\n", encoding="utf-8")   # git refuses to run at all
    (user_git / "more").write_text("[include]\n\tpath = .gitconfig\n", encoding="utf-8")
    assert actions.name_in_files(git_repo) == "RoJLD/demo"


@pytest.mark.parametrize("text", [
    pytest.param('[includeIf "gitdir:~/elsewhere/"]\n\tpath = owner\n', id="a condition"),
    pytest.param("[url.https://github.com/New/]\n\tinsteadOf = https://github.com/RoJLD/\n", id="an old spelling"),
    pytest.param('[url "https://github.com/New/"]\n\tinsteadOf = https://"github.com/RoJLD/"\n', id="half quoted"),
    pytest.param('[include]\n\tpath = ow"ner"\n', id="a half-quoted path"),
    pytest.param('[url "https://github.com/New/"]\n\tinsteadOf = https://github.com/\\\nRoJLD/\n',
                 id="a line that goes on")])
def test_a_configuration_only_git_can_read_gives_no_name(git_repo, user_git, text):
    (user_git / "owner").write_text(OWNER, encoding="utf-8")
    (user_git / ".gitconfig").write_text(text, encoding="utf-8")
    assert actions.name_in_files(git_repo) == ""


def test_a_commit_made_in_a_folder_of_the_repo_has_its_items_and_its_adr(git_repo):
    work, log = git_repo / "notes" / "graph" / "nodes" / "work.yaml", git_repo / "notes" / "decisions.md"
    work.write_text(work.read_text(encoding="utf-8").replace("priority: P1", "priority: P0"), encoding="utf-8")
    log.write_text((log.read_text(encoding="utf-8") if log.is_file() else "# Decisions\n")
                   + "\n## 2026-10-30 — Raise it (ADR)\n\nBody.\n", encoding="utf-8")
    (git_repo / "src").mkdir()
    run_git(git_repo, "add", "-A")
    run_git(git_repo, "commit", "-qm", "Raise it")
    commit, adr = actions.from_tool_call("git commit -qm 'Raise it'", git_repo / "src", {}, META)
    assert commit["items"] == ["wi-a"] and adr["adr"]["title"] == "Raise it (ADR)"
    bare = {k: v for k, v in commit.items() if k != "items"}
    assert [a["kind"] for a in actions.completed(bare, [git_repo / "src"])] == ["commit", "adr"]


@pytest.mark.parametrize("ran", [".", "src", "apps/one"])
@pytest.mark.parametrize("log", ["notes/decisions.md", "apps/one/notes/decisions.md", "notes/decisions/adr-x.md",
                                 "apps/one/notes/decisions/adr-x.md"])
def test_an_adr_is_found_in_the_repos_log_and_in_the_log_of_the_folder_git_ran_in(git_repo, ran, log):
    """A project may sit in a folder of its repo, with a decision log of its own; the commit touches the log alone."""
    f = git_repo / log
    for d in (f.parent, git_repo / "src", git_repo / "apps" / "one"):
        d.mkdir(parents=True, exist_ok=True)
    head = "---\nformat: 1\nkind: adr\nat: 2026-10-30T10:00:00Z\n---\n" if f.name == "adr-x.md" else ""   # a fragment
    f.write_text((f.read_text(encoding="utf-8") if f.is_file() else head)
                 + "\n## 2026-10-30 — Decide it (ADR)\n\nBody.\n", encoding="utf-8")
    run_git(git_repo, "add", "-A")
    run_git(git_repo, "commit", "-qm", "Decide it")
    here, found = git_repo / ran, log.startswith("notes/") or ran == "apps/one"
    live = actions.from_tool_call("git commit -qm 'Decide it'", here, {}, META)
    assert [a["kind"] for a in live] == ["commit", *["adr"] * found]
    later = actions.completed(live[0], [here.resolve()])   # the hook's AR, when it had no time for the rest
    assert [a["kind"] for a in later] == ["commit", *["adr"] * found]
    assert all(a["adr"]["title"] == "Decide it (ADR)" for a in [*live[1:], *later[1:]])


def test_a_name_git_failed_to_give_is_asked_again(git_repo, monkeypatch, brain_home):
    """An error, not a lateness: the folder's name stands for one operation, not for the call."""
    _commit_tag_push(git_repo)
    real, asked = actions.git, []

    def git(d, *args, **kw):
        if args[0] == "remote" and not asked:
            return asked.append(d) or ""
        return real(d, *args, **kw)
    monkeypatch.setattr(actions, "git", git)
    ars = _live(git_repo, "git tag t0 && git tag t1 && git tag t2", "t0", "t1", "t2")
    assert [a["repo"] for a in ars] == ["repo", "RoJLD/demo", "RoJLD/demo"]


def test_a_folder_that_cannot_be_looked_at_costs_its_own_action_alone(git_repo, monkeypatch, brain_home):
    command = _commit_tag_push(git_repo)
    slow_git(monkeypatch, {"remote": 500})
    real = Path.exists

    def exists(path, **kw):   # Python before 3.14 raises for what is not "not found"
        if path.name == ".git":
            raise PermissionError(13, "Permission denied", str(path))
        return real(path, **kw)
    monkeypatch.setattr(Path, "exists", exists)
    assert actions.from_tool_call(command, git_repo, {}, META) == [] and len(_errors(brain_home)) == 3


@pytest.mark.parametrize("tags, slow", [(1, 7), (2, 5.5), (6, 3)])
def test_a_slow_first_lookup_is_done_again_in_the_time_left(git_repo, monkeypatch, brain_home, tags, slow):
    """A cold disk: the first lookup alone is slow, past its operation's part, and most of the time is not used."""
    _commit_tag_push(git_repo)
    names = [f"v{i}" for i in range(tags)]
    for name in names:
        run_git(git_repo, "tag", name)
    cold = []
    spent = timed_git(monkeypatch, lambda what, n: 0.1 if cold else cold.append(what) or slow)
    command = " && ".join(["git commit -qF message.txt", *(f"git tag {n}" for n in names), "git push -q"])
    ars = actions.from_tool_call(command, git_repo, {}, META)
    assert [a["kind"] for a in ars] == ["commit", *["tag"] * tags, "push"] and ars[0]["items"] == ["wi-a"]
    assert _errors(brain_home) == [] and round(spent(), 6) <= actions.HOOK_S


def test_a_dozen_slow_operations_record_what_their_time_allows(git_repo, monkeypatch, brain_home):
    """Twelve tags at two lookups of 1.9 s each: twelve equal parts would be too short for every one of them."""
    _commit_tag_push(git_repo)
    names = [f"t{i}" for i in range(12)]
    for name in names:
        run_git(git_repo, "tag", name)
    spent = timed_git(monkeypatch, lambda what, n: 1.9)
    ars = actions.from_tool_call(" && ".join(f"git tag {n}" for n in names), git_repo, {}, META)
    assert [a["tag"] for a in ars] == names[:8] and round(spent(), 6) <= actions.HOOK_S
    said = _errors(brain_home)
    assert len(said) == 4 and all(f"--kind tag --tag {n}, by hand" in line for n, line in zip(names[8:], said))


def _live(git_repo, command, *names):
    """What one call of ``command`` gives, each of ``names`` a tag of the repo."""
    for name in names:
        run_git(git_repo, "tag", name)
    return actions.from_tool_call(command, git_repo, {}, META)


@pytest.mark.parametrize("each", [0.8, 1.2])
def test_slow_commits_do_not_spend_the_time_of_what_the_hook_alone_records(git_repo, monkeypatch, brain_home, each):
    """One healthy repo whose git is only slow: the backfill completes a commit, nothing gives back a tag or a push."""
    _commit_tag_push(git_repo)
    spent = timed_git(monkeypatch, lambda what, n: each)
    ars = _live(git_repo, " && ".join([*(f"git commit -qm c{i}" for i in range(5)), "git tag v9", "git push -q"]))
    assert [a["kind"] for a in ars] == ["commit", "tag", "push"] and round(spent(), 6) <= actions.HOOK_S


@pytest.mark.parametrize("cold, each, commits", [(6, 2, 1), (9, 3, 0)])
def test_a_commit_at_the_end_does_not_spend_the_time_of_the_tags_put_off(git_repo, monkeypatch, brain_home, cold, each,
                                                                          commits):
    """The first lookup of a cold disk makes the first tag late: the commit after them all waits its turn."""
    _commit_tag_push(git_repo)
    first = []
    timed_git(monkeypatch, lambda what, n: each if first else first.append(what) or cold)
    names = [f"t{i}" for i in range(5)]
    ars = _live(git_repo, " && ".join([*(f"git tag {n}" for n in names), "git commit -qm x"]), *names)
    assert [a["kind"] for a in ars] == ["tag"] * 5 + ["commit"] * commits
    assert len(_errors(brain_home)) == 1   # the commit, without its items or not recorded


def test_a_commit_nothing_recorded_yet_keeps_its_turn(git_repo, monkeypatch, brain_home):
    """Its message is in a file: no transcript gives it back, any more than a tag."""
    _commit_tag_push(git_repo)
    seen = []
    timed_git(monkeypatch, lambda what, n: 500 if what not in seen and not seen.append(what) and len(seen) < 3 else 1.9)
    names = [f"t{i}" for i in range(8)]
    ars = _live(git_repo, " && ".join(["git commit -qF m.txt", *(f"git tag {n}" for n in names)]), *names)
    assert [a["kind"] for a in ars] == ["commit", *["tag"] * 6]


def test_the_items_of_a_commit_wait_for_the_tags(git_repo, monkeypatch, brain_home):
    """It is recorded without them, which the backfill completes: nothing gives back the tags put off."""
    _commit_tag_push(git_repo)
    timed_git(monkeypatch, lambda what, n: 500 if what == "show" or (what, n) == ("rev-parse", 1) else
              3 if what == "rev-parse" else 0.1)
    names = [f"t{i}" for i in range(6)]
    ars = _live(git_repo, " && ".join(["git commit -qF m.txt", *(f"git tag {n}" for n in names)]), *names)
    assert [a["kind"] for a in ars] == ["commit", *["tag"] * 4] and "items" not in ars[0]


def test_a_push_looked_at_too_late_is_said(git_repo, monkeypatch, brain_home):
    """Put off after another one that was late, it is looked for when the session has moved on: nobody can say."""
    _commit_tag_push(git_repo)
    run_git(git_repo, "branch", "side")
    timed_git(monkeypatch, lambda what, n: 500 if n == 1 else 0.1)
    assert _live(git_repo, "git push -q origin side && git push -q origin gone") == []
    first, second = _errors(brain_home)
    assert "--kind push --branch side, by hand" in first and "--kind push --branch gone, by hand" in second


def _timed_by_folder(monkeypatch, dead, healthy):
    """A git that hangs in the ``dead`` folders; elsewhere its lookups take ``healthy``'s seconds, the last one for
    good. The clock's time so far is returned by a call."""
    real, cost = actions.git, {}

    def git(d, *args, **kw):
        cost["now"] = 500 if Path(d) in dead else healthy[0] if len(healthy) == 1 else healthy.pop(0)
        return real(d, *args, **kw)
    spent = timed_git(monkeypatch, lambda what, n: cost["now"])
    monkeypatch.setattr(actions, "git", git)
    return spent


def test_a_commit_does_not_wait_for_another_folder(git_repo, tmp_path, monkeypatch, brain_home):
    """Four folders hang and spend their parts; the commit that follows has its own, in a folder with nothing late."""
    _commit_tag_push(git_repo)
    dead = [git_init(tmp_path / f"dead{i}") for i in range(4)]
    _timed_by_folder(monkeypatch, dead, [0.1])
    ars = _live(git_repo, " && ".join([*(f"git -C '{d.as_posix()}' tag x" for d in dead), "git commit -qF m.txt"]))
    assert [a["kind"] for a in ars] == ["commit"] and ars[0]["items"] == ["wi-a"]


def test_a_folder_that_hangs_twice_goes_after_the_others(git_repo, tmp_path, monkeypatch, brain_home):
    """Three tags in it, then two in a healthy repo whose first lookup is slow (a cold disk)."""
    _commit_tag_push(git_repo)
    dead = git_init(tmp_path / "dead")
    _timed_by_folder(monkeypatch, [dead], [9, 0.5])
    ars = _live(git_repo, " && ".join([*(f"git -C '{dead.as_posix()}' tag x{i}" for i in range(3)), "git tag t0",
                                       "git tag t1"]), "t0", "t1")
    assert [a["tag"] for a in ars] == ["t0", "t1"] and len(_errors(brain_home)) == 3


@pytest.mark.parametrize("hang", [5, 9])
def test_folders_that_hang_do_not_spend_a_healthy_ones_time(git_repo, tmp_path, monkeypatch, brain_home, hang):
    _commit_tag_push(git_repo)
    dead = [git_init(tmp_path / f"dead{i}") for i in range(hang)]
    spent = _timed_by_folder(monkeypatch, dead, [0.5])
    ars = _live(git_repo, " && ".join([*(f"git -C '{d.as_posix()}' tag x" for d in dead), "git tag v9"]))
    assert [a["tag"] for a in ars] == ["v9"] and round(spent(), 6) <= actions.HOOK_S
    assert len(_errors(brain_home)) == hang


def test_an_operation_put_off_that_is_not_found_is_not_said_late(git_repo, monkeypatch, brain_home):
    """Put off after a late one in its folder, then looked at: no such tag is an answer."""
    _commit_tag_push(git_repo)
    timed_git(monkeypatch, lambda what, n: 500 if (what, n) == ("rev-parse", 1) else 0.1)
    ars = _live(git_repo, "git tag t0 && git tag gone && git tag t1", "t0", "t1")
    assert [a["tag"] for a in ars] == ["t0", "t1"] and _errors(brain_home) == []


def test_the_second_tries_share_the_time_left(git_repo, monkeypatch, brain_home):
    """The first of six tags hangs, and again: the five put off after it still have their parts."""
    _commit_tag_push(git_repo)
    names = [f"t{i}" for i in range(6)]
    for name in names:
        run_git(git_repo, "tag", name)
    timed_git(monkeypatch, lambda what, n: 500 if what == "rev-parse" and n in (1, 2) else 0.1)
    ars = actions.from_tool_call(" && ".join(f"git tag {n}" for n in names), git_repo, {}, META)
    assert [a["tag"] for a in ars] == names[1:]
    (line,) = _errors(brain_home)
    assert "--kind tag --tag t0, by hand" in line


def test_a_head_only_git_can_say_has_its_part_of_the_time_too(git_repo, monkeypatch, brain_home):
    """Refs kept in another format, and a rev-parse that hangs: the three operations keep three parts of four."""
    command = _commit_tag_push(git_repo)
    monkeypatch.setattr(actions, "_ref", lambda folder, name: "")
    spent = timed_git(monkeypatch, lambda what, n: 500 if what == "rev-parse" else 0.1)
    given, of = [], actions._Waits.of
    monkeypatch.setattr(actions._Waits, "of", lambda self, d, t: given.append(of(self, d, t)) or given[-1])
    actions.from_tool_call(command, git_repo, {}, META)
    assert round(given[0], 6) == actions.HOOK_S / 4 and round(spent(), 6) <= actions.HOOK_S
    assert len(_errors(brain_home)) == 3   # each one said


@pytest.mark.parametrize("late", ["show", "log"])
def test_a_commit_looked_up_again_is_the_same_one(git_repo, monkeypatch, brain_home, late):
    """The hook runs beside the session, which makes another commit while the first lookup of this one hangs."""
    command = _commit_tag_push(git_repo)
    sha = run_git(git_repo, "rev-parse", "HEAD").strip()
    then = datetime.now(timezone.utc) + timedelta(seconds=5)

    def cost(what, n):
        if what == late and n == 1:
            monkeypatch.setenv("GIT_COMMITTER_DATE", then.isoformat())
            run_git(git_repo, "commit", "-q", "--allow-empty", "-m", "The next call's")
            return 25
        return 0.1
    timed_git(monkeypatch, cost)
    ars = actions.from_tool_call(command, git_repo, {}, META)
    assert [(a["kind"], a["sha"]) for a in ars] == [(k, sha) for k in ("commit", "tag", "push")]
    assert ars[0]["items"] == ["wi-a"] and _errors(brain_home) == []
    timed_git(monkeypatch, lambda what, n: 0.1)
    printed = {"stderr": "To https://github.com/RoJLD/demo.git\n * [new branch]      main -> main\n"}
    (push,) = actions.from_tool_call("git push -u origin main", git_repo, printed, META)
    assert push["sha"] == run_git(git_repo, "rev-parse", "HEAD").strip()


def test_head_is_read_in_the_files_as_git_says_it(git_repo, tmp_path, monkeypatch):
    run_git(git_repo, "worktree", "add", "-q", "-b", "feat/side", str(tmp_path / "side"))
    run_git(tmp_path / "side", "commit", "-q", "--allow-empty", "-m", "On the side")
    run_git(git_repo, "worktree", "add", "-q", "--detach", str(tmp_path / "none"))
    places = {"main": git_repo / "notes", "feat/side": tmp_path / "side", "HEAD": tmp_path / "none"}
    want = {b: {"branch": b, "sha": run_git(d, "rev-parse", "HEAD").strip()} for b, d in places.items()}
    asked = slow_git(monkeypatch, {})
    assert {b: actions._head(d) for b, d in places.items()} == want
    run_git(git_repo, "pack-refs", "--all")
    assert {b: actions._head(d) for b, d in places.items()} == want and asked == []
    assert actions._head(tmp_path) == {"branch": "", "sha": ""}   # no repo


@pytest.mark.skipif(os.name == "nt", reason="git writes no such link on Windows")
@pytest.mark.parametrize("packed", [False, True])
def test_a_head_that_is_a_symbolic_link_is_on_its_branch(git_repo, monkeypatch, brain_home, packed):
    """What git writes with core.preferSymlinkRefs: the commit keeps its branch, a push that prints nothing is seen."""
    command = _commit_tag_push(git_repo)
    if packed:
        run_git(git_repo, "pack-refs", "--all")
    head = git_repo / ".git" / "HEAD"
    head.unlink()
    head.symlink_to("refs/heads/main")
    assert run_git(git_repo, "rev-parse", "--abbrev-ref", "HEAD").strip() == "main"   # as git reads it
    sha = run_git(git_repo, "rev-parse", "HEAD").strip()
    asked = slow_git(monkeypatch, {})
    assert actions._head(git_repo) == {"branch": "main", "sha": sha} and asked == []
    commit, tag, push = actions.from_tool_call(command, git_repo, {}, META)
    assert commit["branch"] == push["branch"] == "main" and {a["sha"] for a in (commit, tag, push)} == {sha}


def test_a_head_that_is_a_link_to_no_ref_is_read_through_it(git_repo, tmp_path):
    """git follows such a link as any file: a HEAD kept elsewhere holds the same text."""
    want = actions._head(git_repo)
    head, kept = git_repo / ".git" / "HEAD", tmp_path / "kept-head"
    head.replace(kept)
    try:
        head.symlink_to(kept)
    except OSError:
        pytest.skip("no symbolic link here")
    assert actions._head(git_repo) == want and want["branch"] == "main"


def test_a_branch_that_names_another_is_said_as_git_says_it(git_repo, monkeypatch, brain_home):
    """A symbolic ref to a symbolic ref: HEAD is on the branch at the end of the chain."""
    command = _commit_tag_push(git_repo)
    run_git(git_repo, "symbolic-ref", "refs/heads/alias", "refs/heads/main")
    run_git(git_repo, "symbolic-ref", "HEAD", "refs/heads/alias")
    sha = run_git(git_repo, "rev-parse", "HEAD").strip()
    said = run_git(git_repo, "rev-parse", "--abbrev-ref", "HEAD").strip()
    assert actions._head(git_repo) == {"branch": said, "sha": sha} and said == "main"
    ars = actions.from_tool_call(command, git_repo, {}, META)
    assert [(a["kind"], a["sha"]) for a in ars] == [(k, sha) for k in ("commit", "tag", "push")]


def test_a_push_from_a_folder_that_is_gone_takes_no_other_repos_commit(git_repo, brain_home):
    """The session's checkout, removed, sat in a folder of another one, on a branch of the same name."""
    gone = git_repo / "worktrees" / "gone"
    assert actions._head(gone) == {"branch": "", "sha": ""}
    printed = {"stderr": "To https://github.com/RoJLD/other.git\n * [new branch]      main -> main\n"}
    (push,) = actions.from_tool_call("git push -u origin main", gone, printed, META)
    assert (push["repo"], push["branch"]) == ("RoJLD/other", "main") and "sha" not in push


def test_one_call_over_two_folders_reads_the_head_of_each(git_repo, tmp_path, monkeypatch, brain_home):
    _commit_tag_push(git_repo)
    side = tmp_path / "side"
    run_git(git_repo, "worktree", "add", "-q", "-b", "side", str(side))
    run_git(side, "commit", "-q", "--allow-empty", "-m", "On the side")
    run_git(git_repo, "update-ref", "refs/remotes/origin/side", "side")
    here, there = (run_git(d, "rev-parse", "HEAD").strip() for d in (git_repo, side))
    command = (f"git commit -qam 'Three in one' && git push -q && cd {side.as_posix()} && git commit -qm 'On the side' "
               f"&& git push -q origin HEAD && git -C {git_repo.as_posix()} tag v9")
    ars = actions.from_tool_call(command, git_repo, {}, META)
    assert [(a["kind"], a.get("branch", ""), a["sha"]) for a in ars] == [
        ("commit", "main", here), ("push", "main", here), ("commit", "side", there), ("push", "side", there),
        ("tag", "", here)] and _errors(brain_home) == []


def test_a_quiet_push_of_a_branch_head_is_not_on(git_repo, monkeypatch, brain_home):
    """Its own commit is recorded, not HEAD's; one whose remote-tracking ref is elsewhere was not pushed."""
    _commit_tag_push(git_repo)
    run_git(git_repo, "branch", "side", "HEAD~1")
    run_git(git_repo, "branch", "late", "HEAD~1")
    run_git(git_repo, "update-ref", "refs/remotes/origin/side", "side")
    run_git(git_repo, "update-ref", "refs/remotes/origin/late", "HEAD")
    (push,) = actions.from_tool_call("git push -q origin side && git push -q origin late", git_repo, {}, META)
    assert (push["branch"], push["sha"]) == ("side", run_git(git_repo, "rev-parse", "side").strip())
    assert push["sha"] != run_git(git_repo, "rev-parse", "HEAD").strip() and _errors(brain_home) == []


SWITCHED = [("git commit -qF m.txt && git push -q origin side", "log"), ("git commit -qm Mine && git push -q", "show"),
            ("git push -q && git tag v1", "rev-parse")]


def _switched(git_repo, monkeypatch, late, packed=False):
    """The state right after a commit on ``side`` and its push, beside a ``main`` whose tip is another session's and is
    pushed; the session goes back to main while the first ``late`` lookup hangs. Returns the commit's SHA."""
    _commit_tag_push(git_repo)
    run_git(git_repo, "checkout", "-q", "-b", "side")
    run_git(git_repo, "commit", "-q", "--allow-empty", "-m", "Mine")
    run_git(git_repo, "update-ref", "refs/remotes/origin/side", "HEAD")
    run_git(git_repo, "tag", "v1")
    if packed:
        run_git(git_repo, "pack-refs", "--all")
    sha = run_git(git_repo, "rev-parse", "HEAD").strip()

    def cost(what, n):
        if what == late and n == 1:
            run_git(git_repo, "checkout", "-q", "main")
            return 25
        return 0.1
    timed_git(monkeypatch, cost)
    return sha


@pytest.mark.parametrize("packed", [False, True])
@pytest.mark.parametrize("command, late", SWITCHED)
def test_a_branch_switched_since_is_not_the_operations(git_repo, monkeypatch, brain_home, command, late, packed):
    sha = _switched(git_repo, monkeypatch, late, packed)
    ars = actions.from_tool_call(command, git_repo, {}, META)
    made = [k for k in ("commit", "push", "tag") if f"git {k}" in command]
    assert sorted(a["kind"] for a in ars) == sorted(made) and _errors(brain_home) == []
    assert {a["sha"] for a in ars} == {sha} and {a.get("branch", "side") for a in ars} == {"side"}


@pytest.mark.parametrize("command, late", [*SWITCHED, (SWITCHED[1][0], "rev-parse")])
def test_a_head_the_files_do_not_say_is_asked_of_git_once(git_repo, monkeypatch, brain_home, command, late):
    """Refs kept in another format: git says HEAD, before any other lookup; late, what needs it is said, never read
    after the session has moved on."""
    sha = _switched(git_repo, monkeypatch, late)

    def unknown(d):
        raise ValueError(d)
    monkeypatch.setattr(actions, "_git_folders", unknown)
    ars = actions.from_tool_call(command, git_repo, {}, META)
    made, said = [k for k in ("commit", "push", "tag") if f"git {k}" in command], " ".join(_errors(brain_home))
    if late == "rev-parse":   # HEAD itself
        assert [a["kind"] for a in ars] == [k for k in made if k == "tag"]
        assert all(f"{k} of " in said for k in made if k != "tag") and "HEAD not read in time" in said
    else:
        assert sorted(a["kind"] for a in ars) == sorted(made) and said == ""
        assert {a.get("branch", "side") for a in ars} == {"side"}
    assert {a["sha"] for a in ars} <= {sha}


def test_a_push_not_seen_the_second_time_is_still_said(git_repo, monkeypatch, brain_home):
    """The pushed branch has moved on when the second look comes: that is not « nothing was pushed »."""
    _commit_tag_push(git_repo)
    run_git(git_repo, "checkout", "-q", "-b", "side")

    def cost(what, n):
        if n == 1:
            run_git(git_repo, "update-ref", "refs/remotes/origin/main", "HEAD~1")
            return 12
        return 0.1
    timed_git(monkeypatch, cost)
    assert actions.from_tool_call("git push -q origin main && git tag -d v9", git_repo, {}, META) == []
    assert "push of " in _errors(brain_home)[0] and "if it was made" in _errors(brain_home)[0]


def test_a_detached_head_is_on_no_branch(git_repo, monkeypatch):
    run_git(git_repo, "checkout", "-q", "--detach")
    run_git(git_repo, "commit", "-q", "--allow-empty", "-m", "On no branch")
    in_time = actions.from_tool_call("git commit -qm x", git_repo, {}, META)
    slow_git(monkeypatch, {"rev-parse": 500})
    (commit,) = actions.from_tool_call("git commit -qm x", git_repo, {}, META)
    assert "branch" not in commit and "branch" not in in_time[0]


def test_a_push_read_in_a_transcript_is_late_only_when_its_folder_was_needed(git_repo, tmp_path, monkeypatch):
    run_git(git_repo, "remote", "add", "origin", "https://github.com/RoJLD/demo.git")
    printed = " * [new branch]      main -> main\n"
    slow_git(monkeypatch, {"rev-parse": 500})
    got = {}
    for name, stdout in (("named", "To https://github.com/RoJLD/demo.git\n" + printed), ("not", printed)):
        t = tmp_path / f"{name}.jsonl"
        t.write_text("".join(json.dumps(r) + "\n" for r in _call(
            "toolu_p", "git push -u origin main", git_repo, "2026-10-30T10:00:00Z", "2026-10-30T10:00:10Z", stdout)),
            encoding="utf-8")
        history = actions.History()
        got[name] = [a["repo"] for a in actions.from_transcript(t, history=history)], [x.op for x in history.late]
    assert got == {"named": (["RoJLD/demo"], []), "not": ([], ["push"])}
