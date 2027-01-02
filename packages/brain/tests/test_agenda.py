"""The owner's agenda (wi-brain-life-agenda, spec-brain-career-life 5.6): brain today and brain agenda --week, the
cockpit's Agenda tab and the project selector's counts, and LIFE-3: an agent's session, its SessionStart hooks
included, is told nothing of the personal sphere. Fictitious names only."""

import io
import json
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from brain import (agenda, agendatab, cli, cockpit, detail, projects, resume, scopes, stacks, tasks, typologies,
                   workspace)

DAY = date(2026, 12, 9)   # a Wednesday
LIFE = {"typologies": ["life"]}
SCHEMA = ("node_types: [WorkItem, Milestone]\nedge_types: [depends_on, part_of]\n"
          "statuses: [todo, doing, blocked, done, dropped, pending, reached]\n")


def _item(nid, status="todo", type_="WorkItem", **props):
    return {"id": nid, "type": type_, "status": status, "title": f"Title of {nid}", "props": props}


def _rows(*nodes, edges=(), days=1, lifecycle=LIFE):
    st = resume.Store({n["id"]: n for n in nodes}, list(edges))
    return agenda.rows(st, typologies.engine(), lifecycle, DAY, days, timezone.utc)


def _placed(*nodes, **kw):
    return {r["id"]: r["bucket"] for r in _rows(*nodes, **kw)[0]}


# --- where a task goes ---------------------------------------------------------------------------------------------

def test_each_task_is_placed_once_by_the_first_rule_that_holds():
    nodes = [_item("late", due="2026-12-05", scheduled="2026-12-09"), _item("due", due="2026-12-09", waiting_for="Bob"),
             _item("plan", scheduled="2026-12-09", due="2026-12-20"), _item("missed", scheduled="2026-12-07"),
             _item("call", waiting_for="the plumber"), _item("stuck", "blocked"), _item("behind"), _item("free"),
             _item("future", scheduled="2026-12-12"), _item("starts", start="2026-12-10"),
             _item("begun", start="2026-12-09"), _item("soon", due="2026-12-11")]
    edges = [{"from": "behind", "to": "free", "type": "depends_on"}]
    assert _placed(*nodes, edges=edges) == {
        "late": "overdue", "due": "due", "missed": "scheduled", "plan": "scheduled", "call": "waiting",
        "stuck": "held", "behind": "held", "free": "next", "begun": "next", "soon": "next", "future": "later",
        "starts": "later"}
    week = _placed(*nodes, edges=edges, days=agenda.WEEK)
    assert (week["soon"], week["future"], week["starts"], week["late"]) == ("due", "scheduled", "next", "overdue")
    assert _placed(_item("edge", due="2026-12-15"), _item("after", due="2026-12-16"), days=agenda.WEEK) == {
        "edge": "due", "after": "next"}


def test_only_the_owners_open_tasks_are_on_it():
    nodes = [_item("code", typology="software", due="2026-12-01"), _item("done", "done", due="2026-12-01"),
             _item("dropped", "dropped"), _item("mine", typology="life"),
             _item("recurs", typology="software", every="weekly", scheduled="2026-12-09")]
    assert _placed(*nodes, lifecycle={"typologies": ["software"]}) == {"mine": "next", "recurs": "scheduled"}
    stones = [_item("ms-far", "pending", "Milestone", due="2027-03-01"),
              _item("ms-now", "pending", "Milestone", due=DAY),
              _item("ms-open", "pending", "Milestone"), _item("ms-past", "reached", "Milestone", due="2026-12-01")]
    assert _placed(*stones) == {"ms-far": "later", "ms-now": "due"}   # no action: by its dates only


def test_the_order_and_what_a_row_holds():
    found, unread = _rows(_item("b", area="house", priority="P2"), _item("a", area="house"), _item("n", priority="P0"),
                          _item("c", area="garden", context="@phone, @home"), _item("odd", due="next friday"),
                          _item("l2", due="2026-12-08"), _item("l1", due="2026-12-02", every="monthly"))
    assert [r["id"] for r in found] == ["l1", "l2", "c", "b", "a", "n", "odd"]   # by day, then by area, none last
    assert unread == ["odd"]
    first, third = found[0], found[2]
    assert (first["late_days"], first["day"], first["every"]) == (7, "2026-12-02", "monthly")
    assert third["context"] == ["@phone", "@home"] and third["day"] == ""


def test_a_due_with_a_time_falls_on_the_readers_day():
    paris = timezone(timedelta(hours=1))
    late = datetime(2026, 12, 9, 23, 30, tzinfo=timezone.utc)
    assert agenda.local_day("2026-12-09T23:30Z", paris) == agenda.local_day(late, paris) == date(2026, 12, 10)
    assert agenda.local_day("2026-12-09T23:30Z", timezone.utc) == DAY == agenda.local_day(DAY, paris)
    assert agenda.local_day("2026-12-09T25:00Z") == agenda.local_day("2026-12-09T10:00:60Z") == DAY   # its day
    assert agenda.local_day("2026-13-09T10:00Z") is None and agenda.local_day("soon") is None


def test_today_is_the_engines_clock(monkeypatch):
    monkeypatch.setattr(agenda.faults, "now", lambda: datetime(2026, 12, 9, 12, tzinfo=timezone.utc))
    assert agenda.today() == DAY


# --- a brain of several spheres ------------------------------------------------------------------------------------

def _store(root, *lines):
    s = root / "notes" / "graph"
    (s / "nodes").mkdir(parents=True)
    (s / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (s / "edges.yaml").write_text("[]\n", encoding="utf-8")
    (s / "nodes" / "work.yaml").write_text("".join(f"- {{{x}}}\n" for x in lines), encoding="utf-8")
    return s


def _task(nid, title, props=""):
    return f"id: {nid}, type: WorkItem, status: todo, title: {title}, props: {{{props}}}"


@pytest.fixture
def brain(tmp_path, monkeypatch):
    """lab (under the sphere pro; the working folder), garden and purse (under personal, purse through a confidential
    folder), and a project this machine lacks; the day is DAY."""
    _store(tmp_path / "lab", _task("wi-lab", "Order the glassware", "typology: life, due: 2026-12-09, area: supplies"))
    _store(tmp_path / "garden", _task("wi-prune", "Prune the roses", "due: 2026-12-01, area: outside"),
           _task("wi-seeds", "Buy seeds", "due: 2026-12-09"), _task("wi-shed", "Paint the shed", "area: outside"),
           _task("wi-fence", "Fix the fence", "scheduled: 2026-12-12"),
           _task("wi-quote", "The quote", "waiting_for: Bob"))
    _store(tmp_path / "purse", _task("wi-bill", "Pay the invented bill", "due: 2026-12-10"))
    lab = tmp_path / "lab"
    (lab / "config.json").write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"}}), encoding="utf-8")
    (lab / "projects.yaml").write_text(
        "lab: {root: ., parent: pro, lifecycle: {typologies: [software]}}\n"
        "garden: {root: ../garden, parent: personal, lifecycle: {typologies: [life]}}\n"
        "purse: {root: ../purse, parent: drawer, lifecycle: {typologies: [life]}}\n"
        "away: {root: ../away, parent: pro}\n", encoding="utf-8")
    (lab / "scopes.yaml").write_text(
        "v: 1\nscopes:\n  pro: {type: sphere, title: Work}\n  personal: {type: sphere, title: Personal}\n"
        "  drawer: {parent: personal, classes: {floor: confidential}, title: The bottom drawer, type: folder}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(lab / "config.json"))
    monkeypatch.setenv("BRAIN_PROJECTS", str(lab / "projects.yaml"))
    monkeypatch.setattr(agenda, "today", lambda: DAY)
    monkeypatch.chdir(lab)
    return tmp_path


def _run(capsys, *argv):
    capsys.readouterr()
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def test_brain_today_prints_the_folders_project(brain, capsys):
    code, out, err = _run(capsys, "today")
    assert code == 0 and err == ""
    assert out.splitlines() == ["agenda 2026-12-09: 1 due", "", "pro / lab: 1 due", "  due:",
                                "    2026-12-09  --  wi-lab: [supplies] Order the glassware"]


def test_brain_today_in_the_owners_terminal_shows_every_sphere(brain, capsys):
    code, out, err = _run(capsys, "today", "--all")
    assert code == 0 and err == ""
    assert out.splitlines() == [
        "agenda 2026-12-09: 1 overdue, 2 due, 2 next action(s)", "", "pro / lab: 1 due", "  due:",
        "    2026-12-09  --  wi-lab: [supplies] Order the glassware", "",
        "personal / garden: 1 overdue, 1 due, 1 next action(s)", "  overdue:",
        "    2026-12-01  --  wi-prune: [outside] Prune the roses (8 d late)", "  due:",
        "    2026-12-09  --  wi-seeds: Buy seeds", "  next actions:", "    outside:",
        "      --  wi-shed: Paint the shed", "  not listed: 1 waiting on someone, 1 later", "",
        "personal / purse: 1 next action(s)", "  next actions:", "    (no area):",
        "      --  wi-bill: Pay the invented bill (due 2026-12-10)", "", "not on this machine: away"]
    code, out, _ = _run(capsys, "today", "--scope", "personal", "--json")
    doc = json.loads(out)
    assert code == 0 and (doc["v"], doc["days"], doc["left_out"]) == (1, 1, 0)
    assert {(p["project"], p["sphere"]) for p in doc["projects"]} == {("garden", "personal"), ("purse", "personal")}


def test_brain_agenda_week_looks_seven_days_ahead(brain, capsys):
    code, out, _ = _run(capsys, "agenda", "--week", "--scope", "personal")
    assert code == 0 and out.startswith("agenda 2026-12-09 to 2026-12-15: 1 overdue, 2 due, 1 scheduled, 1 next")
    assert "    2026-12-12  --  wi-fence: Fix the fence" in out and "2026-12-10  --  wi-bill" in out
    assert _run(capsys, "agenda", "--project", "garden")[1] == _run(capsys, "today", "--project", "garden")[1]


def test_a_broken_store_is_said_and_hides_no_other(brain, capsys):
    (brain / "garden" / "notes" / "graph" / "nodes" / "work.yaml").write_text("- {id: [\n", encoding="utf-8")
    code, out, _ = _run(capsys, "today", "--all")
    assert code == 0 and "wi-lab" in out and "wi-bill" in out
    assert next(x for x in out.splitlines() if x.startswith("personal / garden: ")).split(": ")[1].endswith("Error")


def test_a_catalogue_that_cannot_be_read_is_an_error(brain, capsys, monkeypatch):
    def broken(cfg):
        raise typologies.CatalogError("typologies.yaml: broken")
    monkeypatch.setattr(typologies, "load", broken)
    code, out, err = _run(capsys, "today")
    assert code == 1 and out == "" and "typologies.yaml: broken" in err


# --- LIFE-3: an agent's session ------------------------------------------------------------------------------------

PRIVATE = ("garden", "purse", "roses", "seeds", "bill", "wi-prune", "drawer")


def test_an_agents_session_is_told_nothing_of_the_personal_sphere(brain, capsys, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    for argv in (("today", "--all"), ("agenda", "--week", "--all", "--json"), ("today", "--scope", "global")):
        code, out, err = _run(capsys, *argv)
        assert code == 0 and "wi-lab" in out
        assert "2 project(s) of the personal sphere left out" in err
        assert not any(word in out + err for word in PRIVATE)
    for argv in (("today", "--project", "garden"), ("agenda", "--scope", "personal"), ("today", "--scope", "drawer")):
        code, out, err = _run(capsys, *argv)
        assert code == 2 and out == "" and "Ada's, in their own terminal" in err
        assert not any(word in err for word in ("roses", "seeds", "bill"))


def test_a_session_of_a_personal_project_reads_its_own_and_no_sibling(brain, capsys, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.chdir(brain / "garden")
    code, out, err = _run(capsys, "today", "--project", "garden")
    assert code == 0 and "wi-prune" in out and err == ""
    code, out, err = _run(capsys, "today", "--scope", "personal")
    assert code == 0 and "wi-prune" in out and "bill" not in out + err and "1 project(s)" in err


def test_a_project_whose_place_is_unknown_is_left_out_of_a_session(brain, monkeypatch):
    lab = brain / "lab"
    (lab / "scopes.yaml").unlink()   # every parent unknown: fail closed
    monkeypatch.setenv("CLAUDECODE", "1")
    assert agenda.unseen(lab).names == {"garden", "purse", "away"}   # lab is the session's own
    monkeypatch.delenv("CLAUDECODE")
    assert agenda.unseen(lab) is scopes.NO_SPHERE


def _context(capsys):
    out = capsys.readouterr().out
    return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""


def test_the_workspace_hook_shows_the_sessions_own_project_only(brain, capsys):
    payload = io.BytesIO(json.dumps({"cwd": str(brain / "lab")}).encode())
    assert workspace.hook_main(["SessionStart"], payload) == 0
    text = _context(capsys)
    assert text.startswith("workspace: lab") and not any(word in text for word in (*PRIVATE, "personal"))


def test_the_health_hook_names_no_stack_of_the_personal_sphere(brain, capsys, monkeypatch):
    reg = brain / "lab" / "projects.yaml"
    stack = "stacks: {{{0}: {{start: [{0}], health: {{cmd: [{0}]}}, watch: true}}}}"
    reg.write_text(reg.read_text(encoding="utf-8").replace("lab: {", "lab: {" + stack.format("bench") + ", ")
                   .replace("garden: {", "garden: {" + stack.format("sprinkler") + ", "), encoding="utf-8")
    monkeypatch.setattr(stacks, "check", lambda s, *a: "no answer")

    def said(folder):
        payload = io.BytesIO(json.dumps({"cwd": str(brain / folder)}).encode())
        assert stacks.hook_main(["SessionStart"], payload) == 0
        return _context(capsys)
    assert "- bench (lab): no answer" in said("lab")
    assert "sprinkler" not in said("lab") and "garden" not in said("lab")
    assert "1 watched stack(s) down. `brain up bench` starts" in said("lab")
    assert "1 watched stack(s) of the personal sphere down (brain health, in the owner's terminal" in said("lab")
    assert "of the personal sphere" not in said("garden")
    monkeypatch.setattr(stacks, "check", lambda s, *a: "no answer" if s.name == "sprinkler" else "")
    assert said("lab").strip().endswith("says which).") and "brain up" not in said("lab")   # the alarm alone
    monkeypatch.setattr(stacks, "check", lambda s, *a: "no answer")
    assert "- sprinkler (garden): no answer" in said("garden")   # its own project's


# --- the cockpit ---------------------------------------------------------------------------------------------------

def _cockpit(brain, *names):
    lab = brain / "lab"
    reg = projects.load(lab)
    return cockpit.Cockpit([reg[n] for n in names or reg], every=not names, root=lab)


def test_the_agenda_tab_lists_the_tasks_by_sphere_and_a_filter_hides_no_count(brain):
    cp = _cockpit(brain)
    assert "agenda" in cp.refresh()
    snap = cp.snapshot()
    panel = snap["panels"]["agenda"]
    rows = cockpit.shown("agenda", panel, {})
    assert [r["id"] for r in rows] == ["wi-prune", "wi-lab", "wi-seeds", "wi-shed", "wi-bill"]
    assert cockpit.cells("agenda", rows[0]) == ("overdue", "personal", "garden", "2026-12-01 (8 d late)", "-", "outside",
                                                "Prune the roses", "wi-prune")
    assert cockpit.choices("agenda", "sphere", panel) == ("all", "personal", "pro")
    assert [r["id"] for r in cockpit.shown("agenda", panel, {"sphere": "pro"})] == ["wi-lab"]
    assert [r["id"] for r in cockpit.shown("agenda", panel, {"bucket": "waiting"})] == ["wi-quote"]
    assert [r["id"] for r in cockpit.shown("agenda", panel, {"bucket": "all"}, "fence")] == ["wi-fence"]
    head = cockpit.heading("agenda", panel)
    assert head.startswith("Agenda (1 overdue, 2 due, 2 next action(s), 1 waiting on someone, 1 later)")
    assert head.endswith("pro: 1 due, personal: 2 due")
    text = cockpit.render(snap, views={"agenda": {"sphere": "pro"}}, tab="agenda")
    assert any("wi-lab" in x for x in text) and not any("wi-prune" in x for x in text)
    assert any(x.startswith(head) for x in text)   # the hidden sphere still counted
    assert cockpit.tab_label("agenda", snap) == "T Agenda 3"
    card = next(c for c in cockpit.cards(snap) if c["tab"] == "agenda")
    assert card["title"] == "T Agenda · 3 due" and card["lines"][0] == "overdue: Prune the roses"
    assert card["lines"][-1] == "2 next action(s), 1 waiting on someone"


def test_the_selector_counts_the_tasks_due_and_global_every_sphere(brain):
    cp = _cockpit(brain, "lab")
    cp.refresh()
    assert cp.snapshot()["due"] == {"lab": 1}   # the others at a tick of their own: the panels are drawn first
    assert cockpit.scope_choices(cp.choices, cp.due)[0][0] == "global: every project"   # not all counted: no total
    cp.refresh()   # the graphs of the scope are read apart from it: a probe or a new scope
    assert cp.snapshot()["due"] == {"lab": 1, "garden": 2, "purse": 0}
    labels = [label for label, _, _ in cockpit.scope_choices(cp.choices, cp.due)]
    assert labels == ["global: every project · 3 due", "lab · 1 due", "garden · 2 due", "purse",
                      "away (not on this machine)"]
    work = brain / "garden" / "notes" / "graph" / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8").replace("due: 2026-12-01", "due: 2027-12-01"), encoding="utf-8")
    cp._read_due(probe=True)
    assert cp.due["garden"] == 1
    assert cockpit.scope_choices({"x": None})[0][0] == "global: every project"


def test_the_agenda_is_read_again_when_the_day_changes(brain, monkeypatch):
    cp = _cockpit(brain, "garden")
    cp.refresh()
    cp.refresh()
    assert cp.refresh() == set()
    monkeypatch.setattr(agenda, "today", lambda: DAY + timedelta(days=3))
    assert cp.refresh() == {"agenda", "ideas"}
    buckets = {r["id"]: r["bucket"] for r in cockpit.entries("agenda", cp.snapshot()["panels"]["agenda"])}
    assert buckets["wi-seeds"] == "overdue" and buckets["wi-fence"] == "scheduled"
    cp.refresh()
    assert cp.due["purse"] == 1   # out of the scope: counted again for the new day


def test_a_failed_agenda_read_keeps_the_last_content_and_the_other_panels(brain, monkeypatch):
    cp = _cockpit(brain, "garden")
    cp.refresh()
    before = cp.snapshot()["panels"]["agenda"]
    real = agenda.collect

    def fails(*a, **kw):
        raise OSError("gone")
    monkeypatch.setattr(agenda, "collect", fails)
    monkeypatch.setattr(agenda, "today", lambda: DAY + timedelta(days=1))
    assert "agenda" in cp.refresh()
    snap = cp.snapshot()
    assert snap["errors"] == {"agenda": snap["errors"]["agenda"]} and "gone" in snap["errors"]["agenda"]["error"]
    assert snap["panels"]["agenda"] == before
    monkeypatch.setattr(agenda, "collect", real)
    assert "agenda" in cp.refresh() and cp.snapshot()["errors"] == {}


def test_the_agenda_tab_of_an_agents_session_holds_no_personal_task(brain, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    cp = _cockpit(brain)
    cp.refresh()
    cp.refresh()
    assert [p["project"] for p in cp.snapshot()["panels"]["agenda"]["projects"]] == ["lab", "away"]
    assert cp.due == {"lab": 1}
    assert [x[0] for x in cockpit.scope_choices(cp.choices, cp.due, 2)][:3] == ["global: every project · 1+ due",
                                                                               "lab · 1 due", "garden"]


def test_a_count_that_cannot_be_read_is_said_and_never_raises(brain, monkeypatch):
    (brain / "purse" / "notes" / "graph" / "nodes" / "work.yaml").write_text("- {id: [\n", encoding="utf-8")
    cp = _cockpit(brain, "lab")
    cp._read_due(probe=True)
    assert cp.due == {"lab": 1, "garden": 2} and cp.uncounted == {"purse"}
    assert cockpit.scope_choices(cp.choices, cp.due, 1)[0][0] == "global: every project · 3+ due"
    assert cockpit.scope_choices({"lab": cp.choices["lab"]}, {}, 1)[0][0] == "global: every project · 0+ due"

    def broken(cfg):
        raise typologies.CatalogError("x")
    real = typologies.load
    monkeypatch.setattr(typologies, "load", broken)
    cp._read_due(probe=True)
    assert cp.due == {"lab": 1, "garden": 2} and cp.uncounted == {"purse"} and cp.due_owed   # kept, tried again
    monkeypatch.setattr(typologies, "load", real)
    cp._read_due(probe=False)
    assert not cp.due_owed


def test_a_tasks_detail_is_its_item(brain):
    cp = _cockpit(brain)
    cp.refresh()
    row = next(r for r in cockpit.entries("agenda", cp.snapshot()["panels"]["agenda"]) if r["id"] == "wi-fence")
    d = detail.of("agenda", row, cp)
    assert d["title"] == "Fix the fence" and any("scheduled: 2026-12-12" in x for _, ls in d["sections"] for x in ls)
    panels = cp.snapshot()["panels"]
    assert detail.find({"agenda": panels["agenda"]}, "wi-quote")[0] == "agenda"   # no other panel holds it
    assert detail.find(panels, "wi-quote")[0] == "frontier"   # the frontier's row first: it says why it can start


def test_an_empty_agenda_says_why(brain):
    cp = _cockpit(brain, "lab")
    (brain / "lab" / "notes" / "graph" / "nodes" / "work.yaml").write_text("[]\n", encoding="utf-8")
    cp.refresh()
    snap = cp.snapshot()
    assert cockpit.why_empty("agenda", snap, {}) == "No open task of Ada's in lab (brain task add writes one)"
    assert cockpit.heading("agenda", snap["panels"]["agenda"]) == "Agenda (no task)"
    assert agendatab.heading(None, "Agenda") == "Agenda: not read yet" and agendatab.card(None) == []


def test_a_projects_sphere_is_the_top_node_above_it(brain):
    tree = scopes.load(brain / "lab")
    assert [agenda.sphere_of(tree, n) for n in ("lab", "purse")] == ["pro", "personal"]
    assert agenda.sphere_of(scopes.Tree(nodes={"solo": scopes.Node("solo", "project", "project")}), "solo") == "global"
    assert set(tasks.OPEN) == {"todo", "doing", "blocked"}


# --- what a review found (each test fails on the code it was written against) ---------------------------------------

def _write(brain, name, *lines, edges=""):
    s = brain / name / "notes" / "graph"
    (s / "nodes" / "work.yaml").write_text("".join(f"- {{{x}}}\n" for x in lines) or "[]\n", encoding="utf-8")
    if edges:
        (s / "edges.yaml").write_text(edges, encoding="utf-8")


def _registry(brain, old, new):
    reg = brain / "lab" / "projects.yaml"
    text = reg.read_text(encoding="utf-8")
    assert old in text
    reg.write_text(text.replace(old, new), encoding="utf-8")


def _project(doc, name):
    return next(p for p in doc["projects"] if p["project"] == name)


def test_a_prerequisite_done_in_another_projects_store_holds_nothing(brain, capsys, monkeypatch):
    done = "id: wi-measured, type: WorkItem, status: done, title: Measured, props: {typology: life}"
    _write(brain, "garden", done)
    _write(brain, "lab", _task("wi-order", "Order", "typology: life"),
           edges="- {from: wi-order, to: wi-measured, type: depends_on}\n")

    def bucket():
        return json.loads(_run(capsys, "today", "--json")[1])["projects"][0]["rows"][0]["bucket"]
    assert bucket() == "next"
    monkeypatch.setenv("CLAUDECODE", "1")   # an agent's session is not told that the personal item is done
    assert bucket() == "held"
    monkeypatch.delenv("CLAUDECODE")
    _write(brain, "garden", done.replace("status: done", "status: todo"))
    assert bucket() == "held"


def test_a_task_in_progress_is_a_next_action_whatever_it_waits_on():
    edges = [{"from": "going", "to": "free", "type": "depends_on"}, {"from": "asked", "to": "free", "type": "depends_on"}]
    assert _placed(_item("going", "doing"), _item("asked"), _item("free"), edges=edges) == {
        "going": "next", "asked": "held", "free": "next"}


def test_the_calendars_last_day_hides_no_other_task():
    # a « never » that is a valid date: it was an error of the whole project
    paris, edge = timezone(timedelta(hours=1)), datetime(9999, 12, 31, 23, 59, tzinfo=timezone.utc)
    assert agenda.local_day("9999-12-31T23:59Z", paris) == agenda.local_day(edge, paris) == date(9999, 12, 31)
    behind = timezone(timedelta(hours=-1))
    assert agenda.local_day("0001-01-01T00:00Z", behind) == date(1, 1, 1)


def test_a_date_outside_the_grammar_is_named_and_goes_by_its_day(brain, capsys):
    found, unread = _rows(_item("naive", due="2026-12-09T09:00"), _item("words", due="2026-12-09 or so"),
                          _item("timed", scheduled="2026-12-09T09:00Z"), _item("odd", due="next friday"),
                          _item("fine", due="2026-12-09T09:00Z"))
    assert {r["id"]: r["bucket"] for r in found} == {"naive": "due", "words": "due", "timed": "scheduled",
                                                     "odd": "next", "fine": "due"}
    assert unread == ["naive", "odd", "timed", "words"]
    _write(brain, "lab", _task("wi-odd", "Odd", "typology: life, due: next friday"))
    assert "  dates not read (docs/formats.md, « Task fields »): wi-odd" in _run(capsys, "today")[1].splitlines()
    cp = _cockpit(brain, "lab")
    cp.refresh()
    assert cockpit.heading("agenda", cp.snapshot()["panels"]["agenda"]).endswith(" · dates not read: wi-odd")


def test_a_milestone_whose_only_date_is_not_read_is_still_said(brain, capsys):
    _write(brain, "garden", "id: ms-odd, type: Milestone, status: pending, title: Odd, props: {due: someday}")
    out = _run(capsys, "today", "--all")[1]
    assert "personal / garden: " in out and "ms-odd" in out


def test_a_personal_store_another_project_lists_is_left_out_of_a_session(brain, capsys, monkeypatch):
    _registry(brain, "lab: {root: .,", "lab: {root: ., stores: [notes/graph, ../garden/notes/graph],")
    _write(brain, "garden", _task("wi-prune", "Prune the roses", "typology: life, due: 2026-12-01"))
    assert "roses" in _run(capsys, "today")[1]   # the owner's terminal: every store
    monkeypatch.setenv("CLAUDECODE", "1")
    code, out, _ = _run(capsys, "today")
    assert code == 0 and "wi-lab" in out and not any(w in out for w in PRIVATE)
    assert "  1 store(s) of the personal sphere left out" in out.splitlines()
    cp = _cockpit(brain, "lab")
    cp.refresh(), cp.refresh()
    snap = cp.snapshot()
    assert [r["id"] for r in cockpit.entries("agenda", snap["panels"]["agenda"])] == ["wi-lab"]
    assert snap["due"] == {"lab": 1}
    cp._read_due(probe=True)
    assert cp.due == {"lab": 1}
    monkeypatch.chdir(brain / "garden")   # a session of the garden reads its own store
    assert "roses" in _run(capsys, "today", "--project", "garden")[1]


def test_a_mistyped_name_tells_a_session_no_personal_one(brain, capsys, monkeypatch):
    def error(*argv):
        with pytest.raises(SystemExit) as exc:
            cli.main(list(argv))
        return str(exc.value)
    assert "known: lab, garden, purse, away" in error("today", "--project", "labb")
    assert "garden" in error("today", "--scope", "labb")
    monkeypatch.setenv("CLAUDECODE", "1")
    assert "known: lab, away, 2 of the personal sphere)" in error("today", "--project", "labb")
    said = error("agenda", "--scope", "labb")
    assert "known: away, lab, pro, 4 of the personal sphere)" in said and not any(w in said for w in PRIVATE)
    monkeypatch.setattr(scopes, "load", lambda *a, **k: (_ for _ in ()).throw(OSError("gone")))
    assert "known: 4 of the personal sphere)" in error("today", "--project", "labb")   # no tree: no name


def test_the_health_hook_keeps_the_alarm_of_a_personal_pass_without_its_name(brain, capsys, monkeypatch):
    from brain import schedule
    monkeypatch.setattr(schedule, "hook_line", lambda reg: "SILENT: garden-alerts" if "garden" in reg else "")

    def said(folder):
        payload = io.BytesIO(json.dumps({"cwd": str(brain / folder)}).encode())
        assert stacks.hook_main(["SessionStart"], payload) == 0
        return _context(capsys)
    assert "The alerts pass is silent on this machine (brain schedule list" in said("lab")
    assert "garden" not in said("lab") and "SILENT: garden-alerts" in said("garden")
    monkeypatch.setattr(schedule, "hook_line", lambda reg: "SILENT: lab-alerts" if "lab" in reg else "")
    assert "SILENT: lab-alerts" in said("lab")


def test_a_sessions_cockpit_says_how_many_are_left_out_and_names_none(brain, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    cp = _cockpit(brain)
    cp.refresh(), cp.refresh()
    snap = cp.snapshot()
    assert snap["due"] == {"lab": 1} and snap["uncounted"] == 2   # never a name, nor a mark on one
    head = cockpit.heading("agenda", snap["panels"]["agenda"])
    assert head == "Agenda (1 due) · 2 project(s) of the personal sphere left out"
    cp = _cockpit(brain, "garden")
    cp.refresh()
    assert cockpit.why_empty("agenda", cp.snapshot(), {}) == "1 project(s) of the personal sphere left out"


def test_a_broken_store_leaves_the_other_projects_on_the_tab(brain, monkeypatch):
    cp = _cockpit(brain)
    cp.refresh()
    work = brain / "garden" / "notes" / "graph" / "nodes" / "work.yaml"
    good = work.read_text(encoding="utf-8")
    work.write_text("- {id: [\n", encoding="utf-8")
    reads, real = [], agenda.collect
    monkeypatch.setattr(agenda, "collect", lambda *a, **k: reads.append(1) or real(*a, **k))
    assert "agenda" in cp.refresh()
    snap = cp.snapshot()
    assert "agenda" not in snap["errors"] and "frontier" in snap["errors"]
    assert [r["id"] for r in cockpit.entries("agenda", snap["panels"]["agenda"])] == ["wi-lab", "wi-bill"]
    assert cockpit.heading("agenda", snap["panels"]["agenda"]).endswith(" · not read: garden")
    cp.refresh(), cp.refresh()
    assert len(reads) == 1   # once for these files, though the other panels try again at each tick
    assert "garden" not in cp.due and cp.snapshot()["uncounted"] == 1
    assert cockpit.scope_choices(cp.choices, cp.due, 1)[0][0] == "global: every project · 1+ due"
    monkeypatch.setattr(agenda, "today", lambda: DAY + timedelta(days=1))   # the day goes on for the others
    cp.refresh()
    assert {r["id"]: r["bucket"] for r in cockpit.entries("agenda", cp.snapshot()["panels"]["agenda"])} == {
        "wi-lab": "overdue", "wi-bill": "due"}
    work.write_text(good, encoding="utf-8")
    assert "agenda" in cp.refresh() and cp.snapshot()["uncounted"] == 0 and cp.due["garden"] == 2


def test_a_first_read_that_fails_on_a_new_day_still_counts_every_project(brain, monkeypatch):
    cp = _cockpit(brain, "garden")
    cp.refresh(), cp.refresh(), cp.refresh()
    assert cp.due["purse"] == 0
    real = agenda.collect
    monkeypatch.setattr(agenda, "today", lambda: DAY + timedelta(days=1))
    monkeypatch.setattr(agenda, "collect", lambda *a, **k: 1 / 0)
    cp.refresh()
    monkeypatch.setattr(agenda, "collect", real)
    cp.refresh(), cp.refresh()
    assert cp.due["purse"] == 1


def test_an_id_two_stores_of_a_project_hold_counts_once(brain):
    _store(brain / "garden" / "more", _task("wi-seeds", "Buy seeds", "due: 2026-12-09").replace("todo", "done"))
    _registry(brain, "garden: {root: ../garden,", "garden: {root: ../garden, stores: [notes/graph, more/notes/graph],")
    cp = _cockpit(brain, "garden")
    cp.refresh()
    assert cp.due["garden"] == 1   # done in the later store, which wins: as the panels read them
    cp._read_due(probe=True)
    assert cp.due["garden"] == 1


def test_a_milestones_detail_opens_its_items(brain):
    _write(brain, "garden", "id: ms-party, type: Milestone, status: pending, title: Party, props: {due: 2026-12-09}",
           _task("wi-cake", "Bake the cake"), edges="- {from: wi-cake, to: ms-party, type: part_of}\n")
    cp = _cockpit(brain, "garden")
    cp.refresh()
    row = next(r for r in cockpit.entries("agenda", cp.snapshot()["panels"]["agenda"]) if r["id"] == "ms-party")
    d = detail.of("agenda", row, cp)
    assert d["panel"] == "milestones" and [(x["id"], x["project"]) for x in d["links"]] == [("wi-cake", "garden")]


def test_the_card_opens_the_tab_whatever_the_owners_filters(brain):
    cp = _cockpit(brain)
    cp.refresh()
    card = next(c for c in cockpit.cards(cp.snapshot()) if c["tab"] == "agenda")
    assert card["filters"] == {"agenda": {"bucket": "listed", "sphere": "all"}}


def test_it_writes_nothing(brain, capsys):
    def tree():
        return {f: f.read_bytes() for p in ("lab", "garden", "purse") for f in (brain / p).rglob("*") if f.is_file()}
    before = tree()
    _run(capsys, "today", "--all")
    _run(capsys, "agenda", "--week", "--all", "--json")
    cp = _cockpit(brain)
    cp.refresh(), cp.refresh()
    assert tree() == before


# --- the second review ---

def test_a_project_keeps_its_own_store_when_a_personal_one_lists_it(brain, capsys, monkeypatch):
    _registry(brain, "garden: {root: ../garden,",
              "garden: {root: ../garden, stores: [notes/graph, ../lab/notes/graph, ../purse/notes/graph],")
    monkeypatch.setenv("CLAUDECODE", "1")
    out = _run(capsys, "today")[1]
    assert "wi-lab" in out and "left out" not in out
    cp = _cockpit(brain, "lab")
    cp.refresh()
    assert cp.due == {"lab": 1}
    monkeypatch.chdir(brain / "garden")   # the garden's session: its store and the lab's, not the purse's
    out = _run(capsys, "today", "--project", "garden")[1]
    assert "roses" in out and "wi-bill" not in out and "  1 store(s) of the personal sphere left out" in out


def test_a_store_a_personal_project_lists_first_is_its_own_wherever_it_lies(brain, capsys, monkeypatch):
    kept = brain / "lab" / "kept" / "notes" / "graph"
    _store(brain / "lab" / "kept", _task("wi-kept", "Kept elsewhere", "typology: life, due: 2026-12-09"))
    _registry(brain, "garden: {root: ../garden,", "garden: {root: ../garden, stores: [../lab/kept/notes/graph],")
    _registry(brain, "lab: {root: .,", "lab: {root: ., stores: [notes/graph, kept/notes/graph],")
    monkeypatch.setenv("CLAUDECODE", "1")
    assert agenda.unseen(brain / "lab").holds(kept)
    out = _run(capsys, "today")[1]
    assert "wi-lab" in out and "wi-kept" not in out


def test_a_linked_worktree_shows_a_session_no_personal_store(brain, capsys, monkeypatch):
    import subprocess
    me, wt = brain / "me", brain / "wt"
    _store(me, _task("wi-lab", "Order the glassware", "typology: life, due: 2026-12-09"))
    _store(me / "garden", _task("wi-prune", "Prune the roses", "typology: life, due: 2026-12-01"))
    (me / "config.json").write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"}}), encoding="utf-8")
    (me / "scopes.yaml").write_text((brain / "lab" / "scopes.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    (me / "projects.yaml").write_text(
        "lab: {root: ., stores: [notes/graph, garden/notes/graph], parent: pro, lifecycle: {typologies: [software]}}\n"
        "garden: {root: garden, parent: personal, lifecycle: {typologies: [life]}}\n", encoding="utf-8")
    for argv in (["init", "-q"], ["add", "-A"], ["-c", "user.name=Ada", "-c", "user.email=ada@example.org",
                 "-c", "commit.gpgsign=false", "commit", "-q", "-m", "x"], ["worktree", "add", "-q", str(wt)]):
        subprocess.run(["git", "-C", str(me), *argv], check=True, capture_output=True, timeout=60)
    monkeypatch.setenv("BRAIN_CONFIG", str(me / "config.json"))
    monkeypatch.setenv("BRAIN_PROJECTS", str(me / "projects.yaml"))

    def read(root):
        monkeypatch.chdir(root)
        assert cli.main(["--root", str(root), "today"]) == 0
        return capsys.readouterr().out
    assert "roses" in read(wt)   # the owner's terminal
    monkeypatch.setenv("CLAUDECODE", "1")
    for root in (me, wt):
        out = read(root)
        assert "wi-lab" in out and "roses" not in out and "1 store(s) of the personal sphere left out" in out
        assert cli.main(["--root", str(root), "today", "--all"]) == 0   # the registry's paths: the main checkout's
        assert "roses" not in capsys.readouterr().out
    monkeypatch.chdir(wt / "garden")   # the project of the session is the nested one, as in the main checkout
    assert agenda.unseen(wt).names == frozenset() and stacks._told(wt / "garden")("garden")


def test_a_probe_reads_again_what_another_projects_item_holds(brain):
    item = "id: wi-measured, type: WorkItem, status: todo, title: Measured, props: {typology: life}"
    _write(brain, "garden", item)
    _write(brain, "lab", _task("wi-order", "Order", "typology: life"),
           edges="- {from: wi-order, to: wi-measured, type: depends_on}\n")
    cp = _cockpit(brain, "lab")
    cp.refresh()

    def bucket():
        return cp.snapshot()["panels"]["agenda"]["projects"][0]["rows"][0]["bucket"]
    assert bucket() == "held"
    _write(brain, "garden", item.replace("todo", "done"))
    assert "agenda" in cp.refresh(probe=True) and bucket() == "next"
    assert "agenda" not in cp.refresh(probe=True)   # the same tasks: nothing drawn again
    _write(brain, "lab", _task("wi-order", "Order", "typology: life"), _task("wi-first", "First", "typology: life"))
    cp.refresh()
    (brain / "lab" / "notes" / "graph" / "edges.yaml").write_text(
        "- {from: wi-order, to: wi-first, type: depends_on}\n", encoding="utf-8")
    cp.refresh()   # the edges alone changed
    assert {r["id"]: r["bucket"] for r in cp.snapshot()["panels"]["agenda"]["projects"][0]["rows"]} == {
        "wi-order": "held", "wi-first": "next"}


@pytest.mark.parametrize("scope", ["", "lab"])
def test_a_project_that_leaves_the_machine_takes_its_tasks_with_it(brain, scope):
    cp = _cockpit(brain, scope) if scope else _cockpit(brain)
    cp.refresh(), cp.refresh()
    assert cp.due == {"lab": 1, "garden": 2, "purse": 0}
    (brain / "garden").rename(brain / "moved")
    assert cockpit.scope_choices(cp.choices, cp.due)[0][0] == "global: every project · 1 due"   # at once
    cp.refresh(probe=True)
    ids = {r["id"] for r in cockpit.entries("agenda", cp.snapshot()["panels"]["agenda"])}
    assert not ids & {"wi-prune", "wi-seeds", "wi-shed"} and "garden" not in cp.due
    (brain / "moved").rename(brain / "garden")
    cp.refresh(), cp.refresh()   # back: counted again without waiting for a probe
    assert cp.due["garden"] == 2


def _stack(name, project, **more):
    return stacks.Stack(name=name, project=project, start=["true"], watch=True, **more)


def test_a_personal_stack_still_says_what_this_machines_profile_needs(monkeypatch):
    seen = []
    monkeypatch.setattr(stacks, "profile_off", lambda reg: seen.append(sorted(reg)) or {})
    monkeypatch.setattr(stacks, "check", lambda s, *a: "no answer")
    reg = {"db": _stack("db", "lab"), "app": _stack("app", "garden")}
    assert stacks.watched_down(reg, told=lambda name: name == "lab")[0] == "- db (lab): no answer"
    assert seen == [["app", "db"]]   # the whole registry


def test_the_health_hook_looks_for_the_sessions_project_once_and_only_when_needed(brain, monkeypatch):
    from brain import workspace
    runs, real = [], workspace.session_project
    monkeypatch.setattr(workspace, "session_project", lambda cwd: runs.append(cwd) or real(cwd))
    told = stacks._told(brain / "garden")
    assert told("lab") and told("away") and runs == []
    assert told("garden") and not told("purse") and len(runs) == 1


# --- the third review: whose store it is ---

MINE, THEIRS = "shown", "left out"


@pytest.mark.parametrize("lab, garden, store, want", [
    ("notes/graph", "../lab/notes/graph", "lab/notes/graph", MINE),                              # listed alone
    ("notes/graph", "../lab/notes/graph, notes/graph", "lab/notes/graph", MINE),                 # listed first
    ("notes/graph", "notes/graph, ../lab/notes/graph", "lab/notes/graph", MINE),
    ("../garden/kept/notes/graph", "notes/graph", "garden/kept/notes/graph", MINE),              # only lab lists it
    ("../shelf/notes/graph", "notes/graph, ../shelf/notes/graph", "shelf/notes/graph", MINE),    # under no root
    ("notes/graph", "notes/graph, ../lab/kept/notes/graph", "lab/kept/notes/graph", THEIRS),     # only garden does
    ("notes/graph, ../garden/notes/graph", "notes/graph", "garden/notes/graph", THEIRS),
    ("../garden/kept/notes/graph", "notes/graph, kept/notes/graph", "garden/kept/notes/graph", THEIRS),   # a doubt
    ("notes/graph, kept/notes/graph", "../lab/kept/notes/graph", "lab/kept/notes/graph", THEIRS),         # a doubt
])
def test_whose_store_it_is(brain, monkeypatch, lab, garden, store, want):
    _registry(brain, "lab: {root: .,", f"lab: {{root: ., stores: [{lab}],")
    _registry(brain, "garden: {root: ../garden,", f"garden: {{root: ../garden, stores: [{garden}],")
    monkeypatch.setenv("CLAUDECODE", "1")
    assert agenda._left_out(brain / store, agenda.unseen(brain / "lab")) == (want == THEIRS)


def test_a_new_kind_of_task_reaches_the_counts_at_the_next_probe(brain):
    _write(brain, "lab", _task("wi-dust", "Dust the shelves", "typology: chores, due: 2026-12-09"))
    cp = _cockpit(brain, "lab")
    cp.refresh(), cp.refresh()
    assert cp.due["lab"] == 0
    (brain / "lab" / "config.json").write_text(json.dumps(
        {"v": 1, "identity": {"owner": "Ada"}, "typologies": {"chores": {"parent": "life"}}}), encoding="utf-8")
    cp.refresh(probe=True)
    assert cp.due["lab"] == 1 and cockpit.heading("agenda", cp.snapshot()["panels"]["agenda"]) == "Agenda (1 due)"


# --- the merge train's review ---

def _tab_row(nid, **more):
    return {"id": nid, "title": nid, "type": "WorkItem", "status": "todo", "bucket": "due", "day": "2026-12-09",
            "late_days": 0, "priority": "P1", "area": "m", "context": [], "due": "", "scheduled": "", "start": "",
            "every": "", "waiting_for": "", "sphere": "m", "project": "m", **more}


@pytest.mark.parametrize("sort, rows", [
    ("when", [{"bucket": "overdue"}, {"bucket": "due"}, {"bucket": "next"}]),
    ("day", [{"day": "2026-12-01", "bucket": "later"}, {"day": "2026-12-02", "bucket": "overdue"},
             {"day": "", "bucket": "overdue"}]),
    ("sphere", [{"sphere": "a", "bucket": "next"}, {"sphere": "z", "bucket": "overdue"}]),
    ("area", [{"area": "a", "bucket": "next"}, {"area": "z", "bucket": "overdue"}, {"area": "", "bucket": "overdue"}]),
    ("priority", [{"priority": "P0", "bucket": "next"}, {"priority": "P3", "bucket": "due"},
                  {"priority": "soon", "bucket": "overdue"}]),
    ("project", [{"project": "a", "bucket": "next"}, {"project": "z", "bucket": "overdue"}]),
])
def test_each_sort_of_the_tab_leads_with_its_own_field(sort, rows):
    assert set(agendatab.SORTS) == set(agendatab.SORT_KEYS) == set(cockpit.SORTS["agenda"])
    want = [_tab_row(f"r{i}", **r) for i, r in enumerate(rows)]
    assert [r["id"] for r in sorted(reversed(want), key=agendatab.SORT_KEYS[sort])] == [r["id"] for r in want]
    same = [_tab_row("a"), _tab_row("b")]   # a tie: the order of the lists
    assert [r["id"] for r in sorted(reversed(same), key=agendatab.SORT_KEYS[sort])] == ["a", "b"]


def test_the_tabs_cells_styles_and_card():
    r = _tab_row("wi-x", title="The title", late_days=2, context=["@home", "@phone"], waiting_for="Bob",
                 every="weekly", due="d1", scheduled="d2", start="d3")
    named = dict(zip((*agendatab.COLUMNS, *agendatab.EXTRA_COLUMNS), agendatab.cells(r), strict=True))
    assert named == {"When": "due", "Sphere": "m", "Project": "m", "Day": "2026-12-09 (2 d late)", "P": "P1",
                     "Area": "m", "Title": "The title", "Id": "wi-x", "Context": "@home @phone", "Waiting for": "Bob",
                     "Every": "weekly", "Due": "d1", "Scheduled": "d2", "Start": "d3"}
    assert {b: agendatab.STYLES.get(b, "") for b in agenda.BUCKETS} == {
        "overdue": "bold red", "due": "yellow", "scheduled": "cyan", "next": "", "waiting": "dim", "held": "dim",
        "later": "dim"}
    many = [_tab_row(f"wi-{i}") for i in range(5)] + [_tab_row("wi-n", bucket="next")]
    assert agendatab.card({"projects": [{"rows": many}]}) == ["due: wi-0", "due: wi-1", "due: wi-2", "1 next action(s)"]


def test_a_milestone_planned_after_the_window_is_later():
    found, _ = _rows({"id": "ms", "type": "Milestone", "status": "pending", "title": "M",
                      "props": {"scheduled": "2026-12-20"}})
    assert [(r["id"], r["bucket"], r["day"]) for r in found] == [("ms", "later", "2026-12-20")]


def test_an_empty_waiting_for_waits_on_no_one_and_each_date_field_is_checked():
    found, unread = _rows(_item("free", waiting_for=""), _item("asked", waiting_for="Bob"),
                          *(_item(k, **{k: "someday"}) for k in ("due", "scheduled", "start")))
    assert {r["id"]: r["bucket"] for r in found if r["id"] in ("free", "asked")} == {"free": "next", "asked": "waiting"}
    assert unread == ["due", "scheduled", "start"]


def test_what_a_line_says_after_the_title():
    r = _tab_row("wi-x", bucket="scheduled", late_days=3, due="2026-12-12", every="weekly", context=["@home", "@phone"],
                 waiting_for="Bob", status="blocked")
    assert agenda._facts(r) == " (3 d late; due 2026-12-12; every: weekly; @home @phone; waits on Bob; blocked)"
    assert agenda._facts(_tab_row("wi-y", due="2026-12-09")) == ""   # its day already says it


def test_a_project_whose_only_store_is_left_out_is_still_said_among_others(brain, capsys, monkeypatch):
    (brain / "empty").mkdir()
    _registry(brain, "away: {root: ../away,", "empty: {root: ../empty, stores: [../garden/notes/graph], parent: pro}\n"
              "away: {root: ../away,")
    monkeypatch.setenv("CLAUDECODE", "1")
    out = _run(capsys, "today", "--all")[1].splitlines()
    at = out.index(f"pro / empty: {agenda.NOTHING}")
    assert out[at + 1] == "  1 store(s) of the personal sphere left out"


@pytest.mark.parametrize("stores", ["[]", "[notes/gone]"])
def test_a_project_with_no_graph_here_has_unknown_tasks_never_none(brain, capsys, stores):
    (brain / "hosted").mkdir()
    _registry(brain, "away: {root: ../away,", f"hosted: {{root: ../hosted, stores: {stores}, parent: pro}}\n"
              "away: {root: ../away,")
    out = _run(capsys, "today", "--project", "hosted")[1]
    assert f"pro / hosted: {agenda.NO_GRAPH}" in out and f"hosted: {agenda.NOTHING}" not in out
    out = _run(capsys, "today", "--all")[1].splitlines()
    assert out[-2:] == ["not on this machine: away", f"{agenda.NO_GRAPH}: hosted"]
    assert not any(x.startswith("pro / hosted") for x in out)   # on the last line alone
    cp = _cockpit(brain)
    cp.refresh(), cp.refresh()
    snap = cp.snapshot()
    assert "hosted" not in snap["due"] and snap["uncounted"] == 1
    assert cockpit.scope_choices(cp.choices, snap["due"], snap["uncounted"])[0][0] == "global: every project · 3+ due"
    head = cockpit.heading("agenda", snap["panels"]["agenda"])
    assert head.endswith(" · no graph here, tasks unknown: hosted") and "not read" not in head
    cp = _cockpit(brain, "lab")   # out of the scope: counted apart, the same
    cp.refresh(), cp.refresh()
    assert "hosted" not in cp.due and cp.uncounted == {"hosted"}


def test_a_project_that_lists_no_store_is_read_at_its_roots_own(brain, capsys):
    _registry(brain, "garden: {root: ../garden,", "garden: {root: ../garden, stores: [],")
    assert "roses" in _run(capsys, "today", "--project", "garden")[1]
    cp = _cockpit(brain, "garden")
    cp.refresh()
    assert cp.due["garden"] == 2
    cp._read_due(probe=True)
    assert cp.due["garden"] == 2 and "garden" not in cp.uncounted


def test_a_store_missing_beside_another_leaves_its_tasks_and_says_so(brain, capsys):
    _registry(brain, "garden: {root: ../garden,", "garden: {root: ../garden, stores: [notes/graph, notes/gone],")
    out = _run(capsys, "today", "--project", "garden")[1]
    assert "roses" in out and "  no graph to read at notes/gone: its tasks are unknown" in out.splitlines()
    cp = _cockpit(brain, "garden")
    cp.refresh()
    assert cp.due["garden"] == 2 and cp.partial == {"garden"} and cp.uncounted == set()
    assert cockpit.scope_choices(cp.choices, cp.due, 0, cp.partial)[0][0] == "global: every project"   # others untried
    cp._read_due(probe=True)
    snap = cp.snapshot()
    assert cp.due["garden"] == 2 and snap["partial"] == ["garden"] and snap["uncounted"] == 0
    options = [x[0] for x in cockpit.scope_choices(cp.choices, snap["due"], snap["uncounted"], snap["partial"])]
    assert options[0] == "global: every project · 3+ due" and options[1:3] == ["lab · 1 due", "garden · 2+ due"]
    (brain / "garden" / "notes" / "gone" / "nodes").mkdir(parents=True)
    cp._read_due(probe=True)
    assert cp.partial == set()   # whole again


def test_the_health_hooks_budget_holds_what_it_reads_first(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(stacks, "_clock", lambda: now[0])
    monkeypatch.setattr(stacks, "profile_off", lambda reg: now.__setitem__(0, now[0] + 5) or {})
    monkeypatch.setattr(stacks, "check", lambda s, *a: "no answer")
    assert stacks.watched_down({"db": _stack("db", "lab")}, budget=1.5) == []
    assert stacks.watched_down({"db": _stack("db", "lab")}, budget=6) == ["- db (lab): no answer"]


# --- the delta review ---

def test_the_hook_checks_the_stacks_it_may_name_first(monkeypatch):
    now, checked = [0.0], []
    monkeypatch.setattr(stacks, "_clock", lambda: now[0])
    monkeypatch.setattr(stacks, "profile_off", lambda reg: {})

    def check(s, *a):
        checked.append(s.name)
        now[0] += 1
        return "no answer"
    monkeypatch.setattr(stacks, "check", check)
    reg = {"app": _stack("app", "garden"), "db": _stack("db", "lab"), "pump": _stack("pump", "garden"),
           "web": _stack("web", "lab")}

    def down(budget):
        now[0], checked[:] = 0.0, []
        return stacks.watched_down(reg, budget=budget, told=lambda name: name == "lab")
    assert down(2) == ["- db (lab): no answer", "- web (lab): no answer"] and checked == ["db", "web"]
    assert down(3)[2].startswith("1 watched stack(s) of the personal sphere down") and checked == ["db", "web", "app"]
    assert down(9)[2].startswith("2 watched stack(s) of the personal sphere down")


def test_among_several_projects_one_with_nothing_to_say_is_not_shown(brain, capsys):
    _store(brain / "idle")
    _store(brain / "half")
    _registry(brain, "away: {root: ../away,", "idle: {root: ../idle, parent: pro}\n"
              "half: {root: ../half, stores: [notes/graph, notes/gone], parent: pro}\naway: {root: ../away,")
    out = _run(capsys, "today", "--all")[1]
    assert "idle" not in out and "pro / lab: 1 due" in out
    at = out.splitlines().index(f"pro / half: {agenda.NOTHING}")   # no task read, but a store is missing: said
    assert out.splitlines()[at + 1] == "  no graph to read at notes/gone: its tasks are unknown"
    assert f"pro / idle: {agenda.NOTHING}" in _run(capsys, "today", "--project", "idle")[1]   # asked alone: said


@pytest.mark.parametrize("here, why", [(True, agenda.NO_GRAPH), (False, agenda.NOT_HERE)])
def test_a_store_left_out_is_said_of_a_project_that_cannot_be_read(brain, capsys, monkeypatch, here, why):
    if here:
        (brain / "empty").mkdir()
    _registry(brain, "away: {root: ../away,", "empty: {root: ../empty, stores: [notes/graph, ../garden/notes/graph], "
              "parent: pro}\naway: {root: ../away,")
    monkeypatch.setenv("CLAUDECODE", "1")
    out = _run(capsys, "today", "--all")[1].splitlines()
    at = out.index(f"pro / empty: {why}")
    assert "  1 store(s) of the personal sphere left out" in out[at + 1:at + 3]
    assert out[-1] == "not on this machine: away"   # not named twice


@pytest.mark.parametrize("sort", agendatab.SORTS)
def test_within_an_equal_lead_field_a_sort_keeps_the_order_of_the_lists(sort):
    late, soon = _tab_row("z", bucket="due", priority="P1"), _tab_row("a", bucket="due", priority="P2")
    if sort == "priority":   # its lead field: made equal, the bucket decides
        late, soon = _tab_row("z", bucket="overdue"), _tab_row("a", bucket="due")
    assert [r["id"] for r in sorted([soon, late], key=agendatab.SORT_KEYS[sort])] == ["z", "a"]


def test_a_task_with_no_priority_sorts_after_the_last_one():
    none, last = _tab_row("a", priority="", bucket="overdue"), _tab_row("z", priority="P3", bucket="next")
    assert [r["id"] for r in sorted([none, last], key=agendatab.SORT_KEYS["priority"])] == ["z", "a"]


@pytest.mark.parametrize("column, field, low, high", [
    ("When", "bucket", "overdue", "next"), ("Day", "day", "2026-12-01", "2026-12-02"), ("Sphere", "sphere", "a", "b"),
    ("Area", "area", "a", "b"), ("P", "priority", "P0", "P1"), ("Project", "project", "a", "b")])
def test_a_clicked_column_sorts_by_what_it_shows(column, field, low, high):
    assert set(agendatab.SORT_COLUMNS) == {"When", "Day", "Sphere", "Area", "P", "Project"}
    first = _tab_row("z", bucket="next", day="") if field == "bucket" else _tab_row("z", priority="P2")
    second = {**first, "id": "a"}
    key = agendatab.SORT_KEYS[agendatab.SORT_COLUMNS[column]]
    assert sorted([{**second, field: high}, {**first, field: low}], key=key)[0]["id"] == "z"
    assert dict(zip(agendatab.COLUMNS, agendatab.cells({**first, field: low})))[column] == low


def test_the_card_lists_what_has_a_day_and_a_search_finds_who_a_task_waits_on():
    rows = [_tab_row("s", bucket="scheduled"), _tab_row("n", bucket="next"), _tab_row("w", bucket="waiting")]
    assert agendatab.card({"projects": [{"rows": rows}]}) == ["scheduled: s", "1 next action(s), 1 waiting on someone"]
    assert "bob" in agendatab.haystack(_tab_row("x", waiting_for="Bob"))


def test_the_global_count_waits_for_each_project_whatever_is_partial(tmp_path):
    here = SimpleNamespace(root=tmp_path)
    choices = {"lab": here, "garden": here}
    assert cockpit.scope_choices(choices, {"garden": 2}, 0, ["garden"])[0][0] == "global: every project"
    assert cockpit.scope_choices(choices, {"garden": 2}, 1, ["garden"])[0][0] == "global: every project · 2+ due"
    assert cockpit.scope_choices(choices, {"garden": 2, "lab": 1}, 0, [])[0][0] == "global: every project · 3 due"


# --- the low findings of the reviews (wi-brain-agenda-follow-up-tests, wi-brain-life-review-follow-ups) ---

@pytest.mark.parametrize("column, field", [("When", "bucket"), ("Day", "day"), ("Sphere", "sphere"), ("Area", "area"),
                                           ("P", "priority"), ("Project", "project")])
def test_a_clicked_column_sorts_by_its_own_field_against_every_other(column, field):
    low = {"bucket": "overdue", "day": "2026-12-01", "sphere": "a", "area": "a", "priority": "P0", "project": "a"}
    high = {"bucket": "later", "day": "2026-12-02", "sphere": "b", "area": "b", "priority": "P1", "project": "b"}
    first, second = _tab_row("z", **{**high, field: low[field]}), _tab_row("a", **{**low, field: high[field]})
    key = agendatab.SORT_KEYS[agendatab.SORT_COLUMNS[column]]
    assert [r["id"] for r in sorted([second, first], key=key)] == ["z", "a"]


def test_a_project_gone_from_this_machine_is_no_longer_uncounted(brain):
    _registry(brain, "garden: {root: ../garden,", "garden: {root: ../garden, stores: [notes/gone],")
    cp = _cockpit(brain, "lab")
    cp._read_due(probe=True)
    assert cp.uncounted == {"garden"}
    (brain / "garden").rename(brain / "moved")
    cp._read_due(probe=True)
    assert cp.uncounted == set() and "garden" not in cp.due


def test_a_project_gone_from_this_machine_is_no_longer_partial(brain):
    _registry(brain, "garden: {root: ../garden,", "garden: {root: ../garden, stores: [notes/graph, notes/gone],")
    cp = _cockpit(brain, "lab")
    cp._read_due(probe=True)
    assert cp.snapshot()["partial"] == ["garden"] and cp.due["garden"] == 2
    (brain / "garden").rename(brain / "moved")
    cp._read_due(probe=True)
    snap = cp.snapshot()
    assert snap["partial"] == [] and "garden" not in snap["due"]
    options = [x[0] for x in cockpit.scope_choices(cp.choices, snap["due"], snap["uncounted"], snap["partial"])]
    assert options[0] == "global: every project · 1 due" and "garden (not on this machine)" in options


def test_the_selector_counts_no_store_that_cannot_be_listed(brain, monkeypatch):
    def closed(folder, real=agenda.os.listdir):
        if "garden" in str(folder):
            raise PermissionError(13, "closed", str(folder))
        return real(folder)
    monkeypatch.setattr(agenda.os, "listdir", closed)
    cp = _cockpit(brain, "lab")
    cp._read_due(probe=True)
    assert "garden" in cp.uncounted and cp.due["lab"] == 1


@pytest.mark.parametrize("where", ["garden/sub", "shed"])
def test_the_selector_counts_no_folder_a_session_is_not_shown(brain, monkeypatch, where):
    """A folder the registry does not name, inside garden's root or a repo of it: the Agenda tab leaves it out, and so
    does its count."""
    _registry(brain, "garden: {root: ../garden,", "garden: {root: ../garden, repos: [., ../shed],")
    _store(brain / where, _task("wi-sub", "Sweep the hidden path", "every: daily, due: 2026-12-09"))
    folder = resume.project_for(brain / where)
    for session, due in ((False, 1), (True, None)):
        if session:
            monkeypatch.setenv("CLAUDECODE", "1")
        cp = cockpit.Cockpit([folder], root=brain / "lab")
        cp._read_due(probe=True)
        assert cp.due.get(folder.name) == due and (folder.name in cp.uncounted) == session


def test_the_selector_counts_a_repository_the_sessions_project_names_too(brain, monkeypatch):
    _registry(brain, "garden: {root: ../garden,", "garden: {root: ../garden, repos: [., ../shed],")
    _registry(brain, "lab: {root: .,", "lab: {root: ., repos: [., ../shed],")
    _store(brain / "shed", _task("wi-sub", "Sweep the shed", "every: daily, due: 2026-12-09"))
    monkeypatch.setenv("CLAUDECODE", "1")
    cp = cockpit.Cockpit([resume.project_for(brain / "shed")], root=brain / "lab")
    cp._read_due(probe=True)
    assert cp.due.get("shed") == 1 and "shed" not in cp.uncounted


def test_the_selector_counts_no_item_a_session_is_not_shown(brain, monkeypatch):
    """garden keeps an item in lab's store: the selector's count is the tab's, after each kind of read."""
    _write(brain, "lab", _task("wi-lab", "Order the glassware", "typology: life, due: 2026-12-09"),
           _task("wi-rose", "Prune the hidden rose", "typology: life, repo: garden, due: 2026-12-09"))
    _registry(brain, "garden: {root: ../garden,",
              "garden: {root: ../garden, backlog: {in: lab, where: {repo: garden}},")

    def counts():
        cp = _cockpit(brain, "lab")
        cp.refresh()
        first = cp.due["lab"]
        cp._read_due(probe=True)
        return first, cp.due.get("lab"), sorted(cp.uncounted)
    assert counts() == (2, 2, [])   # the owner's own cockpit
    monkeypatch.setenv("CLAUDECODE", "1")
    assert counts() == (1, 1, ["garden", "purse"])
    _registry(brain, "backlog: {in: lab, where: {repo: garden}}, ", "")
    cp = _cockpit(brain, "lab")   # one cockpit, the registry edited while it runs: no count kept from before
    cp._read_due(probe=True)
    assert cp.due["lab"] == 2
    _registry(brain, "garden: {root: ../garden, ", "garden: {root: ../garden, backlog: {in: lab, where: {repo: garden}}, ")
    cp._read_due(probe=True)
    assert cp.due["lab"] == 1
    _registry(brain, "in: lab, where", "in: nowhere, where")   # what is hidden cannot be told: no count at all
    cp = _cockpit(brain, "lab")
    cp._read_due(probe=True)
    assert cp.due == {} and "lab" in cp.uncounted
