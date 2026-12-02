"""The task fields (wi-brain-task-fields, spec-brain-career-life 5.3): their grammar, their check on a task only, a
recurring task's next occurrence, and brain task add | done | defer, the owner's gestures (refused in an agent's
session). Fictitious names only."""

import json
from datetime import date, datetime, timedelta, timezone

import pytest
from brain import cli, gestures, graph, projects, schema, tasks, typologies


@pytest.fixture
def brain(store, monkeypatch):
    """The store fixture's root registered as the project demo, of kind life unless ``write`` says otherwise."""
    root = store.parents[1]
    monkeypatch.setenv("BRAIN_PROJECTS", str(root / "projects.yaml"))
    monkeypatch.delenv("BRAIN_CONFIG", raising=False)

    def write(extra: str = "  lifecycle: {typologies: [life]}\n") -> None:
        (root / "projects.yaml").write_text(f"demo:\n  root: .\n{extra}", encoding="utf-8")
    write()
    write.root = root
    write.store = store
    return write


def _task(b, *args):
    return cli.main(["--root", str(b.root), "task", *args])


def _node(b, nid):
    return graph.node_index(b.store)[nid][1]


# --- the grammar ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("value", ["2026-11-20", "2026-11-20T09:00Z", "2026-11-20T09:00:30+01:00",
                                   date(2026, 11, 20), datetime(2026, 11, 20, 9, tzinfo=timezone.utc)])
def test_a_due_is_a_day_or_a_time_with_its_zone(value):
    assert tasks.when_error("due", value) == ""
    assert tasks.day_of(value) == date(2026, 11, 20)


@pytest.mark.parametrize("value, needle", [
    ("2026-11-20T09:00", "a time carries its zone"), (datetime(2026, 11, 20, 9), "a time carries its zone"),
    ("2026-02-30", "no day of the calendar"), ("next friday", "is a day (YYYY-MM-DD) or a day and a time"),
    (20261120, "is a day"), ("2026-11-20T25:00Z", "no time of the calendar"),
])
def test_a_due_outside_the_grammar_says_why(value, needle):
    assert needle in tasks.when_error("due", value)


def test_scheduled_is_a_day_only():
    assert tasks.when_error("scheduled", "2026-11-20") == ""
    assert "is a day (YYYY-MM-DD)" in tasks.when_error("scheduled", "2026-11-20T09:00Z")


@pytest.mark.parametrize("text, rule, rrule", [
    ("daily", tasks.Rule("day"), "FREQ=DAILY"),
    ("Weekly", tasks.Rule("week"), "FREQ=WEEKLY"),
    ("weekly:thu,mon", tasks.Rule("week", weekdays=(0, 3)), "FREQ=WEEKLY;BYDAY=MO,TH"),
    ("monthly:31", tasks.Rule("month", monthday=31), "FREQ=MONTHLY;BYMONTHDAY=31"),
    ("yearly", tasks.Rule("year"), "FREQ=YEARLY"),
    ("every 3 days", tasks.Rule("day", interval=3), "FREQ=DAILY;INTERVAL=3"),
    ("every  week", tasks.Rule("week"), "FREQ=WEEKLY"),
    ("every 2 months", tasks.Rule("month", interval=2), "FREQ=MONTHLY;INTERVAL=2"),
])
def test_every_reads_the_subset_and_maps_to_an_rrule(text, rule, rrule):
    assert tasks.parse_every(text) == rule and rule.rrule() == rrule


@pytest.mark.parametrize("text, needle", [
    ("FREQ=WEEKLY;BYDAY=MO", "an RRULE is written in the subset"), ("hourly", "by days at least"),
    ("every 2 hours", "by days at least"), ("daily until 2027-01-01", "no end in the subset"),
    ("weekly:funday", "weekly names days"), ("monthly:0", "1 to 31"), ("every 0 days", "at least every 1"),
    ("fortnightly", "not in the subset"), ("", "a recurrence"), (7, "a recurrence"),
])
def test_every_refuses_the_rest_with_its_reason(text, needle):
    with pytest.raises(tasks.TaskError, match=needle):
        tasks.parse_every(text)


@pytest.mark.parametrize("text, after, want", [
    ("daily", date(2026, 12, 31), date(2027, 1, 1)),
    ("every 3 days", date(2026, 12, 1), date(2026, 12, 4)),
    ("weekly", date(2026, 12, 2), date(2026, 12, 9)),
    ("weekly:mon,thu", date(2026, 11, 30), date(2026, 12, 3)),     # Monday -> Thursday
    ("weekly:mon,thu", date(2026, 12, 3), date(2026, 12, 7)),      # Thursday -> Monday
    ("weekly:mon", date(2026, 12, 2), date(2026, 12, 7)),          # a Wednesday: the next Monday
    ("every 2 weeks", date(2026, 12, 2), date(2026, 12, 16)),
    ("monthly:31", date(2027, 1, 31), date(2027, 2, 28)),          # a shorter month: its last day
    ("monthly:31", date(2027, 2, 28), date(2027, 3, 31)),
    ("monthly:15", date(2026, 12, 2), date(2026, 12, 15)),         # this month's day still ahead
    ("monthly", date(2026, 12, 2), date(2027, 1, 2)),
    ("yearly", date(2028, 2, 29), date(2029, 2, 28)),
])
def test_the_next_day_of_a_rule(text, after, want):
    assert tasks.next_day(tasks.parse_every(text), after) == want


def test_the_other_fields():
    errors, warnings = tasks.field_errors({"area": "career", "context": "@phone, @home", "waiting_for": "Bob's reply"},
                                          areas=["career", "health"])
    assert errors == [] and warnings == []
    assert tasks.contexts(["@phone", "@home"]) == ["@phone", "@home"]
    errors, warnings = tasks.field_errors({"area": "Career", "context": "phone", "waiting_for": "a\nb"})
    assert [e.split(" ")[0] for e in errors] == ["area", "context", "waiting_for"]
    assert tasks.field_errors({"area": "money"}, areas=["career"])[1] == [
        "area 'money' is not one of the project's areas (career)"]


# --- a task, checked; another node, read as before -----------------------------------------------------------------

def test_brain_check_reads_the_fields_on_a_task_only(brain, capsys, monkeypatch):
    cat = typologies.engine()
    graph.set_item(brain.store, "wi-one", ["due=next friday", "area=Money"])
    errors, _ = tasks.check(brain.store, cat, {"typologies": ["life"]}, strict=True)
    assert [e.split(":")[0] for e in errors] == ["task wi-one", "task wi-one"]
    # a code project's item that uses start or context for something else is read as before
    graph.set_item(brain.store, "wi-two", ["start=once the other lot is merged", "context=see the spec"])
    assert tasks.check(brain.store, cat, {"typologies": ["software"]}, strict=True) == ([], [])
    # ... unless it recurs
    graph.set_item(brain.store, "wi-two", ["every=fortnightly"])
    assert any("every 'fortnightly'" in e for e in tasks.check(brain.store, cat, None, strict=True)[0])
    # read mode: a later engine's value is a note, kept
    notes: list[str] = []
    assert tasks.check(brain.store, cat, None, strict=False, notes=notes)[0] == [] and notes
    assert _node(brain, "wi-two")["props"]["every"] == "fortnightly"


def test_brain_check_fails_on_a_tasks_bad_field(brain, capsys):
    assert projects.check(brain.root) == []
    graph.set_item(brain.store, "wi-one", ["area=home", "due=2026-12-24T18:00+01:00"])
    assert cli.main(["--root", str(brain.root), "check"]) in (0, 1)
    assert "task wi-one" not in capsys.readouterr().out
    graph.set_item(brain.store, "wi-one", ["every=hourly"])
    assert cli.main(["--root", str(brain.root), "check"]) == 1
    assert "error: task wi-one: every 'hourly'" in capsys.readouterr().out


# --- brain task -----------------------------------------------------------------------------------------------------

def test_brain_task_add_writes_a_task_with_its_fields(brain, capsys):
    assert _task(brain, "add", "Renew the passport", "--due", "2027-01-15", "--area", "admin",
                 "--context", "@home,@town", "--waiting-for", "the photo", "--priority", "p2", "--json") == 0
    out = json.loads(capsys.readouterr().out)
    assert out["id"] == "wi-renew-the-passport"
    node = _node(brain, "wi-renew-the-passport")
    assert node["status"] == "todo" and node["title"] == "Renew the passport"
    props = node["props"]
    assert props["due"] == "2027-01-15" and props["due_source"] == "owner" and props["context"] == "@home @town"
    assert props["priority"] == "P2" and "typology" not in props   # the project's kind is life already
    assert "created" not in props and "size" not in props   # a task is not an agent's work: no size asked
    assert _task(brain, "add", "Renew the passport") == 0     # the same title: the next free id
    assert "wi-renew-the-passport-2" in capsys.readouterr().out


def test_brain_task_add_in_a_code_project_makes_it_a_life_task(brain, capsys):
    brain("")
    assert _task(brain, "add", "Café avec Léa", "--scheduled", "2026-12-10") == 0
    node = _node(brain, "wi-cafe-avec-lea")
    assert node["props"]["typology"] == "life" and node["props"]["scheduled"] == "2026-12-10"


@pytest.mark.parametrize("args, needle", [
    (["--due", "tomorrow"], "due 'tomorrow'"), (["--every", "hourly"], "by days at least"),
    (["--scheduled", "2026-12-10T09:00Z"], "scheduled"), (["--context", "phone"], "@words"),
    (["--milestone", "ms-nowhere"], "unknown node"),
])
def test_brain_task_add_refuses_a_field_outside_the_grammar(brain, capsys, args, needle):
    assert _task(brain, "add", "Call the bank", *args) in (1, 2)
    assert needle in capsys.readouterr().err
    assert "wi-call-the-bank" not in graph.node_index(brain.store)


def test_brain_task_done_closes_it_with_the_owners_evidence(brain, capsys):
    assert _task(brain, "add", "Call the bank") == 0
    assert _task(brain, "done", "wi-call-the-bank", "--outcome", "the card is renewed") == 0
    out = capsys.readouterr().out
    node = _node(brain, "wi-call-the-bank")
    assert node["status"] == "done" and node["props"]["evidence"] == "owner"
    assert "journal line (brain journal add): - wi-call-the-bank done (evidence owner): the card is renewed" in out
    assert _task(brain, "done", "wi-call-the-bank") == 2                    # not open any more
    assert "not open" in capsys.readouterr().err


def test_brain_task_done_refuses_an_item_a_pr_proves(brain, capsys):
    brain("")
    graph.set_item(brain.store, "wi-one", ["typology=cli"])
    assert _task(brain, "done", "wi-one") == 2
    assert "brain item close" in capsys.readouterr().err and _node(brain, "wi-one")["status"] != "done"


def test_a_recurring_task_done_writes_its_next_occurrence(brain, capsys):
    today = date.today()
    due = today - timedelta(days=10)   # done late: the missed occurrences are skipped
    assert _task(brain, "add", "Water the plants", "--id", f"wi-water-plants-{due.isoformat()}", "--due",
                 due.isoformat(), "--scheduled", (due - timedelta(days=1)).isoformat(), "--every", "weekly",
                 "--area", "home") == 0
    graph.link(brain.store, f"wi-water-plants-{due.isoformat()}", "part_of", "ms-x")
    capsys.readouterr()
    assert _task(brain, "done", f"wi-water-plants-{due.isoformat()}", "--json") == 0
    out = json.loads(capsys.readouterr().out)
    nxt = due + timedelta(weeks=2)
    assert nxt > today and out["next"]["id"] == f"wi-water-plants-{nxt.isoformat()}"
    node = _node(brain, out["next"]["id"])
    props = node["props"]
    assert node["status"] == "todo" and node["title"] == "Water the plants"
    assert props["due"] == nxt.isoformat() and props["scheduled"] == (nxt - timedelta(days=1)).isoformat()
    assert props["every"] == "weekly" and props["area"] == "home" and props["due_source"] == "owner"
    assert props["recurs_from"] == f"wi-water-plants-{due.isoformat()}" and "evidence" not in props
    edges = [e for e in __import__("brain").milestones.load(brain.store)[1] if e["from"] == out["next"]["id"]]
    assert [(e["type"], e["to"]) for e in edges] == [("part_of", "ms-x")]
    # the one done keeps its own record: no rewrite of history
    assert _node(brain, f"wi-water-plants-{due.isoformat()}")["props"]["due"] == due.isoformat()


def test_a_recurring_task_with_a_time_keeps_its_zone(brain):
    node = {"id": "wi-standup", "props": {"due": "2026-12-01T09:00+01:00", "every": "daily"}}
    occ = tasks.occurrence(node, {}, date(2026, 12, 1))
    assert occ.id == "wi-standup-2026-12-02" and occ.props["due"] == "2026-12-02T09:00+01:00"
    occ = tasks.occurrence({"id": "wi-x", "props": {"start": "2026-12-01T08:00:00Z", "every": "daily"}}, {},
                           date(2026, 12, 1))
    assert occ.props["start"] == "2026-12-02T08:00:00Z"
    occ = tasks.occurrence({"id": "wi-y", "props": {"every": "every 3 days"}}, {}, date(2026, 12, 1))
    assert (occ.anchor, occ.props["scheduled"], occ.id) == ("scheduled", "2026-12-04", "wi-y-2026-12-04")


def test_a_recurrence_this_engine_does_not_read_is_never_closed_half(brain, capsys, monkeypatch):
    monkeypatch.setenv("BRAIN_STRICT", "0")
    graph.set_item(brain.store, "wi-one", ["every=every weekday"])   # a later engine's
    assert _task(brain, "done", "wi-one") == 2
    assert "its next occurrence would not be written" in capsys.readouterr().err
    assert _node(brain, "wi-one")["status"] != "done"


def test_brain_task_defer_moves_its_dates(brain, capsys):
    assert _task(brain, "add", "Call the bank", "--scheduled", "2026-12-03") == 0
    assert _task(brain, "defer", "wi-call-the-bank", "--to", "2026-12-08", "--due", "2026-12-20") == 0
    props = _node(brain, "wi-call-the-bank")["props"]
    assert props["scheduled"] == "2026-12-08" and props["due"] == "2026-12-20" and props["due_source"] == "owner"
    assert _task(brain, "defer", "wi-call-the-bank") == 2
    assert "--to DAY, --start or --due" in capsys.readouterr().err
    assert _task(brain, "defer", "ms-x", "--to", "2026-12-08") == 2   # a milestone is reached by its trigger
    assert "not a task brain task closes or moves" in capsys.readouterr().err


@pytest.mark.parametrize("var", gestures.AGENT_ENV)
@pytest.mark.parametrize("argv", [["add", "Call the bank"], ["done", "wi-one"], ["defer", "wi-one", "--to",
                                                                                   "2026-12-08"]])
def test_brain_task_is_the_owners_and_refused_in_an_agents_session(brain, capsys, monkeypatch, var, argv):
    monkeypatch.setenv(var, "1")
    before = graph.node_index(brain.store)["wi-one"][1]
    assert _task(brain, *argv) == 2
    err = capsys.readouterr().err
    assert f"brain task {argv[0]} is" in err and f"refused in an agent's session ({var} is set)" in err
    assert graph.node_index(brain.store)["wi-one"][1] == before and "wi-call-the-bank" not in graph.node_index(
        brain.store)


def test_the_task_gestures_are_registered():
    for verb in ("add", "done", "defer"):
        g = gestures.match(["brain", "task", verb, "x"])
        assert g is not None and g.cli == "own" and g.guard == "always", verb
    a = gestures.automation("task-owner")
    assert a is not None and a.ceiling == "manual" and set(a.commands) == {"brain task add", "brain task done",
                                                                           "brain task defer"}
    assert schema is not None


def test_a_plain_monthly_keeps_its_anchors_day_across_the_skipped_months():
    node = {"id": "wi-rent-2026-10-31", "props": {"due": "2026-10-31", "every": "monthly"}}
    assert tasks.occurrence(node, {}, date(2026, 12, 2)).props["due"] == "2026-12-31"   # not Dec 30 (via Nov 30)
    node = {"id": "wi-x", "props": {"due": "2028-02-29", "every": "yearly"}}
    assert tasks.occurrence(node, {}, date(2031, 3, 1)).props["due"] == "2032-02-29"


def test_in_a_project_of_code_and_life_a_task_is_written_as_life_and_code_items_are_no_tasks(brain, capsys):
    brain("  lifecycle: {typologies: [software, life]}\n")
    assert _task(brain, "add", "Call the bank") == 0
    assert _node(brain, "wi-call-the-bank")["props"]["typology"] == "life"
    assert _task(brain, "done", "wi-call-the-bank") == 0
    graph.set_item(brain.store, "wi-two", ["start=once the other lot is merged"])
    assert tasks.check(brain.store, typologies.engine(), {"typologies": ["software", "life"]}, strict=True) == ([], [])


def test_done_never_leaves_a_recurrence_half_written(brain, capsys):
    assert _task(brain, "add", "Water the plants", "--scheduled", "2026-12-06", "--every", "weekly:sun") == 0
    nid = "wi-water-the-plants"
    edges = brain.store / "edges" / "work.yaml"
    edges.write_text(edges.read_text(encoding="utf-8") + f"- {{from: {nid}, to: ms-x, type: part_of}}\n"
                     f"- {{from: {nid}, to: ms-x, type: part_of}}\n- {{from: {nid}, to: ms-elsewhere, type: part_of}}\n",
                     encoding="utf-8")
    capsys.readouterr()
    assert _task(brain, "done", nid, "--json") == 0
    out = json.loads(capsys.readouterr().out)
    assert out["next"] and any("ms-elsewhere (another store's" in line for line in out["lines"])
    new = out["next"]["id"]
    links = [(e["type"], e["to"]) for e in __import__("brain").milestones.load(brain.store)[1] if e["from"] == new]
    assert links == [("part_of", "ms-x")]

