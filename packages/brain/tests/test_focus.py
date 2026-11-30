"""brain focus record, the owner's focus ledger (wi-brain-focus-record; spec-brain-focus-app FA-5): one session
outcome appended once by its event_id to $BRAIN_HOME/ledger/focus/<yyyy-mm>.jsonl, v on each line, unknown keys kept;
a double replay and a crash between the append and the index append nothing twice."""

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from brain import cli, faults, focus, paths, schema

FIXTURES = Path(__file__).parent / "fixtures" / "formats" / "focus" / "v1"
AT = "2026-11-30T12:00:00.000Z"
OUTCOME = {"event_id": "0192f1c2-7a3b-7c4d-8e5f-0a1b2c3d4e5f", "task_id": "6f1c2a9e-1b2c-5d3e-8f40-123456789abc",
           "outcome": "completed", "minutes": 25, "focused_ms": 1500000, "extra": {"device": "phone"}}


def _ledger() -> Path:
    return paths.ledger_dir() / "focus"


def _lines(month: str = "2026-11") -> list[dict]:
    return focus.lines(_ledger() / f"{month}.jsonl")


def test_a_line_is_v_event_id_recorded_at_then_the_outcome_as_given():
    out = focus.record(OUTCOME, at=AT)
    assert out == {"v": 1, "event_id": OUTCOME["event_id"], "status": "recorded",
                   "file": str(_ledger() / "2026-11.jsonl")}
    (line,) = _lines()
    assert list(line) == ["v", "event_id", "recorded_at", "task_id", "outcome", "minutes", "focused_ms", "extra"]
    assert line == {"v": 1, "recorded_at": AT, **OUTCOME}            # an unknown key kept, never dropped
    assert schema.validate("focus", line, schema.STRICT) == ([], [])
    raw = (_ledger() / "2026-11.jsonl").read_text(encoding="utf-8")
    assert raw.endswith("}\n") and raw.count("\n") == 1


def test_a_double_replay_appends_once():
    assert focus.record(OUTCOME, at=AT)["status"] == focus.RECORDED
    again = focus.record({**OUTCOME, "outcome": "abandoned"}, at="2026-12-01T08:00:00.000Z")
    assert again["status"] == focus.DUPLICATE and again["file"] == str(_ledger() / "2026-11.jsonl")
    assert len(_lines()) == 1 and _lines()[0]["outcome"] == "completed"
    assert not (_ledger() / "2026-12.jsonl").exists()
    index = json.loads((_ledger() / "index.json").read_text(encoding="utf-8"))
    assert index["ids"] == {OUTCOME["event_id"]: "2026-11"} and index["v"] == 1


def test_the_month_is_the_recording_one_and_the_index_spans_them():
    focus.record(OUTCOME, at=AT)
    other = {**OUTCOME, "event_id": "evt-2"}
    assert focus.record(other, at="2026-12-01T08:00:00.000Z")["file"].endswith("2026-12.jsonl")
    assert [f.name for f in focus.months(_ledger())] == ["2026-11.jsonl", "2026-12.jsonl"]
    assert focus.record(OUTCOME, at="2026-12-02T08:00:00.000Z")["status"] == focus.DUPLICATE


@pytest.mark.parametrize("damage", ["missing", "garbage", "newer", "stale"])
def test_the_index_is_derived_the_ledger_is_the_truth(damage):
    focus.record(OUTCOME, at=AT)
    index = _ledger() / "index.json"
    if damage == "missing":
        index.unlink()
    elif damage == "garbage":
        index.write_text("{not json", encoding="utf-8")
    elif damage == "newer":
        index.write_text(json.dumps({"v": 9, "ids": {}}), encoding="utf-8")
    else:   # an index that covers no byte of the month and names no id: a call that died before writing it
        index.write_text(json.dumps({"v": 1, "files": {}, "ids": {}}), encoding="utf-8")
    assert focus.record(OUTCOME, at=AT)["status"] == focus.DUPLICATE
    assert len(_lines()) == 1


def _brain(*args, stdin: str = "", **env):
    e = {**os.environ, **env}
    return subprocess.run([sys.executable, "-m", "brain", *args], input=stdin, capture_output=True, text=True, env=e,
                          timeout=120)


def test_a_crash_between_the_append_and_the_index_records_once(tmp_path):
    """A process killed after its line is appended and synced, before the index is moved (BRAIN_FAULT
    write@*/index.json:killed): the replay finds the line in the ledger and appends nothing."""
    src = tmp_path / "outcome.json"
    src.write_text(json.dumps(OUTCOME), encoding="utf-8")
    r = _brain("focus", "record", f"@{src}", "--at", AT, BRAIN_FAULT="write@*/index.json:killed")
    assert r.returncode == faults.KILLED_EXIT, r.stdout + r.stderr
    assert "BRAIN_FAULT write:killed" in r.stderr
    assert len(_lines()) == 1 and not (_ledger() / "index.json").exists()
    r = _brain("focus", "record", "--json", "--at", "2026-11-30T12:05:00.000Z", stdin=json.dumps(OUTCOME))
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["status"] == "duplicate"
    assert len(_lines()) == 1
    index = json.loads((_ledger() / "index.json").read_text(encoding="utf-8"))
    assert index["ids"] == {OUTCOME["event_id"]: "2026-11"}


def test_a_line_left_without_its_newline_is_closed_and_skipped():
    _ledger().mkdir(parents=True)
    (_ledger() / "2026-11.jsonl").write_bytes(b'{"v":1,"event_id":"half","recor')
    focus.record(OUTCOME, at=AT)
    raw = (_ledger() / "2026-11.jsonl").read_bytes()
    assert raw.startswith(b'{"v":1,"event_id":"half","recor\n{"v":1,') and raw.endswith(b"}\n")
    assert [x["event_id"] for x in _lines()] == [OUTCOME["event_id"]]
    assert focus.record({**OUTCOME, "event_id": "half"}, at=AT)["status"] == focus.RECORDED   # never written whole


def test_a_newer_lines_event_id_counts_as_recorded():
    _ledger().mkdir(parents=True)
    (_ledger() / "2026-11.jsonl").write_text(
        json.dumps({"v": 2, "event_id": OUTCOME["event_id"], "when": "later"}) + "\n", encoding="utf-8")
    assert focus.record(OUTCOME, at=AT)["status"] == focus.DUPLICATE


@pytest.mark.parametrize("payload, why", [
    ([1, 2], "an outcome is a JSON object, got list"),
    ({"task_id": "t"}, "the outcome has no event_id"),
    ({"event_id": ""}, "focus.event_id: shorter than 1"),
    ({"event_id": "a b"}, "focus.event_id: its value (3 character(s)) does not match"),
    ({"event_id": 7}, "focus.event_id: expected string, got int"),
    ({"event_id": "e", "v": 2}, "focus: v2 is written by brain >"),
    ({"event_id": "e", "task_id": 3}, "focus.task_id: expected string, got int"),
    ({"event_id": "e", "minutes": -1}, "focus.minutes: below 0"),
    ({"event_id": "e", "minutes": "25"}, "focus.minutes: expected number, got str"),
    ({"event_id": "e", "started_at": "2026-11-30"}, "focus.started_at: '2026-11-30' is not a date-time"),
    ({"event_id": "e", "outcome": ""}, "focus.outcome: shorter than 1"),
])
def test_an_invalid_outcome_is_refused_and_nothing_written(payload, why):
    with pytest.raises(focus.FocusError, match=why.replace("(", r"\(").replace(")", r"\)")):
        focus.record(payload, at=AT)
    assert not _ledger().exists() or focus.months(_ledger()) == []


def test_a_lock_not_had_records_nothing(monkeypatch):
    from contextlib import contextmanager

    @contextmanager
    def busy(d, timeout=None):
        yield False
    monkeypatch.setattr(focus.timing, "locked", busy)
    with pytest.raises(focus.FocusError, match="not had: nothing recorded, try again"):
        focus.record(OUTCOME, at=AT)
    assert focus.months(_ledger()) == []


def test_the_cli_reads_stdin_or_a_file(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(OUTCOME)))
    assert cli.main(["focus", "record", "--at", AT]) == 0
    assert capsys.readouterr().out.startswith(f"recorded {OUTCOME['event_id']} in ")
    src = tmp_path / "o.json"
    src.write_text(json.dumps(OUTCOME), encoding="utf-8-sig")      # a BOM, as a Windows editor writes it
    assert cli.main(["focus", "record", f"@{src}", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"v": 1, "event_id": OUTCOME["event_id"], "status": "duplicate",
                                                   "file": str(_ledger() / "2026-11.jsonl")}
    assert cli.main(["focus", "record", "@" + str(tmp_path / "none.json")]) == 1
    assert "none.json" in capsys.readouterr().err
    monkeypatch.setattr(sys, "stdin", io.StringIO("not json"))
    assert cli.main(["focus", "record"]) == 1
    assert "the outcome is not JSON" in capsys.readouterr().err
    monkeypatch.setattr(sys, "stdin", io.StringIO('﻿{"event_id": "e", "minutes": NaN}'))
    assert cli.main(["focus", "record"]) == 1
    assert "NaN is not a JSON number" in capsys.readouterr().err
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({**OUTCOME, "event_id": "evt-full"})))

    def full(*a, **k):
        raise OSError(28, "No space left on device", "2026-11.jsonl")
    append = focus._append
    monkeypatch.setattr(focus, "_append", full)
    assert cli.main(["focus", "record"]) == 1
    assert "No space left on device" in capsys.readouterr().err
    monkeypatch.setattr(focus, "_append", append)
    assert cli.main(["focus", "record", "outcome.json"]) == 1
    assert "give - (stdin) or @FILE" in capsys.readouterr().err
    assert cli.main(["focus"]) == 2
    assert len(_lines()) == 1


@pytest.mark.parametrize("name", ["older.jsonl", "newer.jsonl"])
def test_the_fixtures_follow_the_schema_strict(name):
    for raw in (FIXTURES / name).read_text(encoding="utf-8").splitlines():
        assert schema.validate("focus", json.loads(raw), schema.STRICT) == ([], [])
    assert schema.known_v("focus") == focus.V == 1
