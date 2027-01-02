"""The lifecycle reports on a machine's branch (brain.stream.put_report and reports; LC-5): the real stream, on a bare
remote in a temporary folder. What a machine writes, what another reads after a fetch, what is said and never taken
for a report, and what a merge of the branch keeps."""

import json
import subprocess
from datetime import datetime, timedelta, timezone

import pytest
from brain import lifecycle, stream

T0 = datetime(2027, 3, 1, 9, 0, 0, tzinfo=timezone.utc)


def _stamp(at):
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


def _report(brick="notes", machine="alpha", at=T0, running="1.2.0", desired="1.2.0", ok=True):
    """A status report of an invented brick on an invented machine."""
    return lifecycle.report(brick, "status", started=_stamp(at), finished=_stamp(at), machine=machine, from_=running,
                            to=running, desired=desired,
                            steps=[lifecycle.step("read", ok, rc=0 if ok else 1, why="" if ok else "nothing there")])


@pytest.fixture
def remote(tmp_path):
    path = tmp_path / "planning.git"
    subprocess.run(["git", "init", "--bare", "--quiet", str(path)], check=True)
    return path


def _store(tmp_path, remote, machine, home=""):
    st = stream.Store(tmp_path / (home or machine) / "stream", str(remote), machine, True)
    st.home.mkdir(parents=True)
    subprocess.run(["git", "init", "--bare", "--quiet", str(st.repo)], check=True)
    return st


def _lines(st, brick):
    blob = stream._read_blob(st, stream.tip(st), stream.report_path(brick))
    return [json.loads(ln) for ln in blob.decode("utf-8").splitlines() if ln.strip()]


def test_a_report_is_one_line_of_its_brick_s_file_and_is_read_back(tmp_path, remote):
    st = _store(tmp_path, remote, "alpha")
    sha = stream.put_report(st, _report())
    assert sha and stream.tip(st) == sha
    assert stream.report_path("notes") == "reports/notes.jsonl"
    assert _lines(st, "notes") == [_report()]
    got = stream.reports(st, T0)
    assert got.last == {"alpha": {"notes": _report()}}
    assert got.unread == [] and got.refused == []


def test_an_unchanged_report_is_not_written_again_until_a_day_has_passed(tmp_path, remote):
    st = _store(tmp_path, remote, "alpha")
    stream.put_report(st, _report(), now=T0)
    tip = stream.tip(st)
    hour = T0 + timedelta(hours=1)
    assert stream.put_report(st, _report(at=hour), now=hour) == ""
    assert stream.tip(st) == tip
    # What it runs changed: written at once.
    assert stream.put_report(st, _report(at=hour, running="1.1.0"), now=hour)
    # The same again, a day later: one line says the machine still reports.
    later = hour + timedelta(hours=25)
    assert stream.put_report(st, _report(at=later, running="1.1.0"), now=later)
    assert [(r["from"], r["finished"]) for r in _lines(st, "notes")] == [
        ("1.2.0", _stamp(T0)), ("1.1.0", _stamp(hour)), ("1.1.0", _stamp(later))]
    assert stream.reports(st, later).last["alpha"]["notes"]["finished"] == _stamp(later)


def test_a_machine_writes_its_own_reports_and_nothing_that_is_not_one(tmp_path, remote):
    st = _store(tmp_path, remote, "alpha")
    with pytest.raises(stream.StreamError, match="holds the reports of alpha only"):
        stream.put_report(st, _report(machine="beta"))
    with pytest.raises(stream.StreamError, match="holds the reports of alpha only"):
        stream.put_report(st, dict(_report(), machine=None))
    with pytest.raises(stream.StreamError, match="not a lifecycle.report/v1 document"):
        stream.put_report(st, {"v": 1, "brick": "notes"})
    with pytest.raises(stream.StreamError, match="newer than this engine"):
        stream.put_report(st, dict(_report(), v=2))
    for brick in ("../notes", "a/b", "notes.lock", ""):
        with pytest.raises(stream.StreamError):
            stream.put_report(st, dict(_report(), brick=brick))
    assert stream.tip(st) == ""


def test_another_machine_reads_them_after_a_fetch(tmp_path, remote):
    alpha, beta = _store(tmp_path, remote, "alpha"), _store(tmp_path, remote, "beta")
    stream.put_report(alpha, _report("notes"))
    stream.put_report(alpha, _report("garden", ok=False))
    assert stream.push(alpha).pushed
    stream.put_report(beta, _report("notes", machine="beta", running="1.0.0"))
    assert stream.fetch(beta).fetched
    got = stream.reports(beta, T0)
    assert sorted(got.last) == ["alpha", "beta"]
    assert got.last["alpha"]["garden"]["ok"] is False
    assert (got.last["alpha"]["notes"]["from"], got.last["beta"]["notes"]["from"]) == ("1.2.0", "1.0.0")
    assert got.unread == [] and got.refused == []


def test_a_line_that_is_no_report_is_said_and_never_taken_for_one(tmp_path, remote):
    st = _store(tmp_path, remote, "alpha")
    path = stream.report_path("notes")
    stream.put_report(st, _report())
    for raw in (b"not json\n", stream._line(dict(_report(at=T0 + timedelta(hours=2)), v=2)),
                stream._line({"v": 1, "brick": "notes"}), stream._line(["a", "list"])):
        stream._append(st, path, raw, "a line from elsewhere")
    got = stream.reports(st, T0)
    assert got.last == {"alpha": {"notes": _report()}}   # the good line still stands, none of the others replaced it
    assert len(got.unread) == 4 and all(u.startswith("alpha/notes line ") for u in got.unread)
    said = " | ".join(got.unread)
    assert "not JSON" in said and "newer than this engine" in said and "not a lifecycle.report/v1 document" in said


def test_a_report_that_names_another_machine_or_another_brick_is_refused(tmp_path, remote):
    st = _store(tmp_path, remote, "alpha")
    stream._append(st, stream.report_path("notes"), stream._line(_report(machine="beta")), "elsewhere")
    stream._append(st, stream.report_path("notes"), stream._line(_report("garden")), "elsewhere")
    got = stream.reports(st, T0)
    assert got.last == {} and len(got.refused) == 2
    assert "on the branch of alpha: refused" in got.refused[0] and "'beta'" in got.refused[0]
    assert "in the file of notes" in got.refused[1]


def test_a_report_dated_in_the_future_is_never_the_newest_and_is_said_once(tmp_path, remote):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    st = _store(tmp_path, remote, "alpha")
    stream.put_report(st, _report(at=now - timedelta(days=1)), now=now - timedelta(days=1))
    for n in (1, 2, 3):   # a clock a year ahead wrote three
        late = now + timedelta(days=365, hours=n)
        assert stream.put_report(st, _report(at=late, running=f"9.9.{n}"), now=late)
    got = stream.reports(st)
    assert got.last == {"alpha": {"notes": _report(at=now - timedelta(days=1))}}
    assert len(got.unread) == 1 and got.unread[0].startswith("alpha/notes: 3 report(s) dated ") and got.refused == []


def test_the_report_written_once_the_clock_is_right_is_sound_and_the_newest(tmp_path, remote):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    st = _store(tmp_path, remote, "alpha")
    stream.put_report(st, _report(at=now + timedelta(days=365)), now=now + timedelta(days=365))
    assert stream.reports(st).last == {}   # none but that one: no word of this machine yet
    assert stream.put_report(st, _report(at=now), now=now)   # it says the same, and is written all the same
    assert _lines(st, "notes")[-1] == _report(at=now)
    assert stream.reports(st).last == {"alpha": {"notes": _report(at=now)}}
    soon = now + timedelta(minutes=5)
    assert stream.put_report(st, _report(at=soon), now=soon) == ""   # and the day's limit holds again


def test_a_clock_a_little_ahead_is_no_wrong_one_and_each_brick_is_said_on_its_own(tmp_path, remote):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    st = _store(tmp_path, remote, "alpha")
    for brick, minutes in (("notes", 50), ("garden", 70), ("orchard", 70)):
        at = now + timedelta(minutes=minutes)
        stream.put_report(st, _report(brick, at=at), now=at)
    got = stream.reports(st)
    assert list(got.last["alpha"]) == ["notes"]
    assert [u.split(":")[0] for u in got.unread] == ["alpha/garden", "alpha/orchard"]


def test_ahead_is_judged_by_the_now_it_is_given_not_by_this_machine_s_clock(tmp_path, remote):
    then = datetime(2020, 3, 1, 9, 0, 0, tzinfo=timezone.utc)   # past for every run of this test
    st = _store(tmp_path, remote, "alpha")
    stream.put_report(st, _report(at=then), now=then)
    late = then + timedelta(hours=2)
    assert stream.put_report(st, _report(at=late, running="9.9.9"), now=late)
    assert stream.reports(st, now=then).last["alpha"]["notes"] == _report(at=then)
    assert stream.reports(st, now=late).last["alpha"]["notes"]["from"] == "9.9.9"


def test_a_branch_that_moved_on_the_remote_keeps_the_reports_of_both_sides(tmp_path, remote):
    # The same machine from two stores (a reinstall, a second clone): each wrote a report the other lacks.
    first, second = _store(tmp_path, remote, "alpha", "one"), _store(tmp_path, remote, "alpha", "two")
    stream.put_report(second, _report("garden"))   # before the remote has the branch: nothing to start from
    stream.append(second, "beat", "s1", stream.beat_record("alpha/tool/main", at=_stamp(T0)))
    stream.put_report(first, _report("notes"))
    assert stream.push(first).pushed
    sync = stream.push(second)
    assert sync.pushed and sync.merged, sync
    assert sorted(stream.reports(second, T0).last["alpha"]) == ["garden", "notes"]
    assert len(stream.records(second, "beat").lines) == 1
