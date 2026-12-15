"""brain sample --tick (wi-brain-sample-tick; spec-brain-perf-observatory slice 2): the rates across two processes, every
process counted once under its owner, no command line kept, the daily sizes, 30 days raw then hourly aggregates, and
the dead-man the alerts pass reads."""

import json
import sys
from collections import namedtuple
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from brain import alerts, cli, paths, projects, resources, sample, sampletick, schedule, schema, shutdown, timing

FIXTURES = Path(__file__).parent / "fixtures" / "formats"
SID = "00000000-0000-4000-8000-00000000000a"
NOW = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)


def _valid(name: str, line: dict) -> dict:
    errors, unknown = schema.validate(name, line, schema.STRICT)
    assert errors == [] and unknown == [], (errors, unknown)
    return line


def _table(*procs):
    """(pid, ppid, name, cpu s, MiB[, created])"""
    return {(p[0], p[5] if len(p) > 5 else 1): (p[0], p[1], p[2], p[3], p[4] * sample.MIB) for p in procs}


# --- the owners ---

def test_every_process_is_counted_once_under_its_nearest_owner():
    before = _table((1, 0, "init", 0, 1), (10, 1, "claude.exe", 10, 300), (11, 10, "bash.exe", 0, 5),
                    (12, 11, "python.exe", 0, 100), (13, 12, "python.exe", 0, 100), (20, 1, "big.exe", 0, 50))
    after = _table((0, 0, "Idle", 999, 0), (1, 0, "init", 0, 1), (10, 1, "claude.exe", 11, 300),
                   (11, 10, "bash.exe", 1, 5), (12, 11, "python.exe", 10, 100), (13, 12, "python.exe", 10, 100),
                   (14, 11, "python.exe", 4, 60, 2), (15, 14, "git.exe", 1, 9, 3), (20, 1, "big.exe", 30, 50))
    who = {10: [1, "session", "", SID], 12: [1, "suite", "", ""], 14: [2, "brain", "brain check", ""]}
    rows = sampletick.owners(before, after, 10.0, 10, who)
    by = {(r["kind"], r.get("name", "")): r for r in rows}
    assert by["suite", ""] == {"kind": "suite", "session": SID, "count": 2, "cpu_pct": 20.0, "rss_mb": 200}
    assert by["brain", "brain check"] == {"kind": "brain", "name": "brain check", "session": SID, "count": 2,
                                          "cpu_pct": 5.0, "rss_mb": 69}      # its git child is its own
    assert by["session", ""] == {"kind": "session", "session": SID, "count": 2, "cpu_pct": 2.0, "rss_mb": 305}
    assert by["other", "big.exe"]["cpu_pct"] == 30.0
    assert sum(r["count"] for r in rows) == 8 and rows[0]["kind"] == "other"          # Idle never; the busiest first
    assert all("cpu_pct" not in r for r in sampletick.owners(None, after, 0.0, 10, who))   # no interval: unknown


def test_the_idle_sessions_are_one_row_and_the_other_programs_past_the_top_are_summed():
    names = [f"p{i}.exe" for i in range(12)]
    procs = [(10, 1, "claude.exe", 0, 100), (11, 1, "claude.exe", 0, 200), (12, 1, "claude.exe", 5, 10)]
    after = _table(*procs, *((100 + i, 1, n, i, 1) for i, n in enumerate(names)))
    before = _table(*((pid, pp, n, 0, mb) for pid, pp, n, _, mb in procs),
                    *((100 + i, 1, n, 0, 1) for i, n in enumerate(names)))
    who = {10: [1, "session", "", "a"], 11: [1, "session", "", "b"], 12: [1, "session", "", "c"]}
    rows = sampletick.owners(before, after, 100.0, 1, who)
    assert [r for r in rows if r["kind"] == "session"] == [
        {"kind": "session", "session": "c", "count": 1, "cpu_pct": 5.0, "rss_mb": 10},
        {"kind": "session", "count": 2, "cpu_pct": 0.0, "rss_mb": 300}]
    others = [r["name"] for r in rows if r["kind"] == "other"]
    assert others[:5] == ["p11.exe", "p10.exe", "p9.exe", "p8.exe", "p7.exe"] and len(others) <= 8
    assert sum(r["count"] for r in rows) == len(after) and any(r["kind"] == "rest" for r in rows)


def test_a_dead_parents_pid_given_to_a_younger_process_owns_nothing():
    after = _table((10, 1, "claude.exe", 1, 100, 50), (11, 10, "old.exe", 1, 10, 5), (12, 13, "a.exe", 1, 1),
                   (13, 12, "b.exe", 1, 1))   # 10 was started after 11; 12 and 13 name each other
    rows = sampletick.owners({}, after, 10.0, 1, {10: [50, "session", "", SID]})
    assert {r.get("name"): r["count"] for r in rows if r["kind"] == "other"} == {"old.exe": 1, "a.exe": 1, "b.exe": 1}
    assert next(r for r in rows if r["kind"] == "session")["count"] == 1


@pytest.mark.parametrize("name, exe, cmd, want", [
    ("claude.exe", "C:\\bin\\claude.exe", ["claude", "--session-id", SID, "-p", "secret words"], ("session", "", SID)),
    ("claude.exe", "C:\\Program Files\\WindowsApps\\x\\claude.exe", ["claude", "--type=gpu-process"], None),
    ("python.exe", "", ["python", "-I", "-m", "brain", "--root", "C:\\private", "check"], ("brain", "brain check", "")),
    ("brain.exe", "", ["brain", "mcp", "serve"], ("mcp", "brain mcp", "")),
    ("python.exe", "", ["python", "-m", "pytest", "tests/test_mcp.py"], ("suite", "", "")),
    ("node.exe", "", ["node", "/x/mcp-server/index.js", "--token", "abc"], ("mcp", "node.exe", "")),
    ("python.exe", "", ["python", "private_job.py", "--key", "abc"], None),
])
def test_a_command_line_says_the_owner_and_nothing_else(name, exe, cmd, want):
    assert sampletick.kind_by_command(name, exe, cmd) == want


def test_a_program_is_told_by_its_name_when_it_is_enough():
    assert sampletick.kind_by_name("vmmemWSL") == ("docker", "") == sampletick.kind_by_name("com.docker.backend.exe")
    assert sampletick.kind_by_name("code-memory-mcp.exe") == ("mcp", "code-memory-mcp.exe")
    assert sampletick.kind_by_name("mcpherson.exe") is None and sampletick.kind_by_name("python.exe") is None


class Ps:
    """psutil's Process as the tick uses it; every command line asked is counted."""
    def __init__(self, cmds):
        self.cmds, self.asked = cmds, []

    def Process(self, pid):   # noqa: N802 - psutil's name
        self.asked.append(pid)
        if pid not in self.cmds:
            raise OSError("access denied")
        cmd = self.cmds[pid]
        return type("P", (), {"cmdline": lambda s: cmd, "exe": lambda s: cmd[0]})()


def test_a_command_line_is_read_once_per_process():
    after = _table((10, 1, "python.exe", 0, 1), (11, 1, "python.exe", 0, 1), (12, 1, "python.exe", 0, 1),
                   (20, 1, "notepad.exe", 0, 1))
    ps = Ps({10: ["python", "-m", "pytest"], 11: ["python", "job.py"]})
    who = sampletick.identify(after, ps, {})
    assert who == {10: [1, "suite", "", ""], 11: [1]} and ps.asked == [10, 11, 12]   # 12: unreadable, asked again
    known = json.loads(json.dumps({str(k): v for k, v in who.items()}))
    ps.asked.clear()
    reused = {**after, (10, 7): (10, 1, "python.exe", 0.0, 1)}
    del reused[(10, 1)]
    assert sampletick.identify(reused, ps, known)[11] == [1] and ps.asked == [12, 10]   # 10: another process now
    assert sampletick.identify(after, None, {}) == {}                                   # no psutil: names alone


# --- the tick ---

Times = namedtuple("Times", "user idle")


@pytest.fixture
def box(monkeypatch):
    """A machine of fakes whose counters move with ``clock``: one busy core of two, 1 MB/s read, a session at work."""
    class Box:
        now = [1_800_000_000.0]
        slept = 0.0
        boot = 1_799_000_000

        def advance(self, s, slept=0.0):
            self.now[0] += s
            self.slept += slept
    b = Box()

    def up():
        return b.now[0] - b.boot

    class Cpu:
        @staticmethod
        def cpu_count():
            return 2

        @staticmethod
        def cpu_times(percpu=False):
            return [Times(up(), 0.0), Times(0.0, up())] if percpu else Times(up(), up())

        @staticmethod
        def disk_io_counters():
            return type("C", (), {"read_bytes": int(up() * 1e6), "write_bytes": 0})()

        Process = staticmethod(Ps({10: ["claude", "--session-id", SID, "-p", "private words"]}).Process)
    monkeypatch.setattr(sample, "snapshot", lambda ps=None: ("ntquery", _table(
        (1, 0, "init", 0, 1), (10, 1, "claude.exe", up() * 0.5, 400))))
    monkeypatch.setattr(sample, "drives", lambda ps=None: [])
    monkeypatch.setattr(resources, "_net_counters", lambda ps=None: ({"eth": (int(up() * 100), 0)}, None))
    monkeypatch.setattr(resources, "_memory", lambda ps=None: {"committed_pct": 50.0})
    monkeypatch.setattr(sampletick.time, "time", lambda: b.now[0])
    monkeypatch.setattr(sample, "_now", lambda: datetime.fromtimestamp(b.now[0], timezone.utc))
    monkeypatch.setattr(schedule, "clock", lambda: {"boot": b.boot, "awake": round(up() - b.slept)})
    monkeypatch.setattr(sampletick, "sizes", lambda: [{"name": "graph", "project": "lab", "bytes": 5, "complete": True}])
    b.tick = lambda: sampletick.tick(sample.Recorder(Cpu))
    return b


def test_a_tick_measures_the_whole_minute_since_the_last_one(box):
    first, path = box.tick()
    assert "pct" not in first["cpu"] and "interval_s" not in first and "disk_io" not in first   # one reading: no rate
    assert path.name == f"machine-{first['at'][:10]}.jsonl" and path.parent == paths.ledger_dir()
    assert first["sizes"][0]["name"] == "graph"
    box.advance(60)
    line, _ = box.tick()
    _valid("sample", line)
    assert line["interval_s"] == pytest.approx(60, abs=1) and line["cpu"]["pct"] == 50.0
    assert line["cpu"]["max_core_pct"] == 100.0 and "sizes" not in line               # one busy core; once a day
    assert line["disk_io"]["read_bps"] == pytest.approx(1e6, rel=0.02)
    assert line["network"]["down_bps"] == pytest.approx(100, rel=0.05)
    assert line["processes"]["owners"][0] == {"kind": "session", "session": SID, "count": 1,
                                              "cpu_pct": pytest.approx(25, abs=0.5), "rss_mb": 400}
    assert [x["at"] for x in sample.read(path)] == [first["at"], line["at"]]
    assert sample.peaks(sample.read(path))["peaks"]["cpu_pct"]["top"][0]["name"] == "session 00000000"
    assert "private" not in path.read_text(encoding="utf-8") + sampletick.state_file().read_text(encoding="utf-8")


@pytest.mark.parametrize("case", ["gap", "slept", "reboot", "corrupt", "newer", "other host"])
def test_no_rate_is_taken_over_readings_that_are_not_the_last_minutes(box, monkeypatch, case):
    box.tick()
    box.advance(60 if case != "gap" else sampletick.GAP_MAX_S + 60, slept=50.0 if case == "slept" else 0.0)
    if case == "reboot":
        box.boot += 10_000
    f = sampletick.state_file()
    if case == "corrupt":
        f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), "readings": {"cpu": "x"}}),
                     encoding="utf-8")
    if case == "newer":
        f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), "v": 2}), encoding="utf-8")
    if case == "other host":
        monkeypatch.setenv("BRAIN_HOST", "box2")
    line, _ = box.tick()
    assert "pct" not in line["cpu"] and "disk_io" not in line and "interval_s" not in line, case
    assert all("cpu_pct" not in r for r in line["processes"]["owners"])
    box.advance(60)
    assert box.tick()[0]["cpu"]["pct"] == 50.0                                         # the next one has its rates


def test_a_snapshot_that_failed_is_not_an_empty_one(box, monkeypatch):
    read = sample.snapshot
    with monkeypatch.context() as m:
        m.setattr(sample, "snapshot", lambda ps=None: None)
        assert "processes" not in box.tick()[0]
    box.advance(60)
    line, _ = box.tick()                        # the lifetime CPU of every process is not this minute's
    assert line["cpu"]["pct"] == 50.0 and all("cpu_pct" not in r for r in line["processes"]["owners"])
    box.advance(60)
    assert box.tick()[0]["processes"]["owners"][0]["cpu_pct"] == pytest.approx(25, abs=0.5)
    assert sample.snapshot is read


def test_the_sizes_and_the_compaction_never_cost_the_sample(box, monkeypatch):
    def broken(*a):
        raise RuntimeError("a bad registry")
    monkeypatch.setattr(sampletick, "sizes", broken)
    line, path = box.tick()
    assert "sizes" not in line and len(sample.read(path)) == 1
    assert "a bad registry" in (paths.ledger_dir() / "errors.log").read_text(encoding="utf-8")


def test_the_real_machine_ticks(brain_home, capsys):
    assert cli.main(["sample", "--tick"]) == 0
    assert capsys.readouterr().out.startswith("brain sample: tick appended to ")
    assert cli.main(["sample", "--tick", "--json"]) == 0
    line = _valid("sample", json.loads(capsys.readouterr().out))
    assert sampletick.last()["at"] == line["at"]
    if "processes" in line:
        owned = line["processes"]["owners"]
        assert sum(r["count"] for r in owned) == line["processes"]["count"]
        if resources._psutil():
            assert any(r["kind"] == "suite" for r in owned)                            # this very run


def test_the_tick_is_not_asked_with_a_recordings_flags(capsys):
    for extra in (["--for", "1m"], ["--every", "5s"], ["--out", "x"], ["--read", "x"]):
        assert cli.main(["sample", "--tick", *extra]) == 2
        assert "--tick takes one sample" in capsys.readouterr().err
    assert sampletick.raw_files() == []


def test_a_ledger_that_cannot_be_written_fails_the_tick(box, monkeypatch, capsys):
    def full(*a):
        raise OSError("no space left")
    monkeypatch.setattr(timing, "append", full)
    with pytest.raises(OSError):
        box.tick()
    assert not sampletick.state_file().exists()                                        # the next tick covers the gap
    assert cli.main(["sample", "--tick"]) == 1 and "no space left" in capsys.readouterr().err


# --- the sizes ---

def test_the_sizes_of_the_projects_and_of_this_machine(tmp_path, monkeypatch):
    root = tmp_path / "lab"
    for f, n in (("notes/graph/a.yaml", 10), ("notes/graph/nodes/b.yaml", 20), ("records/ddr/c.yaml", 5)):
        (root / f).parent.mkdir(parents=True, exist_ok=True)
        (root / f).write_bytes(b"x" * n)
    for w in ("one", "two"):
        (root / ".git" / "worktrees" / w).mkdir(parents=True)
    reg = tmp_path / "projects.yaml"
    reg.write_text("lab: {root: lab}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    paths.ledger_dir().mkdir(parents=True)
    (paths.ledger_dir() / "x.jsonl").write_bytes(b"x" * 7)
    got = {(r["name"], r.get("project")): r for r in sampletick.sizes()}
    assert got["graph", "lab"] == {"name": "graph", "project": "lab", "bytes": 30, "complete": True}
    assert got["records", "lab"]["bytes"] == 5 and got["worktrees", "lab"]["count"] == 2
    assert got["ledger", None]["bytes"] == 7 and ("venv", None) not in got
    assert not [r for r in sampletick.sizes(-1.0) if "bytes" in r]             # no time to walk: unknown, not 0


# --- 30 days raw, then the hours ---

def _sample(at: datetime, cpu: float, **kw) -> dict:
    return {"v": 1, "kind": "sample", "at": timing.iso(at), "host": "box1", "interval_s": 60.0, "cpu": {"pct": cpu},
            "memory": {"available_mb": int(1000 + cpu)}, "disks": [{"path": "C:\\", "free_gb": cpu, "total_gb": 100.0}],
            "processes": {"count": 3, "owners": [
                {"kind": "session", "session": "a", "count": 1, "cpu_pct": cpu / 2, "rss_mb": 10},
                {"kind": "session", "session": "b", "count": 1, "cpu_pct": cpu / 2, "rss_mb": 20}]}, **kw}


def _day(day: date, n: int = 120) -> Path:
    start = datetime(day.year, day.month, day.day, 9, tzinfo=timezone.utc)
    f = sampletick.raw_file(day.isoformat())
    timing.append_lines(f, [_sample(start + timedelta(minutes=i), float(i % 60)) for i in range(n)])
    return f


def test_an_hour_keeps_its_spread_and_its_top_owners():
    start = datetime(2026, 11, 1, 9, tzinfo=timezone.utc)
    lines = [_sample(start + timedelta(minutes=i), float(i)) for i in range(60)]
    lines[5]["sizes"] = [{"name": "ledger", "bytes": 7, "complete": True}]
    lines[7]["processes"]["owners"].append({"kind": "other", "name": "big.exe", "count": 1, "cpu_pct": 60.0,
                                            "rss_mb": 900})
    (h,) = sampletick.hours([*lines, {"v": 1, "kind": "sample", "at": "yesterday"}])
    _valid("sample-hour", h)
    assert (h["at"], h["host"], h["samples"], h["seconds"]) == ("2026-11-01T09:00:00.000Z", "box1", 60, 3600)
    assert h["measures"]["cpu_pct"] == {"p50": 29.0, "p95": 56.0, "max": 59.0}
    assert h["measures"]["available_mb"]["min"] == 1000 and "read_bps" not in h["measures"]   # unknown, not 0
    assert h["disks"] == [{"path": "C:\\", "free_gb": 0.0, "total_gb": 100.0}]
    assert h["owners"] == [{"kind": "session", "cpu_pct": 29.5, "max_cpu_pct": 59.0, "max_rss_mb": 30},
                           {"kind": "other", "name": "big.exe", "cpu_pct": 1.0, "max_cpu_pct": 60.0,
                            "max_rss_mb": 900}]
    assert h["sizes"] == lines[5]["sizes"] and "session" not in h["owners"][0]


OLD = "2026-11-05"


def _old(n: int = 120) -> Path:
    """A day of samples, then the RAW_DAYS days after it that push it out, a few missing between (the machine off)."""
    f = _day(date.fromisoformat(OLD), n)
    for i in range(sampletick.RAW_DAYS):
        _day(date(2026, 11, 10) + timedelta(days=i), 1)
    return f


def _hours(month: str = "2026-11") -> list[dict]:
    return sampletick.read_hours(sampletick.hours_file(month))


def test_the_day_beyond_the_last_thirty_becomes_hours_and_the_others_stay():
    old = _old()
    other = paths.ledger_dir() / "machine-notes.jsonl"
    other.write_text("{}\n", encoding="utf-8")
    assert sampletick.compact("2026-12-31") == [OLD] and not old.exists() and other.exists()
    assert len(sampletick.raw_files()) == sampletick.RAW_DAYS
    assert [h["at"][11:13] for h in _hours()] == ["09", "10"] and all(_valid("sample-hour", h) for h in _hours())
    assert sampletick.compact("2026-12-31") == [] and len(_hours()) == 2


def test_days_missing_are_not_days_kept(monkeypatch):
    """A machine off for months: its thirty days of samples stay, however old; each new day lets one go."""
    for i in range(sampletick.RAW_DAYS):
        _day(date(2026, 1, 1) + timedelta(days=2 * i), 1)
    assert sampletick.compact("2026-12-31") == []
    _day(date(2026, 12, 1), 1)
    assert sampletick.compact("2026-12-31") == ["2026-01-01"] and len(_hours("2026-01")) == 1


def test_a_clock_that_jumps_ahead_drops_one_day_at_most(box):
    for i in range(sampletick.RAW_DAYS):
        _day(date(2026, 10, 1) + timedelta(days=i), 2)
    box.advance(400 * 86400)                                             # a year ahead, then corrected
    box.tick()
    left = [day for day, _ in sampletick.raw_files()]
    assert len(left) == sampletick.RAW_DAYS and left[0] == "2026-10-02" and len(_hours("2026-10")) == 1


def test_a_clock_set_back_before_every_day_keeps_each_sample_it_takes(box):
    for i in range(sampletick.RAW_DAYS):                                 # the box's clock: January 2027
        _day(date(2030, 1, 1) + timedelta(days=i), 1)
    for _ in range(5):
        _, path = box.tick()
        box.advance(60)
    assert len(sample.read(path)) == 5 and not sampletick.hours_file("2027-01").exists()
    box.advance(86400)                                                   # the next day: the one before is whole in its hours
    box.tick()
    assert sum(h["samples"] for h in _hours("2027-01")) == 5 and not path.exists()


@pytest.mark.parametrize("damage", ["cut", "flipped", "emptied", "zeroed"])
def test_a_damaged_packed_day_is_kept_and_stops_nothing_else(box, damage):
    _old()
    _day(date(2026, 11, 6), 1)
    sampletick.pack("2026-12-31")
    bad = sampletick.raw_file(OLD)
    bad = bad.with_name(bad.name + ".gz")
    data = bad.read_bytes()
    bad.write_bytes({"cut": data[:60], "flipped": data[:12] + bytes(b ^ 0xFF for b in data[12:40]) + data[40:],
                     "emptied": b"", "zeroed": b"\0" * 200}[damage])
    left = bad.read_bytes()
    line, path = box.tick()                                              # the day's first tick: it compacts
    assert [x["at"] for x in sample.read(path)] == [line["at"]] and bad.read_bytes() == left
    assert "2026-11-06" not in [d for d, _ in sampletick.raw_files()]    # the next day still became its hours
    with pytest.raises(sample.SampleError):
        sample.read(bad)
    assert cli.main(["sample", "--read", str(bad)]) == 1


def test_a_day_nothing_is_read_of_is_kept():
    f = _old()
    f.write_text("not json\n", encoding="utf-8")
    assert sampletick.compact("2026-12-31") == [] and f.exists()


def test_a_pass_that_breaks_does_not_fail_the_tick(box, monkeypatch):
    def broken(today):
        raise ValueError("a bug in the pass")
    monkeypatch.setattr(sampletick, "compact", broken)
    line, path = box.tick()
    assert len(sample.read(path)) == 1
    assert "a bug in the pass" in (paths.ledger_dir() / "errors.log").read_text(encoding="utf-8")


def test_a_clock_that_goes_back_to_a_packed_day_adds_to_it():
    day = "2026-11-12"
    _old()
    sampletick.pack("2026-12-31")
    raw = sampletick.raw_file(day)
    packed = raw.with_name(raw.name + ".gz")
    assert packed.exists() and not raw.exists()
    late = _sample(datetime(2026, 11, 12, 23, 0, tzinfo=timezone.utc), 9.0)
    timing.append(raw, late)                                             # a tick under a clock set back
    assert sampletick.pack("2026-12-31") == [day] and not raw.exists()
    assert [x["at"][11:16] for x in sample.read(packed)] == ["09:00", "23:00"]


@pytest.mark.parametrize("cut", ["after one hour", "after every hour", "between the two files", "a line half written"])
def test_a_compaction_cut_in_the_middle_is_resumed_without_a_loss_or_a_double(monkeypatch, cut):
    f = _old()
    want = sampletick.hours(sample.read(f))
    hours_file = sampletick.hours_file("2026-11")
    if cut == "after one hour":
        timing.append_lines(hours_file, want[:1])
    elif cut == "a line half written":                                   # killed in the write: the line is not whole
        hours_file.write_text(timing.line(want[0]) + timing.line(want[1])[:40], encoding="utf-8")
    elif cut == "after every hour":
        with monkeypatch.context() as m:
            m.setattr(Path, "unlink", lambda self, missing_ok=False: (_ for _ in ()).throw(OSError("killed")))
            assert sampletick.compact("2026-12-31") == [] and f.exists()
    else:
        packed = f.with_name(f.name + ".gz")
        lines = f.read_bytes()
        sampletick.pack("2026-12-31")
        f.write_bytes(lines)                                             # both files, the same lines
        assert packed.exists()
    assert sampletick.compact("2026-12-31") == [OLD] and _hours() == want
    assert OLD not in [day for day, _ in sampletick.raw_files()]


def test_a_day_stays_when_its_hours_are_not_read_back_or_a_line_is_newer(monkeypatch):
    f = _old()
    with monkeypatch.context() as m:
        m.setattr(timing, "append_lines", lambda f, rows: True)          # a write that left nothing
        assert sampletick.compact("2026-12-31") == [] and f.exists()
    timing.append(f, {"v": 2, "kind": "sample", "at": "x"})              # a newer engine's: never dropped by this one
    assert sampletick.compact("2026-12-31") == [] and f.exists()


def test_a_packed_day_holds_the_same_lines_and_a_cut_pack_loses_none(monkeypatch):
    f = _old()
    lines = sampletick.day_lines([f])
    with monkeypatch.context() as m:
        m.setattr(sampletick.os, "replace", lambda a, b: (_ for _ in ()).throw(OSError("killed")))
        assert sampletick.pack("2026-12-31") == [] and sampletick.day_lines([f]) == lines
    assert len(sampletick.pack("2026-12-31")) == sampletick.RAW_DAYS + 1 - sampletick.OPEN_DAYS
    packed = f.with_name(f.name + ".gz")
    assert not f.exists() and sampletick.day_lines([packed]) == lines
    assert len(sample.read(packed)) == 120 and packed.stat().st_size < sum(map(len, lines)) / 5
    assert not list(paths.ledger_dir().glob("*.tmp")) and sampletick.pack("2026-12-31") == []   # a cut one's taken over


def test_two_ticks_at_once_write_one_line(box, capsys):
    with shutdown.single_instance(sampletick.LOCK, "brain sample --tick"):
        with pytest.raises(shutdown.Busy):
            box.tick()
        assert cli.main(["sample", "--tick"]) == 0 and "another tick is running" in capsys.readouterr().out
        assert sampletick.raw_files() == []
    box.tick()
    assert len(sampletick.raw_files()) == 1


def test_processes_ticking_together_never_share_a_minute():
    """Six real ticks started together, on the day that compacts: whole lines, one hour line each, no error."""
    import subprocess
    _old()
    procs = [subprocess.Popen([sys.executable, "-c", "from brain.cli import main; main(['sample', '--tick'])"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(6)]
    said = [p.communicate(timeout=120) for p in procs]
    assert all(p.returncode == 0 for p in procs), said
    wrote = sum("tick appended" in out for out, _ in said)
    day, files = sampletick.raw_files()[-1]
    assert wrote >= 1 and len(sampletick.day_lines(files)) == wrote == len(sample.read(files[-1]))
    assert len({(h["at"], h["host"]) for h in _hours()}) == len(_hours()) >= 2


def test_an_hour_without_a_rate_says_no_cpu():
    lines = [_sample(NOW + timedelta(minutes=i), 5.0) for i in range(2)]
    for x in lines:
        del x["interval_s"], x["cpu"]["pct"]
        for r in x["processes"]["owners"]:
            del r["cpu_pct"]
    (h,) = sampletick.hours(lines)
    assert _valid("sample-hour", h)["owners"] == [{"kind": "session", "max_rss_mb": 30}]
    assert "cpu_pct" not in h["measures"] and h["seconds"] == 0


def test_a_bad_byte_costs_its_line_not_the_retention():
    f = _old()
    with open(f, "ab") as fh:
        fh.write(b'{"v":1,"kind":"sam\xff\xfe\n')
    assert sampletick.compact("2026-12-31") == [OLD]
    assert sum(h["samples"] for h in sampletick.read_hours(sampletick.hours_file("2026-11"))) == 120


def test_the_days_first_tick_packs_and_compacts(box):
    f = _old()
    box.tick()
    files = [p.name for _, ps in sampletick.raw_files() for p in ps]
    assert not f.exists() and len(files) == sampletick.RAW_DAYS
    assert sum(n.endswith(".gz") for n in files) == sampletick.RAW_DAYS - sampletick.OPEN_DAYS


def test_the_hour_fixtures():
    for which in ("older", "newer"):
        (h,) = sampletick.read_hours(FIXTURES / "sample-hour" / "v1" / f"{which}.jsonl")
        assert schema.check("sample-hour", h)[0] == [] and schema.check("sample-hour", {**h, "v": 2})[0]
    assert schema.known_v("sample-hour") == sampletick.HOUR_V == 1
    tick = sample.read(FIXTURES / "sample" / "v1" / "newer.jsonl")[-1]   # an owner's kind and keys it does not know
    assert sampletick.hours([tick])[0]["owners"][-1]["kind"] == "vm"


# --- the dead-man ---

ENTRY = "demo: {root: demo, schedules: {machine-sampler: {command: sample --tick, every: 1m}}}\n"


@pytest.fixture
def demo(tmp_path, monkeypatch):
    (tmp_path / "demo").mkdir()
    (tmp_path / "projects.yaml").write_text(ENTRY, encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    monkeypatch.setattr(schedule, "clock", dict)
    return projects.load()["demo"]


def _install(at: datetime) -> None:
    f = schedule.record_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"machine-sampler": {"where": "x", "system": "y", "at": at.isoformat()}}),
                 encoding="utf-8")


def _open(p, now=NOW) -> list:
    return [a for a in alerts.of_project(p, now=now) if a.source == "sampler"]


def test_the_alerts_pass_warns_when_the_ticks_stop(demo):
    assert _open(demo) == []                                              # declared, not installed: nothing to say
    assert "not installed" in schedule.watch_sampler([*schedule.parse(demo)], now=NOW)["line"]
    _install(NOW - timedelta(days=2))
    timing.append(sampletick.raw_file("2026-12-15"), _sample(NOW - timedelta(minutes=10), 1.0))
    assert _open(demo) == []                                              # ten minutes late, under load: nothing yet
    (a,) = _open(demo, NOW + timedelta(minutes=10))
    assert (a.key, a.level, a.subject) == ("sampler:silent", "warn", "machine-sampler")
    assert "SILENT" in a.message and "brain sample --tick runs one" in a.message


def test_a_machine_asleep_misses_no_tick(demo, monkeypatch):
    _install(NOW - timedelta(days=2))
    f = sampletick.state_file()
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps({"v": 1, "at": timing.iso(NOW - timedelta(hours=8)), "clock": {"boot": 1, "awake": 100}}),
                 encoding="utf-8")
    monkeypatch.setattr(schedule, "clock", lambda: {"boot": 1, "awake": 160})
    assert _open(demo) == []
    monkeypatch.setattr(schedule, "clock", lambda: {"boot": 1, "awake": 100 + 1000})
    assert len(_open(demo)) == 1


def test_schedule_list_says_the_samplers_state(demo, monkeypatch, capsys):
    from brain import schedview
    monkeypatch.setattr(schedview, "_scheduler_rows", lambda registry: ({}, {}, ""))
    assert cli.main(["schedule", "list"]) == 0
    assert "machine sampler: machine-sampler declared for this machine, not installed" in capsys.readouterr().out
    assert cli.main(["schedule", "list", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["sampler"]["silent"] is False


def test_the_scheduled_command_line_passes_the_real_parser(demo):
    (s,) = schedule.parse(demo)
    argv = schedule._argv(s, Path(sys.executable))
    assert argv[1:] == ["-I", "-m", "brain", "sample", "--tick"] and schedule.is_sampler(s)
    assert cli.main(argv[4:]) == 0 and sampletick.raw_files()


def test_a_tick_imports_neither_the_queue_nor_the_costs(tmp_path):
    """What a tick pays a minute is mostly its imports: the modules it reads nothing of stay out."""
    from test_perf_imports import _brain, _imported
    mods = _brain(_imported("-", ["sample", "--tick"], tmp_path))
    assert "brain.sampletick" in mods and not mods & {"brain.queue", "brain.cost", "brain.quota", "brain.guards"}
