"""The loops as data (brain.loops, wi-brain-loops-view): the rules brain check enforces, the macro loops past two
periods, the generated view and the command."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from brain import alerts, cli, loops, mergedriver, projects

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)

GOOD = """\
v: 1
loops:
  - id: weekly-digest
    what: the week's digest
    scale: macro
    period: 1w
    owner: the alerts pass
    budget: {usd: 0.5}
    stop: one digest per week
    may: propose
    last_run: 2026-12-07
    runs_in: a scheduled command
  - id: night-queue
    what: the night's queue of reviews
    scale: meso
    trigger: a PR opened
    owner: the coordinator
    budget: {tokens: 200000, per_trial: {tokens: 50000}}
    stop: the queue is empty
    may: gesture
    gesture: merge-go
    decided_by: adr-2026-01-01-standing-merges
"""


def _loop(**kw) -> dict:
    base = {"id": "l", "what": "w", "scale": "meso", "trigger": "t", "owner": "o", "budget": {"usd": 1},
            "stop": "s", "may": "propose"}
    base.update(kw)
    return {k: v for k, v in base.items() if v is not None}


def _doc(*rows) -> dict:
    return {"v": 1, "loops": list(rows)}


# --- the rules ---

def test_a_well_formed_file_has_no_error_and_reads_a_yaml_date(tmp_path):
    (tmp_path / "loops.yaml").write_text(GOOD, encoding="utf-8")
    rep = loops.read(tmp_path)
    assert rep.present and rep.errors == [] and rep.warnings == []
    assert [lp["id"] for lp in rep.loops] == ["weekly-digest", "night-queue"]


@pytest.mark.parametrize("change, said", [
    ({"stop": None}, "no stop condition"),
    ({"stop": "  "}, "no stop condition"),
    ({"budget": None}, "no budget"),
    ({"budget": {}}, "no budget"),
    ({"budget": {"per_trial": {"usd": 1}}}, "no budget"),
    ({"trigger": None}, "neither a trigger nor a period"),
    ({"may": "gesture"}, "may: gesture without gesture"),
    ({"may": "gesture", "gesture": "merge-go"}, "may: gesture without decided_by"),
])
def test_brain_check_refuses_a_loop_without_stop_budget_start_or_decided_gesture(change, said):
    rep = loops.judge(_doc(_loop(**change)))
    assert any(said in e for e in rep.errors), rep.errors


def test_a_schema_error_a_duplicate_id_and_a_non_mapping_are_errors():
    rep = loops.judge(_doc(_loop(scale="hourly"), _loop(period="weekly"), _loop()))
    text = "\n".join(rep.errors)
    assert "'hourly' not in" in text and "does not match" in text and "loop l: its id is used twice" in text
    assert loops.judge([1, 2]).errors == ["loops.yaml: expected a mapping with v and loops, got list"]


def test_an_unknown_key_is_kept_in_read_mode_and_refused_in_strict_mode():
    doc = _doc(_loop(colour="blue"))
    read = loops.judge(doc, strict=False)
    assert read.errors == [] and "unknown field 'colour'" in read.warnings[0] and read.loops[0]["colour"] == "blue"
    assert any("unknown field 'colour'" in e for e in loops.judge(doc, strict=True).errors)


def test_a_newer_file_is_left_unread_with_a_warning():
    rep = loops.judge({"v": 2, "loops": [{"anything": True}]})
    assert rep.errors == [] and rep.loops == [] and "v2 is written by brain >" in rep.warnings[0]


def test_unreadable_yaml_is_an_error_not_a_crash(tmp_path):
    (tmp_path / "loops.yaml").write_text("v: 1\nloops: [\n", encoding="utf-8")
    rep = loops.read(tmp_path)
    assert rep.present and rep.errors[0].startswith("loops.yaml: unreadable YAML:")


def test_no_file_no_report(tmp_path):
    assert loops.read(tmp_path) == loops.Report() and loops.check_lines(tmp_path) == ([], 0)


# --- the macro loops past two periods ---

def test_a_macro_loop_alerts_once_it_missed_two_periods():
    rows = [_loop(id="due", scale="macro", period="1w", last_run="2026-11-28"),        # 14.5 days: 2 periods
            _loop(id="fine", scale="macro", period="1w", last_run="2026-11-30"),       # 12.5 days: 1
            _loop(id="hourly", scale="macro", period="1h", last_run="2026-12-12T09:30:00Z"),   # 2.5 h: 2
            _loop(id="meso", scale="meso", period="1d", last_run="2026-01-01"),        # not macro
            _loop(id="never", scale="macro", period="1w"),                             # no last run: not watched
            _loop(id="nope", scale="macro", period="1w", last_run="yesterday")]        # unreadable: not watched
    late = loops.missed(rows, NOW)
    assert [(r["key"], r["periods"]) for r in late] == [("loop:due", 2), ("loop:hourly", 2)]
    assert "macro loop due missed 2 periods of 1w (last run 2026-11-28)" in late[0]["message"]


def test_a_time_without_offset_is_utc_and_a_date_object_reads():
    assert loops.last_run("2026-12-12T10:00") == datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)
    assert loops.last_run(datetime(2026, 12, 1).date()) == datetime(2026, 12, 1, tzinfo=timezone.utc)
    assert loops.period_seconds("15m") == 900 and loops.period_seconds("0d") is None


def test_brain_alerts_raise_the_missed_macro_loop(tmp_path, monkeypatch):
    root = tmp_path / "demo"
    root.mkdir()
    reg = tmp_path / "projects.yaml"
    reg.write_text(f"demo:\n  root: {root.as_posix()}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    p = projects.load()["demo"]
    (root / "loops.yaml").write_text(GOOD.replace("last_run: 2026-12-07", "last_run: 2026-11-20"), encoding="utf-8")
    found = [a for a in alerts.of_project(p, sched={}, now=NOW) if a.source == "loop"]
    assert [(a.key, a.level) for a in found] == [("loop:weekly-digest", "warn")]
    (root / "loops.yaml").write_text(GOOD, encoding="utf-8")
    assert not [a for a in alerts.of_project(p, sched={}, now=NOW) if a.source == "loop"]


# --- the view ---

def test_the_view_is_generated_escaped_and_stable(tmp_path):
    (tmp_path / "loops.yaml").write_text(GOOD.replace("the week's digest", "\"a | b\\nc\"") + """\
  - id: rag-bench
    what: tune the retriever
    scale: micro
    trigger: a bench run
    owner: the bench
    budget: {usd: 3}
    stop: no gain in 5 trials
    may: propose
    metric: {name: recall@5, direction: max}
    evaluator: {what: the frozen bench, sha: abc1234}
    surface: [retriever.yaml]
    keep: better recall, ties discarded
    pattern: evaluator-optimizer
    trial_log: bench/trials.jsonl
""", encoding="utf-8")
    text = loops.view(tmp_path, "lab")
    assert mergedriver.GENERATED.search("".join(text.splitlines(True)[:mergedriver.HEAD_LINES]))
    assert "a \\| b c" in text and "## Micro (1)" in text and "## Meso (1)" in text and "## Macro (1)" in text
    assert "gesture merge-go (adr-2026-01-01-standing-merges)" in text
    assert "200000 tokens, per trial 50000 tokens" in text
    assert "| `rag-bench` | recall@5 (max) | the frozen bench @ abc1234 | retriever.yaml |" in text
    assert text.index("## Micro") < text.index("## Meso") < text.index("## Macro")
    assert loops.view_stale(tmp_path, "lab")   # missing
    assert loops.write_view(tmp_path, "lab") and not loops.write_view(tmp_path, "lab")
    assert not loops.view_stale(tmp_path, "lab") and (tmp_path / loops.VIEW).read_text(encoding="utf-8") == text
    assert loops.view(tmp_path, "lab") == text   # no age in it: the same text tomorrow


def test_no_file_no_stale_view(tmp_path):
    assert not loops.view_stale(tmp_path)


# --- the command and brain check ---

def test_brain_loops_lists_checks_writes_and_prints_json(tmp_path, capsys):
    (tmp_path / "loops.yaml").write_text(GOOD, encoding="utf-8")
    assert cli.main(["--root", str(tmp_path), "loops"]) == 0
    out = capsys.readouterr().out
    # The table's rows only: a run past 2026-12-21 also prints the missed-loop warning, which names weekly-digest first.
    rows = [line.split()[1] for line in out.splitlines() if line.startswith(("micro ", "meso ", "macro "))]
    assert rows.index("night-queue") < rows.index("weekly-digest")   # meso before macro
    assert cli.main(["--root", str(tmp_path), "loops", "--check"]) == 0
    assert "2 loop(s), 0 error(s)" in capsys.readouterr().out
    assert cli.main(["--root", str(tmp_path), "loops", "--write"]) == 0
    assert (tmp_path / loops.VIEW).is_file() and "written" in capsys.readouterr().out
    assert cli.main(["--root", str(tmp_path), "loops", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["present"] and [lp["id"] for lp in data["loops"]] == ["weekly-digest", "night-queue"]
    assert data["loops"][0]["last_run"] == "2026-12-07" and data["errors"] == []


def test_brain_loops_check_fails_on_a_loop_without_a_stop(tmp_path, capsys):
    (tmp_path / "loops.yaml").write_text(GOOD.replace("    stop: one digest per week\n", ""), encoding="utf-8")
    assert cli.main(["--root", str(tmp_path), "loops", "--check"]) == 1
    assert "error: loops.yaml: loop weekly-digest: no stop condition" in capsys.readouterr().out
    assert cli.main(["--root", str(tmp_path), "loops", "--json"]) == 1


def test_brain_loops_without_a_file_says_so(tmp_path, capsys):
    assert cli.main(["--root", str(tmp_path), "loops"]) == 0
    assert "no loops.yaml" in capsys.readouterr().out


def test_brain_check_refuses_a_loop_without_a_budget_and_names_the_stale_view(store, capsys):
    root = store.parent.parent
    (root / "docs").mkdir()
    (root / "docs" / "x.md").write_text("# X\n", encoding="utf-8")
    (root / "notes" / "decisions.md").write_text("# Decisions\n\n## 2026-10-30 — X\n", encoding="utf-8")
    assert cli.main(["--root", str(root), "check"]) == 0, capsys.readouterr()
    capsys.readouterr()
    (root / "loops.yaml").write_text(GOOD.replace("    budget: {usd: 0.5}\n", ""), encoding="utf-8")
    assert cli.main(["--root", str(root), "check"]) == 1
    out = capsys.readouterr().out
    assert "error: loops.yaml: loop weekly-digest: no budget" in out and loops.VIEW in out
    (root / "loops.yaml").write_text(GOOD, encoding="utf-8")
    loops.write_view(root, "root")
    capsys.readouterr()
    assert cli.main(["--root", str(root), "check"]) == 0, capsys.readouterr()


def test_the_loops_never_age_into_the_view_but_the_alert_follows_the_clock(tmp_path):
    (tmp_path / "loops.yaml").write_text(GOOD, encoding="utf-8")
    rep = loops.read(tmp_path)
    assert loops.missed(rep.loops, NOW) == []
    assert [r["subject"] for r in loops.missed(rep.loops, NOW + timedelta(days=9))] == ["weekly-digest"]


# --- the format's fixtures (tests/fixtures/formats/loops) ---

FIXTURES = Path(__file__).parent / "fixtures" / "formats" / "loops" / "v1"


def test_the_older_fixture_reads_clean_and_renders(tmp_path):
    (tmp_path / "loops.yaml").write_bytes((FIXTURES / "older.yaml").read_bytes())
    rep = loops.read(tmp_path, strict=True)
    assert rep.errors == [] and rep.warnings == [] and len(rep.loops) == 3
    text = loops.view(tmp_path)
    assert "## Stage (1)" in text and "## Measured loops (1)" in text


def test_the_newer_fixture_keeps_its_key_in_read_mode_and_is_refused_in_strict_mode(tmp_path):
    (tmp_path / "loops.yaml").write_bytes((FIXTURES / "newer.yaml").read_bytes())
    read = loops.read(tmp_path, strict=False)
    assert read.errors == [] and read.loops[0]["run_ledger"] == "ledger/loops.jsonl"
    assert "unknown field 'run_ledger'" in read.warnings[0]
    assert any("unknown field 'run_ledger'" in e for e in loops.read(tmp_path, strict=True).errors)


# --- review round 1 ---

def test_an_impossible_yaml_date_is_an_error_not_a_crash(tmp_path):
    (tmp_path / "loops.yaml").write_text(GOOD.replace("last_run: 2026-12-07", "last_run: 2026-02-30"),
                                         encoding="utf-8")
    rep = loops.read(tmp_path)
    assert rep.present and rep.errors[0].startswith("loops.yaml: unreadable YAML:")
    assert cli.main(["--root", str(tmp_path), "loops", "--check"]) == 1


def test_an_id_with_a_newline_keeps_its_table_row_whole(tmp_path):
    (tmp_path / "loops.yaml").write_text(GOOD.replace("id: weekly-digest", 'id: "weekly\\n"'), encoding="utf-8")
    row = next(line for line in loops.view(tmp_path).splitlines() if line.startswith("| `weekly"))
    assert row.startswith("| `weekly` | the week's digest |")


def test_json_takes_a_date_key_and_refuses_write(tmp_path, capsys):
    (tmp_path / "loops.yaml").write_text(GOOD.replace("    runs_in: a scheduled command\n",
                                                      "    runs_in: a scheduled command\n    2026-01-01: x\n"),
                                         encoding="utf-8")
    cli.main(["--root", str(tmp_path), "loops", "--json"])
    assert json.loads(capsys.readouterr().out)["loops"][0]["2026-01-01"] == "x"
    assert cli.main(["--root", str(tmp_path), "loops", "--json", "--write"]) == 2


def test_a_newer_file_keeps_its_view_untouched_by_sync_and_check(tmp_path):
    (tmp_path / "loops.yaml").write_text(GOOD.replace("v: 1", "v: 2"), encoding="utf-8")
    (tmp_path / "notes").mkdir()
    (tmp_path / loops.VIEW).write_text("a newer brain's view\n", encoding="utf-8")
    assert loops.sync_lines(tmp_path, "lab") == [] and not loops.view_stale(tmp_path, "lab")
    assert (tmp_path / loops.VIEW).read_text(encoding="utf-8") == "a newer brain's view\n"


def test_a_top_level_error_reads_plainly_and_fractional_seconds_pass():
    assert loops.judge({"loops": []}).errors == ["loops.yaml: missing 'v'"]
    assert loops.judge(_doc(_loop(last_run="2026-11-01T10:00:00.5Z"))).errors == []


# --- review-pr round 1 ---

def test_brain_loops_write_leaves_a_newer_files_view_alone(tmp_path, capsys):
    (tmp_path / "loops.yaml").write_text(GOOD.replace("v: 1", "v: 2"), encoding="utf-8")
    (tmp_path / "notes").mkdir()
    (tmp_path / loops.VIEW).write_text("a newer brain's view\n", encoding="utf-8")
    assert cli.main(["--root", str(tmp_path), "loops", "--write"]) == 1
    assert "written by a newer brain" in capsys.readouterr().out
    assert (tmp_path / loops.VIEW).read_text(encoding="utf-8") == "a newer brain's view\n"


@pytest.mark.parametrize("text", ["2026-02-30", "2026-13-01", "2026-11-01T25:00", "2026-11-01T10:00+2400"])
def test_a_last_run_in_the_schemas_form_but_no_real_time_is_an_error(text):
    errors = loops.judge(_doc(_loop(scale="macro", period="1w", last_run=text))).errors
    assert errors == [f"loops.yaml: loop l: last_run '{text}' is not a real day or time"]


@pytest.mark.parametrize("text, when", [
    ("2026-11-01", datetime(2026, 11, 1, tzinfo=timezone.utc)),
    ("2026-11-01 10:00", datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc)),
    ("2026-11-01T10:00:00Z", datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc)),
    ("2026-11-01T11:00+0100", datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc)),
    ("2026-11-01T11:00:00+01:00", datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc)),
    ("2026-11-01T10:00:00.5Z", datetime(2026, 11, 1, 10, 0, 0, 500000, tzinfo=timezone.utc)),
    ("2026-11-01T10:00:00.1234567-00:00", datetime(2026, 11, 1, 10, 0, 0, 123456, tzinfo=timezone.utc)),
])
def test_every_form_the_schema_accepts_parses_alike_on_every_python(text, when):
    assert loops.last_run(text) == when   # parsed by the engine, not by the running Python's fromisoformat
    assert loops.judge(_doc(_loop(last_run=text))).errors == []
