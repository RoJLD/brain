"""The owner's card and dossier (brain.owner, wi-brain-owner-format): the frozen vocabulary, what a session at a reach
receives, what brain owner check refuses, and that no command prints a confidential section's lines."""

import json
import os
import shutil
from datetime import date
from pathlib import Path

import pytest
from brain import cli, contracts, owner, schema, tiers

from conftest import run_git

FORMATS = Path(__file__).parent / "fixtures" / "formats"
CARD = FORMATS / "owner-card" / "v1"
SECTION = FORMATS / "owner-dossier" / "v1"
TODAY = date(2026, 1, 15)
MEMBERS = "v: 1\npeople:\n  - {person_id: ada, name: Ada}\n"


@pytest.fixture
def brain(tmp_path, monkeypatch):
    """Ada's brain, with the older card and section of the fixtures."""
    root = tmp_path / "ada-brain"
    (root / "notes" / "graph").mkdir(parents=True)
    (root / "notes" / "graph" / "schema.yaml").write_text("version: 1\n", encoding="utf-8")
    (root / "config.json").write_text(json.dumps({"v": 1, "identity": {"owner": "ada"}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(root / "config.json"))
    monkeypatch.setenv("BRAIN_NOW", "2026-01-15T12:00:00Z")
    (root / owner.DOSSIER).mkdir(parents=True)
    shutil.copyfile(CARD / "older.yaml", root / owner.CARD)
    shutil.copyfile(SECTION / "older.yaml", root / owner.DOSSIER / "home.yaml")
    return root


def _card(root, text: str) -> owner.Doc:
    (root / owner.CARD).write_text("v: 1\nperson: ada\nupdated: 2026-01-12\n" + text, encoding="utf-8")
    return owner.check_card(root, TODAY)


def _section(root, sid: str, text: str, name: str = "") -> owner.Entry:
    (root / owner.DOSSIER / (name or f"{sid}.yaml")).write_text(text, encoding="utf-8")
    return next(e for e in owner.check_dossier(root) if e.id == sid)


def _run(root, capsys, *argv) -> tuple[int, str, str]:
    code = cli.main(["--root", str(root), "owner", *argv])
    out = capsys.readouterr()
    return code, out.out, out.err


# --- the frozen vocabulary: a change here is a change of a persisted format, its ADR first ---

def test_the_section_ids_their_floors_and_their_extensions_are_frozen():
    assert {s.id: (s.floor, s.anthropos) for s in owner.SECTIONS} == {
        "career": ("private", "career"), "health": ("confidential", "life/sante"),
        "mental": ("confidential", "life/mental"), "finances": ("confidential", "life/finances"),
        "relations": ("confidential", "life/relations"), "home": ("private", "life/habitat"),
        "learning": ("private", "life/apprentissage"), "life-projects": ("private", "life/projets"),
        "time": ("private", "life/temps"), "meaning": ("private", "life/sens"), "leisure": ("private", ""),
        "mobility": ("private", "life/mobilite"), "admin": ("confidential", "life/administratif"),
        "legacy": ("confidential", "life/legacy")}


def test_the_reaches_and_each_field_of_the_schema_have_a_place():
    assert owner.REACHES == ("everywhere", "own", "personal")
    assert set(owner.FIELDS) == set(schema.load(owner.CARD_KIND)["properties"])
    assert {k for k, (_, r) in owner.FIELDS.items() if r == "everywhere"} == {
        "v", "person", "updated", "level", "way_of_working"}
    assert {r for _, r in owner.FIELDS.values()} <= set(owner.REACHES)


def test_the_capability_is_core_and_lite_and_the_contracts_are_declared():
    caps, errors = tiers.capabilities()
    assert errors == [] and (caps["owner"].cls, caps["owner"].profile) == ("core", "lite")
    got = {c.id: (c.kind, c.version()) for c in contracts.registry() if c.id.startswith("owner")}
    assert got == {"owner-card": ("format", 1), "owner-dossier": ("format", 1), "owner-sections": ("output", 1)}


def test_the_vocabulary_as_json_needs_no_brain(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["owner", "sections", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert tuple(doc) == owner.KEYS["document"] and doc["v"] == 1
    assert len(doc["sections"]) == 14 and all(tuple(s) == owner.KEYS["section"] for s in doc["sections"])
    assert all(tuple(f) == owner.KEYS["field"] for f in doc["fields"].values())
    assert {s["id"]: s["anthropos"] for s in doc["sections"]}["leisure"] is None
    assert cli.main(["owner", "sections"]) == 0
    assert "leisure        private       -" in capsys.readouterr().out


# --- the reach ---

def test_an_employers_session_receives_the_level_and_the_way_of_working_only(brain, capsys):
    code, out, _ = _run(brain, capsys, "show", "--reach", "everywhere", "--json")
    doc = json.loads(out)
    assert code == 0 and set(doc["card"]) == {"v", "person", "updated", "level", "way_of_working"}
    assert doc["left_out"] == ["priority", "pushback", "goals", "constraints", "sources"]
    code, out, _ = _run(brain, capsys, "show", "--reach", "everywhere")
    assert "tea blending" in out and "second tea house" not in out and "market morning" not in out
    assert "left out at this reach: priority, pushback, goals, constraints, sources" in out


def test_the_owners_own_sessions_receive_the_whole_card_by_default(brain, capsys):
    code, out, _ = _run(brain, capsys, "show")
    assert code == 0 and "as a session at reach own receives it" in out and "left out" not in out
    assert "  now: open the second tea house" in out and "  state: on" in out
    assert "dossier: 1 of 14 section(s) hold something" in out and "  home: private, open, 2 line(s)" in out


def test_a_key_this_engine_does_not_know_is_kept_and_shown_at_the_narrowest_reach_only(brain, monkeypatch):
    monkeypatch.setenv("BRAIN_STRICT", "0")
    shutil.copyfile(CARD / "newer.yaml", brain / owner.CARD)
    card = owner.read_card(brain)
    assert card.errors == [] and len(card.warnings) == 2 and card.unknown == {"level.mentors", "seasons"}
    for reach in ("everywhere", "own"):   # level reaches every session: a newer key inside it does not follow
        got, left = owner.received(card, reach)
        assert "mentors" not in got["level"] and "seasons" in left
    assert owner.received(card, "personal")[0] == card.data
    with pytest.raises(ValueError, match="one of everywhere, own, personal"):
        owner.received(card, "team")


# --- the formats: read and strict ---

def test_the_fixtures_read_strict_and_a_newer_brains_keys_are_errors_there(brain, monkeypatch):
    monkeypatch.setenv("BRAIN_STRICT", "1")
    assert owner.check_card(brain, TODAY).errors == []
    assert [e.doc.errors for e in owner.check_dossier(brain) if e.doc.present] == [[]]
    shutil.copyfile(CARD / "newer.yaml", brain / owner.CARD)
    shutil.copyfile(SECTION / "newer.yaml", brain / owner.DOSSIER / "home.yaml")
    assert len(owner.read_card(brain).errors) == 2
    assert len(next(e for e in owner.read_dossier(brain) if e.id == "home").doc.errors) == 2


@pytest.mark.parametrize("written, read", [("on", "on"), ("off", "off"), ('"on"', "on"), ("snoozed, until: 2026-01-20",
                                                                                        "snoozed")])
def test_a_bare_on_or_off_is_the_word_not_a_boolean(brain, written, read):
    card = _card(brain, f"pushback: {{state: {written}}}\n")
    assert card.errors == [] and card.data["pushback"]["state"] == read


@pytest.mark.parametrize("text, said", [
    ("pushback: {state: snoozed}\n", "missing 'until'"),
    ("pushback: {state: later}\n", "state"),
    ("priority: {now: the tea house}\n", "missing 'set'"),
    ("priority: {now: x, set: 2026-02-31}\n", "not readable YAML"),
    ("goals: [x]\n", "goals"),
    ("sources: [{ref: x, class: confidential}]\n", "class"),
    ("constraints: [no purchase over 200 EUR]\n", "constraints[0] holds an amount of money"),
    ("constraints: [no task at 7 am, a budget of 55k]\n", "constraints[1] holds an amount of money"),
])
def test_what_breaks_a_card(brain, text, said):
    errors = _card(brain, text).errors
    assert len(errors) == 1 and said in errors[0], errors


def test_a_constraint_with_an_hour_or_a_count_is_a_rule_not_an_amount(brain):
    assert _card(brain, "constraints: [no task before 9:30, 2 evenings a week, at most 3 kettles]\n").errors == []


def test_the_person_is_a_person_id_of_members_yaml(brain):
    (brain / "members.yaml").write_text(MEMBERS, encoding="utf-8")
    assert owner.check_card(brain, TODAY).errors == []
    (brain / "members.yaml").write_text(MEMBERS.replace("ada", "grace"), encoding="utf-8")
    (error,) = owner.check_card(brain, TODAY).errors
    assert "person 'ada' is no person_id of members.yaml" in error


def test_a_newer_card_or_no_card_at_all_is_said_never_guessed(brain, capsys):
    (brain / owner.CARD).write_text("v: 2\nlevel: {masters: [secret craft]}\n", encoding="utf-8")
    code, out, err = _run(brain, capsys, "show")
    assert code == 1 and "written by brain >" in err and "secret craft" not in out + err
    (brain / owner.CARD).write_text("- a list\n", encoding="utf-8")
    assert owner.read_card(brain).errors == [f"{owner.CARD}: a mapping, got list"]
    (brain / owner.CARD).unlink()
    code, out, _ = _run(brain, capsys, "show")
    assert code == 0 and "no card: notes/owner/card.yaml is not in this brain" in out


def test_a_secret_in_the_card_is_an_error_that_does_not_print_it(brain):
    token = "ghp_" + "a1B2c3D4e5" * 4
    (error,) = _card(brain, f"way_of_working: {token}\n").errors
    assert "looks like a secret" in error and token not in error


# --- the warnings ---

def test_a_priority_older_than_fourteen_days_is_to_confirm(brain):
    assert _card(brain, "priority: {now: x, set: 2026-01-01}\n").warnings == []   # 14 days: not over
    (w,) = _card(brain, "priority: {now: x, set: 2025-12-31}\n").warnings
    assert "set 15 days ago" in w


def test_a_source_read_after_the_card_or_changed_since_it_was_read_is_named(brain):
    doc = brain / "doc.md"
    doc.write_text("x\n", encoding="utf-8")
    then = 1767873600   # 2026-01-08 12:00 UTC
    os.utime(doc, (then, then))
    assert _card(brain, "sources: [{ref: doc.md, read: 2026-01-10}, {ref: 'https://example.com', read: 2026-01-01},"
                        " {ref: gone.md, read: 2026-01-01}]\n").warnings == []
    warnings = _card(brain, "sources: [{ref: 'doc.md#part', read: 2026-01-02}, {ref: x, read: 2026-01-13}]\n").warnings
    assert ["sources[0] changed on 2026-01-08" in warnings[0], "sources[1] was read on 2026-01-13" in warnings[1]] == [
        True, True] and len(warnings) == 2


def test_a_card_in_the_future_or_too_long_to_read_at_every_start_is_a_warning(brain):
    rows = "constraints:\n" + "".join(f"  - rule {chr(97 + i % 26)}\n" for i in range(owner.CARD_LINES))
    (w,) = _card(brain, rows).warnings
    assert "lines once rendered" in w
    (brain / owner.CARD).write_text("v: 1\nperson: ada\nupdated: 2027-01-01\n", encoding="utf-8")
    assert "is in the future" in owner.check_card(brain, TODAY).warnings[0]


# --- the dossier ---

def test_a_section_without_a_file_or_a_line_is_empty_and_a_sealed_file_is_seen(brain):
    (brain / owner.DOSSIER / "health.yaml.age").write_bytes(b"sealed")
    _section(brain, "time", "v: 1\nsection: time\n")
    (brain / owner.DOSSIER / "README.md").write_text("x", encoding="utf-8")   # no section
    states = {e.id: e.state for e in owner.read_dossier(brain)}
    assert list(states) == [s.id for s in owner.SECTIONS]
    assert states.pop("health") == "sealed" and states.pop("home") == "open" and set(states.values()) == {"empty"}


@pytest.mark.parametrize("sid, text, said", [
    ("health", "v: 1\nsection: health\nclass: private\n", "class private is under the section's floor, confidential"),
    ("time", "v: 1\nsection: home\n", "a file is named after its section"),
    ("time", "v: 1\nsection: time\nlines: [{set: 2026-01-01}]\n", "lines[0] holds neither a text nor a ref"),
    ("time", "v: 1\nsection: time\nhome: elsewhere\n", "home"),
    ("time", "v: 2\n", "written by brain >"),
])
def test_what_breaks_a_section(brain, sid, text, said):
    entry = _section(brain, sid, text)
    assert len(entry.doc.errors) == 1 and said in entry.doc.errors[0], entry.doc.errors


def test_a_section_a_newer_brain_added_is_confidential_and_noted(brain, monkeypatch):
    text = "v: 1\nsection: garden\nlines: [{text: roses}]\n"
    monkeypatch.setenv("BRAIN_STRICT", "0")
    entry = _section(brain, "garden", text)
    assert (entry.cls, entry.doc.errors, len(entry.doc.warnings)) == ("confidential", [], 1)
    monkeypatch.setenv("BRAIN_STRICT", "1")
    assert "is not a section this engine knows" in _section(brain, "garden", text).doc.errors[0]


def test_the_class_is_the_stricter_of_the_floor_and_the_files_and_an_unknown_one_is_confidential():
    assert owner.class_of("home") == "private" and owner.class_of("home", "sealed") == "sealed"
    assert owner.class_of("health", "private") == "confidential" and owner.class_of("home", "odd") == "confidential"
    assert owner.class_of("home", 3) == "confidential" and owner.floor("garden") == "confidential"
    assert [owner.printable(c) for c in ("public", "private", "confidential", "secret", "odd")] == [
        True, True, False, False, False]


@pytest.mark.parametrize("sid, declared", [("health", ""), ("home", "class: confidential\n")])
def test_a_confidential_sections_lines_are_never_printed(brain, capsys, sid, declared):
    _section(brain, sid, f"v: 1\nsection: {sid}\n{declared}lines: [{{text: a private matter}}]\n")
    said = "".join("".join(_run(brain, capsys, *argv)[1:]) for argv in (
        ("show",), ("show", "--json"), ("show", "--section", sid), ("show", "--section", sid, "--json"), ("check",)))
    assert "private matter" not in said and "its lines are not printed" in said


def test_a_confidential_line_yaml_reads_as_a_key_is_placed_and_not_named(brain, capsys):
    """« - a fact: its detail » is a mapping in YAML: the fact is then an unknown key, which a note would name."""
    fact = "v: 1\nsection: {}\nlines:\n  - private matter: in March\nprivate thing: x\n"
    _section(brain, "health", fact.format("health"))
    said = "".join("".join(_run(brain, capsys, *argv)[1:]) for argv in (
        ("show",), ("show", "--section", "health", "--json"), ("check",), ("check", "--json")))
    assert "private matter" not in said and "private thing" not in said
    assert "an unknown field in lines[0] (its name is not printed)" in said and "an unknown field in the file" in said
    home = _section(brain, "home", fact.format("home")).doc
    assert "unknown field 'lines[0].private matter'" in " ".join(home.errors + home.warnings)


def test_a_private_section_is_read_on_demand(brain, capsys):
    code, out, _ = _run(brain, capsys, "show", "--section", "home")
    assert code == 0 and "  - the kiln shed is shared with a neighbour\n  - docs/tea-house.md" in out
    code, out, _ = _run(brain, capsys, "show", "--section", "home", "--json")
    assert json.loads(out)["content"][1] == {"ref": "docs/tea-house.md"}
    code, _, err = _run(brain, capsys, "show", "--section", "garden")
    assert code == 2 and "no section 'garden': one of career, health" in err


def test_a_confidential_section_git_tracks_in_clear_is_an_error_once_it_holds_a_line(brain, capsys):
    run_git(brain, "init", "-q")
    _section(brain, "health", "v: 1\nsection: health\n")
    run_git(brain, "add", "-A")
    assert owner.check_dossier(brain)[1].doc.errors == []   # empty: nothing leaks
    entry = _section(brain, "health", "v: 1\nsection: health\nlines: [{text: x}]\n")
    assert "confidential, tracked by git in clear" in entry.doc.errors[0]
    code, out, _ = _run(brain, capsys, "check")
    assert code == 1 and "3 file(s), 1 error(s), 0 warning(s)" in out
    run_git(brain, "rm", "-q", "-f", "--cached", f"{owner.DOSSIER}/health.yaml")
    assert owner.check_dossier(brain)[1].doc.errors == []


def test_check_says_when_there_is_nothing_to_check(brain, capsys):
    code, out, _ = _run(brain, capsys, "check", "--json")
    assert code == 0 and json.loads(out) == {"files": 2, "errors": [], "warnings": []}
    shutil.rmtree(brain / "notes" / "owner")
    code, out, _ = _run(brain, capsys, "check")
    assert code == 0 and "0 file(s)" in out and "no notes/owner/card.yaml" in out
