"""wi-brain-no-double-work, the second layer (brain.claimstart): the claim is taken by the work's start, the
session's first prompt (the UserPromptSubmit hook, brain.midsession), for the item its task names, with claims on;
a second worker on that item is told not to build it. Real git, a bare repository as the remote; invented seats and
sessions; the transcripts are a temporary CLAUDE_CONFIG_DIR's.

The claim is taken detached (wi-brain-claimstart-detached): the first prompt starts its job and waits on no git call;
the job writes its outcome, which the next prompt says. Here the job runs inline once the prompt returned (the
``jobs`` fixture holds what claims._spawn was given, :func:`_run` runs it); test_the_job_runs_as_a_process_of_its_own
runs its argv for real. The job's budget is checked on a clock of the test's own (_Clock), on which git's real time
does not count: no test fails on a slow git, only on one that hangs."""

import io
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import test_claims
from brain import budget, claims, claimstart, midsession
from conftest import hook_stderr, run_git
from test_capture import PLUGIN, _bash
from test_claims import SID_A, SID_B, _remote_refs
from test_midsession import _age

remote, seats = test_claims.remote, test_claims.seats   # the fixtures
ON, OFF = {"coordination": {"claims": "on"}}, {"coordination": {"claims": "off"}}
TASK = ("Background (from the session that started this one):\nRobin chose this lot; the coordinator merges.\n\n"
        "Task:\nLot, item `wi-a` (P1, size S). Context budget: 400k. Read wi-b first.\n")
BUDGET = claimstart.BUDGET
STARTED = "is being taken in the background"   # the first prompt's line


@pytest.fixture(autouse=True)
def jobs(monkeypatch):
    """The detached claims the prompt started (each one's argv), never a process here: :func:`_run` runs them."""
    started: list[list[str]] = []
    monkeypatch.setattr(claims, "_spawn", started.append)
    return started


def _run(jobs: list) -> None:
    """The started claims run inline, as their process would: its spec is the argv's last word."""
    while jobs:
        assert claimstart.job_main(jobs.pop(0)[-1]) == 0


def _claim(payload: dict, jobs: list, cfg_data=ON) -> str:
    """The first prompt's claim, its job run once the prompt returned: what the next prompt says ('' when nothing was
    started, and then the prompt said nothing either). The session judged first, as the hook does (<session>.claim):
    an outcome older than that judgement is no job's of this session."""
    judged = midsession.state_dir() / f"{payload['session_id']}{midsession.CLAIM_CHECKED}"
    judged.parent.mkdir(parents=True, exist_ok=True)
    judged.write_text("judged\n", encoding="utf-8")
    line = claimstart.at_start(payload, cfg_data=cfg_data)
    if not jobs:
        assert line == ""
        return ""
    assert STARTED in line and "brain claims --fresh" in line, line
    _run(jobs)
    said = midsession.claim_outcome(payload["session_id"])
    midsession.drop_claim_outcome(payload["session_id"])
    return said


class _Clock:
    """claims' and claimstart's clock, the test's own, and claims' subprocess.run on it: each push or fetch takes
    ``net`` seconds of it (a local call none), then the real git runs, its real time not counted; a call whose bound
    is shorter than its cost spends its bound and raises TimeoutExpired, as subprocess.run does, and git never runs.
    Nothing waits; ``given`` holds each git call's subcommand and bound."""

    def __init__(self, monkeypatch):
        self.now, self.net, self.given = 1000.0, 0.0, []
        mono = SimpleNamespace(monotonic=lambda: self.now)
        monkeypatch.setattr(claims, "time", mono)
        monkeypatch.setattr(claimstart, "time", mono)
        monkeypatch.setattr(claims, "subprocess", SimpleNamespace(
            run=self.run, TimeoutExpired=subprocess.TimeoutExpired,
            CREATE_NO_WINDOW=getattr(subprocess, "CREATE_NO_WINDOW", 0)))

    def run(self, cmd, *args, timeout, **kw):
        sub = cmd[3]   # git -C <repo> <subcommand> ...
        self.given.append((sub, timeout))
        cost = self.net if sub in ("push", "fetch") else 0.0
        if cost > timeout + 1e-9:   # a cost equal to its bound fits, whatever float the budget's sums left
            self.now += timeout
            raise subprocess.TimeoutExpired(cmd, timeout)
        self.now += cost
        return subprocess.run(cmd, *args, timeout=claims.GIT_TIMEOUT, **kw)

    def network(self) -> list:
        return [(sub, t) for sub, t in self.given if sub in ("push", "fetch")]


def _transcript(tmp_path, sid: str, turns: bool = False) -> None:
    """The session's transcript under the temporary CLAUDE_CONFIG_DIR: its first prompt only, or a turn already."""
    d = tmp_path / "claude-config" / "projects" / "lab"
    d.mkdir(parents=True, exist_ok=True)
    rows = [{"type": "user", "message": {"role": "user", "content": TASK}}]
    if turns:
        rows.append({"type": "assistant", "message": {"role": "assistant", "content": "ok"}})
    (d / f"{sid}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def _payload(repo, sid=SID_A, prompt=TASK) -> dict:
    return {"session_id": sid, "cwd": str(repo), "prompt": prompt, "hook_event_name": "UserPromptSubmit"}


def _side(task: str) -> str:
    return f"Background (from the session that started this one):\nwi-zz is done; the coordinator merges.\n\nTask:\n{task}"


def test_the_task_item_is_a_lots_and_never_a_coordinators_a_reviewers_or_the_owners():
    assert claimstart.task_of(TASK) == "wi-a"
    assert claimstart.task_of("# Brief — wi-brain-x\n\nGenerated by `brain brief`; the coordinator edits.") == "wi-brain-x"
    assert claimstart.task_of(_side("Bonjour,\n\nPeux-tu construire wi-a ?")) == "wi-a"   # a greeting skipped
    assert claimstart.task_of(_side("Implement spec-brain-x 3.2, the item wi-a.")) == "wi-a"   # a spec skipped
    assert claimstart.task_of(_side("A lot started by the coordinator: build wi-a.")) == "wi-a"   # a mention only
    assert claimstart.task_of(_side("Build the wi-a-* family.")) == ""   # a glob
    assert claimstart.task_of(_side("You are the successor coordinator: wi-a, wi-b wait.")) == ""
    assert claimstart.task_of(_side("Tu es le coordinateur de la vague : wi-a.")) == ""
    assert claimstart.task_of(_side("Review brain #494 (wi-a) for correctness.")) == ""   # a reviewer builds nothing
    assert claimstart.task_of("What blocks wi-a? Build it.") == ""   # the owner's own session: not a lot
    assert claimstart.task_of("Build wi-a.", env={"CLAUDE_CODE_CHILD_SESSION": "1"}) == "wi-a"   # the app's mark
    assert claimstart.task_of("Build wi-a.", env={"CLAUDE_CODE_CHILD_SESSION": "0"}) == ""


def test_the_first_prompt_claims_its_item_and_a_second_worker_is_told_not_to_build_it(remote, seats, tmp_path,
                                                                                         monkeypatch, jobs):
    a, _, bare = remote
    _transcript(tmp_path, SID_A)
    line = _claim(_payload(a.repo), jobs)
    assert line.startswith("Brain: claimed repo/wi-a for this session"), line
    (ref,) = _remote_refs(bare)
    assert ref == "refs/claims/repo/wi-a"
    held = claims.read(a)[0]
    assert (held.seat, held.session, held.note, held.branch) == ("box1/claude-code/main", SID_A, claimstart.NOTE,
                                                                 "main")
    assert any(r["session"] == SID_A for r in claims.held().values())   # the Stop hook renews it
    # another worker (another seat of the machine, its own session) starting on the same item
    _transcript(tmp_path, SID_B)
    monkeypatch.setenv("BRAIN_SEAT", "second")
    line = _claim(_payload(a.repo, SID_B), jobs)
    assert "is held by another worker" in line and "Do not build it" in line and "box1/claude-code/main" in line
    assert _remote_refs(bare) == {ref: held.sha}   # nothing taken, nothing moved
    # the same session's prompt again keeps its claim (a renew, as brain claim does), and brain claim --lot names it
    monkeypatch.delenv("BRAIN_SEAT")
    assert _claim(_payload(a.repo), jobs).startswith("Brain: claimed repo/wi-a")
    claims.take(a, "repo", ["wi-a"], seat="box1/claude-code/main", lot="lot-a", session=SID_A)
    assert claims.read(a)[0].lot == "lot-a"


def test_nothing_is_tried_off_after_a_turn_for_a_coordinator_or_a_closed_item(remote, seats, tmp_path, jobs):
    a, _, bare = remote
    _transcript(tmp_path, SID_A)
    assert claimstart.at_start(_payload(a.repo), cfg_data=OFF) == ""
    assert claimstart.at_start(_payload(a.repo, prompt="You are the coordinator: wi-a."), cfg_data=ON) == ""
    assert claimstart.at_start(_payload(a.repo, prompt=_side("Build wi-zz.")), cfg_data=ON) == ""   # not in the graph
    assert claimstart.at_start(_payload(a.repo, prompt="Build wi-a."), cfg_data=ON) == ""   # the owner's: no lot
    work = a.repo / "notes" / "graph" / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8").replace("{id: wi-a, type: WorkItem, status: todo",
                                                             "{id: wi-a, type: WorkItem, status: done"),
                    encoding="utf-8")
    assert claimstart.at_start(_payload(a.repo), cfg_data=ON) == ""   # done: nothing to claim
    _transcript(tmp_path, SID_A, turns=True)
    assert claimstart.at_start(_payload(a.repo, prompt=_side("Build wi-b.")), cfg_data=ON) == ""   # not the first prompt
    (tmp_path / "claude-config" / "projects" / "lab" / f"{SID_A}.jsonl").unlink()
    assert claimstart.at_start(_payload(a.repo, prompt=_side("Build wi-b.")), cfg_data=ON) == ""   # no transcript
    assert jobs == [] and _remote_refs(bare) == {}   # no job started


def test_a_remote_down_or_no_seat_says_the_claim_was_not_taken(remote, seats, brain_home, tmp_path, jobs):
    a, _, bare = remote
    _transcript(tmp_path, SID_A)
    run_git(a.repo, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    line = _claim(_payload(a.repo), jobs)
    assert "was not taken" in line and "brain claim wi-a --lot <lot>" in line and "fail closed" in line
    run_git(a.repo, "remote", "set-url", "origin", str(bare))
    (brain_home / "machine.json").write_text(json.dumps({"v": 1, "name": "box1"}), encoding="utf-8")
    line = _claim(_payload(a.repo), jobs)
    assert "was not taken" in line and "no seat" in line
    assert _remote_refs(bare) == {}


def test_the_prompt_waits_on_none_of_the_claims_git_calls_and_starts_it_detached(remote, seats, tmp_path,
                                                                                    monkeypatch, jobs):
    """The first prompt reads the graph and the transcript, starts the claim's job and returns: none of the claim's
    git calls (claims.git: its pushes and fetches) holds it (the measured claim, past its 6.5 s on all 7 loaded runs,
    held the prompt until wi-brain-claimstart-detached). The job is the Stop hook renewal's spawn (claims._spawn:
    detached, no console window), its spec the claim's target."""
    a, _, bare = remote
    _transcript(tmp_path, SID_A)

    def no_git(*args, **kw):
        raise AssertionError(f"the prompt ran git {args[1:2]}")
    monkeypatch.setattr(claims, "git", no_git)
    line = claimstart.at_start(_payload(a.repo), cfg_data=ON)
    assert line.startswith("Brain: the claim of repo/wi-a, this session's task, " + STARTED), line
    assert "`brain claims --fresh`" in line and "the next prompt or tool call" in line and "do not build it" in line
    (argv,) = jobs
    assert argv[0] == sys.executable and argv[1] == "-I"
    spec = json.loads(argv[-1])
    assert spec == {"session": SID_A, "cwd": str(a.repo), "item": "wi-a", "project": "repo",
                    "store": str(a.repo / "notes" / "graph")}
    assert _remote_refs(bare) == {}   # nothing taken yet: the job takes it


def test_the_job_runs_as_a_process_of_its_own(remote, seats, brain_home, tmp_path, jobs):
    """The spawn's argv run for real (not detached here, so the test waits on it): the engine of this checkout, the
    spec read from its argv, the claim taken and its outcome left for the next prompt."""
    a, _, bare = remote
    _transcript(tmp_path, SID_A)
    assert STARTED in claimstart.at_start(_payload(a.repo), cfg_data=ON)
    (argv,) = jobs
    r = subprocess.run(argv, capture_output=True, text=True, timeout=4 * claims.GIT_TIMEOUT)
    assert r.returncode == 0, r   # its output is not read (the detached job's goes nowhere): a coverage hook may speak
    assert list(_remote_refs(bare)) == ["refs/claims/repo/wi-a"]
    out = brain_home / "announce" / f"{SID_A}{midsession.CLAIM_OUTCOME}"
    assert out.read_text(encoding="utf-8").startswith("Brain: claimed repo/wi-a for this session")


def test_the_job_says_what_went_wrong_and_never_leaves_the_session_without_an_outcome(remote, seats, brain_home,
                                                                                       tmp_path, monkeypatch, jobs):
    a, _, bare = remote
    _transcript(tmp_path, SID_A)
    assert claimstart.job_main("not a spec") == 2   # nothing to say it to: logged
    assert "claim-detached" in (brain_home / "ledger" / "errors.log").read_text(encoding="utf-8")

    def boom(t, env=None):
        raise RuntimeError("boom")
    monkeypatch.setattr(claimstart, "take", boom)
    line = _claim(_payload(a.repo), jobs)
    assert "the claim of repo/wi-a, this session's task, was not taken (RuntimeError: boom)" in line, line
    assert "brain claim wi-a --lot <lot>" in line
    assert "RuntimeError: boom" in (brain_home / "ledger" / "errors.log").read_text(encoding="utf-8")


def test_the_outcome_is_removed_once_said_a_stale_one_ignored_and_old_ones_pruned(brain_home):
    """The hook's own file (no contract): written whole, read until the hook said it, then removed; one older than
    the session's judgement (<session>.claim, written before its job started), or with none, is no job's of this
    session: ignored and removed."""
    announce = brain_home / "announce"
    announce.mkdir(parents=True)
    judged = announce / f"{SID_A}{midsession.CLAIM_CHECKED}"
    judged.write_text("judged\n", encoding="utf-8")
    f = announce / f"{SID_A}{midsession.CLAIM_OUTCOME}"
    assert midsession.claim_outcome(SID_A) == ""   # none waits
    midsession.put_claim_outcome(SID_A, "Brain: claimed repo/wi-a")
    assert f.read_text(encoding="utf-8") == "Brain: claimed repo/wi-a\n"
    assert not list(announce.glob("*.tmp"))   # written whole: a prompt never reads half of it
    assert midsession.claim_outcome(SID_A) == "Brain: claimed repo/wi-a" and f.exists()   # read, kept until said
    midsession.drop_claim_outcome(SID_A)
    assert not f.exists() and midsession.claim_outcome(SID_A) == ""
    midsession.drop_claim_outcome(SID_A)   # already gone: nothing to say
    # stale: older than the session's judgement, or with none beside it
    midsession.put_claim_outcome(SID_A, "Brain: claimed repo/wi-a")
    t = judged.stat().st_mtime - 60
    os.utime(f, (t, t))
    assert midsession.claim_outcome(SID_A) == "" and not f.exists()
    midsession.put_claim_outcome(SID_B, "Brain: claimed repo/wi-a")
    assert midsession.claim_outcome(SID_B) == "" and not (announce / f"{SID_B}{midsession.CLAIM_OUTCOME}").exists()
    # pruned with the marks: a session that never prompted again
    midsession.put_claim_outcome(SID_A, "Brain: claimed repo/wi-a")
    old = __import__("time").time() - (midsession.KEEP_DAYS + 1) * 86400
    os.utime(f, (old, old))
    midsession._prune()
    assert not f.exists()


def test_a_job_that_dies_before_its_line_is_said_once_its_time_is_past(remote, seats, brain_home, tmp_path, jobs):
    """wi-brain-claim-job-watchdog: killed, it writes nothing itself."""
    a, *_others = remote
    _transcript(tmp_path, SID_A)
    judged = brain_home / "announce" / f"{SID_A}{midsession.CLAIM_CHECKED}"
    judged.parent.mkdir(parents=True, exist_ok=True)
    judged.write_text("judged\n", encoding="utf-8")
    assert STARTED in claimstart.at_start(_payload(a.repo), cfg_data=ON)
    assert midsession.claim_outcome(SID_A) == ""   # in time
    f = brain_home / "announce" / f"{SID_A}{midsession.CLAIM_PENDING}"
    f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), "until": 1}), encoding="utf-8")
    said = midsession.claim_outcome(SID_A)
    assert "was not taken" in said and "brain claims --fresh" in said
    midsession.put_claim_outcome(SID_A, "Brain: claimed repo/wi-a")   # late: the job's own line wins
    assert midsession.claim_outcome(SID_A) == "Brain: claimed repo/wi-a"
    midsession.drop_claim_outcome(SID_A)
    assert not f.exists() and midsession.claim_outcome(SID_A) == ""


def test_a_parallel_hooks_removal_is_no_error_and_a_refused_removal_is_tried_again(brain_home, monkeypatch):
    """Two hooks at once (parallel tool calls): the one that finds the outcome gone between its look and its read
    says nothing and logs nothing; a removal Windows refuses while a reader holds the file (PermissionError) is tried
    again, as its write is (brain.stateio), so the outcome is not said again at every call; one refused to the end is
    logged."""
    announce = brain_home / "announce"
    announce.mkdir(parents=True)
    (announce / f"{SID_A}{midsession.CLAIM_CHECKED}").write_text("judged\n", encoding="utf-8")
    f = announce / f"{SID_A}{midsession.CLAIM_OUTCOME}"
    log = brain_home / "ledger" / "errors.log"
    midsession.put_claim_outcome(SID_A, "Brain: claimed repo/wi-a")
    read = Path.read_text

    def taken(self, *a, **kw):   # the other hook removes it between this one's look and its read
        if self == f:
            Path.unlink(self)
        return read(self, *a, **kw)
    with monkeypatch.context() as m:
        m.setattr(Path, "read_text", taken)
        assert midsession.claim_outcome(SID_A) == ""
    assert not f.exists() and not (log.exists() and "claim-outcome" in log.read_text(encoding="utf-8"))
    monkeypatch.setattr("time.sleep", lambda s: None)
    unlink, refused = Path.unlink, []

    def held(self, *a, **kw):   # a reader holds it: Windows refuses the removal, then lets it go
        if self == f and len(refused) < 2:
            refused.append(self)
            raise PermissionError(13, "in use", str(self))
        return unlink(self, *a, **kw)
    midsession.put_claim_outcome(SID_A, "Brain: claimed repo/wi-a")
    with monkeypatch.context() as m:
        m.setattr(Path, "unlink", held)
        midsession.drop_claim_outcome(SID_A)
    assert len(refused) == 2 and not f.exists() and not log.exists()   # tried again: removed, nothing logged

    def locked(self, *a, **kw):
        if self == f:
            raise PermissionError(13, "in use", str(self))
        return unlink(self, *a, **kw)
    midsession.put_claim_outcome(SID_A, "Brain: claimed repo/wi-a")
    with monkeypatch.context() as m:
        m.setattr(Path, "unlink", locked)
        midsession.drop_claim_outcome(SID_A)
    assert f.exists() and "claim-outcome" in log.read_text(encoding="utf-8")   # refused to the end: logged


def test_a_job_that_cannot_start_is_said_at_once_as_not_taken(remote, seats, brain_home, tmp_path, monkeypatch):
    """No later prompt would say anything: the first prompt says the claim was not taken, and the log names it."""
    a, _, bare = remote
    _transcript(tmp_path, SID_A)

    def no_spawn(argv):
        raise OSError("no process")
    monkeypatch.setattr(claims, "_spawn", no_spawn)
    out = io.StringIO()
    with monkeypatch.context() as m:
        m.setattr("sys.stdout", out)
        midsession.hook_main(["UserPromptSubmit"], stdin=io.StringIO(json.dumps(_payload(a.repo))))
    said = json.loads(out.getvalue())["hookSpecificOutput"]["additionalContext"]
    assert "the claim of repo/wi-a, this session's task, was not taken (its background job did not start: OSError: " \
           "no process)" in said and "brain claim wi-a --lot <lot>" in said, said
    log = (brain_home / "ledger" / "errors.log").read_text(encoding="utf-8")
    assert "claim-detached" in log and f"repo/wi-a session {SID_A}" in log
    assert _remote_refs(bare) == {}


def test_an_outcome_left_unsaid_by_a_failing_prompt_is_said_at_the_next(remote, seats, brain_home, tmp_path,
                                                                        monkeypatch, jobs):
    a, _, _ = remote
    _transcript(tmp_path, SID_A)

    def hook(payload) -> str:
        out = io.StringIO()
        with monkeypatch.context() as m:
            m.setattr("sys.stdout", out)
            midsession.hook_main(["UserPromptSubmit"], stdin=io.StringIO(json.dumps(payload)))
        return out.getvalue()
    assert STARTED in hook(_payload(a.repo))
    _run(jobs)

    def broken(data):
        raise OSError("the queue cannot be read")
    with monkeypatch.context() as m:
        m.setattr(midsession, "check", broken)
        assert hook(_payload(a.repo, prompt="next")) == ""   # nothing printed: the error logged
    assert "Brain: claimed repo/wi-a" in hook(_payload(a.repo, prompt="again"))   # kept, said now
    assert hook(_payload(a.repo, prompt="then")) == ""


def test_a_line_the_job_cannot_leave_is_logged_with_its_text(remote, seats, brain_home, tmp_path, monkeypatch, jobs):
    a, _, bare = remote
    _transcript(tmp_path, SID_A)
    assert STARTED in claimstart.at_start(_payload(a.repo), cfg_data=ON)

    def refused(sid, line):
        raise PermissionError("the folder is locked")
    monkeypatch.setattr(midsession, "put_claim_outcome", refused)
    assert claimstart.job_main(jobs.pop()[-1]) == 1
    log = (brain_home / "ledger" / "errors.log").read_text(encoding="utf-8")
    assert "its line was not left for the session (PermissionError: the folder is locked): Brain: claimed repo/wi-a" \
        in log, log
    assert list(_remote_refs(bare)) == ["refs/claims/repo/wi-a"]   # the claim itself was taken: brain claims says it


@pytest.mark.parametrize("budget", [BUDGET, 6.4, 6.9])   # the real one, and two whose sums are not exact in binary
def test_the_jobs_budget_bounds_its_git_calls_on_a_clock_of_the_tests_own(budget, remote, seats, tmp_path,
                                                                         monkeypatch, jobs):
    """claimstart's BUDGET, the detached job's (and others, as a change of it would be), checked with no slow git and
    no real wait: each git call of the claim is bounded by it and its network calls (push, fetch) by what is left of
    it, so a git that outlasts it is named and the claim said not taken. Nothing waits on it but the job: it only
    keeps a hung git from holding it."""
    a, _, bare = remote
    monkeypatch.setattr(claimstart, "BUDGET", budget)
    whole, left = pytest.approx(budget), pytest.approx(budget - 2.0)   # any budget's sums, read on a float clock
    clock = _Clock(monkeypatch)
    clock.net = 2.0
    _transcript(tmp_path, SID_A)
    assert _claim(_payload(a.repo), jobs).startswith("Brain: claimed repo/wi-a")
    # the push had all of it, and the local calls after it keep their own bound (claims.Store: a claim whose push
    # landed late is recorded, not said lost)
    assert clock.network() == [("push", whole)] and [t for _, t in clock.given] == [whole] * len(clock.given)
    assert claims.read(a)[0].session == SID_A   # the claim itself reached the remote, not only its line
    # the same session's prompt again, a renew: its four network calls share the one deadline, the last just fits
    clock.given.clear()
    clock.net = budget / 4
    assert _claim(_payload(a.repo), jobs).startswith("Brain: claimed repo/wi-a")
    assert clock.network() == [(sub, pytest.approx(budget - i * clock.net))
                               for i, sub in enumerate(("push", "fetch", "fetch", "push"))]
    clock.net = 2.0
    # another worker: its push refused (2 s), then the fetch that names the holder, bounded by what the push left
    clock.given.clear()
    _transcript(tmp_path, SID_B)
    monkeypatch.setenv("BRAIN_SEAT", "second")
    line = _claim(_payload(a.repo, SID_B), jobs)
    assert "is held by another worker" in line and "box1/claude-code/main" in line, line
    assert clock.network() == [("push", whole), ("fetch", left)]
    # a push slower than the whole budget: cut at it and said (nothing on the remote, since the clock cuts it before
    # git runs; a real push cut late may have landed, claims.Store says)
    monkeypatch.delenv("BRAIN_SEAT")
    run_git(bare, "update-ref", "-d", "refs/claims/repo/wi-a")
    clock.net = budget + 1
    clock.given.clear()
    line = _claim(_payload(a.repo), jobs)
    assert "was not taken (git push did not answer in" in line, line
    assert clock.network() == [("push", whole)] and _remote_refs(bare) == {}


def test_the_prompt_hook_says_the_claim_at_the_next_prompt_once_and_judges_each_session_once(remote, seats,
                                                                                            brain_home, tmp_path,
                                                                                            monkeypatch, jobs):
    a, _, bare = remote
    _transcript(tmp_path, SID_A)   # two seats declared here, coordination.claims unset: claims on

    def hook(payload) -> dict:
        out = io.StringIO()
        with monkeypatch.context() as m:
            m.setattr("sys.stdout", out)
            assert midsession.hook_main(["UserPromptSubmit"], stdin=io.StringIO(json.dumps(payload))) == 0
        return json.loads(out.getvalue()) if out.getvalue() else {}
    said = hook(_payload(a.repo))["hookSpecificOutput"]["additionalContext"]
    assert "Brain: the claim of repo/wi-a, this session's task, " + STARTED in said and "claimed repo" not in said
    assert (brain_home / "announce" / f"{SID_A}.claim").is_file() and len(jobs) == 1
    assert _remote_refs(bare) == {}   # the prompt returned before the claim
    _run(jobs)
    outcome = brain_home / "announce" / f"{SID_A}{midsession.CLAIM_OUTCOME}"
    assert outcome.is_file()
    said = hook(_payload(a.repo, prompt="next"))["hookSpecificOutput"]["additionalContext"]
    assert said.startswith("Brain: claimed repo/wi-a for this session"), said   # said at the next prompt
    assert not outcome.exists() and hook(_payload(a.repo, prompt="again")) == {}   # once
    run_git(bare, "update-ref", "-d", "refs/claims/repo/wi-a")   # gone: a second judgement would claim it again
    assert "claim" not in json.dumps(hook(_payload(a.repo))) and jobs == [] and _remote_refs(bare) == {}
    assert hook(_payload(a.repo, SID_B, prompt="hello")) == {}   # names no item: judged, nothing claimed
    assert (brain_home / "announce" / f"{SID_B}.claim").is_file()   # its later prompts keep the fast path


def test_a_lot_whose_task_is_its_only_prompt_hears_the_claim_at_its_next_tool_call(remote, seats, brain_home,
                                                                                    tmp_path, monkeypatch, jobs):
    """A lot started by start_session or a brief gets its task as its only prompt, then runs on tool calls: the tool
    hook (brain.budget's, budget.sh leaving its fast path while the outcome waits) says it, once, as a prompt would; a
    subagent's call (the payload's own agent_id, not one inside the tool's input) leaves it to the main thread's; a
    tool call judges nothing and claims nothing."""
    a, _, bare = remote
    _transcript(tmp_path, SID_A)

    def hook(event, payload) -> dict:
        out = io.StringIO()
        main = midsession.hook_main if event == "UserPromptSubmit" else budget.hook_main
        with monkeypatch.context() as m:
            m.setattr("sys.stdout", out)
            assert main([event], stdin=io.StringIO(json.dumps(payload))) == 0
        return json.loads(out.getvalue()) if out.getvalue() else {}
    tool = {"session_id": SID_A, "cwd": str(a.repo), "hook_event_name": "PostToolUse", "tool_name": "Bash",
            "tool_input": {"command": "git status"}, "tool_response": {"stdout": "", "stderr": ""}}
    assert STARTED in hook("UserPromptSubmit", _payload(a.repo))["hookSpecificOutput"]["additionalContext"]
    assert hook("PostToolUse", tool) == {}   # the job not done yet: nothing to say
    _run(jobs)
    outcome = brain_home / "announce" / f"{SID_A}{midsession.CLAIM_OUTCOME}"
    assert hook("PostToolUse", {**tool, "agent_id": "ag-1"}) == {} and outcome.is_file()   # a subagent's call
    said = hook("PostToolUse", {**tool, "tool_input": {"agent_id": "ag-1"}})["hookSpecificOutput"]   # its input's
    assert said["additionalContext"].startswith("Brain: claimed repo/wi-a"), said   # key is no subagent's call
    midsession.put_claim_outcome(SID_A, said["additionalContext"])
    said = hook("PostToolUse", tool)["hookSpecificOutput"]   # no second prompt: the next tool call says it
    assert said["hookEventName"] == "PostToolUse"
    assert said["additionalContext"].startswith("Brain: claimed repo/wi-a for this session"), said
    assert not outcome.exists() and hook("PostToolUse", tool) == {}   # once
    assert hook("PostToolUse", {**tool, "session_id": SID_B, "tool_input": {"command": "build wi-a"}}) == {}
    assert not (brain_home / "announce" / f"{SID_B}.claim").exists() and jobs == []   # judges nothing
    assert set(_remote_refs(bare)) == {"refs/claims/repo/wi-a"}


def test_the_bash_fast_path_leaves_for_an_item_until_the_session_was_judged(tmp_path, brain_home):
    bash = _bash()
    if not bash:
        pytest.skip("no bash")
    root = tmp_path / "proj"
    (root / "notes" / "graph").mkdir(parents=True)
    (root / "notes" / "graph" / "schema.yaml").write_text("node_types: [DDR]\n", encoding="utf-8")
    (root / "records" / "ddr").mkdir(parents=True)
    plain = {"session_id": "s-1", "cwd": str(root), "hook_event_name": "UserPromptSubmit", "prompt": "hello"}
    _age(root / "records" / "ddr")
    midsession.baseline(plain)
    ran = tmp_path / "python-ran"
    fake = tmp_path / "fake-python"
    fake.write_text(f"#!/usr/bin/env bash\necho ran >> '{ran.as_posix()}'\n", encoding="utf-8", newline="\n")
    fake.chmod(0o755)

    def runs(payload) -> int:
        env = dict(os.environ, BRAIN_HOME=str(brain_home), BRAIN_PYTHON=fake.as_posix(), CLAUDE_PLUGIN_ROOT=str(PLUGIN))
        out = subprocess.run([bash, str(PLUGIN / "hooks" / "midsession.sh")], input=json.dumps(payload),
                             capture_output=True, text=True, env=env, timeout=60)
        assert out.returncode == 0 and hook_stderr(out) == ""
        return ran.read_text(encoding="utf-8").count("ran") if ran.exists() else 0
    assert runs(plain) == 0                                    # the fast path
    assert runs({**plain, "prompt": "Build wi-a."}) == 1       # an item named: Python judges its claim
    (brain_home / "announce" / "s-1.claim").write_text("judged\n", encoding="utf-8")
    assert runs({**plain, "prompt": "Build wi-a."}) == 1       # judged once: the fast path again
    outcome = brain_home / "announce" / f"s-1{midsession.CLAIM_OUTCOME}"
    midsession.put_claim_outcome("s-1", "Brain: claimed repo/wi-a")   # the detached claim done
    assert runs(plain) == 2                                    # its outcome waits: Python says it
    outcome.unlink()
    assert runs(plain) == 2                                    # said: the fast path again


def test_the_tool_hook_leaves_its_fast_path_while_the_outcome_waits_and_says_it_once(tmp_path, brain_home):
    """budget.sh, the PostToolUse hook: while <session>.claim-outcome waits it leaves its fast path and runs the
    watch's Python (hooks/budget.py, brain.budget.hook_main), which says it and removes it, with the budget watch off
    too (the outcome is no budget notice). A subagent's call, its own agent_id a top-level key before tool_input (as
    Claude Code writes the payload), keeps the fast path: no Python, the outcome kept for the main thread's next call;
    Python settles any other (an agent_id after tool_input, or inside it: a main-thread call, told); « agent_id » in a
    string value before tool_input is no key (bash matches the key form, quote and colon). budget.sh runs
    ``python -I``: the brain it imports is the
    interpreter's installed one, this checkout's in CI and in an editable install; an older one has no outcome to
    say, so the test is skipped when the installed brain is not this checkout's."""
    bash = _bash()
    if not bash:
        pytest.skip("no bash")
    installed = subprocess.run([sys.executable, "-I", "-c", "import brain; print(brain.__file__)"],
                               capture_output=True, text=True, timeout=60).stdout.strip()
    if not installed or Path(installed).resolve().parent != Path(midsession.__file__).resolve().parent:
        pytest.skip(f"python -I imports another brain ({installed or 'none'}) than this checkout's")
    payload = {"session_id": "s-1", "transcript_path": str(tmp_path / "s-1.jsonl"), "cwd": str(tmp_path),
               "hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}}
    ran = tmp_path / "python-ran"
    fake = tmp_path / "fake-python"
    fake.write_text(f"#!/usr/bin/env bash\necho ran >> '{ran.as_posix()}'\n", encoding="utf-8", newline="\n")
    fake.chmod(0o755)

    def run(payload, python=sys.executable, watch="0") -> dict:
        env = dict(os.environ, BRAIN_HOME=str(brain_home), BRAIN_PYTHON=python, CLAUDE_PLUGIN_ROOT=str(PLUGIN),
                   BRAIN_BUDGET_WATCH=watch)
        out = subprocess.run([bash, str(PLUGIN / "hooks" / "budget.sh")], input=json.dumps(payload),
                             capture_output=True, text=True, env=env, timeout=60)
        assert out.returncode == 0 and hook_stderr(out) == ""
        return json.loads(out.stdout) if out.stdout else {}

    def started() -> int:
        return ran.read_text(encoding="utf-8").count("ran") if ran.exists() else 0
    assert run(payload, fake.as_posix()) == {} and started() == 0   # no outcome, the watch off: no Python
    judged = brain_home / "announce" / f"s-1{midsession.CLAIM_CHECKED}"
    judged.parent.mkdir(parents=True, exist_ok=True)
    judged.write_text("judged\n", encoding="utf-8")
    midsession.put_claim_outcome("s-1", "Brain: claimed repo/wi-a for this session")
    outcome = brain_home / "announce" / f"s-1{midsession.CLAIM_OUTCOME}"
    assert run(payload, fake.as_posix()) == {} and started() == 1   # it waits: Python decides, the watch off too
    sub = {"session_id": "s-1", "transcript_path": payload["transcript_path"], "cwd": str(tmp_path),
           "agent_id": "ag-1", "agent_type": "general-purpose", "hook_event_name": "PostToolUse", "tool_name": "Bash",
           "tool_input": {"command": "ls"}, "tool_response": {"stdout": ""}}   # Claude Code's order: agent_id first
    assert run(sub, fake.as_posix()) == {} and started() == 1 and outcome.is_file()   # no Python, kept
    transcript = Path(payload["transcript_path"])
    transcript.write_text("", encoding="utf-8")
    mark = brain_home / "budget" / "s-1.mark"   # the watch on, its check not due: the fast path
    mark.parent.mkdir(parents=True, exist_ok=True)
    mark.write_text(f"{transcript.as_posix()}\n{budget.MARK_FORMAT}\n", encoding="utf-8", newline="\n")
    ahead = transcript.stat().st_mtime + 120
    os.utime(mark, (ahead, ahead))
    assert run(sub, fake.as_posix(), watch="1") == {} and started() == 1 and outcome.is_file()
    assert run({**payload, "agent_id": "ag-1"}) == {} and outcome.is_file()   # after tool_input: Python, left
    said = {"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                   "additionalContext": "Brain: claimed repo/wi-a for this session"}}
    assert run({**payload, "tool_input": {"command": "ls", "agent_id": "ag-1"}}) == said   # its input's key
    assert not outcome.exists()
    assert run(payload, fake.as_posix()) == {} and started() == 1   # said: the fast path again
    midsession.put_claim_outcome("s-1", "Brain: claimed repo/wi-a for this session")
    worded = {"session_id": "s-1", "transcript_path": payload["transcript_path"], "cwd": f'{tmp_path}"agent_id',
              "permission_mode": "agent_id", "hook_event_name": "PostToolUse", "tool_name": "Bash",
              "tool_input": {"command": "ls"}}   # "agent_id" in string values before tool_input: no key of its own
    assert run(worded) == said and not outcome.exists()   # a main-thread call: said
