"""The weekly review (wi-brain-life-review, spec-brain-career-life 5.7), brain agenda --review: the inbox, what is
overdue, the goals with no next action, the waits older than seven days and the icebox's monthly turn, at zero token,
writing nothing; and LIFE-3 for an agent's session. Fictitious names only."""

import json
import os
import subprocess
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


def test_a_node_file_that_did_not_parse_then_and_one_without_waits_are_passed_over(brain):
    garden = brain / "garden"
    _git(brain, "init", "-q", str(garden))
    nodes = garden / "notes" / "graph" / "nodes"
    (nodes / "broken.yaml").write_text("- {id: wi-z, waiting_for: [\n", encoding="utf-8")
    (nodes / "map.yaml").write_text("waiting_for: 1\n", encoding="utf-8")
    _write(garden, [_node("wi-quote", "The quote", props="waiting_for: Bob")])
    _commit(garden, "2026-11-01")
    (nodes / "broken.yaml").unlink()
    (nodes / "map.yaml").unlink()
    assert _waits(brain) == {"wi-quote": True}
    _write(garden, [_node("wi-shed", "Paint the shed")])
    _commit(garden, "2026-11-02")
    assert lifereview.waits_on(garden / "notes" / "graph", date(2026, 11, 3)) == {}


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
        "  waiting since an unknown day (no git history to read):",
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
    assert out.splitlines()[-1] == "not on this machine: away"


def test_the_document_is_the_weeks_agenda_with_the_reviews_keys(brain, capsys):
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


def test_a_session_of_a_personal_project_reads_its_own_and_the_inbox(brain, capsys, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.chdir(brain / "garden")
    (brain / "notes-home" / "inbox" / "seeds.md").write_text("x", encoding="utf-8")
    _write(brain / "garden", [_node("ms-g", "A bigger garden", "pending", type_="Milestone")])
    code, out, _ = _run(capsys, "--project", "garden")
    assert code == 0 and "ms-g" in out and "seeds.md" in out
