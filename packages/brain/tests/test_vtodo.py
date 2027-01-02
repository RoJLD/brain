"""The owner's tasks as an iCalendar file (wi-brain-tasks-interop's export), brain agenda --ics: docs/formats.md's VTODO
mapping, RFC 5545's rules on dates, folding and escaping, and what never leaves the brain. Fictitious names only."""

import itertools
import json
import os
import shutil
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from brain import agenda, agendatab, cli, faults, projects, schema, tasks, vtodo

STAMP = datetime(2026, 12, 9, 8, 30, tzinfo=timezone.utc)
KEPT = "left out, their class keeps them in the brain (brain scopes, brain classes)"
SCHEMA = ("node_types: [WorkItem, Milestone]\nedge_types: [depends_on, part_of]\n"
          "statuses: [todo, doing, blocked, done, dropped, deferred, pending, reached]\n")


def _todo(status="todo", type_="WorkItem", **props):
    """The content lines of one task, those every task has left out."""
    lines = vtodo.component({"id": "wi-x", "type": type_, "status": status, "title": "X", "props": props}, STAMP)
    assert lines[:4] == ["BEGIN:VTODO", "UID:wi-x", "DTSTAMP:20261209T083000Z", "SUMMARY:X"]
    assert lines[-1] == "END:VTODO"
    return lines[4:-1]


def _parse(text):
    """The file as an application reads it: unfolded, {uid: {name: value}} (a property's parameters in its name)."""
    assert text.endswith("\r\n") and "\n" not in text.replace("\r\n", "")
    out, cur = {}, None
    for line in text.replace("\r\n ", "").split("\r\n"):
        name, _, value = line.partition(":")
        if line == "BEGIN:VTODO":
            cur = {}
        elif line == "END:VTODO":
            out[cur["UID"]] = cur
            cur = None
        elif cur is not None:
            assert name not in cur, line   # no property twice in a component
            cur[name] = value
    return out


# --- the mapping ------------------------------------------------------------------------------------------------------

def test_the_mapping_is_docs_formats_mds():
    assert _todo(due="2027-01-15", due_source="owner", scheduled="2026-12-10", area="admin", context="@home, @phone",
                 waiting_for="the photo booth; its prints", priority="P1") == [
        "STATUS:IN-PROCESS", "DUE;VALUE=DATE:20270115", "X-BRAIN-SCHEDULED;VALUE=DATE:20261210", "PRIORITY:3",
        "CATEGORIES:admin,@home,@phone", "X-BRAIN-WAITING-FOR:the photo booth\\; its prints"]
    assert _todo(due=date(2027, 1, 15), start=date(2026, 12, 1)) == [   # the days YAML read as dates
        "STATUS:NEEDS-ACTION", "DTSTART;VALUE=DATE:20261201", "DUE;VALUE=DATE:20270115"]


@pytest.mark.parametrize("status, props, want", [
    ("todo", {}, ["STATUS:NEEDS-ACTION"]), ("doing", {}, ["STATUS:IN-PROCESS"]),
    ("blocked", {}, ["STATUS:NEEDS-ACTION"]), ("pending", {}, ["STATUS:NEEDS-ACTION"]),
    ("done", {"done": "2026-12-05 sent"}, ["STATUS:COMPLETED", "COMPLETED:20261205T120000Z"]),
    ("done", {}, ["STATUS:COMPLETED"]), ("reached", {"reached": "2026-12-05"},
                                         ["STATUS:COMPLETED", "COMPLETED:20261205T120000Z"]),
    ("dropped", {"dropped": "2026-12-05 no"}, ["STATUS:CANCELLED"]),
    ("done", {"waiting_for": "Bob"}, ["STATUS:COMPLETED", "X-BRAIN-WAITING-FOR:Bob"])])
def test_a_status_has_its_word(status, props, want):
    assert _todo(status, **props) == want


def test_every_priority_has_its_number_and_another_word_none():
    got = [_todo(priority=p)[1:] for p in ("P0", "P1", "P2", "P3", "urgent")]
    assert got == [["PRIORITY:1"], ["PRIORITY:3"], ["PRIORITY:5"], ["PRIORITY:7"], []]


# --- dates: DTSTART and DUE -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("props, want", [
    ({"due": "2027-01-15T09:00+01:00"}, ["DUE:20270115T080000Z"]),
    ({"due": datetime(2027, 1, 15, 9, tzinfo=timezone.utc)}, ["DUE:20270115T090000Z"]),
    ({"start": "2027-01-10T09:00Z"}, ["DTSTART:20270110T090000Z"]),
    # one type for both, the start kept whole beside
    ({"start": "2027-01-10", "due": "2027-01-15T09:00Z"},
     ["DTSTART:20270110T000000Z", "DUE:20270115T090000Z", "X-BRAIN-START;VALUE=DATE:20270110"]),
    ({"start": "2027-01-10T09:00Z", "due": "2027-01-15"},
     ["DTSTART;VALUE=DATE:20270110", "DUE;VALUE=DATE:20270115", "X-BRAIN-START:20270110T090000Z"]),
    # DUE is later than DTSTART, never equal
    ({"start": "2027-01-15", "due": "2027-01-15"},
     ["DUE;VALUE=DATE:20270115", "X-BRAIN-START;VALUE=DATE:20270115"]),
    ({"start": "2027-01-20", "due": "2027-01-15"},
     ["DUE;VALUE=DATE:20270115", "X-BRAIN-START;VALUE=DATE:20270120"]),
    # the start's own day, not UTC's; a day's midnight in the due's zone
    ({"start": "2027-01-10T00:00+01:00", "due": "2027-01-15"},
     ["DTSTART;VALUE=DATE:20270110", "DUE;VALUE=DATE:20270115", "X-BRAIN-START:20270109T230000Z"]),
    ({"start": "2027-01-10T20:00-05:00", "due": "2027-01-11"},
     ["DTSTART;VALUE=DATE:20270110", "DUE;VALUE=DATE:20270111", "X-BRAIN-START:20270111T010000Z"]),
    ({"start": "2027-01-10", "due": "2027-01-11T09:00-05:00"},
     ["DTSTART:20270110T050000Z", "DUE:20270111T140000Z", "X-BRAIN-START;VALUE=DATE:20270110"]),
    ({"start": "0001-01-01", "due": "0001-01-02T09:00+10:00"},   # a midnight UTC has not
     ["DUE:00010101T230000Z", "X-BRAIN-START;VALUE=DATE:00010101"]),
    # outside the grammar: not written
    ({"due": "soon", "scheduled": "2027-01-10T09:00Z", "start": "2027-02-30"}, []),
    ({"due": "9999-12-31T23:59-10:00"}, ["DUE;VALUE=DATE:99991231"])])
def test_the_dates_follow_rfc_5545(props, want):
    assert _todo(**props)[1:] == want


@pytest.mark.parametrize("props, want", [
    ({"every": "weekly:sun", "scheduled": "2026-12-06"},
     ["DTSTART;VALUE=DATE:20261206", "RRULE:FREQ=WEEKLY;BYDAY=SU", "X-BRAIN-SCHEDULED;VALUE=DATE:20261206"]),
    ({"every": "weekly:mon", "due": "2026-12-07"},   # the Monday before
     ["DTSTART;VALUE=DATE:20261130", "DUE;VALUE=DATE:20261207", "RRULE:FREQ=WEEKLY;BYDAY=MO"]),
    ({"every": "every 3 days", "due": "2026-12-07T08:00Z"},
     ["DTSTART:20261204T080000Z", "DUE:20261207T080000Z", "RRULE:FREQ=DAILY;INTERVAL=3"]),
    ({"every": "every 2 weeks", "due": "2026-12-07", "start": "2026-12-05"},
     ["DTSTART;VALUE=DATE:20261205", "DUE;VALUE=DATE:20261207", "RRULE:FREQ=WEEKLY;INTERVAL=2"]),
    ({"every": "weekly:mon", "due": "2026-12-07", "start": "2026-12-05"},   # a start out of step
     ["DTSTART;VALUE=DATE:20261130", "DUE;VALUE=DATE:20261207", "RRULE:FREQ=WEEKLY;BYDAY=MO",
      "X-BRAIN-START;VALUE=DATE:20261205"]),
    ({"every": "monthly:1", "scheduled": "2027-01-01"},
     ["DTSTART;VALUE=DATE:20270101", "RRULE:FREQ=MONTHLY;BYMONTHDAY=1", "X-BRAIN-SCHEDULED;VALUE=DATE:20270101"]),
    # no right repeat for an application: the occurrence alone
    ({"every": "monthly:1", "due": "2027-01-01"}, ["DUE;VALUE=DATE:20270101"]),
    ({"every": "monthly:1", "due": "2027-01-01", "start": "2026-12-28"},
     ["DTSTART;VALUE=DATE:20261228", "DUE;VALUE=DATE:20270101"]),
    ({"every": "yearly", "due": "2027-01-01"}, ["DUE;VALUE=DATE:20270101"]),
    ({"every": "weekly:mon,thu", "due": "2026-12-07"}, ["DUE;VALUE=DATE:20261207"]),
    ({"every": "monthly:31", "scheduled": "2027-01-31"}, ["X-BRAIN-SCHEDULED;VALUE=DATE:20270131"]),
    ({"every": "monthly", "start": "2027-01-29"}, ["DTSTART;VALUE=DATE:20270129"]),
    ({"every": "monthly", "start": "2027-01-28"}, ["DTSTART;VALUE=DATE:20270128", "RRULE:FREQ=MONTHLY"]),
    ({"every": "yearly", "start": "2028-02-29"}, ["DTSTART;VALUE=DATE:20280229"]),
    ({"every": "yearly", "start": "2027-01-31"}, ["DTSTART;VALUE=DATE:20270131", "RRULE:FREQ=YEARLY"]),
    ({"every": "weekly:mon", "start": "2026-12-08"}, ["DTSTART;VALUE=DATE:20261208"]),
    ({"every": "weekly:mon", "due": "2026-12-08"}, ["DUE;VALUE=DATE:20261208"]),   # a due out of step with its rule
    ({"every": "weekly:mon", "due": "2026-12-07T00:30+01:00"}, ["DUE:20261206T233000Z"]),   # a Sunday in UTC
    ({"every": "weekly:mon", "due": "2027-11-30T00:30+01:00"}, ["DUE:20271129T233000Z"]),   # a Monday in UTC only
    ({"every": "monthly", "start": "2027-03-01T00:30+01:00"}, ["DTSTART:20270228T233000Z"]),   # the 28th in UTC
    ({"every": "monthly", "start": "2027-03-01T09:30+01:00"}, ["DTSTART:20270301T083000Z", "RRULE:FREQ=MONTHLY"]),
    # the brain moves the first of due, scheduled and start: the rule repeats from that one
    ({"every": "weekly:mon", "start": "2026-12-07", "due": "2026-12-09"},
     ["DTSTART;VALUE=DATE:20261207", "DUE;VALUE=DATE:20261209"]),
    ({"every": "monthly:1", "start": "2027-01-01", "scheduled": "2027-01-05"},
     ["DTSTART;VALUE=DATE:20270101", "X-BRAIN-SCHEDULED;VALUE=DATE:20270105"]),
    ({"every": "yearly", "start": "2028-02-10", "scheduled": "2028-03-15"},
     ["DTSTART;VALUE=DATE:20280315", "RRULE:FREQ=YEARLY", "X-BRAIN-SCHEDULED;VALUE=DATE:20280315",
      "X-BRAIN-START;VALUE=DATE:20280210"]),
    ({"every": "every 3 days", "scheduled": "2026-12-08", "due": "2026-12-10"},
     ["DTSTART;VALUE=DATE:20261207", "DUE;VALUE=DATE:20261210", "RRULE:FREQ=DAILY;INTERVAL=3",
      "X-BRAIN-SCHEDULED;VALUE=DATE:20261208"]),
    ({"every": "daily", "scheduled": "2026-12-06", "area": "Not An Id"},   # the brain writes no next one either
     ["X-BRAIN-SCHEDULED;VALUE=DATE:20261206", "CATEGORIES:Not An Id"]),
    ({"every": "daily"}, []), ({"every": "hourly", "scheduled": "2026-12-06"},
                               ["X-BRAIN-SCHEDULED;VALUE=DATE:20261206"]),
    ({"every": "daily", "due": "0001-01-01"}, ["DUE;VALUE=DATE:00010101"])])
def test_a_recurrence_is_written_when_an_application_repeats_it_rightly(props, want):
    got = _todo(**props)[1:]
    every = f"X-BRAIN-EVERY:{props['every'].replace(',', chr(92) + ',')}"
    assert every in got and [x for x in got if x != every] == want


def _utc(value):
    """A field of the store, or a date property of the file, as a moment (a day: its midnight)."""
    if tasks.DAY.match(value):
        return datetime.fromisoformat(value + "T00:00+00:00")
    form = "%Y%m%dT%H%M%SZ" if value.endswith("Z") and "-" not in value else "%Y%m%d"
    if value.isdigit() or form.endswith("Z"):
        return datetime.strptime(value, form).replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def test_each_repeat_an_application_makes_is_the_brains_next_occurrence():
    """For every RRULE written, over many rules and dates: an application repeats DTSTART on the rule's days and keeps
    the length to DUE (RFC 5545, 3.8.5.3), the brain writes brain.tasks ``occurrence``."""
    days = ["2027-01-28", "2027-01-31", "2027-02-01", "2028-02-29", "2027-03-01"]
    dues = ["", "2027-02-01", "2027-02-28", "2027-02-03T00:30+01:00", "2027-02-01T20:00-05:00", "2027-02-01T09:00Z"]
    starts = ["", "2027-01-25", "2027-01-31T23:30-05:00", "2027-01-18T08:00Z"]
    written = 0
    for every in ("daily", "every 3 days", "weekly", "weekly:mon", "weekly:mon,thu", "monthly", "monthly:1",
                  "monthly:31", "every 2 months", "yearly"):
        for due, planned, start in itertools.product(dues, ["", *days], starts):
            props = {k: v for k, v in (("every", every), ("due", due), ("scheduled", planned), ("start", start)) if v}
            got = {n.split(";")[0]: v for n, _, v in (x.partition(":") for x in vtodo._dates(props, True))}
            if "RRULE" not in got:
                continue
            written += 1
            rule, first = tasks.parse_every(every), _utc(got["DTSTART"])
            anchor = next(k for k in tasks.DATES if k in props)
            length = _utc(got["DUE"]) - first if due else timedelta(0)
            repeat = first + (tasks.next_day(rule, first.date(), first.day) - first.date()) + length
            nxt = tasks.occurrence({"id": "wi-x", "props": props}, {}, tasks.day_of(props[anchor]))
            assert repeat == _utc(nxt.props[anchor]), (props, got)
    assert written > 100


def test_a_closed_task_no_longer_recurs():
    assert _todo("done", every="weekly:sun", scheduled="2026-12-06", done="2026-12-06") == [
        "STATUS:COMPLETED", "COMPLETED:20261206T120000Z", "X-BRAIN-SCHEDULED;VALUE=DATE:20261206",
        "X-BRAIN-EVERY:weekly:sun"]


# --- content lines ----------------------------------------------------------------------------------------------------

def test_a_text_is_escaped_and_holds_no_line_of_its_own():
    assert vtodo.text("a\\b;c,d:e") == "a\\\\b\\;c\\,d:e"
    assert vtodo.text("one\r\ntwo\nthree\x07") == "one\\ntwo\\nthree"
    node = {"id": "wi-x", "status": "todo", "title": "X\r\nEND:VTODO", "props": {"waiting_for": "Bob\nUID:other"}}
    lines = vtodo.component(node, STAMP)
    assert lines.count("END:VTODO") == 1 and not any("\n" in x or "\r" in x for x in lines)


def test_a_long_line_is_folded_at_75_octets_inside_no_character():
    line = "SUMMARY:" + "é" * 100 + "🌱" * 20
    parts = vtodo.fold(line).split("\r\n")
    assert all(len(p.encode("utf-8")) <= 75 for p in parts) and all(p[0] == " " for p in parts[1:])
    assert vtodo.fold(line).replace("\r\n ", "") == line
    assert vtodo.fold("x" * 75) == "x" * 75 and vtodo.fold("x" * 76) == "x" * 75 + "\r\n x"
    assert [len(p) for p in vtodo.fold("x" * 300).split("\r\n")] == [75, 75, 75, 75, 4]   # the space counts


def test_the_file_is_one_calendar():
    nodes = [{"id": i, "status": "todo", "title": "T" * 90, "props": {}} for i in ("wi-a", "wi-b")]
    text = vtodo.render(nodes, STAMP)
    assert text.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//") and text.endswith("END:VCALENDAR\r\n")
    assert set(_parse(text)) == {"wi-a", "wi-b"}


# --- the command ------------------------------------------------------------------------------------------------------

def _store(root, *nodes):
    s = root / "notes" / "graph"
    (s / "nodes").mkdir(parents=True)
    (s / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (s / "edges.yaml").write_text("[]\n", encoding="utf-8")
    (s / "nodes" / "work.yaml").write_text("".join(f"- {{{x}}}\n" for x in nodes), encoding="utf-8")


def _task(nid, title, props="", status="todo"):
    return f"id: {nid}, type: WorkItem, status: {status}, title: {title}, props: {{{props}}}"


@pytest.fixture
def brain(tmp_path, monkeypatch):
    """lab (the working folder, sphere pro), garden (personal) and purse (personal, under a confidential folder)."""
    _store(tmp_path / "lab", _task("wi-lab", "Order the glassware", "typology: life, due: 2026-12-09"),
           _task("wi-code", "Fix the parser", "due: 2026-12-09"))
    _store(tmp_path / "garden", _task("wi-prune", "Prune the roses", "due: 2026-12-01"),
           _task("wi-seeds", "Buy seeds", "done: 2026-12-02", "done"), _task("wi-pond", "Dig a pond", "", "deferred"),
           _task("wi-odd", "Odd", "due: soon"))
    _store(tmp_path / "purse", _task("wi-bill", "Pay the invented bill"))
    lab = tmp_path / "lab"
    (lab / "config.json").write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"}}), encoding="utf-8")
    (lab / "projects.yaml").write_text(
        "lab: {root: ., parent: pro, lifecycle: {typologies: [software]}}\n"
        "garden: {root: ../garden, parent: personal, lifecycle: {typologies: [life]}}\n"
        "purse: {root: ../purse, parent: drawer, lifecycle: {typologies: [life]}}\n", encoding="utf-8")
    (lab / "scopes.yaml").write_text(
        "v: 1\nscopes:\n  pro: {type: sphere, title: Work}\n  personal: {type: sphere, title: Personal}\n"
        "  drawer: {parent: personal, classes: {floor: confidential}, title: The bottom drawer, type: folder}\n",
        encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(lab / "config.json"))
    monkeypatch.setenv("BRAIN_PROJECTS", str(lab / "projects.yaml"))
    monkeypatch.setattr(agenda, "today", lambda: date(2026, 12, 9))
    monkeypatch.setattr(faults, "now", lambda: STAMP)
    monkeypatch.chdir(lab)
    return tmp_path


def _run(capsys, *argv):
    capsys.readouterr()
    code = cli.main(["agenda", *argv])
    out, err = capsys.readouterr()
    return code, out, err


def _read(path):
    return _parse(path.read_bytes().decode("utf-8"))


def test_the_export_holds_the_tasks_of_the_scope_and_says_what_it_leaves_out(brain, capsys):
    out_file = brain / "tasks.ics"
    code, out, err = _run(capsys, "--ics", str(out_file), "--all")
    assert code == 0 and out.startswith(f"4 task(s) written to {out_file}")
    found = _read(out_file)
    assert set(found) == {"wi-lab", "wi-prune", "wi-seeds", "wi-odd"}   # no code item, nothing put aside
    assert found["wi-seeds"]["STATUS"] == "COMPLETED" and "DUE" not in found["wi-odd"]
    assert f"{KEPT}: purse\n" in err and "bill" not in out + err
    assert "with a field outside its grammar (docs/formats.md, « Task fields »): wi-odd" in err


def test_the_stores_are_only_read_and_an_export_replaces_the_last(brain, capsys):
    def stores():
        return {f: f.read_bytes() for p in ("lab", "garden", "purse") for f in (brain / p).rglob("*") if f.is_file()}
    before, out_file = stores(), brain / "tasks.ics"
    assert _run(capsys, "--ics", str(out_file), "--project", "garden")[0] == 0
    assert _run(capsys, "--ics", str(out_file))[0] == 0
    assert set(_read(out_file)) == {"wi-lab"} and stores() == before


def test_a_file_that_is_no_calendar_is_never_replaced(brain, capsys):
    note = brain / "note.md"
    note.write_text("mine", encoding="utf-8")
    for target in (note, brain / "garden"):
        code, out, err = _run(capsys, "--ics", str(target))
        assert code == 2 and out == "" and "not replaced" in err
    assert note.read_text(encoding="utf-8") == "mine"


def test_it_prints_the_calendar_on_a_dash(brain, capsys):
    code, out, err = _run(capsys, "--ics", "-")
    assert code == 0 and err == "" and out.startswith("BEGIN:VCALENDAR\n") and "UID:wi-lab\n" in out


def test_with_no_task_nothing_is_written(brain, capsys):
    out_file = brain / "tasks.ics"
    code, out, err = _run(capsys, "--ics", str(out_file), "--project", "purse")
    assert code == 1 and "no task to export, nothing written" in err and not out_file.exists()


def test_a_folder_that_does_not_take_the_file_and_json_are_refused(brain, capsys, monkeypatch):
    assert _run(capsys, "--ics", str(brain / "x.ics"), "--json")[0] == 2

    def full(path, text, mode=None):
        raise OSError("no room left")
    monkeypatch.setattr("brain.stateio.write_atomic", full)
    code, _, err = _run(capsys, "--ics", str(brain / "x.ics"))
    assert code == 1 and "not written: no room left" in err


def test_an_id_two_projects_share_is_written_once_and_said(brain, capsys):
    (brain / "garden" / "notes" / "graph" / "nodes" / "work.yaml").write_text(
        f"- {{{_task('wi-lab', 'Another')}}}\n", encoding="utf-8")
    code, _, err = _run(capsys, "--ics", str(brain / "tasks.ics"), "--all")
    assert code == 0 and "their id is already another task's: garden/wi-lab" in err
    assert _read(brain / "tasks.ics")["wi-lab"]["SUMMARY"] == "Order the glassware"


def test_a_store_not_read_or_missing_is_said(brain, capsys):
    (brain / "garden" / "notes" / "graph" / "nodes" / "work.yaml").write_text("- {id: [\n", encoding="utf-8")
    code, _, err = _run(capsys, "--ics", str(brain / "tasks.ics"), "--all")
    assert code == 1 and not (brain / "tasks.ics").exists()
    assert [x for x in err.splitlines() if "not read, " in x and x.endswith(": garden")]
    _swap(brain / "lab" / "projects.yaml", "lab: {root: .,", "lab: {root: ., stores: [notes/graph, more/graph],")
    code, _, err = _run(capsys, "--ics", str(brain / "tasks.ics"))
    assert code == 0 and "not read, no graph to read at more/graph, its tasks are unknown: lab\n" in err


def test_an_agents_session_exports_no_personal_task_but_its_own_projects(brain, capsys, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    out_file = brain / "tasks.ics"
    code, out, err = _run(capsys, "--ics", str(out_file), "--all")
    assert code == 0 and set(_read(out_file)) == {"wi-lab"} and "2 project(s) of the personal sphere left out" in err
    assert not any(word in out + err for word in ("garden", "purse", "drawer"))
    assert _run(capsys, "--ics", str(out_file), "--project", "garden")[0] == 2
    monkeypatch.chdir(brain / "purse")   # its own, and still confidential
    code, _, err = _run(capsys, "--ics", str(brain / "own.ics"), "--project", "purse")
    assert code == 1 and f"{KEPT}: purse\n" in err and not (brain / "own.ics").exists()


# --- what is confidential stays in the brain ----------------------------------------------------------------------------

LIFE_BILL = f"- {{{_task('wi-bill', 'Pay the invented bill', 'typology: life')}}}\n"


def _purse(brain):
    (brain / "purse" / "notes" / "graph" / "nodes" / "work.yaml").write_text(LIFE_BILL, encoding="utf-8")


def _swap(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_a_confidential_store_another_project_lists_is_left_out_and_said(brain, capsys, monkeypatch):
    _purse(brain)
    _swap(brain / "lab" / "projects.yaml", "lab: {root: .,", "lab: {root: ., stores: [notes/graph, "
          "../purse/notes/graph],")
    for scope in (["--all"], ["--project", "lab"]):
        code, out, err = _run(capsys, "--ics", "-", *scope)
        assert code == 0 and "UID:wi-lab" in out and "bill" not in out + err
        assert f"{KEPT}: 1 store(s) of lab" in err
    monkeypatch.setenv("CLAUDECODE", "1")
    code, out, err = _run(capsys, "--ics", "-", "--project", "lab")
    assert code == 0 and "bill" not in out + err and "purse" not in out + err


def test_a_personal_store_another_project_lists_is_counted_for_a_session(brain, capsys, monkeypatch):
    _swap(brain / "lab" / "projects.yaml", "lab: {root: .,", "lab: {root: ., stores: [notes/graph, "
          "../garden/notes/graph],")
    monkeypatch.setenv("CLAUDECODE", "1")
    code, out, err = _run(capsys, "--ics", "-", "--project", "lab")
    assert code == 0 and "1 store(s) of the personal sphere left out" in err and "garden" not in out + err


@pytest.mark.parametrize("name, old, new", [
    ("projects.yaml", "parent: drawer", "parent: drawr"),   # a place nothing declares
    ("projects.yaml", "parent: drawer", "parent: [drawer]"), ("projects.yaml", "parent: drawer", "parent: purse"),
    ("projects.yaml", "parent: drawer", "parent: pro, classes: confidential"),
    ("scopes.yaml", "floor: confidential", "floor: confidental"),   # a class that is none
    ("scopes.yaml", "{floor: confidential}", "confidential"), ("scopes.yaml", "{floor: confidential}", "{flor: secret}"),
    ("scopes.yaml", "{floor: confidential}", "{floor: }"), ("scopes.yaml", "  drawer:", "  purse:"),
    ("scopes.yaml", "v: 1", "v: ["), ("scopes.yaml", None, None),   # not readable, missing
    ("config.json", '"v": 1', '"v": 1,,'),
    ("config.json", '"v": 1', '"v": 1, "classes": {"stores": {"g": {"class": "Confidential", "paths": ["x"]}}}'),
    ("config.json", '"v": 1', '"v": 1, "classes": {"stores": {"g": {"class": "confidential", "paths": "x"}}}')])
def test_nothing_is_exported_while_what_is_confidential_cannot_be_told(brain, capsys, monkeypatch, name, old, new):
    _purse(brain)
    if old is None:
        (brain / "lab" / name).unlink()
    else:
        _swap(brain / "lab" / name, old, new)
    code, out, err = _run(capsys, "--ics", str(brain / "t.ics"), "--all")
    assert code == 1 and out == "" and "what is confidential cannot be told" in err and "nothing written" in err
    assert not (brain / "t.ics").exists()
    monkeypatch.setenv("CLAUDECODE", "1")   # the error's words may name a project of the personal sphere
    code, out, err = _run(capsys, "--ics", "-", "--project", "lab")
    assert code == 1 and out == "" and not any(w in err for w in ("purse", "drawer", "drawr", "garden"))


@pytest.mark.parametrize("old, new", [("floor: confidential", "floor: secret"),
                                      ("parent: personal, classes", "parent: pro, classes")])
def test_a_floor_is_read_along_the_whole_chain(brain, capsys, old, new):
    _purse(brain)
    _swap(brain / "lab" / "scopes.yaml", old, new)
    _swap(brain / "lab" / "scopes.yaml", "  drawer:", "  box: {parent: drawer, type: folder, title: A box}\n  drawer:")
    _swap(brain / "lab" / "projects.yaml", "parent: drawer", "parent: box")
    code, out, err = _run(capsys, "--ics", "-", "--all")
    assert code == 0 and "UID:wi-prune" in out and "bill" not in out + err and f"{KEPT}: purse\n" in err


@pytest.mark.parametrize("name, old, new", [
    ("projects.yaml", "parent: drawer", "parent: pro, clases: {floor: confidential}"),
    ("projects.yaml", "parent: drawer", "parnt: drawer"), ("projects.yaml", "root: ../purse", "root: [../purse]"),
    ("projects.yaml", "purse: {root: ../purse, parent: drawer, lifecycle: {typologies: [life]}}", "purse: ../purse"),
    ("projects.yaml", None, "[]\n"), ("projects.yaml", None, ""), ("projects.yaml", None, None),
    ("scopes.yaml", "classes: {floor", "clases: {floor"), ("scopes.yaml", "classes: {floor: confidential}",
                                                         "class: confidential")])
@pytest.mark.parametrize("strict", [None, "0", "1"])
def test_any_doubt_on_the_registry_or_the_scopes_refuses_in_every_mode(brain, capsys, monkeypatch, name, old, new,
                                                                       strict):
    """The owner's machine reads in read mode, where an unknown key is a note: an export is refused all the same."""
    _purse(brain)
    for var in ("CI", "BRAIN_STRICT"):
        monkeypatch.delenv(var, raising=False)
    if strict:
        monkeypatch.setenv("BRAIN_STRICT", strict)
    if name == "projects.yaml":   # lab lists purse's store too: nothing but the refusal keeps it
        _swap(brain / "lab" / name, "lab: {root: .,", "lab: {root: ., stores: [notes/graph, ../purse/notes/graph],")
    if old:
        _swap(brain / "lab" / name, old, new)
    elif new is None:
        (brain / "lab" / name).unlink()
    else:
        (brain / "lab" / name).write_text(new, encoding="utf-8")
    monkeypatch.chdir(brain / "purse")
    for root in ("lab", "purse"):
        capsys.readouterr()
        code = cli.main(["--root", str(brain / root), "agenda", "--ics", "-"])
        out, err = capsys.readouterr()
        assert code == 1 and out == "" and "what is confidential cannot be told" in err, (root, err)


def test_a_brain_with_no_registry_nor_scope_tree_exports_its_tasks(brain, capsys, monkeypatch):
    lab = brain / "lab"
    monkeypatch.delenv("BRAIN_PROJECTS")
    (lab / "projects.yaml").unlink()   # and none named by the environment: the scope tree says one is missing
    code, out, err = _run(capsys, "--ics", "-")
    assert code == 1 and out == "" and "projects.yaml is missing beside scopes.yaml" in err
    (lab / "scopes.yaml").unlink()
    code, out, err = _run(capsys, "--ics", "-")
    assert code == 0 and "UID:wi-lab" in out and err == ""
    _swap(lab / "config.json", '"v": 1', '"v": 1, "registry": "mine.yaml"')
    code, out, err = _run(capsys, "--ics", "-")
    assert code == 1 and out == "" and "config.json, which names mine.yaml" in err
    monkeypatch.delenv("BRAIN_CONFIG")   # and with no config.json either: the defaults declare nothing
    (lab / "config.json").unlink()
    code, out, err = _run(capsys, "--ics", "-")
    assert code == 0 and "UID:wi-lab" in out and err == ""


@pytest.mark.parametrize("strict", [None, "0", "1"])
def test_a_key_config_json_does_not_know_refuses_in_every_mode(brain, capsys, monkeypatch, strict):
    for var in ("CI", "BRAIN_STRICT"):
        monkeypatch.delenv(var, raising=False)
    if strict:
        monkeypatch.setenv("BRAIN_STRICT", strict)
    stores = '{"stores": {"graph": {"class": "confidential", "paths": ["notes/graph/**"], "to": ["devices"]}}}'
    _swap(brain / "lab" / "config.json", '"v": 1', f'"v": 1, "clases": {stores}')
    out_file = brain / "tasks.ics"
    old = vtodo.render([{"id": "wi-old", "status": "todo", "title": "Old"}], STAMP)
    out_file.write_bytes(old.encode())   # its own line ends: write_text would double their \r on Windows
    code, out, err = _run(capsys, "--ics", str(out_file), "--project", "lab")
    assert code == 1 and out == "" and "what is confidential cannot be told" in err
    assert f"{out_file} still holds the export before" in err


@pytest.mark.parametrize("extra", ["stage: mvp", "shape: round", "profile: odd"])
@pytest.mark.parametrize("strict", ["0", "1"])
def test_a_sessions_export_repeats_no_note_on_a_personal_project(brain, capsys, monkeypatch, extra, strict):
    monkeypatch.setenv("BRAIN_STRICT", strict)
    _swap(brain / "lab" / "projects.yaml", "parent: personal, lifecycle: {typologies: [life]}",
          f"parent: personal, lifecycle: {{typologies: [life], {extra}}}")
    monkeypatch.setenv("CLAUDECODE", "1")
    code, out, err = _run(capsys, "--ics", "-", "--project", "lab")
    assert not any(word in out + err for word in ("garden", "purse")) and (code == 1 or "UID:wi-lab" in out)


@pytest.mark.parametrize("entry", ["access: read", "status: archived"])
def test_an_entry_with_no_root_holds_no_place(brain, capsys, monkeypatch, entry):
    """A valid read-only or ended entry names no root: the registry's folder, the brain's own, is not its place."""
    _swap(brain / "lab" / "projects.yaml", "purse: {root: ../purse, parent: drawer, lifecycle: {typologies: [life]}}",
          f"zoo: {{{entry}, parent: drawer}}")
    for scope in (["--project", "lab"], ["--all"]):
        code, out, err = _run(capsys, "--ics", "-", *scope)
        assert code == 0 and "UID:wi-lab" in out and "lab" not in err
    _store(brain / "lab" / "side", _task("wi-side", "Sweep", "every: daily"))
    monkeypatch.setenv("CLAUDECODE", "1")
    assert cli.main(["--root", str(brain / "lab" / "side"), "agenda", "--week"]) == 0


def test_a_withheld_projects_items_in_another_store_are_left_out(brain, capsys, monkeypatch):
    (brain / "lab" / "notes" / "graph" / "nodes" / "work.yaml").write_text("".join(f"- {{{x}}}\n" for x in (
        _task("wi-lab", "Order the glassware", "typology: life"),
        _task("wi-bill", "Pay the invented bill", "typology: life, repo: purse"),
        _task("wi-rose", "Prune the hosted roses", "typology: life, repo: garden"))), encoding="utf-8")
    registry = brain / "lab" / "projects.yaml"
    for name in ("purse", "garden"):
        _swap(registry, f"{name}: {{root: ../{name},",
              f"{name}: {{root: ../{name}, backlog: {{in: lab, where: {{repo: {name}}}}},")
    for scope in (["--project", "lab"], ["--all"]):
        code, out, err = _run(capsys, "--ics", "-", *scope)
        assert code == 0 and "UID:wi-lab" in out and "UID:wi-rose" in out and "bill" not in out + err
        assert "1 task(s) left out: they are a project's that stays in the brain" in err
    monkeypatch.setenv("CLAUDECODE", "1")   # a session is not shown the personal ones either
    code, out, err = _run(capsys, "--ics", "-", "--project", "lab")
    assert code == 0 and "UID:wi-lab" in out and "2 task(s) left out" in err
    assert not any(word in out + err for word in ("roses", "bill", "purse", "garden"))


HOST = ("purse: {root: ../purse,", "purse: {root: ../purse, backlog: {in: %s, where: {repo: purse}},")


@pytest.mark.parametrize("strict", ["0", "1"])
@pytest.mark.parametrize("session", [False, True])
def test_a_host_that_is_not_on_this_machine_puts_nothing_in_doubt(brain, capsys, monkeypatch, strict, session):
    registry = brain / "lab" / "projects.yaml"
    _swap(registry, HOST[0], HOST[1] % "acme")
    with registry.open("a", encoding="utf-8") as fh:
        fh.write("acme: {root: ../acme, parent: pro}\n")
    monkeypatch.setenv("BRAIN_STRICT", strict)
    if session:
        monkeypatch.setenv("CLAUDECODE", "1")
    for scope in (["--project", "lab"], ["--all"]):
        code, out, err = _run(capsys, "--ics", "-", *scope)
        assert code == 0 and "UID:wi-lab" in out and "backlog" not in err
    _store(brain / "acme", BILL)
    (brain / "acme" / "notes" / "graph" / "schema.yaml").unlink()   # a graph with no schema: read all the same
    code, out, err = _run(capsys, "--ics", "-", "--all")
    assert code == 0 and "UID:wi-lab" in out and "invented bill" not in out and "1 task(s) left out" in err


BILL = _task("wi-bill", "Pay the invented bill", "typology: life, repo: purse, due: 2026-12-01")


def _no_bill(capsys, monkeypatch, *scope):
    """Neither the file nor a session's agenda shows the item of purse that lab's store holds: both count it."""
    monkeypatch.delenv("CLAUDECODE", raising=False)
    code, out, err = _run(capsys, "--ics", "-", *scope)
    assert "bill" not in out + err and "1 task(s) left out" in err, (code, err)
    monkeypatch.setenv("CLAUDECODE", "1")
    for view in ("--week", "--review"):
        code, out, err = _run(capsys, view, *scope)
        assert code == 0 and "bill" not in out + err and "1 task(s) of the personal sphere left out" in out
    monkeypatch.delenv("CLAUDECODE")


def _repo(folder, *steps):
    who = ["-c", "user.name=Ada", "-c", "user.email=ada@example.invalid", "-c", "commit.gpgsign=false"]
    for args in steps:
        subprocess.run(["git", "-C", str(folder), *who, *args], check=True, capture_output=True, timeout=60)


@pytest.mark.parametrize("strict", ["0", "1"])
def test_a_host_whose_main_checkout_has_no_graph_keeps_its_slice_in_a_worktree(brain, capsys, monkeypatch, strict):
    """The graph is on a branch a linked worktree holds; the main checkout, where the registry looks, is on another."""
    lab, tree = brain / "lab", brain / "trees" / "one"
    (lab / "notes" / "graph" / "nodes" / "work.yaml").write_text(f"- {{{BILL}}}\n", encoding="utf-8")
    _swap(lab / "projects.yaml", HOST[0], HOST[1] % "lab")
    _repo(lab, ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"], ["worktree", "add", "-q", str(tree), "-b",
                                                                             "one"],
          ["rm", "-r", "-q", "notes"], ["commit", "-q", "-m", "no graph here"])
    assert not (lab / "notes" / "graph").exists() and (tree / "notes" / "graph").is_dir()
    monkeypatch.setenv("BRAIN_STRICT", strict)
    monkeypatch.chdir(tree)
    _no_bill(capsys, monkeypatch)


def test_a_named_store_that_is_absent_from_the_main_checkout_keeps_its_slice(brain, capsys, monkeypatch):
    """``in: <host>:<store>``, the store on a branch only a linked worktree holds."""
    lab, tree = brain / "lab", brain / "trees" / "one"
    (lab / "notes" / "graph" / "nodes" / "work.yaml").write_text(f"- {{{BILL}}}\n", encoding="utf-8")
    _swap(lab / "projects.yaml", HOST[0], HOST[1] % '"lab:notes/graph"')
    _repo(lab, ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"],
          ["worktree", "add", "-q", str(tree), "-b", "one"], ["rm", "-r", "-q", "notes"],
          ["commit", "-q", "-m", "no graph here"])
    monkeypatch.chdir(tree)
    _no_bill(capsys, monkeypatch)


def test_a_store_a_branch_moved_keeps_its_slice(brain, capsys, monkeypatch):
    """The registry already names the new place, which only the worktree's branch has."""
    lab, tree = brain / "lab", brain / "trees" / "one"
    (lab / "notes" / "graph" / "nodes" / "work.yaml").write_text(f"- {{{BILL}}}\n", encoding="utf-8")
    _repo(lab, ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"], ["worktree", "add", "-q", str(tree), "-b",
                                                                             "one"])
    _repo(tree, ["mv", "notes", "records"], ["commit", "-q", "-m", "moved"])
    _swap(lab / "projects.yaml", HOST[0], HOST[1] % "lab")
    _swap(lab / "projects.yaml", "lab: {root: .,", "lab: {root: ., stores: [records/graph],")
    monkeypatch.chdir(tree)
    monkeypatch.setenv("BRAIN_ROOT", str(tree))   # a root is found by its notes/graph, which moved
    code, out, err = _run(capsys, "--week")
    assert code == 0 and "wi-bill" in out, err   # the worktree's graph is the one read
    _no_bill(capsys, monkeypatch)


def test_a_host_whose_first_store_is_absent_keeps_its_slice_in_the_second(brain, capsys, monkeypatch):
    lab = brain / "lab"
    (lab / "more").mkdir()
    (lab / "notes" / "graph").rename(lab / "more" / "graph")
    (lab / "more" / "graph" / "nodes" / "work.yaml").write_text(f"- {{{BILL}}}\n", encoding="utf-8")
    _swap(lab / "projects.yaml", HOST[0], HOST[1] % "lab")
    _swap(lab / "projects.yaml", "lab: {root: .,", "lab: {root: ., stores: [notes/graph, more/graph],")
    _no_bill(capsys, monkeypatch, "--project", "lab")


@pytest.mark.parametrize("listed", ["../lab/notes/graph", "../lab/more/graph", "../trees/one/notes/graph",
                                    "../trees/one/more/graph"])
@pytest.mark.parametrize("backlog_in", ["lab", "lab:more/graph"])
def test_a_third_project_that_lists_a_hosts_store_shows_no_hosted_item(brain, capsys, monkeypatch, listed, backlog_in):
    """bench, visible and no host, lists one of lab's stores: the first, the second, or either in a linked worktree of
    lab. purse's item is left out of bench's part by the place it is read from, never by the host's name."""
    lab = brain / "lab"
    shutil.copytree(lab / "notes" / "graph", lab / "more" / "graph")
    for place in ("notes", "more"):
        (lab / place / "graph" / "nodes" / "work.yaml").write_text(
            f"- {{{BILL}}}\n- {{{_task('wi-bench', 'Oil the vice', 'typology: life, due: 2026-12-01')}}}\n",
            encoding="utf-8")
    _repo(lab, ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"],
          ["worktree", "add", "-q", str(brain / "trees" / "one"), "-b", "one"])
    _swap(lab / "projects.yaml", HOST[0], HOST[1] % f'"{backlog_in}"')
    _swap(lab / "projects.yaml", "lab: {root: .,", "lab: {root: ., stores: [notes/graph, more/graph],")
    with (lab / "projects.yaml").open("a", encoding="utf-8") as fh:
        fh.write(f"bench: {{root: ../bench, stores: [{listed}], parent: pro}}\n")
    (brain / "bench").mkdir()
    monkeypatch.setattr(vtodo, "_doubts", lambda cfg, root: [])   # what a shared store breaks elsewhere is not the point
    code, out, err = _run(capsys, "--ics", "-", "--project", "bench")
    assert code == 0 and "UID:wi-bench" in out and "bill" not in out + err and "1 task(s) left out" in err
    monkeypatch.setenv("CLAUDECODE", "1")
    for view in ("--week", "--review"):
        code, out, err = _run(capsys, view, "--project", "bench")
        assert code == 0 and "wi-bench" in out and "bill" not in out + err
        assert "1 task(s) of the personal sphere left out" in out


def test_an_ended_project_whose_backlog_cannot_be_resolved_refuses(brain, capsys, monkeypatch):
    """The registry's check passes over an ended entry's backlog: the export does not."""
    _swap(brain / "lab" / "projects.yaml", HOST[0], HOST[1] % "nowhere" + " status: archived,")
    monkeypatch.setattr(vtodo, "_doubts", lambda cfg, root: [])
    code, out, err = _run(capsys, "--ics", "-", "--project", "lab")
    assert code == 1 and out == "" and "a hosted project's backlog cannot be resolved (project purse: " in err
    monkeypatch.setenv("CLAUDECODE", "1")
    code, out, err = _run(capsys, "--ics", "-", "--project", "lab")
    assert code == 1 and out == "" and "backlog cannot be resolved: " in err and "purse" not in err


def test_the_agenda_tab_counts_the_hosted_items_a_session_is_not_shown(brain, monkeypatch):
    lab = brain / "lab"
    (lab / "notes" / "graph" / "nodes" / "work.yaml").write_text(f"- {{{BILL}}}\n", encoding="utf-8")
    _swap(lab / "projects.yaml", HOST[0], HOST[1] % "lab")
    monkeypatch.setenv("CLAUDECODE", "1")
    doc = agenda.collect([projects.load(lab)["lab"]], lab)
    assert agendatab.rows(doc) == [] and doc["projects"][0]["tasks_left_out"] == 1
    assert "1 task(s) of the personal sphere left out" in agendatab.heading(agendatab.panel(doc), "Agenda")


@pytest.mark.parametrize("host", ["nowhere", "lab:other/graph", "purse"])
def test_a_backlog_that_cannot_be_resolved_refuses_and_names_its_project_to_the_owner(brain, capsys, monkeypatch, host):
    _swap(brain / "lab" / "projects.yaml", HOST[0], HOST[1] % host)
    code, out, err = _run(capsys, "--ics", "-", "--project", "lab")
    assert code == 1 and out == "" and "(project purse: " in err and "what is confidential cannot be told" in err
    monkeypatch.setenv("CLAUDECODE", "1")
    code, out, err = _run(capsys, "--ics", "-", "--project", "lab")
    assert code == 1 and out == "" and "what is confidential cannot be told" in err and "purse" not in err
    for view in ("--week", "--review"):   # the agenda reads nothing it cannot tell apart
        code, out, err = _run(capsys, view, "--project", "lab")
        assert code == 0 and agenda.UNRESOLVED in out and "wi-lab" not in out and "purse" not in out + err


def test_hosted_items_stay_out_of_a_session_and_of_the_file_in_a_worktree_too(brain, capsys, monkeypatch):
    lab = brain / "lab"
    (lab / "notes" / "graph" / "nodes" / "work.yaml").write_text("".join(f"- {{{x}}}\n" for x in (
        _task("wi-lab", "Order the glassware", "typology: life"),
        _task("wi-bill", "Pay the invented bill", "typology: life, repo: purse, due: 2026-12-01"))), encoding="utf-8")
    _swap(lab / "projects.yaml", HOST[0], HOST[1] % "lab")
    ada = ["-c", "user.name=Ada", "-c", "user.email=ada@example.invalid", "-c", "commit.gpgsign=false"]
    for args in (["init", "-q"], ["add", "-A"], [*ada, "commit", "-q", "-m", "one"],
                 ["worktree", "add", "-q", str(brain / "trees" / "one"), "-b", "one"]):
        subprocess.run(["git", "-C", str(lab), *args], check=True, capture_output=True, timeout=60)
    for folder in (lab, brain / "trees" / "one"):
        monkeypatch.delenv("CLAUDECODE", raising=False)
        monkeypatch.chdir(folder)
        code, out, err = _run(capsys, "--ics", "-")
        assert code == 0 and "UID:wi-lab" in out and "bill" not in out + err and "1 task(s) left out" in err
        assert "wi-bill" in _run(capsys, "--week")[1]   # the owner's own terminal shows it
        monkeypatch.setenv("CLAUDECODE", "1")
        for view in ("--week", "--review"):
            code, out, err = _run(capsys, view)
            assert code == 0 and "bill" not in out + err and "1 task(s) of the personal sphere left out" in out


def test_a_notes_home_keeps_its_floor_at_the_registrys_folder(brain):
    """``kind: knowledge`` takes the registry's folder as its root when it names none (brain.projects.knowledge)."""
    with (brain / "lab" / "projects.yaml").open("a", encoding="utf-8") as fh:
        fh.write("jotter: {kind: knowledge, parent: drawer}\nold: {status: archived}\nshelf: {access: read}\n")
    found = projects.declared(brain / "lab")
    assert found["jotter"].root.resolve() == (brain / "lab").resolve() and not {"old", "shelf"} & set(found)


def test_a_project_that_is_not_here_stops_no_export(brain, capsys):
    with (brain / "lab" / "projects.yaml").open("a", encoding="utf-8") as fh:
        fh.write("away: {root: ../away, parent: pro}\n")
    code, out, err = _run(capsys, "--ics", "-", "--all")
    assert code == 0 and "UID:wi-lab" in out and f"not read, {agenda.NOT_HERE}: away" in err


def test_an_export_that_writes_nothing_says_what_the_file_before_still_holds(brain, capsys):
    out_file = brain / "tasks.ics"
    assert _run(capsys, "--ics", str(out_file), "--project", "garden")[0] == 0
    before = out_file.read_bytes()
    garden = brain / "garden" / "notes" / "graph" / "nodes" / "work.yaml"
    whole = garden.read_text(encoding="utf-8")
    garden.write_text("- {id: [\n", encoding="utf-8")
    code, _, err = _run(capsys, "--ics", str(out_file), "--all")   # never a partial file over a whole one
    assert code == 1 and "a store does not parse, the file would be partial, nothing written" in err
    assert out_file.read_bytes() == before
    garden.write_text(whole, encoding="utf-8")
    _swap(brain / "lab" / "projects.yaml", "parent: personal", "parent: drawer")   # confidential since
    code, _, err = _run(capsys, "--ics", str(out_file), "--project", "garden")
    assert code == 1 and f"{out_file} still holds the export before, its titles in clear: delete it" in err


def test_every_store_a_confidential_project_lists_is_kept(brain, capsys, monkeypatch):
    _store(brain / "shared", _task("wi-shared", "The invented secret", "typology: life"))
    _swap(brain / "lab" / "projects.yaml", "purse: {root: ../purse,",
          "purse: {root: ../purse, stores: [notes/graph, ../shared/notes/graph],")
    _swap(brain / "lab" / "projects.yaml", "garden: {root: ../garden,",
          "garden: {root: ../garden, stores: [../shared/notes/graph, notes/graph],")
    code, out, err = _run(capsys, "--ics", "-", "--all")   # two projects that write one views folder: refused already
    assert code == 1 and out == ""
    monkeypatch.setattr(vtodo, "_doubts", lambda cfg, root: [])
    code, out, err = _run(capsys, "--ics", "-", "--all")
    assert code == 0 and "UID:wi-prune" in out and "secret" not in out and f"{KEPT}: 1 store(s) of garden, purse\n" in err


@pytest.mark.parametrize("entry", ["access: read", "access: wriet", "status: archived", "kind: knowledge"])
def test_a_confidential_project_the_registry_does_not_load_still_keeps_its_stores(brain, capsys, entry):
    _purse(brain)
    projects = brain / "lab" / "projects.yaml"
    _swap(projects, "purse: {root: ../purse,", f"purse: {{root: ../purse, {entry},")
    _swap(projects, "lab: {root: .,", "lab: {root: ., stores: [notes/graph, ../purse/notes/graph],")
    code, out, err = _run(capsys, "--ics", "-", "--project", "lab")
    assert "bill" not in out + err and (code == 1 or f"{KEPT}: 1 store(s) of lab\n" in err)


def test_an_unregistered_folder_goes_by_the_project_that_holds_it(brain, capsys, monkeypatch):
    for held in ("purse", "loose"):
        _store(brain / held / "bank", _task("wi-bank", "Owe nothing", "every: daily"))
    for folder, want in (("purse", 1), ("loose", 0)):
        monkeypatch.chdir(brain / folder / "bank")
        code, out, err = _run(capsys, "--ics", "-")
        assert code == want and ("Owe nothing" in out) == (want == 0)
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.chdir(brain / "lab")
    for view in ("--review", "--week"):
        capsys.readouterr()
        assert cli.main(["--root", str(brain / "purse" / "bank"), "agenda", view]) == 2
        assert "Owe" not in "".join(capsys.readouterr())


def test_a_store_declared_confidential_is_left_out_as_graph_export_refuses_it(brain, capsys):
    stores = {"graph": {"class": "confidential", "paths": ["notes/graph/**"], "to": ["devices"]}}
    (brain / "lab" / "config.json").write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"},
                                                           "classes": {"stores": stores}}), encoding="utf-8")
    code, out, err = _run(capsys, "--ics", "-")
    assert code == 1 and out == "" and f"{KEPT}: lab\n" in err


# --- the file it writes over --------------------------------------------------------------------------------------------

def test_another_applications_calendar_is_never_replaced(brain, capsys):
    other = brain / "real.ics"
    other.write_text("BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//Other//EN\nEND:VCALENDAR\n", encoding="utf-8")
    code, _, err = _run(capsys, "--ics", str(other))
    assert code == 2 and "is no export of this command: not replaced" in err and "Other" in other.read_text()
    printed = brain / "printed.ics"   # an export printed, its line ends a terminal's
    printed.write_text(_run(capsys, "--ics", "-")[1], encoding="utf-8")
    assert _run(capsys, "--ics", str(printed))[0] == 0


@pytest.mark.skipif(sys.platform == "win32", reason="Windows knows no owner's, group's and others' permissions")
def test_an_export_is_the_owners_alone_and_keeps_the_mode_it_was_given(brain, capsys):
    out_file = brain / "tasks.ics"
    for given, want in ((None, 0o600), (0o640, 0o640)):
        if given:
            out_file.chmod(given)
        assert _run(capsys, "--ics", str(out_file))[0] == 0
        assert out_file.stat().st_mode & 0o777 == want


@pytest.mark.skipif(sys.platform == "win32" or not hasattr(os, "geteuid") or os.geteuid() == 0,
                    reason="a file its owner cannot read: neither on Windows nor for root")
def test_a_file_that_cannot_be_read_is_not_replaced(brain, capsys):
    out_file = brain / "tasks.ics"
    out_file.write_text("x", encoding="utf-8")
    out_file.chmod(0)
    code, _, err = _run(capsys, "--ics", str(out_file))
    assert code == 2 and "not replaced" in err


# --- the low findings of the reviews (wi-brain-life-review-follow-ups) ----------------------------------------------------

def _add(brain, *lines):
    with (brain / "lab" / "projects.yaml").open("a", encoding="utf-8") as fh:
        fh.write("".join(f"{x}\n" for x in lines))


def _at(capsys, root, *argv):
    capsys.readouterr()
    code = cli.main(["--root", str(root), "agenda", *argv])
    out, err = capsys.readouterr()
    return code, out, err


def test_a_task_whose_status_a_calendar_has_no_word_for_is_said(brain, capsys):
    with (brain / "garden" / "notes" / "graph" / "nodes" / "work.yaml").open("a", encoding="utf-8") as fh:
        fh.write("- {id: ms-roof, type: Milestone, status: active, title: The roof, props: {due: 2026-12-09}}\n")
    assert "ms-roof" in _run(capsys, "--week", "--project", "garden")[1]   # an open goal, on the agenda
    code, out, err = _run(capsys, "--ics", "-", "--project", "garden")
    assert code == 0 and "UID:wi-prune" in out and "ms-roof" not in out
    assert "left out, a calendar has no word for their status: ms-roof (active)\n" in err   # and not wi-pond, put aside


def test_a_store_inside_a_confidential_projects_root_is_kept(brain, capsys, monkeypatch):
    _store(brain / "purse" / "bank", _task("wi-bank", "Owe nothing", "typology: life"))
    _store(brain / "purse" / "nook", _task("wi-nook", "Sweep the nook", "typology: life"))
    _swap(brain / "lab" / "projects.yaml", "lab: {root: .,", "lab: {root: ., stores: [notes/graph, "
          "../purse/bank/notes/graph],")
    _add(brain, "nook: {root: ../purse/nook, parent: pro}")   # a project of its own there: its place says what it is
    code, out, err = _run(capsys, "--ics", "-", "--project", "lab")
    assert code == 0 and "UID:wi-lab" in out and "Owe" not in out and f"{KEPT}: 1 store(s) of lab\n" in err
    code, out, err = _run(capsys, "--ics", "-", "--project", "nook")
    assert code == 0 and "UID:wi-nook" in out and err == ""
    monkeypatch.setattr(vtodo, "_doubts", lambda cfg, root: [])   # a confidential project at lab's own root, badly said
    _add(brain, "till: {root: ., stores: [till/graph], parent: drawer}")
    code, out, err = _run(capsys, "--ics", "-", "--project", "lab")
    assert code == 0 and "UID:wi-lab" in out and f"{KEPT}: 1 store(s) of lab\n" in err   # the store in purse, still


def test_what_stays_by_its_class_is_no_refusal_of_the_personal_sphere(brain, capsys, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.chdir(brain / "purse")
    code, _, err = _run(capsys, "--ics", "-", "--scope", "personal")   # garden is not shown, purse is and stays
    assert code == 1 and f"{KEPT}: purse\n" in err and "1 project(s) of the personal sphere left out" in err


def test_the_fallbacks_of_the_content_lines():
    node = {"id": "wi-x", "status": "todo", "title": " ", "props": {}}
    assert "SUMMARY:wi-x" in vtodo.component(node, STAMP)
    assert vtodo.text("a\x00b\x08c\x0bd\x1fe\x7ff\tg") == "abcdef\tg"
    assert _todo(every="daily", due="0001-01-02T00:30+01:00")[1:] == [   # the day before it has no UTC
        "DUE:00010101T233000Z", "X-BRAIN-EVERY:daily"]


@pytest.mark.parametrize("name", ["aaa", "zeta"])
def test_a_folder_under_a_root_two_projects_share_is_withheld_whatever_their_names(brain, capsys, monkeypatch, name):
    monkeypatch.setattr(vtodo, "_doubts", lambda cfg, root: [])   # the shared root is an error of its own
    for held in ("purse", "garden"):
        _store(brain / held / "bank", _task("wi-bank", "Owe nothing", "every: daily"))
    _add(brain, f"{name}: {{root: ../purse, parent: pro}}", f"{name}-too: {{root: ../garden, parent: pro}}")
    code, out, err = _at(capsys, brain / "purse" / "bank", "--ics", "-")
    assert code == 1 and out == "" and "their class keeps them" in err
    monkeypatch.setenv("CLAUDECODE", "1")
    for held in ("purse", "garden"):
        for view in ("--week", "--review", "--ics=-"):
            code, out, err = _at(capsys, brain / held / "bank", view)
            assert code == 2 and "Owe" not in out + err, (held, view)


@pytest.mark.parametrize("name", ["aaa", "zeta"])
def test_a_folder_beside_a_confidential_notes_home_is_withheld_whatever_its_name(brain, capsys, name):
    _store(brain / "lab" / "side", _task("wi-side", "Sweep", "every: daily"))
    assert _at(capsys, brain / "lab" / "side", "--ics", "-")[0] == 0
    _add(brain, f"{name}: {{kind: knowledge, parent: drawer}}")   # no root: the registry's folder, lab's
    assert _at(capsys, brain / "lab" / "side", "--ics", "-")[0] == 1


def test_a_folder_goes_by_the_deepest_root_that_holds_it(brain, capsys):
    for folder in (brain / "lab" / "safe" / "one", brain / "purse" / "open" / "one"):
        _store(folder, _task("wi-one", "Sweep", "every: daily"))
    _add(brain, "safe: {root: safe, parent: drawer}", "open: {root: ../purse/open, parent: pro}")
    assert _at(capsys, brain / "lab" / "safe" / "one", "--ics", "-")[0] == 1
    assert _at(capsys, brain / "purse" / "open" / "one", "--ics", "-")[0] == 0


@pytest.mark.parametrize("parent, session", [("drawer", False), ("drawer", True), ("personal", True)])
def test_a_folder_of_a_registered_checkout_goes_by_the_project_that_holds_it(brain, capsys, monkeypatch, parent, session):
    """lab is a git checkout: a folder of it is read under lab's name, wherever it is, and still belongs to safe."""
    lab, tree = brain / "lab", brain / "trees" / "one"
    for folder in ("safe", "open"):
        _store(lab / folder / "bank", _task("wi-bank", "Owe nothing", "every: daily"))
    _add(brain, f"safe: {{root: safe, parent: {parent}}}")
    _repo(lab, ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"], ["worktree", "add", "-q", str(tree), "-b",
                                                                             "one"])
    if session:
        monkeypatch.setenv("CLAUDECODE", "1")
    for root in (lab, tree):
        for view in ("--ics=-", "--week", "--review") if session else ("--ics=-",):
            code, out, err = _at(capsys, root / "safe" / "bank", view)
            assert code == (2 if session else 1) and "Owe" not in out + err, (root, view)
            code, out, _ = _at(capsys, root / "open" / "bank", view)   # lab's: its class is lab's
            assert code == 0 and ("wi-bank" in out or view == "--review")
        assert _at(capsys, root, "--ics", "-")[0] == 0   # the checkout itself, and its worktree


@pytest.mark.parametrize("registry", ["main", "worktree"])
def test_a_project_registered_in_a_worktree_takes_nothing_of_the_main_checkout(brain, capsys, monkeypatch, registry):
    _store(brain / "box" / "open" / "bank", _task("wi-bank", "Owe nothing", "every: daily"))
    _repo(brain / "box", ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"],
          ["worktree", "add", "-q", str(brain / "wt"), "-b", "one"])
    stores = "stores: [../../box/open/bank/notes/graph]"
    _add(brain, "open: {root: ../box/open, parent: drawer}", f"opened: {{root: ../wt/open, {stores}, parent: pro}}")
    if registry == "worktree":   # the registry read is one of lab's worktrees': wt is a worktree of another repository
        _repo(brain / "lab", ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"],
              ["worktree", "add", "-q", str(brain / "lab2"), "-b", "one"])
        monkeypatch.setenv("BRAIN_PROJECTS", str(brain / "lab2" / "projects.yaml"))
        monkeypatch.setenv("BRAIN_CONFIG", str(brain / "lab2" / "config.json"))
    code, out, err = _run(capsys, "--ics", "-", "--project", "opened")
    assert code == 1 and out == "" and f"{KEPT}: opened\n" in err
    if registry == "worktree":
        return
    _swap(brain / "lab" / "projects.yaml", "root: ../box/open, parent: drawer", "root: ../box/open, parent: pro")
    _swap(brain / "lab" / "projects.yaml", f"root: ../wt/open, {stores}, parent: pro", "root: ../wt/open, parent: drawer")
    code, out, err = _at(capsys, brain / "box" / "open" / "bank", "--ics", "-")
    assert code == 0 and "UID:wi-bank" in out and err == ""


@pytest.mark.parametrize("session", [False, True])
def test_a_registered_projects_worktree_is_its_own_wherever_it_is(brain, capsys, monkeypatch, session):
    tree = brain / "purse" / "trees" / "one"   # inside a confidential root
    for name, parent in (("open", "pro"), ("shut", "drawer")):
        _store(brain / "lab" / name, _task(f"wi-{name}", "Sweep", "every: daily"))
        _add(brain, f"{name}: {{root: {name}, parent: {parent}}}")
    _repo(brain / "lab", ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"],
          ["worktree", "add", "-q", str(tree), "-b", "one"])
    if session:
        monkeypatch.setenv("CLAUDECODE", "1")
    assert "UID:wi-lab" in _at(capsys, tree, "--ics", "-")[1] and "wi-lab" in _at(capsys, tree, "--week")[1]
    assert "UID:wi-open" in _at(capsys, tree / "open", "--ics", "-")[1]   # a project of a folder of that checkout
    assert "wi-open" in _at(capsys, tree / "open", "--week")[1]
    code, out, _ = _at(capsys, tree / "shut", "--ics", "-")
    assert code == (2 if session else 1) and out == ""


@pytest.mark.parametrize("other", ["aaa", "zeta"])
def test_a_folder_of_a_checkout_two_projects_share_is_withheld_whatever_their_names(brain, capsys, monkeypatch, other):
    _store(brain / "lab" / "shut", _task("wi-shut", "Owe nothing", "every: daily"))
    _add(brain, "shut: {root: shut, parent: drawer}", f"{other}: {{root: shut, parent: pro}}")
    _repo(brain / "lab", ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"],
          ["worktree", "add", "-q", str(brain / "trees" / "one"), "-b", "one"])
    monkeypatch.setenv("CLAUDECODE", "1")
    code, out, err = _at(capsys, brain / "trees" / "one" / "shut", "--week")
    assert code == 2 and "Owe" not in out + err


@pytest.mark.parametrize("session", [False, True])
def test_a_repository_inside_a_worktree_goes_by_the_worktrees_main_checkout(brain, capsys, monkeypatch, session):
    """A clone or a submodule in a linked worktree of purse: its own .git hides no longer whose worktree it is."""
    tree = brain / "trees" / "one"
    _repo(brain / "purse", ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"],
          ["worktree", "add", "-q", str(tree), "-b", "one"])
    _store(tree / "sub", _task("wi-sub", "Owe nothing", "every: daily"))
    _repo(tree / "sub", ["init", "-q"])
    if session:
        monkeypatch.setenv("CLAUDECODE", "1")
    for view in ("--ics=-", "--week") if session else ("--ics=-",):
        code, out, err = _at(capsys, tree / "sub", view)
        assert code == (2 if session else 1) and "Owe" not in out + err


def test_a_worktree_inside_another_projects_root_goes_by_its_main_checkout_too(brain, capsys, monkeypatch):
    _store(brain / "box" / "safe" / "bank", _task("wi-bank", "Owe nothing", "every: daily"))
    tree = brain / "work" / "area" / "bench" / "trees" / "one"
    _repo(brain / "box", ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"],
          ["worktree", "add", "-q", str(tree), "-b", "one"])
    _add(brain, "safe: {root: ../box/safe, parent: drawer}", "bench: {root: ../work/area/bench, stores: [notes/graph, "
         "trees/one/safe/bank/notes/graph], parent: pro}")
    _store(brain / "work" / "area" / "bench", _task("wi-vice", "Oil the vice", "every: daily"))
    assert _at(capsys, tree / "safe" / "bank", "--ics", "-")[:2] == (1, "")
    code, out, err = _run(capsys, "--ics", "-", "--project", "bench")
    assert code == 0 and "UID:wi-vice" in out and "Owe" not in out and f"{KEPT}: 1 store(s) of bench\n" in err


def test_a_folder_of_a_linked_worktree_goes_by_its_main_checkout(brain, capsys):
    """The registry names a folder of the main checkout, whose top is no project: the worktree is at another place."""
    _store(brain / "box" / "safe" / "bank", _task("wi-bank", "Owe nothing", "every: daily"))
    _add(brain, "safe: {root: ../box/safe, parent: drawer}")
    _repo(brain / "box", ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"],
          ["worktree", "add", "-q", str(brain / "trees" / "one"), "-b", "one"])
    code, out, err = _at(capsys, brain / "trees" / "one" / "safe" / "bank", "--ics", "-")
    assert code == 1 and out == "" and KEPT in err


@pytest.mark.parametrize("name, old, new", [
    ("scopes.yaml", "classes: {floor: confidential}", "classes: {floor: confidential}, classes: {floor: public}"),
    ("scopes.yaml", "classes: {floor: confidential}", "classes: "),
    ("scopes.yaml", "classes: {floor: confidential}", "rules: {floor: confidential}"),
    ("scopes.yaml", "classes: {floor: confidential}", "vault: {recipients: [], classes: {floor: confidential}}"),
    ("projects.yaml", "parent: drawer", "parent: drawer, parent: pro"),
    ("projects.yaml", "parent: drawer", "parent: pro, classes: ")])
@pytest.mark.parametrize("strict", ["0", "1"])
def test_a_floor_written_where_nothing_reads_it_refuses(brain, capsys, monkeypatch, name, old, new, strict):
    _purse(brain)
    monkeypatch.setenv("BRAIN_STRICT", strict)
    _swap(brain / "lab" / name, old, new)
    code, out, err = _run(capsys, "--ics", "-", "--all")
    errors = 2 if new.startswith("rules") else 1   # rules is itself refused on a container: it was never read
    assert code == 1 and out == "" and f"hold {errors} error(s)" in err and "cannot be told" in err


@pytest.mark.parametrize("strict", ["0", "1"])
def test_a_key_config_json_writes_twice_refuses(brain, capsys, monkeypatch, strict):
    monkeypatch.setenv("BRAIN_STRICT", strict)
    stores = '{"stores": {"graph": {"class": "confidential", "paths": ["notes/graph/**"], "to": ["devices"]}}}'
    _swap(brain / "lab" / "config.json", '"v": 1', f'"v": 1, "classes": {stores}, "classes": {{"stores": {{}}}}')
    code, out, err = _run(capsys, "--ics", "-")
    assert code == 1 and out == "" and "config.json: the key 'classes' is written twice" in err


@pytest.mark.parametrize("key, name", [("scopes", "tree.yaml"), ("scopes", "scopes.yaml"), ("registry", "projects.yaml")])
def test_a_file_config_json_names_and_that_is_missing_refuses(brain, capsys, monkeypatch, key, name):
    lab = brain / "lab"
    monkeypatch.delenv("BRAIN_PROJECTS")
    for f in ("projects.yaml", "scopes.yaml"):
        (lab / f).unlink()
    assert _run(capsys, "--ics", "-")[0] == 0   # none of them, and none named: nothing is declared
    _swap(lab / "config.json", '"v": 1', f'"v": 1, "{key}": "{name}"')
    code, out, err = _run(capsys, "--ics", "-")
    assert code == 1 and out == "" and name in err and "cannot be told" in err


def test_a_scope_tree_the_environment_names_and_that_is_missing_refuses(brain, capsys, monkeypatch):
    _swap(brain / "lab" / "projects.yaml", "parent: drawer", "parent: global")
    _swap(brain / "lab" / "projects.yaml", "parent: personal", "parent: global")
    _swap(brain / "lab" / "projects.yaml", "parent: pro", "parent: global")
    monkeypatch.setenv("BRAIN_SCOPES", str(brain / "gone.yaml"))
    code, out, err = _run(capsys, "--ics", "-")
    assert code == 1 and out == "" and "named by BRAIN_SCOPES, is no file here" in err


@pytest.mark.parametrize("strict, want", [("0", "read"), ("1", "strict")])
def test_the_strict_reading_ends_with_the_export(brain, capsys, monkeypatch, strict, want):
    monkeypatch.setenv("BRAIN_STRICT", strict)
    assert _run(capsys, "--ics", "-")[0] == 0 and schema.mode() == want


def test_a_second_copy_of_the_host_shows_no_hosted_item(brain, capsys, monkeypatch):
    """A clone the registry does not name, then the main checkout read with a linked worktree's registry: neither is a
    place the registry gives the host."""
    lab, tree = brain / "lab", brain / "trees" / "one"
    (lab / "notes" / "graph" / "nodes" / "work.yaml").write_text(
        f"- {{{BILL}}}\n- {{{_task('wi-lab', 'Order the glassware', 'every: daily')}}}\n", encoding="utf-8")
    _swap(lab / "projects.yaml", HOST[0], HOST[1] % "lab")
    shutil.copytree(lab, brain / "copy")
    _repo(lab, ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"], ["worktree", "add", "-q", str(tree), "-b",
                                                                             "one"])

    def hidden(root):
        monkeypatch.delenv("CLAUDECODE", raising=False)
        code, out, err = _at(capsys, root, "--ics", "-")
        assert code == 0 and "UID:wi-lab" in out and "bill" not in out + err and "1 task(s) left out" in err
        monkeypatch.setenv("CLAUDECODE", "1")
        for view in ("--week", "--review"):
            code, out, err = _at(capsys, root, view)
            assert code == 0 and "bill" not in out + err and "1 task(s) of the personal sphere left out" in out
    hidden(brain / "copy")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tree / "projects.yaml"))
    monkeypatch.setenv("BRAIN_CONFIG", str(tree / "config.json"))
    hidden(lab)


def test_a_failed_write_and_an_unreadable_registry_say_what_the_file_before_holds(brain, capsys, monkeypatch):
    out_file = brain / "tasks.ics"
    code, _, err = _run(capsys, "--ics", str(out_file), "--project", "purse")
    assert code == 1 and "nothing written\n" in err and "still holds" not in err   # there is none yet
    assert _run(capsys, "--ics", str(out_file))[0] == 0
    before, still = out_file.read_bytes(), f"{out_file} still holds the export before"

    def full(path, text, mode=None):
        raise OSError("no room left")
    with monkeypatch.context() as m:
        m.setattr("brain.stateio.write_atomic", full)
        code, _, err = _run(capsys, "--ics", str(out_file))
    assert code == 1 and "not written: no room left" in err and still in err
    code, _, err = _run(capsys, "--ics", str(out_file), "--scope", "nowhere")
    assert code == 1 and "no node of that id" in err and still in err
    (brain / "lab" / "projects.yaml").write_text("lab: [\n", encoding="utf-8")
    code, _, err = _run(capsys, "--ics", str(out_file))
    assert code == 1 and still in err and out_file.read_bytes() == before


def test_a_kept_task_is_counted_once_however_many_projects_list_its_store(brain, capsys, monkeypatch):
    monkeypatch.setattr(vtodo, "_doubts", lambda cfg, root: [])   # what a shared store breaks elsewhere is not the point
    lab = brain / "lab"
    (lab / "notes" / "graph" / "nodes" / "work.yaml").write_text(f"- {{{BILL}}}\n", encoding="utf-8")
    _swap(lab / "projects.yaml", HOST[0], HOST[1] % "lab")
    _swap(lab / "projects.yaml", "garden: {root: ../garden,",
          "garden: {root: ../garden, stores: [notes/graph, ../lab/notes/graph],")
    code, out, err = _run(capsys, "--ics", "-", "--all")
    assert code == 0 and "UID:wi-prune" in out and "bill" not in out + err and "1 task(s) left out: " in err
    monkeypatch.setenv("CLAUDECODE", "1")
    _add(brain, "bench: {root: ../bench, stores: [../lab/notes/graph], parent: pro}")
    (brain / "bench").mkdir()
    err = _run(capsys, "--ics", "-", "--all")[2]
    assert "1 task(s) left out: " in err


def test_a_project_of_the_scope_that_is_gone_makes_no_whole_file_partial(brain, capsys):
    out_file = brain / "tasks.ics"
    work = brain / "garden" / "notes" / "graph" / "nodes" / "work.yaml"
    long = "wi-" + "long-" * 20 + "id"   # its UID line is folded
    with work.open("a", encoding="utf-8") as fh:
        fh.write(f"- {{{_task(long, 'Long')}}}\n")
    assert _run(capsys, "--ics", str(out_file), "--all")[0] == 0 and len(_read(out_file)) == 5
    before = out_file.read_bytes()
    (brain / "garden").rename(brain / "elsewhere")
    code, out, err = _run(capsys, "--ics", str(out_file), "--all")
    assert code == 1 and out == "" and out_file.read_bytes() == before
    assert "4 task(s) of the export before are in no store of this machine (wi-" in err and f"delete {out_file} to" in err
    assert "still holds the export before" in err
    assert _run(capsys, "--ics", str(brain / "new.ics"), "--all")[0] == 0   # nothing to lose there
    assert _run(capsys, "--ics", str(out_file), "--project", "lab")[0] == 0   # nothing of that scope is away
    out_file.write_bytes(before)
    (brain / "elsewhere").rename(brain / "garden")
    _add(brain, "away: {root: ../away, parent: pro}")   # not here either, and the export before held nothing of it
    _swap(work, "id: wi-prune, type: WorkItem, status: todo", "id: wi-prune, type: WorkItem, status: deferred")
    assert _run(capsys, "--ics", str(out_file), "--all")[0] == 0   # a task put aside is known, not lost
    assert "wi-prune" not in _read(out_file) and long in _read(out_file)
    _swap(brain / "lab" / "projects.yaml", "parent: personal", "parent: drawer")   # confidential since: its titles go
    assert _run(capsys, "--ics", str(out_file), "--all")[0] == 0 and set(_read(out_file)) == {"wi-lab"}


@pytest.mark.parametrize("strict", ["0", "1"])
def test_a_named_store_of_a_host_that_is_not_here_puts_nothing_in_doubt(brain, capsys, monkeypatch, strict):
    monkeypatch.setenv("BRAIN_STRICT", strict)
    _swap(brain / "lab" / "projects.yaml", HOST[0], HOST[1] % '"acme:notes/graph"')
    _add(brain, "acme: {root: ../acme, parent: pro}")
    code, out, err = _run(capsys, "--ics", "-", "--project", "lab")
    assert code == 0 and "UID:wi-lab" in out and err == ""
    monkeypatch.setenv("CLAUDECODE", "1")
    assert "wi-lab" in _run(capsys, "--week", "--project", "lab")[1]


def test_a_project_whose_only_news_is_hosted_tasks_is_shown_among_others(brain, capsys, monkeypatch):
    lab = brain / "lab"
    (lab / "notes" / "graph" / "nodes" / "work.yaml").write_text(f"- {{{BILL}}}\n", encoding="utf-8")
    _swap(lab / "projects.yaml", HOST[0], HOST[1] % "lab")
    _add(brain, "acme: {root: ../acme, parent: pro}")
    _store(brain / "acme")
    monkeypatch.setenv("CLAUDECODE", "1")
    out = _run(capsys, "--week", "--all")[1].splitlines()
    assert out[out.index(f"pro / lab: {agenda.NOTHING}") + 1] == "  1 task(s) of the personal sphere left out"
    assert not any("acme" in x for x in out)


def test_an_item_of_a_projects_own_store_is_its_own_whatever_a_slice_says(brain, capsys, monkeypatch):
    """studio reads acme's second store beside its own: purse's slice of acme is looked for in acme's store alone."""
    _store(brain / "acme", _task("wi-acme", "Oil the vice", "typology: life"))
    (brain / "acme" / "more").mkdir()
    _store(brain / "acme" / "spare", _task("wi-bill", "Pay the invented bill", "typology: life, module: M7"))
    (brain / "acme" / "spare" / "notes" / "graph").rename(brain / "acme" / "more" / "graph")
    _store(brain / "studio", _task("wi-own", "Prime the canvas", "typology: life, module: M7, due: 2026-12-09"))
    _swap(brain / "lab" / "projects.yaml", HOST[0],
          "purse: {root: ../purse, backlog: {in: acme, where: {module: M7}},")
    _add(brain, "acme: {root: ../acme, stores: [notes/graph, more/graph], parent: pro}",
         "studio: {root: ../studio, stores: [notes/graph, ../acme/more/graph], parent: pro}")
    monkeypatch.setattr(vtodo, "_doubts", lambda cfg, root: [])
    code, out, err = _run(capsys, "--ics", "-", "--project", "studio")
    assert code == 0 and "UID:wi-own" in out and "bill" not in out + err and "1 task(s) left out: " in err
    monkeypatch.setenv("CLAUDECODE", "1")
    out = _run(capsys, "--week", "--project", "studio")[1]
    assert "wi-own" in out and "bill" not in out and "1 task(s) of the personal sphere left out" in out


# --- the independent review of these fixes ---

@pytest.mark.parametrize("stores", ["../acme/notes/graph, own/graph", "own/graph, ../acme/notes/graph"])
@pytest.mark.parametrize("own", ["", ", module: M7"])
def test_a_hosted_item_two_stores_hold_is_left_out_whichever_comes_last(brain, capsys, monkeypatch, stores, own):
    """The copy in studio's own store names the module or not: the item is acme's guest all the same."""
    item = "typology: life, due: 2026-12-01"
    _store(brain / "acme", _task("wi-bill", "Pay the invented bill", f"{item}, module: M7"))
    _store(brain / "studio", _task("wi-bill", "Pay the invented bill", item + own), _task("wi-own", "Sweep", "typology: life"))
    (brain / "studio" / "own").mkdir()
    (brain / "studio" / "notes" / "graph").rename(brain / "studio" / "own" / "graph")
    _swap(brain / "lab" / "projects.yaml", HOST[0],
          "purse: {root: ../purse, backlog: {in: acme, where: {module: M7}},")
    _add(brain, "acme: {root: ../acme, parent: pro}", f"studio: {{root: ../studio, stores: [{stores}], parent: pro}}")
    monkeypatch.setattr(vtodo, "_doubts", lambda cfg, root: [])
    code, out, err = _run(capsys, "--ics", "-", "--project", "studio")
    assert code == 0 and "UID:wi-own" in out and "wi-bill" not in out + err and "1 task(s) left out: " in err
    monkeypatch.setenv("CLAUDECODE", "1")
    out = _run(capsys, "--week", "--project", "studio")[1]
    assert "wi-bill" not in out and "1 task(s) of the personal sphere left out" in out


def test_a_folder_the_registry_does_not_name_is_told_how_to_export_its_own(brain, capsys):
    _swap(brain / "lab" / "projects.yaml", HOST[0], HOST[1] % "lab")
    _store(brain / "loose", _task("wi-mine", "Oil the vice", "every: daily, repo: purse"),
           _task("wi-two", "Sweep", "every: daily"))
    code, out, err = _at(capsys, brain / "loose", "--ics", "-")
    assert code == 0 and "UID:wi-two" in out and "wi-mine" not in out
    assert "1 task(s) left out: they may be a project's" in err and "register the folder" in err
    _add(brain, "loose: {root: ../loose, parent: pro}")
    code, out, err = _at(capsys, brain / "loose", "--ics", "-")
    assert code == 0 and "UID:wi-mine" in out and err == ""


def test_a_confidential_folder_goes_by_a_worktrees_registry_too(brain, capsys, monkeypatch):
    lab, tree = brain / "lab", brain / "trees" / "one"
    _store(lab / "safe" / "one", _task("wi-one", "Sweep", "every: daily"))
    _add(brain, "safe: {root: safe, parent: drawer}")
    _repo(lab, ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"], ["worktree", "add", "-q", str(tree), "-b",
                                                                             "one"])
    monkeypatch.setenv("BRAIN_PROJECTS", str(tree / "projects.yaml"))
    monkeypatch.setenv("BRAIN_CONFIG", str(tree / "config.json"))
    for root in (lab, tree):
        code, out, err = _at(capsys, root / "safe" / "one", "--ics", "-")
        assert code == 1 and out == "" and KEPT in err


def test_a_store_gone_beside_another_makes_no_whole_file_partial(brain, capsys):
    lab, out_file = brain / "lab", brain / "tasks.ics"
    _store(lab / "more", _task("wi-more", "Dust", "every: daily"))
    _swap(lab / "projects.yaml", "lab: {root: .,", "lab: {root: ., stores: [notes/graph, more/notes/graph],")
    assert _run(capsys, "--ics", str(out_file))[0] == 0 and set(_read(out_file)) == {"wi-lab", "wi-more"}
    (lab / "more").rename(brain / "elsewhere")
    code, _, err = _run(capsys, "--ics", str(out_file))
    assert code == 1 and "(wi-more)" in err and set(_read(out_file)) == {"wi-lab", "wi-more"}


@pytest.mark.skipif(sys.platform == "win32" or not hasattr(os, "geteuid") or os.geteuid() == 0,
                    reason="what its owner cannot read: neither on Windows nor for root")
def test_what_cannot_be_opened_is_never_read_as_empty(brain, capsys):
    out_file, nodes = brain / "tasks.ics", brain / "garden" / "notes" / "graph" / "nodes"
    assert _run(capsys, "--ics", str(out_file), "--all")[0] == 0
    before = out_file.read_bytes()
    for closed, scope in ((nodes, "--all"), (brain / "lab" / "projects.yaml", "--all")):
        mode = closed.stat().st_mode & 0o777
        closed.chmod(0)
        try:
            code, _, err = _run(capsys, "--ics", str(out_file), scope)
        finally:
            closed.chmod(mode)
        assert code == 1 and "still holds the export before" in err and out_file.read_bytes() == before, closed


def test_what_is_known_on_this_machine_is_never_called_lost(brain, capsys, monkeypatch):
    out_file = brain / "tasks.ics"
    work = brain / "garden" / "notes" / "graph" / "nodes" / "work.yaml"
    with work.open("a", encoding="utf-8") as fh:
        fh.write(f"- {{{_task('wi-gone', 'Gone')}}}\n- {{{_task(chr(34) + 'wi-a,b;c' + chr(34), 'Odd id')}}}\n")
    _swap(brain / "lab" / "projects.yaml", HOST[0], HOST[1] % "lab")   # purse has no store of its own: nothing is away
    _swap(brain / "lab" / "projects.yaml", "parent: drawer", "parent: personal")
    (brain / "purse" / "notes").rename(brain / "purse" / "old")
    assert _run(capsys, "--ics", str(out_file), "--all")[0] == 0 and "wi-gone" in _read(out_file)
    whole = work.read_text(encoding="utf-8")
    work.write_text("".join(x for x in whole.splitlines(True) if "wi-gone" not in x), encoding="utf-8")
    assert _run(capsys, "--ics", str(out_file), "--all")[0] == 0 and "wi-gone" not in _read(out_file)
    _add(brain, "away: {root: ../away, parent: pro}")
    assert _run(capsys, "--ics", str(out_file), "--all")[0] == 0   # an id with a comma is known by its escaped form
    assert _run(capsys, "--ics", str(out_file), "--scope", "pro")[0] == 0   # garden is here, out of this scope
    assert set(_read(out_file)) == {"wi-lab"}
    work.write_text(whole, encoding="utf-8")
    assert _run(capsys, "--ics", str(out_file), "--all")[0] == 0
    work.write_text("".join(x for x in whole.splitlines(True) if "wi-gone" not in x), encoding="utf-8")
    code, _, err = _run(capsys, "--ics", str(out_file), "--all")
    assert code == 1 and "1 task(s) of the export before are in no store of this machine (wi-gone)" in err
    monkeypatch.setenv("CLAUDECODE", "1")   # a session is told how many, never which
    code, _, err = _run(capsys, "--ics", str(out_file), "--all")
    assert code == 1 and "1 task(s) of the export before" in err and "wi-gone" not in err


def test_a_sessions_export_over_one_that_holds_a_hosted_item_is_no_loss(brain, capsys, monkeypatch):
    lab, out_file = brain / "lab", brain / "tasks.ics"
    work = lab / "notes" / "graph" / "nodes" / "work.yaml"
    lines = [_task("wi-lab", "Order the glassware", "every: daily"), _task('"wi-a,b"', "Odd id", "every: daily"),
             _task("wi-loan", "Repay the loan", "typology: life, repo: purse")]
    work.write_text("".join(f"- {{{x}}}\n" for x in lines), encoding="utf-8")
    _add(brain, "away: {root: ../away, parent: pro}")
    assert _run(capsys, "--ics", str(out_file), "--scope", "pro")[0] == 0 and "wi-loan" in _read(out_file)
    lines[1] = _task('"wi-a,b"', "Odd id", "every: daily", "deferred")
    work.write_text("".join(f"- {{{x}}}\n" for x in lines), encoding="utf-8")
    _swap(lab / "projects.yaml", HOST[0], HOST[1] % "lab")
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setattr(projects, "declared", lambda root=None, real=projects.declared: {
        n: p for n, p in real(root).items() if n != "lab"})   # known by what was read, not by the second look
    assert _run(capsys, "--ics", str(out_file), "--scope", "pro")[0] == 0 and set(_read(out_file)) == {"wi-lab"}


@pytest.mark.parametrize("content", [b"lab: {root: ., title: \xe9t\xe9}\n", "lab: {root: .}\n".encode("utf-16")])
def test_a_registry_in_another_encoding_says_what_the_file_before_holds(brain, capsys, content):
    out_file = brain / "tasks.ics"
    assert _run(capsys, "--ics", str(out_file))[0] == 0
    (brain / "lab" / "projects.yaml").write_bytes(content)
    code, out, err = _run(capsys, "--ics", str(out_file), "--all")
    assert code == 1 and out == "" and "nothing written" in err and "still holds the export before" in err


# --- the second independent review ---

def _deep(brain, held="garden"):
    """open (sphere pro) registered in ``held``'s git checkout, a store in it and one deeper, and a linked worktree."""
    for folder in ("open", "open/deep"):
        _store(brain / held / folder, _task("wi-pot", "Paint the pots", "every: daily"))
    _add(brain, f"open: {{root: ../{held}/open, parent: pro}}")
    tree = brain / "trees" / "one"
    _repo(brain / held, ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"],
          ["worktree", "add", "-q", str(tree), "-b", "one"])
    return tree


@pytest.mark.parametrize("held", ["garden", "purse"])
def test_a_visible_projects_folder_in_a_hidden_checkout_names_nothing_hidden(brain, capsys, monkeypatch, held):
    """Such a folder is read under the checkout's name and layout: it is refused, as the checkout is."""
    tree = _deep(brain, held)
    monkeypatch.setenv("CLAUDECODE", "1")
    for broken in (False, True):
        for folder in (brain / held / "open" / "deep", tree / "open" / "deep", tree / "open"):
            if broken:
                (folder / "notes" / "graph" / "nodes" / "work.yaml").write_text("- {id: [\n", encoding="utf-8")
            for argv in (["--week"], ["--week", "--json"], ["--review"], ["--review", "--json"], ["--ics", "-"]):
                code, out, err = _at(capsys, folder, *argv)
                assert code == 2 and held not in out + err and "wi-pot" not in out + err, (folder, argv)
            capsys.readouterr()
            code = cli.main(["--root", str(folder), "today", "--json"])
            assert code == 2 and held not in "".join(capsys.readouterr())
        if not broken:   # where it is registered it has its own name, and is shown
            code, out, err = _at(capsys, brain / held / "open", "--week")
            assert code == 0 and "wi-pot" in out and held not in out + err


def test_a_hidden_checkouts_layout_takes_nothing_from_its_other_folders(brain, capsys, monkeypatch):
    """purse lists ../shared: from its folder open, that path is purse/shared, a store of purse no one lists."""
    _store(brain / "shared", _task("wi-far", "Sweep", "every: daily"))
    _store(brain / "purse" / "shared", _task("wi-owe", "Owe nothing", "every: daily"))
    _swap(brain / "lab" / "projects.yaml", "purse: {root: ../purse,",
          "purse: {root: ../purse, stores: [notes/graph, ../shared/notes/graph],")
    tree = _deep(brain, "purse")
    for session in (False, True):
        if session:
            monkeypatch.setenv("CLAUDECODE", "1")
        for view in ("--ics=-", "--week") if session else ("--ics=-",):
            code, out, err = _at(capsys, tree / "open", view)
            assert code == (2 if session else 1) and "wi-owe" not in out + err and "Owe" not in out + err


@pytest.mark.parametrize("where", ["lab/sub", "trees/one/sub"])
def test_a_store_in_a_repository_inside_a_worktree_is_kept_and_hidden(brain, capsys, monkeypatch, where):
    """purse lists a store of lab/sub, a submodule or a clone in lab: the same folder of lab's worktree is that store."""
    lab, tree = brain / "lab", brain / "trees" / "one"
    _store(lab / "sub", _task("wi-owe", "Owe nothing", "every: daily"))
    _swap(lab / "projects.yaml", "purse: {root: ../purse,",
          "purse: {root: ../purse, stores: [notes/graph, ../lab/sub/notes/graph],")
    _swap(lab / "projects.yaml", "lab: {root: .,", "lab: {root: ., stores: [notes/graph, sub/notes/graph],")
    monkeypatch.setattr(vtodo, "_doubts", lambda cfg, root: [])   # a store two projects list
    _repo(lab, ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"], ["worktree", "add", "-q", str(tree), "-b",
                                                                             "one"])
    for folder in (lab, tree):
        _repo(folder / "sub", ["init", "-q"])
    code, out, err = _at(capsys, brain / where, "--ics", "-")
    assert code == 1 and out == "" and KEPT in err
    code, out, err = _at(capsys, (brain / where).parent, "--ics", "-")
    assert code == 0 and "UID:wi-lab" in out and "Owe" not in out and f"{KEPT}: 1 store(s) of lab\n" in err


@pytest.mark.parametrize("where", ["lab", "trees/one"])
def test_a_hosted_item_in_a_repository_inside_a_worktree_is_left_out(brain, capsys, monkeypatch, where):
    lab, tree = brain / "lab", brain / "trees" / "one"
    _store(lab / "sub", BILL, _task("wi-own", "Sweep", "every: daily"))
    _swap(lab / "projects.yaml", HOST[0], HOST[1] % "acme")
    _swap(lab / "projects.yaml", "lab: {root: .,", "lab: {root: ., stores: [notes/graph, sub/notes/graph],")
    _add(brain, "acme: {root: sub, parent: pro}")
    monkeypatch.setattr(vtodo, "_doubts", lambda cfg, root: [])
    _repo(lab, ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"], ["worktree", "add", "-q", str(tree), "-b",
                                                                             "one"])
    for folder in (lab, tree):
        _repo(folder / "sub", ["init", "-q"])
    code, out, err = _at(capsys, brain / where, "--ics", "-")
    assert code == 0 and "UID:wi-own" in out and "bill" not in out + err and "1 task(s) left out" in err
    monkeypatch.setenv("CLAUDECODE", "1")
    code, out, err = _at(capsys, brain / where, "--week")
    assert code == 0 and "wi-own" in out and "bill" not in out + err


@pytest.mark.parametrize("how", ["moved", "moved on a branch", "copied", "beside a read-only entry"])
def test_a_copy_of_the_host_in_a_registered_checkout_shows_no_hosted_item(brain, capsys, monkeypatch, how):
    """It is read under the checkout's name, a registered one: its place says that the registry does not name it."""
    lab, tree = brain / "lab", brain / "trees" / "one"
    _store(lab / "hub", BILL, _task("wi-own", "Sweep", "every: daily"))
    _swap(lab / "projects.yaml", HOST[0], HOST[1] % "hub")
    _add(brain, "hub: {root: hub, parent: pro}")
    _repo(lab, ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"], ["worktree", "add", "-q", str(tree), "-b",
                                                                             "one"])
    if how == "copied":
        copy = lab / "archive" / "hub2"
        shutil.copytree(lab / "hub", copy)
    elif how == "beside a read-only entry":   # an entry never loaded: its folder goes by no registered name
        copy = brain / "far"
        shutil.copytree(lab / "hub", copy)
        monkeypatch.setattr(vtodo, "_doubts", lambda cfg, root: [])
        _add(brain, "far: {root: ../far, access: read, parent: pro}")
    else:
        copy = (tree if how == "moved on a branch" else lab) / "centre"
        (copy.parent / "hub").rename(copy)
    code, out, err = _at(capsys, copy, "--ics", "-")
    assert code == 0 and "UID:wi-own" in out and "bill" not in out + err
    assert "1 task(s) left out: they may be a project's" in err and "register the folder" in err
    monkeypatch.setenv("CLAUDECODE", "1")
    for view in ("--week", "--review"):
        code, out, err = _at(capsys, copy, view)
        assert code == 0 and "bill" not in out + err and "1 task(s) of the personal sphere left out" in out


@pytest.mark.parametrize("key", ["repos: [., ../ledger]", "repos: [{path: ../ledger, name: book}]", "production: ../ledger",
                                 "production: [../ledger]", "software: {repos: [., ../ledger]}"])
def test_a_repository_a_confidential_project_names_is_its_own(brain, capsys, monkeypatch, key):
    ledger, tree = brain / "ledger", brain / "trees" / "one"
    for folder in (ledger, ledger / "bank"):
        _store(folder, _task("wi-owe", "Owe nothing", "every: daily"))
    _store(ledger / "stall", _task("wi-stall", "Sweep the stall", "every: daily"))
    _repo(ledger, ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"], ["worktree", "add", "-q", str(tree), "-b",
                                                                                "one"])
    _swap(brain / "lab" / "projects.yaml", "purse: {root: ../purse,", f"purse: {{root: ../purse, {key},")
    _swap(brain / "lab" / "projects.yaml", "lab: {root: .,", "lab: {root: ., stores: [notes/graph, ../ledger/notes/graph],")
    _add(brain, "stall: {root: ../ledger/stall, parent: pro}")   # a project of its own there
    code, out, err = _run(capsys, "--ics", "-", "--project", "lab")
    assert code == 0 and "UID:wi-lab" in out and "Owe" not in out and f"{KEPT}: 1 store(s) of lab\n" in err
    assert _run(capsys, "--ics", "-", "--project", "stall")[0] == 0
    for session in (False, True):
        if session:
            monkeypatch.setenv("CLAUDECODE", "1")
        for folder in (ledger, ledger / "bank", tree, tree / "bank"):
            for view in ("--ics=-", "--week", "--review") if session else ("--ics=-",):
                code, out, err = _at(capsys, folder, view)
                assert code == (2 if session else 1) and "Owe" not in out + err, (folder, view)


@pytest.mark.parametrize("registry", ["lab", "trees/one"])
@pytest.mark.parametrize("named", ["../lab", "../trees/one"])
def test_a_repository_named_by_a_confidential_project_and_registered_is_its_entrys(brain, capsys, monkeypatch, named,
                                                                                   registry):
    """purse works in lab's repository too, or in a linked worktree of it: lab's folders stay lab's, whoever names
    them, by the main checkout's registry and by the worktree's."""
    lab, tree = brain / "lab", brain / "trees" / "one"
    _store(lab / "side", _task("wi-side", "Sweep", "every: daily"))
    _store(brain / "bench", _task("wi-vice", "Oil the vice", "every: daily"))
    _swap(lab / "projects.yaml", "purse: {root: ../purse,",
          f"purse: {{root: ../purse, repos: [., {named}], production: [{named}],")
    _add(brain, "bench: {root: ../bench, stores: [notes/graph, ../lab/side/notes/graph], parent: pro}")
    _repo(lab, ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"], ["worktree", "add", "-q", str(tree), "-b",
                                                                             "one"])
    monkeypatch.setenv("BRAIN_PROJECTS", str(brain / registry / "projects.yaml"))
    monkeypatch.setenv("BRAIN_CONFIG", str(brain / registry / "config.json"))
    code, out, err = _run(capsys, "--ics", "-", "--project", "bench")
    assert code == 0 and "UID:wi-side" in out and "UID:wi-vice" in out and err == ""
    folders = {lab: "wi-lab", tree: "wi-lab", lab / "side": "wi-side", tree / "side": "wi-side"}
    for folder, want in folders.items():
        assert f"UID:{want}" in _at(capsys, folder, "--ics", "-")[1], folder
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.chdir(brain / "bench")
    for folder, want in folders.items():
        assert want in _at(capsys, folder, "--week")[1], folder


@pytest.mark.parametrize("key", ["repos: [., ../prod]", "production: ../prod"])
def test_a_repository_named_by_one_of_its_worktrees_is_kept_whole(brain, capsys, monkeypatch, key):
    _store(brain / "ledger", _task("wi-owe", "Owe nothing", "every: daily"))
    _repo(brain / "ledger", ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"],
          *(["worktree", "add", "-q", str(brain / x), "-b", x] for x in ("prod", "two")))
    _swap(brain / "lab" / "projects.yaml", "purse: {root: ../purse,", f"purse: {{root: ../purse, {key},")
    for folder in ("prod", "ledger", "two"):
        assert _at(capsys, brain / folder, "--ics", "-")[:2] == (1, ""), folder
    monkeypatch.setenv("CLAUDECODE", "1")
    for folder in ("prod", "ledger", "two"):
        code, out, err = _at(capsys, brain / folder, "--week")
        assert code == 2 and "Owe" not in out + err, folder


@pytest.mark.parametrize("key", ["repos: [., ../vault]", "production: ../vault"])
def test_a_repository_named_in_a_worktrees_registry_is_kept_in_the_main_checkout(brain, capsys, monkeypatch, key):
    lab, tree = brain / "lab", brain / "trees" / "one"
    _store(lab / "vault", _task("wi-owe", "Owe nothing", "every: daily"))
    _store(lab / "safe", _task("wi-safe", "Lock it", "every: daily"))
    _add(brain, f"safe: {{root: safe, {key}, parent: drawer}}")
    _repo(lab, ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"], ["worktree", "add", "-q", str(tree), "-b",
                                                                             "one"])
    monkeypatch.setenv("BRAIN_PROJECTS", str(tree / "projects.yaml"))
    monkeypatch.setenv("BRAIN_CONFIG", str(tree / "config.json"))
    for folder in (lab / "vault", tree / "vault"):
        assert _at(capsys, folder, "--ics", "-")[:2] == (1, "")


@pytest.mark.parametrize("session", [False, True])
@pytest.mark.parametrize("nested", ["a clone", "a linked worktree of box"])
def test_a_confidential_repository_in_the_brains_checkout_goes_by_a_worktrees_registry(brain, capsys, monkeypatch,
                                                                                       nested, session):
    """safe is a repository of its own in lab and in lab's worktree, whose registry is read: its root there is a place in
    lab, and one in box when it is box's worktree."""
    lab, box, tree = brain / "lab", brain / "box", brain / "trees" / "one"
    _store(box, _task("wi-owe", "Owe nothing", "every: daily"))
    _repo(box, ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"])
    _add(brain, "safe: {root: safe, parent: drawer}")
    _repo(lab, ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"], ["worktree", "add", "-q", str(tree), "-b",
                                                                             "one"])
    for i, top in enumerate((lab, tree)):
        _repo(box, ["clone", "-q", str(box), str(top / "safe")] if nested == "a clone" else
              ["worktree", "add", "-q", str(top / "safe"), "-b", f"safe{i}"])
    monkeypatch.setenv("BRAIN_PROJECTS", str(tree / "projects.yaml"))
    monkeypatch.setenv("BRAIN_CONFIG", str(tree / "config.json"))
    if session:
        monkeypatch.setenv("CLAUDECODE", "1")
    for folder in (lab / "safe", tree / "safe", *([box] if nested != "a clone" else [])):
        for view in ("--ics=-", "--week") if session else ("--ics=-",):
            code, out, err = _at(capsys, folder, view)
            assert code == (2 if session else 1) and "Owe" not in out + err, (folder, view)


@pytest.mark.parametrize("key", ["repos: [., ../locked]", "production: ../locked"])
def test_a_checkout_that_cannot_be_read_ends_no_agenda(brain, capsys, monkeypatch, key):
    """What Path.is_file does before Python 3.14 in a folder closed to this account."""
    (brain / "locked").mkdir()
    _swap(brain / "lab" / "projects.yaml", "purse: {root: ../purse,", f"purse: {{root: ../purse, {key},")

    def is_file(self, *args, real=Path.is_file, **kwargs):
        if self.parent.name == "locked":
            raise PermissionError(13, "Permission denied", str(self))
        return real(self, *args, **kwargs)
    monkeypatch.setattr(Path, "is_file", is_file)
    monkeypatch.setenv("CLAUDECODE", "1")
    code, out, err = _run(capsys, "--week")
    assert code == 0 and "wi-lab" in out and "locked" not in out + err


def test_a_production_checkout_on_another_drive_is_hidden_too(brain, capsys, monkeypatch):
    """No relative path leads to it (Windows): it is taken as it is."""
    _store(brain / "ledger", _task("wi-owe", "Owe nothing", "every: daily"))
    _swap(brain / "lab" / "projects.yaml", "purse: {root: ../purse,", "purse: {root: ../purse, production: ../ledger,")

    def relpath(path, *start, real=os.path.relpath):
        if "ledger" in str(path):
            raise ValueError("path is on mount 'D:', start on mount 'C:'")
        return real(path, *start)
    monkeypatch.setattr(projects.os.path, "relpath", relpath)
    monkeypatch.setenv("CLAUDECODE", "1")
    code, out, err = _at(capsys, brain / "ledger", "--week")
    assert code == 2 and "Owe" not in out + err


@pytest.mark.parametrize("name", ["purse", "garden", "drawer"])
def test_a_folder_that_only_bears_a_hidden_name_is_its_holders(brain, capsys, monkeypatch, name):
    """The registry does not name it, so it has its folder's name and the default layout: nothing of that project's."""
    _store(brain / "lab" / name, _task("wi-side", "Sweep", "every: daily"))
    code, out, err = _at(capsys, brain / "lab" / name, "--ics", "-")
    assert code == 0 and "UID:wi-side" in out and err == ""
    monkeypatch.setenv("CLAUDECODE", "1")
    for view in ("--ics=-", "--week"):
        code, out, _ = _at(capsys, brain / "lab" / name, view)
        assert code == 0 and "wi-side" in out


@pytest.mark.parametrize("listed", ["../lab/sub", "../trees/one/sub"])
def test_a_store_is_placed_by_every_checkout_above_it(brain, capsys, monkeypatch, listed):
    """sub is a repository in lab, and in lab's worktree a linked worktree of another one: purse lists it by either."""
    lab, tree = brain / "lab", brain / "trees" / "one"
    _store(brain / "box", _task("wi-owe", "Owe nothing", "every: daily"))
    _repo(brain / "box", ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"])
    _repo(lab, ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"], ["worktree", "add", "-q", str(tree), "-b",
                                                                             "one"])
    _repo(brain / "box", ["worktree", "add", "-q", str(tree / "sub"), "-b", "two"])
    _swap(lab / "projects.yaml", "purse: {root: ../purse,",
          f"purse: {{root: ../purse, stores: [notes/graph, {listed}/notes/graph],")
    monkeypatch.setattr(vtodo, "_doubts", lambda cfg, root: [])
    assert _at(capsys, tree / "sub", "--ics", "-")[:2] == (1, "")
    monkeypatch.setenv("CLAUDECODE", "1")
    assert "Owe" not in "".join(map(str, _at(capsys, tree / "sub", "--week")))


@pytest.mark.parametrize("key", ["repos: [., ../purse/tools]", "production: ../purse/tools"])
@pytest.mark.parametrize("session", [False, True])
def test_a_personal_project_that_names_a_confidential_folder_opens_nothing(brain, capsys, monkeypatch, key, session):
    """garden is hidden from a session and has no class floor: the store stays purse's for the file."""
    _store(brain / "purse" / "tools", _task("wi-owe", "Owe nothing", "every: daily"))
    _swap(brain / "lab" / "projects.yaml", "garden: {root: ../garden,", f"garden: {{root: ../garden, {key},")
    _swap(brain / "lab" / "projects.yaml", "lab: {root: .,",
          "lab: {root: ., stores: [notes/graph, ../purse/tools/notes/graph],")
    if session:
        monkeypatch.setenv("CLAUDECODE", "1")
    code, out, err = _run(capsys, "--ics", "-", "--project", "lab")
    assert code == 0 and "UID:wi-lab" in out and "Owe" not in out and f"{KEPT}: 1 store(s) of lab\n" in err


@pytest.mark.parametrize("held", ["garden", "purse"])
@pytest.mark.parametrize("named", ["../tool", "../trees/tool"])
def test_a_repository_the_sessions_project_works_in_is_its_own_whoever_names_it(brain, capsys, monkeypatch, held, named):
    """lab and a hidden project both name tool, and the hidden one names a folder of lab: a session of lab is shown both,
    another project's is not, and the file holds none that a confidential project names."""
    lab, tree = brain / "lab", brain / "trees" / "tool"
    for folder in (brain / "tool", lab / "kit"):
        _store(folder, _task("wi-tool", "Oil the vice", "every: daily"))
    (brain / "bench").mkdir()
    _repo(brain / "tool", ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"],
          ["worktree", "add", "-q", str(tree), "-b", "one"])
    _swap(lab / "projects.yaml", "lab: {root: .,", f"lab: {{root: ., repos: [., {named}],")
    _swap(lab / "projects.yaml", f"{held}: {{root: ../{held},",
          f"{held}: {{root: ../{held}, repos: [., ../tool, ../lab/kit],")
    _add(brain, "bench: {root: ../bench, parent: pro}")
    for folder in (brain / "tool", tree, lab / "kit"):
        assert _at(capsys, folder, "--ics", "-")[0] == (1 if held == "purse" else 0), folder
    monkeypatch.setenv("CLAUDECODE", "1")
    for cwd in (lab, brain / "tool", tree):
        monkeypatch.chdir(cwd)
        for folder in (brain / "tool", tree, lab / "kit"):
            code, out, _ = _at(capsys, folder, "--week")
            assert code == 0 and "wi-tool" in out, (cwd, folder)
            assert _at(capsys, folder, "--ics", "-")[0] == (1 if held == "purse" else 0), (cwd, folder)
    monkeypatch.chdir(brain / "bench")
    for folder in (brain / "tool", tree, lab / "kit"):
        code, out, err = _at(capsys, folder, "--week")
        assert code == 2 and "wi-tool" not in out + err, folder


def test_what_the_sessions_project_names_in_a_hidden_root_stays_hidden(brain, capsys, monkeypatch):
    """lab names two folders of purse, one that garden names too: they are purse's by its root."""
    for name in ("tools", "press"):
        _store(brain / "purse" / name, _task("wi-owe", "Owe nothing", "every: daily"))
    _swap(brain / "lab" / "projects.yaml", "lab: {root: .,", "lab: {root: ., repos: [., ../purse/tools, ../purse/press],")
    _swap(brain / "lab" / "projects.yaml", "garden: {root: ../garden,",
          "garden: {root: ../garden, repos: [., ../purse/tools],")
    monkeypatch.setenv("CLAUDECODE", "1")
    for name in ("tools", "press"):
        code, out, err = _at(capsys, brain / "purse" / name, "--week")
        assert code == 2 and "Owe" not in out + err


def test_a_visible_project_that_names_a_folder_of_a_confidential_one_opens_nothing(brain, capsys):
    _store(brain / "purse" / "bank", _task("wi-bank", "Owe nothing", "every: daily"))
    _swap(brain / "lab" / "projects.yaml", "lab: {root: .,",
          "lab: {root: ., repos: [., ../purse/bank], stores: [notes/graph, ../purse/bank/notes/graph],")
    assert _at(capsys, brain / "purse" / "bank", "--ics", "-")[:2] == (1, "")
    code, out, err = _run(capsys, "--ics", "-", "--project", "lab")
    assert code == 0 and "UID:wi-lab" in out and "Owe" not in out and f"{KEPT}: 1 store(s) of lab\n" in err


def test_a_registered_projects_own_items_are_shown_in_its_worktree_too(brain, capsys, monkeypatch):
    """bench is no copy of the host: the registry names it, by its place in the main checkout."""
    lab, tree = brain / "lab", brain / "trees" / "one"
    _store(lab / "bench", _task("wi-mine", "Oil the vice", "every: daily, repo: purse"))
    _store(brain / "acme", BILL)
    _swap(lab / "projects.yaml", HOST[0], HOST[1] % "acme")
    _add(brain, "bench: {root: bench, parent: pro}", "acme: {root: ../acme, parent: pro}")
    _repo(lab, ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"], ["worktree", "add", "-q", str(tree), "-b",
                                                                             "one"])
    for folder in (lab / "bench", tree / "bench"):
        code, out, err = _at(capsys, folder, "--ics", "-")
        assert code == 0 and "UID:wi-mine" in out and err == ""


def test_every_store_of_the_host_is_looked_at_where_its_worktree_puts_it(brain, capsys):
    """lab lists ../side: from its worktree that is a folder beside the worktree, no place the registry gives."""
    lab, tree = brain / "lab", brain / "trees" / "one"
    for folder in (brain / "side", brain / "trees" / "side"):
        _store(folder, BILL, _task("wi-side", "Sweep", "every: daily"))
    _swap(lab / "projects.yaml", HOST[0], HOST[1] % "lab")
    _swap(lab / "projects.yaml", "lab: {root: .,", "lab: {root: ., stores: [notes/graph, ../side/notes/graph],")
    _repo(lab, ["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"], ["worktree", "add", "-q", str(tree), "-b",
                                                                             "one"])
    for folder in (lab, tree):
        code, out, err = _at(capsys, folder, "--ics", "-")
        assert code == 0 and "UID:wi-side" in out and "bill" not in out + err and "1 task(s) left out" in err


@pytest.mark.parametrize("key", ["repos: ledger", "repos: 5", "repos: [3, {name: x}, '']", "repos: [., .]",
                                 'repos: ["a\\0b"]', 'production: ["a\\0b"]'])
def test_a_malformed_repos_stops_no_agenda(brain, capsys, monkeypatch, key):
    """A session reads the rest."""
    _swap(brain / "lab" / "projects.yaml", "purse: {root: ../purse,", f"purse: {{root: ../purse, {key},")
    monkeypatch.setenv("CLAUDECODE", "1")
    code, out, _ = _run(capsys, "--week")
    assert code == 0 and "wi-lab" in out


def test_an_ended_projects_repos_are_names_and_hide_no_folder(brain, capsys, monkeypatch):
    _store(brain / "lab" / "attic", _task("wi-attic", "Sweep", "every: daily"))
    _add(brain, "old: {root: ../old, repos: [../lab/attic], status: archived, parent: drawer}")
    monkeypatch.setenv("CLAUDECODE", "1")
    code, out, _ = _at(capsys, brain / "lab" / "attic", "--week")
    assert code == 0 and "wi-attic" in out


@pytest.mark.parametrize("name", ["aaa", "zeta"])
def test_a_store_under_a_root_two_projects_share_is_kept_whatever_their_names(brain, capsys, name):
    """One of the two is confidential, neither lists the store: one doubt is enough."""
    _store(brain / "purse" / "bank", _task("wi-bank", "Owe nothing", "every: daily"))
    _store(brain / "purse" / "own", _task("wi-till", "Count the till", "every: daily"))
    _add(brain, f"{name}: {{root: ../purse, stores: [own/notes/graph], journal: own/journal.md, "
                "decisions: own/decisions.md, parent: pro}")
    _swap(brain / "lab" / "projects.yaml", "lab: {root: .,", "lab: {root: ., stores: [notes/graph, "
          "../purse/bank/notes/graph],")
    code, out, err = _run(capsys, "--ics", "-", "--project", "lab")
    assert code == 0 and "UID:wi-lab" in out and "Owe" not in out and f"{KEPT}: 1 store(s) of lab\n" in err


@pytest.mark.parametrize("held, scope", [("garden", ["--scope", "pro"]), ("purse", ["--all"])])
@pytest.mark.parametrize("title", ["!!bool x", "!!timestamp soon"])
def test_a_store_that_does_not_load_and_is_not_exported_stops_no_export(brain, capsys, held, scope, title):
    """A tag that does not hold is no YAML error: garden is out of the scope, purse's class keeps it."""
    out_file = brain / "tasks.ics"
    assert _run(capsys, "--ics", str(out_file), *scope)[0] == 0
    (brain / held / "notes" / "graph" / "nodes" / "work.yaml").write_text(f"- {{id: wi-x, title: {title}}}\n", encoding="utf-8")
    with out_file.open("ab") as fh:   # an id of the export before, to look for in every store
        fh.write(b"UID:wi-before\r\n")
    _add(brain, "away: {root: ../away, parent: pro}")
    code, out, err = _run(capsys, "--ics", str(out_file), *scope)
    assert code == 1 and "in no store of this machine (wi-before)" in err
    out_file.unlink()
    assert _run(capsys, "--ics", str(out_file), *scope)[0] == 0 and "wi-lab" in _read(out_file)
