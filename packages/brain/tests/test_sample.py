"""brain sample (wi-brain-sample-manual; spec-brain-perf-observatory slice 1): the machine's counters and one process
snapshot every S for D, one JSON line a sample (sample.schema.json, v 1), then the peaks; a measure not readable is
left out, never 0; process names only."""

import json
import os
import time
from collections import namedtuple
from pathlib import Path

import pytest

from brain import cli, resources, sample, schema

FIXTURES = Path(__file__).parent / "fixtures" / "formats" / "sample" / "v1"
Usage = namedtuple("Usage", "total used free")


def _valid(line: dict) -> dict:
    errors, unknown = schema.validate("sample", line, schema.STRICT)
    assert errors == [] and unknown == [], (errors, unknown)
    return line


# --- the process snapshot ---

def _proc(pid, ppid, name, cpu, rss_mb, created=1):
    return (pid, created), (pid, ppid, name, cpu, rss_mb * sample.MIB)


def _table(*procs):
    return dict(_proc(*p) for p in procs)


def test_the_top_processes_by_cpu_and_by_memory_with_their_ancestors():
    before = _table((0, 0, "Idle", 900.0, 0), (1, 0, "init", 1.0, 5), (10, 1, "claude.exe", 10.0, 300),
                    (11, 10, "bash.exe", 0.0, 4), (12, 11, "python.exe", 2.0, 60), (20, 1, "render.exe", 50.0, 3000),
                    (30, 1, "idle-app.exe", 1.0, 1))
    after = _table((0, 0, "Idle", 990.0, 0), (1, 0, "init", 1.0, 5), (10, 1, "claude.exe", 10.5, 300),
                   (11, 10, "bash.exe", 0.0, 4), (12, 11, "python.exe", 6.0, 80), (20, 1, "render.exe", 58.0, 3000),
                   (30, 1, "idle-app.exe", 1.0, 1), (40, 12, "git.exe", 0.4, 10, 7))   # git started meanwhile
    rows = sample.notable(before, after, seconds=10.0, cores=2, top=2)
    by = {r["pid"]: r for r in rows}
    # by CPU: render (8 s of 20 core-seconds) and python (4 s); by memory: render and claude; the ancestors besides
    assert sorted(by) == [1, 10, 11, 12, 20]
    assert by[20] == {"pid": 20, "ppid": 1, "name": "render.exe", "cpu_pct": 40.0, "rss_mb": 3000.0}
    assert by[12]["cpu_pct"] == 20.0 and by[11]["cpu_pct"] == 0.0     # bash: an ancestor, its own numbers
    assert 0 not in by and 30 not in by                               # Idle never; an idle small process not kept
    rows = sample.notable(before, after, seconds=10.0, cores=2, top=5)
    assert {r["pid"]: r["cpu_pct"] for r in rows}[40] == 2.0          # new: all its CPU time is the interval's


def test_a_reused_pid_and_a_parent_loop_do_not_hang():
    after = _table((5, 6, "a.exe", 3.0, 10, 9), (6, 5, "b.exe", 0.0, 1))
    before = _table((5, 1, "old.exe", 2.5, 10, 1))                    # the same pid, another process (created 1)
    rows = sample.notable(before, after, seconds=1.0, cores=1, top=1)
    assert [r["pid"] for r in rows] == [5, 6] and rows[0]["cpu_pct"] == 100.0   # clamped to the interval


def test_the_snapshot_of_this_system():
    got = sample.snapshot(resources._psutil())
    if got is None:
        pytest.skip("neither Windows nor psutil")
    source, procs = got
    assert source == ("ntquery" if os.name == "nt" else "psutil")
    mine = [p for p in procs.values() if p[0] == os.getpid()]
    assert len(mine) == 1 and mine[0][1] == os.getppid() and mine[0][3] > 0 and mine[0][4] > 1 << 20
    assert len(procs) > 3


# --- one sample ---

@pytest.fixture
def machine(monkeypatch):
    """A machine of fakes: two snapshots, counters that grow, two drives (one unreadable)."""
    snaps = iter([("ntquery", _table((1, 0, "init", 1.0, 5), (10, 1, "claude.exe", 1.0, 400))),
                  ("ntquery", _table((1, 0, "init", 1.0, 5), (10, 1, "claude.exe", 3.0, 420)))])
    cpu = iter([(100.0, 200.0), (130.0, 240.0)])
    net = iter([({"eth": (1000, 500)}, None), ({"eth": (11000, 2500)}, None)])
    monkeypatch.setattr(sample, "snapshot", lambda ps=None: next(snaps))
    monkeypatch.setattr(sample, "drives", lambda ps=None: ["C:\\", "Z:\\"])
    monkeypatch.setattr(sample.shutil, "disk_usage",
                        lambda p: Usage(100 * sample.GIB, 75 * sample.GIB, 25 * sample.GIB) if p == "C:\\"
                        else (_ for _ in ()).throw(OSError("not ready")))
    monkeypatch.setattr(resources, "_cpu_times", lambda ps=None: next(cpu))
    monkeypatch.setattr(resources, "_net_counters", lambda ps=None: next(net))
    monkeypatch.setattr(resources, "_memory", lambda ps=None: {
        "committed_pct": 61.5, "commit_total": 20 * sample.GIB, "commit_limit": 32 * sample.GIB,
        "total": 16 * sample.GIB, "available": 6 * sample.GIB, "nonpaged": None})
    now = [1000.0]
    monkeypatch.setattr(sample.time, "monotonic", lambda: now[0])   # the time module: resources' clock too
    rec = sample.Recorder(ps=None)
    rec.cores = rec.machine.cores = 2
    rec.now = now
    return rec


def test_a_sample_line(machine):
    machine.prime()
    machine.now[0] = 1002.0
    line = _valid(machine.take())
    assert line["v"] == 1 and line["kind"] == "sample" and line["host"] and line["interval_s"] == 2.0
    assert line["cpu"] == {"pct": 25.0, "cores": 2}                     # no psutil: no busiest core
    assert line["memory"] == {"committed_pct": 61.5, "commit_mb": 20480, "commit_limit_mb": 32768,
                              "total_mb": 16384, "available_mb": 6144}
    assert line["disks"] == [{"path": "C:\\", "free_gb": 25.0, "total_gb": 100.0, "used_pct": 75.0}]
    assert line["network"] == {"up_bps": 1000, "down_bps": 5000}
    assert "disk_io" not in line                                        # no psutil: unknown, not 0
    assert line["processes"]["source"] == "ntquery" and line["processes"]["count"] == 2
    assert {r["pid"]: r["cpu_pct"] for r in line["processes"]["rows"]} == {1: 0.0, 10: 50.0}
    assert line["cost_ms"] >= 0


def test_a_measure_not_readable_is_left_out(monkeypatch):
    monkeypatch.setattr(sample, "snapshot", lambda ps=None: None)
    monkeypatch.setattr(sample, "drives", lambda ps=None: [])
    monkeypatch.setattr(resources, "_cpu_times", lambda ps=None: None)
    monkeypatch.setattr(resources, "_net_counters", lambda ps=None: None)
    monkeypatch.setattr(resources, "_memory", lambda ps=None: {"committed_pct": None, "total": None})
    rec = sample.Recorder(ps=None)
    rec.prime()
    line = _valid(rec.take())
    assert line["cpu"] == {"cores": rec.cores} and line["memory"] == {} and line["network"] == {}
    assert "processes" not in line and line["disks"] == []


# --- recording ---

class FakeRecorder:
    def __init__(self, stop_at=None):
        self.n, self.stop_at = 0, stop_at

    def prime(self):
        pass

    def take(self):
        self.n += 1
        if self.n == self.stop_at:
            raise KeyboardInterrupt
        return {"v": 1, "kind": "sample", "at": f"2026-12-05T10:00:0{self.n}.000Z", "host": "h",
                "cpu": {"pct": 10.0 * self.n}}


def test_record_takes_one_sample_an_interval_and_stops_on_ctrl_c():
    now, waits = [0.0], []

    def sleep(s):
        waits.append(round(s, 3))
        now[0] += s
    written = []
    lines, stopped = sample.record(10.0, 5.0, written.append, FakeRecorder(), sleep=sleep, clock=lambda: now[0])
    assert (len(lines), stopped, written, waits) == (2, False, lines, [5.0, 5.0])
    lines, stopped = sample.record(60.0, 5.0, written.append, FakeRecorder(stop_at=3), sleep=sleep,
                                   clock=lambda: now[0])
    assert len(lines) == 2 and stopped                                 # what was taken stays
    lines, _ = sample.record(2.0, 5.0, lambda line: None, FakeRecorder(), sleep=sleep, clock=lambda: now[0])
    assert len(lines) == 1                                              # one sample at least
    with pytest.raises(sample.SampleError, match="1 s at least"):
        sample.record(10.0, 0.5, print, FakeRecorder())


def test_durations():
    assert sample.seconds("5s", "--every") == 5.0 and sample.seconds("10m", "--for") == 600.0
    assert sample.seconds("2", "--every") == 2.0 and sample.seconds("1h", "--for") == 3600.0
    for bad in ("0", "abc", "-5s", ""):
        with pytest.raises(sample.SampleError):
            sample.seconds(bad, "--for")


# --- reading back ---

def test_the_peaks_of_a_recording(tmp_path):
    f = tmp_path / "s.jsonl"
    lines = [{"v": 1, "kind": "sample", "at": "t1", "host": "h", "cpu": {"pct": 20.0},
              "memory": {"committed_pct": 50.0, "available_mb": 8000}, "cost_ms": 20.0},
             {"v": 1, "kind": "sample", "at": "t2", "host": "h", "cpu": {"pct": 95.5, "max_core_pct": 100.0},
              "memory": {"committed_pct": 70.0, "available_mb": 3000}, "cost_ms": 30.0,
              "processes": {"rows": [{"pid": 1, "name": "init", "cpu_pct": 0.0},
                                     {"pid": 7, "name": "pytest.exe", "cpu_pct": 60.0},
                                     {"pid": 8, "name": "MsMpEng.exe", "cpu_pct": 20.0}]}},
             {"v": 2, "kind": "sample", "at": "t3", "cpu": {"pct": 100.0}},        # a newer brain's: skipped
             {"v": 1, "kind": "aggregate", "at": "t4", "cpu": {"pct": 100.0}}]     # another kind: skipped
    f.write_text("\n".join(json.dumps(x) for x in lines) + "\nnot json\n", encoding="utf-8")
    doc = sample.peaks(sample.read(f))
    assert doc["samples"] == 2 and (doc["first"], doc["last"], doc["hosts"]) == ("t1", "t2", ["h"])
    assert doc["peaks"]["cpu_pct"] == {"value": 95.5, "at": "t2", "top": [
        {"name": "pytest.exe", "pid": 7, "cpu_pct": 60.0}, {"name": "MsMpEng.exe", "pid": 8, "cpu_pct": 20.0},
        {"name": "init", "pid": 1, "cpu_pct": 0.0}]}
    assert doc["peaks"]["committed_pct"]["value"] == 70.0 and doc["least_available_mb"] == {"value": 3000, "at": "t2"}
    assert "read_bps" not in doc["peaks"] and doc["cost_ms"] == {"median": 25.0, "max": 30.0}   # unknown, not 0
    text = "\n".join(sample.render(doc))
    assert "CPU               peak 95.5 % at t2 (on top: pytest.exe 60 %" in text
    assert "disk read         unknown" in text and "least 3000 MiB" in text
    assert sample.render(sample.peaks([])) == ["brain sample: no sample"]
    with pytest.raises(sample.SampleError):
        sample.read(tmp_path / "missing.jsonl")


# --- the format ---

def test_the_fixtures():
    """v 1: the older line (a machine without psutil: no busiest core, no disk I/O) reads clean; the newer one's
    keys (a GPU, an hourly aggregate's) are skipped by a reader and allowed by the schema; a v 2 line is refused."""
    for which in ("older", "newer"):
        f = FIXTURES / f"{which}.jsonl"
        got = sample.read(f)
        assert got and all(_valid(x) for x in got)
        assert sample.peaks(got)["peaks"]["cpu_pct"]["value"] > 0
        assert schema.check("sample", {**got[0], "v": 2})[0]


def test_a_real_sample_is_valid():
    rec = sample.Recorder()
    rec.prime()
    time.sleep(0.2)   # an interval: Windows' monotonic clock ticks every ~16 ms, and every rate needs one
    line = _valid(rec.take())
    assert line["cpu"]["cores"] >= 1 and line["cost_ms"] > 0
    if "processes" in line:
        assert line["processes"]["count"] > 1 and isinstance(line["processes"].get("rows"), list)
        assert all("cmdline" not in r for r in line["processes"]["rows"])   # names only


# --- the command ---

def test_the_command_writes_its_lines_then_the_peaks(tmp_path, capsys):
    out = tmp_path / "rec" / "suite.jsonl"
    assert cli.main(["sample", "--for", "1s", "--every", "1s", "--out", str(out)]) == 0
    (line,) = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
    assert _valid(line)["kind"] == "sample"
    assert capsys.readouterr().out.startswith("brain sample: 1 sample(s)")
    assert cli.main(["sample", "--read", str(out), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["samples"] == 1
    assert cli.main(["sample", "--for", "1s", "--every", "1s"]) == 0      # the lines on stdout, the peaks on stderr
    cap = capsys.readouterr()
    assert json.loads(cap.out.splitlines()[0])["kind"] == "sample" and cap.err.startswith("brain sample: 1 sample")


def test_the_command_refuses_what_it_cannot_do(tmp_path, capsys):
    assert cli.main(["sample", "--every", "0.5s"]) == 1
    assert "1 s at least" in capsys.readouterr().err
    assert cli.main(["sample", "--for", "soon"]) == 1
    assert cli.main(["sample", "--read", str(tmp_path / "missing.jsonl")]) == 1
    assert "brain sample:" in capsys.readouterr().err
