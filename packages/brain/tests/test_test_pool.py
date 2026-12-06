"""wi-brain-test-semaphore (spec-brain-parallel-lots G7, the owner's PL-3): the machine's test-worker pool
(brain.testpool). The suites running at once take their -n workers from one pool under <BRAIN_HOME>/locks/tests: a run
takes what it asks for when free, shrinks to half or more, else waits and says who holds each slot; a holder whose pid
is gone is reclaimed; brain test, brain gate (through brain test) and brain ship's full suite take theirs. Fixtures
only, in the test's own BRAIN_HOME."""

import json
import os
import subprocess
import sys

import pytest
from brain import cli, filelock, governor, targeted, testpool, verdict
from brain.commands import test as test_cmd
from test_targeted import FILES, _head, _map


def _holder(workers: int, session: str = "local_other", pid: int | None = None, pstart: str | None = None,
            name: str = "held") -> dict:
    """A holder file in the pool's folder: this process by default (alive), or ``pid``."""
    pid = os.getpid() if pid is None else pid
    rec = {"format": 1, "pid": pid, "pstart": filelock.proc_start(pid) if pstart is None else pstart,
           "session": session, "host": filelock.host(), "workers": workers, "wanted": workers,
           "started": "2026-11-29T10:00:00Z", "what": "brain test in other", "token": name}
    d = testpool.folder()
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.json").write_text(json.dumps(rec), encoding="utf-8")
    return rec


def _dead() -> dict:
    """A process that ended: its pid and its start, read while its handle is still open (a pid Windows reuses since
    is then told apart by its start)."""
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait(timeout=60)
    return {"pid": p.pid, "pstart": filelock.proc_start(p.pid) or "1"}


def test_a_run_counts_its_workers_from_its_n():
    assert testpool.wanted("") == testpool.wanted(None) == testpool.wanted("0") == 1   # one process
    assert testpool.wanted("6") == 6 and testpool.wanted(" 12 ") == 12
    assert testpool.wanted("auto") == testpool.wanted("logical") == testpool.logical()   # counted high, never low
    assert testpool.wanted("many") == 1


def test_the_pool_is_the_config_key_else_the_logical_processors():
    assert testpool.total({}) == testpool.total({"test_workers": None}) == testpool.logical()
    assert testpool.total({"test_workers": 6}) == 6 and testpool.total({"test_workers": 0}) == 0


def test_the_config_keys_are_whole_numbers_with_defaults():
    lim, errors = governor.limits_of({})
    assert (lim["test_workers"], lim["app_working"], lim["app_starts_per_message"], errors) == (None, 5, 10, [])
    lim, errors = governor.limits_of({"test_workers": 12, "app_working": 4, "app_starts_per_message": 0})
    assert (lim["test_workers"], lim["app_working"], lim["app_starts_per_message"], errors) == (12, 4, 0, [])
    lim, errors = governor.limits_of({"test_workers": "x", "app_working": 4.5, "app_starts_per_message": -1})
    assert (lim["test_workers"], lim["app_working"], lim["app_starts_per_message"]) == (None, 5, 10)
    assert errors == ["usage.guard.test_workers: a whole number of 0 or more (or null: the logical processors)",
                      "usage.guard.app_working: a whole number of 0 or more",
                      "usage.guard.app_starts_per_message: a whole number of 0 or more"]
    assert governor.limits_of({"app_working": True})[1] == ["usage.guard.app_working: a whole number of 0 or more"]


def test_a_free_pool_gives_what_is_asked_and_the_holder_names_its_run(monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "local_me")
    with testpool.take(4, 16, what="brain test in lab") as slot:
        assert (slot.workers, slot.wanted, slot.total, slot.shrunk) == (4, 4, 16, False)
        (h,) = testpool.holders()
        assert (h["pid"], h["session"], h["workers"], h["what"]) == (os.getpid(), "local_me", 4, "brain test in lab")
        assert h["started"].endswith("Z") and h["format"] == 1
        assert testpool.describe(h).startswith(f"session local_me, pid {os.getpid()}, since ")
    assert testpool.holders() == [] and not list(testpool.folder().glob("*.json"))   # given back


def test_a_run_shrinks_to_half_or_more_and_is_capped_to_the_pool():
    _holder(10)
    with testpool.take(8, 16) as slot:   # 6 free, at least 4 to start
        assert (slot.workers, slot.wanted, slot.shrunk) == (6, 8, True)
    with testpool.take(32, 64) as slot:   # 54 free: all 32 asked
        assert (slot.workers, slot.shrunk) == (32, False)
    with pytest.raises(testpool.Timeout):   # asks more than the pool: capped to 16, and 6 free is under half of it
        testpool.take(40, 16, wait=0)
    (testpool.folder() / "held.json").unlink()
    with testpool.take(40, 16, wait=0) as slot:
        assert (slot.workers, slot.wanted) == (16, 40)


def test_a_full_pool_waits_says_who_holds_each_slot_then_takes_the_freed_one():
    _holder(14, session="local_busy")
    said, ticks = [], iter(range(1000))

    def sleep(_):
        (testpool.folder() / "held.json").unlink()   # the holder ends

    slot = testpool.take(8, 16, say=said.append, clock=lambda: float(next(ticks)), sleep=sleep)
    assert slot.workers == 8 and slot.waited > 0
    assert said[0] == "waiting for 4 test worker(s) (8 asked, at least 4 to start); test workers: 14 of 16 held, 2 free " \
                      f"(usage.guard.test_workers; {testpool.folder().as_posix()})"
    assert said[1].startswith(f"  session local_busy, pid {os.getpid()}, since 2026-11-29T10:00:00Z, 14 worker(s)")
    slot.release()


def test_the_claim_that_takes_a_slot_is_no_wait_for_one():
    """A free pool whose claim is slow on its own (its lock and files on a loaded Windows runner): no wait is said,
    though the whole take is counted (wi-brain-windows-ci-flakes: « 1 s waited for a test slot » on a green run)."""
    ticks = iter(range(0, 1000, 5))   # each read of the clock 5 s after the last

    slot = testpool.take(4, 16, clock=lambda: float(next(ticks)))
    assert (slot.workers, slot.waited, slot.took) == (4, 0.0, 5.0)
    slot.release()
    _holder(16)
    ticks = iter(range(0, 1000, 5))

    def sleep(_):
        (testpool.folder() / "held.json").unlink()   # the holder ends: the next round takes the slot
    slot = testpool.take(4, 16, clock=lambda: float(next(ticks)), sleep=sleep)
    assert slot.waited > 0 and slot.took > slot.waited   # a busy round is a wait; the claim that took it is not
    slot.release()


def test_no_slot_in_the_wait_is_a_timeout_that_names_the_holders():
    _holder(16)
    with pytest.raises(testpool.Timeout) as exc:
        testpool.take(2, 16, wait=0)
    assert exc.value.holders[0]["session"] == "local_other" and "(16 of 16 held)" in str(exc.value)
    with pytest.raises(testpool.Timeout):
        testpool.take(1, 16, wait=0, shrink=False)


def test_a_holder_whose_pid_is_gone_is_reclaimed():
    _holder(16, **_dead(), name="dead")
    _holder(2, pstart="1", name="reused")   # this pid, but another process's start: reused since
    slot = testpool.take(8, 16, wait=0)
    assert slot.workers == 8 and {h.get("token") for h in slot.reclaimed} >= {"dead"}
    assert not (testpool.folder() / "dead.json").exists()
    slot.release()


def test_a_holder_that_could_not_be_removed_is_marked_released_and_reclaimed(monkeypatch):
    slot = testpool.take(4, 16)
    path = slot.path
    real = filelock.retry

    def refuse(fn, *args):
        if getattr(fn, "__name__", "") == "unlink":
            raise PermissionError("in use")
        return real(fn, *args)
    with monkeypatch.context() as m:
        m.setattr(filelock, "retry", refuse)
        slot.release()
    assert path.exists() and json.loads(path.read_text(encoding="utf-8"))["released"] is True
    assert testpool.holders() == [] and not path.exists()   # the next reader reclaims it


def test_no_pool_or_an_unusable_one_runs_without_a_slot(monkeypatch):
    slot = testpool.take(4, 0)
    assert slot.path is None and slot.workers == 4 and "test_workers is 0" in slot.note
    monkeypatch.setattr(filelock, "on_network", lambda p: True)
    slot = testpool.take(4, 16)
    assert slot.path is None and "cannot be used here" in slot.note and not testpool.folder().exists()


def test_the_configured_pool_reads_the_config_and_falls_back(monkeypatch):
    monkeypatch.setattr(governor, "settings", lambda cwd: {"limits": dict(governor.DEFAULTS, test_workers=3)})
    assert testpool.configured("x") == 3
    monkeypatch.setattr(governor, "settings", lambda cwd: 1 / 0)
    assert testpool.configured("x") == testpool.logical()


# --- brain test ---

@pytest.fixture
def lab(make_repo, tmp_path, monkeypatch):
    """The targeted tests' small repo, its map, a pool of 8 and pytest's run recorded instead of started."""
    monkeypatch.setattr(verdict.tempfile, "tempdir", str(tmp_path / "tmp"))
    (tmp_path / "tmp").mkdir()
    monkeypatch.setattr(testpool, "configured", lambda cwd="": 8)
    repo = make_repo("lab", FILES)
    m = tmp_path / "map.json"
    m.write_text(json.dumps(_map(_head(repo))), encoding="utf-8")
    make_repo.write(repo, {"tests/test_other.py": "def test_other():\n    assert True\n"})
    runs = []

    def fake_run(top, tests, python="", workers="", extra=None, echo=print, quiet_stdout=False):
        runs.append({"workers": workers, "held": testpool.held(testpool.holders())})
        return 0
    monkeypatch.setattr(targeted, "run", fake_run)

    def run(*more):
        return cli.main(["test", "--changed", "--repo-dir", str(repo), "--map", str(m), *more])
    run.runs = runs
    return run


def test_brain_test_holds_its_slot_while_pytest_runs(lab, capsys):
    assert lab("-n", "4") == 0
    assert lab.runs == [{"workers": "4", "held": 4}] and testpool.holders() == []
    assert "brain test: 4 test worker(s) of the pool's 8 taken" in capsys.readouterr().err


def test_brain_test_lowers_its_n_to_what_the_pool_gives(lab, capsys):
    _holder(5)
    assert lab("-n", "6") == 0   # 3 free, half of 6 is 3
    assert lab.runs == [{"workers": "3", "held": 8}]
    assert "(asked 6: -n 3)" in capsys.readouterr().err


def test_brain_test_waits_its_slot_wait_then_says_who_holds_the_pool(lab, capsys):
    _holder(8, session="local_busy")
    assert lab("-n", "4", "--slot-wait", "0.1") == 124
    err = capsys.readouterr().err
    assert lab.runs == [] and "no test slot of 4 worker(s) freed" in err and "session local_busy, pid" in err
    assert "brain test: waiting for 2 test worker(s)" in err and "(brain test --slots; --slot-wait waits longer)" in err


def test_brain_test_counts_a_n_given_in_pytests_own_arguments(lab, capsys):
    _holder(5)
    assert lab("--", "-x", "-n", "6") == 0
    assert lab.runs == [{"workers": "3", "held": 8}]   # counted 6, shrunk to the 3 free
    assert lab("--", "--numprocesses=2") == 0 and lab.runs[-1] == {"workers": "2", "held": 7}
    import argparse
    args = argparse.Namespace(workers="", pytest_args=["--", "-n4", "-q"])
    assert test_cmd._extra(args) == ["-q"] and args.workers == "4"


def test_brain_test_json_says_a_slot_that_never_freed(lab, capsys):
    _holder(8)
    assert lab("-n", "2", "--slot-wait", "0.1", "--json") == 124
    out = json.loads(capsys.readouterr().out)
    assert (out["ran"], out["rc"], out["slot"]) == (0, 124, None) and "no test slot of 2 worker(s)" in out["error"]


def test_brain_test_verdict_counts_the_wait_in_its_deadline(lab, capsys):
    _holder(8)
    assert lab("--verdict", "--deadline", "0.2", "--json") == 124
    out = json.loads(capsys.readouterr().out)
    assert out["stopped"] and out["slot"] is None and "waited for a test slot" in out["verdict"][0]
    assert out["verdict"][0].startswith("test: TIMEOUT stopped at the deadline (0 s)")


def test_brain_test_slots_says_who_holds_each_slot(lab, capsys):
    _holder(3, session="local_a", name="a")
    _holder(2, **_dead(), name="gone")
    assert cli.main(["test", "--slots"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("test workers: 3 of 8 held, 5 free (usage.guard.test_workers; ")
    assert out[1].startswith(f"  session local_a, pid {os.getpid()}, since 2026-11-29T10:00:00Z, 3 worker(s)")
    assert out[2] == "  1 stale holder(s) reclaimed (their pid gone)"
    assert cli.main(["test", "--slots", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert (data["total"], data["held"], data["free"], data["reclaimed"]) == (8, 3, 5, 0)
    assert data["holders"][0]["session"] == "local_a"


def test_the_workers_passed_to_pytest(tmp_path):
    import argparse
    args = argparse.Namespace(workers="auto")
    full = testpool.Slot(tmp_path / "x.json", testpool.logical(), testpool.logical(), 64)
    assert test_cmd._workers(args, full) == "auto"   # all given: xdist's own count kept
    assert test_cmd._workers(args, testpool.Slot(tmp_path / "x.json", 2, testpool.logical() + 1, 2)) == "2"
    assert test_cmd._workers(args, testpool.Slot(None, 9, 9, 0)) == "auto"   # no pool: as asked
