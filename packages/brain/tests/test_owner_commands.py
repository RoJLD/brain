"""brain owner set, pushback and propose (brain.owneredit, brain.pushback, wi-brain-owner-commands): the two gestures
refused to an agent's session, the card changed in place with its comments kept, this machine's switch over the card's
default, a proposal that is a decision and never a write, and brain check's stale priority."""

import json
from datetime import date

import pytest
from brain import cli, decisions, gestures, migrations, owner, owneredit, pushback

TODAY = date(2026, 1, 15)
CARD = """\
# Ada's card
v: 1
person: ada
updated: 2026-01-02   # the last review
level:
  masters: [tea blending, "book: keeping"]
priority:
  now: open the second tea house   # since the lease
  detours:
    # what always takes her away
    - new pottery kilns
    - glazes   # any of them
  set: 2026-01-01
pushback: {state: on}
constraints:
- no task on a market morning
"""


@pytest.fixture(autouse=True)
def terminal(monkeypatch):
    """The owner's own terminal: no agent's marker."""
    for var in gestures.AGENT_ENV:
        monkeypatch.delenv(var, raising=False)


@pytest.fixture
def brain(tmp_path, monkeypatch):
    """Ada's brain, on 2026-01-15, with one private section."""
    root = tmp_path / "ada-brain"
    for folder in ("notes/graph", owner.DOSSIER):
        (root / folder).mkdir(parents=True)
    (root / "notes" / "graph" / "schema.yaml").write_text("version: 1\n", encoding="utf-8")
    (root / "config.json").write_text(json.dumps({"v": 1, "identity": {"owner": "ada"}}), encoding="utf-8")
    (root / owner.DOSSIER / "home.yaml").write_text(
        "v: 1\nsection: home\nupdated: 2026-01-12\nlines: [{text: the kiln shed is shared}]\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(root / "config.json"))
    monkeypatch.setenv("BRAIN_NOW", "2026-01-15T12:00:00Z")
    return root


@pytest.fixture
def card(brain):
    f = brain / owner.CARD
    f.write_text(CARD, encoding="utf-8", newline="\n")
    return f


def _run(root, capsys, *argv):
    code = cli.main(["--root", str(root), "owner", *argv])
    out = capsys.readouterr()
    return code, out.out, out.err


def _ddrs(root) -> list[dict]:
    return [d for _, d in decisions.load(root)]


# --- the gestures: refused to an agent's session (les-brain-owner-gesture-unguarded) ---

@pytest.mark.parametrize("marker", gestures.AGENT_ENV)
@pytest.mark.parametrize("argv", [("set", "priority.now", "bake"), ("set", "priority.set", "today", "--dry-run"),
                                  ("pushback", "off"), ("pushback", "on"), ("pushback", "snooze", "3d")])
def test_an_agents_session_is_refused_before_anything_is_written(brain, card, capsys, monkeypatch, marker, argv):
    monkeypatch.setenv(marker, "1")
    code, out, err = _run(brain, capsys, *argv)
    assert code == 2 and out == "" and f"refused in an agent's session ({marker} is set)" in err
    assert card.read_text(encoding="utf-8") == CARD and not pushback.state_file().exists()


def test_the_two_gestures_are_declared_refused_always_and_proposing_is_not_one():
    for words in (("owner", "set"), ("owner", "pushback")):
        g = next(g for g in gestures.GESTURES if g.words == words)
        assert (g.guard, g.cli, g.flags) == ("always", "own", ())
    a = gestures.automation("owner-profile")
    assert a.ceiling == a.default == "manual" and set(a.commands) == {"brain owner set", "brain owner pushback"}
    assert gestures.match("brain owner set priority.now x".split()).name == "brain owner set"
    for read in ("brain owner propose priority.now x --why y", "brain owner show", "brain owner set --help"):
        assert gestures.match(read.split()) is None, read


# --- set ---

def test_the_priority_is_set_in_place_and_confirmed_with_every_comment_kept(brain, card, capsys):
    code, out, _ = _run(brain, capsys, "set", "priority.now", "hire a baker: two days")
    assert code == 0 and "it was: open the second tea house" in out and "commit it" in out
    assert card.read_text(encoding="utf-8") == CARD.replace(
        "now: open the second tea house ", "now: 'hire a baker: two days' ").replace(
        "set: 2026-01-01", "set: 2026-01-15").replace("updated: 2026-01-02", "updated: 2026-01-15")
    assert owner.read_card(brain).data["priority"]["now"] == "hire a baker: two days"


def test_a_priority_is_confirmed_by_its_day_alone(brain, card):
    done = owneredit.edit(brain, "priority.set", ["today"], TODAY)
    assert done.text == CARD.replace("set: 2026-01-01", "set: 2026-01-15").replace("2026-01-02", "2026-01-15")
    for bad in ("2026-01-16", "tomorrow", "2026-02-30"):
        with pytest.raises(owneredit.EditError, match="not after today"):
            owneredit.edit(brain, "priority.set", [bad], TODAY)


@pytest.mark.parametrize("field, given, add, was, now", [
    ("priority.detours", ["a, b", "c"], False, "    - new pottery kilns\n    - glazes   # any",
     "    - 'a, b'\n    - c   # any"),
    ("priority.detours", ["stamps", "glazes"], True, "    - glazes   # any of them\n",
     "    - glazes   # any of them\n    - stamps\n"),
    ("level.masters", ["baking"], True, '[tea blending, "book: keeping"]', '[tea blending, "book: keeping", baking]'),
    ("level.discovering", ["pottery"], False, 'keeping"]\n', 'keeping"]\n  discovering: [pottery]\n'),
    ("priority.except", ["a leaking kettle"], True, "  set: 2026-01-01\n",
     "  set: 2026-01-01\n  except: [a leaking kettle]\n"),
    ("goals.short", ["two houses"], False, "market morning\n", "market morning\ngoals:\n  short: two houses\n"),
    ("way_of_working", ["short\nand plain"], False, "market morning\n",
     'market morning\nway_of_working: "short\\nand plain"\n'),
    ("constraints", ["none on Sunday"], True, "market morning\n", "market morning\n- none on Sunday\n"),
    ("pushback.state", ["off"], False, "{state: on}", "{state: 'off'}"),
])
@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_a_field_is_changed_where_it_stands(brain, card, field, given, add, was, now, eol):
    assert CARD.count(was) == 1
    card.write_bytes(("\ufeff" + CARD.replace("\n", eol)).encode("utf-8"))
    done = owneredit.edit(brain, field, given, TODAY, add)
    expected = CARD.replace(was, now).replace("updated: 2026-01-02", "updated: 2026-01-15")
    assert done.text == "\ufeff" + expected.replace("\n", eol)


def test_a_card_without_a_last_newline_or_in_one_line_is_changed_too(brain, card):
    head = "v: 1\nperson: ada\nupdated: 2026-01-02"
    card.write_text(head, encoding="utf-8", newline="\n")
    assert owneredit.edit(brain, "goals.long", ["a book"], TODAY).text == \
        "v: 1\nperson: ada\nupdated: 2026-01-15\ngoals:\n  long: a book"
    card.write_text("{v: 1, person: ada, updated: 2026-01-02}\n", encoding="utf-8", newline="\n")
    assert owneredit.edit(brain, "goals.long", ["a, b"], TODAY).text == \
        "{v: 1, person: ada, updated: 2026-01-15, goals: {long: 'a, b'}}\n"


@pytest.mark.parametrize("field, given, add, said", [
    ("person", ["bob"], False, "is no field to set"), ("sources", ["x"], False, "is no field to set"),
    ("pushback", ["off"], False, "is no field to set"), ("health", ["x"], False, "is no field to set"),
    ("pushback.state", ["snoozed"], False, "brain owner pushback snooze"),
    ("priority.now", ["two", "words"], False, "between quotes"), ("priority.now", [" "], False, "an empty value"),
    ("priority.now", ["x"], True, "is no list"), ("priority.detours", ["glazes"], True, "already there"),
    ("constraints", ["spend 500 EUR at most"], False, "an amount of money"),
])
def test_a_change_that_is_none_or_breaks_the_card_is_refused(brain, card, capsys, field, given, add, said):
    code, _, err = _run(brain, capsys, "set", field, *given, *(["--add"] if add else []))
    assert code == 2 and said in err and "nothing written" in err and card.read_text(encoding="utf-8") == CARD


def test_a_card_that_breaks_its_format_is_not_made_worse_and_one_unread_is_not_touched(brain, card, capsys):
    card.write_text(CARD.replace("  set: 2026-01-01\n", ""), encoding="utf-8")   # set is missing: setting it mends it
    assert _run(brain, capsys, "set", "priority.set", "today")[0] == 0 and owner.read_card(brain).errors == []
    card.write_text("v: 1\nperson: ada\nupdated: 2026-01-02\n", encoding="utf-8")   # a priority needs its now and set
    code, _, err = _run(brain, capsys, "set", "priority.detours", "x")
    assert code == 2 and "missing" in err
    for unread, said in (("v: 2\n", "brain update"), ("v: [\n", "not readable YAML")):
        card.write_text(unread, encoding="utf-8")
        code, _, err = _run(brain, capsys, "set", "priority.now", "x")
        assert code == 2 and said in err and card.read_text(encoding="utf-8") == unread
    card.unlink()
    code, _, err = _run(brain, capsys, "set", "priority.now", "x")
    assert code == 2 and "no card" in err and not card.exists()


def test_a_layout_it_cannot_follow_is_left_to_the_owner(brain, card):
    card.write_text("v: 1\nperson: ada\nupdated: 2026-01-02\nlevel:\n  masters: &m [tea]\n  discovering: *m\n",
                    encoding="utf-8")
    with pytest.raises(owneredit.EditError, match="by hand"):
        owneredit.edit(brain, "level.discovering", ["kilns"], TODAY)


def test_a_secret_is_refused_without_its_value(brain, card, capsys):
    token = "ghp_" + "a1B2" * 9
    for argv in (("set", "goals.short", token), ("propose", "goals.short", token, "--why", "x"),
                 ("propose", "home", token, "--why", "x")):
        code, out, err = _run(brain, capsys, *argv)
        assert code == 2 and "looks like a secret" in err and token not in out + err
    assert card.read_text(encoding="utf-8") == CARD and _ddrs(brain) == []


def test_a_dry_run_writes_nothing(brain, card, capsys):
    code, out, _ = _run(brain, capsys, "set", "goals.short", "rest", "--dry-run", "--json")
    assert code == 0 and json.loads(out) == {"field": "goals.short", "old": None, "new": "rest", "file": str(card),
                                             "written": False}
    assert card.read_text(encoding="utf-8") == CARD


# --- the push-back's switch ---

def test_a_snooze_holds_through_its_last_day_then_the_cards_default_is_back(brain, card, capsys, monkeypatch):
    code, out, _ = _run(brain, capsys, "pushback", "snooze", "3", "days", "--json")
    assert code == 0 and json.loads(out) == {"state": "snoozed", "until": "2026-01-17", "from": "machine", "note": None}
    assert card.read_text(encoding="utf-8") == CARD   # no commit needed
    for day, state in ((17, "snoozed"), (18, "on")):
        monkeypatch.setenv("BRAIN_NOW", f"2026-01-{day}T12:00:00Z")
        assert json.loads(_run(brain, capsys, "show", "--json")[1])["pushback"]["state"] == state
    assert "push-back on this machine: on (the card's default)" in _run(brain, capsys, "show")[1]


def test_off_holds_until_on_and_on_leaves_the_card_to_say(brain, card, capsys):
    assert _run(brain, capsys, "pushback", "off")[0] == 0
    assert pushback.current({}, date(2030, 1, 1)).state == "off"
    _run(brain, capsys, "pushback", "on")
    assert "state" not in json.loads(pushback.state_file().read_text(encoding="utf-8"))
    off = {"pushback": {"state": "off"}}
    assert pushback.current(off, TODAY) == pushback.Switch("off", source="card")   # a later tracked off still counts
    assert pushback.switch("on", 1, off, TODAY) == pushback.Switch("on", source="machine")


def test_the_default_without_a_card_or_a_field_is_on_and_a_cards_snooze_ends():
    assert pushback.card_default({}, TODAY) == pushback.Switch("on")
    snoozed = {"pushback": {"state": "snoozed", "until": "2026-01-15"}}
    assert pushback.card_default(snoozed, TODAY) == pushback.Switch("snoozed", "2026-01-15", "card")
    assert pushback.card_default(snoozed, date(2026, 1, 16)) == pushback.Switch("on", source="card")


@pytest.mark.parametrize("words, days", [([], 1), (["1d"], 1), (["3", "days"], 3), (["2w"], 14), (["2 Weeks"], 14)])
def test_a_duration_is_read_in_days_or_weeks(words, days):
    assert pushback.days_of(words) == days


@pytest.mark.parametrize("argv, said", [
    (("snooze", "soon"), "is no duration"), (("snooze", "0d"), "1 to 365"), (("snooze", "60w"), "1 to 365"),
    (("off", "3d"), "takes no duration"),
])
def test_a_duration_that_is_none_writes_nothing(brain, card, capsys, argv, said):
    code, _, err = _run(brain, capsys, "pushback", *argv)
    assert code == 2 and said in err and not pushback.state_file().exists()


def test_a_newer_brains_state_is_never_written_over_and_its_keys_are_kept(brain, card, capsys):
    f = pushback.state_file()
    f.parent.mkdir(parents=True)
    f.write_text('{"v": 1, "state": "off", "why": "holidays"}', encoding="utf-8")
    assert _run(brain, capsys, "pushback", "snooze")[0] == 0
    assert json.loads(f.read_text(encoding="utf-8"))["why"] == "holidays"
    newer = '{"v": 2, "state": "off"}'
    f.write_text(newer, encoding="utf-8")
    code, _, err = _run(brain, capsys, "pushback", "on")
    assert code == 2 and "brain update" in err and f.read_text(encoding="utf-8") == newer


def test_a_state_that_cannot_be_read_leaves_the_default_and_says_so(brain, card, capsys):
    f = pushback.state_file()
    f.parent.mkdir(parents=True)
    f.write_text('{"v": 1, "state": "maybe"}', encoding="utf-8")
    now = json.loads(_run(brain, capsys, "show", "--json")[1])["pushback"]
    assert now["state"] == "on" and "is not read" in now["note"] and f.exists()


def test_an_employers_session_is_not_told_of_the_switch(brain, card, capsys):
    _run(brain, capsys, "pushback", "off")
    assert json.loads(_run(brain, capsys, "show", "--reach", "everywhere", "--json")[1])["pushback"] is None
    assert "push-back" not in _run(brain, capsys, "show", "--reach", "everywhere")[1]


def test_the_state_is_a_registered_format():
    fmt = migrations.BY_ID["pushback"]
    assert (fmt.path, fmt.known()) == ("owner/pushback.json", pushback.V)


# --- propose: a decision, never a write ---

def test_a_session_proposes_a_change_as_a_pending_decision(brain, card, capsys, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    code, out, _ = _run(brain, capsys, "propose", "priority.now", "hire a baker", "--why", "the lease is signed",
                        "--item", "wi-tea-house")
    [ddr] = _ddrs(brain)
    assert code == 0 and ddr["id"] in out and card.read_text(encoding="utf-8") == CARD
    assert ddr["status"] == "pending" and ddr["links"]["items"] == ["wi-tea-house"]
    assert [o["label"] for o in ddr["options"]] == ["Accept", "Edit", "Reject"]
    assert "brain owner set priority.now 'hire a baker'" in ddr["options"][0]["consequences"]
    assert "« `hire a baker` »" in ddr["question"] and "« `open the second tea house` »" in ddr["question"]
    code, _, err = _run(brain, capsys, "propose", "priority.now", "hire a baker", "--why", "again")
    assert code == 2 and "already asked" in err and len(_ddrs(brain)) == 1
    assert _run(brain, capsys, "propose", "priority.now", "hire two", "--why", "more")[0] == 0   # another value
    assert len(_ddrs(brain)) == 2


def test_a_proposal_adds_to_a_list_or_to_a_private_section(brain, card, capsys):
    _run(brain, capsys, "propose", "priority.detours", "stamps", "--add", "--why", "seen twice")
    _run(brain, capsys, "propose", "home", "the shed leaks", "--why", "she said so")
    detour, home = sorted(_ddrs(brain), key=lambda d: d["id"])
    assert "add « `stamps` »" in detour["question"]
    assert "set --add priority.detours stamps" in detour["options"][0]["consequences"]
    assert "add the line « `the shed leaks` »" in home["question"]
    assert "the shed leaks" not in (brain / owner.DOSSIER / "home.yaml").read_text(encoding="utf-8")


@pytest.mark.parametrize("field", ["health", "finances", "Health", "dossier.health", "legacy.lines", "MENTAL"])
def test_a_confidential_section_is_refused_and_the_line_is_not_repeated(brain, card, capsys, field):
    code, out, err = _run(brain, capsys, "propose", field, "a private fact", "--why", "x")
    assert code == 2 and "is a confidential section" in err and "a private fact" not in out + err
    assert _ddrs(brain) == []


@pytest.mark.parametrize("name, text", [
    ("home", "v: 1\nsection: home\nclass: confidential\nupdated: 2026-01-12\nlines: [{text: a}]\n"),
    ("home", "v: [\n"), ("newer", "v: 1\nsection: newer\n")])
def test_a_section_made_confidential_by_its_file_is_refused(brain, card, capsys, name, text):
    (brain / owner.DOSSIER / f"{name}.yaml").write_text(text, encoding="utf-8")
    code, _, err = _run(brain, capsys, "propose", name, "a fact", "--why", "x")
    assert code == 2 and "is a confidential section" in err and _ddrs(brain) == []


@pytest.mark.parametrize("field, value, said", [
    ("pushback.state", "off", "the owner's alone"), ("pushback", "off", "the owner's alone"),
    ("constraints", "spend 500 EUR", "an amount of money"), ("person", "bob", "is no field"),
])
def test_what_set_refuses_and_the_switch_are_not_proposed(brain, card, capsys, field, value, said):
    code, _, err = _run(brain, capsys, "propose", field, value, "--why", "x")
    assert code == 2 and said in err and _ddrs(brain) == []


def test_a_proposal_is_recorded_beside_the_card_only(brain, card, tmp_path, capsys):
    other = tmp_path / "lab"
    (other / "notes" / "graph").mkdir(parents=True)
    (other / "notes" / "graph" / "schema.yaml").write_text("version: 1\n", encoding="utf-8")
    code, _, err = _run(other, capsys, "propose", "priority.now", "x", "--why", "y")
    assert code == 2 and "the brain that holds the card" in err
    code, _, err = _run(other, capsys, "propose", "home", "x", "--why", "y")
    assert code == 2 and "no notes/owner/dossier/ here" in err
    assert _ddrs(other) == _ddrs(brain) == []


def test_a_dry_proposal_prints_the_decision(brain, card, capsys):
    code, out, _ = _run(brain, capsys, "propose", "goals.mid", "rest", "--why", "x", "--dry-run")
    assert code == 0 and "goals.mid of the owner" in out and "« `rest` »" in out and _ddrs(brain) == []


# --- brain check: the stale priority ---

def _check(root, capsys) -> str:
    cli.main(["--root", str(root), "check"])
    return capsys.readouterr().out


def test_brain_check_warns_past_fourteen_days_and_a_confirmation_ends_it(brain, card, capsys, monkeypatch):
    assert "the priority was set" not in _check(brain, capsys)                 # the 15th: 14 days, not over
    monkeypatch.setenv("BRAIN_NOW", "2026-01-16T12:00:00Z")
    said = _check(brain, capsys)
    assert "warning: notes/owner/card.yaml: the priority was set 15 days ago (over 14)" in said
    assert "second tea house" not in said                                      # its age, never its words
    assert _run(brain, capsys, "set", "priority.set", "today")[0] == 0
    assert "the priority was set" not in _check(brain, capsys)


def test_brain_check_says_a_card_it_cannot_read_and_nothing_without_one(brain, card, tmp_path, capsys):
    card.write_text("v: [\n", encoding="utf-8")
    assert "nothing says how old its priority is" in _check(brain, capsys)
    card.unlink()
    assert "notes/owner/card.yaml" not in _check(brain, capsys)
