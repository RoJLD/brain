import json
import subprocess
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from conftest import git_init, run_git

from brain import actions, schema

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

def slow_git(monkeypatch, needs):
    """A git whose subcommands need this many seconds (``{"show": 8}``, "" for any other): one given less does not end
    in time, nobody really waiting. Returns the (subcommand, seconds given) of each call; ``needs`` may be changed."""
    real, given = subprocess.run, []

    def run(argv, **kw):
        if argv[:2] != ["git", "-C"] or not kw.get("timeout"):
            return real(argv, **kw)
        what = next(a for before, a in zip(argv[2:], argv[3:]) if "-c" not in (before, a))   # not its -c settings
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
    out = {"stderr": "To https://github.com/RoJLD/demo.git\n * [new branch]      main -> main\n"}
    (push,) = actions.from_tool_call("git push -u origin main", git_repo, out, META)
    assert push["refs"] == ["main -> main"] and "sha" not in push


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
