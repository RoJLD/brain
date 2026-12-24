"""The weekly review (wi-brain-life-review, spec-brain-career-life 5.7), brain agenda --review: the inbox, what is
overdue, the goals with no next action, the waits older than seven days and the icebox's monthly turn, at zero token,
writing nothing; and LIFE-3 for an agent's session. Fictitious names only."""

import json
import os
import subprocess
import sys
from datetime import date

import pytest
from brain import agenda, cli, lifereview, projects

DAY = date(2026, 12, 9)   # a Wednesday, outside the icebox's turn
SCHEMA = ("node_types: [WorkItem, Milestone]\nedge_types: [depends_on, part_of]\n"
          "statuses: [todo, doing, blocked, done, dropped, deferred, pending, reached]\n")


def _node(nid, title, status="todo", props="", type_="WorkItem"):
    return f"- {{id: {nid}, type: {type_}, status: {status}, title: {title}, props: {{{props}}}}}\n"


def _write(root, nodes, edges=()):
    s = root / "notes" / "graph"
    (s / "nodes").mkdir(parents=True, exist_ok=True)
    (s / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (s / "edges.yaml").write_text("".join(f"- {{from: {a}, to: {b}, type: {t}}}\n" for a, b, t in edges) or "[]\n",
                                  encoding="utf-8")
    (s / "nodes" / "work.yaml").write_text("".join(nodes), encoding="utf-8")
    return s


def _git(root, *args, day=""):
    env = {**os.environ, "GIT_AUTHOR_NAME": "Ada", "GIT_AUTHOR_EMAIL": "ada@example.invalid",
           "GIT_COMMITTER_NAME": "Ada", "GIT_COMMITTER_EMAIL": "ada@example.invalid", "GIT_CONFIG_GLOBAL": os.devnull}
    if day:
        env |= {"GIT_AUTHOR_DATE": f"{day}T12:00:00", "GIT_COMMITTER_DATE": f"{day}T12:00:00"}
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, env=env)


def _commit(root, day):
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", f"as of {day}", day=day)


@pytest.fixture
def brain(tmp_path, monkeypatch):
    """lab (the working folder, sphere pro) and garden (sphere personal, kinds life), the notes home beside them."""
    _write(tmp_path / "lab", [_node("wi-lab", "Order the glassware", props="typology: life, due: 2026-12-08")])
    _write(tmp_path / "garden", [_node("wi-shed", "Paint the shed")])
    lab = tmp_path / "lab"
    (lab / "config.json").write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"},
                                                 "knowledge": {"path": "../notes-home"}}), encoding="utf-8")
    (lab / "projects.yaml").write_text(
        "lab: {root: ., parent: pro, lifecycle: {typologies: [software]}}\n"
        "garden: {root: ../garden, parent: personal, lifecycle: {typologies: [life]}}\n", encoding="utf-8")
    (lab / "scopes.yaml").write_text(
        "v: 1\nscopes:\n  pro: {type: sphere, title: Work}\n  personal: {type: sphere, title: Personal}\n",
        encoding="utf-8")
    box = tmp_path / "notes-home" / "inbox"
    box.mkdir(parents=True)
    monkeypatch.setenv("BRAIN_CONFIG", str(lab / "config.json"))
    monkeypatch.setenv("BRAIN_PROJECTS", str(lab / "projects.yaml"))
    monkeypatch.setattr(agenda, "today", lambda: DAY)
    monkeypatch.chdir(lab)
    return tmp_path


def _run(capsys, *argv):
    capsys.readouterr()
    code = cli.main(["agenda", "--review", *argv])
    out, err = capsys.readouterr()
    return code, out, err


def _garden(brain, day=DAY):
    """garden's part of the review."""
    p = projects.load(brain / "lab")["garden"]
    return lifereview.collect([p], brain / "lab", day)["projects"][0]


# --- goals ----------------------------------------------------------------------------------------------------------

def _goals(brain, nodes, edges):
    _write(brain / "garden", [_node("ms-g", "A bigger garden", "pending", type_="Milestone"), *nodes], edges)
    return [(g["id"], g["open_items"]) for g in _garden(brain)["goals"]]


PART = ("wi-a", "ms-g", "part_of")


@pytest.mark.parametrize("nodes, edges, want", [
    ([], [], [("ms-g", 0)]),
    ([_node("wi-a", "Dig")], [], [("ms-g", 0)]),   # an action of no goal is not this goal's
    ([_node("wi-a", "Dig")], [PART], []),
    ([_node("wi-a", "Dig", "doing")], [PART], []),
    ([_node("wi-a", "Dig", "done")], [PART], [("ms-g", 0)]),
    ([_node("wi-a", "Dig", "deferred")], [PART], [("ms-g", 0)]),
    ([_node("wi-a", "Dig", "blocked")], [PART], [("ms-g", 1)]),
    ([_node("wi-a", "Dig", "blocked", "due: 2026-12-01")], [PART], [("ms-g", 1)]),   # late, and still stuck
    ([_node("wi-a", "Dig", props="waiting_for: Bob")], [PART], [("ms-g", 1)]),
    ([_node("wi-a", "Dig", props="scheduled: 2027-02-01")], [PART], []),   # planned: it has its next action
    ([_node("wi-a", "Dig"), _node("wi-b", "Measure", props="waiting_for: Bob")],
     [PART, ("wi-a", "wi-b", "depends_on")], [("ms-g", 1)]),
    ([_node("wi-a", "Dig"), _node("wi-b", "Measure", "done")], [PART, ("wi-a", "wi-b", "depends_on")], []),
])
def test_a_goal_has_a_next_action_when_one_of_its_items_can_move(brain, nodes, edges, want):
    assert _goals(brain, nodes, edges) == want


def test_a_goals_action_may_be_a_sub_goals_or_of_another_kind(brain):
    sub = _node("ms-sub", "The north bed", "pending", type_="Milestone")
    nested = [("ms-sub", "ms-g", "part_of"), ("wi-a", "ms-sub", "part_of")]
    assert _goals(brain, [sub, _node("wi-a", "Dig")], nested) == []
    assert _goals(brain, [sub, _node("wi-a", "Dig", "done")], nested) == [("ms-g", 0), ("ms-sub", 0)]
    assert _goals(brain, [_node("wi-a", "Write the planner", props="typology: software")], [PART]) == []


@pytest.mark.parametrize("status, want", [("done", []), ("todo", [("ms-g", 1)])])
def test_a_goals_item_behind_one_of_another_project(brain, status, want):
    _write(brain / "lab", [_node("wi-lab", "Order the glassware", status)])
    assert _goals(brain, [_node("wi-a", "Dig")], [PART, ("wi-a", "wi-lab", "depends_on")]) == want


def test_a_goal_reached_put_aside_or_not_the_owners_is_not_listed(brain):
    _write(brain / "garden", [_node("ms-done", "Done", "reached", type_="Milestone"),
                              _node("ms-ice", "Later", "deferred", type_="Milestone"),
                              _node("ms-code", "A release", "pending", "typology: software", "Milestone")])
    part = _garden(brain)
    assert part["goals"] == [] and [r["id"] for r in part["icebox"]] == ["ms-ice"]


def test_goals_come_by_date_then_priority(brain):
    _write(brain / "garden", [_node(i, i, "pending", p, "Milestone") for i, p in
                              (("ms-a", ""), ("ms-b", "priority: P1"), ("ms-c", "due: 2027-06-01"))])
    assert [g["id"] for g in _garden(brain)["goals"]] == ["ms-c", "ms-b", "ms-a"]


# --- how long a task has waited ----------------------------------------------------------------------------------------

def _waits(brain, day=DAY):
    return {r["id"]: r["old"] for r in _garden(brain, day)["waiting"]}


def test_a_wait_is_old_when_the_store_said_the_same_more_than_seven_days_ago(brain):
    garden = brain / "garden"
    _git(brain, "init", "-q", str(garden))
    _write(garden, [_node("wi-old", "The quote", props="waiting_for: Bob"),
                    _node("wi-moved", "The permit", props="waiting_for: Bob"), _node("wi-new", "The fence")])
    _commit(garden, "2026-12-01")
    _write(garden, [_node("wi-old", "The quote, retitled", "blocked", "waiting_for: Bob, due: 2026-12-02"),
                    _node("wi-moved", "The permit", props="waiting_for: the town hall"),
                    _node("wi-new", "The fence", props="waiting_for: Bob"), _node("wi-shed", "Paint the shed")])
    _commit(garden, "2026-12-02")
    assert _waits(brain) == {"wi-old": True, "wi-moved": False, "wi-new": False}
    assert _waits(brain, date(2026, 12, 8)) == {"wi-old": False, "wi-moved": False, "wi-new": False}   # seven days
    assert set(_waits(brain, date(2026, 12, 10)).values()) == {True}


def test_a_wait_whose_age_git_cannot_tell_is_listed_as_unknown(brain, capsys):
    garden = brain / "garden"
    _write(garden, [_node("wi-quote", "The quote", props="waiting_for: Bob")])
    assert _waits(brain) == {"wi-quote": None}   # no repository
    code, out, _ = _run(capsys, "--project", "garden")
    assert code == 0 and "1 waiting since an unknown day" in out.splitlines()[0]
    assert "wi-quote: The quote (waits on Bob)" in out
    _git(brain, "init", "-q", str(garden))
    assert _waits(brain) == {"wi-quote": None}   # no commit yet
    _commit(garden, "2026-12-08")
    assert _waits(brain) == {"wi-quote": False}   # its whole history is younger
    _write(garden, [_node("wi-quote", "The quote", props="waiting_for: Bob"), _node("wi-x", "X")])
    _commit(garden, "2026-12-09")
    _git(brain, "clone", "-q", "--depth", "1", garden.as_uri(), str(brain / "shallow"))
    assert lifereview.waits_on(brain / "shallow" / "notes" / "graph", date(2026, 12, 1)) is None


@pytest.mark.parametrize("then, old", [
    ("- {id: wi-z, waiting_for: [\n", None),   # it did not parse
    ("- {id: wi-z, props: {due: 2026-11-31, waiting_for: Ann}}\n", None),   # a day of no calendar
    ("waiting_for: 1\n", True), ("- waiting_for\n- {title: no id, props: {waiting_for: Bob}}\n", True)])
def test_a_node_file_that_was_no_list_of_nodes_then_hides_no_task_now(brain, capsys, then, old):
    garden = brain / "garden"
    _git(brain, "init", "-q", str(garden))
    odd = garden / "notes" / "graph" / "nodes" / "odd.yaml"
    odd.write_text(then, encoding="utf-8")
    _write(garden, [_node("wi-quote", "The quote", props="waiting_for: Bob"),
                    _node("wi-late", "Prune the roses", props="due: 2026-12-01")])
    _commit(garden, "2026-11-01")
    odd.unlink()
    assert _waits(brain) == {"wi-quote": old}
    out = _run(capsys, "--project", "garden")[1]
    assert "1 overdue" in out.splitlines()[0] and "wi-late: Prune the roses (8 d late)" in out


def test_a_store_that_waited_on_no_one_then_has_young_waits(brain):
    garden = brain / "garden"
    _git(brain, "init", "-q", str(garden))
    _commit(garden, "2026-11-02")
    assert lifereview.waits_on(garden / "notes" / "graph", date(2026, 11, 3)) == {}
    _write(garden, [_node("wi-quote", "The quote", props="waiting_for: Bob")])
    assert _waits(brain) == {"wi-quote": None}   # written, not committed
    _commit(garden, "2026-12-08")
    assert _waits(brain) == {"wi-quote": False}


@pytest.mark.parametrize("first", ["2026-01-01", "2026-12-08"])
def test_a_store_git_ignores_has_waits_of_an_unknown_age(brain, first):
    garden = brain / "garden"
    _write(garden, [_node("wi-quote", "The quote", props="waiting_for: Bob")])
    (garden / ".gitignore").write_text("notes/\n", encoding="utf-8")
    _git(brain, "init", "-q", str(garden))
    _commit(garden, first)
    assert _waits(brain) == {"wi-quote": None}


def test_a_store_moved_since_has_waits_of_an_unknown_age(brain):
    garden = brain / "garden"
    _write(garden, [_node("wi-quote", "The quote", props="waiting_for: Bob")])
    (garden / "notes").rename(garden / "old")
    _git(brain, "init", "-q", str(garden))
    _commit(garden, "2026-06-01")
    (garden / "old").rename(garden / "notes")
    _commit(garden, "2026-12-05")
    assert _waits(brain) == {"wi-quote": None}


def test_a_node_file_git_ignores_has_waits_of_an_unknown_age(brain):
    garden = brain / "garden"
    (garden / "notes" / "graph" / "nodes" / "private.yaml").write_text(
        _node("wi-loan", "The loan", props="waiting_for: Bob"), encoding="utf-8")
    (garden / ".gitignore").write_text("private.yaml\n", encoding="utf-8")
    _git(brain, "init", "-q", str(garden))
    _commit(garden, "2026-01-01")
    _write(garden, [_node("wi-quote", "The quote", props="waiting_for: Bob")])
    _commit(garden, "2026-12-08")
    assert _waits(brain) == {"wi-loan": None, "wi-quote": False}


@pytest.mark.parametrize("key, value", [("color.ui", "always"), ("grep.fullName", "true")])
def test_the_users_git_configuration_changes_no_age(brain, key, value):
    garden = brain / "garden"
    _write(garden, [_node("wi-quote", "The quote", props="waiting_for: Bob")])
    _git(brain, "init", "-q", str(garden))
    _commit(garden, "2026-06-01")
    _git(garden, "config", key, value)
    assert _waits(brain) == {"wi-quote": True}


def test_a_wait_counts_from_the_day_its_branch_was_merged(brain):
    garden = brain / "garden"
    _git(brain, "init", "-q", "-b", "main", str(garden))
    _commit(garden, "2026-10-01")
    _git(garden, "checkout", "-q", "-b", "side")
    _write(garden, [_node("wi-quote", "The quote", props="waiting_for: Bob")])
    _commit(garden, "2026-11-01")
    _git(garden, "checkout", "-q", "main")
    _git(garden, "merge", "-q", "--no-ff", "-m", "side", "side", day="2026-12-08")
    assert _waits(brain) == {"wi-quote": False}


def test_each_stores_waits_go_by_its_own_history(brain):
    garden = brain / "garden"
    _write(garden, [_node("wi-quote", "The quote", props="waiting_for: Bob")])
    _git(brain, "init", "-q", str(garden))
    _commit(garden, "2026-12-08")
    _write(brain / "loose", [_node("wi-loose", "The loan", props="waiting_for: Ann")])
    (brain / "lab" / "projects.yaml").write_text(
        "garden: {root: ../garden, stores: [notes/graph, ../loose/notes/graph], parent: personal, "
        "lifecycle: {typologies: [life]}}\n", encoding="utf-8")
    assert _waits(brain) == {"wi-quote": False, "wi-loose": None}


def test_a_goal_with_no_date_that_waits_is_listed(brain, capsys):
    garden = brain / "garden"
    _write(garden, [_node("ms-g", "A bigger garden", "pending", "waiting_for: Bob", "Milestone"),
                    _node("ms-ice", "Later", "deferred", "waiting_for: Bob", "Milestone"), _node("wi-a", "Dig")],
           [("wi-a", "ms-g", "part_of")])
    _git(brain, "init", "-q", str(garden))
    _commit(garden, "2026-06-01")
    assert _waits(brain) == {"ms-g": True}
    assert "ms-g: A bigger garden (waits on Bob)" in _run(capsys, "--project", "garden")[1]


def test_git_missing_is_an_unknown_age_never_an_error(brain, monkeypatch):
    _write(brain / "garden", [_node("wi-quote", "The quote", props="waiting_for: Bob")])

    def gone(*a, **k):
        raise FileNotFoundError("git")
    monkeypatch.setattr(lifereview.subprocess, "run", gone)
    assert _waits(brain) == {"wi-quote": None}


# --- the icebox -------------------------------------------------------------------------------------------------------

def test_the_icebox_is_listed_in_the_first_week_of_a_month_only(brain, capsys, monkeypatch):
    _write(brain / "garden", [_node("wi-pond", "Dig a pond", "deferred"),
                              _node("wi-code", "Port the script", "deferred", "typology: software")])
    out = _run(capsys, "--project", "garden")[1]
    assert "wi-pond" not in out and "not listed: 1 in the icebox (its turn: the first 7 days of a month)" in out
    for day, turn in ((date(2027, 1, 1), True), (date(2027, 1, 7), True), (date(2027, 1, 8), False)):
        monkeypatch.setattr(agenda, "today", lambda d=day: d)
        out = _run(capsys, "--project", "garden")[1]
        assert ("wi-pond: Dig a pond" in out, "1 in the icebox" in out.splitlines()[0]) == (turn, turn)
        assert ("not listed" in out) != turn
        assert "wi-code" not in out


# --- the inbox --------------------------------------------------------------------------------------------------------

def test_the_inbox_names_its_notes_and_counts_the_rest(brain, capsys):
    box = brain / "notes-home" / "inbox"
    assert "inbox: empty" in _run(capsys)[1].splitlines()
    for i in range(6):
        (box / f"n{i}.md").write_text("x", encoding="utf-8")
    (box / "sub").mkdir()
    (box / "sub" / "deep.md").write_text("x", encoding="utf-8")
    (box / "picture.png").write_bytes(b"x")
    assert "inbox: 7 note(s) to sort: n0.md, n1.md, n2.md, n3.md, n4.md and 2 more" in _run(capsys)[1].splitlines()
    assert json.loads(_run(capsys, "--json")[1])["inbox"]["notes"][-1] == "sub/deep.md"


def test_a_brain_with_no_notes_home_or_one_elsewhere_says_so(brain, capsys):
    cfg = brain / "lab" / "config.json"
    cfg.write_text(json.dumps({"v": 1, "knowledge": {"path": "../nowhere"}}), encoding="utf-8")
    assert "inbox: the notes home is not on this machine" in _run(capsys)[1]
    cfg.write_text(json.dumps({"v": 1}), encoding="utf-8")
    assert "inbox: this brain has no notes home" in _run(capsys)[1]


# --- the command ------------------------------------------------------------------------------------------------------

def test_the_review_reads_as_it_is_meant_to(brain, capsys):
    (brain / "notes-home" / "inbox" / "seeds.md").write_text("x", encoding="utf-8")
    _write(brain / "garden", [_node("ms-g", "A bigger garden", "pending", "due: 2027-06-01", "Milestone"),
                              _node("ms-h", "Honey", "pending", type_="Milestone"),
                              _node("wi-bees", "Buy the hive", props="waiting_for: Bob"),
                              _node("wi-prune", "Prune the roses", props="due: 2026-12-01, area: outside"),
                              _node("wi-seeds", "Buy seeds", props="due: 2026-12-10")],
           [("wi-bees", "ms-h", "part_of")])
    code, out, err = _run(capsys, "--all")
    assert code == 0 and err == ""
    assert out.splitlines() == [
        "review 2026-12-09: 2 overdue, 2 goal(s) with no next action, 1 waiting since an unknown day",
        "inbox: 1 note(s) to sort: seeds.md", "",
        "pro / lab:", "  overdue:", "    2026-12-08  --  wi-lab: Order the glassware (1 d late)", "",
        "personal / garden:", "  overdue:", "    2026-12-01  --  wi-prune: [outside] Prune the roses (8 d late)",
        "  goals with no next action:", "    2027-06-01  --  ms-g: A bigger garden (no open item) (due 2027-06-01)",
        "    no date  --  ms-h: Honey (its 1 open item(s) wait or are blocked)",
        "  waiting since an unknown day (not committed, or no history to read):",
        "    no date  --  wi-bees: Buy the hive (waits on Bob)", "",
        "the week to 2026-12-15: 1 due (brain agenda --week)",
        "an agent proposes next actions for these goals only when you ask it to: 5 at most, in one pull request"]


def test_nothing_to_review_is_one_line_and_no_empty_project(brain, capsys):
    out = _run(capsys, "--project", "garden")[1].splitlines()
    assert out == ["review 2026-12-09: nothing late or stuck", "inbox: empty", "",
                   "the week to 2026-12-15: 1 next action(s) (brain agenda --week)"]


def test_what_could_not_be_read_is_said(brain, capsys):
    (brain / "lab" / "projects.yaml").open("a", encoding="utf-8").write("away: {root: ../away, parent: pro}\n")
    (brain / "garden" / "notes" / "graph" / "nodes" / "work.yaml").write_text("- {id: [\n", encoding="utf-8")
    code, out, _ = _run(capsys, "--all")
    assert code == 0 and "personal / garden: " in out and "Error" in out and "wi-lab" in out
    assert out.splitlines()[0] == "review 2026-12-09: 1 overdue; 2 project(s) not read"
    assert out.splitlines()[-1] == "not on this machine: away"


def test_what_is_missing_inside_a_project_is_said(brain, capsys):
    _write(brain / "garden", [_node("wi-odd", "Odd", props="due: soon")])
    (brain / "lab" / "projects.yaml").write_text(
        "garden: {root: ../garden, stores: [notes/graph, more/graph], parent: personal, "
        "lifecycle: {typologies: [life]}}\n", encoding="utf-8")
    out = _run(capsys, "--project", "garden")[1]
    assert "  no graph to read at more/graph: its tasks are unknown" in out.splitlines()
    assert "dates not read (docs/formats.md, « Task fields »): wi-odd" in out


def test_a_goal_put_aside_is_in_the_icebox_only(brain, capsys):
    _write(brain / "garden", [_node("ms-ice", "Later", "deferred", "due: 2026-12-01", "Milestone")])
    out = _run(capsys, "--project", "garden")[1]
    assert "ms-ice" not in out and "not listed: 1 in the icebox" in out and "nothing late or stuck" in out


def test_a_young_wait_is_counted(brain, capsys):
    garden = brain / "garden"
    _git(brain, "init", "-q", str(garden))
    _commit(garden, "2026-11-02")
    _write(garden, [_node("wi-quote", "The quote", props="waiting_for: Bob")])
    out = _run(capsys, "--project", "garden")[1]   # not committed: as old as the file may be
    assert "1 waiting since an unknown day" in out.splitlines()[0] and "not listed" not in out
    _commit(garden, "2026-12-08")
    assert "  not listed: 1 waiting for 7 days or less" in _run(capsys, "--project", "garden")[1].splitlines()


def test_the_other_stores_are_read_once_for_every_goal(brain, monkeypatch):
    nodes = [_node(f"ms-{i}", "Goal", "pending", type_="Milestone") for i in range(3)]
    nodes += [_node(f"wi-{i}", "Dig") for i in range(3)]
    edges = [(f"wi-{i}", to, kind) for i in range(3) for to, kind in ((f"ms-{i}", "part_of"), ("wi-lab", "depends_on"))]
    _write(brain / "garden", nodes, edges)
    calls, real = [], agenda._elsewhere
    monkeypatch.setattr(agenda, "_elsewhere", lambda *a: calls.append(1) or real(*a))
    assert len(_garden(brain)["goals"]) == 3 and len(calls) == 1


def test_the_document_is_the_weeks_agenda_with_the_reviews_keys(brain, capsys):
    (brain / "lab" / "projects.yaml").open("a", encoding="utf-8").write("away: {root: ../away, parent: pro}\n")
    for p in json.loads(_run(capsys, "--all", "--json")[1])["projects"]:   # one not on this machine too
        assert {"rows", "goals", "waiting", "icebox"} <= set(p)
    doc = json.loads(_run(capsys, "--project", "garden", "--json")[1])
    assert (doc["v"], doc["review"], doc["days"], doc["turn"]) == (1, 1, 7, False)
    assert {"rows", "goals", "waiting", "icebox"} <= set(doc["projects"][0])


def test_the_review_writes_nothing(brain, capsys):
    def tree():
        return {f: f.read_bytes() for d in ("lab", "garden", "notes-home") for f in (brain / d).rglob("*")
                if f.is_file()}
    before = tree()
    _run(capsys, "--all"), _run(capsys, "--all", "--json")
    assert tree() == before


def test_one_view_at_a_time(brain, capsys):
    with pytest.raises(SystemExit):
        cli.main(["agenda", "--week", "--review"])
    assert "not allowed with" in capsys.readouterr().err


# --- LIFE-3: an agent's session ----------------------------------------------------------------------------------------

def test_a_session_of_another_sphere_is_told_nothing_of_the_personal_one(brain, capsys, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    (brain / "notes-home" / "inbox" / "secret-plan.md").write_text("x", encoding="utf-8")
    code, out, err = _run(capsys, "--all")
    assert code == 0 and "wi-lab" in out and "1 project(s) of the personal sphere left out" in err
    assert "inbox: Ada's, not read in this session" in out
    assert not any(word in out + err for word in ("garden", "shed", "secret-plan"))
    assert _run(capsys, "--project", "garden")[0] == 2


@pytest.mark.parametrize("tree", [
    None, "v: 1\nscopes: [\n",
    "v: 1\nscopes:\n  pro: {type: sphere, title: Work, classes: {floor: confidential}}\n"
    "  personal: {type: sphere, title: Personal}\n"])
def test_a_doubt_on_the_scope_tree_or_a_floor_opens_no_inbox_to_a_session(brain, capsys, monkeypatch, tree):
    monkeypatch.setenv("CLAUDECODE", "1")
    (brain / "notes-home" / "inbox" / "secret-plan.md").write_text("x", encoding="utf-8")
    scopes_file = brain / "lab" / "scopes.yaml"
    scopes_file.unlink() if tree is None else scopes_file.write_text(tree, encoding="utf-8")
    for argv in ((), ("--json",)):
        code, out, err = _run(capsys, *argv)
        assert code == 0 and "wi-lab" in out and "secret-plan" not in out + err
    monkeypatch.chdir(brain / "garden")   # even its own sphere, when nothing declares it
    assert ("secret-plan" in _run(capsys, "--project", "garden")[1]) == (tree is not None and "floor" in tree)


def test_a_session_outside_every_project_reads_no_inbox(brain, capsys, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.chdir(brain)
    code, out, _ = _run(capsys, "--project", "lab")
    assert code == 0 and "inbox: Ada's, not read in this session" in out


def test_a_sessions_worktree_names_no_personal_store(brain, capsys, monkeypatch):
    lab = brain / "lab"
    text = (lab / "projects.yaml").read_text(encoding="utf-8")
    (lab / "projects.yaml").write_text(text.replace("{root: .,", "{root: ., stores: [notes/graph, "
                                                    "../garden/notes/graph],"), encoding="utf-8")
    _git(brain, "init", "-q", str(lab))
    _commit(lab, "2026-12-01")
    _git(lab, "worktree", "add", "-q", str(brain / "trees" / "one"), "-b", "one")
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.chdir(brain / "trees" / "one")
    for argv in (["--review"], ["--week"], ["--ics", "-"]):
        capsys.readouterr()
        assert cli.main(["agenda", *argv]) == 0
        said = "".join(capsys.readouterr())
        assert "no graph to read at a store outside the project's folder" in said and "garden" not in said


@pytest.mark.parametrize("session", [True, False])
def test_a_project_whose_only_store_is_absent_is_not_read_never_empty(brain, capsys, monkeypatch, session):
    (brain / "lab" / "projects.yaml").write_text(
        "lab: {root: ., stores: [../bench/notes/graph], parent: pro, lifecycle: {typologies: [life]}}\n",
        encoding="utf-8")
    if session:
        monkeypatch.setenv("CLAUDECODE", "1")
    code, out, err = _run(capsys, "--project", "lab")
    assert code == 0 and "1 project(s) not read" in out.splitlines()[0] and "personal sphere" not in out + err
    assert f"pro / lab: {agenda.NO_GRAPH}" in out
    doc = json.loads(_run(capsys, "--project", "lab", "--json")[1])["projects"][0]
    assert doc["left_out"] == 0 and doc["error"] == agenda.NO_GRAPH and ("bench" in str(doc)) != session


def test_a_session_of_a_personal_project_reads_its_own_and_the_inbox(brain, capsys, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.chdir(brain / "garden")
    (brain / "notes-home" / "inbox" / "seeds.md").write_text("x", encoding="utf-8")
    _write(brain / "garden", [_node("ms-g", "A bigger garden", "pending", type_="Milestone")])
    code, out, _ = _run(capsys, "--project", "garden")
    assert code == 0 and "ms-g" in out and "seeds.md" in out


# --- the low findings of the reviews (wi-brain-life-review-follow-ups) ----------------------------------------------------

@pytest.mark.parametrize("then, now, want", [
    ({"wi-x": "Bob"}, {"wi-x": "Bob"}, True), ({}, {"wi-x": "Bob"}, False),
    ({"wi-x": "Ann"}, {"wi-x": "Bob"}, False),   # it waited on another then
    ({}, {"wi-x": "Ann"}, None),   # its last commit says another: this wait is in the file alone
    ({}, {}, None), (None, {"wi-x": "Bob"}, None), ({}, None, None), ({"wi-x": "Bob"}, None, None)])
def test_a_waits_age_is_told_only_by_what_both_commits_say(then, now, want):
    assert lifereview._old(then, now, {"id": "wi-x", "waiting_for": "Bob"}) is want


def _host_garden(brain, nodes, edges):
    """garden keeps its items in lab's store (repo: garden): a session of lab is not shown them."""
    _write(brain / "lab", nodes, edges)
    f = brain / "lab" / "projects.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace(
        "garden: {root: ../garden,", "garden: {root: ../garden, backlog: {in: lab, where: {repo: garden}},"),
        encoding="utf-8")


@pytest.mark.parametrize("status, props, stuck", [
    ("todo", "", 0), ("doing", "", 0), ("blocked", "", 1), ("todo", ", waiting_for: Bob", 1), ("done", "", 1)])
def test_a_goal_is_not_said_stuck_for_an_item_a_session_is_not_shown(brain, capsys, monkeypatch, status, props, stuck):
    _host_garden(brain, [_node("ms-hall", "Open the hall", "pending", "typology: life", "Milestone"),
                         _node("wi-rose", "Prune the hidden rose", status, f"typology: life, repo: garden{props}")],
                 [("wi-rose", "ms-hall", "part_of")])
    said = [_run(capsys)[1].count("ms-hall")]
    monkeypatch.setenv("CLAUDECODE", "1")
    code, out, err = _run(capsys)
    assert code == 0 and [*said, out.count("ms-hall")] == [stuck, stuck]   # as the owner is told
    assert "rose" not in out + err and ("no open item" in out) == (status == "done")


@pytest.mark.parametrize("status, bucket", [("done", "next"), ("todo", "held")])
def test_a_task_behind_an_item_a_session_is_not_shown_waits_only_until_it_is_done(brain, monkeypatch, status, bucket):
    _host_garden(brain, [_node("wi-vase", "Fill the vase", props="typology: life"),
                         _node("wi-rose", "Prune the hidden rose", status, "typology: life, repo: garden")],
                 [("wi-vase", "wi-rose", "depends_on")])
    monkeypatch.setenv("CLAUDECODE", "1")
    doc = agenda.collect([projects.load(brain / "lab")["lab"]], brain / "lab")
    assert [(r["id"], r["bucket"]) for r in doc["projects"][0]["rows"]] == [("wi-vase", bucket)]


UNREAD = "inbox: it cannot be read, its notes are unknown"


def test_an_inbox_that_cannot_be_read_is_not_said_empty(brain, capsys):
    box = brain / "notes-home" / "inbox"
    box.rmdir()
    assert "inbox: empty" in _run(capsys)[1].splitlines()   # no folder: no note waits there
    box.write_text("a file", encoding="utf-8")
    assert UNREAD in _run(capsys)[1].splitlines()
    assert json.loads(_run(capsys, "--json")[1])["inbox"] == {"state": "unread", "notes": []}


@pytest.mark.skipif(sys.platform == "win32" or not hasattr(os, "geteuid") or os.geteuid() == 0,
                    reason="a folder its owner cannot read: neither on Windows nor for root")
@pytest.mark.parametrize("folder", ["", "sub"])
@pytest.mark.parametrize("mode", [0, 0o400, 0o300])   # closed, listed and not entered, entered and not listed
def test_an_inbox_whose_folder_is_closed_is_not_said_empty(brain, capsys, folder, mode):
    closed = brain / "notes-home" / "inbox" / folder
    closed.mkdir(exist_ok=True)
    (closed / "seeds.md").write_text("x", encoding="utf-8")
    closed.chmod(mode)
    try:
        assert UNREAD in _run(capsys)[1].splitlines()
    finally:
        closed.chmod(0o700)
    assert "1 note(s) to sort" in _run(capsys)[1]


def test_a_note_sorted_while_the_inbox_is_read_hides_no_other(brain, monkeypatch):
    box = brain / "notes-home" / "inbox"
    for name in ("a.md", "b.md"):
        (box / name).write_text("x", encoding="utf-8")
    real = os.walk

    def walk(top, **kw):
        found = list(real(top, **kw))
        (box / "a.md").unlink()
        return found
    monkeypatch.setattr(lifereview.os, "walk", walk)
    assert lifereview.inbox(brain / "lab") == {"state": "read", "notes": ["b.md"]}


@pytest.mark.skipif(sys.platform == "win32", reason="a symbolic link asks for a right on Windows")
def test_a_link_in_the_inbox_is_no_note_of_it(brain, capsys):
    (brain / "elsewhere").mkdir()
    (brain / "elsewhere" / "plan.md").write_text("x", encoding="utf-8")
    box = brain / "notes-home" / "inbox"
    (box / "plan.md").symlink_to(brain / "elsewhere" / "plan.md")
    (box / "folder").symlink_to(brain / "elsewhere", target_is_directory=True)
    assert "inbox: empty" in _run(capsys)[1].splitlines()


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in for gpg is a shell script")
def test_a_signed_history_shown_by_the_users_configuration_changes_no_age(brain):
    garden = brain / "garden"
    _write(garden, [_node("wi-quote", "The quote", props="waiting_for: Bob")])
    _git(brain, "init", "-q", str(garden))
    _commit(garden, "2026-06-01")
    raw = subprocess.run(["git", "-C", str(garden), "cat-file", "commit", "HEAD"], check=True, capture_output=True,
                         text=True).stdout
    head, _, message = raw.partition("\n\n")
    signed = f"{head}\ngpgsig -----BEGIN PGP SIGNATURE-----\n \n aW52ZW50ZWQ=\n -----END PGP SIGNATURE-----\n\n{message}"
    sha = subprocess.run(["git", "-C", str(garden), "hash-object", "-t", "commit", "-w", "--stdin"], check=True,
                         capture_output=True, text=True, input=signed).stdout.strip()
    _git(garden, "reset", "-q", sha)
    gpg = brain / "gpg"
    gpg.write_text("#!/bin/sh\necho 'gpg: a word of it' >&2\nexit 1\n", encoding="utf-8")
    gpg.chmod(0o700)
    _git(garden, "config", "gpg.program", str(gpg))
    _git(garden, "config", "log.showSignature", "true")
    shown = subprocess.run(["git", "-C", str(garden), "log", "-1", "--format=%H"], check=True, capture_output=True, text=True)
    assert "a word of it" in shown.stdout   # what the configuration adds to a log
    assert _waits(brain) == {"wi-quote": True}


def test_a_project_away_with_a_store_left_out_is_said_in_its_place(brain, capsys, monkeypatch):
    (brain / "lab" / "projects.yaml").open("a", encoding="utf-8").write(
        "away: {root: ../away, parent: pro}\n"
        "empty: {root: ../empty, stores: [notes/graph, ../garden/notes/graph], parent: pro}\n")
    monkeypatch.setenv("CLAUDECODE", "1")
    out = _run(capsys, "--all")[1].splitlines()
    at = out.index(f"pro / empty: {agenda.NOT_HERE}")
    assert out[at + 1] == "  1 store(s) of the personal sphere left out" and out[-1] == "not on this machine: away"
