"""The owner's tasks as an iCalendar file (wi-brain-tasks-interop's export), brain agenda --ics: docs/formats.md's VTODO
mapping, RFC 5545's rules on dates, folding and escaping, and what never leaves the brain. Fictitious names only."""

import json
from datetime import date, datetime, timezone

import pytest
from brain import agenda, cli, faults, tasks, vtodo

STAMP = datetime(2026, 12, 9, 8, 30, tzinfo=timezone.utc)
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
    ({"every": "monthly", "start": "2027-01-30"}, ["DTSTART;VALUE=DATE:20270130"]),
    ({"every": "monthly", "start": "2027-01-28"}, ["DTSTART;VALUE=DATE:20270128", "RRULE:FREQ=MONTHLY"]),
    ({"every": "yearly", "start": "2028-02-29"}, ["DTSTART;VALUE=DATE:20280229"]),
    ({"every": "yearly", "start": "2027-01-31"}, ["DTSTART;VALUE=DATE:20270131", "RRULE:FREQ=YEARLY"]),
    ({"every": "weekly:mon", "start": "2026-12-08"}, ["DTSTART;VALUE=DATE:20261208"]),
    ({"every": "weekly:mon", "due": "2026-12-08"}, ["DUE;VALUE=DATE:20261208"]),   # a due out of step with its rule
    ({"every": "weekly:mon", "due": "2026-12-07T00:30+01:00"}, ["DUE:20261206T233000Z"]),   # a Sunday in UTC
    ({"every": "daily"}, []), ({"every": "hourly", "scheduled": "2026-12-06"},
                               ["X-BRAIN-SCHEDULED;VALUE=DATE:20261206"]),
    ({"every": "daily", "due": "0001-01-01"}, ["DUE;VALUE=DATE:00010101"])])
def test_a_recurrence_is_written_when_an_application_repeats_it_rightly(props, want):
    got = _todo(**props)[1:]
    assert got == [*want, f"X-BRAIN-EVERY:{props['every'].replace(',', chr(92) + ',')}"]


def test_each_repeat_an_application_makes_is_the_brains_next_occurrence():
    """RFC 5545: a repeat keeps the length from DTSTART to DUE; the brain's next due is tasks.next_day's."""
    for every, due in (("daily", "2026-12-31"), ("every 3 days", "2027-02-27"), ("weekly", "2026-12-07"),
                       ("weekly:mon", "2026-12-07"), ("every 2 weeks", "2026-12-07")):
        lines = dict(x.split(":", 1) for x in _todo(every=every, due=due)[1:])
        start = datetime.strptime(lines["DTSTART;VALUE=DATE"], "%Y%m%d").date()
        rule, day = tasks.parse_every(every), date.fromisoformat(due)
        assert tasks.next_day(rule, start) == day   # DTSTART's repeat after it is the due's day, so
        assert tasks.next_day(rule, day) - day == day - start   # the lengths agree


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
    assert "left out, their class keeps them in the brain: purse" in err and "bill" not in out + err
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

    def full(path, text):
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


def test_a_store_not_read_is_said_and_floors_not_read_stop_the_export(brain, capsys):
    (brain / "garden" / "notes" / "graph" / "nodes" / "work.yaml").write_text("- {id: [\n", encoding="utf-8")
    code, _, err = _run(capsys, "--ics", str(brain / "tasks.ics"), "--all")
    assert code == 0 and set(_read(brain / "tasks.ics")) == {"wi-lab"}
    assert [x for x in err.splitlines() if "not read, " in x and x.endswith(": garden")]
    (brain / "tasks.ics").unlink()
    (brain / "lab" / "scopes.yaml").write_text("v: 1\nscopes: [\n", encoding="utf-8")
    code, _, err = _run(capsys, "--ics", str(brain / "tasks.ics"), "--all")
    assert code == 1 and "cannot be read" in err and not (brain / "tasks.ics").exists()


def test_an_agents_session_exports_no_personal_task_but_its_own_projects(brain, capsys, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    out_file = brain / "tasks.ics"
    code, out, err = _run(capsys, "--ics", str(out_file), "--all")
    assert code == 0 and set(_read(out_file)) == {"wi-lab"} and "2 project(s) of the personal sphere left out" in err
    assert not any(word in out + err for word in ("garden", "purse", "drawer"))
    assert _run(capsys, "--ics", str(out_file), "--project", "garden")[0] == 2
    monkeypatch.chdir(brain / "purse")   # its own, and still confidential
    code, _, err = _run(capsys, "--ics", str(brain / "own.ics"), "--project", "purse")
    assert code == 1 and "their class keeps them in the brain: purse" in err and not (brain / "own.ics").exists()
