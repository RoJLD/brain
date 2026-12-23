"""python -m brain.perfmachine (wi-brain-perf-machine-join; spec-brain-perf-observatory slice 3): the machine's samples
joined by time with the exec, events, guards and token ledgers: each peak says what ran, each slow command whether the
load or the code made it slow, and what is not known is said, never shown as 0."""

import gzip
import io
import json
import os
from datetime import datetime, timedelta, timezone

import pytest

from brain import perf, perfmachine, timing

DAY = datetime(2026, 11, 10, tzinfo=timezone.utc)
NOW = DAY + timedelta(days=2, hours=12)
HOST = "box-a"
LOT = "11111111-aaaa-4000-8000-000000000001"
OTHER = "22222222-bbbb-4000-8000-000000000002"
QUIET = [{"kind": "rest", "count": 200, "cpu_pct": 5.0, "rss_mb": 4000},
         {"kind": "other", "name": "editor.exe", "count": 3, "cpu_pct": 4.0, "rss_mb": 3000}]
HOT = [{"kind": "suite", "session": LOT, "count": 9, "cpu_pct": 61.0, "rss_mb": 9000},
       {"kind": "brain", "name": "brain check", "session": LOT, "count": 2, "cpu_pct": 7.0, "rss_mb": 200},
       {"kind": "brain", "name": "brain check", "session": OTHER, "count": 2, "cpu_pct": 5.0, "rss_mb": 200},
       {"kind": "other", "name": "Scanner.exe", "count": 1, "cpu_pct": 9.0, "rss_mb": 900},
       {"kind": "rest", "count": 200, "cpu_pct": 3.0, "rss_mb": 4000}]


@pytest.fixture(autouse=True)
def host(monkeypatch):
    monkeypatch.setenv("BRAIN_HOST", HOST)


def _t(text, day=DAY):
    """``HH:MM`` or ``HH:MM:SS`` of ``day``."""
    h, m, s = ([int(x) for x in text.split(":")] + [0])[:3]
    return day + timedelta(hours=h, minutes=m, seconds=s)


def _sample(at, cpu=10.0, owners=None, mem=40.0, host=HOST, interval=60.0):
    line = {"v": 1, "kind": "sample", "at": timing.iso(at), "host": host, "interval_s": interval,
            "cpu": {"pct": cpu, "cores": 16, "max_core_pct": min((cpu or 0) + 3, 100.0)},
            "memory": {"committed_pct": mem, "commit_mb": round((mem or 0) * 1000), "commit_limit_mb": 100000},
            "disk_io": {"read_bps": 1000, "write_bps": 2000}, "network": {},
            "processes": {"source": "ntquery", "count": 200, "owners": QUIET if owners is None else owners},
            "cost_ms": 30.0}
    if cpu is None:
        line["cpu"] = {"cores": 16}
    if mem is None:
        line["memory"] = {}
    return line


def _minutes(first="08:00", last="12:00", hot=("10:01", "10:05"), day=DAY, **kw):
    """One sample a minute from ``first`` to ``last``, at 97 % from ``hot``'s first to its last."""
    out, at = [], _t(first, day)
    while at <= _t(last, day):
        busy = hot and _t(hot[0], day) <= at <= _t(hot[1], day)
        out.append(_sample(at, 97.0, HOT, **kw) if busy else _sample(at, **kw))
        at += timedelta(minutes=1)
    return out


def _json(x):
    """Compact, as the ledgers are written (brain.timing.line): the raw prefilters read that form."""
    return json.dumps(x, separators=(",", ":"))


def _write(path, lines, packed=False):
    text = "".join((x if isinstance(x, str) else _json(x)) + "\n" for x in lines)
    path.parent.mkdir(parents=True, exist_ok=True)
    if packed:
        path.with_name(path.name + ".gz").write_bytes(gzip.compress(text.encode("utf-8")))
    else:
        path.write_text(text, encoding="utf-8")


def _machine(home, lines, day="2026-11-10", packed=False):
    _write(home / "ledger" / f"machine-{day}.jsonl", lines, packed)


def _run(task, start, seconds, version="1.0.0", host=HOST, exit=0, **more):
    end = start + timedelta(seconds=seconds)
    return {"v": 1, "kind": "exec", "at": timing.iso(end), "host": host, "project": "brain", "task": task,
            "version": version, "start": timing.iso(start), "end": timing.iso(end), "duration_s": seconds,
            "exit": exit, "pid": 1, **more}


def _exec(home, runs, day="2026-11-10", bash=False):
    _write(home / "ledger" / "engine" / f"exec-{'bash-' if bash else ''}{day}.jsonl", runs)


def _events(home, rows, month="2026-11"):
    _write(home / "ledger" / f"events-{month}.jsonl", rows)


def _guards(home, rows, month="2026-11"):
    _write(home / "ledger" / f"guards-{month}.jsonl", rows)


def _tokens(home, rows):
    _write(home / "usage" / "sessions.json", [_json({"v": 2, "rows": rows})])


def _start(sid, at, name=None):
    return {"at": at.strftime("%Y-%m-%dT%H:%M:%SZ"), "event": "session_start", "session_id": sid,
            **({"name": name} if name else {}), "cwd": "C:\\private\\folder", "source": "startup"}


def _denied(sid, at, decision="denied"):
    return {"at": at.strftime("%Y-%m-%dT%H:%M:%SZ"), "event": "guard", "guard": "floor", "check": "config",
            "decision": decision, "reason": "a secret reason", "tool": "Bash", "session_id": sid,
            "cwd": "C:\\private\\folder"}


def _day(home, packed=False):
    """The fixture day: quiet from 08:00 to 12:00 but for 10:00-10:05, a session's suite and two brain checks."""
    _machine(home, _minutes(), packed=packed)
    _exec(home, [_run("hook guard shell", _t("10:01:10"), 0.4), _run("hook guard edit", _t("10:02:10"), 0.4),
                 _run("brain check", _t("10:00:30"), 240, session_id=LOT, cpu_time_s=90.5),
                 _run("brain check", _t("09:58"), 300, session_id=OTHER, cpu_time_s=60.0),   # began before the peak
                 _run("brain check", _t("08:10"), 60), _run("brain serve", _t("08:00"), 7560)])   # to 10:06
    _exec(home, [_run("hook guard shell [bash]", _t("10:03:10"), 0.01)], bash=True)
    _events(home, [_start(LOT, _t("09:30"), "lot-a"), _start(OTHER, _t("10:02")),
                   {"at": "2026-11-10T10:04:00Z", "event": "session_end", "session_id": OTHER, "reason": "other"}])
    _guards(home, [_denied(LOT, _t("10:03")), _denied(LOT, _t("10:03:30"), "asked"), _denied(LOT, _t("08:30"))])
    _tokens(home, {"a": {"session_id": LOT, "hours": {"2026-11-10T10": {"tokens": 5_000_000, "cost": 1.0},
                                                      "2026-11-10T08": {"tokens": 7, "cost": 0.1}}},
                   "b": {"session_id": OTHER, "hours": {"2026-11-10T10": {"tokens": 1_000_000, "cost": 0.2}}}})


def _never(constant):
    raise ValueError(f"{constant} is no JSON")


def _report(*argv, now=NOW, code=0):
    out = io.StringIO()
    assert perfmachine.main([*(argv or ("--day", "2026-11-10")), "--json"], out=out, now=now) == code
    return json.loads(out.getvalue(), parse_constant=_never)


def _text(*argv, now=NOW):
    out = io.StringIO()
    assert perfmachine.main([*(argv or ("--day", "2026-11-10"))], out=out, now=now) == 0
    return out.getvalue()


def _row(rep, task):
    return next(r for r in rep["commands"]["rows"] if r["task"] == task)


# --- a known peak ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("packed", [False, True])
def test_a_known_peak_says_what_ran(brain_home, packed):
    _day(brain_home, packed)
    rep = _report()
    assert rep["host"] == HOST and rep["missing"] == []
    (peak,) = rep["cpu"]["peaks"]
    assert (peak["from"], peak["to"]) == ("2026-11-10T10:00:00.000Z", "2026-11-10T10:05:00.000Z")
    assert (peak["max"], peak["mean"], peak["seconds"], peak["samples"]) == (97.0, 97.0, 300, 5)
    assert peak["label"] == "pytest (session lot-a) 61 %, brain check x2 12 %, Scanner 9 %, unattributed 15 %"
    assert (peak["unattributed_pct"], peak["ended_pct"]) == (15.0, 12.0)        # 3 more are too small to be named
    # the heavy runs alive in the window: one began before it; the resident server and the hooks are apart
    (check,) = peak["runs"]["tasks"]
    assert (check["task"], check["count"], check["seconds"], check["cpu_s"]) == ("brain check", 2, 420, 150.5)
    assert sorted(check["sessions"]) == ["22222222", "lot-a"] and peak["runs"]["light"] == 3
    assert peak["guards"] == {"runs": 3, "decisions": {"asked": 1, "denied": 1}}
    active = {s["who"]: s["cpu_pct"] for s in peak["sessions"]["active"]}
    assert active == {"lot-a": 68.0, "22222222": 5.0}
    assert (peak["sessions"]["started"], peak["sessions"]["ended"]) == (["22222222"], ["22222222"])
    assert peak["tokens"]["hours"] == ["2026-11-10T10"] and peak["tokens"]["total"] == 6_000_000
    assert peak["tokens"]["sessions"][0] == {"who": "lot-a", "tokens": 5_000_000}
    text = _text()
    assert "10:00-10:05" in text and peak["label"] in text and "1 denied" in text and "6.0M" in text


def test_the_text_holds_no_line_path_or_reason_and_is_ascii(brain_home):
    _day(brain_home)
    _events(brain_home, [_start(LOT, _t("09:30"), "lot-\u00e9t\u00e9\nx"),
                         _start(OTHER, _t("09:31"), "C:\\private\\x")])
    for text in (_text(), json.dumps(_report())):
        assert text.isascii() and "private" not in text and "secret" not in text
        assert LOT not in text and OTHER not in text          # an id is shortened
        assert "22222222" in text                             # a name that holds a path is not a name


def test_a_compaction_starts_no_session(brain_home):
    _day(brain_home)
    _events(brain_home, [_start(LOT, _t("09:30"), "lot-a"), {**_start(LOT, _t("10:01"), "lot-a"), "source": "compact"}])
    assert _report()["cpu"]["peaks"][0]["sessions"]["started"] == []


def test_a_peak_mostly_in_no_owner_is_not_guessed(brain_home):
    owners = [{"kind": "suite", "session": LOT, "count": 9, "cpu_pct": 15.0, "rss_mb": 900},
              {"kind": "rest", "count": 200, "cpu_pct": 30.0, "rss_mb": 4000}]
    _machine(brain_home, [_sample(_t("10:00"), 10.0), _sample(_t("10:01"), 90.0, owners), _sample(_t("10:02"), 10.0)])
    (peak,) = _report()["cpu"]["peaks"]
    assert peak["label"] == "mostly unattributed 75 %; named: pytest (session 11111111) 15 %"
    assert (peak["unattributed_pct"], peak["ended_pct"]) == (75.0, 45.0)


def test_a_sample_without_a_process_is_unknown_not_unattributed(brain_home):
    hot = _sample(_t("10:01"), 90.0)
    del hot["processes"]
    _machine(brain_home, [_sample(_t("10:00"), 10.0), hot])
    (peak,) = _report()["cpu"]["peaks"]
    assert peak["label"].startswith("unknown") and peak["unattributed_pct"] is None


# --- what a peak is -------------------------------------------------------------------------------------------------

def test_close_stretches_are_one_peak_and_the_highest_is_always_shown(brain_home):
    lines = []
    for i in range(121):   # 09:00 to 11:00
        at, m = _t("09:00") + timedelta(minutes=i), i
        # 09:10-09:12 and 09:15-09:17 are 3 min apart: one; 10:00-10:20 is the longest; 10:50 alone the highest
        cpu = 88.0 if 11 <= m <= 12 or 16 <= m <= 17 or 61 <= m <= 80 else 95.0 if m == 110 else 10.0
        lines.append(_sample(at, cpu))
    _machine(brain_home, lines)
    cpu = _report()["cpu"]
    assert (cpu["highest"], cpu["at"], cpu["count"]) == (95.0, "2026-11-10T10:50:00.000Z", 3)
    assert cpu["line"] == 85.5                                                  # a tenth under the highest
    assert [p["from"][11:16] for p in cpu["peaks"]] == ["10:00", "09:10", "10:49"]   # the longest first
    assert [p["samples"] for p in cpu["peaks"]] == [20, 4, 1] and cpu["seconds"] == 25 * 60
    top = _report("--day", "2026-11-10", "--top", "1")["cpu"]
    assert [p["max"] for p in top["peaks"]] == [95.0] and top["count"] == 3     # the highest never falls out


@pytest.mark.parametrize("hot, window", [(("08:00", "08:02"), ("07:59", "08:02")),
                                         (("11:58", "12:00"), ("11:57", "12:00"))])
def test_a_peak_at_the_first_and_the_last_sample(brain_home, hot, window):
    _machine(brain_home, _minutes(hot=hot))
    (peak,) = _report()["cpu"]["peaks"]
    assert (peak["from"][11:16], peak["to"][11:16]) == window and peak["samples"] == 3


def test_midnight(brain_home):
    """The day's first sample covers the end of the day before, a run began before midnight, another ends after it."""
    eve, morrow = DAY - timedelta(days=1), DAY + timedelta(days=1)
    _machine(brain_home, _minutes("23:50", "23:59", hot=None, day=eve), "2026-11-09")
    _machine(brain_home, [_sample(_t("00:00:02"), 97.0, HOT), _sample(_t("00:01:02"), 97.0, HOT),
                          *_minutes("00:02", "23:57", hot=None), _sample(_t("23:58"), 96.0, HOT),
                          _sample(_t("23:59"), 96.0, HOT)])
    _machine(brain_home, [_sample(_t("00:00:01", morrow), 99.0, HOT)], "2026-11-11")
    _exec(brain_home, [_run("brain check", _t("23:58", eve), 240)])                          # ends at 00:02
    _exec(brain_home, [_run("brain views", _t("23:58:30"), 300)], "2026-11-11")              # ends the next day
    rep = _report()
    assert rep["coverage"]["samples"] == len(_minutes("00:02", "23:57", hot=None)) + 4
    first, last = sorted(rep["cpu"]["peaks"], key=lambda p: p["from"])
    assert first["from"] == "2026-11-10T00:00:00.000Z"                          # clipped to the day
    assert [t["task"] for t in first["runs"]["tasks"]] == ["brain check"]
    assert [t["task"] for t in last["runs"]["tasks"]] == ["brain views"]
    assert rep["cpu"]["highest"] == 97.0                                        # the next day's 99 % is its own


def test_a_run_that_spans_the_peak_without_starting_or_ending_in_it(brain_home):
    _machine(brain_home, _minutes())
    _exec(brain_home, [_run("brain views", _t("09:50"), 1800), _run("brain next", _t("09:50"), 30),
                       _run("brain next", _t("10:06"), 30)])
    (peak,) = _report()["cpu"]["peaks"]
    assert [(t["task"], t["count"], t["seconds"]) for t in peak["runs"]["tasks"]] == [("brain views", 1, 300)]


def test_the_memory_peak_names_what_grew(brain_home):
    """The programs that always hold much are not what made the peak: each is told against its usual memory."""
    big = [{"kind": "mcp", "name": "node.exe", "count": 30, "cpu_pct": 1.0, "rss_mb": 24 * 1024},
           {"kind": "other", "name": "editor.exe", "count": 3, "cpu_pct": 4.0, "rss_mb": 3000},
           {"kind": "rest", "count": 200, "cpu_pct": 5.0, "rss_mb": 4100}]
    small = [{**big[0], "count": 10, "rss_mb": 2 * 1024}, *big[1:]]
    lines = [_sample(_t("09:00") + timedelta(minutes=i), owners=big if 20 <= i <= 22 else small,
                     mem=70.0 if 20 <= i <= 22 else 40.0) for i in range(60)]
    _machine(brain_home, lines)
    (peak,) = _report()["memory"]["peaks"]
    assert peak["max"] == 70.0 and peak["samples"] == 3
    assert peak["label"].startswith("mcp node 24.0 GiB (usually 2.0)")
    # the same growth in no named owner
    rest = [*small[:2], {**small[2], "rss_mb": 32 * 1024}]
    _machine(brain_home, [_sample(_t("09:00") + timedelta(minutes=i), owners=rest if i == 20 else small,
                                  mem=70.0 if i == 20 else 40.0) for i in range(60)])
    assert _report()["memory"]["peaks"][0]["label"].startswith("mostly unattributed")


# --- load or code ---------------------------------------------------------------------------------------------------

def _verdict_day(home, runs, eve_runs=()):
    _machine(home, _minutes(hot=("10:01", "10:20")))
    _machine(home, _minutes(hot=None, day=DAY - timedelta(days=1)), "2026-11-09")
    _exec(home, runs)
    _exec(home, list(eve_runs), "2026-11-09")


def _some(task, first, n, seconds, day=DAY, **kw):
    """``n`` runs, one a minute from ``first``: never two alive at once."""
    return [_run(task, _t(first, day) + timedelta(minutes=i, seconds=5), seconds, **kw) for i in range(n)]


def test_a_command_slow_only_on_a_busy_machine_is_load(brain_home):
    _verdict_day(brain_home, _some("brain next", "08:10", 6, 3) + _some("brain next", "10:02", 6, 9))
    row = _row(_report(), "brain next")
    assert row["verdict"] == "load" and row["load"] == {"factor": 3.0, "runs": 6, "by": "samples"}
    assert row["code"] is None                                                   # one version: not a factor of 1
    assert row["quiet"] == {"runs": 6, "median_s": 3.0} and row["busy"] == {"runs": 6, "median_s": 9.0}
    assert row["uncovered"] == 0
    assert "brain next" in _text() and "load" in _text()


def test_a_quiet_median_that_grew_by_version_is_code(brain_home):
    eve = DAY - timedelta(days=1)
    _verdict_day(brain_home, _some("brain next", "08:10", 6, 6, version="1.1.0"),
                 _some("brain next", "08:10", 6, 2, day=eve))
    row = _row(_report(), "brain next")
    assert row["verdict"] == "code" and row["load"] is None
    assert row["code"] == {"factor": 3.0, "from": "1.0.0", "to": "1.1.0", "by": "samples"}


def test_both_sides_known_and_still_is_steady_and_both_grown_is_both(brain_home):
    eve = DAY - timedelta(days=1)
    old = _some("brain next", "08:10", 6, 3, day=eve) + _some("brain items", "08:30", 6, 3, day=eve)
    new = dict(version="1.1.0")
    _verdict_day(brain_home, _some("brain next", "08:10", 6, 3, **new) + _some("brain next", "10:02", 6, 3.2, **new)
                 + _some("brain items", "08:30", 6, 6, **new) + _some("brain items", "10:10", 6, 20, **new), old)
    rep = _report()
    assert _row(rep, "brain next")["verdict"] == "steady"
    assert _row(rep, "brain items")["verdict"] == "code and load"


def test_too_few_runs_are_unknown_never_a_factor_of_1(brain_home):
    _verdict_day(brain_home, _some("brain next", "08:10", 4, 3) + _some("brain next", "10:02", 4, 9))
    row = _row(_report(), "brain next")
    assert (row["verdict"], row["load"], row["code"]) == ("unknown", None, None)


def test_a_code_factor_is_of_a_version_that_ran_that_day(brain_home):
    """Two versions of the days before say nothing of the day's own, which has too few quiet runs."""
    eve = DAY - timedelta(days=1)
    _verdict_day(brain_home, _some("brain next", "08:10", 2, 9, version="1.2.0"),
                 _some("brain next", "08:10", 6, 2, day=eve)
                 + _some("brain next", "09:10", 6, 8, day=eve, version="1.1.0"))
    row = _row(_report(), "brain next")
    assert row["code"] is None and row["verdict"] == "unknown"


def test_the_exec_ledger_alone_answers_what_the_samples_cannot(brain_home):
    """perf's own split, by how many other heavy brain runs were alive, and said to be so."""
    crowd = [_run("brain views", _t("10:00"), 1200, version="1.0.0") for _ in range(4)]
    _exec(brain_home, _some("brain next", "08:10", 6, 3) + _some("brain next", "10:02", 6, 9) + crowd)
    rep = _report()
    row = _row(rep, "brain next")
    assert row["verdict"] == "load" and row["load"] == {"factor": 3.0, "runs": 6, "by": "ledger"}
    assert (row["quiet"], row["busy"], row["uncovered"]) == (None, None, 12)
    assert rep["commands"]["uncovered"] == rep["commands"]["runs"] == 16
    assert "no sample" in _text()


def test_a_run_in_a_gap_of_the_samples_is_counted_as_uncovered(brain_home):
    lines = [x for x in _minutes(hot=None) if not "08:30" <= x["at"][11:16] <= "09:30"]
    _machine(brain_home, lines)
    _exec(brain_home, _some("brain next", "08:10", 3, 3) + _some("brain next", "08:40", 2, 3))
    rep = _report()
    assert _row(rep, "brain next")["uncovered"] == 2 == rep["commands"]["uncovered"]
    gaps = [(g["from"][11:16], g["to"][11:16]) for g in rep["coverage"]["gaps"]]
    assert gaps == [("00:00", "07:59"), ("08:29", "09:30"), ("12:00", "00:00")]
    assert "no sample" in _text() and "08:29-09:30" in _text()


def test_the_split_is_perfs_own(brain_home):
    assert perfmachine.LOADED != perf.QUIET and perfmachine.LOADED in [b for b, _ in perf.LOADS]
    assert perfmachine.busy(perfmachine.BUSY_PCT) and not perfmachine.busy(perfmachine.BUSY_PCT - 0.1)


# --- what is not known is said --------------------------------------------------------------------------------------

@pytest.mark.parametrize("name, path, said", [
    ("samples", "ledger/machine-2026-11-10.jsonl", "no machine ledger for 2026-11-10"),
    ("exec", "ledger/engine", "no exec ledger for 2026-11-10"),
    ("events", "ledger/events-2026-11.jsonl", "no events ledger for 2026-11"),
    ("guards", "ledger/guards-2026-11.jsonl", "no guards ledger for 2026-11"),
    ("tokens", "usage/sessions.json", "no token ledger")])
def test_a_missing_ledger_is_said_by_name_never_0(brain_home, name, path, said):
    _day(brain_home)
    f = brain_home / path
    for x in f.glob("*") if f.is_dir() else [f]:
        x.unlink()
    rep = _report()
    assert rep["missing"] == [name]
    assert rep["ledgers"][name]["lines"] is None and said in rep["ledgers"][name]["why"]
    assert said in _text()
    if name == "samples":
        assert rep["cpu"] is None and rep["memory"] is None and rep["coverage"]["samples"] is None
        return
    (peak,) = rep["cpu"]["peaks"]
    if name == "exec":
        assert peak["runs"] is None and rep["commands"] is None
        assert peak["guards"] == {"runs": None, "decisions": {"asked": 1, "denied": 1}}
        assert "brain check 12 %" in peak["label"]                    # how many runs is unknown, so not said
    elif name == "events":
        assert peak["sessions"]["started"] is None and peak["sessions"]["ended"] is None
        assert "session 11111111" in peak["label"]                    # its name was there
    elif name == "guards":
        assert peak["guards"] == {"runs": 3, "decisions": None}
    else:
        assert peak["tokens"] is None


def test_a_month_file_that_begins_after_the_day_knows_nothing_of_it(brain_home):
    """One file a month: the days before its first line are unknown, not days without a run or a refusal."""
    _day(brain_home)
    _exec(brain_home, [_run("brain check", _t("09:00", DAY + timedelta(days=4)), 60)], "2026-11")
    (brain_home / "ledger" / "engine" / "exec-2026-11-10.jsonl").unlink()
    (brain_home / "ledger" / "engine" / "exec-bash-2026-11-10.jsonl").unlink()
    late = DAY + timedelta(days=4)
    _events(brain_home, [_start(LOT, late, "lot-a")])
    _guards(brain_home, [_denied(LOT, late)])
    rep = _report()
    assert rep["missing"] == ["exec", "events", "guards"] and rep["commands"] is None
    assert rep["ledgers"]["guards"]["why"] == "the guards ledger begins on 2026-11-14"
    assert rep["ledgers"]["exec"]["why"] == "no exec run from 2026-10-14 to 2026-11-10"
    assert rep["cpu"]["peaks"][0]["guards"] == {"runs": None, "decisions": None}
    _guards(brain_home, [_denied(LOT, _t("10:00", DAY - timedelta(days=20)))], "2026-10")
    rep = _report()   # a month before has some: the ledger was there, and nothing was refused that day
    assert rep["ledgers"]["guards"]["lines"] == 0 and rep["cpu"]["peaks"][0]["guards"]["decisions"] == {}


def test_nothing_at_all(brain_home):
    rep = _report()
    assert rep["missing"] == ["samples", "exec", "events", "guards", "tokens"]
    assert (rep["cpu"], rep["memory"], rep["commands"], rep["host"]) == (None, None, None, HOST)
    assert "no machine ledger" in _text()


def test_a_sample_without_memory_or_rate_is_unknown(brain_home):
    _machine(brain_home, _minutes(mem=None))
    rep = _report()
    assert rep["memory"] is None and rep["coverage"]["unknown"] == {"cpu_pct": 0, "committed_pct": 241}
    assert "committed memory: unknown" in _text()
    _machine(brain_home, [_sample(_t("08:00"), None), *_minutes("08:01", "08:09", hot=None)])
    assert _report()["coverage"]["unknown"] == {"cpu_pct": 1, "committed_pct": 0}


def test_malformed_lines_cost_themselves_and_are_counted(brain_home):
    _day(brain_home)
    want = _report()["cpu"]["peaks"]
    _machine(brain_home, ["not json", "[1]", {"v": 99, "kind": "sample", "at": "2026-11-10T10:00:00Z"},
                          {**_sample(_t("10:02"), 100.0), "at": "yesterday"}, *_minutes()])
    with open(brain_home / "ledger" / "guards-2026-11.jsonl", "a", encoding="utf-8") as fh:
        fh.write('{"at": 5}\n[]\nhalf a li')
    with open(brain_home / "ledger" / "engine" / "exec-2026-11-10.jsonl", "a", encoding="utf-8") as fh:
        fh.write('{"kind": "exec", "task": "no time"}\nnope\n')
    rep = _report()
    assert rep["cpu"]["peaks"] == want
    assert [rep["ledgers"][k]["skipped"] for k in ("samples", "guards", "exec")] == [4, 3, 2]
    (brain_home / "usage" / "sessions.json").write_text("{half", encoding="utf-8")
    rep = _report()
    assert rep["missing"] == ["tokens"] and "cannot be read" in rep["ledgers"]["tokens"]["why"]


def test_a_damaged_packed_day_is_not_a_quiet_day(brain_home):
    _day(brain_home)
    (brain_home / "ledger" / "machine-2026-11-10.jsonl").unlink()
    (brain_home / "ledger" / "machine-2026-11-10.jsonl.gz").write_bytes(b"\x1f\x8bbroken")
    rep = _report()
    assert rep["missing"] == ["samples"] and "2026-11-10" in rep["ledgers"]["samples"]["why"]


# --- one machine at a time ------------------------------------------------------------------------------------------

def test_another_hosts_samples_and_runs_are_never_joined(brain_home):
    _day(brain_home)
    want = _report()
    mine, theirs = _minutes(), _minutes(hot=("11:01", "11:05"), host="box-b")
    _machine(brain_home, [x for pair in zip(mine, theirs, strict=True) for x in pair])
    with open(brain_home / "ledger" / "engine" / "exec-2026-11-10.jsonl", "a", encoding="utf-8") as fh:
        fh.write(_json(_run("brain views", _t("10:01"), 200, host="box-b")) + "\n")
    rep = _report()
    assert rep["cpu"] == want["cpu"] and rep["commands"] == want["commands"]
    assert rep["hosts"] == {HOST: 241, "box-b": 241} and rep["ledgers"]["exec"]["other_hosts"] == 1
    # the other one, asked for: its own samples and runs; the ledgers that name no host are this machine's
    rep = _report("--day", "2026-11-10", "--host", "box-b")
    (peak,) = rep["cpu"]["peaks"]
    assert peak["from"][11:16] == "11:00" and peak["runs"]["tasks"] == []
    assert rep["missing"] == ["events", "guards", "tokens"] and peak["tokens"] is None
    assert "name no host" in rep["ledgers"]["guards"]["why"]
    text = _text("--day", "2026-11-10", "--host", "box-b")
    assert "box-b" in text and "lot-a" not in text


def test_a_host_with_no_sample_is_unknown_not_quiet(brain_home):
    _day(brain_home)
    rep = _report("--day", "2026-11-10", "--host", "box-z")
    assert (rep["cpu"], rep["memory"], rep["coverage"]["samples"]) == (None, None, 0)
    assert rep["ledgers"]["samples"]["other_hosts"] == 241 and rep["ledgers"]["exec"]["other_hosts"] == 7
    assert "CPU: unknown" in _text("--day", "2026-11-10", "--host", "box-z")


def test_the_only_host_of_the_samples_is_the_one_read(brain_home, monkeypatch):
    _machine(brain_home, _minutes())
    monkeypatch.setenv("BRAIN_HOST", "box-c")
    rep = _report()
    assert rep["host"] == HOST and "events" in rep["missing"]


# --- what the review found (each seen failing on the first version) --------------------------------------------------

def _line_day(home, *lines, **kw):
    """The quiet fixture day with other lines put in."""
    _machine(home, sorted([*_minutes(hot=None, **kw), *lines], key=lambda x: x["at"]))


def test_runs_seen_on_a_busy_machine_are_no_quiet_side_of_the_code(brain_home):
    """perf's « quiet » is 0-1 other brain run: 6 runs one at a time at 97 % CPU are not the new version's quiet."""
    eve = DAY - timedelta(days=1)
    _verdict_day(brain_home, _some("brain next", "10:02", 6, 9, version="1.1.0"),
                 _some("brain next", "08:10", 6, 3, day=eve))
    row = _row(_report(), "brain next")
    assert (row["verdict"], row["load"], row["code"]) == ("unknown", None, None)


def test_runs_seen_on_a_quiet_machine_are_not_loaded_by_other_brain_runs(brain_home):
    crowd = [_run("brain views", _t("11:00"), 1200) for _ in range(4)]
    _verdict_day(brain_home, _some("brain next", "08:10", 6, 3) + _some("brain next", "11:02", 6, 9) + crowd)
    row = _row(_report(), "brain next")          # at 10 % CPU the samples say quiet, whatever else ran
    assert (row["verdict"], row["load"], row["quiet"]["runs"]) == ("unknown", None, 12)


def test_the_ledger_fills_in_only_the_runs_no_sample_covers(brain_home):
    """The old version ran before the sampler did: its quiet side is the ledger's, the new one's is the samples'."""
    old = _some("brain next", "08:10", 6, 2, day=DAY - timedelta(days=5))
    _verdict_day(brain_home, _some("brain next", "08:10", 6, 6, version="1.1.0"))
    _exec(brain_home, old, "2026-11-05")
    row = _row(_report(), "brain next")
    assert row["verdict"] == "code" and row["code"] == {"factor": 3.0, "from": "1.0.0", "to": "1.1.0", "by": "ledger"}


def test_a_peak_outside_what_a_ledger_holds_is_unknown_in_it(brain_home):
    """Two months, each with its peak, the ledgers with a file for the second alone (and an older one, so that they had
    begun): the first peak's are unknown, never 0."""
    first = datetime(2026, 10, 31, tzinfo=timezone.utc)
    _day(brain_home)
    _machine(brain_home, _minutes(day=first), "2026-10-31")
    _exec(brain_home, [_run("brain check", first - timedelta(days=2), 5)], "2026-10-29")
    for write in (_events, _guards):
        write(brain_home, [_denied(LOT, first - timedelta(days=40))], "2026-09")
    rep = _report("--since", "2026-10-31")
    old, new = sorted(rep["cpu"]["peaks"], key=lambda p: p["from"])
    assert old["from"][:10] == "2026-10-31" and rep["missing"] == []
    assert old["runs"] is None and old["guards"] == {"runs": None, "decisions": None}
    assert (old["sessions"]["started"], old["sessions"]["ended"]) == (None, None)
    assert new["runs"]["tasks"][0]["count"] == 2
    assert new["guards"] == {"runs": 3, "decisions": {"asked": 1, "denied": 1}}
    assert "2026-10-31" in rep["ledgers"]["exec"]["absent"] and rep["ledgers"]["guards"]["absent"] == ["2026-10"]
    text = _text("--since", "2026-10-31")
    assert "brain runs  unknown" in text and "0 run(s)" not in text


def test_a_ledger_that_begins_after_the_peak_in_its_own_day_knows_nothing_of_it(brain_home):
    _day(brain_home)
    late = _t("11:00")
    _exec(brain_home, [_run("brain check", late, 60)])
    _exec(brain_home, [], bash=True)
    _events(brain_home, [_start(LOT, late, "lot-a")])
    _guards(brain_home, [_denied(LOT, late)])
    _tokens(brain_home, {"a": {"session_id": LOT, "hours": {"2026-11-10T11": {"tokens": 5}}}})
    rep = _report()
    (peak,) = rep["cpu"]["peaks"]
    assert rep["missing"] == [] and rep["ledgers"]["exec"]["lines"] == 1
    assert peak["runs"] is None and peak["guards"] == {"runs": None, "decisions": None}
    assert peak["sessions"]["started"] is None and peak["tokens"] is None


def test_a_host_with_samples_and_no_run_has_no_exec_ledger(brain_home):
    _day(brain_home)
    _machine(brain_home, _minutes(host="box-b"))
    rep = _report("--day", "2026-11-10", "--host", "box-b")
    assert "exec" in rep["missing"] and rep["commands"] is None and "of this host" in rep["ledgers"]["exec"]["why"]
    assert rep["cpu"]["peaks"][0]["runs"] is None


@pytest.mark.parametrize("written, total", [("10:30", 6_000_000), ("09:59", None), ("08:30", None)])
def test_a_token_ledger_is_known_up_to_its_last_write(brain_home, written, total):
    _day(brain_home)
    f, at = brain_home / "usage" / "sessions.json", _t(written).timestamp()
    os.utime(f, (at, at))
    rep = _report()
    got = rep["cpu"]["peaks"][0]["tokens"]
    assert (got and got["total"]) == total and f"as of {written}" in rep["ledgers"]["tokens"]["why"]
    assert f"token ledger as of {written}" in _text() and rep["missing"] == []


def test_a_token_ledger_last_written_before_the_day_is_missing(brain_home):
    _day(brain_home)
    at = (DAY - timedelta(hours=1)).timestamp()
    os.utime(brain_home / "usage" / "sessions.json", (at, at))
    assert _report()["missing"] == ["tokens"]


def test_mostly_is_more_than_all_the_named_owners_together(brain_home):
    owners = [{"kind": "other", "name": f"tool{i}.exe", "count": 1, "cpu_pct": pct, "rss_mb": 10}
              for i, pct in enumerate((12.0, 9.0, 8.0, 8.0, 8.0))]
    _line_day(brain_home, _sample(_t("10:00:30"), 80.0, owners, interval=30.0))
    (peak,) = _report()["cpu"]["peaks"]
    assert peak["label"] == "tool0 12 %, tool1 9 %, tool2 8 %, 2 others 16 %, unattributed 35 %"


def test_a_since_with_an_offset_is_read_in_utc(brain_home):
    eve = DAY - timedelta(days=1)
    _machine(brain_home, _minutes("23:01", "23:59", day=eve, hot=None), "2026-11-09")
    _machine(brain_home, _minutes())
    rep = _report("--since", "2026-11-10T01:00:00+02:00", now=_t("13:00").astimezone(timezone(timedelta(hours=9))))
    assert (rep["since"], rep["until"]) == ("2026-11-09T23:00:00.000Z", "2026-11-10T13:00:00.000Z")
    assert rep["ledgers"]["samples"]["absent"] == [] and rep["coverage"]["samples"] == 59 + 241
    assert rep["ledgers"]["exec"]["absent"] == ["2026-11-09", "2026-11-10"]


def test_owners_without_a_number_are_unknown_and_said(brain_home):
    odd = [{**r, "cpu_pct": "n/a"} for r in HOT]
    _machine(brain_home, [_sample(_t("10:00"), 10.0), _sample(_t("10:01"), 90.0, HOT), _sample(_t("10:02"), 90.0, odd)])
    (peak,) = _report()["cpu"]["peaks"]
    assert (peak["samples"], peak["named_samples"]) == (2, 1)
    assert peak["label"].startswith("pytest (session 11111111) 61 %")
    assert "1 of its 2 samples" in _text()
    _machine(brain_home, [_sample(_t("10:00"), 10.0), _sample(_t("10:02"), 90.0, odd)])
    (peak,) = _report()["cpu"]["peaks"]
    assert (peak["named_samples"], peak["sessions"]["active"], peak["unattributed_pct"]) == (0, None, None)
    text = _text().split("committed memory:")[0]
    assert peak["label"].startswith("unknown") and "sessions    unknown" in text and "none seen" not in text


NOT_A_NUMBER = ["NaN", "Infinity", "-Infinity", "1e400"]


@pytest.mark.parametrize("number", NOT_A_NUMBER)
@pytest.mark.parametrize("where", ["cpu", "memory", "interval_s", "owner", "disk"])
def test_a_number_that_is_none_costs_its_own_measure(brain_home, where, number):
    _day(brain_home)
    line = _sample(_t("10:00:30"), 97.0, [dict(r) for r in HOT], interval=30.0)
    part, key = {"cpu": (line["cpu"], "pct"), "memory": (line["memory"], "committed_pct"),
                 "interval_s": (line, "interval_s"), "owner": (line["processes"]["owners"][0], "cpu_pct"),
                 "disk": (line["disk_io"], "read_bps")}[where]
    part[key] = "@"
    raw = _json(line).replace('"@"', number)
    _machine(brain_home, [*_minutes(last="10:00"), raw, *_minutes("10:01")])
    rep = _report()                                                       # strict JSON: no NaN in it either
    assert rep["cpu"]["highest"] == 97.0 and rep["coverage"]["samples"] == 242 and "10:00-10:05" in _text()
    assert rep["busiest"]["read_bps"]["value"] == 1000
    assert rep["coverage"]["covered_s"] <= 241 * 60


@pytest.mark.parametrize("number", NOT_A_NUMBER)
def test_a_run_without_a_length_is_skipped(brain_home, number):
    _day(brain_home)
    want = _report()
    f = brain_home / "ledger" / "engine" / "exec-2026-11-10.jsonl"
    bad = _json(_run("brain check", _t("10:01"), 77)).replace(":77", f":{number}")
    f.write_text(f.read_text(encoding="utf-8") + bad + "\n", encoding="utf-8")
    rep = _report()
    assert rep["cpu"] == want["cpu"] and rep["commands"] == want["commands"] and rep["ledgers"]["exec"]["skipped"] == 1


@pytest.mark.parametrize("row", [
    {"session_id": LOT, "days": 5}, {"session_id": LOT, "days": [{}]}, {"session_id": LOT, "hours": 3},
    {"session_id": [1], "hours": {"2026-11-10T10": {"tokens": 1}}},
    {"session_id": LOT, "hours": {"2026-11-10T10": {"tokens": "many"}, "2026-11-10Tzz": {"tokens": 1}, "": 5}}])
def test_an_odd_token_row_costs_itself(brain_home, row):
    _day(brain_home)
    f = brain_home / "usage" / "sessions.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    data["rows"]["odd"] = row
    f.write_text(json.dumps(data), encoding="utf-8")
    assert _report()["cpu"]["peaks"][0]["tokens"]["total"] == 6_000_000
    f.write_text(json.dumps(data).replace('"many"', "NaN"), encoding="utf-8")
    assert _report()["cpu"]["peaks"][0]["tokens"]["total"] == 6_000_000


def test_a_machine_that_hardly_worked_has_its_peak_too(brain_home):
    _machine(brain_home, [_sample(_t("10:00"), 0.0), _sample(_t("10:01"), 0.06)])
    assert _report()["cpu"]["peaks"][0]["max"] == 0.06


@pytest.mark.parametrize("argv", [["--day", "0001-01-01"], ["--since", "99999999d"], ["--since", "99999999999999d"],
                                  ["--since", "0001-01-01T00:00:00+14:00"], ["--day", "1969-12-31"],
                                  ["--day", "1970-01-20"], ["--since", "1960-01-01"]])
def test_a_period_out_of_the_calendar_is_exit_2(brain_home, capsys, argv):
    assert perfmachine.main(argv, out=io.StringIO(), now=NOW) == 2
    assert argv[1] in capsys.readouterr().err


def test_what_is_kept_and_computed_does_not_grow_with_the_peaks(brain_home, monkeypatch):
    """Out of the period a sample is its time and its CPU; an owner's usual memory is computed once a report."""
    _machine(brain_home, _minutes(day=DAY - timedelta(days=1)), "2026-11-09")
    _machine(brain_home, [_sample(_t("08:00") + timedelta(minutes=i), 90.0 if i % 20 < 2 else 10.0,
                                  mem=80.0 if i % 20 < 2 else 40.0) for i in range(240)])
    until = DAY + timedelta(days=1)
    by, _, _ = perfmachine.read_samples(DAY, until, DAY - timedelta(days=28))
    out = [p for p in by[HOST] if p.at < DAY.timestamp()]
    assert len(out) == 241 and all(p.cpu is not None and not p.owners and p.memory is None for p in out)
    calls, usual = [], perfmachine.usual_memory
    monkeypatch.setattr(perfmachine, "usual_memory", lambda pts: calls.append(len(pts)) or usual(pts))
    assert len(_report("--day", "2026-11-10", "--top", "0")["memory"]["peaks"]) == 12 and calls == [240]


def test_a_minute_is_counted_once(brain_home):
    """Two samples that overlap, and the first of the day, which began the day before."""
    _machine(brain_home, [_sample(_t("00:00:30"), 97.0, HOT), *(_sample(_t("00:01") + timedelta(minutes=i), 97.0, HOT,
                                                                       interval=90.0) for i in range(5))])
    rep = _report()
    assert rep["coverage"]["covered_s"] == 300 and rep["cpu"]["seconds"] == 300 == rep["cpu"]["peaks"][0]["seconds"]


def test_a_brain_command_with_no_name_has_no_count(brain_home):
    owners = [{"kind": "brain", "name": "brain", "count": 2, "cpu_pct": 60.0, "rss_mb": 200}]
    _line_day(brain_home, _sample(_t("10:00:30"), 80.0, owners, interval=30.0))
    _exec(brain_home, [_run("brain check", _t("10:00:05"), 20), _run("brain views", _t("10:00:05"), 20)])
    assert _report()["cpu"]["peaks"][0]["label"] == "brain 60 %, unattributed 20 %"


def test_a_slow_command_that_only_failed_is_counted(brain_home):
    _day(brain_home)
    _exec(brain_home, [_run("brain check", _t("08:10"), 60), _run("brain views", _t("08:20"), 90, exit=1),
                       _run("brain nxt", _t("08:20"), 0.2, exit=2)])
    rep = _report()
    assert rep["commands"]["failed"] == 1 and [r["task"] for r in rep["commands"]["rows"]] == ["brain check"]
    assert "1 more slow command(s) had no successful run" in _text()


def test_the_reason_a_ledger_is_missing_is_the_right_one(brain_home):
    _day(brain_home)
    _exec(brain_home, ["not json", '{"kind": "exec"}'])
    _exec(brain_home, [], bash=True)
    _guards(brain_home, ["not json"])
    led = _report()["ledgers"]
    assert led["exec"]["why"] == "no exec run from 2026-10-14 to 2026-11-10" and led["exec"]["skipped"] == 2
    assert "could be read" in led["guards"]["why"] and led["guards"]["lines"] is None


def test_a_damaged_packed_file_beside_a_good_one_costs_itself(brain_home):
    _day(brain_home)
    want = _report()["cpu"]
    (brain_home / "ledger" / "machine-2026-11-10.jsonl.gz").write_bytes(b"\x1f\x8bbroken")
    rep = _report()
    assert rep["cpu"] == want and rep["missing"] == [] and "2026-11-10" in rep["ledgers"]["samples"]["why"]


# --- the lines each number draws ------------------------------------------------------------------------------------

def test_busy_is_from_70_percent(brain_home):
    lines = [_sample(_t("08:00") + timedelta(minutes=i), 69.9 if i < 60 else 70.0) for i in range(120)]
    _machine(brain_home, lines)
    _exec(brain_home, _some("brain next", "08:10", 6, 3) + _some("brain next", "09:10", 6, 9))
    row = _row(_report(), "brain next")
    assert (row["quiet"]["runs"], row["busy"]["runs"], row["load"]["factor"]) == (6, 6, 3.0)


def test_a_run_counts_when_half_of_it_is_in_samples(brain_home):
    """Samples to 08:10:00, then none for an hour: 50 % of the first run is covered, 49 % of the others."""
    _machine(brain_home, [*_minutes("08:00", "08:10", hot=None), *_minutes("09:10", "10:00", hot=None)])
    _exec(brain_home, [_run("brain next", _t("08:09:10"), 100), _run("brain next", _t("08:09:11"), 100),
                       _run("brain next", _t("08:09:11"), 100)])
    row = _row(_report(), "brain next")
    assert (row["runs"], row["quiet"]["runs"], row["uncovered"]) == (3, 1, 2)


def test_failed_runs_are_not_judged(brain_home):
    _verdict_day(brain_home, _some("brain next", "08:10", 6, 3) + _some("brain next", "08:30", 9, 60, exit=1)
                 + _some("brain next", "10:02", 6, 3.1) + _some("brain next", "10:10", 9, 60, exit=1))
    row = _row(_report(), "brain next")
    assert (row["runs"], row["quiet"]["runs"], row["busy"]["runs"], row["load"]["factor"]) == (12, 6, 6, 1.03)


def test_the_busy_runs_are_the_periods_and_the_quiet_ones_of_its_versions(brain_home):
    eve = DAY - timedelta(days=1)
    _machine(brain_home, _minutes(hot=("10:01", "10:20")))
    _machine(brain_home, _minutes(hot=("10:01", "10:20"), day=eve), "2026-11-09")
    _exec(brain_home, _some("brain next", "08:10", 6, 3) + _some("brain next", "10:02", 5, 9))
    _exec(brain_home, _some("brain next", "10:02", 7, 90, day=eve) + _some("brain next", "08:30", 4, 3, day=eve)
          + _some("brain next", "08:10", 8, 50, day=eve, version="0.9.0"), "2026-11-09")
    row = _row(_report(), "brain next")
    assert row["busy"] == {"runs": 5, "median_s": 9.0} and row["load"]["runs"] == 5 and row["load"]["factor"] == 3.0
    assert row["quiet"] == {"runs": 10, "median_s": 3.0}


@pytest.mark.parametrize("again, count", [("09:16", 1), ("09:16:01", 2)])
def test_stretches_five_minutes_apart_are_one_peak_and_no_more(brain_home, again, count):
    """High to 09:10, then again over the minute before ``again``: 300 s apart, or 301."""
    _machine(brain_home, [*_minutes("09:00", "09:09", hot=None), _sample(_t("09:10"), 90.0),
                          *_minutes("09:11", "09:15", hot=None), _sample(_t(again), 90.0)])
    assert _report()["cpu"]["count"] == count


@pytest.mark.parametrize("cpu, label", [(80.0, "tool 40 %, unattributed 40 %"),
                                        (80.2, "mostly unattributed 40 %; named: tool 40 %")])
def test_mostly_is_strictly_more_than_the_named_owners(brain_home, cpu, label):
    owners = [{"kind": "other", "name": "tool.exe", "count": 1, "cpu_pct": 40.0, "rss_mb": 10}]
    _line_day(brain_home, _sample(_t("10:00:30"), cpu, owners, interval=30.0))
    assert _report()["cpu"]["peaks"][0]["label"] == label


@pytest.mark.parametrize("grown, mostly", [(10_000, False), (9_999, True)])
def test_a_memory_peak_is_told_by_half_of_its_growth(brain_home, grown, mostly):
    """The commit charge grew by 20,000 MiB, from 40,000."""
    held = [{"kind": "other", "name": "tool.exe", "count": 1, "cpu_pct": 1.0, "rss_mb": 1000}]
    _machine(brain_home, [*(_sample(_t("09:00") + timedelta(minutes=i), owners=held) for i in range(9)),
                          _sample(_t("09:09"), owners=[{**held[0], "rss_mb": 1000 + grown}], mem=60.0)])
    assert _report()["memory"]["peaks"][0]["label"].startswith("mostly unattributed") is mostly


@pytest.mark.parametrize("last, gaps", [("08:16", []), ("08:16:01", [["08:00", "08:15", 901]])])
def test_a_gap_is_more_than_fifteen_minutes(brain_home, last, gaps):
    """From 08:00 to the minute that ends at ``last``; one without an interval covers what is no gap."""
    now = _t(last)
    _machine(brain_home, [_sample(_t("00:00") + timedelta(minutes=i)) for i in range(481)] + [_sample(now)])
    got = _report("--day", "2026-11-10", now=now + timedelta(seconds=1))["coverage"]
    assert [[g["from"][11:16], g["to"][11:16], g["seconds"]] for g in got["gaps"]] == gaps
    bare = now - timedelta(minutes=1)            # 900 s after 08:00, or 901
    _machine(brain_home, [_sample(_t("08:00")), _sample(bare, interval=None)])
    got = _report("--day", "2026-11-10", now=bare + timedelta(seconds=1))["coverage"]
    assert got["covered_s"] == (60 if gaps else 960)


def test_the_usual_memory_is_the_median_an_unnamed_owner_counting_0(brain_home):
    rows = [{"a": 30.0, "b": 9.0, "c": 8.0}, {"a": 10.0, "b": 3.0}, {"a": 40.0, "c": 2.0, "d": 7.0},
            {"a": 20.0, "b": 6.0}]
    pts = [perfmachine.Point(i, i, 1.0, commit=float(10 * i), owners=tuple(
        (("other", k, ""), "", 1.0, v) for k, v in row.items())) for i, row in enumerate(rows)]
    pts.append(perfmachine.Point(9, 9, 1.0, commit=99.0))        # it names no process: it is no sample of theirs
    usual, commit = perfmachine.usual_memory(pts)
    assert {k[1]: v for k, v in usual.items()} == {"a": 25.0, "b": 4.5, "c": 1.0} and commit == 20.0
    assert {k[1]: v for k, v in perfmachine.usual_memory(pts[:3])[0].items()} == {"a": 30.0, "b": 3.0, "c": 2.0}


def test_only_the_runs_of_the_period_are_counted_and_none_after_it_is_judged(brain_home):
    """The day has 6 runs and one that ends on its first instant; the eve's have no sample, the next day's have."""
    eve, morrow = DAY - timedelta(days=1), DAY + timedelta(days=1)
    _machine(brain_home, _minutes(hot=None))
    _machine(brain_home, _minutes(hot=None, day=morrow), "2026-11-11")
    _exec(brain_home, _some("brain next", "08:10", 6, 3) + [_run("brain next", eve + timedelta(hours=23.75), 900)])
    _exec(brain_home, _some("brain next", "08:10", 4, 3, day=eve), "2026-11-09")
    _exec(brain_home, [_run("brain next", _t("23:45"), 900), *_some("brain next", "08:10", 5, 50, day=morrow)],
          "2026-11-11")
    row = _row(_report(), "brain next")
    assert (row["runs"], row["uncovered"], row["quiet"]) == (7, 1, {"runs": 6, "median_s": 3.0})


def test_the_tokens_are_those_of_every_hour_the_peak_touches(brain_home):
    _day(brain_home)
    _machine(brain_home, _minutes(hot=("09:58", "10:03")))
    _tokens(brain_home, {"a": {"session_id": LOT, "hours": {f"2026-11-10T{h}": {"tokens": n} for h, n in
                                                            (("08", 1), ("09", 10), ("10", 100), ("11", 1000))}}})
    got = _report()["cpu"]["peaks"][0]["tokens"]
    assert (got["hours"], got["total"]) == (["2026-11-10T09", "2026-11-10T10"], 110)


def test_a_session_named_the_month_before_keeps_its_name(brain_home):
    first = datetime(2026, 11, 1, tzinfo=timezone.utc)
    _machine(brain_home, _minutes(day=first), "2026-11-01")
    _events(brain_home, [_start(LOT, first - timedelta(days=9), "lot-old")], "2026-10")
    _events(brain_home, [_start(OTHER, first)])
    assert "session lot-old" in _report("--day", "2026-11-01")["cpu"]["peaks"][0]["label"]


def test_a_share_weighs_the_time_of_its_sample(brain_home):
    one = [{"kind": "suite", "count": 1, "cpu_pct": 60.0, "rss_mb": 10}]
    two = [{"kind": "suite", "count": 1, "cpu_pct": 20.0, "rss_mb": 10}]
    _machine(brain_home, [_sample(_t("10:01"), 90.0, one), _sample(_t("10:04"), 90.0, two, interval=180.0)])
    (peak,) = _report()["cpu"]["peaks"]
    assert peak["owners"][0]["cpu_pct"] == 30.0 and peak["unattributed_pct"] == 60.0


def test_the_count_beside_a_command_leaves_out_its_runs_under_a_second(brain_home):
    _day(brain_home)
    _exec(brain_home, [_run("brain check", _t("10:01"), 60), _run("brain check", _t("10:03"), 0.5)])
    (peak,) = _report()["cpu"]["peaks"]
    assert "brain check 12 %" in peak["label"] and peak["runs"]["light"] == 2   # and a hook's bash path


# --- the command line -----------------------------------------------------------------------------------------------

def test_the_json_keeps_its_keys(brain_home):
    _day(brain_home)
    full = _report()
    assert list(full) == ["since", "until", "host", "hosts", "missing", "ledgers", "coverage", "cpu", "memory",
                          "busiest", "commands"]
    assert set(full["cpu"]["peaks"][0]) == {"from", "to", "seconds", "samples", "max", "mean", "at", "label", "owners",
                                            "named_samples", "unattributed_pct", "ended_pct", "runs", "sessions",
                                            "guards", "tokens"}
    assert set(full["commands"]) == {"since", "busy_pct", "count", "runs", "uncovered", "failed", "rows"}
    assert full["busiest"]["max_core_pct"] == {"value": 100.0, "at": "2026-11-10T10:01:00.000Z"}
    (brain_home / "ledger" / "machine-2026-11-10.jsonl").unlink()
    assert list(_report()) == list(full)


@pytest.mark.parametrize("argv", [["--day", "yesterday"], ["--day", "2026-13-01"], ["--day", "2027-01-01"],
                                  ["--since", "soon"], ["--since", "2027-01-01"]])
def test_a_bad_period_is_exit_2(brain_home, capsys, argv):
    assert perfmachine.main(argv, out=io.StringIO(), now=NOW) == 2
    assert argv[1] in capsys.readouterr().err


def test_bad_arguments_are_exit_2(brain_home, capsys):
    for argv in (["--day", "2026-11-10", "--since", "2d"], ["--top", "-1"], ["--nope"]):
        with pytest.raises(SystemExit) as exc:
            perfmachine.main(argv, out=io.StringIO(), now=NOW)
        assert exc.value.code == 2


def test_the_default_is_today_and_since_spans_days(brain_home):
    _day(brain_home)
    today = _report("--top", "0", now=_t("11:00"))                # no --day: today, up to now
    assert (today["since"], today["until"]) == ("2026-11-10T00:00:00.000Z", "2026-11-10T11:00:00.000Z")
    assert today["coverage"]["samples"] == 180                    # up to now, not at now
    rep = _report("--since", "2026-11-09")
    assert rep["cpu"]["highest"] == 97.0 and rep["ledgers"]["samples"]["absent"] == ["2026-11-09", "2026-11-11",
                                                                                     "2026-11-12"]
    assert rep["missing"] == [] and "11-10 10:00" in _text("--since", "2026-11-09")
    assert "no machine ledger for 2026-11-09" in _text("--since", "2026-11-09")
