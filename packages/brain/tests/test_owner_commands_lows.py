"""What the reviews of brain owner's commands left open (wi-brain-owner-commands-security,
wi-brain-owner-commands-lows), a test each: a value the owner could not read as it is pasted, a card that changes under
the command, a tab in it, a default that cannot be read, the day after a snooze, a confirmation asked once, a priority
whose day is wrong, and the branches of the edit and of the switch that no test took."""

import json
from datetime import date

import pytest
import yaml
from brain import cli, decisions, gestures, owner, owneredit, pushback, termtext

TODAY = date(2026, 1, 15)
HEAD = "v: 1\nperson: ada\nupdated: 2026-01-02\n"
TODAYS = "v: 1\nperson: ada\nupdated: 2026-01-15\n"   # the head once a change is written
PRIORITY = "priority:\n  now: open the second tea house\n  set: 2026-01-01\n"
OFF = "pushback: {state: off}\n"


@pytest.fixture
def ada(tmp_path, monkeypatch):
    """Ada's brain on 2026-01-15, in her own terminal, with an empty dossier: its root."""
    for var in gestures.AGENT_ENV:
        monkeypatch.delenv(var, raising=False)
    root = tmp_path / "ada-brain"
    (root / "notes" / "graph").mkdir(parents=True)
    (root / owner.DOSSIER).mkdir(parents=True)
    (root / "notes" / "graph" / "schema.yaml").write_text("version: 1\n", encoding="utf-8")
    (root / "config.json").write_text(json.dumps({"v": 1, "identity": {"owner": "ada"}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(root / "config.json"))
    _on(monkeypatch, 15)
    _card(root, PRIORITY)
    return root


def _on(monkeypatch, day: int) -> None:
    monkeypatch.setenv("BRAIN_NOW", f"2026-01-{day}T12:00:00Z")


def _card(root, body: str):
    f = root / owner.CARD
    f.write_text(HEAD + body, encoding="utf-8", newline="\n")
    return f


def _state(text: str):
    f = pushback.state_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")
    return f


def _run(root, capsys, *argv):
    code = cli.main(["--root", str(root), *argv])
    out = capsys.readouterr()
    return code, out.out, out.err


def _accept(ddr: dict) -> str:
    return ddr["options"][0]["consequences"]


# --- the line shown is the line pasted ---

ODD = ["\x1b", "\x07", "\x00", "\x7f", "\x9b", "\t", "\n", "\r", "\x85", "\u2028", "\u2029", "\u061c", "\u200e",
       "\u200f", "\u202a", "\u202b", "\u202c", "\u202d", "\u202e", "\u2066", "\u2067", "\u2068", "\u2069", "\u200b",
       "\u2060", "\ufeff", "\u00ad", "\U000e0041", "\ufe0f", "\ufe00", "\U000e0100", "\u3164", "\u115f",
       "\uffa0", "\u034f", "\u17b4", "\u180b", "\u2065", "\ufff0", "\U000e0080", "\ufffe", "\ufdd0", "\U0010ffff",
       "\U00013430", "\u2800", "\u200c", "\u200d"]


@pytest.mark.parametrize("field", ["goals.short", "home"])
@pytest.mark.parametrize("char", ODD, ids=lambda c: f"U+{ord(c):04X}")
def test_a_character_a_terminal_does_not_show_is_refused_and_named(ada, capsys, field, char):
    code, out, err = _run(ada, capsys, "owner", "propose", field, f"rest{char}tser", "--why", "x")
    assert code == 2 and f"U+{ord(char):04X} (" in err and "nothing written" in err
    assert char not in (out + err).rstrip("\n") and decisions.load(ada) == []


@pytest.mark.parametrize("char, name", [("\u202e", "RIGHT-TO-LEFT OVERRIDE"), ("\n", "a line break"), ("\t", "a tab"),
                                        ("\x1b", "a control character"), ("\udcff", "no character"),
                                        ("\ufe0f", "VARIATION SELECTOR-16")])
def test_the_character_refused_has_its_name(char, name):
    assert f"U+{ord(char):04X} ({name})" in owneredit._unshown(["fine", f"a{char}b"])
    assert termtext.visible(f"a{char}b") == (f"a{char}b" if char in "\n\t" else f"a[U+{ord(char):04X}]b")


def test_a_character_is_refused_in_any_value_of_a_list(ada, capsys):
    code, _, err = _run(ada, capsys, "owner", "propose", "constraints", "rest", "no\u202ecall", "--why", "x")
    assert code == 2 and "U+202E" in err and decisions.load(ada) == []


@pytest.mark.parametrize("value", [
    "l\u2019atelier d\u2019\u00e9t\u00e9", "two\u00a0weeks\u00a0!", "\u0645\u06cc\u200c\u0631\u0648\u0645",
    "\U0001f469\u200d\U0001f373 baking", "\U0001f469\u200d\u2764\ufe0f\u200d\U0001f468",
    "\u26a0\ufe0f 1\ufe0f\u20e3 rest",
    "\u06dd \u0661", "API\u200c\u0647\u0627", "\u0647\u200d.\u0634",
    "\u0d28\u0d4d\u200d rest", "\u0645\u200c", "\u05e9\u05dc\u05d5\u05dd", "50 % of 1/2"])
def test_a_text_in_any_language_is_proposed(ada, capsys, value):
    assert _run(ada, capsys, "owner", "propose", "goals.short", value, "--why", "x")[0] == 0
    [(_, ddr)] = decisions.load(ada)
    assert value in _accept(ddr)


@pytest.mark.parametrize("value", [
    "\u0645\u200c\u200c\u0631", "\u0645\u200c\u200d\u0631", "\u0645\u200c\u200c", "\u200d\u200d\u0645", "a\u200db",
    "a\u200c", "\u26a0\ufe0f\ufe0f", "\u26a0\ufe0e\ufe0f", "\u26a0\u200d\ufe0f", "1\ufe0f", "a\ufe0f"])
def test_a_joiner_or_a_selector_passes_only_alone_and_in_its_place(value):
    assert owneredit._unshown([value]).startswith("U+")


def test_a_refusal_repeats_neither_the_field_nor_the_value(ada, capsys):
    code, out, err = _run(ada, capsys, "owner", "propose", "go\x1b[31mals", "a\x1bb", "--why", "x")
    assert code == 2 and "\x1b" not in out + err


def test_the_accept_line_ends_where_the_value_does(ada, capsys):
    """A value read from a file ends with a line break: it is taken off the line too, as off the value set."""
    assert _run(ada, capsys, "owner", "propose", "goals.short", " rest more\r\n", "--why", "x")[0] == 0
    [(_, ddr)] = decisions.load(ada)
    assert _accept(ddr).endswith("`brain owner set goals.short 'rest more'`")


def test_what_powershell_drops_between_quotes_is_not_proposed(ada, capsys):
    for values in (["--%"], ["rest", " --% "]):
        code, _, err = _run(ada, capsys, "owner", "propose", "constraints", "--why", "x", "--", *values)
        assert code == 2 and "PowerShell" in err and decisions.load(ada) == []
    assert _run(ada, capsys, "owner", "propose", "constraints", "--why", "x", "--", "--% of it")[0] == 0


def test_a_confidential_section_is_refused_before_its_line_is_judged(ada, capsys):
    code, _, err = _run(ada, capsys, "owner", "propose", "health", "a\x1bb", "--why", "x")
    assert code == 2 and "is a confidential section" in err and "U+" not in err


def test_the_owner_still_sets_a_text_of_several_lines(ada, capsys):
    assert _run(ada, capsys, "owner", "set", "way_of_working", "short\nand plain")[0] == 0
    assert owner.read_card(ada).data["way_of_working"] == "short\nand plain"


# --- the card changed under the command ---

@pytest.mark.parametrize("json_", [False, True])
def test_a_change_made_since_the_card_was_read_is_never_written_over(ada, capsys, monkeypatch, json_):
    f, edit = ada / owner.CARD, owneredit.edit
    saved = HEAD + PRIORITY + "constraints:\n- no call on Sunday\n"

    def slow(*args, **kwargs):
        done = edit(*args, **kwargs)
        f.write_text(saved, encoding="utf-8", newline="\n")   # her editor saves meanwhile
        return done
    monkeypatch.setattr(owneredit, "edit", slow)
    code, out, err = _run(ada, capsys, "owner", "set", "goals.short", "rest", *(["--json"] if json_ else []))
    assert code == 2 and out == "" and "changed since it was read: run the command again; nothing written" in err
    assert f.read_text(encoding="utf-8") == saved
    monkeypatch.setattr(owneredit, "edit", edit)
    assert _run(ada, capsys, "owner", "set", "goals.short", "rest")[0] == 0
    assert "no call on Sunday" in f.read_text(encoding="utf-8")


def test_a_card_removed_under_the_command_is_not_made_again(ada, capsys, monkeypatch):
    f, edit = ada / owner.CARD, owneredit.edit

    def slow(*args, **kwargs):
        done = edit(*args, **kwargs)
        f.unlink()
        return done
    monkeypatch.setattr(owneredit, "edit", slow)
    code, _, err = _run(ada, capsys, "owner", "set", "goals.short", "rest")
    assert code == 2 and "cannot be written" in err and not f.exists()


@pytest.mark.parametrize("saved", [
    "goals:\n  short: her own new goal\n", "goals:\n  short: open\nconstraints:\n- no call\n",
    "goals:\n  short: open   # soon\n", "goals:\n"])
def test_a_save_while_the_card_is_judged_is_seen(ada, capsys, monkeypatch, saved):
    """The card is read once: a save after that read is not the text that is compared, whatever it changes."""
    f, load = _card(ada, "goals:\n  short: open\n"), owner._load
    seen = []

    def slow(*args, **kwargs):
        doc = load(*args, **kwargs)
        if not seen:
            seen.append(f.write_text(HEAD + saved, encoding="utf-8", newline="\n"))
        return doc
    monkeypatch.setattr(owner, "_load", slow)
    code, out, err = _run(ada, capsys, "owner", "set", "goals.short", "rest")
    assert code == 2 and out == "" and "changed since it was read: run the command again" in err
    assert f.read_text(encoding="utf-8") == HEAD + saved


def test_a_card_that_is_there_again_after_its_read_failed_is_to_be_read_again(ada, monkeypatch):
    before = owner.read_card(ada)
    (ada / owner.CARD).unlink()
    monkeypatch.setattr(owner, "read_card", lambda root: before)
    with pytest.raises(owneredit.EditError, match="changed since it was read"):
        owneredit.edit(ada, "goals.short", ["rest"], TODAY)


def test_a_card_that_is_not_utf_8_is_said_and_left_as_it_is(ada, capsys):
    f = ada / owner.CARD
    f.write_bytes(HEAD.encode() + b"way_of_working: caf\xe9\n")
    code, _, err = _run(ada, capsys, "owner", "set", "goals.short", "rest")
    assert code == 2 and "not readable YAML (UnicodeDecodeError)" in err and b"caf\xe9" in f.read_bytes()


def test_data_that_do_not_fit_the_text_are_refused(ada):
    """No TypeError reaches the owner, whatever the two readers of a card make of it."""
    _card(ada, "goals:\n")
    with pytest.raises(owneredit.EditError, match="by hand"):
        owneredit._changed(owner.read_card(ada), HEAD + "goals:\n  mid: two apprentices\n",
                           [(["goals", "short"], "rest", None)])


# --- a tab in the card ---

@pytest.mark.skipif(not yaml.__with_libyaml__, reason="PyYAML's own reader takes no such card at all")
@pytest.mark.parametrize("body, after", [
    ("goals:\n  short: open\t# soon\n", "goals:\n  short: rest\t# soon\n"),
    ("goals:\t# hers\n  short: open\n", "goals:\t# hers\n  short: rest\n"),
    ("level: {masters: [tea,\tbaking]}\t# both\ngoals:\n  short:\topen\n",
     "level: {masters: [tea,\tbaking]}\t# both\ngoals:\n  short:\trest\n"),
    ("way_of_working: |\n  a\n  \tb\ngoals:\n  short: open\t\n",
     "way_of_working: |\n  a\n  \tb\ngoals:\n  short: rest\t\n"),
])
def test_a_card_with_a_tab_is_changed_like_another(ada, capsys, body, after):
    f = _card(ada, body)
    assert _run(ada, capsys, "owner", "check")[0] == 0
    assert _run(ada, capsys, "owner", "set", "goals.short", "rest")[0] == 0
    assert f.read_text(encoding="utf-8") == TODAYS + after


# --- the push-back's switch ---

@pytest.mark.parametrize("broken", ["pushback: {state: maybe}\n", "pushback:\n", "pushback: {state: snoozed}\n",
                                    "pushback: {state: snoozed, until: soon}\n",
                                    "pushback: [\n"])
def test_on_holds_here_when_the_cards_default_cannot_be_read(ada, capsys, broken):
    _run(ada, capsys, "owner", "pushback", "off")
    f = _card(ada, broken)
    code, out, _ = _run(ada, capsys, "owner", "pushback", "on")
    assert code == 0 and "on (set on this machine); notes/owner/card.yaml says no default that can be read" in out
    f.write_text(HEAD + OFF, encoding="utf-8")   # mended: the tracked off does not come back on its own
    assert json.loads(_run(ada, capsys, "owner", "show", "--json")[1])["pushback"]["state"] == "on"


@pytest.mark.parametrize("strict", ["0", "1"])
@pytest.mark.parametrize("body", [PRIORITY, "pushback: {state: on}\ngoals: {short: 3}\n",
                                  "pushback: {state: on, until: soon}\n", "pushback: {state: on, newer: 1}\n"])
def test_on_still_clears_the_machines_state_when_the_default_is_known(ada, capsys, monkeypatch, body, strict):
    """An error elsewhere, or beside a state that is one, says nothing against the default."""
    monkeypatch.setenv("BRAIN_STRICT", strict)
    _card(ada, body)
    _run(ada, capsys, "owner", "pushback", "off")
    code, out, _ = _run(ada, capsys, "owner", "pushback", "on")
    assert code == 0 and "default" in out and "can be read" not in out
    assert "state" not in json.loads(pushback.state_file().read_text(encoding="utf-8"))
    (ada / owner.CARD).unlink()   # no card at all: the default is on, and known
    assert "on (the default)" in _run(ada, capsys, "owner", "pushback", "on")[1]


@pytest.mark.parametrize("default, then", [
    ("pushback: {state: snoozed, until: 2026-01-17}\n", "; then on, the default"),   # both end the same day
    ("pushback: {state: snoozed, until: 2026-01-20}\n", "; then snoozed until the end of 2026-01-20, the default"),
    (OFF, "; then off, the default"), ("", "; then on, the default")])
def test_a_snooze_says_the_default_of_the_day_after_it(ada, capsys, default, then):
    _card(ada, default)
    code, out, _ = _run(ada, capsys, "owner", "pushback", "snooze", "3d")
    assert code == 0 and out == ("push-back on this machine: snoozed until the end of 2026-01-17 (set on this machine)"
                                 f"{then}\n")


def test_a_snooze_names_no_default_it_cannot_read(ada, capsys):
    _card(ada, "pushback: {state: maybe}\n")
    out = _run(ada, capsys, "owner", "pushback", "snooze")[1]
    assert "says no default that can be read" in out and "then" not in out
    now = json.loads(_run(ada, capsys, "owner", "pushback", "snooze", "--json")[1])
    assert now["until"] == "2026-01-15" and "can be read" in now["note"]


@pytest.mark.parametrize("text, state, source, note", [
    ('{"v": 2, "state": "off", "why": {"new": 1}}', "off", "machine", ""),   # a newer brain's: a state known here
    ('{"v": 2, "state": "paused"}', "on", "default", "its state is none of on, snoozed, off"),
    ('{"v": 1, "state": "snoozed"}', "on", "default", "a snooze without its last day"),
    ('{"v": 1, "state": "snoozed", "until": "soon"}', "on", "default", "a snooze without its last day"),
])
def test_a_state_file_says_what_this_engine_knows_of_it(text, state, source, note):
    f = _state(text)
    now = pushback.current({}, TODAY)
    assert (now.state, now.source) == (state, source) and note in now.note and bool(now.note) == bool(note)
    assert f.read_text(encoding="utf-8") == text


def test_a_damaged_state_is_set_aside_before_a_write_and_the_write_is_dated(ada, capsys):
    f = _state("{off")
    code, _, err = _run(ada, capsys, "owner", "pushback", "off")
    assert code == 0 and "set aside" in err
    [aside] = [p for p in f.parent.iterdir() if p.name.startswith(f"{f.name}.") and "bak" not in p.name]
    assert aside.read_text(encoding="utf-8") == "{off"
    new = json.loads(f.read_text(encoding="utf-8"))
    assert new.pop("at").startswith("2026-01-15T12:00:00") and new == {"v": 1, "state": "off"}


def test_show_says_the_last_day_and_why_a_state_is_not_read(ada, capsys):
    _run(ada, capsys, "owner", "pushback", "snooze", "2d")
    assert "push-back on this machine: snoozed until the end of 2026-01-16 (set on this machine)\n" in \
        _run(ada, capsys, "owner", "show")[1]
    _state("{off")
    said = _run(ada, capsys, "owner", "show")[1]
    assert f"on (the default); {pushback.state_file()} is not read: is not JSON" in said


# --- a confirmation asked once ---

def test_a_confirmation_of_the_priority_is_one_question_from_a_day_to_the_next(ada, capsys, monkeypatch):
    ask = ("owner", "propose", "priority.set", "today", "--why", "it is two weeks old")
    assert _run(ada, capsys, *ask)[0] == 0
    [(_, ddr)] = decisions.load(ada)
    assert "set it to the day the owner accepts?" in ddr["question"] and "2026-01-15" not in ddr["question"]
    assert "« `2026-01-01` »" in ddr["question"] and _accept(ddr).endswith("`brain owner set priority.set today`")
    _on(monkeypatch, 16)
    code, _, err = _run(ada, capsys, *ask)
    assert code == 2 and "already asked" in err and len(decisions.load(ada)) == 1
    assert _run(ada, capsys, "owner", "propose", "priority.set", "2026-01-10", "--why", "x")[0] == 0   # a given day
    assert any("« `2026-01-10` »" in d["question"] for _, d in decisions.load(ada))


# --- a priority whose day is wrong ---

def _warned(root, capsys) -> str:
    return "\n".join(w for w in _run(root, capsys, "check")[1].splitlines() if owner.CARD in w)


def test_a_priority_set_in_the_future_is_said_by_both_checks(ada, capsys):
    _card(ada, PRIORITY.replace("2026-01-01", "2026-01-17"))
    for said in (_warned(ada, capsys), _run(ada, capsys, "owner", "check")[1]):
        assert "warning: notes/owner/card.yaml: the priority was set on 2026-01-17, in the future" in said
        assert "tea house" not in said


def test_a_day_that_has_begun_on_a_machine_further_east_is_not_the_future(ada, capsys):
    """Set just after midnight in Paris, checked on a server in UTC, the day before there."""
    (ada / owner.CARD).write_text((HEAD + PRIORITY).replace("2026-01-01", "2026-01-16").replace(
        "2026-01-02", "2026-01-16"), encoding="utf-8")
    assert _warned(ada, capsys) == "" and "0 warning(s)" in _run(ada, capsys, "owner", "check")[1]


@pytest.mark.parametrize("day", ["", "  set: soon\n", "  set: '2026-02-30'\n", "  set: '20260101'\n", "  set:\n"])
def test_brain_check_says_a_priority_without_a_valid_day(ada, capsys, day):
    _card(ada, PRIORITY.replace("  set: 2026-01-01\n", day))
    said = _warned(ada, capsys)
    assert "warning: notes/owner/card.yaml: its priority has no valid day it was set" in said
    assert "soon" not in said and "tea house" not in said
    assert _run(ada, capsys, "owner", "check")[0] == 1   # an error there
    assert _run(ada, capsys, "owner", "set", "priority.set", "today")[0] == 0 and _warned(ada, capsys) == ""


@pytest.mark.parametrize("body", ["priority: open tea\n", "priority:\n", "priority: []\n"])
def test_a_priority_that_is_no_mapping_is_said_without_a_command_that_would_be_refused(ada, capsys, body):
    _card(ada, body)
    said = _warned(ada, capsys)
    assert "no valid day it was set" in said and "brain owner check says" in said and "priority.set today" not in said


def test_a_card_without_a_priority_is_not_warned_of(ada, capsys):
    _card(ada, "goals: {short: rest}\n")
    assert _warned(ada, capsys) == ""


# --- the edit's branches ---

def test_an_error_the_card_had_before_does_not_refuse_another_change(ada, capsys):
    f = _card(ada, "goals:\n  mid: 3\n")
    assert _run(ada, capsys, "owner", "check")[0] == 1
    assert _run(ada, capsys, "owner", "set", "goals.short", "rest")[0] == 0
    assert f.read_text(encoding="utf-8") == TODAYS + "goals:\n  mid: 3\n  short: rest\n"


def test_nothing_is_added_to_a_value_that_is_no_list(ada, capsys):
    f = _card(ada, "level:\n  masters: tea\n")
    code, _, err = _run(ada, capsys, "owner", "set", "level.masters", "baking", "--add")
    assert code == 2 and "by hand" in err and f.read_text(encoding="utf-8") == HEAD + "level:\n  masters: tea\n"


@pytest.mark.parametrize("body, after", [
    ("goals:\n  short:\n  mid: two apprentices\n", "goals:\n  short: rest\n  mid: two apprentices\n"),
    ("goals: {short: , mid: two apprentices}\n", "goals: {short: rest , mid: two apprentices}\n"),
])
def test_an_empty_value_is_filled(ada, body, after):
    _card(ada, body)
    assert owneredit.edit(ada, "goals.short", ["rest"], TODAY).text == TODAYS + after


def test_a_block_text_is_replaced_without_the_lines_that_follow_it(ada):
    after = "\n# her goals\ngoals:\n  mid: two apprentices\n"
    _card(ada, "way_of_working: |\n  short\n  and plain\n" + after)
    assert owneredit.edit(ada, "way_of_working", ["plain"], TODAY).text == TODAYS + "way_of_working: plain\n" + after


@pytest.mark.parametrize("add, after", [(False, "[tea, baking]"), (True, "[kilns, tea, baking]")])
def test_a_value_given_twice_is_written_once(ada, add, after):
    _card(ada, "level: {masters: [kilns]}\n")
    done = owneredit.edit(ada, "level.masters", ["tea", "baking", "tea ", *(["kilns"] if add else [])], TODAY, add)
    assert done.text == TODAYS + f"level: {{masters: {after}}}\n"
